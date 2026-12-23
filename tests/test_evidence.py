"""Evidence gates exercised without models, keys, or network access."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from ari.evidence import analyze, validate_design

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
PLAN = {
    "kind": "paired",
    "candidate": "new",
    "baselines": ["old"],
    "strata": ["A"],
    "direction": "higher",
    "threshold": 0.2,
    "unit": "m",
}
DOSSIER = {"kind": "synthesis", "sources": ["park", "courtyard", "greenway"]}


def panel(candidate, baseline, n=5):
    header = "id,stratum,new,old\n"
    rows = "".join(f"unit-{i},A,{candidate},{baseline}\n" for i in range(n))
    return (header + rows).encode()


class PairedTests(unittest.TestCase):
    def test_all_comparisons_survive_a_favorable_baseline(self):
        design = {
            **PLAN,
            "candidate": "adaptive",
            "baselines": ["raw", "offset"],
            "strata": ["batch_a", "batch_b"],
            "direction": "lower",
            "unit": "°C",
        }
        data = (EXAMPLES / "sensors.csv").read_bytes()
        result = analyze(design, data)
        self.assertEqual(result["finding"], "mixed")
        cells = result["cells"]
        self.assertEqual([c["id"] for c in cells], ["E1", "E2", "E3", "E4"])
        self.assertEqual([c["outcome"] for c in cells], ["supported"] * 3 + ["against"])
        self.assertEqual(cells[-1]["stratum"], "batch_b")
        self.assertEqual(cells[-1]["baseline"], "offset")
        self.assertAlmostEqual(cells[-1]["estimate"], -5.08 / 12)
        self.assertLess(cells[-1]["high"], -0.2)
        header, *rows = data.splitlines()
        reordered = b"\r\n".join([header, *reversed(rows)])
        self.assertEqual(result, analyze(design, reordered))

    def test_higher_direction_and_interval(self):
        design = {
            **PLAN,
            "candidate": "coated",
            "baselines": ["untreated"],
            "strata": ["dry", "humid"],
            "threshold": 2,
            "unit": "MPa",
        }
        result = analyze(design, (EXAMPLES / "materials.csv").read_bytes())
        self.assertEqual(result["finding"], "supported")
        dry, humid = result["cells"]
        self.assertAlmostEqual(dry["estimate"], 4.225)
        self.assertAlmostEqual(humid["estimate"], 43.9 / 12)
        for cell in (dry, humid):
            self.assertEqual(cell["n"], 12)
            self.assertGreater(cell["low"], 2)
            self.assertLess(cell["low"], cell["estimate"])
            self.assertLess(cell["estimate"], cell["high"])

    def test_margin_is_strict_and_symmetric(self):
        for new, expected in [
            (0.7, "against"),
            (0.8, "inconclusive"),
            (1.0, "inconclusive"),
            (1.2, "inconclusive"),
            (1.20000000000001, "inconclusive"),
            (1.3, "supported"),
        ]:
            with self.subTest(new=new):
                result = analyze(PLAN, panel(new, 1))
                self.assertEqual(result["finding"], expected)
                self.assertNotIn("unit-", json.dumps(result))

    def test_uncertainty_blocks_a_favorable_average(self):
        data = panel(1, 0).replace(b"unit-0,A,1,0", b"unit-0,A,-2,0")
        result = analyze(PLAN, data)
        self.assertGreater(result["cells"][0]["estimate"], PLAN["threshold"])
        self.assertEqual(result["finding"], "inconclusive")

    def test_incomplete_or_duplicate_observations_fail(self):
        valid = panel(1, 0)
        for data in [
            b"",
            panel(1, 0, 4),
            valid.replace(b"new,old", b"old,new"),
            valid.replace(b"new,old", b"new,new"),
            valid.replace(b"unit-0", b"unit-1"),
            valid.replace(b"unit-0", b""),
            valid.replace(b"unit-0,A", b"unit-0,B"),
            valid + b"unit-6,A,1\n",
            valid + b"unit-6,A,1,0,9\n",
            valid + b'unit-6,A,1,"0\n',
        ]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                analyze(PLAN, data)
        with self.assertRaises(ValueError):
            analyze({**PLAN, "strata": ["A", "B"]}, valid)

    def test_invalid_measurements_fail(self):
        for value in ("", "0_1", "1e999", "1e-999", "NaN", "inf", "-Infinity", " 3"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                analyze(PLAN, panel(1, value))
        with self.assertRaises(ValueError):
            analyze(PLAN, panel("1e308", "-1e308"))

    def test_inconsistent_recalculation_fails_closed(self):
        with (
            patch("ari.evidence.math.fsum", return_value=0),
            self.assertRaisesRegex(ValueError, "inconsistent"),
        ):
            analyze(PLAN, panel(4, 1))

    def test_bad_design_does_not_reach_analysis(self):
        for changes in [
            {"kind": "custom"},
            {"other": True},
            {"direction": "less"},
            {"unit": " "},
            {"candidate": "old"},
            {"candidate": "id"},
            {"baselines": "old"},
            {"baselines": ["old", "old"]},
            {"strata": []},
            {"strata": [None]},
            {"threshold": False},
            {"threshold": float("nan")},
            {"threshold": float("inf")},
            {"threshold": -1},
            {"threshold": 10**400},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_design({**PLAN, **changes})


class ImportedEstimateTests(unittest.TestCase):
    def setUp(self):
        self.design = json.loads((EXAMPLES / "astronomy.json").read_bytes())["design"]
        self.records = json.loads((EXAMPLES / "estimates.json").read_bytes())

    def test_import_preserves_supplied_intervals_and_order(self):
        with patch("ari.evidence._interval", side_effect=AssertionError):
            result = analyze(self.design, json.dumps(self.records[::-1]).encode())
        self.assertIn("90% Welch", result["method"])
        self.assertIn("unverified", result["method"].lower())
        self.assertIn(self.design["provenance"], result["method"])
        self.assertNotIn("95%", result["method"])
        self.assertEqual(result["finding"], "inconclusive")
        self.assertEqual(
            result["cells"],
            [
                {**self.records[0], "id": "E1", "outcome": "supported"},
                {**self.records[1], "id": "E2", "outcome": "inconclusive"},
            ],
        )

    def test_import_uses_symmetric_margin_across_all_comparators(self):
        design = {**self.design, "strata": ["calm"], "baselines": ["fixed", "other"]}
        other = {
            **self.records[0],
            "baseline": "other",
            "n": 1,
            "low": -0.18,
            "estimate": -0.13,
            "high": -0.08,
        }
        for high, finding in [(-0.08, "inconclusive"), (-0.09, "mixed")]:
            rows = [{**other, "high": high}, self.records[0]]
            result = analyze(design, json.dumps(rows).encode())
            self.assertEqual(result["finding"], finding)
            self.assertEqual(result["cells"][1]["baseline"], "other")

    def test_missing_duplicate_or_unplanned_imports_fail(self):
        first, second = self.records
        for records in [
            first,
            [first],
            [first, first],
            [first, second, first],
            [first, {**second, "stratum": "other"}],
            [first, {**second, "baseline": "other"}],
            [first, {**second, "extra": "unknown"}],
        ]:
            with self.subTest(records=records), self.assertRaises(ValueError):
                analyze(self.design, json.dumps(records).encode())
        with self.assertRaises(ValueError):
            analyze(self.design, b'[{"n":1,"n":2},{}]')

    def test_invalid_counts_measurements_and_intervals_fail(self):
        for changes in [
            {"n": True},
            {"n": 0},
            {"n": -1},
            {"n": 2.0},
            {"estimate": False},
            {"estimate": "1"},
            {"estimate": float("nan")},
            {"high": float("inf")},
            {"low": -(10**400)},
            {"low": -1, "high": -2},
        ]:
            rows = [{**self.records[0], **changes}, self.records[1]]
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                analyze(self.design, json.dumps(rows).encode())

    def test_method_and_provenance_are_required_and_direction_is_fixed(self):
        for changes in [
            {"method": " "},
            {"provenance": ""},
            {"provenance": "path/subdir"},
            {"direction": "higher"},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_design({**self.design, **changes})


class SynthesisTests(unittest.TestCase):
    def test_order_comes_from_design_and_stances_never_vote(self):
        cards = json.loads((EXAMPLES / "observations.json").read_bytes())
        result = analyze(DOSSIER, json.dumps(cards[::-1]).encode())
        self.assertEqual([c["source"] for c in result["cells"]], DOSSIER["sources"])
        self.assertEqual(
            [c["stance"] for c in result["cells"]], ["supports", "opposes", "uncertain"]
        )
        self.assertEqual(result["finding"], "descriptive")
        unanimous = [{**card, "stance": "supports"} for card in cards]
        self.assertEqual(
            analyze(DOSSIER, json.dumps(unanimous).encode())["finding"], "descriptive"
        )

    def test_exact_source_coverage_and_shape(self):
        plan = {"kind": "synthesis", "sources": ["s1"]}
        card = {"id": "s1", "summary": "Limited field of view.", "stance": "uncertain"}
        for invalid in [
            card,
            [],
            [card, card],
            [{**card, "id": "s2"}],
            [{**card, "summary": ""}],
            [{**card, "stance": "disproves"}],
            [{**card, "extra": 0}],
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                analyze(plan, json.dumps(invalid).encode())
        with self.assertRaises(ValueError):
            analyze(plan, b'[{"id":"s2","id":"s1","stance":"supports","summary":"x"}]')
        with self.assertRaises(ValueError):
            validate_design({"kind": "synthesis", "sources": ["s1", "s1"]})
