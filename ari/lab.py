"""A bounded follow-up loop for synthetic paired experiments."""

import csv
import io
import time
from pathlib import Path

from . import archive, engine, protocol
from .protocol import digest, encode


def key(study):
    """Exact scientific specification, ignoring only the presentation title."""
    return digest(encode({k: v for k, v in study.items() if k != "title"}))


def history(records):
    seen = set()
    opposed = set()
    effects = {}
    result = []
    by_seal = {}
    for record in records:
        study = record["study"]
        experiment = key(study)
        sample = record["data_sha256"]
        previous = by_seal.get((record["parent"] or {}).get("seal"))
        adverse = []
        conflict = []
        for cell in record["evidence"]["cells"]:
            if cell.get("outcome") == "against":
                adverse.append(cell["id"])
            if cell.get("outcome") not in ("supported", "against"):
                continue
            index = (experiment, cell["stratum"], cell["baseline"])
            sign = cell["outcome"]
            if any(old != sign for old in effects.get(index, ())):
                conflict.append(cell["id"])
            effects.setdefault(index, set()).add(sign)
        relation = "initial"
        if record["parent"]:
            relation = "unresolved_parent"
            if previous is not None:
                if sample == previous["data_sha256"]:
                    relation = "same_input"
                elif key(previous["study"]) == experiment:
                    relation = "replication_candidate"
                else:
                    relation = "derived"
        result.append(
            {
                "id": record["id"],
                "seal": record["seal"],
                "relation": relation,
                "parent": record["parent"],
                "hypothesis": study["hypothesis"],
                "duplicate": (experiment, sample) in seen,
                "adverse": adverse,
                "revisits_adverse_design": experiment in opposed,
                "conflicting_cells": conflict,
                "open_question": record["synthesis"]["next_question"],
            }
        )
        seen.add((experiment, sample))
        by_seal[record["seal"]] = record
        if adverse:
            opposed.add(experiment)
    return result


def rank(options, seen, adverse, *, memory=True, inherit_negative=True):
    """Exclude exact design/sample repeats and discount previously challenged plans."""
    ranked = []
    for option in options:
        duplicate = memory and (option["design"], option["source"]) in seen
        risk = memory and inherit_negative and option["design"] in adverse
        eligible = option["available"] and not duplicate
        score = option["value"] - (3 if risk else 0)
        ranked.append(
            {
                **option,
                "duplicate": duplicate,
                "prior_adverse": risk,
                "eligible": eligible,
                "score": score,
            }
        )
    return sorted(
        ranked, key=lambda row: (not row["eligible"], -row["score"], row["name"])
    )


def _challenge(study, comparator):
    d = study["design"]
    baseline = [d["candidate"], *(x for x in d["baselines"] if x != comparator)]
    return {
        "title": f"Challenge with {comparator} as the candidate",
        "question": f"Does {comparator} clear the margin against all other methods in every stratum?",
        "hypothesis": f"{comparator} improves over each planned control beyond the practical threshold.",
        "rival": "The earlier adverse comparison was specific to one stratum.",
        "falsifier": "A decisive loss to any control contradicts the universal improvement.",
        "synthetic": True,
        "design": {**d, "candidate": comparator, "baselines": baseline},
    }


def _reorder(data, original, study):
    old = original["design"]
    new = study["design"]
    rows = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    columns = ["id", "stratum", old["candidate"], *old["baselines"]]
    if next(rows, None) != columns:
        raise ValueError("Unexpected source columns")
    target = ["id", "stratum", new["candidate"], *new["baselines"]]
    if columns == target:
        return data
    order = [columns.index(c) for c in target]
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(target)
    for row in rows:
        if len(row) != len(columns):
            raise ValueError("Incomplete input")
        writer.writerow([row[i] for i in order])
    return output.getvalue().encode()


def propose(record, last_sample, new_sample, seen, adverse):
    study = record["study"]
    weakest = min(record["evidence"]["cells"], key=lambda c: c["estimate"])
    rival = _challenge(study, weakest["baseline"])
    choices = [
        ("repeat", study, last_sample, 10),
        ("replication_candidate", study, new_sample, 8),
        ("challenge", rival, new_sample, 7 if weakest["outcome"] == "against" else 4),
    ]
    options = [
        dict(
            name=name,
            design=key(plan),
            study=plan,
            source=sample,
            value=value,
            available=sample is not None,
        )
        for name, plan, sample, value in choices
    ]
    return {
        "prior_seal": record["seal"],
        "open_question": record["synthesis"]["next_question"],
        "trigger": weakest["id"],
        "options": rank(options, seen, adverse),
    }


