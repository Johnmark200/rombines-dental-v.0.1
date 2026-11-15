from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model

from accounts.models import User
from patients.models import PatientProfile
from appointments.models import Appointment
from dental_records.models import DentalRecord
from inventory.models import (
    ItemCategory,
    InventoryItem,
    TreatmentSupplyTemplate,
    SupplyConsumption,
    StockTransaction
)
from inventory.services import (
    record_dental_treatment_supplies,
    reverse_dental_treatment_supplies,
    restock_or_adjust_inventory,
    InsufficientStockError
)


class DentalInventoryIntegrationTestCase(TestCase):
    def setUp(self):
        self.client = Client()

        # Users
        self.admin = User.objects.create_superuser(
            username='clinic_admin',
            email='admin@rombines.com',
            password='AdminPassword123!',
            role=User.ROLE_ADMIN
        )

        self.dentist = User.objects.create_user(
            username='dr_smith',
            email='dr.smith@rombines.com',
            password='DoctorPassword123!',
            role=User.ROLE_DENTIST,
            is_on_duty=True
        )

        self.staff = User.objects.create_user(
            username='staff_maria',
            email='maria@rombines.com',
            password='StaffPassword123!',
            role=User.ROLE_STAFF
        )

        self.patient_user = User.objects.create_user(
            username='patient_john',
            email='john@example.com',
            password='PatientPassword123!',
            role=User.ROLE_PATIENT,
            first_name='John',
            last_name='Doe'
        )
        self.patient_profile = PatientProfile.objects.create(
            user=self.patient_user,
            patient_id='RDC-P1001'
        )

        self.other_patient = User.objects.create_user(
            username='patient_jane',
            email='jane@example.com',
            password='PatientPassword123!',
            role=User.ROLE_PATIENT,
            first_name='Jane',
            last_name='Smith'
        )
        self.other_profile = PatientProfile.objects.create(
            user=self.other_patient,
            patient_id='RDC-P1002'
        )

        # Inventory Category & Supplies
        self.cat_anes = ItemCategory.objects.create(name='Anesthetics & Injections')
        self.cat_ppe = ItemCategory.objects.create(name='Infection Control')

        self.item_lido = InventoryItem.objects.create(
            category=self.cat_anes,
            sku='ANES-LIDO-01',
            name='Lidocaine 2% with Epinephrine',
            unit='cartridge',
            current_stock=20,
            reorder_threshold=5,
            unit_cost=Decimal('45.00')
        )

        self.item_needle = InventoryItem.objects.create(
            category=self.cat_anes,
            sku='ANES-NDL-01',
            name='Disposable Needles 27G',
            unit='piece',
            current_stock=30,
            reorder_threshold=10,
            unit_cost=Decimal('8.50')
        )

        self.item_gloves = InventoryItem.objects.create(
            category=self.cat_ppe,
            sku='PPE-GLV-01',
            name='Nitrile Examination Gloves',
            unit='pair',
            current_stock=50,
            reorder_threshold=15,
            unit_cost=Decimal('12.00')
        )

        # Predefined Option B template
        TreatmentSupplyTemplate.objects.create(
            record_type='procedure',
            item=self.item_lido,
            default_quantity=2,
            notes='Local anesthesia'
        )
        TreatmentSupplyTemplate.objects.create(
            record_type='procedure',
            item=self.item_needle,
            default_quantity=2,
            notes='Needle'
        )

    # 1. Patient Registration and Account Management Tests
    def test_patient_registration_validation(self):
        # Valid signup
        res = self.client.post(reverse('signup'), {
            'name': 'Carlos Santana',
            'email': 'carlos@example.com',
            'username': 'carlos_s',
            'phone': '09171234567',
            'password': 'SecurePassword123!',
            'confirmPassword': 'SecurePassword123!',
            'termsAccepted': 'true'
        }, content_type='application/json')
        self.assertEqual(res.status_code, 200)

        new_user = User.objects.get(email='carlos@example.com')
        self.assertEqual(new_user.role, User.ROLE_PATIENT)
        self.assertTrue(hasattr(new_user, 'patient_profile'))

        # Logout before testing duplicate signup
        self.client.logout()

        # Duplicate email prevention
        res_dup = self.client.post(reverse('signup'), {
            'name': 'Carlos Duplicate',
            'email': 'carlos@example.com',
            'username': 'carlos_2',
            'password': 'SecurePassword123!',
            'confirmPassword': 'SecurePassword123!',
            'termsAccepted': 'true'
        }, content_type='application/json')
        self.assertEqual(res_dup.status_code, 400)

    # 2. Digital Dental Records & IDOR Access Control Tests
    def test_record_association_and_idor_protection(self):
        record = DentalRecord.objects.create(
            patient=self.patient_user,
            dentist=self.dentist,
            title='Routine Examination',
            record_type='consultation',
            clinical_notes='Teeth in good health.',
            patient_viewable=True
        )

        # Attending dentist can view
        self.client.force_login(self.dentist)
        res = self.client.get(reverse('record_detail', args=[record.id]))
        self.assertEqual(res.status_code, 200)

        # Authorized patient can view own record
        self.client.force_login(self.patient_user)
        res = self.client.get(reverse('record_detail', args=[record.id]))
        self.assertEqual(res.status_code, 200)

        # Another patient is forbidden (IDOR protection)
        self.client.force_login(self.other_patient)
        res_other = self.client.get(reverse('record_detail', args=[record.id]))
        self.assertEqual(res_other.status_code, 403)

    # 3. Treatment Supply Consumption & Automatic Inventory Deduction
    def test_record_creation_with_automatic_stock_deduction(self):
        self.client.force_login(self.dentist)
        initial_lido_stock = self.item_lido.current_stock  # 20
        initial_needle_stock = self.item_needle.current_stock  # 30

        payload = {
            'patient_id': self.patient_user.id,
            'record_type': 'procedure',
            'title': 'Surgical Wisdom Tooth Extraction #38',
            'tooth_number': '#38',
            'clinical_notes': 'Surgical extraction performed under local infiltration.',
            'treatment_plan': 'Analgesics prescribed; suture removal in 7 days.',
            'patient_viewable': True,
            'idempotency_key': 'KEY-TEST-001',
            'supplies': [
                {'item_id': self.item_lido.id, 'quantity': 2},
                {'item_id': self.item_needle.id, 'quantity': 1}
            ]
        }

        res = self.client.post(
            reverse('create_record'),
            data=payload,
            content_type='application/json'
        )
        self.assertEqual(res.status_code, 200)

        # Refresh items from database
        self.item_lido.refresh_from_db()
        self.item_needle.refresh_from_db()

        self.assertEqual(self.item_lido.current_stock, initial_lido_stock - 2)
        self.assertEqual(self.item_needle.current_stock, initial_needle_stock - 1)

        # Verify traceable SupplyConsumption entries
        consumptions = SupplyConsumption.objects.filter(item=self.item_lido)
        self.assertEqual(consumptions.count(), 1)
        self.assertEqual(consumptions.first().quantity, 2)
        self.assertEqual(consumptions.first().recorded_by, self.dentist)

        # Verify traceable StockTransaction entries
        txs = StockTransaction.objects.filter(item=self.item_lido)
        self.assertEqual(txs.count(), 1)
        self.assertEqual(txs.first().quantity_delta, -2)
        self.assertEqual(txs.first().resulting_stock, self.item_lido.current_stock)
        self.assertEqual(txs.first().transaction_type, StockTransaction.TYPE_USAGE)

    # 4. Duplicate Submission Safeguard (Idempotency)
    def test_duplicate_submission_does_not_deduct_twice(self):
        self.client.force_login(self.dentist)
        stock_before = self.item_lido.current_stock

        payload = {
            'patient_id': self.patient_user.id,
            'record_type': 'procedure',
            'title': 'Extraction',
            'clinical_notes': 'Extraction procedure',
            'idempotency_key': 'KEY-IDEMPOTENT-XYZ',
            'supplies': [{'item_id': self.item_lido.id, 'quantity': 2}]
        }

        # First submission
        res1 = self.client.post(reverse('create_record'), data=payload, content_type='application/json')
        self.assertEqual(res1.status_code, 200)
        self.item_lido.refresh_from_db()
        self.assertEqual(self.item_lido.current_stock, stock_before - 2)

        # Second submission with the same idempotency key
        record_created = DentalRecord.objects.get(id=res1.json()['record']['id'])
        # Direct call to service with same idempotency key
        second_consumptions = record_dental_treatment_supplies(
            dental_record=record_created,
            supplies_list=[{'item_id': self.item_lido.id, 'quantity': 2}],
            user=self.dentist,
            idempotency_key='KEY-IDEMPOTENT-XYZ'
        )

        self.item_lido.refresh_from_db()
        # Stock must remain unchanged after duplicate retry
        self.assertEqual(self.item_lido.current_stock, stock_before - 2)
        # Supply consumption count must still be 1
        self.assertEqual(SupplyConsumption.objects.filter(idempotency_key='KEY-IDEMPOTENT-XYZ').count(), 1)

    # 5. Insufficient Stock Handling & Transaction Rollback
    def test_insufficient_stock_prevents_deduction_and_rolls_back_record(self):
        self.client.force_login(self.dentist)
        self.item_lido.current_stock = 1
        self.item_lido.save()

        initial_record_count = DentalRecord.objects.count()

        payload = {
            'patient_id': self.patient_user.id,
            'record_type': 'procedure',
            'title': 'Procedure with Insufficient Supply',
            'clinical_notes': 'Procedure requires 3 cartridges',
            'supplies': [{'item_id': self.item_lido.id, 'quantity': 3}]  # Request 3, only 1 available!
        }

        res = self.client.post(reverse('create_record'), data=payload, content_type='application/json')
        self.assertEqual(res.status_code, 400)
        self.assertIn('Insufficient stock', res.json()['message'])

        # Stock must remain intact
        self.item_lido.refresh_from_db()
        self.assertEqual(self.item_lido.current_stock, 1)

        # DentalRecord must NOT have been saved due to atomic rollback
        self.assertEqual(DentalRecord.objects.count(), initial_record_count)

    # 6. Treatment Cancellation and Inventory Stock Reversal
    def test_treatment_cancellation_restores_supplies(self):
        record = DentalRecord.objects.create(
            patient=self.patient_user,
            dentist=self.dentist,
            title='Fillings #14',
            record_type='restoration',
            clinical_notes='Temporary filling placed.'
        )

        stock_before = self.item_lido.current_stock
        record_dental_treatment_supplies(
            dental_record=record,
            supplies_list=[{'item_id': self.item_lido.id, 'quantity': 4}],
            user=self.dentist
        )
        self.item_lido.refresh_from_db()
        self.assertEqual(self.item_lido.current_stock, stock_before - 4)

        # Attending dentist cancels treatment record
        self.client.force_login(self.dentist)
        res = self.client.post(
            reverse('cancel_record', args=[record.id]),
            data={'reason': 'Patient experienced adverse reaction; procedure stopped'},
            content_type='application/json'
        )
        self.assertEqual(res.status_code, 200)

        # Inventory must be restored
        self.item_lido.refresh_from_db()
        self.assertEqual(self.item_lido.current_stock, stock_before)

        # Reversal transaction logged
        rev_tx = StockTransaction.objects.filter(
            dental_record=record,
            transaction_type=StockTransaction.TYPE_REVERSAL
        )
        self.assertTrue(rev_tx.exists())
        self.assertEqual(rev_tx.first().quantity_delta, +4)

    # 7. Role-Based Access Control to Inventory
    def test_inventory_rbac_protection(self):
        # Patients cannot access inventory dashboard
        self.client.force_login(self.patient_user)
        res_patient = self.client.get(reverse('inventory_dashboard'))
        self.assertEqual(res_patient.status_code, 403)

        # Patients cannot query templates
        res_tmpl = self.client.get(reverse('api_treatment_templates', args=['procedure']))
        self.assertEqual(res_tmpl.status_code, 403)

        # Staff can access inventory dashboard
        self.client.force_login(self.staff)
        res_staff = self.client.get(reverse('inventory_dashboard'))
        self.assertEqual(res_staff.status_code, 200)

        # Dentist can access inventory dashboard
        self.client.force_login(self.dentist)
        res_dentist = self.client.get(reverse('inventory_dashboard'))
        self.assertEqual(res_dentist.status_code, 200)

        # Admin can access inventory dashboard
        self.client.force_login(self.admin)
        res_admin = self.client.get(reverse('inventory_dashboard'))
        self.assertEqual(res_admin.status_code, 200)

    # 8. Staff / Admin Restock and Manual Adjustment
    def test_restock_delivery(self):
        self.client.force_login(self.staff)
        initial_stock = self.item_gloves.current_stock

        res = self.client.post(
            reverse('api_restock_adjust'),
            data={
                'item_id': self.item_gloves.id,
                'action_type': 'RESTOCK',
                'quantity': 100,
                'notes': 'Delivery PO #8892'
            },
            content_type='application/json'
        )
        self.assertEqual(res.status_code, 200)
        self.item_gloves.refresh_from_db()
        self.assertEqual(self.item_gloves.current_stock, initial_stock + 100)
