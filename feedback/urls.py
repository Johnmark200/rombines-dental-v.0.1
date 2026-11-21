from django.urls import path
from . import views

urlpatterns = [
    # Admin Feedback Management Dashboard
    path('admin/', views.admin_feedback_dashboard, name='admin_feedback_dashboard'),

    # Public / Session Feedback APIs
    path('api/config/', views.api_feedback_config, name='api_feedback_config'),
    path('api/submit/', views.api_submit_feedback, name='api_feedback_submit'),

    # Admin-Only Feedback Management APIs
    path('api/admin/stats/', views.api_admin_feedback_stats, name='api_admin_feedback_stats'),
    path('api/admin/list/', views.api_admin_feedback_list, name='api_admin_feedback_list'),
    path('api/admin/export/', views.api_admin_feedback_export, name='api_admin_feedback_export'),
    path('api/admin/settings/', views.api_admin_feedback_settings, name='api_admin_feedback_settings'),
    path('api/admin/<int:feedback_id>/', views.api_admin_feedback_detail, name='api_admin_feedback_detail'),
    path('api/admin/<int:feedback_id>/update/', views.api_admin_feedback_update, name='api_admin_feedback_update'),
]
