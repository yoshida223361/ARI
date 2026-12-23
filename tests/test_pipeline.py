"""End-to-end tests with synthetic measurements and no hosted API access."""

import io
import json
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from ari import archive, cli, engine, protocol

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ALL_IDS = ["E1", "E2", "E3", "E4"]
ANSWERS = {
    "planner": {"prediction": "Gain", "risk": "Drift", "check": "Repeat"},
    "methods": {"decision": "rework", "critique": "cluster-check", "citations": ["E4"]},
    "reproducibility": {
        "decision": "limited",
        "critique": "source-check",
        "citations": ["E2"],
    },
    "editor": {
        "summary": "Contradictory results.",
        "limitation": "One test.",
        "next_question": "Repeat?",
        "citations": ALL_IDS,
    },
}


def identify(prompt: str) -> str:
    return prompt.split()[3]


class RunTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.base / "first"
        self.study = archive.load(EXAMPLES / "sensors.json")
        self.data = (EXAMPLES / "sensors.csv").read_bytes()
        self.team = archive.load(EXAMPLES / "team.json")

    def run_offline(self, **kwargs):
        return engine.run(self.study, self.data, self.root, **kwargs)

    def run_live(self, **kwargs):
        return self.run_offline(team=self.team, allow_models=True, **kwargs)

    def test_byte_identical_replay_of_every_example(self):
        for study, inputs, outcome in [
            ("sensors", "sensors.csv", "mixed"),
            ("materials", "materials.csv", "supported"),
            ("ecology", "observations.json", "descriptive"),
            ("astronomy", "estimates.json", "inconclusive"),
        ]:
            with self.subTest(study=study):
                spec = archive.load(EXAMPLES / (study + ".json"))
                data = (EXAMPLES / inputs).read_bytes()
                path = self.base / study
                first = engine.run(spec, data, path)
                self.assertEqual(first["evidence"]["finding"], outcome)
                self.assertEqual(engine.verify(path, data), first)
                self.assertEqual(
                    engine.run(spec, data, self.base / (study + "2")), first
                )
                self.assertEqual(archive.phase(path), "complete")

    def test_no_accidental_calls_or_raw_rows_on_disk(self):
        with patch("ari.providers.complete", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "allow-models"):
                self.run_offline(team=self.team)
            result = self.run_offline()
            self.assertEqual(result, self.run_offline())
            self.assertEqual(engine.verify(self.root, self.data), result)
        for path in self.root.iterdir():
            self.assertNotIn(b"a01,batch_a", path.read_bytes())
        for n, cell in enumerate(result["evidence"]["cells"]):
            entry = result["references"][cell["id"]]
            self.assertEqual(entry["pointer"], f"/evidence/cells/{n}")
            self.assertEqual(entry["sha256"], protocol.digest(protocol.encode(cell)))

    def test_stop_resume_and_registration_guard(self):
        for stage in engine.STAGES:
            self.run_offline(until=stage)
            self.assertEqual(archive.phase(self.root), stage)
            with self.assertRaises(ValueError):
                engine.run(self.study, self.data + b" ", self.root)
            with self.assertRaises(ValueError):
                engine.run({**self.study, "question": "New?"}, self.data, self.root)
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            engine.verify(self.root, b"changed")

    def test_tamper_and_missing_files_block_resume(self):
        self.run_offline(until="evidence")
        plan = self.root / "planner.json"
        original = plan.read_bytes()
        plan.write_bytes(original.replace(b"Pairs", b"Items"))
        with self.assertRaises(ValueError):
            self.run_offline()
        plan.write_bytes(original)
        self.run_offline()
        (self.root / "report.html").write_text("changed", encoding="utf-8")
        with self.assertRaises(ValueError):
            engine.verify(self.root)
        plan.unlink()
        with self.assertRaisesRegex(ValueError, "Missing prerequisite"):
            self.run_offline()

    def test_lock_and_unrelated_directory(self):
        with archive.writer(self.root), self.assertRaisesRegex(ValueError, "writer"):
            self.run_offline()
        (self.root / "notes.txt").touch()
        with self.assertRaisesRegex(ValueError, "dedicated"):
            self.run_offline()

    def test_one_failed_critique_resumes_without_rebilling_other_roles(self):
        calls = []

        def respond(config, prompt):
            role = identify(prompt)
            calls.append(role)
            if role == "methods" and calls.count(role) == 1:
                return '{"decision":"limited","critique":"bad","citations":["E999"]}'
            return json.dumps(ANSWERS[role])

        with patch("ari.providers.complete", side_effect=respond):
            with self.assertRaisesRegex(ValueError, "citations"):
                self.run_live()
            self.assertEqual(archive.phase(self.root), "evidence")
            self.assertFalse((self.root / "methods.json").exists())
            self.assertTrue((self.root / "reproducibility.json").exists())
            record = self.run_live()
            self.assertEqual(self.run_live(), record)
        self.assertCountEqual(calls, [*protocol.ROLES, "methods"])
        self.assertEqual(record["decision"], "rework")

    def test_invalid_decision_cannot_seed_another_study(self):
        def respond(config, prompt):
            role = identify(prompt)
            result = ANSWERS[role]
            if role == "methods":
                result = {**result, "decision": "invalid"}
            return json.dumps(result)

        with patch("ari.providers.complete", side_effect=respond):
            self.assertEqual(self.run_live()["decision"], "invalid")
        with self.assertRaisesRegex(ValueError, "invalid study"):
            engine.run(self.study, self.data, self.base / "second", parent=self.root)

    def test_follow_up_seal_and_series_order(self):
        first = self.run_offline()
        second = engine.run(
            self.study, self.data, self.base / "revision", parent=self.root
        )
        self.assertTrue(second["parent"]["same_input"])
        self.assertEqual(second["parent"]["seal"], first["seal"])
        inputs = [EXAMPLES / "sensors.csv", EXAMPLES / "sensors-next.csv"]
        path = self.base / "series"
        chain = engine.series(self.study, inputs, path)
        self.assertFalse(chain[1]["parent"]["same_input"])
        self.assertEqual(chain[1]["parent"]["seal"], first["seal"])
        self.assertEqual(chain, engine.series(self.study, inputs, path))
        with self.assertRaises(ValueError):
            engine.series(self.study, inputs[::-1], path)
        with self.assertRaisesRegex(ValueError, "Duplicate input"):
            engine.series(self.study, inputs[:1] * 2, self.base / "duplicate")

    def test_series_cannot_damage_a_study_or_change_theory(self):
        first = self.run_offline()
        inputs = [EXAMPLES / "sensors.csv", EXAMPLES / "sensors-next.csv"]
        with self.assertRaises(ValueError):
            engine.series(self.study, inputs, self.root)
        with self.assertRaises(ValueError):
            engine.run(self.study, self.data, self.root / "second", parent=self.root)
        self.assertEqual(first, engine.verify(self.root))
        for key in protocol.THEORY:
            self.study.pop(key)
        with self.assertRaisesRegex(ValueError, "fixed hypothesis"):
            engine.series(
                self.study,
                inputs,
                self.base / "other",
                team=self.team,
                allow_models=True,
            )

    def test_model_can_propose_theory_without_seeing_results(self):
        for field in protocol.THEORY:
            self.study.pop(field)
        proposal = {
            **ANSWERS["planner"],
            "hypothesis": "A",
            "rival": "B",
            "falsifier": "C",
        }
        with patch("ari.providers.complete", return_value=json.dumps(proposal)) as mock:
            result = self.run_live(until="plan")
        self.assertEqual(result["study"]["rival"], "B")
        self.assertNotIn("E4", mock.call_args.args[1])
        self.assertFalse((self.root / "evidence.json").exists())

    def test_strict_shapes_and_editor_coverage(self):
        packet = {"evidence": {"cells": [{"id": key} for key in ALL_IDS]}}
        for refs in ([], ["E1"], ALL_IDS + ["E4"], [*ALL_IDS, "E99"], "E1", [{}]):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                protocol.validate_answer(
                    "editor", packet, {**ANSWERS["editor"], "citations": refs}
                )
        for raw in ('{"a":1,"a":2}', '{"a":NaN}', '{"a":1e999}', "[]"):
            with self.assertRaises(ValueError):
                protocol.decode(raw)
        with self.assertRaises(ValueError):
            protocol.routes({**self.team, "roles": {}})
        with self.assertRaises(ValueError):
            protocol.validate_study({**self.study, "synthetic": 1})

    def test_placeholder_copy_rejected_and_schema_constrained(self):
        packet = {
            "study": self.study,
            "evidence": {"cells": [{"id": key} for key in ALL_IDS]},
        }
        with self.assertRaisesRegex(ValueError, "placeholder"):
            protocol.validate_answer(
                "planner", packet, protocol._shape("planner", packet)
            )
        schema = protocol.response_schema("editor", packet)
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(schema["properties"]["citations"]["minItems"], 4)
        self.assertEqual(schema["properties"]["citations"]["items"]["enum"], ALL_IDS)
        self.assertEqual(
            protocol.response_schema("methods", packet)["properties"]["citations"][
                "minItems"
            ],
            1,
        )

    def test_cli_run_status_search_and_replay(self):
        root = str(self.root)
        data = str(EXAMPLES / "sensors.csv")
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            self.assertEqual(
                cli.main(["run", str(EXAMPLES / "sensors.json"), data, "-o", root]), 0
            )
            self.assertEqual(cli.main(["status", root]), 0)
            self.assertEqual(cli.main(["verify", root, "--data", data]), 0)
            self.assertEqual(
                cli.main(["list", str(self.base), "--search", "calibration"]), 0
            )
            self.assertEqual(
                cli.main(["verify", root, "--data", str(EXAMPLES / "materials.csv")]), 2
            )
        self.assertIn("1 verified record", output.getvalue())
        self.assertIn("replayed", output.getvalue())

    def test_three_http_contracts_one_pipeline_and_blind_parallel_reviews(self):
        seen = {}
        barrier = threading.Barrier(2, timeout=5)

        class LocalAPI(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if "contents" in body:
                    prompt = body["contents"][0]["parts"][0]["text"]
                else:
                    prompt = body["messages"][0]["content"]
                role = identify(prompt)
                seen[role] = (self.path, prompt)
                if role in protocol.REVIEWERS:
                    barrier.wait()
                answer = json.dumps(ANSWERS[role])
                if self.path.endswith("/messages"):
                    payload = {"content": [{"type": "text", "text": answer}]}
                elif self.path.endswith(":generateContent"):
                    payload = {
                        "candidates": [{"content": {"parts": [{"text": answer}]}}]
                    }
                else:
                    payload = {"choices": [{"message": {"content": answer}}]}
                reply = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

        with ThreadingHTTPServer(("127.0.0.1", 0), LocalAPI) as server:
            thread = threading.Thread(
                target=server.serve_forever, kwargs={"poll_interval": 0.05}
            )
            thread.start()
            address = f"http://127.0.0.1:{server.server_port}/v1"
            kinds = ["openai", "anthropic", "gemini", "openai"]
            self.team = {
                "providers": {
                    k: {"kind": k, "model": "test-model", "base_url": address}
                    for k in set(kinds)
                },
                "roles": dict(zip(protocol.ROLES, kinds, strict=True)),
            }
            try:
                self.data = self.data.replace(b"a01", b"never-transmit-this-row-id")
                record = self.run_live()
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(record["decision"], "rework")
        self.assertEqual(seen["planner"][0], "/v1/chat/completions")
        self.assertEqual(seen["methods"][0], "/v1/messages")
        self.assertEqual(
            seen["reproducibility"][0], "/v1/models/test-model:generateContent"
        )
        self.assertNotIn("never-transmit", str(seen))
        packets = {
            r: json.loads(prompt.split("\nPacket\n")[1].split("\nResponse\n")[0])
            for r, (_, prompt) in seen.items()
        }
        self.assertNotIn("evidence", packets["planner"])
        self.assertEqual(packets["methods"], packets["reproducibility"])
        self.assertNotIn("reviews", packets["methods"])
        self.assertEqual(packets["editor"]["reviews"], record["reviews"])
        for path in self.root.iterdir():
            self.assertNotIn(address.encode(), path.read_bytes())
        self.assertEqual(engine.verify(self.root, self.data), record)
