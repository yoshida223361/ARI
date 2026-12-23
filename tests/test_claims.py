"""Regression tests for the boundary between computed claims and free prose."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from ari import archive, claims, engine, evidence, protocol, report

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def example(study_name="sensors", data_name="sensors.csv"):
    study = archive.load(EXAMPLES / f"{study_name}.json")
    data = (EXAMPLES / data_name).read_bytes()
    return study, evidence.analyze(study["design"], data)


def editor(text):
    return {
        "summary": text,
        "limitation": "The observations are synthetic.",
        "next_question": "Do the effects persist on independent samples?",
        "citations": ["E1", "E2", "E3", "E4"],
    }


class ClaimTests(unittest.TestCase):
    def setUp(self):
        self.study, self.evidence = example()
        self.items = claims.build(self.study, self.evidence)
        self.packet = {"study": self.study, "evidence": self.evidence}

    def test_all_citations_cannot_rescue_a_false_direction(self):
        self.assertEqual(self.evidence["cells"][3]["outcome"], "against")
        for summary in (
            "All four comparisons showed improvement.",
            "Every comparison improved.",
            "E4 showed a smaller improvement.",
            "E1 worsened.",
            "全４比較で改善した。",
            "4つの比較すべてで改善した。",
            "Ｅ４は改善幅が小さい。",
            "E1は悪化した。",
        ):
            with (
                self.subTest(summary=summary),
                self.assertRaisesRegex(ValueError, "direction"),
            ):
                protocol.validate_answer("editor", self.packet, editor(summary))

    def test_correct_direction_and_qualified_summary_pass(self):
        for summary in (
            "E4 showed deterioration.",
            "Not all four comparisons showed improvement.",
            "All comparisons improved except E4.",
            "E1は改善した。E4は悪化した。",
            "すべての比較で改善したとはいえない。",
        ):
            with self.subTest(summary=summary):
                protocol.validate_answer("editor", self.packet, editor(summary))
        _, good = example("materials", "materials.csv")
        claims.check_prose(good, "All comparisons improved.")
        claims.check_prose(good, "全ての比較で改善した。")

    def test_checked_signed_gain_and_scope(self):
        claims.validate(self.study, self.evidence, json.loads(json.dumps(self.items)))
        item = self.items[-1]
        self.assertEqual(item["claim_id"], "C4")
        self.assertEqual(item["evidence_ids"], ["E4"])
        self.assertEqual(item["direction"], "deterioration")
        self.assertEqual(item["outcome"], "against")
        self.assertEqual(item["scope"], "cell")
        self.assertEqual(item["estimate"], self.evidence["cells"][3]["estimate"])
        summary = claims.conclusion(self.study, self.evidence)
        for text in (
            "4 planned",
            "3 cleared",
            "1 fell",
            "E4",
            "-0.423333 °C",
            "deterioration",
        ):
            self.assertIn(text, summary)

    def test_no_silent_claim_edits_or_scope_expansion(self):
        for key, replacement in {
            "claim_id": "C2",
            "evidence_ids": ["E99"],
            "target": "another correction",
            "baseline": "raw",
            "stratum": "batch_a",
            "n": 12.0,
            "estimate": -0.42,
            "unit": "°F",
            "direction": "improvement",
            "low": -0.5,
            "high": 0.4,
            "threshold": True,
            "outcome": "supported",
            "scope": "all",
            "inference": "causal",
            "generated_by": "unknown",
            "limitation": "",
            "additional": "new claim",
        }.items():
            changed = deepcopy(self.items)
            changed[-1][key] = replacement
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "C4"):
                claims.validate(self.study, self.evidence, changed)

    def test_missing_duplicate_or_permuted_claims_fail(self):
        for changed in (
            [],
            self.items[:-1],
            self.items[::-1],
            self.items[:-1] + [self.items[0]],
        ):
            with self.subTest(length=len(changed)), self.assertRaises(ValueError):
                claims.validate(self.study, self.evidence, changed)

    def test_positive_estimate_can_remain_inconclusive(self):
        study, data = example("astronomy", "estimates.json")
        items = claims.build(study, data)
        self.assertEqual(items[1]["direction"], "improvement")
        self.assertEqual(items[1]["outcome"], "inconclusive")
        items[1]["outcome"] = "supported"
        with self.assertRaisesRegex(ValueError, "outcome"):
            claims.validate(study, data, items)

    def test_threshold_equality_and_zero_do_not_imply_support(self):
        study, _ = example("astronomy", "estimates.json")
        study["design"]["strata"] = ["calm"]
        records = [
            {
                "stratum": "calm",
                "baseline": "fixed",
                "low": -0.08,
                "high": 0.08,
                "n": 1,
                "estimate": 0,
            }
        ]
        data = evidence.analyze(study["design"], json.dumps(records).encode())
        items = claims.build(study, data)
        self.assertEqual(
            (items[0]["direction"], items[0]["outcome"]), ("unchanged", "inconclusive")
        )
        self.assertIn("did not clear", claims.conclusion(study, data))
        items[0]["n"] = True
        with self.assertRaises(ValueError):
            claims.validate(study, data, items)

    def test_malformed_evidence_cannot_seed_claims(self):
        for edit in (
            {"estimate": float("inf")},
            {"high": float("nan")},
            {"low": 1, "high": -1},
            {"n": False},
            {"id": "E2"},
            {"baseline": "raw"},
            {"outcome": "supported"},
        ):
            data = deepcopy(self.evidence)
            data["cells"][-1].update(edit)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                claims.build(self.study, data)
        with self.assertRaisesRegex(ValueError, "Aggregate"):
            claims.build(self.study, {**self.evidence, "finding": "supported"})
        with self.assertRaises(ValueError):
            claims.build(
                self.study, {**self.evidence, "cells": self.evidence["cells"][:-1]}
            )

    def test_source_claims_carry_stance_without_causality(self):
        study, data = example("ecology", "observations.json")
        items = claims.build(study, data)
        self.assertEqual(
            [s["stance"] for s in items], ["supports", "opposes", "uncertain"]
        )
        self.assertEqual({s["outcome"] for s in items}, {"descriptive"})
        self.assertIn("No effect was estimated", claims.conclusion(study, data))
        for key, value in (
            ("inference", "causal"),
            ("summary", "Changed"),
            ("stance", "supports"),
        ):
            changed = deepcopy(items)
            changed[1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                claims.validate(study, data, changed)


class ClaimIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.study = archive.load(EXAMPLES / "sensors.json")
        self.data = (EXAMPLES / "sensors.csv").read_bytes()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "run"

    def test_claims_rebuilt_for_replay_and_checked_for_display(self):
        record = engine.run(self.study, self.data, self.root)
        self.assertEqual(record, engine.verify(self.root, self.data))
        self.assertEqual(record["theory_source"], "study")
        self.assertEqual(record["narrative_status"], "unverified")
        self.assertIn("Unverified editorial interpretation", report.render(record))
        changed = deepcopy(record)
        changed["claims"][-1]["unit"] = "°F"
        with self.assertRaises(ValueError):
            report.render(changed)
        changed = deepcopy(record)
        changed["conclusion"] = "Everything improved."
        with self.assertRaises(ValueError):
            report.render(changed)

    def test_bad_editor_response_can_be_resumed_without_rerunning_peers(self):
        team = archive.load(EXAMPLES / "team.json")
        calls = []

        def respond(config, prompt):
            role = prompt.split()[3]
            calls.append(role)
            if role == "planner":
                answer = {"prediction": "Gain", "risk": "Selection", "check": "Repeat"}
            elif role in protocol.REVIEWERS:
                answer = {
                    "decision": "limited",
                    "critique": "Small sample",
                    "citations": ["E4"],
                }
            elif calls.count("editor") == 1:
                answer = editor("All four comparisons showed improvement.")
            else:
                # This arbitrary number cannot be semantically validated.
                answer = editor("Estimate reported as 999 degrees.")
            return json.dumps(answer)

        def execute():
            return engine.run(
                self.study, self.data, self.root, team=team, allow_models=True
            )

        with patch("ari.providers.complete", side_effect=respond):
            with self.assertRaisesRegex(ValueError, "direction"):
                execute()
            self.assertEqual(archive.phase(self.root), "reviews")
            self.assertFalse((self.root / "editor.json").exists())
            saved = execute()
        self.assertCountEqual(calls, [*protocol.ROLES, "editor"])
        page = report.render(saved)
        self.assertNotIn("999", saved["conclusion"])
        self.assertIn("999", page.split("Unverified editorial interpretation")[1])
        self.assertIn("-0.423333 °C", saved["conclusion"])
        self.assertEqual(engine.verify(self.root, self.data), saved)
