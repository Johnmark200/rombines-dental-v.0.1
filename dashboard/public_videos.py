"""
Secure Homepage Video Management Service for ROMBINES Dental Clinic.

Handles:
- Server-side file extension, size, and actual binary magic-byte validation (MP4 / WebM)
- Randomized UUID collision-resistant storage under MEDIA_ROOT/public_site/videos/
- Atomic publish / replace / rollback / enable-disable / safe deletion
- HTTP Range (206 Partial Content) streaming for smooth desktop & mobile playback
- Non-destructive seeding of the initial clinic video from `video ad/`
"""
from __future__ import annotations

import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Optional

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse
from django.urls import reverse
from django.utils import timezone

from .models import HomepageVideo

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".webm"}
ALLOWED_VIDEO_FORMATS = {
    "mp4": {"ext": ".mp4", "mime": "video/mp4", "label": "MP4"},
    "webm": {"ext": ".webm", "mime": "video/webm", "label": "WEBM"},
}
DEFAULT_MAX_VIDEO_SIZE_MB = 100
VIDEO_SUBDIR = Path("public_site") / "videos"
RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


class VideoValidationError(ValueError):
    """Raised when an uploaded video fails security, format, or size checks."""


def get_max_video_size_mb() -> int:
    return int(getattr(settings, "MAX_HOMEPAGE_VIDEO_SIZE_MB", DEFAULT_MAX_VIDEO_SIZE_MB) or DEFAULT_MAX_VIDEO_SIZE_MB)


def get_max_video_size_bytes() -> int:
    return get_max_video_size_mb() * 1024 * 1024


def _videos_root() -> Path:
    root = Path(settings.MEDIA_ROOT) / VIDEO_SUBDIR
    root.mkdir(parents=True, exist_ok=True)
    return root


def _resolve_video_disk_path(rel_path: str) -> Optional[Path]:
    """Safely resolve a stored relative video path within MEDIA_ROOT/public_site/videos."""
    if not rel_path:
        return None
    media_root = Path(settings.MEDIA_ROOT).resolve()
    videos_dir = (media_root / VIDEO_SUBDIR).resolve()
    candidate = (media_root / rel_path).resolve()
    try:
        candidate.relative_to(videos_dir)
    except ValueError:
        return None
    return candidate


