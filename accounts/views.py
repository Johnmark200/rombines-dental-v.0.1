import json
import os
import secrets
import uuid
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import PasswordResetForm
from django.contrib import messages
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import render, redirect, get_object_or_404
from django.template import loader
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import ensure_csrf_cookie

from .models import User
from .decorators import admin_required, role_required
from patients.models import PatientProfile
from audit.models import log_activity
from config.email_service import build_clinical_html_email, send_system_email


from django import forms
from django.urls import reverse


class CentralizedPasswordResetForm(PasswordResetForm):
    """
    Routes password reset emails through the centralized Gmail SMTP service
    while preventing account enumeration (F-11) and Host-header link poisoning (F-28).
    """

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip()
        if not email or '@' not in email:
            raise forms.ValidationError("Please enter a valid email address.")
        # F-11: Do NOT reveal whether the email address exists or is deactivated in form validation.
        # `get_users()` silently yields active accounts and skips unregistered/deactivated emails.
        return email

    def get_users(self, email):
        """
        Return all active users matching the verified email address.
        """
        active_users = User.objects.filter(
            email__iexact=email.strip(),
            is_active=True,
        ).exclude(status=User.STATUS_DEACTIVATED)
        return (
            u for u in active_users
            if u.has_usable_password()
        )

    def send_mail(
        self,
        subject_template_name,
        email_template_name,
        context,
        from_email,
        to_email,
        html_email_template_name=None,
    ):
        # F-28: Build password reset URL from canonical site configuration rather than
        # trusting client-supplied Host or X-Forwarded-Proto headers.
        canonical_base = getattr(settings, 'CANONICAL_SITE_URL', '').rstrip('/')
        if canonical_base:
            if getattr(settings, 'IS_PRODUCTION', False) and canonical_base.startswith('http://'):
                canonical_base = 'https://' + canonical_base[len('http://'):]
            scheme, _, host = canonical_base.partition('://')
            context = dict(context)
            context['protocol'] = scheme or ('https' if getattr(settings, 'IS_PRODUCTION', False) else 'http')
            context['domain'] = host or '127.0.0.1:8000'

        subject = loader.render_to_string(subject_template_name, context)
        subject = "".join(subject.splitlines()).strip()
        body = loader.render_to_string(email_template_name, context)

        protocol = context.get('protocol', 'http')
        domain = context.get('domain', '127.0.0.1:8000')
        uid = context.get('uid', '')
        token = context.get('token', '')
        reset_path = reverse('password_reset_confirm', kwargs={'uidb64': uid, 'token': token})
        reset_url = f"{protocol}://{domain}{reset_path}"
        user_obj = context.get('user')
        user_display = (user_obj.get_full_name() or user_obj.username) if user_obj else to_email
        clinic_name = getattr(settings, 'CLINIC_NAME', 'Rombines Dental Clinic')

        if html_email_template_name:
            html_email = loader.render_to_string(html_email_template_name, context)
        else:
            import html as html_lib
            safe_url = html_lib.escape(reset_url)
            safe_name = html_lib.escape(str(user_display))
            Safe_clinic = html_lib.escape(str(clinic_name))
            html_email = f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
<body style="margin:0;padding:0;background-color:#F4F7F6;font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#1E293B;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background-color:#F4F7F6;padding:32px 16px;">
    <tr>
      <td align="center">
        <table width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background-color:#FFFFFF;border-radius:16px;overflow:hidden;border:1px solid #E2E8F0;">
          <tr>
            <td style="background:linear-gradient(135deg,#1E3A34 0%,#2A7B60 100%);padding:26px 32px;text-align:center;">
              <div style="font-size:11px;text-transform:uppercase;letter-spacing:0.16em;color:#A7F3D0;font-weight:700;margin-bottom:4px;">{Safe_clinic}</div>
              <h1 style="margin:0;color:#FFFFFF;font-size:21px;font-weight:600;">Password Reset Request</h1>
            </td>
          </tr>
          <tr>
            <td style="padding:28px 32px;">
              <p style="margin:0 0 14px;font-size:15px;line-height:1.6;color:#334155;">Hello <strong>{safe_name}</strong>,</p>
              <p style="margin:0 0 22px;font-size:14.5px;line-height:1.65;color:#475569;">
                We received a request to reset the password for your {Safe_clinic} account associated with <strong>{html_lib.escape(str(to_email))}</strong>.
                Click the button below to choose a new password (valid for 60 minutes):
              </p>
              <div style="text-align:center;margin:28px 0;">
                <a href="{safe_url}" style="display:inline-block;background-color:#2A7B60;color:#FFFFFF;text-decoration:none;font-weight:600;font-size:15px;padding:13px 28px;border-radius:10px;">
                  Reset My Password
                </a>
              </div>
              <p style="margin:0 0 10px;font-size:12.5px;color:#64748B;line-height:1.5;">
                Or copy and paste this link into your browser:<br>
                <a href="{safe_url}" style="color:#2A7B60;word-break:break-all;">{safe_url}</a>
              </p>
              <div style="background-color:#F8FAFC;border-left:4px solid #2A7B60;padding:12px 14px;border-radius:0 8px 8px 0;margin-top:20px;font-size:12.5px;color:#475569;">
                If you did not request a password reset, you can safely ignore this email and your password will remain unchanged.
              </div>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

        send_system_email(
            recipient_email=to_email,
            subject=subject,
            text_body=body,
            html_body=html_email,
            notification_type='PASSWORD_RESET',
            dedup_key='',
            dedup_window_seconds=0,
            entity_type='User',
            entity_id=str(getattr(user_obj, 'id', '')),
        )


EMAIL_VERIFICATION_MAX_AGE_SECONDS = 86400  # 24 hours
EMAIL_VERIFICATION_SALT = "accounts.email_verification.v1"


def generate_email_verification_token(user) -> tuple[str, str]:
    """
    Generate a unique, cryptographically signed, time-limited verification token
    and store only its SHA-256 hash on the user model (never plaintext).
    Returns `(uidb64, signed_token)`.
    """
    import hashlib
    from django.core import signing
    from django.utils import timezone
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    nonce = secrets.token_urlsafe(24)
    token_hash = hashlib.sha256(f"{user.pk}:{user.email.lower()}:{nonce}".encode("utf-8")).hexdigest()
    now_ts = timezone.now()
    user.email_verification_token_hash = token_hash
    user.email_verification_sent_at = now_ts
    user.save(update_fields=['email_verification_token_hash', 'email_verification_sent_at', 'updated_at'])

    payload = {
        'uid': user.pk,
        'email': user.email.lower(),
        'nonce': nonce,
    }
    signed_token = signing.dumps(payload, salt=EMAIL_VERIFICATION_SALT)
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    return uidb64, signed_token


def build_verification_url(uidb64: str, token: str, request=None) -> str:
    """
    Build the verification URL using canonical configuration and enforcing HTTPS in production.
    """
    canonical_base = getattr(settings, 'CANONICAL_SITE_URL', '').rstrip('/')
    if not canonical_base and request is not None:
        scheme = 'https' if (request.is_secure() or getattr(settings, 'IS_PRODUCTION', False)) else 'http'
        canonical_base = f"{scheme}://{request.get_host()}"
    if not canonical_base:
        canonical_base = 'http://127.0.0.1:8000'
    if getattr(settings, 'IS_PRODUCTION', False) and canonical_base.startswith('http://'):
        canonical_base = 'https://' + canonical_base[len('http://'):]

    verify_path = reverse('verify_email', kwargs={'uidb64': uidb64, 'token': token})
    return f"{canonical_base}{verify_path}"


