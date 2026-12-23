"""Paired original/current runs via local HTTP, using the real CLI in both checkouts."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .numeric import ORIGINAL
from .operations import EXAMPLES, STUDIES
from .runner import SEEDS, Local, append, rows, sha


def endpoint(worker):
    lock = threading.Lock()

    class Service(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if self.path != "/v1/chat/completions":
                return self.send_error(404)
            n = int(self.headers.get("Content-Length", "0"))
            if not 1 <= n <= 50000:
                return self.send_error(400)
            try:
                body = json.loads(self.rfile.read(n))
                prompt = body["messages"][0]["content"]
                role = prompt.split()[3]
                seed = self.server.seed + (
                    "planner",
                    "methods",
                    "reproducibility",
                    "editor",
                ).index(role)
                schema = body["response_format"]["json_schema"]["schema"]
                with lock:
                    result = worker.infer(
                        prompt=prompt, seed=seed, temperature=0.4, schema=schema
                    )
                    self.server.events.append(
                        {
                            "role": role,
                            "seed": seed,
                            "prompt_sha256": hashlib.sha256(
                                prompt.encode()
                            ).hexdigest(),
                            **result,
                        }
                    )
                msg = {
                    "choices": [
                        {
                            "message": {"content": result["text"]},
                            "finish_reason": "stop",
                        }
                    ]
                }
                reply = json.dumps(msg).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)
            except (KeyError, ValueError, IndexError):
                self.send_error(400)

    return Service


def run_one(root, arm, server, study, seed, name):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        trial = base / "study"
        server.events = []
        server.seed = seed
        config = {
            "providers": {
                "local": {
                    "kind": "openai",
                    "structured": True,
                    "timeout": 180,
                    "model": name,
                    "base_url": f"http://127.0.0.1:{server.server_port}/v1",
                }
            },
            "roles": dict.fromkeys(
                ["planner", "methods", "reproducibility", "editor"], "local"
            ),
        }
        team = base / "team.json"
        team.write_text(json.dumps(config), encoding="utf8")
        cli = [sys.executable, "-B", "-X", "utf8", "-m", "ari"]
        data = EXAMPLES / STUDIES[study]
        start = time.monotonic()
        proc = subprocess.run(
            [
                *cli,
                "run",
                str(EXAMPLES / f"{study}.json"),
                str(data),
                "-o",
                str(trial),
                "--team",
                str(team),
                "--allow-models",
            ],
            cwd=root,
            capture_output=True,
            timeout=480,
        )
        ms = round((time.monotonic() - start) * 1000, 2)
        record = {}
        replay = False
        if proc.returncode == 0:
            record = json.loads((trial / "record.json").read_text(encoding="utf8"))
            check = subprocess.run(
                [*cli, "verify", str(trial), "--data", str(data)],
                cwd=root,
                capture_output=True,
                timeout=60,
            )
            replay = check.returncode == 0
        message = proc.stderr.decode("utf8", errors="replace").strip()
        if not message.startswith("ari:") or "/" in message or "\\" in message:
            message = "nonzero exit" if proc.returncode else ""
        return {
            "arm": arm,
            "study": study,
            "seed": seed,
            "ms": ms,
            "calls": server.events,
            "exit": proc.returncode,
            "error": message[:180],
            "replay": replay,
            "evidence": record.get("evidence"),
            "decision": record.get("decision"),
            "conclusion": record.get("conclusion"),
        }


def execute(args):
    if (
        subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=args.baseline, text=True
        ).strip()
        != ORIGINAL
    ):
        raise ValueError("Use the baseline commit named in the protocol")
    root = EXAMPLES.parent
    if subprocess.check_output(
        ["git", "status", "--porcelain", "--", "ari"], cwd=args.baseline
    ):
        raise ValueError("Modified baseline package")
    if (
        sha(args.model)
        != "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"
    ):
        raise ValueError("Unexpected weights")
    done = (
        {(x["arm"], x["study"], x["seed"]) for x in rows(args.output)}
        if args.output.exists()
        else set()
    )
    start = time.monotonic()
    worker = Local(args.driver, args.model, "vulkan")
    try:
        worker.infer(prompt="Answer Y", mode="vote", temperature=0.4, seed=0)
        with ThreadingHTTPServer(("127.0.0.1", 0), endpoint(worker)) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for k, seed in enumerate(SEEDS):
                    for i, study in enumerate(STUDIES):
                        for arm in "DE" if (i + k) % 2 == 0 else "ED":
                            if (arm, study, seed) in done:
                                continue
                            if time.monotonic() - start > 3600:
                                raise TimeoutError("Live experiment limit reached")
                            entry = run_one(
                                args.baseline if arm == "D" else root,
                                arm,
                                server,
                                study,
                                seed,
                                worker.name,
                            )
                            append(args.output, entry)
                            print(
                                arm, study, seed, entry["exit"], entry["ms"], flush=True
                            )
            finally:
                server.shutdown()
                thread.join()
    finally:
        worker.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for field in ("baseline", "output", "driver", "model"):
        parser.add_argument(field, type=Path)
    execute(parser.parse_args())
