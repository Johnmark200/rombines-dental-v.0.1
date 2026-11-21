import json
import os
from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.contrib import messages
from django.http import JsonResponse, HttpResponseForbidden
from django.views.decorators.http import require_POST, require_http_methods
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.db.models import Count, Q

from accounts.models import User
from accounts.decorators import superadmin_required
from accounts.views import send_account_registration_email
from appointments.models import Appointment
from dental_records.models import DentalRecord
from patients.models import PatientProfile
from inventory.models import InventoryItem
from audit.models import AuditLog, log_activity
from config.email_service import build_clinical_html_email, send_system_email
from config.security import (
    check_login_lockout,
    record_failed_login,
    clear_failed_login,
    get_client_ip,
    sanitize_logged_identifier,
    verify_totp_code,
    validate_and_sanitize_avatar,
    revoke_user_sessions,
)
from .models import ClinicTask


def superadmin_login_view(request):
    """
    Dedicated entry point for Superadmin authentication.
    Restricts access solely to accounts with the superadmin role or superusers.
    Enforces brute-force lockout, TOTP MFA verification, and non-enumerating errors.
    """
    if request.user.is_authenticated:
        if getattr(request.user, 'is_superadmin', False) or request.user.role == User.ROLE_SUPERADMIN:
            return redirect('superadmin_dashboard')
        messages.warning(request, "You are logged in as a non-superadmin user. Please sign in with Superadmin credentials.")

    if request.method == 'POST':
        if request.content_type == 'application/json':
            try:
                data = json.loads(request.body)
            except Exception:
                data = {}
            identifier = str(data.get('identifier', '')).strip()
            password = str(data.get('password', ''))
            otp_code = str(data.get('otp_code', '')).strip()
            remember_me = bool(data.get('rememberMe', False))
        else:
            identifier = request.POST.get('identifier', '').strip()
            password = request.POST.get('password', '')
            otp_code = request.POST.get('otp_code', '').strip()
            remember_me = request.POST.get('rememberMe') == 'on'

        if not identifier or not password:
            msg = "Please enter both username/email and password."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=400)
            messages.error(request, msg)
            return render(request, 'superadmin/login.html')

        locked, lock_msg = check_login_lockout(request, identifier=identifier, scope="superadmin_login")
        if locked:
            safe_id = sanitize_logged_identifier(identifier, user_found=False)
            log_activity('SUPERADMIN_LOGIN_LOCKOUT', details=f"Rate-limited superadmin login attempt for {safe_id}", request=request)
            msg = lock_msg or "Too many failed login attempts. Please wait 15 minutes before trying again."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=429)
            messages.error(request, msg)
            return render(request, 'superadmin/login.html', status=429)

        user_candidate = (
            User.objects.filter(email__iexact=identifier).first() or
            User.objects.filter(username__iexact=identifier).first()
        )

        user = None
        if user_candidate:
            user = authenticate(request, username=user_candidate.email, password=password)

        generic_err = "Invalid Superadmin credentials. Please verify your username and password."

        if user is not None:
            is_super = (user.role == User.ROLE_SUPERADMIN) or user.is_superuser
            if not is_super or user.status == User.STATUS_DEACTIVATED or not user.is_active:
                record_failed_login(request, identifier=identifier, scope="superadmin_login")
                log_activity(
                    'SUPERADMIN_LOGIN_REJECTED',
                    user=user,
                    details=f"Unauthorized or inactive superadmin login attempt: {user.username}",
                    request=request
                )
                msg = "Access Denied: Your account does not have Superadmin privileges." if not is_super else generic_err
                if request.content_type == 'application/json':
                    return JsonResponse({'status': 'error', 'message': msg}, status=403)
                messages.error(request, msg)
                return render(request, 'superadmin/login.html')

            # Enforce MFA when enabled on the superadmin account (F-10)
            if getattr(user, 'mfa_enabled', False) and getattr(user, 'mfa_secret', ''):
                if not otp_code:
                    request.session['pending_mfa_user_id'] = user.id
                    request.session['pending_mfa_remember'] = remember_me
                    request.session['pending_mfa_next'] = '/superadmin/dashboard/'
                    if request.content_type == 'application/json':
                        return JsonResponse({
                            'status': 'mfa_required',
                            'message': 'Multi-factor authentication code required.',
                            'redirect_url': '/accounts/mfa/verify/'
                        }, status=200)
                    return redirect('mfa_verify')
                if not verify_totp_code(user.mfa_secret, otp_code):
                    record_failed_login(request, identifier=identifier, scope="superadmin_login")
                    log_activity('SUPERADMIN_MFA_FAILED', user=user, details="Invalid TOTP code during superadmin login.", request=request)
                    mfa_err = "Invalid multi-factor authentication code."
                    if request.content_type == 'application/json':
                        return JsonResponse({'status': 'error', 'message': mfa_err}, status=401)
                    messages.error(request, mfa_err)
                    return render(request, 'superadmin/login.html')

            clear_failed_login(request, identifier=identifier, scope="superadmin_login")
            login(request, user)
            request.session['mfa_verified'] = True
            if not remember_me:
                request.session.set_expiry(0)
            else:
                request.session.set_expiry(getattr(settings, 'SESSION_COOKIE_AGE', 28800))

            log_activity('SUPERADMIN_LOGIN_SUCCESS', user=user, details="Superadmin authenticated successfully.", request=request)

            if request.content_type == 'application/json':
                return JsonResponse({'status': 'success', 'redirect_url': '/superadmin/dashboard/'})
            return redirect('superadmin_dashboard')
        else:
            record_failed_login(request, identifier=identifier, scope="superadmin_login")
            safe_id = sanitize_logged_identifier(identifier, user_found=(user_candidate is not None))
            log_activity('SUPERADMIN_LOGIN_FAILED', details=f"Invalid superadmin credentials for: {safe_id}", request=request)
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': generic_err}, status=401)
            messages.error(request, generic_err)
            return render(request, 'superadmin/login.html')

    return render(request, 'superadmin/login.html')


