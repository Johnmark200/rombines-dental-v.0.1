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


