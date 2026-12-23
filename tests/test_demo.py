"""Validate the shipped offline fixture against real local, scripted runs."""

import json
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from ari import claims, protocol
from demo import prepare

DEMO = Path(__file__).resolve().parents[1] / "demo"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.files = []
        self.ids = set()
        self.studies = []
        self.feed((DEMO / "index.html").read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "option":
            self.studies.append(fields["value"])
        if "id" in fields:
            self.ids.add(fields["id"])
        if tag == "script" or fields.get("rel") == "stylesheet":
            self.files.append(fields.get("src") or fields["href"])


class ReplayTests(unittest.TestCase):
    saved: bytes
    records: dict
    data: dict

    @classmethod
    def setUpClass(cls):
        cls.saved = (DEMO / "records.js").read_bytes()
        cls.data = json.loads(
            cls.saved.removeprefix(b"window.ARI_REPLAY = ").removesuffix(b";\n")
        )
        cls.records = cls.data["records"]

    def test_shipped_run_replays_without_models(self):
        from demo import metrics

        self.assertEqual((DEMO / "results.js").read_bytes(), metrics.javascript())
        with patch("ari.providers.complete", side_effect=AssertionError):
            self.assertEqual(
                self.saved,
                prepare.javascript(),
                "Run python -m demo.prepare to refresh the fixture",
            )
        for record in self.records.values():
            self.assertTrue(record["study"]["synthetic"])
            self.assertEqual(
                {r["kind"] for r in record["routes"].values()}, {"scripted"}
            )
            claims.validate(record["study"], record["evidence"], record["claims"])

    def test_held_out_scores_match_fully_answered_final_conditions(self):
        from demo import metrics

        saved = (DEMO / "results.js").read_bytes()
        models = json.loads(
            saved.removeprefix(b"window.ARI_RESULTS = ").removesuffix(b";\n")
        )["models"]
        summary = json.loads((metrics.RESULTS / "summary.json").read_bytes())
        final = summary["final"]
        for row, key in zip(models["rows"], ("qwen", "smol"), strict=True):
            for arm in ("A", "C"):
                self.assertEqual(row[arm], final[key][arm]["correct"])
                self.assertEqual(models["total"], final[key][arm]["answered"])

        final["smol"]["C"]["answered"] -= 1
        with self.assertRaisesRegex(ValueError, "held-out conditions"):
            metrics.model_comparison(final)

    def test_offline_assets_and_case_selector(self):
        page = Page()
        self.assertCountEqual(page.studies, self.records)
        self.assertEqual(
            page.files, ["style.css", "records.js", "results.js", "replay.js"]
        )
        self.assertTrue(all((DEMO / asset).is_file() for asset in page.files))
        self.assertTrue(
            {"study", "guide", "plot", "trace", "process", "benchmark", "improvement"}
            <= page.ids
        )

    def test_displayed_measurements_explain_both_directions(self):
        for key in ("sensors", "next", "materials"):
            record = self.records[key]
            design = record["study"]["design"]
            sign = 1 if design["direction"] == "higher" else -1
            for cell in record["evidence"]["cells"]:
                rows = [r for r in record["rows"] if r["stratum"] == cell["stratum"]]
                differences = [
                    sign * (float(r[design["candidate"]]) - float(r[cell["baseline"]]))
                    for r in rows
                ]
                self.assertEqual(len(rows), cell["n"])
                self.assertAlmostEqual(sum(differences) / len(rows), cell["estimate"])
        self.assertEqual(
            self.records["next"]["parent"]["seal"], self.records["sensors"]["seal"]
        )

    def test_injected_summary_is_separate_from_the_study(self):
        example = self.records["sensors"]
        injected = self.data["injection"]
        self.assertNotEqual(injected["summary"], example["synthesis"]["summary"])
        self.assertEqual(injected["citations"], ["E1", "E2", "E3", "E4"])
        self.assertEqual(example["claims"][3]["direction"], "deterioration")
        answer = {**example["synthesis"], "summary": injected["summary"]}
        with self.assertRaisesRegex(ValueError, "direction"):
            protocol.validate_answer("editor", example, answer)
