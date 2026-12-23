"""Deterministic scheduler ablations and injected transient/persistent failures."""

import argparse
import itertools
import json
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from ari import archive, engine, lab, protocol

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
STUDIES = {
    "sensors": "sensors.csv",
    "materials": "materials.csv",
    "astronomy": "estimates.json",
    "ecology": "observations.json",
}
PRIORITIES = (
    (10, 8, 7),
    (7, 8, 6),
    (8, 10, 9),
    (3, 9, 4),
    (7, 5, 9),
    (5, 6, 10),
    (8, 9, 8),
    (4, 7, 5),
    (9, 5, 4),
    (8, 6, 8),
    (5, 6, 7),
    (10, 10, 10),
)


def scheduling():
    for risk, available, weights in itertools.product(
        (False, True), (False, True), PRIORITIES
    ):
        choices = [
            dict(
                name="repeat",
                design="d1",
                source="s1",
                value=weights[0],
                available=True,
            ),
            dict(
                name="replication_candidate",
                design="d1",
                source="s2",
                value=weights[1],
                available=True,
            ),
            dict(
                name="challenge",
                design="d2",
                source="s2",
                value=weights[2],
                available=available,
            ),
        ]
        for arm in ("full", "no_negative", "no_history"):
            ranking = lab.rank(
                choices,
                {("d1", "s1")},
                {"d1"} if risk else set(),
                memory=arm != "no_history",
                inherit_negative=arm != "no_negative",
            )
            selected = ranking[0]
            yield {
                "arm": arm,
                "risk": risk,
                "available": available,
                "scores": list(weights),
                "eligible": sum(x["eligible"] for x in ranking),
                "blocked": sum(x["duplicate"] for x in ranking),
                "dead_end": not selected["eligible"],
                "action": selected["name"],
                "revisits": risk and selected["design"] == "d1",
            }


def recovery(root):
    for study, filename in STUDIES.items():
        spec = archive.load(EXAMPLES / (study + ".json"))
        data = (EXAMPLES / filename).read_bytes()
        for fault, role in [
            ("none", "none"),
            *itertools.product(("once", "persistent"), protocol.ROLES),
        ]:
            dest = root / f"{study}-{role}-{fault}"
            counts = Counter()

            def simulate(name, packet, team, role=role, fault=fault, counts=counts):
                counts[name] += 1
                if name == role and (fault == "persistent" or counts[name] == 1):
                    raise ValueError("Injected missing response")
                return protocol._scripted(name, packet)

            states = []
            with patch("ari.protocol.ask", side_effect=simulate):
                for _ in range(2):
                    try:
                        engine.run(spec, data, dest)
                        states.append("complete")
                        break
                    except ValueError as exc:
                        if "Injected missing response" not in str(exc):
                            raise
                        states.append(archive.phase(dest))
            replay = bool(states[-1] == "complete" and engine.verify(dest, data))
            yield {
                "study": study,
                "fault": fault,
                "role": role,
                "phases": states,
                "requests": dict(counts),
                "replay": replay,
                "duplicate_success": any(n > 1 for k, n in counts.items() if k != role),
            }


def summarize(scheduled, failures):
    groups = {}
    for arm in ("no_history", "no_negative", "full"):
        cases = [x for x in scheduled if x["arm"] == arm]
        groups[arm] = {
            "n": len(cases),
            "eligible": sum(x["eligible"] for x in cases),
            "blocked": sum(x["blocked"] for x in cases),
            "dead_ends": sum(x["dead_end"] for x in cases),
            "adverse_total": sum(x["risk"] for x in cases),
            "revisits": sum(x["revisits"] for x in cases),
            "actions": dict(Counter(x["action"] for x in cases)),
        }
    recovery = {}
    for fault in ("none", "once", "persistent"):
        cases = [x for x in failures if x["fault"] == fault]
        recovery[fault] = {
            "n": len(cases),
            "first_pass": sum(x["phases"][0] == "complete" for x in cases),
            "complete": sum(x["replay"] for x in cases),
            "duplicate_success": sum(x["duplicate_success"] for x in cases),
        }
    return {"schedule": groups, "faults": recovery}


def evaluate():
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        schedule = list(scheduling())
        failures = list(recovery(p))
        study = archive.load(EXAMPLES / "sensors.json")
        data = [EXAMPLES / "sensors.csv", EXAMPLES / "sensors-next.csv"]
        adaptive = lab.explore(study, data, p / "adaptive")
        fixed = engine.series(study, data, p / "fixed")
        decision = archive.load(p / "adaptive" / "round-002-plan" / "registration.json")
        derived = engine.verify(p / "adaptive" / "round-002")
        trace = {
            "chosen": decision["chosen"],
            "trigger": decision["trigger"],
            "scores": {
                o["name"]: [o["eligible"], o["score"]] for o in decision["options"]
            },
            "adaptive": [r["relation"] for r in adaptive["rounds"]],
            "adaptive_finding": derived["evidence"]["finding"],
            "fixed": [r["relation"] for r in lab.history(fixed)],
            "fixed_finding": fixed[-1]["evidence"]["finding"],
        }
        return {
            "schedule": schedule,
            "faults": failures,
            "trace": trace,
            "summary": summarize(schedule, failures),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    result = evaluate()
    parser.parse_args().output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf8",
        newline="\n",
    )
    print(json.dumps([result["summary"], result["trace"]], indent=2))
