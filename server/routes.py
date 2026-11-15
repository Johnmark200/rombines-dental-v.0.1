# ===========================================================================
# 4. APPOINTMENTS
# ===========================================================================

@blueprint.get("/appointments")
@require_permission("view_appointments_own")
def appointments_list():
    user = current_user()
    now = db_mod.now()
    if user["role_id"] == rbac.ROLE_PATIENT:
        rows = current_app.db.fetchall(
            "SELECT a.*, p.display_name AS patient_name, d.display_name AS dentist_name "
            "FROM appointments a "
            "JOIN patients p ON p.user_id = a.patient_id "
            "JOIN dentists d ON d.user_id = a.dentist_id "
            "WHERE a.patient_id = ? ORDER BY a.requested_at DESC LIMIT 200",
            (user["id"],),
        )
    elif user["role_id"] == rbac.ROLE_DENTIST:
        rows = current_app.db.fetchall(
            "SELECT a.*, pat.display_name AS patient_name, d.display_name AS dentist_name "
            "FROM appointments a "
            "JOIN patients pat ON pat.user_id = a.patient_id "
            "JOIN dentists d ON d.user_id = a.dentist_id "
            "WHERE a.dentist_id = ? ORDER BY a.requested_at DESC LIMIT 200",
            (user["id"],),
        )
    else:
        rows = current_app.db.fetchall(
            "SELECT a.*, p.display_name AS patient_name, d.display_name AS dentist_name "
            "FROM appointments a "
            "JOIN patients p ON p.user_id = a.patient_id "
            "JOIN dentists d ON d.user_id = a.dentist_id "
            "ORDER BY a.requested_at DESC LIMIT 200",
        )
    return _ok({"status": "ok", "rows": rows})


@blueprint.post("/appointments")
@require_permission("book_appointments")
def appointments_create():
    body = _json_body()
    patient_id = body.get("patient_id")
    dentist_id = body.get("dentist_id")
    clinic_id = body.get("clinic_id")
    service = (body.get("service") or "").strip()
    reason = (body.get("reason") or "").strip()
    if not service or len(service) < 3:
        return _bad_request("A treatment service is required.")
    if not patient_id or not _valid_id(str(patient_id)):
        return _bad_request("A valid patient is required.")
    if not dentist_id or not _valid_id(str(dentist_id)):
        return _bad_request("A valid dentist is required.")
    if not clinic_id or not _valid_id(str(clinic_id)):
        return _bad_request("A valid clinic is required.")

    patient = current_app.db.query_one(
        "SELECT role_id FROM users WHERE id = ?", (patient_id,)
    )
    if patient is None:
        return _not_found("Patient not found.")
    if patient["role_id"] != rbac.ROLE_PATIENT:
        return _forbidden("Only a patient may book an appointment.")

    # Ensure the dentist is licensed and available.
    dentist = current_app.db.query_one(
        "SELECT id FROM users WHERE id = ? AND role_id = ?", (dentist_id, rbac.ROLE_DENTIST)
    )
    if dentist is None:
        return _forbidden("That dentist is not available.")

    appointment_id = uuid.uuid4().hex
    current_app.db.execute(
        "INSERT INTO appointments (id, patient_id, dentist_id, clinic_id, service, reason, status) "
        "VALUES (?, ?, ?, ?, ?, ?, 'requested')",
        (appointment_id, patient_id, dentist_id, clinic_id, service, reason),
    )
    current_app.db.commit()

    current_app.db.record_activity(patient_id, "appointment_requested", f"service={service}")
    return _ok({"status": "ok", "id": appointment_id, "message": "Appointment request recorded."}, "Appointment request recorded.", 201)


