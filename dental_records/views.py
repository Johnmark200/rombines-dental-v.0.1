import json
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import render, get_object_or_404, redirect
from django.views.decorators.http import require_POST
from django.db.models import Q
from django.db import transaction
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import DentalRecord
from accounts.models import User
from accounts.decorators import dentist_required, role_required
from audit.models import log_activity
from appointments.models import Appointment
from inventory.models import SupplyConsumption
from inventory.services import (
    record_dental_treatment_supplies,
    reverse_dental_treatment_supplies,
    InsufficientStockError,
    DuplicateSubmissionError
)
from config.security import check_clinical_access_or_break_glass


@login_required
def list_records(request):
    """
    List dental records and patient dental transactions:
    - Patient: only own viewable clinical records
    - Dentist: records for patients under their care (or all if admin/break-glass)
    - Front-desk Staff (ROLE_STAFF): denied access to clinical dental records (F-05)
    - Admin / Superadmin: all clinic patient dental transactions
    """
    user = request.user
    query = request.GET.get('q', '').strip()
    filter_mode = request.GET.get('filter', '').strip()

    if user.is_patient:
        records = DentalRecord.objects.filter(patient=user, patient_viewable=True)
    elif user.is_staff_member and not (user.is_admin or user.is_superadmin or user.is_dentist):
        log_activity(
            'UNAUTHORIZED_CLINICAL_ACCESS_BLOCKED',
            user=user,
            entity_type='DentalRecord',
            details="Blocked front-desk staff access to clinical dental records list (F-05).",
            request=request,
        )
        return HttpResponseForbidden("Access denied: Clinical dental records are restricted to authorized clinicians and administrators.")
    elif user.is_dentist and not (user.is_admin or user.is_superadmin):
        if filter_mode == 'my':
            records = DentalRecord.objects.filter(dentist=user)
        else:
            assigned_patient_ids = Appointment.objects.filter(dentist=user).values_list('patient_id', flat=True)
            records = DentalRecord.objects.filter(
                Q(dentist=user) | Q(patient_id__in=assigned_patient_ids)
            ).distinct()
    else:  # Admin or Superadmin
        records = DentalRecord.objects.all()

    records = records.select_related('patient', 'dentist')

    if query:
        records = records.filter(
            Q(patient__first_name__icontains=query) |
            Q(patient__last_name__icontains=query) |
            Q(patient__email__icontains=query) |
            Q(title__icontains=query) |
            Q(tooth_number__icontains=query) |
            Q(clinical_notes__icontains=query) |
            Q(treatment_plan__icontains=query) |
            Q(dentist__first_name__icontains=query) |
            Q(dentist__last_name__icontains=query)
        )

    log_activity(
        'VIEW_DENTAL_RECORD_LIST',
        user=user,
        entity_type='DentalRecord',
        details=f"Viewed clinical dental records list (filter='{filter_mode}', search='{query[:40]}')",
        request=request,
    )

    return render(request, 'dental_records/list.html', {
        'records': records,
        'query': query,
        'filter_mode': filter_mode
    })


@login_required
def view_record_detail(request, record_id):
    record = get_object_or_404(
        DentalRecord.objects.select_related('patient', 'dentist', 'appointment'),
        id=record_id
    )
    user = request.user

    # Object-level authorization check: IDOR protection for patients
    if user.is_patient and (record.patient != user or not record.patient_viewable):
        return HttpResponseForbidden("Access Denied: You cannot view another patient's medical records.")

    # Front-desk staff cannot view clinical dental records (F-05)
    if user.is_staff_member and not (user.is_admin or user.is_superadmin or user.is_dentist):
        log_activity(
            'UNAUTHORIZED_CLINICAL_ACCESS_BLOCKED',
            user=user,
            entity_type='DentalRecord',
            entity_id=str(record.id),
            details=f"Blocked front-desk staff access to clinical record #{record.id} (F-05).",
            request=request,
        )
        return HttpResponseForbidden("Access Denied: Clinical dental records are restricted to authorized clinicians and administrators.")

    # Dentists must have a care relationship with the patient or provide break-glass reason (F-05)
    if user.is_dentist and not (user.is_admin or user.is_superadmin) and record.dentist != user:
        allowed, err_msg = check_clinical_access_or_break_glass(
            request, user, record.patient, target_label=f"DentalRecord#{record.id}"
        )
        if not allowed:
            return HttpResponseForbidden(err_msg)

    log_activity(
        'VIEW_DENTAL_RECORD_DETAIL',
        user=user,
        entity_type='DentalRecord',
        entity_id=str(record.id),
        details=f"Viewed clinical record #{record.id} ('{record.title}')",
        request=request,
    )

    consumptions = record.supply_consumptions.select_related('item', 'recorded_by').all()
    transactions = record.inventory_transactions.select_related('item', 'performed_by').all()

    return render(request, 'dental_records/detail.html', {
        'record': record,
        'consumptions': consumptions,
        'transactions': transactions,
    })


