"""Generate the offline replay from the five named synthetic inputs, without a model."""

import argparse
import csv
import io
import json
import tempfile
from pathlib import Path

from ari import archive, claims, engine, protocol

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parent / "examples"
CASES = (
    ("sensors", "sensors", "sensors.csv"),
    ("next", "sensors", "sensors-next.csv"),
    ("materials", "materials", "materials.csv"),
    ("astronomy", "astronomy", "estimates.json"),
    ("ecology", "ecology", "observations.json"),
)


def regression(record: dict) -> dict:
    """Check the injected false statement separately from the scripted study."""
    bad = "All four comparisons showed improvement."
    response = {**record["synthesis"], "summary": bad}
    try:
        protocol.validate_answer("editor", record, response)
    except ValueError as error:
        if "direction" not in str(error):
            raise
    else:
        raise ValueError("An incorrect universal claim passed review")

    altered = [dict(c) for c in record["claims"]]
    altered[-1]["direction"] = "improvement"
    try:
        claims.validate(record["study"], record["evidence"], altered)
    except ValueError as error:
        if "C4" not in str(error) or "direction" not in str(error):
            raise
    else:
        raise ValueError("An incorrect structured claim passed review")
    return {
        "summary": bad,
        "citations": response["citations"],
        "rejected": True,
        "alteredClaim": altered[-1]["claim_id"],
        "rejectedField": "direction",
    }


def generate() -> dict:
    records: dict[str, dict] = {}
    with tempfile.TemporaryDirectory() as scratch:
        for name, plan, filename in CASES:
            study = archive.load(EXAMPLES / f"{plan}.json")
            data = (EXAMPLES / filename).read_bytes()
            if study.get("synthetic") is not True:
                raise ValueError("Only synthetic studies may be included")
            root = Path(scratch) / name
            parent = Path(scratch) / "sensors" if name == "next" else None
            engine.run(study, data, root, parent=parent)
            result = engine.verify(root, data)
            if name == "next" and (
                result["parent"]["seal"] != records["sensors"]["seal"]
                or result["parent"]["same_input"]
            ):
                raise ValueError("Invalid handoff")
            rows = (
                list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
                if filename.endswith(".csv")
                else json.loads(data)
            )
            records[name] = {**result, "input": filename, "rows": rows}
    return {"records": records, "injection": regression(records["sensors"])}


def javascript() -> bytes:
    payload = json.dumps(
        generate(), ensure_ascii=False, sort_keys=True, allow_nan=False
    )
    return ("window.ARI_REPLAY = " + payload.replace("<", r"\u003c") + ";\n").encode()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="detect a stale replay")
    args = parser.parse_args()
    output = HERE / "records.js"
    content = javascript()
    if args.check:
        if not output.exists() or output.read_bytes() != content:
            raise SystemExit("Replay is stale. Run python -m demo.prepare")
        print("Five synthetic records and regression checks match")
    else:
        output.write_bytes(content)


if __name__ == "__main__":
    main()
