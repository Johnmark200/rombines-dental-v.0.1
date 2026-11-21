from django.contrib import admin
from .models import Feedback, FeedbackSettings


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ('id', 'source', 'rating', 'category', 'user_type_label', 'status', 'submission_date')
    list_filter = ('source', 'rating', 'status', 'submission_date')
    search_fields = ('category', 'comments', 'suggestions', 'visitor_name', 'visitor_email', 'user__username', 'user__email')
    readonly_fields = ('submission_date', 'updated_at', 'ip_hash')
    ordering = ('-submission_date',)


@admin.register(FeedbackSettings)
class FeedbackSettingsAdmin(admin.ModelAdmin):
    list_display = ('public_enabled', 'app_enabled', 'patient_enabled', 'updated_at', 'updated_by')
