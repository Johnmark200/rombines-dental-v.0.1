from django.contrib import admin
from .models import DentalRecord

@admin.register(DentalRecord)
class DentalRecordAdmin(admin.ModelAdmin):
    list_display = ('title', 'patient', 'dentist', 'record_type', 'tooth_number', 'patient_viewable', 'created_at')
    list_filter = ('record_type', 'patient_viewable', 'created_at')
    search_fields = ('title', 'clinical_notes', 'patient__email', 'dentist__email')
