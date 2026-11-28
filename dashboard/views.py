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
    elif role in (User.ROLE_DENTIST, User.ROLE_STAFF):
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

    from dashboard.public_images import get_public_site_images_context
    public_images = get_public_site_images_context()
    public_card_images = [
        public_images['about_main'],
        public_images['clinic_card_1'],
        public_images['clinic_card_2'],
        public_images['clinic_card_3'],
    ]

    from feedback.views import compute_feedback_stats
    feedback_stats = compute_feedback_stats()

    return render(request, 'dashboard/admin.html', {
        'stats': stats,
        'feedback_stats': feedback_stats,
        'users': users,
        'appointments': appointments,
        'audit_logs': audit_logs,
        'dentists': dentists,
        'smtp_status': smtp_status,
        'notification_logs': notification_logs,
        'public_images': public_images,
        'public_card_images': public_card_images,
    })


@dentist_required
def dentist_dashboard(request):
    dentist_user = request.user
    is_staff_assist = (dentist_user.role != User.ROLE_DENTIST)

    # Active consultations: dentists see their own; staff/admin in Dentist Workspace see all active clinic consultations
    assigned_qs = Appointment.objects.exclude(
        status__in=[Appointment.STATUS_COMPLETED, Appointment.STATUS_CANCELLED]
    ).select_related('patient', 'patient__patient_profile', 'dentist').order_by('queue_number', 'preferred_date')
    assigned_appointments = assigned_qs if is_staff_assist else assigned_qs.filter(dentist=dentist_user)

    # Unassigned appointments that on-duty dentists or staff can claim/accept
    unassigned = Appointment.objects.filter(
        dentist__isnull=True
    ).exclude(
        status__in=[Appointment.STATUS_COMPLETED, Appointment.STATUS_CANCELLED]
    ).select_related('patient', 'patient__patient_profile').order_by('preferred_date')[:50]

    records_qs = DentalRecord.objects.select_related(
        'patient', 'patient__patient_profile', 'appointment', 'dentist'
    ).order_by('-created_at')
    authored_records = records_qs[:50] if is_staff_assist else records_qs.filter(dentist=dentist_user)[:50]

    from appointments.models import VideoCallRequest
    active_video_calls = VideoCallRequest.objects.filter(status=VideoCallRequest.STATUS_WAITING).select_related('patient')

    # Exclude appointments that already have a DentalRecord
    charted_appt_ids = set(DentalRecord.objects.filter(appointment__isnull=False).values_list('appointment_id', flat=True))

    # Patients awaiting a clinical dental record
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
                'display_label': f"{appt.patient.get_full_name() or appt.patient.email} ({pid}) - {appt.service}" + (f" [{appt.queue_display}]" if appt.queue_number else "")
            })
            seen_patient_ids.add(appt.patient.id)

    charted_patient_ids = set(
        DentalRecord.objects.exclude(status=DentalRecord.STATUS_CANCELLED).values_list('patient_id', flat=True)
    )
    if is_staff_assist:
        related_profiles = PatientProfile.objects.select_related('user').order_by('-created_at')[:50]
    else:
        related_patient_ids = set(
            Appointment.objects.filter(dentist=dentist_user)
            .exclude(status=Appointment.STATUS_CANCELLED)
            .values_list('patient_id', flat=True)
        )
        related_profiles = PatientProfile.objects.select_related('user').filter(user_id__in=related_patient_ids)

    other_patients = []
    for profile in related_profiles:
        if profile.user.id not in seen_patient_ids and profile.user.id not in charted_patient_ids:
            other_patients.append({
                'user': profile.user,
                'user_id': profile.user.id,
                'patient_id': profile.patient_id,
                'appointment_id': '',
                'service': '',
                'queue_number': '',
                'display_label': f"{profile.user.get_full_name() or profile.user.email} ({profile.patient_id})"
            })

    active_inv_items = list(InventoryItem.objects.filter(is_active=True))
    low_stock_items = [i for i in active_inv_items if i.is_low_stock or i.is_out_of_stock][:6]
    dentists = User.objects.filter(role=User.ROLE_DENTIST, status=User.STATUS_ACTIVE).order_by('-is_on_duty', 'first_name')

    return render(request, 'dashboard/dentist.html', {
        'assigned_appointments': assigned_appointments,
        'unassigned_appointments': unassigned,
        'authored_records': authored_records,
        'assigned_patients': assigned_patients,
        'other_patients': other_patients,
        'active_video_calls': active_video_calls,
        'is_on_duty': True if is_staff_assist else dentist_user.is_on_duty,
        'is_staff_assist': is_staff_assist,
        'dentists': dentists,
        'low_stock_items': low_stock_items,
    })


