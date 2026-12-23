"""Rebuild results from immutable response rows. No model or network required."""

import argparse
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from .numeric import summarize
from .operations import evaluate
from .runner import rows, sha

HERE = Path(__file__).resolve().parent


def rate(x, n):
    return round(x / n, 6) if n else None


def describe(values):
    values = sorted(values)
    return {
        "mean": round(statistics.mean(values), 3),
        "median": round(statistics.median(values), 3),
        "p95": values[math.ceil(len(values) * 0.95) - 1],
        "max": values[-1],
    }


def metrics(runs, bank):
    # For error detection, N means a positive prediction.
    table = Counter((bank[r["task"]]["valid"], r["answer"]) for r in runs)
    tp = table[False, "N"]
    fp = table[True, "N"]
    tn = table[True, "Y"]
    fn = table[False, "Y"]
    total = len(runs)
    ok = tp + tn
    answered = tp + fp + tn + fn
    valid = sum(bank[r["task"]]["valid"] for r in runs)
    calls = [c for r in runs for c in r["calls"]]
    totals = {
        field: round(sum(c[field] for c in calls if field in c), 3)
        for field in ("input_tokens", "output_tokens", "cpu_ms")
    }
    per_seed = defaultdict(list)
    for trial in runs:
        per_seed[trial["seed"]].append(correct(trial, bank))
    return {
        "total": total,
        "correct": ok,
        "accuracy": rate(ok, total),
        "answered": answered,
        "answered_accuracy": rate(ok, answered),
        "coverage": rate(answered, total),
        "completion": rate(answered, total),
        "failure_count": total - answered,
        "reject_claim_rate": rate(tp + fp, total),
        "wrong_verdict_rate": rate(fp + fn, total),
        "false_accept": fn,
        "false_accept_all": rate(fn, total),
        "false_accept_given_invalid": rate(fn, total - valid),
        "false_alarm": fp,
        "false_alarm_rate": rate(fp, valid),
        "invalid_count": total - valid,
        "valid_count": valid,
        "detected": tp,
        "correct_accept": tn,
        "precision": rate(tp, tp + fp),
        "recall": rate(tp, total - valid),
        "f1": rate(2 * tp, tp + fp + total - valid),
        "per_seed": {str(k): rate(sum(v), len(v)) for k, v in per_seed.items()},
        "elapsed_ms": describe([r["ms"] for r in runs]),
        "rss_mib": describe([c["rss_mib"] for c in calls if "rss_mib" in c])
        if answered
        else None,
        "calls": len(calls),
        "token_meter_missing": sum("input_tokens" not in c for c in calls),
        **totals,
    }


def correct(r, bank):
    return int(r["answer"] == ("Y" if bank[r["task"]]["valid"] else "N"))


def sign_flip(sums):
    """Exact two-sided cluster sign-flip p under symmetric exchangeability."""
    mass = Counter({0: 1})
    for s in sums:
        after = Counter()
        for value, weight in mass.items():
            after[value + s] += weight
            after[value - s] += weight
        mass = after
    return sum(w for v, w in mass.items() if abs(v) >= abs(sum(sums))) / (
        2 ** len(sums)
    )


def holm(p):
    ordered = sorted(p, key=p.get)
    level = 0.0
    adjusted = {}
    for i, key in enumerate(ordered):
        level = max(level, min(1.0, p[key] * (len(ordered) - i)))
        adjusted[key] = level
    return adjusted


def contrast(bank, compared, reference):
    def by_key(row):
        return (row["task"], row["seed"])

    left = {by_key(r): correct(r, bank) for r in compared}
    right = {by_key(r): correct(r, bank) for r in reference}
    if (
        left.keys() != right.keys()
        or len(left) != len(compared)
        or len(right) != len(reference)
    ):
        raise ValueError("Unmatched repeated trials")
    groups = defaultdict(list)
    first = []
    for task, seed in sorted(left):
        d = left[task, seed] - right[task, seed]
        groups[bank[task]["cluster"]].append(d)
        if seed == 41:
            first.append(d)
    # Each question has exactly three attempts. Keep each cluster intact.
    units = [(sum(v), len(v)) for v in groups.values()]
    sums = [s for s, _ in units]
    n = len(left)
    total = sum(sums)
    rng = random.Random(947)
    distribution = []
    for _ in range(10000):
        draw = rng.choices(units, k=len(units))
        distribution.append(sum(x for x, _ in draw) / sum(k for _, k in draw))
    distribution.sort()
    jack = [(total - x) / (n - k) for x, k in units]
    return {
        "change": rate(total, n),
        "ci95": [round(distribution[i], 6) for i in (249, 9749)],
        "first_seed": rate(sum(first), len(first)),
        "leave_one_cluster_out": [round(min(jack), 6), round(max(jack), 6)],
        "clusters": len(units),
        "repaired": sum(v == 1 for g in groups.values() for v in g),
        "regressed": sum(v == -1 for g in groups.values() for v in g),
        "p_unadjusted": sign_flip(sums),
    }


