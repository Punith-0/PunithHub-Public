# SignalLab in Punith's Project Hub

The complete original Flask studio is preserved here, including its seven presentation tabs, simulation, code explorer, journals, classrooms, quizzes, decision sandbox, arena and project administration. `original/traffic_rl.py` and `original/app.py` are unchanged. The live SignalLab deployment and databases are not modified or imported.

The hub mounts this application at `/projects/signallab/app` using `projects.signallab_adapter.create_signallab_app(database_path, model_data_dir, secret_key, demo_mode=False, trusted_hosts=None)`. Python 3.12+, Flask, numpy and matplotlib are required. Runtime database and model paths must point to the hub's private runtime storage.

The outer gateway validates an active hub session and fresh SignalLab project grant on every request, then provides trusted WSGI environment values:

- `hub.user`: a dict containing integer `id`, verified `email`, `name`, boolean `is_admin`, and boolean `can_manage` for SignalLab specifically.
- `hub.csrf`: the current hub session's nonempty CSRF token.
- `hub.verified_with`: `email`, or `demo` only in the hub's loopback-only rehearsal mode.

These values must never come directly from browser-controlled HTTP headers. The adapter rejects every route, including static assets, without trusted context. Local OTP/signup/login endpoints are disabled. All mutations use the hub CSRF token. A persistent hub link closes the project grant through `POST /api/projects/signallab/close` before navigating to `/hub` in the same tab.

The hub is authoritative for project administration: global administrators and explicitly assigned SignalLab managers receive module administration; revoked assignments lose this role on the next request. Module user roles, classrooms, experiments and permissions are scoped to SignalLab's separate database. An explicit identity map connects hub IDs with legacy account IDs so database primary key coincidence is never required. Project administrators can manage SignalLab users and classrooms but cannot create hub-wide administrators through these routes. Session revocation must use the hub administration tab; the old project session-revoke route returns a clear error instead of claiming to revoke central sessions.

`LOAD_DOTENV=False` prevents any `.env` loading by the mounted factory. No SMTP credentials, Brevo keys, existing server keys, private backups or user databases were copied. The initial model uses the supplied Q-table with accurate metadata that its training history is unavailable. A new training run creates fresh training history in configured model storage.

The original deployment guide and README describe standalone SignalLab. For running this integrated copy use the hub documentation. The copied Python tests preserve standalone regression coverage; frontend test URLs were adapted to the mount prefix. Added `tests/test_hub_adapter.py` checks the authentication bridge, CSRF, route boundaries, manager revocation, run isolation and mounted assets with the actual engine.

Validation during integration: 44 Python tests passed (39 preserved backend/engine tests plus 5 adapter tests); 21 Node test entries passed for presentation, portal, learning and decision tools. Browser layout verification belongs to the combined hub smoke test. Production data migration, domain/captcha configuration and live deployment remain separate explicit steps.

Training locks remain process-local. Configure one worker for model training or introduce a shared training lock/job service before enabling training across multiple worker processes.

Final hub integration: role and permission mutations are centralized in the hub. The mounted module rejects its legacy role-update endpoint, resets non-assigned accounts to student permissions on each request, and presents a read-only people directory with a link to hub management. Classroom and studio tools remain available to authorized project managers. Obsolete separate email setup and sign-in screens are removed from the mounted UI.

