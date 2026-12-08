"""Isolation, shared-session and project authorization for the hub integration."""
from pathlib import Path
import tempfile
import unittest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from projects.signallab_adapter import create_signallab_app, MOUNT_PATH
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from werkzeug.test import Client
from werkzeug.wrappers import Response


class HubAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary_root = Path(__file__).resolve().parents[3] / 'instance' / 'adapter-tests'
        temporary_root.mkdir(parents=True, exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(dir=temporary_root)
        cls.app = create_signallab_app(Path(cls.temp.name) / 'module.sqlite3',
                                      Path(cls.temp.name) / 'model', b'x' * 32)
        cls.client = cls.app.test_client()
        cls.user = {'id': 9, 'email': 'student@example.test', 'name': 'Test Student',
                    'is_admin': False, 'can_manage': False}
        cls.manager = {'id': 10, 'email': 'manager@example.test', 'name': 'Project Manager',
                       'is_admin': False, 'can_manage': True}

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def env(self, person=None):
        return {'hub.user': person or self.user, 'hub.csrf': 'test-session-csrf',
                'hub.verified_with': 'email'}

    def test_direct_routes_fail_closed_without_hub_context(self):
        for path in ('/', '/api/auth/status', '/api/bootstrap', '/static/index.html', '/static/app.js'):
            self.assertEqual(self.client.get(path).status_code, 401, path)

    def test_shared_auth_status_and_disabled_local_login(self):
        response = self.client.get('/api/auth/status', environ_overrides=self.env())
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertTrue(data['authenticated'])
        self.assertEqual(data['csrf_token'], 'test-session-csrf')
        self.assertEqual(data['user']['email'], self.user['email'])
        self.assertEqual(data['verified_with'], 'email')
        self.assertNotIn('Set-Cookie', response.headers)
        for path in ('request', 'signup', 'verify', 'logout'):
            self.assertEqual(self.client.post('/api/auth/' + path, json={},
                                             environ_overrides=self.env()).status_code, 403)

    def test_csrf_and_personal_run_isolation(self):
        self.assertEqual(self.client.post('/api/simulate', json={},
                                         environ_overrides=self.env()).status_code, 403)
        result = self.client.post('/api/simulate', json={'p_ns': .4, 'p_ew': .2, 'seed': 42},
                                 headers={'X-CSRF-Token': 'test-session-csrf'},
                                 environ_overrides=self.env())
        self.assertEqual(result.status_code, 200, result.get_json())
        run_id = result.get_json()['run_id']
        outsider = dict(self.user, id=11, email='outsider@example.test')
        self.assertEqual(self.client.get('/api/runs/' + str(run_id),
                                         environ_overrides=self.env(outsider)).status_code, 404)

    def test_assignment_enforced_and_revoked_each_request(self):
        self.assertEqual(self.client.get('/api/admin/users', environ_overrides=self.env()).status_code, 403)
        self.assertEqual(self.client.get('/api/admin/users', environ_overrides=self.env(self.manager)).status_code, 200)
        removed = dict(self.manager, can_manage=False)
        self.assertEqual(self.client.get('/api/admin/users', environ_overrides=self.env(removed)).status_code, 403)
        status = self.client.get('/api/auth/status', environ_overrides=self.env(removed)).get_json()
        self.assertEqual(status['user']['role'], 'student')

    def test_mounted_assets_and_engine_features(self):
        mounted = DispatcherMiddleware(lambda e, s: Response('hub', 200)(e, s), {MOUNT_PATH: self.app})
        client = Client(mounted, Response)
        html = client.get(MOUNT_PATH + '/', environ_overrides=self.env())
        self.assertEqual(html.status_code, 200)
        self.assertIn((MOUNT_PATH + '/static/app.js').encode(), html.data)
        self.assertNotIn(b'href="/static/', html.data)
        html.close()
        asset = client.get(MOUNT_PATH + '/static/hub-bridge.js', environ_overrides=self.env())
        self.assertEqual(asset.status_code, 200)
        self.assertIn(b"fetch('/api/projects/signallab/close'", asset.data)
        asset.close()
        bootstrap = client.get(MOUNT_PATH + '/api/bootstrap', environ_overrides=self.env())
        self.assertEqual(bootstrap.status_code, 200, bootstrap.get_json())
        self.assertEqual(bootstrap.get_json()['config']['state_count'], 50)
        self.assertTrue(bootstrap.get_json()['sources'])


if __name__ == '__main__':
    unittest.main()
