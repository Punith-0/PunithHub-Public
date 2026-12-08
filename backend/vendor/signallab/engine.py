"""JSON-friendly teaching interface around the student's unchanged RL program.

All transitions and training calls use original/traffic_rl.py.  The browser is a
renderer, never a second (and potentially divergent) implementation of the model.
"""
from __future__ import annotations

import ast
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import threading

import numpy as np

ROOT = Path(__file__).resolve().parent
ORIGINAL = ROOT / "original"
DATA = ROOT / "data"
SOURCE_PATH = ORIGINAL / "traffic_rl.py"
SOURCE_SHA256 = hashlib.sha256(SOURCE_PATH.read_bytes()).hexdigest()
# Importing the original module does not execute its __main__ training block.
os.environ.setdefault("MPLBACKEND", "Agg")
_spec = importlib.util.spec_from_file_location("signallab_original_traffic_rl", SOURCE_PATH)
_original = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_original)

_model_lock = threading.RLock()
_training_lock = threading.Lock()
_agent = None
_metadata = None
_evaluation_cache = {}
_SEED_UNSET = object()


def _config():
    return {
        "p_ns": _original.P_NS, "p_ew": _original.P_EW,
        "discharge": _original.DISCHARGE, "min_green": _original.MIN_GREEN,
        "steps": _original.STEPS, "alpha": _original.ALPHA,
        "gamma": _original.GAMMA, "episodes": _original.EPISODES,
        "eps_start": _original.EPS_START, "eps_end": _original.EPS_END,
        "eval_episodes": _original.EVAL_EPISODES, "fixed_cycle": _original.FIXED_CYCLE,
        "state_count": 50, "action_count": 2, "q_shape": [5, 5, 2, 2],
        "bin_names": list(_original.BIN_NAMES),
        "actions": ["Keep", "Request switch"],
        "phases": ["North–South green", "East–West green"],
        "time_unit": "abstract simulation step",
    }


def _validate_inputs(p_ns, p_ew, seed=_SEED_UNSET):
    for name, value in (("p_ns", p_ns), ("p_ew", p_ew)):
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a number between 0 and 1.")
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{name} must be a number between 0 and 1.") from None
        if not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError(f"{name} must be between 0 and 1.")
    if seed is not _SEED_UNSET:
        if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)):
            raise ValueError("Seed must be a whole number between 0 and 4294967295.")
        if not 0 <= seed <= 2 ** 32 - 1:
            raise ValueError("Seed must be a whole number between 0 and 4294967295.")
    return float(p_ns), float(p_ew), int(seed) if seed is not _SEED_UNSET else None


def _valid_q(table):
    return table.shape == (5, 5, 2, 2) and np.isfinite(table).all()


def _ensure_model():
    """Load a verified local training cache, otherwise the supplied model."""
    global _agent, _metadata
    with _model_lock:
        if _agent is not None:
            return
        table = None
        metadata = None
        try:
            metadata = json.loads((DATA / "training.json").read_text(encoding="utf-8"))
            cached = np.load(DATA / "q_table.npy", allow_pickle=False)
            digest = hashlib.sha256(cached.tobytes()).hexdigest()
            if (metadata.get("source_sha256") == SOURCE_SHA256
                    and metadata.get("q_sha256") == digest
                    and len(metadata.get("returns", [])) == _original.EPISODES
                    and _valid_q(cached)):
                table = cached
        except (OSError, ValueError, TypeError, KeyError):
            pass
        if table is None:
            supplied = ORIGINAL / "q_table.npy"
            if not supplied.exists():
                raise RuntimeError("No Q-table found. Run python -c \"import engine; engine.train_model()\" first.")
            table = np.load(supplied, allow_pickle=False)
            if not _valid_q(table):
                raise ValueError("The supplied Q-table must contain 100 finite values with shape (5,5,2,2).")
            metadata = {
                "source": "supplied", "label": "Supplied Q-table; training provenance unavailable",
                "source_sha256": SOURCE_SHA256,
                "q_sha256": hashlib.sha256(table.tobytes()).hexdigest(),
                "returns": [], "episodes": None, "trained_at": None,
                "notes": "The supplied table is used as-is. Its training history is not known or reconstructed.",
            }
        loaded = _original.QAgent()
        loaded.Q = table.copy()
        _agent, _metadata = loaded, metadata


