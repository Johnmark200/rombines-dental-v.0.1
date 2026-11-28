"""
Pure-Python PDF generator and report views for the Staff Portal.
Zero external dependencies required (works directly with standard library).
"""
import io
import re
from collections import Counter
from datetime import datetime, timedelta

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseBadRequest
from django.utils import timezone

from accounts.decorators import staff_required
from accounts.models import User
from appointments.models import Appointment
from audit.models import log_activity
from dental_records.models import DentalRecord
from patients.models import PatientProfile


class PDFDocument:
    """
    Lightweight, pure-Python PDF 1.4 document builder.
    Produces valid, high-compatibility PDF files without external libraries.
    Page dimensions: A4 (595.28 x 841.89 points).
    """

    WIDTH = 595.28
    HEIGHT = 841.89
    MARGIN_LEFT = 40.0
    MARGIN_RIGHT = 40.0
    MARGIN_TOP = 45.0
    MARGIN_BOTTOM = 45.0

    def __init__(self, title="Document"):
        self.title = title
        self.pages = []
        self.current_stream = []
        self.y = self.HEIGHT - self.MARGIN_TOP
        self.new_page()

    def new_page(self):
        if self.current_stream:
            self.pages.append("".join(self.current_stream))
        self.current_stream = []
        self.y = self.HEIGHT - self.MARGIN_TOP

    def check_space(self, needed_height):
        """If remaining vertical space is less than needed, start a new page."""
        if (self.y - needed_height) < self.MARGIN_BOTTOM:
            self.new_page()

    def _clean_text(self, text):
        if text is None:
            return ""
        s = str(text)
        # Normalize newlines and replace uncommon chars with standard ascii
        s = s.replace("\r\n", " ").replace("\n", " ").replace("\t", " ")
        s = s.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
        s = s.replace("—", "-").replace("–", "-").replace("•", "*")
        s = s.encode("latin-1", errors="replace").decode("latin-1")
        # Escape parenthesis and backslashes for PDF string literal
        s = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        return s

    def draw_rect(self, x, y, w, h, fill_rgb=None, stroke_rgb=None, line_width=1.0):
        cmd = f"{line_width:.2f} w\n"
        if stroke_rgb:
            r, g, b = stroke_rgb
            cmd += f"{r:.3f} {g:.3f} {b:.3f} RG\n"
        if fill_rgb:
            r, g, b = fill_rgb
            cmd += f"{r:.3f} {g:.3f} {b:.3f} rg\n"
        cmd += f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re "
        if fill_rgb and stroke_rgb:
            cmd += "B\n"
        elif fill_rgb:
            cmd += "f\n"
        elif stroke_rgb:
            cmd += "S\n"
        self.current_stream.append(cmd)

    def draw_line(self, x1, y1, x2, y2, rgb=(0.7, 0.7, 0.7), line_width=0.75):
        r, g, b = rgb
        self.current_stream.append(
            f"{line_width:.2f} w {r:.3f} {g:.3f} {b:.3f} RG {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S\n"
        )

    def draw_text(self, text, x, y, font="F1", size=10, rgb=(0.1, 0.1, 0.1)):
        clean = self._clean_text(text)
        r, g, b = rgb
        self.current_stream.append(
            f"{r:.3f} {g:.3f} {b:.3f} rg BT /{font} {size:.1f} Tf {x:.2f} {y:.2f} Td ({clean}) Tj ET\n"
        )

    def add_header(self, title, subtitle=""):
        """Draws a professional top clinic banner."""
        banner_height = 54
        # Navy blue banner
        self.draw_rect(0, self.HEIGHT - banner_height, self.WIDTH, banner_height, fill_rgb=(0.063, 0.173, 0.243))
        # Gold/coral highlight bar
        self.draw_rect(0, self.HEIGHT - banner_height - 3, self.WIDTH, 3, fill_rgb=(0.788, 0.427, 0.384))
        
        # Clinic Logo text
        self.draw_text("ROMBINES DENTAL CLINIC", self.MARGIN_LEFT, self.HEIGHT - 24, font="F2", size=14, rgb=(1, 1, 1))
        self.draw_text("Confident care for every smile • Cloud Healthcare System", self.MARGIN_LEFT, self.HEIGHT - 38, font="F3", size=8.5, rgb=(0.85, 0.9, 0.92))
        
        self.y = self.HEIGHT - banner_height - 24
        
        # Document title
        self.draw_text(title, self.MARGIN_LEFT, self.y, font="F2", size=14, rgb=(0.063, 0.173, 0.243))
        self.y -= 14
        if subtitle:
            self.draw_text(subtitle, self.MARGIN_LEFT, self.y, font="F1", size=9, rgb=(0.35, 0.45, 0.45))
            self.y -= 12
        self.draw_line(self.MARGIN_LEFT, self.y, self.WIDTH - self.MARGIN_RIGHT, self.y, rgb=(0.8, 0.8, 0.8), line_width=1)
        self.y -= 14

    def add_section_title(self, title):
        self.check_space(30)
        self.draw_rect(self.MARGIN_LEFT, self.y - 14, self.WIDTH - (self.MARGIN_LEFT + self.MARGIN_RIGHT), 18, fill_rgb=(0.95, 0.96, 0.97))
        self.draw_rect(self.MARGIN_LEFT, self.y - 14, 4, 18, fill_rgb=(0.243, 0.467, 0.455)) # teal indicator
        self.draw_text(title.upper(), self.MARGIN_LEFT + 10, self.y - 10, font="F2", size=9.5, rgb=(0.063, 0.173, 0.243))
        self.y -= 24

    def add_key_values(self, pairs):
        """Renders grid of 2-column or 4-column key/value badges."""
        row_height = 16
        col_width = (self.WIDTH - self.MARGIN_LEFT - self.MARGIN_RIGHT) / 2
        for i in range(0, len(pairs), 2):
            self.check_space(row_height + 4)
            p1 = pairs[i]
            self.draw_text(f"{p1[0]}:", self.MARGIN_LEFT, self.y, font="F2", size=8.5, rgb=(0.3, 0.35, 0.4))
            self.draw_text(str(p1[1]), self.MARGIN_LEFT + 95, self.y, font="F1", size=8.5, rgb=(0.08, 0.1, 0.12))

            if i + 1 < len(pairs):
                p2 = pairs[i + 1]
                x2 = self.MARGIN_LEFT + col_width
                self.draw_text(f"{p2[0]}:", x2, self.y, font="F2", size=8.5, rgb=(0.3, 0.35, 0.4))
                self.draw_text(str(p2[1]), x2 + 95, self.y, font="F1", size=8.5, rgb=(0.08, 0.1, 0.12))

            self.y -= row_height
        self.y -= 6

    def add_table(self, headers, rows, col_widths):
        """Renders a data table with auto header and alternating rows."""
        row_height = 18
        table_width = sum(col_widths)
        
        self.check_space(row_height * 2)
        
        # Header Row
        self.draw_rect(self.MARGIN_LEFT, self.y - row_height + 4, table_width, row_height, fill_rgb=(0.063, 0.173, 0.243))
        cx = self.MARGIN_LEFT
        for idx, (h, w) in enumerate(zip(headers, col_widths)):
            self.draw_text(h, cx + 4, self.y - 8, font="F2", size=8, rgb=(1, 1, 1))
            cx += w
        self.y -= row_height

        # Data Rows
        for r_idx, row in enumerate(rows):
            self.check_space(row_height + 2)
            bg = (0.97, 0.98, 0.98) if (r_idx % 2 == 1) else (1, 1, 1)
            self.draw_rect(self.MARGIN_LEFT, self.y - row_height + 4, table_width, row_height, fill_rgb=bg, stroke_rgb=(0.88, 0.88, 0.88), line_width=0.4)
            cx = self.MARGIN_LEFT
            for c_idx, (val, w) in enumerate(zip(row, col_widths)):
                txt = self._truncate(str(val or "-"), int(w / 4.8))
                self.draw_text(txt, cx + 4, self.y - 8, font="F1", size=7.5, rgb=(0.1, 0.12, 0.15))
                cx += w
            self.y -= row_height
        self.y -= 8

    def _truncate(self, text, max_len):
        if len(text) > max_len:
            return text[: max_len - 2] + ".."
        return text

    def add_card(self, title, subtitle, content_blocks):
        """Adds a structured clinical card for dental records."""
        needed = 24 + len(content_blocks) * 16
        self.check_space(needed)

        card_width = self.WIDTH - self.MARGIN_LEFT - self.MARGIN_RIGHT
        self.draw_rect(self.MARGIN_LEFT, self.y - 18, card_width, 18, fill_rgb=(0.91, 0.94, 0.95), stroke_rgb=(0.75, 0.82, 0.85), line_width=0.6)
        self.draw_text(title, self.MARGIN_LEFT + 6, self.y - 13, font="F2", size=8.5, rgb=(0.063, 0.173, 0.243))
        self.draw_text(subtitle, self.WIDTH - self.MARGIN_RIGHT - 180, self.y - 13, font="F3", size=7.5, rgb=(0.3, 0.4, 0.45))
        self.y -= 22

        for label, text in content_blocks:
            lines = self._wrap_text(text, 105)
            self.check_space(14 * len(lines))
            self.draw_text(f"{label}:", self.MARGIN_LEFT + 8, self.y, font="F2", size=8, rgb=(0.243, 0.467, 0.455))
            for line_idx, line in enumerate(lines):
                if line_idx == 0:
                    self.draw_text(line, self.MARGIN_LEFT + 90, self.y, font="F1", size=8, rgb=(0.1, 0.1, 0.1))
                else:
                    self.y -= 11
                    self.draw_text(line, self.MARGIN_LEFT + 90, self.y, font="F1", size=8, rgb=(0.1, 0.1, 0.1))
            self.y -= 13
        self.y -= 6

    def _wrap_text(self, text, max_chars):
        if not text:
            return ["None"]
        words = str(text).split()
        lines = []
        cur = []
        cur_len = 0
        for w in words:
            if cur_len + len(w) + 1 > max_chars:
                lines.append(" ".join(cur))
                cur = [w]
                cur_len = len(w)
            else:
                cur.append(w)
                cur_len += len(w) + 1
        if cur:
            lines.append(" ".join(cur))
        return lines or ["None"]

    def build(self):
        """Compiles standard PDF 1.4 byte payload."""
        if self.current_stream:
            self.pages.append("".join(self.current_stream))
        if not self.pages:
            self.pages = [""]

        num_pages = len(self.pages)

        # Append footers to each page stream
        completed_pages = []
        for p_idx, stream_str in enumerate(self.pages, start=1):
            footer_stream = (
                f"0.5 0.5 0.5 RG 0.5 w {self.MARGIN_LEFT:.2f} {self.MARGIN_BOTTOM:.2f} m "
                f"{self.WIDTH - self.MARGIN_RIGHT:.2f} {self.MARGIN_BOTTOM:.2f} l S\n"
                f"0.4 0.4 0.4 rg BT /F3 7.5 Tf {self.MARGIN_LEFT:.2f} {self.MARGIN_BOTTOM - 12:.2f} Td "
                f"(Rombines Dental Clinic - Official Medical Record - Confidential) Tj ET\n"
                f"0.4 0.4 0.4 rg BT /F1 7.5 Tf {self.WIDTH - self.MARGIN_RIGHT - 65:.2f} {self.MARGIN_BOTTOM - 12:.2f} Td "
                f"(Page {p_idx} of {num_pages}) Tj ET\n"
            )
            completed_pages.append(stream_str + footer_stream)

        page_obj_ids = []
        content_obj_ids = []
        next_id = 6
        for _ in range(num_pages):
            page_obj_ids.append(next_id)
            content_obj_ids.append(next_id + 1)
            next_id += 2

        out = bytearray(b"%PDF-1.4\n")
        offsets = [0]

        def write_obj(content):
            offsets.append(len(out))
            out.extend(f"{len(offsets)-1} 0 obj\n".encode("latin-1"))
            out.extend(content)
            out.extend(b"\nendobj\n")

        # 1: Catalog
        write_obj(b"<< /Type /Catalog /Pages 2 0 R >>")
        # 2: Pages
        kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
        write_obj(f"<< /Type /Pages /Kids [{kids}] /Count {num_pages} >>".encode("latin-1"))
        # 3, 4, 5: Standard 14 PDF Type1 Fonts (Universal support)
        write_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
        write_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
        write_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique >>")

        for i in range(num_pages):
            pid = page_obj_ids[i]
            cid = content_obj_ids[i]
            write_obj(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.WIDTH:.2f} {self.HEIGHT:.2f}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> /Contents {cid} 0 R >>".encode("latin-1")
            )
            stream_data = completed_pages[i].encode("latin-1", errors="replace")
            write_obj(f"<< /Length {len(stream_data)} >>\nstream\n".encode("latin-1") + stream_data + b"\nendstream")

        xref_offset = len(out)
        out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("latin-1"))
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
        out.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("latin-1"))
        return bytes(out)


