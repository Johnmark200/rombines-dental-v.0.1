from django.test import TestCase, Client
from django.urls import reverse
import os


class StaticFAQSystemTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_landing_page_renders_faq_section(self):
        """Verify the landing page renders the static interactive FAQ system."""
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')

        # FAQ Section elements must be present
        self.assertIn('id="faq"', content)
        self.assertIn('Frequently Asked Questions', content)
        self.assertIn('id="faq-search-input"', content)
        self.assertIn('id="faq-category-pills"', content)
        self.assertIn('id="faq-accordion"', content)
        self.assertIn('id="faq-empty-state"', content)
        self.assertIn('id="faq-reset-btn"', content)
        self.assertIn('js/faq.js', content)

    def test_landing_page_navigation_links(self):
        """Verify navigation links point to #faq instead of the retired #ai-assistant."""
        response = self.client.get('/')
        content = response.content.decode('utf-8')

        # Must have FAQ in navigation
        self.assertIn('href="#faq"', content)
        # Must NOT have AI Assistant section or nav links
        self.assertNotIn('href="#ai-assistant"', content)

    def test_ai_chatbot_elements_completely_removed(self):
        """Verify that floating chatbot launcher and drawer elements are completely removed."""
        response = self.client.get('/')
        content = response.content.decode('utf-8')

        self.assertNotIn('id="chat-drawer"', content)
        self.assertNotIn('id="chat-launcher-btn"', content)
        self.assertNotIn('chat-launcher', content)
        self.assertNotIn('data-open-chatbot', content)
        self.assertNotIn('Ask AI Assistant', content)
        self.assertNotIn('js/chatbot.js', content)

    def test_about_and_contact_navigation_updated(self):
        """Verify other pages like about and contact point to #faq instead of #ai-assistant."""
        for path in ['/about/', '/contact/']:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200)
            text = resp.content.decode('utf-8')
            self.assertIn('href="index.html#faq"', text)
            self.assertNotIn('href="index.html#ai-assistant"', text)

    def test_faq_js_file_contains_predefined_data_and_no_ai_calls(self):
        """Verify js/faq.js has predefined clinic data and no AI API requests."""
        js_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'js', 'faq.js')
        self.assertTrue(os.path.exists(js_path))
        with open(js_path, 'r', encoding='utf-8') as f:
            js_content = f.read()

        # Check for predefined categories
        self.assertIn('General Information', js_content)
        self.assertIn('Appointments & Scheduling', js_content)
        self.assertIn('Dental Services & Care', js_content)
        self.assertIn('Patient Portal & Accounts', js_content)
        self.assertIn('Contact & Clinical Inquiries', js_content)
        self.assertIn('Clinic Safety & Privacy', js_content)

        # Check that no external AI or chatbot API endpoints are queried
        self.assertNotIn('/chatbot/', js_content)
        self.assertNotIn('generativelanguage.googleapis.com', js_content)
        self.assertNotIn('openai.com', js_content)


