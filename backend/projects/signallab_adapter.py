"""Mount the complete SignalLab studio behind the hub's authenticated gateway.

The outer WSGI gateway MUST validate the hub session and a current SignalLab
project grant on every request before setting hub.user and hub.csrf in environ.
Neither value is read from an HTTP header. Standalone OTP sessions are disabled.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import re
import time

from flask import jsonify, request

from vendor.signallab.server import ADMIN_EMAIL, create_app

MOUNT_PATH = "/projects/signallab/app"
ROOT = Path(__file__).resolve().parents[1]


def create_signallab_app(database_path, model_data_dir, secret_key: bytes, *,
                         demo_mode=False, trusted_hosts=None):
    """Return a Flask WSGI app mounted at MOUNT_PATH via DispatcherMiddleware.

    Runtime paths must belong to the new hub. No original data or credentials
    are accessed. Existing SignalLab users need a separately approved import.
    hub.user: {id, email, name, is_admin, can_manage}; hub.csrf: session token.
    hub.verified_with: email/demo; demo is for the hub's loopback-only test mode.
    """
    if not isinstance(secret_key, bytes) or len(secret_key) < 32:
        raise ValueError("SignalLab integration requires at least 32 secret bytes.")
    database_path, model_data_dir = Path(database_path), Path(model_data_dir)
    model_data_dir.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location(
        "hub_signallab_engine_" + str(id(model_data_dir)),
        ROOT / "vendor" / "signallab" / "engine.py")
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    engine.DATA = model_data_dir

    def identity(connection):
        person = request.environ.get("hub.user")
        if not isinstance(person, dict):
            return None
        email = str(person.get("email", "")).strip().lower()
        hub_id = person.get("id")
        if not email or not isinstance(hub_id, int) or isinstance(hub_id, bool):
            return None
        manager = bool(person.get("is_admin") or person.get("can_manage"))
        # Stable mapping retains project-owned runs/classes even when integer
        # account IDs differ. Never reassign an existing account by a supplied ID.
        connection.execute("CREATE TABLE IF NOT EXISTS hub_identity_map ("
                           "hub_user_id INTEGER PRIMARY KEY, "
                           "legacy_user_id INTEGER NOT NULL UNIQUE REFERENCES users(id))")
        mapped = connection.execute(
            "SELECT u.* FROM users u JOIN hub_identity_map m ON m.legacy_user_id=u.id "
            "WHERE m.hub_user_id=?", (hub_id,)).fetchone()
        if mapped is not None and mapped["email"] != email:
            return None
        user = mapped or connection.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user is None:
            connection.execute(
                "INSERT INTO users(email,role,created_at,name,status) VALUES(?,?,?,?, 'active')",
                (email, "admin" if manager else "student", time.time(), str(person.get("name", ""))[:80]))
            user = connection.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        connection.execute("INSERT OR IGNORE INTO hub_identity_map(hub_user_id,legacy_user_id) VALUES(?,?)",
                           (hub_id, user["id"]))
        if manager:
            connection.execute("UPDATE users SET role='admin',status='active',permissions_json=NULL WHERE id=?",
                               (user["id"],))
        else:
            # Removing the hub assignment revokes legacy administrative powers
            # immediately; a previous module role cannot preserve them.
            connection.execute("UPDATE users SET role='student',permissions_json=NULL WHERE id=?", (user["id"],))
        connection.commit()
        result = dict(connection.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone())
        result.update(_hub_can_manage=manager,
                      verified_with=request.environ.get("hub.verified_with", "email"),
                      token_digest="")
        return result

    app = create_app({
        "DATABASE": database_path, "SECRET_KEY_BYTES": secret_key,
        "LOAD_DOTENV": False, "DEMO_MODE": False, "COOKIE_SECURE": True,
        "HOST": "127.0.0.1", "TRUSTED_HOSTS": trusted_hosts or ["localhost", "127.0.0.1", "[::1]"],
        "SMTP_HOST": "", "SMTP_USERNAME": "", "SMTP_PASSWORD": "", "SMTP_FROM": "",
        "BREVO_API_KEY": "", "EMAIL_TRANSPORT": "hub", "ENGINE": engine,
        "HUB_IDENTITY": identity,
        "HUB_CSRF": lambda: str(request.environ.get("hub.csrf", "")),
    })
    app.config["HUB_DEMO_MODE"] = bool(demo_mode)

    def hub_only():
        person = request.environ.get("hub.user")
        csrf = request.environ.get("hub.csrf")
        if not isinstance(person, dict) or not isinstance(csrf, str) or not csrf:
            return jsonify(error="Open SignalLab from the hub and verify project access."), 401
        if request.path.startswith("/api/auth/") and request.path != "/api/auth/status":
            return jsonify(error="Authentication is managed by the project hub.", hub_url="/hub"), 403
        if re.fullmatch(r"/api/admin/users/\d+/revoke", request.path):
            return jsonify(error="Revoke hub sessions from the hub administration tab."), 409
        if re.fullmatch(r"/api/admin/users/\d+", request.path) and request.method == 'PATCH':
            return jsonify(error="Roles and permissions are managed centrally in the hub administration tab."), 409

    # Gate before the preserved module's session/CSRF checks, including static
    # HTML and assets, so a directly mounted subapp fails closed without hub context.
    app.before_request_funcs.setdefault(None, []).insert(0, hub_only)
    return app
