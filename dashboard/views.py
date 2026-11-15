import json
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect
from django.http import HttpResponseForbidden, JsonResponse
from django.views.decorators.http import require_POST
from django.utils import timezone

from accounts.models import User
from accounts.decorators import role_required, admin_required, dentist_required, staff_required, patient_required
from appointments.models import Appointment
from dental_records.models import DentalRecord
from patients.models import PatientProfile
from audit.models import AuditLog, log_activity


@login_required
def dashboard_dispatch(request):
    """
    Central dispatcher: redirects authenticated users to their specific role dashboard.
    """
    role = request.user.role
    if role == getattr(User, 'ROLE_SUPERADMIN', 'superadmin'):
        return redirect('superadmin_dashboard')
    elif role == User.ROLE_ADMIN or request.user.is_superuser:
        return redirect('admin_dashboard')
    elif role == User.ROLE_DENTIST:
        return redirect('dentist_dashboard')
    elif role == User.ROLE_STAFF:
        return redirect('staff_dashboard')
    elif role == User.ROLE_PATIENT:
        return redirect('patient_dashboard')
    return redirect('patient_dashboard')


from inventory.models import InventoryItem


@admin_required
def admin_dashboard(request):
    users = User.objects.all().order_by('-date_joined')
    appointments = Appointment.objects.select_related('patient', 'dentist').all().order_by('-preferred_date')[:15]
    audit_logs = AuditLog.objects.select_related('user').all().order_by('-created_at')[:10]

    active_items = list(InventoryItem.objects.filter(is_active=True))
    low_stock = sum(1 for i in active_items if i.is_low_stock or i.is_out_of_stock)

    stats = {
        'users_count': User.objects.filter(status=User.STATUS_ACTIVE).count(),
        'patients_count': PatientProfile.objects.count(),
        'appointments_count': Appointment.objects.count(),
        'records_count': DentalRecord.objects.count(),
        'pending_requests': Appointment.objects.filter(status=Appointment.STATUS_PENDING).count(),
        'inventory_count': len(active_items),
        'low_stock_count': low_stock,
    }

    dentists = User.objects.filter(role=User.ROLE_DENTIST, status=User.STATUS_ACTIVE).order_by('-is_on_duty', 'first_name')
    from audit.models import NotificationLog
    from config.email_service import get_smtp_configuration_status

    smtp_status = get_smtp_configuration_status()
    notification_logs = NotificationLog.objects.all()[:15]

    return render(request, 'dashboard/admin.html', {
        'stats': stats,
        'users': users,
        'appointments': appointments,
        'audit_logs': audit_logs,
        'dentists': dentists,
        'smtp_status': smtp_status,
        'notification_logs': notification_logs,
    })


@dentist_required
def dentist_dashboard(request):
    dentist_user = request.user
    # Active assigned consultations (exclude completed and cancelled visits)
    assigned_appointments = Appointment.objects.filter(
        dentist=dentist_user
    ).exclude(
        status__in=[Appointment.STATUS_COMPLETED, Appointment.STATUS_CANCELLED]
    ).select_related('patient', 'patient__patient_profile').order_by('queue_number', 'preferred_date')

    # Unassigned appointments that on-duty dentists can claim/accept
    unassigned = Appointment.objects.filter(
        dentist__isnull=True
    ).exclude(
        status__in=[Appointment.STATUS_COMPLETED, Appointment.STATUS_CANCELLED]
    ).select_related('patient', 'patient__patient_profile').order_by('preferred_date')[:50]

    authored_records = DentalRecord.objects.filter(
        dentist=dentist_user
    ).select_related('patient', 'patient__patient_profile', 'appointment').order_by('-created_at')[:50]

    from appointments.models import VideoCallRequest
    active_video_calls = VideoCallRequest.objects.filter(status=VideoCallRequest.STATUS_WAITING).select_related('patient')

    # Exclude appointments that already have a DentalRecord
    charted_appt_ids = set(DentalRecord.objects.filter(appointment__isnull=False).values_list('appointment_id', flat=True))

    # Patients assigned to this dentist awaiting a clinical dental record
    assigned_patients = []
    seen_patient_ids = set()
    for appt in assigned_appointments:
        if appt.id not in charted_appt_ids:
            p = getattr(appt.patient, 'patient_profile', None)
            pid = p.patient_id if p else f"PID-{appt.patient.id}"
            assigned_patients.append({
                'user': appt.patient,
                'user_id': appt.patient.id,
                'patient_id': pid,
                'appointment_id': appt.id,
                'service': appt.service,
                'queue_number': appt.queue_number,
                'display_label': f"{appt.patient.get_full_name() or appt.patient.email} ({pid}) - {appt.service}" + (f" [Queue #{appt.queue_number}]" if appt.queue_number else "")
            })
            seen_patient_ids.add(appt.patient.id)

    # Patients who already have an authored record from this dentist
    authored_patient_ids = set(DentalRecord.objects.filter(dentist=dentist_user).values_list('patient_id', flat=True))

    # Other registered patients who do NOT already have an authored record from this dentist
    other_patients = []
    for profile in PatientProfile.objects.select_related('user').all():
        if profile.user.id not in seen_patient_ids and profile.user.id not in authored_patient_ids:
            other_patients.append({
                'user': profile.user,
                'user_id': profile.user.id,
                'patient_id': profile.patient_id,
                'appointment_id': '',
                'service': '',
                'queue_number': '',
                'display_label': f"{profile.user.get_full_name() or profile.user.email} ({profile.patient_id})"
            })

    return render(request, 'dashboard/dentist.html', {
        'assigned_appointments': assigned_appointments,
        'unassigned_appointments': unassigned,
        'authored_records': authored_records,
        'assigned_patients': assigned_patients,
        'other_patients': other_patients,
        'active_video_calls': active_video_calls,
        'is_on_duty': dentist_user.is_on_duty,
    })


