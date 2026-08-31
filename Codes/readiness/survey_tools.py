"""Agent tools over one survey folder, for the readiness chat.

These are the hands the chat gets when it is given a survey root: list the
files, open a dataset's profile, compare two datasets, read a document's text,
and log a proposal for a person to act on. Every tool is read-only except
log_proposal, which appends to exactly one file in the metadata folder and
touches nothing else. Nothing here converts, renames, moves, or deletes.

Two rules shape every function:

  * CONFINED. Every path the model asks for is resolved and must land inside
    the survey folder. A path outside it is refused, symlinks included,
    because the resolved location is what gets checked.
  * CAPPED. Every return value has a size ceiling, so one tool call cannot
    flood the conversation with a whole dataset.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# The comparison engine is datacheck's, imported rather than rewritten, so the
# chat and the pipeline can never disagree about what "the same data" means.
_DATACHECK_DIR = Path(__file__).resolve().parent.parent / "datacheck"

MAX_TEXT_CHARS = 20_000
MAX_PROPOSAL_CHARS = 4_000
MAX_LIST_ENTRIES = 200
MAX_PDF_PAGES = 10
PROPOSALS_FILENAME = "chat_proposals.md"

DATA_EXTENSIONS = {".dta", ".sav", ".csv", ".tsv", ".tab", ".txt", ".xlsx", ".xls"}


def _load_dataset_profile():
    if str(_DATACHECK_DIR) not in sys.path:
        sys.path.insert(0, str(_DATACHECK_DIR))
    import dataset_profile  # noqa: PLC0415 - lazy so the chat runs without pandas

    return dataset_profile


class SurveyTools:
    """The tool set for one survey folder. Construct once per chat session."""

    def __init__(self, survey_root: Path, metadata_dir: Path | None = None) -> None:
        self.root = Path(survey_root).resolve()
        if not self.root.is_dir():
            raise NotADirectoryError(f"not a folder: {self.root}")
        self.metadata_dir = Path(metadata_dir).resolve() if metadata_dir else None

    # -- confinement ------------------------------------------------------
    def _inside(self, raw: str) -> Path:
        """Resolve a model-supplied path and refuse anything outside the survey.

        Relative paths resolve against the survey root. The check runs on the
        RESOLVED path, so a symlink pointing out of the folder is refused too.
        """
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        resolved = candidate.resolve()
        if resolved != self.root and self.root not in resolved.parents:
            raise PermissionError(
                f"{raw!r} is outside the survey folder. This chat can only "
                f"open files under {self.root}."
            )
        return resolved

    # -- tools ------------------------------------------------------------
    def list_files(self, subfolder: str = ".") -> str:
        """Names and sizes under one subfolder, two levels deep at most.

        The walk itself is pruned to two levels (rglob would materialise a
        whole deep tree before any cap could bite), hidden folders hide their
        contents too, and a symlink whose target resolves outside the survey
        is skipped rather than described.
        """
        folder = self._inside(subfolder)
        if not folder.is_dir():
            return f"{subfolder!r} is not a folder in this survey."

        def two_levels(root: Path):
            for child in sorted(root.iterdir()):
                yield child
                if child.is_dir() and not child.is_symlink():
                    yield from sorted(child.iterdir())

        rows = []
        for child in two_levels(folder):
            rel = child.relative_to(folder)
            if any(part.startswith(".") for part in rel.parts):
                continue
            if child.is_symlink():
                resolved = child.resolve()
                if resolved != self.root and self.root not in resolved.parents:
                    continue
            if child.is_file():
                rows.append(f"{rel}  ({child.stat().st_size:,} bytes)")
            elif child.is_dir():
                rows.append(f"{rel}{'/'}")
            if len(rows) >= MAX_LIST_ENTRIES:
                rows.append(f"... capped at {MAX_LIST_ENTRIES} entries")
                break
        return "\n".join(rows) or "(empty)"

    def profile_dataset(self, path: str) -> str:
        """Open one dataset and return its profile: rows, columns, summaries.

        This is the same reduction data-check uses, so the numbers here match
        the report. Reading a big file takes a moment; nothing is modified.
        """
        target = self._inside(path)
        if not target.is_file():
            return f"{path!r} is not a file in this survey."
        if target.suffix.lower() not in DATA_EXTENSIONS:
            return (f"{path!r} does not look like a dataset "
                    f"(known: {sorted(DATA_EXTENSIONS)}).")
        dp = _load_dataset_profile()
        profiles = dp.profile_file(target)
        out = []
        for prof in profiles:
            entry: dict = {
                "file": str(target.relative_to(self.root)),
                "sheet": prof.sheet,
                "read_ok": prof.read_ok,
                "rows": prof.n_rows,
                "columns": prof.n_cols,
            }
            if not prof.read_ok:
                entry["error"] = prof.error
            else:
                entry["column_profiles"] = [
                    {
                        "name": c.name,
                        "kind": c.kind,
                        "missing": c.n_missing,
                        "mean": c.mean,
                        "median": c.median,
                        "min": c.vmin,
                        "max": c.vmax,
                        "distinct": c.n_distinct,
                    }
                    for c in prof.columns[:60]
                ]
                if len(prof.columns) > 60:
                    entry["columns_not_shown"] = len(prof.columns) - 60
            out.append(entry)
        return _capped(json.dumps(out, indent=2, default=str))

    def compare_datasets(self, path_a: str, path_b: str) -> str:
        """Compare two datasets with data-check's own six-criteria engine."""
        a, b = self._inside(path_a), self._inside(path_b)
        for raw, target in ((path_a, a), (path_b, b)):
            if not target.is_file():
                return f"{raw!r} is not a file in this survey."
        dp = _load_dataset_profile()
        prof_a, prof_b = dp.profile_file(a), dp.profile_file(b)
        if not prof_a or not prof_b:
            return "one of the files produced no profile at all."
        results = []
        for pa in prof_a:
            for pb in prof_b:
                cmp = dp.compare_profiles(pa, pb)
                results.append({
                    "a": str(a.relative_to(self.root)) + (f" [{pa.sheet}]" if pa.sheet else ""),
                    "b": str(b.relative_to(self.root)) + (f" [{pb.sheet}]" if pb.sheet else ""),
                    "verdict": cmp.verdict,
                    "hard_reasons": cmp.hard_reasons,
                    "weak_reasons": cmp.weak_reasons,
                    "notes": cmp.notes,
                })
        return _capped(json.dumps(results, indent=2, default=str))

    def read_document(self, path: str) -> str:
        """Extract the text of one document: PDF, Word, or plain text.

        PDFs are read with pypdf, first pages only. A scanned PDF with no text
        layer honestly returns almost nothing rather than invented content.
        """
        target = self._inside(path)
        if not target.is_file():
            return f"{path!r} is not a file in this survey."
        ext = target.suffix.lower()
        try:
            if ext == ".pdf":
                from pypdf import PdfReader  # noqa: PLC0415

                reader = PdfReader(str(target))
                pages = reader.pages[:MAX_PDF_PAGES]
                text = "\n\n".join(page.extract_text() or "" for page in pages)
                header = (f"[{len(reader.pages)} pages; showing text of the "
                          f"first {len(pages)}]\n")
                body = header + text
            elif ext == ".docx":
                import docx  # noqa: PLC0415

                document = docx.Document(str(target))
                body = "\n".join(p.text for p in document.paragraphs)
            elif ext in {".txt", ".csv", ".tsv", ".md", ".log", ".json"}:
                # Bound the READ, not just the reply: a multi-gigabyte log
                # must not be pulled into memory to be thrown away.
                with target.open("rb") as handle:
                    raw = handle.read(MAX_TEXT_CHARS * 4)
                    truncated_read = bool(handle.read(1))
                body = raw.decode("utf-8", errors="replace")
                if truncated_read:
                    body += "\n[file continues beyond the read cap]"
            else:
                return (f"no reader for {ext!r}. This tool opens .pdf, .docx, "
                        "and plain-text files.")
        except Exception as exc:
            return f"could not read {path!r}: {type(exc).__name__}: {exc}"
        if not body.strip():
            return (f"{path!r} opened but held no extractable text. A scanned "
                    "PDF has no text layer; say so rather than guessing.")
        return _capped(f'<document name="{target.name}">\n{body}\n</document>')

    def log_proposal(self, title: str, proposal: str) -> str:
        """Append one proposal to chat_proposals.md in the metadata folder.

        This is the single write this tool set can perform: an append to one
        named file, so review proposals survive the chat session. It never
        overwrites and it cannot touch any other file.
        """
        if self.metadata_dir is None:
            return ("no metadata folder was given, so proposals cannot be "
                    "logged this session. State the proposal in the answer "
                    "instead.")
        title = " ".join(str(title).split())[:120]
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        # Blockquote every body line so a proposal cannot forge entry-level
        # structure in the log, and cap it so one call cannot flood the file.
        capped = str(proposal)[:MAX_PROPOSAL_CHARS]
        body = "\n".join("> " + line for line in capped.splitlines()).strip()
        body = body or "> (empty proposal)"
        entry = f"\n## {title}\n\n- proposed by the readiness chat, {stamp}\n\n{body}\n"
        path = self.metadata_dir / PROPOSALS_FILENAME
        with path.open("a", encoding="utf-8") as handle:
            if handle.tell() == 0:
                handle.write("# Proposals from the readiness chat\n\n"
                             "Each entry is a proposal for a person to act "
                             "on. Nothing here has been executed.\n")
            handle.write(entry)
        return f"logged to {PROPOSALS_FILENAME} as {title!r}. A person decides."