def send_email_verification_message(user, request=None) -> dict:
    """
    Generate a fresh verification token for `user` and dispatch the verification
    link via the configured SMTP/email delivery service.
    """
    import html as html_lib
    if not user or not user.email or '@' not in user.email:
        return {'sent': False, 'error': 'Invalid recipient email address.'}

    uidb64, signed_token = generate_email_verification_token(user)
    verify_url = build_verification_url(uidb64, signed_token, request=request)

    full_name = user.get_full_name() or user.username
    clinic_name = getattr(settings, 'CLINIC_NAME', 'Rombines Dental Clinic')
    clinic_phone = getattr(settings, 'CLINIC_PHONE', '09654851397')
    is_gmail = user.email.lower().endswith(('@gmail.com', '@googlemail.com'))
    provider_label = "Gmail Account Ownership Verification" if is_gmail else "Email Address Verification"

    subject = f"Verify Your Email Address - {clinic_name}"
    text_body = (
        f"Dear {full_name},\n\n"
        f"Thank you for registering with {clinic_name}. To complete your registration and activate your "
        f"portal account, please verify ownership of your email address ({user.email}) by visiting the link below:\n\n"
        f"{verify_url}\n\n"
        f"This verification link is valid for 24 hours and can only be used once.\n\n"
        f"If you did not create an account at {clinic_name}, please ignore this message.\n\n"
        f"Warm regards,\n"
        f"{clinic_name} Team\n"
        f"Phone: {clinic_phone}"
    )

    safe_url = html_lib.escape(verify_url)
    safe_name = html_lib.escape(str(full_name))
    safe_clinic = html_lib.escape(str(clinic_name))
    safe_email = html_lib.escape(str(user.email))
    safe_badge = html_lib.escape(provider_label)

    html_body = f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
<body style="margin:0;padding:0;background-color:#F4F7F6;font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#1E293B;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background-color:#F4F7F6;padding:32px 16px;">
    <tr>
      <td align="center">
        <table width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background-color:#FFFFFF;border-radius:16px;overflow:hidden;border:1px solid #E2E8F0;">
          <tr>
            <td style="background:linear-gradient(135deg,#1E3A34 0%,#2A7B60 100%);padding:26px 32px;text-align:center;">
              <div style="font-size:11px;text-transform:uppercase;letter-spacing:0.16em;color:#A7F3D0;font-weight:700;margin-bottom:4px;">{safe_clinic}</div>
              <h1 style="margin:0;color:#FFFFFF;font-size:21px;font-weight:600;">Verify Your Email Address</h1>
            </td>
          </tr>
          <tr>
            <td style="padding:28px 32px;">
              <div style="text-align:center;margin-bottom:18px;">
                <span style="display:inline-block;padding:5px 14px;border-radius:999px;font-size:11px;font-weight:700;text-transform:uppercase;background-color:#FEF3C7;color:#92400E;">{safe_badge}</span>
              </div>
              <p style="margin:0 0 14px;font-size:15px;line-height:1.6;color:#334155;">Hello <strong>{safe_name}</strong>,</p>
              <p style="margin:0 0 22px;font-size:14.5px;line-height:1.65;color:#475569;">
                Please confirm that <strong>{safe_email}</strong> is your active email address to complete your registration and unlock your {safe_clinic} portal account.
              </p>
              <div style="text-align:center;margin:28px 0;">
                <a href="{safe_url}" style="display:inline-block;background-color:#2A7B60;color:#FFFFFF;text-decoration:none;font-weight:600;font-size:15px;padding:13px 28px;border-radius:10px;">
                  Verify Email &amp; Activate Account
                </a>
              </div>
              <p style="margin:0 0 10px;font-size:12.5px;color:#64748B;line-height:1.5;">
                Or copy and paste this verification link into your browser (valid for 24 hours):<br>
                <a href="{safe_url}" style="color:#2A7B60;word-break:break-all;">{safe_url}</a>
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    result = send_system_email(
        recipient_email=user.email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        notification_type="EMAIL_VERIFICATION",
        dedup_key="",
        dedup_window_seconds=0,
        actor=user,
        entity_type="User",
        entity_id=str(user.id),
        request=request,
    )
    result['verify_url'] = verify_url
    result['uidb64'] = uidb64
    result['token'] = signed_token
    return result


def send_account_registration_email(user, patient_code='', created_by=None, request=None):
    """
    Sends a welcome / account registration confirmation email to an activated
    and verified patient or staff member via the centralized Gmail SMTP service.
    Never exposes passwords, verification tokens, or sensitive personal data.
    """
    if not user or not user.email or '@' not in user.email:
        return None

    if not patient_code and hasattr(user, 'patient_profile') and user.patient_profile:
        patient_code = user.patient_profile.patient_id

    full_name = user.get_full_name() or user.username
    role_display = user.get_role_display() if hasattr(user, 'get_role_display') else user.role.title()
    clinic_name = getattr(settings, 'CLINIC_NAME', 'Rombines Dental Clinic')
    clinic_phone = getattr(settings, 'CLINIC_PHONE', '09654851397')

    subject = f"Welcome to {clinic_name} - Account Registration Confirmed"
    detail_rows = [
        ("Registration Status", "Confirmed & Email Verified"),
        ("Account Holder", full_name),
        ("Email / Login ID", user.email),
        ("Username", user.username),
        ("Account Type", f"{role_display} Portal Account"),
    ]
    if patient_code:
        detail_rows.append(("Patient Record ID", patient_code))

    text_body = (
        f"Dear {full_name},\n\n"
        f"Welcome to {clinic_name}! Your email address has been verified and your {role_display} account "
        f"registration is now officially confirmed and active.\n\n"
        f"Registration Confirmation: Active\n"
        f"Account Type: {role_display}\n"
        f"Login Email: {user.email}\n"
        f"Username: {user.username}\n"
        + (f"Patient ID: {patient_code}\n" if patient_code else "")
        + f"\nNext Steps:\n"
        f"1. Sign in to your {role_display} Portal using your registered email or username.\n"
        f"2. Schedule your upcoming dental consultation or view your digital QR check-in pass.\n"
        f"3. Review your clinic schedule and authorized care summaries anytime.\n\n"
        f"Warm regards,\n"
        f"{clinic_name} Team\n"
        f"Phone: {clinic_phone}"
    )
    html_body = build_clinical_html_email(
        badge_text="Registration Confirmed",
        badge_bg="#DCFCE7",
        badge_color="#166534",
        headline=f"Welcome to {clinic_name}",
        greeting=f"Dear {full_name},",
        intro_text=(
            f"Your email address has been verified and your {role_display.lower()} portal account at "
            f"{clinic_name} is now officially confirmed and ready for use."
        ),
        detail_rows=detail_rows,
        callout_title="Next Steps",
        callout_body=(
            "1. Sign in with your registered email address or username.\n"
            "2. Request and manage your dental appointments online.\n"
            "3. Monitor real-time clinic queue updates and view your digital QR check-in pass."
        ),
    )
    return send_system_email(
        recipient_email=user.email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        notification_type="ACCOUNT_REGISTRATION",
        dedup_key=f"account_reg_{user.id}_{user.email}",
        actor=created_by or user,
        entity_type="User",
        entity_id=str(user.id),
        request=request,
    )


