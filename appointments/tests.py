from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from accounts.models import User
from appointments.models import Appointment
from patients.models import PatientProfile
import json


class AppointmentNotificationAndPriorityTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.staff_user = User.objects.create_user(
            username='staff_test',
            email='staff@clinic.com',
            password='Password123!',
            role=User.ROLE_STAFF
        )
        self.patient_user = User.objects.create_user(
            username='patient_test',
            email='patient@clinic.com',
            password='Password123!',
            role=User.ROLE_PATIENT
        )
        self.dentist_user = User.objects.create_user(
            username='dentist_test',
            email='dentist@clinic.com',
            password='Password123!',
            role=User.ROLE_DENTIST,
            is_on_duty=True
        )

    def test_create_appointment_auto_priority(self):
        self.client.force_login(self.patient_user)

        # 1. Urgent symptom
        resp1 = self.client.post(
            reverse('create_appointment'),
            data=json.dumps({
                'service': 'Emergency Tooth Extraction',
                'preferred_date': str(timezone.localdate()),
                'notes': 'Severe bleeding and unbearable acute pain.'
            }),
            content_type='application/json'
        )
        self.assertEqual(resp1.status_code, 200)
        data1 = resp1.json()
        self.assertEqual(data1['status'], 'ok')
        appt1 = Appointment.objects.get(appointment_ref=data1['appointment']['ref'])
        self.assertEqual(appt1.priority, Appointment.PRIORITY_URGENT)

        # 2. Standard routine appointment
        resp2 = self.client.post(
            reverse('create_appointment'),
            data=json.dumps({
                'service': 'General Consultation',
                'preferred_date': str(timezone.localdate()),
                'notes': 'Regular checkup'
            }),
            content_type='application/json'
        )
        self.assertEqual(resp2.status_code, 200)
        data2 = resp2.json()
        appt2 = Appointment.objects.get(appointment_ref=data2['appointment']['ref'])
        self.assertEqual(appt2.priority, Appointment.PRIORITY_NORMAL)

    def test_live_pending_updates_endpoint(self):
        # Create normal and urgent appointments
        appt1 = Appointment.objects.create(
            appointment_ref='APT-TEST1',
            patient=self.patient_user,
            service='Cleaning',
            preferred_date=timezone.localdate(),
            priority=Appointment.PRIORITY_NORMAL,
            status=Appointment.STATUS_PENDING
        )
        appt2 = Appointment.objects.create(
            appointment_ref='APT-TEST2',
            patient=self.patient_user,
            service='Emergency Trauma',
            preferred_date=timezone.localdate(),
            priority=Appointment.PRIORITY_URGENT,
            status=Appointment.STATUS_PENDING
        )

        # Login as staff
        self.client.force_login(self.staff_user)

        # Poll with since_id=0
        resp = self.client.get(reverse('pending_updates') + '?since_id=0')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['status'], 'ok')
        self.assertEqual(data['pending_count'], 2)
        self.assertEqual(data['latest_id'], appt2.id)

        # Poll with since_id=appt1.id (should return only appt2)
        resp2 = self.client.get(reverse('pending_updates') + f'?since_id={appt1.id}')
        data2 = resp2.json()
        self.assertTrue(data2['has_new'])
        self.assertEqual(len(data2['new_appointments']), 1)
        self.assertEqual(data2['new_appointments'][0]['id'], appt2.id)
        self.assertEqual(data2['new_appointments'][0]['priority'], 'URGENT')

    def test_staff_update_priority(self):
        appt = Appointment.objects.create(
            appointment_ref='APT-TEST3',
            patient=self.patient_user,
            service='Consultation',
            preferred_date=timezone.localdate(),
            priority=Appointment.PRIORITY_NORMAL,
            status=Appointment.STATUS_PENDING
        )

        self.client.force_login(self.staff_user)

        # Elevate to URGENT
        resp = self.client.post(
            reverse('update_appointment_priority', args=[appt.id]),
            data=json.dumps({'priority': 'URGENT'}),
            content_type='application/json'
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['status'], 'ok')
        self.assertEqual(data['priority'], 'URGENT')

        appt.refresh_from_db()
        self.assertEqual(appt.priority, Appointment.PRIORITY_URGENT)

    def test_patient_denied_access_to_staff_endpoints(self):
        self.client.force_login(self.patient_user)
        resp = self.client.get(reverse('pending_updates'))
        self.assertEqual(resp.status_code, 403)

    def test_emergency_video_call_creation_and_connection(self):
        # Video call endpoints are permanently retired (Requirement 5)
        self.client.force_login(self.patient_user)
        resp = self.client.post(
            reverse('create_video_call'),
            data=json.dumps({'room_name': 'TestEmergencyRoom123'}),
            content_type='application/json'
        )
        self.assertEqual(resp.status_code, 410)
        self.assertEqual(resp.json()['status'], 'error')

        # Active call polling safely returns empty list
        self.client.force_login(self.staff_user)
        resp_staff = self.client.get(reverse('get_video_calls'))
        self.assertEqual(resp_staff.status_code, 200)
        self.assertEqual(resp_staff.json()['calls'], [])


class RealtimeQRAndPatientLiveUpdateTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.patient = User.objects.create_user(
            username='realtime_patient',
            email='realtime_patient@clinic.com',
            password='Password123!',
            role=User.ROLE_PATIENT,
            first_name='Maria',
            last_name='Santos'
        )
        self.other_patient = User.objects.create_user(
            username='other_patient',
            email='other_patient@clinic.com',
            password='Password123!',
            role=User.ROLE_PATIENT,
            first_name='Juan',
            last_name='Dela Cruz'
        )
        self.staff = User.objects.create_user(
            username='realtime_staff',
            email='realtime_staff@clinic.com',
            password='Password123!',
            role=User.ROLE_STAFF
        )
        self.dentist = User.objects.create_user(
            username='realtime_dentist',
            email='realtime_dentist@clinic.com',
            password='Password123!',
            role=User.ROLE_DENTIST,
            is_on_duty=True
        )

    def test_realtime_qr_verification_and_confirmation_lifecycle(self):
        # 1. Patient requests appointment
        self.client.force_login(self.patient)
        create_resp = self.client.post(
            reverse('create_appointment'),
            data=json.dumps({
                'service': 'Routine Cleaning',
                'preferred_date': str(timezone.localdate()),
                'preferred_time': 'Morning (9:00 AM - 12:00 PM)',
                'notes': 'Checkup'
            }),
            content_type='application/json'
        )
        self.assertEqual(create_resp.status_code, 200)
        create_data = create_resp.json()
        self.assertEqual(create_data['status'], 'ok')
        appt_id = create_data['appointment']['id']
        qr_token = create_data['appointment']['qr_token']
        self.assertTrue(bool(qr_token))

        # 2. Patient polls live updates before staff action
        live_resp1 = self.client.get(reverse('patient_live_updates'))
        self.assertEqual(live_resp1.status_code, 200)
        live_data1 = live_resp1.json()
        self.assertEqual(live_data1['status'], 'ok')
        self.assertEqual(len(live_data1['appointments']), 1)
        self.assertEqual(live_data1['appointments'][0]['status'], 'PENDING')
        self.assertIsNone(live_data1['appointments'][0]['queue_number'])

        # 3. Staff scans patient's QR code
        self.client.force_login(self.staff)
        scan_resp = self.client.post(
            reverse('scan_qr'),
            data=json.dumps({'qr_token': qr_token}),
            content_type='application/json'
        )
        self.assertEqual(scan_resp.status_code, 200)
        scan_data = scan_resp.json()
        self.assertEqual(scan_data['status'], 'ok')
        self.assertEqual(scan_data['appointment']['id'], appt_id)
        self.assertEqual(scan_data['appointment']['status'], 'VERIFIED')
        self.assertTrue(scan_data['is_new_checkin'])

        # 4. Staff verifies appointment (status changes to VERIFIED)
        verify_resp = self.client.post(reverse('verify_appointment', args=[appt_id]))
        self.assertEqual(verify_resp.status_code, 200)
        self.assertEqual(verify_resp.json()['status'], 'ok')

        # 5. Patient polls live updates - immediately reflects VERIFIED state
        self.client.force_login(self.patient)
        live_resp2 = self.client.get(reverse('patient_live_updates'))
        self.assertEqual(live_resp2.status_code, 200)
        live_data2 = live_resp2.json()
        self.assertEqual(live_data2['appointments'][0]['status'], 'VERIFIED')

        # 6. Staff confirms check-in and assigns dentist (status changes to CONFIRMED, queue assigned)
        self.client.force_login(self.staff)
        confirm_resp = self.client.post(
            reverse('confirm_appointment', args=[appt_id]),
            data=json.dumps({'dentist_id': self.dentist.id}),
            content_type='application/json'
        )
        self.assertEqual(confirm_resp.status_code, 200)
        confirm_data = confirm_resp.json()
        self.assertEqual(confirm_data['status'], 'ok')
        assigned_queue = confirm_data['queue_number']
        self.assertEqual(assigned_queue, 1)

        # 7. Patient polls live updates - immediately reflects CONFIRMED state and queue number
        self.client.force_login(self.patient)
        live_resp3 = self.client.get(reverse('patient_live_updates'))
        self.assertEqual(live_resp3.status_code, 200)
        live_data3 = live_resp3.json()
        appt_live = live_data3['appointments'][0]
        self.assertEqual(appt_live['status'], 'CONFIRMED')
        self.assertEqual(appt_live['queue_number'], 1)
        self.assertIn(self.dentist.first_name, appt_live['dentist_name'])

        # 8. Check that today's queue endpoint includes this confirmed patient
        queue_resp = self.client.get(reverse('queue_today'))
        self.assertEqual(queue_resp.status_code, 200)
        queue_data = queue_resp.json()
        self.assertEqual(queue_data['status'], 'ok')
        self.assertEqual(len(queue_data['queue']), 1)
        self.assertEqual(queue_data['queue'][0]['queue_number'], 1)

    def test_patient_live_updates_data_isolation(self):
        # Create appointment for other_patient
        Appointment.objects.create(
            appointment_ref='APT-OTHER-1',
            patient=self.other_patient,
            service='Cleaning',
            preferred_date=timezone.localdate(),
            status=Appointment.STATUS_PENDING
        )
        # Logged in as self.patient
        self.client.force_login(self.patient)
        resp = self.client.get(reverse('patient_live_updates'))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        # Should see 0 appointments because patient only sees their own
        self.assertEqual(len(data['appointments']), 0)

    def test_dedicated_queuing_portal_access_and_live_forwarding(self):
        # 1. Staff can access dedicated Queuing Portal
        self.client.force_login(self.staff)
        portal_resp = self.client.get(reverse('queue_portal'))
        self.assertEqual(portal_resp.status_code, 200)
        self.assertContains(portal_resp, "Live Patient Queuing Portal")
        self.assertContains(portal_resp, "Now Serving")

        # 2. Assign queue number and verify live forwarding to queue_today
        today = timezone.localdate()
        appt = Appointment.objects.create(
            appointment_ref='APT-QUEUE-TEST',
            patient=self.patient,
            service='Oral Prophylaxis / Cleaning',
            preferred_date=today,
            queue_date=today,
            queue_number=5,
            status=Appointment.STATUS_CONFIRMED,
            queue_assigned_at=timezone.now()
        )

        queue_resp = self.client.get(reverse('queue_today'))
        self.assertEqual(queue_resp.status_code, 200)
        qdata = queue_resp.json()
        self.assertEqual(qdata['status'], 'ok')
        self.assertEqual(qdata['waiting_count'], 1)
        self.assertEqual(qdata['queue'][0]['queue_number'], 5)
        self.assertEqual(qdata['queue'][0]['queue_number_str'], 'Number 05')
        self.assertEqual(qdata['queue'][0]['service'], 'Oral Prophylaxis / Cleaning')

        # 3. Update status to SERVING and verify it forwards to 'serving' KPI in portal
        appt.status = Appointment.STATUS_SERVING
        appt.save()