def _detect_video_format_from_bytes(header: bytes) -> Optional[str]:
    """
    Inspect actual binary file signature (magic bytes) to verify genuine MP4 or WebM.
    Never trusts client MIME or file extension alone.
    """
    if not header or len(header) < 12:
        return None
    # ISO Base Media File Format (MP4 / M4V): bytes 4..8 == b'ftyp'
    if header[4:8] == b"ftyp":
        return "mp4"
    # Matroska / WebM EBML header: 0x1A 0x45 0xDF 0xA3
    if header[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    return None


def validate_and_store_video(uploaded_file, title: str = "", uploaded_by=None) -> HomepageVideo:
    """
    Validate an uploaded video file (size, extension, binary magic bytes) and save it
    to MEDIA_ROOT/public_site/videos/<uuid>.<ext> as a new HomepageVideo record (inactive until published).
    """
    if uploaded_file is None:
        raise VideoValidationError("No video file was provided.")

    max_bytes = get_max_video_size_bytes()
    file_size = getattr(uploaded_file, "size", 0) or 0
    if file_size <= 0:
        raise VideoValidationError("Uploaded video file is empty.")
    if file_size > max_bytes:
        raise VideoValidationError(
            f"Video file exceeds the maximum allowed size of {get_max_video_size_mb()} MB."
        )

    original_name = Path(getattr(uploaded_file, "name", "video.mp4")).name
    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise VideoValidationError("Unsupported file extension. Only MP4 (.mp4) and WebM (.webm) videos are allowed.")

    # Inspect actual file header bytes
    if hasattr(uploaded_file, "seek"):
        uploaded_file.seek(0)
    header = uploaded_file.read(32)
    if hasattr(uploaded_file, "seek"):
        uploaded_file.seek(0)

    detected = _detect_video_format_from_bytes(header)
    if not detected or detected not in ALLOWED_VIDEO_FORMATS:
        raise VideoValidationError(
            "Invalid video file content. The uploaded file does not match a valid MP4 or WebM signature."
        )

    fmt_spec = ALLOWED_VIDEO_FORMATS[detected]
    if ext != fmt_spec["ext"]:
        raise VideoValidationError(
            f"File extension '{ext}' does not match detected video format ({fmt_spec['label']})."
        )

    # Save with randomized collision-resistant UUID filename
    stored_filename = f"hero_{uuid.uuid4().hex}{fmt_spec['ext']}"
    dest_dir = _videos_root()
    dest_path = dest_dir / stored_filename

    written = 0
    with open(dest_path, "wb") as dst:
        for chunk in uploaded_file.chunks():
            written += len(chunk)
            if written > max_bytes:
                dst.close()
                dest_path.unlink(missing_ok=True)
                raise VideoValidationError(
                    f"Video file exceeds the maximum allowed size of {get_max_video_size_mb()} MB."
                )
            dst.write(chunk)

    rel_path = (VIDEO_SUBDIR / stored_filename).as_posix()
    clean_title = (title or "").strip()[:150] or Path(original_name).stem[:150] or "Homepage Video"

    # Inherit current global enabled state from active video if present
    active = HomepageVideo.objects.filter(is_active=True).first()
    enabled_flag = active.is_enabled if active else True

    return HomepageVideo.objects.create(
        title=clean_title,
        file_path=rel_path,
        original_filename=original_name[:255],
        file_size=written,
        video_format=fmt_spec["label"],
        mime_type=fmt_spec["mime"],
        is_active=False,
        is_enabled=enabled_flag,
        uploaded_by=uploaded_by,
    )


@transaction.atomic
def publish_homepage_video(video: HomepageVideo, actor=None) -> HomepageVideo:
    """
    Atomically publish `video` as the active public homepage video, preserving
    the previous active video in history for one-click rollback.
    """
    disk_path = _resolve_video_disk_path(video.file_path)
    if not disk_path or not disk_path.is_file():
        raise VideoValidationError("Video file is missing from media storage and cannot be published.")

    prev_active = HomepageVideo.objects.select_for_update().filter(is_active=True).exclude(pk=video.pk).first()
    HomepageVideo.objects.filter(is_active=True).exclude(pk=video.pk).update(is_active=False)

    video.is_active = True
    video.is_enabled = True
    video.published_by = actor
    video.published_at = timezone.now()
    if prev_active:
        video.previous_video = prev_active
    video.save(update_fields=["is_active", "is_enabled", "published_by", "published_at", "previous_video", "updated_at"])
    return video


@transaction.atomic
def set_homepage_video_enabled(enabled: bool) -> Optional[HomepageVideo]:
    """Enable or disable public homepage video display without deleting the active video."""
    active = HomepageVideo.objects.select_for_update().filter(is_active=True).first()
    if not active:
        return None
    active.is_enabled = bool(enabled)
    active.save(update_fields=["is_enabled", "updated_at"])
    return active


@transaction.atomic
def delete_homepage_video(video: HomepageVideo) -> None:
    """Safely delete an inactive video record and its stored media file."""
    if video.is_active:
        raise VideoValidationError("Cannot delete the currently active homepage video. Publish another video or disable it first.")
    disk_path = _resolve_video_disk_path(video.file_path)
    video.delete()
    if disk_path and disk_path.is_file():
        try:
            disk_path.unlink()
        except OSError:
            pass


def seed_initial_homepage_video(actor=None) -> Optional[HomepageVideo]:
    """
    Non-destructively copy the existing clinic advertisement from `video ad/`
    into MEDIA_ROOT/public_site/videos/ and register it as the initial active homepage video
    if no HomepageVideo record exists yet. Never modifies or deletes the original source file.
    """
    if HomepageVideo.objects.exists():
        return HomepageVideo.objects.filter(is_active=True).first()

    source_dir = Path(settings.BASE_DIR) / "video ad"
    if not source_dir.is_dir():
        return None

    candidates = sorted(
        [p for p in source_dir.iterdir() if p.is_file() and p.suffix.lower() in ALLOWED_VIDEO_EXTENSIONS],
        key=lambda p: p.stat().st_size,
        reverse=True,
    )
    if not candidates:
        return None

    src_path = candidates[0]
    with open(src_path, "rb") as f:
        header = f.read(32)
    detected = _detect_video_format_from_bytes(header)
    if not detected:
        return None

    fmt_spec = ALLOWED_VIDEO_FORMATS[detected]
    stored_filename = f"hero_initial_{uuid.uuid4().hex}{fmt_spec['ext']}"
    dest_path = _videos_root() / stored_filename
    shutil.copy2(src_path, dest_path)

    rel_path = (VIDEO_SUBDIR / stored_filename).as_posix()
    now = timezone.now()
    return HomepageVideo.objects.create(
        title=src_path.stem,
        file_path=rel_path,
        original_filename=src_path.name,
        file_size=dest_path.stat().st_size,
        video_format=fmt_spec["label"],
        mime_type=fmt_spec["mime"],
        is_active=True,
        is_enabled=True,
        uploaded_by=actor,
        published_by=actor,
        published_at=now,
    )


def format_file_size(num_bytes: int) -> str:
    size = float(num_bytes or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return f"{num_bytes} B"


def serialize_homepage_video(video: HomepageVideo, include_admin_fields: bool = False) -> dict:
    version_ts = int((video.published_at or video.updated_at or timezone.now()).timestamp())
    public_url = f"{reverse('serve_public_homepage_video')}?v={version_ts}" if video.is_active and video.is_enabled else ""
    payload = {
        "id": video.id,
        "title": video.title,
        "format": video.video_format,
        "mime_type": video.mime_type,
        "file_size": video.file_size,
        "file_size_display": format_file_size(video.file_size),
        "is_active": video.is_active,
        "is_enabled": video.is_enabled,
        "url": public_url,
        "published_at": video.published_at.isoformat() if video.published_at else None,
        "published_at_display": timezone.localtime(video.published_at).strftime("%b %d, %Y %I:%M %p") if video.published_at else "Not published",
    }
    if include_admin_fields:
        uploader = video.uploaded_by
        publisher = video.published_by
        payload.update({
            "original_filename": video.original_filename,
            "preview_url": f"{reverse('admin_homepage_video_preview', args=[video.id])}?v={version_ts}",
            "uploaded_at": video.uploaded_at.isoformat() if video.uploaded_at else None,
            "uploaded_at_display": timezone.localtime(video.uploaded_at).strftime("%b %d, %Y %I:%M %p") if video.uploaded_at else "",
            "uploaded_by": (uploader.get_full_name() or uploader.username) if uploader else "System (Initial Setup)",
            "published_by": (publisher.get_full_name() or publisher.username) if publisher else ("System (Initial Setup)" if video.is_active else "—"),
            "previous_video_id": video.previous_video_id,
        })
    return payload


def get_active_homepage_video_payload() -> dict:
    active = HomepageVideo.objects.filter(is_active=True).first()
    if not active or not active.is_enabled:
        return {
            "enabled": bool(active.is_enabled) if active else False,
            "has_video": False,
            "video": None,
        }
    disk_path = _resolve_video_disk_path(active.file_path)
    if not disk_path or not disk_path.is_file():
        return {
            "enabled": active.is_enabled,
            "has_video": False,
            "video": None,
        }
    return {
        "enabled": True,
        "has_video": True,
        "video": serialize_homepage_video(active, include_admin_fields=False),
    }


def _file_chunk_iterator(path: Path, start: int, length: int, chunk_size: int = 256 * 1024):
    with open(path, "rb") as f:
        f.seek(start)
        remaining = length
        while remaining > 0:
            data = f.read(min(chunk_size, remaining))
            if not data:
                break
            remaining -= len(data)
            yield data


def build_video_stream_response(request, video: HomepageVideo, cache_control: str = "public, max-age=3600"):
    """
    Build an HTTP Range-capable (206 Partial Content) video streaming response
    with safe headers (nosniff, Accept-Ranges: bytes).
    """
    disk_path = _resolve_video_disk_path(video.file_path)
    if not disk_path or not disk_path.is_file():
        raise Http404("Video file not found.")

    file_size = disk_path.stat().st_size
    content_type = video.mime_type or "video/mp4"
    range_header = (request.META.get("HTTP_RANGE") or "").strip()

    if range_header:
        match = RANGE_RE.match(range_header)
        if match:
            first_byte_str, last_byte_str = match.groups()
            first_byte = int(first_byte_str) if first_byte_str else 0
            last_byte = int(last_byte_str) if last_byte_str else file_size - 1
            if first_byte >= file_size:
                resp = HttpResponse(status=416)
                resp["Content-Range"] = f"bytes */{file_size}"
                return resp
            last_byte = min(last_byte, file_size - 1)
            length = last_byte - first_byte + 1
            resp = StreamingHttpResponse(
                _file_chunk_iterator(disk_path, first_byte, length),
                status=206,
                content_type=content_type,
            )
            resp["Content-Length"] = str(length)
            resp["Content-Range"] = f"bytes {first_byte}-{last_byte}/{file_size}"
            resp["Accept-Ranges"] = "bytes"
            resp["Cache-Control"] = cache_control
            resp["X-Content-Type-Options"] = "nosniff"
            return resp

    resp = FileResponse(open(disk_path, "rb"), content_type=content_type)
    resp["Content-Length"] = str(file_size)
    resp["Accept-Ranges"] = "bytes"
    resp["Cache-Control"] = cache_control
    resp["X-Content-Type-Options"] = "nosniff"
    return resp
