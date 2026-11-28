import json
import uuid
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST

from .models import Appointment
from .notifications import notify_appointment_status_change, notify_new_appointment_request
from accounts.models import User
from accounts.decorators import role_required, dentist_required, staff_required
from audit.models import log_activity
from patients.models import PatientProfile


def create_appointment(request):
    """
    Submits a new appointment request from an authenticated patient or clinic staff member.
    Enforces:
    - F-03: Authentication & identity verification, rate limiting, and server-side priority control.
    - F-01: Strict service & notes input validation (blocks HTML/script tags and enforces length limits).
    - F-11: Prevents account/role enumeration via email probes.
    - F-17: High-entropy unique appointment reference codes (`APT-` + 8 hex chars).
    """
    if request.method == 'POST':
        import re
        import secrets
        from django.utils import timezone
        from config.security import (
            check_and_increment_rate_limit,
            get_client_ip,
            generate_unique_appointment_ref,
            generate_unique_patient_id,
        )

        # F-03: Require authenticated session; never allow anonymous appointment binding or account creation
        if not request.user.is_authenticated:
            msg = "Please sign in to your patient account to request an appointment."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'code': 'auth_required', 'message': msg}, status=401)
            messages.error(request, msg)
            return redirect('login')

        # F-03: Rate-limit appointment submissions per IP and per user (max 15 requests per 15 minutes)
        client_ip = get_client_ip(request) or 'unknown'
        user_key = f"user:{request.user.id}"
        ip_blocked, _ = check_and_increment_rate_limit("appt_create_ip", client_ip, limit=20, window_seconds=900)
        usr_blocked, _ = check_and_increment_rate_limit("appt_create_user", user_key, limit=15, window_seconds=900)
        if ip_blocked or usr_blocked:
            msg = "Too many appointment requests submitted recently. Please wait a few minutes before trying again."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=429)
            messages.error(request, msg)
            return redirect('home')

        if request.content_type == 'application/json':
            try:
                data = json.loads(request.body)
            except Exception:
                data = {}
        else:
            data = request.POST

        name = str(data.get('name', '') or '').strip()[:120]
        email = str(data.get('email', '') or '').strip().lower()[:150]
        phone = str(data.get('phone', '') or '').strip()[:30]
        service = str(data.get('subject') or data.get('service') or '').strip()
        preferred_date_raw = data.get('preferredDate') or data.get('preferred_date') or data.get('date')
        preferred_time = str(
            data.get('preferredTime') or data.get('preferred_time') or data.get('time') or 'Morning (9:00 AM - 12:00 PM)'
        ).strip()[:60]
        notes = str(data.get('message') or data.get('notes') or '').strip()

        if not service or not preferred_date_raw:
            msg = "Please select a service and preferred date."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=400)
            messages.error(request, msg)
            return redirect('home')

        # F-01: Reject HTML/script injection payloads and enforce strict field length limits
        if len(service) > 120 or re.search(r'[<>]', service):
            msg = "Invalid service selection. HTML tags and special markup are not permitted."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=400)
            messages.error(request, msg)
            return redirect('home')

        if len(notes) > 1000:
            msg = "Consultation notes cannot exceed 1,000 characters."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=400)
            messages.error(request, msg)
            return redirect('home')
        # Strip any raw angle brackets from notes as defense-in-depth
        notes = notes.replace('<', '&lt;').replace('>', '&gt;') if ('<script' in notes.lower() or 'onerror=' in notes.lower() or 'onload=' in notes.lower()) else notes

        if service == 'Emergency care':
            msg = "Urgent Care and emergency call services have been retired. Please select a standard clinic consultation service."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=400)
            messages.error(request, msg)
            return redirect('home')

        # Operating schedule validation: Closed on Sundays and past dates
        try:
            from datetime import datetime
            parsed_date = datetime.strptime(str(preferred_date_raw).strip(), '%Y-%m-%d').date()
            if parsed_date < timezone.localdate():
                msg = "Appointment date cannot be in the past. Please select an upcoming date."
                if request.content_type == 'application/json':
                    return JsonResponse({'status': 'error', 'message': msg}, status=400)
                messages.error(request, msg)
                return redirect('home')
            if parsed_date.weekday() == 6:  # 6 = Sunday
                msg = "Rombines Dental Clinic is closed on Sundays. Please choose a visit date from Monday to Saturday."
                if request.content_type == 'application/json':
                    return JsonResponse({'status': 'error', 'message': msg}, status=400)
                messages.error(request, msg)
                return redirect('home')
            preferred_date = parsed_date
        except (ValueError, TypeError):
            msg = "Please provide a valid consultation date in YYYY-MM-DD format."
            if request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=400)
            messages.error(request, msg)
            return redirect('home')

        # F-03: Bind strictly to the authenticated patient, or allow authorized clinic staff/admin
        # to book on behalf of a specific patient_id / patient email.
        is_privileged_booking = bool(
            request.user.is_staff_member or request.user.is_admin or request.user.is_superadmin or request.user.is_dentist
        )
        if getattr(request.user, 'role', None) == User.ROLE_PATIENT and not is_privileged_booking:
            patient_user = request.user
        else:
            patient_user = None
            patient_id = str(data.get('patient_id') or '').strip()
            if patient_id:
                profile = PatientProfile.objects.select_related('user').filter(patient_id=patient_id).first()
                if profile:
                    patient_user = profile.user
            if not patient_user and email:
                existing_user = User.objects.filter(email=email, role=User.ROLE_PATIENT).first()
                if existing_user:
                    patient_user = existing_user
                elif User.objects.filter(email=email).exists():
                    # F-11: Generic message that does not disclose internal staff/dentist role
                    msg = "Unable to book an appointment for the provided email address."
                    if request.content_type == 'application/json':
                        return JsonResponse({'status': 'error', 'message': msg}, status=400)
                    messages.error(request, msg)
                    return redirect('home')
            if not patient_user:
                patient_user = request.user

        # F-03: Never trust client-submitted priority from patient sessions; only clinic staff/admin
        # may explicitly override appointment priority.
        priority_input = (data.get('priority') or '').strip().upper()
        if is_privileged_booking and priority_input in [
            Appointment.PRIORITY_URGENT,
            Appointment.PRIORITY_HIGH,
            Appointment.PRIORITY_NORMAL,
            Appointment.PRIORITY_LOW,
        ]:
            appt_priority = priority_input
        else:
            combined_text = f"{service} {notes}".lower()
            urgent_keywords = ['urgent', 'emergency', 'severe', 'bleeding', 'swelling', 'swollen', 'acute', 'abscess', 'broken tooth', 'unbearable pain', 'infection', 'trauma']
            high_keywords = ['pain', 'toothache', 'chipped', 'cavity', 'filling fell', 'loose tooth', 'crown off', 'ache']
            if any(k in combined_text for k in urgent_keywords):
                appt_priority = Appointment.PRIORITY_URGENT
            elif any(k in combined_text for k in high_keywords):
                appt_priority = Appointment.PRIORITY_HIGH
            else:
                appt_priority = Appointment.PRIORITY_NORMAL

        ref_code = generate_unique_appointment_ref()
        qr_token_val = secrets.token_urlsafe(32)
        appointment = Appointment.objects.create(
            appointment_ref=ref_code,
            patient=patient_user,
            service=service,
            preferred_date=preferred_date,
            preferred_time=preferred_time,
            notes=notes,
            status=Appointment.STATUS_PENDING,
            priority=appt_priority,
            qr_token=qr_token_val
        )

        log_activity('APPOINTMENT_REQUEST', user=request.user, entity_type='Appointment', entity_id=ref_code, details=f"Service: {service} on {preferred_date} (Priority: {appt_priority})", request=request)
        notify_new_appointment_request(appointment, request=request)

        success_msg = f"Your appointment request ({ref_code}) has been received! Our clinic team will follow up to confirm."
        if request.content_type == 'application/json':
            return JsonResponse({
                'status': 'ok',
                'message': success_msg,
                'appointment': {
                    'id': appointment.id,
                    'ref': ref_code,
                    'service': service,
                    'date': str(preferred_date),
                    'preferred_time': preferred_time,
                    'status': appointment.status,
                    'status_display': appointment.get_status_display(),
                    'priority': appointment.priority,
                    'priority_display': appointment.get_priority_display(),
                    'qr_token': qr_token_val,
                    'queue_number': appointment.queue_number,
                    'dentist_name': "Assigned upon confirmation"
                }
            })

        messages.success(request, success_msg)
        return redirect('home')

    return redirect('home')


