"""Signup, role boundaries, classroom isolation and real delivery mode tests."""
import json
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

import test_auth
from server import ADMIN_EMAIL, COOKIE_NAME, PERMISSIONS, create_app


class RoleTests(unittest.TestCase):
    setUp = test_auth.AuthTests.setUp
    tearDown = test_auth.AuthTests.tearDown

    def test_separate_admin_shell_does_not_expose_protected_data(self):
        client = self.app.test_client()
        for path in ('/admin', '/admin/', '/static/admin.html'):
            response = client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn(b'admin-shell', response.data)
            response.close()
        self.assertEqual(client.get('/api/admin/overview').status_code, 401)

    def signup(self, email, role="student", client=None, extra=None):
        client = client or self.app.test_client()
        fields = dict(email=email, name=email.split("@")[0].title(), institution="Demo College",
                      department="Computer Science", identifier="ID-001", semester="", requested_role=role,
                      delivery="demo")
        fields.update(extra or {})
        response = client.post("/api/auth/signup", json=fields)
        self.assertEqual(response.status_code, 200, response.get_json())
        result = response.get_json()
        response = client.post("/api/auth/verify", json=dict(email=email, challenge_id=result["challenge_id"], code=result["demo_code"]))
        self.assertEqual(response.status_code, 200, response.get_json())
        data = response.get_json()
        return client, {"X-CSRF-Token": data["csrf_token"]}, data["user"]

    def admin(self):
        client = self.app.test_client()
        response = client.post("/api/auth/request", json={"email": ADMIN_EMAIL}).get_json()
        response = client.post("/api/auth/verify", json=dict(email=ADMIN_EMAIL, challenge_id=response["challenge_id"], code=response["demo_code"]))
        self.assertEqual(response.status_code, 200, response.get_json())
        return client, {"X-CSRF-Token": response.get_json()["csrf_token"]}

    def activate(self, admin, headers, user):
        result = admin.patch(f"/api/admin/users/{user['id']}", json={"status": "active"}, headers=headers)
        self.assertEqual(result.status_code, 200, result.get_json())

    def classroom_fixture(self):
        admin, ah = self.admin()
        faculty, fh, fu = self.signup("faculty@example.org", "faculty")
        other, oh, ou = self.signup("otherfaculty@example.org", "faculty")
        student, sh, su = self.signup("student@example.org")
        outsider, xh, xu = self.signup("outsider@example.org")
        self.activate(admin, ah, fu)
        self.activate(admin, ah, ou)
        response = faculty.post("/api/classes", headers=fh, json={"name": "Traffic AI Lab", "description": "Matched-seed experiments"})
        self.assertEqual(response.status_code, 201, response.get_json())
        room = response.get_json()["class"]
        self.assertEqual(student.post("/api/classes/join", headers=sh, json={"code": room["code"]}).status_code, 200)
        response = faculty.post(f"/api/classes/{room['id']}/assignments", headers=fh,
                                json={"title": "Compare controllers", "instructions": "Explain queue and fairness metrics.", "due_at": None})
        self.assertEqual(response.status_code, 201, response.get_json())
        task = response.get_json()["assignment"]
        return dict(admin=admin, ah=ah, faculty=faculty, fh=fh, fu=fu, other=other, oh=oh, ou=ou,
                    student=student, sh=sh, su=su, outsider=outsider, xh=xh, xu=xu, room=room, task=task)

    def test_signup_data_is_pending_until_code_verified(self):
        response = self.client.post("/api/auth/signup", json=dict(email="new@example.org", name="New Person",
                                    institution="College", department="CSE", identifier="NEW01", requested_role="student"))
        self.assertEqual(response.status_code, 200, response.get_json())
        challenge = response.get_json()
        with closing(sqlite3.connect(self.config["DATABASE"])) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM users WHERE email='new@example.org'").fetchone()[0], 0)
            pending = connection.execute("SELECT pending_json FROM otp_challenges WHERE id=?", (challenge["challenge_id"],)).fetchone()[0]
            self.assertEqual(json.loads(pending)["name"], "New Person")
        verify = self.client.post("/api/auth/verify", json={"email": "new@example.org", "challenge_id": challenge["challenge_id"], "code": challenge["demo_code"]})
        user = verify.get_json()["user"]
        self.assertEqual(user["role"], "student")
        self.assertEqual(user["status"], "active")
        self.assertNotIn("manage_classes", user["permissions"])

    def test_signup_cannot_claim_admin_or_override_permissions(self):
        base = dict(email="try@example.org", name="Attempt", institution="College", department="CSE", identifier="A1")
        for changes in ({"requested_role": "admin"}, {"role": "admin"}, {"permissions": list(PERMISSIONS)},
                        {"status": "active"}, {"email": ADMIN_EMAIL}):
            result = self.client.post("/api/auth/signup", json={**base, **changes})
            self.assertIn(result.status_code, (400, 403))
        for changes in ({"name": "x" * 81}, {"email": "not-an-email"}, {"department": ""}, {"identifier": ""}):
            self.assertEqual(self.client.post("/api/auth/signup", json={**base, **changes}).status_code, 400)

    def test_pending_faculty_cannot_access_tools_until_admin_approval(self):
        faculty, fh, user = self.signup("faculty@example.org", "faculty")
        self.assertEqual(user["status"], "pending")
        self.assertEqual(user["permissions"], [])
        self.assertEqual(faculty.get("/api/me").status_code, 200)
        self.assertEqual(faculty.get("/api/bootstrap").status_code, 403)
        self.assertEqual(faculty.post("/api/classes", json={"name": "Class"}, headers=fh).status_code, 403)
        self.assertEqual(faculty.patch("/api/me", json={"status": "active"}, headers=fh).status_code, 403)
        admin, ah = self.admin()
        self.activate(admin, ah, user)
        self.assertEqual(faculty.get("/api/auth/status").get_json()["user"]["status"], "active")
        self.assertEqual(faculty.get("/api/bootstrap").status_code, 200)

    def test_profile_and_admin_endpoints_enforce_authorization_and_csrf(self):
        student, sh, user = self.signup("student@example.org")
        self.assertEqual(student.patch("/api/me", json={"name": "Changed"}).status_code, 403)
        result = student.patch("/api/me", json={"name": "Changed", "semester": "Semester 5"}, headers=sh)
        self.assertEqual(result.get_json()["user"]["name"], "Changed")
        self.assertEqual(student.patch("/api/me", json={"email": ADMIN_EMAIL}, headers=sh).status_code, 403)
        for route in ("users", "settings", "overview", "audit"):
            self.assertEqual(student.get(f"/api/admin/{route}").status_code, 403)
        admin, ah = self.admin()
        owner = admin.get("/api/auth/status").get_json()["user"]
        self.assertEqual(owner["name"], "Punith")
        self.assertTrue(owner["is_owner"])
        self.assertEqual(admin.patch(f"/api/admin/users/{owner['id']}", json={"role": "student"}, headers=ah).status_code, 403)
        self.assertEqual(admin.patch(f"/api/admin/users/{user['id']}", json={"role": "admin"}, headers=ah).status_code, 400)
        self.assertEqual(admin.patch("/api/admin/settings", json={"jokes_enabled": False}).status_code, 403)
        result = admin.patch("/api/admin/settings", json={"jokes_enabled": False, "default_theme": "midnight"}, headers=ah)
        self.assertEqual(result.status_code, 200)
        self.assertFalse(student.get("/api/auth/status").get_json()["settings"]["jokes_enabled"])
        self.assertEqual(admin.patch("/api/admin/settings", json={"SMTP_PASSWORD": "secret"}, headers=ah).status_code, 400)

    def test_capabilities_revoked_immediately_and_readonly_preview_works(self):
        student, sh, user = self.signup("student@example.org")
        admin, ah = self.admin()
        self.engine.bootstrap.return_value = {"config": {}, "sources": {"file.py": "private source"}, "functions": ["f"]}
        result = admin.patch(f"/api/admin/users/{user['id']}", json={"permissions": []}, headers=ah)
        self.assertEqual(result.status_code, 200)
        for path in ("/api/simulate", "/api/train", "/api/classes/join"):
            self.assertEqual(student.post(path, json={}, headers=sh).status_code, 403, path)
        self.assertEqual(student.get("/api/evaluate").status_code, 403)
        self.assertEqual(student.get("/api/export").status_code, 403)
        self.assertEqual(student.get("/api/bootstrap").get_json()["sources"], {})
        self.assertEqual(student.get("/api/preview").status_code, 200)
        self.assertEqual(student.get("/api/runs").get_json()["runs"], [])

    def test_suspension_and_session_revocation_take_effect_now(self):
        student, sh, user = self.signup("student@example.org")
        admin, ah = self.admin()
        token = student.get_cookie(COOKIE_NAME).value
        result = admin.patch(f"/api/admin/users/{user['id']}", json={"status": "suspended"}, headers=ah)
        self.assertEqual(result.status_code, 200)
        self.assertFalse(student.get("/api/auth/status").get_json()["authenticated"])
        self.assertEqual(student.get("/api/me").status_code, 401)
        self.assertEqual(student.post("/api/auth/request", json={"email": user["email"]}).status_code, 403)
        self.activate(admin, ah, user)
        student.set_cookie(COOKIE_NAME, token)
        self.assertEqual(student.get("/api/me").status_code, 401)
        other, oh, ou = self.signup("other@example.org")
        self.assertEqual(admin.post(f"/api/admin/users/{ou['id']}/revoke", headers=ah, json={}).get_json()["revoked"], 1)
        self.assertEqual(other.get("/api/me").status_code, 401)

    def test_full_classroom_workflow_and_isolation(self):
        f = self.classroom_fixture()
        room, task = f["room"], f["task"]
        cid, aid = room["id"], task["id"]
        self.assertEqual(f["student"].get("/api/classes").get_json()["classes"][0]["name"], "Traffic AI Lab")
        self.assertEqual(f["outsider"].get(f"/api/classes/{cid}").status_code, 404)
        self.assertEqual(f["other"].get(f"/api/classes/{cid}").status_code, 404)
        student_detail = f["student"].get(f"/api/classes/{cid}").get_json()
        self.assertEqual(student_detail["members"], [])
        self.assertIsNone(student_detail["class"]["code"])
        self.assertEqual(f["other"].post(f"/api/classes/{cid}/assignments", headers=f["oh"], json={"title": "Wrong", "instructions": "No"}).status_code, 403)
        self.assertEqual(f["student"].post(f"/api/classes/{cid}/announcements", headers=f["sh"], json={"title": "Wrong", "body": "No"}).status_code, 403)
        announcement = f["faculty"].post(f"/api/classes/{cid}/announcements", headers=f["fh"], json={"title": "Welcome", "body": "Bring your hypotheses."})
        self.assertEqual(announcement.status_code, 201)
        self.assertEqual(f["student"].get(f"/api/classes/{cid}").get_json()["announcements"][0]["title"], "Welcome")
        run = f["student"].post("/api/simulate", headers=f["sh"], json={}).get_json()
        self.assertEqual(f["faculty"].get(f"/api/runs/{run['run_id']}").status_code, 404)
        submit = f["student"].post(f"/api/assignments/{aid}/submit", headers=f["sh"], json={"text": "Adaptive queues were lower.", "run_id": run["run_id"]})
        self.assertEqual(submit.status_code, 200, submit.get_json())
        sid = submit.get_json()["submission"]["id"]
        self.assertEqual(f["student"].get(f"/api/assignments/{aid}/submissions").status_code, 403)
        self.assertEqual(f["other"].get(f"/api/assignments/{aid}/submissions").status_code, 403)
        self.assertEqual(f["other"].post(f"/api/submissions/{sid}/review", headers=f["oh"], json={"score": 100, "feedback": "No"}).status_code, 403)
        self.assertEqual(f["faculty"].get(f"/api/runs/{run['run_id']}").status_code, 200)
        self.assertEqual(f["other"].get(f"/api/runs/{run['run_id']}").status_code, 404)
        self.assertEqual(f["outsider"].post(f"/api/assignments/{aid}/submit", headers=f["xh"], json={"text": "No"}).status_code, 404)
        review = f["faculty"].post(f"/api/submissions/{sid}/review", headers=f["fh"], json={"score": 88, "feedback": "Discuss generalization next."})
        self.assertEqual(review.status_code, 200, review.get_json())
        own = f["student"].get(f"/api/classes/{cid}").get_json()["assignments"][0]["submission"]
        self.assertEqual(own["score"], 88)
        self.assertEqual(own["reviewer_name"], "Faculty")
        self.assertEqual(f["student"].post(f"/api/assignments/{aid}/submit", headers=f["sh"], json={"text": "Try overwrite"}).status_code, 409)

    def test_submission_cannot_attach_other_users_run_or_leak_other_feedback(self):
        f = self.classroom_fixture()
        cid, aid = f["room"]["id"], f["task"]["id"]
        self.assertEqual(f["outsider"].post("/api/classes/join", json={"code": f["room"]["code"]}, headers=f["xh"]).status_code, 200)
        foreign_run = f["outsider"].post("/api/simulate", json={}, headers=f["xh"]).get_json()["run_id"]
        self.assertEqual(f["student"].post(f"/api/assignments/{aid}/submit", headers=f["sh"], json={"text": "Try", "run_id": foreign_run}).status_code, 403)
        f["outsider"].post(f"/api/assignments/{aid}/submit", headers=f["xh"], json={"text": "Private response", "run_id": foreign_run})
        detail = f["student"].get(f"/api/classes/{cid}").get_json()
        self.assertIsNone(detail["assignments"][0]["submission"])
        self.assertNotIn("Private response", json.dumps(detail))
        self.assertNotIn("outsider@example.org", json.dumps(detail))

    def test_registration_close_and_no_automatic_approval_from_profile(self):
        admin, ah = self.admin()
        result = admin.patch("/api/admin/settings", headers=ah, json={"registration_enabled": False})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.client.post("/api/auth/signup", json={}).status_code, 403)
        admin.patch("/api/admin/settings", headers=ah, json={"registration_enabled": True, "faculty_approval": False})
        faculty, fh, user = self.signup("faculty@example.org", "faculty")
        self.assertEqual(user["status"], "active")
        self.assertIn("manage_classes", user["permissions"])

    def test_email_delivery_in_demo_mode_is_real_and_mode_bound(self):
        config = {**self.config, "SMTP_HOST": "smtp.example.org", "SMTP_USERNAME": "sender@example.org", "SMTP_PASSWORD": "test"}
        client = create_app(config).test_client()
        with patch("server.smtplib.SMTP_SSL") as smtp:
            response = client.post("/api/auth/request", json={"email": ADMIN_EMAIL, "delivery": "email"})
            self.assertEqual(response.status_code, 200)
            result = response.get_json()
            message = smtp.return_value.send_message.call_args.args[0]
            code = message.get_content().split("code is ")[1].split(".")[0]
        self.assertNotIn("demo_code", result)
        self.assertEqual(result["delivery"], "email")
        verify = client.post("/api/auth/verify", json={"email": ADMIN_EMAIL, "challenge_id": result["challenge_id"], "code": code})
        self.assertEqual(verify.status_code, 200)
        self.assertEqual(verify.get_json()["verified_with"], "email")
        production = create_app({**config, "DEMO_MODE": False}).test_client()
        production.set_cookie(COOKIE_NAME, client.get_cookie(COOKIE_NAME).value)
        self.assertTrue(production.get("/api/auth/status").get_json()["authenticated"])
        self.assertEqual(production.post("/api/auth/request", json={"email": ADMIN_EMAIL, "delivery": "demo"}).status_code, 403)

    def test_admin_dashboard_and_audit_do_not_expose_auth_secrets(self):
        admin, ah = self.admin()
        student, sh, user = self.signup("student@example.org")
        admin.patch(f"/api/admin/users/{user['id']}", headers=ah, json={"permissions": ["view_code"]})
        overview = admin.get("/api/admin/overview").get_json()
        self.assertEqual(overview["stats"]["users"], 2)
        events = admin.get("/api/admin/audit").get_json()["events"]
        self.assertTrue(any(e["action"] == "user.permissions_updated" for e in events))
        text = json.dumps(events)
        for forbidden in ("code_hmac", "token_digest", "demo_code", "SMTP_PASSWORD"):
            self.assertNotIn(forbidden, text)

    def test_additive_migration_preserves_original_owner_and_saved_run(self):
        legacy = self.config["DATABASE"].parent / "legacy.sqlite3"
        with closing(sqlite3.connect(legacy)) as connection:
            connection.executescript("""
                CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,role TEXT NOT NULL,created_at REAL NOT NULL);
                CREATE TABLE runs(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,created_at REAL NOT NULL,seed INTEGER NOT NULL,
                  p_ns REAL NOT NULL,p_ew REAL NOT NULL,improvement_pct REAL,summary_json TEXT NOT NULL,result_json TEXT NOT NULL);
            """)
            connection.execute("INSERT INTO users VALUES(17,?,'admin',?)", (ADMIN_EMAIL, self.stamp))
            connection.execute("INSERT INTO runs VALUES(31,17,?,123,.4,.2,21.5,'{}','{\"frames\": []}')", (self.stamp,))
            connection.commit()
        app = create_app({**self.config, "DATABASE": legacy})
        client = app.test_client()
        challenge = client.post("/api/auth/request", json={"email": ADMIN_EMAIL}).get_json()
        response = client.post("/api/auth/verify", json={"email": ADMIN_EMAIL, "challenge_id": challenge["challenge_id"], "code": challenge["demo_code"]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["user"]["id"], 17)
        self.assertEqual(response.get_json()["user"]["name"], "Punith")
        saved = client.get("/api/runs").get_json()["runs"]
        self.assertEqual(saved[0]["id"], 31)
        self.assertEqual(saved[0]["seed"], 123)
        self.assertEqual(client.get("/api/runs/31").get_json()["frames"], [])


if __name__ == "__main__":
    unittest.main()
