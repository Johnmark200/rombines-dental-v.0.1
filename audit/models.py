import hashlib
import logging
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models
from django.utils import timezone

audit_logger = logging.getLogger('rombines.audit')


class ImmutableAuditQuerySet(models.QuerySet):
    """
    Blocks bulk update() and delete() operations on AuditLog entries so that
    audit records remain strictly append-only (F-12).
    """

    def delete(self):
        raise PermissionDenied("AuditLog records are immutable and cannot be deleted.")

    def update(self, **kwargs):
        raise PermissionDenied("AuditLog records are immutable and cannot be modified.")


class AuditLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='audit_entries'
    )
    action = models.CharField(max_length=100, db_index=True)
    entity_type = models.CharField(max_length=100, blank=True, default='')
    entity_id = models.CharField(max_length=100, blank=True, default='')
    details = models.TextField(blank=True, default='')
    ip_address = models.CharField(max_length=50, blank=True, default='')
    previous_hash = models.CharField(max_length=64, blank=True, default='')
    record_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = ImmutableAuditQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at']

    def compute_hash(self, prev_hash: str, timestamp_iso: str) -> str:
        user_id_str = str(self.user_id or '')
        payload = (
            f"{prev_hash}|{user_id_str}|{self.action}|{self.entity_type}|"
            f"{self.entity_id}|{self.details}|{self.ip_address}|{timestamp_iso}"
        )
        return hashlib.sha256(payload.encode('utf-8')).hexdigest()

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionDenied("AuditLog entries are append-only and cannot be modified after creation.")
        if not self.created_at:
            self.created_at = timezone.now()
        last_entry = AuditLog.objects.order_by('-id').only('record_hash').first()
        self.previous_hash = (last_entry.record_hash if last_entry and last_entry.record_hash else 'GENESIS')
        ts_iso = self.created_at.isoformat() if self.created_at else ''
        self.record_hash = self.compute_hash(self.previous_hash, ts_iso)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("AuditLog entries are append-only and cannot be deleted.")

    def __str__(self):
        user_repr = self.user.email if self.user else "Anonymous/System"
        return f"[{self.created_at.strftime('%Y-%m-%d %H:%M:%S')}] {self.action} by {user_repr}"


def log_activity(
    action=None,
    user=None,
    entity_type='',
    entity_id='',
    details='',
    request=None,
    target_model='',
    target_id='',
):
    """
    Append an immutable, hash-chained audit entry to both the database and
    `logs/audit_events.log` (F-12, F-14).
    Supports both `(action, user=..., entity_type=..., entity_id=...)` and
    keyword `target_model`/`target_id` signatures.
    """
    from config.security import get_client_ip

    resolved_entity_type = entity_type or target_model or ''
    resolved_entity_id = str(entity_id or target_id or '')

    ip = ''
    if request is not None:
        ip = get_client_ip(request) or ''
        if user is None and hasattr(request, 'user') and getattr(request.user, 'is_authenticated', False):
            user = request.user

    safe_user = user if (user is not None and getattr(user, 'is_authenticated', False)) else None
    safe_details = str(details or '')[:2000]

    entry = AuditLog.objects.create(
        user=safe_user,
        action=str(action or 'SYSTEM_EVENT')[:100],
        entity_type=str(resolved_entity_type)[:100],
        entity_id=resolved_entity_id[:100],
        details=safe_details,
        ip_address=ip[:50],
    )

    try:
        actor_label = safe_user.email if safe_user else 'anonymous'
        audit_logger.info(
            "AUDIT action=%s actor=%s entity=%s:%s ip=%s hash=%s prev=%s details=%s",
            entry.action,
            actor_label,
            entry.entity_type,
            entry.entity_id,
            entry.ip_address,
            entry.record_hash[:16],
            entry.previous_hash[:16],
            safe_details,
        )
    except Exception:
        pass

    return entry


class NotificationLog(models.Model):
    """
    Centralized delivery monitoring log for outbound system email notifications.
    Note: 'Sent' indicates the SMTP server accepted the message for delivery;
    it does not guarantee final recipient inbox placement.
    """
    STATUS_PENDING = 'Pending'
    STATUS_PROCESSING = 'Processing'
    STATUS_SENT = 'Sent'
    STATUS_FAILED = 'Failed'

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_PROCESSING, 'Processing'),
        (STATUS_SENT, 'Sent (SMTP Accepted)'),
        (STATUS_FAILED, 'Failed'),
    ]

    recipient = models.CharField(max_length=255, db_index=True)
    notification_type = models.CharField(max_length=100, db_index=True)
    subject = models.CharField(max_length=255)
    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )
    failure_reason = models.TextField(blank=True, default='')
    dedup_key = models.CharField(max_length=191, blank=True, default='', db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.status}] {self.notification_type} -> {self.recipient} ({self.subject})"

