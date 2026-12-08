# Punith's Project Hub

A native Flask application serving a public profile, a shared email-OTP account, and three protected project workspaces under one origin. There are no Streamlit servers, Streamlit hosting calls, iframe project embeds, or separate project domains in the runtime.

## Local preview

On this computer, double-click `START-PREVIEW.cmd`, then open **http://127.0.0.1:8787**. The launcher uses the dependencies installed in this chat's `work/python-deps` folder. It starts in an isolated **local preview** mode. No email is sent and the on-screen checkbox is explicitly not a real CAPTCHA.

Use `info.punith@gmail.com` to preview the owner controls. A generated test code appears in the dialog. Other email addresses create ordinary preview accounts. Do not deploy preview mode or forward its port to the internet.

For a clean installation (Python 3.12+):

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python server.py --demo --port 8787
```

The preview runs with Waitress on loopback. Production uses `wsgi.py` and refuses to start without the configuration described in `.env.example`. This application does **not** automatically read `.env`; configure the host process explicitly. Secrets and databases must never be committed.

## Included

- Public profile and project collection; editable name, biography, and GitHub profile.
- Email OTP sign-in, then a new checkbox challenge and email OTP when opening a project from the hub.
- Native EcoAnalyzer: JPG/PNG/TIFF analysis, explicit TIFF band selection, seven vegetation/water index summaries, heuristic classes, histograms, images and PNG downloads. RGB approximations are labelled; transparency is not treated as NIR.
- Native CallScope (formerly Imperium CBC): TXT/CSV/JSON transcripts, configurable rubric, local keyword demonstration, Groq AI analysis using a personal request-scoped key or configured server key, exact-quote checks, transcript evidence highlighting, private saved reports, finding decisions, notes, completion/reopen, JSON and CSV exports.
- SignalLab: the existing seven-tab studio, real Q-learning engine, simulations, code explorer, journal, classrooms, quizzes and other tools, integrated under `/projects/signallab/app/`.
- Admin tab: manage metadata, upcoming cards, people, assignments, full administrators, account disabling and session revocation; activity audit.
- Contributors can edit only the metadata and tools of assigned projects. Global administrators have full control, including appointing other administrators. The reserved owner cannot be demoted or disabled.

New project cards begin as Coming soon. Adding new executable functionality requires a reviewed Python/UI integration; the administration screen does not execute arbitrary uploaded code or iframe URLs.

## Identity and access semantics

Sessions are opaque, random, hashed server-side identifiers in HttpOnly cookies. Production cookies are Secure and SameSite=Lax; host/origin checks and CSRF tokens protect mutations. OTPs are cryptographically random, HMAC-hashed, five-minute, one-use, session-bound, purpose-bound, and limited to five guesses. Request rate limits and a resend cooldown are stored in SQLite.

Project codes always go to the signed-in account. Google verification runs before sending that code, and its success is bound to the pending project challenge. Google token replay is rejected. A successfully opened project has a 30-minute access grant so refreshes and its API calls continue to work. **Opening again from a project card requests fresh verification.** Back to projects closes the grant; signing out, disabling an account or revoking its sessions also removes access. A bookmarked project URL works only while that account's current grant remains valid. Every SignalLab page, asset, and API request passes through the same gate.

Admins and contributors must still verify before entering project functionality. Metadata administration itself is available from the signed-in management tab. Role changes are read from the database on the next request. SignalLab cannot appoint hub administrators or override hub assignments; its old account/OTP/role endpoints are disabled in the mounted application. Project-specific classroom content is kept in its separate database with an explicit hub-to-legacy identity map.

## Honest current limits

- **Not deployed.** Existing SignalLab and Streamlit sites have not been changed. Their old URLs remain independent public copies until an approved cutover retires them.
- Production email and Google verification are implemented but have not been exercised with real credentials for this new hub. Preview and mocked provider tests do not prove live delivery.
- Groq AI accepts a masked personal key and model in the analysis form. Personal keys are request-scoped, cleared from the form on submit, and never persisted to the database or browser storage. Alternatively, choose the server key when `GROQ_API_KEY` and `GROQ_MODEL` are configured. It requires a deliberate UI choice and consent before sending transcripts to Groq. No live AI request was made in validation.
- Existing SignalLab users, sessions, classroom records and experiments were **not imported**. The preview uses a new database. Preserve/import existing data before a production cutover; do not copy live cookies or old OTP challenges.
- Profile biography is a neutral placeholder; no degree, job, institution, completion date or contributor identity was invented. Actual dates and contributors remain unset until supplied.
- The exact legacy Imperium deployment-to-repository mapping was not confirmed. Both candidate public repositories have identical UI/helpers; the native module uses the documented `Imperium-Spoof` analyzer. See `SOURCE_PROVENANCE.md`.
- SQLite is suitable for this local build and small-scale trials. Production capacity, quotas, backups, concurrency and a durable database need host-specific validation. SignalLab model training requires a single process or a shared training lock before multiple workers are enabled.

See `DEPLOYMENT-PLAN.md` for the reviewed architecture, configuration and safe cutover sequence. `VALIDATION.md` records what was tested. `SOURCE_PROVENANCE.md` records upstream evidence and intentional algorithm boundary fixes.

## Licensing

New hub scaffolding is provided under MIT; see `LICENSE`. The vendored SignalLab license is retained. The upstream EcoAnalyzer and Imperium repositories do not declare licenses, so the adapted project modules remain subject to their existing rights; the rights holder should explicitly choose their redistribution license before advertising the entire combined repository as open source. Brevo, Google reCAPTCHA, and Groq are proprietary services, even when used on free tiers.

Visual identity: TerraLens (Eco Image Analyzer), CallScope (Call Transcript Analyzer), and SignalLab. The hub uses a dark arcade theme with native animated SVG emblems and reduced-motion support. Canonical project URLs are /projects/callscope and /projects/terralens; legacy URLs redirect.

Personal branding: connected-node P monogram, explicit Punith ownership in the header, LinkedIn and GitHub profile links.

CallScope dataset workflow: upload a CSV/JSON/TXT containing up to 500 conversations (10 MB), click Load dataset, then select and analyze one conversation. Loading does not call Groq. Uploaded queues stay in the page memory; reloading clears them. Saved reports remain private to the account.

Groq configuration: choose AI analysis with Groq, paste a key, select a model and click Use key for this session. The key stays in process memory, scoped to the authenticated session, for at most one hour (or until logout/restart); Clear key removes it immediately. This is intended for the current single-process host. Multi-worker deployment needs a shared encrypted credential store before enabling this feature across workers. The configuration action does not spend quota or validate provider access; analysis validates the key with Groq. Per-request and server-environment keys remain available.
