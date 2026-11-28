from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User
from audit.models import log_activity
from config.security import revoke_user_sessions


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ('email', 'username', 'role', 'status', 'mfa_enabled', 'is_active', 'date_joined')
    list_filter = ('role', 'status', 'mfa_enabled', 'is_active')
    search_fields = ('email', 'username', 'first_name', 'last_name')
    ordering = ('-date_joined',)
    fieldsets = UserAdmin.fieldsets + (
        ('Clinic Role, Status & Security', {
            'fields': ('role', 'phone', 'status', 'mfa_enabled', 'must_change_password', 'terms_accepted_at', 'privacy_policy_version')
        }),
    )

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        # F-10 / F-20: Only full superadmins may modify role or superuser/staff privilege flags
        if not getattr(request.user, 'is_superadmin', False):
            for field in ('role', 'is_superuser', 'is_staff', 'groups', 'user_permissions'):
                if field not in readonly:
                    readonly.append(field)
        return readonly

    def save_model(self, request, obj, form, change):
        old_role = None
        old_status = None
        if change and obj.pk:
            prev = User.objects.filter(pk=obj.pk).only('role', 'status').first()
            if prev:
                old_role = prev.role
                old_status = prev.status
        super().save_model(request, obj, form, change)
        if change and (old_role != obj.role or old_status != obj.status):
            revoke_user_sessions(obj.pk)
            log_activity(
                'ADMIN_USER_PRIVILEGE_UPDATE',
                user=request.user,
                entity_type='User',
                entity_id=str(obj.pk),
                details=f"Django Admin updated {obj.email}: role {old_role}->{obj.role}, status {old_status}->{obj.status}",
                request=request,
            )
