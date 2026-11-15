"""
server/app.py
-------------
Standalone entry point for the Rombines Dental Clinic RBAC system.

Usage:
    python -m server.app                # default settings
    ROMBINES_HOST=127.0.0.1             # bind address
    ROMBINES_PORT=8000                  # HTTP port
    ROMBINES_DB_PATH=./custom.db        # optional alternate database
    ROMBINES_COOKIE_SECURE=false        # for local HTTP-only testing

The application has zero third-party runtime dependencies when running with
Python 3.14 (stdlib sqlite3 + hashlib + http.server/werkzeug). Flask + bcrypt
are optional extras declared in requirements.txt.
"""

from __future__ import annotations

import os
import sys

# Ensure the package is importable regardless of the current working
# directory (the project root may be referenced as . or by full path).
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from flask import Flask, jsonify  # noqa: E402  (imported below)

# Configure logging so the startup banner is captured.
import logging  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("rombines.rbac")


def build_app() -> Flask:
    from . import create_app, _env_db_path

    db_path = os.environ.get("ROMBINES_DB_PATH") or _env_db_path()
    db_dir = os.path.dirname(os.path.abspath(db_path))
    os.makedirs(db_dir, exist_ok=True)

    app = create_app(test_config={"DATABASE": db_path})

    host = os.environ.get("ROMBINES_HOST", "127.0.0.1")
    port = int(os.environ.get("ROMBINES_PORT", "8000"))
    debug = os.environ.get("ROMBINES_DEBUG", "false").lower() == "true"

    return app


app = build_app()


@app.before_first_request
def _startup_banner():
    logger.info("=" * 64)
    logger.info("Rombines Dental Clinic - RBAC backend starting")
    logger.info("  database: %s", app.config["DATABASE"])
    logger.info("  host     : %s", os.environ.get("ROMBINES_HOST", "127.0.0.1"))
    logger.info("  port     : %s", os.environ.get("ROMBINES_PORT", "8000"))
    logger.info("  secure-cookies: %s", app.config["SESSION_COOKIE_SECURE"])
    logger.info("  healthz  : http://%s:%s/healthz",
                os.environ.get("ROMBINES_HOST", "127.0.0.1"),
                os.environ.get("ROMBINES_PORT", "8000"))
    logger.info("=" * 64)


if __name__ == "__main__":
    app.run(
        host=os.environ.get("ROMBINES_HOST", "127.0.0.1"),
        port=int(os.environ.get("ROMBINES_PORT", "8000")),
        debug=os.environ.get("ROMBINES_DEBUG", "false").lower() == "true",
    )
