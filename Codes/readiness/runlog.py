"""The append-only record of what a run did to one survey.

Two files per process, in the survey's own metadata folder:

    data_log.jsonl / data_log.md      data-check and the conversions
    doc_log.jsonl  / doc_log.md       doc-check, the filing and the renames

The .jsonl is the record. The .md is REBUILT from it on every append and is
never edited or appended to on its own, because two files appended
separately drift and then nobody knows which one is true.

JSON Lines rather than one big JSON array, for one reason: appending a line
is a single write, so two sessions working on the same survey cannot lose
each other's entries. Rewriting a whole array means read, modify, write,
and the second writer silently wins. A damaged line costs one entry
instead of the file.

WHAT GOES IN. A decision or a change, never an observation. A run that
opens forty documents and changes nothing writes one entry, not forty.
What was read is the review table's business; what was DONE is this file's.

WHAT IS LEFT OUT, to keep a line worth reading:

  * the survey id, which is in the header line and never changes;
  * ``actor``, absent when it is the pipeline itself;
  * ``outcome``, absent when it is "done", so a line that is there is a
    line that worked;
  * the human sentence, which is built when the Markdown is rendered.
    Storing it would duplicate the details it is built from, and fixing a
    wording mistake would leave every old entry saying the old thing.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = 1

# The two logs. The value is what the Markdown calls itself.
KINDS = {"data": "Data log", "doc": "Document log"}


def utc_now() -> str:
    """The timestamp every entry carries, to the second."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_run_id() -> str:
    """One id per process, so every entry of a run groups under it."""
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def within(value: Any, root: Path | str) -> str:
    """A path as the survey sees it: ``Data/Stata/hh.dta``, not a temp path.

    An absolute path is noise in a log. It is long, it is different on
    every machine, and the part that identifies the file is the tail.
    A path outside the survey falls back to its own name.
    """
    if not value:
        return ""
    path = Path(str(value))
    try:
        return str(path.resolve().relative_to(Path(root).resolve()))
    except Exception:
        return path.name


class RunLog:
    """One process's log. Open it once, record as things happen."""

    def __init__(self, metadata_dir: Path | str, which: str, survey_id: str,
                 run_id: str | None = None) -> None:
        if which not in KINDS:
            raise ValueError(f"log must be one of {sorted(KINDS)}, not {which!r}")
        self.dir = Path(metadata_dir)
        self.which = which
        self.survey_id = survey_id
        self.run_id = run_id or new_run_id()
        self.path = self.dir / f"{which}_log.jsonl"
        self.markdown_path = self.dir / f"{which}_log.md"

    # -- writing ----------------------------------------------------------

    def record(self, kind: str, *, outcome: str = "done",
               actor: str = "pipeline", **details: Any) -> dict[str, Any]:
        """Append one entry and rebuild the Markdown. Never raises.

        A log that can stop a run is worse than no log: the run did the
        work, and losing the note about it must not lose the work too.
        """
        entry: dict[str, Any] = {"at": utc_now(), "run": self.run_id, "kind": kind}
        if outcome != "done":
            entry["outcome"] = outcome
        if actor != "pipeline":
            entry["actor"] = actor
        entry.update({k: v for k, v in details.items() if v is not None})
        try:
            self._append(entry)
            self.render()
        except Exception:
            pass
        return entry

    def _append(self, entry: dict[str, Any]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        # Line-buffered append, opened and closed per entry. On every
        # platform this pipeline runs on, a write below the pipe buffer
        # lands whole, which is what lets two sessions share the file.
        with self.path.open("a", encoding="utf-8") as handle:
            if new:
                handle.write(json.dumps({
                    "log": self.which,
                    "survey_id": self.survey_id,
                    "schema": SCHEMA,
                    "note": f"append only; {self.markdown_path.name} is rendered "
                            "from this file",
                }, ensure_ascii=False) + "\n")
            handle.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")

    # -- reading ----------------------------------------------------------

    def entries(self) -> list[dict[str, Any]]:
        """Every entry, oldest first. A damaged line is skipped, not fatal."""
        return list(read_entries(self.path))

    # -- rendering --------------------------------------------------------

    def render(self) -> None:
        """Rewrite the Markdown from the whole file, newest run first."""
        text = render_markdown(self.path, KINDS[self.which], self.survey_id)
        tmp = self.markdown_path.with_name(self.markdown_path.name + ".part")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, self.markdown_path)


def read_entries(path: Path | str) -> Iterator[dict[str, Any]]:
    """Every entry in a log file, oldest first, header excluded.

    A line that will not parse is skipped. One corrupt line must not hide
    the rest of the history, which is the whole reason for a line format.
    """
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and "kind" in entry:
            yield entry


