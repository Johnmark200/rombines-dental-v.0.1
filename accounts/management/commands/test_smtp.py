"""
Management command to perform an actual Gmail SMTP connection, STARTTLS,
authentication, and live test email submission check.

Usage:
    py manage.py test_smtp
    py manage.py test_smtp --recipient your-authorized@email.com
"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from config.email_service import get_smtp_configuration_status, run_live_smtp_connection_test


class Command(BaseCommand):
    help = "Run a live Gmail SMTP connection, STARTTLS, authentication, and test email submission check."

    def add_arguments(self, parser):
        parser.add_argument(
            '--recipient',
            type=str,
            default='',
            help="Authorized recipient email address for the live test message (defaults to EMAIL_HOST_USER).",
        )
        parser.add_argument(
            '--no-send',
            action='store_true',
            help="Only verify TCP connection, STARTTLS, and authentication without sending the test email.",
        )

    def handle(self, *args, **options):
        status = get_smtp_configuration_status()
        recipient = (options.get('recipient') or '').strip() or settings.EMAIL_HOST_USER
        send_msg = not bool(options.get('no_send'))

        self.stdout.write(self.style.MIGRATE_HEADING("=== GMAIL SMTP LIVE CONNECTION & DELIVERY TEST ==="))
        self.stdout.write(f"  EMAIL_BACKEND      : {status['email_backend']}")
        self.stdout.write(f"  EMAIL_HOST         : {status['email_host']}:{status['email_port']}")
        self.stdout.write(f"  EMAIL_USE_TLS      : {status['email_use_tls']} (SSL={status['email_use_ssl']})")
        self.stdout.write(f"  EMAIL_HOST_USER    : {status['email_host_user']}")
        self.stdout.write(f"  APP_PASSWORD_SET   : {status['app_password_configured']} ({status['app_password_length']} chars, masked)")
        self.stdout.write(f"  DEFAULT_FROM_EMAIL : {status['default_from_email']}")
        self.stdout.write(f"  SERVER_EMAIL       : {status['server_email']}")
        self.stdout.write(f"  EMAIL_TIMEOUT      : {status['email_timeout']}s")
        self.stdout.write(f"  TEST RECIPIENT     : {recipient}")
        self.stdout.write("-" * 60)

        result = run_live_smtp_connection_test(
            recipient_email=recipient,
            send_test_message=send_msg,
        )

        for step_name, step_info in result['steps'].items():
            badge = self.style.SUCCESS("[PASS]") if step_info['passed'] else self.style.ERROR("[FAIL]")
            self.stdout.write(f"  {badge} {step_name.upper():<20}: {step_info['detail']}")

        self.stdout.write("-" * 60)
        if result['success']:
            self.stdout.write(self.style.SUCCESS(f"RESULT: SUCCESS at {result['timestamp']}"))
            self.stdout.write(f"  NotificationLog ID : {result['log_id']}")
            self.stdout.write(f"  Delivery Note      : {result['delivery_note']}")
        else:
            raise CommandError(
                f"SMTP test failed at step '{result['failed_step']}': {result['error']}"
            )
