from django.urls import path
from . import views

urlpatterns = [
    path('', views.list_patients, name='patient_list'),
    path('profile/', views.patient_profile_view, name='patient_profile'),
    path('privacy/export/', views.api_patient_data_export, name='api_patient_data_export'),
    path('privacy/request/', views.api_submit_privacy_request, name='api_submit_privacy_request'),
    path('<int:patient_id>/', views.patient_profile_view, name='patient_profile_detail'),
    path('<str:patient_id>/', views.patient_profile_view, name='patient_profile_detail_str'),
    path('<int:patient_id>/api/', views.patient_detail_api, name='patient_detail_api'),
    path('<str:patient_id>/api/', views.patient_detail_api, name='patient_detail_api_str'),
]
