# PunithHub Project Installer

Open **Admin → GitHub imports**. Choose **My repositories** or paste an owned public repository URL. Select **Inspect project**, test the preview, and publish. No manual card creation is necessary. Imported cards show Punith Dewangan as owner.

## Supported frontend projects

- Plain HTML, CSS and JavaScript, with local images/fonts.
- Prebuilt React/Vite output with one JavaScript bundle (no dynamic imports or worker scripts).
- Entry detection: `dist/index.html`, `build/index.html`, `index.html`, `public/index.html`.
- At most 80 frontend assets, 2 MB per asset, 8 MB after packaging.
- Local asset links are packaged into HTML. External CDNs, CSS imports, srcset, external navigation and API requests are unsupported by the isolated runtime.
- Commit the **built output** to the repository. The hub does not run npm install, build scripts, Docker, database migrations or arbitrary repository code.

## Optional metadata

Add `punithhub.json` at the repository root to control the card and URL:

```json
{
  "version": 1,
  "slug": "my-notebook",
  "title": "My notebook",
  "description": "My personal learning notebook in PunithHub.",
  "runtime": "static",
  "frontend": {"entry": "dist/index.html"},
  "auth": "punithhub",
  "database": {"engine": "managed-json"}
}
```

Without a manifest, the importer uses the repository name and description. A slug collision never replaces an unrelated project; change the slug in your manifest.

## Identity and private storage

Hub authentication gates the project. Frontend code must use the hub bridge to read identity or persist data; merely importing an existing frontend does not rewrite its authentication/database code.

The downloadable `github-starter.html` has a complete working RPC client. Messages sent to `parent` use a unique `id` and one of:

- `hub:me`: returns `{id, name}`.
- `hub:load`: loads this member's private JSON object.
- `hub:save`, with `value`: replaces that object (64 KB maximum).

Replies are `{id, result}` or `{id, error}`. Accept replies only from `parent`. Imported JavaScript has an opaque sandbox origin and no direct network access. Preview data is temporary and separate from real member data.

## Generate a missing frontend

Inspect the repository, open **Generate missing frontend with AI**, describe the app, review/edit the displayed README, and confirm sending that text to Groq. Only the displayed prompt and documentation are sent; the importer never reads `.env` files or sends server configuration.

The server's existing `GROQ_API_KEY` and `GROQ_MODEL` are used by default. A password field can supply a key for a single request. That key is not saved to the database, returned to the browser, or included in audit events. Generation is limited to ten attempts per administrator per hour.

The generated frontend is a draft, not a deployed backend. It can use hub JSON storage. Existing Node/MySQL APIs are not automatically connected. Test every interaction in the isolated preview before publishing. Download the generated HTML and commit it to GitHub if you want it versioned there; generation does not push changes to your repository.

## Updates and recovery

Push changes to GitHub, then choose **Inspect update** on the installed project. The draft is pinned to the inspected commit and expires after one hour. Publication is transactional and rejects stale drafts if another update occurred. Failed inspection/generation leaves the current version available.

The previous ten frontend versions are kept. **Versions → Restore this version** restores the frontend/title/description and preserves user data. No webhook auto-deployment is configured.

## Full-stack projects

Express/Node, Python, Next.js server rendering and MySQL provisioning require a separate runtime deployment integration. This installer detects common backend markers and displays that limitation. It does not claim to deploy the backend. A complete one-click full-stack installer remains a separate hosting/provisioning task.

Groq API integration reference: https://console.groq.com/docs/api-reference
