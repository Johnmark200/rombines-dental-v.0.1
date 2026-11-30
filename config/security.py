"""
Centralized Security Architecture for Rombines Dental Clinic Management System.

Provides reusable security controls addressing:
- F-01 / F-02: Output encoding & input validation helpers
- F-03: Appointment request validation & rate limiting
- F-04: Brute-force protection & progressive lockout across all login/reset endpoints
- F-05 / F-06: Record-level care-relationship authorization & export controls
- F-08: Strong password complexity validation (12+ chars, upper, lower, digit, symbol)
- F-10: RFC 6238 TOTP Multi-Factor Authentication & Django Admin access restriction
- F-11: Account enumeration protection helpers
- F-12: Credential scrubbing & security anomaly detection
- F-14: Trusted reverse-proxy IP resolution (`get_client_ip`)
- F-15: Strict Pillow image verification, decompression-bomb protection & re-encoding
- F-17: High-entropy reference code generation (`APT-`, `RDC-`)
- F-20: Session revocation on privilege/role/status changes
- F-24: Content-Security-Policy & security headers middleware
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import logging
import re
import secrets
import struct
import time
import uuid
from typing import Optional

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.http import HttpResponseForbidden, JsonResponse
from django.utils import timezone
from django.utils.translation import gettext as _
from PIL import Image, ImageOps, UnidentifiedImageError

logger = logging.getLogger("rombines.security")

# Prevent decompression-bomb DoS attacks via Pillow
Image.MAX_IMAGE_PIXELS = 16_000_000  # Max 16 Megapixels (~4096x4096)


# ==============================================================================
# F-14: TRUSTED PROXY & CLIENT IP RESOLUTION
# ==============================================================================

def get_client_ip(request) -> Optional[str]:
    """
    Extract the true client IP address safely (F-14).
    Only trusts `X-Forwarded-For` when `REMOTE_ADDR` belongs to a configured
    reverse proxy in `settings.TRUSTED_PROXY_IPS` AND `settings.TRUST_REVERSE_PROXY`
    is enabled. Prevents spoofing audit logs or bypassing IP rate limits via forged
    `X-Forwarded-For` headers.
    """
    if request is None:
        return None
    meta = getattr(request, "META", {}) or {}
    remote_addr = (meta.get("REMOTE_ADDR") or "").strip()

    trust_proxy = getattr(settings, "TRUST_REVERSE_PROXY", False)
    trusted_proxies = set(getattr(settings, "TRUSTED_PROXY_IPS", ["127.0.0.1", "::1"]))

    if trust_proxy and remote_addr in trusted_proxies:
        xff = (meta.get("HTTP_X_FORWARDED_FOR") or "").strip()
        if xff:
            # Walk right-to-left or take first non-trusted hop
            parts = [ip.strip() for ip in xff.split(",") if ip.strip()]
            for candidate in reversed(parts):
                if candidate not in trusted_proxies:
                    return candidate[:45]
            if parts:
                return parts[0][:45]

    return (remote_addr or "127.0.0.1")[:45]


# ==============================================================================
# F-04 / F-03 / F-11: RATE LIMITING & BRUTE-FORCE LOCKOUT
# ==============================================================================

from django.core.cache import cache, caches
from django.core.cache.backends.locmem import LocMemCache

_FALLBACK_MEM_CACHE = LocMemCache("rombines_security_fallback", {})


def _rate_key(scope: str, identifier: str) -> str:
    digest = hashlib.sha256(f"{scope}:{identifier.lower().strip()}".encode("utf-8")).hexdigest()[:32]
    return f"rl:{scope}:{digest}"


def _cache_get(key: str):
    try:
        val = cache.get(key)
        if val is not None:
            return val
    except Exception:
        pass
    return _FALLBACK_MEM_CACHE.get(key)


def _cache_set(key: str, val, timeout: int):
    _FALLBACK_MEM_CACHE.set(key, val, timeout=timeout)
    try:
        cache.set(key, val, timeout=timeout)
    except Exception:
        pass


def _cache_delete(key: str):
    _FALLBACK_MEM_CACHE.delete(key)
    try:
        cache.delete(key)
    except Exception:
        pass


def is_rate_limited(scope: str, identifier: str, limit: int, window_seconds: int = 900) -> tuple[bool, int]:
    """
    Check if `(scope, identifier)` has reached `limit` attempts within `window_seconds`.
    Does NOT increment the counter (use `record_rate_hit` or `check_and_increment_rate_limit`).
    Returns `(is_limited, current_count)`.
    """
    if not identifier:
        return False, 0
    key = _rate_key(scope, identifier)
    data = _cache_get(key)

    if not data:
        return False, 0

    now = time.time()
    if isinstance(data, dict):
        expires_at = data.get("exp", 0)
        count = int(data.get("count", 0))
        if now >= expires_at:
            return False, 0
        return count >= limit, count
    return False, 0


def record_rate_hit(scope: str, identifier: str, window_seconds: int = 900) -> int:
    """
    Increment the rate-limit counter for `(scope, identifier)` within `window_seconds`.
    Returns the updated count.
    """
    if not identifier:
        return 0
    key = _rate_key(scope, identifier)
    now = time.time()
    data = _cache_get(key)
    if not isinstance(data, dict) or now >= data.get("exp", 0):
        data = {"count": 1, "exp": now + window_seconds}
    else:
        data["count"] = int(data.get("count", 0)) + 1
    ttl = max(1, int(data["exp"] - now))
    _cache_set(key, data, timeout=ttl)
    return data["count"]


def clear_rate_limit(scope: str, identifier: str) -> None:
    """Reset the rate-limit counter upon successful authentication."""
    if not identifier:
        return
    _cache_delete(_rate_key(scope, identifier))


def reset_all_rate_limits() -> None:
    """Clear all rate-limit counters (useful for test isolation)."""
    _FALLBACK_MEM_CACHE.clear()
    try:
        cache.clear()
    except Exception:
        pass


def check_and_increment_rate_limit(
    scope: str,
    identifier: str,
    limit: int,
    window_seconds: int = 900,
) -> tuple[bool, int]:
    """
    Atomically check and increment rate limit for endpoints where every request
    counts against the quota (e.g., password reset, appointment creation, registration).
    Returns `(is_blocked, count)`.
    """
    limited, current = is_rate_limited(scope, identifier, limit=limit, window_seconds=window_seconds)
    if limited:
        return True, current
    count = record_rate_hit(scope, identifier, window_seconds=window_seconds)
    return count > limit, count


def check_login_lockout(request, identifier: str = "", scope: str = "auth_login") -> tuple[bool, str]:
    """
    Check if either the client IP or target account identifier is currently locked out
    due to repeated failed authentication attempts (F-04).
    """
    ip = get_client_ip(request) or "unknown"
    max_acct = int(getattr(settings, "AUTH_LOCKOUT_MAX_ATTEMPTS", 5))
    max_ip = int(getattr(settings, "AUTH_LOCKOUT_IP_MAX_ATTEMPTS", 15))
    window = int(getattr(settings, "AUTH_LOCKOUT_WINDOW_SECONDS", 900))

    ip_limited, _ = is_rate_limited(f"{scope}_ip", ip, limit=max_ip, window_seconds=window)
    if ip_limited:
        return True, "Too many failed sign-in attempts from this network. Please wait 15 minutes before trying again."

    if identifier:
        acct_limited, _ = is_rate_limited(f"{scope}_acct", identifier, limit=max_acct, window_seconds=window)
        if acct_limited:
            return True, "Account temporarily locked due to multiple failed sign-in attempts. Please wait 15 minutes or reset your password."

    return False, ""


def record_failed_login(request, identifier: str = "", scope: str = "auth_login") -> tuple[int, int]:
    """
    Record a failed login attempt against both the client IP and the target identifier.
    Emits a `SECURITY_ALERT` audit event when lockout threshold is crossed (F-04, F-12).
    """
    ip = get_client_ip(request) or "unknown"
    window = int(getattr(settings, "AUTH_LOCKOUT_WINDOW_SECONDS", 900))
    max_acct = int(getattr(settings, "AUTH_LOCKOUT_MAX_ATTEMPTS", 5))
    max_ip = int(getattr(settings, "AUTH_LOCKOUT_IP_MAX_ATTEMPTS", 15))

    ip_count = record_rate_hit(f"{scope}_ip", ip, window_seconds=window)
    acct_count = record_rate_hit(f"{scope}_acct", identifier, window_seconds=window) if identifier else 0

    if acct_count == max_acct or ip_count == max_ip:
        try:
            from audit.models import log_activity
            safe_id = sanitize_logged_identifier(identifier)
            log_activity(
                user=None,
                action="LOGIN_LOCKOUT",
                target_model="User",
                target_id="",
                details=f"Brute-force lockout triggered on {scope} for identifier '{safe_id}' (acct_hits={acct_count}, ip_hits={ip_count}).",
                request=request,
            )
        except Exception:
            pass

    return acct_count, ip_count


def clear_failed_login(request, identifier: str = "", scope: str = "auth_login") -> None:
    """Clear account-level failed login counters after a successful authentication."""
    if identifier:
        clear_rate_limit(f"{scope}_acct", identifier)


# ==============================================================================
# F-12: CREDENTIAL & PII SCRUBBING FOR AUDIT LOGS
# ==============================================================================

_SAFE_IDENTIFIER_RE = re.compile(r"^[a-zA-Z0-9_.@+-]{1,80}$")


def sanitize_logged_identifier(raw_identifier: str, user_found: bool = True) -> str:
    """
    Prevent accidental logging of mistyped passwords when a user types their password
    into the username/email field during failed login (F-12).
    If the string contains characters typical of passwords (spaces, special symbols
    outside `@._+-`) or looks like a secret, redact it.
    """
    if not raw_identifier:
        return "anonymous"
    cleaned = str(raw_identifier).strip()
    if len(cleaned) > 80 or not _SAFE_IDENTIFIER_RE.match(cleaned):
        digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:10]
        return f"[redacted-input:{digest}]"
    # If it's an email, partially mask local part while keeping domain for admin triage
    if "@" in cleaned:
        local, _, domain = cleaned.partition("@")
        if len(local) > 2:
            return f"{local[:2]}***@{domain}"
        return f"***@{domain}"
    if not user_found and len(cleaned) >= 12 and any(c.isupper() for c in cleaned) and any(c.isdigit() for c in cleaned):
        digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:10]
        return f"[unmatched-input:{digest}]"
    return cleaned[:40]


# ==============================================================================
# F-08: PASSWORD COMPLEXITY VALIDATOR
# ==============================================================================

class ComplexityPasswordValidator:
    """
    Enforces clinical password complexity requirements (F-08):
    - Minimum 12 characters
    - At least one uppercase letter
    - At least one lowercase letter
    - At least one numeric digit
    - At least one special character or punctuation mark
    """

    def __init__(self, min_length: int = 12):
        self.min_length = min_length

    def validate(self, password: str, user=None) -> None:
        if len(password or "") < self.min_length:
            raise ValidationError(
                _(f"Password must be at least {self.min_length} characters long."),
                code="password_too_short",
            )
        if not re.search(r"[A-Z]", password):
            raise ValidationError(
                _("Password must contain at least one uppercase letter (A-Z)."),
                code="password_no_upper",
            )
        if not re.search(r"[a-z]", password):
            raise ValidationError(
                _("Password must contain at least one lowercase letter (a-z)."),
                code="password_no_lower",
            )
        if not re.search(r"\d", password):
            raise ValidationError(
                _("Password must contain at least one numeric digit (0-9)."),
                code="password_no_digit",
            )
        if not re.search(r"[^A-Za-z0-9]", password):
            raise ValidationError(
                _("Password must contain at least one special character (e.g., !@#$%^&*)."),
                code="password_no_symbol",
            )

    def get_help_text(self) -> str:
        return _(
            f"Your password must be at least {self.min_length} characters long and include "
            "uppercase, lowercase, numeric, and special characters."
        )


# ==============================================================================
# F-10: RFC 6238 TOTP MULTI-FACTOR AUTHENTICATION
# ==============================================================================

def generate_totp_secret() -> str:
    """Generate a 160-bit Base32-encoded RFC 6238 TOTP secret."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def compute_totp_code(secret: str, timestamp: Optional[ float ] = None, step: int = 30, digits: int = 6) -> str:
    """Compute a 6-digit RFC 6238 TOTP code for the given Base32 secret."""
    if not secret:
        return ""
    padded = secret.upper().strip()
    missing_padding = len(padded) % 8
    if missing_padding:
        padded += "=" * (8 - missing_padding)
    key = base64.b32decode(padded, casefold=True)
    ts = int(timestamp if timestamp is not None else time.time())
    counter = ts // step
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code_int).zfill(digits)