def _model_snapshot():
    _ensure_model()
    with _model_lock:
        return _agent.Q.copy(), copy.deepcopy(_metadata)


def _trace(table, adaptive, p_ns, p_ew, seed):
    env = _original.Intersection(seed=seed, p_ns=p_ns, p_ew=p_ew)
    state = env.reset()
    frames = []
    done = False
    while not done:
        before = list(env.q)
        phase_before = env.phase
        timer_before = env.t_in_phase
        q_values = table[state].tolist()
        action = int(np.argmax(table[state])) if adaptive else _original.fixed_policy(state, env)
        # A separate generator observes the same two draws without advancing the
        # environment RNG.  Intersection.step remains the sole transition logic.
        observer = np.random.default_rng()
        observer.bit_generator.state = copy.deepcopy(env.rng.bit_generator.state)
        arrivals = [int(observer.random() < probability) for probability in (p_ns, p_ew)]
        next_state, reward, done = env.step(action)
        switched = phase_before != env.phase
        frames.append({
            "t": int(env.t), "phase": int(env.phase), "q_ns": int(env.q[0]),
            "q_ew": int(env.q[1]), "t_in_phase": int(env.t_in_phase),
            "state": list(state), "next_state": list(next_state),
            "action": int(action), "switched": bool(switched), "reward": int(reward),
            "q_values": q_values, "arrivals": arrivals,
            "departures": int(min(before[env.phase], _original.DISCHARGE)),
            "queues_before": before, "phase_before": int(phase_before),
            "timer_before": int(timer_before),
            "switch_blocked": bool(action == 1 and not switched),
        })
        state = next_state
    return frames


def _summary(frames):
    queues = [frame["q_ns"] + frame["q_ew"] for frame in frames]
    return {
        "avg_queue": float(np.mean(queues)), "max_queue": int(max(queues)),
        "return": int(sum(frame["reward"] for frame in frames)),
        "switches": int(sum(frame["switched"] for frame in frames)),
        "arrivals": int(sum(sum(frame["arrivals"]) for frame in frames)),
        "departures": int(sum(frame["departures"] for frame in frames)),
    }


def _gain(fixed, adaptive):
    baseline = fixed["avg_queue"]
    return (baseline - adaptive["avg_queue"]) / baseline * 100 if baseline else None


def simulate(p_ns=_original.P_NS, p_ew=_original.P_EW, seed=42):
    """Return paired 200-step traces from the real original environment."""
    p_ns, p_ew, seed = _validate_inputs(p_ns, p_ew, seed)
    table, metadata = _model_snapshot()
    fixed = _trace(table, False, p_ns, p_ew, seed)
    adaptive = _trace(table, True, p_ns, p_ew, seed)
    fixed_summary, adaptive_summary = _summary(fixed), _summary(adaptive)
    return {
        "seed": seed, "p_ns": p_ns, "p_ew": p_ew, "steps": _original.STEPS,
        "fixed": fixed, "adaptive": adaptive,
        "summary": {"fixed": fixed_summary, "adaptive": adaptive_summary,
                    "improvement_pct": _gain(fixed_summary, adaptive_summary)},
        "model_id": metadata["q_sha256"],
        "note": "Identical seeded arrivals; both controllers use original Intersection.step().",
    }


