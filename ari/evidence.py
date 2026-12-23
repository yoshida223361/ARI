"""Evaluate frozen comparison plans and assemble attributed evidence cards."""

import csv
import io
import json
import math
import random
import re
import sys
from decimal import Decimal, DecimalException, localcontext

_PAIRED = {"kind", "candidate", "baselines", "strata", "direction", "threshold", "unit"}
_ESTIMATES = (_PAIRED - {"direction"}) | {"method", "provenance"}
_REPLICATES = 2_000
_TOLERANCE = 1e-12
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def _keys(obj: dict, expected: set[str]) -> None:
    if not isinstance(obj, dict) or obj.keys() != expected:
        raise ValueError(
            f"expected exactly these fields: {', '.join(sorted(expected))}"
        )


def _text(value: str, field: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value.strip() != value
        or not value.isprintable()
    ):
        raise ValueError(f"{field} must be nonempty, trimmed, single-line text")
    return value


def _labels(values: list, field: str) -> None:
    if not isinstance(values, list) or not values:
        raise ValueError(f"{field} must be a nonempty list")
    for value in values:
        _text(value, field)
    if len(set(values)) != len(values):
        raise ValueError(f"duplicate label in {field}")


def validate_design(design: dict) -> None:
    """Check the plan without looking at the observations."""
    if not isinstance(design, dict) or not design:
        raise ValueError("design must be a nonempty object")
    if design.get("kind") == "synthesis":
        _keys(design, {"kind", "sources"})
        _labels(design["sources"], "sources")
        return
    if design.get("kind") == "paired":
        _keys(design, _PAIRED)
        if design["direction"] not in ("higher", "lower"):
            raise ValueError("direction must be higher or lower")
        reserved = ["id", "stratum"]
    elif design.get("kind") == "estimates":
        _keys(design, _ESTIMATES)
        _text(design["method"], "estimation method and interval")
        label = _text(design["provenance"], "provenance")
        if not re.fullmatch(r"\w[\w .+-]{0,95}", label):
            raise ValueError("use a short, non-personal pipeline and version label")
        reserved = []
    else:
        raise ValueError("unknown design kind")
    _text(design["unit"], "unit")
    _labels(design["strata"], "strata")
    _labels(design["baselines"], "baselines")
    _labels([*reserved, design["candidate"], *design["baselines"]], "comparators")
    threshold = design["threshold"]
    if type(threshold) not in (int, float) or not 0 <= threshold <= sys.float_info.max:
        raise ValueError("threshold must be a finite, nonnegative number")


def _value(text: str) -> Decimal:
    if not _NUMBER.fullmatch(text):
        raise ValueError("expected a decimal measurement in every column")
    value = Decimal(text)
    parsed = float(value)
    if not math.isfinite(parsed) or (value and not parsed):
        raise ValueError("measurement outside numeric range")
    return value


def _read_pairs(design: dict, text: str) -> dict:
    rows = csv.reader(io.StringIO(text, newline=""), strict=True)
    columns = ["id", "stratum", design["candidate"], *design["baselines"]]
    if next(rows, None) != columns:
        raise ValueError("CSV header does not match design")
    groups: dict[str, dict[str, list[Decimal]]] = {
        label: {} for label in design["strata"]
    }
    seen = set()
    for row in rows:
        if len(row) != len(columns):
            raise ValueError("incomplete or extra CSV columns")
        key, group, *measurements = row
        if _text(key, "unit ID") in seen:
            raise ValueError("duplicate unit ID")
        if group not in groups:
            raise ValueError("unplanned stratum")
        seen.add(key)
        groups[group][key] = [_value(x) for x in measurements]
    if any(len(group) < 5 for group in groups.values()):
        raise ValueError("each planned stratum requires at least five paired units")
    return groups


def _interval(deltas: list[float]) -> tuple[float, float]:
    # Reuse the same draw indices across comparators within a stratum.
    rng = random.Random(0)
    n = len(deltas)
    means = sorted(math.fsum(rng.choices(deltas, k=n)) / n for _ in range(_REPLICATES))
    # Nearest-rank 2.5th and 97.5th percentiles, indexed from zero.
    tail = _REPLICATES // 40
    return means[tail - 1], means[_REPLICATES - tail - 1]


def _compare(candidate: list[Decimal], baseline: list[Decimal], design: dict) -> dict:
    sign = 1 if design["direction"] == "higher" else -1
    n = len(candidate)
    deltas = [float(sign * (c - b)) for c, b in zip(candidate, baseline, strict=True)]
    if not all(map(math.isfinite, deltas)):
        raise ValueError("paired difference outside numeric range")
    estimate = math.fsum(deltas) / n
    # Cross-check the mean of differences via separate decimal column totals.
    totals = (
        sum(candidate) - sum(baseline) if sign > 0 else sum(baseline) - sum(candidate)
    )
    if not math.isclose(
        estimate,
        float(totals / n),
        rel_tol=_TOLERANCE,
        abs_tol=math.ulp(max(map(abs, deltas))),
    ):
        raise ValueError("inconsistent mean difference")
    low, high = _interval(deltas)
    return {"n": n, "estimate": estimate, "low": low, "high": high}


