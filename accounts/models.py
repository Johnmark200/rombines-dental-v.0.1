from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    ROLE_SUPERADMIN = 'superadmin'
    ROLE_ADMIN = 'admin'
    ROLE_DENTIST = 'dentist'
    ROLE_STAFF = 'staff'
    ROLE_PATIENT = 'patient'

    ROLE_CHOICES = (
        (ROLE_SUPERADMIN, 'Superadmin'),
        (ROLE_ADMIN, 'Admin'),
        (ROLE_DENTIST, 'Dentist'),
        (ROLE_STAFF, 'Staff / Secretary'),
        (ROLE_PATIENT, 'Patient'),
    )

    STATUS_ACTIVE = 'active'
    STATUS_DEACTIVATED = 'deactivated'

    STATUS_CHOICES = (
        (STATUS_ACTIVE, 'Active'),
        (STATUS_DEACTIVATED, 'Deactivated'),
    )

    email = models.EmailField(unique=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_PATIENT)
    phone = models.CharField(max_length=50, blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    is_on_duty = models.BooleanField(default=True, help_text="Duty status for dentists (On Duty vs Off Duty)")
    duty_updated_at = models.DateTimeField(null=True, blank=True)

    # Personalization & Profile Customization
    avatar = models.ImageField(upload_to='avatars/', null=True, blank=True)
    theme = models.CharField(max_length=30, default='default')
    font_size = models.IntegerField(default=16)
    font_family = models.CharField(max_length=50, default='system')
    is_bold = models.BooleanField(default=False)
    is_italic = models.BooleanField(default=False)
    custom_accent = models.CharField(max_length=25, default='', blank=True)
    notification_preferences = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username']

    @property
    def avatar_url(self):
        if self.avatar:
            try:
                return self.avatar.url
            except Exception:
                return ''
        return ''

    def get_notification_pref(self, key, default=True):
        if not isinstance(self.notification_preferences, dict):
            return default
        return self.notification_preferences.get(key, default)

    def __str__(self):
        return f"{self.get_full_name() or self.username} ({self.get_role_display()})"

    @property
    def is_superadmin(self):
        return self.role == self.ROLE_SUPERADMIN or self.is_superuser

    @property
    def is_admin(self):
        return self.role == self.ROLE_ADMIN

    @property
    def is_dentist(self):
        return self.role == self.ROLE_DENTIST

    @property
    def is_staff_member(self):
        return self.role == self.ROLE_STAFF

    @property
    def is_patient(self):
        return self.role == self.ROLE_PATIENT

    @property
    def is_account_active(self):
        return self.status == self.STATUS_ACTIVE and self.is_active
