"""
Centralized Clinic Operating Schedule & Phone-Call Availability Service.

Single source of truth for:
- Public Website (Homepage, Contact page, Header/Footer, Modals)
- Mobile Application (Capacitor React App)
- Backend APIs (/api/clinic/availability/, /api/contact/phone-check/, /api/contact/phone-initiate/)

All schedule evaluations strictly use Philippine Standard Time (Asia/Manila).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from .models import ClinicScheduleException, ClinicWeeklySchedule

MANILA_TZ = ZoneInfo("Asia/Manila")
SCHEDULE_CACHE_KEY = "rombines:clinic_schedule_snapshot:v1"
SCHEDULE_CACHE_TTL = 300

MSG_OPEN = "Clinic phone lines are currently open."
MSG_CLOSED_HOURS = (
    "Clinic calls are currently unavailable. Please contact us during our official operating hours."
)
MSG_HOLIDAY_OR_CLOSURE = (
    "Our clinic is currently closed. Phone assistance will resume during the next scheduled operating hours."
)

DAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def invalidate_schedule_cache() -> None:
    try:
        cache.delete(SCHEDULE_CACHE_KEY)
    except Exception:
        pass


def ensure_default_weekly_schedule() -> list[ClinicWeeklySchedule]:
    """
    Seed the 7-day weekly schedule if empty (defaults to Mon–Fri 08:00–17:00, Sat–Sun closed).
    Never overwrites existing admin-configured rows.
    """
    existing = {row.day_of_week: row for row in ClinicWeeklySchedule.objects.all()}
    if len(existing) < 7:
        for dow in range(7):
            if dow not in existing:
                row = ClinicWeeklySchedule.objects.create(
                    day_of_week=dow,
                    is_open=(dow < 5),  # Mon-Fri open by default
                    open_time=time(8, 0),
                    close_time=time(17, 0),
                )
                existing[dow] = row
        invalidate_schedule_cache()
    return [existing[d] for d in range(7)]


def _load_schedule_snapshot() -> tuple[dict[int, dict], dict[date, dict]]:
    """
    Load weekly schedule + upcoming/recent date exceptions with short Redis/DB caching.
    """
    try:
        cached = cache.get(SCHEDULE_CACHE_KEY)
        if cached is not None:
            return cached
    except Exception:
        pass

    rows = ensure_default_weekly_schedule()
    weekly = {}
    for r in rows:
        weekly[r.day_of_week] = {
            "day_of_week": r.day_of_week,
            "is_open": bool(r.is_open),
            "open_time": r.open_time,
            "close_time": r.close_time,
            "break_start": r.break_start,
            "break_end": r.break_end,
        }

    today_manila = timezone.now().astimezone(MANILA_TZ).date()
    window_start = today_manila - timedelta(days=1)
    window_end = today_manila + timedelta(days=60)
    exceptions = {}
    for ex in ClinicScheduleException.objects.filter(date__gte=window_start, date__lte=window_end):
        exceptions[ex.date] = {
            "id": ex.id,
            "date": ex.date,
            "exception_type": ex.exception_type,
            "label": ex.label,
            "is_closed": bool(ex.is_closed),
            "open_time": ex.open_time,
            "close_time": ex.close_time,
            "break_start": ex.break_start,
            "break_end": ex.break_end,
        }

    snapshot = (weekly, exceptions)
    try:
        cache.set(SCHEDULE_CACHE_KEY, snapshot, timeout=SCHEDULE_CACHE_TTL)
    except Exception:
        pass
    return snapshot


def _effective_day_window(target_date: date, weekly: dict, exceptions: dict) -> dict:
    """Resolve effective operating window for a given calendar date."""
    ex = exceptions.get(target_date)
    if ex:
        if ex["is_closed"] or ex["exception_type"] in (
            ClinicScheduleException.TYPE_HOLIDAY,
            ClinicScheduleException.TYPE_CLOSURE,
        ):
            return {
                "is_open": False,
                "reason_type": ex["exception_type"],
                "label": ex["label"],
                "open_time": None,
                "close_time": None,
                "break_start": None,
                "break_end": None,
            }
        # Special operating hours
        fallback_day = weekly.get(target_date.weekday(), {})
        return {
            "is_open": True,
            "reason_type": ClinicScheduleException.TYPE_SPECIAL_HOURS,
            "label": ex["label"],
            "open_time": ex["open_time"] or fallback_day.get("open_time") or time(8, 0),
            "close_time": ex["close_time"] or fallback_day.get("close_time") or time(17, 0),
            "break_start": ex["break_start"],
            "break_end": ex["break_end"],
        }

    day_cfg = weekly.get(target_date.weekday())
    if not day_cfg or not day_cfg["is_open"]:
        return {
            "is_open": False,
            "reason_type": "non_duty_day",
            "label": DAY_NAMES[target_date.weekday()],
            "open_time": None,
            "close_time": None,
            "break_start": None,
            "break_end": None,
        }
    return {
        "is_open": True,
        "reason_type": "regular",
        "label": DAY_NAMES[target_date.weekday()],
        "open_time": day_cfg["open_time"],
        "close_time": day_cfg["close_time"],
        "break_start": day_cfg["break_start"],
        "break_end": day_cfg["break_end"],
    }


def _find_next_opening(now_manila: datetime, weekly: dict, exceptions: dict) -> Optional[datetime]:
    """Find the next scheduled opening datetime (in Asia/Manila) up to 35 days ahead."""
    today = now_manila.date()
    now_t = now_manila.time().replace(tzinfo=None)

    for offset in range(0, 36):
        d = today + timedelta(days=offset)
        win = _effective_day_window(d, weekly, exceptions)
        if not win["is_open"] or not win["open_time"] or not win["close_time"]:
            continue

        open_t = win["open_time"]
        close_t = win["close_time"]
        brk_start = win["break_start"]
        brk_end = win["break_end"]

        if offset == 0:
            if now_t < open_t:
                return datetime.combine(d, open_t, tzinfo=MANILA_TZ)
            if brk_start and brk_end and brk_start <= now_t < brk_end and brk_end < close_t:
                return datetime.combine(d, brk_end, tzinfo=MANILA_TZ)
            continue

        return datetime.combine(d, open_t, tzinfo=MANILA_TZ)

    return None


def _fmt_time_12h(t: Optional[time]) -> str:
    if not t:
        return ""
    return t.strftime("%I:%M %p").lstrip("0")


def build_operating_hours_summary(weekly: dict) -> str:
    """Build a concise human-readable operating hours label from the weekly schedule."""
    open_days = [d for d in range(7) if weekly.get(d, {}).get("is_open")]
    if not open_days:
        return "Currently closed by schedule"

    first = weekly[open_days[0]]
    same_hours = all(
        weekly[d]["open_time"] == first["open_time"] and weekly[d]["close_time"] == first["close_time"]
        for d in open_days
    )
    if open_days == list(range(open_days[0], open_days[-1] + 1)) and len(open_days) > 1:
        days_str = f"{DAY_SHORT[open_days[0]]}–{DAY_SHORT[open_days[-1]]}"
    else:
        days_str = ", ".join(DAY_SHORT[d] for d in open_days)

    if same_hours:
        return f"{days_str}, {_fmt_time_12h(first['open_time'])} – {_fmt_time_12h(first['close_time'])} PHT"
    return f"{days_str} (Varies by day, PHT)"


def evaluate_clinic_availability(now: Optional[datetime] = None) -> dict:
    """
    Evaluate real-time clinic phone-call availability in Asia/Manila timezone.
    Returns the canonical payload used by Website, Mobile App, and Backend APIs.
    """
    now_manila = (now or timezone.now()).astimezone(MANILA_TZ)
    today = now_manila.date()
    now_t = now_manila.time().replace(tzinfo=None)

    weekly, exceptions = _load_schedule_snapshot()
    win = _effective_day_window(today, weekly, exceptions)

    is_open = False
    status = "closed"
    message = MSG_CLOSED_HOURS
    closure_label = ""

    if not win["is_open"]:
        if win["reason_type"] in (ClinicScheduleException.TYPE_HOLIDAY, ClinicScheduleException.TYPE_CLOSURE):
            status = win["reason_type"]
            message = MSG_HOLIDAY_OR_CLOSURE
            closure_label = win["label"]
        else:
            status = "closed"
            message = MSG_CLOSED_HOURS
    else:
        open_t = win["open_time"]
        close_t = win["close_time"]
        brk_start = win["break_start"]
        brk_end = win["break_end"]

        if brk_start and brk_end and brk_start <= now_t < brk_end:
            is_open = False
            status = "break"
            message = MSG_CLOSED_HOURS
        elif open_t <= now_t < close_t:
            is_open = True
            status = "open"
            message = MSG_OPEN
        else:
            is_open = False
            status = "closed"
            message = MSG_CLOSED_HOURS

    next_opening_dt = None if is_open else _find_next_opening(now_manila, weekly, exceptions)
    next_opening_iso = next_opening_dt.isoformat() if next_opening_dt else None
    next_opening_display = (
        f"{next_opening_dt.strftime('%a, %b %d')} at {_fmt_time_12h(next_opening_dt.time())} PHT"
        if next_opening_dt
        else None
    )

    clinic_phone = getattr(settings, "CLINIC_PHONE", "09654851397")
    clinic_mobile = getattr(settings, "CLINIC_MOBILE", "09654851397")

    return {
        "is_open": is_open,
        "phone_call_enabled": is_open,
        "status": status,
        "message": message,
        "closure_label": closure_label,
        "timezone": "Asia/Manila",
        "current_time": now_manila.isoformat(),
        "current_time_str": now_manila.strftime("%I:%M %p PHT"),
        "current_day_str": now_manila.strftime("%A"),
        "operating_hours": build_operating_hours_summary(weekly),
        "clinic_phone": clinic_phone,
        "clinic_mobile": clinic_mobile,
        "next_opening": next_opening_iso,
        "next_opening_display": next_opening_display,
    }


def serialize_admin_schedule_state() -> dict:
    """Serialize full weekly schedule, upcoming/active exceptions, and live preview for Admin Portal."""
    rows = ensure_default_weekly_schedule()
    weekly_list = [
        {
            "day_of_week": r.day_of_week,
            "day_name": DAY_NAMES[r.day_of_week],
            "is_open": r.is_open,
            "open_time": r.open_time.strftime("%H:%M") if r.open_time else "08:00",
            "close_time": r.close_time.strftime("%H:%M") if r.close_time else "17:00",
            "break_start": r.break_start.strftime("%H:%M") if r.break_start else "",
            "break_end": r.break_end.strftime("%H:%M") if r.break_end else "",
        }
        for r in rows
    ]
    exc_list = [
        {
            "id": ex.id,
            "date": ex.date.isoformat(),
            "date_display": ex.date.strftime("%b %d, %Y (%a)"),
            "exception_type": ex.exception_type,
            "exception_type_display": ex.get_exception_type_display(),
            "label": ex.label,
            "is_closed": ex.is_closed,
            "open_time": ex.open_time.strftime("%H:%M") if ex.open_time else "",
            "close_time": ex.close_time.strftime("%H:%M") if ex.close_time else "",
            "break_start": ex.break_start.strftime("%H:%M") if ex.break_start else "",
            "break_end": ex.break_end.strftime("%H:%M") if ex.break_end else "",
        }
        for ex in ClinicScheduleException.objects.all().order_by("date")[:60]
    ]
    return {
        "weekly": weekly_list,
        "exceptions": exc_list,
        "availability": evaluate_clinic_availability(),
    }


def _parse_hhmm(val: str) -> Optional[time]:
    cleaned = (val or "").strip()
    if not cleaned:
        return None
    parts = cleaned.split(":")
    if len(parts) < 2:
        raise ValueError(f"Invalid time format '{val}'. Expected HH:MM.")
    return time(int(parts[0]), int(parts[1]))


@transaction.atomic
def save_weekly_schedule(days_payload: list[dict], actor=None) -> dict:
    """Validate and atomically update the 7-day weekly clinic operating schedule."""
    ensure_default_weekly_schedule()
    if not isinstance(days_payload, list) or not days_payload:
        raise ValueError("Weekly schedule payload must be a non-empty list.")

    for entry in days_payload:
        dow = int(entry.get("day_of_week"))
        if dow < 0 or dow > 6:
            raise ValueError(f"Invalid day_of_week: {dow}")

        is_open = bool(entry.get("is_open", False))
        open_t = _parse_hhmm(entry.get("open_time") or "08:00")
        close_t = _parse_hhmm(entry.get("close_time") or "17:00")
        brk_start = _parse_hhmm(entry.get("break_start") or "")
        brk_end = _parse_hhmm(entry.get("break_end") or "")

        if is_open:
            if not open_t or not close_t or open_t >= close_t:
                raise ValueError(f"{DAY_NAMES[dow]}: Opening time must be earlier than closing time.")
            if bool(brk_start) != bool(brk_end):
                raise ValueError(f"{DAY_NAMES[dow]}: Provide both break start and break end times, or leave both blank.")
            if brk_start and brk_end:
                if not (open_t < brk_start < brk_end < close_t):
                    raise ValueError(f"{DAY_NAMES[dow]}: Break period must fall strictly within opening and closing hours.")

        ClinicWeeklySchedule.objects.update_or_create(
            day_of_week=dow,
            defaults={
                "is_open": is_open,
                "open_time": open_t or time(8, 0),
                "close_time": close_t or time(17, 0),
                "break_start": brk_start if is_open else None,
                "break_end": brk_end if is_open else None,
                "updated_by": actor,
            },
        )

    invalidate_schedule_cache()
    return serialize_admin_schedule_state()


@transaction.atomic
def save_schedule_exception(data: dict, actor=None) -> ClinicScheduleException:
    """Validate and save a holiday, temporary closure, or special operating hours entry."""
    date_str = (data.get("date") or "").strip()
    if not date_str:
        raise ValueError("A valid date (YYYY-MM-DD) is required.")
    try:
        exc_date = date.fromisoformat(date_str)
    except ValueError as exc:
        raise ValueError("Invalid date format. Use YYYY-MM-DD.") from exc

    exc_type = (data.get("exception_type") or ClinicScheduleException.TYPE_HOLIDAY).strip()
    valid_types = {c[0] for c in ClinicScheduleException.TYPE_CHOICES}
    if exc_type not in valid_types:
        raise ValueError("Invalid exception type.")

    label = (data.get("label") or "").strip()[:120]
    if not label:
        raise ValueError("Please provide a label/reason (e.g. National Holiday, Clinic Maintenance).")

    is_closed = exc_type != ClinicScheduleException.TYPE_SPECIAL_HOURS
    open_t = None
    close_t = None
    brk_start = None
    brk_end = None

    if not is_closed:
        open_t = _parse_hhmm(data.get("open_time") or "")
        close_t = _parse_hhmm(data.get("close_time") or "")
        brk_start = _parse_hhmm(data.get("break_start") or "")
        brk_end = _parse_hhmm(data.get("break_end") or "")
        if not open_t or not close_t or open_t >= close_t:
            raise ValueError("Special operating hours require valid opening and closing times (open < close).")
        if bool(brk_start) != bool(brk_end):
            raise ValueError("Provide both break start and break end times, or leave both blank.")
        if brk_start and brk_end and not (open_t < brk_start < brk_end < close_t):
            raise ValueError("Break period must fall strictly within special opening and closing hours.")

    obj, _ = ClinicScheduleException.objects.update_or_create(
        date=exc_date,
        defaults={
            "exception_type": exc_type,
            "label": label,
            "is_closed": is_closed,
            "open_time": open_t,
            "close_time": close_t,
            "break_start": brk_start,
            "break_end": brk_end,
            "created_by": actor,
        },
    )
    invalidate_schedule_cache()
    return obj
