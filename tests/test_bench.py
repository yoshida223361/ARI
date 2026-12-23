import json
import unittest
from pathlib import Path

from ari.screen import screen
from bench import analysis, improve, runner


class MethodTests(unittest.TestCase):
    def test_sign_and_adjustment(self):
        self.assertEqual(analysis.sign_flip([1, 1, 1, 1]), 0.125)
        self.assertEqual(analysis.sign_flip([0, 0, 0]), 1)
        self.assertEqual(
            analysis.holm({"a": 0.02, "b": 0.01, "c": 1}),
            {"a": 0.04, "b": 0.03, "c": 1},
        )

    def test_missing_not_zero_or_excluded(self):
        bank = {"x": {"valid": False}}
        attempts = [
            {
                "task": "x",
                "seed": 41,
                "answer": None,
                "calls": [{"error": "timeout"}],
                "ms": 25,
            }
        ]
        output = analysis.metrics(attempts, bank)
        self.assertIsNone(output["answered_accuracy"])
        self.assertEqual(output["accuracy"], 0)
        self.assertEqual(output["missing_metrics"]["input_tokens"], 1)
        self.assertIsNone(output["input_tokens"])
        self.assertIsNone(output["rss_mib"])
        self.assertIsNone(analysis.describe([]))

    def test_calls_do_not_receive_the_key(self):
        seen = []

        def model(role, prompt, mode):
            seen.append(prompt)
            return "D" if mode == "plan" else "Y"

        self.assertEqual(screen("observed", "stated", model, "consensus"), "Y")
        self.assertEqual(len(seen), 3)
        self.assertNotIn("voted", seen[-1])

    def test_reconstruct_and_detect_wrong_verdict(self):
        class Fake:
            @staticmethod
            def infer(**kwargs):
                return {"text": "Y"}

        task = {"id": "t", "claim": "A", "context": "B"}
        record = runner.trial(task, 41, "A", Fake())
        analysis.check_ballot(task, record)
        record["answer"] = "N"
        with self.assertRaises(ValueError):
            analysis.check_ballot(task, record)

    def test_reject_incomplete_pairs(self):
        with self.assertRaises(ValueError):
            analysis.contrast(
                {"x": {"valid": True}}, [{"task": "x", "seed": 41, "answer": "Y"}], []
            )

    def test_selection_gate(self):
        selection = json.loads(
            (Path(__file__).parents[1] / "bench/results/selection.json").read_text(
                encoding="utf8"
            )
        )
        dev, validation = selection["dev"], selection["validation"]
        self.assertEqual(improve.decide(dev, validation)[2:], ("hold", "C"))
        self.assertEqual(
            improve.decide(dev, dev)[2:], ("adopt_for_evaluation_only", "consensus")
        )
        dev["C"].update(missing=2, agreement=34)
        self.assertNotIn("tiebreak", improve.decide(dev, validation)[0])
