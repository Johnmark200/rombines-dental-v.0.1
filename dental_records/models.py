from django.conf import settings
from django.db import models


class DentalRecord(models.Model):
    TYPE_CONSULTATION = 'consultation'
    TYPE_PROCEDURE = 'procedure'
    TYPE_CLEANING = 'cleaning'
    TYPE_RESTORATION = 'restoration'
    TYPE_EMERGENCY = 'emergency'

    TYPE_CHOICES = (
        (TYPE_CONSULTATION, 'Clinical Consultation'),
        (TYPE_PROCEDURE, 'Dental Procedure'),
        (TYPE_CLEANING, 'Oral Prophylaxis / Cleaning'),
        (TYPE_RESTORATION, 'Restoration / Filling / Crown'),
        (TYPE_EMERGENCY, 'Emergency Dental Care'),
    )

    STATUS_COMPLETED = 'completed'
    STATUS_IN_PROGRESS = 'in_progress'
    STATUS_CANCELLED = 'cancelled'

    STATUS_CHOICES = (
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_IN_PROGRESS, 'In Progress'),
        (STATUS_CANCELLED, 'Cancelled'),
    )

    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='dental_records'
    )
    dentist = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='authored_dental_records'
    )
    appointment = models.ForeignKey(
        'appointments.Appointment',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='dental_records'
    )
    record_type = models.CharField(max_length=50, choices=TYPE_CHOICES, default=TYPE_CONSULTATION)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_COMPLETED)
    title = models.CharField(max_length=200)
    tooth_number = models.CharField(max_length=50, blank=True, default='')
    clinical_notes = models.TextField()
    treatment_plan = models.TextField(blank=True, default='')
    patient_viewable = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.title} - Patient: {self.patient.email} (Dr. {self.dentist.get_full_name() or self.dentist.username})"