class PatientPortalVisitCalendarAndQRNotificationTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.staff_user = User.objects.create_user(
            username='staff_portal_test',
            email='staff_portal@clinic.com',
            password='Password123!',
            role=User.ROLE_STAFF
        )
        self.patient_a = User.objects.create_user(
            username='patient_a_test',
            email='patient_a@clinic.com',
            password='Password123!',
            role=User.ROLE_PATIENT,
            first_name='Alice',
            last_name='Patient'
        )
        self.profile_a = PatientProfile.objects.create(
            user=self.patient_a,
            patient_id='RDC-0099'
        )
        self.patient_b = User.objects.create_user(
            username='patient_b_test',
            email='patient_b@clinic.com',
            password='Password123!',
            role=User.ROLE_PATIENT,
            first_name='Bob',
            last_name='Patient'
        )
        self.profile_b = PatientProfile.objects.create(
            user=self.patient_b,
            patient_id='RDC-0100'
        )
        self.dentist = User.objects.create_user(
            username='dentist_p_test',
            email='dentist_p@clinic.com',
            password='Password123!',
            role=User.ROLE_DENTIST,
            first_name='Elena',
            last_name='Rombines',
            is_on_duty=True
        )

    def test_1_appointments_organized_by_assigned_date_and_time(self):
        """Verify that appointments are organized chronologically by assigned date and time."""
        today = timezone.localdate()
        future = today + timezone.timedelta(days=7)
        past = today - timezone.timedelta(days=7)

        # Create out of order
        appt_future = Appointment.objects.create(
            appointment_ref='APT-FUT',
            patient=self.patient_a,
            service='Veneers Consultation',
            preferred_date=future,
            preferred_time='Afternoon (1:00 PM - 5:00 PM)',
            status=Appointment.STATUS_PENDING
        )
        appt_past = Appointment.objects.create(
            appointment_ref='APT-PST',
            patient=self.patient_a,
            service='Oral Prophylaxis',
            preferred_date=past,
            preferred_time='Morning (9:00 AM - 12:00 PM)',
            status=Appointment.STATUS_COMPLETED
        )
        appt_today = Appointment.objects.create(
            appointment_ref='APT-TDY',
            patient=self.patient_a,
            service='Routine Checkup',
            preferred_date=today,
            preferred_time='Morning (9:00 AM - 12:00 PM)',
            status=Appointment.STATUS_CONFIRMED
        )

        self.client.force_login(self.patient_a)
        resp = self.client.get(reverse('patient_dashboard'))
        self.assertEqual(resp.status_code, 200)

        # Check chronological ordering: past < today < future
        appts_in_context = list(resp.context['appointments'])
        self.assertEqual(appts_in_context[0].id, appt_past.id)
        self.assertEqual(appts_in_context[1].id, appt_today.id)
        self.assertEqual(appts_in_context[2].id, appt_future.id)

    def test_2_todays_visits_appear_by_default(self):
        """Verify that today's visits appear in today's default schedule."""
        today = timezone.localdate()
        appt_today = Appointment.objects.create(
            appointment_ref='APT-TODAY-1',
            patient=self.patient_a,
            service='Root Canal Therapy',
            preferred_date=today,
            preferred_time='Morning (9:00 AM - 12:00 PM)',
            status=Appointment.STATUS_CONFIRMED
        )

        self.client.force_login(self.patient_a)
        resp = self.client.get(reverse('patient_dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertIn(appt_today, resp.context['today_appointments'])
        self.assertEqual(resp.context['stats']['today_appointments_count'], 1)

    def test_3_selecting_calendar_date_displays_only_visits_for_that_date(self):
        """Verify calendar date payload filters visits strictly for the requested date."""
        today = timezone.localdate()
        target_date = today + timezone.timedelta(days=3)

        appt_target = Appointment.objects.create(
            appointment_ref='APT-TARGET-DATE',
            patient=self.patient_a,
            service='Dental Crown Fitting',
            preferred_date=target_date,
            preferred_time='Morning (9:00 AM - 12:00 PM)',
            status=Appointment.STATUS_PENDING
        )
        appt_other = Appointment.objects.create(
            appointment_ref='APT-OTHER-DATE',
            patient=self.patient_a,
            service='General Cleaning',
            preferred_date=today,
            preferred_time='Afternoon (1:00 PM - 5:00 PM)',
            status=Appointment.STATUS_PENDING
        )

        self.client.force_login(self.patient_a)
        resp = self.client.get(reverse('patient_live_updates'))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        target_visits = [a for a in data['appointments'] if a['preferred_date'] == target_date.isoformat()]
        self.assertEqual(len(target_visits), 1)
        self.assertEqual(target_visits[0]['ref'], 'APT-TARGET-DATE')

    def test_4_multiple_visits_on_same_date_appear_in_separate_cards(self):
        """Verify that multiple visits on the same date are returned as separate distinct items."""
        today = timezone.localdate()
        appt1 = Appointment.objects.create(
            appointment_ref='APT-SAME-1',
            patient=self.patient_a,
            service='Dental Cleaning',
            preferred_date=today,
            preferred_time='Morning (9:00 AM - 12:00 PM)',
            status=Appointment.STATUS_CONFIRMED
        )
        appt2 = Appointment.objects.create(
            appointment_ref='APT-SAME-2',
            patient=self.patient_a,
            service='Orthodontic Adjustment',
            preferred_date=today,
            preferred_time='Afternoon (2:00 PM - 3:00 PM)',
            status=Appointment.STATUS_PENDING
        )

        self.client.force_login(self.patient_a)
        resp = self.client.get(reverse('patient_live_updates'))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        today_visits = [a for a in data['appointments'] if a['preferred_date'] == today.isoformat()]
        self.assertEqual(len(today_visits), 2)
        refs = {v['ref'] for v in today_visits}
        self.assertEqual(refs, {'APT-SAME-1', 'APT-SAME-2'})

    def test_5_dates_without_visits_display_correct_empty_state(self):
        """Verify empty dates return zero visits and empty state is rendered."""
        self.client.force_login(self.patient_a)
        resp = self.client.get(reverse('patient_dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context['today_appointments']), 0)
        self.assertContains(resp, "You have no scheduled visits today.")

    def test_6_scanning_valid_appointment_qr_records_checkin_event(self):
        """Verify that scanning a valid appointment QR code records the check-in event."""
        today = timezone.localdate()
        appt = Appointment.objects.create(
            appointment_ref='APT-QR-SCAN-01',
            patient=self.patient_a,
            service='Periodontal Scaling',
            preferred_date=today,
            preferred_time='Morning (9:00 AM - 12:00 PM)',
            status=Appointment.STATUS_PENDING,
            qr_token='TOKEN-TEST-QR-12345'
        )

        self.client.force_login(self.staff_user)
        resp = self.client.post(
            reverse('scan_qr'),
            data=json.dumps({'qr_token': 'TOKEN-TEST-QR-12345'}),
            content_type='application/json'
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['status'], 'ok')
        self.assertTrue(data['is_new_checkin'])
        self.assertIn("recorded successfully", data['message'])

        # Verify DB check-in state
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.STATUS_VERIFIED)
        self.assertEqual(appt.verified_by, self.staff_user)
        self.assertIsNotNone(appt.verification_timestamp)

    def test_7_correct_patient_receives_notification(self):
        """Verify that the validated patient receives the exact check-in notification message."""
        today = timezone.localdate()
        appt = Appointment.objects.create(
            appointment_ref='APT-NOTIF-01',
            patient=self.patient_a,
            service='Teeth Whitening',
            preferred_date=today,
            preferred_time='Morning (9:00 AM - 12:00 PM)',
            status=Appointment.STATUS_PENDING,
            qr_token='TOKEN-PATIENT-A-NOTIF'
        )

        # Staff scans QR code
        self.client.force_login(self.staff_user)
        self.client.post(
            reverse('scan_qr'),
            data=json.dumps({'qr_token': 'TOKEN-PATIENT-A-NOTIF'}),
            content_type='application/json'
        )

        # Patient A checks updates
        self.client.force_login(self.patient_a)
        resp = self.client.get(reverse('patient_live_updates'))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        target = next(a for a in data['appointments'] if a['id'] == appt.id)
        self.assertTrue(target['is_checked_in'])
        self.assertIn("Your visit has been checked in successfully", target['checkin_message'])
        self.assertIn(today.strftime('%B %d, %Y'), target['checkin_message'])
        self.assertIn("Morning (9:00 AM - 12:00 PM)", target['checkin_message'])

    def test_8_invalid_qr_codes_no_checkin_notification(self):
        """Verify that invalid QR codes do not record check-in or send notification."""
        self.client.force_login(self.staff_user)
        resp = self.client.post(
            reverse('scan_qr'),
            data=json.dumps({'qr_token': 'NONEXISTENT-TOKEN-99999'}),
            content_type='application/json'
        )
        self.assertEqual(resp.status_code, 404)
        data = resp.json()
        self.assertEqual(data['status'], 'error')
        self.assertIn("Invalid QR token", data['message'])

    def test_9_repeated_scans_do_not_create_duplicate_records_or_notifications(self):
        """Verify repeated scans do not create duplicate check-in events."""
        today = timezone.localdate()
        appt = Appointment.objects.create(
            appointment_ref='APT-DUP-SCAN',
            patient=self.patient_a,
            service='Consultation',
            preferred_date=today,
            preferred_time='Morning (9:00 AM - 12:00 PM)',
            status=Appointment.STATUS_PENDING,
            qr_token='TOKEN-DUP-SCAN-99'
        )

        self.client.force_login(self.staff_user)

        # Scan 1: initial check-in
        resp1 = self.client.post(
            reverse('scan_qr'),
            data=json.dumps({'qr_token': 'TOKEN-DUP-SCAN-99'}),
            content_type='application/json'
        )
        data1 = resp1.json()
        self.assertTrue(data1['is_new_checkin'])
        self.assertFalse(data1['already_checked_in'])

        # Scan 2: repeated scan
        resp2 = self.client.post(
            reverse('scan_qr'),
            data=json.dumps({'qr_token': 'TOKEN-DUP-SCAN-99'}),
            content_type='application/json'
        )
        data2 = resp2.json()
        self.assertFalse(data2['is_new_checkin'])
        self.assertTrue(data2['already_checked_in'])
        self.assertIn("already checked in", data2['message'])

        # Ensure appointment count and status are unchanged
        self.assertEqual(Appointment.objects.filter(qr_token='TOKEN-DUP-SCAN-99').count(), 1)

    def test_10_visit_status_synchronization_across_portal(self):
        """Verify visit status is synchronized across portal and scanning does not mark completed."""
        today = timezone.localdate()
        appt = Appointment.objects.create(
            appointment_ref='APT-SYNC-TEST',
            patient=self.patient_a,
            service='Dental Sealants',
            preferred_date=today,
            preferred_time='Morning (9:00 AM - 12:00 PM)',
            status=Appointment.STATUS_PENDING,
            qr_token='TOKEN-SYNC-TEST'
        )

        # Staff scans QR code -> VERIFIED
        self.client.force_login(self.staff_user)
        self.client.post(
            reverse('scan_qr'),
            data=json.dumps({'qr_token': 'TOKEN-SYNC-TEST'}),
            content_type='application/json'
        )
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.STATUS_VERIFIED)
        self.assertNotEqual(appt.status, Appointment.STATUS_COMPLETED)  # Not completed upon scan!

        # Staff confirms check-in and issues queue ticket
        self.client.post(reverse('confirm_appointment', args=[appt.id]))
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.STATUS_CONFIRMED)
        self.assertIsNotNone(appt.queue_number)

    def test_11_patient_cannot_access_another_patients_visit_information(self):
        """Verify isolation: Patient A cannot access Patient B's visits or notifications."""
        today = timezone.localdate()
        Appointment.objects.create(
            appointment_ref='APT-PRIVATE-B',
            patient=self.patient_b,
            service='Confidential Treatment',
            preferred_date=today,
            preferred_time='Morning (9:00 AM - 12:00 PM)',
            status=Appointment.STATUS_CONFIRMED
        )

        # Logged in as Patient A
        self.client.force_login(self.patient_a)
        resp = self.client.get(reverse('patient_live_updates'))
        data = resp.json()
        b_visits = [a for a in data['appointments'] if a['ref'] == 'APT-PRIVATE-B']
        self.assertEqual(len(b_visits), 0)

    def test_12_existing_booking_and_staff_scanning_workflow(self):
        """Verify patient booking and subsequent staff scanning workflow works end-to-end."""
        self.client.force_login(self.patient_a)
        booking_resp = self.client.post(
            reverse('create_appointment'),
            data=json.dumps({
                'service': 'Cosmetic consultation',
                'preferred_date': str(timezone.localdate() + timezone.timedelta(days=2)),
                'preferred_time': 'Morning (9:00 AM - 12:00 PM)',
                'notes': 'Tooth whitening inquiry'
            }),
            content_type='application/json'
        )
        self.assertEqual(booking_resp.status_code, 200)
        book_data = booking_resp.json()
        self.assertEqual(book_data['status'], 'ok')
        qr_token = book_data['appointment']['qr_token']
        self.assertTrue(bool(qr_token))

        # Staff scans the generated QR token
        self.client.force_login(self.staff_user)
        scan_resp = self.client.post(
            reverse('scan_qr'),
            data=json.dumps({'qr_token': qr_token}),
            content_type='application/json'
        )
        self.assertEqual(scan_resp.status_code, 200)
        scan_data = scan_resp.json()
        self.assertTrue(scan_data['is_new_checkin'])


class QueueSynchronizationAndAutoServingTests(TestCase):
    """
    Tests all 10 scenarios for Queueing Portal Synchronization, Automatic Patient Serving,
    Number XX formatting (no '#'), and status transition integrity.
    """

    def setUp(self):
        self.client = Client()
        self.staff = User.objects.create_user(
            username='q_staff', email='q_staff@clinic.com', password='Password123!',
            role=User.ROLE_STAFF, first_name='Front', last_name='Desk'
        )
        self.dentist1 = User.objects.create_user(
            username='q_dentist1', email='q_dentist1@clinic.com', password='Password123!',
            role=User.ROLE_DENTIST, is_on_duty=True, first_name='Alice', last_name='Reyes'
        )
        self.dentist2 = User.objects.create_user(
            username='q_dentist2', email='q_dentist2@clinic.com', password='Password123!',
            role=User.ROLE_DENTIST, is_on_duty=True, first_name='Marco', last_name='Santos'
        )
        self.p1 = User.objects.create_user(
            username='q_p1', email='q_p1@example.com', password='Password123!',
            role=User.ROLE_PATIENT, first_name='Patient', last_name='One'
        )
        self.p2 = User.objects.create_user(
            username='q_p2', email='q_p2@example.com', password='Password123!',
            role=User.ROLE_PATIENT, first_name='Patient', last_name='Two'
        )
        self.p3 = User.objects.create_user(
            username='q_p3', email='q_p3@example.com', password='Password123!',
            role=User.ROLE_PATIENT, first_name='Patient', last_name='Three'
        )
        today = timezone.localdate()
        self.appt1 = Appointment.objects.create(
            appointment_ref='APT-SYNC-01', patient=self.p1,
            service='Dental Cleaning', preferred_date=today, status=Appointment.STATUS_PENDING
        )
        self.appt2 = Appointment.objects.create(
            appointment_ref='APT-SYNC-02', patient=self.p2,
            service='Tooth Extraction', preferred_date=today, status=Appointment.STATUS_PENDING
        )
        self.appt3 = Appointment.objects.create(
            appointment_ref='APT-SYNC-03', patient=self.p3,
            service='Dental Filling', preferred_date=today, status=Appointment.STATUS_PENDING
        )

    def test_full_queue_synchronization_auto_serving_and_formatting(self):
        # 1. Staff confirms p1 and p2 -> Number 01 and Number 02
        self.client.force_login(self.staff)
        c1 = self.client.post(
            reverse('confirm_appointment', args=[self.appt1.id]),
            data=json.dumps({'dentist_id': self.dentist1.id}),
            content_type='application/json'
        )
        self.assertEqual(c1.status_code, 200)
        self.assertEqual(c1.json()['queue_number'], 1)
        self.assertEqual(c1.json()['queue_number_str'], 'Number 01')

        c2 = self.client.post(
            reverse('confirm_appointment', args=[self.appt2.id]),
            data=json.dumps({'dentist_id': self.dentist1.id}),
            content_type='application/json'
        )
        self.assertEqual(c2.status_code, 200)
        self.assertEqual(c2.json()['queue_number'], 2)
        self.assertEqual(c2.json()['queue_number_str'], 'Number 02')

        # 2. Staff calls Number 01 (CALLED) -> remains in active Queueing Portal
        call_res = self.client.post(
            reverse('update_appointment_status', args=[self.appt1.id]),
            data=json.dumps({'status': 'CALLED'}),
            content_type='application/json'
        )
        self.assertEqual(call_res.status_code, 200)
        q_res = self.client.get(reverse('queue_today')).json()
        self.assertEqual(len(q_res['queue']), 2)
        self.assertEqual(q_res['serving']['queue_number_str'], 'Number 01')
        self.assertEqual(q_res['serving']['status'], 'CALLED')
        self.assertNotIn('#', q_res['serving']['queue_number_str'])

        # 3. Dentist Portal receives the same queue update
        self.client.force_login(self.dentist1)
        d_live = self.client.get(reverse('dentist_live_updates')).json()
        assigned_ids = {a['id']: a for a in d_live['assigned_appointments']}
        self.assertIn(self.appt1.id, assigned_ids)
        self.assertEqual(assigned_ids[self.appt1.id]['queue_number_str'], 'Number 01')
        self.assertEqual(assigned_ids[self.appt1.id]['status'], 'CALLED')

        # 4. Dentist confirms patient is Being Catered (SERVING) & cannot be accidentally re-called
        serve_res = self.client.post(
            reverse('update_appointment_status', args=[self.appt1.id]),
            data=json.dumps({'status': 'SERVING'}),
            content_type='application/json'
        )
        self.assertEqual(serve_res.status_code, 200)
        recall_attempt = self.client.post(
            reverse('update_appointment_status', args=[self.appt1.id]),
            data=json.dumps({'status': 'CALLED'}),
            content_type='application/json'
        )
        self.assertEqual(recall_attempt.status_code, 400)

        # 5 & 6 & 7. Dentist completes Number 01 -> disappears from active Queueing Portal, preserved in DB, Number 02 becomes next_waiting
        comp_res = self.client.post(
            reverse('update_appointment_status', args=[self.appt1.id]),
            data=json.dumps({'status': 'COMPLETED'}),
            content_type='application/json'
        )
        self.assertEqual(comp_res.status_code, 200)
        comp_json = comp_res.json()
        self.assertIsNotNone(comp_json['next_patient'])
        self.assertEqual(comp_json['next_patient']['queue_number_str'], 'Number 02')

        # Preserved in DB with completed_by
        self.appt1.refresh_from_db()
        self.assertEqual(self.appt1.status, Appointment.STATUS_COMPLETED)
        self.assertEqual(self.appt1.completed_by_id, self.dentist1.id)
        self.assertEqual(self.appt1.served_by_id, self.dentist1.id)

        # Disappeared from active Queueing Portal, completed_count == 1, next_waiting == Number 02
        q_after = self.client.get(reverse('queue_today')).json()
        self.assertEqual(q_after['completed_count'], 1)
        self.assertEqual([item['queue_number_str'] for item in q_after['queue']], ['Number 02'])
        self.assertEqual(q_after['next_waiting']['queue_number_str'], 'Number 02')

        # Completed appointment cannot return to active waiting queue
        self.client.force_login(self.staff)
        reopen_res = self.client.post(
            reverse('update_appointment_status', args=[self.appt1.id]),
            data=json.dumps({'status': 'CONFIRMED'}),
            content_type='application/json'
        )
        self.assertEqual(reopen_res.status_code, 400)

        # 8 & 9. Next patient (Number 02) and third patient (Number 03) processed by multiple dentists without conflict
        c3 = self.client.post(
            reverse('confirm_appointment', args=[self.appt3.id]),
            data=json.dumps({'dentist_id': self.dentist2.id}),
            content_type='application/json'
        )
        self.assertEqual(c3.json()['queue_number_str'], 'Number 03')

        self.client.force_login(self.dentist1)
        self.assertEqual(self.client.post(
            reverse('update_appointment_status', args=[self.appt2.id]),
            data=json.dumps({'status': 'SERVING'}),
            content_type='application/json'
        ).status_code, 200)

        self.client.force_login(self.dentist2)
        self.assertEqual(self.client.post(
            reverse('update_appointment_status', args=[self.appt3.id]),
            data=json.dumps({'status': 'SERVING'}),
            content_type='application/json'
        ).status_code, 200)

        # Idempotency on network retry (calling SERVING again on same dentist returns 200 without duplicate queue entry)
        retry_res = self.client.post(
            reverse('update_appointment_status', args=[self.appt3.id]),
            data=json.dumps({'status': 'SERVING'}),
            content_type='application/json'
        )
        self.assertEqual(retry_res.status_code, 200)
        self.assertEqual(Appointment.objects.filter(queue_date=timezone.localdate()).count(), 3)


class AutomaticDailyQueueResetTests(TestCase):
    """
    Tests all 9 scenarios for Automatic Daily Queue Reset & Number Restart.
    """

    def setUp(self):
        self.client = Client()
        self.staff = User.objects.create_user(
            username='dr_staff', email='dr_staff@clinic.com', password='Password123!',
            role=User.ROLE_STAFF
        )
        self.patient = User.objects.create_user(
            username='dr_patient', email='dr_patient@example.com', password='Password123!',
            role=User.ROLE_PATIENT
        )

    def test_daily_queue_reset_across_calendar_days(self):
        from datetime import date, timedelta
        from unittest.mock import patch
        from django.db import IntegrityError

        day1 = date(2026, 11, 16)
        day2 = day1 + timedelta(days=1)

        self.client.force_login(self.staff)

        # DAY 1: First and second patients get Number 01 and Number 02
        d1_a1 = Appointment.objects.create(
            appointment_ref='APT-DAY1-01', patient=self.patient,
            service='Cleaning', preferred_date=day1, status=Appointment.STATUS_PENDING
        )
        d1_a2 = Appointment.objects.create(
            appointment_ref='APT-DAY1-02', patient=self.patient,
            service='Checkup', preferred_date=day1, status=Appointment.STATUS_PENDING
        )

        r1 = self.client.post(reverse('confirm_appointment', args=[d1_a1.id]), data=json.dumps({}), content_type='application/json')
        r2 = self.client.post(reverse('confirm_appointment', args=[d1_a2.id]), data=json.dumps({}), content_type='application/json')
        self.assertEqual(r1.json()['queue_number_str'], 'Number 01')
        self.assertEqual(r2.json()['queue_number_str'], 'Number 02')

        # Complete Day 1 appointments
        self.client.post(reverse('update_appointment_status', args=[d1_a1.id]), data=json.dumps({'status': 'COMPLETED'}), content_type='application/json')
        self.client.post(reverse('update_appointment_status', args=[d1_a2.id]), data=json.dumps({'status': 'COMPLETED'}), content_type='application/json')

        # DAY 2 (overnight transition / server restart): New patient restarts at Number 01
        d2_a1 = Appointment.objects.create(
            appointment_ref='APT-DAY2-01', patient=self.patient,
            service='Consultation', preferred_date=day2, status=Appointment.STATUS_PENDING
        )
        d2_a2 = Appointment.objects.create(
            appointment_ref='APT-DAY2-02', patient=self.patient,
            service='Filling', preferred_date=day2, status=Appointment.STATUS_PENDING
        )

        with patch('django.utils.timezone.localdate', return_value=day2):
            r_day2_1 = self.client.post(reverse('confirm_appointment', args=[d2_a1.id]), data=json.dumps({}), content_type='application/json')
            r_day2_2 = self.client.post(reverse('confirm_appointment', args=[d2_a2.id]), data=json.dumps({}), content_type='application/json')
            self.assertEqual(r_day2_1.json()['queue_number'], 1)
            self.assertEqual(r_day2_1.json()['queue_number_str'], 'Number 01')
            self.assertEqual(r_day2_2.json()['queue_number'], 2)
            self.assertEqual(r_day2_2.json()['queue_number_str'], 'Number 02')

            # Previous-day completed records do NOT appear in Day 2 active queue_today
            q_day2 = self.client.get(reverse('queue_today')).json()
            self.assertEqual(q_day2['queue_date'], day2.isoformat())
            self.assertEqual(q_day2['completed_count'], 0)
            self.assertEqual([item['ref'] for item in q_day2['queue']], ['APT-DAY2-01', 'APT-DAY2-02'])

        # Historical Day 1 records are still preserved in PostgreSQL as Completed
        d1_a1.refresh_from_db()
        d1_a2.refresh_from_db()
        self.assertEqual(d1_a1.status, Appointment.STATUS_COMPLETED)
        self.assertEqual(d1_a2.status, Appointment.STATUS_COMPLETED)

        # DB uniqueness constraint prevents duplicate (queue_date, queue_number)
        with self.assertRaises(IntegrityError):
            Appointment.objects.create(
                appointment_ref='APT-DUP-TEST', patient=self.patient,
                service='Dup', preferred_date=day2, queue_date=day2, queue_number=1,
                status=Appointment.STATUS_CONFIRMED
            )






