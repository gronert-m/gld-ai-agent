"""The store of the document maps, by file hash.

Added (2026-10-06, document map). The map of one document is
<Work>/harmonization-readiness/docmap/<sha256>.json. <Work> is the Work
folder of prep_paths.work_folder, the folder that readiness and
harmonization both use. Beside the maps:

* receipts.jsonl: one line for each call group of the mapping agent (the
  model calls, the token numbers, the checks that failed, the stop);
* recall.jsonl: one line for each free recall check
  (docmap_use.recall_check).

The key is the sha256 of the file bytes. Filing keeps the bytes, so the
hash stays valid after a rename. A map is valid for a reader when its
``schema_version`` is SCHEMA_VERSION and, for a map with model facts, its
prompt hash is the current one (document-map-CHALLENGE.md point 6: a new
prompt makes a model map stale). An outline-only map is valid when its
outline version is the current one; code can build it again for free.

``find_elsewhere`` looks for the same sha256 in the docmap folder of the
other surveys of the same country folder, so a file that another survey
already mapped costs nothing (design question 2, recommended yes).

Writes are atomic (a temporary file, then os.replace), so a killed process
leaves the old map or the new one, never a broken file.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import docmap_outline as outline_module  # noqa: E402

SCHEMA_VERSION = 1
FOLDER = "docmap"
READINESS = "harmonization-readiness"
RECEIPTS = "receipts.jsonl"
RECALL = "recall.jsonl"
MAPPED = "mapped"
PARTIAL = "partial"
OUTLINE_ONLY = "outline_only"
MODEL_STATUSES = (MAPPED, PARTIAL)
_SHA = re.compile(r"[0-9a-f]{64}")
# The unchanged page prompt before optional block fields were added.
PAGE_PROMPT_V1 = "03a9d4dc8c2be54fd9e2d0dba6a0c9f9c6651e0d6826dac4009513e691ee21b6"


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def folder_for(survey: Path | str) -> Path:
    """<Work>/harmonization-readiness/docmap of the survey. Nothing is
    created here."""
    import prep_paths  # noqa: PLC0415

    return prep_paths.work_folder(survey) / READINESS / FOLDER


def map_path(folder: Path | str, sha256: str) -> Path:
    if not _SHA.fullmatch(str(sha256)):
        raise ValueError("a document map key must be a sha256")
    return Path(folder) / f"{sha256}.json"


def load(folder: Path | str, sha256: str) -> dict[str, Any] | None:
    """The stored map, or None when none exists or it does not parse."""
    try:
        path = map_path(folder, sha256)
    except ValueError:
        return None
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def is_valid(held: Any, prompt_sha256: str | None) -> bool:
    """True when a reader may use ``held`` (see the module note)."""
    if not isinstance(held, dict) or held.get("schema_version") != SCHEMA_VERSION:
        return False
    status = held.get("status")
    if status in MODEL_STATUSES:
        receipt = held.get("receipt") or {}
        accepted = {prompt_sha256, PAGE_PROMPT_V1}
        reading = held.get("reading") or {}
        if reading.get("mode") == "blocks":
            from docmap_mapper import block_prompt_sha256, codebook_prompt_sha256
            # CHANGED (2026-10-17, codebook map): a codebook map is valid
            # for the codebook prompt, and a row codebook for the row rule
            # of code (docmap_blocks.ROWS_KEY). A question map keeps its
            # hash.
            if reading.get("reason") == "codebook":
                accepted = {codebook_prompt_sha256()}
            elif reading.get("reason") == "codebook_rows":
                from docmap_blocks import ROWS_KEY
                accepted = {ROWS_KEY}
            else:
                accepted = {block_prompt_sha256()}
        return prompt_sha256 is not None and receipt.get("prompt_sha256") in accepted
    if status == OUTLINE_ONLY:
        return (held.get("outline") or {}).get("outline_version") \
            == outline_module.OUTLINE_VERSION
    return False


def save(folder: Path | str, held: dict[str, Any]) -> Path:
    """Write one map atomically and return its path."""
    path = map_path(folder, held["document"]["sha256"])
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".docmap-", suffix=".tmp",
                                       dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(held, indent=2, ensure_ascii=False,
                                    sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return path


def append_line(folder: Path | str, name: str, record: dict[str, Any]) -> None:
    """One JSON line in receipts.jsonl or recall.jsonl. A problem here must
    never lose a paid answer or stop a run, so nothing raises."""
    try:
        path = Path(folder) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True, ensure_ascii=False,
                                    default=str) + "\n")
    except OSError:
        pass


def read_lines(folder: Path | str, name: str) -> list[dict[str, Any]]:
    path = Path(folder) / name
    if not path.is_file():
        return []
    found = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                value = json.loads(line)
            except ValueError:
                continue
            if isinstance(value, dict):
                found.append(value)
    except OSError:
        return []
    return found


def sibling_folders(survey: Path | str) -> Iterable[Path]:
    """The docmap folders of the other surveys of the same country folder,
    for example GEO_2023_LFS beside GEO_2024_LFS."""
    survey = Path(survey).resolve()
    own = folder_for(survey).resolve()
    try:
        siblings = sorted(path for path in survey.parent.iterdir()
                          if path.is_dir() and path != survey)
    except OSError:
        return []
    found = []
    for sibling in siblings:
        try:
            folder = folder_for(sibling)
        except Exception:  # noqa: BLE001 - a survey with no Work folder
            continue
        if folder.is_dir() and folder.resolve() != own:
            found.append(folder)
    return found


def find_elsewhere(survey: Path | str, sha256: str,
                   prompt_sha256: str | None) -> tuple[dict[str, Any], Path] | None:
    """A valid map with model facts of the same file in another survey, and
    the folder it came from, or None."""
    for folder in sibling_folders(survey):
        held = load(folder, sha256)
        if held is not None and held.get("status") in MODEL_STATUSES \
                and is_valid(held, prompt_sha256):
            return held, folder
    return None


__all__ = ["FOLDER", "MAPPED", "MODEL_STATUSES", "OUTLINE_ONLY", "PARTIAL",
           "RECALL", "RECEIPTS", "SCHEMA_VERSION", "append_line",
           "find_elsewhere", "folder_for", "is_valid", "load", "map_path",
           "now", "read_lines", "save", "sibling_folders"]