@require_POST
def superadmin_logout_view(request):
    """
    Dedicated Superadmin logout (POST-only to prevent CSRF forced logout).
    """
    if request.user.is_authenticated:
        log_activity('SUPERADMIN_LOGOUT', user=request.user, details="Superadmin logged out.", request=request)
    logout(request)
    messages.info(request, "You have been logged out of the Superadmin portal.")
    return redirect('superadmin_login')


@superadmin_required
def superadmin_dashboard(request):
    """
    Central Superadmin Command Dashboard.
    Consolidates staff and dentist monitoring, queue bottlenecks, inventory, and operations.
    """
    total_staff = User.objects.filter(role=User.ROLE_STAFF).count()
    active_staff = User.objects.filter(role=User.ROLE_STAFF, status=User.STATUS_ACTIVE).count()

    total_dentists = User.objects.filter(role=User.ROLE_DENTIST).count()
    on_duty_dentists = User.objects.filter(role=User.ROLE_DENTIST, status=User.STATUS_ACTIVE, is_on_duty=True).count()
    active_dentists = User.objects.filter(role=User.ROLE_DENTIST, status=User.STATUS_ACTIVE).count()

    pending_appointments = Appointment.objects.filter(status=Appointment.STATUS_PENDING).count()
    confirmed_appointments = Appointment.objects.filter(status=Appointment.STATUS_CONFIRMED).count()
    active_consultations = Appointment.objects.filter(status=Appointment.STATUS_SERVING).count()
    completed_today = Appointment.objects.filter(
        status=Appointment.STATUS_COMPLETED,
        updated_at__date=timezone.now().date()
    ).count()

    active_items = list(InventoryItem.objects.filter(is_active=True))
    low_stock_count = sum(1 for i in active_items if i.is_low_stock or i.is_out_of_stock)

    active_tasks_count = ClinicTask.objects.filter(
        status__in=[ClinicTask.STATUS_PENDING, ClinicTask.STATUS_IN_PROGRESS]
    ).count()

    stats = {
        'total_staff': total_staff,
        'active_staff': active_staff,
        'total_dentists': total_dentists,
        'on_duty_dentists': on_duty_dentists,
        'active_dentists': active_dentists,
        'pending_appointments': pending_appointments,
        'confirmed_appointments': confirmed_appointments,
        'active_consultations': active_consultations,
        'completed_today': completed_today,
        'low_stock_count': low_stock_count,
        'total_inventory': len(active_items),
        'active_tasks': active_tasks_count,
        'total_patients': PatientProfile.objects.count(),
    }

    # Dentists roster with their today's appointments count
    dentists_roster = list(
        User.objects.filter(role=User.ROLE_DENTIST)
        .order_by('-is_on_duty', 'first_name')
    )
    for d in dentists_roster:
        d.assigned_today = Appointment.objects.filter(
            dentist=d,
            preferred_date=timezone.now().date()
        ).count()
        d.in_progress = Appointment.objects.filter(
            dentist=d,
            status=Appointment.STATUS_SERVING
        ).first()

    # Staff roster
    staff_roster = list(
        User.objects.filter(role=User.ROLE_STAFF)
        .order_by('-status', 'first_name')
    )
    for s in staff_roster:
        s.pending_tasks = ClinicTask.objects.filter(
            assigned_to=s,
            status__in=[ClinicTask.STATUS_PENDING, ClinicTask.STATUS_IN_PROGRESS]
        ).count()

    # Clinic Tasks (recent 6 pending or in progress)
    recent_tasks = ClinicTask.objects.select_related('assigned_to', 'created_by').filter(
        status__in=[ClinicTask.STATUS_PENDING, ClinicTask.STATUS_IN_PROGRESS]
    ).order_by('-priority', 'due_date')[:8]

    # Operational Appointments Queue (pending approval or in-progress)
    live_queue = Appointment.objects.select_related('patient', 'dentist').filter(
        status__in=[Appointment.STATUS_PENDING, Appointment.STATUS_CONFIRMED, Appointment.STATUS_SERVING]
    ).order_by('preferred_date', 'preferred_time')[:10]

    # Recent Audit Logs
    recent_logs = AuditLog.objects.select_related('user').all().order_by('-created_at')[:8]

    context = {
        'stats': stats,
        'dentists_roster': dentists_roster,
        'staff_roster': staff_roster,
        'recent_tasks': recent_tasks,
        'live_queue': live_queue,
        'recent_logs': recent_logs,
    }
    return render(request, 'superadmin/dashboard.html', context)


