# One public URL: architecture and cutover plan

Prepared 16 October 2026. This is a local review package, not a deployment confirmation.

## Architecture

One HTTPS origin serves `/` (public profile), `/hub` (collection), `/admin` (authorized management), `/projects/terralens`, `/projects/callscope`, and `/projects/signallab/app/`. A shared Flask identity service validates email sign-in and project-entry grants. EcoAnalyzer and Imperium are native Python services with new HTML/JS interfaces. SignalLab is a mounted Flask module whose every request passes the hub gate. There are no proxy requests to the three old hosted apps.

Keep application source separate from private runtime storage. The latter contains `hub.sqlite3`, `signallab.sqlite3`, model cache, credentials, and backups. Protect backups and retain an off-host copy. Preserve the SignalLab data before switching any WSGI configuration.

## Hosting choice

The least disruptive candidate is the existing `punith030.pythonanywhere.com` origin, **after** the complete hub has been staged and verified. Its free account supports only one web app, so a cutover would replace its WSGI entry with this combined application while preserving SignalLab under its project path. It must not overwrite the original application directory to begin development. A separately provisioned host could stage the hub without changing this origin.

Current official limits: PythonAnywhere Free has one WSGI app/worker, 512 MiB disk and monthly web-app renewal; custom domains require paid hosting. The current paid entry plan is Developer at $10/month. The hub's installed Windows dependencies measured about 358 MiB during local testing, **not** a Linux deployment estimate. Rasterio/OpenCV/NumPy/Matplotlib plus virtualenv, app, database and backups may exhaust the free account. Measure the actual environment and peak memory before promising free deployment. [Free features](https://help.pythonanywhere.com/pages/FreeAccountsFeatures/), [pricing](https://www.pythonanywhere.com/pricing/)

PythonAnywhere discourages SQLite for production due to filesystem performance. Confirm database availability for the specific account; newer free accounts do not automatically include MySQL. For more than a small trial, plan a database migration and load test before launch. [Database support](https://help.pythonanywhere.com/pages/KindsOfDatabases)

The free outbound allowlist currently includes Brevo and Google API domains. That does not establish credentials, quotas or delivery. Validate Brevo, Google and any optional AI endpoint from the actual WSGI environment; check Groq availability separately. [Allowlist](https://www.pythonanywhere.com/whitelist/)

Sites hosting runs server code on Cloudflare Workers and cannot directly run this Flask/NumPy/Rasterio application. A static-only deployment would not provide the requested secured project functionality. Keeping the native Python build avoids an unnecessary second platform migration.

## Configuration needed from the owner

1. Choose the public origin: use the existing PythonAnywhere URL at cutover, or provision a separate origin. Confirm hosting storage and renewal status live; the prior expiry observation is not a current account check.
2. Configure a Google Cloud **reCAPTCHA checkbox** key for the actual hostname. New integrations use Enterprise CreateAssessment: site key, project ID and a restricted server API key. Classic v2 SiteVerify is supported only for an existing compatible key. Do not paste secret keys in chat or commit them.
3. Configure `HUB_SECRET_KEY` (at least 32 random characters), `HUB_PUBLIC_ORIGIN`, `HUB_DATA_DIR`, a Brevo API key and verified sender email in private host configuration. The bootstrap owner is fixed as `info.punith@gmail.com`.
4. Optionally configure Groq key/model for Imperium AI. Keyword demonstration remains available without them.
5. Supply actual completion dates/contributor names through Admin. Add a second administrator by email, then enable Full administrator access. No person is promoted merely because their name is listed as a contributor.

New reCAPTCHA keys need server assessment. Tokens expire after two minutes and work once; this build verifies before the OTP email wait. Current free allowance is 10,000 assessments/month per organization; exceeding an unbilled quota fails closed. [Assessment guidance](https://docs.cloud.google.com/recaptcha/docs/create-assessment-website), [billing](https://docs.cloud.google.com/recaptcha/docs/billing-information)

Brevo Free currently includes 300 emails/day; a login plus one project entry needs at least two emails. Recheck current limits at cutover. [Brevo limits](https://help.brevo.com/hc/en-us/articles/208580669-FAQs-What-are-the-limits-of-the-Free-plan)

For PythonAnywhere, the host WSGI configuration must load private settings before importing `server.create_app`. One possible standard-library pattern uses a private JSON object of environment-variable names and strings (not checked into the repository):

```python
import json, os, sys
from pathlib import Path
source = '/home/Punith030/project-hub'
private_config = Path('/home/Punith030/projecthub-private/config.json')
os.environ.update(json.loads(private_config.read_text()))
sys.path.insert(0, source)
from server import create_app
application = create_app()  # No demo flag; fail closed on missing configuration.
```

Use the host's HTTPS WSGI scheme; do not trust arbitrary client forwarding headers. Do not configure host-level static mappings that bypass `/projects/signallab/app/static/` authorization. Public hub `/static/` files may be served normally.

## Reviewable cutover sequence

1. Retain the existing app directory, WSGI file and environment, with private database/model backups and a rollback location. Verify the backup without copying it to public source.
2. Install the combined hub in a new directory with a dedicated runtime directory and clean production database. Verify the actual hosting disk/memory footprint, outbound access and host/cookie settings.
3. Build and test a data importer on copies of SignalLab's database. Match accounts by verified email, preserve legacy IDs/content, create the hub identity map, and explicitly map allowed management assignments. Import no sessions/OTPs. Reconcile row counts, ownership and classroom access. **This importer has not been implemented or run; data inspection requires that scoped migration step.**
4. Test real email delivery, reCAPTCHA success/failure, fresh project opening, expiry, anonymous/direct URL denial, second-admin controls, contributor revocation, all three projects, and the intended backup/restore procedure on staging.
5. Present the exact host, URL, file paths, migration reconciliation, limits/cost and rollback command for owner approval. Only then switch WSGI/reload or change DNS. No such approval is assumed here.
6. After the new hub passes post-cutover checks, retire the old Streamlit deployments or replace them with non-functional move notices if hub-only access is required. Existing public apps remain accessible until then. Public source code can still be cloned and run independently. [Streamlit public embedding limits](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app/embed-your-app)
7. Keep the previous live application and backup intact through the acceptance period; set a renewal/backups process chosen by the owner. No recurring automation was created by this build.

## Current production entry point
Install requirements, then configure the host WSGI file to add the application directory to `sys.path`, set `HUB_ENV_FILE` to an absolute private `.env` path, and import `application` from `wsgi`. Runtime environment variables override `.env` values. Production startup validates required settings and never enables preview mode. `.env` is excluded from the source archive.

The shared Groq server key is selected by default when configured. Users still explicitly choose AI mode and consent before transcript transmission. Keep deployment at one process while using session-memory keys. The free hosting URL does not imply ownership of an email domain: retain the existing verified Brevo sender unless a separately owned sending domain is available.
