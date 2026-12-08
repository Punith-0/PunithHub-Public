"""SignalLab local web server, SQLite history, and email OTP authentication.

Start an explicitly local demo with ``python server.py --demo``. For real email,
configure .env and run without --demo. The real email path never returns an OTP.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import importlib
import io
import ipaddress
import json
import logging
import math
import os
import re
from pathlib import Path
import secrets
import smtplib
import socket
import sqlite3
import ssl
import urllib.request
import time
from contextlib import closing
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from urllib.parse import urlsplit

from flask import Flask, Response, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

ROOT = Path(__file__).resolve().parent
ADMIN_EMAIL = "info.punith@gmail.com"
COOKIE_NAME = "signallab_session"
OTP_LIFETIME = 300
SESSION_LIFETIME = 8 * 60 * 60
OTP_MAX_ATTEMPTS = 5
PERMISSIONS = ("run_experiments", "evaluate", "train_model", "export_data", "view_code",
               "join_classes", "manage_classes", "review_submissions")
ROLE_DEFAULTS = {
    "admin": list(PERMISSIONS),
    "faculty": list(PERMISSIONS),
    "student": ["run_experiments", "evaluate", "export_data", "view_code", "join_classes"],
}
DEFAULT_SETTINGS = dict(app_name="SignalLab", institution="", default_theme="garden",
                        jokes_enabled=True, registration_enabled=True, faculty_approval=True)


def load_dotenv(path: Path) -> None:
    """Read simple KEY=value entries; shell environment takes precedence."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if not key.replace("_", "").isalnum() or not key[0].isalpha():
            continue
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _loopback(address: str | None) -> bool:
    try:
        return ipaddress.ip_address(address or "").is_loopback
    except ValueError:
        return False


