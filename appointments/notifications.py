"""
Transactional SMS and Email notification service for patient appointment updates.
Routes all outbound email notifications through the centralized email service
(config.email_service.send_system_email) and dispatches SMS alerts via Semaphore
or simulation fallback.
"""
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parseaddr

from django.conf import settings

from audit.models import log_activity
from config.email_service import build_clinical_html_email, send_system_email

logger = logging.getLogger("rombines.notifications")


def notify_new_appointment_request(appointment, request=None):
    """
    Dispatches:
      1. Patient Portal — Appointment Request Confirmation email to the patient.
      2. Staff Portal — New Appointment Request Alert email to the clinic notification address.
    """
    patient = appointment.patient
    if not patient:
        return

    patient_email = (patient.email or "").strip()
    patient_phone = patient.phone or getattr(getattr(patient, "patient_profile", None), "phone", "")
    patient_name = patient.get_full_name() or patient.username
    date_str = appointment.preferred_date.strftime("%B %d, %Y")
    time_str = appointment.preferred_time or "Standard Clinic Hours"
    service = appointment.service
    ref = appointment.appointment_ref
    priority_display = appointment.get_priority_display()

    clinic_address = getattr(settings, "CLINIC_ADDRESS", "National Highway Tinago, Bayawan City")
    clinic_phone = getattr(settings, "CLINIC_PHONE", "09654851397")

    # 1. Patient Appointment Request Confirmation Email
    if patient_email and "@" in patient_email:
        patient_subject = f"Appointment Request Received [{ref}] - Rombines Dental Clinic"
        patient_text = (
            f"Dear {patient_name},\n\n"
            f"Thank you for choosing Rombines Dental Clinic. We have received your appointment request ({ref}).\n\n"
            f"Service Requested: {service}\n"
            f"Preferred Date: {date_str}\n"
            f"Preferred Time: {time_str}\n"
            f"Status: Pending Staff Confirmation\n\n"
            f"Our reception team will review your request and send a confirmation email with your assigned queue number shortly.\n\n"
            f"Warm regards,\n"
            f"Rombines Dental Clinic Team\n"
            f"{clinic_address} | Phone: {clinic_phone}"
        )
        patient_html = build_clinical_html_email(
            badge_text="Appointment Request Pending",
            badge_bg="#FEF3C7",
            badge_color="#92400E",
            headline=f"Request Received ({ref})",
            greeting=f"Dear {patient_name},",
            intro_text=(
                "Thank you for scheduling your visit with Rombines Dental Clinic. "
                "Your appointment request has been logged and is awaiting clinic staff review."
            ),
            detail_rows=[
                ("Reference Code", ref),
                ("Clinical Service", service),
                ("Preferred Date", date_str),
                ("Preferred Time", time_str),
                ("Current Status", "Pending Confirmation"),
            ],
            callout_title="What Happens Next?",
            callout_body=(
                "Our front desk team will verify schedule availability and send you a confirmation email "
                "along with your queue number and QR check-in pass."
            ),
        )
        send_system_email(
            recipient_email=patient_email,
            subject=patient_subject,
            text_body=patient_text,
            html_body=patient_html,
            notification_type="APPOINTMENT_REQUEST",
            dedup_key=f"apt_request_patient_{ref}",
            actor=patient,
            entity_type="Appointment",
            entity_id=ref,
            request=request,
        )

    # 2. Staff Portal — New Appointment Request Alert Email (PHI-minimized per F-27)
    _, clinic_inbox = parseaddr(
        getattr(settings, "SERVER_EMAIL", "")
        or getattr(settings, "EMAIL_HOST_USER", "")
        or getattr(settings, "DEFAULT_FROM_EMAIL", "")
    )
    if clinic_inbox and "@" in clinic_inbox:
        has_notes = "Yes (View in authenticated Staff Portal)" if (appointment.notes and appointment.notes.strip()) else "None"
        staff_subject = f"[Staff Alert] New Appointment Request [{ref}]"
        staff_text = (
            f"Rombines Dental Clinic — Staff Portal Alert\n\n"
            f"A new patient appointment request requires triage and confirmation.\n\n"
            f"Reference: {ref}\n"
            f"Patient: {patient_name}\n"
            f"Service: {service}\n"
            f"Preferred Date: {date_str}\n"
            f"Preferred Time: {time_str}\n"
            f"Priority: {priority_display}\n"
            f"Patient Notes: {has_notes}\n\n"
            f"Please sign in to the Staff Portal to review clinical notes and confirm the appointment."
        )
        staff_html = build_clinical_html_email(
            badge_text=f"New Request • {priority_display} Priority",
            badge_bg="#DBEAFE",
            badge_color="#1E40AF",
            headline=f"New Appointment Alert ({ref})",
            greeting="Hello Clinic Reception & Staff,",
            intro_text="A new patient appointment request has been submitted and is awaiting verification in the Staff Portal.",
            detail_rows=[
                ("Reference Code", ref),
                ("Patient Name", patient_name),
                ("Requested Service", service),
                ("Preferred Schedule", f"{date_str} • {time_str}"),
                ("Triage Priority", priority_display),
                ("Clinical Notes", has_notes),
            ],
            callout_title="Privacy & Triage Notice",
            callout_body="To protect patient privacy, clinical notes are only displayed inside the authenticated Staff Portal.",
        )
        send_system_email(
            recipient_email=clinic_inbox,
            subject=staff_subject,
            text_body=staff_text,
            html_body=staff_html,
            notification_type="STAFF_APPOINTMENT_ALERT",
            reply_to=[patient_email] if (patient_email and "@" in patient_email) else None,
            dedup_key=f"apt_request_staff_{ref}",
            actor=patient,
            entity_type="Appointment",
            entity_id=ref,
            request=request,
        )


