"""Authentication and authorization regression tests. No external service calls."""
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import pytest
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import security


@pytest.fixture
def identity_env(tmp_path, monkeypatch):
    clock = {"now": 2_000_000_000.0}
    monkeypatch.setattr(security.time, "time", lambda: clock["now"])
    store = security.Store(tmp_path / "auth.sqlite3")
    config = {
        "DEMO": False,
        "SECRET_KEY": "test-only-secret-" * 4,
        "PUBLIC_ORIGIN": "https://hub.example",
        "RECAPTCHA_MODE": "enterprise",
        "RECAPTCHA_PROJECT_ID": "test-project",
        "RECAPTCHA_SITE_KEY": "test-site-key",
        "RECAPTCHA_API_KEY": "test-api-key",
        "RECAPTCHA_SECRET_KEY": "test-legacy-key",
        "BREVO_API_KEY": "test-mail-key",
        "BREVO_SENDER_EMAIL": "sender@example.com",
    }
    messages = []
    provider = {"valid": True, "hostname": "hub.example", "age": 0, "error": False}

    def fake_post(url, **kwargs):
        if provider["error"]:
            raise requests.ConnectionError("Simulated provider outage")
        if url.startswith("https://recaptchaenterprise.googleapis.com/"):
            assert kwargs["json"]["event"]["siteKey"] == "test-site-key"
            data = {"tokenProperties": {
                "valid": provider["valid"], "hostname": provider["hostname"],
                "createTime": datetime.fromtimestamp(clock["now"] - provider["age"], timezone.utc).isoformat(),
            }}
        elif url == "https://www.google.com/recaptcha/api/siteverify":
            data = {"success": provider["valid"], "hostname": provider["hostname"],
                    "challenge_ts": datetime.fromtimestamp(clock["now"] - provider["age"], timezone.utc).isoformat()}
        elif url == "https://api.brevo.com/v3/smtp/email":
            if provider.get("mail_error"): raise requests.ConnectionError("Simulated mail outage")
            messages.append(kwargs["json"])
            data = {"messageId": "fake-message"}
        else:
            raise AssertionError(f"Unexpected network endpoint: {url}")
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: data)

    monkeypatch.setattr(security.requests, "post", fake_post)
    identity = security.Identity(store, config)
    raw, anonymous = store.new_session("production")

    def issue(email="reader@example.com", purpose="login", user=None, token=None):
        result = identity.issue(user or anonymous, email, purpose, "127.0.0.1", token or security.secrets.token_urlsafe(24))
        assert "preview_code" not in result
        code = re.search(r"\bis (\d{6})\.", messages[-1]["textContent"]).group(1)
        return result["challenge_id"], code

    return SimpleNamespace(store=store, config=config, clock=clock, identity=identity,
                           messages=messages, provider=provider, raw=raw, anonymous=anonymous, issue=issue)


def test_otp_is_session_and_purpose_bound_then_consumed(identity_env):
    e = identity_env
    challenge, code = e.issue()
    _, stranger = e.store.new_session("production")
    with pytest.raises(ValueError):
        e.identity.verify(stranger, challenge, code, "login")
    with pytest.raises(ValueError):
        e.identity.verify(e.anonymous, challenge, code, "terralens")
    user_id = e.identity.verify(e.anonymous, challenge, code, "login")
    assert isinstance(user_id, int)
    with pytest.raises(ValueError):
        e.identity.verify(e.anonymous, challenge, code, "login")


def test_otp_maximum_guesses_persist_and_correct_code_cannot_unlock_after_limit(identity_env):
    e = identity_env
    challenge, code = e.issue()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        with pytest.raises(ValueError):
            e.identity.verify(e.anonymous, challenge, wrong, "login")
    with pytest.raises(ValueError):
        e.identity.verify(e.anonymous, challenge, code, "login")
    with e.store.db() as db:
        assert db.execute("SELECT attempts FROM challenges WHERE id=?", (challenge,)).fetchone()[0] == 5


def test_otp_expires_and_resend_invalidates_previous_code(identity_env):
    e = identity_env
    old, old_code = e.issue()
    e.clock["now"] += 31
    new, new_code = e.issue()
    with pytest.raises(ValueError):
        e.identity.verify(e.anonymous, old, old_code, "login")
    e.clock["now"] += 301
    with pytest.raises(ValueError):
        e.identity.verify(e.anonymous, new, new_code, "login")


def test_resend_cooldown_prevents_another_email(identity_env):
    e = identity_env
    e.issue()
    with pytest.raises(ValueError, match="Too many"):
        e.issue()
    assert len(e.messages) == 1


def test_disabled_account_cannot_finish_an_already_issued_login(identity_env):
    e = identity_env
    challenge, code = e.issue()
    with e.store.db() as db:
        db.execute("INSERT INTO people(email,disabled) VALUES(?,1)", ("reader@example.com",))
    with pytest.raises(ValueError, match="unavailable"):
        e.identity.verify(e.anonymous, challenge, code, "login")


def test_rotation_invalidates_old_session_challenges_and_project_grants(identity_env):
    e = identity_env
    challenge, code = e.issue()
    with e.store.db() as db:
        db.execute("INSERT INTO grants VALUES(?,?,?)", (e.anonymous["id"], "terralens", e.clock["now"] + 600))
    new_raw, new_session = e.store.new_session("production", old_sid=e.anonymous["id"])
    assert new_raw != e.raw
    assert new_session["csrf"] != e.anonymous["csrf"]
    assert e.store.session(e.raw, "production") is None
    with pytest.raises(ValueError):
        e.identity.verify(e.anonymous, challenge, code, "login")
    with e.store.db() as db:
        assert db.execute("SELECT COUNT(*) FROM grants WHERE sid=?", (e.anonymous["id"],)).fetchone()[0] == 0


