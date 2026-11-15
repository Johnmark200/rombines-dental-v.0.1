"""
scripts/seed-db.py
-------------------
One-time bootstrap: creates the SQLite database, applies the schema, seeds the
initial roles and the default demo accounts with hashed passwords.

Usage:
    python -m scripts.seed_db
    # Or, to rotate the demo passwords:
    ROMBINES_ADMIN_PASSWORD='...' python -m scripts.seed_db

Output:
    - db/rombines.db  (SQLite file created if it does not exist)
"""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

try:
    import environ
    _env_file = Path(PROJECT_ROOT) / ".env"
    if _env_file.exists():
        environ.Env.read_env(str(_env_file), overwrite=False)
except Exception:
    pass

from scripts import db_schema  # noqa: E402  (schema definitions)
import server.db as db_mod  # noqa: E402

# ---------------------------------------------------------------------------
# Demo accounts
# ---------------------------------------------------------------------------

def _demo_accounts() -> list[dict]:
    fallback_pw = os.environ.get("DEFAULT_NEW_USER_PASSWORD") or secrets.token_urlsafe(12)
    return [
        {
            "id": "user_admin_001",
            "email": "admin@rombines.dental",
            "username": "admin",
            "password": os.environ.get("ROMBINES_ADMIN_PASSWORD") or fallback_pw,
            "name": "Rombines Dental Administrator",
            "phone": "+1 (555) 000-0001",
            "role": "admin",
        },
        {
            "id": "user_dentist_001",
            "email": "dentist@rombines.dental",
            "username": "dentist",
            "password": os.environ.get("ROMBINES_DENTIST_PASSWORD") or fallback_pw,
            "name": "Dr. Sofia Reyes",
            "phone": "+1 (555) 000-0002",
            "role": "dentist",
        },
        {
            "id": "user_staff_001",
            "email": "secretary@rombines.dental",
            "username": "secretary",
            "password": os.environ.get("ROMBINES_STAFF_PASSWORD") or fallback_pw,
            "name": "Maria Santos",
            "phone": "+1 (555) 000-0003",
            "role": "staff",
        },
        {
            "id": "user_patient_001",
            "email": "patient@rombines.com",
            "username": "eleanor_v",
            "password": os.environ.get("ROMBINES_PATIENT_PASSWORD") or fallback_pw,
            "name": "Eleanor Vance",
            "phone": "+1 (555) 000-0004",
            "role": "patient",
        },
    ]


def main() -> int:
    db_path = os.environ.get("ROMBINES_DB_PATH") or os.path.join(
        PROJECT_ROOT, "db", "rombines.db"
    )
    db_dir = os.path.dirname(os.path.abspath(db_path))
    os.makedirs(db_dir, exist_ok=True)

    db = db_mod.DB(db_path)
    db.init_schema()

    # Idempotent: do not duplicate existing users.
    existing_emails = {
        r["email"] for r in db.fetchall("SELECT email FROM users")
    }

    for acc in _demo_accounts():
        if acc["email"] in existing_emails:
            print(f"[skip] {acc['email']} already exists")
            continue
        role_id = db.query_value(
            "SELECT id FROM roles WHERE name = ?", (acc["role"],)
        )
        if role_id is None:
            print(f"[error] role '{acc['role']}' not found in schema; run seed twice")
            return 1
        db.upsert_user(
            acc["id"],
            acc["email"],
            acc["username"],
            db_mod.hash_password(acc["password"]),
            acc["name"],
            acc["phone"],
            role_id,
        )
        if acc["role"] == "patient":
            db.execute("INSERT OR IGNORE INTO patients (user_id) VALUES (?)", (acc["id"],))
        elif acc["role"] == "dentist":
            db.execute(
                "INSERT OR IGNORE INTO dentists (user_id) VALUES (?)", (acc["id"],)
            )
        elif acc["role"] == "staff":
            db.execute(
                "INSERT OR IGNORE INTO staff_profiles (user_id) VALUES (?)", (acc["id"],)
            )
        db.commit()
        print(f"[ok] {acc['email']} ({acc['role']})")

    # Seed a demo clinical record so the dentist record flow is visible.
    db.execute(
        "INSERT OR IGNORE INTO dental_records "
        "(id, patient_id, dentist_id, record_type, title, content, created_by, patient_viewable) "
        "VALUES (?, 'user_patient_001', 'user_dentist_001', 'consultation', "
        "'Initial clinical examination', 'Routine cleaning and exam scheduled. Dental caries marked in lower left quadrant.', "
        "'user_dentist_001', 1)",
        (db_mod.uuid4(),),
    )
    db.commit()

    print("\nDatabase ready:", db_path)
    print("Seeded demo accounts (password set by environment variables):")
    for acc in _demo_accounts():
        print(f"  {acc['role']:8s}  {acc['email']}")
    print("\nChange passwords in production:")
    print("  ROMBINES_ADMIN_PASSWORD='StrongPass!2026' python -m scripts.seed_db")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
