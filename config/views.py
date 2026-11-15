import json
import logging
from django.shortcuts import render
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.conf import settings

logger = logging.getLogger("rombines.contact")


def is_phone_service_available():
    """
    Checks if current Philippine Local Time (Asia/Manila) is within duty hours:
    Monday to Saturday, 8:00 AM to 5:00 PM (08:00 - 17:00).
    Sundays closed.
    """
    now = timezone.localtime()  # Timezone aware Asia/Manila
    if now.weekday() == 6:  # Sunday
        return False, now, "Clinic phone lines are closed on Sundays."
    if 8 <= now.hour < 17:
        return True, now, "Clinic phone lines are open."
    return False, now, "Phone contact is available from 8:00 AM to 5:00 PM PHT, Monday to Saturday."


@ensure_csrf_cookie
def home_view(request):
    return render(request, 'index.html')


@ensure_csrf_cookie
def about_view(request):
    return render(request, 'about.html')


@ensure_csrf_cookie
def contact_view(request):
    return render(request, 'contact.html')


def privacy_view(request):
    return render(request, 'privacy.html')


def terms_view(request):
    return render(request, 'terms.html')


def settings_context(request):
    from email.utils import parseaddr
    is_open, now, _ = is_phone_service_available()
    raw_email = (
        getattr(settings, 'EMAIL_HOST_USER', '')
        or getattr(settings, 'SERVER_EMAIL', '')
        or getattr(settings, 'DEFAULT_FROM_EMAIL', 'rombines.dental.clinic.bayawan@gmail.com')
    )
    _, parsed_email = parseaddr(raw_email)
    return {
        'debug_mode': getattr(settings, 'DEBUG', False),
        'clinic_name': getattr(settings, 'CLINIC_NAME', 'Rombines Dental Clinic'),
        'clinic_email': parsed_email or raw_email or 'rombines.dental.clinic.bayawan@gmail.com',
        'clinic_phone': getattr(settings, 'CLINIC_PHONE', '09654851397'),
        'clinic_mobile': getattr(settings, 'CLINIC_MOBILE', '09654851397'),
        'clinic_address': getattr(settings, 'CLINIC_ADDRESS', 'National Highway Tinago, Bayawan City'),
        'phone_is_open': is_open,
        'pht_now_str': now.strftime('%I:%M %p PHT')
    }


def api_check_phone_availability(request):
    """
    Returns current Philippine Local Time availability for phone contact.
    Available 8:00 AM - 5:00 PM PHT, Monday to Saturday.
    """
    is_open, now, reason = is_phone_service_available()
    return JsonResponse({
        'status': 'ok',
        'is_open': is_open,
        'current_time_str': now.strftime('%I:%M %p PHT'),
        'current_day_str': now.strftime('%A'),
        'operating_hours': '8:00 AM – 5:00 PM PHT (Monday to Saturday)',
        'message': 'Clinic phone lines are currently open.' if is_open else reason
    })


@login_required
@require_POST
def api_initiate_phone_contact(request):
    """
    Phone contact requires:
    1. Authenticated user
    2. Within duty hours (8:00 AM - 5:00 PM PHT, Mon-Sat)
    3. Validated inquiry purpose
    """
    is_open, now, reason = is_phone_service_available()
    if not is_open:
        return JsonResponse({
            'status': 'error',
            'error_code': 'OUTSIDE_HOURS',
            'message': 'Phone contact is available only during clinic duty hours (8:00 AM to 5:00 PM PHT, Monday to Saturday). Outside business hours, you may submit an email inquiry at any time.'
        }, status=403)

    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    purpose = (data.get('purpose') or '').strip()
    if not purpose or len(purpose) < 3:
        return JsonResponse({
            'status': 'error',
            'message': 'Please specify the purpose of your call before proceeding.'
        }, status=400)

    category = (data.get('category') or 'General Inquiry').strip()

    from audit.models import log_activity
    log_activity(
        action='PHONE_CALL_INITIATED',
        user=request.user,
        entity_type='PhoneContact',
        details=f"Category: {category} | Stated Purpose: {purpose}",
        request=request
    )

    clinic_phone = getattr(settings, 'CLINIC_PHONE', '09654851397')
    clinic_mobile = getattr(settings, 'CLINIC_MOBILE', '09654851397')

    return JsonResponse({
        'status': 'ok',
        'clinic_phone': clinic_phone,
        'clinic_mobile': clinic_mobile,
        'purpose': purpose,
        'category': category,
        'message': f'Our clinic team is ready to assist you. You may dial {clinic_phone} or mobile {clinic_mobile}.'
    })