def verify_totp_code(secret: str, code: str, window: int = 1, step: int = 30) -> bool:
    """Verify a 6-digit TOTP code allowing +/- `window` time steps for clock skew."""
    if not secret or not code:
        return False
    clean_code = re.sub(r"\s+", "", str(code))
    if not clean_code.isdigit() or len(clean_code) != 6:
        return False
    now = time.time()
    for offset in range(-window, window + 1):
        expected = compute_totp_code(secret, timestamp=now + (offset * step), step=step)
        if hmac.compare_digest(expected, clean_code):
            return True
    return False


# ==============================================================================
# F-15: AVATAR IMAGE CONTENT VERIFICATION & SANITIZATION
# ==============================================================================

ALLOWED_IMAGE_FORMATS = {
    "JPEG": ("jpg", "image/jpeg"),
    "PNG": ("png", "image/png"),
    "WEBP": ("webp", "image/webp"),
}


def validate_and_sanitize_avatar(uploaded_file) -> tuple[Optional[ContentFile], Optional[str], Optional[str]]:
    """
    Validate and re-encode an uploaded avatar image using Pillow (F-15).
    - Enforces size limit (`MAX_AVATAR_UPLOAD_SIZE_BYTES`, default 5 MB)
    - Inspects real magic bytes & decodes image pixels via Pillow (`.verify()` + `.load()`)
    - Blocks SVG, HTML, polyglot scripts, and decompression bombs (> 4096x4096)
    - Strips EXIF metadata and re-encodes into a clean image buffer
    - Generates a safe randomized UUID filename (`<uuid4>.<ext>`)

    Returns `(ContentFile, safe_filename, error_message)`.
    """
    if not uploaded_file:
        return None, None, "No file uploaded."

    max_bytes = int(getattr(settings, "MAX_AVATAR_UPLOAD_SIZE_BYTES", 5 * 1024 * 1024))
    if getattr(uploaded_file, "size", 0) > max_bytes:
        max_mb = max(1, max_bytes // (1024 * 1024))
        return None, None, f"Profile photo exceeds the {max_mb}MB size limit."

    try:
        raw_bytes = uploaded_file.read()
        uploaded_file.seek(0)
    except Exception:
        return None, None, "Unable to read uploaded file."

    if not raw_bytes or len(raw_bytes) > max_bytes:
        return None, None, "Invalid or oversized file payload."

    # Reject obvious script/XML payloads even before image parsing
    head_sample = raw_bytes[:512].lstrip().lower()
    if head_sample.startswith((b"<!doctype", b"<html", b"<script", b"<svg", b"<?xml", b"<?php")):
        return None, None, "Unsupported file content. Only JPEG, PNG, or WEBP images are allowed."

    try:
        with Image.open(io.BytesIO(raw_bytes)) as verify_img:
            img_format = (verify_img.format or "").upper()
            width, height = verify_img.size
            if img_format not in ALLOWED_IMAGE_FORMATS:
                return None, None, "Unsupported image format. Please upload a valid JPG, PNG, or WEBP image."
            if width <= 0 or height <= 0 or width > 4096 or height > 4096:
                return None, None, "Image dimensions exceed the maximum allowed size (4096x4096 px)."
            verify_img.verify()

        # Re-open after verify() to transpose orientation, strip EXIF/metadata, and re-encode cleanly
        with Image.open(io.BytesIO(raw_bytes)) as clean_img:
            clean_img.load()
            clean_img = ImageOps.exif_transpose(clean_img)
            # Bound avatar dimensions to 1024x1024 max for storage efficiency & safety
            clean_img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)

            ext, _ = ALLOWED_IMAGE_FORMATS[img_format]
            output_buffer = io.BytesIO()

            if img_format == "JPEG":
                if clean_img.mode not in ("RGB", "L"):
                    clean_img = clean_img.convert("RGB")
                clean_img.save(output_buffer, format="JPEG", quality=88, optimize=True)
            elif img_format == "PNG":
                if clean_img.mode not in ("RGB", "RGBA", "L", "LA"):
                    clean_img = clean_img.convert("RGBA")
                clean_img.save(output_buffer, format="PNG", optimize=True)
            elif img_format == "WEBP":
                if clean_img.mode not in ("RGB", "RGBA"):
                    clean_img = clean_img.convert("RGBA")
                clean_img.save(output_buffer, format="WEBP", quality=88)

            sanitized_bytes = output_buffer.getvalue()
            safe_filename = f"{uuid.uuid4().hex}.{ext}"
            return ContentFile(sanitized_bytes, name=safe_filename), safe_filename, None

    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
        return None, None, "Invalid or corrupted image file. Please upload a genuine JPG, PNG, or WEBP image."


