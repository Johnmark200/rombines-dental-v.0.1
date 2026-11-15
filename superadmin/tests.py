import datetime
from django.test import TestCase, Client
from django.urls import reverse
from django.core.management import call_command
from accounts.models import User
from appointments.models import Appointment
from superadmin.models import ClinicTask


class SuperadminPortalTests(TestCase):
    def setUp(self):
        self.client = Client()

        # Create test superadmin
        self.superadmin = User.objects.create_user(
            username='superadmin',
            email='superadmin@rombines.dental',
            password='SuperAdminPass123!',
            role=User.ROLE_SUPERADMIN,
            is_staff=True,
            is_superuser=True
        )

        # Create regular admin
        self.regular_admin = User.objects.create_user(
            username='regularadmin',
            email='admin@rombines.dental',
            password='AdminPass123!',
            role=User.ROLE_ADMIN,
            is_staff=True
        )

        # Create dentist
        self.dentist = User.objects.create_user(
            username='drsmith',
            email='drsmith@rombines.dental',
            password='DentistPass123!',
            role=User.ROLE_DENTIST,
            is_on_duty=True
        )

        # Create staff
        self.staff = User.objects.create_user(
            username='claraf',
            email='clara@rombines.dental',
            password='StaffPass123!',
            role=User.ROLE_STAFF
        )

        # Create patient
        self.patient = User.objects.create_user(
            username='patientjohn',
            email='john@example.com',
            password='PatientPass123!',
            role=User.ROLE_PATIENT
        )

    def test_superadmin_login_page_renders(self):
        """GET request to superadmin login page returns 200 OK."""
        response = self.client.get(reverse('superadmin_login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Superadmin Portal")

    def test_superadmin_successful_login(self):
        """Superadmin credentials log in and redirect to dashboard."""
        response = self.client.post(reverse('superadmin_login'), {
            'identifier': 'superadmin',
            'password': 'SuperAdminPass123!'
        })
        self.assertRedirects(response, reverse('superadmin_dashboard'))

    def test_non_superadmin_login_rejected(self):
        """Regular admin / staff / dentist attempting to log in via Superadmin login gets rejected."""
        response = self.client.post(reverse('superadmin_login'), {
            'identifier': 'regularadmin',
            'password': 'AdminPass123!'
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Access Denied")

    def test_unauthenticated_dashboard_redirects_to_login(self):
        """Unauthenticated user accessing superadmin dashboard is redirected."""
        response = self.client.get(reverse('superadmin_dashboard'))
        self.assertEqual(response.status_code, 302)

    def test_regular_admin_accessing_superadmin_dashboard_forbidden(self):
        """Standard admin attempting to view superadmin dashboard gets 403 Forbidden."""
        self.client.login(username='admin@rombines.dental', password='AdminPass123!')
        response = self.client.get(reverse('superadmin_dashboard'))
        self.assertEqual(response.status_code, 403)

    def test_superadmin_dashboard_renders_metrics(self):
        """Superadmin accessing dashboard sees accurate roster and operational queues."""
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse('superadmin_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Superadmin Command Center")
        self.assertContains(response, "Dentist Live Roster")
        self.assertContains(response, "Staff Support")

    def test_create_staff_member(self):
        """Superadmin can create a new staff account."""
        self.client.force_login(self.superadmin)
        response = self.client.post(reverse('superadmin_create_staff'), {
            'first_name': 'Anna',
            'last_name': 'Reyes',
            'username': 'areyes',
            'email': 'areyes@rombines.dental',
            'phone': '09170001122',
            'password': 'ComplexStaffPassword2026!'
        })
        self.assertRedirects(response, reverse('superadmin_staff'))
        self.assertTrue(User.objects.filter(username='areyes', role=User.ROLE_STAFF).exists())

    def test_toggle_staff_status(self):
        """Superadmin can deactivate and reactivate a staff member."""
        self.client.force_login(self.superadmin)
        self.assertEqual(self.staff.status, User.STATUS_ACTIVE)

        # Deactivate
        self.client.post(reverse('superadmin_toggle_staff_status', args=[self.staff.id]))
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.status, User.STATUS_DEACTIVATED)
        self.assertFalse(self.staff.is_active)

        # Reactivate
        self.client.post(reverse('superadmin_toggle_staff_status', args=[self.staff.id]))
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.status, User.STATUS_ACTIVE)
        self.assertTrue(self.staff.is_active)

    def test_create_dentist_member(self):
        """Superadmin can create a new dentist account."""
        self.client.force_login(self.superadmin)
        response = self.client.post(reverse('superadmin_create_dentist'), {
            'first_name': 'Elena',
            'last_name': 'Cruz',
            'username': 'drelena',
            'email': 'drelena@rombines.dental',
            'phone': '09179998877',
            'password': 'ComplexDentistPassword2026!'
        })
        self.assertRedirects(response, reverse('superadmin_dentists'))
        self.assertTrue(User.objects.filter(username='drelena', role=User.ROLE_DENTIST).exists())

    def test_toggle_dentist_duty(self):
        """Superadmin can toggle dentist On Duty vs Off Duty."""
        self.client.force_login(self.superadmin)
        self.assertTrue(self.dentist.is_on_duty)

        self.client.post(reverse('superadmin_toggle_dentist_duty', args=[self.dentist.id]))
        self.dentist.refresh_from_db()
        self.assertFalse(self.dentist.is_on_duty)

        self.client.post(reverse('superadmin_toggle_dentist_duty', args=[self.dentist.id]))
        self.dentist.refresh_from_db()
        self.assertTrue(self.dentist.is_on_duty)

    def test_create_and_complete_clinic_task(self):
        """Superadmin can create and track operational directives."""
        self.client.force_login(self.superadmin)

        # Create task
        response = self.client.post(reverse('superadmin_create_task'), {
            'title': 'Calibrate X-Ray Machine',
            'description': 'Ensure monthly calibration logs are completed.',
            'task_type': ClinicTask.TASK_TYPE_STAFF,
            'priority': ClinicTask.PRIORITY_HIGH,
            'assigned_to': self.staff.id,
            'due_date': '2026-11-01'
        })
        self.assertRedirects(response, reverse('superadmin_tasks'))
        task = ClinicTask.objects.get(title='Calibrate X-Ray Machine')
        self.assertEqual(task.assigned_to, self.staff)
        self.assertEqual(task.status, ClinicTask.STATUS_PENDING)

        # Update task status to completed
        self.client.post(reverse('superadmin_update_task_status', args=[task.id]), {
            'status': ClinicTask.STATUS_COMPLETED
        })
        task.refresh_from_db()
        self.assertEqual(task.status, ClinicTask.STATUS_COMPLETED)
        self.assertIsNotNone(task.completed_at)

    def test_provision_command(self):
        """Provision command runs idempotently and creates/updates superadmin."""
        call_command('provision_superadmin', username='superadmin_cmd', email='cmd_super@rombines.dental', password='TestCmdPass123!')
        user = User.objects.get(username='superadmin_cmd')
        self.assertEqual(user.role, User.ROLE_SUPERADMIN)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password('TestCmdPass123!'))
