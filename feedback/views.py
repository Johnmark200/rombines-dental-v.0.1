import csv
import hashlib
import json
import re
from datetime import timedelta

from django.core.cache import cache
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db.models import Avg, Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.html import strip_tags
from django.views.decorators.http import require_GET, require_POST

from accounts.decorators import admin_required
from audit.models import log_activity
from .models import Feedback, FeedbackSettings


MAX_COMMENT_LEN = 2000
MAX_SUGGESTION_LEN = 1500
MAX_RESPONSE_LEN = 2000
MAX_NAME_LEN = 120

RATE_LIMIT_MAX_REQUESTS = 5
RATE_LIMIT_WINDOW_SECONDS = 600  # 10 minutes
DUPLICATE_WINDOW_MINUTES = 10

_SENSITIVE_PATTERN = re.compile(
    r'(password\s*[:=]\s*\S+|bearer\s+[A-Za-z0-9\-._~+/]+=*|sk_[a-zA-Z0-9]{16,})',
    re.IGNORECASE,
)


def _get_client_ip_hash(request):
    xff = request.META.get('HTTP_X_FORWARDED_FOR', '')
    ip = xff.split(',')[0].strip() if xff else (request.META.get('REMOTE_ADDR') or 'unknown')
    return hashlib.sha256(ip.encode('utf-8')).hexdigest()


def _sanitize_text(value, max_len):
    if value is None:
        return ''
    text = strip_tags(str(value)).strip()
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
    return text[:max_len]


def _csv_safe(value):
    s = str(value or '')
    if s and s[0] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + s
    return s


def _is_admin_user(user):
    if not user or not user.is_authenticated:
        return False
    if not user.is_active or getattr(user, 'status', 'active') == 'deactivated':
        return False
    return user.role in ('admin', 'superadmin') or user.is_superuser


def _admin_api_guard(request):
    if not _is_admin_user(request.user):
        return JsonResponse(
            {'status': 'error', 'message': 'Administrator authorization required.'},
            status=403,
        )
    return None


def compute_feedback_stats(queryset=None):
    qs = queryset if queryset is not None else Feedback.objects.all()
    now = timezone.localtime(timezone.now())
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    agg = qs.aggregate(
        total=Count('id'),
        avg_rating=Avg('rating'),
        five_star=Count('id', filter=Q(rating=5)),
        four_star=Count('id', filter=Q(rating=4)),
        three_star=Count('id', filter=Q(rating=3)),
        two_star=Count('id', filter=Q(rating=2)),
        one_star=Count('id', filter=Q(rating=1)),
        this_month=Count('id', filter=Q(submission_date__gte=month_start)),
        public_count=Count('id', filter=Q(source=Feedback.SOURCE_PUBLIC)),
        app_count=Count('id', filter=Q(source=Feedback.SOURCE_APPLICATION)),
        patient_count=Count('id', filter=Q(source=Feedback.SOURCE_PATIENT_PORTAL)),
        new_count=Count('id', filter=Q(status=Feedback.STATUS_NEW)),
    )
    avg_val = round(float(agg['avg_rating']), 2) if agg['avg_rating'] is not None else 0.0
    return {
        'total': agg['total'] or 0,
        'average_rating': avg_val,
        'five_star': agg['five_star'] or 0,
        'four_star': agg['four_star'] or 0,
        'three_star': agg['three_star'] or 0,
        'two_star': agg['two_star'] or 0,
        'one_star': agg['one_star'] or 0,
        'this_month': agg['this_month'] or 0,
        'by_source': {
            'public_website': agg['public_count'] or 0,
            'application': agg['app_count'] or 0,
            'patient_portal': agg['patient_count'] or 0,
        },
        'new_count': agg['new_count'] or 0,
    }