def _capped(text: str) -> str:
    if len(text) > MAX_TEXT_CHARS:
        return text[:MAX_TEXT_CHARS] + (
            f"\n\n[truncated, {len(text) - MAX_TEXT_CHARS} more characters]"
        )
    return text


def tool_schemas() -> list[dict]:
    """The survey tools in the chat's provider-neutral schema shape."""
    return [
        {
            "name": "list_files",
            "description": "List the files in one subfolder of the survey "
                           "(for example 'Data/Stata' or 'Doc'), with sizes.",
            "input_schema": {
                "type": "object",
                "properties": {"subfolder": {"type": "string"}},
                "required": [],
            },
        },
        {
            "name": "profile_dataset",
            "description": "Open one dataset inside the survey and return its "
                           "profile: rows, columns, and per-column summaries. "
                           "Same reduction data-check uses.",
            "input_schema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
        {
            "name": "compare_datasets",
            "description": "Compare two datasets inside the survey with "
                           "data-check's six-criteria engine. Returns the "
                           "verdict and the reasons.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path_a": {"type": "string"},
                    "path_b": {"type": "string"},
                },
                "required": ["path_a", "path_b"],
            },
        },
        {
            "name": "read_document",
            "description": "Extract the text of one document in the survey "
                           "(.pdf first pages, .docx, or plain text).",
            "input_schema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
        {
            "name": "log_proposal",
            "description": "Append one proposal to chat_proposals.md in the "
                           "metadata folder so a person can act on it later. "
                           "The only write this chat can perform.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "proposal": {"type": "string"},
                },
                "required": ["title", "proposal"],
            },
        },
    ]