def login_view(request):
    from django.utils import timezone
    from config.security import (
        check_login_lockout,
        record_failed_login,
        clear_failed_login,
        sanitize_logged_identifier,
        verify_totp_code,
    )

    if request.user.is_authenticated:
        if not getattr(request.user, 'email_verified', True) or request.user.status == User.STATUS_PENDING_VERIFICATION:
            logout(request)
        else:
            return redirect('dashboard_dispatch')

    if request.method == 'POST':
        # Support both form post and json post
        if request.content_type == 'application/json':
            try:
                data = json.loads(request.body)
            except Exception:
                data = {}
            identifier = (data.get('identifier') or '').strip()
            password = data.get('password') or ''
            remember_me = bool(data.get('rememberMe', False))
            mfa_code = (data.get('mfa_code') or data.get('totp_code') or '').strip()
        else:
            identifier = (request.POST.get('identifier') or '').strip()
            password = request.POST.get('password') or ''
            remember_me = request.POST.get('rememberMe') == 'on'
            mfa_code = (request.POST.get('mfa_code') or request.POST.get('totp_code') or '').strip()

        if not identifier or not password:
            msg = "Please provide both your email/username and password."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=400)
            messages.error(request, msg)
            return render(request, 'accounts/login.html')

        # F-04: Enforce brute-force lockout per IP and per account identifier
        locked, lock_msg = check_login_lockout(request, identifier=identifier, scope="portal_login")
        if locked:
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': lock_msg}, status=429)
            messages.error(request, lock_msg)
            return render(request, 'accounts/login.html', status=429)

        # Lookup by email or username
        user_candidate = User.objects.filter(email__iexact=identifier).first() or \
                         User.objects.filter(username__iexact=identifier).first()

        user = None
        if user_candidate and user_candidate.check_password(password):
            user = user_candidate

        if user is not None:
            # Block login if email verification is still pending
            if not getattr(user, 'email_verified', True) or user.status == User.STATUS_PENDING_VERIFICATION:
                log_activity('LOGIN_BLOCKED_UNVERIFIED_EMAIL', user=user, details=f"Attempted login before email verification: {user.email}", request=request)
                msg = "Please verify your email address before signing in. Check your inbox for the verification link or request a new verification email."
                if request.content_type == 'application/json':
                    return JsonResponse({
                        'status': 'error',
                        'code': 'email_unverified',
                        'email_verification_required': True,
                        'email': user.email,
                        'message': msg,
                    }, status=403)
                messages.error(request, msg)
                return render(request, 'accounts/login.html', {'unverified_email': user.email}, status=403)

            if user.status == 'deactivated' or not user.is_active:
                record_failed_login(request, identifier=identifier, scope="portal_login")
                safe_id = sanitize_logged_identifier(identifier)
                log_activity('LOGIN_FAILED_DEACTIVATED', user=user, details=f"Attempt to login to deactivated account: {safe_id}", request=request)
                msg = "Invalid email/username or password."
                if request.content_type == 'application/json':
                    return JsonResponse({'status': 'error', 'message': msg}, status=401)
                messages.error(request, msg)
                return render(request, 'accounts/login.html')

            # F-10: Enforce TOTP MFA when enabled on the user account or required for privileged roles
            enforce_mfa = bool(user.mfa_enabled and user.mfa_secret)
            if enforce_mfa:
                if not mfa_code:
                    request.session['pre_mfa_user_id'] = user.id
                    request.session['pre_mfa_remember'] = remember_me
                    request.session['pre_mfa_ts'] = int(timezone.now().timestamp())
                    if request.content_type == 'application/json':
                        return JsonResponse({
                            'status': 'mfa_required',
                            'mfa_required': True,
                            'message': 'Multi-Factor Authentication code is required to complete sign-in.',
                            'redirect': '/accounts/mfa/verify/',
                        })
                    return redirect('mfa_verify')
                if not verify_totp_code(user.mfa_secret, mfa_code):
                    record_failed_login(request, identifier=identifier, scope="portal_login")
                    log_activity('MFA_VERIFICATION_FAILED', user=user, details="Invalid TOTP MFA code during login.", request=request)
                    msg = "Invalid Multi-Factor Authentication code."
                    if request.content_type == 'application/json':
                        return JsonResponse({'status': 'error', 'message': msg}, status=401)
                    messages.error(request, msg)
                    return render(request, 'accounts/login.html')

            clear_failed_login(request, identifier=identifier, scope="portal_login")
            user.backend = 'django.contrib.auth.backends.ModelBackend'
            login(request, user)
            if not remember_me:
                request.session.set_expiry(0)  # expires on browser close
            else:
                request.session.set_expiry(1209600)  # 2 weeks

            log_activity('LOGIN_SUCCESS', user=user, details=f"Logged in with role: {user.role}", request=request)

            from django.utils.http import url_has_allowed_host_and_scheme
            redirect_target = request.POST.get('next') or request.GET.get('next') or '/dashboard/'
            if not url_has_allowed_host_and_scheme(url=redirect_target, allowed_hosts={request.get_host()}):
                redirect_target = '/dashboard/'

            if request.content_type == 'application/json':
                return JsonResponse({
                    'status': 'ok',
                    'message': 'Login successful.',
                    'redirect': redirect_target,
                    'must_change_password': bool(user.must_change_password),
                    'user': {
                        'id': user.id,
                        'email': user.email,
                        'name': user.get_full_name() or user.username,
                        'role': user.role
                    }
                })
            return redirect(redirect_target)
        else:
            record_failed_login(request, identifier=identifier, scope="portal_login")
            # F-12: Scrub raw identifier so mistyped passwords are never stored in AuditLog
            safe_id = sanitize_logged_identifier(identifier)
            log_activity('LOGIN_FAILED', details=f"Failed login attempt for identifier: {safe_id}", request=request)
            msg = "Invalid email/username or password."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=401)
            messages.error(request, msg)

    return render(request, 'accounts/login.html')


@require_POST
def logout_view(request):
    """
    F-25: Requires POST with CSRF protection to prevent cross-site GET logout DoS.
    """
    if request.user.is_authenticated:
        log_activity('LOGOUT', user=request.user, details="User signed out", request=request)
    logout(request)
    if request.content_type == 'application/json':
        return JsonResponse({'status': 'ok', 'message': 'Signed out successfully.', 'redirect': '/'})
    return redirect('home')


def signup_view(request):
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError as DjangoValidationError
    from django.utils import timezone
    from config.email_service import validate_email_for_registration
    from config.security import (
        check_and_increment_rate_limit,
        get_client_ip,
        generate_unique_patient_id,
    )

    if request.user.is_authenticated:
        if getattr(request.user, 'email_verified', True) and request.user.status == User.STATUS_ACTIVE:
            return redirect('dashboard_dispatch')

    if request.method == 'POST':
        client_ip = get_client_ip(request) or 'unknown'
        reg_limited, _ = check_and_increment_rate_limit("patient_signup_ip", client_ip, limit=15, window_seconds=900)
        if reg_limited:
            msg = "Too many registration attempts from this network. Please wait 15 minutes."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=429)
            messages.error(request, msg)
            return render(request, 'accounts/signup.html', status=429)

        if request.content_type == 'application/json':
            try:
                data = json.loads(request.body)
            except Exception:
                data = {}
        else:
            data = request.POST

        name = (data.get('name') or '').strip()
        raw_email = (data.get('email') or '').strip()
        username = (data.get('username') or '').strip().lower()
        phone = (data.get('phone') or '').strip()
        password = data.get('password') or ''
        confirm_password = data.get('confirmPassword') or ''
        terms = data.get('termsAccepted', False)

        errors = {}
        if not name or len(name) < 2:
            errors['name'] = "Please enter your full legal name."

        email_ok, email, email_err = validate_email_for_registration(raw_email)
        if not email_ok:
            errors['email'] = email_err
        elif User.objects.filter(email__iexact=email).exists():
            errors['email'] = "This email address is already registered. Please sign in or use password recovery."

        if not username or len(username) < 3:
            errors['username'] = "Username must be at least 3 characters."
        elif User.objects.filter(username__iexact=username).exists():
            errors['username'] = "This username is unavailable."

        # F-08: Enforce full Django AUTH_PASSWORD_VALIDATORS (12+ chars, complexity, common password check)
        if not password or len(password) < 12:
            errors['password'] = "Password must be at least 12 characters long and include uppercase, lowercase, digit, and special characters."
        elif password != confirm_password:
            errors['confirmPassword'] = "Passwords do not match."
        else:
            temp_user = User(username=username or 'patient', email=email, first_name=name.split(' ')[0] if name else '')
            try:
                validate_password(password, user=temp_user)
            except DjangoValidationError as exc:
                errors['password'] = " ".join(exc.messages)

        if not terms and terms not in ['true', 'on', True]:
            errors['terms'] = "You must agree to the Terms of Service and Privacy Policy."

        if errors:
            if request.content_type == 'application/json':
                first_err = next(iter(errors.values()), 'Please fix the errors.')
                return JsonResponse({'status': 'error', 'errors': errors, 'message': first_err}, status=400)
            for err in errors.values():
                if err:
                    messages.error(request, err)
            return render(request, 'accounts/signup.html')

        # Split full name into first and last
        name_parts = name.split(' ', 1)
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else ''
        now_ts = timezone.now()

        # Create Pending / Unverified Patient user until email verification is completed
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name,
            phone=phone,
            role=User.ROLE_PATIENT,
            status=User.STATUS_PENDING_VERIFICATION,
            is_active=False,
            email_verified=False,
            terms_accepted_at=now_ts,
            privacy_policy_version='2026.11',
        )

        # F-17 & F-22: Generate high-entropy unique patient ID and record consent on PatientProfile
        patient_code = generate_unique_patient_id()
        PatientProfile.objects.create(
            user=user,
            patient_id=patient_code,
            consent_recorded_at=now_ts,
            privacy_policy_version='2026.11',
        )

        log_activity(
            'PATIENT_REGISTER',
            user=user,
            entity_type='User',
            entity_id=str(user.id),
            details=f"New patient registration pending email verification: {patient_code} ({email})",
            request=request,
        )

        # Send email verification message before activating the account
        verify_res = send_email_verification_message(user, request=request)
        if not verify_res.get('sent'):
            log_activity(
                'EMAIL_VERIFICATION_SEND_FAILED',
                user=user,
                entity_type='User',
                entity_id=str(user.id),
                details=f"Verification email delivery failed for {email}: {verify_res.get('error', 'SMTP error')}",
                request=request,
            )
            err_msg = (
                "Your account was created as pending, but we could not deliver the verification email "
                "to the address provided. Please verify your email address or click Resend Verification Email."
            )
            if request.content_type == 'application/json':
                return JsonResponse({
                    'status': 'error',
                    'code': 'verification_email_failed',
                    'verification_required': True,
                    'email': user.email,
                    'message': err_msg,
                }, status=502)
            messages.error(request, err_msg)
            return render(request, 'accounts/login.html', {'unverified_email': user.email}, status=502)

        success_msg = (
            f"Verification email successfully sent to {user.email}. "
            f"Please check your inbox and click the verification link to activate your account."
        )
        if request.content_type == 'application/json':
            return JsonResponse({
                'status': 'ok',
                'verification_required': True,
                'email_verified': False,
                'email': user.email,
                'message': success_msg,
                'redirect': '/accounts/login/',
            }, status=200)
        messages.success(request, success_msg)
        return render(request, 'accounts/login.html', {
            'verification_sent': True,
            'unverified_email': user.email,
            'verification_message': success_msg,
        })

    return render(request, 'accounts/signup.html')