@dentist_required
@require_POST
def toggle_dentist_duty_status(request):
    """
    Allows dentist to toggle duty status between On Duty and Off Duty.
    """
    user = request.user
    try:
        data = json.loads(request.body)
        new_status = data.get('is_on_duty')
    except Exception:
        new_status = None

    if new_status is not None:
        user.is_on_duty = bool(new_status)
    else:
        user.is_on_duty = not user.is_on_duty

    user.duty_updated_at = timezone.now()
    user.save(update_fields=['is_on_duty', 'duty_updated_at'])

    status_str = "On Duty" if user.is_on_duty else "Off Duty"
    log_activity(
        'UPDATE_DUTY_STATUS',
        user=user,
        entity_type='User',
        entity_id=str(user.id),
        details=f"Dr. {user.get_full_name() or user.username} updated status to {status_str}",
        request=request
    )

    return JsonResponse({
        'status': 'ok',
        'is_on_duty': user.is_on_duty,
        'message': f"Your status is now {status_str}."
    })


@staff_required
def staff_dashboard(request):
    from django.db.models import Case, When, Value, IntegerField, Max

    priority_order = Case(
        When(priority=Appointment.PRIORITY_URGENT, then=Value(1)),
        When(priority=Appointment.PRIORITY_HIGH, then=Value(2)),
        When(priority=Appointment.PRIORITY_NORMAL, then=Value(3)),
        When(priority=Appointment.PRIORITY_LOW, then=Value(4)),
        default=Value(3),
        output_field=IntegerField()
    )

    pending_appointments = Appointment.objects.filter(
        status=Appointment.STATUS_PENDING
    ).select_related('patient').annotate(
        priority_rank=priority_order
    ).order_by('priority_rank', 'preferred_date', '-created_at')

    all_appointments = Appointment.objects.select_related(
        'patient', 'dentist'
    ).order_by('-preferred_date', '-created_at')[:50]

    patients = PatientProfile.objects.select_related('user').order_by('-created_at')[:50]
    dentists = User.objects.filter(role=User.ROLE_DENTIST, status=User.STATUS_ACTIVE).order_by('-is_on_duty', 'first_name')

    latest_pending_id = Appointment.objects.filter(
        status=Appointment.STATUS_PENDING
    ).aggregate(Max('id'))['id__max'] or 0

    active_items = list(InventoryItem.objects.filter(is_active=True))
    low_stock = sum(1 for i in active_items if i.is_low_stock or i.is_out_of_stock)

    stats = {
        'pending_count': pending_appointments.count(),
        'total_appointments': Appointment.objects.count(),
        'patients_count': PatientProfile.objects.count(),
        'on_duty_dentists_count': dentists.filter(is_on_duty=True).count(),
        'low_stock_count': low_stock,
        'inventory_count': len(active_items),
    }

    from appointments.models import VideoCallRequest
    active_video_calls = VideoCallRequest.objects.filter(status=VideoCallRequest.STATUS_WAITING).select_related('patient')

    return render(request, 'dashboard/staff.html', {
        'stats': stats,
        'pending_appointments': pending_appointments,
        'all_appointments': all_appointments,
        'patients': patients,
        'dentists': dentists,
        'active_video_calls': active_video_calls,
        'latest_pending_id': latest_pending_id,
    })