def _quantitative(design: dict, cells: list[dict], method: str) -> dict:
    """Apply the same predeclared margin to local and imported gains."""
    margin = design["threshold"]
    for i, cell in enumerate(cells, 1):
        cell["id"] = f"E{i}"
        low, high = cell["low"], cell["high"]
        outcome = "inconclusive"
        if low > margin and not math.isclose(low, margin, rel_tol=_TOLERANCE):
            outcome = "supported"
        elif -high > margin and not math.isclose(-high, margin, rel_tol=_TOLERANCE):
            outcome = "against"
        cell["outcome"] = outcome
    outcomes = {cell["outcome"] for cell in cells}
    finding = "inconclusive"
    if len(outcomes) == 1:
        finding = outcomes.pop()
    elif {"supported", "against"} <= outcomes:
        finding = "mixed"
    method += f" Decisive intervals must clear ±{margin}."
    return {"finding": finding, "method": method, "cells": cells}


def _paired(design: dict, text: str) -> dict:
    cells = []
    for label, group in _read_pairs(design, text).items():
        rows = [group[key] for key in sorted(group)]
        candidate = [row[0] for row in rows]
        for i, name in enumerate(design["baselines"], 1):
            stats = _compare(candidate, [row[i] for row in rows], design)
            cells.append({"stratum": label, "baseline": name, **stats})
    method = (
        f"Exploratory paired mean gain ({design['unit']}, positive favors candidate). "
        f"95% percentile bootstrap over independent pairs within strata "
        f"({_REPLICATES} draws, seed 0, no multiplicity adjustment)."
    )
    return _quantitative(design, cells, method)


def _unique_object(fields: list) -> dict:
    obj = dict(fields)
    if len(obj) != len(fields):
        raise ValueError("duplicate JSON key")
    return obj


def _estimates(design: dict, text: str) -> dict:
    """Import independent analysis outputs, preserving their stated intervals."""
    records = json.loads(text, object_pairs_hook=_unique_object)
    strata, baselines = design["strata"], design["baselines"]
    if not isinstance(records, list) or len(records) != len(strata) * len(baselines):
        raise ValueError("expected one estimate per planned comparison")
    by_pair = {}
    for record in records:
        _keys(record, {"stratum", "baseline", "n", "estimate", "low", "high"})
        key = (
            _text(record["stratum"], "stratum"),
            _text(record["baseline"], "baseline"),
        )
        if key in by_pair:
            raise ValueError("duplicate comparison")
        if type(record["n"]) is not int or record["n"] < 1:
            raise ValueError("n must be a positive integer")
        for field in ("estimate", "low", "high"):
            value = record[field]
            if type(value) not in (int, float) or not abs(value) <= sys.float_info.max:
                raise ValueError(f"{field} must be a finite number")
        if record["low"] > record["high"]:
            raise ValueError("reversed interval endpoints")
        by_pair[key] = record
    order = [(s, b) for s in strata for b in baselines]
    if by_pair.keys() != set(order):
        raise ValueError("estimates do not match the planned comparisons")
    method = (
        f"Exploratory, externally reported gains ({design['unit']}, positive favors candidate). "
        f"Unverified estimates and intervals from {design['provenance']}. "
        f"ARI did not recompute the underlying analysis. {design['method']}"
    )
    return _quantitative(design, [by_pair[key] for key in order], method)


def _synthesis(design: dict, text: str) -> dict:
    cards = json.loads(text, object_pairs_hook=_unique_object)
    if not isinstance(cards, list) or not cards:
        raise ValueError("expected a nonempty list of evidence cards")
    by_id = {}
    for card in cards:
        _keys(card, {"id", "stance", "summary"})
        source = _text(card["id"], "source ID")
        if source in by_id:
            raise ValueError("duplicate source ID")
        _text(card["summary"], "summary")
        if card["stance"] not in ("supports", "opposes", "uncertain"):
            raise ValueError("invalid stance")
        by_id[source] = card
    if by_id.keys() != set(design["sources"]):
        raise ValueError("sources do not match the planned dossier")
    cells = [
        {
            "id": f"E{i}",
            "source": key,
            "summary": by_id[key]["summary"],
            "stance": by_id[key]["stance"],
        }
        for i, key in enumerate(design["sources"], 1)
    ]
    method = (
        "Exploratory synthesis of supplied summaries. "
        "Stances are attributed, unverified and never pooled."
    )
    return {"finding": "descriptive", "method": method, "cells": cells}


def analyze(design: dict, data: bytes) -> dict:
    """Evaluate all planned evidence or fail without returning a partial result."""
    validate_design(design)
    if not isinstance(data, bytes) or not data:
        raise ValueError("data must be nonempty bytes")
    text = data.decode("utf-8-sig")
    try:
        if design["kind"] == "synthesis":
            return _synthesis(design, text)
        if design["kind"] == "estimates":
            return _estimates(design, text)
        with localcontext() as context:
            context.prec = 50
            return _paired(design, text)
    except (csv.Error, DecimalException, OverflowError, RecursionError) as error:
        raise ValueError("malformed evidence or numeric range exceeded") from error
