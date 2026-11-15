"""
server/__init__.py
------------------
Flask application factory for the Rombines Dental Clinic RBAC system.

Run the server:
    python -m server

The factory keeps all dependencies on the Python 3.14 standard library only:
    - sqlite3   -> database
    - hashlib   -> scrypt password hashing
    - http.server + werkzeug (shipped with Flask) -> application server
"""

from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path
from typing import Optional

try:
    import environ
    _root_env = Path(__file__).resolve().parent.parent / ".env"
    if _root_env.exists():
        environ.Env.read_env(str(_root_env), overwrite=False)
except Exception:
    pass

from . import db as db_mod
from .auth import SessionStore

# ---------------------------------------------------------------------------
# Environment-based configuration
# ---------------------------------------------------------------------------

def _env_db_path() -> str:
    env = os.environ.get("ROMBINES_DB_PATH")
    if env:
        return env
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "db", "rombines.db")


def create_app(test_config: Optional[dict] = None) -> "Flask":
    from flask import Flask

    app = Flask(__name__)

    # Secret key must be set via environment in production; ephemeral key in local dev/test.
    app.config["SECRET_KEY"] = (
        os.environ.get("ROMBINES_SECRET_KEY")
        or os.environ.get("DJANGO_SECRET_KEY")
        or secrets.token_hex(32)
    )
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Strict"
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get(
        "ROMBINES_COOKIE_SECURE", "true"
    ).lower() == "true"
    app.config["PERMANENT_SESSION_LIFETIME"] = 1200

    # Database
    database = test_config.get("DATABASE") if test_config else None
    app.config["DATABASE"] = database or _env_db_path()
    db = db_mod.DB(app.config["DATABASE"])
    db.init_schema()
    app.db = db
    app.session_store = SessionStore(db)

    # Seed roles on a fresh database.
    if db.query_value("SELECT COUNT(*) AS c FROM roles", ()) == 0:
        for name, label, desc in [
            ("admin", "Administrator", "Full administrative access"),
            ("dentist", "Dentist", "Licensed dental provider"),
            ("staff", "Staff / Secretary", "Clinic operations"),
            ("patient", "Patient", "Patient portal"),
        ]:
            db.ensure_role(name, label, desc)

    # Logging
    logging.basicConfig(level=logging.INFO)
    app.logger.setLevel(logging.INFO)

    # ------------------------------------------------ Main blueprint -------
    from .routes import blueprint
    app.register_blueprint(blueprint, url_prefix="/api")

    # Static endpoints
    @app.get("/healthz")
    def healthz():
        return {"status": "ok", "database": app.config["DATABASE"]}

    @app.get("/")
    def index():
        return {"status": "ok", "service": "Rombines Dental Clinic - RBAC API"}

    return app