@login_required
def list_appointments(request):
    """
    List appointments with strict role scoping:
    - Patient: only own appointments
    - Dentist: only assigned appointments
    - Staff / Admin: all clinic appointments
    """
    user = request.user
    if user.is_patient:
        appointments = Appointment.objects.filter(patient=user)
    elif user.is_dentist:
        appointments = Appointment.objects.filter(dentist=user)
    else:
        appointments = Appointment.objects.all()

    status_filter = request.GET.get('status')
    if status_filter:
        appointments = appointments.filter(status__iexact=status_filter.strip())

    if request.headers.get('Accept') == 'application/json':
        results = []
        for a in appointments:
            results.append({
                'id': a.appointment_ref,
                'db_id': a.id,
                'email': a.patient.email,
                'status': a.get_status_display(),
                'date': str(a.preferred_date),
                'time': a.preferred_time,
                'service': a.service,
                'qr_token': a.qr_token,
                'queue_number': a.queue_number,
                'queue_number_str': Appointment.format_queue_number(a.queue_number) or '--'
            })
        return JsonResponse({'appointments': results})

    return render(request, 'appointments/list.html', {'appointments': appointments})


def assign_daily_queue_number(appointment, target_date=None):
    """
    Atomically assigns the next sequential daily queue number for target_date (defaults to today's clinic date).
    Must be called inside or will open a transaction.atomic() block locking that date's rows.
    Each calendar day starts at Number 01 (queue_number = 1).
    """
    from django.db import transaction
    from django.db.models import Max
    from django.utils import timezone

    if target_date is None:
        target_date = appointment.preferred_date or timezone.localdate()

    with transaction.atomic():
        # Lock any existing rows for target_date to prevent race conditions under concurrent requests
        existing_for_day = list(
            Appointment.objects.select_for_update()
            .filter(queue_date=target_date)
            .values_list('queue_number', flat=True)
        )
        valid_numbers = [n for n in existing_for_day if n is not None]
        next_queue = 1 if not valid_numbers else (max(valid_numbers) + 1)
        appointment.queue_number = next_queue
        appointment.queue_date = target_date
        appointment.queue_assigned_at = timezone.now()
    return next_queue


def get_next_waiting_appointment(target_date=None):
    """
    Identifies the next eligible waiting patient in today's active queue (first-confirmed, first-served).
    """
    from django.utils import timezone
    if target_date is None:
        target_date = timezone.localdate()
    return (
        Appointment.objects.filter(
            queue_date=target_date,
            queue_number__isnull=False,
            status__in=[Appointment.STATUS_CONFIRMED, Appointment.STATUS_VERIFIED]
        )
        .select_related('patient', 'dentist')
        .order_by('queue_number', 'queue_assigned_at', 'id')
        .first()
    )


