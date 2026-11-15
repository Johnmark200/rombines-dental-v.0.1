from django.contrib import admin
from .models import AuditLog, NotificationLog

@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'action', 'user', 'entity_type', 'entity_id', 'ip_address')
    list_filter = ('action', 'entity_type')
    search_fields = ('action', 'details', 'user__email', 'entity_id')
    readonly_fields = ('user', 'action', 'entity_type', 'entity_id', 'details', 'ip_address', 'created_at')


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'status', 'notification_type', 'recipient', 'subject', 'sent_at')
    list_filter = ('status', 'notification_type')
    search_fields = ('recipient', 'subject', 'notification_type', 'failure_reason')
    readonly_fields = (
        'recipient', 'notification_type', 'subject', 'status',
        'failure_reason', 'dedup_key', 'created_at', 'sent_at'
    )

