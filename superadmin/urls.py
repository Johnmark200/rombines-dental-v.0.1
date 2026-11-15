from django.urls import path
from . import views

urlpatterns = [
    path('', views.superadmin_dashboard, name='superadmin_dashboard'),
    path('dashboard/', views.superadmin_dashboard, name='superadmin_dashboard_alt'),
    path('login/', views.superadmin_login_view, name='superadmin_login'),
    path('logout/', views.superadmin_logout_view, name='superadmin_logout'),

    # Staff Management
    path('staff/', views.superadmin_staff_view, name='superadmin_staff'),
    path('staff/create/', views.superadmin_create_staff, name='superadmin_create_staff'),
    path('staff/<int:user_id>/toggle-status/', views.superadmin_toggle_staff_status, name='superadmin_toggle_staff_status'),
    path('staff/<int:user_id>/update/', views.superadmin_update_staff, name='superadmin_update_staff'),

    # Dentist Management
    path('dentists/', views.superadmin_dentists_view, name='superadmin_dentists'),
    path('dentists/create/', views.superadmin_create_dentist, name='superadmin_create_dentist'),
    path('dentists/<int:user_id>/toggle-duty/', views.superadmin_toggle_dentist_duty, name='superadmin_toggle_dentist_duty'),
    path('dentists/<int:user_id>/toggle-status/', views.superadmin_toggle_dentist_status, name='superadmin_toggle_dentist_status'),
    path('dentists/<int:user_id>/update/', views.superadmin_update_dentist, name='superadmin_update_dentist'),

    # Task Management
    path('tasks/', views.superadmin_tasks_view, name='superadmin_tasks'),
    path('tasks/create/', views.superadmin_create_task, name='superadmin_create_task'),
    path('tasks/<int:task_id>/update-status/', views.superadmin_update_task_status, name='superadmin_update_task_status'),

    # Clinic Operations & Monitoring
    path('appointments/', views.superadmin_appointments_view, name='superadmin_appointments'),
    path('inventory/', views.superadmin_inventory_view, name='superadmin_inventory'),
    path('audit/', views.superadmin_audit_view, name='superadmin_audit'),
    path('settings/', views.superadmin_settings_view, name='superadmin_settings'),
]
