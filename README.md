# PunithHub

- `frontend/` contains the Jinja templates, browser assets, and optional React starter. Use this directory for the Gemini redesign.
- `backend/` contains Flask, the API and auth flows, project implementations, storage, and tests.
- `integrations/skillswap/` contains the legacy hub-linked SkillSwap integration.

Flask serves the frontend on the same origin. Preserve the existing URLs, session cookies, CSRF handling, CAPTCHA, and project access flow when integrating a new frontend.

Run the local demo from the repository root:

    python -m pip install -r backend/requirements.txt
    python backend/server.py --demo --port 8787

Open http://127.0.0.1:8787. Production credentials and runtime data belong in private host configuration.
