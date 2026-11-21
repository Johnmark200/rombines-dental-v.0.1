from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.db.models import Q


class Feedback(models.Model):
    SOURCE_PUBLIC = 'public_website'
    SOURCE_APPLICATION = 'application'
    SOURCE_PATIENT_PORTAL = 'patient_portal'

    SOURCE_CHOICES = [
        (SOURCE_PUBLIC, 'Public Website'),
        (SOURCE_APPLICATION, 'Main Application'),
        (SOURCE_PATIENT_PORTAL, 'Patient Portal'),
    ]

    STATUS_NEW = 'new'
    STATUS_REVIEWED = 'reviewed'
    STATUS_RESOLVED = 'resolved'
    STATUS_ARCHIVED = 'archived'

    STATUS_CHOICES = [
        (STATUS_NEW, 'New'),
        (STATUS_REVIEWED, 'Reviewed'),
        (STATUS_RESOLVED, 'Resolved'),
        (STATUS_ARCHIVED, 'Archived'),
    ]

    PUBLIC_CATEGORIES = [
        'Website Design and Appearance',
        'Website Navigation',
        'Appointment Request Process',
        'Information and Content',
        'Website Performance',
        'General Suggestions',
        'Other',
    ]

    APPLICATION_CATEGORIES = [
        'Overall Application Experience',
        'Ease of Use',
        'Navigation and Accessibility',
        'Application Performance',
        'Features and Functionality',
        'Other',
    ]

    PATIENT_CATEGORIES = [
        'Dental Services',
        'Dentist and Staff',
        'Appointment Scheduling',
        'Waiting Time and Queue Management',
        'Clinic Environment and Cleanliness',
        'Patient Portal Experience',
        'Overall Patient Experience',
        'Other',
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='feedback_submissions',
        help_text='Authenticated user account (nullable for public website visitors).',
    )
    source = models.CharField(
        max_length=32,
        choices=SOURCE_CHOICES,
        db_index=True,
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        db_index=True,
    )
    category = models.CharField(
        max_length=100,
        db_index=True,
    )
    comments = models.TextField(blank=True, default='')
    suggestions = models.TextField(blank=True, default='')
    would_recommend = models.BooleanField(null=True, blank=True)
    sub_ratings = models.JSONField(default=dict, blank=True)

    # Optional visitor info (public website only)
    visitor_name = models.CharField(max_length=120, blank=True, default='')
    visitor_email = models.EmailField(blank=True, default='')

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_NEW,
        db_index=True,
    )
    admin_response = models.TextField(blank=True, default='')
    responded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='feedback_responses',
    )
    ip_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)

    submission_date = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-submission_date']
        indexes = [
            models.Index(fields=['source', 'status'], name='fb_source_status_idx'),
            models.Index(fields=['rating', 'submission_date'], name='fb_rating_date_idx'),
            models.Index(fields=['user', 'source', 'submission_date'], name='fb_user_src_date_idx'),
        ]
        constraints = [
            models.CheckConstraint(
                check=Q(rating__gte=1, rating__lte=5),
                name='feedback_rating_between_1_and_5',
            ),
        ]

    def __str__(self):
        return f"[{self.get_source_display()}] {self.rating}★ - {self.category}"

    @property
    def user_type_label(self):
        if self.user:
            return self.user.get_role_display()
        return 'Public Visitor'

    @classmethod
    def valid_categories_for_source(cls, source):
        if source == cls.SOURCE_PUBLIC:
            return cls.PUBLIC_CATEGORIES
        if source == cls.SOURCE_APPLICATION:
            return cls.APPLICATION_CATEGORIES
        if source == cls.SOURCE_PATIENT_PORTAL:
            return cls.PATIENT_CATEGORIES
        return []


class FeedbackSettings(models.Model):
    """
    Singleton configuration model allowing administrators to toggle
    each feedback interface and configure cooldown periods.
    """
    public_enabled = models.BooleanField(default=True)
    public_cooldown_hours = models.PositiveIntegerField(
        default=168,
        validators=[MinValueValidator(1), MaxValueValidator(8760)],
    )

    app_enabled = models.BooleanField(default=True)
    app_cooldown_hours = models.PositiveIntegerField(
        default=336,
        validators=[MinValueValidator(1), MaxValueValidator(8760)],
    )
    app_delay_seconds = models.PositiveIntegerField(
        default=12,
        validators=[MinValueValidator(2), MaxValueValidator(600)],
    )

    patient_enabled = models.BooleanField(default=True)
    patient_cooldown_hours = models.PositiveIntegerField(
        default=168,
        validators=[MinValueValidator(1), MaxValueValidator(8760)],
    )
    patient_delay_seconds = models.PositiveIntegerField(
        default=10,
        validators=[MinValueValidator(2), MaxValueValidator(600)],
    )

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='feedback_settings_updates',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Feedback Settings'
        verbose_name_plural = 'Feedback Settings'

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
