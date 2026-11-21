import json
from datetime import datetime
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from .models import PatientProfile, DataSubjectRequest
from .services import get_patient_dossier_data
from accounts.models import User
from audit.models import log_activity
from config.security import (
    check_clinical_access_or_break_glass,
    generate_unique_patient_id,
)


@login_required
def list_patients(request):
    """
    Staff, Dentist, and Admin can view patient lists. Patients are denied.
    Dentists see patients assigned to them by default unless searching or admin.
    """
    if request.user.is_patient:
        return HttpResponseForbidden("Access Denied: Patients cannot view the patient directory.")

    query = request.GET.get('q', '').strip()
    patients = PatientProfile.objects.select_related('user').all()
    if query:
        patients = patients.filter(
            user__first_name__icontains=query
        ) | patients.filter(
            user__last_name__icontains=query
        ) | patients.filter(
            user__email__icontains=query
        ) | patients.filter(
            patient_id__icontains=query
        )

    log_activity(
        'VIEW_PATIENT_LIST',
        user=request.user,
        entity_type='PatientProfile',
        details=f"Viewed patient directory (search='{query[:40]}')" if query else "Viewed patient directory",
        request=request,
    )

    return render(request, 'patients/list.html', {'patients': patients, 'query': query})


def _get_target_profile(request, patient_id):
    """
    Object-level access resolver:
    - Patients can ONLY access their own profile.
    - Staff / Dentists / Admins can access requested patient profiles subject to role & care-relationship rules.
    """
    if request.user.is_patient:
        profile = getattr(request.user, 'patient_profile', None)
        if not profile:
            profile, _ = PatientProfile.objects.get_or_create(
                user=request.user,
                defaults={'patient_id': generate_unique_patient_id()}
            )
        return profile

    if patient_id is None:
        return None

    # Try numeric pk first, then patient_id string
    if str(patient_id).isdigit():
        return get_object_or_404(PatientProfile.objects.select_related('user'), id=int(patient_id))
    return get_object_or_404(PatientProfile.objects.select_related('user'), patient_id=str(patient_id))


@login_required
def patient_profile_view(request, patient_id=None):
    """
    Full on-screen Patient Dossier matching the official generated PDF.
    Supports viewing and in-place editing of authorized patient information.
    """
    if patient_id is None and not request.user.is_patient:
        return redirect('patient_list')

    if request.user.is_patient and patient_id is not None:
        own_profile = getattr(request.user, 'patient_profile', None)
        if not own_profile or (str(own_profile.id) != str(patient_id) and str(own_profile.patient_id) != str(patient_id)):
            return HttpResponseForbidden("Access Denied: You can only view your own patient profile.")

    profile = _get_target_profile(request, patient_id)

    # Enforce dentist care-relationship or audited emergency break-glass (F-05)
    if request.user.is_dentist and not (request.user.is_admin or request.user.is_superadmin):
        allowed, err_msg = check_clinical_access_or_break_glass(
            request, request.user, profile.user, target_label=profile.patient_id
        )
        if not allowed:
            return HttpResponseForbidden(err_msg)

    if request.method == 'POST':
        return _handle_profile_update(request, profile)

    log_activity(
        'VIEW_PATIENT_DOSSIER',
        user=request.user,
        entity_type='PatientProfile',
        entity_id=profile.patient_id,
        details=f"Viewed patient dossier {profile.patient_id}",
        request=request,
    )

    dossier = get_patient_dossier_data(profile, viewer=request.user)
    can_edit = (
        request.user.is_staff_member or
        request.user.is_admin or
        request.user.is_superadmin or
        request.user.is_dentist or
        (request.user.is_patient and profile.user == request.user)
    )
    can_edit_clinical = (
        request.user.is_dentist or
        request.user.is_admin or
        request.user.is_superadmin
    )

    return render(request, 'patients/profile.html', {
        'profile': profile,
        'dossier': dossier,
        'can_edit': can_edit,
        'can_edit_clinical': can_edit_clinical,
        'is_staff_view': not request.user.is_patient,
    })