@blueprint.patch("/appointments/<appointment_id>")
@require_permission("update_appointment_status")
def appointments_update(appointment_id: str):
    body = _json_body()
    status = (body.get("status") or "").strip()
    if status not in ("requested", "confirmed", "completed", "cancelled"):
        return _bad_request("A valid appointment status is required.")
    row = current_app.db.query_one(
        "SELECT patient_id, dentist_id, clinic_id FROM appointments WHERE id = ?", (appointment_id,)
    )
    if row is None:
        return _not_found("Appointment not found.")
    current_app.db.execute(
        "UPDATE appointments SET status = ?, updated_at = datetime('now') WHERE id = ?",
        (status, appointment_id),
    )
    current_app.db.commit()
    current_app.db.record_activity(row["patient_id"], "appointment_status_changed", f"new_status={status}")
    return _ok({"status": "ok", "id": appointment_id, "status": status})


# ===========================================================================
# 5. DENTAL RECORDS (clinical)
# ===========================================================================

@blueprint.get("/records")
@require_permission("view_clinical_records_patient")
def records_list():
    user = current_user()
    if user["role_id"] == rbac.ROLE_PATIENT:
        rows = current_app.db.fetchall(
            "SELECT d.*, dent.display_name AS dentist_name, "
            "CASE WHEN d.patient_viewable = 1 THEN 1 ELSE 0 END AS viewable_by_patient "
            "FROM dental_records d "
            "JOIN users dent ON dent.id = d.dentist_id "
            "WHERE d.patient_id = ? AND (d.patient_viewable = 1 OR d.created_by = ?) "
            "ORDER BY d.created_at DESC LIMIT 200",
            (user["id"], user["id"]),
        )
        # A patient can only *see* authorized records, never create/edit.
        rows = [r for r in rows if r["viewable_by_patient"] or r["created_by"] == user["id"]]
        return _ok({"status": "ok", "rows": rows})
    elif user["role_id"] in (rbac.ROLE_DENTIST, rbac.ROLE_STAFF, rbac.ROLE_ADMIN):
        # Dentists/staff can view the authorized clinical records for their
        # assigned patients (clinical purpose). Restrict to authorized dental
        # records the provider is permitted to see.
        rows = current_app.db.fetchall(
            "SELECT d.*, pat.display_name AS patient_name, dent.display_name AS dentist_name "
            "FROM dental_records d "
            "JOIN users pat ON pat.id = d.patient_id "
            "JOIN users dent ON dent.id = d.dentist_id "
            "WHERE d.dentist_id = ? ORDER BY d.created_at DESC LIMIT 200",
            (user["id"],),
        )
        return _ok({"status": "ok", "rows": rows})
    return _forbidden("Access denied.")


@blueprint.post("/records")
@require_permission("create_clinical_records")
def records_create():
    body = _json_body()
    patient_id = body.get("patient_id")
    title = (body.get("title") or "").strip()
    content = body.get("content") or ""
    record_type = (body.get("record_type") or "").strip()
    if not title or len(title) < 3:
        return _bad_request("A record title is required.")
    if not content or len(content) < 10:
        return _bad_request("Clinical content must be at least 10 characters.")
    if not patient_id or not _valid_id(str(patient_id)):
        return _bad_request("A valid patient is required.")

    patient = current_app.db.query_one(
        "SELECT role_id FROM users WHERE id = ?", (patient_id,)
    )
    if patient is None:
        return _not_found("Patient not found.")
    if patient["role_id"] != rbac.ROLE_PATIENT:
        return _forbidden("Only a patient may have records associated.")

    # Authorization: only a licensed dentist (or admin with explicit clinical
    # approval) may author a clinical record.
    actor = current_user()
    actor_role = rbac.normalize_role(actor.get("role") or "")
    if not (actor_role == rbac.ROLE_DENTIST or has_permission(actor_role, "create_clinical_records")):
        return _forbidden("Only licensed dental providers may create clinical records.")

    record_id = uuid.uuid4().hex
    current_app.db.execute(
        "INSERT INTO dental_records (id, patient_id, dentist_id, record_type, title, content, created_by, patient_viewable) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
        (record_id, patient_id, actor["id"], record_type, title, content, actor["id"]),
    )
    current_app.db.commit()
    current_app.db.record_activity(patient_id, "clinical_record_created", f"type={record_type}")
    return _ok({"status": "ok", "id": record_id, "message": "Clinical record created and authorized."}, "Record created.", 201)


