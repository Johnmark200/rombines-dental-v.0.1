from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('signup/', views.signup_view, name='signup'),
    path('manage/', views.manage_users_view, name='manage_users'),
    path('api/users/create/', views.api_create_user, name='api_create_user'),
    path('api/users/<int:user_id>/toggle/', views.api_toggle_user_status, name='api_toggle_user_status'),
    path('api/users/<int:user_id>/role/', views.api_change_user_role, name='api_change_user_role'),
    path('api/walkthrough-status/', views.api_walkthrough_status, name='api_walkthrough_status'),
    path('api/walkthrough-status/get/', views.api_get_walkthrough_status, name='api_get_walkthrough_status'),

    # Personalization & Appearance Settings Routes
    path('settings/', views.portal_settings_view, name='portal_settings'),
    path('api/settings/', views.api_save_personalization, name='api_save_personalization'),
    path('api/avatar/', views.api_upload_avatar, name='api_upload_avatar'),
    path('api/settings/reset/', views.api_reset_personalization, name='api_reset_personalization'),

    # Password Recovery and Reset Routes
    path('api/password-reset/', views.api_password_reset, name='api_password_reset'),
    path('password-reset/', auth_views.PasswordResetView.as_view(
        form_class=views.CentralizedPasswordResetForm,
        template_name='accounts/password_reset.html',
        email_template_name='accounts/password_reset_email.html',
        subject_template_name='accounts/password_reset_subject.txt',
        success_url='/accounts/password-reset/done/'
    ), name='password_reset'),
    path('password-reset/done/', auth_views.PasswordResetDoneView.as_view(
        template_name='accounts/password_reset_done.html'
    ), name='password_reset_done'),
    path('password-reset-confirm/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='accounts/password_reset_confirm.html',
        success_url='/accounts/password-reset-complete/'
    ), name='password_reset_confirm'),
    path('password-reset-complete/', auth_views.PasswordResetCompleteView.as_view(
        template_name='accounts/password_reset_complete.html'
    ), name='password_reset_complete'),
]