def _week_bounds(raw):
    """Calculates Monday to Sunday for the specified date string (YYYY-MM-DD) or current date."""
    if raw:
        day = datetime.strptime(raw, "%Y-%m-%d").date()
    else:
        day = timezone.localdate()
    start = day - timedelta(days=day.weekday())
    return start, start + timedelta(days=6)


def _user_name(user):
    if not user:
        return "N/A"
    full = user.get_full_name()
    return full if full else user.username


@staff_required
def weekly_report_pdf(request):
    """
    Generates weekly PDF report of clinic appointments, queues, and activity.
    """
    week_param = request.GET.get("week")
    try:
        start_date, end_date = _week_bounds(week_param)
    except ValueError:
        return HttpResponseBadRequest("Invalid week format. Please use YYYY-MM-DD.")

    doc = PDFDocument(title=f"Weekly Report - {start_date}")
    doc.add_header(
        "WEEKLY CLINIC OPERATIONS REPORT",
        f"Period: {start_date.strftime('%B %d, %Y')} to {end_date.strftime('%B %d, %Y')} | Generated: {timezone.localtime().strftime('%b %d, %Y %I:%M %p')} by {_user_name(request.user)}"
    )

    # Fetch data
    appts = list(
        Appointment.objects.select_related("patient", "dentist")
        .filter(preferred_date__range=(start_date, end_date))
        .order_by("preferred_date", "queue_number", "created_at")
    )
    new_requests = Appointment.objects.filter(created_at__date__range=(start_date, end_date)).count()
    new_patients = PatientProfile.objects.filter(created_at__date__range=(start_date, end_date)).count()
    records_count = DentalRecord.objects.filter(created_at__date__range=(start_date, end_date)).count()

    status_counts = Counter(a.get_status_display() for a in appts)

    # 1. Executive Summary
    doc.add_section_title("1. Executive Activity Summary")
    summary_pairs = [
        ("Scheduled Appointments", len(appts)),
        ("New Appointment Requests", new_requests),
        ("Newly Registered Patients", new_patients),
        ("Clinical Records Authored", records_count),
        ("Confirmed & Queued", status_counts.get("Confirmed", 0)),
        ("Pending Review", status_counts.get("Under Review", 0) + status_counts.get("Pending", 0)),
        ("Completed Visits", status_counts.get("Completed", 0)),
        ("Cancelled / No Show", status_counts.get("Cancelled", 0) + status_counts.get("No Show", 0)),
    ]
    doc.add_key_values(summary_pairs)

    # 2. Appointment Schedule Table
    doc.add_section_title("2. Weekly Appointments & Queue Schedule")
    if appts:
        headers = ["Ref #", "Patient Name", "Date", "Preferred Time", "Service", "Status", "Queue", "Dentist"]
        col_widths = [62, 90, 56, 75, 95, 55, 34, 48]
        rows = []
        for a in appts:
            queue_str = Appointment.format_queue_number(a.queue_number) or "-"
            rows.append([
                a.appointment_ref,
                _user_name(a.patient),
                a.preferred_date.strftime("%b %d"),
                a.preferred_time,
                a.service,
                a.get_status_display(),
                queue_str,
                _user_name(a.dentist),
            ])
        doc.add_table(headers, rows, col_widths)
    else:
        doc.draw_text("No appointments found scheduled within this calendar week.", doc.MARGIN_LEFT, doc.y - 12, font="F3", size=9, rgb=(0.5, 0.5, 0.5))
        doc.y -= 20

    log_activity(
        "GENERATE_WEEKLY_REPORT_PDF",
        user=request.user,
        entity_type="Report",
        entity_id=f"{start_date}",
        details=f"Generated weekly PDF report from {start_date} to {end_date}",
        request=request
    )

    pdf_bytes = doc.build()
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="rombines-weekly-report-{start_date}.pdf"'
    return resp


