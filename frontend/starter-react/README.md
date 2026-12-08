# My PunithHub React project

1. Run `npm install` (Node.js required).
2. Edit `src/main.jsx` and update title/slug/description in `punithhub.json`.
3. Run `npm run build`.
4. Commit source files, lockfile, manifest **and dist/** to your public GitHub repository. Never commit node_modules or API keys.
5. In PunithHub Admin → GitHub imports, select the repository, inspect, test the preview, and publish.

The template uses real hub identity and private JSON storage. Standalone development shows a connection message until opened through the hub. No fake accounts or backend responses are added.

Keep the Vite configuration: it disables module preloading and code splitting, which are unnecessary in the hub's isolated frontend runtime. Do not add external URLs or server API calls without a separate backend integration. React client-side state and the hub bridge work in the preview and published app.

For updates, build and push again, then select Inspect update. Automatic GitHub push deployment is not configured.