@require_POST
def api_send_contact_email(request):
    """
    Dedicated 24/7 email contact endpoint.
    Validates fields, recipient, generates email and sends via centralized Gmail SMTP service.
    """
    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    from datetime import timedelta
    from email.utils import parseaddr
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email
    from config.email_service import build_clinical_html_email, send_system_email

    sender_name = (data.get('sender_name') or '').strip()
    sender_email = (data.get('sender_email') or '').strip().lower()
    sender_phone = (data.get('sender_phone') or '').strip()
    purpose = (data.get('purpose') or '').strip()
    subject = (data.get('subject') or '').strip()
    message = (data.get('message') or '').strip()

    if not sender_name:
        return JsonResponse({'status': 'error', 'message': 'Please enter your name.'}, status=400)
    if not sender_email:
        return JsonResponse({'status': 'error', 'message': 'Please enter your email address.'}, status=400)
    try:
        validate_email(sender_email)
    except ValidationError:
        return JsonResponse({'status': 'error', 'message': 'Please enter a valid email address.'}, status=400)

    if not purpose:
        return JsonResponse({'status': 'error', 'message': 'Please describe the purpose of your inquiry.'}, status=400)
    if not subject or '\r' in subject or '\n' in subject:
        return JsonResponse({'status': 'error', 'message': 'A valid email subject line is required.'}, status=400)
    if not message:
        return JsonResponse({'status': 'error', 'message': 'Email message body is required.'}, status=400)

    clinic_from_header = getattr(settings, 'DEFAULT_FROM_EMAIL', 'rombines.dental.clinic.bayawan@gmail.com')
    _, parsed_clinic_addr = parseaddr(
        getattr(settings, 'SERVER_EMAIL', '')
        or clinic_from_header
        or getattr(settings, 'EMAIL_HOST_USER', 'rombines.dental.clinic.bayawan@gmail.com')
    )
    clinic_recipient = parsed_clinic_addr or 'rombines.dental.clinic.bayawan@gmail.com'

    auth_info = f"Yes ({request.user.username} - {request.user.email})" if request.user.is_authenticated else "No (Guest Visitor)"

    email_body = f"""New Clinic Email Inquiry:
--------------------------------------------------
Recipient: {clinic_recipient}
Sender: {sender_name} <{sender_email}>
Phone: {sender_phone or 'Not specified'}
Authenticated: {auth_info}
Stated Purpose: {purpose}
Subject: {subject}
--------------------------------------------------

{message}

--------------------------------------------------
Timestamp: {timezone.localtime().strftime('%Y-%m-%d %I:%M:%S %p PHT')}
Rombines Dental Clinic Web Management System
"""

    html_body = build_clinical_html_email(
        badge_text="Web Contact Inquiry",
        badge_bg="#DBEAFE",
        badge_color="#1E40AF",
        headline=f"Inquiry: {subject}",
        greeting="Hello Clinic Reception & Administration,",
        intro_text=f"A new inquiry has been submitted through the 24/7 Contact Portal by {sender_name}.",
        detail_rows=[
            ("Sender Name", sender_name),
            ("Sender Email", sender_email),
            ("Phone Number", sender_phone or "Not specified"),
            ("Portal Auth", auth_info),
            ("Stated Purpose", purpose),
        ],
        callout_title="Inquiry Message",
        callout_body=message,
    )

    result = send_system_email(
        recipient_email=clinic_recipient,
        subject=f"[Web Inquiry] {subject}",
        text_body=email_body,
        html_body=html_body,
        notification_type="CONTACT_INQUIRY",
        reply_to=[sender_email],
        actor=request.user if request.user.is_authenticated else None,
        entity_type="EmailContact",
        request=request,
    )

    if not result.get('sent'):
        logger.error("Contact email dispatch failed: %s", result.get('error'))
        return JsonResponse({
            'status': 'error',
            'message': 'Email service could not send your message at this time. Please try again later.'
        }, status=500)

    if request.user.is_authenticated:
        from audit.models import log_activity
        log_activity(
            action='EMAIL_INQUIRY_SENT',
            user=request.user,
            entity_type='EmailContact',
            details=f"Subject: {subject} | Purpose: {purpose}",
            request=request
        )

    return JsonResponse({
        'status': 'ok',
        'message': 'Your email inquiry has been received. Our clinical team will review your message and reply promptly.',
        'recipient': clinic_recipient
    })