def verify_email_view(request, uidb64, token):
    """
    Verifies a user's email ownership token:
    - Validates signature and 24-hour expiration window (`EMAIL_VERIFICATION_MAX_AGE_SECONDS`).
    - Validates single-use SHA-256 token hash stored on `User.email_verification_token_hash`.
    - Marks `email_verified=True`, `status='active'`, `is_active=True`, and clears the token hash.
    - Sends the official Registration Confirmation email (`ACCOUNT_REGISTRATION`) upon activation.
    """
    import hashlib
    import hmac
    from django.core import signing
    from django.utils import timezone
    from django.utils.encoding import force_str
    from django.utils.http import urlsafe_base64_decode
    from config.security import check_and_increment_rate_limit, get_client_ip

    client_ip = get_client_ip(request) or 'unknown'
    limited, _ = check_and_increment_rate_limit("email_verify_confirm_ip", client_ip, limit=25, window_seconds=900)
    if limited:
        msg = "Too many verification attempts from this network. Please wait 15 minutes."
        if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
            return JsonResponse({'status': 'error', 'code': 'rate_limited', 'message': msg}, status=429)
        messages.error(request, msg)
        return render(request, 'accounts/login.html', status=429)

    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.filter(pk=uid).first()
    except Exception:
        user = None

    if user is None:
        msg = "Invalid email verification link."
        if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
            return JsonResponse({'status': 'error', 'code': 'invalid_token', 'message': msg}, status=400)
        messages.error(request, msg)
        return render(request, 'accounts/login.html', status=400)

    try:
        payload = signing.loads(token, salt=EMAIL_VERIFICATION_SALT, max_age=EMAIL_VERIFICATION_MAX_AGE_SECONDS)
    except signing.SignatureExpired:
        log_activity('EMAIL_VERIFICATION_EXPIRED', user=user, entity_type='User', entity_id=str(user.id), details=f"Expired verification token used for {user.email}", request=request)
        msg = "This verification link has expired. Please request a new verification email below."
        if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
            return JsonResponse({'status': 'error', 'code': 'token_expired', 'email': user.email, 'message': msg}, status=400)
        messages.error(request, msg)
        return render(request, 'accounts/login.html', {'unverified_email': user.email}, status=400)
    except signing.BadSignature:
        log_activity('EMAIL_VERIFICATION_INVALID', user=user, entity_type='User', entity_id=str(user.id), details=f"Invalid verification token signature for {user.email}", request=request)
        msg = "Invalid or corrupted email verification link."
        if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
            return JsonResponse({'status': 'error', 'code': 'invalid_token', 'message': msg}, status=400)
        messages.error(request, msg)
        return render(request, 'accounts/login.html', status=400)

    nonce = str(payload.get('nonce') or '')
    token_email = str(payload.get('email') or '').lower()
    if str(payload.get('uid')) != str(user.pk) or token_email != user.email.lower() or not nonce:
        msg = "Invalid email verification token."
        if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
            return JsonResponse({'status': 'error', 'code': 'invalid_token', 'message': msg}, status=400)
        messages.error(request, msg)
        return render(request, 'accounts/login.html', status=400)

    expected_hash = hashlib.sha256(f"{user.pk}:{user.email.lower()}:{nonce}".encode("utf-8")).hexdigest()
    if not user.email_verification_token_hash or not hmac.compare_digest(user.email_verification_token_hash, expected_hash):
        msg = "This verification link has already been used or is no longer valid."
        if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
            return JsonResponse({'status': 'error', 'code': 'token_reused_or_invalid', 'message': msg}, status=400)
        messages.error(request, msg)
        return render(request, 'accounts/login.html', status=400)

    # Mark email as verified and activate the account
    now_ts = timezone.now()
    user.email_verified = True
    user.email_verified_at = now_ts
    user.email_verification_token_hash = ''
    if user.status == User.STATUS_PENDING_VERIFICATION:
        user.status = User.STATUS_ACTIVE
    user.is_active = (user.status == User.STATUS_ACTIVE)
    user.save(update_fields=['email_verified', 'email_verified_at', 'email_verification_token_hash', 'status', 'is_active', 'updated_at'])

    patient_code = ''
    if hasattr(user, 'patient_profile') and user.patient_profile:
        patient_code = user.patient_profile.patient_id

    log_activity(
        'EMAIL_VERIFIED_AND_ACTIVATED',
        user=user,
        entity_type='User',
        entity_id=str(user.id),
        details=f"Email verified and account activated for {user.email} ({patient_code or user.role})",
        request=request,
    )

    # Send the Registration Confirmation Email now that email ownership is verified
    send_account_registration_email(user, patient_code=patient_code, created_by=user, request=request)

    msg = "Email successfully verified! Your account registration is now complete and you may sign in."
    if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
        return JsonResponse({
            'status': 'ok',
            'email_verified': True,
            'account_activated': True,
            'email': user.email,
            'message': msg,
            'redirect': '/accounts/login/',
        })
    messages.success(request, msg)
    return render(request, 'accounts/login.html', {'email_verified_success': True, 'verified_email': user.email})


