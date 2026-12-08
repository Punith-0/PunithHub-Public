"""Parity tests for the presentation wrapper's consequential numerical behavior."""
import ast
import math
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine


class EngineParityTests(unittest.TestCase):
    def test_traces_match_original_episode_for_both_policies(self):
        table, _ = engine._model_snapshot()
        agent = engine._original.QAgent()
        agent.Q = table
        for p_ns, p_ew, seed in ((.4, .2, 42), (.2, .7, 7), (1, 1, 9), (0, 0, 0)):
            result = engine.simulate(p_ns, p_ew, seed)
            for name, policy in (("fixed", engine._original.fixed_policy),
                                 ("adaptive", engine._original.greedy_policy(agent))):
                expected = engine._original.run_episode(policy, seed, p_ns, p_ew)
                actual = [(f["phase"], f["q_ns"], f["q_ew"]) for f in result[name]]
                self.assertEqual(expected, actual)
                self.assertEqual(len(actual), 200)

    def test_arrivals_paired_conservation_rewards_and_switch_guard(self):
        result = engine.simulate(.85, .65, 817)
        self.assertEqual([f["arrivals"] for f in result["fixed"]],
                         [f["arrivals"] for f in result["adaptive"]])
        for name in ("fixed", "adaptive"):
            previous_total = 0
            for f in result[name]:
                total = f["q_ns"] + f["q_ew"]
                self.assertEqual(total, previous_total - f["departures"] + sum(f["arrivals"]))
                self.assertEqual(f["reward"], -total - int(f["switched"]))
                if f["switched"]:
                    self.assertGreaterEqual(f["timer_before"], 3)
                    self.assertEqual(f["t_in_phase"], 1)
                if f["timer_before"] < 3:
                    self.assertFalse(f["switched"])
                previous_total = total
            self.assertEqual(result["summary"][name]["return"], sum(f["reward"] for f in result[name]))

    def test_evaluation_means_match_original_and_spread_is_real(self):
        table, _ = engine._model_snapshot()
        agent = engine._original.QAgent()
        agent.Q = table
        result = engine.evaluate_scenarios(.4, .2)
        for name, policy in (("fixed", engine._original.fixed_policy),
                             ("adaptive", engine._original.greedy_policy(agent))):
            expected = engine._original.evaluate(policy, .4, .2)
            for key, value in expected.items():
                self.assertAlmostEqual(result[name][key], float(value))
                self.assertGreaterEqual(result[name][key + "_std"], 0)
            averages = []
            for seed in range(50000, 50050):
                h = engine._original.run_episode(policy, seed)
                averages.append(np.mean([ns + ew for _, ns, ew in h]))
            self.assertAlmostEqual(result[name]["avg_queue_std"], float(np.std(averages)))

    def test_empty_traffic_has_no_division_by_zero(self):
        result = engine.simulate(0, 0, 12)
        self.assertIsNone(result["summary"]["improvement_pct"])
        self.assertEqual(result["summary"]["fixed"]["avg_queue"], 0)
        self.assertIsNone(engine.evaluate_scenarios(0, 0)["improvement_pct"])

    def test_source_ranges_and_function_inventory_match_ast(self):
        sources, functions = engine._sources()
        for source in sources:
            original_text = (engine.ORIGINAL / source["name"]).read_text(encoding="utf-8")
            self.assertEqual(original_text, source["text"])
            expected = [node for node in ast.walk(ast.parse(original_text)) if isinstance(node, ast.FunctionDef)]
            self.assertEqual(len(expected), len(source["functions"]))
            for function in source["functions"]:
                self.assertTrue(1 <= function["start_line"] <= function["end_line"] <= len(original_text.splitlines()))
        self.assertTrue(any(f["file"] == "app.py" and f["name"] == "draw" for f in functions))

    def test_inputs_reject_nonfinite_and_invalid_seed(self):
        for value in (-1, 2, math.inf, math.nan, True, "bad", None):
            with self.assertRaises(ValueError):
                engine.simulate(value, .2, 42)
        for seed in (-1, 2 ** 32, 1.5, True, "42", None):
            with self.assertRaises(ValueError):
                engine.simulate(.4, .2, seed)

    def test_simulation_is_reproducible(self):
        self.assertEqual(engine.simulate(.3, .6, 1234), engine.simulate(.3, .6, 1234))


if __name__ == "__main__":
    unittest.main()
