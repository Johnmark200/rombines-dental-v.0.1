"""
scripts/db_schema.py
--------------------
SQLite schema for the Rombines Dental Clinic RBAC system.

Exported as `SCHEMA` string so `scripts.seed_db` and `server.db.DB` can share
it.
"""

from __future__ import annotations

SCHEMA = """
-- ============================================================================
-- Rombines Dental Clinic - RBAC backend schema (SQLite)
-- Apply via:  python -m scripts.seed_db
-- Or:        sqlite3 db/rombines.db < scripts/db_schema.py
-- ============================================================================

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- Role catalog
CREATE TABLE IF NOT EXISTS roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT ''
);

-- Identity + credentials. One row per user; credentials are never duplicated in
-- separate patient/dentist/staff login tables.
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    role_id INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE RESTRICT
);

-- Clinical approval flags for a provider who is simultaneously a licensed
-- dentist and an admin (per the spec: admin status alone must not authorize
-- clinical actions).
CREATE TABLE IF NOT EXISTS patient_clinical_flags (
    user_id TEXT PRIMARY KEY,
    licensed_to_treat INTEGER NOT NULL DEFAULT 0,
    clinic_authorized_treatments TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS patients (
    user_id TEXT PRIMARY KEY,
    date_of_birth TEXT NOT NULL DEFAULT '',
    medical_conditions TEXT NOT NULL DEFAULT '',
    allergies TEXT NOT NULL DEFAULT '',
    emergency_contact TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS dentists (
    user_id TEXT PRIMARY KEY,
    license_number TEXT NOT NULL DEFAULT '',
    clinic_id TEXT NOT NULL DEFAULT '',
    specialties TEXT NOT NULL DEFAULT '',
    biography TEXT NOT NULL DEFAULT '',
    available_from TEXT NOT NULL DEFAULT '',
    available_to TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS staff_profiles (
    user_id TEXT PRIMARY KEY,
    hire_title TEXT NOT NULL DEFAULT '',
    department TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS clinics (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    timezone TEXT NOT NULL DEFAULT 'Asia/Manila'
);

-- Appointments
CREATE TABLE IF NOT EXISTS appointments (
    id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL,
    dentist_id TEXT NOT NULL,
    clinic_id TEXT NOT NULL,
    service TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    requested_at TEXT NOT NULL DEFAULT (datetime('now')),
    status TEXT NOT NULL DEFAULT 'requested',
    completed_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (patient_id) REFERENCES patients(user_id) ON DELETE RESTRICT,
    FOREIGN KEY (dentist_id) REFERENCES dentists(user_id) ON DELETE RESTRICT,
    FOREIGN KEY (clinic_id) REFERENCES clinics(id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_appointments_patient ON appointments(patient_id);
CREATE INDEX IF NOT EXISTS idx_appointments_dentist ON appointments(dentist_id);
CREATE INDEX IF NOT EXISTS idx_appointments_status ON appointments(status);

-- Authorized clinical records
CREATE TABLE IF NOT EXISTS dental_records (
    id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL,
    dentist_id TEXT NOT NULL,
    record_type TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT '',
    reviewed_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    patient_viewable INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (patient_id) REFERENCES patients(user_id) ON DELETE RESTRICT,
    FOREIGN KEY (dentist_id) REFERENCES dentists(user_id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_dental_records_patient ON dental_records(patient_id);

-- Audit logs (never store passwords or plaintext credentials)
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL DEFAULT '',
    entity_id TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '',
    ip_address TEXT NOT NULL DEFAULT '',
    user_agent TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_user ON audit_logs(user_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON audit_logs(action);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at);

-- Password reset tokens (single-use, short TTL)
CREATE TABLE IF NOT EXISTS password_resets (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    token TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_password_resets_token ON password_resets(token);

-- Sessions (server-side)
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

-- Account activity feed
CREATE TABLE IF NOT EXISTS account_activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_activity_user ON account_activity(user_id);
CREATE INDEX IF NOT EXISTS idx_activity_created ON account_activity(created_at);
"""
