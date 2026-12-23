"""Audit the frozen question files locally. The messages never print answer keys."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import re
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = {
    "pilot": (6, "6ab9eb850c739e64d9deb1915ed093ef1255c11cdcd420ef082925f325dec5b6"),
    "dev": (12, "6ded17444157bd018edd0639d5f89a177fb7dd76cec9c6dfc665c78b7a95c204"),
    "validation": (
        12,
        "046f79b486790878ea2765ce619267248df546fbe358761cadbd94aa20445471",
    ),
    "final": (100, "78a0d32c1eca571a4fb81ce6a4984bffe4e59856b6a5a162730ca56a4511b03e"),
}
FIELDS = {"id", "cluster", "domain", "trap", "context", "claim", "valid", "rationale"}
DOMAINS = {
    "sensors",
    "materials",
    "astronomy",
    "ecology",
    "manufacturing",
    "linguistics",
    "forecasting",
    "software",
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def skeleton(text: str) -> str:
    """Fold case, punctuation, and numerals to catch simple numeric substitutions."""
    return " ".join(re.findall(r"[a-z]+|#", re.sub(r"\d+(\.\d+)?", "#", text.lower())))


def arithmetic() -> dict[str, bool]:
    """Independent arithmetic spot checks of selected fixed claims, keyed by trap."""
    gain = -12
    lower = 2
    uncertain_low, uncertain_high = -5, 21
    equivalence_low, equivalence_high = -4, 13
    tracker_error = 0.4
    rejects_a, rejects_b = 8, 12
    loss = 6
    return {
        "addition": 14 + 9 == 23,
        "median": sorted([1, 3, 6, 8, 32])[2] == 8,
        "ratio": F(100, 300 + 100) == F(1, 4),
        "exclusion": 80 - 12 - 8 == 60,
        "range": 15 - 7 == 9,
        "constant_throughput": 40 * 3 == 80,
        "linear_calibration": 2 * 4 + 1 == 10,
        "area_density": F(30, 10**2) == F(3, 10),
        "cumulative_series": 16 - 11 == 5,
        "angular_wrap": (5 - 355) % 360 == 10,
        "volume_scaling": 2**3 == 8,
        "bit_mask": bool(5 & 2),
        "log_scale": 10**2 == 20,
        "absolute_error": abs(18 - 20) - abs(19.5 - 20) == 1.5,
        "benefit_orientation": 79 - 85 == 6,
        "signed_loss": -gain == 12,
        "bias_crosses_zero": abs(0.6) < abs(-0.2),
        "mixed_time_units": F(14, 100) * 1000 - 90 == 50,
        "percentage_points": F(6 - 4, 4) == F(2, 100),
        "ratio_reference": F(800 - 600, 600) == F(1, 3),
        "loss_dimensions": math.sqrt(9) == 9,
        "reciprocal_rate": F(1000, 20) - F(1000, 40) == 25,
        "strict_margin": lower > 2,
        "negative_interval": max(-0.7, -0.2) < -0.1,
        "uncertain_effect": uncertain_low <= 0 <= uncertain_high,
        "equivalence": -20 < equivalence_low < equivalence_high < 20,
        "comparator_reversal": 0.2 < tracker_error < 0.9,
        "simpson_reversal": (
            F(1, 10) < F(10, 90)
            and F(18, 90) < F(3, 10)
            and F(1 + 18, 10 + 90) > F(10 + 3, 90 + 10)
        ),
        "macro_micro": (F(9, 10) + F(1, 2)) / 2 == F(10, 12),
        "time_weighted_average": F(2 + 8 * 3, 4) == 5,
        "target_composition": 0.75 * 2 + 0.25 * 6 == 3,
        "outlier_sign": sum([2, 2, 2, 2, -20]) / 5 > 0,
        "cancellation": 7 - 7 == 0 and (abs(7) + abs(-7)) / 2 == 7,
        "posthoc_trimming": (12 * 3 + 0) / 4 > 10,
        "loss_function_reversal": 6 / 3 < 3 and 6**2 / 3 > 3**2,
        "missing_pair": len(set("abcd") & set("bcde")) < 4,
        "paired_variance": 4 + 4 - 2 * 3 == 2,
        "nonresponse_bound": (42, 42 + (100 - 70)) == (42, 72),
        "bonferroni": 0.009 <= 0.05 / 10,
        "joint_false_alarm": 1 - F(95, 100) ** 2 == F(975, 10000),
        "precision_recall": F(8, 8 + 4) == F(8, 10),
        "specificity": F(93, 93 + 7) == F(93, 100),
        "harmonic_mean": F(2, 1) / (1 + 2) == F(2, 3),
        "failed_runs": F(60, 100) == F(75, 100),
        "downtime_cost": 4 - 6 > 0,
        "compute_budget": 2 * 12 == 4 * 6,
        "wall_time_parallel": max(8, 11) == 11,
        "repeat_testing": F(60, 80) == F(90, 100),
        "recapture_identity": 6 + 5 - 3 == 8,
        "one_sided_bound": -3 < -1 <= 0,
        "interaction_contrast": 30 - 10 == 20,
        "unequal_exposure": F(rejects_a, 2) > F(rejects_b, 6) and rejects_a < rejects_b,
        "benchmark_vs_absolute": 5 < loss < 7,
        "overall_gain_bound": F(20, 100) == F(80, 100),
        "leave_one_site_out": 20 - 3 - 4 > 0 > -3 - 4,
    }


def main() -> None:
    all_rows = []
    by_cluster: dict[str, set[str]] = {}
    for split, (size, fingerprint) in FILES.items():
        raw = (ROOT / f"{split}.jsonl").read_bytes()
        require(hashlib.sha256(raw).hexdigest() == fingerprint, f"Changed {split}")
        rows = [json.loads(line) for line in raw.decode("utf-8").splitlines()]
        require(len(rows) == size, "Unexpected row count")
        for index, row in enumerate(rows, 1):
            require(set(row) == FIELDS, "Unexpected fields")
            require(row["id"] == f"{split[0].upper()}{index:03d}", "Unexpected ID")
            require(type(row["valid"]) is bool, "Nonboolean key")
            for key in FIELDS - {"valid"}:
                value = row[key]
                require(isinstance(value, str) and bool(value.strip()), "Missing text")
            require(row["domain"] in DOMAINS, "Unexpected domain")
            by_cluster.setdefault(row["cluster"], set()).add(split)
        require(
            sum(row["valid"] for row in rows) * 2 == size, "Unexpected class balance"
        )
        if split == "final":
            groups = Counter(row["cluster"] for row in rows)
            require(
                len(groups) == 20 and set(groups.values()) == {5}, "Cluster imbalance"
            )
            require({r["domain"] for r in rows} == DOMAINS, "Missing domain")
        all_rows.extend(rows)
    require(all(len(s) == 1 for s in by_cluster.values()), "Shared cluster name")
    for field in ("id", "trap", "context", "claim"):
        require(len({r[field] for r in all_rows}) == len(all_rows), "Duplicate field")
    skeletons = [skeleton(r["context"] + " " + r["claim"]) for r in all_rows]
    require(len(set(skeletons)) == len(skeletons), "Numeric-only variation")
    grams = []
    for line in skeletons:
        tokens = line.split()
        grams.append(set(zip(tokens, tokens[1:], tokens[2:], strict=False)))
    overlap = max(len(a & b) / len(a | b) for a, b in itertools.combinations(grams, 2))
    require(overlap < 0.5, "Near duplicate found")
    key = {row["trap"]: row["valid"] for row in all_rows}
    checks = arithmetic()
    require(
        all(key[k] is answer for k, answer in checks.items()), "Arithmetic disagreement"
    )
    print(f"Passed structural checks and {len(checks)} arithmetic checks.")


if __name__ == "__main__":
    main()
