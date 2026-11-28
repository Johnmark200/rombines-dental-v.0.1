from django.conf import settings
from django.db import models


class PatientProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='patient_profile'
    )
    patient_id = models.CharField(max_length=30, unique=True, db_index=True)
    date_of_birth = models.DateField(null=True, blank=True)
    medical_history = models.TextField(blank=True, default='')
    allergies = models.TextField(blank=True, default='')
    emergency_contact_name = models.CharField(max_length=150, blank=True, default='')
    emergency_contact_phone = models.CharField(max_length=50, blank=True, default='')
    address = models.TextField(blank=True, default='')

    # F-22: RA 10173 (Data Privacy Act of 2012) Consent, Retention & Anonymization
    consent_recorded_at = models.DateTimeField(null=True, blank=True)
    privacy_policy_version = models.CharField(max_length=32, blank=True, default='2026.11')
    is_anonymized = models.BooleanField(default=False)
    retention_until = models.DateField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.patient_id} - {self.user.get_full_name() or self.user.email}"


class DataSubjectRequest(models.Model):
    """
    Records patient data-privacy rights requests under Philippine RA 10173 (F-22):
    Access/Export, Correction/Rectification, or Erasure/Blocking.
    """
    TYPE_ACCESS = 'ACCESS'
    TYPE_CORRECTION = 'CORRECTION'
    TYPE_ERASURE = 'ERASURE'

    TYPE_CHOICES = (
        (TYPE_ACCESS, 'Data Access & Portability Request'),
        (TYPE_CORRECTION, 'Data Rectification / Correction Request'),
        (TYPE_ERASURE, 'Account & Data Erasure / Anonymization Request'),
    )

    STATUS_PENDING = 'PENDING'
    STATUS_APPROVED = 'APPROVED'
    STATUS_COMPLETED = 'COMPLETED'
    STATUS_REJECTED = 'REJECTED'

    STATUS_CHOICES = (
        (STATUS_PENDING, 'Pending DPO Review'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_REJECTED, 'Rejected (Legal/Clinical Retention Hold)'),
    )

    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='data_subject_requests',
    )
    request_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    details = models.TextField(blank=True, default='')
    resolution_notes = models.TextField(blank=True, default='')
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='handled_privacy_requests',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.get_request_type_display()} - {self.patient.email} ({self.status})"
