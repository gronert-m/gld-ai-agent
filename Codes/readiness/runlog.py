"""The append-only record of what a run did to one survey.

Two files per log. The data log and the doc log sit in the survey's
readiness metadata folder, Work/harmonization-readiness/metadata. The
prep log sits in harmonization-prep's own folder, Work/harmonization-prep:

    data_log.jsonl / data_log.md      data-check and the conversions
    doc_log.jsonl  / doc_log.md       doc-check, the filing and the renames
    prep_log.jsonl / prep_log.md      the prep agent's changes to the
                                      assembly plan, its Stata runs, and
                                      the label do-file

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
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = 1

# The waits between the tries of a log read, in seconds: 3 tries.
# Added (2026-10-17, owner's report): on the work laptop the read of
# data_log.jsonl failed with errno 22, and the run stopped. The file was a
# OneDrive online-only file (attributes 4199968: recall on data access,
# offline, reparse point, sparse, archive) that Windows could not download.
# OneDrive can download the file between two tries. The tests patch
# ``sleep``, as they patch file_retry.sleep.
READ_WAITS = (0.5, 0.5)
sleep = time.sleep
# The Windows file attributes of a OneDrive online-only file
# (FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS and FILE_ATTRIBUTE_OFFLINE).
RECALL_ON_DATA_ACCESS = 0x400000
OFFLINE = 0x1000

# The logs. The value is what the Markdown calls itself.
# CHANGED (2026-10-07, calculation tool): the calculation log, calc_log.jsonl
# and calc_log.md. A calculation is an observation, not a decision or a
# change, so it gets its own log, and the other three stay as they are.
# CHANGED (2026-10-16, resume change): the start log of harmonization,
# start_log.jsonl and start_log.md in Work/harmonization. It holds each
# answer to the resume question (run_start.confirm_rebuild) with its list of
# changes. The restriction audit (IN-14) found that the start check of
# harmonization recorded no answer, and the owner asked on 2026-10-15 to
# record every start answer.
KINDS = {"data": "Data log", "doc": "Document log", "prep": "Prep log",
         "calc": "Calculation log", "start": "Start log"}


def _durable(text: str) -> str:
    """An entry with a live drive alias shown as the durable folder.

    The log outlives the alias of a prep run, so an entry names the real
    folder (short_paths.durable_text). With no alias the text is as it is.
    """
    try:
        from short_paths import durable_text  # noqa: PLC0415
    except ImportError:
        return text
    return durable_text(text)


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
        if actor == "person" and os.environ.get("GLD_AUTO", "") == "1":
            # A run with --auto has no person at the keyboard: the flag
            # gave the answer (auto_run.py). Added 2026-11-12.
            actor = "flag"
            details["how"] = "--auto was given"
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
            handle.write(_durable(json.dumps(entry, ensure_ascii=False,
                                             default=str)) + "\n")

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


def online_only_note(path: Path | str) -> str:
    """The OneDrive sentences for a file that OneDrive keeps online only.

    "" when the file has neither attribute (RECALL_ON_DATA_ACCESS,
    OFFLINE). The check never raises: macOS and Linux have no
    st_file_attributes, and a stat that fails says nothing more. Added
    2026-10-17 (owner's report).
    """
    try:
        attributes = int(getattr(os.stat(path), "st_file_attributes", 0)
                         or 0)
        online_only = bool(attributes & (RECALL_ON_DATA_ACCESS | OFFLINE))
        folder = Path(path).parent
    except Exception:  # noqa: BLE001 - the note never adds an error
        return ""
    if not online_only:
        return ""
    return ("OneDrive keeps this file online only, and Windows could not "
            "download it. In File Explorer, right-click the folder "
            f"{folder} and choose Always keep on this device, then run "
            "again.")


class LogReadError(OSError):
    """A log that the system did not let the run read after the last try.

    The message names the file and the error of the last try, and the
    OneDrive sentences of online_only_note when they apply. ``errno`` is
    the errno of the last error, ``original`` is that error, and ``note``
    is the OneDrive text ("" when it does not apply).
    """

    def __init__(self, path: Path, error: OSError, tries: int) -> None:
        words = error.strerror or str(error) or type(error).__name__
        note = online_only_note(path)
        message = (f"The run could not read {path} after {tries} tries: "
                   f"{words}." + (f" {note}" if note else ""))
        if error.errno is None:
            super().__init__(message)
        else:
            super().__init__(error.errno, message)
        self.path = path
        self.original = error
        self.note = note


def _read_log_text(path: Path) -> str | None:
    """The text of a log, or None when there is no file.

    A read that fails with OSError is tried again after the READ_WAITS.
    Then LogReadError is raised. The error is not swallowed: the callers
    of read_entries rely on the full history.
    """
    for wait in (*READ_WAITS, None):
        try:
            if not path.is_file():
                return None
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError as error:
            if wait is None:
                raise LogReadError(path, error, len(READ_WAITS) + 1) \
                    from error
            sleep(wait)
    return None


def read_entries(path: Path | str) -> Iterator[dict[str, Any]]:
    """Every entry in a log file, oldest first, header excluded.

    A line that will not parse is skipped. One corrupt line must not hide
    the rest of the history, which is the whole reason for a line format.

    CHANGED (2026-10-17, owner's report): a read that the system refuses
    is tried again (_read_log_text). After the last try, LogReadError names
    the file, and OneDrive when the file is online only. Before, the bare
    "[Errno 22] Invalid argument" stopped the run.
    """
    path = Path(path)
    text = _read_log_text(path)
    if text is None:
        return
    for line in text.splitlines():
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
    if kind == "start_answer":
        # Added (2026-10-16, resume change): one answer to the resume
        # question of harmonization, with the kinds of its changes.
        kinds = ", ".join(str(item.get("kind")) for item in get("changes") or []
                          if isinstance(item, dict)) or "a change"
        return (f"Resume question ({kinds}): the answer was "
                f"{get('answer', 'stop')}"
                + (f", typed as {get('typed')!r}" if get("typed") is not None
                   else ", with no typed answer") + ".")
    if kind == "converted":
        return (f"Converted {_name(get('from'))} to {_name(get('to'))}"
                + (f" with {get('converter')}" if get("converter") else "") + ".")
    if kind == "filed":
        return f"Filed {_name(get('from'))} as {get('to')}."
    if kind == "archived":
        # as_name is the numbered name of a name clash in the archive
        # (added 2026-10-07, archive rule).
        return (f"Moved {_name(get('file'))} into {get('to')}"
                + (f" as {_name(get('as_name'))}" if get("as_name") else "")
                + (f": {get('why')}" if get("why") else "") + ".")
    if kind == "folder_created":
        return f"Created {get('path')}."
    if kind == "readme_moved":
        return f"Moved the provenance ReadMe from {get('from')} to {get('to')}."
    if kind == "provenance_readme_written":
        # Added (2026-10-09, ReadMe writer).
        if get("outcome") == "failed":
            return (f"Did not write the provenance ReadMe {get('path')}: "
                    f"{get('why', 'no reason recorded')}.")
        return (f"Wrote the provenance ReadMe {get('path')}: "
                f"{get('classification')}, data access "
                f"{get('data_access')}.")
    if kind == "needs_human":
        return f"{_name(get('file'))} was left in place: {get('why', 'a person must decide')}."
    if kind == "blocked":
        codes = get("codes") or []
        return "Nothing was filed: " + ", ".join(str(c).replace("_", " ") for c in codes) + "."
    if kind == "converted_dataset":
        return f"Converted {_name(get('from'))} to {_name(get('to'))}."
    if kind == "not_converted":
        return f"{_name(get('file'))} was not converted: {get('why', 'no reason recorded')}."
    if kind == "renamed":
        return f"Renamed {_name(get('from'))} to {_name(get('to'))}."
    if kind == "moved":
        return f"Moved {get('from')} to {get('to')}."
    if kind == "copied":
        return f"Copied {get('from')} to {get('to')}."
    if kind == "readme_written":
        words = {"create": "Created the note", "add": "Added a dated entry to",
                 "edit": "Edited the note"}
        text = f"{words.get(get('mode'), 'Wrote the note')} {get('path')}"
        if get("history"):
            text += f"; the old version is in {get('history')}"
        return text + "."
    if kind == "waived":
        if get("to"):
            # Added (2026-10-15, data waiver): the waiver moved the data
            # file into Data/Original/Archive.
            return (f"Waived {_name(get('file'))} and moved it to "
                    f"{get('to')}: {get('why', 'no reason recorded')}.")
        return f"Waived {_name(get('file'))}: {get('why', 'no reason recorded')}."
    if kind == "waiver_void":
        # CHANGED (2026-10-27, check audit): the line said "is void". A
        # new entry says that the waiver still counts. An old entry keeps
        # its own why.
        return (f"The waiver for {_name(get('file'))}: "
                f"{get('why', 'the file changed')}.")
    if kind == "waiver_revoked":
        # CHANGED (2026-10-15, data waiver): a waiver that moved a data file
        # leaves the file in the archive ("stays"), so no finding returns.
        tail = (f"The file stays in {get('stays')}." if get("stays")
                else "The finding returns on the next run.")
        return (f"Revoked the waiver for {_name(get('file'))}. "
                f"The original reason was: {get('why', 'no reason recorded')}. "
                + tail)
    if kind == "not_filed":
        return f"{_name(get('from'))} was not filed: {get('why', 'no reason recorded')}."
    if kind == "doc_promoted":
        return f"Copied {_name(get('from'))} to {get('to')} (sha256 verified)."
    if kind == "doc_set_aside":
        # Added (2026-10-20, exact mirror): a file of the adaptation Doc
        # that the promotion moved to the Archive of its folder.
        return (f"Moved {_name(get('from'))} to {get('to')}"
                + (f": {get('why')}" if get("why") else "") + ".")
    if kind == "doc_promotion":
        target = get("target") or "the harmonized folder"
        if get("why"):
            return (f"The settled Doc was not copied into {target}: "
                    f"{get('why')}.")
        parts = [f"Promoted the settled Doc into {target}:",
                 f"{get('copied', 0)} file(s) copied."]
        if get("already_there"):
            parts.append(f"{get('already_there')} already there.")
        if get("held"):
            parts.append(f"{get('held')} held.")
        if get("target_only"):
            parts.append(f"{get('target_only')} in the adaptation only.")
        if get("archived"):
            parts.append(f"{get('archived')} moved to the Archive.")
        if get("replaced"):
            parts.append(f"{get('replaced')} replaced.")
        if get("incomplete"):
            parts.append(f"The mirror is not complete: {get('incomplete')} "
                         "file(s) did not move or copy.")
        return " ".join(parts)
    if kind == "not_archived":
        return (f"{_name(get('file'))} stays where it is: "
                f"{get('why', 'no reason recorded')}.")
    if kind == "not_moved":
        # Added (2026-10-15, held file): a move or a rename of the chat
        # that the system refused. Nothing changed on the disk.
        verb = "renamed" if get("action") == "rename" else "moved"
        return (f"{get('from')} was not {verb} to {get('to')}: "
                f"{get('why', 'no reason recorded')}.")
    if kind == "not_waived":
        return (f"The waiver for {_name(get('file'))} could not be "
                f"recorded: {get('why', 'no reason recorded')}. "
                f"The intended reason was: {get('reason', 'none given')}.")
    if kind == "split_pdf":
        return f"Split {get('from')} into {_name(get('to'))}."
    if kind == "merged_pdfs":
        return f"Merged {get('from')} into {_name(get('to'))}."
    if kind == "merge_verified":
        # Two writers share this kind. The verification pass names a set
        # and a step; the chat's investigation loop names a pair and its
        # measured counts as prose.
        if get("pair"):
            return (f"Verified the merge for {get('pair')} "
                    f"(hypothesis {get('number', '?')}): "
                    f"{get('measurement', 'no measurement recorded')}.")
        return (f"Verified {get('set', '?')} step {get('step', '?')} of "
                f"{_name(get('do_file'))}: {get('matched', 0)} matched, "
                f"{get('master_only', 0)} master-only, "
                f"{get('using_only', 0)} using-only.")
    if kind == "merge_failed":
        if get("pair"):
            return (f"The merge for {get('pair')} "
                    f"(hypothesis {get('number', '?')}) is a dead end: "
                    f"{get('why', 'no reason recorded')}.")
        code = get("r_code")
        return (f"The merge failed"
                + (f" with r({code})" if code is not None else "")
                + (f", {get('meaning')}" if get("meaning") else "")
                + (f": {get('error')}" if get("error") else "") + ".")
    if kind == "stata_run":
        parts = [f"Ran Stata code {str(get('code_sha256') or '')[:8]}"
                 + (f" (exit {get('exit')}, informational)"
                    if get("exit") is not None else "")
                 + "."]
        if get("timed_out"):
            parts.append(f"Not verified: timed out after "
                         f"{get('budget_minutes', '?')} minute(s).")
        codes = get("r_codes") or []
        if codes:
            parts.append("Error codes "
                         + ", ".join(f"r({c})" for c in codes) + ".")
        if get("log"):
            parts.append(f"Log {_name(get('log'))}.")
        created = get("scratch_new") or []
        parts.append(f"{len(created)} new file(s) in the scratch.")
        outside = get("changed_outside_work")
        if outside:
            parts.append("CHANGED OUTSIDE WORK: "
                         + ", ".join(str(p) for p in outside) + ".")
        elif outside is not None:
            parts.append("The survey tree outside Work is unchanged.")
        return " ".join(parts)
    if kind == "assembly_do_ran":
        head = (f"Ran {get('do_file') or 'assembly.do'} "
                f"{str(get('do_sha256') or '')[:8]} in Stata, "
                f"{get('which_run') or 'a run'}.")
        if get("outcome", "done") == "done":
            final = get("final") or {}
            parts = [head, f"It ran to the end: {final.get('rows', '?')} "
                           f"row(s), {final.get('columns', '?')} column(s)."]
            if get("saved"):
                parts.append(f"Saved {_name(get('saved'))}.")
            return " ".join(parts)
        codes = get("r_codes") or []
        return (head + " Stata stopped"
                + (f" at step {get('failed_step')}"
                   if get("failed_step") else "")
                + (": error codes " + ", ".join(f"r({c})" for c in codes)
                   if codes else "") + ".")
    if kind == "merge_keep_set":
        return (f"Step {get('step', '?')} ({get('dataset', '?')}) keeps "
                f"{get('keep', '?')}"
                + (f", and kept {get('was')} before" if get("was") else "")
                + ".")
    if kind == "assembly_do_tested":
        verdict = get("verdict", "")
        head = (f"Ran {get('do_file') or 'assembly.do'} "
                f"{str(get('do_sha256') or '')[:8]} in Stata and compared "
                "it with the Python assembled dataset.")
        if verdict == "match":
            return head + " They match."
        if verdict == "mismatch":
            differ = get("columns_differ") or {}
            parts = [head, "They differ."]
            if get("rows_stata") != get("rows_python"):
                parts.append(f"Rows: Stata {get('rows_stata')}, Python "
                             f"{get('rows_python')}.")
            if differ:
                parts.append("Columns that differ: "
                             + ", ".join(f"{name} ({count} row(s))"
                                         for name, count in differ.items())
                             + ".")
            return " ".join(parts)
        codes = get("r_codes") or []
        return (head + " Stata did not finish"
                + (": error codes " + ", ".join(f"r({c})" for c in codes)
                   if codes else "") + ".")
    if kind == "hypothesis":
        return (f"Hypothesis {get('number', '?')} for "
                f"{get('pair', '?')}: {get('hypothesis', '?')} "
                f"Evidence: {get('evidence', 'none recorded')}")
    # CHANGED (2026-10-02, screens build, option F4): the entries of the
    # vertical screen of harmonization-prep.
    if kind == "answer":
        return f"{get('question', 'A question')} Answer: {get('answer', '')}."
    if kind == "step":
        return " / ".join(str(line).strip() for line in get("lines") or [])
    if kind == "closing":
        return " / ".join(str(line).strip() for line in get("lines") or [])
    if kind == "force":
        reasons = "; ".join(str(r) for r in get("reasons") or [])
        return ("You gave --force, and the run went past the readiness "
                "rule" + (f": {reasons}" if reasons else "") + ".")
    if kind == "files_written":
        files = get("files") or []
        return (f"{get('count', len(files))} file(s) written: "
                + ", ".join(str(name) for name in files) + ".")
    if kind == "calculation":
        # Added (2026-10-07, calculation tool): one call of run_calculation.
        seconds = get("seconds")
        tail = f" ({seconds:.1f} s)" if isinstance(seconds, (int, float)) else ""
        return (f"Ran a {str(get('language') or 'Python').capitalize()} "
                f"calculation on {get('path') or 'a dataset'}: "
                f"{get('status', '?')}{tail}.")
    if kind == "conversion_failed":
        return (f"The Stata conversion failed"
                + (f" (exit {get('returncode')})" if get("returncode") is not None else "")
                + (f": {get('why')}" if get("why") else "") + ".")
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

    if title == KINDS["prep"]:
        return "\n".join(lines + _prep_runs(runs))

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


# The kinds of the four parts of a prep run (BRAINSTORM section 5).
_PREP_PARTS = {"closing": "result", "answer": "answers", "consent": "answers",
               "force": "answers", "step": "steps",
               "files_written": "files"}


def _prep_runs(runs: dict[str, list[dict[str, Any]]]) -> list[str]:
    """The runs of the prep log, newest first, each in four parts.

    CHANGED (2026-10-02, screens build, option F4): one heading for each
    run, then 1. the result (the closing, word for word), 2. the answers
    (each full question, the answer and the time), 3. the steps (each
    block of the screen and the detail that left the screen), 4. the
    files written. An entry of another kind, for example a change of the
    prep agent, goes with the steps. A consent of a person whose question
    also has an answer entry is not said twice."""
    lines: list[str] = []
    for run_id in sorted(runs, reverse=True):
        group = runs[run_id]
        lines += [f"## {group[0].get('at', '')} — run {run_id}", ""]
        parts: dict[str, list[dict[str, Any]]] = {
            "result": [], "answers": [], "steps": [], "files": []}
        for entry in group:
            parts[_PREP_PARTS.get(str(entry.get("kind")), "steps")].append(
                entry)
        if not any(entry.get("kind") in ("closing", "answer", "step")
                   for entry in group):
            # A run of the prep agent or of the earlier screens: the
            # table of before.
            lines += ["| Time | What | Outcome |", "|---|---|---|"]
            for entry in group:
                clock = str(entry.get("at", ""))[11:16]
                outcome = _OUTCOME_WORDS.get(
                    str(entry.get("outcome", "done")),
                    str(entry.get("outcome")))
                lines.append(f"| {clock} | {sentence(entry)} | {outcome} |")
            lines.append("")
            continue
        typed = {str(entry.get("question") or "").split("?")[0]
                 for entry in parts["answers"] if entry.get("kind") == "answer"}
        lines += ["### 1. The result", ""]
        for entry in parts["result"]:
            lines += ["```", *[str(line) for line in entry.get("lines") or []],
                      "```", ""]
        if not parts["result"]:
            lines += ["The run ended before its closing.", ""]
        lines += ["### 2. The answers", ""]
        shown = 0
        for entry in parts["answers"]:
            kind = entry.get("kind")
            if kind == "consent" and entry.get("actor") == "person" and (
                    str(entry.get("question") or "").split("?")[0] in typed):
                continue
            clock = str(entry.get("at", ""))[11:19]
            if kind == "answer":
                lines.append(f"- {clock} {entry.get('question')} "
                             f"Answer: `{entry.get('answer')}`")
            else:
                lines.append(f"- {clock} {sentence(entry)}"
                             + (f" ({entry.get('how')})"
                                if entry.get("how") else ""))
            shown += 1
        if not shown:
            lines.append("No question was asked.")
        lines += ["", "### 3. The steps", ""]
        for entry in parts["steps"]:
            if entry.get("kind") == "step":
                lines += ["```", *[str(line) for line in
                                   entry.get("lines") or []], "```"]
                detail = entry.get("detail") or []
                if detail:
                    lines += ["", "Detail that left the screen:", ""]
                    lines += [f"- {line}" for line in detail]
                lines.append("")
            else:
                clock = str(entry.get("at", ""))[11:16]
                lines += [f"- {clock} {sentence(entry)}", ""]
        lines += ["### 4. The files written", ""]
        for entry in parts["files"]:
            files = entry.get("files") or []
            lines += [f"- {name}" for name in files]
            if int(entry.get("count") or 0) > len(files):
                lines.append(f"- and {int(entry['count']) - len(files)} more")
        if not parts["files"]:
            lines.append("No list of the files was recorded.")
        lines.append("")
    return lines


def _journeys(group: list[dict[str, Any]]) -> list[str]:
    """One row per file that moved, chaining a conversion into its filing.

    Derived, never stored: no single entry holds a file's whole journey,
    and a .doc that was converted and then filed is one story, not two.
    """
    converted = {_name(e.get("to")): _name(e.get("from"))
                 for e in group if e.get("kind") in ("converted", "converted_dataset")}
    archived = {_name(e.get("file")): e.get("to")
                for e in group if e.get("kind") == "archived"}
    origins = set(converted.values())
    rows: list[str] = []
    for entry in group:
        kind = entry.get("kind")
        if kind == "filed":
            source = _name(entry.get("from"))
            origin = converted.pop(source, source)
            note = str(entry.get("certainty") or "")
            extra = " (converted first)" if origin != source else ""
            rows.append(f"| {origin} | {entry.get('to')} | {note}{extra} |")
        elif kind == "archived" and _name(entry.get("file")) not in origins:
            # An original that was converted is reported once, on the
            # conversion's own row below. Two rows for one file read as two
            # files, and a person counting them gets the wrong number.
            rows.append(f"| {_name(entry.get('file'))} | {entry.get('to')} | "
                        "moved out of the way |")
        elif kind == "needs_human":
            rows.append(f"| {_name(entry.get('file'))} | unchanged | a person must decide |")
    for target, origin in converted.items():
        note = ("converted; the original is in " + str(archived[origin])
                if origin in archived else "converted, not filed")
        rows.append(f"| {origin} | {target} | {note} |")
    return rows


# --- reading ------------------------------------------------------------
# THE RULE FOR EVERYTHING BELOW: the disk is the truth, the log is the
# memory of intent. Where the two disagree, the disk wins, and the check
# says the log expected otherwise. A log that can make a check skip real
# work is a log that can hide a regression.
#
# So this class answers only what the disk cannot:
#
#   * what a person answered, because a "no" leaves no mark on disk;
#   * how many runs a file has been stuck for, because the disk has no
#     memory of the run before;
#   * what a file was called before it was renamed, because the rename
#     destroyed that name.
#
# It deliberately does NOT answer "has this file been classified before",
# even though the answer is in the log. There is already a purpose-built
# answer cache for that, keyed by file hash, model, prompt version and
# page policy (see classifier_config.CacheSettings). Two caches with two
# keys and two invalidation rules means the wrong one wins sooner or
# later. Switch that one on instead.

class History:
    """What earlier runs did to this survey. Read-only."""

    def __init__(self, metadata_dir: Path | str, which: str) -> None:
        if which not in KINDS:
            raise ValueError(f"log must be one of {sorted(KINDS)}, not {which!r}")
        self.path = Path(metadata_dir) / f"{which}_log.jsonl"
        self.entries = list(read_entries(self.path))

    def __bool__(self) -> bool:
        return bool(self.entries)

    def runs(self) -> list[dict[str, Any]]:
        """The run entries, oldest first."""
        return [e for e in self.entries if e.get("kind") == "run"]

    def run_count(self) -> int:
        return len(self.runs())

    # -- what is stuck ----------------------------------------------------

    def stuck(self, file_name: str) -> tuple[int, str]:
        """How many runs left this file for a person, and since when.

        Returns (0, "") for a file nobody has seen. A count of 3 means
        three runs proposed nothing and a person settled nothing, which
        is worth saying on the screen. It is NEVER a reason to stop
        flagging the file: the flag describes the survey now, and age is
        context for the reader, not permission to go quiet.
        """
        seen = [e for e in self.entries
                if e.get("kind") == "needs_human"
                and _name(e.get("file")) == _name(file_name)]
        return (len(seen), str(seen[0].get("at", "")) if seen else "")

    # -- where a file came from -------------------------------------------

    def origin_of(self, filed_path: str) -> str:
        """The name a filed document had before the rename, or "".

        Once ``annual report 2024.docx`` becomes ``GEO_2024_LFS_AR-Main
        .docx``, the old name is on no disk anywhere. This is the only
        place that still connects them.
        """
        for entry in reversed(self.entries):
            if entry.get("kind") == "filed" and entry.get("to") == filed_path:
                return str(entry.get("from") or "")
        return ""

    # -- what a person answered -------------------------------------------

    def last_answer(self, question: str) -> str:
        """The most recent answer to this question, "yes", "no" or "".

        The one thing the disk truly cannot hold. A survey where somebody
        declined the filing looks exactly like a survey nobody has opened.
        """
        for entry in reversed(self.entries):
            if entry.get("kind") == "consent" and entry.get("question") == question:
                return str(entry.get("answer") or "")
        return ""

    # -- where the log and the disk disagree ------------------------------

    def missing_from_disk(self, survey_root: Path | str) -> list[str]:
        """Filings the log claims that the disk does not have.

        Someone restored a backup, or moved a file by hand, or a filing
        was recorded and then undone. The check must treat these files as
        unfiled, because the disk is the truth. Reporting the difference
        is how a person finds out the two ever diverged.
        """
        root = Path(survey_root)
        gone = []
        for entry in self.entries:
            target = entry.get("to")
            if entry.get("kind") == "filed" and target:
                if not (root / str(target)).is_file():
                    gone.append(str(target))
        return gone