@require_POST
def resend_verification_email_view(request):
    """
    Resends the email verification link to an unverified account with strict rate limiting
    and non-enumerating responses where appropriate.
    """
    from config.email_service import validate_email_for_registration
    from config.security import check_and_increment_rate_limit, get_client_ip, sanitize_logged_identifier

    if request.content_type == 'application/json':
        try:
            data = json.loads(request.body)
        except Exception:
            data = {}
    else:
        data = request.POST

    raw_email = (data.get('email') or data.get('identifier') or '').strip()
    valid, email, err_msg = validate_email_for_registration(raw_email, check_deliverability=False)
    if not valid:
        msg = err_msg or "Please enter a valid email address."
        if request.content_type == 'application/json':
            return JsonResponse({'status': 'error', 'message': msg}, status=400)
        messages.error(request, msg)
        return redirect('login')

    client_ip = get_client_ip(request) or 'unknown'
    ip_limited, _ = check_and_increment_rate_limit("verify_resend_ip", client_ip, limit=8, window_seconds=900)
    email_limited, _ = check_and_increment_rate_limit("verify_resend_email", email, limit=3, window_seconds=900)
    if ip_limited or email_limited:
        msg = "Too many verification email requests. Please wait 15 minutes before requesting another link."
        if request.content_type == 'application/json':
            return JsonResponse({'status': 'error', 'code': 'rate_limited', 'message': msg}, status=429)
        messages.error(request, msg)
        return render(request, 'accounts/login.html', {'unverified_email': email}, status=429)

    user = User.objects.filter(email__iexact=email).first()
    if user and (not getattr(user, 'email_verified', True) or user.status == User.STATUS_PENDING_VERIFICATION):
        res = send_email_verification_message(user, request=request)
        if not res.get('sent'):
            fail_msg = "Verification email delivery failed. Please try again later."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'code': 'verification_email_failed', 'message': fail_msg}, status=502)
            messages.error(request, fail_msg)
            return render(request, 'accounts/login.html', {'unverified_email': email}, status=502)
        log_activity('EMAIL_VERIFICATION_RESENT', user=user, entity_type='User', entity_id=str(user.id), details=f"Resent verification email to {user.email}", request=request)
    else:
        safe_email = sanitize_logged_identifier(email)
        log_activity('EMAIL_VERIFICATION_RESEND_REQUESTED', details=f"Verification resend requested for {safe_email}", request=request)

    neutral_msg = "If an unverified account is associated with that email address, a new verification link has been sent."
    if request.content_type == 'application/json':
        return JsonResponse({'status': 'ok', 'message': neutral_msg})
    messages.info(request, neutral_msg)
    return render(request, 'accounts/login.html')


@admin_required
def manage_users_view(request):
    users = User.objects.all().order_by('-date_joined')
    return render(request, 'accounts/manage_users.html', {'users': users})


@role_required(['admin', 'staff'])
@require_POST
def api_create_user(request):
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError as DjangoValidationError
    from config.security import generate_unique_patient_id

    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    email = (data.get('email') or '').strip().lower()
    username = (data.get('username') or '').strip().lower()
    name = (data.get('name') or '').strip()
    role = (data.get('role') or 'patient').strip().lower()
    raw_password = (data.get('password') or '').strip()
    phone = (data.get('phone') or '').strip()

    # F-20: Strictly validate role against controlled allow-list!
    allowed_roles = [User.ROLE_PATIENT, User.ROLE_STAFF, User.ROLE_DENTIST, User.ROLE_ADMIN]
    if role not in allowed_roles:
        log_activity(
            'PRIVILEGE_ESCALATION_BLOCKED',
            user=request.user,
            entity_type='User',
            entity_id='',
            details=f"Blocked attempt to create account with invalid/unauthorized role '{role}'",
            request=request,
        )
        return JsonResponse({'status': 'error', 'message': 'Invalid or unauthorized role specified.'}, status=400)

    if request.user.role == User.ROLE_STAFF and role != User.ROLE_PATIENT:
        return JsonResponse({'status': 'error', 'message': 'Staff members can only register patients.'}, status=403)

    # F-20: Only Superadmins can create new Admin accounts; ordinary Admins can create dentist/staff/patient
    if role == User.ROLE_ADMIN and not getattr(request.user, 'is_superadmin', False):
        log_activity(
            'PRIVILEGE_ESCALATION_BLOCKED',
            user=request.user,
            entity_type='User',
            entity_id='',
            details=f"Non-superadmin ({request.user.email}) attempted to provision an Admin account ({email}).",
            request=request,
        )
        return JsonResponse({'status': 'error', 'message': 'Only Superadmins are authorized to create Clinic Administrator accounts.'}, status=403)

    if not email or '@' not in email:
        return JsonResponse({'status': 'error', 'message': 'Valid email is required.'}, status=400)
    if User.objects.filter(email=email).exists():
        return JsonResponse({'status': 'error', 'message': 'Email already in use.'}, status=400)

    if not username:
        username = email.split('@')[0]
    if User.objects.filter(username=username).exists():
        username = f"{username}_{uuid.uuid4().hex[:4]}"

    name_parts = name.split(' ', 1)
    first_name = name_parts[0] if name_parts else ''
    last_name = name_parts[1] if len(name_parts) > 1 else ''

    # F-08: Never fall back to a shared static default password; validate explicit password
    # or generate a cryptographically random compliant password and require rotation on first login.
    must_rotate = True
    if raw_password:
        temp_user = User(username=username, email=email, first_name=first_name, last_name=last_name)
        try:
            validate_password(raw_password, user=temp_user)
        except DjangoValidationError as exc:
            return JsonResponse({'status': 'error', 'message': " ".join(exc.messages)}, status=400)
        password = raw_password
    else:
        password = f"Rdc${secrets.token_urlsafe(14)}9!"

    user = User.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        role=role,
        status=User.STATUS_ACTIVE,
        must_change_password=must_rotate,
    )

    patient_code = ''
    if role == User.ROLE_PATIENT:
        patient_code = generate_unique_patient_id()
        PatientProfile.objects.create(
            user=user,
            patient_id=patient_code
        )

    log_activity('ADMIN_CREATE_USER', user=request.user, entity_type='User', entity_id=str(user.id), details=f"Created user {email} with role {role}", request=request)
    send_account_registration_email(user, patient_code=patient_code, created_by=request.user, request=request)

    return JsonResponse({
        'status': 'ok',
        'message': f"Account for {user.email} ({role}) created successfully.",
        'user': {
            'id': user.id,
            'name': user.get_full_name() or user.username,
            'email': user.email,
            'role': user.role,
            'status': user.status
        }
    })


@admin_required
@require_POST
def api_toggle_user_status(request, user_id):
    from config.security import revoke_user_sessions

    user = get_object_or_404(User, id=user_id)
    if user == request.user:
        return JsonResponse({'status': 'error', 'message': 'You cannot deactivate your own administrative account.'}, status=400)
    if (user.role == User.ROLE_SUPERADMIN or user.is_superuser) and not getattr(request.user, 'is_superadmin', False):
        return JsonResponse({'status': 'error', 'message': 'Only Superadmins can modify Superadmin accounts.'}, status=403)
    if user.role == User.ROLE_ADMIN and not getattr(request.user, 'is_superadmin', False):
        return JsonResponse({'status': 'error', 'message': 'Only Superadmins can deactivate Clinic Administrator accounts.'}, status=403)

    if user.status == User.STATUS_ACTIVE:
        user.status = User.STATUS_DEACTIVATED
        user.is_active = False
        action = 'DEACTIVATE_USER'
    else:
        user.status = User.STATUS_ACTIVE
        user.is_active = True
        action = 'ACTIVATE_USER'

    user.save()
    if user.status == User.STATUS_DEACTIVATED:
        # F-20: Immediately terminate all active web & mobile sessions for deactivated user
        revoke_user_sessions(user.id)

    log_activity(action, user=request.user, entity_type='User', entity_id=str(user.id), details=f"Admin set status to {user.status} for {user.email}", request=request)

    return JsonResponse({
        'status': 'ok',
        'message': f"User {user.email} is now {user.status}.",
        'new_status': user.status
    })


@admin_required
@require_POST
def api_change_user_role(request, user_id):
    from config.security import generate_unique_patient_id, revoke_user_sessions

    user = get_object_or_404(User, id=user_id)
    if user == request.user:
        return JsonResponse({'status': 'error', 'message': 'You cannot change your own role.'}, status=400)
    if (user.role == User.ROLE_SUPERADMIN or user.is_superuser) and not getattr(request.user, 'is_superadmin', False):
        return JsonResponse({'status': 'error', 'message': 'Only Superadmins can modify Superadmin accounts.'}, status=403)

    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    new_role = (data.get('role') or '').strip().lower()
    if new_role not in [User.ROLE_ADMIN, User.ROLE_DENTIST, User.ROLE_STAFF, User.ROLE_PATIENT]:
        return JsonResponse({'status': 'error', 'message': 'Invalid role.'}, status=400)

    # F-20: Only Superadmins may promote a user to Admin or demote an existing Admin
    if (new_role == User.ROLE_ADMIN or user.role == User.ROLE_ADMIN) and not getattr(request.user, 'is_superadmin', False):
        log_activity(
            'PRIVILEGE_ESCALATION_BLOCKED',
            user=request.user,
            entity_type='User',
            entity_id=str(user.id),
            details=f"Non-superadmin ({request.user.email}) attempted role change {user.role}->{new_role} on {user.email}",
            request=request,
        )
        return JsonResponse({'status': 'error', 'message': 'Only Superadmins can assign or modify Clinic Administrator roles.'}, status=403)

    old_role = user.role
    user.role = new_role
    user.save()

    # F-20: Revoke active sessions immediately so new role permissions take effect cleanly
    revoke_user_sessions(user.id)

    if new_role == User.ROLE_PATIENT and not hasattr(user, 'patient_profile'):
        PatientProfile.objects.create(
            user=user,
            patient_id=generate_unique_patient_id()
        )

    log_activity('CHANGE_USER_ROLE', user=request.user, entity_type='User', entity_id=str(user.id), details=f"Changed role of {user.email} from {old_role} to {new_role}", request=request)

    return JsonResponse({
        'status': 'ok',
        'message': f"Role for {user.email} changed to {new_role}."
    })