@login_required
@require_POST
def update_appointment_status(request, appointment_id):
    """
    Updates appointment status with role validation and atomic queue synchronization:
    - Staff / Admin: can set to confirmed, called, serving, completed, cancelled, no_show, or assign dentist
    - Dentist: can mark assigned appointment as called, serving (being catered), completed, or cancelled
    - Patient: can cancel own requested appointment
    """
    from django.db import transaction
    from django.utils import timezone

    user = request.user

    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    new_status = data.get('status')
    if new_status:
        new_status = str(new_status).strip().upper()
    dentist_id = data.get('dentist_id')
    cancellation_reason = data.get('cancellation_reason', '')

    valid_statuses = [choice[0] for choice in Appointment.STATUS_CHOICES]
    if new_status and new_status not in valid_statuses:
        return JsonResponse({'status': 'error', 'message': f'Invalid status: {new_status}'}, status=400)

    with transaction.atomic():
        appointment = get_object_or_404(
            Appointment.objects.select_for_update(of=('self',)).select_related('patient', 'dentist'),
            id=appointment_id
        )

        # Permission verification
        if user.is_patient:
            if appointment.patient != user:
                return HttpResponseForbidden("Access Denied: You cannot modify another patient's appointment.")
            if new_status != Appointment.STATUS_CANCELLED:
                return HttpResponseForbidden("Access Denied: Patients may only request cancellation.")
            if appointment.status in [Appointment.STATUS_COMPLETED, Appointment.STATUS_SERVING]:
                return JsonResponse({'status': 'error', 'message': 'Cannot cancel an appointment that is already in consultation or completed.'}, status=400)
        elif user.is_dentist:
            if appointment.dentist and appointment.dentist != user:
                return HttpResponseForbidden("Access Denied: You can only update appointments assigned to you.")
            if not appointment.dentist and new_status in [Appointment.STATUS_CALLED, Appointment.STATUS_SERVING, Appointment.STATUS_COMPLETED]:
                # Auto-assign to this on-duty dentist when calling/catering an unassigned queue item
                appointment.dentist = user
            if new_status not in [
                Appointment.STATUS_CALLED,
                Appointment.STATUS_SERVING,
                Appointment.STATUS_COMPLETED,
                Appointment.STATUS_CANCELLED,
                Appointment.STATUS_NO_SHOW,
            ]:
                return HttpResponseForbidden("Access Denied: Dentists can only mark consultations called, serving, completed, no-show, or cancelled.")
        elif not (user.is_staff_member or user.is_admin or user.is_superadmin):
            return HttpResponseForbidden("Access Denied.")

        old_status = appointment.status

        # Data Integrity Guard: Completed or Cancelled appointments cannot return to active queue
        active_queue_statuses = [
            Appointment.STATUS_PENDING,
            Appointment.STATUS_VERIFIED,
            Appointment.STATUS_CONFIRMED,
            Appointment.STATUS_CALLED,
            Appointment.STATUS_SERVING,
        ]
        if old_status == Appointment.STATUS_COMPLETED and new_status and new_status != Appointment.STATUS_COMPLETED:
            return JsonResponse({
                'status': 'error',
                'message': f"Cannot return completed appointment ({appointment.queue_display or appointment.appointment_ref}) to active queue."
            }, status=400)

        if old_status == Appointment.STATUS_CANCELLED and new_status in active_queue_statuses:
            return JsonResponse({
                'status': 'error',
                'message': 'Cancelled appointments cannot return to the active waiting queue.'
            }, status=400)

        # Prevent calling a patient who is already being catered to (SERVING)
        if old_status == Appointment.STATUS_SERVING and new_status == Appointment.STATUS_CALLED:
            return JsonResponse({
                'status': 'error',
                'message': f"Patient {appointment.queue_display or appointment.appointment_ref} is already being catered to."
            }, status=400)

        # Prevent duplicate SERVING conflicts when another dentist is already catering to this patient
        if new_status in [Appointment.STATUS_CALLED, Appointment.STATUS_SERVING]:
            if (
                old_status == Appointment.STATUS_SERVING
                and appointment.served_by_id
                and appointment.served_by_id != user.id
                and not (user.is_admin or user.is_superadmin or user.is_staff_member)
            ):
                return JsonResponse({
                    'status': 'error',
                    'message': f"Patient {appointment.queue_display or appointment.appointment_ref} is already being catered to by another clinician."
                }, status=409)

        # Optional dentist assignment by Staff or Admin
        if dentist_id and (user.is_staff_member or user.is_admin or user.is_superadmin):
            dentist_user = User.objects.filter(id=dentist_id, role=User.ROLE_DENTIST, status=User.STATUS_ACTIVE).first()
            if not dentist_user:
                return JsonResponse({'status': 'error', 'message': 'Selected dentist was not found.'}, status=400)
            if not dentist_user.is_on_duty and not (user.is_admin or user.is_superadmin):
                return JsonResponse({
                    'status': 'error',
                    'message': f"Cannot assign: Dr. {dentist_user.get_full_name() or dentist_user.username} is currently OFF DUTY and unavailable."
                }, status=400)
            appointment.dentist = dentist_user

        now = timezone.now()
        if new_status:
            appointment.status = new_status
            if new_status == Appointment.STATUS_CONFIRMED:
                appointment.confirmed_by = user
                appointment.confirmed_at = now
                if not appointment.queue_number:
                    assign_daily_queue_number(appointment, target_date=appointment.preferred_date or timezone.localdate())
            elif new_status == Appointment.STATUS_CALLED:
                if not appointment.queue_number:
                    assign_daily_queue_number(appointment, target_date=appointment.preferred_date or timezone.localdate())
                appointment.called_by = user
                appointment.called_at = now
            elif new_status == Appointment.STATUS_SERVING:
                if not appointment.queue_number:
                    assign_daily_queue_number(appointment, target_date=appointment.preferred_date or timezone.localdate())
                if not appointment.called_by_id:
                    appointment.called_by = user
                    appointment.called_at = now
                appointment.served_by = user
                appointment.served_at = now
            elif new_status == Appointment.STATUS_COMPLETED:
                appointment.completed_by = user
                appointment.completed_at = now
            elif new_status in (Appointment.STATUS_CANCELLED, Appointment.STATUS_REJECTED, Appointment.STATUS_NO_SHOW):
                appointment.cancelled_at = now

        if cancellation_reason:
            appointment.cancellation_reason = cancellation_reason

        appointment.save()

    if old_status != appointment.status:
        notify_appointment_status_change(appointment, old_status, appointment.status, actor=user, request=request)

    log_activity(
        'UPDATE_APPOINTMENT_STATUS',
        user=user,
        entity_type='Appointment',
        entity_id=appointment.appointment_ref,
        details=f"Status changed from {old_status} to {appointment.status} [{appointment.queue_display or 'No Queue'}]",
        request=request
    )

    next_patient_payload = None
    if appointment.status in [Appointment.STATUS_COMPLETED, Appointment.STATUS_CANCELLED, Appointment.STATUS_NO_SHOW]:
        next_waiting = get_next_waiting_appointment(appointment.queue_date or timezone.localdate())
        if next_waiting:
            next_patient_payload = {
                'id': next_waiting.id,
                'ref': next_waiting.appointment_ref,
                'queue_number': next_waiting.queue_number,
                'queue_number_str': next_waiting.queue_display,
                'patient': next_waiting.patient.get_full_name() or next_waiting.patient.email,
                'service': next_waiting.service,
                'status': next_waiting.status,
                'status_display': next_waiting.get_status_display(),
            }

    return JsonResponse({
        'status': 'ok',
        'message': f"Appointment {appointment.appointment_ref} ({appointment.queue_display or 'Unqueued'}) updated to {appointment.get_status_display()}.",
        'new_status': appointment.status,
        'new_status_display': appointment.get_status_display(),
        'queue_number': appointment.queue_number,
        'queue_number_str': appointment.queue_display or '--',
        'dentist_id': appointment.dentist_id,
        'dentist_name': f"Dr. {appointment.dentist.get_full_name() or appointment.dentist.username}" if appointment.dentist else 'General Triage',
        'next_patient': next_patient_payload,
    })

