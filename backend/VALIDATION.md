# Validation — 16 October 2026

## Automated checks

**55 current checks passed:** 36 hub/security/provider tests, 13 native algorithm/input/review tests, 5 mounted SignalLab integration tests, and 1 production-host propagation test.

Reproduce after installing `requirements-dev.txt`:

```powershell
python -m pytest tests vendor/signallab/tests/test_hub_adapter.py -q --basetemp instance/test-temp
node --check static/app.js
node --check static/projects.js
node --check vendor/signallab/static/portal.js
node --check vendor/signallab/static/admin.js
```

The 54 combined checks passed in 5.82 seconds; the additional production-host case passed separately in 0.89 seconds. Local test environment: Python 3.14, Flask 3.1.3, NumPy 2.5.4, Rasterio 1.5.2, Waitress 3.0.2. This is not a load benchmark or a claim about deployment performance.

Coverage includes:

- OTP session/purpose binding, expiry, one-use consumption, persistent attempt limits, resend invalidation/cooldown, rate limits, failed mail sends, and session rotation.
- Mocked Google Enterprise and classic verification: failed tokens, incorrect host, stale timestamps, replay, and provider outage.
- Anonymous and unverified access to project pages/APIs and SignalLab assets; CSRF checks; separate project grants; expiry, logout and administrator revocation.
- Full second-admin access, immutable owner protection, contributor assignment boundaries, attempted self-promotion and immediate permission removal.
- Actual PNG and four-band GeoTIFF processing through authenticated multipart endpoints; expected NIR NDVI result; upload bounds; alpha handling.
- All seven index formulas and class thresholds compared with preserved upstream source fixtures.
- Imperium quote rejection, missing-turn handling, weighted scoring exclusions, report isolation, finding review, done/reopen locking and CSV formula protection.
- SignalLab shared identity, legacy OTP/role disabling, mapped user isolation, actual simulation POST, mount paths and custom production hostname propagation.
- New upcoming project creation, preventing unimplemented cards from becoming live, malformed JSON-object rejection, and unset dates/contributors.

## Browser checks

Verified through the actual local browser at `http://127.0.0.1:8787`:

1. Public profile and collection load without login; desktop and 390-pixel mobile layouts inspected without document overflow.
2. Owner sign-in with a labelled test code rotates the session and shows the profile card above projects, plus Admin navigation.
3. EcoAnalyzer opens after a new local verification flow, remaining under `/projects/ecoanalyzer`. An illustrative canvas sample runs the real backend and returns image classifications, histogram, percentages and PNG links.
4. Imperium opens with fresh project verification, analyzes an explicitly fictional transcript, shows exact evidence, saves a finding decision/notes and completes the review. The report appears in the account's private queue.
5. SignalLab opens inside `/projects/signallab/app/` using the existing hub identity, shows all seven tabs, runs the live simulation and returns to the hub through its grant-closing link. The mounted copy's obsolete separate sign-in form is hidden.
6. Admin screens display projects, public profile editing, people/permissions, owner protection and session revocation. Role mutations are additionally exercised by API tests using isolated temporary users, not live accounts.

Preview screenshot is supplied beside the source deliverable. The local preview server uses new isolated data, no real email delivery, no real CAPTCHA, and no live AI calls.

## Not verified / not done

Real Brevo delivery for this hub; real Google key/domain assessment; live Groq/model response; actual hosting resource limits and renewal state; migration of existing SignalLab records; deployment, DNS, old-site retirement, public GitHub publication and production backup/restore. See `DEPLOYMENT-PLAN.md`. No live app or source repository was modified.

## Personal Groq key and branding update
17 route and request-key tests passed, including consent, project authorization, no key persistence, no fallback from an empty personal key, and sanitized provider errors. Browser checks confirmed the masked key/model controls, pasted-transcript submission and six review tabs. Live Groq inference was not run; no real key or quota was used. Profile links and ownership header were checked in the preview.

Dataset/session-key update: 19 route/key tests passed. The user-supplied DynamicIQ_shuffled.csv parsed and loaded all 85 conversations in the browser; six are marked incomplete. Browser console showed no errors. No transcript was sent to Groq during testing.

Project URL rename: 21 route/key checks passed, including transactional migration and legacy redirects. All four existing local reports moved from imperium to callscope. Browser confirmed the old URL redirects to /projects/callscope.