@dentist_required
@require_POST
def create_record(request):
    """
    Allows licensed dentists (and staff acting in Clinical Assist mode on behalf of an attending dentist)
    to author clinical records.
    """
    if request.user.role == User.ROLE_DENTIST and not request.user.is_on_duty:
        return JsonResponse({
            'status': 'error',
            'message': 'You are currently OFF DUTY. Please set your status to On Duty before recording clinical procedures.'
        }, status=400)

    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    patient_id = data.get('patient_id')
    appointment_id = data.get('appointment_id')
    dentist_id = data.get('dentist_id')
    title = data.get('title', '').strip()
    record_type = data.get('record_type', 'consultation')
    tooth_number = data.get('tooth_number', '').strip()
    clinical_notes = data.get('clinical_notes', '').strip()
    treatment_plan = data.get('treatment_plan', '').strip()
    patient_viewable = data.get('patient_viewable', True)
    supplies_data = data.get('supplies', [])
    idempotency_key = str(data.get('idempotency_key', '')).strip() or None

    if not patient_id or not title or not clinical_notes:
        return JsonResponse({'status': 'error', 'message': 'Patient, title, and clinical notes are required.'}, status=400)

    patient_user = get_object_or_404(User, id=patient_id, role=User.ROLE_PATIENT)
    appointment = None
    if appointment_id:
        appointment = Appointment.objects.filter(id=appointment_id, patient=patient_user).first()
        if not appointment:
            return JsonResponse({'status': 'error', 'message': 'Specified appointment does not belong to this patient.'}, status=400)

    # Resolve attending dentist (supports Staff acting on behalf of a busy dentist)
    attending_dentist = request.user
    if request.user.role != User.ROLE_DENTIST:
        if dentist_id:
            attending_dentist = User.objects.filter(id=dentist_id, role=User.ROLE_DENTIST).first() or request.user
        elif appointment and appointment.dentist:
            attending_dentist = appointment.dentist
        else:
            attending_dentist = (
                User.objects.filter(role=User.ROLE_DENTIST, status=User.STATUS_ACTIVE, is_on_duty=True).first()
                or User.objects.filter(role=User.ROLE_DENTIST, status=User.STATUS_ACTIVE).first()
                or request.user
            )

    if not appointment:
        appointment = Appointment.objects.filter(
            patient=patient_user,
            dentist=attending_dentist,
            status__in=[Appointment.STATUS_CONFIRMED, Appointment.STATUS_SERVING, Appointment.STATUS_VERIFIED, Appointment.STATUS_PENDING]
        ).first()

    # Pre-creation Idempotency Guard: prevent duplicate record authoring on form resubmit
    if idempotency_key:
        existing_consumption = SupplyConsumption.objects.filter(
            idempotency_key=idempotency_key,
            dental_record__patient=patient_user
        ).select_related('dental_record').first()
        if existing_consumption:
            rec = existing_consumption.dental_record
            return JsonResponse({
                'status': 'ok',
                'message': f"Record '{rec.title}' has already been processed.",
                'patient_id': patient_user.id,
                'appointment_id': rec.appointment_id,
                'record': {
                    'id': rec.id,
                    'title': rec.title,
                    'type': rec.get_record_type_display(),
                    'patient': patient_user.get_full_name() or patient_user.email,
                    'tooth': rec.tooth_number or 'General',
                    'notes': rec.clinical_notes,
                    'patient_viewable': rec.patient_viewable,
                    'supplies_consumed': rec.supply_consumptions.count(),
                    'created_at': rec.created_at.strftime('%b %d, %Y')
                }
            })

    try:
        with transaction.atomic():
            record = DentalRecord.objects.create(
                patient=patient_user,
                dentist=attending_dentist,
                appointment=appointment,
                title=title,
                record_type=record_type,
                tooth_number=tooth_number,
                clinical_notes=clinical_notes,
                treatment_plan=treatment_plan,
                patient_viewable=bool(patient_viewable),
                status=DentalRecord.STATUS_COMPLETED
            )

            # Deduct supplies if provided (Option B or customized usage)
            consumptions = record_dental_treatment_supplies(
                dental_record=record,
                supplies_list=supplies_data,
                user=request.user,
                idempotency_key=idempotency_key,
                request=request
            )

            # If linked to appointment, set appointment completed
            if appointment and appointment.status != Appointment.STATUS_COMPLETED:
                appointment.status = Appointment.STATUS_COMPLETED
                appointment.completed_by = request.user
                appointment.completed_at = timezone.now()
                appointment.save(update_fields=['status', 'completed_by', 'completed_at', 'updated_at'])

            log_activity(
                'CREATE_CLINICAL_RECORD',
                user=request.user,
                entity_type='DentalRecord',
                entity_id=str(record.id),
                details=f"Dentist authored record '{title}' for patient {patient_user.email} (Supplies consumed: {len(consumptions)})",
                request=request
            )

    except InsufficientStockError as e:
        return JsonResponse({
            'status': 'error',
            'error_type': 'INSUFFICIENT_STOCK',
            'message': str(e),
            'item_name': e.item_name,
            'requested': e.requested,
            'available': e.available
        }, status=400)
    except ValidationError as e:
        return JsonResponse({'status': 'error', 'message': str(e.message if hasattr(e, 'message') else e)}, status=400)
    except Exception:
        log_activity(
            'CREATE_CLINICAL_RECORD_ERROR',
            user=request.user,
            entity_type='DentalRecord',
            details="Unhandled error while creating clinical record.",
            request=request,
        )
        return JsonResponse({
            'status': 'error',
            'message': 'Failed to save clinical record due to an internal error. Please verify your inputs and try again.'
        }, status=400)

    return JsonResponse({
        'status': 'ok',
        'message': f"Clinical record '{record.title}' created and inventory updated successfully.",
        'patient_id': patient_user.id,
        'appointment_id': appointment.id if appointment else None,
        'record': {
            'id': record.id,
            'title': record.title,
            'type': record.get_record_type_display(),
            'patient': patient_user.get_full_name() or patient_user.email,
            'tooth': record.tooth_number or 'General',
            'notes': record.clinical_notes,
            'patient_viewable': record.patient_viewable,
            'supplies_consumed': len(consumptions),
            'created_at': record.created_at.strftime('%b %d, %Y')
        }
    })


