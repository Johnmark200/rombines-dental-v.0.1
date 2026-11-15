"""
server.rbac
-----------
Role-based access control (RBAC) enforcement for the Rombines Dental Clinic.

The permission matrix below is the authoritative authorization policy. Every
protected route must resolve against it. There are two enforcement layers that
must agree:

  1. Storage layer  -> the database role_id on `users` cannot be overwritten by a
     client. App roles are server-assigned only.
  2. Request layer  -> the WSGI/route middleware checks `current_user["role"]`
     against the matrix. A client can NEVER reach a protected handler without a
     valid session, and the session stores the role *read-only* (it is loaded
     from the database, never accepted from the client).

Permissions are granted **by role** and, where the matrix says "Only if
clinically authorized", the specific permission is stored in the patient's
record and checked before the action is allowed (see
`require_clinical_authorization` for the patient-facing gates).
"""

from __future__ import annotations

from typing import Iterable, List, Set

# Role name constants (the source of truth for role identity).
ROLE_ADMIN = "admin"
ROLE_DENTIST = "dentist"
ROLE_STAFF = "staff"
ROLE_PATIENT = "patient"

ALL_ROLES = frozenset({ROLE_ADMIN, ROLE_DENTIST, ROLE_STAFF, ROLE_PATIENT})


def normalize_role(role: str) -> str:
    """Accept 'admin', 'administrator', 'site_admin', 'root' -> ROLE_ADMIN etc."""
    mapping = {
        "admin": ROLE_ADMIN,
        "administrator": ROLE_ADMIN,
        "site_admin": ROLE_ADMIN,
        "root": ROLE_ADMIN,
        "dentist": ROLE_DENTIST,
        "doctor": ROLE_DENTIST,
        "dental_provider": ROLE_DENTIST,
        "staff": ROLE_STAFF,
        "secretary": ROLE_STAFF,
        "administrative": ROLE_STAFF,
        "receptionist": ROLE_STAFF,
        "patient": ROLE_PATIENT,
    }
    return mapping.get(str(role).strip().lower(), str(role).strip().lower())


# ---------------------------------------------------------------------------
# Permission matrix
# ---------------------------------------------------------------------------
#
# Keys are permission slugs (stable across the app). The trailing "_any" forms
# are convenience sets grouping disjoint actions.
#
# Adm | Det | Sta | Pat
#  Y   Y   Y   Y  = everyone
#  ~   ~   ~   ~  = never
#  *   *   *   *  = per-role value in the dict below
#
# "Only if clinically authorized" cells are enforced in the route layer by
# checking the patient's clinic-authorized flags on the dental_records row.
#
PERMISSION_MATRIX: dict[str, dict[str, bool]] = {
    # Account & user management -------------------------------------------------
    "manage_user_accounts":            {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: True,  ROLE_PATIENT: False},
    "manage_user_accounts_own":        {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: True,  ROLE_PATIENT: True},
    "assign_roles":                    {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: False},
    "manage_roles_admin_only":         {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: False},
    "manage_staff_and_dentists":       {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: True,  ROLE_PATIENT: False},
    "manage_patient_accounts":         {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: True,  ROLE_PATIENT: True},
    "view_patient_accounts_own":       {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: True,  ROLE_PATIENT: True},
    # Registrations -------------------------------------------------------------
    "register_patients":               {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: True},
    "self_register_patients":          {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: True},
    "register_patient_admin_only":     {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: False},
    # Appointments --------------------------------------------------------------
    "manage_appointments_admin":       {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: True,  ROLE_PATIENT: False},
    "manage_appointments_provider":    {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: False},
    "manage_appointments_patient":     {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: True},
    "book_appointments":               {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: True,  ROLE_PATIENT: True},
    "view_appointments_clinic":        {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: False},
    "view_appointments_own":           {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: True},
    "view_appointments_assigned":      {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: False},
    "update_appointment_status":       {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: False},
    # Clinical records ----------------------------------------------------------
    "create_clinical_records":         {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: False, ROLE_PATIENT: False},
    "edit_clinical_records":           {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: False, ROLE_PATIENT: False},
    "edit_clinical_records_authorized":{ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: False, ROLE_PATIENT: False},
    "view_clinical_records_patient":   {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: True},
    "view_clinical_records_authorized":{ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: False, ROLE_PATIENT: True},
    "view_clinical_record_history":    {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: True},
    "view_clinical_records_clinic":    {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: False},
    "never_view_clinical_records":     {ROLE_ADMIN: False, ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: True},
    "never_edit_clinical_records":     {ROLE_ADMIN: False, ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: True},
    # Reports -------------------------------------------------------------------
    "view_reports_admin":              {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: False},
    "view_reports_clinical":           {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: False, ROLE_PATIENT: False},
    "view_reports_operational":        {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: True,  ROLE_PATIENT: False},
    "view_reports_own_appointments":   {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: True},
    # Settings & audit ----------------------------------------------------------
    "manage_system_settings":          {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: False},
    "view_audit_logs":                 {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: False},
    "view_audit_logs_staff":           {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: True,  ROLE_PATIENT: False},
    "monitor_security_events":         {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: True,  ROLE_PATIENT: False},
    "reset_user_access":               {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: False},
    "deactivate_accounts":             {ROLE_ADMIN: True,  ROLE_DENTIST: False, ROLE_STAFF: False, ROLE_PATIENT: False},
    # Password & account security -----------------------------------------------
    "password_reset":                  {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: True},
    "account_recovery":                {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: True},
    "manage_password_own":             {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: True},
    "deactivate_own_account":          {ROLE_ADMIN: True,  ROLE_DENTIST: True,  ROLE_STAFF: True,  ROLE_PATIENT: True},
}


