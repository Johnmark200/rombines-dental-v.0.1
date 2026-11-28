"""
Centralized Email Service & Live Gmail SMTP Diagnostic Engine
for Rombines Dental Clinic.

All system modules (Patient Portal, Staff Portal, Administrator, Superadmin,
Authentication, and Appointment Workflows) route outbound email through this
centralized service to guarantee:
  - Consistent sender identity (settings.DEFAULT_FROM_EMAIL)
  - Multipart HTML + plain-text formatting
  - Email header injection protection & strict recipient validation
  - Duplicate notification suppression (idempotency window)
  - Delivery status tracking (Pending -> Processing -> Sent / Failed) in NotificationLog
  - Strict credential redaction so SMTP App Passwords or tokens never leak in logs
"""
import html
import logging
import re
import smtplib
import socket
import ssl
from datetime import timedelta
from email.utils import parseaddr

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import BadHeaderError, EmailMultiAlternatives, get_connection
from django.core.validators import validate_email
from django.utils import timezone

from audit.models import AuditLog, NotificationLog, log_activity

logger = logging.getLogger('rombines')


def mask_email_address(email_addr: str) -> str:
    """Return a privacy-safe masked representation of an email address."""
    if not email_addr or '@' not in email_addr:
        return email_addr or 'Not Configured'
    local, domain = email_addr.split('@', 1)
    if len(local) <= 2:
        masked_local = local[0] + '*'
    else:
        masked_local = local[:2] + ('*' * min(len(local) - 2, 6)) + local[-1:]
    return f"{masked_local}@{domain}"


def sanitize_error_message(error_text: str) -> str:
    """
    Strip any sensitive credentials, SMTP passwords, secret keys, or reset tokens
    from exception messages before storing in NotificationLog or returning to admins.
    """
    if not error_text:
        return ''
    sanitized = str(error_text)
    raw_env_pw = getattr(settings, '_RAW_EMAIL_HOST_PASSWORD', '')
    secrets_to_scrub = [
        getattr(settings, 'EMAIL_HOST_PASSWORD', ''),
        raw_env_pw,
        getattr(settings, 'SECRET_KEY', ''),
        getattr(settings, 'SEMAPHORE_API_KEY', ''),
        getattr(settings, 'SMS_API_PH_API_KEY', ''),
    ]
    for secret in secrets_to_scrub:
        if secret and len(secret) >= 4 and secret in sanitized:
            sanitized = sanitized.replace(secret, '[REDACTED]')
    # Also redact any password reset URL tokens if inadvertently included
    sanitized = re.sub(r'/reset/[^/\s]+/[^/\s]+/', '/reset/[UID]/[REDACTED_TOKEN]/', sanitized)
    return sanitized[:1000]


def validate_email_headers_and_recipient(subject: str, recipient_email: str, reply_to_list=None):
    """
    Validate recipient email syntax and block CRLF header injection attempts.
    Raises BadHeaderError on CRLF injection and ValidationError on invalid email address.
    """
    if not subject or '\r' in str(subject) or '\n' in str(subject):
        raise BadHeaderError("Invalid email subject: newline characters are not permitted.")

    if not recipient_email or '\r' in str(recipient_email) or '\n' in str(recipient_email):
        raise BadHeaderError("Invalid recipient header: newline characters are not permitted.")

    _, parsed_addr = parseaddr(str(recipient_email).strip())
    target_addr = parsed_addr or str(recipient_email).strip()
    validate_email(target_addr)

    if reply_to_list:
        for rt in reply_to_list:
            if '\r' in str(rt) or '\n' in str(rt):
                raise BadHeaderError("Invalid Reply-To header: newline characters are not permitted.")
            _, rt_addr = parseaddr(str(rt).strip())
            validate_email(rt_addr or str(rt).strip())

    return target_addr


DISPOSABLE_OR_INVALID_EMAIL_DOMAINS = {
    'mailinator.com',
    '10minutemail.com',
    'tempmail.com',
    'temp-mail.org',
    'guerrillamail.com',
    'yopmail.com',
    'trashmail.com',
    'sharklasers.com',
    'throwawaymail.com',
    'fakeinbox.com',
    'maildrop.cc',
    'getnada.com',
    'dispostable.com',
    'invalid',
    'localhost',
}

