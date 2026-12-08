# Add from GitHub — in PunithHub

Open **Master administration → Add from GitHub**. Public repository listing/import uses the GitHub username from the hub's public profile (currently Punith-0). Optional OAuth connects a different owned account. Only global hub admins can import.

## Conditions for direct launch without coding assistance

1. Public GitHub repository owned by the selected account.
2. A `punithhub.json` at repository root:

```json
{"version":1,"slug":"my-project","title":"My project","description":"My interactive project in PunithHub.","runtime":"static","frontend":{"entry":"index.html"},"auth":"punithhub","database":{"engine":"managed-json"}}
```

3. A **prebuilt, self-contained HTML frontend**, ≤900 KB: inline JavaScript/CSS and embedded data images/fonts. No external scripts, relative assets, remote APIs, nested sites or redirects. For React, build to a single HTML file before committing the artifact. A raw `src/` folder or normal multi-file Vite output is not sufficient.
4. Use the provided hub message SDK for identity and storage. Download the complete working notebook from `/static/github-starter.html`, save it as `index.html`, and add the manifest above. The starter uses `hub:me`, `hub:load`, `hub:save` messages. It includes matching request IDs and errors.
5. Click **Import / sync & launch**. Passing imports immediately create an active hub card. Push changes and click it again to sync; this is explicit sync, not webhook auto-deployment.

Files are fetched from one pinned GitHub commit. Validation failure preserves the current frontend. URL collisions with existing apps are rejected. The hosted frontend runs in an opaque browser sandbox and cannot read hub cookies, directly access another user's records or run commands on the server.

The hub supplies OTP/project verification and durable **per-user JSON storage** (64 KB per member per project) in its existing database. This is not automatic MySQL schema design or an arbitrary server deployment platform. **Express/Node, Python, custom SQL, external API integrations and multi-service repositories require separate deployment integration.** SkillSwap's own MySQL/Express backend is independently integrated and is not converted by this importer.

## Optional OAuth setup

Set `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` in the private hub environment. Callback: `<hub-origin>/api/manage/github/callback`. Local demo uses `http://127.0.0.1:8787/api/manage/github/callback`. OAuth tokens are session-bound and held only in server memory; restart/logout expiry requires reconnecting. Public imports do not need OAuth credentials.

GitHub API details: [repository contents](https://docs.github.com/en/rest/repos/contents), [OAuth authorization](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps).

## Administration and logs

`/projects/<slug>/admin` provides a scoped control page. Assigned contributors can only manage/export their own apps. Global admins use `/admin` for all projects and people, SkillSwap bulk skills/user controls and GitHub import.

Activity export filters: app, UTC dates, action substring and actor email. CSV and genuine `.xlsx` are supported. Combined export includes hub request/audit events, SignalLab native audit events and SkillSwap audit events. It fails explicitly if configured SkillSwap logs are unavailable, rather than silently producing an incomplete file. These are application activity logs, not raw process logs or historical events never recorded. Secrets, OTPs, full transcripts and upload bytes are not added to request logs.
