"""Generate bounded, descriptive statements from the frozen design and evidence."""

import math
import re
import unicodedata
from collections import Counter
from itertools import product

from .evidence import validate_design


def _number(value: object) -> bool:
    try:
        return (
            isinstance(value, int | float)
            and not isinstance(value, bool)
            and math.isfinite(value)
        )
    except OverflowError:
        return False


def _direction(value: float) -> str:
    if value == 0:
        return "unchanged"
    return "improvement" if value > 0 else "deterioration"


def _numeric(design: dict, cell: dict, comparison: tuple[str, str]) -> dict:
    if (cell["stratum"], cell["baseline"]) != comparison:
        raise ValueError("Evidence comparison differs from the planned order")
    n, estimate, low, high = (cell[k] for k in ("n", "estimate", "low", "high"))
    if type(n) is not int or n < (5 if design["kind"] == "paired" else 1):
        raise ValueError("Invalid sample size")
    if not all(_number(v) for v in (estimate, low, high)) or low > high:
        raise ValueError("Invalid estimate or interval")

    # Independently recheck the interval rule. The point sign alone is insufficient.
    threshold = design["threshold"]
    outcome = "inconclusive"
    if low > threshold and not math.isclose(low, threshold, rel_tol=1e-12):
        outcome = "supported"
    elif high < -threshold and not math.isclose(high, -threshold, rel_tol=1e-12):
        outcome = "against"
    if cell["outcome"] != outcome:
        raise ValueError("Evidence decision contradicts the interval and threshold")
    return {
        "scope": "cell",
        "target": design["candidate"],
        "stratum": cell["stratum"],
        "baseline": cell["baseline"],
        "n": n,
        "estimate": estimate,
        "unit": design["unit"],
        "direction": _direction(estimate),
        "low": low,
        "high": high,
        "threshold": threshold,
        "outcome": outcome,
        "limitation": (
            "Assumes independent pairs. Exploratory intervals omit multiplicity adjustment."
            if design["kind"] == "paired"
            else "Reported estimates and intervals. Upstream calculations are unverified."
        ),
    }


def _source(cell: dict, source: str) -> dict:
    if cell["source"] != source or cell["stance"] not in (
        "supports",
        "opposes",
        "uncertain",
    ):
        raise ValueError("Unplanned source or unknown stance")
    if not isinstance(cell["summary"], str) or not cell["summary"].strip():
        raise ValueError("Missing source summary")
    return {
        "scope": "source",
        "source": source,
        "summary": cell["summary"],
        "stance": cell["stance"],
        "outcome": "descriptive",
        "limitation": "Attribution only. ARI has not verified the original source.",
    }


def build(study: dict, evidence: dict) -> list[dict]:
    """Bind exactly one local claim to each planned comparison or source."""
    try:
        design, cells = study["design"], evidence["cells"]
        validate_design(design)
        qualitative = design["kind"] == "synthesis"
        if qualitative:
            order = design["sources"]
        else:
            order = product(design["strata"], design["baselines"])
        result = []
        for i, (cell, item) in enumerate(zip(cells, order, strict=True), 1):
            if cell["id"] != f"E{i}":
                raise ValueError("Evidence IDs must follow the frozen plan")
            detail = (
                _source(cell, item) if qualitative else _numeric(design, cell, item)
            )
            result.append(
                {
                    "claim_id": f"C{i}",
                    "evidence_ids": [cell["id"]],
                    "generated_by": "ari",
                    "inference": "descriptive",
                    **detail,
                }
            )
        outcomes = {claim["outcome"] for claim in result}
        if len(outcomes) == 1:
            finding = next(iter(outcomes))
        elif {"supported", "against"} <= outcomes:
            finding = "mixed"
        else:
            finding = "inconclusive"
        if evidence["finding"] != finding:
            raise ValueError("Aggregate finding contradicts the planned comparisons")
        return result
    except (KeyError, TypeError) as error:
        raise ValueError("Malformed plan or evidence") from error


def validate(study: dict, evidence: dict, claims: list[dict]) -> None:
    """Compare decoded JSON exactly, including field types, coverage and order."""
    expected = build(study, evidence)
    if type(claims) is not list or len(claims) != len(expected):
        raise ValueError("Expected one claim per planned comparison or source")
    for actual, target in zip(claims, expected, strict=True):
        if type(actual) is not dict or actual.keys() != target.keys():
            raise ValueError(f"Unexpected fields for {target['claim_id']}")
        for key, value in target.items():
            # Python equality alone treats True and 1 as equal.
            if type(actual[key]) is not type(value) or actual[key] != value:
                raise ValueError(f"{target['claim_id']} differs from evidence in {key}")