@dentist_required
@require_POST
def toggle_dentist_duty_status(request):
    """
    Allows a dentist (or staff acting on behalf of a busy dentist) to toggle duty status.
    """
    try:
        data = json.loads(request.body)
        new_status = data.get('is_on_duty')
        dentist_id = data.get('dentist_id')
    except Exception:
        new_status = None
        dentist_id = None

    target_user = request.user
    if dentist_id and (request.user.role in (User.ROLE_STAFF, User.ROLE_ADMIN) or request.user.is_superuser):
        target_user = User.objects.filter(id=dentist_id, role=User.ROLE_DENTIST).first() or request.user

    if new_status is not None:
        target_user.is_on_duty = bool(new_status)
    else:
        target_user.is_on_duty = not target_user.is_on_duty

    target_user.duty_updated_at = timezone.now()
    target_user.save(update_fields=['is_on_duty', 'duty_updated_at'])

    status_str = "On Duty" if target_user.is_on_duty else "Off Duty"
    actor_note = (
        f" (updated by {request.user.get_full_name() or request.user.username})"
        if target_user.id != request.user.id else ""
    )
    log_activity(
        'UPDATE_DUTY_STATUS',
        user=request.user,
        entity_type='User',
        entity_id=str(target_user.id),
        details=f"Dr. {target_user.get_full_name() or target_user.username} status set to {status_str}{actor_note}",
        request=request
    )

    return JsonResponse({
        'status': 'ok',
        'dentist_id': target_user.id,
        'is_on_duty': target_user.is_on_duty,
        'message': f"Dr. {target_user.get_full_name() or target_user.username} is now {status_str}."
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

    # Clinical & Dentist Assist workspace data
    active_consultations_qs = Appointment.objects.exclude(
        status__in=[Appointment.STATUS_COMPLETED, Appointment.STATUS_CANCELLED]
    ).select_related('patient', 'dentist').order_by('queue_number', 'preferred_date')
    if request.user.role == User.ROLE_DENTIST:
        active_consultations = active_consultations_qs.filter(dentist=request.user)
    else:
        active_consultations = active_consultations_qs[:30]

    recent_records = DentalRecord.objects.select_related(
        'patient', 'dentist', 'appointment'
    ).order_by('-created_at')[:25]

    patients = PatientProfile.objects.select_related('user').order_by('-created_at')[:50]
    dentists = User.objects.filter(role=User.ROLE_DENTIST, status=User.STATUS_ACTIVE).order_by('-is_on_duty', 'first_name')

    latest_pending_id = Appointment.objects.filter(
        status=Appointment.STATUS_PENDING
    ).aggregate(Max('id'))['id__max'] or 0

    active_items = list(InventoryItem.objects.filter(is_active=True))
    low_stock_items = [i for i in active_items if i.is_low_stock or i.is_out_of_stock]
    low_stock = len(low_stock_items)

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
        'active_consultations': active_consultations,
        'recent_records': recent_records,
        'low_stock_items': low_stock_items[:6],
        'patients': patients,
        'dentists': dentists,
        'active_video_calls': active_video_calls,
        'latest_pending_id': latest_pending_id,
        'default_tab': 'clinical' if request.user.role == User.ROLE_DENTIST else 'frontdesk',
    })


