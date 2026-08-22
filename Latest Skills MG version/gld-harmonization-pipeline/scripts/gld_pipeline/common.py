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
    """A pipeline fault, optionally carrying the outcome class that routes it.

    ``PipelineError`` is raised for contract, semantic, environment and execution faults
    alike, so its type discriminates nothing and the class has to travel on the instance
    (see ``references/outcome_classes.json`` -> ``exception_binding``, rule 3). A
    ``PipelineError`` that arrives without a class falls to ``execution``/``unclassified``,
    which sets ``execution_failed`` -- so an unclassified raise site reports an operator
    mistake as a failed harmonization. Classify at the raise site.
    """

    def __init__(self, *args: Any, outcome_class: str | None = None,
                 reason_code: str | None = None, **detail: Any) -> None:
        super().__init__(*args)
        if outcome_class:
            self.outcome_class = outcome_class
        if reason_code:
            self.reason_code = reason_code
        if detail:
            self.detail = dict(detail)


class ReviewPending(PipelineError):
    """Raised when a valid human review has not approved advancement."""

    pass


def identity(root: Path) -> dict[str, Any]:
    """Resolve the survey identity from the root folder name.

    A root that is absent or misnamed is an ``environment`` fault: the operator pointed
    the runner somewhere wrong and nothing has been read, let alone harmonized. Left
    unclassified this exited 2 as an ``execution`` failure, which is a claim about data
    the run never opened.
    """
    match = GLD_ROOT_RE.fullmatch(root.name)
    if not root.is_dir():
        raise PipelineError(
            f"Survey root must be an existing CCC_YYYY_Survey_V##_M_V##_A_GLD folder: {root}",
            outcome_class="environment", reason_code="path_missing",
        )
    if not match:
        raise PipelineError(
            f"Survey root must be an existing CCC_YYYY_Survey_V##_M_V##_A_GLD folder: {root}",
            outcome_class="environment", reason_code="path_unreadable",
        )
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


#: Bytes read per digest update. A harmonized .dta is routinely gigabytes; ``read_bytes``
#: loaded the whole file into RAM to hash it, so hashing a large survey could fail with
#: MemoryError -- which the taxonomy routes to ``environment``/``dependency_missing``, a
#: verdict about the machine, on a file the runner could have read perfectly well.
SHA256_CHUNK_BYTES = 64 * 1024


def sha256_file(path: Path) -> str:
    """The sha256 of a file's bytes, read in chunks rather than all at once.

    Byte-identical to ``sha256_bytes(path.read_bytes())`` for every input, including the
    empty file; only the memory profile changes. Raises the same OSErrors as before
    (``FileNotFoundError``, ``IsADirectoryError``, ``PermissionError``), which matters
    because ``outcomes.drift_rows`` catches ``OSError`` to record a deleted pinned input.
    """
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(SHA256_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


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
