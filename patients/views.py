import json
from datetime import datetime
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .models import PatientProfile
from .services import get_patient_dossier_data
from accounts.models import User
from audit.models import log_activity


@login_required
def list_patients(request):
    """
    Staff, Dentist, and Admin can view patient lists. Patients are denied.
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

    return render(request, 'patients/list.html', {'patients': patients, 'query': query})


def _get_target_profile(request, patient_id):
    """
    Object-level access resolver:
    - Patients can ONLY access their own profile.
    - Staff / Dentists / Admins can access any requested patient profile by numeric id or patient_id string.
    """
    if request.user.is_patient:
        profile = getattr(request.user, 'patient_profile', None)
        if not profile:
            profile, _ = PatientProfile.objects.get_or_create(
                user=request.user,
                defaults={'patient_id': f"RDC-{request.user.id:04d}"}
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

    profile = _get_target_profile(request, patient_id)

    if request.method == 'POST':
        return _handle_profile_update(request, profile)

    dossier = get_patient_dossier_data(profile)
    can_edit = (
        request.user.is_staff_member or
        request.user.is_admin or
        request.user.is_superadmin or
        request.user.is_dentist or
        (request.user.is_patient and profile.user == request.user)
    )

    return render(request, 'patients/profile.html', {
        'profile': profile,
        'dossier': dossier,
        'can_edit': can_edit,
        'is_staff_view': not request.user.is_patient,
    })


@login_required
@require_http_methods(["GET", "POST"])
def patient_detail_api(request, patient_id):
    """
    Dedicated JSON endpoint for Staff Portal modal:
    GET  -> Returns complete patient dossier data matching PDF.
    POST -> Validates and saves edits to patient-related information only.
    """
    if request.user.is_patient and str(getattr(getattr(request.user, 'patient_profile', None), 'id', '')) != str(patient_id):
        return JsonResponse({'status': 'error', 'message': 'Access Denied: You cannot inspect other patient records.'}, status=403)

    profile = _get_target_profile(request, patient_id)

    if request.method == 'POST':
        return _handle_profile_update(request, profile, is_json=True)

    dossier = get_patient_dossier_data(profile)
    return JsonResponse({
        'status': 'ok',
        'data': dossier,
    })


def _handle_profile_update(request, profile, is_json=False):
    """
    Enforces validation and saves patient-related information only.
    System-generated records, appointments, queues, and clinical records are strictly non-editable here.
    """
    # Permission check
    is_staff_or_admin = (
        request.user.is_staff_member or
        request.user.is_admin or
        request.user.is_superadmin or
        request.user.is_dentist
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

    # 5. Clinical history (authorized staff/dentist/admin only)
    if is_staff_or_admin:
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

    updated_dossier = get_patient_dossier_data(profile)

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
