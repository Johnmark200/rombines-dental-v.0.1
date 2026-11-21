import json
from datetime import date, timedelta

from django.core.cache import cache
from django.test import Client, TestCase, override_settings

from accounts.models import User
from appointments.models import Appointment
from patients.models import PatientProfile

PW = 'Str0ng-Pass-123!'


def post_json(client, url, payload, **extra):
    return client.post(url, data=json.dumps(payload), content_type='application/json', **extra)


def make_user(email, role, **kw):
    u = User.objects.create_user(username=email.split('@')[0], email=email, password=PW, role=role, **kw)
    if role == User.ROLE_PATIENT:
        PatientProfile.objects.create(user=u, patient_id=f"RDC-{u.id:06d}")
    return u


@override_settings(CORS_ALLOWED_ORIGINS=['https://localhost', 'capacitor://localhost'])
class MobileAuthTests(TestCase):
    def setUp(self):
        from config.security import reset_all_rate_limits
        reset_all_rate_limits()
        cache.clear()
        # enforce_csrf_checks mimics a real mobile client that has no CSRF cookie.
        self.client = Client(enforce_csrf_checks=True)
        self.patient = make_user('pat@example.com', User.ROLE_PATIENT, first_name='Pat', last_name='Ient')
        self.other_patient = make_user('pat2@example.com', User.ROLE_PATIENT)
        self.staff = make_user('staff@example.com', User.ROLE_STAFF)
        self.dentist = make_user('dent@example.com', User.ROLE_DENTIST)

    def login(self, ident='pat@example.com', pw=PW):
        return post_json(self.client, '/api/v1/auth/token/', {'identifier': ident, 'password': pw})

    def auth(self, token):
        return {'HTTP_AUTHORIZATION': f'Bearer {token}'}

    # ---- login ----
    def test_login_by_email_and_username_returns_token_and_role(self):
        for ident in ('pat@example.com', 'PAT'):
            r = self.login(ident)
            self.assertEqual(r.status_code, 200, r.content)
            body = r.json()
            self.assertEqual(body['user']['role'], 'patient')
            self.assertEqual(body['user']['dashboard'], 'patient')
            self.assertTrue(body['token'])
            self.assertNotIn('sessionid', r.cookies)  # token only, no cookie session

    def test_bad_password_401_and_missing_fields_400(self):
        self.assertEqual(self.login(pw='wrong').status_code, 401)
        self.assertEqual(post_json(self.client, '/api/v1/auth/token/', {}).status_code, 400)

    def test_deactivated_account_403(self):
        self.staff.status = User.STATUS_DEACTIVATED
        self.staff.save()
        self.assertEqual(self.login('staff@example.com').status_code, 403)

    def test_rate_limit_after_five_failures(self):
        for _ in range(5):
            self.assertEqual(self.login(pw='bad').status_code, 401)
        self.assertEqual(self.login().status_code, 429)  # even the right password is locked out

    # ---- bearer on existing endpoints ----
    def test_invalid_token_rejected_with_401_json(self):
        r = self.client.get('/appointments/', HTTP_ACCEPT='application/json', **self.auth('nope'))
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()['code'], 'invalid_token')

    def test_me_requires_auth_and_returns_user(self):
        self.assertEqual(self.client.get('/api/v1/auth/me/').status_code, 401)
        token = self.login().json()['token']
        r = self.client.get('/api/v1/auth/me/', **self.auth(token))
        self.assertEqual(r.json()['user']['email'], 'pat@example.com')

    def test_existing_create_and_list_appointments_work_with_bearer_without_csrf(self):
        token = self.login().json()['token']
        d = date.today() + timedelta(days=1)
        while d.weekday() == 6:
            d += timedelta(days=1)
        r = post_json(self.client, '/appointments/create/', {'service': 'Cleaning', 'preferredDate': str(d)}, **self.auth(token))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Appointment.objects.filter(patient=self.patient).count(), 1)

        r = self.client.get('/appointments/', HTTP_ACCEPT='application/json', **self.auth(token))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()['appointments']), 1)

    def test_state_changing_request_without_token_still_needs_csrf(self):
        # The cookie/browser flow must remain CSRF-protected.
        r = post_json(self.client, '/appointments/create/', {'service': 'X', 'preferredDate': '2030-01-01'})
        self.assertEqual(r.status_code, 403)

    def test_patient_only_sees_own_appointments(self):
        Appointment.objects.create(appointment_ref='APT-0001', patient=self.other_patient, service='S',
                                   preferred_date=date.today(), qr_token='t1')
        token = self.login().json()['token']
        r = self.client.get('/appointments/', HTTP_ACCEPT='application/json', **self.auth(token))
        self.assertEqual(r.json()['appointments'], [])

    def test_role_restriction_patient_cannot_restock_inventory(self):
        token = self.login().json()['token']
        r = post_json(self.client, '/inventory/api/restock/', {}, **self.auth(token))
        self.assertEqual(r.status_code, 403)

    def test_logout_revokes_token(self):
        token = self.login().json()['token']
        self.assertEqual(self.client.post('/api/v1/auth/logout/', **self.auth(token)).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/auth/me/', **self.auth(token)).status_code, 401)

    def test_password_change_invalidates_token(self):
        token = self.login().json()['token']
        self.patient.set_password('Another-Pass-456!')
        self.patient.save()
        self.assertEqual(self.client.get('/api/v1/auth/me/', **self.auth(token)).status_code, 401)

    def test_deactivation_after_login_blocks_token(self):
        token = self.login('staff@example.com').json()['token']
        self.staff.status = User.STATUS_DEACTIVATED
        self.staff.save()
        self.assertEqual(self.client.get('/api/v1/auth/me/', **self.auth(token)).status_code, 403)

    # ---- register ----
    def test_register_creates_patient_and_returns_token(self):
        r = post_json(self.client, '/api/v1/auth/register/', {
            'name': 'New Person', 'email': 'new@example.com', 'username': 'newperson',
            'password': PW, 'confirmPassword': PW, 'termsAccepted': True})
        self.assertEqual(r.status_code, 201, r.content)
        u = User.objects.get(email='new@example.com')
        self.assertEqual(u.role, User.ROLE_PATIENT)
        self.assertTrue(PatientProfile.objects.filter(user=u).exists())
        me = self.client.get('/api/v1/auth/me/', **self.auth(r.json()['token']))
        self.assertEqual(me.status_code, 200)

    def test_register_validation_errors_pass_through(self):
        r = post_json(self.client, '/api/v1/auth/register/', {
            'name': 'X', 'email': 'bad', 'username': 'a', 'password': '1', 'confirmPassword': '2'})
        self.assertEqual(r.status_code, 400)
        self.assertIn('email', r.json()['errors'])

    # ---- CORS ----
    def test_cors_preflight_allowed_origin(self):
        r = self.client.options('/api/v1/auth/token/', HTTP_ORIGIN='capacitor://localhost',
                                HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST')
        self.assertEqual(r.status_code, 204)
        self.assertEqual(r['Access-Control-Allow-Origin'], 'capacitor://localhost')
        self.assertNotIn('Access-Control-Allow-Credentials', r)

    def test_cors_disallowed_origin_gets_no_headers(self):
        r = self.client.options('/api/v1/auth/token/', HTTP_ORIGIN='https://evil.example',
                                HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST')
        self.assertNotIn('Access-Control-Allow-Origin', r)

    # ---- records ----
    def test_records_only_own_and_viewable_and_patient_only(self):
        from dental_records.models import DentalRecord
        mk = lambda patient, title, viewable: DentalRecord.objects.create(
            patient=patient, dentist=self.dentist, title=title, clinical_notes='n', patient_viewable=viewable)
        mk(self.patient, 'Mine visible', True)
        mk(self.patient, 'Mine hidden', False)
        mk(self.other_patient, 'Someone else', True)

        token = self.login().json()['token']
        r = self.client.get('/api/v1/records/', **self.auth(token))
        self.assertEqual(r.status_code, 200)
        self.assertEqual([x['title'] for x in r.json()['records']], ['Mine visible'])

        staff_token = self.login('staff@example.com').json()['token']
        self.assertEqual(self.client.get('/api/v1/records/', **self.auth(staff_token)).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/records/').status_code, 401)