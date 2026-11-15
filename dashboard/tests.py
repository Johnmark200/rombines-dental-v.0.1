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

