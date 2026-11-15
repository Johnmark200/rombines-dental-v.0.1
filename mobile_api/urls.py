from django.urls import path

from . import views

urlpatterns = [
    path('auth/token/', views.token_login, name='mobile_token_login'),
    path('auth/register/', views.token_register, name='mobile_token_register'),
    path('auth/logout/', views.token_logout, name='mobile_token_logout'),
    path('auth/me/', views.me, name='mobile_me'),
    path('records/', views.my_records, name='mobile_my_records'),
]