def _apply_admin_filters(request, qs):
    source = (request.GET.get('source') or '').strip()
    rating = (request.GET.get('rating') or '').strip()
    category = (request.GET.get('category') or '').strip()
    status_val = (request.GET.get('status') or '').strip()
    q = (request.GET.get('q') or '').strip()

    if source in dict(Feedback.SOURCE_CHOICES):
        qs = qs.filter(source=source)
    if rating.isdigit() and 1 <= int(rating) <= 5:
        qs = qs.filter(rating=int(rating))
    if category:
        qs = qs.filter(category__iexact=category)
    if status_val in dict(Feedback.STATUS_CHOICES):
        qs = qs.filter(status=status_val)
    if q:
        qs = qs.filter(
            Q(comments__icontains=q)
            | Q(suggestions__icontains=q)
            | Q(category__icontains=q)
            | Q(admin_response__icontains=q)
            | Q(visitor_name__icontains=q)
        )
    return qs


def _serialize_admin_feedback(fb, include_detail=False):
    user_display = 'Anonymous Visitor'
    if fb.user:
        user_display = fb.user.get_full_name() or fb.user.username
    elif fb.visitor_name:
        user_display = fb.visitor_name

    summary_source = fb.comments or fb.suggestions or ''
    summary = (summary_source[:110] + '...') if len(summary_source) > 110 else summary_source

    data = {
        'id': fb.id,
        'submission_date': timezone.localtime(fb.submission_date).strftime('%b %d, %Y %I:%M %p'),
        'submission_date_iso': fb.submission_date.isoformat(),
        'source': fb.source,
        'source_display': fb.get_source_display(),
        'rating': fb.rating,
        'category': fb.category,
        'summary': summary or '(No written comment)',
        'user_type': fb.user_type_label,
        'status': fb.status,
        'status_display': fb.get_status_display(),
        'has_response': bool(fb.admin_response),
    }
    if include_detail:
        data.update({
            'comments': fb.comments,
            'suggestions': fb.suggestions,
            'would_recommend': fb.would_recommend,
            'sub_ratings': fb.sub_ratings or {},
            'user_display': user_display,
            'contact_email': (fb.user.email if fb.user else fb.visitor_email) or '',
            'admin_response': fb.admin_response,
            'responded_by': (fb.responded_by.get_full_name() or fb.responded_by.username) if fb.responded_by else '',
            'updated_at': timezone.localtime(fb.updated_at).strftime('%b %d, %Y %I:%M %p'),
        })
    return data


@require_GET
def api_feedback_config(request):
    """
    Returns non-sensitive feedback widget configuration (feature flags & cooldowns).
    """
    cfg = FeedbackSettings.get_solo()
    return JsonResponse({
        'status': 'ok',
        'config': {
            'public_website': {
                'enabled': cfg.public_enabled,
                'cooldown_hours': cfg.public_cooldown_hours,
            },
            'application': {
                'enabled': cfg.app_enabled,
                'cooldown_hours': cfg.app_cooldown_hours,
                'delay_seconds': cfg.app_delay_seconds,
            },
            'patient_portal': {
                'enabled': cfg.patient_enabled,
                'cooldown_hours': cfg.patient_cooldown_hours,
                'delay_seconds': cfg.patient_delay_seconds,
            },
        },
    })