class DentistDashboardPatientExclusionTests(TestCase):
    def setUp(self):
        self.client = Client()
        from accounts.models import User
        from patients.models import PatientProfile
        from appointments.models import Appointment
        from dental_records.models import DentalRecord

        self.dentist = User.objects.create_user(
            username='dentist_chart_test',
            email='dentist_chart@clinic.com',
            password='Password123!',
            role=User.ROLE_DENTIST,
            is_on_duty=True
        )
        self.patient_a = User.objects.create_user(
            username='patient_a',
            email='patient_a@clinic.com',
            password='Password123!',
            role=User.ROLE_PATIENT,
            first_name='Patient',
            last_name='A'
        )
        self.profile_a = PatientProfile.objects.create(user=self.patient_a, patient_id='RDC-TEST-A')

        self.patient_b = User.objects.create_user(
            username='patient_b',
            email='patient_b@clinic.com',
            password='Password123!',
            role=User.ROLE_PATIENT,
            first_name='Patient',
            last_name='B'
        )
        self.profile_b = PatientProfile.objects.create(user=self.patient_b, patient_id='RDC-TEST-B')

        # Patient A has an active confirmed consultation assigned to dentist
        self.appt_a = Appointment.objects.create(
            appointment_ref='APT-A1',
            patient=self.patient_a,
            dentist=self.dentist,
            service='Oral Prophylaxis',
            preferred_date='2026-10-25',
            status=Appointment.STATUS_CONFIRMED,
            queue_number=1
        )

        # Patient B had an appointment completed and a DentalRecord authored by dentist
        self.appt_b = Appointment.objects.create(
            appointment_ref='APT-B1',
            patient=self.patient_b,
            dentist=self.dentist,
            service='Tooth Extraction',
            preferred_date='2026-10-20',
            status=Appointment.STATUS_COMPLETED,
            queue_number=2
        )
        self.rec_b = DentalRecord.objects.create(
            patient=self.patient_b,
            dentist=self.dentist,
            appointment=self.appt_b,
            title='Tooth Extraction Record',
            record_type='procedure',
            clinical_notes='Extracted lower molar successfully.'
        )

    def test_dentist_dashboard_excludes_already_authored_patients_from_dropdown(self):
        self.client.force_login(self.dentist)
        response = self.client.get(reverse('dentist_dashboard'))
        self.assertEqual(response.status_code, 200)

        assigned_patients = response.context['assigned_patients']
        other_patients = response.context['other_patients']

        # Patient A must be in assigned_patients
        assigned_user_ids = [p['user_id'] for p in assigned_patients]
        self.assertIn(self.patient_a.id, assigned_user_ids)

        # Patient B already has an authored record and must NOT appear in assigned_patients or other_patients
        other_user_ids = [p['user_id'] for p in other_patients]
        self.assertNotIn(self.patient_b.id, assigned_user_ids)
        self.assertNotIn(self.patient_b.id, other_user_ids)

        # Assigned appointments table must NOT show completed appointment B
        assigned_appts = response.context['assigned_appointments']
        self.assertIn(self.appt_a, assigned_appts)
        self.assertNotIn(self.appt_b, assigned_appts)

    def test_authoring_record_completes_appointment_and_removes_patient_from_next_view(self):
        self.client.force_login(self.dentist)
        import json
        create_resp = self.client.post(
            reverse('create_record'),
            data=json.dumps({
                'patient_id': self.patient_a.id,
                'appointment_id': self.appt_a.id,
                'title': 'Oral Prophylaxis Consultation',
                'record_type': 'cleaning',
                'clinical_notes': 'Cleaned teeth and removed plaque.',
                'tooth_number': 'General'
            }),
            content_type='application/json'
        )
        self.assertEqual(create_resp.status_code, 200)
        data = create_resp.json()
        self.assertEqual(data['status'], 'ok')
        self.assertEqual(data['patient_id'], self.patient_a.id)
        self.assertEqual(data['appointment_id'], self.appt_a.id)

        # Refresh from DB - appt_a is now COMPLETED
        self.appt_a.refresh_from_db()
        self.assertEqual(self.appt_a.status, 'COMPLETED')

        # Now when dentist visits dashboard, Patient A is also removed from assigned_patients and other_patients!
        response2 = self.client.get(reverse('dentist_dashboard'))
        assigned_patients2 = response2.context['assigned_patients']
        other_patients2 = response2.context['other_patients']
        all_dropdown_user_ids = [p['user_id'] for p in assigned_patients2] + [p['user_id'] for p in other_patients2]
        self.assertNotIn(self.patient_a.id, all_dropdown_user_ids)


