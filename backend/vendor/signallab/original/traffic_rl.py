"""
Script 1: the RL model only (tabular Q-learning, as per the PRD).
Teaching a Traffic Light to Think: Q-Learning for Adaptive Signal Control
ML-2 (BAD24503)

Run:  python traffic_rl.py      -> trains, evaluates, saves q_table.npy + results.png
Needs: numpy, matplotlib
"""
import os
import numpy as np
import matplotlib.pyplot as plt

# ---------------- settings ----------------
P_NS, P_EW = 0.4, 0.2        # default arrival chance per step (uneven on purpose)
DISCHARGE = 2                # cars leaving per step on green
MIN_GREEN = 3                # min steps before the light can switch
STEPS = 200                  # one episode = 200 steps
ALPHA, GAMMA = 0.1, 0.95     # learning rate, discount factor
EPISODES = 2000
EPS_START, EPS_END = 1.0, 0.05
EVAL_EPISODES = 50
FIXED_CYCLE = 10             # baseline: switch every 10 steps
SHOW_GRAPH = False          # True = also pop up the graph window
Q_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "q_table.npy")

 
# ---------------- environment ----------------
class Intersection:
    """Phase 0 = North-South green, phase 1 = East-West green."""

    def __init__(self, seed=None, p_ns=P_NS, p_ew=P_EW):
        self.rng = np.random.default_rng(seed)
        self.p = (p_ns, p_ew)

    def reset(self):
        self.q, self.phase, self.t_in_phase, self.t = [0, 0], 0, 0, 0
        return self._state()

    @staticmethod
    def _bin(q):             # 0, 1-2, 3-5, 6-9, 10+  -> 0..4
        return 0 if q == 0 else 1 if q <= 2 else 2 if q <= 5 else 3 if q <= 9 else 4

    def _state(self):
        return (self._bin(self.q[0]), self._bin(self.q[1]), self.phase)

    def step(self, action):  # action 0 = keep, 1 = switch
        reward = 0
        if action == 1 and self.t_in_phase >= MIN_GREEN:
            self.phase, self.t_in_phase = 1 - self.phase, 0
            reward -= 1
        self.t_in_phase += 1
        self.q[self.phase] = max(0, self.q[self.phase] - DISCHARGE)
        for i in range(2):
            if self.rng.random() < self.p[i]:
                self.q[i] += 1
        reward -= sum(self.q)
        self.t += 1
        return self._state(), reward, self.t >= STEPS


# ---------------- Q-learning agent ----------------
class QAgent:
    def __init__(self):
        self.Q = np.zeros((5, 5, 2, 2))      # [ns_bin, ew_bin, phase, action]
        self.rng = np.random.default_rng(0)

    def act(self, s, eps):
        if self.rng.random() < eps:
            return int(self.rng.integers(2))  # explore
        return int(np.argmax(self.Q[s]))      # exploit

    def update(self, s, a, r, s2):            # Bellman / Q-learning update
        target = r + GAMMA * np.max(self.Q[s2])
        self.Q[s + (a,)] += ALPHA * (target - self.Q[s + (a,)])

    def save(self, path=Q_FILE):
        np.save(path, self.Q)

    @classmethod
    def load(cls, path=Q_FILE):
        agent = cls()
        agent.Q = np.load(path)
        return agent


# ---------------- policies + helpers ----------------
def fixed_policy(s, env):
    return 1 if env.t_in_phase >= FIXED_CYCLE else 0


def greedy_policy(agent):
    return lambda s, env: int(np.argmax(agent.Q[s]))


def run_episode(policy, seed, p_ns=P_NS, p_ew=P_EW):
    """Runs one episode, returns list of (phase, q_ns, q_ew) per step."""
    env = Intersection(seed, p_ns, p_ew)
    s, done, history = env.reset(), False, []
    while not done:
        s, _, done = env.step(policy(s, env))
        history.append((env.phase, env.q[0], env.q[1]))
    return history


def evaluate(policy, p_ns=P_NS, p_ew=P_EW):
    """Runs EVAL_EPISODES episodes (same seeds for every policy = fair comparison)."""
    avg_q, max_q, returns, switches = [], [], [], []
    for i in range(EVAL_EPISODES):
        h = run_episode(policy, 50000 + i, p_ns, p_ew)
        qs = [a + b for _, a, b in h]
        sw = sum(1 for k in range(1, len(h)) if h[k][0] != h[k - 1][0])
        avg_q.append(np.mean(qs)); max_q.append(max(qs)); switches.append(sw)
        returns.append(-sum(qs) - sw)          # same as the reward the agent sees
    return {"avg_queue": np.mean(avg_q), "max_queue": np.mean(max_q),
            "return": np.mean(returns), "switches": np.mean(switches)}