def _utc(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def check_listen_address(host: str, port: int) -> None:
    """Fail before startup if another process already owns the requested address.

    Windows permits overlapping SO_REUSEADDR listeners in some circumstances;
    an exclusive probe prevents accidentally starting beside an older server.
    The probe closes immediately; the actual server still reports bind failures.
    """
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as probe:
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        probe.bind((host, port))


class APIError(Exception):
    def __init__(self, message: str, status: int = 400, retry_after: int | None = None):
        self.message, self.status, self.retry_after = message, status, retry_after
        super().__init__(message)


def create_app(config: dict | None = None) -> Flask:
    if not config or config.get("LOAD_DOTENV", True):
        load_dotenv(ROOT / ".env")
    app = Flask(__name__, static_folder=str(ROOT / "static"), static_url_path="/static")
    app.config.update(
        DATABASE=ROOT / "data" / "signallab.sqlite3",
        DEMO_MODE=False,
        HOST="127.0.0.1",
        MAX_CONTENT_LENGTH=16 * 1024,
        SMTP_HOST=os.environ.get("SMTP_HOST", "").strip(),
        EMAIL_TRANSPORT=os.environ.get("EMAIL_TRANSPORT", "smtp").strip(),
        BREVO_API_KEY=os.environ.get("BREVO_API_KEY", "").strip(),
        SMTP_PORT=int(os.environ.get("SMTP_PORT", "465")),
        SMTP_USERNAME=os.environ.get("SMTP_USERNAME", "").strip(),
        SMTP_PASSWORD=os.environ.get("SMTP_PASSWORD", ""),
        SMTP_FROM=os.environ.get("SMTP_FROM", "").strip(),
        SMTP_USE_SSL=os.environ.get("SMTP_USE_SSL", "true").lower() in ("true", "1", "yes"),
        COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "false").lower() in ("true", "1", "yes"),
        CLOCK=time.time,
    )
    if config:
        app.config.update(config)
    if not app.config.get("TRUSTED_HOSTS"):
        app.config["TRUSTED_HOSTS"] = ["localhost", "127.0.0.1", "[::1]"]
        if not _loopback(app.config["HOST"]):
            app.config["TRUSTED_HOSTS"].append(app.config["HOST"])
    if app.config["DEMO_MODE"] and not _loopback(app.config["HOST"]):
        raise ValueError("Demo OTP mode is restricted to a loopback host such as 127.0.0.1.")
    database = Path(app.config["DATABASE"])
    database.parent.mkdir(parents=True, exist_ok=True)
    app.config["DATABASE"] = str(database)
    if "SECRET_KEY_BYTES" not in app.config:
        env_key = os.environ.get("SIGNALLAB_SECRET_HEX", "").strip()
        if env_key:
            try:
                key = bytes.fromhex(env_key)
            except ValueError as exc:
                raise ValueError("SIGNALLAB_SECRET_HEX must contain at least 32 random bytes as hex.") from exc
            if len(key) < 32:
                raise ValueError("SIGNALLAB_SECRET_HEX must contain at least 32 random bytes as hex.")
        else:
            key_path = database.parent / "server.key"
            try:
                with key_path.open("xb") as secret_file:
                    key = secrets.token_bytes(32)
                    secret_file.write(key)
                try:
                    key_path.chmod(0o600)
                except OSError:
                    pass
            except FileExistsError:
                key = key_path.read_bytes()
            if len(key) < 32:
                raise ValueError("The local data/server.key is invalid; restore it or generate a new secret.")
        app.config["SECRET_KEY_BYTES"] = key

    def now() -> float:
        return float(app.config["CLOCK"]())

    def db() -> sqlite3.Connection:
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"], timeout=15)
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
            g.db.execute("PRAGMA busy_timeout = 15000")
        return g.db

    with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, role TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS otp_challenges (
                id TEXT PRIMARY KEY, email TEXT NOT NULL, code_hmac TEXT NOT NULL,
                created_at REAL NOT NULL, expires_at REAL NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0, consumed_at REAL
            );
            CREATE INDEX IF NOT EXISTS otp_email_created ON otp_challenges(email, created_at);
            CREATE TABLE IF NOT EXISTS auth_requests (
                id INTEGER PRIMARY KEY, email TEXT NOT NULL, ip TEXT NOT NULL, created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS requests_email_created ON auth_requests(email, created_at);
            CREATE INDEX IF NOT EXISTS requests_ip_created ON auth_requests(ip, created_at);
            CREATE TABLE IF NOT EXISTS sessions (
                token_digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
                created_at REAL NOT NULL, expires_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
                created_at REAL NOT NULL, seed INTEGER NOT NULL, p_ns REAL NOT NULL,
                p_ew REAL NOT NULL, improvement_pct REAL, summary_json TEXT NOT NULL,
                result_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS runs_user_created ON runs(user_id, created_at);
            CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY, actor_id INTEGER REFERENCES users(id), action TEXT NOT NULL,
                target TEXT NOT NULL, details_json TEXT NOT NULL, created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS classes (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
                code TEXT NOT NULL UNIQUE, owner_id INTEGER NOT NULL REFERENCES users(id),
                created_at REAL NOT NULL, archived INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS class_members (
                class_id INTEGER NOT NULL REFERENCES classes(id), user_id INTEGER NOT NULL REFERENCES users(id),
                joined_at REAL NOT NULL, PRIMARY KEY(class_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS assignments (
                id INTEGER PRIMARY KEY, class_id INTEGER NOT NULL REFERENCES classes(id),
                title TEXT NOT NULL, instructions TEXT NOT NULL, due_at TEXT,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY, assignment_id INTEGER NOT NULL REFERENCES assignments(id),
                user_id INTEGER NOT NULL REFERENCES users(id), text TEXT NOT NULL,
                run_id INTEGER REFERENCES runs(id), submitted_at REAL NOT NULL,
                score REAL, feedback TEXT NOT NULL DEFAULT '', reviewer_id INTEGER REFERENCES users(id),
                reviewed_at REAL, UNIQUE(assignment_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS announcements (
                id INTEGER PRIMARY KEY, class_id INTEGER NOT NULL REFERENCES classes(id),
                author_id INTEGER NOT NULL REFERENCES users(id), title TEXT NOT NULL,
                body TEXT NOT NULL, created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS members_user ON class_members(user_id,class_id);
            CREATE INDEX IF NOT EXISTS assignments_class ON assignments(class_id,id);
            CREATE INDEX IF NOT EXISTS submissions_run ON submissions(run_id);
            CREATE INDEX IF NOT EXISTS announcements_class ON announcements(class_id,id);
        """)
        # Additive migrations retain users, experiments, and OTP audit history from v1.
        migrations = {
            "users": {"name": "TEXT NOT NULL DEFAULT ''", "status": "TEXT NOT NULL DEFAULT 'active'",
                      "institution": "TEXT NOT NULL DEFAULT ''", "department": "TEXT NOT NULL DEFAULT ''",
                      "identifier": "TEXT NOT NULL DEFAULT ''", "semester": "TEXT NOT NULL DEFAULT ''",
                      "phone": "TEXT NOT NULL DEFAULT ''", "permissions_json": "TEXT"},
            "otp_challenges": {"delivery": "TEXT NOT NULL DEFAULT 'demo'", "pending_json": "TEXT"},
            "sessions": {"verified_with": "TEXT NOT NULL DEFAULT 'demo'"},
        }
        for table, fields in migrations.items():
            present = {column[1] for column in connection.execute(f"PRAGMA table_info({table})")}
            for name, declaration in fields.items():
                if name not in present:
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
        connection.execute(
            "INSERT OR IGNORE INTO users(email,role,created_at) VALUES (?, 'admin', ?)",
            (ADMIN_EMAIL, now()),
        )
        connection.execute("UPDATE users SET name=CASE WHEN name='' THEN 'Punith' ELSE name END, "
                           "role='admin',status='active',permissions_json=NULL WHERE email=?", (ADMIN_EMAIL,))
        for name, value in DEFAULT_SETTINGS.items():
            connection.execute("INSERT OR IGNORE INTO app_settings(key,value_json) VALUES(?,?)", (name, json.dumps(value)))
        connection.execute("UPDATE app_settings SET value_json=? WHERE key='default_theme' AND value_json=?",
                           (json.dumps("midnight"), json.dumps("dark")))
        connection.commit()

    @app.teardown_appcontext
    def close_db(_error=None):
        connection = g.pop("db", None)
        if connection is not None:
            connection.close()

    def digest(value: str) -> str:
        return hmac.new(app.config["SECRET_KEY_BYTES"], value.encode(), hashlib.sha256).hexdigest()

    def mail_configured() -> bool:
        settings = app.config
        sender = settings["SMTP_FROM"] or settings["SMTP_USERNAME"]
        if settings["EMAIL_TRANSPORT"] == "brevo_api":
            return bool(settings["BREVO_API_KEY"] and "@" in parseaddr(sender)[1])
        if settings["EMAIL_TRANSPORT"] != "smtp":
            return False
        return bool(settings["SMTP_HOST"] and settings["SMTP_USERNAME"] and settings["SMTP_PASSWORD"]
                    and "@" in parseaddr(sender)[1] and 1 <= settings["SMTP_PORT"] <= 65535)

    def mode() -> str:
        return "demo" if app.config["DEMO_MODE"] else "smtp"

    def settings():
        return {row["key"]: json.loads(row["value_json"]) for row in db().execute("SELECT * FROM app_settings")}

    def permissions(user):
        if user["status"] != "active":
            return []
        if project_admin(user):
            return list(PERMISSIONS)
        return (json.loads(user["permissions_json"]) if user["permissions_json"] is not None
                else ROLE_DEFAULTS.get(user["role"], []))

    def public_user(user):
        result = {key: user[key] for key in ("id", "name", "email", "role", "status", "institution",
                                            "department", "identifier", "semester", "phone")}
        result.update(permissions=permissions(user), is_owner=user["email"] == ADMIN_EMAIL,
                      permissions_override=json.loads(user["permissions_json"]) if user["permissions_json"] else None,
                      created_at=_utc(user["created_at"]))
        return result

    def session_user():
        if "session_user" not in g:
            if app.config.get("HUB_IDENTITY"):
                g.session_user = app.config["HUB_IDENTITY"](db())
                return g.session_user
            token = request.cookies.get(COOKIE_NAME, "")
            g.session_user = None
            if len(token) == 64:
                g.session_user = db().execute(
                    "SELECT u.*,s.token_digest,s.verified_with FROM sessions s JOIN users u ON u.id=s.user_id "
                    "WHERE s.token_digest=? AND s.expires_at>? AND u.status!='suspended' "
                    "AND (s.verified_with='email' OR ?=1)",
                    (digest("session:" + token), now(), int(app.config["DEMO_MODE"]))
                ).fetchone()
        return g.session_user

    def project_admin(user):
        if app.config.get("HUB_IDENTITY"):
            return bool(user and isinstance(user, dict) and user.get("_hub_can_manage"))
        return bool(user and user["email"] == ADMIN_EMAIL)

    def require(permission=None):
        user = session_user()
        if not user:
            raise APIError("Please sign in to continue.", 401)
        if user["status"] != "active":
            raise APIError("Your faculty account is awaiting administrator approval.", 403)
        if permission and permission not in permissions(user):
            raise APIError("Your account does not have permission for this action.", 403)
        return user

    def require_admin():
        user = require()
        if not project_admin(user) or user["role"] != "admin":
            raise APIError("This page is restricted to the project administrator.", 403)
        return user

    def audit(action, target="", details=None, actor_id=None):
        user = session_user()
        db().execute("INSERT INTO audit_events(actor_id,action,target,details_json,created_at) VALUES(?,?,?,?,?)",
                     (actor_id if actor_id is not None else (user["id"] if user else None),
                      action, str(target), json.dumps(details or {}, allow_nan=False), now()))

    def csrf_for_token(token: str) -> str:
        if app.config.get("HUB_CSRF"):
            return app.config["HUB_CSRF"]()
        return digest("csrf:" + token)

    @app.before_request
    def enforce_boundaries():
        if app.config["DEMO_MODE"] and not _loopback(request.remote_addr):
            raise APIError("Demo mode is available only on this computer (loopback).", 403)
        # Block cross-site browser requests, including login requests. No CORS is enabled.
        if request.path.startswith("/api/"):
            origin = request.headers.get("Origin")
            if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
                raise APIError("Cross-origin API requests are not allowed.", 403)
            if request.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
                raise APIError("Open SignalLab directly in this browser tab.", 403)
            if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                if not request.is_json:
                    raise APIError("Send an application/json request body.", 415)
                referer = request.headers.get("Referer")
                if referer:
                    parsed = urlsplit(referer)
                    if f"{parsed.scheme}://{parsed.netloc}" != request.host_url.rstrip("/"):
                        raise APIError("Cross-origin API requests are not allowed.", 403)
            if not request.path.startswith("/api/auth/"):
                if not session_user():
                    raise APIError("Please sign in to continue.", 401)
                if request.path != "/api/me":
                    require()
                if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                    check_csrf()

    def check_csrf():
        if not session_user():
            raise APIError("Please sign in to continue.", 401)
        supplied = request.headers.get("X-CSRF-Token", "")
        expected = csrf_for_token(request.cookies.get(COOKIE_NAME, ""))
        if not hmac.compare_digest(supplied, expected):
            raise APIError("Your session safety token is missing or invalid. Reload and try again.", 403)

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(APIError)
    def api_error(error):
        response = jsonify(error=error.message)
        response.status_code = error.status
        if error.retry_after:
            response.headers["Retry-After"] = str(error.retry_after)
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith("/api/"):
            return jsonify(error=error.description), error.code
        return error

    @app.errorhandler(Exception)
    def unexpected_error(error):
        # Do not expose SMTP credentials, OTPs, paths, or stack traces to clients/logs.
        app.logger.error("Request failed (%s)", type(error).__name__)
        return jsonify(error="The request could not be completed. Please try again."), 500

    def body() -> dict:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise APIError("A JSON object is required.")
        return payload

    def normalized_email(value) -> str:
        if (not isinstance(value, str) or len(value) > 254
                or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", value.strip())):
            raise APIError("Enter a valid email address.")
        return value.strip().lower()

    def string(payload, key, limit, required=False, default=""):
        value = payload.get(key, default)
        if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 and c not in "\n\t" for c in value):
            raise APIError(f"{key.replace('_', ' ').title()} must be text of at most {limit} characters.")
        value = value.strip()
        if required and not value:
            raise APIError(f"{key.replace('_', ' ').title()} is required.")
        return value

    def profile_fields(payload, partial=False):
        fields = {"name": 80, "institution": 120, "department": 100, "identifier": 60, "semester": 40, "phone": 30}
        return {name: string(payload, name, limit, required=name not in ("phone", "semester"))
                for name, limit in fields.items() if not partial or name in payload}

    def auth_result(user=None, token=None):
        result = dict(authenticated=bool(user), email=user["email"] if user else None, user=public_user(user) if user else None,
                      mode=mode(), demo_available=bool(app.config["DEMO_MODE"] and _loopback(request.remote_addr)),
                      mail_configured=mail_configured(), admin_email=ADMIN_EMAIL, settings=settings())
        if user:
            result["csrf_token"] = csrf_for_token(token or request.cookies.get(COOKIE_NAME, ""))
            result["verified_with"] = user["verified_with"] if "verified_with" in user.keys() else None
        return result

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/admin")
    @app.get("/admin/")
    def admin_portal():
        # Public sign-in shell; every administrative data route requires admin.
        return send_from_directory(app.static_folder, "admin.html")

    @app.get("/api/auth/status")
    def auth_status():
        return jsonify(auth_result(session_user()))

    def send_otp(email: str, code: str):
        message = EmailMessage()
        message["Subject"] = "Your SignalLab sign-in code"
        message["From"] = app.config["SMTP_FROM"] or app.config["SMTP_USERNAME"]
        message["To"] = email
        message.set_content(
            f"Your SignalLab sign-in code is {code}.\n\n"
            "It expires in 5 minutes and can only be used once.\n"
            "If you did not request it, ignore this message.\n"
        )
        if app.config["EMAIL_TRANSPORT"] == "brevo_api":
            name, address = parseaddr(str(message["From"]))
            payload = {"sender": {"name": name or "SignalLab", "email": address},
                       "to": [{"email": email}], "subject": str(message["Subject"]),
                       "textContent": message.get_content()}
            request = urllib.request.Request("https://api.brevo.com/v3/smtp/email",
                data=json.dumps(payload).encode(), method="POST",
                headers={"api-key": app.config["BREVO_API_KEY"], "Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=15) as response:
                if response.status != 201:
                    raise RuntimeError("Email provider did not accept the message")
            return
        context = ssl.create_default_context()
        if app.config["SMTP_USE_SSL"]:
            smtp = smtplib.SMTP_SSL(app.config["SMTP_HOST"], app.config["SMTP_PORT"], timeout=10, context=context)
        else:
            smtp = smtplib.SMTP(app.config["SMTP_HOST"], app.config["SMTP_PORT"], timeout=10)
        with smtp:
            if not app.config["SMTP_USE_SSL"]:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
            smtp.login(app.config["SMTP_USERNAME"], app.config["SMTP_PASSWORD"])
            smtp.send_message(message)

    def issue_code(payload, pending=None):
        email = normalized_email(payload.get("email"))
        delivery = payload.get("delivery", "demo" if app.config["DEMO_MODE"] else "email")
        if delivery not in ("demo", "email"):
            raise APIError("Choose demo or email delivery.")
        if delivery == "demo" and (not app.config["DEMO_MODE"] or not _loopback(request.remote_addr)):
            raise APIError("Demo codes are available only in an explicitly enabled local demo.", 403)
        stamp, ip = now(), request.remote_addr or "unknown"
        connection = db()
        connection.execute("BEGIN IMMEDIATE")
        try:
            recent_ip = connection.execute(
                "SELECT COUNT(*) FROM auth_requests WHERE ip=? AND created_at>?", (ip, stamp - 3600)
            ).fetchone()[0]
            recent_email = connection.execute(
                "SELECT COUNT(*) FROM auth_requests WHERE email=? AND created_at>?", (email, stamp - 3600)
            ).fetchone()[0]
            daily_email = connection.execute(
                "SELECT COUNT(*) FROM auth_requests WHERE email=? AND created_at>?", (email, stamp - 86400)
            ).fetchone()[0]
            if recent_ip >= 20 or recent_email >= 6 or daily_email >= 20:
                raise APIError("Too many code requests. Please wait before trying again.", 429, 3600)
            connection.execute("INSERT INTO auth_requests(email,ip,created_at) VALUES(?,?,?)", (email, ip, stamp))
            user = connection.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if pending is None and user is None:
                connection.commit()
                raise APIError("No account found. Create an account first.", 403)
            if pending is not None and user is not None:
                connection.commit()
                raise APIError("This email already has an account. Sign in instead.", 409)
            if user is not None and user["status"] == "suspended":
                connection.commit()
                raise APIError("This account is suspended. Contact the administrator.", 403)
            latest = connection.execute(
                "SELECT created_at FROM otp_challenges WHERE email=? ORDER BY created_at DESC LIMIT 1", (email,)
            ).fetchone()
            if latest and stamp - latest["created_at"] < 60:
                connection.commit()
                raise APIError("Please wait 60 seconds before requesting another code.", 429,
                               max(1, math.ceil(60 - (stamp - latest["created_at"]))))
            if delivery == "email" and not mail_configured():
                connection.commit()
                raise APIError("Email delivery is not configured. Add SMTP settings to .env, or start the local demo.", 503)
            code, challenge_id = f"{secrets.randbelow(1_000_000):06d}", secrets.token_urlsafe(24)
            connection.execute("UPDATE otp_challenges SET consumed_at=? WHERE email=? AND consumed_at IS NULL", (stamp, email))
            connection.execute(
                "INSERT INTO otp_challenges(id,email,code_hmac,created_at,expires_at,delivery,pending_json) VALUES(?,?,?,?,?,?,?)",
                (challenge_id, email, digest(f"otp:{delivery}:{challenge_id}:{email}:{code}"), stamp,
                 stamp + OTP_LIFETIME, delivery, json.dumps(pending) if pending is not None else None),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        if delivery == "email":
            try:
                send_otp(email, code)
            except Exception as error:
                connection.execute("UPDATE otp_challenges SET consumed_at=? WHERE id=?", (now(), challenge_id))
                connection.commit()
                app.logger.warning("Email delivery failed (%s)", type(error).__name__)
                raise APIError("Email delivery failed. Check the SMTP configuration and request a new code after one minute.", 503)
        result = dict(message="Local demo code ready; no email was sent." if delivery == "demo" else "A sign-in code was sent to your email.",
                      challenge_id=challenge_id, expires_in=OTP_LIFETIME, mode="demo" if delivery == "demo" else "smtp",
                      delivery=delivery)
        if delivery == "demo":
            result["demo_code"] = code
        return jsonify(result)

    @app.post("/api/auth/request")
    def request_code():
        return issue_code(body())

    @app.post("/api/auth/signup")
    def signup():
        if not settings()["registration_enabled"]:
            raise APIError("Registration is currently closed by the administrator.", 403)
        payload = body()
        if any(key in payload for key in ("role", "status", "permissions", "permissions_json", "is_owner")):
            raise APIError("Account privileges can only be assigned by the administrator.", 403)
        role = payload.get("requested_role", "student")
        if role not in ("student", "faculty"):
            raise APIError("Choose student or faculty.")
        if normalized_email(payload.get("email")) == ADMIN_EMAIL:
            raise APIError("The reserved administrator account cannot be registered.", 403)
        pending = {**profile_fields(payload), "role": role}
        return issue_code(payload, pending)

    @app.post("/api/auth/verify")
    def verify_code():
        payload = body()
        email = normalized_email(payload.get("email"))
        challenge_id, code = payload.get("challenge_id"), payload.get("code")
        if (not isinstance(challenge_id, str) or len(challenge_id) > 100 or not isinstance(code, str)
                or len(code) != 6 or not code.isascii() or not code.isdigit()):
            raise APIError("Enter the six-digit code from your current sign-in request.")
        connection, stamp = db(), now()
        connection.execute("BEGIN IMMEDIATE")
        try:
            challenge = connection.execute("SELECT * FROM otp_challenges WHERE id=? AND email=?", (challenge_id, email)).fetchone()
            if (not challenge or challenge["consumed_at"] is not None or challenge["expires_at"] <= stamp
                    or challenge["attempts"] >= OTP_MAX_ATTEMPTS
                    or (challenge["delivery"] == "demo" and not app.config["DEMO_MODE"])):
                raise APIError("This code is invalid, expired, or already used. Request a new one.", 401)
            expected = digest(f"otp:{challenge['delivery']}:{challenge_id}:{email}:{code}")
            if not hmac.compare_digest(challenge["code_hmac"], expected):
                connection.execute("UPDATE otp_challenges SET attempts=attempts+1 WHERE id=?", (challenge_id,))
                connection.commit()
                raise APIError("The code does not match. Check it and try again.", 401)
            connection.execute("UPDATE otp_challenges SET consumed_at=? WHERE id=?", (stamp, challenge_id))
            user = connection.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if challenge["pending_json"]:
                if user is not None:
                    raise APIError("An account already exists. Sign in with a new code.", 409)
                if not settings()["registration_enabled"]:
                    raise APIError("Registration has been closed by the administrator.", 403)
                pending = json.loads(challenge["pending_json"])
                account_status = "pending" if pending["role"] == "faculty" and settings()["faculty_approval"] else "active"
                columns = ("name", "institution", "department", "identifier", "semester", "phone", "role")
                connection.execute(
                    "INSERT INTO users(email,created_at,name,institution,department,identifier,semester,phone,role,status) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?)", (email, stamp, *(pending[key] for key in columns), account_status))
                user = connection.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
                audit("account.registered", user["id"], {"role": pending["role"], "status": account_status}, actor_id=user["id"])
            if user is None or user["status"] == "suspended":
                raise APIError("This account is unavailable. Contact the administrator.", 403)
            old_token = request.cookies.get(COOKIE_NAME, "")
            if old_token:
                connection.execute("DELETE FROM sessions WHERE token_digest=?", (digest("session:" + old_token),))
            connection.execute("DELETE FROM sessions WHERE expires_at<=?", (stamp,))
            token = secrets.token_hex(32)
            connection.execute("INSERT INTO sessions(token_digest,user_id,created_at,expires_at,verified_with) VALUES(?,?,?,?,?)",
                               (digest("session:" + token), user["id"], stamp, stamp + SESSION_LIFETIME, challenge["delivery"]))
            audit("account.signed_in", user["id"], {"delivery": challenge["delivery"]}, actor_id=user["id"])
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        result = auth_result(user, token)
        result["verified_with"] = challenge["delivery"]
        response = jsonify(result)
        response.set_cookie(COOKIE_NAME, token, max_age=SESSION_LIFETIME, httponly=True, samesite="Strict",
                            secure=app.config["COOKIE_SECURE"] or request.is_secure, path="/")
        return response

    @app.post("/api/auth/logout")
    def logout():
        check_csrf()
        db().execute("DELETE FROM sessions WHERE token_digest=?", (session_user()["token_digest"],))
        db().commit()
        response = jsonify(authenticated=False)
        response.delete_cookie(COOKIE_NAME, path="/", samesite="Strict", httponly=True,
                               secure=app.config["COOKIE_SECURE"] or request.is_secure)
        return response

    def engine():
        return app.config.get("ENGINE") or importlib.import_module("engine")

    def parameters(payload):
        p_ns, p_ew, seed = payload.get("p_ns", .4), payload.get("p_ew", .2), payload.get("seed", 42)
        if any(isinstance(value, bool) or not isinstance(value, (int, float))
               or not math.isfinite(value) or not 0 <= value <= 1 for value in (p_ns, p_ew)):
            raise APIError("Arrival probabilities must be numbers between 0 and 1.")
        if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
            raise APIError("Seed must be a whole number between 0 and 4294967295.")
        return float(p_ns), float(p_ew), seed

    @app.get("/api/bootstrap")
    def bootstrap():
        data = dict(engine().bootstrap())
        if "view_code" not in permissions(session_user()):
            data["sources"], data["functions"] = {}, []
        return jsonify(data)

    @app.get("/api/preview")
    def preview():
        return jsonify(engine().simulate(.4, .2, 42))

    @app.post("/api/simulate")
    def simulate():
        require("run_experiments")
        p_ns, p_ew, seed = parameters(body())
        result = engine().simulate(p_ns, p_ew, seed)
        summary = result.get("summary", {})
        improvement = result.get("improvement_pct", summary.get("improvement_pct"))
        cursor = db().execute(
            "INSERT INTO runs(user_id,created_at,seed,p_ns,p_ew,improvement_pct,summary_json,result_json) VALUES(?,?,?,?,?,?,?,?)",
            (session_user()["id"], now(), seed, p_ns, p_ew, improvement,
             json.dumps(summary, allow_nan=False), json.dumps(result, allow_nan=False)),
        )
        db().commit()
        return jsonify({**result, "run_id": cursor.lastrowid})

    @app.get("/api/evaluate")
    def evaluate():
        require("evaluate")
        try:
            p_ns = float(request.args.get("p_ns", ".4"))
            p_ew = float(request.args.get("p_ew", ".2"))
        except ValueError:
            raise APIError("Arrival probabilities must be numbers between 0 and 1.")
        p_ns, p_ew, _seed = parameters(dict(p_ns=p_ns, p_ew=p_ew))
        return jsonify(engine().evaluate_scenarios(p_ns, p_ew))

    @app.post("/api/train")
    def train():
        require("train_model")
        body()
        result = engine().train_model()
        audit("model.trained")
        db().commit()
        return jsonify(result)

    @app.get("/api/runs")
    def runs():
        rows = db().execute(
            "SELECT id,created_at,seed,p_ns,p_ew,improvement_pct,summary_json FROM runs WHERE user_id=? ORDER BY id DESC LIMIT 100",
            (session_user()["id"],),
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["created_at"] = _utc(item["created_at"])
            item["summary"] = json.loads(item.pop("summary_json"))
            result.append(item)
        return jsonify(runs=result)

    @app.get("/api/runs/<int:run_id>")
    def run_detail(run_id):
        row = db().execute("SELECT result_json FROM runs WHERE id=? AND user_id=?", (run_id, session_user()["id"])).fetchone()
        if row is None and "review_submissions" in permissions(session_user()):
            row = db().execute(
                "SELECT r.result_json FROM runs r JOIN submissions s ON s.run_id=r.id "
                "JOIN assignments a ON a.id=s.assignment_id JOIN classes c ON c.id=a.class_id "
                "WHERE r.id=? AND (c.owner_id=? OR ?=1) LIMIT 1",
                (run_id, session_user()["id"], int(project_admin(session_user())))).fetchone()
        if row is None:
            raise APIError("Run not found.", 404)
        return jsonify({**json.loads(row["result_json"]), "run_id": run_id})

    @app.get("/api/export")
    def export_runs():
        require("export_data")
        rows = db().execute(
            "SELECT id,created_at,seed,p_ns,p_ew,improvement_pct,summary_json FROM runs WHERE user_id=? ORDER BY id DESC",
            (session_user()["id"],),
        ).fetchall()
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(["run_id", "created_at_utc", "seed", "p_ns", "p_ew", "improvement_pct", "summary_json"])
        for row in rows:
            writer.writerow([row["id"], _utc(row["created_at"]), row["seed"], row["p_ns"], row["p_ew"], row["improvement_pct"], row["summary_json"]])
        return Response(stream.getvalue(), mimetype="text/csv", headers={"Content-Disposition": 'attachment; filename="signallab-runs.csv"'})

    @app.get("/api/database")
    def database_overview():
        descriptions = {
            "users": "Verified profiles, account approval status, and server-enforced permissions.",
            "otp_challenges": "Expiring, single-use OTP challenge records; codes stored as keyed hashes.",
            "auth_requests": "Durable email and IP rate-limit events.",
            "sessions": "Expiring sessions; only keyed token digests are stored.",
            "runs": "Saved seeds, arrival settings, comparison metrics and complete replay data.",
            "classes": "Faculty-owned classrooms with random invite codes.",
            "class_members": "Membership links between a classroom and a user.",
            "assignments": "Classroom tasks with instructions and optional due dates.",
            "submissions": "Student reflections, owned experiment links, and faculty feedback.",
            "announcements": "Updates posted by classroom faculty or the administrator.",
            "audit_events": "Administrative and account events without OTPs or credentials.",
            "app_settings": "Presentation and registration preferences; no SMTP secrets.",
        }
        tables = []
        for name, description in descriptions.items():
            # Names are a fixed internal allowlist, never user input.
            columns = [dict(name=row["name"], type=row["type"], primary_key=bool(row["pk"]))
                       for row in db().execute(f"PRAGMA table_info({name})")]
            count = db().execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] if session_user()["role"] == "admin" else None
            tables.append(dict(name=name, count=count, description=description, columns=columns))
        return jsonify(engine="SQLite", persistent=True, tables=tables,
                       privacy="This view contains schema and counts only. OTP hashes and session digests are never returned.")

    @app.get("/api/me")
    def get_profile():
        return jsonify(user=public_user(session_user()))

    @app.patch("/api/me")
    def update_profile():
        payload = body()
        if set(payload) - {"name", "institution", "department", "identifier", "semester", "phone"}:
            raise APIError("Only profile details can be changed here. Privileges require administrator approval.", 403)
        fields = profile_fields(payload, partial=True)
        if not fields:
            raise APIError("Provide at least one profile detail.")
        db().execute("UPDATE users SET " + ",".join(f"{key}=?" for key in fields) + " WHERE id=?",
                     (*fields.values(), session_user()["id"]))
        audit("profile.updated", session_user()["id"], {"fields": list(fields)})
        db().commit()
        return jsonify(user=public_user(db().execute("SELECT * FROM users WHERE id=?", (session_user()["id"],)).fetchone()))

    @app.get("/api/admin/users")
    def admin_users():
        require_admin()
        users = [public_user(row) for row in db().execute("SELECT * FROM users ORDER BY created_at DESC,id DESC LIMIT 1000")]
        return jsonify(users=users, permissions=list(PERMISSIONS), role_defaults=ROLE_DEFAULTS)

    @app.patch("/api/admin/users/<int:user_id>")
    def admin_update_user(user_id):
        require_admin()
        payload = body()
        if not payload or set(payload) - {"role", "status", "permissions"}:
            raise APIError("Provide role, status, or permissions.")
        user = db().execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if user is None:
            raise APIError("User not found.", 404)
        if user["email"] == ADMIN_EMAIL:
            raise APIError("The reserved project owner cannot be demoted, suspended, or restricted.", 403)
        role, status = payload.get("role", user["role"]), payload.get("status", user["status"])
        if role not in ("student", "faculty") or status not in ("active", "pending", "suspended"):
            raise APIError("Choose a student or faculty role and an active, pending, or suspended status.")
        override = payload.get("permissions", json.loads(user["permissions_json"]) if user["permissions_json"] else None)
        if override is not None and (not isinstance(override, list) or len(override) > len(PERMISSIONS)
                                     or any(not isinstance(p, str) or p not in PERMISSIONS for p in override)):
            raise APIError("Permissions must be null for role defaults, or a list of supported permission names.")
        if override is not None:
            override = [p for p in PERMISSIONS if p in override]
        db().execute("UPDATE users SET role=?,status=?,permissions_json=? WHERE id=?",
                     (role, status, json.dumps(override) if override is not None else None, user_id))
        if status == "suspended":
            db().execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            db().execute("UPDATE otp_challenges SET consumed_at=? WHERE email=? AND consumed_at IS NULL", (now(), user["email"]))
        audit("user.permissions_updated", user_id, {"role": role, "status": status, "permissions": override})
        db().commit()
        return jsonify(user=public_user(db().execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()))

    @app.post("/api/admin/users/<int:user_id>/revoke")
    def admin_revoke(user_id):
        require_admin()
        body()
        user = db().execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if user is None:
            raise APIError("User not found.", 404)
        if user["email"] == ADMIN_EMAIL:
            raise APIError("Use Sign out to close your own administrator session.", 403)
        count = db().execute("DELETE FROM sessions WHERE user_id=?", (user_id,)).rowcount
        db().execute("UPDATE otp_challenges SET consumed_at=? WHERE email=? AND consumed_at IS NULL", (now(), user["email"]))
        audit("user.sessions_revoked", user_id, {"count": count})
        db().commit()
        return jsonify(revoked=count)

    @app.get("/api/admin/settings")
    def get_settings():
        require_admin()
        return jsonify(settings=settings())

    @app.patch("/api/admin/settings")
    def update_settings():
        require_admin()
        payload = body()
        if not payload or set(payload) - set(DEFAULT_SETTINGS):
            raise APIError("Only presentation and registration settings may be changed here. SMTP credentials stay in .env.")
        result = {}
        for key, value in payload.items():
            if isinstance(DEFAULT_SETTINGS[key], bool):
                if not isinstance(value, bool):
                    raise APIError(f"{key} must be true or false.")
                result[key] = value
            else:
                result[key] = string(payload, key, 120, required=key != "institution")
        if "default_theme" in result and result["default_theme"] not in ("garden", "midnight", "indigo", "sunset", "terminal"):
            raise APIError("Choose an available SignalLab theme.")
        for key, value in result.items():
            db().execute("UPDATE app_settings SET value_json=? WHERE key=?", (json.dumps(value), key))
        audit("settings.updated", "application", result)
        db().commit()
        return jsonify(settings=settings())

    @app.get("/api/admin/overview")
    def admin_overview():
        require_admin()
        stats = {name: db().execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                 for name in ("users", "classes", "assignments", "submissions", "runs")}
        for name, condition in (("active_users", "status='active'"), ("pending_faculty", "role='faculty' AND status='pending'"),
                                ("suspended_users", "status='suspended'")):
            stats[name] = db().execute("SELECT COUNT(*) FROM users WHERE " + condition).fetchone()[0]
        stats["sessions"] = db().execute("SELECT COUNT(*) FROM sessions WHERE expires_at>?", (now(),)).fetchone()[0]
        runs = []
        for row in db().execute("SELECT r.id,r.created_at,r.seed,r.p_ns,r.p_ew,r.improvement_pct,u.name AS user_name,u.email "
                                "FROM runs r JOIN users u ON u.id=r.user_id ORDER BY r.id DESC LIMIT 20"):
            item = dict(row)
            item["created_at"] = _utc(item["created_at"])
            runs.append(item)
        return jsonify(stats=stats, recent_runs=runs)

    @app.get("/api/admin/audit")
    def admin_audit():
        require_admin()
        events = []
        for row in db().execute("SELECT a.*,u.name AS actor_name,u.email AS actor_email FROM audit_events a "
                                "LEFT JOIN users u ON u.id=a.actor_id ORDER BY a.id DESC LIMIT 200"):
            item = dict(row)
            item["created_at"] = _utc(item["created_at"])
            item["details"] = json.loads(item.pop("details_json"))
            events.append(item)
        return jsonify(events=events)

    def classroom(class_id, manager=False, permission="manage_classes"):
        user = require(permission if manager else None)
        row = db().execute("SELECT c.*,u.name AS owner_name FROM classes c JOIN users u ON u.id=c.owner_id WHERE c.id=?",
                           (class_id,)).fetchone()
        if row is None:
            raise APIError("Classroom not found.", 404)
        is_manager = project_admin(user) or row["owner_id"] == user["id"]
        if manager and not is_manager:
            raise APIError("Only the classroom owner or administrator may manage it.", 403)
        if not is_manager and not db().execute("SELECT 1 FROM class_members WHERE class_id=? AND user_id=?", (class_id, user["id"])).fetchone():
            raise APIError("Classroom not found.", 404)
        return row, is_manager

    def public_class(row, is_manager):
        result = dict(row)
        result.update(created_at=_utc(row["created_at"]), archived=bool(row["archived"]), is_manager=is_manager,
                      member_count=db().execute("SELECT COUNT(*) FROM class_members WHERE class_id=?", (row["id"],)).fetchone()[0],
                      assignment_count=db().execute("SELECT COUNT(*) FROM assignments WHERE class_id=?", (row["id"],)).fetchone()[0])
        if not is_manager:
            result["code"] = None
        return result

    def public_submission(row, expose_identity=False):
        result = dict(row)
        result["submitted_at"] = _utc(result["submitted_at"])
        result["reviewed_at"] = _utc(result["reviewed_at"]) if result["reviewed_at"] else None
        if not expose_identity:
            result.pop("email", None)
        return result

    def submissions_query():
        return ("SELECT s.*,u.name AS user_name,u.email,v.name AS reviewer_name FROM submissions s "
                "JOIN users u ON u.id=s.user_id LEFT JOIN users v ON v.id=s.reviewer_id ")

    def public_assignment(row, is_manager=False):
        item = dict(row)
        item["created_at"] = _utc(item["created_at"])
        own = db().execute(submissions_query() + "WHERE s.assignment_id=? AND s.user_id=?", (row["id"], session_user()["id"])).fetchone()
        item["submission"] = public_submission(own) if own else None
        item["submission_count"] = (db().execute("SELECT COUNT(*) FROM submissions WHERE assignment_id=?", (row["id"],)).fetchone()[0]
                                    if is_manager else None)
        return item

    @app.get("/api/classes")
    def list_classes():
        user = require()
        rows = db().execute("SELECT DISTINCT c.*,u.name AS owner_name FROM classes c JOIN users u ON u.id=c.owner_id "
                            "LEFT JOIN class_members m ON m.class_id=c.id WHERE c.owner_id=? OR m.user_id=? OR ?=1 ORDER BY c.id DESC",
                            (user["id"], user["id"], int(project_admin(user)))).fetchall()
        return jsonify(classes=[public_class(row, row["owner_id"] == user["id"] or project_admin(user)) for row in rows])

    @app.post("/api/classes")
    def create_class():
        user = require("manage_classes")
        payload = body()
        name, description = string(payload, "name", 100, True), string(payload, "description", 1000)
        code = secrets.token_hex(5).upper()
        cursor = db().execute("INSERT INTO classes(name,description,code,owner_id,created_at) VALUES(?,?,?,?,?)",
                              (name, description, code, user["id"], now()))
        audit("class.created", cursor.lastrowid, {"name": name})
        db().commit()
        row, managed = classroom(cursor.lastrowid)
        return jsonify({"class": public_class(row, managed)}), 201

    @app.post("/api/classes/join")
    def join_class():
        user = require("join_classes")
        code = string(body(), "code", 30, True).upper()
        row = db().execute("SELECT c.*,u.name AS owner_name FROM classes c JOIN users u ON u.id=c.owner_id "
                           "WHERE c.code=? AND c.archived=0", (code,)).fetchone()
        if row is None:
            raise APIError("This classroom code was not found or the classroom is archived.", 404)
        if row["owner_id"] != user["id"]:
            db().execute("INSERT OR IGNORE INTO class_members(class_id,user_id,joined_at) VALUES(?,?,?)", (row["id"], user["id"], now()))
            audit("class.joined", row["id"])
        db().commit()
        return jsonify({"class": public_class(row, row["owner_id"] == user["id"] or project_admin(user))})

    @app.get("/api/classes/<int:class_id>")
    def class_detail(class_id):
        row, manager = classroom(class_id)
        members = []
        if manager:
            for member in db().execute("SELECT u.id,u.name,u.email,u.role,u.institution,u.department,u.identifier,m.joined_at "
                                       "FROM class_members m JOIN users u ON u.id=m.user_id WHERE m.class_id=? ORDER BY u.name", (class_id,)):
                item = dict(member)
                item["joined_at"] = _utc(item["joined_at"])
                members.append(item)
        tasks = [public_assignment(task, manager) for task in db().execute("SELECT * FROM assignments WHERE class_id=? ORDER BY id DESC", (class_id,))]
        announcements = []
        for announcement in db().execute("SELECT a.*,u.name AS author_name FROM announcements a JOIN users u ON u.id=a.author_id "
                                          "WHERE a.class_id=? ORDER BY a.id DESC LIMIT 100", (class_id,)):
            item = dict(announcement)
            item["created_at"] = _utc(item["created_at"])
            announcements.append(item)
        return jsonify({"class": public_class(row, manager), "members": members, "assignments": tasks, "announcements": announcements})

    @app.patch("/api/classes/<int:class_id>")
    def update_class(class_id):
        row, manager = classroom(class_id, manager=True)
        payload = body()
        if set(payload) - {"name", "description", "archived"} or not payload:
            raise APIError("Provide name, description, or archived.")
        name = string(payload, "name", 100, True, row["name"])
        description = string(payload, "description", 1000, default=row["description"])
        archived = payload.get("archived", bool(row["archived"]))
        if not isinstance(archived, bool):
            raise APIError("Archived must be true or false.")
        db().execute("UPDATE classes SET name=?,description=?,archived=? WHERE id=?", (name, description, int(archived), class_id))
        audit("class.updated", class_id, {"archived": archived})
        db().commit()
        row, manager = classroom(class_id)
        return jsonify({"class": public_class(row, manager)})

    @app.post("/api/classes/<int:class_id>/assignments")
    def create_assignment(class_id):
        row, _ = classroom(class_id, manager=True)
        if row["archived"]:
            raise APIError("This classroom is archived.", 409)
        payload = body()
        title, instructions = string(payload, "title", 160, True), string(payload, "instructions", 5000, True)
        due_at = payload.get("due_at") or None
        if due_at is not None:
            try:
                if not isinstance(due_at, str) or len(due_at) > 40:
                    raise ValueError()
                parsed = datetime.fromisoformat(due_at.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    raise ValueError()
                due_at = parsed.astimezone(timezone.utc).isoformat()
            except ValueError:
                raise APIError("Due date must include a timezone (an ISO 8601 timestamp).")
        cursor = db().execute("INSERT INTO assignments(class_id,title,instructions,due_at,created_at) VALUES(?,?,?,?,?)",
                              (class_id, title, instructions, due_at, now()))
        audit("assignment.created", cursor.lastrowid, {"class_id": class_id})
        db().commit()
        return jsonify(assignment=public_assignment(db().execute("SELECT * FROM assignments WHERE id=?", (cursor.lastrowid,)).fetchone(), True)), 201

    @app.post("/api/classes/<int:class_id>/announcements")
    def create_announcement(class_id):
        row, _ = classroom(class_id, manager=True)
        if row["archived"]:
            raise APIError("This classroom is archived.", 409)
        payload = body()
        title, content = string(payload, "title", 160, True), string(payload, "body", 4000, True)
        stamp = now()
        cursor = db().execute("INSERT INTO announcements(class_id,author_id,title,body,created_at) VALUES(?,?,?,?,?)",
                              (class_id, session_user()["id"], title, content, stamp))
        audit("announcement.created", cursor.lastrowid, {"class_id": class_id})
        db().commit()
        return jsonify(announcement=dict(id=cursor.lastrowid, class_id=class_id, title=title, body=content,
                                          author_name=session_user()["name"], created_at=_utc(stamp))), 201

    def assignment_context(assignment_id, manager=False, permission="review_submissions"):
        row = db().execute("SELECT * FROM assignments WHERE id=?", (assignment_id,)).fetchone()
        if row is None:
            raise APIError("Assignment not found.", 404)
        classroom_row, managed = classroom(row["class_id"], manager=manager, permission=permission)
        return row, classroom_row, managed

    @app.post("/api/assignments/<int:assignment_id>/submit")
    def submit_assignment(assignment_id):
        user = require("join_classes")
        task, classroom_row, _ = assignment_context(assignment_id)
        if classroom_row["archived"]:
            raise APIError("This classroom is archived.", 409)
        if not db().execute("SELECT 1 FROM class_members WHERE class_id=? AND user_id=?", (task["class_id"], user["id"])).fetchone():
            raise APIError("Only enrolled members can submit to an assignment.", 403)
        payload = body()
        content = string(payload, "text", 6000, True)
        run_id = payload.get("run_id")
        if run_id is not None and (isinstance(run_id, bool) or not isinstance(run_id, int) or run_id < 1):
            raise APIError("Choose a saved experiment from your own account.")
        if run_id is not None and not db().execute("SELECT 1 FROM runs WHERE id=? AND user_id=?", (run_id, user["id"])).fetchone():
            raise APIError("That experiment is not available in your account.", 403)
        # Serialize the reviewed-state check with the write so a concurrent review
        # cannot be followed by an unnoticed change to the graded submission.
        db().execute("BEGIN IMMEDIATE")
        existing = db().execute("SELECT * FROM submissions WHERE assignment_id=? AND user_id=?", (assignment_id, user["id"])).fetchone()
        if existing and existing["reviewed_at"] is not None:
            raise APIError("This submission has been reviewed and is locked.", 409)
        db().execute("INSERT INTO submissions(assignment_id,user_id,text,run_id,submitted_at) VALUES(?,?,?,?,?) "
                     "ON CONFLICT(assignment_id,user_id) DO UPDATE SET text=excluded.text,run_id=excluded.run_id,submitted_at=excluded.submitted_at",
                     (assignment_id, user["id"], content, run_id, now()))
        audit("assignment.submitted", assignment_id)
        db().commit()
        row = db().execute(submissions_query() + "WHERE s.assignment_id=? AND s.user_id=?", (assignment_id, user["id"])).fetchone()
        return jsonify(submission=public_submission(row))

    @app.get("/api/assignments/<int:assignment_id>/submissions")
    def assignment_submissions(assignment_id):
        assignment_context(assignment_id, manager=True)
        rows = db().execute(submissions_query() + "WHERE s.assignment_id=? ORDER BY s.submitted_at DESC", (assignment_id,)).fetchall()
        return jsonify(submissions=[public_submission(row, True) for row in rows])

    @app.post("/api/submissions/<int:submission_id>/review")
    def review_submission(submission_id):
        row = db().execute("SELECT * FROM submissions WHERE id=?", (submission_id,)).fetchone()
        if row is None:
            raise APIError("Submission not found.", 404)
        assignment_context(row["assignment_id"], manager=True)
        payload = body()
        score = payload.get("score")
        if isinstance(score, bool) or not isinstance(score, (float, int)) or not math.isfinite(score) or not 0 <= score <= 100:
            raise APIError("Score must be a number between 0 and 100.")
        feedback = string(payload, "feedback", 4000, True)
        db().execute("UPDATE submissions SET score=?,feedback=?,reviewer_id=?,reviewed_at=? WHERE id=?",
                     (score, feedback, session_user()["id"], now(), submission_id))
        audit("submission.reviewed", submission_id, {"score": score})
        db().commit()
        result = db().execute(submissions_query() + "WHERE s.id=?", (submission_id,)).fetchone()
        return jsonify(submission=public_submission(result, True))

    return app


def main():
    parser = argparse.ArgumentParser(description="SignalLab traffic RL presentation app")
    parser.add_argument("--demo", action="store_true", help="Enable localhost-only displayed demo OTP; email delivery can still be selected when configured")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if args.demo and not _loopback(args.host):
        parser.error("--demo can only bind a loopback IP such as 127.0.0.1")
    try:
        check_listen_address(args.host, args.port)
    except OSError:
        parser.error(f"Cannot start SignalLab at {args.host}:{args.port}: the address is unavailable or the port is already in use. "
                     "Stop the existing SignalLab server first, or choose another --port. No new server was started.")
    app = create_app(dict(DEMO_MODE=args.demo, HOST=args.host))
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    print(f"SignalLab: http://{args.host}:{args.port}", flush=True)
    if args.demo:
        print("LOCAL DEMO ENABLED: displayed codes stay in this browser. Real email remains optional when SMTP is configured.", flush=True)
    elif not all(app.config[key] for key in ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD")):
        print("Email OTP is not configured. Add SMTP settings to .env; see README.md.", flush=True)
    app.run(host=args.host, port=args.port, debug=False, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
