from django.urls import path
from . import views

urlpatterns = [
    path('', views.list_records, name='record_list'),
    path('<int:record_id>/', views.view_record_detail, name='record_detail'),
    path('<int:record_id>/update/', views.update_record, name='update_record'),
    path('<int:record_id>/cancel/', views.cancel_record, name='cancel_record'),
    path('create/', views.create_record, name='create_record'),
]
