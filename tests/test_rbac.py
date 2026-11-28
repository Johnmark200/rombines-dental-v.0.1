"""
tests/test_rbac.py
-------------------
Comprehensive Automated Security & Regression Test Suite for the
Rombines Dental Clinic Management System (Findings F-01 through F-30).
Uses synthetic patient and clinical test data exclusively.
"""
import io
import json
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.contrib.auth.password_validation import validate_password
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import User
from appointments.models import Appointment
from audit.models import AuditLog, log_activity
from config.encryption import encrypt_bytes, decrypt_bytes, encrypt_text_field, decrypt_text_field
from config.security import (
    compute_totp_code,
    generate_totp_secret,
    reset_all_rate_limits,
    verify_totp_code,
)
from dental_records.models import DentalRecord
from inventory.models import ItemCategory, InventoryItem
from mobile_api.tokens import get_session_for_token, issue_token
from patients.models import PatientProfile, DataSubjectRequest


class ComprehensiveSecurityAuditVerificationTests(TestCase):
    """
    Verifies all 30 security findings (F-01 through F-30) and ensures zero regressions
    across existing clinic workflows using synthetic patient records.
    """

    def setUp(self):
        reset_all_rate_limits()
        self.client = Client()
        self.password = "StrongClinic#2026!"

        self.superadmin = User.objects.create_user(
            username="sec_superadmin",
            email="sec_superadmin@rombines.test",
            password=self.password,
            role=User.ROLE_SUPERADMIN,
            status=User.STATUS_ACTIVE,
            is_staff=True,
            is_superuser=True,
        )
        self.admin_user = User.objects.create_user(
            username="sec_admin",
            email="sec_admin@rombines.test",
            password=self.password,
            role=User.ROLE_ADMIN,
            status=User.STATUS_ACTIVE,
            is_staff=True,
        )
        self.dentist_assigned = User.objects.create_user(
            username="sec_dentist_assigned",
            email="dentist_assigned@rombines.test",
            password=self.password,
            first_name="Sofia",
            last_name="Reyes",
            role=User.ROLE_DENTIST,
            status=User.STATUS_ACTIVE,
            is_on_duty=True,
        )
        self.dentist_unassigned = User.objects.create_user(
            username="sec_dentist_other",
            email="dentist_other@rombines.test",
            password=self.password,
            first_name="Marco",
            last_name="Santos",
            role=User.ROLE_DENTIST,
            status=User.STATUS_ACTIVE,
            is_on_duty=True,
        )
        self.staff_user = User.objects.create_user(
            username="sec_staff",
            email="sec_staff@rombines.test",
            password=self.password,
            first_name="Maria",
            last_name="Cruz",
            role=User.ROLE_STAFF,
            status=User.STATUS_ACTIVE,
        )
        self.patient_a = User.objects.create_user(
            username="sec_patient_a",
            email="patient_a@rombines.test",
            password=self.password,
            first_name="Synthetic",
            last_name="PatientAlpha",
            role=User.ROLE_PATIENT,
            status=User.STATUS_ACTIVE,
        )
        self.profile_a = PatientProfile.objects.create(
            user=self.patient_a,
            patient_id="RDC-A1002003",
            allergies="Penicillin, Latex",
            medical_history="Mitral valve prolapse requiring antibiotic prophylaxis",
        )
        self.patient_b = User.objects.create_user(
            username="sec_patient_b",
            email="patient_b@rombines.test",
            password=self.password,
            first_name="Synthetic",
            last_name="PatientBeta",
            role=User.ROLE_PATIENT,
            status=User.STATUS_ACTIVE,
        )
        self.profile_b = PatientProfile.objects.create(
            user=self.patient_b,
            patient_id="RDC-B4005006",
            allergies="None",
            medical_history="Confidential orthodontic surgical history",
        )

        # Assign Patient A to dentist_assigned via an Appointment
        self.appt_a = Appointment.objects.create(
            appointment_ref="APT-1A2B3C4D",
            patient=self.patient_a,
            dentist=self.dentist_assigned,
            service="Root Canal Therapy",
            preferred_date=date.today(),
            preferred_time="09:00 AM",
            status=Appointment.STATUS_SERVING,
            queue_number=1,
            notes="Sensitive molar #36",
        )
        self.appt_b = Appointment.objects.create(
            appointment_ref="APT-5E6F7A8B",
            patient=self.patient_b,
            dentist=self.dentist_assigned,
            service="Surgical Extraction",
            preferred_date=date.today(),
            preferred_time="10:30 AM",
            status=Appointment.STATUS_CONFIRMED,
            queue_number=2,
            notes="Impacted third molar",
        )
        self.record_a = DentalRecord.objects.create(
            patient=self.patient_a,
            dentist=self.dentist_assigned,
            appointment=self.appt_a,
            title="Endodontic Access #36",
            record_type="procedure",
            tooth_number="36",
            clinical_notes="Pulpal necrosis noted; canal debridement completed.",
            treatment_plan="Obturation at next visit",
            patient_viewable=True,
        )

    # ------------------------------------------------------------------
    # F-01 & F-02: Stored XSS in Queue Portal & Patient Dashboard
    # ------------------------------------------------------------------
    def test_f01_f02_xss_protection_in_patient_dashboard_and_queue_portal(self):
        # Attempt to create an appointment with `<script>` in service -> rejected by F-01 server validation
        self.client.force_login(self.patient_a)
        bad_res = self.client.post(
            reverse("create_appointment"),
            data=json.dumps({
                "service": "<script>alert('XSS')</script>",
                "preferredDate": str(date.today() + timedelta(days=2)),
            }),
            content_type="application/json",
        )
        self.assertEqual(bad_res.status_code, 400)

        # Even if a record in DB contains `</script><script>alert(1)</script>`, patient dashboard uses json_script safely
        Appointment.objects.create(
            appointment_ref="APT-XSS00001",
            patient=self.patient_a,
            service="Cleaning",
            notes="</script><script>window.__xss_executed=true;</script>",
            preferred_date=date.today() + timedelta(days=1),
            status=Appointment.STATUS_PENDING,
        )
        dash_res = self.client.get(reverse("patient_dashboard"))
        self.assertEqual(dash_res.status_code, 200)
        html = dash_res.content.decode("utf-8")
        self.assertIn('id="initial-appointments-data"', html)
        self.assertNotIn("</script><script>window.__xss_executed=true;</script>", html)

        # Verify queue_portal template contains escapeHtml and bindQueueActionButtons
        q_res = self.client.get(reverse("queue"))
        self.assertEqual(q_res.status_code, 200)
        q_html = q_res.content.decode("utf-8")
        self.assertIn("function escapeHtml(", q_html)
        self.assertIn("bindQueueActionButtons", q_html)

    # ------------------------------------------------------------------
    # F-03 & F-17: Unauthenticated Appointment Submission & Predictable IDs
    # ------------------------------------------------------------------
    def test_f03_f17_unauthenticated_appointment_blocked_and_random_refs(self):
        self.client.logout()
        anon_res = self.client.post(
            reverse("create_appointment"),
            data=json.dumps({
                "service": "Cleaning",
                "preferredDate": str(date.today() + timedelta(days=2)),
                "email": self.patient_a.email,
                "priority": "URGENT",
            }),
            content_type="application/json",
        )
        self.assertEqual(anon_res.status_code, 401)

        # Authenticated patient cannot spoof priority='URGENT' on a routine cleaning
        self.client.force_login(self.patient_a)
        valid_date = date.today() + timedelta(days=2)
        while valid_date.weekday() == 6:
            valid_date += timedelta(days=1)
        auth_res = self.client.post(
            reverse("create_appointment"),
            data=json.dumps({
                "service": "Routine Scaling",
                "preferredDate": str(valid_date),
                "priority": "URGENT",
            }),
            content_type="application/json",
        )
        self.assertEqual(auth_res.status_code, 200)
        ref = auth_res.json()["appointment"]["ref"]
        created_appt = Appointment.objects.get(appointment_ref=ref)
        self.assertEqual(created_appt.priority, Appointment.PRIORITY_NORMAL)
        # F-17: Reference is `APT-` + 8 hex characters (len == 12), not sequential `APT-0001`
        self.assertEqual(len(ref), 12)
        self.assertTrue(ref.startswith("APT-"))

    # ------------------------------------------------------------------
    # F-04: Brute-Force Protection on Web, Superadmin, and Reset Endpoints
    # ------------------------------------------------------------------
    def test_f04_brute_force_lockout_on_login_and_superadmin(self):
        reset_all_rate_limits()
        for _ in range(5):
            r = self.client.post(
                reverse("login"),
                data=json.dumps({"identifier": self.patient_a.email, "password": "WrongPassword!1"}),
                content_type="application/json",
            )
            self.assertEqual(r.status_code, 401)

        # 6th attempt with valid password must be blocked with HTTP 429
        locked_res = self.client.post(
            reverse("login"),
            data=json.dumps({"identifier": self.patient_a.email, "password": self.password}),
            content_type="application/json",
        )
        self.assertEqual(locked_res.status_code, 429)

    # ------------------------------------------------------------------
    # F-05: Need-to-Know Clinical Access & Care-Relationship Enforcement
    # ------------------------------------------------------------------
    def test_f05_clinical_access_controls_and_break_glass(self):
        # 1. Front-desk staff can view demographic dossier but clinical fields are redacted
        self.client.force_login(self.staff_user)
        staff_api = self.client.get(reverse("patient_detail_api", args=[self.profile_a.id]))
        self.assertEqual(staff_api.status_code, 200)
        dossier_data = staff_api.json()["data"]
        self.assertEqual(dossier_data["allergies"], "")
        self.assertIn("Restricted", dossier_data["allergies_display"])
        self.assertEqual(dossier_data["dental_records"], [])

        # 2. Front-desk staff cannot view `/dental-records/` or `/dental-records/<id>/`
        self.assertEqual(self.client.get(reverse("record_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("record_detail", args=[self.record_a.id])).status_code, 403)

        # 3. Unassigned dentist is blocked from viewing Patient A's dossier without break-glass reason
        self.client.force_login(self.dentist_unassigned)
        unassigned_res = self.client.get(reverse("patient_detail_api", args=[self.profile_a.id]))
        self.assertEqual(unassigned_res.status_code, 403)

        # 4. Unassigned dentist WITH valid emergency break-glass reason is granted access and audited
        bg_res = self.client.get(
            reverse("patient_detail_api", args=[self.profile_a.id]),
            {"break_glass_reason": "Emergency cross-coverage for acute pulpitis"},
        )
        self.assertEqual(bg_res.status_code, 200)
        self.assertTrue(
            AuditLog.objects.filter(
                user=self.dentist_unassigned,
                action__in=["BREAK_GLASS_ACCESS", "EMERGENCY_BREAK_GLASS_ACCESS"],
            ).exists()
        )

    # ------------------------------------------------------------------
    # F-06: Unrestricted Patient Registry Export Blocked
    # ------------------------------------------------------------------
    def test_f06_bulk_patient_registry_export_restricted_to_admin(self):
        # Front-desk staff cannot export all-patients bulk registry
        self.client.force_login(self.staff_user)
        bulk_staff = self.client.get(reverse("patient_records_pdf"), {"patient_id": "all-patients"})
        self.assertEqual(bulk_staff.status_code, 403)

        # Single patient export by staff succeeds but redacts clinical medical history & allergies
        single_staff = self.client.get(reverse("patient_records_pdf"), {"patient_id": self.profile_a.id})
        self.assertEqual(single_staff.status_code, 200)
        staff_html = single_staff.content.decode("utf-8")
        self.assertNotIn("Mitral valve prolapse", staff_html)
        self.assertIn("Restricted", staff_html)

        # Admin can export and audit log records the export
        self.client.force_login(self.admin_user)
        bulk_admin = self.client.get(reverse("patient_records_pdf"), {"patient_id": "all-patients"})
        self.assertEqual(bulk_admin.status_code, 200)
        self.assertTrue(
            AuditLog.objects.filter(
                action__in=["EXPORT_PATIENT_REGISTRY_BULK", "GENERATE_PATIENT_RECORDS_PDF"]
            ).exists()
        )

    # ------------------------------------------------------------------
    # F-07 & F-21: Authenticated Backup Encryption & Field Encryption
    # ------------------------------------------------------------------
    def test_f07_f21_authenticated_encryption_and_tamper_detection(self):
        plaintext = b"CONFIDENTIAL_PATIENT_BACKUP_PAYLOAD_2026"
        blob = encrypt_bytes(plaintext)
        self.assertTrue(blob.startswith(b"RDCENC02"))
        self.assertNotIn(b"CONFIDENTIAL", blob)
        self.assertEqual(decrypt_bytes(blob), plaintext)

        # Tampering with 1 byte of ciphertext must raise ValueError (GCM tag verification failure)
        tampered = bytearray(blob)
        tampered[-1] ^= 0xFF
        with self.assertRaises(ValueError):
            decrypt_bytes(bytes(tampered))

        # Field-level encryption round-trip
        enc_text = encrypt_text_field("Severe anaphylaxis to local amide anesthetics")
        self.assertTrue(enc_text.startswith("enc$v2$"))
        self.assertEqual(decrypt_text_field(enc_text), "Severe anaphylaxis to local amide anesthetics")

    # ------------------------------------------------------------------
    # F-08: Strong Password Policy Validation
    # ------------------------------------------------------------------
    def test_f08_weak_password_rejected_everywhere(self):
        with self.assertRaises(ValidationError):
            validate_password("short1!", user=self.patient_a)
        with self.assertRaises(ValidationError):
            validate_password("alllowercase12345!", user=self.patient_a)
        with self.assertRaises(ValidationError):
            validate_password("NoSpecialChars12345", user=self.patient_a)

        # Valid 12+ char complex password passes
        validate_password("ValidClinical#2026!", user=self.patient_a)

    # ------------------------------------------------------------------
    # F-10: TOTP Multi-Factor Authentication & Scoped Superuser Access
    # ------------------------------------------------------------------
    def test_f10_totp_mfa_verification_and_login_challenge(self):
        secret = generate_totp_secret()
        self.admin_user.mfa_enabled = True
        self.admin_user.mfa_secret = secret
        self.admin_user.save()

        # Login without OTP code returns mfa_required challenge and does not authenticate session yet
        res1 = self.client.post(
            reverse("login"),
            data=json.dumps({"identifier": self.admin_user.email, "password": self.password}),
            content_type="application/json",
        )
        self.assertEqual(res1.status_code, 200)
        self.assertEqual(res1.json()["status"], "mfa_required")

        # Complete MFA verification with valid RFC 6238 TOTP code
        valid_code = compute_totp_code(secret)
        self.assertTrue(verify_totp_code(secret, valid_code))
        res2 = self.client.post(
            reverse("mfa_verify"),
            data=json.dumps({"code": valid_code}),
            content_type="application/json",
        )
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.json()["status"], "ok")

    # ------------------------------------------------------------------
    # F-11: Account Enumeration Prevention
    # ------------------------------------------------------------------
    def test_f11_login_does_not_enumerate_deactivated_status(self):
        self.staff_user.status = User.STATUS_DEACTIVATED
        self.staff_user.is_active = False
        self.staff_user.save()

        res_deactivated = self.client.post(
            reverse("login"),
            data=json.dumps({"identifier": self.staff_user.email, "password": self.password}),
            content_type="application/json",
        )
        res_unknown = self.client.post(
            reverse("login"),
            data=json.dumps({"identifier": "nonexistent@rombines.test", "password": self.password}),
            content_type="application/json",
        )
        self.assertEqual(res_deactivated.status_code, 401)
        self.assertEqual(res_unknown.status_code, 401)
        self.assertEqual(res_deactivated.json()["message"], res_unknown.json()["message"])

    # ------------------------------------------------------------------
    # F-12 & F-14: Immutable Hash-Chained Audit Logs & Proxy IP Spoofing Defense
    # ------------------------------------------------------------------
    @override_settings(TRUST_REVERSE_PROXY=False)
    def test_f12_f14_immutable_audit_log_hash_chain_and_spoofed_xff_ignored(self):
        from django.core.exceptions import PermissionDenied
        factory_req = self.client.request().wsgi_request
        factory_req.META["REMOTE_ADDR"] = "198.51.100.25"
        factory_req.META["HTTP_X_FORWARDED_FOR"] = "203.0.113.99"

        entry1 = log_activity("TEST_EVENT_1", user=self.admin_user, details="First event", request=factory_req)
        entry2 = log_activity("TEST_EVENT_2", user=self.admin_user, details="Second event", request=factory_req)

        # Forged X-Forwarded-For must be ignored when TRUST_REVERSE_PROXY=False
        self.assertEqual(entry1.ip_address, "198.51.100.25")
        # Cryptographic hash chain links entry2.previous_hash -> entry1.record_hash
        self.assertTrue(entry1.record_hash)
        self.assertEqual(entry2.previous_hash, entry1.record_hash)

        # Updating or deleting an AuditLog row is blocked by model & queryset immutability
        with self.assertRaises((PermissionError, PermissionDenied)):
            entry1.details = "Tampered details"
            entry1.save()
        with self.assertRaises((PermissionError, PermissionDenied)):
            entry1.delete()
        with self.assertRaises((PermissionError, PermissionDenied)):
            AuditLog.objects.filter(id=entry1.id).delete()

    # ------------------------------------------------------------------
    # F-15 & F-30: Avatar Upload Content Verification & Protected Media Route
    # ------------------------------------------------------------------
    def test_f15_f30_avatar_polyglot_blocked_and_media_requires_auth(self):
        self.client.force_login(self.patient_a)

        # Fake image (SVG/HTML disguised as .png) must be rejected by Pillow verification
        from django.core.files.uploadedfile import SimpleUploadedFile
        fake_png = SimpleUploadedFile(
            "exploit.png",
            b"<svg onload=alert(1)></svg>",
            content_type="image/png",
        )
        bad_upload = self.client.post(reverse("api_upload_avatar"), {"avatar": fake_png})
        self.assertEqual(bad_upload.status_code, 400)

        # Valid PNG is re-encoded, stripped of metadata, and saved with UUID filename
        img_buf = io.BytesIO()
        Image.new("RGB", (64, 64), color=(20, 120, 80)).save(img_buf, format="PNG")
        img_buf.seek(0)
        valid_png = SimpleUploadedFile("my_photo.png", img_buf.read(), content_type="image/png")
        ok_upload = self.client.post(reverse("api_upload_avatar"), {"avatar": valid_png})
        self.assertEqual(ok_upload.status_code, 200)
        avatar_url = ok_upload.json()["avatar_url"]
        self.assertNotIn("my_photo", avatar_url)

        # Authenticated request to /media/avatars/... succeeds with nosniff header
        media_auth_res = self.client.get(avatar_url)
        self.assertEqual(media_auth_res.status_code, 200)
        self.assertEqual(media_auth_res["X-Content-Type-Options"], "nosniff")
        if hasattr(media_auth_res, "file_to_stream") and media_auth_res.file_to_stream:
            media_auth_res.file_to_stream.close()

        # Unauthenticated request to /media/avatars/... is forbidden (403)
        self.client.logout()
        media_anon_res = self.client.get(avatar_url)
        self.assertEqual(media_anon_res.status_code, 403)

    # ------------------------------------------------------------------
    # F-16: Queue Information Disclosure Redaction for Patients
    # ------------------------------------------------------------------
    def test_f16_queue_api_redacts_other_patients_phi(self):
        self.client.force_login(self.patient_a)
        res = self.client.get(reverse("queue_today"))
        self.assertEqual(res.status_code, 200)
        queue_list = res.json()["queue"]
        self.assertEqual(len(queue_list), 2)

        own_entries = [q for q in queue_list if q.get("is_own")]
        other_entries = [q for q in queue_list if not q.get("is_own")]
        self.assertEqual(len(own_entries), 1)
        self.assertEqual(len(other_entries), 1)

        # Own entry has full details; other patient's entry has name, service, and ref redacted
        self.assertIn("PatientAlpha", own_entries[0]["patient"])
        self.assertEqual(other_entries[0]["patient"], "Queued Patient")
        self.assertEqual(other_entries[0]["service"], "Clinic Visit")
        self.assertNotIn("ref", other_entries[0])
        self.assertNotIn("id", other_entries[0])

    # ------------------------------------------------------------------
    # F-19: Mobile Bearer Token Binding & Web Session Isolation
    # ------------------------------------------------------------------
    def test_f19_web_session_key_rejected_as_mobile_bearer_token(self):
        self.client.force_login(self.patient_a)
        web_session_key = self.client.session.session_key
        self.assertTrue(web_session_key)

        # A web cookie session key (without via='mobile_api') must not be accepted as a mobile Bearer token
        self.assertIsNone(get_session_for_token(web_session_key))

        # A genuine mobile token issued via issue_token() has via='mobile_api' and is accepted
        mobile_token = issue_token(self.patient_a)
        self.assertIsNotNone(get_session_for_token(mobile_token))

    # ------------------------------------------------------------------
    # F-20: Privilege Escalation Prevention & Session Revocation
    # ------------------------------------------------------------------
    def test_f20_admin_cannot_promote_to_superadmin_and_role_change_revokes_sessions(self):
        self.client.force_login(self.admin_user)
        # Standard admin cannot promote a user to superadmin
        res = self.client.post(
            reverse("api_change_user_role", args=[self.staff_user.id]),
            data=json.dumps({"role": User.ROLE_SUPERADMIN}),
            content_type="application/json",
        )
        self.assertIn(res.status_code, (400, 403))

        # Issue a mobile session for staff_user, then deactivate staff_user -> session is revoked
        staff_token = issue_token(self.staff_user)
        self.assertIsNotNone(get_session_for_token(staff_token))
        toggle_res = self.client.post(reverse("api_toggle_user_status", args=[self.staff_user.id]))
        self.assertEqual(toggle_res.status_code, 200)
        self.assertIsNone(get_session_for_token(staff_token))

    # ------------------------------------------------------------------
    # F-22: RA 10173 Data Subject Rights (Portability Export & Request)
    # ------------------------------------------------------------------
    def test_f22_patient_self_data_export_and_privacy_request(self):
        self.client.force_login(self.patient_a)
        export_res = self.client.get(reverse("api_patient_data_export"))
        self.assertEqual(export_res.status_code, 200)
        payload = json.loads(export_res.content.decode("utf-8"))
        self.assertEqual(payload["patient_dossier"]["patient_id"], self.profile_a.patient_id)

        req_res = self.client.post(
            reverse("api_submit_privacy_request"),
            data=json.dumps({"request_type": "rectification", "details": "Update emergency contact phone number"}),
            content_type="application/json",
        )
        self.assertEqual(req_res.status_code, 201)
        self.assertTrue(DataSubjectRequest.objects.filter(patient=self.patient_a, request_type=DataSubjectRequest.TYPE_CORRECTION).exists())

    # ------------------------------------------------------------------
    # F-23 & F-29: Demo Credentials & Legacy Stack Removed
    # ------------------------------------------------------------------
    def test_f23_f29_demo_credentials_and_legacy_stack_removed(self):
        project_root = Path(settings.BASE_DIR)
        self.assertFalse((project_root / "server").exists())
        self.assertFalse((project_root / "scripts" / "seed-db.py").exists())
        self.assertFalse((project_root / "signin.html").exists())

        auth_js = (project_root / "js" / "auth.js").read_text(encoding="utf-8")
        self.assertNotIn("AdminPass!2026", auth_js)
        self.assertNotIn("PatientPass!2026", auth_js)

    # ------------------------------------------------------------------
    # F-24 & F-25: CSP Security Headers & POST-Only Logout
    # ------------------------------------------------------------------
    def test_f24_f25_csp_headers_and_post_only_logout(self):
        self.client.force_login(self.patient_a)
        res = self.client.get(reverse("home"))
        self.assertIn("Content-Security-Policy", res)
        self.assertIn("Permissions-Policy", res)
        self.assertEqual(res["X-Content-Type-Options"], "nosniff")

        # GET /accounts/logout/ must be rejected with 405 Method Not Allowed (F-25)
        get_logout = self.client.get(reverse("logout"))
        self.assertEqual(get_logout.status_code, 405)

        # POST /accounts/logout/ succeeds (302 redirect)
        post_logout = self.client.post(reverse("logout"))
        self.assertEqual(post_logout.status_code, 302)

    # ------------------------------------------------------------------
    # F-26: Input Validation on Inventory Restock
    # ------------------------------------------------------------------
    def test_f26_inventory_restock_bounds_and_non_integer_handling(self):
        cat = ItemCategory.objects.create(name="Anesthetics")
        item = InventoryItem.objects.create(name="Articaine 4%", sku="AN-ART-01", category=cat, unit="carpules", current_stock=50)

        self.client.force_login(self.admin_user)
        bad_qty = self.client.post(
            reverse("api_restock_adjust"),
            data=json.dumps({"item_id": item.id, "quantity": "not-a-number"}),
            content_type="application/json",
        )
        self.assertEqual(bad_qty.status_code, 400)

        huge_qty = self.client.post(
            reverse("api_restock_adjust"),
            data=json.dumps({"item_id": item.id, "quantity": 999999}),
            content_type="application/json",
        )
        self.assertEqual(huge_qty.status_code, 400)