@superadmin_required
def superadmin_staff_view(request):
    """
    Consolidated Staff Management View.
    List, filter, and monitor all staff accounts and workload.
    """
    staff_members = User.objects.filter(role=User.ROLE_STAFF).order_by('-status', 'first_name')
    for s in staff_members:
        s.active_tasks_count = ClinicTask.objects.filter(
            assigned_to=s,
            status__in=[ClinicTask.STATUS_PENDING, ClinicTask.STATUS_IN_PROGRESS]
        ).count()
        s.completed_tasks_count = ClinicTask.objects.filter(
            assigned_to=s,
            status=ClinicTask.STATUS_COMPLETED
        ).count()

    total_count = staff_members.count()
    active_count = sum(1 for s in staff_members if s.status == User.STATUS_ACTIVE)
    inactive_count = total_count - active_count

    context = {
        'staff_members': staff_members,
        'total_count': total_count,
        'active_count': active_count,
        'inactive_count': inactive_count,
    }
    return render(request, 'superadmin/staff.html', context)


@superadmin_required
@require_POST
def superadmin_create_staff(request):
    """
    Create a new staff user account.
    """
    first_name = request.POST.get('first_name', '').strip()
    last_name = request.POST.get('last_name', '').strip()
    username = request.POST.get('username', '').strip()
    email = request.POST.get('email', '').strip().lower()
    phone = request.POST.get('phone', '').strip()
    password = request.POST.get('password', '')

    if not username or not email or not password or not first_name:
        messages.error(request, "First name, username, email, and password are required.")
        return redirect('superadmin_staff')

    if User.objects.filter(username__iexact=username).exists():
        messages.error(request, f"Username '{username}' is already taken.")
        return redirect('superadmin_staff')

    if User.objects.filter(email__iexact=email).exists():
        messages.error(request, f"Email '{email}' is already registered.")
        return redirect('superadmin_staff')

    try:
        validate_password(password)
    except ValidationError as e:
        messages.error(request, f"Password requirement failed: {', '.join(e.messages)}")
        return redirect('superadmin_staff')

    new_user = User.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        role=User.ROLE_STAFF,
        status=User.STATUS_ACTIVE
    )

    log_activity(
        'SUPERADMIN_CREATE_STAFF',
        user=request.user,
        details=f"Created staff account {username} ({email})",
        request=request
    )
    send_account_registration_email(new_user, created_by=request.user, request=request)
    messages.success(request, f"Staff member '{new_user.get_full_name() or username}' created successfully.")
    return redirect('superadmin_staff')


