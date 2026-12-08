# SignalLab · Traffic Control Studio

An interactive web app for **Teaching a Traffic Light to Think**. Explore animated traffic, inspect original Python code, compare a fixed timer with Q-learning, and connect experiments with classroom assignments and feedback.

The header shows the app title and the signed-in person's name. Five themes, dark mode, motion controls and Bengaluru traffic interludes support presenting and studying. The jokes are fictional; their accompanying insights explain model concepts. This is not live Bengaluru traffic data.

The original model is preserved under `original/`. The app does not edit the source project at `C:\VS CODE projects\Python\Python Repo\Hih`.

## Start on Windows

**Python 3.12 or newer is required.** The preserved source contains an f-string expression that needs Python 3.12+. The launcher checks the selected interpreter.

Double-click **`START-SIGNALLAB.cmd`**, or open PowerShell here and run:

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). Keep the server terminal open; press `Ctrl+C` to stop it.

The default launcher enables **local demo OTP**. Select demo delivery, request a code and enter the explicitly labelled code shown on screen. No email is sent for demo requests. The owner is **info.punith@gmail.com**; use **Sign in** for this existing account.

The launcher checks this folder's `.venv` first. It can reuse the original project's environment if dependencies are already installed; it never installs into that original environment. Otherwise it creates an isolated `.venv` here and installs `requirements.txt`. Initial dependency installation needs internet access. The original project folder is optional when moving the app elsewhere.

If the port is occupied:

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1 -Port 8766
```

For manual setup, verify that `py -3 --version` reports 3.12 or newer:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py --demo --port 8765
```

If `py -3` selects an older version, use an installed Python 3.12+ interpreter explicitly to create `.venv`.

## Signup and identity

Choose **Sign up**, then enter your full name, email, institution, department and student/faculty ID. Semester/year and phone are optional. Choose **Student** or **Faculty**, select an available OTP delivery method and verify the code.

- Students become active after verification.
- Faculty normally wait for administrator approval. Their profile remains available while pending; **Check approval status** refreshes access.
- The administrator can disable registrations or change the faculty-approval requirement.
- A demo code supports local rehearsal; it does not prove inbox ownership.
- The reserved owner cannot be created through signup, demoted, suspended or restricted.

Sign out before changing accounts in one browser session. Separate browser profiles can demonstrate faculty and student views simultaneously.

## All pages

| Page | Main interaction |
| --- | --- |
| Overview | Introduce the comparison, view the animation and open campus tools. |
| Live lab | Change arrivals and seed, save matched comparisons, play/pause, step and inspect queues. |
| How it learns | Follow observe → choose → act → measure → learn and inspect Q-values. |
| Code explorer | Select source, function or line and follow its workflow and recorded trace. |
| Results | Evaluate across matched seeds and, if permitted, retrain the shared model. |
| Experiment journal | Replay your saved runs, export summaries and inspect database schema/counts. |
| Wrap-up | Discuss findings, limitations and extensions. |
| Classrooms | Create/join classes, post assignments and announcements, submit work and review it. |
| Practice quiz | Answer ten source-based questions, read explanations and review completed attempts. |
| Learning glossary | Search definitions/examples, filter topics and follow related-page links. |
| My profile | Update personal details and inspect your account permissions. |
| Decision sandbox | Calculate one tick and a Q-update; explain blocked/accepted switches with exact numbers. |
| Scenario arena | Compare four traffic patterns using 50 matched seeds per policy; export comparison CSV. |
| Admin portal ↗ | Separate Control Room with people, permissions, classrooms, settings and activity history. |

Code explorer is hidden when code access is revoked. Other restricted actions are disabled or omitted, and the server independently enforces access.

### Presenter and appearance controls

**Present** or **P** starts the seven core chapters at Overview. The clock shows elapsed time with no target duration. **← / →** moves between chapters; **Pause timer / Resume timer** controls the clock; **Esc** ends presenter mode. Opening a campus page outside the core sequence exits presenter mode.

Speaker notes appear in the same browser view, so hide them if needed when sharing. In Live lab, **Space** plays/pauses; step, scrubber and speed controls give finer control. Shortcuts are ignored while editing forms.

Use **Themes** to choose **Garden**, **Midnight**, **Indigo**, **Sunset** or **Terminal**. The moon/sun shortcut switches dark/light appearances. The panel also controls reduced motion, decorative scene effects and Bengaluru interludes. Device reduced-motion preferences take precedence. Personal appearance preferences stay in that browser and override the administrator's default theme.