from .models import VideoCallRequest

@login_required
@require_POST
def create_video_call(request):
    """Video calls and emergency telehealth features have been retired."""
    return JsonResponse({'status': 'error', 'message': 'Video call functionality has been retired.'}, status=410)

@login_required
def get_video_calls(request):
    """Video calls have been retired; return empty list for any lingering callers."""
    return JsonResponse({'status': 'ok', 'calls': []})

@login_required
@require_POST
def update_video_call_status(request, call_id):
    """Video calls have been retired."""
    return JsonResponse({'status': 'error', 'message': 'Video call functionality has been retired.'}, status=410)

from django.utils import timezone
from django.db import transaction
from django.db.models import Max
from django.db import models

@login_required
@require_POST
def verify_appointment(request, appointment_id):
    if not (request.user.is_staff_member or request.user.is_admin):
        return HttpResponseForbidden("Access Denied.")
    
    appointment = get_object_or_404(Appointment, id=appointment_id)
    if appointment.status == Appointment.STATUS_VERIFIED:
        return JsonResponse({'status': 'ok', 'message': 'Appointment is already verified.'})
    if appointment.status != Appointment.STATUS_PENDING:
        return JsonResponse({'status': 'error', 'message': 'Appointment is not in PENDING state.'}, status=400)
    
    appointment.status = Appointment.STATUS_VERIFIED
    appointment.verified_by = request.user
    appointment.verification_timestamp = timezone.now()
    appointment.save()
    notify_appointment_status_change(appointment, Appointment.STATUS_PENDING, Appointment.STATUS_VERIFIED, actor=request.user, request=request)
    return JsonResponse({'status': 'ok', 'message': 'Appointment verified successfully.'})

@login_required
@require_POST
def confirm_appointment(request, appointment_id):
    if not (request.user.is_staff_member or request.user.is_admin or request.user.is_superadmin):
        return HttpResponseForbidden("Access Denied.")
        
    try:
        with transaction.atomic():
            appointment = Appointment.objects.select_for_update().get(id=appointment_id)
            if appointment.status not in [Appointment.STATUS_VERIFIED, Appointment.STATUS_PENDING]:
                return JsonResponse({'status': 'error', 'message': f'Appointment cannot be confirmed from status {appointment.status}.'}, status=400)
            
            # Auto-verify if still in PENDING state
            if appointment.status == Appointment.STATUS_PENDING:
                appointment.verified_by = request.user
                appointment.verification_timestamp = timezone.now()
            
            target_date = appointment.preferred_date or timezone.localdate()

            # Optional dentist assignment during confirmation
            req_data = {}
            try:
                req_data = json.loads(request.body)
            except Exception:
                req_data = request.POST
            dentist_id = req_data.get('dentist_id')
            if dentist_id:
                dentist_user = User.objects.filter(id=dentist_id, role=User.ROLE_DENTIST, status=User.STATUS_ACTIVE).first()
                if not dentist_user:
                    return JsonResponse({'status': 'error', 'message': 'Selected dentist was not found.'}, status=400)
                if not dentist_user.is_on_duty and not (request.user.is_admin or request.user.is_superadmin):
                    return JsonResponse({
                        'status': 'error',
                        'message': f"Cannot assign: Dr. {dentist_user.get_full_name() or dentist_user.username} is currently OFF DUTY and unavailable."
                    }, status=400)
                appointment.dentist = dentist_user
            
            old_st = appointment.status
            appointment.status = Appointment.STATUS_CONFIRMED
            appointment.confirmed_by = request.user
            appointment.confirmed_at = timezone.now()
            if appointment.queue_number and appointment.queue_date == target_date:
                next_queue = appointment.queue_number
            else:
                next_queue = assign_daily_queue_number(appointment, target_date=target_date)
            appointment.save()
            notify_appointment_status_change(appointment, old_st, Appointment.STATUS_CONFIRMED, actor=request.user, request=request)
            
            return JsonResponse({
                'status': 'ok', 
                'message': f'Appointment confirmed ({appointment.queue_display}).',
                'queue_number': next_queue,
                'queue_number_str': appointment.queue_display,
            })
    except Appointment.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Appointment not found.'}, status=404)


