"""Local, metered forced-choice benchmark. Labels stay out of the model process."""

import argparse
import hashlib
import json
import random
import subprocess
import time
from pathlib import Path

from ari.screen import request, screen

SEEDS = (41, 83, 127)
# A4 is a four-call single-role budget control. C1 and CS are ablations.
ARMS = ("A", "B", "C", "A4", "C1", "CS", "consensus", "tiebreak")
OFFSETS = {
    "direct": 0,
    "self": 1,
    "plan": 2,
    "method": 3,
    "audit": 4,
    "editor": 5,
    "shared": 4,
}


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def rows(path):
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8-sig").splitlines()
        if line
    ]


def append(path, row):
    with Path(path).open("a", encoding="utf8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


class Local:
    def __init__(self, driver, model, backend):
        self.name = model.stem
        self.proc = subprocess.Popen(
            ["node", str(driver), str(model), backend],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            encoding="utf8",
        )
        self.backend = self.read()["backend"]

    def read(self):
        for line in self.proc.stdout:
            if line.startswith("{"):
                return json.loads(line)
        raise RuntimeError("Local inference worker stopped")

    def infer(self, **payload):
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()
        return self.read()

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()


def trial(task, seed, arm, worker):
    context, claim = task["context"], task["claim"]
    calls = []

    def call(role, prompt, mode):
        s = seed + OFFSETS[role] + (100 * len(calls) if arm == "A4" else 0)
        out = worker.infer(prompt=prompt, seed=s, mode=mode, temperature=0.4)
        calls.append({"role": role, "seed": s, **out})
        return out.get("text", "")

    def ask(role, **kw):
        return request(role, context, claim, call, **kw)

    start = time.perf_counter()
    try:
        if arm == "A":
            response = ask("direct")
        elif arm == "A4":
            votes = [ask("direct") for _ in range(4)]
            response = (
                votes[0] if votes.count("Y") == 2 else max(("Y", "N"), key=votes.count)
            )
        elif arm == "B":
            response = ask("self", first=ask("direct"))
        elif arm in ("C1", "CS"):
            plan = ask("plan")
            first = ask("method", plan=plan)
            second = ask("shared", plan=plan, first=first) if arm == "CS" else ""
            response = ask("editor", plan=plan, first=first, second=second)
        else:
            response = screen(
                context, claim, call, policy="editor" if arm == "C" else arm
            )
    except ValueError:
        response = None
    return {
        "task": task["id"],
        "seed": seed,
        "arm": arm,
        "answer": response,
        "calls": calls,
        "ms": round((time.perf_counter() - start) * 1000, 2),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("data", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("driver", type=Path)
    p.add_argument("model", type=Path)
    p.add_argument("--backend", choices=["cpu", "vulkan"], default="vulkan")
    p.add_argument("--arms", nargs="+", choices=ARMS, default=["A", "B", "C"])
    p.add_argument("--repeats", type=int, choices=[1, 2, 3], default=3)
    p.add_argument("--max-seconds", type=int, default=2700)
    args = p.parse_args()
    path = args.output
    path.parent.mkdir(exist_ok=True, parents=True)
    data = rows(args.data)
    if len(set(args.arms)) != len(args.arms) or len({r["id"] for r in data}) != len(
        data
    ):
        raise ValueError("Duplicate arms or task IDs")
    meta = {
        "model": args.model.stem,
        "weights": sha(args.model),
        "data": sha(args.data),
        "arms": args.arms,
        "backend": args.backend,
        "seeds": SEEDS[: args.repeats],
        "temperature": 0.4,
        "driver": sha(args.driver),
        "runner": sha(__file__),
        "policy": sha(Path(__file__).resolve().parents[1] / "ari" / "screen.py"),
    }
    config = path.with_suffix(".config.json")
    frozen = json.dumps(meta, indent=2) + "\n"
    if config.exists():
        if config.read_text(encoding="utf8") != frozen:
            raise ValueError("Changed experimental configuration")
    else:
        if path.exists():
            raise ValueError("Output has no registered configuration")
        config.write_text(frozen, encoding="utf8", newline="\n")
    done = (
        {(r["task"], r["seed"], r["arm"]) for r in rows(path)}
        if path.exists()
        else set()
    )
    schedule = [
        (r, s, a) for s in SEEDS[: args.repeats] for r in data for a in args.arms
    ]
    random.Random(607).shuffle(schedule)
    if len(done) == len(schedule):
        return
    worker = Local(args.driver, args.model, args.backend)
    try:
        worker.infer(prompt="Answer Y", mode="vote", temperature=0.4, seed=0)
        start = time.monotonic()
        for i, (task, seed, arm) in enumerate(schedule, 1):
            if (task["id"], seed, arm) in done:
                continue
            if time.monotonic() - start > args.max_seconds:
                raise TimeoutError("Checkpoint saved. Time budget exhausted")
            append(path, trial(task, seed, arm, worker))
            if i % 50 == 0 or i == len(schedule):
                print(
                    path.name,
                    i,
                    len(schedule),
                    round(time.monotonic() - start, 2),
                    flush=True,
                )
    finally:
        worker.close()


if __name__ == "__main__":
    main()