def evaluate_scenarios(p_ns=_original.P_NS, p_ew=_original.P_EW):
    """Evaluate requested rates over the original 50 seeds; report actual spread."""
    p_ns, p_ew, _ = _validate_inputs(p_ns, p_ew)
    table, metadata = _model_snapshot()
    cache_key = (metadata["q_sha256"], p_ns, p_ew)
    with _model_lock:
        cached = _evaluation_cache.get(cache_key)
        if cached is not None:
            return copy.deepcopy(cached)
    learned = _original.QAgent()
    learned.Q = table
    metrics = {}
    for name, policy in (("fixed", _original.fixed_policy),
                         ("adaptive", _original.greedy_policy(learned))):
        episodes = []
        for seed in range(50000, 50000 + _original.EVAL_EPISODES):
            history = _original.run_episode(policy, seed, p_ns, p_ew)
            queues = [ns + ew for _, ns, ew in history]
            switches = sum(history[i][0] != history[i - 1][0] for i in range(1, len(history)))
            episodes.append({"avg_queue": float(np.mean(queues)), "max_queue": max(queues),
                             "return": -sum(queues) - switches, "switches": switches})
        metrics[name] = {}
        for key in ("avg_queue", "max_queue", "return", "switches"):
            values = [episode[key] for episode in episodes]
            metrics[name][key] = float(np.mean(values))
            metrics[name][key + "_std"] = float(np.std(values, ddof=0))
    improvement = _gain(metrics["fixed"], metrics["adaptive"])
    result = {
        "p_ns": p_ns, "p_ew": p_ew, "episodes": _original.EVAL_EPISODES,
        "seed_start": 50000, "seed_end": 50000 + _original.EVAL_EPISODES - 1,
        **metrics, "improvement_pct": improvement,
        "summary": {**metrics, "improvement_pct": improvement},
        "model_id": metadata["q_sha256"],
        "metric_notes": {
            "std": "Population standard deviation across 50 episode metrics (ddof=0).",
            "max_queue": "Mean of each episode's maximum total queue; not a worst-ever maximum.",
            "return": "Episode reward = negative sum of post-step queue lengths minus executed switches.",
            "improvement_pct": "Percent reduction in mean queue relative to fixed timer; null if baseline is zero.",
            "fairness": "Matched seeds 50000–50049 give both controllers identical arrival streams.",
        },
    }
    with _model_lock:
        # Keep the cache bounded if sliders send many evaluation requests.
        if len(_evaluation_cache) >= 32:
            _evaluation_cache.clear()
        _evaluation_cache[cache_key] = copy.deepcopy(result)
    return result


_FUNCTION_DOCS = {
    "Intersection.__init__": ("state", "Creates a seeded traffic generator and stores the two arrival probabilities."),
    "Intersection.reset": ("state", "Clears both queues, starts North–South green, resets the timer and returns the first state."),
    "Intersection._bin": ("state", "Compresses an exact queue length into one of five bins: 0, 1–2, 3–5, 6–9 or 10+."),
    "Intersection._state": ("state", "Builds (NS queue bin, EW queue bin, phase): 5 × 5 × 2 = 50 states. The phase timer is not included."),
    "Intersection.step": ("step", "Applies a permitted switch, discharges up to two green-side cars, draws arrivals, computes reward and advances time."),
    "QAgent.__init__": ("action", "Allocates the 5 × 5 × 2 × 2 Q-table and a reproducible exploration generator."),
    "QAgent.act": ("action", "Epsilon-greedy choice: explore randomly with probability epsilon, otherwise pick the highest Q-value. A tie selects keep."),
    "QAgent.update": ("update", "Moves Q(s,a) toward reward + gamma × max Q(next_state), with learning rate alpha. This original code also bootstraps on the final step."),
    "QAgent.save": ("save", "Persists the learned Q-table to a NumPy .npy file."),
    "QAgent.load": ("save", "Constructs an agent and restores its Q-values from a saved NumPy table."),
    "fixed_policy": ("action", "Requests a phase switch when the phase timer reaches 10 steps, regardless of queue lengths."),
    "greedy_policy": ("action", "Wraps a trained agent in a deterministic policy that always selects argmax Q for the observed state."),
    "run_episode": ("evaluate", "Runs one 200-step episode and records the phase and both post-step queues."),
    "evaluate": ("evaluate", "Evaluates a policy over 50 matched seeds and averages queue, peak queue, reward and executed switches."),
    "train": ("train", "Runs 2,000 episodes with seeds 1000–2999. Epsilon falls from 1.0 to 0.05 over the first 80% of training."),
    "print_results": ("evaluate", "Prints the fixed versus learned evaluation and the relative reduction in average queue."),
    "print_policy": ("action", "Prints keep/switch decisions in two 5 × 5 grids, one for each signal phase."),
    "print_qvalues": ("action", "Prints selected states with their two learned action values; higher values are preferred."),
    "print_demo": ("evaluate", "Traces a short seeded greedy episode with state, selected action, Q-values and reward."),
    "main": ("train", "Orchestrates training, saving, paired evaluation, explanatory console output and a results graph."),
    "draw": ("visualization", "The original Streamlit renderer displays both queue histories and a cumulative queue chart for the selected step."),
}


