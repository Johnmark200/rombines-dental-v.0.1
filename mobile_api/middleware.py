"""
Middleware enabling the PWA / Capacitor client to use the EXISTING Django views.

* ``CorsMiddleware``  - allow-list based CORS (no credentials/cookies are ever allowed).
* ``BearerTokenMiddleware`` - authenticates ``Authorization: Bearer <token>``.

A "token" is simply the key of a regular Django server-side session. That keeps
a single source of truth: tokens expire with SESSION_COOKIE_AGE, are revoked by
deleting the session (logout), and become invalid when the user's password
changes (Django's session auth hash check) or the account is deactivated.

CSRF is skipped ONLY for requests carrying a valid bearer token: browsers do not
attach Authorization headers automatically, so CSRF does not apply to them.
"""
from django.conf import settings
from django.contrib.auth import get_user
from django.http import HttpResponse, JsonResponse
from django.utils.cache import patch_vary_headers

from .tokens import get_session_for_token

ALLOWED_HEADERS = 'Authorization, Content-Type, Accept, X-Requested-With'
ALLOWED_METHODS = 'GET, POST, PUT, PATCH, DELETE, OPTIONS'


class CorsMiddleware:
    """Minimal allow-list CORS. Must be the FIRST middleware."""

    def __init__(self, get_response):
        self.get_response = get_response

    def _origin_allowed(self, origin):
        return bool(origin) and origin in getattr(settings, 'CORS_ALLOWED_ORIGINS', [])

    def __call__(self, request):
        origin = request.headers.get('Origin')
        allowed = self._origin_allowed(origin)

        if allowed and request.method == 'OPTIONS' and 'Access-Control-Request-Method' in request.headers:
            response = HttpResponse(status=204)
        else:
            response = self.get_response(request)

        if allowed:
            response['Access-Control-Allow-Origin'] = origin
            response['Access-Control-Allow-Headers'] = ALLOWED_HEADERS
            response['Access-Control-Allow-Methods'] = ALLOWED_METHODS
            response['Access-Control-Max-Age'] = '600'
            # Never advertise Allow-Credentials: the app authenticates via bearer token.
        patch_vary_headers(response, ['Origin'])
        return response


class BearerTokenMiddleware:
    """Place AFTER AuthenticationMiddleware."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        header = request.headers.get('Authorization', '')
        if header[:7].lower() == 'bearer ':
            token = header[7:].strip()
            session = get_session_for_token(token)
            if session is None:
                return JsonResponse(
                    {'status': 'error', 'code': 'invalid_token',
                     'message': 'Your session has expired. Please sign in again.'},
                    status=401,
                )
            request.session = session
            user = get_user(request)
            if not user.is_authenticated:
                return JsonResponse(
                    {'status': 'error', 'code': 'invalid_token',
                     'message': 'Your session has expired. Please sign in again.'},
                    status=401,
                )
            if getattr(user, 'status', 'active') == 'deactivated' or not user.is_active:
                return JsonResponse(
                    {'status': 'error', 'code': 'account_deactivated',
                     'message': 'This account has been deactivated.'},
                    status=403,
                )
            if not getattr(user, 'email_verified', True) or getattr(user, 'status', 'active') == 'pending_verification':
                return JsonResponse(
                    {'status': 'error', 'code': 'email_unverified',
                     'message': 'Please verify your email address before accessing the portal.'},
                    status=403,
                )
            request.user = user
            request._dont_enforce_csrf_checks = True
            request.auth_via_bearer = True
        return self.get_response(request)