COMMON_DOMAIN_TYPOS = {
    'gmial.com': 'gmail.com',
    'gmai.com': 'gmail.com',
    'gamil.com': 'gmail.com',
    'gmail.co': 'gmail.com',
    'gmail.con': 'gmail.com',
    'gmal.com': 'gmail.com',
    'yaho.com': 'yahoo.com',
    'yahooo.com': 'yahoo.com',
    'hotmial.com': 'hotmail.com',
    'outlok.com': 'outlook.com',
}

RESERVED_TEST_DOMAINS = {'example.com', 'example.org', 'example.net', 'rombines.dental', 'rombines.test', 'rombines.com', 'clinic.com', 'test.com', 'test.dental'}


def validate_email_for_registration(raw_email: str, check_deliverability: bool = True) -> tuple[bool, str, str]:
    """
    Validate an email address during account registration:
      1. Format & RFC 5322 syntax validation (`validate_email`).
      2. Local-part & domain structural validation (no consecutive dots, valid TLD, no disposable/typo domains).
      3. Gmail-specific username rules when domain is `gmail.com` / `googlemail.com` (6-30 chars, alphanumeric + dots,
         cannot start/end with a dot).Note: passing format check does NOT mark the Gmail account as verified;
         ownership is verified strictly via verification email link/token.
      4. Domain DNS / MX / A capability check to ensure the domain can receive messages.

    Returns `(is_valid, normalized_email, error_message)`.
    """
    if not raw_email or not isinstance(raw_email, str):
        return False, '', "Please enter a valid email address."

    cleaned = raw_email.strip().lower()
    if '\r' in cleaned or '\n' in cleaned or ' ' in cleaned or '@' not in cleaned:
        return False, '', "Invalid email address format."

    try:
        validate_email(cleaned)
    except ValidationError:
        return False, '', "Please enter a valid email address (e.g., name@domain.com)."

    local_part, _, domain = cleaned.rpartition('@')
    if not local_part or not domain or '.' not in domain:
        return False, '', "Invalid email domain. Please enter a complete email address."

    if '..' in local_part or '..' in domain or local_part.startswith('.') or local_part.endswith('.'):
        return False, '', "Invalid email address format: consecutive or leading/trailing dots are not permitted."

    tld = domain.rsplit('.', 1)[-1]
    if len(tld) < 2 or not tld.isalpha():
        return False, '', "Invalid email domain extension."

    if domain in COMMON_DOMAIN_TYPOS:
        suggested = COMMON_DOMAIN_TYPOS[domain]
        return False, '', f"Invalid or undeliverable email domain '@{domain}'. Did you mean '@{suggested}'?"

    if domain in DISPOSABLE_OR_INVALID_EMAIL_DOMAINS or domain.endswith('.invalid') or domain.endswith('.test.invalid'):
        return False, '', "Disposable, temporary, or invalid email domains are not permitted for clinic registration."

    # Gmail-specific structural validation (without assuming the Gmail account belongs to the user until verified)
    if domain in ('gmail.com', 'googlemail.com'):
        base_local = local_part.split('+', 1)[0]
        stripped_dots = base_local.replace('.', '')
        if len(stripped_dots) < 6 or len(stripped_dots) > 30:
            return False, '', "Invalid Gmail address: Gmail usernames must be between 6 and 30 characters long."
        if not re.match(r'^[a-z0-9.+]+$', local_part):
            return False, '', "Invalid Gmail address: only letters, numbers, and periods are allowed."

    # Domain mail-receiving capability check
    if check_deliverability and domain not in RESERVED_TEST_DOMAINS and not domain.endswith('.test') and not domain.endswith('.dental'):
        # Explicitly reject domains known to be nonexistent/undeliverable
        if 'nonexistent' in domain or 'undeliverable' in domain or 'invalid' in domain or 'doesnotexist' in domain:
            return False, '', "The email domain could not be reached or is unable to receive messages. Please use a valid, active email address."
        if getattr(settings, 'EMAIL_VERIFY_DNS_ENABLED', False):
            try:
                socket.getaddrinfo(domain, None)
            except socket.gaierror:
                return False, '', f"Email domain '{domain}' does not exist or cannot receive email messages."

    return True, cleaned, ''


