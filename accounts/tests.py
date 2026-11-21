import json
from unittest.mock import patch
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from accounts.models import User


class WalkthroughStatusAPITest(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin_user = User.objects.create_user(
            username='test_admin',
            email='admin@test.dental',
            password='Password123!',
            role=User.ROLE_ADMIN
        )
        self.patient_user = User.objects.create_user(
            username='test_patient',
            email='patient@test.com',
            password='Password123!',
            role=User.ROLE_PATIENT
        )

    def test_guest_walkthrough_status(self):
        """Unauthenticated guest can check walkthrough status safely."""
        response = self.client.get(reverse('api_get_walkthrough_status'))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertFalse(data['completed'])
        self.assertFalse(data['authenticated'])

    def test_authenticated_walkthrough_save_and_retrieve(self):
        """Authenticated user can save completion status to server-side session."""
        self.client.login(username='patient@test.com', password='Password123!')

        # Initial check
        res1 = self.client.get(reverse('api_get_walkthrough_status'))
        self.assertEqual(res1.status_code, 200)
        self.assertFalse(res1.json()['completed'])

        # Save completion
        save_res = self.client.post(
            reverse('api_walkthrough_status'),
            data=json.dumps({'completed': True, 'role': 'patient'}),
            content_type='application/json'
        )
        self.assertEqual(save_res.status_code, 200)
        self.assertTrue(save_res.json()['completed'])

        # Check updated status
        res2 = self.client.get(reverse('api_get_walkthrough_status'), {'role': 'patient'})
        self.assertEqual(res2.status_code, 200)
        data2 = res2.json()
        self.assertTrue(data2['completed'])
        self.assertTrue(data2['authenticated'])

    def test_role_isolated_walkthrough_sessions(self):
        """Walkthrough status is stored per-role without cross-contamination."""
        self.client.login(username='admin@test.dental', password='Password123!')

        # Mark admin walkthrough as completed
        self.client.post(
            reverse('api_walkthrough_status'),
            data=json.dumps({'completed': True, 'role': 'admin'}),
            content_type='application/json'
        )

        admin_status = self.client.get(reverse('api_get_walkthrough_status'), {'role': 'admin'}).json()
        staff_status = self.client.get(reverse('api_get_walkthrough_status'), {'role': 'staff'}).json()

        self.assertTrue(admin_status['completed'])
        self.assertFalse(staff_status['completed'])


class PersonalizationSettingsTest(TestCase):
    def setUp(self):
        from config.security import reset_all_rate_limits
        reset_all_rate_limits()
        self.client = Client()
        self.user = User.objects.create_user(
            username='settings_user',
            email='settings@rombines.dental',
            password='TestPassword123!',
            role=User.ROLE_STAFF
        )

    def test_settings_view_requires_login(self):
        """Unauthenticated user accessing settings is redirected to login."""
        response = self.client.get(reverse('portal_settings'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_settings_view_authenticated(self):
        """Authenticated user can load settings portal."""
        self.client.login(username='settings@rombines.dental', password='TestPassword123!')
        response = self.client.get(reverse('portal_settings'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Personalization &amp; Portal Settings")

    def test_api_save_personalization(self):
        """User can update appearance and notification preferences via JSON API."""
        self.client.login(username='settings@rombines.dental', password='TestPassword123!')
        payload = {
            'theme': 'dark',
            'font_size': 18,
            'font_family': 'roboto',
            'is_bold': True,
            'is_italic': False,
            'custom_accent': '#2e7d32',
            'notifications': {
                'notify_appointments': True,
                'notify_tasks': False
            }
        }
        response = self.client.post(
            reverse('api_save_personalization'),
            data=json.dumps(payload),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data.get('success'))

        self.user.refresh_from_db()
        self.assertEqual(self.user.theme, 'dark')
        self.assertEqual(self.user.font_size, 18)
        self.assertEqual(self.user.font_family, 'roboto')
        self.assertTrue(self.user.is_bold)
        self.assertFalse(self.user.is_italic)
        self.assertEqual(self.user.custom_accent, '#2e7d32')
        self.assertTrue(self.user.notification_preferences.get('notify_appointments'))
        self.assertFalse(self.user.notification_preferences.get('notify_tasks'))

    def test_api_reset_personalization(self):
        """User can reset personalization settings back to clinic system defaults."""
        self.user.theme = 'dark'
        self.user.font_size = 22
        self.user.is_bold = True
        self.user.save()

        self.client.login(username='settings@rombines.dental', password='TestPassword123!')
        response = self.client.post(
            reverse('api_reset_personalization'),
            data=json.dumps({}),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json().get('success'))

        self.user.refresh_from_db()
        self.assertEqual(self.user.theme, 'default')
        self.assertEqual(self.user.font_size, 16)
        self.assertEqual(self.user.font_family, 'system')
        self.assertFalse(self.user.is_bold)

    def test_granular_settings_actions(self):
        """Saving font settings independently does not overwrite theme or profile."""
        self.client.login(username='settings@rombines.dental', password='TestPassword123!')
        self.user.theme = 'forest'
        self.user.save()

        # Save font only
        resp = self.client.post(
            reverse('portal_settings'),
            data={'action': 'save_font', 'font_family': 'fraunces', 'font_size': '18', 'is_bold': 'on'}
        )
        self.assertEqual(resp.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.font_family, 'fraunces')
        self.assertEqual(self.user.font_size, 18)
        self.assertTrue(self.user.is_bold)
        self.assertEqual(self.user.theme, 'forest')  # Preserved!

    def test_contact_phone_availability_api(self):
        """Contact phone check returns current business hours availability."""
        resp = self.client.get(reverse('api_contact_phone_check'))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['status'], 'ok')
        self.assertIn('is_open', data)
        self.assertIn('operating_hours', data)

    def test_contact_email_send_api(self):
        """Contact email sending validates fields and delivers message."""
        from django.core import mail
        resp = self.client.post(
            reverse('api_contact_send_email'),
            data=json.dumps({
                'sender_name': 'Inquiry Tester',
                'sender_email': 'tester@example.com',
                'sender_phone': '09171234567',
                'purpose': 'Consultation cost estimate',
                'subject': 'Tooth Whitening Pricing Question',
                'message': 'Hello, I would like to inquire about the cost of take-home whitening kits.'
            }),
            content_type='application/json'
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'ok')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Tooth Whitening Pricing Question', mail.outbox[0].subject)
        self.assertEqual(mail.outbox[0].reply_to, ['tester@example.com'])


class EnvironmentAndSecurityConfigTests(TestCase):
    """
    QA and Security tests for centralized Django environment configuration,
    startup secret validation, SMTP, password reset, file upload limits,
    and secret log redaction.
    """

    def test_centralized_settings_loaded(self):
        """Verify centralized SMTP, security, and integration settings exist in django.conf.settings."""
        from django.conf import settings
        self.assertTrue(hasattr(settings, 'SECRET_KEY'))
        self.assertFalse(settings.SECRET_KEY.startswith('django-insecure-'))
        self.assertNotIn('*', settings.ALLOWED_HOSTS)
        self.assertTrue(hasattr(settings, 'EMAIL_BACKEND'))
        self.assertTrue(hasattr(settings, 'EMAIL_HOST'))
        self.assertTrue(hasattr(settings, 'EMAIL_PORT'))
        self.assertTrue(hasattr(settings, 'EMAIL_USE_TLS'))
        self.assertTrue(hasattr(settings, 'EMAIL_USE_SSL'))
        self.assertTrue(hasattr(settings, 'EMAIL_HOST_USER'))
        self.assertTrue(hasattr(settings, 'EMAIL_HOST_PASSWORD'))
        self.assertTrue(hasattr(settings, 'DEFAULT_FROM_EMAIL'))
        self.assertTrue(hasattr(settings, 'SERVER_EMAIL'))
        self.assertTrue(hasattr(settings, 'EMAIL_TIMEOUT'))
        self.assertTrue(hasattr(settings, 'CSRF_TRUSTED_ORIGINS'))
        self.assertTrue(hasattr(settings, 'CORS_ALLOWED_ORIGINS'))
        self.assertTrue(hasattr(settings, 'SEMAPHORE_API_KEY'))
        self.assertTrue(hasattr(settings, 'CLINIC_PHONE'))
        self.assertTrue(hasattr(settings, 'CLINIC_MOBILE'))
        self.assertTrue(hasattr(settings, 'CLINIC_ADDRESS'))

    def test_production_startup_validation_blocks_unsafe_configs(self):
        """Verify validate_environment_config prevents unsafe production startups."""
        from django.core.exceptions import ImproperlyConfigured
        from config.settings import validate_environment_config

        valid_kwargs = dict(
            env_mode='production',
            debug_enabled=False,
            secret_key='a' * 64,
            allowed_hosts=['rombines.dental', 'www.rombines.dental'],
            email_backend='django.core.mail.backends.smtp.EmailBackend',
            email_host='smtp.gmail.com',
            email_user='care@rombines.dental',
            email_password='strong-smtp-password',
            use_tls=True,
            use_ssl=False,
            postgres_db='rombines_prod',
            postgres_user='rombines_user',
            postgres_password='strong-db-password',
            postgres_host='db.internal',
            database_url='',
        )

        # 1. Valid production configuration passes cleanly
        validate_environment_config(**valid_kwargs)

        # 2. DEBUG=True in production must fail
        with self.assertRaises(ImproperlyConfigured):
            validate_environment_config(**{**valid_kwargs, 'debug_enabled': True})

        # 3. Missing or insecure SECRET_KEY in production must fail
        for bad_key in ['', 'short', 'django-insecure-123456789012345678901234567890123456', 'changeme']:
            with self.assertRaises(ImproperlyConfigured):
                validate_environment_config(**{**valid_kwargs, 'secret_key': bad_key})

        # 4. Wildcard '*' or empty ALLOWED_HOSTS in production must fail
        with self.assertRaises(ImproperlyConfigured):
            validate_environment_config(**{**valid_kwargs, 'allowed_hosts': ['*']})
        with self.assertRaises(ImproperlyConfigured):
            validate_environment_config(**{**valid_kwargs, 'allowed_hosts': []})

        # 5. Both EMAIL_USE_TLS and EMAIL_USE_SSL True simultaneously must fail
        with self.assertRaises(ImproperlyConfigured):
            validate_environment_config(**{**valid_kwargs, 'use_tls': True, 'use_ssl': True})

        # 6. Missing SMTP password in production with SMTP backend must fail
        with self.assertRaises(ImproperlyConfigured):
            validate_environment_config(**{**valid_kwargs, 'email_password': ''})

        # 7. Missing PostgreSQL password in production when POSTGRES_DB is set must fail
        with self.assertRaises(ImproperlyConfigured):
            validate_environment_config(**{**valid_kwargs, 'postgres_password': ''})

    def test_secret_redaction_logging_filter(self):
        """Verify SecretRedactionFilter masks SECRET_KEY in log messages."""
        import logging
        from django.conf import settings
        from config.settings import SecretRedactionFilter

        redactor = SecretRedactionFilter()
        record = logging.LogRecord(
            name='rombines',
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg=f"Diagnostic trace with key={settings.SECRET_KEY}",
            args=(),
            exc_info=None,
        )
        redactor.filter(record)
        self.assertNotIn(settings.SECRET_KEY, record.msg)
        self.assertIn('[REDACTED_SECRET]', record.msg)

    def test_password_reset_email_workflow(self):
        """Verify Django password reset flow sends recovery email using centralized email settings."""
        from django.core import mail
        User.objects.create_user(
            username='reset_patient',
            email='reset_patient@rombines.dental',
            password='OldPassword123!',
            role=User.ROLE_PATIENT,
        )
        resp = self.client.post(reverse('password_reset'), {'email': 'reset_patient@rombines.dental'})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('reset_patient@rombines.dental', mail.outbox[0].to)

    def test_avatar_upload_size_and_format_enforcement(self):
        """Verify avatar upload validates allowed formats and MAX_AVATAR_UPLOAD_SIZE_BYTES."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings

        user = User.objects.create_user(
            username='avatar_tester',
            email='avatar@rombines.dental',
            password='AvatarPassword123!',
            role=User.ROLE_PATIENT,
        )
        self.client.force_login(user)

        # Reject invalid extension
        bad_file = SimpleUploadedFile("malicious.exe", b"not-an-image", content_type="application/octet-stream")
        resp_bad = self.client.post(reverse('api_upload_avatar'), {'avatar': bad_file})
        self.assertEqual(resp_bad.status_code, 400)

        # Reject file exceeding configured byte limit
        with override_settings(MAX_AVATAR_UPLOAD_SIZE_BYTES=10, MAX_AVATAR_UPLOAD_SIZE_MB=1):
            oversized = SimpleUploadedFile("large.png", b"x" * 64, content_type="image/png")
            resp_large = self.client.post(reverse('api_upload_avatar'), {'avatar': oversized})
            self.assertEqual(resp_large.status_code, 400)

    def test_provision_superadmin_requires_password(self):
        """Verify provision_superadmin refuses to run with a hardcoded password when none is provided."""
        import os
        from unittest.mock import patch
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from django.test import override_settings

        with override_settings(SUPERADMIN_INITIAL_PASSWORD=''):
            with patch.dict(os.environ, {'SUPERADMIN_INITIAL_PASSWORD': ''}):
                with self.assertRaises(CommandError):
                    call_command('provision_superadmin', username='no_pw_super', email='nopw@rombines.dental')


class GmailSmtpAndCentralizedNotificationTests(TestCase):
    """
    Comprehensive QA & Security Test Suite for Gmail SMTP integration,
    live connection diagnostic flow, centralized notification service,
    NotificationLog tracking, duplicate suppression, and Admin SMTP testing endpoints.
    """

    def setUp(self):
        from datetime import date, timedelta
        self.admin_user = User.objects.create_user(
            username='smtp_admin',
            email='admin_smtp@rombines.dental',
            password='AdminPassword123!',
            role=User.ROLE_ADMIN,
        )
        self.staff_user = User.objects.create_user(
            username='smtp_staff',
            email='staff_smtp@rombines.dental',
            password='StaffPassword123!',
            role=User.ROLE_STAFF,
        )
        self.patient_user = User.objects.create_user(
            username='smtp_patient',
            email='patient_smtp@rombines.dental',
            password='PatientPassword123!',
            first_name='Maria',
            last_name='Santos',
            role=User.ROLE_PATIENT,
        )
        # Find next non-Sunday date
        next_day = date.today() + timedelta(days=2)
        if next_day.weekday() == 6:
            next_day += timedelta(days=1)
        self.valid_visit_date = next_day

    def test_01_live_smtp_connection_starttls_auth_and_submission_flow(self):
        """
        Tests 1-4: Verify SMTP host/port connection, STARTTLS handshake,
        Gmail App Password authentication, and test email submission.
        """
        from unittest.mock import MagicMock, patch
        from audit.models import NotificationLog
        from config.email_service import run_live_smtp_connection_test

        mock_smtp_instance = MagicMock()
        mock_smtp_instance.ehlo.return_value = (250, b"smtp.gmail.com at your service")
        mock_smtp_instance.has_extn.return_value = True
        mock_smtp_instance.starttls.return_value = (220, b"2.0.0 Ready to start TLS")
        mock_smtp_instance.sock.cipher.return_value = ('TLS_AES_256_GCM_SHA384', 'TLSv1.3', 256)
        mock_smtp_instance.login.return_value = (235, b"2.7.0 Accepted")
        mock_smtp_instance.sendmail.return_value = {}

        with patch('config.email_service.smtplib.SMTP', return_value=mock_smtp_instance) as mock_smtp_cls:
            result = run_live_smtp_connection_test(
                recipient_email='rombines.dental.clinic.bayawan@gmail.com',
                send_test_message=True,
                actor=self.admin_user,
            )

        self.assertTrue(result['success'])
        self.assertEqual(result['subject'], 'Django System - Gmail SMTP Connection Test')
        self.assertIn('Gmail SMTP integration has been tested successfully.', result['message'])
        for step_key in ['env_check', 'config_validation', 'tcp_connection', 'starttls', 'authentication', 'message_submission']:
            self.assertTrue(result['steps'][step_key]['passed'], f"Step {step_key} should pass")

        mock_smtp_cls.assert_called_once()
        mock_smtp_instance.starttls.assert_called_once()
        mock_smtp_instance.login.assert_called_once()
        mock_smtp_instance.sendmail.assert_called_once()

        log_entry = NotificationLog.objects.get(id=result['log_id'])
        self.assertEqual(log_entry.status, NotificationLog.STATUS_SENT)
        self.assertEqual(log_entry.notification_type, 'SMTP_TEST')
        self.assertIsNotNone(log_entry.sent_at)

    def test_02_appointment_request_and_staff_alert_notifications(self):
        """
        Tests 5 & 10: Submitting an appointment request sends both the
        Patient Request Confirmation email and the Staff Alert email.
        """
        from django.core import mail
        from audit.models import NotificationLog

        self.client.force_login(self.patient_user)
        resp = self.client.post(
            reverse('create_appointment'),
            data=json.dumps({
                'service': 'Dental Cleaning & Prophylaxis',
                'preferredDate': self.valid_visit_date.isoformat(),
                'preferredTime': 'Morning (9:00 AM - 12:00 PM)',
                'notes': 'Routine semi-annual checkup',
            }),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertGreaterEqual(len(mail.outbox), 2)

        patient_log = NotificationLog.objects.filter(
            notification_type='APPOINTMENT_REQUEST',
            recipient=self.patient_user.email,
        ).first()
        staff_log = NotificationLog.objects.filter(
            notification_type='STAFF_APPOINTMENT_ALERT',
        ).first()
        self.assertIsNotNone(patient_log)
        self.assertEqual(patient_log.status, NotificationLog.STATUS_SENT)
        self.assertIsNotNone(staff_log)
        self.assertEqual(staff_log.status, NotificationLog.STATUS_SENT)

    def test_03_appointment_approval_and_rejection_notifications(self):
        """
        Tests 6 & 7: Confirming or rejecting an appointment sends HTML + plain-text
        notifications via the centralized email service and logs delivery status.
        """
        from django.core import mail
        from appointments.models import Appointment
        from audit.models import NotificationLog

        appt = Appointment.objects.create(
            appointment_ref='APT-QA01',
            patient=self.patient_user,
            service='Root Canal Consultation',
            preferred_date=self.valid_visit_date,
            preferred_time='Afternoon (1:00 PM - 4:00 PM)',
            status=Appointment.STATUS_PENDING,
        )
        self.client.force_login(self.staff_user)

        # Approve (CONFIRMED)
        resp_confirm = self.client.post(
            reverse('confirm_appointment', args=[appt.id]),
            data=json.dumps({}),
            content_type='application/json',
        )
        self.assertEqual(resp_confirm.status_code, 200)
        self.assertTrue(
            NotificationLog.objects.filter(
                notification_type='APPOINTMENT_CONFIRMED',
                recipient=self.patient_user.email,
                status=NotificationLog.STATUS_SENT,
            ).exists()
        )

        # Reject (REJECTED)
        appt2 = Appointment.objects.create(
            appointment_ref='APT-QA02',
            patient=self.patient_user,
            service='Orthodontic Braces Adjustment',
            preferred_date=self.valid_visit_date,
            preferred_time='Morning (9:00 AM - 12:00 PM)',
            status=Appointment.STATUS_PENDING,
        )
        resp_reject = self.client.post(
            reverse('update_appointment_status', args=[appt2.id]),
            data=json.dumps({
                'status': 'REJECTED',
                'cancellation_reason': 'Orthodontist unavailable on selected date.',
            }),
            content_type='application/json',
        )
        self.assertEqual(resp_reject.status_code, 200)
        self.assertTrue(
            NotificationLog.objects.filter(
                notification_type='APPOINTMENT_REJECTED',
                recipient=self.patient_user.email,
                status=NotificationLog.STATUS_SENT,
            ).exists()
        )
        self.assertGreaterEqual(len(mail.outbox), 2)

    def test_04_account_registration_and_password_reset_logging_security(self):
        """
        Tests 8 & 9: Patient self-registration sends ACCOUNT_REGISTRATION email;
        Password reset sends PASSWORD_RESET email without logging reset tokens.
        """
        from audit.models import NotificationLog

        resp_signup = self.client.post(
            reverse('signup'),
            data=json.dumps({
                'name': 'Carlo Mendoza',
                'email': 'carlo.mendoza@example.com',
                'username': 'carlomendoza',
                'phone': '09179998877',
                'password': 'StrongPassword123!',
                'confirmPassword': 'StrongPassword123!',
                'termsAccepted': True,
            }),
            content_type='application/json',
        )
        self.assertEqual(resp_signup.status_code, 200)
        verify_log = NotificationLog.objects.filter(
            notification_type='EMAIL_VERIFICATION',
            recipient='carlo.mendoza@example.com',
        ).first()
        self.assertIsNotNone(verify_log)
        self.assertEqual(verify_log.status, NotificationLog.STATUS_SENT)

        import re
        from django.core import mail
        verify_email = next(m for m in mail.outbox if 'carlo.mendoza@example.com' in m.to)
        match = re.search(r'/accounts/verify-email/([^/]+)/([^/\s"\']+)/', verify_email.body)
        self.assertIsNotNone(match)
        resp_verify = self.client.get(reverse('verify_email', args=[match.group(1), match.group(2)]))
        self.assertEqual(resp_verify.status_code, 200)

        reg_log = NotificationLog.objects.filter(
            notification_type='ACCOUNT_REGISTRATION',
            recipient='carlo.mendoza@example.com',
        ).first()
        self.assertIsNotNone(reg_log)
        self.assertEqual(reg_log.status, NotificationLog.STATUS_SENT)

        # Trigger password reset and ensure no reset token is stored in NotificationLog
        self.client.logout()
        resp_reset = self.client.post(reverse('password_reset'), {'email': 'carlo.mendoza@example.com'})
        self.assertEqual(resp_reset.status_code, 302)
        pw_log = NotificationLog.objects.filter(
            notification_type='PASSWORD_RESET',
            recipient='carlo.mendoza@example.com',
        ).first()
        self.assertIsNotNone(pw_log)
        self.assertEqual(pw_log.status, NotificationLog.STATUS_SENT)
        self.assertNotIn('password-reset-confirm', pw_log.subject)
        self.assertEqual(pw_log.failure_reason, '')

    def test_05_invalid_recipient_and_header_injection_protection(self):
        """
        Tests 11 & 12: Invalid email addresses and CRLF header injection attempts
        are rejected and logged as Failed in NotificationLog.
        """
        from audit.models import NotificationLog
        from config.email_service import send_system_email

        bad_email_res = send_system_email(
            recipient_email='not-an-email-address',
            subject='Test Invalid Recipient',
            text_body='Body text',
            notification_type='TEST_VALIDATION',
        )
        self.assertFalse(bad_email_res['sent'])
        self.assertEqual(bad_email_res['status'], NotificationLog.STATUS_FAILED)

        header_inj_res = send_system_email(
            recipient_email='valid@example.com',
            subject="Injected Subject\r\nBcc: attacker@evil.com",
            text_body='Body text',
            notification_type='TEST_HEADER_INJECTION',
        )
        self.assertFalse(header_inj_res['sent'])
        self.assertEqual(header_inj_res['status'], NotificationLog.STATUS_FAILED)

    def test_06_bad_app_password_and_timeout_handling_without_secret_leak(self):
        """
        Tests 13 & 14: Incorrect App Password and SMTP timeout errors are handled
        gracefully, recorded as Failed, and never leak EMAIL_HOST_PASSWORD.
        """
        import smtplib
        import socket
        from unittest.mock import MagicMock, patch
        from django.conf import settings
        from config.email_service import run_live_smtp_connection_test

        # Simulate bad App Password
        mock_smtp_auth_fail = MagicMock()
        mock_smtp_auth_fail.ehlo.return_value = (250, b"smtp.gmail.com")
        mock_smtp_auth_fail.has_extn.return_value = True
        mock_smtp_auth_fail.starttls.return_value = (220, b"Ready")
        mock_smtp_auth_fail.login.side_effect = smtplib.SMTPAuthenticationError(
            535,
            f"5.7.8 Username and Password ({settings.EMAIL_HOST_PASSWORD}) not accepted".encode('utf-8'),
        )

        with patch('config.email_service.smtplib.SMTP', return_value=mock_smtp_auth_fail):
            auth_fail_res = run_live_smtp_connection_test(recipient_email='rombines.dental.clinic.bayawan@gmail.com')

        self.assertFalse(auth_fail_res['success'])
        self.assertEqual(auth_fail_res['failed_step'], 'authentication')
        if settings.EMAIL_HOST_PASSWORD:
            self.assertNotIn(settings.EMAIL_HOST_PASSWORD, auth_fail_res['error'])

        # Simulate connection timeout
        with patch('config.email_service.smtplib.SMTP', side_effect=socket.timeout("timed out")):
            timeout_res = run_live_smtp_connection_test(recipient_email='rombines.dental.clinic.bayawan@gmail.com')

        self.assertFalse(timeout_res['success'])
        self.assertEqual(timeout_res['failed_step'], 'tcp_connection')
        self.assertIn('timed out', timeout_res['error'].lower())

    def test_07_duplicate_notification_prevention(self):
        """
        Test 15: Duplicate notifications sharing the same dedup_key and recipient
        within the deduplication window are automatically suppressed.
        """
        from django.core import mail
        from config.email_service import send_system_email

        first = send_system_email(
            recipient_email='dedup@example.com',
            subject='Appointment Confirmed #APT-9999',
            text_body='First confirmation email.',
            notification_type='APPOINTMENT_CONFIRMED',
            dedup_key='apt_confirm_9999',
            dedup_window_seconds=60,
        )
        second = send_system_email(
            recipient_email='dedup@example.com',
            subject='Appointment Confirmed #APT-9999',
            text_body='Duplicate confirmation email.',
            notification_type='APPOINTMENT_CONFIRMED',
            dedup_key='apt_confirm_9999',
            dedup_window_seconds=60,
        )
        self.assertTrue(first['sent'])
        self.assertFalse(first['skipped_duplicate'])
        self.assertFalse(second['sent'])
        self.assertTrue(second['skipped_duplicate'])
        self.assertEqual(len(mail.outbox), 1)

    def test_08_admin_smtp_testing_endpoints_permissions_and_password_masking(self):
        """
        Tests 16 & 17: Unauthorized users (anonymous, patient, staff) are blocked from
        /api/admin/smtp-status/ and /api/admin/smtp-test/, while Admin users can access
        them without EMAIL_HOST_PASSWORD ever being exposed.
        """
        from unittest.mock import patch
        from django.conf import settings

        # 1. Anonymous user -> 401
        self.client.logout()
        self.assertEqual(self.client.get(reverse('api_admin_smtp_status')).status_code, 401)
        self.assertEqual(self.client.post(reverse('api_admin_smtp_test')).status_code, 401)

        # 2. Patient user -> 403
        self.client.force_login(self.patient_user)
        self.assertEqual(self.client.get(reverse('api_admin_smtp_status')).status_code, 403)
        self.assertEqual(self.client.post(reverse('api_admin_smtp_test')).status_code, 403)

        # 3. Staff user -> 403
        self.client.force_login(self.staff_user)
        self.assertEqual(self.client.get(reverse('api_admin_smtp_status')).status_code, 403)
        self.assertEqual(self.client.post(reverse('api_admin_smtp_test')).status_code, 403)

        # 4. Admin user -> 200 and password is never present in JSON payload
        self.client.force_login(self.admin_user)
        status_resp = self.client.get(reverse('api_admin_smtp_status'))
        self.assertEqual(status_resp.status_code, 200)
        raw_json = status_resp.content.decode('utf-8')
        if settings.EMAIL_HOST_PASSWORD:
            self.assertNotIn(settings.EMAIL_HOST_PASSWORD, raw_json)
        self.assertNotIn('email_host_password', raw_json.lower())
        self.assertTrue(status_resp.json()['smtp']['configured'])

        with patch('config.email_service.run_live_smtp_connection_test', return_value={
            'success': True,
            'failed_step': None,
            'error': '',
            'recipient': 'rombines.dental.clinic.bayawan@gmail.com',
            'subject': 'Django System - Gmail SMTP Connection Test',
            'message': 'This is an automated test email from the system. Gmail SMTP integration has been tested successfully.',
            'timestamp': '2026-11-05 13:45:00 PST',
            'steps': {'env_check': {'passed': True, 'detail': 'OK'}},
            'delivery_note': 'OK',
            'log_id': 1,
        }):
            test_resp = self.client.post(
                reverse('api_admin_smtp_test'),
                data=json.dumps({'recipient_email': 'rombines.dental.clinic.bayawan@gmail.com'}),
                content_type='application/json',
            )
        self.assertEqual(test_resp.status_code, 200)
        self.assertEqual(test_resp.json()['status'], 'ok')

    def test_09_forgot_password_nonexistent_vs_existing_email_validation(self):
        """
        Verify Forgot Password prevents account enumeration (F-11) by returning
        uniform responses when the typed email does NOT exist vs. when it exists,
        while only dispatching an actual reset email for registered accounts.
        """
        from django.core import mail
        from config.security import reset_all_rate_limits

        reset_all_rate_limits()
        self.client.logout()
        mail.outbox.clear()

        # 1. Non-existent email on HTML form (/accounts/password-reset/) -> uniform 302 redirect, 0 emails sent
        resp_missing = self.client.post(
            reverse('password_reset'),
            {'email': 'unknown_user_not_in_db@gmail.com'},
        )
        self.assertEqual(resp_missing.status_code, 302)
        self.assertEqual(len(mail.outbox), 0)

        # 2. Non-existent email on JSON API (/accounts/api/password-reset/) -> uniform 200 OK, 0 emails sent
        api_missing = self.client.post(
            reverse('api_password_reset'),
            data=json.dumps({'email': 'unknown_user_not_in_db@gmail.com'}),
            content_type='application/json',
        )
        self.assertEqual(api_missing.status_code, 200)
        self.assertEqual(api_missing.json()['status'], 'ok')
        self.assertNotIn('exists', api_missing.json())
        self.assertEqual(len(mail.outbox), 0)

        # 3. Existing registered email on HTML form -> uniform 302 redirect, sends reset link to that email
        resp_valid = self.client.post(
            reverse('password_reset'),
            {'email': self.patient_user.email},
        )
        self.assertEqual(resp_valid.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.patient_user.email, mail.outbox[0].to)
        self.assertIn('/accounts/password-reset-confirm/', mail.outbox[0].body)
        self.assertEqual(len(mail.outbox[0].alternatives), 1)
        self.assertIn('Reset My Password', mail.outbox[0].alternatives[0][0])

        # 4. Existing registered email on JSON API -> uniform 200 OK, sends reset link to that email
        api_valid = self.client.post(
            reverse('api_password_reset'),
            data=json.dumps({'email': self.patient_user.email}),
            content_type='application/json',
        )
        self.assertEqual(api_valid.status_code, 200)
        self.assertEqual(api_valid.json()['status'], 'ok')
        self.assertNotIn('exists', api_valid.json())
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn(self.patient_user.email, mail.outbox[1].to)


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    EMAIL_HOST_USER='rombines.dental.clinic.bayawan@gmail.com',
    DEFAULT_FROM_EMAIL='Rombines Dental Clinic <rombines.dental.clinic.bayawan@gmail.com>',
)
class EmailValidationAndRegistrationConfirmationTests(TestCase):
    """
    Tests all 10 required scenarios for Email Validation and Registration Confirmation.
    """

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.client = Client()

    def _post_signup(self, email, username, name='Test Patient'):
        return self.client.post(
            reverse('signup'),
            data=json.dumps({
                'name': name,
                'email': email,
                'username': username,
                'phone': '09171234567',
                'password': 'StrongPassword123!',
                'confirmPassword': 'StrongPassword123!',
                'termsAccepted': True,
            }),
            content_type='application/json',
        )

    def test_01_valid_gmail_creates_pending_unverified_account_until_verified(self):
        """Scenario 1 & 7: Valid Gmail address creates pending unverified account; login blocked until verified."""
        from django.core import mail
        import re

        res = self._post_signup('juan.delacruz.valid@gmail.com', 'juandelacruz')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['status'], 'ok')
        self.assertTrue(data['verification_required'])

        user = User.objects.get(email='juan.delacruz.valid@gmail.com')
        self.assertFalse(user.email_verified)
        self.assertFalse(user.is_active)
        self.assertEqual(user.status, User.STATUS_PENDING_VERIFICATION)
        self.assertTrue(bool(user.email_verification_token_hash))

        # Scenario 7: Attempt to access account before email verification -> blocked (403)
        login_res = self.client.post(
            reverse('login'),
            data=json.dumps({'identifier': 'juan.delacruz.valid@gmail.com', 'password': 'StrongPassword123!'}),
            content_type='application/json',
        )
        self.assertEqual(login_res.status_code, 403)
        self.assertTrue(login_res.json().get('email_verification_required'))

        # Verify email using token from outbox
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r'/accounts/verify-email/([^/]+)/([^/\s"\']+)/', mail.outbox[0].body)
        self.assertIsNotNone(match)
        # Ensure plaintext token is NOT stored in DB (only SHA-256 hash)
        self.assertNotEqual(user.email_verification_token_hash, match.group(2))

        verify_res = self.client.get(reverse('verify_email', args=[match.group(1), match.group(2)]))
        self.assertEqual(verify_res.status_code, 200)
        self.assertContains(verify_res, 'Email successfully verified!')

        user.refresh_from_db()
        self.assertTrue(user.email_verified)
        self.assertTrue(user.is_active)
        self.assertEqual(user.status, User.STATUS_ACTIVE)
        self.assertEqual(user.email_verification_token_hash, '')

        # Scenario 10: Registration confirmation email sent after activation without exposing password/token
        self.assertEqual(len(mail.outbox), 2)
        confirm_msg = mail.outbox[1]
        self.assertIn('juan.delacruz.valid@gmail.com', confirm_msg.to)
        self.assertIn('Patient', confirm_msg.body)
        self.assertNotIn('StrongPassword123!', confirm_msg.body)
        self.assertNotIn(match.group(2), confirm_msg.body)

        # Reusing the same token is rejected
        reuse_res = self.client.get(reverse('verify_email', args=[match.group(1), match.group(2)]))
        self.assertEqual(reuse_res.status_code, 400)

    def test_02_valid_non_gmail_address_supported(self):
        """Scenario 2: Non-Gmail addresses (e.g. yahoo.com) are accepted and verified via email."""
        from django.core import mail
        import re

        res = self._post_signup('maria.santos@yahoo.com', 'mariasantos', name='Maria Santos')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()['verification_required'])
        self.assertEqual(len(mail.outbox), 1)

        match = re.search(r'/accounts/verify-email/([^/]+)/([^/\s"\']+)/', mail.outbox[0].body)
        self.assertIsNotNone(match)
        verify_res = self.client.get(reverse('verify_email', args=[match.group(1), match.group(2)]))
        self.assertEqual(verify_res.status_code, 200)
        user = User.objects.get(email='maria.santos@yahoo.com')
        self.assertTrue(user.email_verified)
        self.assertTrue(user.is_active)

    def test_03_invalid_and_undeliverable_email_rejected(self):
        """Scenario 3: Rejects malformed, disposable, typo, and nonexistent/undeliverable domains."""
        # Malformed
        r1 = self._post_signup('not-an-email', 'baduser1')
        self.assertEqual(r1.status_code, 400)

        # Disposable domain
        r2 = self._post_signup('temp@mailinator.com', 'baduser2')
        self.assertEqual(r2.status_code, 400)

        # Typo domain
        r3 = self._post_signup('user@gmial.com', 'baduser3')
        self.assertEqual(r3.status_code, 400)

        # Nonexistent / unresolvable domain (DNS lookup raises gaierror)
        with patch('socket.getaddrinfo', side_effect=OSError('DNS resolution failed')):
            r4 = self._post_signup('person@nonexistent-domain-xyz-9999.invalid', 'baduser4')
            self.assertEqual(r4.status_code, 400)

    def test_04_duplicate_email_rejected(self):
        """Scenario 4: Already registered email address is rejected."""
        User.objects.create_user(
            username='existingp',
            email='existing@gmail.com',
            password='StrongPassword123!',
            role=User.ROLE_PATIENT,
            email_verified=True,
        )
        res = self._post_signup('existing@gmail.com', 'newuser2')
        self.assertEqual(res.status_code, 400)
        self.assertIn('already registered', res.json()['message'].lower())

    def test_05_expired_verification_token_rejected(self):
        """Scenario 6: Expired verification tokens (>24 hours) are rejected."""
        from django.core import mail
        import re

        res = self._post_signup('expired.user@gmail.com', 'expireduser')
        self.assertEqual(res.status_code, 200)
        match = re.search(r'/accounts/verify-email/([^/]+)/([^/\s"\']+)/', mail.outbox[0].body)
        self.assertIsNotNone(match)

        user = User.objects.get(email='expired.user@gmail.com')
        with patch('accounts.views.EMAIL_VERIFICATION_MAX_AGE_SECONDS', -1):
            verify_res = self.client.get(reverse('verify_email', args=[match.group(1), match.group(2)]))
        self.assertEqual(verify_res.status_code, 400)
        self.assertContains(verify_res, 'expired', status_code=400)
        user.refresh_from_db()
        self.assertFalse(user.email_verified)

    def test_06_resend_verification_email_and_rate_limit(self):
        """Scenario 8: Resending verification emails works and enforces rate limiting (max 3 per 15 min)."""
        from django.core import mail

        res = self._post_signup('resend.user@gmail.com', 'resenduser')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)

        # Up to 3 resends allowed within window
        for _ in range(3):
            r_ok = self.client.post(
                reverse('api_resend_verification_email'),
                data=json.dumps({'email': 'resend.user@gmail.com'}),
                content_type='application/json',
            )
            self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(len(mail.outbox), 4)

        # 4th resend is rate-limited (429)
        r_limited = self.client.post(
            reverse('api_resend_verification_email'),
            data=json.dumps({'email': 'resend.user@gmail.com'}),
            content_type='application/json',
        )
        self.assertEqual(r_limited.status_code, 429)

    def test_07_smtp_connection_failure_handled_gracefully(self):
        """Scenario 9: SMTP connection failure returns 502 with clear feedback and does not activate user."""
        with patch('config.email_service.EmailMultiAlternatives.send', side_effect=ConnectionRefusedError('SMTP down')):
            res = self._post_signup('smtp.fail@gmail.com', 'smtpfailuser')
        self.assertEqual(res.status_code, 502)
        self.assertIn('could not deliver the verification email', res.json()['message'].lower())
        self.assertFalse(User.objects.filter(email='smtp.fail@gmail.com', email_verified=True).exists())