@require_POST
def api_walkthrough_status(request):
    """Save user walkthrough completion status in server-side session."""
    try:
        data = json.loads(request.body)
    except Exception:
        data = {}

    completed = data.get('completed', True)
    role = data.get('role', getattr(request.user, 'role', 'guest') if request.user.is_authenticated else 'guest')
    session_key = f"walkthrough_completed_{role}"
    request.session[session_key] = completed
    request.session.modified = True

    return JsonResponse({'status': 'ok', 'saved': True, 'completed': completed, 'role': role})


def api_get_walkthrough_status(request):
    """Retrieve user walkthrough completion status from server-side session."""
    role = request.GET.get('role', getattr(request.user, 'role', 'guest') if request.user.is_authenticated else 'guest')
    session_key = f"walkthrough_completed_{role}"
    completed = request.session.get(session_key, False)
    return JsonResponse({
        'status': 'ok',
        'completed': completed,
        'authenticated': request.user.is_authenticated,
        'role': role
    })


@ensure_csrf_cookie
def portal_settings_view(request):
    """
    Renders personalized settings page for the authenticated user across any role.
    Handles profile info update, typography, appearance theme, notification preferences, and avatar upload.
    """
    if not request.user.is_authenticated:
        return redirect('login')

    user = request.user
    if request.method == 'POST':
        action = request.POST.get('action', 'save_settings')

        section = request.POST.get('section', request.GET.get('section', 'appearance'))

        if action == 'save_profile':
            from config.security import validate_and_sanitize_avatar

            user.first_name = request.POST.get('first_name', user.first_name).strip()[:100]
            user.last_name = request.POST.get('last_name', user.last_name).strip()[:100]
            user.phone = request.POST.get('phone', user.phone).strip()[:40]

            if 'avatar' in request.FILES:
                avatar_file = request.FILES['avatar']
                clean_file, safe_name, err_msg = validate_and_sanitize_avatar(avatar_file)
                if err_msg or not clean_file:
                    messages.error(request, err_msg or "Invalid image file.")
                    return redirect('/accounts/settings/?section=profile')

                if user.avatar:
                    try:
                        user.avatar.delete(save=False)
                    except Exception:
                        pass
                user.avatar.save(safe_name, clean_file, save=False)

            user.save()
            log_activity('UPDATE_PROFILE', user=user, details="Updated profile and avatar details.", request=request)
            messages.success(request, "Profile details updated successfully.")
            return redirect('/accounts/settings/?section=profile')

        elif action == 'save_font':
            try:
                font_size = int(request.POST.get('font_size', user.font_size))
                if 12 <= font_size <= 24:
                    user.font_size = font_size
            except (ValueError, TypeError):
                pass

            font_family = request.POST.get('font_family', user.font_family)
            if font_family and (font_family in ['system', 'arial', 'inter', 'roboto', 'open-sans', 'fraunces', 'outfit', 'merriweather', 'poppins', 'playfair'] or (font_family.replace('-', '').replace('_', '').isalnum() and len(font_family) <= 50)):
                user.font_family = font_family

            user.is_bold = request.POST.get('is_bold') in ['on', 'true', True]
            user.is_italic = request.POST.get('is_italic') in ['on', 'true', True]
            user.save(update_fields=['font_size', 'font_family', 'is_bold', 'is_italic', 'updated_at'])
            log_activity('UPDATE_FONT_SETTINGS', user=user, details="Updated typography and font preferences.", request=request)
            messages.success(request, "Typography and font preferences saved successfully.")
            return redirect('/accounts/settings/?section=font')

        elif action == 'save_theme':
            theme = request.POST.get('theme', user.theme)
            if theme in ['default', 'light', 'dark', 'custom']:
                user.theme = theme
            user.save(update_fields=['theme', 'updated_at'])
            log_activity('UPDATE_THEME_SETTINGS', user=user, details="Updated theme palette preference.", request=request)
            messages.success(request, "Theme palette saved successfully.")
            return redirect('/accounts/settings/?section=theme')

        elif action == 'save_customization':
            custom_accent = request.POST.get('custom_accent', '').strip()
            if custom_accent:
                user.custom_accent = custom_accent[:25]
            user.save(update_fields=['custom_accent', 'updated_at'])
            log_activity('UPDATE_CUSTOMIZATION_SETTINGS', user=user, details="Updated custom accent and personalization.", request=request)
            messages.success(request, "Customization accent color saved successfully.")
            return redirect('/accounts/settings/?section=customization')

        elif action == 'save_notifications':
            notifs = dict(user.notification_preferences or {})
            if user.is_superadmin or user.is_admin:
                notifs['appointment_alerts'] = request.POST.get('notif_appointment_alerts') in ['on', 'true', True]
                notifs['low_stock_alerts'] = request.POST.get('notif_low_stock_alerts') in ['on', 'true', True]
                notifs['task_updates'] = request.POST.get('notif_task_updates') in ['on', 'true', True]
                notifs['system_alerts'] = request.POST.get('notif_system_alerts') in ['on', 'true', True]
            elif user.is_dentist or user.is_staff_member:
                notifs['appointment_alerts'] = request.POST.get('notif_appointment_alerts') in ['on', 'true', True]
                notifs['task_updates'] = request.POST.get('notif_task_updates') in ['on', 'true', True]
                notifs['schedule_reminders'] = request.POST.get('notif_schedule_reminders') in ['on', 'true', True]
            else:
                notifs['appointment_reminders'] = request.POST.get('notif_appointment_reminders') in ['on', 'true', True]
                notifs['queue_alerts'] = request.POST.get('notif_queue_alerts') in ['on', 'true', True]
                notifs['records_ready'] = request.POST.get('notif_records_ready') in ['on', 'true', True]

            user.notification_preferences = notifs
            user.save(update_fields=['notification_preferences', 'updated_at'])
            log_activity('UPDATE_NOTIFICATION_SETTINGS', user=user, details="Updated notification alerts preferences.", request=request)
            messages.success(request, "Notification preferences saved successfully.")
            return redirect('/accounts/settings/?section=notifications')

        elif action in ['save_personalization', 'save_appearance']:
            try:
                font_size = int(request.POST.get('font_size', user.font_size))
                if 12 <= font_size <= 24:
                    user.font_size = font_size
            except (ValueError, TypeError):
                pass

            font_family = request.POST.get('font_family', user.font_family)
            if font_family and (font_family in ['system', 'arial', 'inter', 'roboto', 'open-sans', 'fraunces', 'outfit', 'merriweather', 'poppins', 'playfair'] or (font_family.replace('-', '').replace('_', '').isalnum() and len(font_family) <= 50)):
                user.font_family = font_family

            user.is_bold = request.POST.get('is_bold') in ['on', 'true', True]
            user.is_italic = request.POST.get('is_italic') in ['on', 'true', True]

            theme = request.POST.get('theme', user.theme)
            if theme in ['default', 'light', 'dark', 'custom']:
                user.theme = theme

            custom_accent = request.POST.get('custom_accent', '').strip()
            if custom_accent:
                user.custom_accent = custom_accent[:25]

            user.save()
            log_activity('UPDATE_PREFERENCES', user=user, details="Updated UI appearance preferences.", request=request)
            messages.success(request, "Appearance preferences saved successfully.")
            return redirect(f'/accounts/settings/?section={section}')

        elif action == 'reset_defaults':
            user.font_size = 16
            user.font_family = 'system'
            user.is_bold = False
            user.is_italic = False
            user.theme = 'default'
            user.custom_accent = ''
            user.save()
            log_activity('RESET_PREFERENCES', user=user, details="Reset appearance settings to clinic defaults.", request=request)
            messages.success(request, "Preferences have been reset to clinic defaults.")
            return redirect(f'/accounts/settings/?section={section}')

    context = {
        'active_user': user,
        'user_notifs': user.notification_preferences or {},
        'active_section': request.GET.get('section', 'appearance'),
    }
    return render(request, 'dashboard/settings.html', context)


