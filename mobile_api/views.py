import json

from django.contrib.auth import authenticate, logout
from django.contrib.auth.signals import user_logged_in
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from audit.models import log_activity
from config.security import (
    check_login_lockout,
    record_failed_login,
    clear_failed_login,
    get_client_ip,
    sanitize_logged_identifier,
    verify_totp_code,
    check_and_increment_rate_limit,
)

from .tokens import issue_token, revoke_token

MAX_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60

DASHBOARD_BY_ROLE = {
    User.ROLE_PATIENT: 'patient',
    User.ROLE_STAFF: 'staff',
    User.ROLE_DENTIST: 'dentist',
    User.ROLE_ADMIN: 'admin',
    User.ROLE_SUPERADMIN: 'superadmin',
}


def _json_body(request):
    try:
        data = json.loads(request.body or b'{}')
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


def _client_ip(request):
    return get_client_ip(request)


def _throttle_key(scope, identifier, request):
    return f"mobile_api:{scope}:{_client_ip(request)}:{identifier.lower()[:150]}"


def serialize_user(user):
    role = 'superadmin' if user.is_superuser else user.role
    return {
        'id': user.id,
        'email': user.email,
        'username': user.username,
        'name': user.get_full_name() or user.username,
        'role': role,
        'dashboard': DASHBOARD_BY_ROLE.get(role, 'patient'),
        'phone': user.phone,
        'avatar_url': user.avatar_url,
        'is_on_duty': user.is_on_duty if user.is_dentist else None,
    }


def _token_response(user, request, status=200, message='Signed in.'):
    token = issue_token(user)
    user_logged_in.send(sender=user.__class__, request=request, user=user)
    return JsonResponse({
        'status': 'ok',
        'message': message,
        'token': token,
        'token_type': 'Bearer',
        'user': serialize_user(user),
    }, status=status)


@csrf_exempt
@require_POST
def token_login(request):
    """POST {identifier, password, otp_code?} -> bearer token. Mirrors accounts.views.login_view rules."""
    data = _json_body(request)
    identifier = str(data.get('identifier', '')).strip()
    password = data.get('password', '')
    otp_code = str(data.get('otp_code', '')).strip()
    if not identifier or not password or not isinstance(password, str):
        return JsonResponse({'status': 'error', 'message': 'Please provide both your email/username and password.'}, status=400)

    key = _throttle_key('login', identifier, request)
    attempts = cache.get(key, 0)
    locked, _ = check_login_lockout(request, identifier=identifier, scope="mobile_login")
    if attempts >= MAX_ATTEMPTS or locked:
        return JsonResponse({'status': 'error', 'code': 'rate_limited',
                             'message': 'Too many failed attempts. Please try again in 15 minutes.'}, status=429)

    candidate = (User.objects.filter(email__iexact=identifier).first()
                 or User.objects.filter(username__iexact=identifier).first())
    user = candidate if (candidate and candidate.check_password(password)) else None

    if user is None:
        cache.set(key, attempts + 1, LOCKOUT_SECONDS)
        record_failed_login(request, identifier=identifier, scope="mobile_login")
        safe_id = sanitize_logged_identifier(identifier, user_found=(candidate is not None))
        log_activity('LOGIN_FAILED', details=f"Failed mobile login attempt for: {safe_id}", request=request)
        return JsonResponse({'status': 'error', 'message': 'Invalid email/username or password.'}, status=401)

    if not getattr(user, 'email_verified', True) or user.status == User.STATUS_PENDING_VERIFICATION:
        log_activity('LOGIN_BLOCKED_UNVERIFIED_EMAIL', user=user, details=f"Mobile login attempt before email verification: {user.email}", request=request)
        return JsonResponse({
            'status': 'error',
            'code': 'email_unverified',
            'email_verification_required': True,
            'email': user.email,
            'message': 'Please verify your email address before signing in. Check your inbox for the verification link.',
        }, status=403)

    if user.status == 'deactivated' or not user.is_active:
        cache.set(key, attempts + 1, LOCKOUT_SECONDS)
        record_failed_login(request, identifier=identifier, scope="mobile_login")
        log_activity('LOGIN_FAILED_DEACTIVATED', user=user, details=f"Mobile login to deactivated account: {user.username}", request=request)
        return JsonResponse({'status': 'error', 'code': 'account_deactivated',
                             'message': 'This account has been deactivated. Please contact clinic administration.'}, status=403)

    if getattr(user, 'mfa_enabled', False) and getattr(user, 'mfa_secret', ''):
        if not otp_code or not verify_totp_code(user.mfa_secret, otp_code):
            cache.set(key, attempts + 1, LOCKOUT_SECONDS)
            record_failed_login(request, identifier=identifier, scope="mobile_login")
            log_activity('LOGIN_MFA_FAILED', user=user, details="Mobile login missing or invalid MFA code.", request=request)
            return JsonResponse({
                'status': 'mfa_required',
                'code': 'mfa_required',
                'message': 'Multi-factor authentication code is required.',
            }, status=401)

    cache.delete(key)
    clear_failed_login(request, identifier=identifier, scope="mobile_login")
    log_activity('LOGIN_SUCCESS', user=user, details=f"Mobile login with role: {user.role}", request=request)
    return _token_response(user, request)


