"""The saved page text of a PDF, by file hash.

Added (2026-11-12, document search). Owner, 2026-11-12: "It look at every
page rather than using a search function."

Before, each session extracted the text of every page again on its first
search, and the text stayed in memory only. Now the text of the pages of one
PDF is <Work>/harmonization-readiness/page-text/<sha256>.json, beside the
docmap folder of the document maps. The first search of a document writes
the file. Every later session loads it and extracts no page.

The key is the sha256 of the file bytes, so a changed file gets a new index
and a renamed file keeps its index. The record also holds ``extraction``:
the pypdf version and EXTRACTION_RULE. A record of another extraction is not
used, and the next search writes a new one.

The file holds page text only: {"schema_version", "extraction", "sha256",
"pages", "texts"}. ``texts`` has one entry for each page, a string or null
for a page with no text. Only QuestionnaireLibrary writes here, so the
index covers the PDFs of the manifest of a session and nothing else.

Nothing here raises. A record that does not load, and a write that fails,
give a result that the caller turns into a plain extraction.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Sequence

SCHEMA_VERSION = 1
FOLDER = "page-text"
# Raise this number when code changes how it extracts the text of a page.
EXTRACTION_RULE = 1
_SHA = re.compile(r"[0-9a-f]{64}")

MISSING = "missing"
DAMAGED = "damaged"


def extraction() -> str:
    """The name of the current extraction: the pypdf version and the rule."""
    try:
        import pypdf  # noqa: PLC0415

        version = str(pypdf.__version__)
    except Exception:  # noqa: BLE001 - no version still gives a stable name
        version = "unknown"
    return f"pypdf {version}, rule {EXTRACTION_RULE}"


def folder_beside(map_folder: Path | str | None) -> Path | None:
    """The page-text folder beside the docmap folder of a survey, or None
    when the survey has no docmap folder."""
    return Path(map_folder).parent / FOLDER if map_folder else None


def index_path(folder: Path | str, sha256: str) -> Path:
    return Path(folder) / f"{sha256}.json"


def load(folder: Path | str, sha256: str, pages: int
         ) -> tuple[list[str | None] | None, str | None]:
    """The saved texts of the pages, or None with the reason.

    MISSING means that no record of the current extraction exists, which is
    the normal state before the first search. DAMAGED means that a record
    exists but does not read or does not fit the document."""
    if not _SHA.fullmatch(str(sha256)):
        return None, MISSING
    path = index_path(folder, sha256)
    try:
        if not path.is_file():
            return None, MISSING
        held = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, DAMAGED
    if not isinstance(held, dict) or held.get("schema_version") != SCHEMA_VERSION:
        return None, DAMAGED
    if held.get("extraction") != extraction():
        return None, MISSING
    texts = held.get("texts")
    if (held.get("sha256") != sha256 or not isinstance(texts, list)
            or len(texts) != pages or held.get("pages") != pages
            or any(text is not None and not isinstance(text, str)
                   for text in texts)):
        return None, DAMAGED
    return list(texts), None


def save(folder: Path | str, sha256: str,
         texts: Sequence[str | None]) -> bool:
    """Write the record atomically. False when the write fails."""
    if not _SHA.fullmatch(str(sha256)):
        return False
    record: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "extraction": extraction(),
        "sha256": sha256, "pages": len(texts), "texts": list(texts)}
    name = None
    try:
        path = index_path(folder, sha256)
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(prefix=".page-text-",
                                            suffix=".tmp", dir=path.parent)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            # The default escapes keep a broken character of a PDF writable.
            handle.write(json.dumps(record) + "\n")
        os.replace(name, path)
        return True
    except (OSError, ValueError):
        return False
    finally:
        if name and os.path.exists(name):
            try:
                os.unlink(name)
            except OSError:
                pass


__all__ = ["DAMAGED", "EXTRACTION_RULE", "FOLDER", "MISSING", "SCHEMA_VERSION",
           "extraction", "folder_beside", "index_path", "load", "save"]