@superadmin_required
@require_POST
def superadmin_toggle_staff_status(request, user_id):
    """
    Toggle staff member active / deactivated status.
    """
    staff_user = get_object_or_404(User, id=user_id, role=User.ROLE_STAFF)
    if staff_user.status == User.STATUS_ACTIVE:
        staff_user.status = User.STATUS_DEACTIVATED
        staff_user.is_active = False
        action_text = "deactivated"
    else:
        staff_user.status = User.STATUS_ACTIVE
        staff_user.is_active = True
        action_text = "activated"

    staff_user.save()
    if not staff_user.is_active:
        revoke_user_sessions(staff_user.id)
    log_activity(
        'SUPERADMIN_TOGGLE_STAFF_STATUS',
        user=request.user,
        details=f"Staff {staff_user.username} {action_text}",
        request=request
    )
    messages.success(request, f"Staff member '{staff_user.get_full_name() or staff_user.username}' has been {action_text}.")
    return redirect('superadmin_staff')


@superadmin_required
@require_POST
def superadmin_update_staff(request, user_id):
    """
    Update staff member details.
    """
    staff_user = get_object_or_404(User, id=user_id, role=User.ROLE_STAFF)
    staff_user.first_name = request.POST.get('first_name', staff_user.first_name).strip()
    staff_user.last_name = request.POST.get('last_name', staff_user.last_name).strip()
    staff_user.phone = request.POST.get('phone', staff_user.phone).strip()

    new_password = request.POST.get('new_password', '').strip()
    password_changed = False
    if new_password:
        try:
            validate_password(new_password, user=staff_user)
            staff_user.set_password(new_password)
            password_changed = True
            messages.info(request, "Password was also updated.")
        except ValidationError as e:
            messages.error(request, f"Password invalid: {', '.join(e.messages)}")
            return redirect('superadmin_staff')

    staff_user.save()
    if password_changed:
        revoke_user_sessions(staff_user.id)
    log_activity(
        'SUPERADMIN_UPDATE_STAFF',
        user=request.user,
        details=f"Updated details for staff {staff_user.username}",
        request=request
    )
    messages.success(request, f"Staff member '{staff_user.get_full_name() or staff_user.username}' updated.")
    return redirect('superadmin_staff')


@superadmin_required
def superadmin_dentists_view(request):
    """
    Consolidated Dentist Management View.
    Monitor duty status, caseload, and account privileges.
    """
    dentists = User.objects.filter(role=User.ROLE_DENTIST).order_by('-is_on_duty', 'first_name')
    for d in dentists:
        d.total_appointments = Appointment.objects.filter(dentist=d).count()
        d.today_appointments = Appointment.objects.filter(
            dentist=d,
            preferred_date=timezone.now().date()
        ).count()
        d.active_consultation = Appointment.objects.filter(
            dentist=d,
            status=Appointment.STATUS_SERVING
        ).first()

    total_count = dentists.count()
    on_duty_count = sum(1 for d in dentists if d.is_on_duty and d.status == User.STATUS_ACTIVE)
    active_count = sum(1 for d in dentists if d.status == User.STATUS_ACTIVE)

    context = {
        'dentists': dentists,
        'total_count': total_count,
        'on_duty_count': on_duty_count,
        'active_count': active_count,
    }
    return render(request, 'superadmin/dentists.html', context)


@superadmin_required
@require_POST
def superadmin_create_dentist(request):
    """
    Create a new dentist account.
    """
    first_name = request.POST.get('first_name', '').strip()
    last_name = request.POST.get('last_name', '').strip()
    username = request.POST.get('username', '').strip()
    email = request.POST.get('email', '').strip().lower()
    phone = request.POST.get('phone', '').strip()
    password = request.POST.get('password', '')

    if not username or not email or not password or not first_name:
        messages.error(request, "First name, username, email, and password are required.")
        return redirect('superadmin_dentists')

    if User.objects.filter(username__iexact=username).exists():
        messages.error(request, f"Username '{username}' is already taken.")
        return redirect('superadmin_dentists')

    if User.objects.filter(email__iexact=email).exists():
        messages.error(request, f"Email '{email}' is already registered.")
        return redirect('superadmin_dentists')

    try:
        validate_password(password)
    except ValidationError as e:
        messages.error(request, f"Password requirement failed: {', '.join(e.messages)}")
        return redirect('superadmin_dentists')

    new_user = User.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        role=User.ROLE_DENTIST,
        status=User.STATUS_ACTIVE,
        is_on_duty=True,
        duty_updated_at=timezone.now()
    )

    log_activity(
        'SUPERADMIN_CREATE_DENTIST',
        user=request.user,
        details=f"Created dentist account Dr. {new_user.get_full_name()} ({username})",
        request=request
    )
    send_account_registration_email(new_user, created_by=request.user, request=request)
    messages.success(request, f"Dentist account 'Dr. {new_user.get_full_name() or username}' created successfully.")
    return redirect('superadmin_dentists')