def _sources():
    sources, all_functions = [], []
    for filename in ("traffic_rl.py", "app.py"):
        text = (ORIGINAL / filename).read_text(encoding="utf-8")
        parsed = ast.parse(text)
        functions = []

        def visit(node, parents=()):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualified = ".".join((*parents, node.name))
                workflow, description = _FUNCTION_DOCS.get(qualified, ("step", ast.get_docstring(node) or "Project helper."))
                start = min([node.lineno] + [decorator.lineno for decorator in node.decorator_list])
                functions.append({
                    "id": f"{filename}:{qualified}", "name": node.name,
                    "qualified_name": qualified, "file": filename,
                    "start_line": start, "end_line": node.end_lineno,
                    "workflow": workflow, "description": description,
                })
                parents = (*parents, node.name)
            elif isinstance(node, ast.ClassDef):
                parents = (*parents, node.name)
            for child in ast.iter_child_nodes(node):
                visit(child, parents)

        visit(parsed)
        functions.sort(key=lambda fn: fn["start_line"])
        line_map = {}
        for number, line in enumerate(text.splitlines(), 1):
            fn = next((entry for entry in functions if entry["start_line"] <= number <= entry["end_line"]), None)
            workflow = fn["workflow"] if fn else ("visualization" if filename == "app.py" else "state")
            stripped = line.strip()
            if fn and fn["qualified_name"] == "Intersection.step":
                if "reward" in stripped:
                    workflow = "reward"
                elif "action ==" in stripped or "self.phase," in stripped:
                    workflow = "action"
                elif "_state()" in stripped:
                    workflow = "state"
            elif fn and fn["qualified_name"] == "train":
                if "agent.act" in stripped:
                    workflow = "action"
                elif "env.step" in stripped:
                    workflow = "step"
                elif "agent.update" in stripped:
                    workflow = "update"
                elif "env.reset" in stripped:
                    workflow = "state"
            line_map[str(number)] = {"workflow": workflow, "function_id": fn["id"] if fn else None}
        sources.append({"name": filename, "text": text, "functions": functions, "line_map": line_map})
        all_functions.extend(functions)
    return sources, all_functions


