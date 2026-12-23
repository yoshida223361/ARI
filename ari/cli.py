"""Command-line interface for the research pipeline and its offline audits."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__, archive, engine, lab


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        prog="ari", description="ARI - Autonomous Research Institute"
    )
    cli.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = cli.add_subparsers(dest="command", required=True)
    run = commands.add_parser(
        "run", help="start or resume a study (scripted offline by default)"
    )
    run.add_argument("study", type=Path, help="JSON study specification")
    run.add_argument(
        "data", type=Path, help="paired CSV, estimates JSON or source summaries JSON"
    )
    run.add_argument(
        "-o", "--out", required=True, type=Path, help="dedicated run directory"
    )
    run.add_argument("--team", type=Path, help="JSON role and model assignments")
    run.add_argument(
        "--allow-models",
        action="store_true",
        help="allow provider calls and potential charges",
    )
    run.add_argument("--parent", type=Path, help="verified prior run directory")
    run.add_argument(
        "--until", choices=engine.STAGES, default="complete", help="pause after a stage"
    )
    series = commands.add_parser(
        "series", help="repeat a fixed study on successive inputs"
    )
    series.add_argument("study", type=Path)
    series.add_argument("inputs", nargs="+", type=Path, help="ordered input files")
    series.add_argument("-o", "--out", required=True, type=Path)
    series.add_argument("--team", type=Path)
    series.add_argument(
        "--allow-models",
        action="store_true",
        help="allow up to four provider calls per round in this invocation",
    )
    check = commands.add_parser(
        "verify", help="check a completed run without calling models"
    )
    check.add_argument("out", type=Path)
    check.add_argument(
        "--data", type=Path, help="also replay local analysis from the original input"
    )
    status = commands.add_parser(
        "status", help="show checkpoint progress without modifying a run"
    )
    status.add_argument("out", type=Path)
    library = commands.add_parser(
        "list", help="browse or search completed records offline"
    )
    library.add_argument(
        "directory", type=Path, help="directory containing run directories"
    )
    library.add_argument(
        "--search", default="", help="match the title, question or interpretation"
    )
    history = commands.add_parser(
        "history", help="trace verified parent and child studies"
    )
    history.add_argument(
        "paths", nargs="+", type=Path, help="run folders in chronological order"
    )
    lab_cli = commands.add_parser(
        "explore", help="bounded adaptive study on synthetic paired inputs"
    )
    lab_cli.add_argument("study", type=Path)
    lab_cli.add_argument("inputs", type=Path, nargs="+")
    lab_cli.add_argument("-o", "--out", type=Path, required=True)
    lab_cli.add_argument("--rounds", default=3, type=int)
    lab_cli.add_argument(
        "--seconds", default=60, type=int, help="soft limit between rounds"
    )
    lab_cli.add_argument(
        "--max-calls",
        default=0,
        type=int,
        help="reserve four calls per unfinished live round",
    )
    lab_cli.add_argument("--max-rows", default=2000, type=int)
    lab_cli.add_argument("--max-cells", default=16, type=int)
    lab_cli.add_argument("--team", type=Path)
    lab_cli.add_argument("--allow-models", action="store_true")
    replay = commands.add_parser(
        "verify-loop", help="replay adaptive choices and check original CSV files"
    )
    replay.add_argument("out", type=Path)
    replay.add_argument("inputs", nargs="+", type=Path)
    return cli


def _library(directory: Path, search: str) -> None:
    matched = 0
    for root in sorted(directory.iterdir()):
        if root.is_symlink() or not (root / "manifest.json").is_file():
            continue
        record = engine.verify(root)
        study = record["study"]
        text = " ".join(
            [study["title"], study["question"], record["synthesis"]["summary"]]
        )
        if search.casefold() not in text.casefold():
            continue
        matched += 1
        print(
            record["id"],
            record["evidence"]["finding"],
            record["decision"],
            study["title"],
            root,
            sep=" | ",
        )
    print(f"{matched} verified record(s)")


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "verify-loop":
            print(
                f"Verified {len(lab.verify_loop(args.out, args.inputs))} adaptive round(s)"
            )
            return 0
        if args.command == "history":
            print(
                json.dumps(
                    lab.history([engine.verify(path) for path in args.paths]), indent=2
                )
            )
            return 0
        if args.command == "list":
            _library(args.directory, args.search)
            return 0
        if args.command == "status":
            print(f"Last completed phase: {archive.phase(args.out)}")
            return 0
        if args.command == "verify":
            data = args.data.read_bytes() if args.data else None
            record = engine.verify(args.out, data)
            print(
                "Verified artifacts and replayed evidence"
                if data is not None
                else "Verified artifacts"
            )
        else:
            team = archive.load(args.team) if args.team else None
            if args.allow_models and team is None:
                raise ValueError("--allow-models requires --team")
            print(
                "Using configured providers"
                if team is not None
                else "Scripted demo - zero model calls"
            )
            if args.command == "explore":
                result = lab.explore(
                    archive.load(args.study),
                    args.inputs,
                    args.out,
                    team=team,
                    rounds=args.rounds,
                    seconds=args.seconds,
                    max_calls=args.max_calls,
                    max_rows=args.max_rows,
                    max_cells=args.max_cells,
                    allow_models=args.allow_models,
                )
                print(json.dumps(result, indent=2))
                return 2 if result["stop"] == "invalid" else 0
            if args.command == "series":
                records = engine.series(
                    archive.load(args.study),
                    args.inputs,
                    args.out,
                    team=team,
                    allow_models=args.allow_models,
                )
                for i, item in enumerate(records, 1):
                    print(
                        f"round-{i:03d}",
                        item["id"],
                        item["evidence"]["finding"],
                        item["decision"],
                    )
                if records[-1]["decision"] == "invalid":
                    print("Series halted after an invalid review.", file=sys.stderr)
                    return 2
                return 0
            record = engine.run(
                archive.load(args.study),
                args.data.read_bytes(),
                args.out,
                team=team,
                allow_models=args.allow_models,
                parent=args.parent,
                until=args.until,
            )
        print(f"Study {record['id']} - {archive.phase(args.out)}")
        if "evidence" in record:
            print(f"Finding: {record['evidence']['finding']}")
        if "decision" in record:
            print(f"Review: {record['decision']}")
        if "seal" in record:
            print(f"Seal: {record['seal']}\nReport: {args.out / 'report.html'}")
        return 0
    except (OSError, ValueError, RecursionError) as error:
        print(f"ari: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrupted. Resume with the same command.", file=sys.stderr)
        return 130