def matrix(base, model, split, arms, seeds=(41, 83, 127)):
    tasks = base / "tasks" / (split + ".jsonl")
    raw = base / "raw" / f"{model}-{split}.jsonl"
    config = json.loads(raw.with_suffix(".config.json").read_text(encoding="utf8"))
    if (
        config["data"] != sha(tasks)
        or config["arms"] != list(arms)
        or config["seeds"] != list(seeds)
    ):
        raise ValueError("Configuration or task fingerprint mismatch")
    bank = {t["id"]: t for t in rows(tasks)}
    results = rows(raw)
    expected = {(task, s, a) for task in bank for s in seeds for a in arms}
    if (
        len(results) != len(expected)
        or {(r["task"], r["seed"], r["arm"]) for r in results} != expected
    ):
        raise ValueError(f"Missing or duplicated rows in {raw.name}")
    grouped = {a: [r for r in results if r["arm"] == a] for a in arms}
    return bank, grouped


def compute(base):
    main = {}
    comparisons = {}
    primary = {}
    for model in ("qwen", "smol"):
        arms = ["A", "B", "C", "A4"]
        if model == "qwen":
            arms += ["C1", "CS", "consensus"]
        bank, grouped = matrix(base, model, "final", arms)
        main[model] = {a: metrics(g, bank) for a, g in grouped.items()}
        for a, b in [("C", "A"), ("B", "A"), ("C", "B"), ("C", "A4")] + (
            [("C", "C1"), ("C", "CS"), ("consensus", "C")] if model == "qwen" else []
        ):
            key = f"{model}:{a}-{b}"
            comparisons[key] = contrast(bank, grouped[a], grouped[b])
            if a == "C" and b == "A":
                primary[key] = comparisons[key]["p_unadjusted"]
    decision = json.loads((base / "results/selection.json").read_text(encoding="utf8"))
    if decision["execution"] != "C":
        raise ValueError("This analysis is for the locked no-deployment decision")
    primary["qwen:F-C"] = 1.0
    pilot = {}
    for model in ("qwen", "smol"):
        bank, grouped = matrix(
            base,
            model,
            "pilot",
            ["A", "B", "C", "A4", "C1", "CS", "consensus", "tiebreak"],
            [41],
        )
        pilot[model] = {a: metrics(g, bank) for a, g in grouped.items()}
    bank, grouped = matrix(base, "qwen", "numeric", ["A"])
    matches = {
        r["id"]: r for r in rows(base / "raw/mutations.jsonl") if r["id"] in bank
    }
    score = metrics(grouped["A"], bank)
    paired = {}
    for gate in ("D", "editor", "G", "E"):
        other = [
            {**r, "answer": "Y" if matches[r["task"]]["accepted"][gate] else "N"}
            for r in grouped["A"]
        ]
        paired[gate] = contrast(bank, other, grouped["A"])
    # Numeric fault families are a finite, designed grid. Keep paired counts only.
    paired = {
        k: {f: v[f] for f in ("change", "repaired", "regressed")}
        for k, v in paired.items()
    }
    devices = rows(base / "raw/device.jsonl")
    device_stats = {}
    for model in ("qwen", "smol"):
        samples = [r for r in devices if r["stage"] == model + "-final"]
        device_stats[model] = {
            "samples": len(samples),
            **{
                k: describe([s[k] for s in samples])
                for k in ("cpu", "gpu", "vram_mib", "ram_mib", "temp_c")
            },
        }
    return {
        "final": main,
        "comparisons": comparisons,
        "holm": holm(primary),
        "numeric_model": score,
        "numeric_paired": paired,
        "pilot": pilot,
        "device": device_stats,
    }


def verify_related(base):
    from tempfile import TemporaryDirectory

    from .improve import select

    with TemporaryDirectory() as d:
        selection = select(base, Path(d) / "selection.json")

    def old(name):
        return json.loads(
            (base / "results" / f"{name}.json").read_text(encoding="utf8")
        )

    if old("selection") != selection or old("operations") != evaluate():
        raise ValueError("Decision or operational experiment differs")
    numeric = summarize(
        rows(base / "raw/mutations.jsonl"), rows(base / "tasks/numeric.jsonl")
    )
    if old("numeric") != numeric:
        raise ValueError("Numeric scoring differs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path, default=HERE)
    parser.add_argument("--write", action="store_true", help="create a missing summary")
    args = parser.parse_args()
    verify_related(args.base)
    output = args.base / "results/summary.json"
    result = compute(args.base)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.write and not output.exists():
        output.write_text(text, encoding="utf8", newline="\n")
    if output.read_text(encoding="utf8") != text:
        raise ValueError("Summary changed")
    print(
        "Verified experiment grids, scoring, policy selection and operational replay."
    )