@login_required
def patient_records_pdf(request):
    """
    Generates a compiled PDF dossier of patient records:
    Enforces F-05, F-06, and F-12:
    - Bulk registry exports (when `?patient_id=` is omitted) are strictly restricted to
      Clinic Administrators and Superadmins, require an explicit `?purpose=...` or `?confirm_bulk=1`,
      are rate-limited, and log an audit record for every exported patient profile.
    - Front-desk staff (`role=staff`) can only export single-patient administrative summaries
      (sensitive `allergies`, `medical_history`, and `clinical_notes` are redacted).
    - Dentists (`role=dentist`) can export clinical dossiers for patients assigned to their care
      (or via recorded break-glass reason).
    - Patients (`role=patient`) can export their own personal dossier (RA 10173 data portability).
    """
    from django.http import HttpResponseForbidden, JsonResponse
    from config.security import (
        check_and_increment_rate_limit,
        check_clinical_access_or_break_glass,
    )

    user = request.user
    is_admin_level = bool(user.is_admin or user.is_superadmin)
    is_dentist_user = bool(user.is_dentist)
    is_staff_only = bool(getattr(user, "role", None) == User.ROLE_STAFF and not is_admin_level)
    is_patient_user = bool(user.is_patient and not (is_admin_level or is_dentist_user or is_staff_only))

    if not (is_admin_level or is_dentist_user or is_staff_only or is_patient_user):
        return HttpResponseForbidden("Access Denied.")

    # F-06: Rate-limit PDF dossier exports per user (max 10 exports per 15 minutes)
    export_limited, _ = check_and_increment_rate_limit(
        "pdf_dossier_export", f"user:{user.id}", limit=10, window_seconds=900
    )
    if export_limited:
        return HttpResponse(
            "Export rate limit exceeded. Please wait before generating additional patient exports.",
            status=429,
            content_type="text/plain",
        )

    patient_id_filter = (request.GET.get("patient_id") or "").strip()
    if patient_id_filter.lower() in ("all", "all-patients", "*"):
        patient_id_filter = ""
    export_purpose = (request.GET.get("purpose") or request.GET.get("reason") or "Administrative/Clinical Review").strip()[:200]

    # Patients may only export their own profile
    if is_patient_user:
        own_profile = getattr(user, "patient_profile", None)
        if not own_profile:
            return HttpResponseForbidden("Patient profile not found.")
        patient_id_filter = own_profile.patient_id

    # F-06: Block bulk ("all patients") registry export for ordinary staff and dentists!
    if not patient_id_filter:
        if not is_admin_level:
            log_activity(
                "UNAUTHORIZED_BULK_EXPORT_BLOCKED",
                user=user,
                entity_type="Report",
                entity_id="ALL",
                details=f"Blocked bulk patient registry PDF export attempt by role='{user.role}'. Single patient_id is required.",
                request=request,
            )
            return HttpResponseForbidden(
                "Bulk export of the entire patient registry is restricted to Clinic Administrators. "
                "Please specify a single ?patient_id= parameter."
            )

    profiles = PatientProfile.objects.select_related("user").order_by("user__last_name", "user__first_name")
    if patient_id_filter:
        if patient_id_filter.isdigit():
            profiles = profiles.filter(id=int(patient_id_filter))
        else:
            profiles = profiles.filter(patient_id=patient_id_filter)

    profile_list = list(profiles)

    # F-05: If caller is a dentist, verify care-relationship assignment (or break-glass override)
    if is_dentist_user and not is_admin_level:
        for prof in profile_list:
            if not check_clinical_access_or_break_glass(request, user, prof.user, target_label=prof.patient_id):
                return HttpResponseForbidden(
                    "Access Denied: Dentists may only export dossiers for patients assigned to their care."
                )

    include_clinical_phi = bool(is_admin_level or is_dentist_user or is_patient_user)

    doc = PDFDocument(title="Compiled Patient Records")
    scope_desc = (
        f"Patient ID: {patient_id_filter}"
        if patient_id_filter
        else f"Full Clinic Registry ({len(profile_list)} Patients Compiled)"
    )
    doc.add_header(
        "COMPILED PATIENT RECORDS & CLINICAL DOSSIER",
        f"Scope: {scope_desc} | Exported: {timezone.localtime().strftime('%b %d, %Y %I:%M %p')} by {_user_name(user)}"
    )

    if not profile_list:
        doc.draw_text("No patient records match the requested criteria.", doc.MARGIN_LEFT, doc.y - 15, font="F3", size=9)
        doc.y -= 25

    for idx, profile in enumerate(profile_list):
        u = profile.user
        if idx > 0:
            doc.new_page()

        # Patient Title Header
        doc.add_section_title(f"Patient Dossier: {_user_name(u)} ({profile.patient_id})")

        # Demographics & Contact
        dob_str = profile.date_of_birth.strftime("%B %d, %Y") if profile.date_of_birth else "Not recorded"
        emergency_str = f"{profile.emergency_contact_name} ({profile.emergency_contact_phone})" if profile.emergency_contact_name else "Not provided"
        profile_pairs = [
            ("Full Name", _user_name(u)),
            ("Patient ID", profile.patient_id),
            ("Email Address", u.email),
            ("Phone Number", u.phone or "Not provided"),
            ("Date of Birth", dob_str),
            ("Registered Since", profile.created_at.strftime("%b %d, %Y")),
            ("Home Address", profile.address or "Not provided"),
            ("Emergency Contact", emergency_str),
        ]
        if include_clinical_phi:
            profile_pairs.extend([
                ("Allergies", profile.allergies or "None reported"),
                ("Medical History", profile.medical_history or "None reported"),
            ])
        else:
            profile_pairs.extend([
                ("Allergies", "[Restricted to Clinical Personnel]"),
                ("Medical History", "[Restricted to Clinical Personnel]"),
            ])
        doc.add_key_values(profile_pairs)

        # Appointments History
        appts = Appointment.objects.filter(patient=u).select_related("dentist").order_by("-preferred_date")
        doc.draw_text("Appointment History", doc.MARGIN_LEFT, doc.y - 8, font="F2", size=9, rgb=(0.243, 0.467, 0.455))
        doc.y -= 14

        if appts.exists():
            headers = ["Ref #", "Date", "Service", "Status", "Queue", "Assigned Dentist"]
            col_widths = [75, 75, 140, 75, 50, 100]
            rows = []
            for a in appts:
                q_num = Appointment.format_queue_number(a.queue_number) or "-"
                rows.append([
                    a.appointment_ref,
                    a.preferred_date.strftime("%b %d, %Y"),
                    a.service,
                    a.get_status_display(),
                    q_num,
                    _user_name(a.dentist),
                ])
            doc.add_table(headers, rows, col_widths)
        else:
            doc.draw_text("No appointment history on file for this patient.", doc.MARGIN_LEFT, doc.y - 6, font="F3", size=8, rgb=(0.5, 0.5, 0.5))
            doc.y -= 16

        # Dental / Clinical Records (F-05/F-06: Redacted for administrative front-desk staff)
        doc.draw_text("Dental & Treatment Records", doc.MARGIN_LEFT, doc.y - 8, font="F2", size=9, rgb=(0.243, 0.467, 0.455))
        doc.y -= 16

        if include_clinical_phi:
            records = DentalRecord.objects.filter(patient=u).select_related("dentist").order_by("-created_at")
            if is_patient_user:
                records = records.filter(patient_viewable=True)
            if records.exists():
                for rec in records:
                    tooth_str = f"Tooth #{rec.tooth_number}" if rec.tooth_number else "General"
                    card_title = f"{rec.title} ({rec.get_record_type_display()})"
                    card_sub = f"{rec.created_at.strftime('%b %d, %Y')} • Dr. {_user_name(rec.dentist)} • {tooth_str}"
                    blocks = [
                        ("Clinical Notes", rec.clinical_notes),
                        ("Treatment Plan", rec.treatment_plan or "None outlined"),
                    ]
                    doc.add_card(card_title, card_sub, blocks)
            else:
                doc.draw_text("No clinical treatment records on file for this patient.", doc.MARGIN_LEFT, doc.y - 6, font="F3", size=8, rgb=(0.5, 0.5, 0.5))
                doc.y -= 16
        else:
            doc.draw_text(
                "Clinical treatment notes and dental records are restricted to licensed clinical providers.",
                doc.MARGIN_LEFT,
                doc.y - 6,
                font="F3",
                size=8,
                rgb=(0.5, 0.5, 0.5),
            )
            doc.y -= 16

        # F-06 & F-12: Record an individual audit trail entry for each exported patient dossier
        log_activity(
            "EXPORT_PATIENT_DOSSIER",
            user=user,
            entity_type="PatientProfile",
            entity_id=profile.patient_id,
            details=f"Exported PDF dossier for {profile.patient_id} (clinical_phi={include_clinical_phi}, purpose='{export_purpose}')",
            request=request,
        )

    log_activity(
        "GENERATE_PATIENT_RECORDS_PDF",
        user=user,
        entity_type="Report",
        entity_id=patient_id_filter or "ALL",
        details=f"Exported compilation of patient records ({len(profile_list)} records, purpose='{export_purpose}')",
        request=request
    )

    pdf_bytes = doc.build()
    filename_part = patient_id_filter if patient_id_filter else "all-patients"
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="rombines-patient-records-{filename_part}-{timezone.localdate()}.pdf"'
    return resp
