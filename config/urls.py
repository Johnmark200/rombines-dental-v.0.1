from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from . import views
from accounts.views import login_view, signup_view
from dashboard.views import dashboard_dispatch
from appointments.views import queue_portal

admin_url_prefix = getattr(settings, 'DJANGO_ADMIN_URL', 'django-admin/').lstrip('/')
if not admin_url_prefix.endswith('/'):
    admin_url_prefix += '/'

urlpatterns = [
    path(admin_url_prefix, admin.site.urls),

    # Public Landing Page & Content Pages
    path('', views.home_view, name='home'),
    path('about/', views.about_view, name='about'),
    path('contact/', views.contact_view, name='contact'),
    path('privacy/', views.privacy_view, name='privacy'),
    path('terms/', views.terms_view, name='terms'),

    # Public Clinic Availability & Contact APIs
    path('api/clinic/availability/', views.api_clinic_availability, name='api_clinic_availability'),
    path('api/contact/phone-check/', views.api_check_phone_availability, name='api_contact_phone_check'),
    path('api/contact/phone-initiate/', views.api_initiate_phone_contact, name='api_contact_phone_initiate'),
    path('api/contact/send-email/', views.api_send_contact_email, name='api_contact_send_email'),

    # Administrator SMTP Diagnostics & Live Connection Testing APIs
    path('api/admin/smtp-status/', views.api_admin_smtp_status, name='api_admin_smtp_status'),
    path('api/admin/smtp-test/', views.api_admin_smtp_test, name='api_admin_smtp_test'),

    # Legacy HTML mappings to preserve frontend JS logic
    path('index.html', views.home_view),
    path('about.html', views.about_view),
    path('contact.html', views.contact_view),
    path('privacy.html', views.privacy_view),
    path('terms.html', views.terms_view),
    path('signin.html', login_view),
    path('signup.html', signup_view),
    path('dashboard.html', dashboard_dispatch),
    path('queue/', queue_portal, name='queue'),

    # Modular RBAC Apps
    path('accounts/', include('accounts.urls')),
    path('dashboard/', include('dashboard.urls')),
    path('appointments/', include('appointments.urls')),
    path('dental-records/', include('dental_records.urls')),
    path('patients/', include('patients.urls')),
    path('audit/', include('audit.urls')),
    path('inventory/', include('inventory.urls')),
    path('superadmin/', include('superadmin.urls')),
    path('feedback/', include('feedback.urls')),
    path('api/v1/', include('mobile_api.urls')),

    # Public Landing Page Published Images & Active Homepage Video (read-only, published-only)
    path('api/public/homepage-video/', views.api_public_homepage_video, name='api_public_homepage_video'),
    path('public-site/video/active/', views.serve_public_homepage_video, name='serve_public_homepage_video'),
    path('public-site/images/<str:slot_key>/', views.serve_public_site_image, name='serve_public_site_image'),

    # Protected media serving (requires authentication + nosniff + restrictive CSP — F-15, F-30)
    path('media/<path:path>', views.serve_protected_media, name='serve_protected_media'),
]