# ---------------- training ----------------
def train():
    agent, returns = QAgent(), []
    for ep in range(EPISODES):
        eps = max(EPS_END, EPS_START - (EPS_START - EPS_END) * ep / (EPISODES * 0.8))
        env = Intersection(seed=1000 + ep)
        s, total, done = env.reset(), 0, False
        while not done:
            a = agent.act(s, eps)
            s2, r, done = env.step(a)
            agent.update(s, a, r, s2)
            s, total = s2, total + r
        returns.append(total)
        if (ep + 1) % 500 == 0:
            print(f"Episode {ep + 1}/{EPISODES}  avg return (last 100): {np.mean(returns[-100:]):.1f}")
    return agent, returns


BIN_NAMES = ["0", "1-2", "3-5", "6-9", "10+"]


def print_results(base, learn):
    print("\n=== EVALUATION (average over %d episodes, same traffic for both) ===" % EVAL_EPISODES)
    print(f"{'Metric':<28}{'Fixed timer':>12}{'Q-learning':>12}")
    for key, name in [("avg_queue", "Avg queue length (cars)"), ("max_queue", "Worst queue (cars)"),
                      ("return", "Total reward / episode"), ("switches", "Light switches / episode")]:
        print(f"{name:<28}{base[key]:>12.2f}{learn[key]:>12.2f}")
    gain = (base["avg_queue"] - learn["avg_queue"]) / base["avg_queue"] * 100
    print(f"\nImprovement in avg queue: {gain:.1f}%")


def print_policy(agent):
    print("\n=== LEARNED POLICY (K = keep, S = switch; rows = NS queue, cols = EW queue) ===")
    for phase, name in [(0, "NS is green"), (1, "EW is green")]:
        print(f"\n[{name}]")
        print(f"{'NS \\ EW':<9}" + "".join(f"{b:>6}" for b in BIN_NAMES))
        for i in range(5):
            row = "".join(f"{'S' if np.argmax(agent.Q[i, j, phase]) else 'K':>6}" for j in range(5))
            print(f"{BIN_NAMES[i]:<9}{row}")


def print_qvalues(agent):
    print("\n=== SAMPLE Q-VALUES (higher = better, always negative since reward = -queue) ===")
    print(f"{'State (NS bin, EW bin, green)':<34}{'Q(keep)':>10}{'Q(switch)':>11}{'Best':>8}")
    for ns, ew, ph in [(0, 0, 0), (1, 0, 0), (0, 3, 0), (3, 0, 0), (0, 3, 1), (3, 0, 1), (4, 4, 0), (2, 2, 1)]:
        q = agent.Q[ns, ew, ph]
        label = f"NS={BIN_NAMES[ns]}, EW={BIN_NAMES[ew]}, {'NS' if ph == 0 else 'EW'} green"
        print(f"{label:<34}{q[0]:>10.1f}{q[1]:>11.1f}{'keep' if q[0] >= q[1] else 'switch':>8}")


def print_demo(agent, steps=20):
    print(f"\n=== DEMO EPISODE (first {steps} steps, trained agent) ===")
    print(f"{'t':>3} {'NS q':>5} {'EW q':>5} {'green':>6} {'Q(keep)':>9} {'Q(sw)':>9} {'action':>7} {'reward':>7}")
    env = Intersection(seed=7)
    s = env.reset()
    for t in range(steps):
        q = agent.Q[s]
        a = int(np.argmax(q))
        before = (env.q[0], env.q[1])
        s2, r, _ = env.step(a)
        print(f"{t:>3} {before[0]:>5} {before[1]:>5} {'NS' if s[2] == 0 else 'EW':>6} "
              f"{q[0]:>9.1f} {q[1]:>9.1f} {'SWITCH' if a else 'keep':>7} {r:>7}")
        s = s2


def main():
    print("Training Q-learning agent...")
    agent, returns = train()
    agent.save()

    base, learn = evaluate(fixed_policy), evaluate(greedy_policy(agent))
    print_results(base, learn)
    print_qvalues(agent)
    print_policy(agent)
    print_demo(agent)
    print(f"\nQ-table saved to {Q_FILE}")

    smooth = np.convolve(returns, np.ones(50) / 50, mode="valid")
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    ax[0].plot(smooth)
    ax[0].set_title("Learning curve (50-episode moving avg)")
    ax[0].set_xlabel("Episode"); ax[0].set_ylabel("Total reward")
    ax[1].bar(["Fixed timer", "Q-learning"], [base["avg_queue"], learn["avg_queue"]], color=["gray", "teal"])
    ax[1].set_title("Average queue length (lower is better)")
    plt.tight_layout(); plt.savefig("results.png", dpi=150)
    print("Graph saved to results.png")
    if SHOW_GRAPH:
        plt.show()


if __name__ == "__main__":
    main()