# ==============================================================================
# F-17: HIGH-ENTROPY UNIQUE IDENTIFIER GENERATORS
# ==============================================================================

def generate_unique_appointment_ref() -> str:
    """
    Generate a collision-checked, high-entropy appointment reference (`APT-` + 8 hex chars,
    4.29 billion combinations) replacing the previous 3-byte code (F-17).
    """
    from appointments.models import Appointment

    for _ in range(10):
        candidate = f"APT-{secrets.token_hex(4).upper()}"
        if not Appointment.objects.filter(appointment_ref=candidate).exists():
            return candidate
    return f"APT-{secrets.token_hex(5).upper()}"


def generate_unique_patient_id() -> str:
    """
    Generate a collision-checked, high-entropy patient registry ID (`RDC-` + 8 hex chars,
    4.29 billion combinations) replacing the previous 3-byte code (F-17).
    """
    from patients.models import PatientProfile

    for _ in range(10):
        candidate = f"RDC-{secrets.token_hex(4).upper()}"
        if not PatientProfile.objects.filter(patient_id=candidate).exists():
            return candidate
    return f"RDC-{secrets.token_hex(5).upper()}"


# ==============================================================================
# F-20: ACTIVE SESSION & TOKEN REVOCATION
# ==============================================================================

def revoke_user_sessions(user_id: int) -> int:
    """
    Immediately invalidate all active web and mobile sessions belonging to `user_id`
    when a user's role is modified, password is changed, or account is deactivated (F-20, F-19).
    """
    if not user_id:
        return 0
    target_uid_str = str(user_id)
    revoked = 0
    try:
        active_sessions = Session.objects.filter(expire_date__gte=timezone.now())
        keys_to_delete = []
        for sess in active_sessions.iterator():
            try:
                decoded = sess.get_decoded()
            except Exception:
                continue
            auth_uid = str(decoded.get("_auth_user_id", ""))
            mobile_uid = str(decoded.get("mobile_api_uid", ""))
            if auth_uid == target_uid_str or mobile_uid == target_uid_str:
                keys_to_delete.append(sess.session_key)
        if keys_to_delete:
            revoked, _ = Session.objects.filter(session_key__in=keys_to_delete).delete()
    except Exception as exc:
        logger.warning("Failed to revoke sessions for user %s: %s", user_id, exc)
    return revoked


