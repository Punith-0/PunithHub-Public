/* Presentation copy for the original two-queue Q-learning mini project. */
window.STORY = {
  title: "Teaching a traffic light to think",
  subtitle: "One intersection. Two policies. A decision you can explain.",
  agenda: [
    {
      id: "overview", label: "Overview",
      notes: "Start with the question: why should a busy road and an empty road receive the same green time? This mini project compares a fixed timer with tabular Q-learning. The goal is to reduce the queue while avoiding needless switching. Point out the complete chain: Python simulation, learned Q-table, interactive browser, and SQLite experiment history. This is a learning simulator with two aggregate queues, not a deployed road controller."
    },
    {
      id: "lab", label: "Live lab",
      notes: "Run the default traffic: North–South 0.40, East–West 0.20, seed 42. Play both policies, then pause and step. The same seed gives the two controllers the same arrival sequence. Show the green phase, both queues, and the visible vehicles. Each tick can add at most one vehicle to each aggregate queue; up to two vehicles leave the green queue before arrivals. A requested switch only happens after three ticks in the current phase. Change the traffic balance and rerun to test generalization. Animation makes the queue model visible; it does not model car-following or real travel time."
    },
    {
      id: "learning", label: "How it learns",
      notes: "Explain state, action, reward, and update in that order. Five queue bins in each direction and two phases give 50 states. Keep or switch gives two actions and 100 Q-values. The reward is minus the total queue, with an extra minus one for an actual switch. Epsilon-greedy explores early and becomes more selective as training proceeds. Alpha 0.10 controls the update size; gamma 0.95 weights future value. The phase timer is not in the state, even though it affects switching: this is a useful limitation to identify."
    },
    {
      id: "code", label: "Code explorer",
      notes: "Select Intersection._bin, then _state to connect the queue counts to the discrete state. Select QAgent.act to show exploration versus exploitation. Select Intersection.step and walk through switch eligibility, discharge, arrivals, reward, and termination. Click QAgent.update to connect the Bellman equation to the Q-table. This is source-to-workflow mapping with a recorded trace, not a runtime debugger. Next model step advances the trace without changing the selected line. Finish with train, run_episode, and evaluate: training updates values, replay uses a policy, evaluation compares fixed seeds. The original update bootstraps even at the last step because it does not receive done; for an episodic formulation, the terminal target should omit future value."
    },
    {
      id: "results", label: "Results",
      notes: "Read the actual measured values on screen. Lower average queue is better; higher return means a less negative penalty. Compare average queue, maximum queue, and switch count. The maximum-queue metric is averaged across episodes, not the single worst observed queue in the entire evaluation. A seed-matched evaluation is stronger evidence than one attractive replay, but changing arrival rates is a distribution shift. If Q-learning loses a run, say so: it is a learned policy, not a promise of universal improvement. Queue length is a congestion proxy, not measured seconds of delay or travel time."
    },
    {
      id: "journal", label: "Experiment journal",
      notes: "Open the experiment journal and show that Live lab simulation runs persist in SQLite with their settings, seed, metrics, and replay. The list shows the latest 100 runs; CSV exports summaries of all saved runs. Replay does not create a duplicate. The Results tab's 50-seed evaluation is recomputed and is not journaled. Reproducibility means someone can identify which traffic conditions produced a number. Admin access uses a one-time code. In this local rehearsal, the code is explicitly shown on screen and no email is sent. Real inbox delivery is a separate SMTP configuration step."
    },
    {
      id: "takeaways", label: "Wrap-up",
      notes: "Close with three ideas: a simple agent can learn a traffic-control policy, explainability comes from linking code to state transitions, and trustworthy results require matched traffic and honest limitations. Name the next improvements: include the phase timer in the state; handle terminal transitions explicitly; add yellow, all-red, pedestrians, turning movements, and realistic traffic using a simulator. This project demonstrates the learning loop; road deployment would need a different level of modeling and validation. Invite one question."
    }
  ],
  glossary: [
    { term: "State", definition: "The tuple (North–South queue bin, East–West queue bin, current green phase). It does not include elapsed green time." },
    { term: "Queue bin", definition: "A compact category: 0, 1–2, 3–5, 6–9, or 10+ vehicles. Binning trades detail for a small table." },
    { term: "Action", definition: "0 keeps the current phase; 1 requests a phase switch. MIN_GREEN may block a switch request." },
    { term: "Reward", definition: "Minus the combined queue after the tick, minus one more when the signal actually switches." },
    { term: "Q-value", definition: "A learned estimate of discounted return for one state and action. Higher is preferred, even when both values are negative." },
    { term: "Epsilon-greedy", definition: "Choose a random action with probability epsilon; otherwise choose the action with the largest Q-value." },
    { term: "Alpha / learning rate", definition: "The fraction of the prediction error used to change the current Q-value; the original uses 0.10." },
    { term: "Gamma / discount", definition: "How strongly future reward affects the target; the original uses 0.95." },
    { term: "Episode", definition: "One 200-tick interaction with the intersection, beginning with empty queues and North–South green." },
    { term: "Matched seed", definition: "Both policies receive the same stochastic arrival sequence for a fair comparison of decisions." },
    { term: "Return", definition: "The total reward accumulated over an episode. Here it combines queue penalties and actual switch penalties." },
    { term: "Distribution shift", definition: "Evaluating at arrival probabilities different from the training probabilities (0.40, 0.20)." }
  ],
  faq: [
    { question: "Why Q-learning instead of a neural network?", answer: "The original problem has only 50 discrete states and two actions. A 100-value table is small, fast, inspectable, and sufficient to demonstrate reinforcement learning without a neural network." },
    { question: "Does the light know how long it has been green?", answer: "The environment tracks t_in_phase, but the agent's state does not contain it. Identical observed states can therefore have different switching eligibility. Including the timer would make the state representation more complete." },
    { question: "Why are there 50 states and 100 Q-values?", answer: "Five North–South bins times five East–West bins times two green phases gives 50 states. Every state has values for keep and switch, giving 100 Q-values." },
    { question: "Are these real vehicles?", answer: "The browser renders vehicle shapes and traffic signals from the simulated queues. The Python model represents aggregate queue counts, not individual physical vehicles, lanes, acceleration, turning paths, or measured traffic." },
    { question: "Why is the reward negative?", answer: "Queues and switches are costs. Maximizing negative cost means reducing the penalty. A value of −5 is better than −12; Q-values need not be positive." },
    { question: "Will the learned policy always win?", answer: "No. Training, limited state information, stochastic arrivals, and changed traffic conditions can all affect performance. Read the measured comparison and report losses as well as gains." },
    { question: "Is average queue the same as average waiting time?", answer: "No. The implementation reports queue length in vehicles. It does not track each vehicle's waiting time or journey, so delay in seconds and travel time are not measured outcomes." },
    { question: "What happens at the terminal step?", answer: "In the supplied original, QAgent.update always uses reward + gamma × max Q(next_state), even on the last tick. A standard episodic target would use only the final reward when done is true. The original source is preserved so this assumption is visible." },
    { question: "What does the database add?", answer: "SQLite persists Live lab simulation settings, outcomes, and complete replays. The journal displays the latest 100 runs and CSV exports all saved run summaries. The Results tab recomputes its multi-episode evaluation without saving it in the journal. Authentication records support the admin login flow." },
    { question: "Is the email OTP already sending to Gmail?", answer: "No. The default local demo displays a one-time code and sends no email. Inbox delivery requires an SMTP server and credentials configured privately in .env. Gmail is an optional proprietary relay, not an open-source service." },
    { question: "Is the app open source and free?", answer: "The new application uses open-source components and runs locally without a paid service. Real email delivery depends on the relay you supply; self-hosted open-source mail still needs infrastructure and deliverability work. A provider's free tier cannot be guaranteed forever." },
    { question: "What would make this closer to a real junction?", answer: "Add the phase timer to state, explicit terminal handling, yellow and all-red transitions, pedestrian phases, turning movements, realistic arrival and discharge models, and validation against a traffic microsimulator or measured data." }
  ],
  takeaways: [
    "A small Q-table makes the learned decisions inspectable.",
    "Compare policies with matched arrivals and report what the results actually show.",
    "Queue length is the measured outcome; travel time is not measured here.",
    "The animated junction explains an aggregate simulation, with its limitations visible.",
    "Saved experiments connect the live demo, code, and evidence."
  ]
};