@blueprint.patch("/records/<record_id>")
@require_permission("edit_clinical_records")
def records_update(record_id: str):
    body = _json_body()
    key = None
    if "title" in body and body["title"]:
        key = "title"
    elif "content" in body and body["content"]:
        key = "content"
    if key is None:
        return _bad_request("Provide title or content to update.")

    row = current_app.db.query_one(
        "SELECT patient_id, dentist_id, created_by FROM dental_records WHERE id = ?", (record_id,)
    )
    if row is None:
        return _not_found("Record not found.")

    actor = current_user()
    actor_role = rbac.normalize_role(actor.get("role") or "")
    # Patients cannot edit clinical records (matrix explicitly denies).
    if actor_role != rbac.ROLE_DENTIST and not has_permission(actor_role, "edit_clinical_records"):
        return _forbidden("Only licensed dental providers may edit clinical records.")

    sets = []
    vals = []
    if "title" in body and body["title"]:
        sets.append("title = ?"); vals.append(str(body["title"]).strip())
    if "content" in body and body["content"]:
        sets.append("content = ?"); vals.append(str(body["content"]))
    if "record_type" in body and body["record_type"]:
        sets.append("record_type = ?"); vals.append(str(body["record_type"]).strip())
    vals.append(record_id)

    current_app.db.execute(
        f"UPDATE dental_records SET {', '.join(sets)}, updated_at = datetime('now') WHERE id = ?",
        tuple(vals),
    )
    current_app.db.commit()
    current_app.db.record_activity(row["patient_id"], "clinical_record_updated", f"field={key}")
    return _ok({"status": "ok", "id": record_id, "message": "Clinical record updated."})


# ===========================================================================
# 6. DASHBOARDS (role-appropriate frontends)
# ===========================================================================

def _dashboards_layout():
    """Return the role-appropriate dashboard HTML template name."""
    role = current_role() or ""
    role = normalize_role(role)
    if role == ROLE_ADMIN:
        return "admin_dashboard.html"
    if role == ROLE_DENTIST:
        return "dentist_dashboard.html"
    if role == ROLE_STAFF:
        return "staff_dashboard.html"
    if role == ROLE_PATIENT:
        return "patient_dashboard.html"
    return "dashboard.html"


@blueprint.get("/dashboard")
def dashboard():
    user = current_user()
    if user is None:
        return redirect("/signin.html")
    role = normalize_role(current_role() or "")
    template = _dashboards_layout()
    # Pass an ephemeral data dictionary to the template; no secrets.
    return current_app.jinja_env.get_template(template).render(
        user=user,
        role=role,
        support=current_app.config.get("SUPPORT", {}),
    )


@blueprint.get("/dashboard/admin")
@require_permission("manage_system_settings")
def admin_dashboard():
    return _render_dashboard("admin_dashboard.html")


@blueprint.get("/dashboard/dentist")
@require_permission("manage_appointments_provider")
def dentist_dashboard():
    return _render_dashboard("dentist_dashboard.html", extra={"role": "dentist"})


@blueprint.get("/dashboard/staff")
@require_permission("manage_appointments_provider")
def staff_dashboard():
    return _render_dashboard("staff_dashboard.html")


@blueprint.get("/dashboard/patient")
@require_permission("manage_appointments_patient")
def patient_dashboard():
    return _render_dashboard("patient_dashboard.html")


def _render_dashboard(template_name: str, extra: Optional[dict] = None):
    user = current_user()
    if user is None:
        return redirect("/signin.html")
    view = {"user": user, "role": normalize_role(current_role() or "")}
    if extra:
        view.update(extra)
    return current_app.jinja_env.get_template(template_name).render(**view)


# ===========================================================================
# Helper: resolve the current Flask app (used by route functions)
# ===========================================================================

def app_of() -> Flask:
    return current_app
