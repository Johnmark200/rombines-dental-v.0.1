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