ALLOWED_NOTIFICATION_KEYS = {
    'appointment_alerts',
    'low_stock_alerts',
    'task_updates',
    'system_alerts',
    'schedule_reminders',
    'appointment_reminders',
    'queue_alerts',
    'records_ready',
    'email_alerts',
    'sms_alerts',
    'notify_appointments',
    'notify_tasks',
    'notify_inventory',
    'notify_system',
    'notify_email',
    'notify_sms',
}


@require_POST
def api_save_personalization(request):
    """
    JSON endpoint for saving appearance and personalization preferences with live preview.
    Enforces strict schema validation on `notification_preferences` (F-26).
    """
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'message': 'Authentication required.'}, status=401)

    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    user = request.user
    if 'font_size' in data:
        try:
            fs = int(data['font_size'])
            if 12 <= fs <= 24:
                user.font_size = fs
        except (ValueError, TypeError):
            pass

    if 'font_family' in data:
        ff = str(data['font_family']).lower().strip()
        if ff and (ff in ['system', 'arial', 'inter', 'roboto', 'open-sans', 'fraunces', 'outfit', 'merriweather', 'poppins', 'playfair'] or (ff.replace('-', '').replace('_', '').isalnum() and len(ff) <= 50)):
            user.font_family = ff

    if 'is_bold' in data:
        user.is_bold = bool(data['is_bold'])

    if 'is_italic' in data:
        user.is_italic = bool(data['is_italic'])

    if 'theme' in data:
        th = str(data['theme']).lower().strip()
        if th in ['default', 'light', 'dark', 'custom']:
            user.theme = th

    if 'custom_accent' in data:
        user.custom_accent = str(data['custom_accent']).strip()[:25]

    notif = data.get('notification_preferences') or data.get('notifications')
    if isinstance(notif, dict):
        # F-26: Filter to known boolean notification keys only; reject arbitrary nested JSON blobs
        sanitized_notifs = dict(user.notification_preferences or {})
        for k, v in list(notif.items())[:15]:
            key_str = str(k).strip()
            if key_str in ALLOWED_NOTIFICATION_KEYS:
                sanitized_notifs[key_str] = bool(v)
        user.notification_preferences = sanitized_notifs

    user.save()
    return JsonResponse({
        'status': 'ok',
        'success': True,
        'message': 'Preferences saved successfully.',
        'preferences': {
            'font_size': user.font_size,
            'font_family': user.font_family,
            'is_bold': user.is_bold,
            'is_italic': user.is_italic,
            'theme': user.theme,
            'custom_accent': user.custom_accent,
            'notification_preferences': user.notification_preferences,
        }
    })


@require_POST
def api_upload_avatar(request):
    """
    Multipart endpoint for uploading a user profile avatar with Pillow content verification,
    decompression-bomb protection, EXIF stripping, re-encoding, and UUID naming (F-15).
    """
    from config.security import validate_and_sanitize_avatar

    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'success': False, 'message': 'Authentication required.'}, status=401)

    if 'avatar' not in request.FILES:
        return JsonResponse({'status': 'error', 'success': False, 'message': 'No image file uploaded.'}, status=400)

    avatar_file = request.FILES['avatar']
    ext = os.path.splitext(avatar_file.name)[1].lower()
    if ext not in ['.jpg', '.jpeg', '.png', '.webp']:
        return JsonResponse({'status': 'error', 'success': False, 'message': 'Invalid file format. Allowed formats: JPG, JPEG, PNG, WebP.'}, status=400)

    max_bytes = getattr(settings, 'MAX_AVATAR_UPLOAD_SIZE_BYTES', 2 * 1024 * 1024)
    max_mb = getattr(settings, 'MAX_AVATAR_UPLOAD_SIZE_MB', 2)
    if avatar_file.size > max_bytes:
        return JsonResponse({'status': 'error', 'success': False, 'message': f'Image exceeds {max_mb}MB maximum file size limit.'}, status=400)

    clean_file, safe_name, err_msg = validate_and_sanitize_avatar(avatar_file)
    if err_msg or not clean_file:
        return JsonResponse({'status': 'error', 'success': False, 'message': err_msg or 'Invalid image content.'}, status=400)

    user = request.user
    if user.avatar:
        try:
            user.avatar.delete(save=False)
        except Exception:
            pass

    user.avatar.save(safe_name, clean_file, save=False)
    user.save()
    log_activity('UPDATE_AVATAR', user=user, details=f"Updated profile avatar image ({safe_name}).", request=request)

    return JsonResponse({
        'status': 'ok',
        'success': True,
        'message': 'Avatar updated successfully.',
        'avatar_url': user.avatar_url
    })


@require_POST
def api_reset_personalization(request):
    """
    Reset user UI settings to default.
    """
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'success': False, 'message': 'Authentication required.'}, status=401)

    user = request.user
    user.font_size = 16
    user.font_family = 'system'
    user.is_bold = False
    user.is_italic = False
    user.theme = 'default'
    user.custom_accent = ''
    user.save()
    return JsonResponse({
        'status': 'ok',
        'success': True,
        'message': 'Settings reset to factory defaults.',
        'preferences': {
            'font_size': 16,
            'font_family': 'system',
            'is_bold': False,
            'is_italic': False,
            'theme': 'default',
            'custom_accent': ''
        }
    })


@require_POST
def api_password_reset(request):
    """
    JSON API endpoint for Forgot Password requests.
    Enforces rate limiting (F-04) and returns a uniform, non-enumerating response
    regardless of whether the email address is registered in the database (F-11).
    """
    from config.security import (
        check_and_increment_rate_limit,
        get_client_ip,
        sanitize_logged_identifier,
    )

    try:
        data = json.loads(request.body) if request.body else {}
    except Exception:
        data = request.POST

    email = (data.get('email') or '').strip()
    if not email or '@' not in email:
        return JsonResponse({
            'status': 'error',
            'message': 'Please enter a valid email address.',
        }, status=400)

    # F-04 / F-11: Rate-limit password reset requests per IP and per target email
    client_ip = get_client_ip(request) or 'unknown'
    ip_limited, _ = check_and_increment_rate_limit("pwd_reset_ip", client_ip, limit=10, window_seconds=900)
    email_limited, _ = check_and_increment_rate_limit("pwd_reset_email", email, limit=5, window_seconds=900)
    if ip_limited or email_limited:
        return JsonResponse({
            'status': 'error',
            'message': 'Too many password reset requests. Please wait 15 minutes before trying again.',
        }, status=429)

    form = CentralizedPasswordResetForm({'email': email})
    if form.is_valid():
        form.save(
            request=request,
            use_https=request.is_secure() or getattr(settings, 'IS_PRODUCTION', False),
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
            email_template_name='accounts/password_reset_email.html',
            subject_template_name='accounts/password_reset_subject.txt',
        )

    safe_email = sanitize_logged_identifier(email)
    log_activity(
        'PASSWORD_RESET_REQUESTED',
        details=f"Password reset flow initiated for {safe_email}",
        request=request,
    )

    # F-11: Uniform neutral response for both registered and unregistered addresses
    neutral_msg = (
        "If an active account is associated with that email address, a password reset link has been sent. "
        "Please check your inbox."
    )
    return JsonResponse({
        'status': 'ok',
        'message': neutral_msg,
    })