def bootstrap():
    """Everything required to explain, inspect and visualize the original model."""
    table, metadata = _model_snapshot()
    sources, functions = _sources()
    return {
        "config": _config(), "qtable": table.tolist(),
        "model": {key: value for key, value in metadata.items() if key != "returns"},
        "training": {"source": metadata["source"], "episodes": metadata.get("episodes"),
                     "returns": metadata.get("returns", []),
                     "moving_average_window": 50, "trained_at": metadata.get("trained_at")},
        "sources": sources, "functions": functions,
        "comparison": evaluate_scenarios(),
        "scenarios": [
            {"id": "original", "name": "Original imbalance", "p_ns": 0.4, "p_ew": 0.2,
             "description": "The distribution used by the original training loop."},
            {"id": "balanced", "name": "Balanced traffic", "p_ns": 0.4, "p_ew": 0.4,
             "description": "Equal demand tests both approaches under a changed arrival distribution."},
            {"id": "reverse", "name": "Demand reversal", "p_ns": 0.2, "p_ew": 0.7,
             "description": "More East–West traffic: an out-of-distribution stress test."},
            {"id": "rush", "name": "Rush hour", "p_ns": 0.85, "p_ew": 0.65,
             "description": "Heavy traffic exposes limitations of the small training environment."},
        ],
        "caveats": [
            "The model has two aggregate queues. Vehicles in the scene illustrate queue counts; there are no per-car positions, turns, collisions or real road geometry in the Python model.",
            "Arrivals are independent Bernoulli draws: at most one new vehicle per direction per abstract step. A step is not calibrated to seconds.",
            "The environment discharges vehicles before adding arrivals. New arrivals cannot leave until a later step.",
            "The phase timer affects whether switching is allowed but is absent from the state. The 50-state representation therefore omits information that affects transitions.",
            "A switch request is ignored until MIN_GREEN = 3. Only an executed switch receives the extra -1 reward penalty.",
            "The original model has no amber/yellow or all-red clearance interval, pedestrian phase, vehicle sensor, emissions model or physical safety validation.",
            "The original Q update bootstraps from the next state even at the final step of the 200-step episode. This behavior is preserved for code parity.",
            "The agent is trained at NS = 0.4, EW = 0.2. Other rates test generalization; improvement is measured and is not guaranteed.",
            "Evaluation shows simulated queue statistics over 50 matched seeds, not real-world travel time savings. The peak-queue metric is the mean of episode maxima.",
        ],
        "workflow": [
            {"id": "state", "title": "Observe state", "detail": "Bin both queues and identify the green phase."},
            {"id": "action", "title": "Choose action", "detail": "Keep or request a switch; evaluation uses greedy Q-values."},
            {"id": "step", "title": "Move traffic", "detail": "Respect minimum green, discharge, then add seeded arrivals."},
            {"id": "reward", "title": "Measure reward", "detail": "−(NS queue + EW queue) − executed switch penalty."},
            {"id": "update", "title": "Update Q", "detail": "Training only: Q ← Q + α[r + γ max Q(s′) − Q]."},
            {"id": "train", "title": "Train episodes", "detail": "Repeat 2,000 episodes while exploration decays."},
            {"id": "evaluate", "title": "Compare fairly", "detail": "Run fixed and learned policies over identical seeds."},
            {"id": "save", "title": "Persist model", "detail": "Save the Q-table and actual training metadata."},
            {"id": "visualization", "title": "Render output", "detail": "Animate the real Python trace and explain its values."},
        ],
    }


def train_model():
    """Run the unmodified train() once per request, then atomically publish it.

    Existing simulations keep their table snapshot while training runs. Concurrent
    training requests are serialized and readers never receive a partial model.
    """
    global _agent, _metadata
    with _training_lock:
        trained, returns = _original.train()
        metadata = {
            "source": "reproduced_original_training",
            "label": "Reproduced from the original train() function",
            "source_sha256": SOURCE_SHA256,
            "q_sha256": hashlib.sha256(trained.Q.tobytes()).hexdigest(),
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "episodes": _original.EPISODES, "returns": [int(value) for value in returns],
            "training_seed_start": 1000, "training_seed_end": 1000 + _original.EPISODES - 1,
            "agent_rng_seed": 0,
            "notes": "Original hyperparameters and terminal-step bootstrap preserved. Training returns are recorded from this run.",
        }
        DATA.mkdir(parents=True, exist_ok=True)
        table_temp = DATA / "q_table.tmp.npy"
        metadata_temp = DATA / "training.tmp.json"
        np.save(table_temp, trained.Q, allow_pickle=False)
        metadata_temp.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        os.replace(table_temp, DATA / "q_table.npy")
        os.replace(metadata_temp, DATA / "training.json")
        with _model_lock:
            _agent, _metadata = trained, metadata
            _evaluation_cache.clear()
    return bootstrap()