def explore(
    study: dict,
    inputs: list[Path],
    root: Path,
    *,
    rounds=3,
    seconds=60,
    max_calls=0,
    max_rows=2000,
    max_cells=16,
    team=None,
    allow_models=False,
):
    """Reserve bounded work before each run. Time limits are between rounds."""
    start = time.monotonic()
    protocol.validate_study(study)
    protocol.routes(team)
    if (
        not study["synthetic"]
        or study["design"]["kind"] != "paired"
        or "hypothesis" not in study
    ):
        raise ValueError("Use a fully specified synthetic paired study")
    if not inputs or min(rounds, seconds, max_rows, max_cells) <= 0 or max_calls < 0:
        raise ValueError("Invalid inputs or budget")
    design = study["design"]
    if len(design["strata"]) * len(design["baselines"]) > max_cells:
        raise ValueError("Comparison budget exceeded")
    if team is not None and not allow_models:
        raise ValueError("Model calls require explicit permission")
    if len(inputs) > 100 or any(path.stat().st_size > 4_000_000 for path in inputs):
        raise ValueError("Input size limit exceeded")
    archive.check_destination(root)
    if root.exists() and any(
        p.name != "schedule" and not p.name.startswith("round-") for p in root.iterdir()
    ):
        raise ValueError("Use a dedicated loop directory")
    samples = [digest(p.read_bytes()) for p in inputs]
    if len(set(samples)) != len(samples):
        raise ValueError("Provide distinct sample files")
    registration = {
        "study": study,
        "sources": samples,
        "team": digest(encode(team)),
        "revision": engine._revision(),
        "scheduler": digest(Path(__file__).read_text(encoding="utf8").encode()),
    }
    seen: set[tuple[str, str]] = set()
    adverse: set[str] = set()
    latest = None
    records: list[dict] = []
    remaining = max_calls
    stop = "round_limit"
    with archive.writer(root / "schedule"):
        archive.store(
            root / "schedule" / "registration.json", archive.pretty(registration)
        )
        for i in range(min(rounds, len(inputs))):
            folder = root / f"round-{i + 1:03d}"
            done = (folder / "manifest.json").exists()
            if not done and time.monotonic() - start >= seconds:
                stop = "time_limit"
                break
            if team and not done:
                if remaining < 4:
                    stop = "call_limit"
                    break
                remaining -= 4
            data = inputs[i].read_bytes()
            if digest(data) != samples[i] or data.count(b"\n") > max_rows + 1:
                raise ValueError("Input changed or row budget exceeded")
            if not records:
                plan = study
                decision = {"source": samples[i], "chosen": "initial", "study": plan}
            else:
                decision = propose(
                    records[-1], samples[i - 1], samples[i], seen, adverse
                )
                choice = decision["options"][0]
                if not choice["eligible"] or choice["source"] != samples[i]:
                    stop = "no_candidate"
                    break
                plan = choice["study"]
                decision.update(source=samples[i], chosen=choice["name"])
            # Keep decisions in a sibling directory. Study folders remain sealed.
            decision_dir = root / f"round-{i + 1:03d}-plan"
            with archive.writer(decision_dir):
                archive.store(
                    decision_dir / "registration.json", archive.pretty(decision)
                )
            if (
                sum(
                    1
                    for _ in csv.reader(
                        io.StringIO(data.decode("utf-8-sig"), newline="")
                    )
                )
                - 1
                > max_rows
            ):
                raise ValueError("Row budget exceeded")
            result = engine.run(
                plan,
                _reorder(data, study, plan),
                folder,
                parent=latest,
                team=team,
                allow_models=allow_models,
            )
            records.append(result)
            latest = folder
            seen.add((key(plan), samples[i]))
            if any(c["outcome"] == "against" for c in result["evidence"]["cells"]):
                adverse.add(key(plan))
            if result["decision"] == "invalid":
                stop = "invalid"
                break
        else:
            if len(inputs) <= rounds:
                stop = "inputs_exhausted"
    return {
        "stop": stop,
        "rounds": history(records),
        "reserved_calls": max_calls - remaining,
    }


def verify_loop(root: Path, inputs: list[Path]) -> list[dict]:
    """Replay candidate selection and recover each projected input from the originals."""
    schedule = archive.load(root / "schedule" / "registration.json")
    original = schedule["study"]
    if (
        schedule["revision"] != engine._revision()
        or schedule["scheduler"]
        != digest(Path(__file__).read_text(encoding="utf8").encode())
        or schedule["sources"] != [digest(p.read_bytes()) for p in inputs]
    ):
        raise ValueError("Different scheduler, implementation or ordered input")
    records: list[dict] = []
    seen: set[tuple[str, str]] = set()
    adverse: set[str] = set()
    for i, path in enumerate(inputs):
        folder = root / f"round-{i + 1:03d}"
        meta = root / f"round-{i + 1:03d}-plan"
        if not folder.exists() and not meta.exists():
            if any(
                (root / f"round-{j + 1:03d}").exists()
                for j in range(i + 1, len(inputs))
            ):
                raise ValueError("Missing earlier round")
            break
        source = schedule["sources"][i]
        if not i:
            plan = original
            decision = {"source": source, "chosen": "initial", "study": plan}
            parent = None
        else:
            decision = propose(
                records[-1], schedule["sources"][i - 1], source, seen, adverse
            )
            choice = decision["options"][0]
            if not choice["eligible"] or choice["source"] != source:
                raise ValueError("Ineligible choice")
            plan = choice["study"]
            decision.update(source=source, chosen=choice["name"])
            parent = records[-1]["seal"]
        archive.store(
            meta / "registration.json", archive.pretty(decision), readonly=True
        )
        data = path.read_bytes()
        if digest(data) != source:
            raise ValueError("Input changed during replay")
        result = engine.verify(folder, _reorder(data, original, plan))
        registered = archive.load(folder / "registration.json")
        if (
            result["study"] != plan
            or (result["parent"] or {}).get("seal") != parent
            or registered["team_sha256"] != schedule["team"]
        ):
            raise ValueError("Study or lineage mismatch")
        records.append(result)
        seen.add((key(plan), source))
        if any(c["outcome"] == "against" for c in result["evidence"]["cells"]):
            adverse.add(key(plan))
    if not records:
        raise ValueError("No completed studies to verify")
    return history(records)