@dentist_required
@require_POST
def claim_appointment(request, appointment_id):
    """
    Allows an on-duty dentist to accept/claim an unassigned patient appointment.
    """
    dentist_user = request.user
    if not dentist_user.is_on_duty and not dentist_user.is_admin:
        return JsonResponse({
            'status': 'error',
            'message': 'Cannot accept appointment: You are currently OFF DUTY. Please switch your status to On Duty before accepting patient appointments.'
        }, status=400)

    appointment = get_object_or_404(Appointment, id=appointment_id)
    if appointment.dentist and appointment.dentist != dentist_user:
        return JsonResponse({
            'status': 'error',
            'message': f'This appointment is already assigned to Dr. {appointment.dentist.get_full_name() or appointment.dentist.username}.'
        }, status=400)

    if appointment.status in [Appointment.STATUS_COMPLETED, Appointment.STATUS_CANCELLED]:
        return JsonResponse({
            'status': 'error',
            'message': f'Cannot accept an appointment with status {appointment.get_status_display()}.'
        }, status=400)

    appointment.dentist = dentist_user
    appointment.save(update_fields=['dentist', 'updated_at'])

    log_activity(
        'CLAIM_APPOINTMENT',
        user=dentist_user,
        entity_type='Appointment',
        entity_id=appointment.appointment_ref,
        details=f"Dr. {dentist_user.get_full_name() or dentist_user.username} accepted appointment {appointment.appointment_ref}",
        request=request
    )

    return JsonResponse({
        'status': 'ok',
        'message': f"Appointment {appointment.appointment_ref} successfully assigned to you.",
        'appointment_id': appointment.id
    })

@login_required
def scan_qr(request):
    """
    Staff-side QR Code reader endpoint.
    Validates appointment token, enforces staff authorization, records check-in event,
    triggers patient notification, and prevents duplicate check-in notifications.
    """
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Invalid method.'}, status=405)

    user = request.user
    if not (user.is_staff_member or user.is_admin or user.is_superadmin or user.is_dentist):
        return JsonResponse({
            'status': 'error',
            'message': 'Access Denied: Staff authorization required to scan check-in QR codes.'
        }, status=403)

    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    qr_token = (data.get('qr_token') or '').strip()
    if not qr_token:
        return JsonResponse({'status': 'error', 'message': 'qr_token is required.'}, status=400)

    appointment = Appointment.objects.filter(qr_token=qr_token).select_related('patient', 'dentist').first()
    if not appointment:
        return JsonResponse({'status': 'error', 'message': 'Invalid QR token. No matching appointment found.'}, status=404)

    if appointment.status in [Appointment.STATUS_CANCELLED, Appointment.STATUS_REJECTED]:
        return JsonResponse({
            'status': 'error',
            'message': f"Cannot check in: Appointment {appointment.appointment_ref} is {appointment.get_status_display().lower()}."
        }, status=400)

    # Date and time formatting for notification
    date_formatted = appointment.preferred_date.strftime('%B %d, %Y')
    time_formatted = appointment.preferred_time or 'Scheduled Consultation'
    checkin_notification = f"Your visit has been checked in successfully. Your clinic visit for {date_formatted} at {time_formatted} has been recorded."

    is_new_checkin = False
    if appointment.status == Appointment.STATUS_PENDING:
        # Record the check-in event
        old_status = appointment.status
        appointment.status = Appointment.STATUS_VERIFIED
        appointment.verified_by = user
        appointment.verification_timestamp = timezone.now()
        appointment.save(update_fields=['status', 'verified_by', 'verification_timestamp', 'updated_at'])

        notify_appointment_status_change(appointment, old_status, Appointment.STATUS_VERIFIED, actor=user, request=request)

        log_activity(
            'QR_CHECKIN_VERIFIED',
            user=user,
            entity_type='Appointment',
            entity_id=appointment.appointment_ref,
            details=f"Visit check-in recorded via staff QR scan for Patient {appointment.patient.email} (Appt #{appointment.id})",
            request=request
        )
        is_new_checkin = True

    return JsonResponse({
        'status': 'ok',
        'is_new_checkin': is_new_checkin,
        'already_checked_in': not is_new_checkin,
        'message': 'Visit check-in recorded successfully.' if is_new_checkin else 'Patient visit was already checked in.',
        'notification_message': checkin_notification,
        'appointment': {
            'id': appointment.id,
            'ref': appointment.appointment_ref,
            'status': appointment.status,
            'status_display': appointment.get_status_display(),
            'queue_number': appointment.queue_number,
            'queue_number_str': appointment.queue_display or '--',
            'qr_token': appointment.qr_token,
            'patient': appointment.patient.get_full_name() or appointment.patient.email,
            'patient_id': appointment.patient.id,
            'service': appointment.service,
            'preferred_date': appointment.preferred_date.strftime('%b %d, %Y') if appointment.preferred_date else '',
            'preferred_date_full': date_formatted,
            'preferred_time': appointment.preferred_time or '',
            'verification_timestamp': appointment.verification_timestamp.isoformat() if appointment.verification_timestamp else None,
            'checkin_message': checkin_notification,
        }
    })