def header_of(path: Path | str) -> dict[str, Any]:
    """The first line, which names the survey and the schema."""
    path = Path(path)
    if not path.is_file():
        return {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip():
            try:
                first = json.loads(line)
            except ValueError:
                return {}
            return first if isinstance(first, dict) and "log" in first else {}
    return {}


# --- the sentences -------------------------------------------------------
# Built at render time, not stored. One place to fix a wording mistake, and
# fixing it improves every entry ever written rather than only the next.

def sentence(entry: dict[str, Any]) -> str:
    """One line saying what this entry is, in words."""
    kind = entry.get("kind", "")
    get = entry.get

    if kind == "run":
        what = get("check", "a check")
        state = get("state")
        counts = get("files")
        parts = [f"{what} run."]
        if counts is not None:
            parts.append(f"{counts} file(s).")
        if state:
            parts.append(f"State {state}.")
        return " ".join(parts)
    if kind == "consent":
        answer = get("answer", "")
        question = get("question", "an action")
        word = "Approved" if answer == "yes" else "Declined"
        count = get("count")
        tail = f" ({count} file(s))" if count is not None else ""
        return f"{word}: {question}{tail}."
    if kind == "converted":
        return (f"Converted {_name(get('from'))} to {_name(get('to'))}"
                + (f" with {get('converter')}" if get("converter") else "") + ".")
    if kind == "filed":
        return f"Filed {_name(get('from'))} as {get('to')}."
    if kind == "folder_created":
        return f"Created {get('path')}."
    if kind == "readme_moved":
        return f"Moved the provenance ReadMe from {get('from')} to {get('to')}."
    if kind == "needs_human":
        return f"{_name(get('file'))} was left in place: {get('why', 'a person must decide')}."
    if kind == "blocked":
        codes = get("codes") or []
        return "Nothing was filed: " + ", ".join(str(c).replace("_", " ") for c in codes) + "."
    if kind == "converted_dataset":
        return f"Converted {_name(get('from'))} to {_name(get('to'))}."
    if kind == "not_converted":
        return f"{_name(get('file'))} was not converted: {get('why', 'no reason recorded')}."
    return kind.replace("_", " ").capitalize() + "."


def _name(value: Any) -> str:
    return Path(str(value)).name if value else "?"


_OUTCOME_WORDS = {"done": "done", "declined": "declined", "failed": "FAILED",
                  "blocked": "blocked", "skipped": "skipped"}


def render_markdown(path: Path | str, title: str, survey_id: str) -> str:
    """The whole log as Markdown, newest run first."""
    entries = list(read_entries(path))
    lines = [f"# {title}: {survey_id}", "",
             "Every run and every change, newest first. This file is rebuilt "
             f"from `{Path(path).name}` and is never edited by hand.", ""]
    if not entries:
        lines += ["Nothing has been recorded yet.", ""]
        return "\n".join(lines)

    runs: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        runs.setdefault(str(entry.get("run", "")), []).append(entry)

    for run_id in sorted(runs, reverse=True):
        group = runs[run_id]
        started = group[0].get("at", "")
        lines.append(f"## {started} — run {run_id}")
        lines.append("")
        changes = [e for e in group if e.get("kind") != "run"]
        if not changes:
            lines += ["Nothing changed on disk.", ""]
            continue
        lines += ["| Time | What | Outcome |", "|---|---|---|"]
        for entry in group:
            clock = str(entry.get("at", ""))[11:16]
            outcome = _OUTCOME_WORDS.get(str(entry.get("outcome", "done")),
                                         str(entry.get("outcome")))
            lines.append(f"| {clock} | {sentence(entry)} | {outcome} |")
        lines.append("")
        journeys = _journeys(group)
        if journeys:
            lines += ["### Where each file ended up", "",
                      "| Started as | Now | Decided |", "|---|---|---|"]
            lines += journeys
            lines.append("")
    return "\n".join(lines)


def _journeys(group: list[dict[str, Any]]) -> list[str]:
    """One row per file that moved, chaining a conversion into its filing.

    Derived, never stored: no single entry holds a file's whole journey,
    and a .doc that was converted and then filed is one story, not two.
    """
    converted = {_name(e.get("to")): _name(e.get("from"))
                 for e in group if e.get("kind") in ("converted", "converted_dataset")}
    rows: list[str] = []
    for entry in group:
        kind = entry.get("kind")
        if kind == "filed":
            source = _name(entry.get("from"))
            origin = converted.pop(source, source)
            note = str(entry.get("certainty") or "")
            extra = " (converted first)" if origin != source else ""
            rows.append(f"| {origin} | {entry.get('to')} | {note}{extra} |")
        elif kind == "needs_human":
            rows.append(f"| {_name(entry.get('file'))} | unchanged | a person must decide |")
    for target, origin in converted.items():
        rows.append(f"| {origin} | {target} | converted, not filed |")
    return rows