@require_POST
def api_submit_feedback(request):
    """
    Centralized feedback submission endpoint for:
      - public_website (anonymous or authenticated)
      - application (authenticated)
      - patient_portal (authenticated patient)
    """
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON payload.'}, status=400)

    # Honeypot spam protection
    if str(payload.get('website_hp', '')).strip():
        return JsonResponse({'status': 'ok', 'message': 'Thank you for your feedback!'}, status=201)

    source = str(payload.get('source', '')).strip()
    valid_sources = {c[0] for c in Feedback.SOURCE_CHOICES}
    if source not in valid_sources:
        return JsonResponse({'status': 'error', 'message': 'Invalid feedback source.'}, status=400)

    # Check feature toggle
    cfg = FeedbackSettings.get_solo()
    source_enabled = {
        Feedback.SOURCE_PUBLIC: cfg.public_enabled,
        Feedback.SOURCE_APPLICATION: cfg.app_enabled,
        Feedback.SOURCE_PATIENT_PORTAL: cfg.patient_enabled,
    }[source]
    if not source_enabled:
        return JsonResponse({'status': 'error', 'message': 'Feedback submissions for this section are currently disabled.'}, status=403)

    # Authentication & RBAC per source
    if source in (Feedback.SOURCE_APPLICATION, Feedback.SOURCE_PATIENT_PORTAL):
        if not request.user.is_authenticated:
            return JsonResponse({'status': 'error', 'message': 'Authentication required to submit this feedback.'}, status=401)
    if source == Feedback.SOURCE_PATIENT_PORTAL and request.user.role != 'patient':
        return JsonResponse({'status': 'error', 'message': 'Patient portal feedback is restricted to patient accounts.'}, status=403)

    # Rate limiting (per user or hashed IP)
    ip_hash = _get_client_ip_hash(request)
    rate_key = f"fb_rl:{'u_' + str(request.user.id) if request.user.is_authenticated else 'ip_' + ip_hash}"
    current_count = cache.get(rate_key, 0)
    if current_count >= RATE_LIMIT_MAX_REQUESTS:
        return JsonResponse(
            {'status': 'error', 'message': 'Too many feedback submissions in a short period. Please try again later.'},
            status=429,
        )

    # Validate star rating
    try:
        rating = int(payload.get('rating'))
    except (TypeError, ValueError):
        return JsonResponse({'status': 'error', 'message': 'Please select a star rating between 1 and 5.'}, status=400)
    if rating < 1 or rating > 5:
        return JsonResponse({'status': 'error', 'message': 'Star rating must be between 1 and 5.'}, status=400)

    # Validate category
    category = _sanitize_text(payload.get('category', ''), 100)
    allowed_categories = Feedback.valid_categories_for_source(source)
    if not category:
        category = allowed_categories[0] if allowed_categories else 'Other'
    elif category not in allowed_categories:
        return JsonResponse({'status': 'error', 'message': 'Please choose a valid feedback category.'}, status=400)

    comments = _sanitize_text(payload.get('comments', ''), MAX_COMMENT_LEN)
    suggestions = _sanitize_text(payload.get('suggestions', ''), MAX_SUGGESTION_LEN)

    # Prevent storing accidental secrets / passwords
    if _SENSITIVE_PATTERN.search(comments) or _SENSITIVE_PATTERN.search(suggestions):
        return JsonResponse(
            {'status': 'error', 'message': 'Please do not include passwords, tokens, or sensitive credentials in feedback.'},
            status=400,
        )

    # Optional public visitor fields (never stored from patient portal to protect privacy)
    visitor_name = ''
    visitor_email = ''
    if source == Feedback.SOURCE_PUBLIC and not request.user.is_authenticated:
        visitor_name = _sanitize_text(payload.get('visitor_name', ''), MAX_NAME_LEN)
        raw_email = str(payload.get('visitor_email', '')).strip()
        if raw_email:
            try:
                validate_email(raw_email)
                visitor_email = raw_email[:254]
            except ValidationError:
                return JsonResponse({'status': 'error', 'message': 'Please enter a valid email address or leave it blank.'}, status=400)

    # Optional patient recommendation boolean
    would_recommend = None
    if source == Feedback.SOURCE_PATIENT_PORTAL and payload.get('would_recommend') is not None:
        raw_rec = payload.get('would_recommend')
        if isinstance(raw_rec, bool):
            would_recommend = raw_rec
        elif str(raw_rec).lower() in ('true', 'yes', '1'):
            would_recommend = True
        elif str(raw_rec).lower() in ('false', 'no', '0'):
            would_recommend = False

    # Optional application sub-ratings (1–5 ints)
    sub_ratings = {}
    if source == Feedback.SOURCE_APPLICATION and isinstance(payload.get('sub_ratings'), dict):
        allowed_sub_keys = {
            'overall_experience',
            'ease_of_use',
            'navigation_accessibility',
            'performance',
            'features_functionality',
        }
        for k, v in payload['sub_ratings'].items():
            if k in allowed_sub_keys:
                try:
                    iv = int(v)
                    if 1 <= iv <= 5:
                        sub_ratings[k] = iv
                except (TypeError, ValueError):
                    pass

    # Duplicate submission guard (within last 10 minutes)
    cutoff = timezone.now() - timedelta(minutes=DUPLICATE_WINDOW_MINUTES)
    dup_qs = Feedback.objects.filter(
        source=source,
        rating=rating,
        category=category,
        comments=comments,
        submission_date__gte=cutoff,
    )
    if request.user.is_authenticated:
        dup_qs = dup_qs.filter(user=request.user)
    else:
        dup_qs = dup_qs.filter(ip_hash=ip_hash)
    if dup_qs.exists():
        return JsonResponse(
            {'status': 'error', 'message': 'We already received this feedback moments ago. Thank you!'},
            status=429,
        )

    fb = Feedback.objects.create(
        user=request.user if request.user.is_authenticated else None,
        source=source,
        rating=rating,
        category=category,
        comments=comments,
        suggestions=suggestions,
        would_recommend=would_recommend,
        sub_ratings=sub_ratings,
        visitor_name=visitor_name,
        visitor_email=visitor_email,
        ip_hash=ip_hash,
    )

    cache.set(rate_key, current_count + 1, RATE_LIMIT_WINDOW_SECONDS)

    return JsonResponse(
        {
            'status': 'ok',
            'id': fb.id,
            'message': 'Thank you for sharing your feedback! Your input helps us improve Rombines Dental Clinic.',
        },
        status=201,
    )