def _require_admin_json(request):
    """Verify the caller is an authenticated Admin or Superadmin."""
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'message': 'Authentication required.'}, status=401)
    user_role = getattr(request.user, 'role', None)
    if user_role not in ('admin', 'superadmin') and not request.user.is_superuser:
        return JsonResponse({'status': 'error', 'message': 'Administrator permissions required.'}, status=403)
    return None


def api_admin_smtp_status(request):
    """
    Administrator-only endpoint to inspect Gmail SMTP configuration status,
    latest connection test result, and recent notification delivery logs.
    Never exposes EMAIL_HOST_PASSWORD.
    """
    denied = _require_admin_json(request)
    if denied:
        return denied

    from audit.models import NotificationLog
    from config.email_service import get_smtp_configuration_status

    status_data = get_smtp_configuration_status()
    recent_logs = [
        {
            'id': log.id,
            'recipient': log.recipient,
            'notification_type': log.notification_type,
            'subject': log.subject,
            'status': log.status,
            'failure_reason': log.failure_reason,
            'created_at': timezone.localtime(log.created_at).strftime('%b %d, %Y %I:%M:%S %p'),
            'sent_at': timezone.localtime(log.sent_at).strftime('%b %d, %Y %I:%M:%S %p') if log.sent_at else None,
        }
        for log in NotificationLog.objects.all()[:15]
    ]
    return JsonResponse({
        'status': 'ok',
        'smtp': status_data,
        'recent_notifications': recent_logs,
    })


@require_POST
def api_admin_smtp_test(request):
    """
    Administrator-only endpoint to run a live Gmail SMTP connection test and
    optionally send the standardized diagnostic test email to an authorized recipient.
    Protected by role check and rate limiting (max 5 tests per 60 seconds).
    """
    denied = _require_admin_json(request)
    if denied:
        return denied

    from datetime import timedelta
    from audit.models import NotificationLog
    from config.email_service import get_smtp_configuration_status, run_live_smtp_connection_test

    # Rate limit: max 5 SMTP tests in the last 60 seconds
    one_min_ago = timezone.now() - timedelta(seconds=60)
    recent_test_count = NotificationLog.objects.filter(
        notification_type='SMTP_TEST',
        created_at__gte=one_min_ago,
    ).count()
    if recent_test_count >= 5:
        return JsonResponse({
            'status': 'error',
            'message': 'Rate limit exceeded: Please wait 60 seconds before running another live SMTP test.',
        }, status=429)

    try:
        data = json.loads(request.body) if request.body else {}
    except Exception:
        data = request.POST

    recipient = (data.get('recipient_email') or '').strip() or getattr(settings, 'EMAIL_HOST_USER', '')
    send_test_message = data.get('send_test_message', True)
    if isinstance(send_test_message, str):
        send_test_message = send_test_message.lower() not in ('false', '0', 'no')

    result = run_live_smtp_connection_test(
        recipient_email=recipient,
        send_test_message=bool(send_test_message),
        actor=request.user,
        request=request,
    )
    updated_status = get_smtp_configuration_status()

    http_status = 200 if result['success'] else 400
    return JsonResponse({
        'status': 'ok' if result['success'] else 'error',
        'message': (
            f"Gmail SMTP test succeeded! Test email accepted by {updated_status['email_host']} for {result['recipient']}."
            if result['success']
            else f"Gmail SMTP test failed at step '{result['failed_step']}': {result['error']}"
        ),
        'result': result,
        'smtp': updated_status,
    }, status=http_status)

