from datetime import datetime
from django.utils import timezone
from appointments.models import Appointment
from dental_records.models import DentalRecord


def get_patient_dossier_data(profile, viewer=None):
    """
    Constructs a complete patient dossier dictionary matching the official PDF report.
    Guarantees strict 1:1 consistency between on-screen details and generated PDF dossiers.
    When viewer is front-desk staff (not clinical/dentist/admin/own patient), redacts
    clinical history and dental treatment notes per F-05 need-to-know controls.
    """
    u = profile.user
    full_name = u.get_full_name() or u.username

    is_front_desk_only = (
        viewer is not None
        and getattr(viewer, 'role', '') == 'staff'
        and not getattr(viewer, 'is_dentist', False)
        and not getattr(viewer, 'is_admin', False)
        and not getattr(viewer, 'is_superadmin', False)
    )

    # Demographics matching PDF
    dob_str = profile.date_of_birth.strftime("%B %d, %Y") if profile.date_of_birth else "Not recorded"
    dob_input = profile.date_of_birth.strftime("%Y-%m-%d") if profile.date_of_birth else ""
    emergency_str = f"{profile.emergency_contact_name} ({profile.emergency_contact_phone})" if profile.emergency_contact_name else "Not provided"

    # Appointment history matching PDF
    appts_qs = Appointment.objects.filter(patient=u).select_related("dentist").order_by("-preferred_date", "-created_at")
    appointments_list = []
    for a in appts_qs:
        dentist_name = (a.dentist.get_full_name() or a.dentist.username) if a.dentist else "Unassigned"
        q_num = Appointment.format_queue_number(a.queue_number) or "-"
        appointments_list.append({
            'id': a.id,
            'ref': a.appointment_ref,
            'date': a.preferred_date.strftime("%b %d, %Y"),
            'service': a.service,
            'status': a.get_status_display(),
            'status_raw': a.status,
            'queue': q_num,
            'dentist': dentist_name,
            'preferred_time': a.preferred_time or "Normal Hours",
        })

    # Dental / Clinical Treatment records matching PDF
    records_list = []
    if not is_front_desk_only:
        records_qs = DentalRecord.objects.filter(patient=u).select_related("dentist").order_by("-created_at")
        if viewer is not None and getattr(viewer, 'is_patient', False):
            records_qs = records_qs.filter(patient_viewable=True)
        for rec in records_qs:
            tooth_str = f"Tooth #{rec.tooth_number}" if rec.tooth_number else "General"
            dentist_name = (rec.dentist.get_full_name() or rec.dentist.username) if rec.dentist else "Clinic Dentist"
            records_list.append({
                'id': rec.id,
                'title': rec.title,
                'record_type': rec.get_record_type_display(),
                'tooth_number': tooth_str,
                'created_at': rec.created_at.strftime("%b %d, %Y"),
                'dentist': f"Dr. {dentist_name}",
                'clinical_notes': rec.clinical_notes,
                'treatment_plan': rec.treatment_plan or "None outlined",
            })

    allergies_val = "" if is_front_desk_only else (profile.allergies or "")
    allergies_disp = "[Restricted — Clinical Personnel Only]" if is_front_desk_only else (profile.allergies or "None reported")
    med_hist_val = "" if is_front_desk_only else (profile.medical_history or "")
    med_hist_disp = "[Restricted — Clinical Personnel Only]" if is_front_desk_only else (profile.medical_history or "None reported")

    return {
        'profile_id': profile.id,
        'patient_id': profile.patient_id,
        'full_name': full_name,
        'first_name': u.first_name,
        'last_name': u.last_name,
        'email': u.email,
        'phone': u.phone or "",
        'phone_display': u.phone or "Not provided",
        'date_of_birth': dob_input,
        'date_of_birth_display': dob_str,
        'registered_since': profile.created_at.strftime("%b %d, %Y"),
        'address': profile.address or "",
        'address_display': profile.address or "Not provided",
        'emergency_contact_name': profile.emergency_contact_name or "",
        'emergency_contact_phone': profile.emergency_contact_phone or "",
        'emergency_display': emergency_str,
        'allergies': allergies_val,
        'allergies_display': allergies_disp,
        'medical_history': med_hist_val,
        'medical_history_display': med_hist_disp,
        'appointments': appointments_list,
        'dental_records': records_list,
    }