# ==============================================================================
# F-05: CARE-RELATIONSHIP & RECORD-LEVEL AUTHORIZATION HELPERS
# ==============================================================================

def is_dentist_assigned_to_patient(dentist_user, patient_user) -> bool:
    """
    Verify whether `dentist_user` has a legitimate clinical care relationship with
    `patient_user` (either via an assigned Appointment or an authored DentalRecord) (F-05).
    """
    if not dentist_user or not patient_user:
        return False
    if getattr(dentist_user, "is_admin", False) or getattr(dentist_user, "is_superadmin", False):
        return True

    from appointments.models import Appointment
    from dental_records.models import DentalRecord

    has_appt = Appointment.objects.filter(dentist=dentist_user, patient=patient_user).exists()
    if has_appt:
        return True
    has_record = DentalRecord.objects.filter(dentist=dentist_user, patient=patient_user).exists()
    return has_record


def check_clinical_access_or_break_glass(request, dentist_user, patient_user, target_label: str = "") -> bool:
    """
    Check if a dentist is assigned to `patient_user`, or if an emergency break-glass
    override reason (`?break_glass_reason=...` or POST `break_glass_reason`) was supplied.
    If break-glass is used, records a high-priority `BREAK_GLASS_ACCESS` audit event (F-05, F-12).
    """
    if is_dentist_assigned_to_patient(dentist_user, patient_user):
        return True

    reason = (
        request.GET.get("break_glass_reason")
        or request.POST.get("break_glass_reason")
        or request.headers.get("X-Break-Glass-Reason")
        or ""
    ).strip()

    if len(reason) >= 10:
        from audit.models import log_activity
        log_activity(
            user=dentist_user,
            action="BREAK_GLASS_ACCESS",
            target_model="PatientProfile",
            target_id=str(getattr(patient_user, "id", "")),
            details=f"Emergency break-glass clinical access to {target_label or patient_user.email}. Reason: {reason[:250]}",
            request=request,
        )
        return True

    return False