class AdminPublicSiteImagesTests(TestCase):
    """
    Tests all 12 scenarios for Admin-Managed Public Page Images with Live Preview.
    """

    def setUp(self):
        import tempfile
        from django.test import override_settings
        from accounts.models import User

        self._tmp_media = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._override = override_settings(MEDIA_ROOT=self._tmp_media.name)
        self._override.enable()

        self.client = Client()
        self.admin = User.objects.create_user(
            username='img_admin', email='img_admin@rombines.dental', password='Password123!',
            role=User.ROLE_ADMIN, email_verified=True
        )
        self.patient = User.objects.create_user(
            username='img_patient', email='img_patient@example.com', password='Password123!',
            role=User.ROLE_PATIENT, email_verified=True
        )
        self.staff = User.objects.create_user(
            username='img_staff', email='img_staff@rombines.dental', password='Password123!',
            role=User.ROLE_STAFF, email_verified=True
        )

    def tearDown(self):
        self._override.disable()
        self._tmp_media.cleanup()

    def _make_test_image(self, fmt='PNG', color=(30, 120, 110), size=(320, 200), filename='banner.png'):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile

        buf = io.BytesIO()
        img = Image.new('RGB', size, color=color)
        img.save(buf, format=fmt)
        return SimpleUploadedFile(filename, buf.getvalue(), content_type=f'image/{fmt.lower()}')

    def test_banner_preview_cancel_publish_and_public_page_rendering(self):
        """Scenarios 1, 2, 3, 4, 10, 11: Preview does not publish; cancel preserves live; publish updates public page."""
        from dashboard.models import PublicSiteImage

        self.client.force_login(self.admin)

        # 1 & 2. Stage a preview for hero_banner
        img_file = self._make_test_image(fmt='WEBP', filename='new_banner.webp')
        prev_res = self.client.post(
            reverse('admin_public_image_preview', args=['hero_banner']),
            {'image': img_file},
        )
        self.assertEqual(prev_res.status_code, 200)
        pdata = prev_res.json()
        self.assertEqual(pdata['status'], 'ok')
        self.assertTrue(pdata['slot']['has_draft'])
        self.assertFalse(pdata['slot']['is_custom'])  # Not yet published!

        # Draft endpoint is accessible to admin, blocked for anonymous/patient
        draft_res = self.client.get(reverse('admin_public_image_draft', args=['hero_banner']))
        self.assertEqual(draft_res.status_code, 200)
        if hasattr(draft_res, 'file_to_stream') and draft_res.file_to_stream:
            draft_res.file_to_stream.close()

        # Public landing page still serves default fallback (not the unpublished draft)
        self.client.logout()
        home_before = self.client.get(reverse('home'))
        self.assertEqual(home_before.status_code, 200)
        self.assertNotIn('/public-site/images/hero_banner/', home_before.content.decode('utf-8'))

        # 3. Admin cancels replacement -> draft cleared, published unchanged
        self.client.force_login(self.admin)
        cancel_res = self.client.post(reverse('admin_public_image_cancel', args=['hero_banner']))
        self.assertEqual(cancel_res.status_code, 200)
        self.assertFalse(cancel_res.json()['slot']['has_draft'])
        slot = PublicSiteImage.objects.get(slot_key='hero_banner')
        self.assertEqual(slot.draft_image_path, '')
        self.assertEqual(slot.published_image_path, '')

        # 4 & 10 & 11. Stage again and publish -> public landing page serves published image and preserves animation classes
        img_file2 = self._make_test_image(fmt='JPEG', filename='published_banner.jpg')
        self.assertEqual(
            self.client.post(reverse('admin_public_image_preview', args=['hero_banner']), {'image': img_file2}).status_code,
            200,
        )
        pub_res = self.client.post(reverse('admin_public_image_publish', args=['hero_banner']))
        self.assertEqual(pub_res.status_code, 200)
        self.assertTrue(pub_res.json()['slot']['is_custom'])
        self.assertFalse(pub_res.json()['slot']['has_draft'])

        # Anonymous visitor sees published banner on landing page & preserves .canva-image / #hero-media
        self.client.logout()
        home_after = self.client.get(reverse('home'))
        self.assertEqual(home_after.status_code, 200)
        html = home_after.content.decode('utf-8')
        self.assertIn('/public-site/images/hero_banner/', html)
        self.assertIn('class="canva-image"', html)
        self.assertIn('id="hero-media"', html)

        served = self.client.get(reverse('serve_public_site_image', args=['hero_banner']))
        self.assertEqual(served.status_code, 200)
        self.assertEqual(served['X-Content-Type-Options'], 'nosniff')
        if hasattr(served, 'file_to_stream') and served.file_to_stream:
            served.file_to_stream.close()

    def test_individual_about_card_isolation_and_restore(self):
        """Scenarios 5, 6, 12: Updating one About/Clinic card leaves other cards unchanged; restore recovers previous."""
        from dashboard.models import PublicSiteImage

        self.client.force_login(self.admin)
        card1_img = self._make_test_image(fmt='PNG', color=(200, 80, 60), filename='card1.png')
        self.assertEqual(
            self.client.post(reverse('admin_public_image_preview', args=['clinic_card_1']), {'image': card1_img}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(reverse('admin_public_image_publish', args=['clinic_card_1'])).status_code,
            200,
        )

        # Card 1 is custom; Card 2, Card 3, and about_main remain untouched
        self.assertTrue(bool(PublicSiteImage.objects.get(slot_key='clinic_card_1').published_image_path))
        self.assertEqual(PublicSiteImage.objects.get(slot_key='clinic_card_2').published_image_path, '')
        self.assertEqual(PublicSiteImage.objects.get(slot_key='clinic_card_3').published_image_path, '')
        self.assertEqual(PublicSiteImage.objects.get(slot_key='about_main').published_image_path, '')

        # Upload & publish a second version of Card 1, then restore previous
        card1_v2 = self._make_test_image(fmt='JPEG', color=(40, 40, 200), filename='card1_v2.jpeg')
        self.client.post(reverse('admin_public_image_preview', args=['clinic_card_1']), {'image': card1_v2})
        self.client.post(reverse('admin_public_image_publish', args=['clinic_card_1']))
        v2_path = PublicSiteImage.objects.get(slot_key='clinic_card_1').published_image_path

        restore_res = self.client.post(reverse('admin_public_image_restore', args=['clinic_card_1']))
        self.assertEqual(restore_res.status_code, 200)
        restored_slot = PublicSiteImage.objects.get(slot_key='clinic_card_1')
        self.assertNotEqual(restored_slot.published_image_path, v2_path)
        self.assertTrue(bool(restored_slot.published_image_path))

    def test_validation_and_authorization_security(self):
        """Scenarios 7, 8, 9, 12: Reject invalid formats, oversized uploads, and unauthorized users."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from dashboard.models import PublicSiteImage

        # 9. Unauthorized users (anonymous, patient, staff) cannot access admin image endpoints
        for user in [None, self.patient, self.staff]:
            self.client.logout()
            if user:
                self.client.force_login(user)
            img = self._make_test_image()
            r = self.client.post(reverse('admin_public_image_preview', args=['hero_banner']), {'image': img})
            self.assertIn(r.status_code, (302, 403))

        # Admin logged in
        self.client.force_login(self.admin)

        # 7. Invalid file extension / spoofed binary content rejected
        bad_ext = SimpleUploadedFile('exploit.svg', b'<svg><script>alert(1)</script></svg>', content_type='image/svg+xml')
        r_ext = self.client.post(reverse('admin_public_image_preview', args=['about_main']), {'image': bad_ext})
        self.assertEqual(r_ext.status_code, 400)

        spoofed_jpg = SimpleUploadedFile('fake.jpg', b'not really an image', content_type='image/jpeg')
        r_spoof = self.client.post(reverse('admin_public_image_preview', args=['about_main']), {'image': spoofed_jpg})
        self.assertEqual(r_spoof.status_code, 400)

        # 8. Oversized upload (> 5 MB) rejected
        oversized = SimpleUploadedFile('huge.png', b'0' * (5 * 1024 * 1024 + 100), content_type='image/png')
        r_size = self.client.post(reverse('admin_public_image_preview', args=['about_main']), {'image': oversized})
        self.assertEqual(r_size.status_code, 400)

        # 12. Previous published state remains untouched after failed uploads
        self.assertEqual(PublicSiteImage.objects.get(slot_key='about_main').published_image_path, '')
        self.assertEqual(PublicSiteImage.objects.get(slot_key='about_main').draft_image_path, '')


import shutil
import tempfile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from accounts.models import User


class HomepageVideoManagementTests(TestCase):
    """
    Tests Admin Homepage Video Management upload validation, RBAC authorization,
    publish/replace/restore/disable/delete lifecycle, Range streaming, and audit logging.
    """

    def setUp(self):
        self._tmp_media = tempfile.mkdtemp(prefix='rombines_test_videos_')
        self._media_override = override_settings(
            MEDIA_ROOT=self._tmp_media,
            MAX_HOMEPAGE_VIDEO_SIZE_MB=1,
        )
        self._media_override.enable()
        self.addCleanup(self._media_override.disable)
        self.addCleanup(lambda: shutil.rmtree(self._tmp_media, ignore_errors=True))

        self.admin = User.objects.create_user(
            username='vid_admin', email='vid_admin@rombines.test',
            password='StrongPassword!2026', role=User.ROLE_ADMIN, is_staff=True,
        )
        self.staff = User.objects.create_user(
            username='vid_staff', email='vid_staff@rombines.test',
            password='StrongPassword!2026', role=User.ROLE_STAFF,
        )
        self.dentist = User.objects.create_user(
            username='vid_dentist', email='vid_dentist@rombines.test',
            password='StrongPassword!2026', role=User.ROLE_DENTIST,
        )
        self.patient = User.objects.create_user(
            username='vid_patient', email='vid_patient@rombines.test',
            password='StrongPassword!2026', role=User.ROLE_PATIENT,
        )

    @staticmethod
    def _make_fake_mp4(name='clinic_intro.mp4', payload_size=2048):
        # Minimal ISO Base Media File Format header (ftypisom)
        header = b'\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2mp41'
        body = header + (b'\x00' * max(0, payload_size - len(header)))
        return SimpleUploadedFile(name, body, content_type='video/mp4')

    @staticmethod
    def _make_fake_webm(name='clinic_tour.webm', payload_size=1024):
        header = b'\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\xf7\x81\x01\x42\xf2\x81'
        body = header + (b'\x00' * max(0, payload_size - len(header)))
        return SimpleUploadedFile(name, body, content_type='video/webm')

    def test_unauthorized_roles_cannot_manage_videos(self):
        upload_url = reverse('admin_homepage_video_upload')
        list_url = reverse('admin_homepage_videos_list')
        toggle_url = reverse('admin_homepage_video_toggle')

        # Anonymous
        self.assertIn(self.client.get(list_url).status_code, (302, 403))
        self.assertIn(self.client.post(upload_url, {'video': self._make_fake_mp4()}).status_code, (302, 403))

        # Staff, Dentist, Patient
        for non_admin in (self.staff, self.dentist, self.patient):
            self.client.force_login(non_admin)
            self.assertIn(self.client.get(list_url).status_code, (302, 403))
            self.assertIn(self.client.post(upload_url, {'video': self._make_fake_mp4()}).status_code, (302, 403))
            self.assertIn(self.client.post(toggle_url, {'enabled': 'false'}).status_code, (302, 403))

    def test_invalid_spoofed_and_oversized_uploads_rejected(self):
        self.client.force_login(self.admin)
        upload_url = reverse('admin_homepage_video_upload')

        # Disallowed extension
        bad_ext = SimpleUploadedFile('malware.exe', b'MZ\x90\x00' + b'0' * 100, content_type='application/octet-stream')
        self.assertEqual(self.client.post(upload_url, {'video': bad_ext}).status_code, 400)

        # Spoofed .mp4 containing HTML/script
        spoofed = SimpleUploadedFile('spoof.mp4', b'<html><script>alert(1)</script></html>', content_type='video/mp4')
        self.assertEqual(self.client.post(upload_url, {'video': spoofed}).status_code, 400)

        # Extension mismatch (WebM bytes named .mp4)
        mismatch = SimpleUploadedFile('wrong.mp4', b'\x1a\x45\xdf\xa3' + b'\x00' * 64, content_type='video/mp4')
        self.assertEqual(self.client.post(upload_url, {'video': mismatch}).status_code, 400)

        # Oversized (> 1 MB test limit)
        oversized = self._make_fake_mp4('huge.mp4', payload_size=(1 * 1024 * 1024 + 512))
        self.assertEqual(self.client.post(upload_url, {'video': oversized}).status_code, 400)

    def test_full_upload_preview_publish_toggle_restore_delete_and_stream_workflow(self):
        from audit.models import AuditLog
        from dashboard.models import HomepageVideo

        self.client.force_login(self.admin)

        # 1. Upload v1 MP4 (staged, not yet published)
        r_up1 = self.client.post(reverse('admin_homepage_video_upload'), {
            'title': 'Clinic Intro v1',
            'video': self._make_fake_mp4('intro_v1.mp4', 4096),
        })
        self.assertEqual(r_up1.status_code, 201)
        v1_id = r_up1.json()['video']['id']

        # Public API shows no active video yet
        r_pub0 = self.client.get(reverse('api_public_homepage_video'))
        self.assertEqual(r_pub0.status_code, 200)
        self.assertFalse(r_pub0.json()['has_video'])

        # Admin preview works with HTTP Range (206 Partial Content)
        r_prev = self.client.get(reverse('admin_homepage_video_preview', args=[v1_id]), HTTP_RANGE='bytes=0-127')
        self.assertEqual(r_prev.status_code, 206)
        self.assertEqual(r_prev['Accept-Ranges'], 'bytes')
        self.assertEqual(r_prev['X-Content-Type-Options'], 'nosniff')

        # 2. Publish v1
        r_pub1 = self.client.post(reverse('admin_homepage_video_publish', args=[v1_id]))
        self.assertEqual(r_pub1.status_code, 200)

        # Public API now exposes v1 without leaking internal file_path
        r_api1 = self.client.get(reverse('api_public_homepage_video'))
        api1_data = r_api1.json()
        self.assertTrue(api1_data['enabled'])
        self.assertTrue(api1_data['has_video'])
        self.assertEqual(api1_data['video']['title'], 'Clinic Intro v1')
        self.assertNotIn('file_path', api1_data['video'])

        # Public stream supports 206 Range and returns bytes
        r_stream = self.client.get(reverse('serve_public_homepage_video'), HTTP_RANGE='bytes=0-63')
        self.assertEqual(r_stream.status_code, 206)

        # Cannot delete active video
        self.assertEqual(self.client.post(reverse('admin_homepage_video_delete', args=[v1_id])).status_code, 400)

        # 3. Disable homepage video -> public falls back cleanly
        r_off = self.client.post(
            reverse('admin_homepage_video_toggle'),
            data='{"enabled": false}',
            content_type='application/json',
        )
        self.assertEqual(r_off.status_code, 200)
        self.assertFalse(self.client.get(reverse('api_public_homepage_video')).json()['has_video'])
        self.assertEqual(self.client.get(reverse('serve_public_homepage_video')).status_code, 404)

        # 4. Upload v2 WebM and publish (replaces v1 & re-enables)
        r_up2 = self.client.post(reverse('admin_homepage_video_upload'), {
            'title': 'Clinic Tour v2',
            'video': self._make_fake_webm('tour_v2.webm', 2048),
        })
        self.assertEqual(r_up2.status_code, 201)
        v2_id = r_up2.json()['video']['id']

        r_pub2 = self.client.post(reverse('admin_homepage_video_publish', args=[v2_id]))
        self.assertEqual(r_pub2.status_code, 200)
        self.assertEqual(self.client.get(reverse('api_public_homepage_video')).json()['video']['title'], 'Clinic Tour v2')

        # 5. Restore v1
        r_rest = self.client.post(reverse('admin_homepage_video_restore', args=[v1_id]))
        self.assertEqual(r_rest.status_code, 200)
        self.assertEqual(self.client.get(reverse('api_public_homepage_video')).json()['video']['title'], 'Clinic Intro v1')

        # 6. Delete inactive v2
        r_del = self.client.post(reverse('admin_homepage_video_delete', args=[v2_id]))
        self.assertEqual(r_del.status_code, 200)
        self.assertFalse(HomepageVideo.objects.filter(pk=v2_id).exists())

        # Audit logs recorded for all actions
        actions = set(AuditLog.objects.filter(entity_type='HomepageVideo').values_list('action', flat=True))
        for expected in ('HOMEPAGE_VIDEO_UPLOADED', 'HOMEPAGE_VIDEO_PUBLISHED', 'HOMEPAGE_VIDEO_TOGGLED', 'HOMEPAGE_VIDEO_RESTORED', 'HOMEPAGE_VIDEO_DELETED'):
            self.assertIn(expected, actions)


class ClinicScheduleAvailabilityTests(TestCase):
    """
    Tests centralized Asia/Manila clinic schedule evaluation across opening/closing
    boundaries, break periods, non-duty days, holidays, temporary closures, special
    hours, API responses, and admin-only RBAC protection.
    """

    def setUp(self):
        from dashboard.clinic_schedule import ensure_default_weekly_schedule, invalidate_schedule_cache
        invalidate_schedule_cache()
        ensure_default_weekly_schedule()

        self.admin = User.objects.create_user(
            username='sched_admin', email='sched_admin@rombines.test',
            password='StrongPassword!2026', role=User.ROLE_ADMIN, is_staff=True,
        )
        self.patient = User.objects.create_user(
            username='sched_patient', email='sched_patient@rombines.test',
            password='StrongPassword!2026', role=User.ROLE_PATIENT,
        )

    def test_operating_hours_boundaries_and_non_duty_days(self):
        from datetime import datetime
        from dashboard.clinic_schedule import MANILA_TZ, evaluate_clinic_availability

        # Monday 2026-11-30 before opening (07:59 PHT) -> CLOSED, next opening 08:00 today
        before_open = evaluate_clinic_availability(datetime(2026, 11, 30, 7, 59, tzinfo=MANILA_TZ))
        self.assertFalse(before_open['phone_call_enabled'])
        self.assertEqual(before_open['next_opening'], '2026-11-30T08:00:00+08:00')

        # Monday 2026-11-30 exactly at opening (08:00 PHT) -> OPEN
        at_open = evaluate_clinic_availability(datetime(2026, 11, 30, 8, 0, tzinfo=MANILA_TZ))
        self.assertTrue(at_open['phone_call_enabled'])
        self.assertEqual(at_open['status'], 'open')

        # Monday 2026-11-30 exactly at closing (17:00 PHT) -> CLOSED, next opening Tuesday 08:00
        at_close = evaluate_clinic_availability(datetime(2026, 11, 30, 17, 0, tzinfo=MANILA_TZ))
        self.assertFalse(at_close['phone_call_enabled'])
        self.assertEqual(at_close['next_opening'], '2026-12-01T08:00:00+08:00')

        # Sunday 2026-11-29 midday (non-duty day) -> CLOSED, next opening Monday 08:00
        sunday = evaluate_clinic_availability(datetime(2026, 11, 29, 10, 0, tzinfo=MANILA_TZ))
        self.assertFalse(sunday['phone_call_enabled'])
        self.assertEqual(sunday['next_opening'], '2026-11-30T08:00:00+08:00')

    def test_break_holiday_closure_and_special_hours(self):
        from datetime import datetime
        from dashboard.clinic_schedule import MANILA_TZ, evaluate_clinic_availability, save_schedule_exception, save_weekly_schedule

        # Configure lunch break 12:00-13:00 on Monday
        save_weekly_schedule([
            {'day_of_week': 0, 'is_open': True, 'open_time': '08:00', 'close_time': '17:00', 'break_start': '12:00', 'break_end': '13:00'},
        ], actor=self.admin)
        at_break = evaluate_clinic_availability(datetime(2026, 11, 30, 12, 30, tzinfo=MANILA_TZ))
        self.assertFalse(at_break['phone_call_enabled'])
        self.assertEqual(at_break['status'], 'break')
        self.assertEqual(at_break['next_opening'], '2026-11-30T13:00:00+08:00')

        # Declare Monday 2026-11-30 an official holiday -> CLOSED all day
        save_schedule_exception({'date': '2026-11-30', 'exception_type': 'holiday', 'label': 'Bonifacio Day'}, actor=self.admin)
        on_holiday = evaluate_clinic_availability(datetime(2026, 11, 30, 10, 0, tzinfo=MANILA_TZ))
        self.assertFalse(on_holiday['phone_call_enabled'])
        self.assertEqual(on_holiday['status'], 'holiday')
        self.assertIn('currently closed', on_holiday['message'])

        # Declare Saturday 2026-12-05 as special operating hours 09:00-13:00 -> OPEN at 10:00
        save_schedule_exception({
            'date': '2026-12-05',
            'exception_type': 'special_hours',
            'label': 'Saturday Half-Day',
            'open_time': '09:00',
            'close_time': '13:00',
        }, actor=self.admin)
        on_special = evaluate_clinic_availability(datetime(2026, 12, 5, 10, 0, tzinfo=MANILA_TZ))
        self.assertTrue(on_special['phone_call_enabled'])
        self.assertEqual(on_special['status'], 'open')

    def test_public_api_and_admin_rbac(self):
        # Public API accessible without login
        r_pub = self.client.get(reverse('api_clinic_availability'))
        self.assertEqual(r_pub.status_code, 200)
        data = r_pub.json()
        self.assertIn('phone_call_enabled', data)
        self.assertEqual(data['timezone'], 'Asia/Manila')

        # Patient cannot update schedule
        self.client.force_login(self.patient)
        r_forbid = self.client.post(
            reverse('admin_clinic_schedule_weekly_save'),
            data='{"weekly": []}',
            content_type='application/json',
        )
        self.assertIn(r_forbid.status_code, (302, 403))

        # Admin can add and delete holiday exception
        self.client.force_login(self.admin)
        r_add = self.client.post(
            reverse('admin_clinic_schedule_exception_save'),
            data='{"date": "2026-12-25", "exception_type": "holiday", "label": "Christmas Day"}',
            content_type='application/json',
        )
        self.assertEqual(r_add.status_code, 201)
        exc_id = r_add.json()['exceptions'][-1]['id']
        r_del = self.client.post(reverse('admin_clinic_schedule_exception_delete', args=[exc_id]))
        self.assertEqual(r_del.status_code, 200)




