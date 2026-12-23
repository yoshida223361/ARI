import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ari import archive, engine, lab
from bench.operations import EXAMPLES, scheduling


class LabTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "lab"
        self.study = archive.load(EXAMPLES / "sensors.json")
        self.inputs = [EXAMPLES / "sensors.csv", EXAMPLES / "sensors-next.csv"]

    def test_challenge_selection_resume_and_modified_plan(self):
        one = lab.explore(self.study, self.inputs, self.root, rounds=1)
        self.assertEqual(one["stop"], "round_limit")
        full = lab.explore(self.study, self.inputs, self.root)
        self.assertEqual(full["rounds"][0], one["rounds"][0])
        self.assertEqual(full["rounds"][1]["relation"], "derived")
        self.assertEqual(lab.verify_loop(self.root, self.inputs), full["rounds"])
        with self.assertRaises(ValueError):
            lab.verify_loop(self.root, self.inputs[::-1])
        self.assertEqual(full, lab.explore(self.study, self.inputs, self.root))
        decision = self.root / "round-002-plan" / "registration.json"
        record = archive.load(decision)
        self.assertEqual(record["trigger"], "E4")
        self.assertEqual(record["chosen"], "challenge")
        record["chosen"] = "repeat"
        decision.write_text(json.dumps(record), encoding="utf8")
        with self.assertRaises(ValueError):
            lab.verify_loop(self.root, self.inputs)
        with self.assertRaisesRegex(ValueError, "differs"):
            lab.explore(self.study, self.inputs, self.root)

    def test_rejects_unsafe_studies_and_exhausted_budgets(self):
        with self.assertRaises(ValueError):
            lab.explore({**self.study, "synthetic": False}, self.inputs, self.root)
        with self.assertRaises(ValueError):
            lab.explore(self.study, [self.inputs[0]] * 2, self.root)
        for budget in ({"max_cells": 1}, {"max_rows": 5}, {"rounds": 0}):
            with self.assertRaises(ValueError):
                lab.explore(self.study, self.inputs, self.root, **budget)

    def test_model_and_soft_deadline(self):
        team = archive.load(EXAMPLES / "team.json")
        with patch("ari.providers.complete", side_effect=AssertionError):
            result = lab.explore(
                self.study,
                self.inputs,
                self.root,
                team=team,
                allow_models=True,
                max_calls=3,
            )
            self.assertEqual(result["stop"], "call_limit")
        with patch("ari.lab.time.monotonic", side_effect=[0, 61]):
            self.assertEqual(
                lab.explore(
                    self.study,
                    self.inputs,
                    self.root,
                    team=team,
                    allow_models=True,
                    max_calls=4,
                )["stop"],
                "time_limit",
            )

    def test_contradiction_and_reuse(self):
        first = engine.run(self.study, self.inputs[0].read_bytes(), self.root)
        changed = json.loads(json.dumps(first))
        changed["evidence"]["cells"][3]["outcome"] = "supported"
        last = lab.history([first, changed])[-1]
        self.assertEqual(last["conflicting_cells"], ["E4"])
        self.assertTrue(last["duplicate"])
        self.assertTrue(last["revisits_adverse_design"])

    def test_embedded_failure_scenarios(self):
        rows = list(scheduling())
        self.assertEqual(len(rows), 144)
        self.assertFalse(
            any(r["arm"] == "full" and r["action"] == "repeat" for r in rows)
        )
        self.assertTrue(
            any(r["arm"] == "no_history" and r["action"] == "repeat" for r in rows)
        )
