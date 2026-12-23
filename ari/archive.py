"""Small, append-only run directories. There is no global database to repair."""

import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .protocol import decode, digest, encode, require_keys

PHASES = {
    "registered": ("registration.json",),
    "plan": ("planner.json",),
    "evidence": ("evidence.json",),
    "reviews": ("methods.json", "reproducibility.json"),
    "complete": ("editor.json", "record.json", "report.html", "manifest.json"),
}
ARTIFACTS = [name for names in PHASES.values() for name in names]


def load(path: Path) -> dict:
    return decode(path.read_text(encoding="utf-8-sig"))


def pretty(obj: dict) -> bytes:
    return (
        json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
        + "\n"
    ).encode()


def phase(root: Path) -> str:
    """Detect gaps before any paid work, allowing either review to land first."""
    present = set()
    for path in root.iterdir():
        if (
            path.name not in [*ARTIFACTS, ".lock"]
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ValueError(
                "Unexpected file in run directory. Use a dedicated output folder"
            )
        if path.name != ".lock":
            present.add(path.name)
    last = "empty"
    for name, group in PHASES.items():
        if name == "complete":
            for filename in group:
                if filename not in present:
                    break
                present.remove(filename)
            else:
                last = name
        elif present.issuperset(group):
            present.difference_update(group)
            last = name
            continue
        elif name == "reviews":
            present.difference_update(group)
        break
    if present:
        raise ValueError("Missing prerequisite in run directory")
    return last


def check_destination(root: Path) -> None:
    if root.is_symlink():
        raise ValueError("Use a dedicated directory, not a symbolic link")
    if any((p / "registration.json").is_file() for p in root.resolve().parents):
        raise ValueError("Cannot create an output inside an existing study")


@contextmanager
def writer(root: Path):
    """Lock one directory across processes. The OS releases the lock on exit."""
    check_destination(root)
    root.mkdir(parents=True, exist_ok=True)
    phase(root)
    with (root / ".lock").open("a+b") as handle:
        try:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError("Another writer is active for this run") from error
        yield


def store(path: Path, payload: bytes, *, readonly: bool = False) -> None:
    """An existing result must match byte for byte, including generated views."""
    if path.exists():
        if path.read_bytes() != payload:
            raise ValueError(f"{path.name} differs from the expected artifact")
        return
    if readonly:
        raise ValueError(f"Missing {path.name}")
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=".ari-tmp-", delete=False
    ) as temp:
        tmp = Path(temp.name)
        try:
            temp.write(payload)
            temp.flush()
            os.fsync(temp.fileno())
        except BaseException:
            temp.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def step(root: Path, name: str, request: bytes, produce, *, readonly: bool) -> dict:
    """Bind cached output to its input, including the exact model prompt."""
    path = root / f"{name}.json"
    binding = digest(request)
    if path.exists():
        receipt = load(path)
        require_keys(receipt, {"input_sha256", "output", "sha256"})
        if receipt["input_sha256"] != binding:
            raise ValueError(f"Request changed for {name}")
        output = receipt["output"]
    elif readonly:
        raise ValueError(f"Missing {name} receipt")
    else:
        output = produce()
    body = {"input_sha256": binding, "output": output}
    store(path, pretty({**body, "sha256": digest(encode(body))}), readonly=readonly)
    return output


def manifest(root: Path, *, readonly: bool) -> str:
    files = {name: digest((root / name).read_bytes()) for name in ARTIFACTS[:-1]}
    seal = digest(encode(files))
    store(
        root / "manifest.json",
        pretty({"files": files, "seal": seal}),
        readonly=readonly,
    )
    return seal
