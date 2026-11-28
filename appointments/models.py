from django.conf import settings
from django.db import models


class Appointment(models.Model):
    STATUS_PENDING = 'PENDING'
    STATUS_VERIFIED = 'VERIFIED'
    STATUS_CONFIRMED = 'CONFIRMED'
    STATUS_CALLED = 'CALLED'
    STATUS_SERVING = 'SERVING'
    STATUS_COMPLETED = 'COMPLETED'
    STATUS_CANCELLED = 'CANCELLED'
    STATUS_REJECTED = 'REJECTED'
    STATUS_NO_SHOW = 'NO_SHOW'

    STATUS_CHOICES = (
        (STATUS_PENDING, 'Pending'),
        (STATUS_VERIFIED, 'Verified'),
        (STATUS_CONFIRMED, 'Confirmed'),
        (STATUS_CALLED, 'Called'),
        (STATUS_SERVING, 'Being Catered'),
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_CANCELLED, 'Cancelled'),
        (STATUS_REJECTED, 'Rejected'),
        (STATUS_NO_SHOW, 'No Show'),
    )

    PRIORITY_URGENT = 'URGENT'
    PRIORITY_HIGH = 'HIGH'
    PRIORITY_NORMAL = 'NORMAL'
    PRIORITY_LOW = 'LOW'

    PRIORITY_CHOICES = (
        (PRIORITY_URGENT, 'Urgent / Emergency'),
        (PRIORITY_HIGH, 'High Priority'),
        (PRIORITY_NORMAL, 'Normal Priority'),
        (PRIORITY_LOW, 'Low Priority'),
    )

    appointment_ref = models.CharField(max_length=20, unique=True, db_index=True)
    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='patient_appointments'
    )
    dentist = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='dentist_appointments'
    )
    service = models.CharField(max_length=150)
    preferred_date = models.DateField()
    preferred_time = models.CharField(max_length=100, default='Morning (9:00 AM - 12:00 PM)')
    
    qr_token = models.CharField(max_length=100, unique=True, null=True, blank=True)
    queue_number = models.IntegerField(null=True, blank=True)
    queue_date = models.DateField(null=True, blank=True, db_index=True)
    
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verified_appointments'
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='confirmed_appointments'
    )
    called_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='called_appointments'
    )
    served_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='served_appointments'
    )
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='completed_appointments'
    )
    
    verification_timestamp = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    queue_assigned_at = models.DateTimeField(null=True, blank=True)
    called_at = models.DateTimeField(null=True, blank=True)
    served_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default=PRIORITY_NORMAL, db_index=True)
    notes = models.TextField(blank=True, default='')
    cancellation_reason = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-preferred_date', '-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['queue_date', 'queue_number'],
                condition=models.Q(queue_number__isnull=False, queue_date__isnull=False),
                name='unique_daily_queue_number',
            )
        ]

    @staticmethod
    def format_queue_number(num) -> str:
        """
        Standardize queue number formatting across the entire system:
        Always uses 'Number XX' (two digits, no '#' symbol).
        """
        if not num:
            return ''
        try:
            return f"Number {int(num):02d}"
        except (ValueError, TypeError):
            return f"Number {num}"

    @property
    def queue_display(self) -> str:
        return self.format_queue_number(self.queue_number)

    def __str__(self):
        return f"{self.appointment_ref} - {self.patient.email} ({self.get_status_display()})"

class VideoCallRequest(models.Model):
    STATUS_WAITING = 'waiting'
    STATUS_IN_PROGRESS = 'in_progress'
    STATUS_ENDED = 'ended'
    
    STATUS_CHOICES = (
        (STATUS_WAITING, 'Waiting'),
        (STATUS_IN_PROGRESS, 'In Progress'),
        (STATUS_ENDED, 'Ended'),
    )

    patient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='video_call_requests')
    room_name = models.CharField(max_length=100, unique=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_WAITING)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.patient.email} - {self.room_name} ({self.status})"
