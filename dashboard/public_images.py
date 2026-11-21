import io
import os
import shutil
import uuid
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from dashboard.models import PublicSiteImage

MAX_PUBLIC_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_PIL_FORMATS = {"JPEG": ("jpg", "JPEG"), "PNG": ("png", "PNG"), "WEBP": ("webp", "WEBP")}


def _media_root() -> Path:
    return Path(settings.MEDIA_ROOT).resolve()


def _safe_resolve_media_path(rel_path: str) -> Path | None:
    if not rel_path:
        return None
    root = _media_root()
    target = (root / rel_path).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return None
    return target


def _delete_rel_file(rel_path: str) -> None:
    target = _safe_resolve_media_path(rel_path)
    if target and target.exists() and target.is_file():
        try:
            target.unlink()
        except OSError:
            pass


def ensure_public_image_slots() -> list[PublicSiteImage]:
    """Ensure all configured public landing-page image slots exist in the database."""
    slots = []
    for slot_key, spec in PublicSiteImage.DEFAULT_SPECS.items():
        obj, _ = PublicSiteImage.objects.get_or_create(
            slot_key=slot_key,
            defaults={
                "title": spec["title"],
                "alt_text": spec["alt_text"],
                "fallback_url": spec["fallback_url"],
            },
        )
        slots.append(obj)
    return slots


def validate_and_store_draft_image(slot: PublicSiteImage, uploaded_file, alt_text: str | None = None) -> str:
    """
    Validates uploaded image extension, size, and actual binary image content using Pillow,
    re-encodes safely to strip metadata/EXIF, and stores as a draft (not yet published).
    """
    if uploaded_file is None:
        raise ValueError("Please select an image file to upload.")

    if uploaded_file.size > MAX_PUBLIC_IMAGE_BYTES:
        raise ValueError("Image file exceeds the maximum allowed size of 5 MB.")

    orig_name = (getattr(uploaded_file, "name", "") or "").lower()
    ext = os.path.splitext(orig_name)[1]
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Unsupported file format. Allowed formats: JPG, JPEG, PNG, and WebP.")

    raw_bytes = uploaded_file.read()
    if len(raw_bytes) > MAX_PUBLIC_IMAGE_BYTES:
        raise ValueError("Image file exceeds the maximum allowed size of 5 MB.")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            pil_format = (img.format or "").upper()
            if pil_format not in ALLOWED_PIL_FORMATS:
                raise ValueError("Invalid image content. Only JPG, PNG, and WebP images are supported.")

            out_ext, save_format = ALLOWED_PIL_FORMATS[pil_format]
            # Normalize mode for JPEG
            if save_format == "JPEG" and img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            elif save_format in ("PNG", "WEBP") and img.mode not in ("RGB", "RGBA", "L", "LA"):
                img = img.convert("RGBA")

            # Constrain extreme dimensions while preserving aspect ratio (max 2400px)
            max_dim = 2400
            if img.width > max_dim or img.height > max_dim:
                img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

            out_buf = io.BytesIO()
            save_kwargs = {"quality": 88} if save_format in ("JPEG", "WEBP") else {"optimize": True}
            img.save(out_buf, format=save_format, **save_kwargs)
            clean_bytes = out_buf.getvalue()
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError, Exception) as exc:
        raise ValueError(f"Uploaded file is not a valid image: {exc}")

    draft_dir = _media_root() / "public_site" / "drafts"
    draft_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{slot.slot_key}_{uuid.uuid4().hex}.{out_ext}"
    rel_path = f"public_site/drafts/{filename}"
    dest = _media_root() / rel_path
    dest.write_bytes(clean_bytes)

    old_draft = slot.draft_image_path
    slot.draft_image_path = rel_path
    if alt_text is not None:
        slot.draft_alt_text = alt_text.strip()[:255]
    slot.save(update_fields=["draft_image_path", "draft_alt_text", "updated_at"])

    if old_draft and old_draft != rel_path:
        _delete_rel_file(old_draft)

    return rel_path


