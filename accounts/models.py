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
    STATUS_PENDING_VERIFICATION = 'pending_verification'
    STATUS_DEACTIVATED = 'deactivated'

    STATUS_CHOICES = (
        (STATUS_ACTIVE, 'Active'),
        (STATUS_PENDING_VERIFICATION, 'Pending Email Verification'),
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

    # Security, Multi-Factor Authentication, Email Verification & Consent Governance (F-08, F-10, F-22)
    mfa_enabled = models.BooleanField(default=False, help_text="Whether TOTP Multi-Factor Authentication is enabled for this account.")
    mfa_secret = models.CharField(max_length=64, blank=True, default='', help_text="Base32 RFC 6238 TOTP secret.")
    must_change_password = models.BooleanField(default=False, help_text="Requires user to set a new password upon next sign-in.")
    email_verified = models.BooleanField(default=True, help_text="Whether the user has verified ownership of their email address.")
    email_verified_at = models.DateTimeField(null=True, blank=True)
    email_verification_token_hash = models.CharField(max_length=64, blank=True, default='', help_text="SHA-256 hash of active email verification token (never plaintext).")
    email_verification_sent_at = models.DateTimeField(null=True, blank=True)
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    privacy_policy_version = models.CharField(max_length=32, blank=True, default='')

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