def has_permission(role: str, permission: str) -> bool:
    """Return True if a role is allowed to perform a permission."""
    role = normalize_role(role)
    matrix = PERMISSION_MATRIX.get(permission)
    if matrix is None:
        return False
    allowed = matrix.get(role)
    if allowed is None:
        # Roles not explicitly listed default to denied for safety.
        return False
    return bool(allowed)


def roles_with(permission: str) -> Set[str]:
    """Return the set of roles allowed to perform a permission."""
    role: Set[str] = set()
    for r in ALL_ROLES:
        if has_permission(r, permission):
            role.add(r)
    return role


def has_any_role(roles: Iterable[str], *candidates: str) -> bool:
    """True if the current (server-resolved) roles intersect the candidates."""
    current = set(normalize_role(r) for r in roles)
    return bool(current & {normalize_role(c) for c in candidates})


def can_access(permission: str, *roles: str) -> bool:
    """Permissive API: does any of `roles` have the permission?"""
    for r in roles:
        if has_permission(r, permission):
            return True
    return False


# ---------------------------------------------------------------------------
# Clinical-record authorization helper
# ---------------------------------------------------------------------------

def require_clinical_authorization(patient_record: Optional[dict]) -> bool:
    """Gate for patient-facing clinical records.

    The matrix allows a patient to *view* authorized clinical records, but a
    patient can never *create* or *edit* them. This returns True only for
    records the clinic has explicitly authorized for that patient (via a flag
    on the dental record or the patient profile).
    """
    if not patient_record:
        return False
    # A patient can see records the clinic has marked "patient_viewable".
    if patient_record.get("clinic_led") or patient_record.get("viewable_by_patient"):
        return True
    # Patients can always see their own treatment history in aggregate form.
    if patient_record.get("patient_owns"):
        return True
    return False


def is_clinically_authorized(action: str, role: str, request_context: Optional[dict] = None) -> bool:
    """Evaluate 'Only if clinically authorized' entries (admin/dentist only
    entries that also track whether the provider is licensed/approved for the
    patient).

    action in {"create_clinical_records", "edit_clinical_records"}.
    """
    if action not in {"create_clinical_records", "edit_clinical_records"}:
        return False
    if not has_permission(normalize_role(role), action):
        return False
    # Providers who are both Admin and Dentist require a separate clinic flag.
    if request_context and request_context.get("dual_admin_dentist"):
        authorized = request_context.get("clinically_authorized_for_patient")
        return bool(authorized)
    return True
