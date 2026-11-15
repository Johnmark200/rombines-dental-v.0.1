import json

from django.contrib.auth import authenticate, logout
from django.contrib.auth.signals import user_logged_in
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from audit.models import log_activity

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
    return request.META.get('REMOTE_ADDR', '')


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
    """POST {identifier, password} -> bearer token. Mirrors accounts.views.login_view rules."""
    data = _json_body(request)
    identifier = str(data.get('identifier', '')).strip()
    password = data.get('password', '')
    if not identifier or not password or not isinstance(password, str):
        return JsonResponse({'status': 'error', 'message': 'Please provide both your email/username and password.'}, status=400)

    key = _throttle_key('login', identifier, request)
    attempts = cache.get(key, 0)
    if attempts >= MAX_ATTEMPTS:
        return JsonResponse({'status': 'error', 'code': 'rate_limited',
                             'message': 'Too many failed attempts. Please try again in 15 minutes.'}, status=429)

    candidate = (User.objects.filter(email__iexact=identifier).first()
                 or User.objects.filter(username__iexact=identifier).first())
    user = authenticate(request, username=candidate.email, password=password) if candidate else None

    if user is None:
        cache.set(key, attempts + 1, LOCKOUT_SECONDS)
        log_activity('LOGIN_FAILED', details=f"Failed mobile login attempt for: {identifier}", request=request)
        return JsonResponse({'status': 'error', 'message': 'Invalid email/username or password.'}, status=401)

    if user.status == 'deactivated' or not user.is_active:
        log_activity('LOGIN_FAILED_DEACTIVATED', user=user, details=f"Mobile login to deactivated account: {identifier}", request=request)
        return JsonResponse({'status': 'error', 'code': 'account_deactivated',
                             'message': 'This account has been deactivated. Please contact clinic administration.'}, status=403)

    cache.delete(key)
    log_activity('LOGIN_SUCCESS', user=user, details=f"Mobile login with role: {user.role}", request=request)
    return _token_response(user, request)


@csrf_exempt
@require_POST
def token_register(request):
    """
    POST patient registration. Delegates to the existing accounts.views.signup_view so all
    validation, patient-ID generation, audit and welcome e-mail logic is reused, then issues a token.
    """
    from accounts.views import signup_view

    data = _json_body(request)
    email = str(data.get('email', '')).strip().lower()

    key = _throttle_key('register', email or 'anon', request)
    attempts = cache.get(key, 0)
    if attempts >= MAX_ATTEMPTS:
        return JsonResponse({'status': 'error', 'code': 'rate_limited',
                             'message': 'Too many registration attempts. Please try again later.'}, status=429)
    cache.set(key, attempts + 1, LOCKOUT_SECONDS)

    # signup_view reads request.body as JSON only when the content type matches.
    request.META['CONTENT_TYPE'] = 'application/json'
    request.content_type = 'application/json'
    response = signup_view(request)

    if response.status_code != 200:
        return response  # validation errors pass through unchanged ({status:'error', errors:{...}})

    # signup_view called login() on a cookie session; discard it, mobile clients use tokens only.
    logout(request)
    user = User.objects.filter(email=email).first()
    if user is None:
        return JsonResponse({'status': 'error', 'message': 'Registration could not be completed.'}, status=500)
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