def test_session_mode_and_expiry_are_enforced(identity_env):
    e = identity_env
    assert e.store.session(e.raw, "demo") is None
    e.clock["now"] += 8 * 3600 + 1
    assert e.store.session(e.raw, "production") is None


@pytest.mark.parametrize("mode", ["enterprise", "legacy"])
@pytest.mark.parametrize("override", [
    {"valid": False}, {"hostname": "attacker.example"}, {"age": 121}, {"age": -31},
])
def test_captcha_rejects_invalid_hostname_expired_or_future_tokens(identity_env, mode, override):
    e = identity_env
    e.config["RECAPTCHA_MODE"] = mode
    e.provider.update(override)
    with pytest.raises(ValueError):
        e.identity.captcha("one-use-token", "127.0.0.1")
    with e.store.db() as db:
        assert db.execute("SELECT COUNT(*) FROM captcha_tokens").fetchone()[0] == 0


@pytest.mark.parametrize("mode", ["enterprise", "legacy"])
def test_captcha_replay_is_rejected_even_if_provider_claims_success(identity_env, mode):
    e = identity_env
    e.config["RECAPTCHA_MODE"] = mode
    e.identity.captcha("one-use-token", "127.0.0.1")
    with pytest.raises(ValueError):
        e.identity.captcha("one-use-token", "127.0.0.1")


def test_captcha_outage_prevents_project_otp_email(identity_env):
    e = identity_env
    e.provider["error"] = True
    with pytest.raises(ValueError):
        e.issue(purpose="terralens")
    assert e.messages == []
    with e.store.db() as db:
        assert db.execute("SELECT COUNT(*) FROM challenges").fetchone()[0] == 0


def test_mail_failure_invalidates_undelivered_challenge(identity_env):
    e = identity_env
    e.provider["mail_error"] = True
    with pytest.raises(ValueError, match="Email could not be sent"):
        e.issue()
    with e.store.db() as db:
        row = db.execute("SELECT used FROM challenges").fetchone()
        assert row and row["used"] == 1


def test_project_grant_is_specific_to_project_and_revoked_by_new_entry(identity_env):
    e = identity_env
    challenge, code = e.issue()
    user_id = e.identity.verify(e.anonymous, challenge, code, "login")
    _, user = e.store.new_session("production", user_id, e.anonymous["id"])
    e.clock["now"] += 31
    challenge, code = e.issue(user=user, purpose="terralens")
    assert e.identity.verify(user, challenge, code, "terralens") is True
    assert e.store.granted(user, "terralens")
    assert not e.store.granted(user, "imperium")
    e.clock["now"] += 31
    e.issue(user=user, purpose="terralens", token="second-token")
    assert not e.store.granted(user, "terralens")


def test_project_code_cannot_be_used_by_a_different_account(identity_env):
    e = identity_env
    challenge, code = e.issue(purpose="terralens")
    forged_user = dict(e.anonymous, email="someone-else@example.com")
    with pytest.raises(ValueError, match="different account"):
        e.identity.verify(forged_user, challenge, code, "terralens")
    with e.store.db() as db:
        assert db.execute("SELECT COUNT(*) FROM grants").fetchone()[0] == 0


def test_owner_extra_admin_and_explicit_contributor_management_boundaries(identity_env):
    e = identity_env
    with e.store.db() as db:
        owner_id = db.execute("SELECT id FROM people WHERE email=?", (security.OWNER_EMAIL,)).fetchone()[0]
        admin_id = db.execute("INSERT INTO people(email,is_admin) VALUES('admin@example.com',1)").lastrowid
        contributor_id = db.execute("INSERT INTO people(email) VALUES('contributor@example.com')").lastrowid
        db.execute("INSERT INTO assignments VALUES(?,?)", (contributor_id, "terralens"))
    _, owner = e.store.new_session("production", owner_id)
    _, admin = e.store.new_session("production", admin_id)
    _, contributor = e.store.new_session("production", contributor_id)
    assert e.store.can_manage(owner, "imperium")
    assert e.store.can_manage(admin, "signallab")
    assert e.store.can_manage(contributor, "terralens")
    assert not e.store.can_manage(contributor, "imperium")
    assert not e.store.can_manage(e.anonymous, "terralens")
    # Management is not a substitute for the mandatory per-project challenge.
    assert not e.store.granted(owner, "terralens")
    assert not e.store.granted(admin, "signallab")
    with e.store.db() as db:
        db.execute("DELETE FROM assignments WHERE user_id=?", (contributor_id,))
    assert not e.store.can_manage(contributor, "terralens")


def test_disabling_user_or_expiring_grant_revokes_access(identity_env):
    e = identity_env
    with e.store.db() as db:
        user_id = db.execute("INSERT INTO people(email) VALUES('reader@example.com')").lastrowid
    raw, user = e.store.new_session("production", user_id)
    with e.store.db() as db:
        db.execute("INSERT INTO grants VALUES(?,?,?)", (user["id"], "terralens", e.clock["now"] + 30))
    assert e.store.granted(user, "terralens")
    e.clock["now"] += 31
    assert not e.store.granted(user, "terralens")
    with e.store.db() as db:
        db.execute("UPDATE people SET disabled=1 WHERE id=?", (user_id,))
    assert e.store.session(raw, "production") is None


def test_hourly_email_limit_applies_across_browser_sessions(identity_env):
    e = identity_env
    for _ in range(8):
        _, user = e.store.new_session("production")
        e.issue(user=user)
        e.clock["now"] += 31
    _, user = e.store.new_session("production")
    with pytest.raises(ValueError, match="Too many"):
        e.issue(user=user)
    assert len(e.messages) == 8