def conclusion(study: dict, evidence: dict) -> str:
    """Summarize the entire comparison grid, retaining the least favorable gain."""
    statements = build(study, evidence)
    count = len(statements)
    if statements[0]["scope"] == "source":
        if count == 1:
            return "ARI recorded one supplied source summary. No effect was estimated."
        return (
            f"ARI recorded {count} supplied source summaries. "
            "Their stances are attributed separately. No effect was estimated."
        )
    counts = Counter(c["outcome"] for c in statements)
    least = min(statements, key=lambda claim: claim["estimate"])
    tally = (
        f"Of {count} planned comparisons, {counts['supported']} cleared the "
        f"positive margin and {counts['against']} fell entirely below the negative margin."
    )
    if count == 1:
        tally = {
            "supported": "The interval cleared the positive margin.",
            "against": "The interval fell entirely below the negative margin.",
            "inconclusive": "The interval did not clear either margin.",
        }[least["outcome"]]
    elif counts["inconclusive"] == 1:
        tally += " One comparison was inconclusive."
    elif counts["inconclusive"]:
        tally += f" {counts['inconclusive']} comparisons were inconclusive."
    rank = "lowest " if count > 1 else ""
    return (
        f"{tally} The {rank}signed gain for {least['target']} was "
        f"{least['estimate']:+.6g} {least['unit']} against {least['baseline']} "
        f"in {least['stratum']} ({least['evidence_ids'][0]}, "
        f"{least['direction']}, interval [{least['low']:+.6g}, {least['high']:+.6g}])."
    )


# This is a narrow guard on direct assertions in editorial prose, never a
# semantic proof. Avoid guessing at negations, exceptions or hypothetical claims.
_DIRECT = re.compile(
    r"^(?P<subject>e[1-9]\d*|(?:all|both|every)(?:\s+(?:\d+|two|three|four|five|six))?"
    r"\s+(?:comparisons?|conditions?|tests?|cases?))\s+"
    r"(?:(?:show(?:s|ed)?|reported|demonstrated|was|is|were|are)\s+)?"
    r"(?:(?:an?|smaller|small|slight|modest|clear|significant)\s+)*"
    r"(?P<effect>improved|improvement|gain|worsened|deterioration|loss)\b"
)
_DIRECT_JA = re.compile(
    r"^(?P<subject>e[1-9]\d*|(?:全|すべての|全ての)(?:\d+|[一二三四五六])?"
    r"(?:つの|件の)?(?:比較|条件|試験|件)|(?:\d+|[一二三四五六])(?:つの比較|件|条件)(?:全て|すべて))"
    r"(?:では|で|は|が|において|とも)?(?:わずかに|僅かに)?"
    r"(?P<effect>改善|悪化)(?:した|しています|したといえる|が見られた|幅が小さい)?$"
)


def check_prose(evidence: dict, summary: str) -> None:
    """Reject a limited set of explicit direction reversals in EN/JA prose."""
    cells = {c["id"].lower(): c for c in evidence["cells"] if "estimate" in c}
    if not cells:
        return
    text = unicodedata.normalize("NFKC", summary).casefold()
    for sentence in re.split(r"[。.!?\n]", text):
        sentence = sentence.strip()
        if re.search(r"\b(?:except|unless|but|excluding|if|not)\b", sentence):
            continue
        match = _DIRECT.match(sentence) or _DIRECT_JA.match(sentence.replace(" ", ""))
        if match is None:
            continue
        subject = match["subject"]
        direction = (
            "deterioration"
            if match["effect"] in {"worsened", "deterioration", "loss", "悪化"}
            else "improvement"
        )
        if subject.startswith("e") and subject[1:].isdigit():
            if subject not in cells:
                raise ValueError("Editor named an unknown comparison")
            selected = [cells[subject]]
        elif subject.startswith("both") and len(cells) != 2:
            continue
        else:
            selected = list(cells.values())
        if any(_direction(cell["estimate"]) != direction for cell in selected):
            raise ValueError("Editor direction contradicts a recorded point estimate")