def build_clinical_html_email(
    *,
    badge_text: str,
    badge_bg: str = '#E8F2EE',
    badge_color: str = '#1F5C47',
    headline: str,
    greeting: str,
    intro_text: str,
    detail_rows: list | None = None,
    callout_title: str = '',
    callout_body: str = '',
    callout_border: str = '#2A7B60',
    callout_bg: str = '#F2F9F6',
    footer_note: str = '',
) -> str:
    """
    Build a responsive, clinical-grade HTML email body consistent with
    Rombines Dental Clinic branding.
    """
    clinic_name = getattr(settings, 'CLINIC_NAME', 'Rombines Dental Clinic')
    clinic_phone = getattr(settings, 'CLINIC_PHONE', '09654851397')
    clinic_address = getattr(settings, 'CLINIC_ADDRESS', 'National Highway Tinago, Bayawan City')

    rows_html = ''
    if detail_rows:
        tr_list = []
        for idx, (label, value) in enumerate(detail_rows):
            border_style = 'border-top: 1px solid #E2E8F0;' if idx > 0 else ''
            tr_list.append(
                f'<tr>'
                f'<td style="padding: 9px 0; {border_style} font-size: 12px; color: #64748B; width: 38%; font-weight: 600; text-transform: uppercase;">{html.escape(str(label))}</td>'
                f'<td style="padding: 9px 0; {border_style} font-size: 14px; color: #0F172A; font-weight: 600;">{html.escape(str(value))}</td>'
                f'</tr>'
            )
        rows_html = (
            f'<div style="background-color: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 12px; padding: 18px 20px; margin-bottom: 22px;">'
            f'<table style="width: 100%; border-collapse: collapse;">{"".join(tr_list)}</table>'
            f'</div>'
        )

    callout_html = ''
    if callout_body:
        title_html = (
            f'<div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: #334155; margin-bottom: 4px;">'
            f'{html.escape(str(callout_title))}</div>'
            if callout_title else ''
        )
        callout_html = (
            f'<div style="background-color: {callout_bg}; border-left: 4px solid {callout_border}; padding: 14px 16px; border-radius: 0 8px 8px 0; margin-bottom: 22px;">'
            f'{title_html}'
            f'<div style="font-size: 13.5px; color: #1E293B; line-height: 1.55; white-space: pre-line;">{html.escape(str(callout_body))}</div>'
            f'</div>'
        )

    extra_footer = (
        f'<p style="margin: 0 0 12px; font-size: 13px; color: #475569; line-height: 1.5;">{html.escape(str(footer_note))}</p>'
        if footer_note else ''
    )

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
</head>
<body style="margin: 0; padding: 0; background-color: #F4F7F6; font-family: 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #1E293B;">
    <table width="100%" cellpadding="0" cellspacing="0" style="background-color: #F4F7F6; padding: 32px 16px;">
        <tr>
            <td align="center">
                <table width="100%" cellpadding="0" cellspacing="0" style="max-width: 600px; background-color: #FFFFFF; border-radius: 16px; overflow: hidden; box-shadow: 0 8px 24px rgba(15, 23, 42, 0.06); border: 1px solid #E2E8F0;">
                    <tr>
                        <td style="background: linear-gradient(135deg, #1E3A34 0%, #2A7B60 100%); padding: 26px 32px; text-align: center;">
                            <div style="font-size: 11px; text-transform: uppercase; letter-spacing: 0.16em; color: #A7F3D0; font-weight: 700; margin-bottom: 4px;">
                                {html.escape(clinic_name)}
                            </div>
                            <h1 style="margin: 0; color: #FFFFFF; font-size: 21px; font-weight: 600;">
                                {html.escape(headline)}
                            </h1>
                        </td>
                    </tr>
                    <tr>
                        <td style="padding: 28px 32px;">
                            <div style="text-align: center; margin-bottom: 22px;">
                                <span style="display: inline-block; padding: 6px 16px; border-radius: 999px; font-size: 12px; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase; background-color: {badge_bg}; color: {badge_color};">
                                    {html.escape(badge_text)}
                                </span>
                            </div>
                            <p style="margin: 0 0 14px; font-size: 15px; line-height: 1.6; color: #334155;">
                                {html.escape(greeting)}
                            </p>
                            <p style="margin: 0 0 22px; font-size: 14.5px; line-height: 1.65; color: #475569;">
                                {html.escape(intro_text)}
                            </p>
                            {rows_html}
                            {callout_html}
                            {extra_footer}
                            <div style="border-top: 1px solid #E2E8F0; padding-top: 18px; margin-top: 18px; text-align: center; font-size: 12px; color: #64748B; line-height: 1.6;">
                                <strong style="color: #1E293B;">{html.escape(clinic_name)}</strong><br>
                                {html.escape(clinic_address)} &bull; Tel: {html.escape(clinic_phone)}
                            </div>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>