@login_required
def search_appointments(request):
    query = request.GET.get('q', '').strip()
    user = request.user
    
    if user.is_patient:
        qs = Appointment.objects.filter(patient=user)
    elif user.is_dentist:
        qs = Appointment.objects.filter(dentist=user)
    elif user.is_staff_member or user.is_admin or user.is_superadmin:
        qs = Appointment.objects.all()
    else:
        return HttpResponseForbidden("Access Denied.")

    if query:
        qs = qs.filter(
            models.Q(appointment_ref__icontains=query) |
            models.Q(patient__email__icontains=query) |
            models.Q(patient__first_name__icontains=query) |
            models.Q(patient__last_name__icontains=query)
        )
    appointments = qs[:20]
    
    results = []
    for a in appointments:
        results.append({
            'id': a.id,
            'ref': a.appointment_ref,
            'patient': a.patient.get_full_name() or a.patient.email,
            'status': a.status,
            'date': str(a.preferred_date)
        })
    return JsonResponse({'status': 'ok', 'results': results})

@login_required
def queue_portal(request):
    """
    Dedicated Queuing Portal for waiting area display and queue management.
    """
    today = timezone.localdate()
    return render(request, 'appointments/queue_portal.html', {
        'today': today,
        'today_formatted': today.strftime('%A, %B %d, %Y'),
    })

@login_required
def queue_today(request):
    """
    Returns today's active queue for the Queueing Portal, Staff Portal, Dentist Portal, and Patient Portal.
    - Strictly filters by today's calendar date (queue_date=today).
    - Excludes COMPLETED, CANCELLED, REJECTED, and NO_SHOW from the active queue list so catered patients
      are automatically removed from the active display upon completion while remaining in the database.
    - Formats queue numbers strictly as 'Number XX' (two digits, no '#').
    """
    today = timezone.localdate()

    # Count completed appointments for today from the database (preserved for history/reporting)
    completed_count = Appointment.objects.filter(
        queue_date=today,
        status=Appointment.STATUS_COMPLETED
    ).count()

    # Active queue only includes today's Waiting (CONFIRMED/VERIFIED), Called (CALLED), and Being Catered (SERVING)
    active_statuses = [
        Appointment.STATUS_CONFIRMED,
        Appointment.STATUS_VERIFIED,
        Appointment.STATUS_CALLED,
        Appointment.STATUS_SERVING,
    ]
    appointments = (
        Appointment.objects.filter(
            models.Q(queue_date=today) | models.Q(queue_date__isnull=True, preferred_date=today),
            queue_number__isnull=False,
            status__in=active_statuses,
        )
        .select_related('patient', 'dentist')
        .order_by('queue_number', 'queue_assigned_at', 'id')
    )

    results = []
    serving_item = None
    called_item = None
    next_waiting_item = None
    waiting_count = 0

    is_clinical_staff = (
        request.user.is_dentist or request.user.is_staff_member or request.user.is_admin or request.user.is_superadmin
    )

    for a in appointments:
        is_own_ticket = (a.patient_id == request.user.id)
        formatted_num = Appointment.format_queue_number(a.queue_number) or "--"
        if is_clinical_staff or is_own_ticket:
            raw_name = a.patient.get_full_name() or a.patient.username
            dentist_name = f"Dr. {a.dentist.get_full_name() or a.dentist.username}" if a.dentist else "General Triage"
            service_name = a.service or "Dental Consultation"
            time_str = a.queue_assigned_at.strftime('%I:%M %p') if a.queue_assigned_at else (a.preferred_time or '')
            item = {
                'id': a.id,
                'queue_number': a.queue_number,
                'queue_number_str': formatted_num,
                'ref': a.appointment_ref,
                'patient': raw_name,
                'service': service_name,
                'dentist': dentist_name,
                'dentist_id': a.dentist_id,
                'status': a.status,
                'status_display': a.get_status_display(),
                'time': time_str,
                'is_own': is_own_ticket,
            }
        else:
            # F-16: Strict data minimization for other patients' queue tickets when viewed by a patient:
            # expose ONLY queue_number, queue_number_str, and status — never expose other patients'
            # names, clinical treatment/service, reference codes, or internal database IDs.
            item = {
                'queue_number': a.queue_number,
                'queue_number_str': formatted_num,
                'patient': 'Queued Patient',
                'service': 'Clinic Visit',
                'dentist': 'Clinic Consultation Room',
                'status': a.status,
                'status_display': a.get_status_display(),
                'is_own': False,
            }

        if a.status == Appointment.STATUS_SERVING and not serving_item:
            serving_item = item
        elif a.status == Appointment.STATUS_CALLED and not called_item:
            called_item = item
        elif a.status in [Appointment.STATUS_CONFIRMED, Appointment.STATUS_VERIFIED]:
            waiting_count += 1
            if not next_waiting_item:
                next_waiting_item = item

        results.append(item)

    # If no patient is marked SERVING yet, highlight the currently CALLED patient in the main banner
    banner_serving = serving_item or called_item

    return JsonResponse({
        'status': 'ok',
        'queue_date': today.isoformat(),
        'queue': results,
        'total': len(results) + completed_count,
        'active_count': len(results),
        'waiting_count': waiting_count,
        'completed_count': completed_count,
        'serving': banner_serving,
        'called': called_item,
        'next_waiting': next_waiting_item,
    })


@login_required
def video_call_state(request, call_id):
    """Video calls have been retired."""
    return JsonResponse({'status': 'error', 'message': 'Video calls have been retired.', 'call_status': 'ended'}, status=410)