@superadmin_required
@require_POST
def superadmin_toggle_dentist_duty(request, user_id):
    """
    Toggle dentist On Duty / Off Duty status.
    """
    dentist_user = get_object_or_404(User, id=user_id, role=User.ROLE_DENTIST)
    dentist_user.is_on_duty = not dentist_user.is_on_duty
    dentist_user.duty_updated_at = timezone.now()
    dentist_user.save()

    status_str = "On Duty" if dentist_user.is_on_duty else "Off Duty"
    log_activity(
        'SUPERADMIN_TOGGLE_DENTIST_DUTY',
        user=request.user,
        details=f"Toggled duty for Dr. {dentist_user.get_full_name()} to {status_str}",
        request=request
    )
    messages.success(request, f"Dr. {dentist_user.get_full_name() or dentist_user.username} is now {status_str}.")
    return redirect('superadmin_dentists')


@superadmin_required
@require_POST
def superadmin_toggle_dentist_status(request, user_id):
    """
    Toggle dentist active / deactivated status.
    """
    dentist_user = get_object_or_404(User, id=user_id, role=User.ROLE_DENTIST)
    if dentist_user.status == User.STATUS_ACTIVE:
        dentist_user.status = User.STATUS_DEACTIVATED
        dentist_user.is_active = False
        action_text = "deactivated"
    else:
        dentist_user.status = User.STATUS_ACTIVE
        dentist_user.is_active = True
        action_text = "activated"

    dentist_user.save()
    if not dentist_user.is_active:
        revoke_user_sessions(dentist_user.id)
    log_activity(
        'SUPERADMIN_TOGGLE_DENTIST_STATUS',
        user=request.user,
        details=f"Dentist {dentist_user.username} {action_text}",
        request=request
    )
    messages.success(request, f"Dentist '{dentist_user.get_full_name() or dentist_user.username}' has been {action_text}.")
    return redirect('superadmin_dentists')


@superadmin_required
@require_POST
def superadmin_update_dentist(request, user_id):
    """
    Update dentist details.
    """
    dentist_user = get_object_or_404(User, id=user_id, role=User.ROLE_DENTIST)
    dentist_user.first_name = request.POST.get('first_name', dentist_user.first_name).strip()
    dentist_user.last_name = request.POST.get('last_name', dentist_user.last_name).strip()
    dentist_user.phone = request.POST.get('phone', dentist_user.phone).strip()

    new_password = request.POST.get('new_password', '').strip()
    password_changed = False
    if new_password:
        try:
            validate_password(new_password, user=dentist_user)
            dentist_user.set_password(new_password)
            password_changed = True
            messages.info(request, "Password was updated.")
        except ValidationError as e:
            messages.error(request, f"Password invalid: {', '.join(e.messages)}")
            return redirect('superadmin_dentists')

    dentist_user.save()
    if password_changed:
        revoke_user_sessions(dentist_user.id)
    log_activity(
        'SUPERADMIN_UPDATE_DENTIST',
        user=request.user,
        details=f"Updated details for dentist Dr. {dentist_user.get_full_name()}",
        request=request
    )
    messages.success(request, f"Dr. {dentist_user.get_full_name() or dentist_user.username} updated.")
    return redirect('superadmin_dentists')


