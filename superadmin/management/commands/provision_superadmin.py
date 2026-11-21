import os
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from accounts.models import User
from audit.models import log_activity


class Command(BaseCommand):
    help = "Provisions or updates the dedicated Superadmin account."

    def add_arguments(self, parser):
        parser.add_argument(
            '--username',
            type=str,
            default=None,
            help='Superadmin username (defaults to SUPERADMIN_USERNAME in .env)'
        )
        parser.add_argument(
            '--email',
            type=str,
            default=None,
            help='Superadmin email (defaults to SUPERADMIN_EMAIL in .env)'
        )
        parser.add_argument(
            '--password',
            type=str,
            default=None,
            help='Superadmin initial password (or set SUPERADMIN_INITIAL_PASSWORD in .env)'
        )

    def handle(self, *args, **options):
        username = (options['username'] or getattr(settings, 'SUPERADMIN_USERNAME', 'superadmin')).strip()
        email = (options['email'] or getattr(settings, 'SUPERADMIN_EMAIL', 'superadmin@rombines.dental')).strip().lower()
        password = (
            options['password']
            or getattr(settings, 'SUPERADMIN_INITIAL_PASSWORD', '')
            or os.environ.get('SUPERADMIN_INITIAL_PASSWORD', '')
        ).strip()

        if not password:
            raise CommandError(
                "Superadmin initial password is required. Set SUPERADMIN_INITIAL_PASSWORD in your "
                ".env file or pass --password on the command line."
            )

        user, created = User.objects.get_or_create(username=username, defaults={'email': email})

        user.email = email
        user.role = User.ROLE_SUPERADMIN
        user.status = User.STATUS_ACTIVE
        user.is_active = True
        user.is_staff = True
        user.is_superuser = True
        user.first_name = 'Super'
        user.last_name = 'Admin'
        try:
            validate_password(password, user=user)
        except ValidationError as exc:
            raise CommandError(f"Superadmin password failed policy validation: {'; '.join(exc.messages)}")
        user.set_password(password)
        user.save()

        action = "Created new" if created else "Updated existing"
        log_activity(
            'SUPERADMIN_PROVISIONED',
            user=user,
            details=f"{action} superadmin account: {username} ({email})"
        )

        self.stdout.write(self.style.SUCCESS(
            f"Successfully {action.lower()} superadmin account.\n"
            f" - Username: {username}\n"
            f" - Email:    {email}\n"
            f" - Role:     {user.role}\n"
            f" - Portal:   /superadmin/login/\n"
            f" - Dashboard:/superadmin/dashboard/"
        ))
