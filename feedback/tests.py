import json
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, Client
from django.urls import reverse

from audit.models import AuditLog
from feedback.models import Feedback, FeedbackSettings

User = get_user_model()


class UnifiedFeedbackSystemTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.admin_user = User.objects.create_user(
            username='fb_admin',
            email='fb_admin@rombines.dental',
            password='StrongPassword123!',
            role='admin',
            status='active',
            email_verified=True,
        )
        self.dentist_user = User.objects.create_user(
            username='fb_dentist',
            email='fb_dentist@rombines.dental',
            password='StrongPassword123!',
            role='dentist',
            status='active',
            email_verified=True,
        )
        self.patient_user = User.objects.create_user(
            username='fb_patient',
            email='fb_patient@rombines.dental',
            password='StrongPassword123!',
            role='patient',
            status='active',
            email_verified=True,
        )

    def _post_json(self, url, data):
        return self.client.post(url, data=json.dumps(data), content_type='application/json')

    def test_public_website_feedback_submission_persists(self):
        resp = self._post_json(reverse('api_feedback_submit'), {
            'source': Feedback.SOURCE_PUBLIC,
            'rating': 5,
            'category': 'Website Design and Appearance',
            'comments': '<b>Very clean</b> and easy to book!',
            'visitor_name': 'Ana Cruz',
            'visitor_email': 'ana@example.com',
        })
        self.assertEqual(resp.status_code, 201)
        fb = Feedback.objects.get(pk=resp.json()['id'])
        self.assertEqual(fb.source, Feedback.SOURCE_PUBLIC)
        self.assertIsNone(fb.user)
        self.assertEqual(fb.rating, 5)
        self.assertEqual(fb.comments, 'Very clean and easy to book!')  # HTML stripped
        self.assertEqual(fb.visitor_name, 'Ana Cruz')

    def test_public_validation_and_duplicate_guard(self):
        # Invalid rating
        bad = self._post_json(reverse('api_feedback_submit'), {
            'source': Feedback.SOURCE_PUBLIC,
            'rating': 6,
            'category': 'Other',
        })
        self.assertEqual(bad.status_code, 400)

        # Password/credential rejection
        secret = self._post_json(reverse('api_feedback_submit'), {
            'source': Feedback.SOURCE_PUBLIC,
            'rating': 4,
            'category': 'Other',
            'comments': 'my password=SuperSecret99',
        })
        self.assertEqual(secret.status_code, 400)

        # Duplicate submission guard
        payload = {
            'source': Feedback.SOURCE_PUBLIC,
            'rating': 4,
            'category': 'Website Navigation',
            'comments': 'Smooth navigation overall.',
        }
        first = self._post_json(reverse('api_feedback_submit'), payload)
        self.assertEqual(first.status_code, 201)
        second = self._post_json(reverse('api_feedback_submit'), payload)
        self.assertEqual(second.status_code, 429)

    def test_application_feedback_requires_auth_and_saves_sub_ratings(self):
        anon = self._post_json(reverse('api_feedback_submit'), {
            'source': Feedback.SOURCE_APPLICATION,
            'rating': 5,
            'category': 'Ease of Use',
        })
        self.assertEqual(anon.status_code, 401)

        self.client.force_login(self.dentist_user)
        resp = self._post_json(reverse('api_feedback_submit'), {
            'source': Feedback.SOURCE_APPLICATION,
            'rating': 4,
            'category': 'Features and Functionality',
            'comments': 'Odontogram chart saves time.',
            'sub_ratings': {'ease_of_use': 5, 'performance': 4},
        })
        self.assertEqual(resp.status_code, 201)
        fb = Feedback.objects.get(pk=resp.json()['id'])
        self.assertEqual(fb.user, self.dentist_user)
        self.assertEqual(fb.source, Feedback.SOURCE_APPLICATION)
        self.assertEqual(fb.sub_ratings['ease_of_use'], 5)

    def test_patient_portal_feedback_rbac_and_privacy(self):
        # Non-patient cannot submit patient_portal feedback
        self.client.force_login(self.dentist_user)
        denied = self._post_json(reverse('api_feedback_submit'), {
            'source': Feedback.SOURCE_PATIENT_PORTAL,
            'rating': 5,
            'category': 'Dental Services',
        })
        self.assertEqual(denied.status_code, 403)

        # Authenticated patient submits successfully
        self.client.force_login(self.patient_user)
        resp = self._post_json(reverse('api_feedback_submit'), {
            'source': Feedback.SOURCE_PATIENT_PORTAL,
            'rating': 5,
            'category': 'Dentist and Staff',
            'comments': 'Very gentle and reassuring dentist.',
            'suggestions': 'Keep sending appointment reminders.',
            'would_recommend': True,
            'visitor_name': 'Should Be Ignored',
            'visitor_email': 'ignored@example.com',
        })
        self.assertEqual(resp.status_code, 201)
        fb = Feedback.objects.get(pk=resp.json()['id'])
        self.assertEqual(fb.user, self.patient_user)
        self.assertEqual(fb.source, Feedback.SOURCE_PATIENT_PORTAL)
        self.assertTrue(fb.would_recommend)
        self.assertEqual(fb.visitor_name, '')
        self.assertEqual(fb.visitor_email, '')

    def test_admin_endpoints_block_unauthorized_users(self):
        # Anonymous blocked
        for url_name in ('api_admin_feedback_stats', 'api_admin_feedback_list', 'api_admin_feedback_export'):
            r = self.client.get(reverse(url_name))
            self.assertEqual(r.status_code, 403)

        # Patient blocked
        self.client.force_login(self.patient_user)
        r = self.client.get(reverse('api_admin_feedback_list'))
        self.assertEqual(r.status_code, 403)

    def test_admin_stats_filtering_response_export_and_settings(self):
        fb1 = Feedback.objects.create(
            source=Feedback.SOURCE_PUBLIC,
            rating=5,
            category='Website Navigation',
            comments='Great site',
        )
        fb2 = Feedback.objects.create(
            user=self.patient_user,
            source=Feedback.SOURCE_PATIENT_PORTAL,
            rating=3,
            category='Waiting Time and Queue Management',
            comments='=CMD() wait time was okay',
            would_recommend=True,
        )

        self.client.force_login(self.admin_user)

        # Stats
        stats_resp = self.client.get(reverse('api_admin_feedback_stats'))
        self.assertEqual(stats_resp.status_code, 200)
        stats = stats_resp.json()['stats']
        self.assertEqual(stats['total'], 2)
        self.assertEqual(stats['average_rating'], 4.0)
        self.assertEqual(stats['five_star'], 1)
        self.assertEqual(stats['three_star'], 1)

        # Filter by source & rating
        list_resp = self.client.get(reverse('api_admin_feedback_list'), {'source': Feedback.SOURCE_PATIENT_PORTAL, 'rating': '3'})
        self.assertEqual(list_resp.status_code, 200)
        self.assertEqual(len(list_resp.json()['items']), 1)
        self.assertEqual(list_resp.json()['items'][0]['id'], fb2.id)

        # Update status & record admin response + verify AuditLog
        upd = self._post_json(reverse('api_admin_feedback_update', args=[fb2.id]), {
            'status': Feedback.STATUS_RESOLVED,
            'admin_response': 'We optimized queue pacing during peak hours.',
        })
        self.assertEqual(upd.status_code, 200)
        fb2.refresh_from_db()
        self.assertEqual(fb2.status, Feedback.STATUS_RESOLVED)
        self.assertEqual(fb2.responded_by, self.admin_user)
        self.assertTrue(AuditLog.objects.filter(action='UPDATE_FEEDBACK', entity_id=str(fb2.id)).exists())

        # CSV export & formula injection protection
        csv_resp = self.client.get(reverse('api_admin_feedback_export'))
        self.assertEqual(csv_resp.status_code, 200)
        csv_body = csv_resp.content.decode('utf-8')
        self.assertIn("'=CMD() wait time was okay", csv_body)

        # Toggle public_enabled off and verify 403 on submit
        cfg_resp = self._post_json(reverse('api_admin_feedback_settings'), {
            'public_enabled': False,
            'public_cooldown_hours': 48,
        })
        self.assertEqual(cfg_resp.status_code, 200)
        self.assertFalse(FeedbackSettings.get_solo().public_enabled)

        self.client.logout()
        disabled_resp = self._post_json(reverse('api_feedback_submit'), {
            'source': Feedback.SOURCE_PUBLIC,
            'rating': 5,
            'category': 'Other',
        })
        self.assertEqual(disabled_resp.status_code, 403)
