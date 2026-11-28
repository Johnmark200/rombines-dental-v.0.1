from django.shortcuts import render
from accounts.decorators import admin_required
from .models import AuditLog


@admin_required
def audit_logs_view(request):
    logs = AuditLog.objects.select_related('user').all().order_by('-created_at')[:100]
    return render(request, 'audit/logs.html', {'logs': logs})