@admin_required
def admin_feedback_dashboard(request):
    """
    Dedicated Administrator Feedback Management Dashboard page.
    """
    stats = compute_feedback_stats()
    cfg = FeedbackSettings.get_solo()
    all_categories = sorted(set(
        Feedback.PUBLIC_CATEGORIES + Feedback.APPLICATION_CATEGORIES + Feedback.PATIENT_CATEGORIES
    ))
    return render(request, 'feedback/admin_dashboard.html', {
        'stats': stats,
        'feedback_settings': cfg,
        'sources': Feedback.SOURCE_CHOICES,
        'statuses': Feedback.STATUS_CHOICES,
        'categories': all_categories,
    })


@require_GET
def api_admin_feedback_stats(request):
    denied = _admin_api_guard(request)
    if denied:
        return denied
    return JsonResponse({'status': 'ok', 'stats': compute_feedback_stats()})


@require_GET
def api_admin_feedback_list(request):
    denied = _admin_api_guard(request)
    if denied:
        return denied

    qs = _apply_admin_filters(request, Feedback.objects.select_related('user', 'responded_by'))
    try:
        page_num = max(1, int(request.GET.get('page', 1)))
    except ValueError:
        page_num = 1
    try:
        page_size = min(50, max(5, int(request.GET.get('page_size', 12))))
    except ValueError:
        page_size = 12

    paginator = Paginator(qs, page_size)
    page_obj = paginator.get_page(page_num)

    return JsonResponse({
        'status': 'ok',
        'stats': compute_feedback_stats(),
        'items': [_serialize_admin_feedback(fb, include_detail=False) for fb in page_obj.object_list],
        'pagination': {
            'page': page_obj.number,
            'total_pages': paginator.num_pages,
            'total_items': paginator.count,
            'has_previous': page_obj.has_previous(),
            'has_next': page_obj.has_next(),
        },
    })


@require_GET
def api_admin_feedback_detail(request, feedback_id):
    denied = _admin_api_guard(request)
    if denied:
        return denied

    fb = get_object_or_404(Feedback.objects.select_related('user', 'responded_by'), pk=feedback_id)
    return JsonResponse({'status': 'ok', 'feedback': _serialize_admin_feedback(fb, include_detail=True)})


@require_POST
def api_admin_feedback_update(request, feedback_id):
    denied = _admin_api_guard(request)
    if denied:
        return denied

    fb = get_object_or_404(Feedback, pk=feedback_id)
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON payload.'}, status=400)

    new_status = payload.get('status')
    valid_statuses = {c[0] for c in Feedback.STATUS_CHOICES}
    changed = []

    if new_status is not None:
        if new_status not in valid_statuses:
            return JsonResponse({'status': 'error', 'message': 'Invalid feedback status.'}, status=400)
        if fb.status != new_status:
            fb.status = new_status
            changed.append(f'status={new_status}')

    if 'admin_response' in payload:
        resp_text = _sanitize_text(payload.get('admin_response', ''), MAX_RESPONSE_LEN)
        fb.admin_response = resp_text
        fb.responded_by = request.user
        changed.append('admin_response_updated')

    fb.save()

    log_activity(
        'UPDATE_FEEDBACK',
        user=request.user,
        entity_type='Feedback',
        entity_id=str(fb.id),
        details=f"Updated feedback #{fb.id} ({', '.join(changed) or 'no changes'})",
        request=request,
    )

    return JsonResponse({
        'status': 'ok',
        'message': 'Feedback updated successfully.',
        'feedback': _serialize_admin_feedback(fb, include_detail=True),
        'stats': compute_feedback_stats(),
    })


