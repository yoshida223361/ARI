"""Summarize paired CLI traces and a separate two-provider routing check."""

import json
from collections import Counter
from pathlib import Path

from ari import claims, evidence, protocol

from .mixed import ASSIGNMENTS, BASE_SEED
from .operations import EXAMPLES, STUDIES
from .runner import SEEDS, rows

ROLES = ("planner", "methods", "reproducibility", "editor")


def match(entries, expected, fields):
    index = {tuple(r[k] for k in fields): r for r in entries}
    if len(index) != len(entries) or set(index) != expected:
        raise ValueError("Missing, extra or duplicate CLI trial")
    for r in entries:
        calls = r["calls"]
        roles = [c["role"] for c in calls]
        if (not r["exit"] and set(roles) != set(ROLES)) or len(roles) != len(
            set(roles)
        ):
            raise ValueError("Incomplete or duplicate role")
        if r["replay"] and r["exit"]:
            raise ValueError("Failed trial reported as verified")
        for c in calls:
            if c["seed"] != r["seed"] + ROLES.index(c["role"]):
                raise ValueError("Role seed differs")
    return index


def totals(group):
    calls = [c for r in group for c in r["calls"]]
    return dict(
        attempts=len(group),
        completed=sum(not r["exit"] for r in group),
        replayed=sum(r["replay"] for r in group),
        calls=len(calls),
        capped=sum(c.get("output_tokens") == 512 for c in calls),
        **{
            k: round(sum(c[k] for c in calls), 3)
            if all(k in c for c in calls)
            else None
            for k in ("cpu_ms", "input_tokens", "output_tokens")
        },
    )


def report(base: Path, describe):
    live = rows(base / "raw/live.jsonl")
    keys = {(a, t, s) for a in "DE" for t in STUDIES for s in SEEDS}
    pairs = match(live, keys, ("arm", "study", "seed"))
    out = {}
    for arm in "DE":
        group = [r for r in live if r["arm"] == arm]
        out[arm] = dict(
            **totals(group),
            elapsed_ms=describe([r["ms"] for r in group]),
            decisions=dict(Counter(r["decision"] for r in group if not r["exit"])),
            failures=dict(Counter(r["error"] for r in group if r["exit"])),
            deterministic_conclusions=sum(r["conclusion"] is not None for r in group),
        )
    matched = complete = 0
    for study, filename in STUDIES.items():
        spec = json.loads((EXAMPLES / f"{study}.json").read_text(encoding="utf8"))
        expected = evidence.analyze(spec["design"], (EXAMPLES / filename).read_bytes())
        for seed in SEEDS:
            left, right = [pairs[arm, study, seed] for arm in "DE"]
            for r in (left, right):
                if r["exit"]:
                    continue
                if protocol.encode(r["evidence"]) != protocol.encode(expected):
                    raise ValueError(
                        "Saved CLI evidence differs from local calculation"
                    )
                if r["arm"] == "E" and r["conclusion"] != claims.conclusion(
                    spec, expected
                ):
                    raise ValueError("Conclusion differs from local computation")
            if not left["exit"] and not right["exit"]:
                complete += 1
                matched += protocol.encode(left["evidence"]) == protocol.encode(
                    right["evidence"]
                )
    out.update(complete_pairs=complete, same_evidence=matched)
    mixed = rows(base / "raw/mixed.jsonl")
    match(mixed, {(t, BASE_SEED) for t in STUDIES}, ("study", "seed"))
    routes = Counter()
    for r in mixed:
        for c in r["calls"]:
            if ASSIGNMENTS[c["role"]] != c["provider"]:
                raise ValueError("Wrong provider")
            routes[c["provider"]] += 1
    out["mixed"] = dict(**totals(mixed), by_provider=dict(routes))
    return out