@login_required
@require_http_methods(["GET", "POST"])
def patient_detail_api(request, patient_id):
    """
    Dedicated JSON endpoint for Staff Portal modal:
    GET  -> Returns complete patient dossier data matching PDF (redacted for front-desk staff).
    POST -> Validates and saves edits to patient-related information only.
    """
    if request.user.is_patient:
        own_profile = getattr(request.user, 'patient_profile', None)
        if not own_profile or (str(own_profile.id) != str(patient_id) and str(own_profile.patient_id) != str(patient_id)):
            return JsonResponse({'status': 'error', 'message': 'Access Denied: You cannot inspect other patient records.'}, status=403)

    profile = _get_target_profile(request, patient_id)

    # Enforce dentist care-relationship or audited emergency break-glass (F-05)
    if request.user.is_dentist and not (request.user.is_admin or request.user.is_superadmin):
        allowed = check_clinical_access_or_break_glass(
            request, request.user, profile.user, target_label=profile.patient_id
        )
        if not allowed:
            return JsonResponse({
                'status': 'error',
                'message': 'Access Denied: You are not assigned to this patient. Provide an emergency break-glass reason (at least 10 characters) if cross-coverage access is required.'
            }, status=403)

    if request.method == 'POST':
        return _handle_profile_update(request, profile, is_json=True)

    log_activity(
        'VIEW_PATIENT_DOSSIER_API',
        user=request.user,
        entity_type='PatientProfile',
        entity_id=profile.patient_id,
        details=f"API read of patient dossier {profile.patient_id}",
        request=request,
    )

    dossier = get_patient_dossier_data(profile, viewer=request.user)
    return JsonResponse({
        'status': 'ok',
        'data': dossier,
    })


def _handle_profile_update(request, profile, is_json=False):
    """
    Enforces validation and saves patient-related information only.
    Front-desk staff (ROLE_STAFF) can edit demographic/contact info but CANNOT edit
    clinical medical_history or allergies (F-05).
    """
    is_staff_or_admin = (
        request.user.is_staff_member or
        request.user.is_admin or
        request.user.is_superadmin or
        request.user.is_dentist
    )
    is_clinical_or_admin = (
        request.user.is_dentist or
        request.user.is_admin or
        request.user.is_superadmin
    )
    is_own_profile = (request.user.is_patient and profile.user == request.user)

    if not (is_staff_or_admin or is_own_profile):
        msg = "Access Denied: You are not authorized to edit this patient's records."
        if is_json or request.content_type == 'application/json':
            return JsonResponse({'status': 'error', 'message': msg}, status=403)
        messages.error(request, msg)
        return redirect('patient_list')

    # Parse payload
    if request.content_type == 'application/json':
        try:
            data = json.loads(request.body)
        except Exception:
            data = {}
    else:
        data = request.POST

    # Block front-desk secretary from modifying clinical fields (F-05)
    if request.user.role == User.ROLE_STAFF and not is_clinical_or_admin:
        attempted_allergies = data.get('allergies')
        attempted_med_history = data.get('medical_history')
        if (
            (attempted_allergies is not None and str(attempted_allergies).strip() != (profile.allergies or '').strip()) or
            (attempted_med_history is not None and str(attempted_med_history).strip() != (profile.medical_history or '').strip())
        ):
            msg = "Access Denied: Front-desk staff are not permitted to modify clinical allergies or medical history."
            log_activity(
                'UNAUTHORIZED_CLINICAL_EDIT_BLOCKED',
                user=request.user,
                entity_type='PatientProfile',
                entity_id=profile.patient_id,
                details=f"Staff user attempted to edit clinical fields on {profile.patient_id}",
                request=request,
            )
            if is_json or request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': msg}, status=403)
            messages.error(request, msg)
            return redirect('patient_profile_detail', patient_id=profile.id)

    errors = {}

    # 1. Names (editable by staff/admin)
    if is_staff_or_admin:
        first_name = data.get('first_name', profile.user.first_name).strip()
        last_name = data.get('last_name', profile.user.last_name).strip()
        if not first_name:
            errors['first_name'] = "First name is required."
        else:
            profile.user.first_name = first_name
            profile.user.last_name = last_name

    # 2. Phone
    phone = data.get('phone', profile.user.phone).strip()
    profile.user.phone = phone
    profile.user.save(update_fields=['first_name', 'last_name', 'phone'] if is_staff_or_admin else ['phone'])

    # 3. Date of Birth
    dob_val = data.get('date_of_birth', '').strip()
    if dob_val:
        try:
            parsed_dob = datetime.strptime(dob_val, '%Y-%m-%d').date()
            if parsed_dob > timezone.localdate():
                errors['date_of_birth'] = "Date of birth cannot be in the future."
            else:
                profile.date_of_birth = parsed_dob
        except ValueError:
            errors['date_of_birth'] = "Invalid date format. Please use YYYY-MM-DD."
    elif 'date_of_birth' in data and not dob_val:
        profile.date_of_birth = None

    # 4. Address & Emergency Contact
    profile.address = data.get('address', profile.address).strip()
    profile.emergency_contact_name = data.get('emergency_contact_name', profile.emergency_contact_name).strip()
    profile.emergency_contact_phone = data.get('emergency_contact_phone', profile.emergency_contact_phone).strip()

    # 5. Clinical history (clinical personnel, admin, or patient self-reporting only — F-05)
    if is_clinical_or_admin or is_own_profile:
        if 'allergies' in data:
            profile.allergies = data.get('allergies', '').strip()
        if 'medical_history' in data:
            profile.medical_history = data.get('medical_history', '').strip()

    if errors:
        if is_json or request.content_type == 'application/json':
            return JsonResponse({'status': 'error', 'errors': errors, 'message': 'Please fix the errors.'}, status=400)
        for field, err in errors.items():
            messages.error(request, err)
        return redirect('patient_profile_detail', patient_id=profile.id)

    profile.save()

    log_activity(
        'UPDATE_PATIENT_PROFILE',
        user=request.user,
        entity_type='PatientProfile',
        entity_id=profile.patient_id,
        details=f"Updated details for patient {profile.user.get_full_name() or profile.user.email} ({profile.patient_id})",
        request=request
    )

    updated_dossier = get_patient_dossier_data(profile, viewer=request.user)

    if is_json or request.content_type == 'application/json':
        return JsonResponse({
            'status': 'ok',
            'message': f"Patient record for {updated_dossier['full_name']} updated successfully.",
            'data': updated_dossier
        })

    messages.success(request, f"Patient record for {updated_dossier['full_name']} updated successfully.")
    if request.user.is_patient:
        return redirect('patient_profile')
    return redirect('patient_profile_detail', patient_id=profile.id)


