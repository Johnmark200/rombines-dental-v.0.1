"""
Management command to enforce Philippine RA 10173 (Data Privacy Act of 2012)
data retention and secure disposal / anonymization policies (F-22).

Usage:
    python manage.py purge_expired_data --dry-run
    python manage.py purge_expired_data --years 10
"""
from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from patients.models import PatientProfile
from audit.models import log_activity


class Command(BaseCommand):
    help = "Anonymizes or disposes of inactive patient profiles that have exceeded the statutory retention period"

    def add_arguments(self, parser):
        parser.add_argument(
            "--years",
            type=int,
            default=10,
            help="Statutory retention period in years after last clinical activity (default: 10 years)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="List records eligible for retention anonymization without modifying the database",
        )

    def handle(self, *args, **options):
        years = max(1, int(options["years"]))
        dry_run = bool(options["dry_run"])
        today = timezone.localdate()
        cutoff_dt = timezone.now() - timedelta(days=years * 365)

        eligible = PatientProfile.objects.select_related("user").filter(
            is_anonymized=False,
        )

        anonymized_count = 0
        for profile in eligible:
            expired_by_date = bool(profile.retention_until and profile.retention_until <= today)
            expired_by_inactivity = bool(
                not profile.user.is_active
                and profile.updated_at <= cutoff_dt
            )
            if not (expired_by_date or expired_by_inactivity):
                continue

            if dry_run:
                self.stdout.write(f"[DRY-RUN] Eligible for anonymization: {profile.patient_id} ({profile.user.email})")
                anonymized_count += 1
                continue

            # Anonymize PII/PHI fields while preserving statistical/referential integrity
            user = profile.user
            anon_tag = f"anon_{profile.patient_id.lower()}"
            user.first_name = "Anonymized"
            user.last_name = "Patient"
            user.email = f"{anon_tag}@redacted.invalid"
            user.username = anon_tag
            user.phone = ""
            user.is_active = False
            user.set_unusable_password()
            user.save()

            profile.address = ""
            profile.allergies = ""
            profile.medical_history = ""
            profile.emergency_contact_name = ""
            profile.emergency_contact_phone = ""
            profile.is_anonymized = True
            profile.save()

            log_activity(
                "PATIENT_RECORD_ANONYMIZED",
                entity_type="PatientProfile",
                entity_id=profile.patient_id,
                details=f"Anonymized expired patient record {profile.patient_id} per RA 10173 retention policy.",
            )
            anonymized_count += 1

        mode_str = "Dry-run identified" if dry_run else "Anonymized"
        self.stdout.write(self.style.SUCCESS(f"[OK] {mode_str} {anonymized_count} expired patient record(s)."))
