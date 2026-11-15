from datetime import datetime
from django.utils import timezone
from appointments.models import Appointment
from dental_records.models import DentalRecord


def get_patient_dossier_data(profile):
    """
    Constructs a complete patient dossier dictionary matching the official PDF report.
    Guarantees strict 1:1 consistency between on-screen details and generated PDF dossiers.
    """
    u = profile.user
    full_name = u.get_full_name() or u.username

    # Demographics matching PDF
    dob_str = profile.date_of_birth.strftime("%B %d, %Y") if profile.date_of_birth else "Not recorded"
    dob_input = profile.date_of_birth.strftime("%Y-%m-%d") if profile.date_of_birth else ""
    emergency_str = f"{profile.emergency_contact_name} ({profile.emergency_contact_phone})" if profile.emergency_contact_name else "Not provided"

    # Appointment history matching PDF
    appts_qs = Appointment.objects.filter(patient=u).select_related("dentist").order_by("-preferred_date", "-created_at")
    appointments_list = []
    for a in appts_qs:
        dentist_name = (a.dentist.get_full_name() or a.dentist.username) if a.dentist else "Unassigned"
        q_num = f"#{a.queue_number:03d}" if a.queue_number else "-"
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
    records_qs = DentalRecord.objects.filter(patient=u).select_related("dentist").order_by("-created_at")
    records_list = []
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
        'allergies': profile.allergies or "",
        'allergies_display': profile.allergies or "None reported",
        'medical_history': profile.medical_history or "",
        'medical_history_display': profile.medical_history or "None reported",
        'appointments': appointments_list,
        'dental_records': records_list,
    }
