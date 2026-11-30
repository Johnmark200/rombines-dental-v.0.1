from django.conf import settings
from django.db import models


class PublicSiteImage(models.Model):
    """
    Stores admin-managed public landing page images (Dentist Animation Banner
    and About the Clinic / Clinic Cards) with a draft-preview-before-publish workflow.
    """

    SLOT_HERO_BANNER = "hero_banner"
    SLOT_ABOUT_MAIN = "about_main"
    SLOT_CLINIC_CARD_1 = "clinic_card_1"
    SLOT_CLINIC_CARD_2 = "clinic_card_2"
    SLOT_CLINIC_CARD_3 = "clinic_card_3"

    SLOT_CHOICES = [
        (SLOT_HERO_BANNER, "Dentist Animation Banner"),
        (SLOT_ABOUT_MAIN, "About the Clinic — Main Feature Image"),
        (SLOT_CLINIC_CARD_1, "About / Clinic Card 1 (New Patient Guide)"),
        (SLOT_CLINIC_CARD_2, "About / Clinic Card 2 (Dental Care & Prevention)"),
        (SLOT_CLINIC_CARD_3, "About / Clinic Card 3 (Insurance & Payment)"),
    ]

    DEFAULT_SPECS = {
        SLOT_HERO_BANNER: {
            "title": "Dentist Animation Banner",
            "alt_text": "Dentist consulting patient sitting comfortably in modern clinic chair",
            "fallback_url": "https://images.pexels.com/photos/3845983/pexels-photo-3845983.jpeg?auto=compress&cs=tinysrgb&w=1280",
        },
        SLOT_ABOUT_MAIN: {
            "title": "About the Clinic — Main Feature Image",
            "alt_text": "Bright, healthy smile showcasing confident oral health care",
            "fallback_url": "https://images.pexels.com/photos/3762453/pexels-photo-3762453.jpeg?auto=compress&cs=tinysrgb&w=800",
        },
        SLOT_CLINIC_CARD_1: {
            "title": "Clinic Card 1 — New Patient & Checkup Guide",
            "alt_text": "New Patient & Checkup Guide",
            "fallback_url": "https://images.unsplash.com/photo-1588776814546-1ffcf47267a5?auto=format&fit=crop&w=600&q=80",
        },
        SLOT_CLINIC_CARD_2: {
            "title": "Clinic Card 2 — Dental Care & Prevention",
            "alt_text": "Dental Care & Prevention",
            "fallback_url": "https://images.unsplash.com/photo-1606811841689-23dfddce3e95?auto=format&fit=crop&w=600&q=80",
        },
        SLOT_CLINIC_CARD_3: {
            "title": "Clinic Card 3 — Insurance & Payment Options",
            "alt_text": "Insurance & Payment Options",
            "fallback_url": "https://images.unsplash.com/photo-1598256989800-fe5f95da9787?auto=format&fit=crop&w=600&q=80",
        },
    }

    slot_key = models.CharField(max_length=40, unique=True, choices=SLOT_CHOICES)
    title = models.CharField(max_length=120)
    alt_text = models.CharField(max_length=255, blank=True, default="")
    published_image_path = models.CharField(max_length=500, blank=True, default="")
    previous_image_path = models.CharField(max_length=500, blank=True, default="")
    draft_image_path = models.CharField(max_length=500, blank=True, default="")
    draft_alt_text = models.CharField(max_length=255, blank=True, default="")
    fallback_url = models.URLField(max_length=500, blank=True, default="")
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    published_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.title} ({self.slot_key})"


class HomepageVideo(models.Model):
    """
    Stores admin-managed public homepage hero background videos with full
    upload history, active publishing state, enable/disable toggle, and rollback support.
    """

    title = models.CharField(max_length=150)
    file_path = models.CharField(max_length=500)
    original_filename = models.CharField(max_length=255)
    file_size = models.BigIntegerField(default=0)
    video_format = models.CharField(max_length=20, default="MP4")
    mime_type = models.CharField(max_length=60, default="video/mp4")

    is_active = models.BooleanField(default=False, db_index=True)
    is_enabled = models.BooleanField(default=True)

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="uploaded_homepage_videos",
    )
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="published_homepage_videos",
    )
    previous_video = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="replacements",
    )

    uploaded_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_active", "-published_at", "-uploaded_at"]

    def __str__(self):
        status = "ACTIVE" if self.is_active else "ARCHIVED"
        return f"{self.title} ({self.video_format}, {status})"


class ClinicWeeklySchedule(models.Model):
    """
    Centralized weekly clinic operating hours (0=Monday .. 6=Sunday) in Asia/Manila timezone.
    Single source of truth for both Public Website and Mobile Application phone-call availability.
    """

    DAY_CHOICES = [
        (0, "Monday"),
        (1, "Tuesday"),
        (2, "Wednesday"),
        (3, "Thursday"),
        (4, "Friday"),
        (5, "Saturday"),
        (6, "Sunday"),
    ]

    day_of_week = models.IntegerField(unique=True, choices=DAY_CHOICES)
    is_open = models.BooleanField(default=True)
    open_time = models.TimeField(default="08:00")
    close_time = models.TimeField(default="17:00")
    break_start = models.TimeField(null=True, blank=True)
    break_end = models.TimeField(null=True, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["day_of_week"]

    def __str__(self):
        day_name = dict(self.DAY_CHOICES).get(self.day_of_week, str(self.day_of_week))
        if not self.is_open:
            return f"{day_name}: Closed"
        return f"{day_name}: {self.open_time.strftime('%H:%M')}–{self.close_time.strftime('%H:%M')}"


class ClinicScheduleException(models.Model):
    """
    Date-specific overrides: official holidays, temporary closures, or special operating hours.
    Overrides ClinicWeeklySchedule for the specified date in Asia/Manila timezone.
    """

    TYPE_HOLIDAY = "holiday"
    TYPE_CLOSURE = "closure"
    TYPE_SPECIAL_HOURS = "special_hours"

    TYPE_CHOICES = [
        (TYPE_HOLIDAY, "Holiday"),
        (TYPE_CLOSURE, "Temporary Closure"),
        (TYPE_SPECIAL_HOURS, "Special Operating Hours"),
    ]

    date = models.DateField(unique=True, db_index=True)
    exception_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_HOLIDAY)
    label = models.CharField(max_length=120)
    is_closed = models.BooleanField(default=True)
    open_time = models.TimeField(null=True, blank=True)
    close_time = models.TimeField(null=True, blank=True)
    break_start = models.TimeField(null=True, blank=True)
    break_end = models.TimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.date} — {self.label} ({self.get_exception_type_display()})"


