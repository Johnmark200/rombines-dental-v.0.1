from django.urls import path
from . import views, reports
from appointments.views import queue_portal
from accounts.views import portal_settings_view

urlpatterns = [
    path('', views.dashboard_dispatch, name='dashboard_dispatch'),
    path('admin/', views.admin_dashboard, name='admin_dashboard'),
    path('dentist/', views.dentist_dashboard, name='dentist_dashboard'),
    path('dentist/toggle-duty/', views.toggle_dentist_duty_status, name='toggle_dentist_duty_status'),
    path('staff/', views.staff_dashboard, name='staff_dashboard'),
    path('staff/reports/weekly/', reports.weekly_report_pdf, name='weekly_report_pdf'),
    path('staff/reports/patient-records/', reports.patient_records_pdf, name='patient_records_pdf'),
    path('patient/', views.patient_dashboard, name='patient_dashboard'),
    path('queue/', queue_portal, name='dashboard_queue_portal'),
    path('settings/', portal_settings_view, name='dashboard_settings'),
]

