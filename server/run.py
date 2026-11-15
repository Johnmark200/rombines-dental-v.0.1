"""
server/run.py
-------------
Development web server launcher.

Usage:
    python -m server.run

Environment:
    ROMBINES_HOST     bind address (default 127.0.0.1)
    ROMBINES_PORT     HTTP port (default 8000)
    ROMBINES_DB_PATH  path to SQLite file (default ./db/rombines.db)
    ROMBINES_DEBUG    true/false (default false)

The server is built on Python 3.14's standard library only. No pip installs are
required to run it.
"""

from __future__ import annotations

import fcntl
import os
import signal
import socket
import sys
import threading
from functools import partial

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from server import create_app, _env_db_path  # noqa: E402

HOST = os.environ.get("ROMBINES_HOST", "127.0.0.1")
PORT = int(os.environ.get("ROMBINES_PORT", "8000"))
DB_PATH = os.environ.get("ROMBINES_DB_PATH") or _env_db_path()
DEBUG = os.environ.get("ROMBINES_DEBUG", "false").lower() == "true"

app = create_app(test_config={"DATABASE": DB_PATH})

# Ensure the directory holding the DB exists before bind so the seed can run.
os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)

# ---------------------------------------------------------------------------
# Graceful shutdown + lock file to prevent duplicate instances
# ---------------------------------------------------------------------------

_lock_file = None
_lock_fd = None


def _acquire_lock():
    global _lock_file, _lock_fd
    lock_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.pid")
    _lock_fd = open(lock_path, "w")
    try:
        fcntl.flock(_lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("Another instance of the Rombines RBAC server is already running (server.pid).", file=sys.stderr)
        sys.exit(1)
    _lock_file = _lock_fd
    _lock_fd.write(f"{os.getpid()}\n")
    _lock_fd.flush()


def _release_lock(signum, frame):
    if _lock_fd is not None:
        try:
            fcntl.flock(_lock_fd.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
    sys.exit(0)


# ---------------------------------------------------------------------------
# Startup banner
# ---------------------------------------------------------------------------

def _banner():
    print("=" * 66)
    print(" Rombines Dental Clinic - RBAC Backend")
    print(f"   Database : {DB_PATH}")
    print(f"   Host     : {HOST}:{PORT}")
    print(f"   Debug    : {DEBUG}")
    print(f"   Secure   : cookie_secure={app.config['SESSION_COOKIE_SECURE']}")
    print(" Healthz  : http://%s:%s/healthz" % (HOST, PORT))
    print("=" * 66)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    _acquire_lock()
    signal.signal(signal.SIGINT, _release_lock)
    signal.signal(signal.SIGTERM, _release_lock)

    _banner()

    # Use the built-in WSGI server (werkzeug, shipped with Flask). For TLS/HTTPS
    # in production, terminate a reverse proxy (nginx/Traefik) in front of this
    # app and set ROMBINES_COOKIE_SECURE=true.
    from werkzeug.serving import run_simple

    run_simple(
        hostname=HOST,
        port=PORT,
        application=app,
        use_reloader=DEBUG,
        use_debugger=DEBUG,
        threaded=True,
    )


if __name__ == "__main__":
    main()
