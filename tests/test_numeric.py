"""Offline integrity and oracle checks for the numeric challenge."""

import hashlib
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from ari import protocol
from bench import numeric

BENCH = Path(__file__).resolve().parents[1] / "bench"


def rows(rel):
    return [
        json.loads(line)
        for line in (BENCH / rel).read_text(encoding="utf8").splitlines()
    ]


class NumericChallengeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = rows("raw/mutations.jsonl")
        cls.bank = rows("tasks/numeric.jsonl")
        cls.summary = json.loads((BENCH / "results/numeric.json").read_bytes())

    def test_exactly_one_fault_and_control_per_grid_and_family(self):
        pairs = Counter((r["grid"], r["family"], r["valid"]) for r in self.raw)
        self.assertEqual(len(pairs), 1440)
        self.assertEqual(set(pairs.values()), {1})
        for index in range(numeric.GRID_COUNT):
            packet, _ = numeric.packet_for(index)
            threshold = packet["study"]["design"]["threshold"]
            cells = packet["evidence"]["cells"]
            self.assertLess(cells[(3 - index) % 4]["high"], -threshold)
            self.assertLess(cells[(1 - index) % 4]["low"], threshold)
            self.assertGreater(cells[(1 - index) % 4]["high"], threshold)
            self.assertEqual(sum(c["low"] > threshold for c in cells), 2)

    def test_each_task_matches_its_exact_submission(self):
        bank_counts = Counter((t["domain"], t["trap"], t["valid"]) for t in self.bank)
        self.assertEqual(len(bank_counts), 120)
        self.assertEqual(set(bank_counts.values()), {1})
        by_id = {r["id"]: r for r in self.raw}
        for item in self.bank:
            r = by_id[item["id"]]
            packet, _ = numeric.packet_for(r["grid"])
            self.assertEqual(item, numeric.ballot(r, packet))

    def test_recompute_summary_and_reject_misaligned_keys(self):
        self.assertEqual(numeric.summarize(self.raw, self.bank), self.summary)
        with self.assertRaises(ValueError):
            numeric.summarize(self.raw[:-1], self.bank)
        altered = [{**self.bank[0], "valid": not self.bank[0]["valid"]}, *self.bank[1:]]
        with self.assertRaises(ValueError):
            numeric.summarize(self.raw, altered)

    def test_replay_local_gates_and_check_table_fingerprints(self):
        packets = [numeric.packet_for(i)[0] for i in range(numeric.GRID_COUNT)]
        for row in self.raw:
            i = row["grid"]
            packet = packets[i]
            table, answer = numeric.proposal(i, packet, row["family"], row["valid"])
            self.assertEqual(
                row["table_sha256"], hashlib.sha256(protocol.encode(table)).hexdigest()
            )
            self.assertEqual(row["summary"], answer["summary"])
            self.assertEqual(row["citations"], answer["citations"])
            expected = row["accepted"]
            scores = numeric.score_current(packet, table, answer)
            for k, result in scores.items():
                self.assertIs(expected[k], result)
            self.assertIs(expected["no_prose"], expected["D"] and expected["G"])

    def test_citation_and_table_omissions_are_distinct(self):
        packet, _ = numeric.packet_for(0)
        table, answer = numeric.proposal(0, packet, "omit_adverse", False)
        self.assertEqual(len(table), 3)
        self.assertIn("E4", answer["citations"])
        scores = numeric.score_current(packet, table, answer)
        self.assertTrue(scores["editor"])
        self.assertFalse(scores["G"])
        table, answer = numeric.proposal(0, packet, "citation_loss", False)
        self.assertEqual(len(table), 4)
        self.assertNotIn("E4", answer["citations"])
        scores = numeric.score_current(packet, table, answer)
        self.assertFalse(scores["editor"])
        self.assertTrue(scores["G"])

    def test_untrusted_baseline_never_starts_python(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("bench.numeric.subprocess.run") as call,
        ):
            root = Path(tmp)
            (root / "ari").mkdir()
            for module in numeric.MODULES:
                (root / "ari" / f"{module}.py").write_bytes(b"# wrong source")
            with self.assertRaisesRegex(ValueError, "validator source"):
                numeric.score_original(root, [])
            call.assert_not_called()
