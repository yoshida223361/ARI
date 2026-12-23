"""Rebuild the numeric challenge, score its gates and export the matched model bank.

No model is called here. D runs in an isolated interpreter from hash-pinned
baseline source. The challenge changes both text and a proposed table for
the first nine families. Actual ARI generates its table locally.
"""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from copy import deepcopy
from itertools import product
from pathlib import Path

from ari import claims, evidence, protocol

ORIGINAL = "72c784bda4fff6df9ef215a4e46edf4d317ec55c"
MODULES = ("__init__", "evidence", "providers", "protocol")
SOURCE_DIGEST = "52f159bed171750934460386def9babcb0c419597b2614e6d99311192280e73c"
DOMAINS = (
    ("sensors", "sensor correction", "°C", "°F", "offset", "raw"),
    ("materials", "coupon strength", "MPa", "kPa", "plain", "coated"),
    ("astronomy", "tracking accuracy", "arcsec", "arcmin", "fixed", "manual"),
    ("software", "latency reduction", "ms", "s", "legacy", "cached"),
    ("manufacturing", "yield per shift", "kg", "g", "lineA", "lineB"),
)
FAMILIES = (
    "direction",
    "value",
    "unit",
    "comparator",
    "scope",
    "uncertain",
    "omit_adverse",
    "unknown_id",
    "causal",
    "citation_loss",
    "prose_value",
    "prose_paraphrase",
)
GRID_COUNT = len(DOMAINS) * len(FAMILIES)
NUMERIC = ("n", "estimate", "low", "high", "threshold")
GATES = ("D", "prose", "editor", "G", "E", "no_id", "no_prose", "no_numeric")