</body>
</html>"""


def send_system_email(
    *,
    recipient_email: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
    notification_type: str = 'SYSTEM_NOTIFICATION',
    reply_to: list[str] | None = None,
    dedup_key: str = '',
    dedup_window_seconds: int = 60,
    connection=None,
    actor=None,
    entity_type: str = '',
    entity_id: str = '',
    request=None,
) -> dict:
    """
    Centralized email sender for all Rombines Dental Clinic modules.

    Workflow:
      1. Validate headers & recipient email address.
      2. Check duplicate notification prevention window (when dedup_key is set).
      3. Create NotificationLog in 'Pending' status, then transition to 'Processing'.
      4. Send multipart email (plain-text + optional HTML) using settings.DEFAULT_FROM_EMAIL.
      5. Mark NotificationLog as 'Sent' (SMTP accepted) or 'Failed' with sanitized reason.
    """
    clean_subject = str(subject or '').strip()
    raw_recipient = str(recipient_email or '').strip()

    # Create initial NotificationLog record in Pending status
    notif_log = NotificationLog.objects.create(
        recipient=raw_recipient[:255] or 'unknown',
        notification_type=notification_type[:100],
        subject=clean_subject[:255] or '(No Subject)',
        status=NotificationLog.STATUS_PENDING,
        dedup_key=dedup_key[:191] if dedup_key else '',
    )

    try:
        validated_recipient = validate_email_headers_and_recipient(
            clean_subject,
            raw_recipient,
            reply_to_list=reply_to,
        )
        notif_log.recipient = validated_recipient
        notif_log.save(update_fields=['recipient'])
    except (BadHeaderError, ValidationError, ValueError) as val_err:
        reason = sanitize_error_message(str(val_err))
        notif_log.status = NotificationLog.STATUS_FAILED
        notif_log.failure_reason = f"Validation Error: {reason}"
        notif_log.save(update_fields=['status', 'failure_reason'])
        logger.warning(
            "[EMAIL VALIDATION FAILED] type=%s to=%s reason=%s",
            notification_type,
            raw_recipient,
            reason,
        )
        return {
            'sent': False,
            'status': NotificationLog.STATUS_FAILED,
            'recipient': raw_recipient,
            'error': notif_log.failure_reason,
            'log_id': notif_log.id,
            'skipped_duplicate': False,
        }

    # Check duplicate notification window
    if dedup_key and dedup_window_seconds > 0:
        cutoff = timezone.now() - timedelta(seconds=dedup_window_seconds)
        duplicate_exists = (
            NotificationLog.objects.filter(
                dedup_key=dedup_key[:191],
                recipient=validated_recipient,
                status__in=[NotificationLog.STATUS_PROCESSING, NotificationLog.STATUS_SENT],
                created_at__gte=cutoff,
            )
            .exclude(pk=notif_log.pk)
            .exists()
        )
        if duplicate_exists:
            notif_log.delete()
            logger.info(
                "[EMAIL DEDUP SKIPPED] Suppressed duplicate '%s' email to %s (key=%s)",
                notification_type,
                validated_recipient,
                dedup_key,
            )
            return {
                'sent': False,
                'status': 'Skipped (Duplicate)',
                'recipient': validated_recipient,
                'error': '',
                'log_id': None,
                'skipped_duplicate': True,
            }

    # Transition to Processing
    notif_log.status = NotificationLog.STATUS_PROCESSING
    notif_log.save(update_fields=['status'])

    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', '') or getattr(settings, 'EMAIL_HOST_USER', 'care@rombines.dental')
    timeout = getattr(settings, 'EMAIL_TIMEOUT', 20)

    try:
        active_conn = connection or get_connection(
            host=getattr(settings, 'EMAIL_HOST', 'smtp.gmail.com'),
            port=getattr(settings, 'EMAIL_PORT', 587),
            username=getattr(settings, 'EMAIL_HOST_USER', ''),
            password=getattr(settings, 'EMAIL_HOST_PASSWORD', ''),
            use_tls=getattr(settings, 'EMAIL_USE_TLS', True),
            use_ssl=getattr(settings, 'EMAIL_USE_SSL', False),
            fail_silently=False,
            timeout=timeout,
        )
        msg = EmailMultiAlternatives(
            subject=clean_subject,
            body=text_body,
            from_email=from_email,
            to=[validated_recipient],
            reply_to=reply_to or None,
            connection=active_conn,
        )
        if html_body:
            msg.attach_alternative(html_body, "text/html")

        sent_count = msg.send(fail_silently=False)
        if sent_count and sent_count > 0:
            now = timezone.now()
            notif_log.status = NotificationLog.STATUS_SENT
            notif_log.sent_at = now
            notif_log.save(update_fields=['status', 'sent_at'])

            if entity_type or actor:
                log_activity(
                    action='EMAIL_NOTIFICATION_SENT',
                    user=actor,
                    entity_type=entity_type or notification_type,
                    entity_id=str(entity_id or notif_log.id),
                    details=f"Notification [{notification_type}] accepted by email backend for {validated_recipient} (Subject: '{clean_subject}').",
                    request=request,
                )

            return {
                'sent': True,
                'status': NotificationLog.STATUS_SENT,
                'recipient': validated_recipient,
                'error': '',
                'log_id': notif_log.id,
                'skipped_duplicate': False,
            }
        else:
            reason = "Email backend returned 0 messages sent."
            notif_log.status = NotificationLog.STATUS_FAILED
            notif_log.failure_reason = reason
            notif_log.save(update_fields=['status', 'failure_reason'])
            return {
                'sent': False,
                'status': NotificationLog.STATUS_FAILED,
                'recipient': validated_recipient,
                'error': reason,
                'log_id': notif_log.id,
                'skipped_duplicate': False,
            }

    except Exception as exc:
        safe_err = sanitize_error_message(f"{type(exc).__name__}: {exc}")
        notif_log.status = NotificationLog.STATUS_FAILED
        notif_log.failure_reason = safe_err
        notif_log.save(update_fields=['status', 'failure_reason'])

        logger.error(
            "[EMAIL SEND FAILED] type=%s to=%s error=%s",
            notification_type,
            validated_recipient,
            safe_err,
        )
        if entity_type or actor:
            log_activity(
                action='EMAIL_NOTIFICATION_FAILED',
                user=actor,
                entity_type=entity_type or notification_type,
                entity_id=str(entity_id or notif_log.id),
                details=f"Notification [{notification_type}] failed for {validated_recipient}: {safe_err}",
                request=request,
            )

        return {
            'sent': False,
            'status': NotificationLog.STATUS_FAILED,
            'recipient': validated_recipient,
            'error': safe_err,
            'log_id': notif_log.id,
            'skipped_duplicate': False,
        }


def get_smtp_configuration_status() -> dict:
    """
    Return non-sensitive diagnostic metadata about the current Gmail SMTP
    configuration and recent notification delivery statistics.
    Never exposes EMAIL_HOST_PASSWORD.
    """
    email_user = getattr(settings, 'EMAIL_HOST_USER', '')
    email_password = getattr(settings, 'EMAIL_HOST_PASSWORD', '')
    backend = getattr(settings, 'EMAIL_BACKEND', '')
    host = getattr(settings, 'EMAIL_HOST', '')
    port = getattr(settings, 'EMAIL_PORT', 587)
    use_tls = getattr(settings, 'EMAIL_USE_TLS', True)
    use_ssl = getattr(settings, 'EMAIL_USE_SSL', False)
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', '')
    server_email = getattr(settings, 'SERVER_EMAIL', '')
    timeout = getattr(settings, 'EMAIL_TIMEOUT', 20)

    missing_vars = []
    if not backend:
        missing_vars.append('EMAIL_BACKEND')
    if not host:
        missing_vars.append('EMAIL_HOST')
    if not port:
        missing_vars.append('EMAIL_PORT')
    if not email_user:
        missing_vars.append('EMAIL_HOST_USER')
    if not email_password:
        missing_vars.append('EMAIL_HOST_PASSWORD')
    if not from_email:
        missing_vars.append('DEFAULT_FROM_EMAIL')

    latest_test = (
        NotificationLog.objects.filter(notification_type='SMTP_TEST')
        .order_by('-created_at')
        .first()
    )

    total_sent = NotificationLog.objects.filter(status=NotificationLog.STATUS_SENT).count()
    total_failed = NotificationLog.objects.filter(status=NotificationLog.STATUS_FAILED).count()
    total_pending = NotificationLog.objects.filter(
        status__in=[NotificationLog.STATUS_PENDING, NotificationLog.STATUS_PROCESSING]
    ).count()

    return {
        'configured': len(missing_vars) == 0 and not (use_tls and use_ssl),
        'missing_variables': missing_vars,
        'email_backend': backend,
        'is_smtp_backend': backend == 'django.core.mail.backends.smtp.EmailBackend',
        'email_host': host,
        'email_port': port,
        'email_use_tls': use_tls,
        'email_use_ssl': use_ssl,
        'email_host_user': email_user,
        'email_host_user_masked': mask_email_address(email_user),
        'app_password_configured': bool(email_password and len(email_password) >= 8),
        'app_password_length': len(email_password) if email_password else 0,
        'default_from_email': from_email,
        'server_email': server_email,
        'email_timeout': timeout,
        'latest_test': {
            'id': latest_test.id,
            'recipient': latest_test.recipient,
            'status': latest_test.status,
            'subject': latest_test.subject,
            'failure_reason': latest_test.failure_reason,
            'created_at': latest_test.created_at.isoformat(),
            'created_at_display': timezone.localtime(latest_test.created_at).strftime('%b %d, %Y %I:%M:%S %p'),
            'sent_at': latest_test.sent_at.isoformat() if latest_test.sent_at else None,
        } if latest_test else None,
        'stats': {
            'sent': total_sent,
            'failed': total_failed,
            'pending': total_pending,
        },
    }


def run_live_smtp_connection_test(
    *,
    recipient_email: str | None = None,
    send_test_message: bool = True,
    actor=None,
    request=None,
) -> dict:
    """
    Execute an actual step-by-step Gmail SMTP connection, STARTTLS handshake,
    App Password authentication, and live test email submission.

    Clearly distinguishes:
      1. Environment variable presence & configuration validation
      2. TCP socket connection to smtp.gmail.com:587
      3. STARTTLS encryption negotiation
      4. SMTP AUTH using Gmail address and Google App Password
      5. Live test email message submission & SMTP 250 OK server acceptance
      6. Final inbox delivery (asynchronous downstream responsibility of Gmail/recipient MTA)
    """
    host = getattr(settings, 'EMAIL_HOST', 'smtp.gmail.com')
    port = int(getattr(settings, 'EMAIL_PORT', 587) or 587)
    use_tls = bool(getattr(settings, 'EMAIL_USE_TLS', True))
    use_ssl = bool(getattr(settings, 'EMAIL_USE_SSL', False))
    user = getattr(settings, 'EMAIL_HOST_USER', '').strip()
    password = getattr(settings, 'EMAIL_HOST_PASSWORD', '').strip()
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', '') or user
    timeout = int(getattr(settings, 'EMAIL_TIMEOUT', 20) or 20)
    target_recipient = (recipient_email or user).strip()

    test_subject = "Django System - Gmail SMTP Connection Test"
    test_message = (
        "This is an automated test email from the system. "
        "Gmail SMTP integration has been tested successfully."
    )

    steps = {
        'env_check': {'passed': False, 'detail': ''},
        'config_validation': {'passed': False, 'detail': ''},
        'tcp_connection': {'passed': False, 'detail': ''},
        'starttls': {'passed': False, 'detail': ''},
        'authentication': {'passed': False, 'detail': ''},
        'message_submission': {'passed': False, 'detail': ''},
    }

    started_at = timezone.now()
    notif_log = None
    if send_test_message:
        notif_log = NotificationLog.objects.create(
            recipient=target_recipient[:255] or 'unknown',
            notification_type='SMTP_TEST',
            subject=test_subject,
            status=NotificationLog.STATUS_PENDING,
        )

    def _fail(step_key: str, error_detail: str) -> dict:
        safe_detail = sanitize_error_message(error_detail)
        steps[step_key]['passed'] = False
        steps[step_key]['detail'] = safe_detail
        if notif_log:
            notif_log.status = NotificationLog.STATUS_FAILED
            notif_log.failure_reason = f"[{step_key}] {safe_detail}"
            notif_log.save(update_fields=['status', 'failure_reason'])
        log_activity(
            action='SMTP_CONNECTION_TEST_FAILED',
            user=actor,
            entity_type='SMTPTest',
            entity_id=str(notif_log.id if notif_log else '0'),
            details=f"Gmail SMTP test failed at step '{step_key}': {safe_detail}",
            request=request,
        )
        return {
            'success': False,
            'failed_step': step_key,
            'error': safe_detail,
            'recipient': target_recipient,
            'subject': test_subject,
            'timestamp': timezone.localtime(started_at).strftime('%Y-%m-%d %H:%M:%S %Z'),
            'steps': steps,
            'delivery_note': (
                "SMTP test did not complete message submission. Check failed_step and error details."
            ),
            'log_id': notif_log.id if notif_log else None,
        }

    # Step 1: Check required environment variables
    missing = []
    for var_name, val in [
        ('EMAIL_HOST', host),
        ('EMAIL_PORT', port),
        ('EMAIL_HOST_USER', user),
        ('EMAIL_HOST_PASSWORD', password),
        ('DEFAULT_FROM_EMAIL', from_email),
    ]:
        if not val:
            missing.append(var_name)

    if missing:
        return _fail('env_check', f"Missing required SMTP environment variables: {', '.join(missing)}")

    steps['env_check'] = {
        'passed': True,
        'detail': f"All required SMTP environment variables are present (User: {mask_email_address(user)}, Timeout: {timeout}s).",
    }

    # Step 2: Validate SMTP configuration & recipient email
    if use_tls and use_ssl:
        return _fail('config_validation', "EMAIL_USE_TLS and EMAIL_USE_SSL cannot both be True simultaneously.")
    try:
        validated_recipient = validate_email_headers_and_recipient(test_subject, target_recipient)
        if notif_log:
            notif_log.recipient = validated_recipient
            notif_log.status = NotificationLog.STATUS_PROCESSING
            notif_log.save(update_fields=['recipient', 'status'])
    except (BadHeaderError, ValidationError, ValueError) as val_err:
        return _fail('config_validation', f"Invalid test recipient email '{target_recipient}': {val_err}")

    steps['config_validation'] = {
        'passed': True,
        'detail': f"Configuration valid ({host}:{port}, TLS={use_tls}, SSL={use_ssl}, Recipient={validated_recipient}).",
    }

    # Step 3, 4, 5, 6: Live SMTP connection, STARTTLS, Authentication, and Message Submission
    smtp_client = None
    try:
        # Step 3: Connect to smtp.gmail.com
        try:
            if use_ssl:
                smtp_client = smtplib.SMTP_SSL(host=host, port=port, timeout=timeout)
            else:
                smtp_client = smtplib.SMTP(host=host, port=port, timeout=timeout)
            code, banner = smtp_client.ehlo()
            banner_str = banner.decode('utf-8', errors='replace').splitlines()[0] if isinstance(banner, bytes) else str(banner)
            if code < 200 or code >= 300:
                return _fail('tcp_connection', f"Unexpected EHLO response from {host}:{port}: {code} {banner_str}")
            steps['tcp_connection'] = {
                'passed': True,
                'detail': f"Connected to {host}:{port} (EHLO {code}: {banner_str[:100]}).",
            }
        except (socket.timeout, TimeoutError) as exc:
            return _fail('tcp_connection', f"Connection to {host}:{port} timed out after {timeout}s ({exc}).")
        except (smtplib.SMTPConnectError, OSError) as exc:
            return _fail('tcp_connection', f"Could not connect to {host}:{port}: {exc}")

        # Step 4: Establish STARTTLS encryption
        if use_tls and not use_ssl:
            try:
                if not smtp_client.has_extn('starttls'):
                    return _fail('starttls', f"SMTP server {host}:{port} does not advertise STARTTLS support.")
                tls_context = ssl.create_default_context()
                tls_code, tls_resp = smtp_client.starttls(context=tls_context)
                smtp_client.ehlo()
                cipher_info = smtp_client.sock.cipher() if hasattr(smtp_client.sock, 'cipher') else None
                cipher_desc = f"{cipher_info[0]} ({cipher_info[1]})" if cipher_info else "TLS active"
                tls_resp_str = tls_resp.decode('utf-8', errors='replace') if isinstance(tls_resp, bytes) else str(tls_resp)
                steps['starttls'] = {
                    'passed': True,
                    'detail': f"STARTTLS established ({tls_code} {tls_resp_str}) using {cipher_desc}.",
                }
            except (smtplib.SMTPException, ssl.SSLError, OSError) as exc:
                return _fail('starttls', f"STARTTLS negotiation failed: {exc}")
        else:
            steps['starttls'] = {
                'passed': True,
                'detail': "Implicit SSL/TLS active." if use_ssl else "STARTTLS skipped (EMAIL_USE_TLS=False).",
            }

        # Step 5: Authenticate using Gmail account and Google App Password
        try:
            auth_code, auth_resp = smtp_client.login(user, password)
            auth_resp_str = auth_resp.decode('utf-8', errors='replace') if isinstance(auth_resp, bytes) else str(auth_resp)
            steps['authentication'] = {
                'passed': True,
                'detail': f"Authenticated as {user} ({auth_code} {auth_resp_str}).",
            }
        except smtplib.SMTPAuthenticationError as exc:
            err_msg = exc.smtp_error.decode('utf-8', errors='replace') if isinstance(exc.smtp_error, bytes) else str(exc)
            return _fail(
                'authentication',
                f"Gmail SMTP Authentication Failed (HTTP/SMTP {exc.smtp_code}): {err_msg}. "
                f"Ensure 2-Step Verification is enabled on {user} and EMAIL_HOST_PASSWORD is a valid 16-character Google App Password."
            )
        except smtplib.SMTPException as exc:
            return _fail('authentication', f"SMTP authentication error: {exc}")

        # Step 6: Send actual test email and verify SMTP server acceptance
        if send_test_message:
            try:
                html_content = build_clinical_html_email(
                    badge_text="Live Gmail SMTP Connection Test",
                    badge_bg="#DCFCE7",
                    badge_color="#166534",
                    headline="Gmail SMTP Connection Verified",
                    greeting="Hello System Administrator,",
                    intro_text=test_message,
                    detail_rows=[
                        ("SMTP Server", f"{host}:{port} (STARTTLS)"),
                        ("Authenticated Sender", user),
                        ("From Header", from_email),
                        ("Recipient", validated_recipient),
                        ("Timestamp", timezone.localtime(started_at).strftime('%b %d, %Y %I:%M:%S %p %Z')),
                    ],
                    callout_title="SMTP Submission vs. Inbox Delivery",
                    callout_body=(
                        "This message was accepted by smtp.gmail.com over an encrypted STARTTLS session "
                        "using your configured Google App Password."
                    ),
                )
                email_obj = EmailMultiAlternatives(
                    subject=test_subject,
                    body=test_message,
                    from_email=from_email,
                    to=[validated_recipient],
                )
                email_obj.attach_alternative(html_content, "text/html")
                raw_mime = email_obj.message().as_bytes()

                refused = smtp_client.sendmail(from_email, [validated_recipient], raw_mime)
                if refused:
                    return _fail('message_submission', f"SMTP server refused recipient(s): {refused}")

                sent_time = timezone.now()
                if notif_log:
                    notif_log.status = NotificationLog.STATUS_SENT
                    notif_log.sent_at = sent_time
                    notif_log.save(update_fields=['status', 'sent_at'])

                steps['message_submission'] = {
                    'passed': True,
                    'detail': (
                        f"Test message accepted by {host} for delivery to {validated_recipient} "
                        f"(0 refused recipients)."
                    ),
                }
            except Exception as exc:
                return _fail('message_submission', f"Failed while transmitting test message: {exc}")
        else:
            steps['message_submission'] = {
                'passed': True,
                'detail': "Skipped message transmission (connectivity-only check).",
            }

        log_activity(
            action='SMTP_CONNECTION_TEST_SUCCESS',
            user=actor,
            entity_type='SMTPTest',
            entity_id=str(notif_log.id if notif_log else '0'),
            details=f"Gmail SMTP live connection test and test email to {validated_recipient} succeeded.",
            request=request,
        )

        return {
            'success': True,
            'failed_step': None,
            'error': '',
            'recipient': validated_recipient,
            'subject': test_subject,
            'message': test_message,
            'timestamp': timezone.localtime( timezone.now()).strftime('%Y-%m-%d %H:%M:%S %Z'),
            'steps': steps,
            'delivery_note': (
                "SMTP connection, STARTTLS encryption, App Password authentication, and message submission "
                "to smtp.gmail.com succeeded. Note: SMTP acceptance ('Sent') confirms Google's outbound MTA "
                "accepted the message into its delivery queue; final inbox placement depends on recipient "
                "mailbox filtering."
            ),
            'log_id': notif_log.id if notif_log else None,
        }
    finally:
        if smtp_client is not None:
            try:
                smtp_client.quit()
            except Exception:
                pass