@login_required
def pending_updates(request):
    """
    Live polling endpoint for staff dashboard.
    Returns:
    - total pending count
    - latest pending appointment id
    - new appointments since 'since_id'
    - available dentists list for instant assignment
    """
    user = request.user
    if not (user.is_staff_member or user.is_admin or user.is_dentist):
        return HttpResponseForbidden("Access Denied.")

    from django.db.models import Case, When, Value, IntegerField, Max

    priority_order = Case(
        When(priority=Appointment.PRIORITY_URGENT, then=Value(1)),
        When(priority=Appointment.PRIORITY_HIGH, then=Value(2)),
        When(priority=Appointment.PRIORITY_NORMAL, then=Value(3)),
        When(priority=Appointment.PRIORITY_LOW, then=Value(4)),
        default=Value(3),
        output_field=IntegerField()
    )

    since_id = request.GET.get('since_id')
    try:
        since_id = int(since_id) if since_id is not None else 0
    except (ValueError, TypeError):
        since_id = 0

    pending_qs = Appointment.objects.filter(
        status=Appointment.STATUS_PENDING
    ).select_related('patient').annotate(
        priority_rank=priority_order
    ).order_by('priority_rank', 'preferred_date', '-created_at')

    total_count = pending_qs.count()
    latest_id = Appointment.objects.filter(status=Appointment.STATUS_PENDING).aggregate(Max('id'))['id__max'] or 0

    new_items = []
    if since_id > 0:
        new_qs = Appointment.objects.filter(
            status=Appointment.STATUS_PENDING,
            id__gt=since_id
        ).select_related('patient').annotate(
            priority_rank=priority_order
        ).order_by('priority_rank', '-id')

        for a in new_qs:
            new_items.append({
                'id': a.id,
                'ref': a.appointment_ref,
                'patient_name': a.patient.get_full_name() or a.patient.email,
                'patient_email': a.patient.email,
                'patient_phone': a.patient.phone or '',
                'service': a.service,
                'preferred_date': a.preferred_date.strftime('%b %d, %Y'),
                'preferred_time': a.preferred_time,
                'priority': a.priority,
                'priority_display': a.get_priority_display(),
                'is_urgent': a.priority in [Appointment.PRIORITY_URGENT, Appointment.PRIORITY_HIGH],
                'notes': a.notes or '',
                'created_at': a.created_at.strftime('%I:%M %p')
            })

    dentists = User.objects.filter(
        role=User.ROLE_DENTIST,
        status=User.STATUS_ACTIVE
    ).order_by('-is_on_duty', 'first_name')

    dentist_list = []
    for d in dentists:
        dentist_list.append({
            'id': d.id,
            'name': d.get_full_name() or d.username,
            'is_on_duty': d.is_on_duty
        })

    return JsonResponse({
        'status': 'ok',
        'pending_count': total_count,
        'latest_id': latest_id,
        'has_new': len(new_items) > 0,
        'new_appointments': new_items,
        'dentists': dentist_list
    })


@login_required
@require_POST
def update_appointment_priority(request, appointment_id):
    """
    Staff / Admin endpoint to prioritize or change the priority level of an appointment.
    """
    if not (request.user.is_staff_member or request.user.is_admin):
        return HttpResponseForbidden("Access Denied.")

    appointment = get_object_or_404(Appointment, id=appointment_id)
    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    new_priority = (data.get('priority') or '').strip().upper()
    valid_priorities = [
        Appointment.PRIORITY_URGENT,
        Appointment.PRIORITY_HIGH,
        Appointment.PRIORITY_NORMAL,
        Appointment.PRIORITY_LOW,
    ]
    if new_priority not in valid_priorities:
        return JsonResponse({'status': 'error', 'message': f'Invalid priority level: {new_priority}'}, status=400)

    old_priority = appointment.priority
    appointment.priority = new_priority
    appointment.save(update_fields=['priority', 'updated_at'])

    log_activity(
        'UPDATE_APPOINTMENT_PRIORITY',
        user=request.user,
        entity_type='Appointment',
        entity_id=appointment.appointment_ref,
        details=f"Priority adjusted from {old_priority} to {new_priority}",
        request=request
    )

    return JsonResponse({
        'status': 'ok',
        'message': f"Appointment {appointment.appointment_ref} prioritized as {appointment.get_priority_display()}.",
        'priority': appointment.priority,
        'priority_display': appointment.get_priority_display()
    })