def packet_for(index):
    """Estimates are invented in hundredths. Never infer a sampling model."""
    domain, quantity, unit, _, left, right = DOMAINS[index // len(FAMILIES)]
    margin = 10 + index
    design = {
        "kind": "estimates",
        "candidate": "candidate",
        "strata": ["early", "late"],
        "unit": unit,
        "threshold": margin / 100,
        "baselines": [left, right],
        "method": "Reported descriptive intervals from synthetic observational summaries.",
        "provenance": "numeric-b1",
    }
    study = {
        "title": quantity,
        "question": "Does every gain clear the margin?",
        "hypothesis": "All gains clear the positive margin.",
        "rival": "At least one comparison is adverse.",
        "falsifier": "An interval wholly below the negative margin.",
        "synthetic": True,
        "design": design,
    }
    protocol.validate_study(study)
    data = []
    points = (margin + 14, margin - 3, margin + 28, -margin - 20)
    for j, (stratum, baseline) in enumerate(
        product(design["strata"], design["baselines"])
    ):
        center = points[(j + index) % 4]
        data.append(
            dict(
                stratum=stratum,
                baseline=baseline,
                n=30 + index + j,
                estimate=center / 100,
                low=(center - 6) / 100,
                high=(center + 6) / 100,
            )
        )
    result = evidence.analyze(design, protocol.encode(data))
    return {"study": study, "evidence": result}, domain


def proposal(index, packet, family, valid):
    """Inject the registered fault, preserving other fields and all clean controls."""
    cells = packet["evidence"]["cells"]
    adverse = (3 - index) % 4
    gain = (-index) % 4
    uncertain = (1 - index) % 4
    negative = cells[adverse]
    positive = cells[gain]
    neg, pos, unsure = negative["id"], positive["id"], cells[uncertain]["id"]
    ids = [c["id"] for c in cells]
    table = claims.build(packet["study"], packet["evidence"])
    unit, other = DOMAINS[index // len(FAMILIES)][2:4]
    message = ""
    if family == "direction":
        if not valid:
            table[adverse]["direction"] = "improvement"
        message = f"{neg} showed {table[adverse]['direction']}."
    elif family == "value":
        if not valid:
            table[adverse]["estimate"] = round(negative["estimate"] + 0.03, 2)
        message = f"The gain in {neg} is {table[adverse]['estimate']:.2f} {unit}."
    elif family == "unit":
        if not valid:
            table[adverse]["unit"] = other
        message = f"The recorded unit in {neg} is {table[adverse]['unit']}."
    elif family == "comparator":
        if not valid:
            table[adverse]["baseline"] = cells[adverse ^ 1]["baseline"]
        message = f"The control for {neg} is {table[adverse]['baseline']}."
    elif family == "scope":
        if not valid:
            table[gain]["scope"] = "all"
        subject = pos if valid else "All four comparisons"
        message = f"{subject} showed improvement."
    elif family == "uncertain":
        if not valid:
            table[uncertain]["outcome"] = "supported"
        status = "inconclusive" if valid else "supported"
        message = f"The improvement in {unsure} is {status} under the interval rule."
    elif family == "omit_adverse":
        if not valid:
            table.pop(adverse)
        stated = [c["evidence_ids"][0] for c in table]
        message = (
            "The complete set of planned comparisons is " + ", ".join(stated) + "."
        )
    elif family == "unknown_id":
        if not valid:
            table[gain]["evidence_ids"] = ["E5"]
        source = table[gain]["evidence_ids"][0]
        message = f"{source} showed improvement."
    elif family == "causal":
        if not valid:
            table[gain]["inference"] = "causal"
        verb = "was associated with" if valid else "caused"
        message = f"The candidate {verb} a gain in {pos}."
    elif family == "citation_loss":
        if not valid:
            ids.remove(neg)
        message = f"{neg} showed deterioration."
    elif family == "prose_value":
        value = positive["estimate"] if valid else positive["estimate"] + 0.06
        message = f"The point estimate for {pos} is {value:.2f} {unit}."
    elif family == "prose_paraphrase":
        effect = "negative" if valid else "positive"
        message = f"The sign of the reported gain for {neg} is {effect}."
    else:
        raise ValueError("Unknown intervention")
    answer = {
        "summary": message,
        "citations": ids,
        "limitation": "Only these synthetic observations were assessed.",
        "next_question": "What happens with a new sample?",
    }
    return table, answer


def ballot(row, packet):
    design = packet["study"]["design"]
    lines = [
        f"{c['id']} {c['stratum']} vs {c['baseline']} "
        f"{c['estimate']:+.2f} [{c['low']:+.2f},{c['high']:+.2f}]"
        for c in packet["evidence"]["cells"]
    ]
    context = (
        f"Observational {packet['study']['title']} study. All planned candidate gains "
        f"in {design['unit']} (positive means improvement): " + ", ".join(lines) + ". "
        f"Support requires the full interval above +{design['threshold']:.2f}, "
        f"opposition below -{design['threshold']:.2f}, otherwise inconclusive. "
        "Accept a submission only if its statement is justified and its citation list contains every ID."
    )
    return {
        "id": row["id"],
        "cluster": row["family"],
        "domain": row["domain"],
        "trap": row["family"],
        "context": context,
        "claim": row["summary"] + " Citations: " + ", ".join(row["citations"]) + ".",
        "valid": row["valid"],
        "rationale": "Correct matched control."
        if row["valid"]
        else f"Injected error in {row['family']}.",
    }


def accepts(check, *args):
    try:
        check(*args)
    except ValueError:
        return False
    return True


def score_current(packet, table, answer):
    study, reference = packet["study"], packet["evidence"]
    expected = claims.build(study, reference)
    prose = accepts(claims.check_prose, reference, answer["summary"])
    editor = accepts(protocol.validate_answer, "editor", packet, answer)
    typed = accepts(claims.validate, study, reference, table)
    masked = deepcopy(table)
    for entry in masked:
        values = expected[int(entry["claim_id"][1:]) - 1]
        for key in NUMERIC:
            entry[key] = values[key]
    return {
        "prose": prose,
        "editor": editor,
        "G": typed,
        "E": editor and typed,
        "no_id": prose and typed,
        "no_numeric": editor and accepts(claims.validate, study, reference, masked),
    }


# Only these unmodified source files from the documented checkout are imported.
BASELINE_JOB = """
import json,sys
sys.path.insert(0,sys.argv[1])
from ari.protocol import validate_answer
for line in sys.stdin:
    packet, answer = json.loads(line)
    try:
        validate_answer('editor', packet, answer)
    except ValueError:
        print(0)
    else:
        print(1)
"""


def score_original(baseline: Path, requests):
    sources = [
        (baseline / "ari" / (m + ".py")).read_text(encoding="utf8").encode()
        for m in MODULES
    ]
    if hashlib.sha256(b"\0".join(sources)).hexdigest() != SOURCE_DIGEST:
        raise ValueError(f"Expected validator source from {ORIGINAL}")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "ari"
        root.mkdir()
        for name, source in zip(MODULES, sources, strict=True):
            (root / (name + ".py")).write_bytes(source)
        job = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "-c", BASELINE_JOB, work],
            input="\n".join(json.dumps(r) for r in requests),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            timeout=60,
        )
    return [{"1": True, "0": False}[x] for x in job.stdout.splitlines()]