@dentist_required
@require_POST
def update_record(request, record_id):
    """
    Allows dentist to update treatment findings or plan.
    If status transitions to Cancelled, automatically reverses inventory deductions.
    """
    record = get_object_or_404(DentalRecord, id=record_id)
    if not request.user.is_admin and record.dentist != request.user:
        return JsonResponse({'status': 'error', 'message': 'You can only edit records you authored.'}, status=403)

    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    title = data.get('title', record.title).strip()
    tooth_number = data.get('tooth_number', record.tooth_number).strip()
    clinical_notes = data.get('clinical_notes', record.clinical_notes).strip()
    treatment_plan = data.get('treatment_plan', record.treatment_plan).strip()
    patient_viewable = data.get('patient_viewable', record.patient_viewable)
    new_status = (data.get('status') or record.status).strip().lower()
    valid_statuses = [choice[0] for choice in DentalRecord.STATUS_CHOICES]
    if new_status not in valid_statuses:
        return JsonResponse({'status': 'error', 'message': f'Invalid status: {new_status}'}, status=400)

    if not title or not clinical_notes:
        return JsonResponse({'status': 'error', 'message': 'Title and clinical notes cannot be empty.'}, status=400)

    was_cancelled = (record.status != DentalRecord.STATUS_CANCELLED and new_status == DentalRecord.STATUS_CANCELLED)

    with transaction.atomic():
        record.title = title
        record.tooth_number = tooth_number
        record.clinical_notes = clinical_notes
        record.treatment_plan = treatment_plan
        record.patient_viewable = bool(patient_viewable)
        record.status = new_status
        record.save()

        reversed_count = 0
        if was_cancelled:
            reversed_count = reverse_dental_treatment_supplies(
                record,
                user=request.user,
                reason="Treatment record marked as cancelled",
                request=request
            )

        log_activity(
            'UPDATE_CLINICAL_RECORD',
            user=request.user,
            entity_type='DentalRecord',
            entity_id=str(record.id),
            details=f"Updated record '{record.title}' (Status: {record.status})",
            request=request
        )

    msg = f"Clinical record '{record.title}' updated successfully."
    if was_cancelled:
        msg += f" {reversed_count} supply items restored to inventory."

    return JsonResponse({
        'status': 'ok',
        'message': msg,
        'record': {
            'id': record.id,
            'title': record.title,
            'status': record.status,
            'patient_viewable': record.patient_viewable
        }
    })


@dentist_required
@require_POST
def cancel_record(request, record_id):
    """
    Explicitly cancel a treatment record and return consumed supplies back to inventory stock.
    """
    record = get_object_or_404(DentalRecord, id=record_id)
    if not request.user.is_admin and record.dentist != request.user:
        return JsonResponse({'status': 'error', 'message': 'You can only cancel records you authored.'}, status=403)

    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    reason = data.get('reason', 'Cancelled by attending dentist').strip()

    with transaction.atomic():
        record.status = DentalRecord.STATUS_CANCELLED
        record.save(update_fields=['status', 'updated_at'])

        reversed_count = reverse_dental_treatment_supplies(
            record,
            user=request.user,
            reason=reason,
            request=request
        )

    return JsonResponse({
        'status': 'ok',
        'message': f"Record #{record.id} cancelled. Restored {reversed_count} supply items to clinic inventory.",
        'record_id': record.id,
        'status': record.status
    })
