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
    Validates that the submitted email address exists in the User database
    before sending a password reset link, and routes the reset email through
    the centralized Gmail SMTP service (tracking delivery in NotificationLog
    without ever logging the reset token).
    """

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip()
        if not email:
            raise forms.ValidationError("Please enter your email address.")

        matching_users = User.objects.filter(email__iexact=email)
        if not matching_users.exists():
            raise forms.ValidationError(
                "This email account does not exist in our database. "
                "Please check the email address you entered or register a new account."
            )

        active_users = matching_users.filter(is_active=True).exclude(status=User.STATUS_DEACTIVATED)
        if not active_users.exists():
            raise forms.ValidationError(
                "This account has been deactivated. Please contact clinic administration."
            )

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
        subject = loader.render_to_string(subject_template_name, context)
        subject = "".join(subject.splitlines()).strip()
        body = loader.render_to_string(email_template_name, context)

        protocol = context.get('protocol', 'http')
        domain = context.get('domain', 'localhost:8000')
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
                Click the button below to choose a new password:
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


def send_account_registration_email(user, patient_code='', created_by=None, request=None):
    """
    Sends a welcome / account registration confirmation email to a newly
    registered patient or staff member via the centralized Gmail SMTP service.
    """
    if not user or not user.email or '@' not in user.email:
        return None

    full_name = user.get_full_name() or user.username
    role_display = user.get_role_display() if hasattr(user, 'get_role_display') else user.role.title()
    clinic_name = getattr(settings, 'CLINIC_NAME', 'Rombines Dental Clinic')
    clinic_phone = getattr(settings, 'CLINIC_PHONE', '09654851397')

    subject = f"Welcome to {clinic_name} - Account Registration Confirmed"
    detail_rows = [
        ("Account Holder", full_name),
        ("Email / Login ID", user.email),
        ("Username", user.username),
        ("Portal Role", role_display),
    ]
    if patient_code:
        detail_rows.append(("Patient Record ID", patient_code))

    text_body = (
        f"Dear {full_name},\n\n"
        f"Welcome to {clinic_name}! Your {role_display} account has been registered and activated.\n\n"
        f"Login Email: {user.email}\n"
        f"Username: {user.username}\n"
        + (f"Patient ID: {patient_code}\n" if patient_code else "")
        + f"\nYou can now sign in to book appointments, view your QR check-in pass, and access your clinical records.\n\n"
        f"Warm regards,\n"
        f"{clinic_name} Team\n"
        f"Phone: {clinic_phone}"
    )
    html_body = build_clinical_html_email(
        badge_text="Account Activated",
        badge_bg="#DCFCE7",
        badge_color="#166534",
        headline=f"Welcome to {clinic_name}",
        greeting=f"Dear {full_name},",
        intro_text=(
            f"Your {role_display.lower()} portal account at {clinic_name} has been successfully "
            f"created and is ready for use."
        ),
        detail_rows=detail_rows,
        callout_title="Getting Started",
        callout_body=(
            "Sign in with your registered email address or username to manage your appointments, "
            "view real-time clinic queue updates, and review your clinical records."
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
    if request.user.is_authenticated:
        return redirect('dashboard_dispatch')

    if request.method == 'POST':
        # Support both form post and json post
        if request.content_type == 'application/json':
            try:
                data = json.loads(request.body)
            except Exception:
                data = {}
            identifier = data.get('identifier', '').strip()
            password = data.get('password', '')
            remember_me = data.get('rememberMe', False)
        else:
            identifier = request.POST.get('identifier', '').strip()
            password = request.POST.get('password', '')
            remember_me = request.POST.get('rememberMe') == 'on'

        if not identifier or not password:
            msg = "Please provide both your email/username and password."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=400)
            messages.error(request, msg)
            return render(request, 'accounts/login.html')

        # Lookup by email or username
        user_candidate = User.objects.filter(email__iexact=identifier).first() or \
                         User.objects.filter(username__iexact=identifier).first()

        user = None
        if user_candidate:
            user = authenticate(request, username=user_candidate.email, password=password)

        if user is not None:
            if user.status == 'deactivated' or not user.is_active:
                log_activity('LOGIN_FAILED_DEACTIVATED', user=user, details=f"Attempt to login to deactivated account: {identifier}", request=request)
                msg = "This account has been deactivated. Please contact clinic administration."
                if request.content_type == 'application/json':
                    return JsonResponse({'status': 'error', 'message': msg}, status=403)
                messages.error(request, msg)
                return render(request, 'accounts/login.html')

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
                    'user': {
                        'id': user.id,
                        'email': user.email,
                        'name': user.get_full_name() or user.username,
                        'role': user.role
                    }
                })
            return redirect(redirect_target)
        else:
            log_activity('LOGIN_FAILED', details=f"Failed login attempt for: {identifier}", request=request)
            msg = "Invalid email/username or password."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=401)
            messages.error(request, msg)

    return render(request, 'accounts/login.html')


def logout_view(request):
    if request.user.is_authenticated:
        log_activity('LOGOUT', user=request.user, details="User signed out", request=request)
    logout(request)
    if request.content_type == 'application/json':
        return JsonResponse({'status': 'ok', 'message': 'Signed out successfully.', 'redirect': '/'})
    return redirect('home')


def signup_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard_dispatch')

    if request.method == 'POST':
        if request.content_type == 'application/json':
            try:
                data = json.loads(request.body)
            except Exception:
                data = {}
        else:
            data = request.POST

        name = data.get('name', '').strip()
        email = data.get('email', '').strip().lower()
        username = data.get('username', '').strip().lower()
        phone = data.get('phone', '').strip()
        password = data.get('password', '')
        confirm_password = data.get('confirmPassword', '')
        terms = data.get('termsAccepted', False)

        errors = {}
        if not name or len(name) < 2:
            errors['name'] = "Please enter your full legal name."
        if not email or '@' not in email:
            errors['email'] = "Please enter a valid email address."
        elif User.objects.filter(email=email).exists():
            errors['email'] = "An account with this email address is already registered. Please sign in instead."

        if not username or len(username) < 3:
            errors['username'] = "Username must be at least 3 characters."
        elif User.objects.filter(username=username).exists():
            errors['username'] = "This username is already taken."
        if not password or len(password) < 8:
            errors['password'] = "Password must be at least 8 characters long."
        elif password != confirm_password:
            errors['confirmPassword'] = "Passwords do not match."
        if not terms and terms not in ['true', 'on', True]:
            errors['terms'] = "You must agree to the Terms of Service and Privacy Policy."

        if errors:
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'errors': errors, 'message': 'Please fix the errors.'}, status=400)
            for err in errors.values():
                if err:
                    messages.error(request, err)
            return render(request, 'accounts/signup.html')

        # Split full name into first and last
        name_parts = name.split(' ', 1)
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else ''

        # Create Patient user
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name,
            phone=phone,
            role=User.ROLE_PATIENT,
            status=User.STATUS_ACTIVE
        )

        # Generate unique patient ID
        patient_code = f"RDC-{uuid.uuid4().hex[:6].upper()}"
        PatientProfile.objects.create(
            user=user,
            patient_id=patient_code
        )

        log_activity('PATIENT_REGISTER', user=user, entity_type='User', entity_id=str(user.id), details=f"New patient self-registration: {patient_code}", request=request)
        send_account_registration_email(user, patient_code=patient_code, created_by=user, request=request)

        # Log user in
        login(request, user)

        if request.content_type == 'application/json':
            return JsonResponse({
                'status': 'ok',
                'message': 'Account created successfully!',
                'redirect': '/dashboard/'
            })
        return redirect('dashboard_dispatch')

    return render(request, 'accounts/signup.html')


@admin_required
def manage_users_view(request):
    users = User.objects.all().order_by('-date_joined')
    return render(request, 'accounts/manage_users.html', {'users': users})


@role_required(['admin', 'staff'])
@require_POST
def api_create_user(request):
    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    email = data.get('email', '').strip().lower()
    username = data.get('username', '').strip().lower()
    name = data.get('name', '').strip()
    role = data.get('role', 'staff')
    password = (data.get('password') or '').strip() or getattr(settings, 'DEFAULT_NEW_USER_PASSWORD', '') or secrets.token_urlsafe(12)
    phone = data.get('phone', '').strip()

    if request.user.role == User.ROLE_STAFF and role != User.ROLE_PATIENT:
        return JsonResponse({'status': 'error', 'message': 'Staff members can only register patients.'}, status=403)

    if request.user.role == User.ROLE_ADMIN and role == User.ROLE_SUPERADMIN:
        return JsonResponse({'status': 'error', 'message': 'Clinic Admins cannot create Superadmin accounts.'}, status=403)

    if not email or '@' not in email:
        return JsonResponse({'status': 'error', 'message': 'Valid email is required.'}, status=400)
    if User.objects.filter(email=email).exists():
        return JsonResponse({'status': 'error', 'message': 'Email already in use.'}, status=400)

    if not username:
        username = email.split('@')[0]
    if User.objects.filter(username=username).exists():
        username = f"{username}_{uuid.uuid4().hex[:4]}"

    name_parts = name.split(' ', 1)
    user = User.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=name_parts[0],
        last_name=name_parts[1] if len(name_parts) > 1 else '',
        phone=phone,
        role=role,
        status=User.STATUS_ACTIVE
    )

    patient_code = ''
    if role == User.ROLE_PATIENT:
        patient_code = f"RDC-{uuid.uuid4().hex[:6].upper()}"
        PatientProfile.objects.create(
            user=user,
            patient_id=patient_code
        )

    log_activity('ADMIN_CREATE_USER', user=request.user, entity_type='User', entity_id=str(user.id), details=f"Admin created user {email} with role {role}", request=request)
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
    user = get_object_or_404(User, id=user_id)
    if user == request.user:
        return JsonResponse({'status': 'error', 'message': 'You cannot deactivate your own administrative account.'}, status=400)
    if user.role == User.ROLE_SUPERADMIN and request.user.role != User.ROLE_SUPERADMIN:
        return JsonResponse({'status': 'error', 'message': 'Only Superadmins can modify Superadmin accounts.'}, status=403)

    if user.status == User.STATUS_ACTIVE:
        user.status = User.STATUS_DEACTIVATED
        user.is_active = False
        action = 'DEACTIVATE_USER'
    else:
        user.status = User.STATUS_ACTIVE
        user.is_active = True
        action = 'ACTIVATE_USER'

    user.save()
    log_activity(action, user=request.user, entity_type='User', entity_id=str(user.id), details=f"Admin set status to {user.status} for {user.email}", request=request)

    return JsonResponse({
        'status': 'ok',
        'message': f"User {user.email} is now {user.status}.",
        'new_status': user.status
    })


@admin_required
@require_POST
def api_change_user_role(request, user_id):
    user = get_object_or_404(User, id=user_id)
    if user == request.user:
        return JsonResponse({'status': 'error', 'message': 'You cannot change your own role.'}, status=400)
    if user.role == User.ROLE_SUPERADMIN and request.user.role != User.ROLE_SUPERADMIN:
        return JsonResponse({'status': 'error', 'message': 'Only Superadmins can modify Superadmin accounts.'}, status=403)

    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    new_role = data.get('role')
    if new_role not in [User.ROLE_ADMIN, User.ROLE_DENTIST, User.ROLE_STAFF, User.ROLE_PATIENT]:
        return JsonResponse({'status': 'error', 'message': 'Invalid role.'}, status=400)
    if new_role == User.ROLE_SUPERADMIN and request.user.role != User.ROLE_SUPERADMIN:
        return JsonResponse({'status': 'error', 'message': 'Cannot promote user to Superadmin.'}, status=403)

    old_role = user.role
    user.role = new_role
    user.save()

    if new_role == User.ROLE_PATIENT and not hasattr(user, 'patient_profile'):
        PatientProfile.objects.create(
            user=user,
            patient_id=f"RDC-{uuid.uuid4().hex[:6].upper()}"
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
            user.first_name = request.POST.get('first_name', user.first_name).strip()
            user.last_name = request.POST.get('last_name', user.last_name).strip()
            user.phone = request.POST.get('phone', user.phone).strip()

            if 'avatar' in request.FILES:
                avatar_file = request.FILES['avatar']
                ext = os.path.splitext(avatar_file.name)[1].lower()
                if ext not in ['.jpg', '.jpeg', '.png', '.webp']:
                    messages.error(request, "Invalid image format. Only JPG, JPEG, PNG, and WebP are allowed.")
                    return redirect('/accounts/settings/?section=profile')
                max_bytes = getattr(settings, 'MAX_AVATAR_UPLOAD_SIZE_BYTES', 2 * 1024 * 1024)
                max_mb = getattr(settings, 'MAX_AVATAR_UPLOAD_SIZE_MB', 2)
                if avatar_file.size > max_bytes:
                    messages.error(request, f"Avatar image exceeds maximum size of {max_mb}MB.")
                    return redirect('/accounts/settings/?section=profile')

                if user.avatar:
                    try:
                        user.avatar.delete(save=False)
                    except Exception:
                        pass
                user.avatar = avatar_file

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


@require_POST
def api_save_personalization(request):
    """
    JSON endpoint for saving appearance and personalization preferences with live preview.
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
        user.notification_preferences = notif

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
    Multipart endpoint for uploading a user profile avatar with validation.
    """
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

    user = request.user
    if user.avatar:
        try:
            user.avatar.delete(save=False)
        except Exception:
            pass

    user.avatar = avatar_file
    user.save()
    log_activity('UPDATE_AVATAR', user=user, details="Updated profile avatar image.", request=request)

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
    Checks if the submitted email exists in the User database; if not, returns
    an explicit error notifying the user that the account does not exist.
    If the account exists, sends the password reset link to the user's email
    via the configured Gmail SMTP account.
    """
    try:
        data = json.loads(request.body) if request.body else {}
    except Exception:
        data = request.POST

    email = (data.get('email') or '').strip()
    form = CentralizedPasswordResetForm({'email': email})
    if not form.is_valid():
        error_msgs = form.errors.get('email') or ['This email account does not exist in our database.']
        return JsonResponse({
            'status': 'error',
            'exists': False,
            'message': error_msgs[0],
        }, status=404)

    form.save(
        request=request,
        use_https=request.is_secure(),
        from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
        email_template_name='accounts/password_reset_email.html',
        subject_template_name='accounts/password_reset_subject.txt',
    )
    log_activity(
        'PASSWORD_RESET_REQUESTED',
        details=f"Password reset link sent to registered email {email}",
        request=request,
    )
    return JsonResponse({
        'status': 'ok',
        'exists': True,
        'message': f"A password reset link has been sent to {email}. Please check your Gmail inbox.",
    })



