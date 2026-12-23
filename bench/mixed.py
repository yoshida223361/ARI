"""Optional interoperability check. Two real local servers, one per model family."""

import argparse
import json
import subprocess
import sys
import tempfile
import threading
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
from pathlib import Path

from .live import endpoint
from .operations import EXAMPLES, STUDIES
from .runner import Local, append, sha

ASSIGNMENTS = {
    "planner": "qwen",
    "methods": "qwen",
    "reproducibility": "smol",
    "editor": "qwen",
}
BASE_SEED = 41


def check(args):
    if args.output.exists():
        raise ValueError("Choose a fresh output file")
    with ExitStack() as pool:
        providers = {}
        servers = {}
        for key in ("qwen", "smol"):
            weights = getattr(args, key)
            meta = Path(__file__).parent / "raw" / f"{key}-final.config.json"
            config = json.loads(meta.read_text(encoding="utf8"))
            if (
                sha(weights) != config["weights"]
                or sha(args.driver) != config["driver"]
            ):
                raise ValueError("Unexpected weights or driver")
            worker = Local(args.driver, weights, "vulkan")
            pool.callback(worker.close)
            server = pool.enter_context(
                ThreadingHTTPServer(("127.0.0.1", 0), endpoint(worker))
            )
            servers[key] = server
            server.seed = BASE_SEED
            threading.Thread(target=server.serve_forever, daemon=True).start()
            pool.callback(server.shutdown)
            providers[key] = dict(
                kind="openai",
                structured=True,
                timeout=180,
                model=worker.name,
                base_url=f"http://127.0.0.1:{server.server_port}/v1",
            )
        with tempfile.TemporaryDirectory() as tmp:
            team = Path(tmp) / "team.json"
            team.write_text(
                json.dumps(dict(providers=providers, roles=ASSIGNMENTS)),
                encoding="utf8",
            )
            cli = [sys.executable, "-B", "-X", "utf8", "-m", "ari"]
            for name, filename in STUDIES.items():
                for server in servers.values():
                    server.events = []
                out = Path(tmp) / name
                data = EXAMPLES / filename
                run = subprocess.run(
                    [
                        *cli,
                        "run",
                        str(EXAMPLES / f"{name}.json"),
                        str(data),
                        "--team",
                        str(team),
                        "--allow-models",
                        "-o",
                        str(out),
                    ],
                    capture_output=True,
                    timeout=480,
                )
                calls = [
                    dict(event, provider=key)
                    for key, server in servers.items()
                    for event in server.events
                ]
                if not calls or any(
                    ASSIGNMENTS[c["role"]] != c["provider"] for c in calls
                ):
                    raise RuntimeError("Could not verify role routing")
                verified = False
                if run.returncode == 0:
                    verified = (
                        subprocess.run(
                            [*cli, "verify", str(out), "--data", str(data)],
                            capture_output=True,
                            timeout=60,
                        ).returncode
                        == 0
                    )
                append(
                    args.output,
                    dict(
                        study=name,
                        seed=BASE_SEED,
                        calls=calls,
                        exit=run.returncode,
                        replay=verified,
                    ),
                )
                print(name, len(calls), run.returncode, verified, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for field in ("output", "driver", "qwen", "smol"):
        parser.add_argument(field, type=Path)
    check(parser.parse_args())