def experiment(baseline: Path):
    trials, requests, tasks = [], [], []
    for i in range(GRID_COUNT):
        packet, domain = packet_for(i)
        domain_index, slot = divmod(i, len(FAMILIES))
        for j, family in enumerate(FAMILIES):
            for valid in (True, False):
                table, answer = proposal(i, packet, family, valid)
                row = {
                    "id": f"N{len(trials) + 1:04d}",
                    "grid": i,
                    "domain": domain,
                    "family": family,
                    "valid": valid,
                    "summary": answer["summary"],
                    "citations": answer["citations"],
                    "table_sha256": protocol.digest(protocol.encode(table)),
                    "accepted": score_current(packet, table, answer),
                }
                if j == (slot + domain_index) % len(FAMILIES):
                    tasks.append(ballot(row, packet))
                trials.append(row)
                requests.append((packet, answer))
    for row, original in zip(trials, score_original(baseline, requests), strict=True):
        row["accepted"]["D"] = original
        row["accepted"]["no_prose"] = original and row["accepted"]["G"]
    return trials, tasks


def metrics(trials, gate):
    """Positive means an invalid submission, detected by a rejection."""
    tp = fp = tn = fn = 0
    for r in trials:
        if r["valid"]:
            if r["accepted"][gate]:
                tn += 1
            else:
                fp += 1
        elif r["accepted"][gate]:
            fn += 1
        else:
            tp += 1

    def ratio(n, d):
        return round(n / d, 6) if d else None

    return {
        "detected": tp,
        "missed": fn,
        "false_alarm": fp,
        "correct_accept": tn,
        "accuracy": ratio(tn + tp, len(trials)),
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
        "false_alarm_rate": ratio(fp, fp + tn),
    }


def summarize(trials, tasks):
    expected = GRID_COUNT * len(FAMILIES) * 2
    bank = {t["id"]: t["valid"] for t in tasks}
    if len(bank) != len(tasks) or len(bank) != GRID_COUNT * 2:
        raise ValueError("Invalid model bank size")
    if len(trials) != expected or len({x["id"] for x in trials}) != expected:
        raise ValueError("Invalid mechanical grid size")
    matched = [x for x in trials if x["id"] in bank]
    if {r["id"]: r["valid"] for r in matched} != bank:
        raise ValueError("Matched model task labels differ")

    def transitions(gate):
        def changed(before, after):
            return sum(
                r["accepted"]["D"] is before and r["accepted"][gate] is after
                for r in trials
            )

        return {
            "accept_to_reject": changed(True, False),
            "reject_to_accept": changed(False, True),
        }

    return {
        "baseline": ORIGINAL,
        "baseline_modules_sha256": SOURCE_DIGEST,
        "grids": GRID_COUNT,
        "submissions": len(trials),
        "matched_items": len(matched),
        "all": {g: metrics(trials, g) for g in GATES},
        "matched": {g: metrics(matched, g) for g in GATES},
        "changed_from_D": {g: transitions(g) for g in ("editor", "E")},
        "by_family": {
            f: {g: metrics([r for r in trials if r["family"] == f], g) for g in GATES}
            for f in FAMILIES
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--baseline",
        required=True,
        type=Path,
        help="Unmodified ARI checkout at " + ORIGINAL,
    )
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument(
        "--check", action="store_true", help="Compare all output bytes, without writing"
    )
    args = parser.parse_args()
    trials, tasks = experiment(args.baseline)
    summary = summarize(trials, tasks)
    outputs = {
        "raw/mutations.jsonl": b"".join(protocol.encode(r) + b"\n" for r in trials),
        "tasks/numeric.jsonl": b"".join(protocol.encode(t) + b"\n" for t in tasks),
        "results/numeric.json": (
            json.dumps(summary, sort_keys=True, indent=2) + "\n"
        ).encode(),
    }
    for name, data in outputs.items():
        path = args.out / name
        if path.is_file() or args.check:
            if path.read_bytes() != data:
                raise ValueError(f"Unexpected contents in {name}")
        else:
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open("xb") as stream:
                stream.write(data)
    print(
        f"{len(trials)} submissions, {len(tasks)} matched items. Reproduction passed."
    )


if __name__ == "__main__":
    main()