@require_GET
def api_admin_feedback_export(request):
    denied = _admin_api_guard(request)
    if denied:
        return denied

    qs = _apply_admin_filters(request, Feedback.objects.select_related('user'))

    log_activity(
        'EXPORT_FEEDBACK_CSV',
        user=request.user,
        entity_type='Feedback',
        entity_id='export',
        details=f"Exported {qs.count()} feedback records to CSV",
        request=request,
    )

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    filename = f"rombines_feedback_report_{timezone.localdate().isoformat()}.csv"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    writer = csv.writer(response)
    writer.writerow([
        'ID', 'Submission Date', 'Source', 'Rating', 'Category',
        'User Type', 'Status', 'Would Recommend', 'Comments',
        'Suggestions', 'Admin Response',
    ])

    for fb in qs.iterator():
        rec_label = ''
        if fb.would_recommend is True:
            rec_label = 'Yes'
        elif fb.would_recommend is False:
            rec_label = 'No'
        writer.writerow([
            fb.id,
            timezone.localtime(fb.submission_date).strftime('%Y-%m-%d %H:%M:%S'),
            _csv_safe(fb.get_source_display()),
            fb.rating,
            _csv_safe(fb.category),
            _csv_safe(fb.user_type_label),
            _csv_safe(fb.get_status_display()),
            rec_label,
            _csv_safe(fb.comments),
            _csv_safe(fb.suggestions),
            _csv_safe(fb.admin_response),
        ])

    return response


@require_POST
def api_admin_feedback_settings(request):
    denied = _admin_api_guard(request)
    if denied:
        return denied

    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON payload.'}, status=400)

    cfg = FeedbackSettings.get_solo()

    def _clamp_int(val, lo, hi, fallback):
        try:
            return max(lo, min(hi, int(val)))
        except (TypeError, ValueError):
            return fallback

    if 'public_enabled' in payload:
        cfg.public_enabled = bool(payload['public_enabled'])
    if 'public_cooldown_hours' in payload:
        cfg.public_cooldown_hours = _clamp_int(payload['public_cooldown_hours'], 1, 8760, cfg.public_cooldown_hours)
    if 'app_enabled' in payload:
        cfg.app_enabled = bool(payload['app_enabled'])
    if 'app_cooldown_hours' in payload:
        cfg.app_cooldown_hours = _clamp_int(payload['app_cooldown_hours'], 1, 8760, cfg.app_cooldown_hours)
    if 'app_delay_seconds' in payload:
        cfg.app_delay_seconds = _clamp_int(payload['app_delay_seconds'], 2, 600, cfg.app_delay_seconds)
    if 'patient_enabled' in payload:
        cfg.patient_enabled = bool(payload['patient_enabled'])
    if 'patient_cooldown_hours' in payload:
        cfg.patient_cooldown_hours = _clamp_int(payload['patient_cooldown_hours'], 1, 8760, cfg.patient_cooldown_hours)
    if 'patient_delay_seconds' in payload:
        cfg.patient_delay_seconds = _clamp_int(payload['patient_delay_seconds'], 2, 600, cfg.patient_delay_seconds)

    cfg.updated_by = request.user
    cfg.save()

    log_activity(
        'UPDATE_FEEDBACK_SETTINGS',
        user=request.user,
        entity_type='FeedbackSettings',
        entity_id='1',
        details=(
            f"public={cfg.public_enabled}({cfg.public_cooldown_hours}h), "
            f"app={cfg.app_enabled}({cfg.app_cooldown_hours}h), "
            f"patient={cfg.patient_enabled}({cfg.patient_cooldown_hours}h)"
        ),
        request=request,
    )

    return JsonResponse({'status': 'ok', 'message': 'Feedback invitation settings saved.'})
