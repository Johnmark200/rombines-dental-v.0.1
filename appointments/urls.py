from django.urls import path
from . import views

urlpatterns = [
    path('', views.list_appointments, name='appointment_list'),
    path('create/', views.create_appointment, name='create_appointment'),
    path('<int:appointment_id>/status/', views.update_appointment_status, name='update_appointment_status'),
    path('<int:appointment_id>/verify/', views.verify_appointment, name='verify_appointment'),
    path('<int:appointment_id>/confirm/', views.confirm_appointment, name='confirm_appointment'),
    path('<int:appointment_id>/claim/', views.claim_appointment, name='claim_appointment'),
    path('scan-qr/', views.scan_qr, name='scan_qr'),
    path('search/', views.search_appointments, name='search_appointments'),
    path('queue/', views.queue_portal, name='queue_portal'),
    path('queue/today/', views.queue_today, name='queue_today'),
    path('video-calls/create/', views.create_video_call, name='create_video_call'),
    path('video-calls/', views.get_video_calls, name='get_video_calls'),
    path('api/pending-updates/', views.pending_updates, name='pending_updates'),
    path('api/patient-live-updates/', views.patient_live_updates, name='patient_live_updates'),
    path('api/dentist-live-updates/', views.dentist_live_updates, name='dentist_live_updates'),
    path('<int:appointment_id>/priority/', views.update_appointment_priority, name='update_appointment_priority'),
    path('video-calls/<int:call_id>/status/', views.update_video_call_status, name='update_video_call_status'),
    path('video-calls/<int:call_id>/state/', views.video_call_state, name='video_call_state'),
]