@login_required
def api_patient_data_export(request):
    """
    RA 10173 (Data Privacy Act of 2012) Right to Data Portability / Access (F-22).
    Allows an authenticated patient to download a machine-readable JSON copy of their own personal and clinical data.
    """
    profile = _get_target_profile(request, None)
    if not profile:
        return JsonResponse({'status': 'error', 'message': 'No patient profile found for this account.'}, status=404)

    dossier = get_patient_dossier_data(profile, viewer=request.user)
    export_payload = {
        'exported_at': timezone.now().isoformat(),
        'privacy_framework': 'Republic Act No. 10173 (Philippine Data Privacy Act of 2012)',
        'consent_recorded_at': profile.consent_recorded_at.isoformat() if profile.consent_recorded_at else None,
        'privacy_policy_version': profile.privacy_policy_version,
        'patient_dossier': dossier,
    }

    log_activity(
        'PATIENT_SELF_DATA_EXPORT',
        user=request.user,
        entity_type='PatientProfile',
        entity_id=profile.patient_id,
        details=f"Patient exported their own personal data record ({profile.patient_id})",
        request=request,
    )

    response = JsonResponse(export_payload, json_dumps_params={'indent': 2})
    response['Content-Disposition'] = f'attachment; filename="rombines_patient_data_{profile.patient_id}.json"'
    return response


@login_required
@require_POST
def api_submit_privacy_request(request):
    """
    RA 10173 Data Subject Rights Request endpoint (F-22):
    Supports access, rectification, erasure/blocking, and portability requests.
    """
    try:
        data = json.loads(request.body) if request.content_type == 'application/json' else request.POST
    except Exception:
        data = {}

    raw_type = str(data.get('request_type', '')).strip().upper()
    type_aliases = {
        'ACCESS': DataSubjectRequest.TYPE_ACCESS,
        'PORTABILITY': DataSubjectRequest.TYPE_ACCESS,
        'CORRECTION': DataSubjectRequest.TYPE_CORRECTION,
        'RECTIFICATION': DataSubjectRequest.TYPE_CORRECTION,
        'ERASURE': DataSubjectRequest.TYPE_ERASURE,
        'DELETION': DataSubjectRequest.TYPE_ERASURE,
    }
    request_type = type_aliases.get(raw_type, raw_type)
    details = str(data.get('details', '')).strip()

    valid_types = dict(DataSubjectRequest.TYPE_CHOICES)
    if request_type not in valid_types:
        return JsonResponse({
            'status': 'error',
            'message': f"Invalid request_type. Allowed values: {', '.join(valid_types.keys())}."
        }, status=400)

    if len(details) > 2000:
        return JsonResponse({'status': 'error', 'message': 'Request details cannot exceed 2000 characters.'}, status=400)

    dsr = DataSubjectRequest.objects.create(
        patient=request.user,
        request_type=request_type,
        details=details,
    )

    log_activity(
        'DATA_PRIVACY_REQUEST_SUBMITTED',
        user=request.user,
        entity_type='DataSubjectRequest',
        entity_id=str(dsr.id),
        details=f"Submitted RA 10173 {dsr.get_request_type_display()} request (#{dsr.id})",
        request=request,
    )

    return JsonResponse({
        'status': 'ok',
        'request_id': dsr.id,
        'request_type': dsr.request_type,
        'status_label': dsr.get_status_display(),
        'message': 'Your data privacy request has been logged and routed to the Data Protection Officer.',
    }, status=201)
