"""Provenance utilities: timestamps, checksums, deterministic artefacts, manifests.

Every experiment in this repository writes its evidence through these helpers so
that each artefact is accompanied by a UTC timestamp, a SHA-256 checksum, its
size in bytes, and a snapshot of the software environment that produced it.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import platform
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]

KEY_PACKAGES = (
    "agent-learning-kit",
    "numpy",
    "pandas",
    "requests",
    "matplotlib",
    "scipy",
    "pytest",
    "PyYAML",
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    """ISO-8601 UTC timestamp with millisecond precision, e.g. 2026-12-19T14:03:11.123Z."""
    return utc_now().strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def make_run_id(prefix: str) -> str:
    """Sortable run identifier, e.g. ``E002-20261219T140311Z``."""
    return f"{prefix}-{utc_now().strftime('%Y%m%dT%H%M%SZ')}"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str, chunk_size: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def gzip_deterministic(data: bytes, level: int = 9) -> bytes:
    """Gzip with a fixed header (mtime=0, no filename) so output bytes are reproducible."""
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=level, mtime=0) as gz:
        gz.write(data)
    return buf.getvalue()


def canonical_json(obj: Any) -> str:
    """Stable JSON text (sorted keys, 2-space indent, trailing newline, LF endings)."""
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False, default=str) + "\n"


def write_json(path: Path | str, obj: Any) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_json(obj).encode("utf-8"))
    return path


def write_bytes(path: Path | str, data: bytes) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def relpath(path: Path | str) -> str:
    """Repository-relative POSIX path when possible (keeps manifests machine-independent)."""
    p = Path(path).resolve()
    try:
        return p.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return p.as_posix()


@dataclass(frozen=True)
class FileRecord:
    path: str
    sha256: str
    bytes: int

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "sha256": self.sha256, "bytes": self.bytes}


def file_record(path: Path | str) -> FileRecord:
    p = Path(path)
    return FileRecord(path=relpath(p), sha256=sha256_file(p), bytes=p.stat().st_size)


def git_state() -> dict[str, Any]:
    """Current git commit (or the fact that none exists) and whether the tree is dirty."""

    def _git(*args: str) -> str | None:
        try:
            out = subprocess.run(
                ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, timeout=10
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return out.stdout.strip() if out.returncode == 0 else None

    commit = _git("rev-parse", "HEAD")
    status = _git("status", "--porcelain")
    return {
        "commit": commit or "none (repository has no commits)",
        "dirty": bool(status) if status is not None else None,
    }


def environment_snapshot(extra_packages: Iterable[str] = ()) -> dict[str, Any]:
    versions: dict[str, str] = {}
    for name in (*KEY_PACKAGES, *extra_packages):
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = "not installed"
    return {
        "python": sys.version.split()[0],
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "packages": versions,
        "git": git_state(),
    }


def build_manifest(
    *,
    run_id: str,
    experiment: str,
    started_at: str,
    config: Mapping[str, Any],
    files: Iterable[Path | str],
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble a run manifest listing every artefact with checksum and size."""
    return {
        "schema": "doomsdayai.run-manifest/1",
        "run_id": run_id,
        "experiment": experiment,
        "started_at_utc": started_at,
        "finished_at_utc": utc_now_iso(),
        "config": dict(config),
        "environment": environment_snapshot(),
        "artefacts": [file_record(f).to_dict() for f in files],
        **(dict(extra) if extra else {}),
    }


def verify_manifest(manifest: Mapping[str, Any], root: Path | str = REPO_ROOT) -> list[str]:
    """Re-hash every artefact in a manifest; return a list of problems (empty == verified)."""
    problems: list[str] = []
    root = Path(root)
    for art in manifest.get("artefacts", []):
        p = root / art["path"]
        if not p.exists():
            problems.append(f"missing: {art['path']}")
            continue
        actual = sha256_file(p)
        if actual != art["sha256"]:
            problems.append(f"checksum mismatch: {art['path']} ({actual} != {art['sha256']})")
    return problems


def audit_manifests(root: Path | str = REPO_ROOT) -> dict[str, Any]:
    """Verify every manifest in data/manifests and classify each failure.

    A failure is "superseded" only when SUPERSEDED.json lists the run with a reason; it stays visible, because a
    superseded run is kept as recorded and is never re-hashed or edited. Any other failure is "unexpected".
    """
    root = Path(root)
    mdir = root / "data" / "manifests"
    sup_path = mdir / "SUPERSEDED.json"
    sup = {s["run_id"]: s for s in json.loads(sup_path.read_text(encoding="utf-8")).get("superseded", [])} \
        if sup_path.exists() else {}
    out: dict[str, Any] = {"verified": [], "superseded": [], "unexpected": []}
    for m in sorted(mdir.glob("E*.json")):
        problems = verify_manifest(json.loads(m.read_text(encoding="utf-8")), root)
        if not problems:
            out["verified"].append(m.stem)
        elif m.stem in sup:
            out["superseded"].append({"run_id": m.stem, "problems": len(problems),
                                      "superseded_by": sup[m.stem].get("superseded_by"),
                                      "reason": sup[m.stem].get("reason")})
        else:
            out["unexpected"].append({"run_id": m.stem, "problems": problems})
    return out