def notify_appointment_status_change(appointment, old_status, new_status, actor=None, request=None):
    """
    Triggers transactional email (via centralized Gmail SMTP service) and SMS alerts
    to the patient when an appointment transitions to CONFIRMED, VERIFIED, CANCELLED,
    REJECTED, or COMPLETED.
    """
    patient = appointment.patient
    if not patient:
        return

    patient_email = (patient.email or "").strip()
    patient_phone = patient.phone or getattr(getattr(patient, "patient_profile", None), "phone", "")
    patient_name = patient.get_full_name() or patient.username

    date_str = appointment.preferred_date.strftime("%B %d, %Y")
    time_str = appointment.preferred_time or "Scheduled Window"
    service = appointment.service
    ref = appointment.appointment_ref
    formatted_queue = appointment.queue_display
    queue_str = f"Your queue number is {formatted_queue}." if formatted_queue else ""
    dentist_name = (
        f"Dr. {appointment.dentist.get_full_name() or appointment.dentist.username}"
        if appointment.dentist else "Clinic Attending Dentist"
    )

    clinic_address = getattr(settings, "CLINIC_ADDRESS", "National Highway Tinago, Bayawan City")
    clinic_phone = getattr(settings, "CLINIC_PHONE", "09654851397")

    subject = f"Appointment Update [{ref}]: {appointment.get_status_display()} - Rombines Dental Clinic"

    if new_status == "CONFIRMED":
        notif_type = "APPOINTMENT_CONFIRMED"
        message = (
            f"Dear {patient_name},\n\n"
            f"Great news! Your dental appointment ({ref}) has been officially CONFIRMED.\n\n"
            f"Service: {service}\n"
            f"Date: {date_str}\n"
            f"Time Slot: {time_str}\n"
            f"Assigned Dentist: {dentist_name}\n"
            f"{queue_str}\n\n"
            f"Please arrive 10-15 minutes before your scheduled window. You can view your QR check-in code anytime by signing into your Patient Portal.\n\n"
            f"Warm regards,\n"
            f"Rombines Dental Clinic Team\n"
            f"{clinic_address} | Phone: {clinic_phone}"
        )
        html_body = build_clinical_html_email(
            badge_text="Appointment Confirmed",
            badge_bg="#DCFCE7",
            badge_color="#166534",
            headline=f"Appointment Confirmed ({ref})",
            greeting=f"Dear {patient_name},",
            intro_text="Great news! Your dental appointment at Rombines Dental Clinic has been confirmed.",
            detail_rows=[
                ("Reference Code", ref),
                ("Service", service),
                ("Date", date_str),
                ("Time Slot", time_str),
                ("Assigned Dentist", dentist_name),
                ("Queue Number", formatted_queue if formatted_queue else "Assigned at Check-in"),
            ],
            callout_title="Arrival & QR Check-In",
            callout_body=(
                "Please arrive 10–15 minutes prior to your scheduled slot. "
                "Your digital QR check-in code is ready in your Patient Portal."
            ),
        )
        sms_text = f"Rombines Dental Clinic: Your appointment {ref} for {date_str} is CONFIRMED. {queue_str} Check your Patient Portal for details.".strip()

    elif new_status == "VERIFIED":
        notif_type = "APPOINTMENT_CHECKIN"
        message = (
            f"Dear {patient_name},\n\n"
            f"Your visit has been checked in successfully. Your clinic visit for {date_str} at {time_str} has been recorded.\n\n"
            f"Our clinic front desk has verified your arrival ({ref}) for {service}.\n"
            f"Please make yourself comfortable in the waiting area while our team prepares for your consultation.\n\n"
            f"Warm regards,\n"
            f"Rombines Dental Clinic"
        )
        html_body = build_clinical_html_email(
            badge_text="Visit Checked In",
            badge_bg="#DBEAFE",
            badge_color="#1E40AF",
            headline=f"Arrival Verified ({ref})",
            greeting=f"Dear {patient_name},",
            intro_text=f"Your visit has been checked in successfully. Your clinic visit for {date_str} at {time_str} has been recorded.",
            detail_rows=[
                ("Reference Code", ref),
                ("Service", service),
                ("Visit Date", date_str),
                ("Time Slot", time_str),
            ],
            callout_title="Waiting Lounge",
            callout_body="Please make yourself comfortable in the waiting area while our clinical team prepares for your consultation.",
        )
        sms_text = f"Rombines Dental Clinic: Your visit ({ref}) has been checked in for {date_str} at {time_str}."

    elif new_status in ("CANCELLED", "REJECTED"):
        is_rejected = (new_status == "REJECTED")
        notif_type = "APPOINTMENT_REJECTED" if is_rejected else "APPOINTMENT_CANCELLED"
        status_word = "DECLINED / UNABLE TO ACCOMMODATE" if is_rejected else "CANCELLED"
        reason = appointment.cancellation_reason or (
            "The requested slot is unavailable. Please select an alternative date or time."
            if is_rejected else "Cancelled per clinic schedule adjustment."
        )
        message = (
            f"Dear {patient_name},\n\n"
            f"Your appointment ({ref}) for {date_str} has been {status_word}.\n"
            f"Reason: {reason}\n\n"
            f"If you wish to reschedule, please visit our Patient Portal or call our reception directly at {clinic_phone}.\n\n"
            f"Warm regards,\n"
            f"Rombines Dental Clinic"
        )
        html_body = build_clinical_html_email(
            badge_text="Appointment Declined" if is_rejected else "Appointment Cancelled",
            badge_bg="#FEE2E2",
            badge_color="#991B1B",
            headline=f"Appointment {appointment.get_status_display()} ({ref})",
            greeting=f"Dear {patient_name},",
            intro_text=f"Your appointment ({ref}) scheduled for {date_str} has been updated to {appointment.get_status_display()}.",
            detail_rows=[
                ("Reference Code", ref),
                ("Service", service),
                ("Original Date", date_str),
                ("Status", appointment.get_status_display()),
            ],
            callout_title="Reason / Clinic Note",
            callout_body=reason,
            callout_border="#DC2626",
            callout_bg="#FEF2F2",
            footer_note=f"Need to book a new slot? Sign in to the Patient Portal or call us at {clinic_phone}.",
        )
        # Do not include raw free-text clinical/cancellation notes in cleartext SMS (F-27)
        sms_text = (
            f"Rombines Dental Clinic: Your appointment {ref} for {date_str} has been {new_status.lower()}. "
            f"Please sign in to your Patient Portal or call {clinic_phone} for details."
        )

    elif new_status == "COMPLETED":
        notif_type = "APPOINTMENT_COMPLETED"
        message = (
            f"Dear {patient_name},\n\n"
            f"Thank you for visiting Rombines Dental Clinic today! Your consultation for {service} has been marked completed.\n"
            f"Your dentist has updated your authorized clinical records, which are now available in your Patient Portal.\n\n"
            f"Keep smiling!\n"
            f"Rombines Dental Clinic"
        )
        html_body = build_clinical_html_email(
            badge_text="Consultation Completed",
            badge_bg="#DCFCE7",
            badge_color="#166534",
            headline=f"Thank You for Visiting ({ref})",
            greeting=f"Dear {patient_name},",
            intro_text=f"Thank you for visiting Rombines Dental Clinic! Your consultation for {service} is now complete.",
            detail_rows=[
                ("Reference Code", ref),
                ("Treatment / Service", service),
                ("Visit Date", date_str),
                ("Attending Dentist", dentist_name),
            ],
            callout_title="Post-Visit Clinical Records",
            callout_body="Your updated dental chart and clinical notes are now accessible anytime in your Patient Portal.",
        )
        sms_text = "Rombines Dental Clinic: Thank you for your visit today! Your clinical records have been updated in your portal."
    else:
        return

    # 1. Send Email Notification via Centralized Gmail SMTP Service
    if patient_email and "@" in patient_email:
        dedup_token = f"apt_status_{appointment.id}_{new_status}_{appointment.preferred_date}_{appointment.preferred_time}"
        send_system_email(
            recipient_email=patient_email,
            subject=subject,
            text_body=message,
            html_body=html_body,
            notification_type=notif_type,
            dedup_key=dedup_token,
            actor=actor,
            entity_type="Appointment",
            entity_id=ref,
            request=request,
        )

    # 2. Send SMS Notification (Semaphore / Webhook / SMS gateway)
    send_sms_alert(patient_phone, sms_text)

    # 3. Record in Audit Log
    log_activity(
        "PATIENT_NOTIFICATION_DISPATCHED",
        user=actor,
        entity_type="Appointment",
        entity_id=ref,
        details=f"Alert dispatched to {patient_email} ({patient_phone}) for status {new_status}",
        request=request,
    )


