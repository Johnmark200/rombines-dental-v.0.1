from django.contrib import admin
from .models import PatientProfile

@admin.register(PatientProfile)
class PatientProfileAdmin(admin.ModelAdmin):
    list_display = ('patient_id', 'user', 'date_of_birth', 'emergency_contact_name', 'created_at')
    search_fields = ('patient_id', 'user__email', 'user__first_name', 'user__last_name')