Use [PRESENTER_GUIDE.md](PRESENTER_GUIDE.md) for the flexible talk track.

### Quiz and glossary

The quiz locks each answer within an attempt, explains the answer immediately and offers a related-page link. Use the question map to jump between questions. Complete all ten to see the score and full review; retry starts a fresh attempt. The unfinished attempt, best score and last twelve completed attempts are stored **in this browser, per user ID**; the most recent five are shown. These are practice records, not server-stored or faculty-recorded grades.

The glossary searches terms, definitions, examples and keywords, highlights matches and offers five topic filters plus related-page links. Clearing browser storage removes local quiz progress and appearance preferences; it does not delete SQLite classroom work.

## Classroom workflow

1. **Faculty or owner:** create a class and share its invitation code.
2. **Student:** join with the code.
3. **Faculty:** publish assignment instructions and an optional due date; post announcements to the class noticeboard.
4. **Student:** run an experiment in Live lab, write observations and optionally attach one of your own saved experiments. You can update work before review.
5. **Faculty:** review submissions, inspect an attached experiment and save a score from 0–100 plus feedback.
6. **Student:** read the feedback. Reviewed submissions are locked against student edits.

Classroom settings support renaming, editing the description and reversible archiving. Archived classes keep existing work readable while pausing joins, new assignments, announcements and submissions. Due dates are displayed for planning; they do not automatically close submissions. Forms use the device's local date/time, and stored dates are displayed with an India time-zone label.

Faculty manage their own classes; the owner can manage all classes. Student views show the member count without the roster. Faculty can inspect a student's saved run only when it is attached to work in a class they can review. Announcements are shown in the app and do not send email notifications.

## Roles and administration

| Capability | Student default | Faculty default | Owner administrator |
| --- | --- | --- | --- |
| Run/save experiments, evaluate, export own data, explore code | Yes | Yes | Yes |
| Join classes and submit enrolled class work | Yes | Yes | Manages/reviews class work |
| Retrain shared Q-table | No | Yes | Yes |
| Create/manage classrooms | No | Own classes | All classes |
| Review authorized classroom work | No | Own classes | All classes |
| Manage accounts and workspace settings | No | No | Yes |

These are defaults. Individual tool permissions can be changed while membership and ownership checks still apply. Role changes can restore defaults or retain a custom permission selection.

In **Administration → People & permissions**, search/filter accounts, select a person, approve pending faculty by setting **Active**, change student/faculty roles, adjust permissions, suspend/reactivate access or sign out sessions. Suspension blocks access and invalidates sessions. Session revocation alone permits another login if the account remains active. Administrator access is reserved for the configured owner; there is no destructive account-delete control.

**Workspace & email** controls app title, institution, default theme, registrations, faculty approval and humour. It explains SMTP setup without exposing server secrets. **Activity log** records account, class and administrative events.

## Email OTP and free setup options

The app generates and verifies its own OTPs and needs no paid OTP API. **Real inbox delivery still needs an SMTP account and credentials.** No provider account is created automatically. With no SMTP credentials supplied, use the labelled demo flow.

An eligible personal Gmail account can send SMTP mail without a separate OTP-service subscription, subject to account requirements and sending limits. Eligible accounts generally use two-step verification and an app password; some accounts do not offer app passwords. Gmail is a hosted proprietary service. See Google's [app-password instructions](https://support.google.com/accounts/answer/185833) and [SMTP setup documentation](https://support.google.com/a/answer/176600). A college server or another compatible SMTP relay can also work under that provider's terms and limits.

1. Copy `.env.example` to `.env` here.
2. Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USE_SSL`, `SMTP_USERNAME`, `SMTP_PASSWORD` and `SMTP_FROM` from the sender account.
3. Restart the server.
4. Choose **Email OTP** on sign-in/signup and verify delivery to your own inbox.

For email-only authentication:

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1 -Email
```

Or run the configured environment without `--demo`:

```powershell
.\.venv\Scripts\python.exe server.py --port 8765
```

Configured email delivery is also selectable from a locally launched demo server. The selected method determines whether the code is sent or displayed. Without `--demo`, displayed codes are disabled and earlier demo sessions are rejected.

Port 465 with `SMTP_USE_SSL=true` uses SMTP over TLS; port 587 with `SMTP_USE_SSL=false` uses verified STARTTLS. Encryption is required; there is no plaintext fallback. Keep `.env` and passwords private. Challenges expire, are single-use and rate-limited, and are stored as keyed hashes. Real email responses never return the code to the browser.