def _normalize_ph_phone(phone_number):
    """
    Normalize Philippine mobile numbers to international format (639XXXXXXXXX).
    """
    digits = "".join(filter(str.isdigit, str(phone_number or "")))
    if len(digits) == 11 and digits.startswith("09"):
        return "63" + digits[1:]
    if len(digits) == 10 and digits.startswith("9"):
        return "63" + digits
    return digits


def _resolve_philsms_send_url(endpoint):
    """
    Resolve PhilSMS send endpoint from base URL (e.g. https://dashboard.philsms.com/api/v3/ -> .../sms/send).
    """
    base = (endpoint or "https://dashboard.philsms.com/api/v3/").strip().rstrip("/")
    if base.endswith("/sms/send"):
        return base
    return f"{base}/sms/send"


def send_sms_alert(phone_number, message_text):
    """
    Sends SMS via configured provider (PhilSMS / sms_api_ph or Semaphore) or logs simulation.
    Returns a dict describing the delivery result.
    """
    if not phone_number:
        return {"ok": False, "provider": "none", "error": "Missing phone number"}

    cleaned_phone = "".join(filter(str.isdigit, str(phone_number)))
    provider = (
        getattr(settings, "SMS_DELIVERY_PROVIDER", "")
        or os.environ.get("SMS_DELIVERY_PROVIDER", "semaphore")
    ).strip().lower()
    sms_timeout = int(getattr(settings, "SMS_TIMEOUT", 10) or 10)

    if provider == "sms_api_ph":
        api_key = getattr(settings, "SMS_API_PH_API_KEY", "") or os.environ.get("SMS_API_PH_API_KEY", "")
        endpoint = getattr(settings, "SMS_API_PH_ENDPOINT", "") or os.environ.get(
            "SMS_API_PH_ENDPOINT", "https://dashboard.philsms.com/api/v3/"
        )
        recipient_field = getattr(settings, "SMS_API_PH_RECIPIENT_FIELD", "") or os.environ.get(
            "SMS_API_PH_RECIPIENT_FIELD", "recipient"
        )
        message_field = getattr(settings, "SMS_API_PH_MESSAGE_FIELD", "") or os.environ.get(
            "SMS_API_PH_MESSAGE_FIELD", "message"
        )
        sender_id = getattr(settings, "SMS_API_PH_SENDER_ID", "") or os.environ.get(
            "SMS_API_PH_SENDER_ID", "PhilSMS"
        )
        message_type = getattr(settings, "SMS_API_PH_MESSAGE_TYPE", "") or os.environ.get(
            "SMS_API_PH_MESSAGE_TYPE", "plain"
        )

        normalized_phone = _normalize_ph_phone(cleaned_phone)
        if api_key and len(normalized_phone) >= 10:
            send_url = _resolve_philsms_send_url(endpoint)
            payload = {
                recipient_field: normalized_phone,
                message_field: message_text,
                "sender_id": sender_id,
                "type": message_type,
            }
            data = json.dumps(payload).encode("utf-8")
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "RombinesDentalClinic/1.0",
            }
            req = urllib.request.Request(send_url, data=data, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=sms_timeout) as res:
                    raw_body = res.read().decode("utf-8", errors="replace")
                    try:
                        parsed = json.loads(raw_body) if raw_body else {}
                    except ValueError:
                        parsed = {"raw": raw_body}
                    api_status = str(parsed.get("status", "")).lower() if isinstance(parsed, dict) else ""
                    is_ok = 200 <= res.status < 300 and api_status != "error"
                    if is_ok:
                        logger.info("PhilSMS delivered to %s: HTTP %s", normalized_phone, res.status)
                    else:
                        logger.error("PhilSMS returned error for %s: HTTP %s | %s", normalized_phone, res.status, parsed)
                    return {
                        "ok": is_ok,
                        "provider": "sms_api_ph",
                        "status_code": res.status,
                        "recipient": normalized_phone,
                        "response": parsed,
                    }
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="replace")
                try:
                    parsed_err = json.loads(err_body) if err_body else {}
                except ValueError:
                    parsed_err = {"raw": err_body}
                logger.error("Failed to send PhilSMS: HTTP %s | %s", e.code, parsed_err)
                return {
                    "ok": False,
                    "provider": "sms_api_ph",
                    "status_code": e.code,
                    "recipient": normalized_phone,
                    "error": parsed_err,
                }
            except Exception as e:
                logger.error("Failed to send PhilSMS (%s): %s", type(e).__name__, str(e))
                return {
                    "ok": False,
                    "provider": "sms_api_ph",
                    "recipient": normalized_phone,
                    "error": f"{type(e).__name__}: {e}",
                }

        logger.info("[SMS SIMULATION] To: %s | Message: %s", normalized_phone or phone_number, message_text)
        return {
            "ok": False,
            "provider": "simulation",
            "recipient": normalized_phone or phone_number,
            "error": "Missing PhilSMS API key or invalid phone number",
        }

    semaphore_key = getattr(settings, "SEMAPHORE_API_KEY", "") or os.environ.get("SEMAPHORE_API_KEY", "")
    sender_name = getattr(settings, "SEMAPHORE_SENDER_NAME", "ROMBINES") or os.environ.get("SEMAPHORE_SENDER_NAME", "ROMBINES")
    api_url = getattr(settings, "SEMAPHORE_API_URL", "https://semaphore.co/api/v4/messages")

    if semaphore_key and len(cleaned_phone) >= 10:
        try:
            payload = {
                "apikey": semaphore_key,
                "number": cleaned_phone,
                "message": message_text,
                "sendername": sender_name,
            }
            data = urllib.parse.urlencode(payload).encode("utf-8")
            req = urllib.request.Request(api_url, data=data, method="POST")
            with urllib.request.urlopen(req, timeout=sms_timeout) as res:
                logger.info("Semaphore SMS delivered to %s: HTTP %s", cleaned_phone, res.status)
                return {
                    "ok": 200 <= res.status < 300,
                    "provider": "semaphore",
                    "status_code": res.status,
                    "recipient": cleaned_phone,
                }
        except Exception as e:
            logger.error("Failed to send Semaphore SMS (%s)", type(e).__name__)
            return {
                "ok": False,
                "provider": "semaphore",
                "recipient": cleaned_phone,
                "error": f"{type(e).__name__}: {e}",
            }
    else:
        # Development / Simulation log
        logger.info("[SMS SIMULATION] To: %s | Message: %s", cleaned_phone or phone_number, message_text)
        return {
            "ok": False,
            "provider": "simulation",
            "recipient": cleaned_phone or phone_number,
            "error": "Missing Semaphore API key or invalid phone number",
        }
