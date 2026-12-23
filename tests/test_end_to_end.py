"""Negative checks on replay metadata, independent of the question bank."""

import unittest

from bench.end_to_end import match, totals


def example():
    return {
        "study": "sample",
        "seed": 41,
        "exit": 0,
        "replay": True,
        "calls": [
            {"role": role, "seed": 41 + i, "input_tokens": 42}
            for i, role in enumerate(
                ("planner", "methods", "reproducibility", "editor")
            )
        ],
    }


class TraceTest(unittest.TestCase):
    def test_missing_or_duplicate_attempts(self):
        for rows in ([], [example(), example()]):
            with self.assertRaisesRegex(ValueError, "trial"):
                match(rows, {("sample",)}, ("study",))

    def test_wrong_seed_or_partial_success(self):
        for field, value in (("seed", 1), ("role", "planner")):
            row = example()
            row["calls"][-1][field] = value
            with self.assertRaises(ValueError):
                match([row], {("sample",)}, ("study",))

    def test_cannot_verify_a_failed_attempt(self):
        with self.assertRaisesRegex(ValueError, "failed|Failed"):
            match([{**example(), "exit": 2}], {("sample",)}, ("study",))

    def test_missing_telemetry_is_not_zero(self):
        row = example()
        row["calls"][-1].pop("input_tokens")
        self.assertIsNone(totals([example(), row])["input_tokens"])
        self.assertEqual(totals([example()])["input_tokens"], 168)
