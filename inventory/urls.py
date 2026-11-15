from django.urls import path
from . import views

urlpatterns = [
    path('', views.inventory_dashboard, name='inventory_dashboard'),
    path('api/templates/<str:record_type>/', views.api_get_treatment_templates, name='api_treatment_templates'),
    path('api/search/', views.api_search_supplies, name='api_search_supplies'),
    path('api/restock/', views.api_restock_adjust, name='api_restock_adjust'),
]