def publish_draft_image(slot: PublicSiteImage, actor=None) -> str:
    """
    Atomically promotes the current draft image to published status while preserving
    the previous published image for rollback/restore.
    """
    if not slot.draft_image_path:
        raise ValueError("No preview draft image is staged for publishing.")

    draft_abs = _safe_resolve_media_path(slot.draft_image_path)
    if not draft_abs or not draft_abs.exists():
        raise ValueError("Staged preview image file could not be found. Please upload again.")

    pub_dir = _media_root() / "public_site" / "published"
    pub_dir.mkdir(parents=True, exist_ok=True)

    ext = draft_abs.suffix.lstrip(".") or "webp"
    pub_filename = f"{slot.slot_key}_{uuid.uuid4().hex}.{ext}"
    pub_rel = f"public_site/published/{pub_filename}"
    pub_abs = _media_root() / pub_rel

    shutil.copy2(draft_abs, pub_abs)

    with transaction.atomic():
        old_published = slot.published_image_path
        old_previous = slot.previous_image_path

        slot.previous_image_path = old_published
        slot.published_image_path = pub_rel
        if slot.draft_alt_text:
            slot.alt_text = slot.draft_alt_text
        slot.draft_image_path = ""
        slot.draft_alt_text = ""
        slot.updated_by = actor
        slot.published_at = timezone.now()
        slot.save()

    # Clean up temporary draft file and any superseded historical file beyond previous_image_path
    _delete_rel_file(str(draft_abs.relative_to(_media_root())).replace("\\", "/"))
    if old_previous and old_previous != slot.previous_image_path and old_previous != slot.published_image_path:
        _delete_rel_file(old_previous)

    return pub_rel


def cancel_draft_image(slot: PublicSiteImage) -> None:
    """Discards any staged draft preview without altering the currently published image."""
    old_draft = slot.draft_image_path
    slot.draft_image_path = ""
    slot.draft_alt_text = ""
    slot.save(update_fields=["draft_image_path", "draft_alt_text", "updated_at"])
    if old_draft:
        _delete_rel_file(old_draft)


def restore_previous_image(slot: PublicSiteImage, actor=None, to_default: bool = False) -> None:
    """Restores the previous published image or reverts to the default clinic image."""
    with transaction.atomic():
        current_pub = slot.published_image_path
        if to_default or not slot.previous_image_path:
            slot.previous_image_path = current_pub
            slot.published_image_path = ""
        else:
            prev_abs = _safe_resolve_media_path(slot.previous_image_path)
            if not prev_abs or not prev_abs.exists():
                slot.previous_image_path = current_pub
                slot.published_image_path = ""
            else:
                slot.published_image_path, slot.previous_image_path = slot.previous_image_path, current_pub
        slot.updated_by = actor
        slot.published_at = timezone.now()
        slot.save()


def get_public_site_images_context() -> dict:
    """
    Returns a dictionary keyed by slot_key with resolved public URLs, fallback URLs,
    alt texts, and draft/previous metadata for both public pages and Admin Portal.
    """
    slots = ensure_public_image_slots()
    result = {}
    for s in slots:
        pub_abs = _safe_resolve_media_path(s.published_image_path)
        has_custom = bool(s.published_image_path and pub_abs and pub_abs.exists())
        version_ts = int(s.published_at.timestamp()) if s.published_at else int(s.updated_at.timestamp())
        public_url = (
            f"{reverse('serve_public_site_image', args=[s.slot_key])}?v={version_ts}"
            if has_custom
            else s.fallback_url
        )

        draft_abs = _safe_resolve_media_path(s.draft_image_path)
        has_draft = bool(s.draft_image_path and draft_abs and draft_abs.exists())
        draft_url = (
            f"{reverse('admin_public_image_draft', args=[s.slot_key])}?v={int(s.updated_at.timestamp())}"
            if has_draft
            else ""
        )

        prev_abs = _safe_resolve_media_path(s.previous_image_path)
        has_previous = bool(s.previous_image_path and prev_abs and prev_abs.exists())

        result[s.slot_key] = {
            "slot_key": s.slot_key,
            "title": s.title,
            "alt": s.alt_text,
            "url": public_url,
            "fallback_url": s.fallback_url,
            "is_custom": has_custom,
            "has_draft": has_draft,
            "draft_url": draft_url,
            "has_previous": has_previous,
            "published_at": s.published_at,
        }
    return result