@superadmin_required
def superadmin_tasks_view(request):
    """
    Unified Clinic Tasks Management:
    Allows Superadmin to assign tasks, supervise duty execution, and track bottlenecks.
    """
    tasks = ClinicTask.objects.select_related('assigned_to', 'created_by', 'related_appointment').all()

    # Filter by status
    status_filter = request.GET.get('status')
    if status_filter:
        tasks = tasks.filter(status=status_filter)

    # Filter by priority
    priority_filter = request.GET.get('priority')
    if priority_filter:
        tasks = tasks.filter(priority=priority_filter)

    # Filter by task type
    type_filter = request.GET.get('type')
    if type_filter:
        tasks = tasks.filter(task_type=type_filter)

    # Eligible assignees: all active staff and dentists
    eligible_assignees = User.objects.filter(
        role__in=[User.ROLE_STAFF, User.ROLE_DENTIST],
        status=User.STATUS_ACTIVE
    ).order_by('role', 'first_name')

    pending_count = ClinicTask.objects.filter(status=ClinicTask.STATUS_PENDING).count()
    in_progress_count = ClinicTask.objects.filter(status=ClinicTask.STATUS_IN_PROGRESS).count()
    completed_count = ClinicTask.objects.filter(status=ClinicTask.STATUS_COMPLETED).count()

    context = {
        'tasks': tasks,
        'eligible_assignees': eligible_assignees,
        'pending_count': pending_count,
        'in_progress_count': in_progress_count,
        'completed_count': completed_count,
        'current_status': status_filter,
        'current_priority': priority_filter,
        'current_type': type_filter,
    }
    return render(request, 'superadmin/tasks.html', context)


@superadmin_required
@require_POST
def superadmin_create_task(request):
    """
    Create a new clinic task assigned to staff or dentist.
    """
    title = request.POST.get('title', '').strip()
    description = request.POST.get('description', '').strip()
    task_type = request.POST.get('task_type', ClinicTask.TASK_TYPE_GENERAL)
    priority = request.POST.get('priority', ClinicTask.PRIORITY_MEDIUM)
    assigned_to_id = request.POST.get('assigned_to')
    due_date = request.POST.get('due_date') or None

    if not title:
        messages.error(request, "Task title is required.")
        return redirect('superadmin_tasks')

    assigned_user = None
    if assigned_to_id:
        assigned_user = User.objects.filter(id=assigned_to_id).first()

    task = ClinicTask.objects.create(
        title=title,
        description=description,
        task_type=task_type,
        priority=priority,
        assigned_to=assigned_user,
        due_date=due_date,
        created_by=request.user,
        status=ClinicTask.STATUS_PENDING
    )

    log_activity(
        'SUPERADMIN_CREATE_TASK',
        user=request.user,
        details=f"Created task '{title}' assigned to {assigned_user.username if assigned_user else 'Unassigned'}",
        request=request
    )
    messages.success(request, f"Task '{title}' created successfully.")
    return redirect('superadmin_tasks')