[Mailpit](https://mailpit.axllent.org/docs/) is an open-source local email capture tool, not real-inbox delivery. Its default plaintext SMTP listener needs TLS configuration, a certificate trusted by Python and appropriate authentication to work with this app. The built-in demo is the simplest offline rehearsal path.

The new implementation is MIT-licensed and uses open-source components; original source and third-party dependencies retain their rights. Self-hosted mail still needs infrastructure, DNS and deliverability work. No unlimited or permanently free internet email delivery is promised.

## Model and evidence

- Two aggregate queues represent NS/EW. Phase 0 is NS green; phase 1 is EW green.
- Independent Bernoulli checks add at most one arrival per queue per tick. Original probabilities are 0.40/0.20.
- Up to two vehicles leave the active green queue before arrivals are added.
- Actions are keep/switch. An actual switch requires at least three ticks in the phase; the fixed policy requests switching after ten ticks.
- Five queue bins × five queue bins × two phases give 50 states and 100 state–action values.
- Reward is negative combined post-transition queue, minus one for an actual switch.
- Original training uses 2,000 episodes of 200 ticks, alpha 0.10, gamma 0.95 and epsilon decaying from 1.0 to 0.05.
- Evaluation uses 50 matched episodes, seeds 50000–50049. A single replay is not multi-episode evidence.

**Run experiment** saves inputs, summaries and full traces to SQLite. Sign-in restores your latest saved run or an **unsaved preview** if none exists. Replay creates no duplicate. The journal shows your latest 100 runs; permitted CSV exports include summaries of all your saved runs. Full traces remain in the database. Results-tab evaluations are recomputed and are not journal entries.

**Retrain 2,000 episodes** calls original training and changes the shared current table/history. Saved replays stay unchanged. Run another experiment to save a comparison using the new table. Playback does not train the agent. Code selection explains original lines against a recorded trace; it is not a runtime debugger and does not execute training.

### Scientific boundaries

The animation illustrates aggregate queues, not individual acceleration, lane changes, turns, yellow/all-red phases, pedestrians, safety distances or a road network. A tick is not a calibrated second. Queue length is a congestion proxy, not measured waiting time, travel time, fuel use or emissions.

The original maximum-queue metric averages each episode's peak combined queue; it is not the worst single queue across all episodes. Mean and standard deviation describe episode variation, not a confidence interval.

The observed state omits `t_in_phase` although it governs switch eligibility. Queue binning also loses detail. The original update lacks `done`, so it retains future value at the terminal tick. Both limitations are preserved. The learned policy is not guaranteed to beat the fixed timer on every seed or demand distribution.

## Checks and files

From this folder with dependencies installed:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node tests/test_frontend.js
node --test tests/test_portal.js
node tests/test_learning_tools.js
```

Use the Python 3.12+ environment chosen by the launcher if `.venv` was not created here. Node.js is only needed for JavaScript checks, not to run the app. See [VALIDATION.md](VALIDATION.md).

| Path | Purpose |
| --- | --- |
| `server.py` | Authentication, authorization, classrooms and persistence |
| `engine.py` | Adapter around the original numerical model |
| `static/` | UI, portal, themes, learning tools, animation and teaching copy |
| `original/` | Preserved Python source and supplied Q-table |
| `data/signallab.sqlite3` | Accounts, experiments, classrooms, submissions, settings and activity log |
| `data/server.key` | Generated private application secret |
| `data/training.json`, `data/q_table.npy` | Current training/model artifacts |
| `.env.example` | SMTP/private server settings template |
| `PRESENTER_GUIDE.md` | Flexible talk track and demonstration prompts |
| `tests/` | Model, authentication, permission and frontend checks |

Existing databases use additive migrations preserving users and experiments. Keep `data/` to retain the workspace when moving the app. The database, `.env` and private key are private files. The default server is local-only; public deployment needs HTTPS, secure cookies, non-demo authentication and appropriate production hosting.

## Separate Control Room

Open http://127.0.0.1:8765/static/admin.html for the separate administrator interface. A fresh server launch also supports `/admin`. It shares the studio database and login session, while keeping its own navigation and visual design. All admin APIs enforce the active administrator role.

The studio includes an original animated isometric city, workspace search (**Ctrl+K**) and **Explain this** notes for each workspace. The city illustration is decorative; measured simulation data is in the Live lab and Scenario arena.
