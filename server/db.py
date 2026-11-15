

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, Optional, Sequence

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = os.environ.get("ROMBINES_DB_PATH", str(BASE_DIR / "db" / "rombines.db"))


class DB:
    """Thread-compatible SQLite wrapper with row factories and re-use of
    prepared statements where reasonable."""

    def __init__(self, path: str = DB_PATH, timeout: float = 10.0):
        self.path = path
        self.timeout = timeout
        self._con: Optional[sqlite3.Connection] = None

    # ------------------------------------------------------------------ #
    # Connection management
    # ------------------------------------------------------------------ #
    def connect(self) -> sqlite3.Connection:
        if self._con is None or self._con.closed:
            self._con = sqlite3.connect(self.path, timeout=self.timeout)
            self._con.row_factory = sqlite3.Row
            self._con.execute("PRAGMA foreign_keys = ON")
            self._con.execute("PRAGMA journal_mode = WAL")
            self._con.execute("PRAGMA busy_timeout = 5000")
        return self._con

    def get_connection(self) -> sqlite3.Connection:
        return self.connect()

    def close(self) -> None:
        if self._con is not None and not self._con.closed:
            try:
                self._con.commit()
            finally:
                self._con.close()
                self._con = None

    def __enter__(self) -> "DB":
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _cursor(self) -> sqlite3.Cursor:
        return self.connect().cursor()

    def execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        cur = self._cursor()
        cur.execute(sql, params)
        return cur

    def executemany(self, sql: str, seq: Sequence[Sequence[Any]]) -> sqlite3.Cursor:
        cur = self._cursor()
        cur.executemany(sql, seq)
        return cur

    def commit(self) -> None:
        if self._con is not None and not self._con.closed:
            self._con.commit()

    def query_one(
        self, sql: str, params: Sequence[Any] = (), default: Any = None
    ) -> Optional[Dict[str, Any]]:
        row = self._cursor().execute(sql, params).fetchone()
        return dict(row) if row is not None else default

    def query(
        self, sql: str, params: Sequence[Any] = (), default: Any = None
    ) -> list[Dict[str, Any]]:
        rows = self._cursor().execute(sql, params).fetchall()
        return [dict(r) for r in rows] if rows else default

    def query_value(
        self, sql: str, params: Sequence[Any] = (), default: Any = None
    ) -> Any:
        row = self._cursor().execute(sql, params).fetchone()
        return row[0] if row is not None else default

    def count(self, sql: str, params: Sequence[Any] = ()) -> int:
        return self._cursor().execute(sql, params).fetchone()[0]

    def exists(self, sql: str, params: Sequence[Any] = ()) -> bool:
        return self.count(sql, params) > 0

    def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[Dict[str, Any]]:
        rows = self._cursor().execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def now(self) -> str:
        return self.query_value("SELECT datetime('now')")[0]  # type: ignore[index]

    # ------------------------------------------------------------------ #
    # Schema
    # ------------------------------------------------------------------ #

    SCHEMA = """
        -- Role catalog
        CREATE TABLE IF NOT EXISTS roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT ''
        );

        -- Identity + credentials. One row per user; NO separate patient/dentist/
        -- staff login tables (avoid duplicating credentials).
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

        -- Role claims are copied into `role` for convenience, but the single
        -- source of truth is users.role_id. Clinics with a provider who is both
        -- a licensed dentist and an admin keep the separate clinical flag.
        CREATE TABLE IF NOT EXISTS patient_clinical_flags (
            user_id TEXT PRIMARY KEY,
            licensed_to_treat INTEGER NOT NULL DEFAULT 0,
            clinic_authorized_treatments TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        -- Sensitive profile extensions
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

        -- Site / clinic metadata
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

        -- Enable foreign keys + WAL for the connection
        CREATE INDEX IF NOT EXISTS idx_users_role ON users(role_id);
    """

    def init_schema(self) -> None:
        self.connect()
        self.execute(self.SCHEMA)
        self.commit()

    # ------------------------------------------------------------------ #
    # Bootstrapping helpers (not role checks — raw inserts)
    # ------------------------------------------------------------------ #
    def ensure_role(self, name: str, label: str, description: str) -> int:
        row = self.query_one("SELECT id FROM roles WHERE name = ?", (name,))
        if row is None:
            cur = self._cursor()
            cur.execute(
                "INSERT INTO roles (name, label, description) VALUES (?, ?, ?)",
                (name, label, description),
            )
            self.commit()
            row = {"id": cur.lastrowid}
        return row["id"]

    def upsert_user(
        self,
        user_id: str,
        email: str,
        username: str,
        password_hash: str,
        display_name: str,
        phone: str,
        role_id: int,
    ) -> None:
        self.execute(
            """
            INSERT INTO users (id, email, username, password_hash, display_name, phone, role_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))
            ON CONFLICT(id) DO UPDATE SET
                email = excluded.email,
                username = excluded.username,
                password_hash = excluded.password_hash,
                display_name = excluded.display_name,
                phone = excluded.phone,
                role_id = excluded.role_id,
                updated_at = datetime('now')
            """,
            (user_id, email, username, password_hash, display_name, phone, role_id),
        )
        self.commit()

    def set_patient_clinical_flags(self, user_id: str, licensed: bool, authorized: str) -> None:
        self.execute(
            """
            INSERT INTO patient_clinical_flags (user_id, licensed_to_treat, clinic_authorized_treatments)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET licensed_to_treat = excluded.licensed_to_treat,
                                                clinic_authorized_treatments = excluded.clinic_authorized_treatments
            """,
            (user_id, 1 if licensed else 0, authorized),
        )
        self.commit()

    def record_audit(self, user_id: str, action: str, entity_type: str, entity_id: str,
                     details: str, ip_address: str = "", user_agent: str = "") -> None:
        self.execute(
            "INSERT INTO audit_logs (user_id, action, entity_type, entity_id, details, ip_address, user_agent) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, action, entity_type, entity_id, details, ip_address, user_agent),
        )
        self.commit()

    def record_activity(self, user_id: str, action: str, details: str = "") -> None:
        self.execute(
            "INSERT INTO account_activity (user_id, action, details) VALUES (?, ?, ?)",
            (user_id, action, details),
        )
        self.commit()
