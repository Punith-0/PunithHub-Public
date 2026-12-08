# Presenting SignalLab

**Title:** Teaching a traffic light to think  
**Main idea:** Make a small learning policy understandable from its Python decisions to its measured results, then connect experiments to classroom learning.

This guide has no fixed duration. Follow the core scientific story, then select campus demonstrations relevant to your audience. Pause for questions and practice tools when useful.

## Prepare

Start using `START-SIGNALLAB.cmd` or `start.ps1` with Python 3.12+. Keep the terminal open. Sign in as **info.punith@gmail.com** to show administration. Choose a readable theme/zoom and reduce motion if helpful.

Use **Run experiment** to save an example; the initial preview is unsaved. Prepare faculty/student accounts through signup if demonstrating classrooms, and approve faculty through Administration. Do not imply that sample work belongs to real classmates.

For demo OTP, say: “This is a rehearsal code shown locally; no email was sent.” Only describe inbox delivery as verified after an actual code arrives through configured SMTP.

**Present** or **P** starts at Overview. **← / →** changes chapters, pause/resume controls the elapsed clock, and **Esc** exits. Speaker notes appear on the same screen; hide them when sharing if appropriate. Opening a campus page exits presenter mode. Shortcuts are inactive inside forms.

## Overview · Begin with a question

**Say:** “Imagine one side of a junction is busy and the other is almost empty. A fixed timer changes according to a schedule. My project asks whether a controller can learn when to keep the green and when to switch by observing queues.”

“The model has two aggregate queues, two phases and two actions. This app connects its Python code, visible behavior, Q-table and saved evidence.”

**Show:** The overview animation and model cards. A Bengaluru joke can introduce a learning insight; identify it as fictional humour rather than live traffic reporting.

## Live lab · Observe before explaining

**Do:** Run NS **0.40**, EW **0.20**, seed **42**. Play, pause and advance one tick. Point to queue counts and signals. **Space** toggles playback outside form fields.

**Say:** “Both policies receive the same seeded arrivals. The active queue discharges up to two vehicles, then each direction independently gets at most one new arrival. Matching arrivals isolates the controllers' decisions.”

“The fixed policy requests switching after ten ticks. Q-learning chooses keep or switch from its state. Both obey a minimum green duration of three ticks.”

**Try:** Change to **0.20 NS / 0.60 EW** and rerun. Read the actual result without assuming which policy wins.

**Boundary:** Vehicles illustrate aggregate transitions. The model does not simulate driving dynamics, individual waiting time or real seconds.

## How it learns · Make the table tangible

**Say:** “Each queue has five bins: zero, one to two, three to five, six to nine, and ten or more. Two bins plus phase give fifty states. Two actions produce one hundred Q-values.”

“Reward is minus the combined queue, with another penalty for an actual switch. Alpha controls the update size, gamma weights future value, and epsilon controls exploration.”

```text
Q(s,a) ← Q(s,a) + α [r + γ max Q(s′,a′) − Q(s,a)]
```

**Do:** Select a Q-grid cell, inspect both values and switch between NS/EW green. Walk through observe → choose → act → measure → learn.

**Boundary:** Time in phase affects eligibility but is missing from the observed state. Identical observed states can therefore differ in whether switching is permitted.

## Code explorer · Link a line to behavior

| Function | Explain |
| --- | --- |
| `Intersection._bin` / `_state` | Counts become queue categories and an observed state. |
| `QAgent.act` | Exploration or the larger Q-value determines an action. |
| `Intersection.step` | Eligibility → discharge → arrivals → reward → termination. |
| `QAgent.update` | A state–action value changes through the learning rule. |
| `train` | Learning updates the table over episodes. |
| `run_episode` / `evaluate` | Policies run and are compared without learning during replay. |

Select functions or lines and advance the trace while retaining the selection.

**Say:** “This maps source to workflow and a recorded model trace. It is an educational explainer, not a runtime debugger. Selecting a training line does not run training.”

The original update lacks the terminal flag and retains future value at the episode cutoff. A finite-episode terminal target would use only the final reward. Explain this as a preserved limitation.

## Results · Use the displayed evidence

Show evaluation under the visible settings. The original comparison uses **50 episodes**, seeds **50000–50049**, matched between policies.

**Say:** “Lower mean queue is better. The maximum-queue metric averages each episode's peak combined queue. Higher, less negative return is better because return contains queue and switch penalties.”

“A single attractive replay is not enough. If the fixed controller wins under changed demand, that is a result to investigate, not hide.”

Relative queue change is `(fixed mean − learned mean) / fixed mean × 100`; it is undefined at a zero baseline. Episode variation is not a confidence interval or proof of road safety.

**Optional:** Retrain invokes the original 2,000-episode training function and changes the shared current model. Saved replays remain unchanged. Rehearse the operation before choosing to demonstrate it.

## Experiment journal · Show reproducibility

Replay a saved comparison; point to seed, arrival rates and metrics. Export CSV if permitted.

