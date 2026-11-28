from django.contrib import admin
from .models import Appointment

@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ('appointment_ref', 'patient', 'dentist', 'service', 'preferred_date', 'status', 'created_at')
    list_filter = ('status', 'preferred_date', 'service')
    search_fields = ('appointment_ref', 'patient__email', 'patient__first_name', 'patient__last_name')