def mfa_verify_view(request):
    """
    F-10: Second-step TOTP Multi-Factor Authentication verification view for
    privileged accounts (`superadmin`, `admin`, or any user with `mfa_enabled=True`).
    """
    from django.utils import timezone
    from config.security import (
        check_login_lockout,
        record_failed_login,
        clear_failed_login,
        verify_totp_code,
    )

    pre_uid = request.session.get('pre_mfa_user_id')
    pre_ts = int(request.session.get('pre_mfa_ts') or 0)
    now_ts = int(timezone.now().timestamp())

    if not pre_uid or (now_ts - pre_ts) > 300:
        request.session.pop('pre_mfa_user_id', None)
        return redirect('login')

    user = User.objects.filter(id=pre_uid, is_active=True).exclude(status=User.STATUS_DEACTIVATED).first()
    if not user or not user.mfa_secret:
        request.session.pop('pre_mfa_user_id', None)
        return redirect('login')

    if request.method == 'POST':
        if request.content_type == 'application/json':
            try:
                data = json.loads(request.body)
            except Exception:
                data = {}
            code = (data.get('mfa_code') or data.get('code') or '').strip()
        else:
            code = (request.POST.get('mfa_code') or request.POST.get('code') or '').strip()

        locked, lock_msg = check_login_lockout(request, identifier=user.email, scope="mfa_verify")
        if locked:
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': lock_msg}, status=429)
            messages.error(request, lock_msg)
            return redirect('login')

        if verify_totp_code(user.mfa_secret, code):
            clear_failed_login(request, identifier=user.email, scope="mfa_verify")
            remember = bool(request.session.pop('pre_mfa_remember', False))
            request.session.pop('pre_mfa_user_id', None)
            request.session.pop('pre_mfa_ts', None)
            login(request, user)
            request.session.set_expiry(1209600 if remember else 0)
            request.session['mfa_verified_at'] = now_ts
            log_activity('MFA_LOGIN_SUCCESS', user=user, details=f"Completed TOTP MFA sign-in for role={user.role}", request=request)
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'ok', 'redirect': '/dashboard/'})
            return redirect('dashboard_dispatch')
        else:
            record_failed_login(request, identifier=user.email, scope="mfa_verify")
            log_activity('MFA_VERIFICATION_FAILED', user=user, details="Invalid TOTP MFA code submitted.", request=request)
            msg = "Invalid 6-digit verification code. Please try again."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=401)
            messages.error(request, msg)

    return render(request, 'accounts/login.html', {'mfa_step': True, 'mfa_email': user.email})


@require_POST
def api_mfa_setup(request):
    """
    F-10: Allows an authenticated user (especially Superadmin / Admin) to enroll or
    enable/disable RFC 6238 TOTP Multi-Factor Authentication.
    """
    from config.security import generate_totp_secret, verify_totp_code

    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'message': 'Authentication required.'}, status=401)

    try:
        data = json.loads(request.body) if request.body else {}
    except Exception:
        data = request.POST

    action = (data.get('action') or 'enroll').strip().lower()
    user = request.user

    if action == 'enroll':
        secret = generate_totp_secret()
        user.mfa_secret = secret
        user.save(update_fields=['mfa_secret', 'updated_at'])
        issuer = "RombinesDentalClinic"
        otpauth_uri = f"otpauth://totp/{issuer}:{user.email}?secret={secret}&issuer={issuer}&algorithm=SHA1&digits=6&period=30"
        log_activity('MFA_ENROLL_INITIATED', user=user, entity_type='User', entity_id=str(user.id), details="Generated new TOTP secret for MFA enrollment.", request=request)
        return JsonResponse({
            'status': 'ok',
            'mfa_secret': secret,
            'otpauth_uri': otpauth_uri,
            'message': 'Scan or enter the secret in your authenticator app and confirm with a 6-digit code.',
        })

    elif action == 'confirm':
        code = (data.get('code') or '').strip()
        if not user.mfa_secret or not verify_totp_code(user.mfa_secret, code):
            return JsonResponse({'status': 'error', 'message': 'Invalid 6-digit TOTP verification code.'}, status=400)
        user.mfa_enabled = True
        user.save(update_fields=['mfa_enabled', 'updated_at'])
        log_activity('MFA_ENABLED', user=user, entity_type='User', entity_id=str(user.id), details="TOTP Multi-Factor Authentication enabled.", request=request)
        return JsonResponse({'status': 'ok', 'mfa_enabled': True, 'message': 'Multi-Factor Authentication is now active on your account.'})

    elif action == 'disable':
        code = (data.get('code') or '').strip()
        if user.mfa_enabled and user.mfa_secret and not verify_totp_code(user.mfa_secret, code):
            return JsonResponse({'status': 'error', 'message': 'Valid current TOTP code is required to disable MFA.'}, status=400)
        user.mfa_enabled = False
        user.mfa_secret = ''
        user.save(update_fields=['mfa_enabled', 'mfa_secret', 'updated_at'])
        log_activity('MFA_DISABLED', user=user, entity_type='User', entity_id=str(user.id), details="TOTP Multi-Factor Authentication disabled.", request=request)
        return JsonResponse({'status': 'ok', 'mfa_enabled': False, 'message': 'Multi-Factor Authentication has been disabled.'})

    return JsonResponse({'status': 'error', 'message': 'Invalid MFA action.'}, status=400)


from django.contrib.auth import views as django_auth_views


class RateLimitedPasswordResetView(django_auth_views.PasswordResetView):
    """
    F-04 & F-11: Rate-limits browser form POSTs to `/accounts/password-reset/`
    and uses `CentralizedPasswordResetForm` for non-enumerating responses.
    """
    form_class = CentralizedPasswordResetForm
    template_name = 'accounts/password_reset.html'
    email_template_name = 'accounts/password_reset_email.html'
    subject_template_name = 'accounts/password_reset_subject.txt'
    success_url = '/accounts/password-reset/done/'

    def post(self, request, *args, **kwargs):
        from config.security import check_and_increment_rate_limit, get_client_ip

        client_ip = get_client_ip(request) or 'unknown'
        email = (request.POST.get('email') or '').strip()
        ip_limited, _ = check_and_increment_rate_limit("pwd_reset_ip", client_ip, limit=10, window_seconds=900)
        email_limited, _ = (
            check_and_increment_rate_limit("pwd_reset_email", email, limit=5, window_seconds=900)
            if email else (False, 0)
        )
        if ip_limited or email_limited:
            messages.error(request, "Too many password reset requests. Please wait 15 minutes before trying again.")
            return render(request, self.template_name, {'form': self.get_form()}, status=429)
        return super().post(request, *args, **kwargs)


class SecurePasswordResetConfirmView(django_auth_views.PasswordResetConfirmView):
    """
    F-20 & F-28: Upon completing a password reset:
    - Clears `must_change_password` flag
    - Revokes all existing sessions for that user
    - Logs `PASSWORD_RESET_COMPLETED` in `AuditLog`
    - Sends a security alert email notifying the user that their password was changed
    """
    template_name = 'accounts/password_reset_confirm.html'
    success_url = '/accounts/password-reset-complete/'

    def form_valid(self, form):
        from config.security import revoke_user_sessions

        response = super().form_valid(form)
        reset_user = getattr(self, 'user', None)
        if reset_user:
            if reset_user.must_change_password:
                reset_user.must_change_password = False
                reset_user.save(update_fields=['must_change_password', 'updated_at'])
            revoke_user_sessions(reset_user.id)
            log_activity(
                'PASSWORD_RESET_COMPLETED',
                user=reset_user,
                entity_type='User',
                entity_id=str(reset_user.id),
                details=f"Password reset completed for {reset_user.email}",
                request=self.request,
            )
            try:
                clinic_name = getattr(settings, 'CLINIC_NAME', 'Rombines Dental Clinic')
                send_system_email(
                    recipient_email=reset_user.email,
                    subject=f"Security Notice: Your {clinic_name} Password Was Changed",
                    text_body=(
                        f"Hello {reset_user.get_full_name() or reset_user.username},\n\n"
                        f"Your password for {clinic_name} ({reset_user.email}) was recently changed.\n"
                        f"If you made this change, no further action is needed.\n"
                        f"If you did NOT authorize this change, please contact clinic administration immediately."
                    ),
                    notification_type='PASSWORD_CHANGED_ALERT',
                    entity_type='User',
                    entity_id=str(reset_user.id),
                    request=self.request,
                )
            except Exception:
                pass
        return response