**Say:** “SQLite preserves my inputs, results and replay. The journal shows my latest one hundred runs; CSV includes summaries of all my saved runs. Replay creates no duplicate. Initial previews are unsaved, and multi-seed Results evaluations are separate from journal entries.”

Connect this to students attaching their own saved experiments to class work.

## Wrap-up · State contributions and boundaries

**Say:** “The project combines an inspectable controller, explanations linked to source and reproducible comparisons. Its assumptions are visible alongside its results.”

“Future work includes phase time in the state, explicit terminal handling, safety phases, pedestrians, turns and richer traffic dynamics. Multiple junctions would add further complexity.”

Avoid claims about measured real-world journey time, fuel or emissions. This is an educational queue model.

## Classrooms · Show the complete learning cycle

1. Faculty/owner creates a class and shares its code.
2. Student joins using the code.
3. Faculty publishes an assignment with instructions and optionally a due date.
4. Student submits observations and attaches their saved run.
5. Faculty reads the work, inspects the attachment, and saves a score plus feedback.
6. Student reads the review; reviewed work is locked against student edits.

Show announcements and settings when useful. Archiving preserves past work and pauses new activity; it is reversible. Due dates do not automatically close submissions. Announcements do not send emails.

**Say:** “Authorization is checked on the server. A hidden button is not the security control. Class ownership, enrollment and individual permissions determine access. Faculty can inspect a student's experiment only through an authorized submission.”

## Practice quiz and learning glossary · Invite participation

Ask the audience to predict an answer before choosing it. Each answer locks for that attempt and immediately shows an explanation and related-page link. Finish all ten questions for a score and full review, or navigate through the question map. Retrying starts a fresh attempt.

Quiz progress, best score and recent attempts stay in the current browser under the signed-in user's ID. They are practice records, not faculty-recorded grades. Assignment feedback is the database-backed assessment workflow.

Use the glossary search and topic filters to clarify state, action, reward, policy, episode or seed. Show highlighted matches and a related-page link, then connect the term to the live model.

## Profile and administration · Explain account control

Click the header's person name to open **My profile**. Save a detail and show the updated identity. Users can inspect their permissions but cannot grant themselves roles.

From **Administration**, demonstrate a relevant subset:

- Search/filter accounts and approve a pending faculty account by choosing **Active**.
- Change student/faculty role defaults or individual permission selections.
- Explain suspension versus signing out sessions: suspension blocks access; revocation alone permits another login for an active account.
- Change app title, default theme, registration, approval or humour settings.
- Show a recorded event in the activity log.

The reserved owner remains administrator and cannot be demoted or suspended. Signup cannot create administrators. Faculty default access includes training the shared model; student default access does not.

## Email delivery · Explain the real setup

**Say:** “The app generates and verifies OTPs itself. Demo mode displays a labelled local code. Real inbox delivery needs an SMTP sender account configured privately on the server.”

Show the delivery selector and administrator setup explanation. Eligible Gmail accounts may provide a no-separate-OTP-subscription path, subject to account rules and limits. A college SMTP relay may also work. The app does not create either account.

Mailpit is an open-source local capture option, not real-inbox delivery. Its default plaintext listener needs TLS configuration for this app. Built-in demo delivery is the simplest offline path.

## Questions worth preparing for

- **Why Q-learning?** Actions affect future queues, so delayed reward matters.
- **Why no neural network?** Fifty states and two actions fit in a transparent table.
- **Does every switch request execute?** No; minimum green can block it. Only an actual switch is penalized.
- **What does binning lose?** Exact count within a bin, especially the ten-plus category.
- **Where is data stored?** SQLite holds accounts/classwork/experiments; model artifacts are in `data/`. Quiz and appearance preferences are browser-local.
- **Is email free and open source?** The app needs no paid OTP API and is open source. Internet delivery is separate infrastructure with provider-specific terms.
- **Will it work offline?** After dependencies are installed, local demo authentication, simulation and SQLite work offline. Real inbox delivery needs connectivity.
- **Can it control a road?** No deployment claim is made; real use requires calibrated simulation, safety constraints, field validation and traffic-engineering review.

Close unrelated tabs and hide notifications before sharing. Finish on the paused junction, results or wrap-up page according to the discussion.

## New studio demonstrations

Use **Explain this** for a short explanation of the current page. **Ctrl+K** searches the workspaces.

In **Decision sandbox**, compare Timer 2 and Timer 3. Say: “The minimum green prevents rapid switching. Once switching is allowed, the new green discharges vehicles, new arrivals join, and the remaining queues determine reward.” Send the reward into the Q calculator and explain how alpha changes the learning step.

In **Scenario arena**, run all four patterns. Say: “A policy should be tested beyond one attractive example. These comparisons share random seeds between controllers, and performance can worsen outside the training conditions.” Export the evidence if needed.

Open the separate **Admin portal** to explain the campus layer: approve faculty, control permitted tools, manage classrooms, and review recorded activity. The portal uses the same SQLite data as the learning studio.