@patient_required
def patient_dashboard(request):
    import json
    patient_user = request.user
    profile = getattr(patient_user, 'patient_profile', None)
    if not profile:
        profile, _ = PatientProfile.objects.get_or_create(
            user=patient_user,
            defaults={'patient_id': f"RDC-{patient_user.id:04d}"}
        )

    # Chronological ordering by assigned date, preferred time, and creation order
    my_appointments = Appointment.objects.filter(
        patient=patient_user
    ).select_related('dentist').order_by('preferred_date', 'preferred_time', 'created_at')

    today = timezone.localdate()
    today_appointments = []
    upcoming_appointments = []
    past_appointments = []

    appointments_data = []
    for a in my_appointments:
        is_today = (a.preferred_date == today)
        is_upcoming = (a.preferred_date > today)
        is_past = (a.preferred_date < today)

        if is_today:
            today_appointments.append(a)
        elif is_upcoming:
            upcoming_appointments.append(a)
        else:
            past_appointments.append(a)

        date_formatted = a.preferred_date.strftime('%B %d, %Y')
        time_formatted = a.preferred_time or 'Scheduled Consultation'
        is_checked_in = bool(a.verification_timestamp or a.status in [
            Appointment.STATUS_VERIFIED, Appointment.STATUS_CONFIRMED,
            Appointment.STATUS_SERVING, Appointment.STATUS_COMPLETED
        ])
        checkin_msg = (
            f"Your visit has been checked in successfully. Your clinic visit for {date_formatted} at {time_formatted} has been recorded."
            if is_checked_in else ""
        )

        appointments_data.append({
            'id': a.id,
            'ref': a.appointment_ref,
            'service': a.service,
            'preferred_date': a.preferred_date.isoformat(),
            'preferred_date_display': a.preferred_date.strftime('%b %d, %Y'),
            'preferred_date_full': date_formatted,
            'preferred_time': a.preferred_time or '',
            'status': a.status,
            'status_display': a.get_status_display(),
            'queue_number': a.queue_number,
            'qr_token': a.qr_token,
            'dentist_name': a.dentist.get_full_name() or a.dentist.username if a.dentist else "Assigned upon confirmation",
            'notes': a.notes or '',
            'verification_timestamp': a.verification_timestamp.isoformat() if a.verification_timestamp else None,
            'verification_time_display': a.verification_timestamp.strftime('%I:%M %p') if a.verification_timestamp else None,
            'confirmed_at': a.confirmed_at.strftime('%I:%M %p') if a.confirmed_at else None,
            'is_today': is_today,
            'is_upcoming': is_upcoming,
            'is_past': is_past,
            'is_checked_in': is_checked_in,
            'checkin_message': checkin_msg,
        })

    my_records = DentalRecord.objects.filter(
        patient=patient_user,
        patient_viewable=True
    ).select_related('dentist').order_by('-created_at')

    stats = {
        'confirmed_appointments': my_appointments.filter(status=Appointment.STATUS_CONFIRMED).count(),
        'pending_appointments': my_appointments.filter(status=Appointment.STATUS_PENDING).count(),
        'records_count': my_records.count(),
        'today_appointments_count': len(today_appointments),
        'upcoming_appointments_count': len(upcoming_appointments),
        'past_appointments_count': len(past_appointments),
    }

    return render(request, 'dashboard/patient.html', {
        'profile': profile,
        'appointments': my_appointments,
        'today': today,
        'today_str': today.isoformat(),
        'today_formatted': today.strftime('%A, %B %d, %Y'),
        'today_appointments': today_appointments,
        'upcoming_appointments': upcoming_appointments,
        'past_appointments': past_appointments,
        'appointments_json': json.dumps(appointments_data),
        'records': my_records,
        'dental_records': my_records,
        'stats': stats,
    })
