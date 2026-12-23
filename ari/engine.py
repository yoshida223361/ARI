"""Research pipeline. Only the four named roles can invoke a provider."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import __version__, archive, claims, evidence, protocol, report
from .protocol import DECISIONS, REVIEWERS, THEORY, digest, encode

STAGES = ("plan", "evidence", "reviews", "complete")


def _revision() -> str:
    """Bind in-progress runs to the implementation, independent of checkout paths."""
    modules = (
        "archive",
        "claims",
        "engine",
        "evidence",
        "protocol",
        "providers",
        "report",
    )
    return digest(
        encode(
            {
                m: digest(
                    Path(__file__)
                    .with_name(f"{m}.py")
                    .read_text(encoding="utf-8")
                    .encode()
                )
                for m in modules
            }
        )
    )


def _parent(path: Path, data_sha: str) -> dict:
    prior = verify(path)
    if prior["decision"] == "invalid":
        raise ValueError("An invalid study cannot seed a follow-up")
    return {
        "id": prior["id"],
        "seal": prior["seal"],
        "decision": prior["decision"],
        "finding": prior["evidence"]["finding"],
        "limitation": prior["synthesis"]["limitation"],
        "next_question": prior["synthesis"]["next_question"],
        "same_input": prior["data_sha256"] == data_sha,
    }


def _index(cells: list, reviews: dict, synthesis: dict) -> dict:
    authors = {**reviews, "editor": synthesis}
    return {
        cell["id"]: {
            "pointer": f"/evidence/cells/{i}",
            "sha256": digest(encode(cell)),
            "cited_by": [
                name
                for name, item in authors.items()
                if cell["id"] in item["citations"]
            ],
        }
        for i, cell in enumerate(cells)
    }


def _pipeline(
    root: Path,
    registration: dict,
    data: bytes | None,
    team: dict | None,
    until: str,
    *,
    readonly: bool,
) -> dict:
    def role(name: str, packet: dict) -> dict:
        try:
            result = archive.step(
                root,
                name,
                protocol.prompt(name, packet).encode(),
                lambda: protocol.ask(name, packet, team),
                readonly=readonly,
            )
            protocol.validate_answer(name, packet, result)
            return result
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from error

    study = registration["study"]
    parent = registration["parent"]
    run_id = digest(encode(registration))[:16]
    initial = {"study": study, "parent": parent}
    proposal = role("planner", initial)
    study = {**study, **{k: v for k, v in proposal.items() if k in THEORY}}
    plan = {k: v for k, v in proposal.items() if k not in THEORY}
    packet = {"study": study, "parent": parent, "plan": plan}
    if until == "plan":
        return {"id": run_id, **packet}

    def compute() -> dict:
        if data is None:
            raise ValueError("Input required for computation")
        return evidence.analyze(study["design"], data)

    receipt = archive.step(
        root, "evidence", encode({"run": run_id, **packet}), compute, readonly=readonly
    )
    if readonly and data is not None and encode(receipt) != encode(compute()):
        raise ValueError("Replay differs from the saved evidence")
    packet["evidence"] = receipt
    # Derived statements are local output, independent of model prompts and answers.
    checked = {
        "claims": claims.build(study, receipt),
        "conclusion": claims.conclusion(study, receipt),
        "theory_source": "planner" if THEORY.intersection(proposal) else "study",
    }
    if until == "evidence":
        return {"id": run_id, **packet, **checked}

    # Identical packet, independent requests. No mutable conversation or peer replies.
    # Validate any already-saved review before dispatching a missing peer.
    cached = {
        name: role(name, packet)
        for name in REVIEWERS
        if (root / f"{name}.json").exists()
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = {
            name: pool.submit(role, name, packet)
            for name in REVIEWERS
            if name not in cached
        }
        reviews = {
            name: cached[name] if name in cached else jobs[name].result()
            for name in REVIEWERS
        }
    decision = max((r["decision"] for r in reviews.values()), key=DECISIONS.index)
    reviewed = {**packet, "reviews": reviews, "decision": decision}
    if until == "reviews":
        return {"id": run_id, **reviewed, **checked}

    synthesis = role("editor", reviewed)
    record = {
        "id": run_id,
        "data_sha256": registration["data_sha256"],
        "routes": registration["routes"],
        **reviewed,
        **checked,
        "narrative_status": "unverified",
        "synthesis": synthesis,
        "references": _index(receipt["cells"], reviews, synthesis),
    }
    archive.store(root / "record.json", archive.pretty(record), readonly=readonly)
    archive.store(
        root / "report.html", report.render(record).encode(), readonly=readonly
    )
    return {**record, "seal": archive.manifest(root, readonly=readonly)}


def verify(root: Path, data: bytes | None = None) -> dict:
    """Audit a completed run without a provider. Optionally recompute the evidence."""
    if archive.phase(root) != "complete":
        raise ValueError("Incomplete run. Resume it with the original arguments")
    archive.manifest(root, readonly=True)
    registration = archive.load(root / "registration.json")
    if (
        registration["revision"] != _revision()
        or registration["version"] != __version__
    ):
        raise ValueError("Verification requires the original ARI revision")
    if data is not None and digest(data) != registration["data_sha256"]:
        raise ValueError("Input fingerprint differs from the registered data")
    protocol.validate_study(registration["study"])
    return _pipeline(root, registration, data, None, "complete", readonly=True)


def run(
    study: dict,
    data: bytes,
    root: Path,
    *,
    team: dict | None = None,
    allow_models: bool = False,
    parent: Path | None = None,
    until: str = "complete",
) -> dict:
    """Register or resume. Data is fingerprinted before planning and analyzed locally."""
    if team is not None and not allow_models:
        raise ValueError(
            "Review provider settings and data sharing before using --allow-models"
        )
    if until not in STAGES:
        raise ValueError("Unknown stopping point")
    protocol.validate_study(study)
    if team is None and "hypothesis" not in study:
        raise ValueError("Supply hypothesis, rival and falsifier for scripted mode")
    routes = protocol.routes(team)
    data_sha = digest(data)
    registration = {
        "study": study,
        "version": __version__,
        "revision": _revision(),
        "routes": routes,
        "team_sha256": digest(encode(team)),
        "data_sha256": data_sha,
        "parent": _parent(parent, data_sha) if parent is not None else None,
    }
    with archive.writer(root):
        state = archive.phase(root)
        archive.store(root / "registration.json", archive.pretty(registration))
        if state == "complete":
            return verify(root)
        return _pipeline(root, registration, data, team, until, readonly=False)


def series(
    study: dict,
    inputs: list[Path],
    root: Path,
    *,
    team: dict | None = None,
    allow_models: bool = False,
) -> list[dict]:
    """Run the same protocol on a fixed, ordered set of inputs with handoffs."""
    if len(inputs) < 2:
        raise ValueError("A series requires at least two inputs")
    if team is not None and not allow_models:
        raise ValueError("Review the team before using --allow-models")
    protocol.validate_study(study)
    protocol.routes(team)
    if not THEORY.issubset(study):
        raise ValueError("A series requires a fixed hypothesis, rival and falsifier")
    archive.check_destination(root)
    if root.exists():
        expected = {"schedule", *(f"round-{i:03d}" for i in range(1, len(inputs) + 1))}
        for child in root.iterdir():
            if child.name not in expected or child.is_symlink() or not child.is_dir():
                raise ValueError("Use a dedicated directory for the series")
        if any(root.iterdir()) and not (root / "schedule").is_dir():
            raise ValueError("Series schedule is missing")
    hashes = [digest(path.read_bytes()) for path in inputs]
    if len(set(hashes)) != len(inputs):
        raise ValueError(
            "Duplicate input in series. Use --parent for a same-data revision"
        )
    schedule = {
        "study": study,
        "inputs": hashes,
        "team_sha256": digest(encode(team)),
        "revision": _revision(),
        "version": __version__,
    }
    # Use a dedicated subdirectory so the schedule lock covers every child.
    with archive.writer(root / "schedule"):
        archive.store(root / "schedule" / "registration.json", archive.pretty(schedule))
        results = []
        parent = None
        for i, (source, fingerprint) in enumerate(zip(inputs, hashes, strict=True), 1):
            data = source.read_bytes()
            if digest(data) != fingerprint:
                raise ValueError("Series input changed after registration")
            target = root / f"round-{i:03d}"
            result = run(
                study, data, target, team=team, allow_models=allow_models, parent=parent
            )
            results.append(result)
            if result["decision"] == "invalid":
                break
            parent = target
        return results