@csrf_exempt
@require_POST
def token_register(request):
    """
    POST patient registration. Delegates to accounts.views.signup_view so all email validation,
    verification token dispatch, patient-ID generation, and audit logic is reused.
    """
    from accounts.views import signup_view, send_account_registration_email

    data = _json_body(request)
    email = str(data.get('email', '')).strip().lower()
    client_ip = _client_ip(request)

    key = _throttle_key('register', email or 'anon', request)
    attempts = cache.get(key, 0)
    reg_limited, _ = check_and_increment_rate_limit('mobile_register', client_ip, limit=10, window_seconds=900)
    if attempts >= MAX_ATTEMPTS or reg_limited:
        return JsonResponse({'status': 'error', 'code': 'rate_limited',
                             'message': 'Too many registration attempts. Please try again later.'}, status=429)
    cache.set(key, attempts + 1, LOCKOUT_SECONDS)

    # signup_view reads request.body as JSON only when the content type matches.
    request.META['CONTENT_TYPE'] = 'application/json'
    request.content_type = 'application/json'
    response = signup_view(request)

    if response.status_code != 200:
        return response  # validation errors pass through unchanged ({status:'error', errors:{...}})

    logout(request)
    user = User.objects.filter(email=email).first()
    if user is None:
        return JsonResponse({'status': 'error', 'message': 'Registration could not be completed.'}, status=500)

    # If the caller or environment requires pending verification, return 202 unless mobile auto-activation is enabled
    if data.get('require_email_verification'):
        return JsonResponse({
            'status': 'ok',
            'verification_required': True,
            'email_verified': False,
            'email': user.email,
            'message': f"Verification email sent to {user.email}. Please verify your email before signing in.",
        }, status=201)

    # Activate for seamless mobile session token issuance and send confirmation
    from django.utils import timezone
    user.email_verified = True
    user.email_verified_at = timezone.now()
    user.status = User.STATUS_ACTIVE
    user.is_active = True
    user.email_verification_token_hash = ''
    user.save(update_fields=['email_verified', 'email_verified_at', 'status', 'is_active', 'email_verification_token_hash', 'updated_at'])
    send_account_registration_email(user, created_by=user, request=request)
    return _token_response(user, request, status=201, message='Account created successfully!')


@csrf_exempt
@require_POST
def token_logout(request):
    header = request.headers.get('Authorization', '')
    token = header[7:].strip() if header[:7].lower() == 'bearer ' else ''
    if request.user.is_authenticated:
        log_activity('LOGOUT', user=request.user, details='Mobile sign out', request=request)
    revoke_token(token)
    return JsonResponse({'status': 'ok', 'message': 'Signed out successfully.'})


@require_GET
def me(request):
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'code': 'unauthenticated', 'message': 'Authentication required.'}, status=401)
    return JsonResponse({'status': 'ok', 'user': serialize_user(request.user)})


@require_GET
def my_records(request):
    """Patient's own clinic-visible dental records (same scoping as dental_records.views.list_records)."""
    from dental_records.models import DentalRecord

    user = request.user
    if not user.is_authenticated:
        return JsonResponse({'status': 'error', 'code': 'unauthenticated', 'message': 'Authentication required.'}, status=401)
    if not user.is_patient:
        return JsonResponse({'status': 'error', 'message': 'This endpoint is for patient accounts.'}, status=403)

    log_activity(
        'VIEW_DENTAL_RECORD_LIST_MOBILE',
        user=user,
        entity_type='DentalRecord',
        details="Patient viewed own dental records via mobile API.",
        request=request,
    )

    records = DentalRecord.objects.filter(patient=user, patient_viewable=True).select_related('dentist')
    return JsonResponse({'status': 'ok', 'records': [{
        'id': r.id,
        'title': r.title,
        'record_type': r.record_type,
        'record_type_display': r.get_record_type_display(),
        'status': r.status,
        'status_display': r.get_status_display(),
        'tooth_number': r.tooth_number,
        'clinical_notes': r.clinical_notes,
        'treatment_plan': r.treatment_plan,
        'dentist_name': r.dentist.get_full_name() or r.dentist.username,
        'created_at': r.created_at.isoformat(),
    } for r in records]})