@login_required
def patient_live_updates(request):
    """
    Real-time polling endpoint for the patient portal.
    Enables instant reflection of staff QR verification, confirmation, queue number assignment,
    dentist assignment, status updates, and visit check-in notifications without reloading the page.
    """
    user = request.user
    today = timezone.localdate()

    appointments = Appointment.objects.filter(patient=user).select_related('dentist').order_by('preferred_date', 'preferred_time', 'created_at')

    from dental_records.models import DentalRecord
    confirmed_count = appointments.filter(status__in=[Appointment.STATUS_CONFIRMED, Appointment.STATUS_CALLED, Appointment.STATUS_SERVING]).count()
    pending_count = appointments.filter(status__in=[Appointment.STATUS_PENDING, Appointment.STATUS_VERIFIED]).count()
    records_count = DentalRecord.objects.filter(patient=user, patient_viewable=True).count()

    today_count = 0
    upcoming_count = 0
    past_count = 0

    items = []
    for a in appointments:
        is_today = (a.preferred_date == today)
        is_upcoming = (a.preferred_date > today)
        is_past = (a.preferred_date < today)

        if is_today:
            today_count += 1
        elif is_upcoming:
            upcoming_count += 1
        else:
            past_count += 1

        date_formatted = a.preferred_date.strftime('%B %d, %Y')
        time_formatted = a.preferred_time or 'Scheduled Consultation'
        is_checked_in = bool(a.verification_timestamp or a.status in [
            Appointment.STATUS_VERIFIED, Appointment.STATUS_CONFIRMED,
            Appointment.STATUS_CALLED, Appointment.STATUS_SERVING, Appointment.STATUS_COMPLETED
        ])
        checkin_message = (
            f"Your visit has been checked in successfully. Your clinic visit for {date_formatted} at {time_formatted} has been recorded."
            if is_checked_in else ""
        )

        items.append({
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
            'queue_number_str': Appointment.format_queue_number(a.queue_number) or '--',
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
            'checkin_message': checkin_message,
            'updated_at': a.updated_at.isoformat()
        })

    # Fetch currently serving or called appointment for today (if any)
    from django.conf import settings
    serving_appt = Appointment.objects.filter(
        queue_date=today,
        status__in=[Appointment.STATUS_SERVING, Appointment.STATUS_CALLED]
    ).order_by('-status', 'queue_number').first()

    # F-16: Only expose full serving details if it is the patient's own appointment;
    # otherwise expose only the queue ticket number.
    if serving_appt:
        if serving_appt.patient_id == user.id:
            now_serving = {
                'id': serving_appt.id,
                'queue_number': serving_appt.queue_number,
                'queue_number_str': serving_appt.queue_display,
                'status': serving_appt.status,
                'status_display': serving_appt.get_status_display(),
                'dentist_name': serving_appt.dentist.get_full_name() or serving_appt.dentist.username if serving_appt.dentist else "Dentist",
                'service': serving_appt.service,
                'is_own': True,
            }
        else:
            now_serving = {
                'queue_number': serving_appt.queue_number,
                'queue_number_str': serving_appt.queue_display,
                'status': serving_appt.status,
                'status_display': serving_appt.get_status_display(),
                'dentist_name': "Consultation Room",
                'is_own': False,
            }
    else:
        now_serving = None

    from config.views import is_phone_service_available
    phone_is_open, _, phone_status_message = is_phone_service_available()

    clinic_info = {
        'name': getattr(settings, 'CLINIC_NAME', 'Rombines Dental Clinic'),
        'phone': getattr(settings, 'CLINIC_PHONE', '09654851397'),
        'mobile': getattr(settings, 'CLINIC_MOBILE', '09654851397'),
        'email': getattr(settings, 'EMAIL_HOST_USER', 'rombines.dental.clinic.bayawan@gmail.com'),
        'address': getattr(settings, 'CLINIC_ADDRESS', 'National Highway Tinago, Bayawan City'),
        'phone_is_open': phone_is_open,
        'phone_status_message': phone_status_message,
        'operating_hours': 'Mon–Fri, 8:00 AM – 5:00 PM PHT',
    }

    return JsonResponse({
        'status': 'ok',
        'today': today.isoformat(),
        'today_formatted': today.strftime('%A, %B %d, %Y'),
        'stats': {
            'confirmed_appointments': confirmed_count,
            'pending_appointments': pending_count,
            'records_count': records_count,
            'today_appointments_count': today_count,
            'upcoming_appointments_count': upcoming_count,
            'past_appointments_count': past_count,
        },
        'now_serving': now_serving,
        'clinic': clinic_info,
        'appointments': items
    })


@login_required
def dentist_live_updates(request):
    """
    Real-time polling endpoint for on-duty dentists.
    Returns latest unassigned visits, active assigned visits, and today's queue synchronization state.
    """
    user = request.user
    if not (user.is_dentist or user.is_admin or user.is_superadmin):
        return HttpResponseForbidden("Access Denied.")

    today = timezone.localdate()

    unassigned = Appointment.objects.filter(
        dentist__isnull=True
    ).exclude(
        status__in=[Appointment.STATUS_COMPLETED, Appointment.STATUS_CANCELLED, Appointment.STATUS_REJECTED, Appointment.STATUS_NO_SHOW]
    ).select_related('patient').order_by('preferred_date', 'queue_number')[:50]

    assigned = Appointment.objects.filter(
        dentist=user
    ).exclude(
        status__in=[Appointment.STATUS_COMPLETED, Appointment.STATUS_CANCELLED, Appointment.STATUS_REJECTED, Appointment.STATUS_NO_SHOW]
    ).select_related('patient').order_by('preferred_date', 'queue_number')

    unassigned_items = [
        {
            'id': a.id,
            'ref': a.appointment_ref,
            'queue_number': a.queue_number,
            'queue_number_str': a.queue_display or '--',
            'patient_name': a.patient.get_full_name() or a.patient.email,
            'patient_phone': a.patient.phone or a.patient.email,
            'service': a.service,
            'preferred_date': a.preferred_date.strftime('%b %d, %Y'),
            'preferred_time': a.preferred_time,
            'status': a.status,
            'status_display': a.get_status_display(),
        }
        for a in unassigned
    ]

    assigned_items = [
        {
            'id': a.id,
            'ref': a.appointment_ref,
            'queue_number': a.queue_number,
            'queue_number_str': a.queue_display or '--',
            'patient_id': a.patient.id,
            'patient_name': a.patient.get_full_name() or a.patient.email,
            'service': a.service,
            'preferred_date': a.preferred_date.strftime('%b %d, %Y'),
            'preferred_time': a.preferred_time,
            'status': a.status,
            'status_display': a.get_status_display(),
            'notes': a.notes or '',
        }
        for a in assigned
    ]

    next_waiting = get_next_waiting_appointment(today)
    next_waiting_payload = None
    if next_waiting:
        next_waiting_payload = {
            'id': next_waiting.id,
            'ref': next_waiting.appointment_ref,
            'queue_number': next_waiting.queue_number,
            'queue_number_str': next_waiting.queue_display,
            'patient_name': next_waiting.patient.get_full_name() or next_waiting.patient.email,
            'service': next_waiting.service,
            'status': next_waiting.status,
            'status_display': next_waiting.get_status_display(),
        }

    return JsonResponse({
        'status': 'ok',
        'unassigned_appointments': unassigned_items,
        'assigned_appointments': assigned_items,
        'unassigned_count': len(unassigned_items),
        'assigned_count': len(assigned_items),
        'next_waiting': next_waiting_payload,
    })