@patient_required
def patient_dashboard(request):
    import json
    from config.security import generate_unique_patient_id
    patient_user = request.user
    profile = getattr(patient_user, 'patient_profile', None)
    if not profile:
        profile, _ = PatientProfile.objects.get_or_create(
            user=patient_user,
            defaults={'patient_id': generate_unique_patient_id()}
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

    completed_visits_count = my_appointments.filter(status=Appointment.STATUS_COMPLETED).count()
    total_non_cancelled = my_appointments.exclude(status=Appointment.STATUS_CANCELLED).count()
    care_progress_pct = int(round((completed_visits_count / total_non_cancelled) * 100)) if total_non_cancelled else 0

    next_visit = my_appointments.filter(
        preferred_date__gte=today
    ).exclude(
        status__in=[Appointment.STATUS_CANCELLED, Appointment.STATUS_COMPLETED]
    ).first()

    active_queue_appt = my_appointments.filter(
        preferred_date=today,
        queue_number__isnull=False
    ).exclude(
        status__in=[Appointment.STATUS_CANCELLED, Appointment.STATUS_COMPLETED]
    ).first()
    active_queue_display = active_queue_appt.queue_display if active_queue_appt else None

    stats = {
        'confirmed_appointments': my_appointments.filter(status=Appointment.STATUS_CONFIRMED).count(),
        'pending_appointments': my_appointments.filter(status=Appointment.STATUS_PENDING).count(),
        'completed_appointments': completed_visits_count,
        'records_count': my_records.count(),
        'today_appointments_count': len(today_appointments),
        'upcoming_appointments_count': len(upcoming_appointments),
        'past_appointments_count': len(past_appointments),
    }

    # F-02: Escape HTML-sensitive characters in JSON string so even direct serialization is safe
    safe_appointments_json = (
        json.dumps(appointments_data)
        .replace('<', '\\u003c')
        .replace('>', '\\u003e')
        .replace('&', '\\u0026')
        .replace('\u2028', '\\u2028')
        .replace('\u2029', '\\u2029')
    )

    return render(request, 'dashboard/patient.html', {
        'profile': profile,
        'appointments': my_appointments,
        'today': today,
        'today_str': today.isoformat(),
        'today_formatted': today.strftime('%A, %B %d, %Y'),
        'today_appointments': today_appointments,
        'upcoming_appointments': upcoming_appointments,
        'past_appointments': past_appointments,
        'appointments_data': appointments_data,
        'appointments_json': safe_appointments_json,
        'records': my_records,
        'dental_records': my_records,
        'stats': stats,
        'next_visit': next_visit,
        'active_queue_display': active_queue_display,
        'care_progress_pct': care_progress_pct,
    })


@admin_required
def admin_public_image_draft(request, slot_key):
    """
    Admin-only endpoint to serve a staged draft preview image before publishing.
    """
    import mimetypes
    from pathlib import Path
    from django.conf import settings
    from django.http import FileResponse, Http404
    from dashboard.models import PublicSiteImage

    slot = PublicSiteImage.objects.filter(slot_key=slot_key).first()
    if not slot or not slot.draft_image_path:
        raise Http404("Draft preview not found.")

    draft_root = (Path(settings.MEDIA_ROOT).resolve() / "public_site" / "drafts").resolve()
    target_path = (Path(settings.MEDIA_ROOT).resolve() / slot.draft_image_path).resolve()
    try:
        target_path.relative_to(draft_root)
    except ValueError:
        raise Http404("Invalid draft path.")

    if not target_path.exists() or not target_path.is_file():
        raise Http404("Draft preview file not found.")

    content_type, _ = mimetypes.guess_type(str(target_path))
    if content_type not in {'image/jpeg', 'image/png', 'image/webp'}:
        content_type = 'application/octet-stream'

    response = FileResponse(open(target_path, 'rb'), content_type=content_type)
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'; img-src 'self'; style-src 'none'; script-src 'none'"
    response['Cache-Control'] = 'no-store'
    return response


@admin_required
@require_POST
def admin_public_image_preview(request, slot_key):
    """
    Validates and stages a replacement image as a draft preview without changing the live public page.
    """
    from dashboard.models import PublicSiteImage
    from dashboard.public_images import (
        ensure_public_image_slots,
        get_public_site_images_context,
        validate_and_store_draft_image,
    )

    ensure_public_image_slots()
    slot = PublicSiteImage.objects.filter(slot_key=slot_key).first()
    if not slot:
        return JsonResponse({'status': 'error', 'message': 'Invalid image slot.'}, status=404)

    uploaded_file = request.FILES.get('image')
    alt_text = request.POST.get('alt_text')
    try:
        validate_and_store_draft_image(slot, uploaded_file, alt_text=alt_text)
    except ValueError as exc:
        return JsonResponse({'status': 'error', 'message': str(exc)}, status=400)

    log_activity(
        'PUBLIC_IMAGE_PREVIEW_STAGED',
        user=request.user,
        entity_type='PublicSiteImage',
        entity_id=slot_key,
        details=f"Admin staged preview image for public slot '{slot_key}'.",
        request=request,
    )

    ctx = get_public_site_images_context()[slot_key]
    return JsonResponse({
        'status': 'ok',
        'message': f"Preview staged for {slot.title}. Review it below and click Publish when ready.",
        'slot': {
            'slot_key': ctx['slot_key'],
            'url': ctx['url'],
            'draft_url': ctx['draft_url'],
            'has_draft': ctx['has_draft'],
            'has_previous': ctx['has_previous'],
            'is_custom': ctx['is_custom'],
        },
    })


@admin_required
@require_POST
def admin_public_image_publish(request, slot_key):
    """
    Publishes the staged draft image to the public landing page while preserving the previous image.
    """
    from dashboard.models import PublicSiteImage
    from dashboard.public_images import (
        ensure_public_image_slots,
        get_public_site_images_context,
        publish_draft_image,
    )

    ensure_public_image_slots()
    slot = PublicSiteImage.objects.filter(slot_key=slot_key).first()
    if not slot:
        return JsonResponse({'status': 'error', 'message': 'Invalid image slot.'}, status=404)

    try:
        publish_draft_image(slot, actor=request.user)
    except ValueError as exc:
        return JsonResponse({'status': 'error', 'message': str(exc)}, status=400)

    log_activity(
        'PUBLIC_IMAGE_PUBLISHED',
        user=request.user,
        entity_type='PublicSiteImage',
        entity_id=slot_key,
        details=f"Admin published new image for public slot '{slot_key}'.",
        request=request,
    )

    ctx = get_public_site_images_context()[slot_key]
    return JsonResponse({
        'status': 'ok',
        'message': f"{slot.title} published to the live website.",
        'slot': {
            'slot_key': ctx['slot_key'],
            'url': ctx['url'],
            'draft_url': ctx['draft_url'],
            'has_draft': ctx['has_draft'],
            'has_previous': ctx['has_previous'],
            'is_custom': ctx['is_custom'],
        },
    })


@admin_required
@require_POST
def admin_public_image_cancel(request, slot_key):
    """
    Discards a staged preview draft without altering the published public image.
    """
    from dashboard.models import PublicSiteImage
    from dashboard.public_images import (
        cancel_draft_image,
        ensure_public_image_slots,
        get_public_site_images_context,
    )

    ensure_public_image_slots()
    slot = PublicSiteImage.objects.filter(slot_key=slot_key).first()
    if not slot:
        return JsonResponse({'status': 'error', 'message': 'Invalid image slot.'}, status=404)

    cancel_draft_image(slot)
    ctx = get_public_site_images_context()[slot_key]
    return JsonResponse({
        'status': 'ok',
        'message': f"Preview changes discarded for {slot.title}. Live image remains unchanged.",
        'slot': {
            'slot_key': ctx['slot_key'],
            'url': ctx['url'],
            'draft_url': ctx['draft_url'],
            'has_draft': ctx['has_draft'],
            'has_previous': ctx['has_previous'],
            'is_custom': ctx['is_custom'],
        },
    })


@admin_required
@require_POST
def admin_public_image_restore(request, slot_key):
    """
    Restores the previous published image (or reverts to the default clinic image).
    """
    from dashboard.models import PublicSiteImage
    from dashboard.public_images import (
        ensure_public_image_slots,
        get_public_site_images_context,
        restore_previous_image,
    )

    ensure_public_image_slots()
    slot = PublicSiteImage.objects.filter(slot_key=slot_key).first()
    if not slot:
        return JsonResponse({'status': 'error', 'message': 'Invalid image slot.'}, status=404)

    to_default = False
    try:
        body = json.loads(request.body) if request.body else {}
        to_default = bool(body.get('to_default', False))
    except Exception:
        to_default = (request.POST.get('to_default', '').lower() == 'true')

    restore_previous_image(slot, actor=request.user, to_default=to_default)
    log_activity(
        'PUBLIC_IMAGE_RESTORED',
        user=request.user,
        entity_type='PublicSiteImage',
        entity_id=slot_key,
        details=f"Admin restored {'default' if to_default else 'previous'} image for '{slot_key}'.",
        request=request,
    )

    ctx = get_public_site_images_context()[slot_key]
    return JsonResponse({
        'status': 'ok',
        'message': f"Restored {'default' if to_default else 'previous'} image for {slot.title}.",
        'slot': {
            'slot_key': ctx['slot_key'],
            'url': ctx['url'],
            'draft_url': ctx['draft_url'],
            'has_draft': ctx['has_draft'],
            'has_previous': ctx['has_previous'],
            'is_custom': ctx['is_custom'],
        },
    })