@superadmin_required
@require_POST
def superadmin_update_task_status(request, task_id):
    """
    Update status of a clinic task.
    """
    task = get_object_or_404(ClinicTask, id=task_id)
    new_status = request.POST.get('status')
    if new_status in dict(ClinicTask.STATUS_CHOICES):
        task.status = new_status
        if new_status == ClinicTask.STATUS_COMPLETED:
            task.completed_at = timezone.now()
        task.save()
        log_activity(
            'SUPERADMIN_UPDATE_TASK_STATUS',
            user=request.user,
            details=f"Task {task.id} updated to {new_status}",
            request=request
        )
        messages.success(request, f"Task status updated to {new_status}.")
    else:
        messages.error(request, "Invalid task status.")

    referer = request.META.get('HTTP_REFERER', '')
    if referer and url_has_allowed_host_and_scheme(
        url=referer,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(referer)
    return redirect('superadmin_tasks')


@superadmin_required
def superadmin_appointments_view(request):
    """
    Unified appointment monitoring for the Superadmin portal.
    """
    status_filter = request.GET.get('status')
    dentist_filter = request.GET.get('dentist')

    appointments = Appointment.objects.select_related('patient', 'dentist').all().order_by('-preferred_date', '-preferred_time')

    if status_filter:
        appointments = appointments.filter(status=status_filter)
    if dentist_filter:
        appointments = appointments.filter(dentist_id=dentist_filter)

    dentists = User.objects.filter(role=User.ROLE_DENTIST, status=User.STATUS_ACTIVE)

    context = {
        'appointments': appointments[:50],
        'dentists': dentists,
        'current_status': status_filter,
        'current_dentist': dentist_filter,
        'total_count': Appointment.objects.count(),
        'pending_count': Appointment.objects.filter(status=Appointment.STATUS_PENDING).count(),
        'in_progress_count': Appointment.objects.filter(status=Appointment.STATUS_SERVING).count(),
        'completed_count': Appointment.objects.filter(status=Appointment.STATUS_COMPLETED).count(),
    }
    return render(request, 'superadmin/appointments.html', context)


@superadmin_required
def superadmin_inventory_view(request):
    """
    Clinic inventory and supply monitoring for Superadmin.
    """
    items = InventoryItem.objects.filter(is_active=True).order_by('category', 'name')
    low_stock_items = [i for i in items if i.is_low_stock or i.is_out_of_stock]

    context = {
        'items': items,
        'low_stock_items': low_stock_items,
        'total_items': len(items),
        'low_stock_count': len(low_stock_items),
    }
    return render(request, 'superadmin/inventory.html', context)


@superadmin_required
def superadmin_audit_view(request):
    """
    Audit log review and clinic operation compliance trail.
    """
    logs = AuditLog.objects.select_related('user').all().order_by('-created_at')[:100]
    context = {
        'logs': logs,
    }
    return render(request, 'superadmin/audit.html', context)


@superadmin_required
def superadmin_settings_view(request):
    """
    Superadmin settings: profile info, password updates, UI personalization, and system notifications.
    """
    user = request.user
    if request.method == 'POST':
        action = request.POST.get('action', '')

        if action == 'save_password' or 'current_password' in request.POST and not action:
            current_password = request.POST.get('current_password', '')
            new_password = request.POST.get('new_password', '')
            confirm_password = request.POST.get('confirm_password', '')

            if not user.check_password(current_password):
                messages.error(request, "Current password does not match.")
                return redirect('superadmin_settings')

            if new_password != confirm_password:
                messages.error(request, "New passwords do not match.")
                return redirect('superadmin_settings')

            try:
                validate_password(new_password, user=user)
            except ValidationError as e:
                messages.error(request, f"Password validation failed: {', '.join(e.messages)}")
                return redirect('superadmin_settings')

            user.set_password(new_password)
            user.save()
            update_session_auth_hash(request, user)

            log_activity(
                'SUPERADMIN_PASSWORD_CHANGE',
                user=user,
                details="Superadmin updated their account password.",
                request=request
            )
            if user.email and '@' in user.email:
                send_system_email(
                    recipient_email=user.email,
                    subject="Security Alert: Your Rombines Dental Clinic Password Was Changed",
                    text_body=(
                        f"Hello {user.get_full_name() or user.username},\n\n"
                        f"Your Superadmin account password at Rombines Dental Clinic was recently changed.\n"
                        f"If you performed this action, no further steps are required. "
                        f"If you did not authorize this change, please contact system security immediately."
                    ),
                    html_body=build_clinical_html_email(
                        badge_text="Security Alert",
                        badge_bg="#FEE2E2",
                        badge_color="#991B1B",
                        headline="Password Changed Successfully",
                        greeting=f"Hello {user.get_full_name() or user.username},",
                        intro_text="Your Superadmin account password at Rombines Dental Clinic was just updated.",
                        detail_rows=[
                            ("Account", user.email),
                            ("Action", "Password Updated"),
                            ("Timestamp", timezone.localtime(timezone.now()).strftime('%b %d, %Y %I:%M %p %Z')),
                        ],
                        callout_title="Didn't Make This Change?",
                        callout_body="If you did not initiate this password change, reset your credentials immediately and audit recent login activity.",
                        callout_border="#DC2626",
                        callout_bg="#FEF2F2",
                    ),
                    notification_type='SECURITY_ALERT',
                    actor=user,
                    entity_type='User',
                    entity_id=str(user.id),
                    request=request,
                )
            messages.success(request, "Your Superadmin password has been updated successfully.")
            return redirect('superadmin_settings')

        section = request.POST.get('section', request.GET.get('section', 'appearance'))

        if action == 'save_profile':
            user.first_name = request.POST.get('first_name', user.first_name).strip()
            user.last_name = request.POST.get('last_name', user.last_name).strip()
            user.phone = request.POST.get('phone', user.phone).strip()

            if 'avatar' in request.FILES:
                avatar_file = request.FILES['avatar']
                clean_file, safe_name, err_msg = validate_and_sanitize_avatar(avatar_file)
                if err_msg or not clean_file:
                    messages.error(request, err_msg or "Invalid avatar image.")
                    return redirect('/superadmin/settings/?section=profile')

                if user.avatar:
                    try:
                        user.avatar.delete(save=False)
                    except Exception:
                        pass
                user.avatar.save(safe_name, clean_file, save=False)

            user.save()
            log_activity('SUPERADMIN_UPDATE_PROFILE', user=user, details="Superadmin updated profile details and avatar.", request=request)
            messages.success(request, "Profile details updated successfully.")
            return redirect('/superadmin/settings/?section=profile')

        elif action == 'save_font':
            try:
                font_size = int(request.POST.get('font_size', user.font_size))
                if 12 <= font_size <= 24:
                    user.font_size = font_size
            except (ValueError, TypeError):
                pass

            font_family = request.POST.get('font_family', user.font_family)
            if font_family in ['system', 'arial', 'inter', 'roboto', 'open-sans']:
                user.font_family = font_family

            user.is_bold = request.POST.get('is_bold') in ['on', 'true', True]
            user.is_italic = request.POST.get('is_italic') in ['on', 'true', True]
            user.save(update_fields=['font_size', 'font_family', 'is_bold', 'is_italic', 'updated_at'])
            log_activity('SUPERADMIN_UPDATE_FONT', user=user, details="Updated typography and font preferences.", request=request)
            messages.success(request, "Typography and font preferences saved successfully.")
            return redirect('/superadmin/settings/?section=font')

        elif action == 'save_theme':
            theme = request.POST.get('theme', user.theme)
            if theme in ['default', 'light', 'dark', 'custom']:
                user.theme = theme
            user.save(update_fields=['theme', 'updated_at'])
            log_activity('SUPERADMIN_UPDATE_THEME', user=user, details="Updated theme palette preference.", request=request)
            messages.success(request, "Theme palette saved successfully.")
            return redirect('/superadmin/settings/?section=theme')

        elif action == 'save_customization':
            custom_accent = request.POST.get('custom_accent', '').strip()
            if custom_accent:
                user.custom_accent = custom_accent[:25]
            user.save(update_fields=['custom_accent', 'updated_at'])
            log_activity('SUPERADMIN_UPDATE_CUSTOMIZATION', user=user, details="Updated custom accent color.", request=request)
            messages.success(request, "Customization accent color saved successfully.")
            return redirect('/superadmin/settings/?section=customization')

        elif action == 'save_notifications':
            notifs = dict(user.notification_preferences or {})
            notifs['appointment_alerts'] = request.POST.get('notif_appointment_alerts') in ['on', 'true', True]
            notifs['low_stock_alerts'] = request.POST.get('notif_low_stock_alerts') in ['on', 'true', True]
            notifs['task_updates'] = request.POST.get('notif_task_updates') in ['on', 'true', True]
            notifs['system_alerts'] = request.POST.get('notif_system_alerts') in ['on', 'true', True]

            user.notification_preferences = notifs
            user.save(update_fields=['notification_preferences', 'updated_at'])
            log_activity('SUPERADMIN_UPDATE_NOTIFICATIONS', user=user, details="Updated notification preferences.", request=request)
            messages.success(request, "Notification preferences saved successfully.")
            return redirect('/superadmin/settings/?section=notifications')

        elif action == 'save_personalization':
            try:
                font_size = int(request.POST.get('font_size', user.font_size))
                if 12 <= font_size <= 24:
                    user.font_size = font_size
            except (ValueError, TypeError):
                pass

            font_family = request.POST.get('font_family', user.font_family)
            if font_family in ['system', 'arial', 'inter', 'roboto', 'open-sans']:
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
            log_activity('SUPERADMIN_UPDATE_PREFERENCES', user=user, details="Updated personalization preferences.", request=request)
            messages.success(request, "Personalization settings saved successfully.")
            return redirect(f'/superadmin/settings/?section={section}')

        elif action == 'reset_defaults':
            user.font_size = 16
            user.font_family = 'system'
            user.is_bold = False
            user.is_italic = False
            user.theme = 'default'
            user.custom_accent = ''
            user.save()
            log_activity('SUPERADMIN_RESET_PREFERENCES', user=user, details="Reset appearance settings to default.", request=request)
            messages.success(request, "Appearance preferences have been reset to default.")
            return redirect(f'/superadmin/settings/?section={section}')

    context = {
        'active_user': user,
        'user_notifs': user.notification_preferences or {},
        'active_section': request.GET.get('section', 'appearance'),
    }
    return render(request, 'superadmin/settings.html', context)
