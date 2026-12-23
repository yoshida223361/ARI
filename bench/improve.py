"""Select a bounded workflow change using development results only."""

import argparse
import json
from collections import Counter
from pathlib import Path

from .runner import rows, sha


def measure(bank: Path, raw: Path):
    keys = {x["id"]: "Y" if x["valid"] else "N" for x in rows(bank)}
    runs = rows(raw)
    grid = {
        (k, s, a)
        for k in keys
        for s in (41, 83, 127)
        for a in ("C", "consensus", "tiebreak")
    }
    if (
        len(runs) != len(grid)
        or {(r["task"], r["seed"], r["arm"]) for r in runs} != grid
    ):
        raise ValueError("Incomplete or duplicated selection experiment")
    counts = {}
    for arm in ("C", "consensus", "tiebreak"):
        subset = [x for x in runs if x["arm"] == arm]
        m = Counter()
        for r in subset:
            votes = {c["role"]: c.get("text") for c in r["calls"]}
            m["attempts"] += 1
            m["wrong"] += int(r["answer"] != keys[r["task"]])
            m["missing"] += int(r["answer"] is None)
            m["false_accept"] += int(r["answer"] == "Y" and keys[r["task"]] == "N")
            m["calls"] += len(r["calls"])
            m["elapsed_ms"] += r["ms"]
            agree = votes.get("method") == votes.get("audit") and votes.get(
                "method"
            ) in ("Y", "N")
            m["agreement"] += int(agree)
            m["overruled_agreement"] += int(agree and r["answer"] != votes["method"])
        m["elapsed_ms"] = round(m["elapsed_ms"], 2)
        counts[arm] = dict(m)
    return counts


def decide(dev, validation):
    base = dev["C"]
    proposal = []
    if base["agreement"] >= 2:
        proposal.append("consensus")
    # A response failure is not a pair of conflicting votes. If the trace
    # is incomplete, decline to trigger on disagreement from aggregate counts.
    if not base["missing"] and base["attempts"] - base["agreement"] >= 2:
        proposal.append("tiebreak")

    def usable(table, arm, development):
        other = table[arm]
        ref = table["C"]
        safe = all(other[k] <= ref[k] for k in ("missing", "false_accept", "wrong"))
        useful = (
            other["wrong"] <= ref["wrong"] - 2 or other["calls"] <= 0.9 * ref["calls"]
        )
        return safe and (useful or not development)

    eligible = [a for a in proposal if usable(dev, a, True)]
    if not eligible:
        return proposal, None, "reject", "C"
    winner = min(
        eligible,
        key=lambda a: (dev[a]["wrong"], dev[a]["false_accept"], dev[a]["calls"], a),
    )
    if not usable(validation, winner, False):
        return proposal, winner, "hold", "C"
    return proposal, winner, "adopt_for_evaluation_only", winner


def select(folder: Path, out: Path):
    scores = {}
    hashes = {}
    for split in ("dev", "validation"):
        bank = folder / "tasks" / f"{split}.jsonl"
        raw = folder / "raw" / f"qwen-{split}.jsonl"
        hashes[bank.name], hashes[raw.name] = sha(bank), sha(raw)
        scores[split] = measure(bank, raw)
    proposals, winner, decision, execution = decide(scores["dev"], scores["validation"])
    result = {
        **scores,
        "proposals": proposals,
        "candidate": winner,
        "decision": decision,
        "execution": execution,
        "inputs": hashes,
        "policy_sha256": sha(Path(__file__).parents[1] / "ari/screen.py"),
    }
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if out.exists() and out.read_text(encoding="utf8") != text:
        raise ValueError("Selection record changed")
    out.write_text(text, encoding="utf8", newline="\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    print(select(args.folder, args.out)["decision"])
