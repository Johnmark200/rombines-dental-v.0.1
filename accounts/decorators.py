from functools import wraps
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.http import HttpResponseForbidden, JsonResponse


def role_required(allowed_roles):
    """
    Decorator that strictly enforces server-side role-based access control.
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')

            if request.user.status == 'deactivated' or not request.user.is_active:
                if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
                    return JsonResponse({'status': 'error', 'message': 'Account is deactivated.'}, status=403)
                return HttpResponseForbidden("Access Denied: Your account has been deactivated. Please contact clinic administration.")

            if not getattr(request.user, 'email_verified', True) or request.user.status == 'pending_verification':
                if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
                    return JsonResponse({
                        'status': 'error',
                        'code': 'email_unverified',
                        'message': 'Please verify your email address before accessing the portal.',
                    }, status=403)
                return HttpResponseForbidden("Access Denied: Please verify your email address using the verification link sent to your inbox before accessing portal features.")

            if request.user.role in allowed_roles:
                return view_func(request, *args, **kwargs)

            # F-10: Least-privilege separation — superusers may access superadmin/admin
            # governance views, but cannot automatically impersonate patient-only or
            # dentist-only portals unless explicitly permitted.
            if request.user.is_superuser and ('superadmin' in allowed_roles or 'admin' in allowed_roles):
                return view_func(request, *args, **kwargs)

            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': 'Permission denied for your role.'}, status=403)
            return HttpResponseForbidden("Access Denied: You do not have permission to access this resource.")

        return _wrapped_view
    return decorator


def superadmin_required(view_func):
    return role_required(['superadmin'])(view_func)


def admin_required(view_func):
    return role_required(['admin', 'superadmin'])(view_func)


def dentist_required(view_func):
    return role_required(['dentist', 'staff', 'admin'])(view_func)


def staff_required(view_func):
    return role_required(['staff', 'dentist', 'admin'])(view_func)


def clinical_ops_required(view_func):
    return role_required(['dentist', 'staff', 'admin'])(view_func)


def patient_required(view_func):
    return role_required(['patient'])(view_func)