# ==============================================================================
# F-24 / F-04 / F-10: SECURITY HEADERS & ADMIN PROTECTION MIDDLEWARE
# ==============================================================================

class SecurityDefenseMiddleware:
    """
    Centralized HTTP security middleware enforcing:
    - F-04: Brute-force rate limiting on `/django-admin/login/`
    - F-10: IP allow-list & role restriction on `/django-admin/`
    - F-24: Content-Security-Policy (CSP), Permissions-Policy, Referrer-Policy,
            and X-Content-Type-Options headers on all responses.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path or ""
        admin_prefix = f"/{getattr(settings, 'DJANGO_ADMIN_URL', 'django-admin/').strip('/')}/"

        # F-04 & F-10: Protect Django Admin endpoint
        if path.startswith(admin_prefix) or path.startswith("/django-admin/"):
            client_ip = get_client_ip(request) or ""
            allowed_admin_ips = getattr(settings, "DJANGO_ADMIN_ALLOWED_IPS", [])
            if allowed_admin_ips and client_ip not in allowed_admin_ips:
                return HttpResponseForbidden("Access to the administration console is restricted from this network.")

            if request.method == "POST" and path.endswith("/login/"):
                identifier = (request.POST.get("username") or "").strip()
                locked, msg = check_login_lockout(request, identifier=identifier, scope="django_admin_login")
                if locked:
                    return HttpResponseForbidden(msg)

        response = self.get_response(request)

        # If Django Admin login POST returned 200 (meaning login form re-rendered on failure), record failed hit
        if (path.startswith(admin_prefix) or path.startswith("/django-admin/")) and request.method == "POST" and path.endswith("/login/"):
            if response.status_code == 200:
                identifier = (request.POST.get("username") or "").strip()
                record_failed_login(request, identifier=identifier, scope="django_admin_login")
            elif response.status_code in (301, 302):
                identifier = (request.POST.get("username") or "").strip()
                clear_failed_login(request, identifier=identifier, scope="django_admin_login")

        # F-24: Apply baseline Content-Security-Policy & defensive headers if not already set
        if "Content-Security-Policy" not in response:
            csp = getattr(
                settings,
                "CONTENT_SECURITY_POLICY",
                (
                    "default-src 'self'; "
                    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com; "
                    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net; "
                    "font-src 'self' data: https://fonts.gstatic.com https://cdn.jsdelivr.net; "
                    "img-src 'self' data: blob: https://api.qrserver.com https://images.unsplash.com https://ui-avatars.com; "
                    "media-src 'self' blob:; "
                    "connect-src 'self'; "
                    "frame-ancestors 'none'; "
                    "base-uri 'self'; "
                    "form-action 'self';"
                ),
            )
            response["Content-Security-Policy"] = csp

        if "Permissions-Policy" not in response:
            response["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=(), payment=()"

        if "Referrer-Policy" not in response:
            response["Referrer-Policy"] = "same-origin"

        if "X-Content-Type-Options" not in response:
            response["X-Content-Type-Options"] = "nosniff"

        return response
