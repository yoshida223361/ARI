"""Verify the static report boundary using the bundled studies."""

import json
import unittest
from html.parser import HTMLParser
from pathlib import Path

from ari.evidence import analyze
from ari.report import render

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def record(example="sensors", inputs="sensors.csv"):
    study = json.loads((EXAMPLES / f"{example}.json").read_text(encoding="utf-8"))
    return {
        "id": "dcaafbe112233445",
        "parent": None,
        "study": study,
        "evidence": analyze(study["design"], (EXAMPLES / inputs).read_bytes()),
        "plan": {"prediction": "Gain", "risk": "Selection", "check": "Audit"},
        "routes": {
            role: {"name": f"demo-{role}", "model": "fixture", "kind": "scripted"}
            for role in ("planner", "methods", "reproducibility", "editor")
        },
        "reviews": {
            "methods": {
                "decision": "rework",
                "critique": "Review",
                "citations": ["E2"],
            },
            "reproducibility": {
                "decision": "limited",
                "critique": "Repeat",
                "citations": ["E1"],
            },
        },
        "decision": "rework",
        "synthesis": {
            "summary": "Keep under review.",
            "limitation": "Small sample.",
            "next_question": "Does this transfer?",
            "citations": ["E1", "E2"],
        },
    }


class Parsed(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.ids = []
        self.links = []
        self.tags = set()
        self.attributes = set()
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        for name, value in attrs:
            self.attributes.add(name)
            if name == "id":
                self.ids.append(value)
            if name == "href":
                self.links.append(value)


class ReportTests(unittest.TestCase):
    def test_complete_local_document_is_reproducible(self):
        data = record()
        text = render(data)
        self.assertEqual(text, render(json.loads(json.dumps(data, sort_keys=True))))
        for label in (
            "Mixed",
            "Against",
            "Rework",
            "Limited",
            "±0.2 °C",
            "95%",
            "Exploratory",
            "Synthetic data",
            "No LLM calls",
            "demo-editor",
        ):
            self.assertIn(label, text)
        doc = Parsed(text)
        self.assertEqual(len(doc.ids), len(set(doc.ids)))
        self.assertIn("evidence-4", doc.ids)
        self.assertEqual(doc.links.count("#evidence-2"), 2)
        self.assertTrue(set(doc.links) <= {"#" + key for key in doc.ids})
        self.assertIn("default-src 'none'", text)
        self.assertNotIn("src", doc.attributes)

    def test_synthesis_preserves_attribution_and_lineage(self):
        data = record("ecology", "observations.json")
        data["routes"]["methods"]["kind"] = "local"
        data["parent"] = {
            "id": "00bc" * 4,
            "seal": "54de" * 16,
            "next_question": "What about parks?",
        }
        text = render(data)
        for value in data["parent"].values():
            self.assertIn(value, text)
        for cell in data["evidence"]["cells"]:
            self.assertIn(cell["source"], text)
            self.assertIn(cell["summary"], text)
            self.assertIn(cell["stance"].capitalize(), text)
        self.assertIn("Partly scripted", text)
        self.assertNotIn("No LLM calls", text)
        self.assertNotIn("figure", Parsed(text).tags)

    def test_imported_estimates_keep_the_reported_interval_definition(self):
        data = record()
        design = data["study"]["design"]
        del design["direction"]
        design.update(kind="estimates", method="90% intervals", provenance="A & B")
        data["evidence"]["method"] = "90% intervals from A & B"
        text = render(data)
        self.assertIn("figure", Parsed(text).tags)
        for expected in (
            "Imported estimates",
            "reported interval",
            "12 observations",
            "90% intervals from A &amp; B",
            "did not recompute",
        ):
            self.assertIn(expected, text)
        for misleading in ("95% bootstrap", "12 pairs", "original scale"):
            self.assertNotIn(misleading, text)

    def test_lineage_distinguishes_reuse_and_a_blocked_follow_up(self):
        data = record()
        parent = {
            "id": "00bc" * 4,
            "seal": "54de" * 16,
            "next_question": "New observations?",
            "same_input": False,
        }
        data["parent"] = parent
        text = render(data)
        self.assertNotIn("Same input.", text)
        self.assertNotIn("Follow-up blocked.", text)
        self.assertIn("cannot establish independent replication", text)
        parent["same_input"] = True
        data["decision"] = data["reviews"]["methods"]["decision"] = "invalid"
        text = render(data)
        self.assertIn("identical input bytes", text)
        self.assertIn("Follow-up blocked.", text)
        self.assertIn("cannot serve as a parent", text)

    def test_live_planner_can_supply_the_hypothesis(self):
        data = record()
        data["study"]["synthetic"] = False
        for route in data["routes"].values():
            route["kind"] = "local"
        for key in ("hypothesis", "rival", "falsifier"):
            data["plan"][key] = data["study"].pop(key)
        text = render(data)
        self.assertIn(data["plan"]["rival"], text)
        self.assertNotIn("Scripted demo", text)
        self.assertNotIn("Synthetic data", text)

    def test_untrusted_content_is_inert_and_private_fields_are_omitted(self):
        data = record()
        example = '"><script>bad()</script><img onerror="bad()">'
        data["study"]["title"] = example
        data["evidence"]["cells"][0]["stratum"] = example
        data["routes"]["planner"].update(name=example, token="private-marker")
        data["reviews"]["methods"]["critique"] = example
        data["synthesis"]["summary"] = example
        data["input"] = "private-marker"
        text = render(data)
        doc = Parsed(text)
        self.assertFalse({"script", "img"} & doc.tags)
        self.assertNotIn("onerror", doc.attributes)
        self.assertGreaterEqual(text.count("&lt;script&gt;"), 5)
        self.assertNotIn("private-marker", text)

    def test_zero_width_and_extreme_intervals_use_finite_positions(self):
        data = record()
        data["study"]["design"]["threshold"] = 0
        for width in (0.0, 1e308):
            for cell in data["evidence"]["cells"]:
                cell.update(estimate=0, low=-width, high=width)
            self.assertIn("--zero:50.000000%", render(data))
        data["evidence"]["cells"][0]["high"] = float("nan")
        with self.assertRaises(ValueError):
            render(data)
