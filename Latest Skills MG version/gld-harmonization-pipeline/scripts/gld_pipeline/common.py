from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any


GLD_ROOT_RE = re.compile(
    r"^(?P<country>[A-Z]{3})_(?P<year>\d{4})_(?P<survey>.+)_V(?P<vermast>\d+)_M_V(?P<veralt>\d+)_A_GLD$"
)


class PipelineError(RuntimeError):
    pass


class ReviewPending(PipelineError):
    """Raised when a valid human review has not approved advancement."""

    pass


def identity(root: Path) -> dict[str, Any]:
    match = GLD_ROOT_RE.fullmatch(root.name)
    if not root.is_dir() or not match:
        raise PipelineError(f"Survey root must be an existing CCC_YYYY_Survey_V##_M_V##_A_GLD folder: {root}")
    return {
        "countrycode": match.group("country"),
        "year": int(match.group("year")),
        "survey": match.group("survey"),
        "vermast": int(match.group("vermast")),
        "veralt": int(match.group("veralt")),
        "prefix": f"{match.group('country')}_{match.group('year')}_{match.group('survey')}",
    }


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sha256_json(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return sha256_bytes(encoded)


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise PipelineError(f"Expected JSON object: {path}")
    return value


def atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent,
        prefix=f".{path.name}.", suffix=".tmp", delete=False,
    )
    temporary = Path(handle.name)
    try:
        with handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def atomic_json(path: Path, value: Any) -> None:
    atomic_text(path, json.dumps(value, indent=2, ensure_ascii=False, default=str) + "\n")


def exactly_one(root: Path, pattern: str, label: str) -> Path:
    matches = sorted(root.glob(pattern), key=lambda path: path.name.casefold()) if root.is_dir() else []
    if len(matches) != 1:
        raise PipelineError(f"Expected exactly one {label} in {root}; found {len(matches)}.")
    return matches[0]


def run_command(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=True)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or f"exit code {result.returncode}"
        raise PipelineError(f"Command failed: {' '.join(command[:2])}: {detail}")
    return result


def file_record(path: Path) -> dict[str, str]:
    resolved = path.resolve()
    return {"path": str(resolved), "sha256": sha256_file(resolved)}
