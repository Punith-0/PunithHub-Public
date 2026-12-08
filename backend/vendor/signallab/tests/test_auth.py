"""Meaningful security and persistence checks; no external mail is sent."""
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import ADMIN_EMAIL, COOKIE_NAME, check_listen_address, create_app


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.stamp = 1_800_000_000.0
        self.engine = MagicMock()
        self.engine.bootstrap.return_value = {"config": {"steps": 200}}
        self.engine.simulate.return_value = {
            "summary": {"fixed": {"avg_queue": 3.4}, "adaptive": {"avg_queue": 2.1}, "improvement_pct": 38.2},
            "improvement_pct": 38.2,
            "frames": [],
        }
        self.engine.evaluate_scenarios.return_value = {"episodes": 50, "improvement_pct": 12.0}
        self.engine.train_model.return_value = {"training": {"episodes": 2000}}
        self.config = dict(TESTING=True, DATABASE=Path(self.temp.name) / "test.sqlite3",
                           SECRET_KEY_BYTES=b"x" * 32, DEMO_MODE=True,
                           CLOCK=lambda: self.stamp, ENGINE=self.engine,
                           EMAIL_TRANSPORT='smtp', BREVO_API_KEY='', SMTP_USE_SSL=True, SMTP_PORT=465,
                           SMTP_HOST="", SMTP_USERNAME="", SMTP_PASSWORD="", SMTP_FROM="")
        self.app = create_app(self.config)
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def test_brevo_https_delivery_hides_code_and_uses_api_key(self):
        self.app.config.update(EMAIL_TRANSPORT='brevo_api', BREVO_API_KEY='test-private-key', SMTP_FROM='SignalLab <sender@example.org>')
        with patch('server.urllib.request.urlopen') as send:
            send.return_value.__enter__.return_value.status = 201
            response = self.client.post('/api/auth/request', json={'email': ADMIN_EMAIL, 'delivery': 'email'})
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('demo_code', response.get_json())
            request = send.call_args.args[0]
            self.assertEqual(request.full_url, 'https://api.brevo.com/v3/smtp/email')
            self.assertEqual(request.get_header('Api-key'), 'test-private-key')
            payload = json.loads(request.data)
            self.assertEqual(payload['to'], [{'email': ADMIN_EMAIL}])
            self.assertEqual(payload['sender']['email'], 'sender@example.org')

    def test_brevo_failure_does_not_report_success_or_expose_key(self):
        self.app.config.update(EMAIL_TRANSPORT='brevo_api', BREVO_API_KEY='test-private-key', SMTP_FROM='sender@example.org')
        with patch('server.urllib.request.urlopen', side_effect=RuntimeError('test-private-key')):
            response = self.client.post('/api/auth/request', json={'email': ADMIN_EMAIL, 'delivery': 'email'})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('test-private-key', response.get_data(as_text=True))

    def test_brevo_requires_its_own_key(self):
        self.app.config.update(EMAIL_TRANSPORT='brevo_api', BREVO_API_KEY='', SMTP_PASSWORD='smtp-key', SMTP_FROM='sender@example.org')
        self.assertFalse(self.client.get('/api/auth/status').get_json()['mail_configured'])

    def request_code(self, client=None):
        response = (client or self.client).post("/api/auth/request", json={"email": ADMIN_EMAIL})
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def verify(self, challenge, code=None, client=None):
        return (client or self.client).post("/api/auth/verify", json={
            "email": ADMIN_EMAIL, "challenge_id": challenge["challenge_id"],
            "code": code if code is not None else challenge["demo_code"],
        })

    def login(self):
        challenge = self.request_code()
        response = self.verify(challenge)
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()["csrf_token"]

    def test_every_data_endpoint_requires_login(self):
        for route in ("/api/bootstrap", "/api/evaluate", "/api/runs", "/api/runs/1", "/api/export", "/api/database"):
            self.assertEqual(self.client.get(route).status_code, 401, route)
        for route in ("/api/simulate", "/api/train"):
            self.assertEqual(self.client.post(route, json={}).status_code, 401, route)
        self.assertFalse(self.client.get("/api/auth/status").get_json()["authenticated"])

    def test_demo_login_hashed_storage_cookie_and_single_use(self):
        challenge = self.request_code()
        self.assertEqual(challenge["mode"], "demo")
        self.assertIn("no email", challenge["message"].lower())
        response = self.verify(challenge)
        self.assertEqual(response.status_code, 200)
        self.assertIn("HttpOnly", response.headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", response.headers["Set-Cookie"])
        self.assertIn("Max-Age=28800", response.headers["Set-Cookie"])
        with closing(sqlite3.connect(self.config["DATABASE"])) as connection:
            code_hmac = connection.execute("SELECT code_hmac FROM otp_challenges").fetchone()[0]
            token_digest = connection.execute("SELECT token_digest FROM sessions").fetchone()[0]
        self.assertNotEqual(challenge["demo_code"], code_hmac)
        self.assertEqual(len(code_hmac), 64)
        self.assertNotEqual(self.client.get_cookie(COOKIE_NAME).value, token_digest)
        status = self.client.get("/api/auth/status").get_json()
        self.assertTrue(status["authenticated"])
        self.assertEqual(status["email"], ADMIN_EMAIL)
        self.assertEqual(status["csrf_token"], response.get_json()["csrf_token"])
        self.assertEqual(self.verify(challenge).status_code, 401)

    def test_otp_expires(self):
        challenge = self.request_code()
        self.stamp += 301
        self.assertEqual(self.verify(challenge).status_code, 401)

    def test_wrong_codes_lock_challenge(self):
        challenge = self.request_code()
        wrong = "000000" if challenge["demo_code"] != "000000" else "111111"
        for _ in range(5):
            self.assertEqual(self.verify(challenge, wrong).status_code, 401)
        self.assertEqual(self.verify(challenge).status_code, 401)

    def test_resend_invalidates_previous_code(self):
        first = self.request_code()
        self.stamp += 61
        second = self.request_code()
        self.assertEqual(self.verify(first).status_code, 401)
        self.assertEqual(self.verify(second).status_code, 200)

    def test_rate_limits_and_cooldown_survive_new_app(self):
        self.request_code()
        response = self.client.post("/api/auth/request", json={"email": ADMIN_EMAIL})
        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response.headers)
        fresh_client = create_app(self.config).test_client()
        self.assertEqual(fresh_client.post("/api/auth/request", json={"email": ADMIN_EMAIL}).status_code, 429)
        self.stamp += 61
        for _ in range(3):
            self.request_code(fresh_client)
            self.stamp += 61
        self.assertEqual(fresh_client.post("/api/auth/request", json={"email": ADMIN_EMAIL}).status_code, 429)

    def test_unknown_admin_and_ip_limit(self):
        for number in range(20):
            response = self.client.post("/api/auth/request", json={"email": f"other{number}@example.org"})
            self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.post("/api/auth/request", json={"email": ADMIN_EMAIL}).status_code, 429)

    def test_csrf_origin_and_content_type(self):
        csrf = self.login()
        self.assertEqual(self.client.post("/api/simulate", json={}).status_code, 403)
        self.assertEqual(self.client.post("/api/train", json={}).status_code, 403)
        self.assertEqual(self.client.post("/api/auth/logout", json={}).status_code, 403)
        self.assertEqual(self.client.post("/api/simulate", json={}, headers={"X-CSRF-Token": "wrong"}).status_code, 403)
        self.assertEqual(self.client.post("/api/simulate", json={}, headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"}).status_code, 403)
        self.assertEqual(self.client.post("/api/auth/request", json={"email": ADMIN_EMAIL}, headers={"Origin": "https://evil.example"}).status_code, 403)
        self.assertEqual(self.client.post("/api/auth/request", data="email=x", content_type="text/plain").status_code, 415)
        self.assertEqual(self.client.post("/api/simulate", json={}, headers={"X-CSRF-Token": csrf}).status_code, 200)

    def test_session_expiry_and_logout_invalidate_server_record(self):
        csrf = self.login()
        token = self.client.get_cookie(COOKIE_NAME).value
        self.assertEqual(self.client.post("/api/auth/logout", json={}, headers={"X-CSRF-Token": csrf}).status_code, 200)
        self.client.set_cookie(COOKIE_NAME, token)
        self.assertEqual(self.client.get("/api/bootstrap").status_code, 401)
        self.stamp += 61
        self.login()
        self.stamp += 28801
        self.assertEqual(self.client.get("/api/bootstrap").status_code, 401)

    def test_demo_rejects_remote_addresses_and_rebinding_hosts(self):
        self.assertEqual(self.client.get("/api/auth/status", environ_overrides={"REMOTE_ADDR": "198.51.100.1"}).status_code, 403)
        self.assertEqual(self.client.get("/api/auth/status", headers={"Host": "evil.example"}).status_code, 400)
        with self.assertRaises(ValueError):
            create_app({**self.config, "HOST": "0.0.0.0"})

    def test_demo_codes_and_sessions_cannot_cross_into_real_email_mode(self):
        challenge = self.request_code()
        smtp_client = create_app({**self.config, "DEMO_MODE": False}).test_client()
        response = self.verify(challenge, client=smtp_client)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.verify(challenge).status_code, 200)
        demo_token = self.client.get_cookie(COOKIE_NAME).value
        smtp_client.set_cookie(COOKIE_NAME, demo_token)
        self.assertFalse(smtp_client.get("/api/auth/status").get_json()["authenticated"])
        self.assertEqual(smtp_client.get("/api/bootstrap").status_code, 401)

    def test_real_mail_never_returns_code_and_uses_tls(self):
        config = {**self.config, "DEMO_MODE": False, "SMTP_HOST": "smtp.example.org", "SMTP_PORT": 465,
                  "SMTP_USERNAME": "sender@example.org", "SMTP_PASSWORD": "test-password", "SMTP_FROM": "sender@example.org"}
        client = create_app(config).test_client()
        with patch("server.smtplib.SMTP_SSL") as smtp_class:
            result = self.request_code(client)
            smtp_class.assert_called_once()
            smtp = smtp_class.return_value
            smtp.login.assert_called_once_with("sender@example.org", "test-password")
            message = smtp.send_message.call_args.args[0]
        self.assertEqual(result["mode"], "smtp")
        self.assertNotIn("demo_code", result)
        self.assertNotIn("code", result)
        self.assertEqual(message["To"], ADMIN_EMAIL)
        self.assertEqual(client.get("/api/auth/status").get_json()["mail_configured"], True)

    def test_starttls_is_required_and_smtp_failure_invalidates_challenge(self):
        config = {**self.config, "DEMO_MODE": False, "SMTP_HOST": "smtp.example.org", "SMTP_PORT": 587,
                  "SMTP_USE_SSL": False, "SMTP_USERNAME": "sender@example.org", "SMTP_PASSWORD": "test-password"}
        client = create_app(config).test_client()
        with patch("server.smtplib.SMTP") as smtp_class:
            smtp = smtp_class.return_value
            smtp.starttls.side_effect = RuntimeError("test failure")
            response = client.post("/api/auth/request", json={"email": ADMIN_EMAIL})
        self.assertEqual(response.status_code, 503)
        smtp.login.assert_not_called()
        with closing(sqlite3.connect(self.config["DATABASE"])) as connection:
            self.assertIsNotNone(connection.execute("SELECT consumed_at FROM otp_challenges").fetchone()[0])

    def test_unconfigured_real_email_fails_honestly(self):
        client = create_app({**self.config, "DEMO_MODE": False}).test_client()
        response = client.post("/api/auth/request", json={"email": ADMIN_EMAIL})
        self.assertEqual(response.status_code, 503)
        self.assertIn("not configured", response.get_json()["error"])
        self.assertNotIn("demo_code", response.get_json())

    def test_occupied_port_fails_before_a_second_server_starts(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            with self.assertRaises(OSError):
                check_listen_address("127.0.0.1", port)
            result = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / "server.py"),
                                     "--demo", "--port", str(port)], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 2)
            self.assertIn("port is already in use", result.stderr)
            self.assertIn("No new server was started", result.stderr)

    def test_saved_runs_database_export_and_input_bounds(self):
        csrf = self.login()
        headers = {"X-CSRF-Token": csrf}
        for payload in ({"p_ns": 1.1}, {"p_ew": "bad"}, {"p_ns": True}, {"seed": -1}, {"seed": 1.5}, {"seed": True}):
            self.assertEqual(self.client.post("/api/simulate", json=payload, headers=headers).status_code, 400)
        response = self.client.post("/api/simulate", json={"p_ns": .4, "p_ew": .2, "seed": 123}, headers=headers)
        self.assertEqual(response.status_code, 200)
        run_id = response.get_json()["run_id"]
        self.engine.simulate.assert_called_once_with(.4, .2, 123)
        saved = self.client.get("/api/runs").get_json()["runs"]
        self.assertEqual(saved[0]["seed"], 123)
        self.assertEqual(saved[0]["improvement_pct"], 38.2)
        self.assertEqual(self.client.get(f"/api/runs/{run_id}").get_json()["run_id"], run_id)
        self.assertEqual(self.client.get("/api/runs/999").status_code, 404)
        database = self.client.get("/api/database").get_json()
        self.assertEqual(next(t for t in database["tables"] if t["name"] == "runs")["count"], 1)
        self.assertNotIn("test-password", json.dumps(database))
        export = self.client.get("/api/export")
        self.assertEqual(export.status_code, 200)
        self.assertIn("123,0.4,0.2,38.2", export.get_data(as_text=True))
        self.assertEqual(self.client.get("/api/evaluate?p_ns=nan").status_code, 400)


if __name__ == "__main__":
    unittest.main()
