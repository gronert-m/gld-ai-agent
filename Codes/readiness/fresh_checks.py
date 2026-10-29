"""Fresh check records after a change: the reruns and the courtesy check.

The owner, 2026-10-02: "if i make changes with the agent in the
harmnization-readiness, it should automatically re-run the check so that
the recorded run is updated, or whne harmonization-prep runs, it should do
a courtesy data and doc check, only if BLOCKED/Review".

Two callers use this module.

  * harmonization-readiness, when an agent closes. The agent session made
    a change when the data log or the doc log holds a new change entry by
    "person via chat", or the chat's receipt chat_changes.json or
    conversion_history.json grew. Then data-check and the doc check run
    again, so the recorded runs describe the survey as it is now. With no
    change, nothing runs again.
  * harmonization-prep, at its readiness gate. When both checks have a
    record and the last recorded state of one is not clean (REVIEW,
    BLOCKED, NOT RUN or another word), prep runs both checks again before
    the rule decides. CHANGED (2026-10-27, check audit): a missing state
    is a flag of the rule now, and prep goes on. Before, prep said to run
    harmonization-readiness first and stopped. So the free data-check
    runs alone when its own record cannot answer the rule: no data-check
    record, a data log that the run cannot read, or a record that is not
    OK and has no "stops" field (a record from before 2026-10-02). The
    rule then decides on the new record, so two copies of one dataset in
    Data/Stata still stop prep. When data-check fails again, the rule
    names the gap as a flag, and prep goes on. CHANGED (2026-10-28, the
    stop for two copies): when data-check fails again and leaves no record
    that the rule can read, the courtesy check counts two copies of one
    dataset in this process (data_check.copy_counts) and holds counts
    above zero for the rule (readiness_rule.hold_found_copies). So two
    copies still stop prep after an unreadable log, a crash or a timeout.
    Every other gap stays a flag. CHANGED (2026-10-28, copy count limit):
    the copy count runs in a child process and gets the time that
    data-check left of its DATA_TIMEOUT_SECONDS. When that time ends, the
    count gives no stop, and one courtesy line says that it did not
    finish. So the flag of the gap stays. After a data-check timeout, no
    time is left, and the count does not start. A survey with no
    harmonization-readiness folder gets no new folder for a clean result:
    data-check runs into a temporary folder, and only a record of two
    copies of one dataset goes into the metadata folder. A missing or
    unreadable doc record runs nothing, because a doc check can need paid
    calls.

data-check is free and local. The doc check runs free from the answer
cache (--max-model-calls 0). When it needs fresh paid calls, it asks first
with the cost text of the chat's run_doc_check (survey_tools.
doc_check_cost_lines), and a no leaves the old record. The doc check runs
with --no-ask, so it files nothing and asks nothing in the child.

The module writes no record of its own. data-check and the doc check
write their run entries, and a declined spend is one consent entry in
the data log, as run_doc_check writes it. The data-check that runs in
this process (_data_check_here) writes only into a temporary folder,
which it removes.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import gld_settings  # noqa: E402
import readiness_rule  # noqa: E402
import runlog  # noqa: E402

DATA_CHECK = HERE.parent / "datacheck" / "data_check.py"
# The committed prompt of the classifier, which every live doc check sends.
CLASSIFIER_PROMPT = HERE.parent / "docreview" / "classifier_prompt.txt"
# The answer cache of the doc check, in the docs folder.
CACHE_FILENAME = "classifier_answers.json"
# The agent's own actor word in the logs (survey_tools._record_change).
AGENT_ACTOR = "person via chat"
# The kinds of a log entry that change the survey or its waivers. A run, a
# consent, a needs_human row and a failed attempt change nothing.
CHANGE_KINDS = frozenset({
    "renamed", "moved", "copied", "converted", "converted_dataset",
    "archived", "folder_created", "split_pdf", "merged_pdfs", "waived",
    "waiver_revoked", "filed", "doc_promoted", "doc_set_aside",
    "readme_moved", "readme_written",
})
# The words of each kind, for the one line that names the changes.
KIND_WORDS = {
    "renamed": "renamed", "moved": "moved", "copied": "copied",
    "converted": "converted", "converted_dataset": "converted",
    "archived": "archived", "folder_created": "folder made",
    "split_pdf": "PDF split", "merged_pdfs": "PDFs merged",
    "waived": "waived", "waiver_revoked": "waiver revoked",
    "filed": "filed", "doc_promoted": "copied to _A_GLD",
    "doc_set_aside": "moved to an _A_GLD archive",
    "readme_moved": "ReadMe moved", "readme_written": "note written",
}
# The item of changes_since for a log whose changes the run cannot tell:
# "unknown:data_log.jsonl". changes_line says so in words.
UNKNOWN = "unknown:"
CHANGES_FILENAME = "chat_changes.json"
CONVERSIONS_FILENAME = "conversion_history.json"
# The time that data-check may take. Since 2026-10-28 (copy count limit),
# the copy count of the courtesy check gets what data-check left of it.
DATA_TIMEOUT_SECONDS = 900
# The clock of that time. A test replaces this name, not the clock of the
# whole process.
_clock = time.monotonic


# ---------------------------------------------------------------------------
# what an agent session changed
# ---------------------------------------------------------------------------


def _say_dim(text: str) -> None:
    """One dim line on the screen of the run: a dim line of the block on
    the vertical screen, and an indented dim line on the long screen
    (GLD_SCREEN=long). A screen that fails prints the plain text."""
    try:
        if os.environ.get("GLD_SCREEN", "").strip().casefold() == "long":
            import ui  # noqa: PLC0415

            ui.styled("   " + text, "dim")
            return
        import blocks  # noqa: PLC0415
        import child_screen  # noqa: PLC0415

        blocks.Blocks(child_screen.Screen(sys.stdout)).dim(text)
    except Exception:  # noqa: BLE001 - a flag line never stops the run
        print(text)


def _error_words(error: OSError) -> str:
    """The error of a log read, as "Windows error 22, Invalid argument"."""
    cause = getattr(error, "original", error)
    number = getattr(cause, "winerror", None) or cause.errno
    words = cause.strerror or str(cause) or type(cause).__name__
    if number is None:
        return words
    system = "Windows error" if os.name == "nt" else "error"
    return f"{system} {number}, {words}"


def _unreadable(path: Path, error: OSError,
                say: Callable[[str], None] | None) -> None:
    """The one flag line of a log that the run could not read. When
    OneDrive keeps the file online only, the line also says how to keep
    it on the computer (runlog.online_only_note)."""
    note = getattr(error, "note", None)
    if note is None:
        note = runlog.online_only_note(path)
    (say or _say_dim)(
        f"{path.name} could not be read ({_error_words(error)}), so the run "
        "cannot tell what an agent session changes in it. The run goes on."
        + (f" {note}" if note else ""))


def _count_entries(path: Path,
                   say: Callable[[str], None] | None = None) -> int | None:
    """The entry count of a log, or None when the run cannot read it.

    CHANGED (2026-10-17, owner's report): an unreadable log no longer
    stops the run. runlog.read_entries tries the read 3 times. Then the
    mark is unknown (None), and one flag line names the file and the
    error.
    """
    try:
        return sum(1 for _ in runlog.read_entries(path))
    except OSError as error:
        _unreadable(path, error, say)
        return None


def _receipt_count(metadata_dir: Path) -> int:
    try:
        blob = json.loads((metadata_dir / CHANGES_FILENAME)
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    changes = blob.get("changes") if isinstance(blob, dict) else None
    return len(changes) if isinstance(changes, list) else 0


def _last_conversion(metadata_dir: Path) -> str:
    try:
        blob = json.loads((metadata_dir / CONVERSIONS_FILENAME)
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    runs = blob.get("runs") if isinstance(blob, dict) else None
    if not isinstance(runs, list) or not runs or not isinstance(runs[-1], dict):
        return ""
    return str(runs[-1].get("at_utc") or "")


def log_marks(metadata_dir: Path | str,
              say: Callable[[str], None] | None = None) -> dict[str, Any]:
    """The place of each change record now, before an agent session opens.

    The entry count of each log, the length of the chat's receipt, and
    the time of the last conversion. changes_since reads what came after.
    The count of a log that the run cannot read is None (unknown), and
    ``say`` (default: a dim line on the screen) gets one flag line.
    """
    metadata_dir = Path(metadata_dir)
    return {
        "data": _count_entries(metadata_dir / "data_log.jsonl", say),
        "doc": _count_entries(metadata_dir / "doc_log.jsonl", say),
        "receipt": _receipt_count(metadata_dir),
        "conversion": _last_conversion(metadata_dir),
    }


def changes_since(metadata_dir: Path | str, marks: dict[str, Any],
                  say: Callable[[str], None] | None = None) -> list[str]:
    """The changes the agent session made, as short words. [] for none.

    A change is a new log entry of a CHANGE_KINDS kind by the agent, with
    no outcome (the entry of a step that worked), a new entry in the
    chat's receipt, or a new conversion run. Each log change gives one
    item. The receipt and the conversion history give an item only when
    the logs gave none, so one change is not counted twice.

    CHANGED (2026-10-17, owner's report): a log with an unknown mark
    (None), or a log that the run cannot read now, gives the item
    "unknown:<file>", never []. [] would say that nothing changed. A read
    that fails now also gives one flag line to ``say``.
    """
    metadata_dir = Path(metadata_dir)
    items: list[str] = []
    for which in ("data", "doc"):
        path = metadata_dir / f"{which}_log.jsonl"
        mark = marks.get(which, 0)
        if mark is None:
            items.append(UNKNOWN + path.name)
            continue
        try:
            entries = list(runlog.read_entries(path))
        except OSError as error:
            _unreadable(path, error, say)
            items.append(UNKNOWN + path.name)
            continue
        for entry in entries[int(mark or 0):]:
            if (entry.get("kind") in CHANGE_KINDS
                    and entry.get("actor") == AGENT_ACTOR
                    and entry.get("outcome", "done") == "done"):
                items.append(KIND_WORDS.get(entry["kind"], entry["kind"]))
    if not items:
        extra = _receipt_count(metadata_dir) - int(marks.get("receipt") or 0)
        items += ["changed"] * max(extra, 0)
    if not items and _last_conversion(metadata_dir) != marks.get("conversion"):
        items.append("converted")
    return items


def changes_line(items: list[str], who: str = "The agent") -> str:
    """One line that names the changes: "The agent made 2 change(s) ...".

    An unknown item (a log that the run could not read) gives the
    sentence "The changes in data_log.jsonl are unknown, because the run
    could not read it." (Added 2026-10-17).
    """
    unknown = [item[len(UNKNOWN):] for item in items
               if item.startswith(UNKNOWN)]
    known = [item for item in items if not item.startswith(UNKNOWN)]
    parts: list[str] = []
    if known or not unknown:
        counts: dict[str, int] = {}
        for item in known:
            counts[item] = counts.get(item, 0) + 1
        words = ", ".join(f"{n} {word}" for word, n in counts.items())
        parts.append(f"{who} made {len(known)} change(s) ({words}).")
    if unknown:
        parts.append(f"The changes in {' and '.join(unknown)} are unknown, "
                     "because the run could not read "
                     f"{'it' if len(unknown) == 1 else 'them'}.")
    return " ".join(parts)


# ---------------------------------------------------------------------------
# the reruns
# ---------------------------------------------------------------------------


def rerun_data_check(survey: Path | str,
                     metadata_dir: Path | str) -> tuple[int, str | None]:
    """Run data-check again, quietly. (exit code, the recorded state).

    data-check is free and local. It writes its own run entry. The state
    is read back from the data log, so a crash (no entry) reads as the
    old state.
    """
    try:
        result = subprocess.run(
            [sys.executable, str(DATA_CHECK), str(survey),
             "--metadata-dir", str(metadata_dir)],
            capture_output=True, text=True, timeout=DATA_TIMEOUT_SECONDS)
        code = result.returncode
    except subprocess.TimeoutExpired:
        code = -1
    except OSError:
        code = -2
    return code, _recorded_state(metadata_dir, "data")


def live_config_text(docs_dir: Path | str) -> str:
    """The live config of the doc check, from the classifier defaults.

    The text is the config that harmonization-readiness writes on a live
    doc-review run (run_readiness.main): live mode, the committed prompt,
    the answer cache in ``docs_dir`` and the gateway model of the
    settings. The other values are the defaults of
    classifier_config.load_classifier_config. A JSON string is a valid
    YAML double-quoted scalar, so a Windows path keeps its backslashes.

    Added 2026-10-27 (check audit): the courtesy check and each doc check
    rerun needed live_config.yaml, and only a live doc-review run wrote
    it. Without the file the rerun did not happen. The owner: "checks
    flag, never block". The answer cache is keyed by the file hash, the
    model and the prompt, so the same values read the same cached answers.
    A paid call still asks for its typed yes first.
    """
    prompt_path = CLASSIFIER_PROMPT.resolve()
    cache_path = Path(docs_dir) / CACHE_FILENAME
    model = gld_settings.get("MAIFACTORY_MODEL", "gpt-5.6-sol")
    lines = [
        "mode: live",
        "prompt:",
        f"  path: {json.dumps(str(prompt_path))}",
        "cache:",
        "  enabled: true",
        f"  responses_path: {json.dumps(str(cache_path))}",
        "model:",
        "  provider: wb_gateway",
        f"  id: {json.dumps(model)}",
    ]
    return "\n".join(lines) + "\n"


@dataclass
class DocRerun:
    """The answer of rerun_doc_check. ``said`` is one line for the screen."""

    ran: bool
    state: str | None
    said: str
    fresh: int = 0
    notes: list[str] = field(default_factory=list)


def _record_spend_decline(metadata_dir: Path, survey_id: str) -> None:
    """A declined spend, in the DATA log, as run_doc_check records it.

    A doc-log decline would be counted as a declined action on the doc
    screen (doc_check.declines_in_last_run), so the decline goes into the
    data log under the one spend question.
    """
    try:
        import survey_tools  # noqa: PLC0415

        runlog.RunLog(metadata_dir, "data", survey_id).record(
            "consent", actor="person", outcome="declined", answer="no",
            question=survey_tools.SPEND_QUESTION)
    except Exception:  # noqa: BLE001 - a log never stops the run
        pass


def rerun_doc_check(*, doc_dir: Path | str | None, docs_dir: Path | str,
                    metadata_dir: Path | str, survey_id: str,
                    who: str, confirm: Callable[[str], Any],
                    panel: Callable[[str, list[str]], None] | None = None,
                    may_ask: bool = True, why_not_ask: str = "",
                    before_paid: Callable[[], bool] | None = None) -> DocRerun:
    """Run the doc check again: free from the cache, or after a typed yes.

    ``who`` starts the cost text ("harmonization-readiness proposes to
    RE-RUN the document check:"). ``may_ask`` False means a paid run is
    not offered; ``why_not_ask`` then says why. ``before_paid`` runs after
    a yes and before the child, for the sign-in question; False stops the
    run. A run that does not happen leaves the old record, and ``said``
    says so.
    """
    import survey_tools  # noqa: PLC0415 - late: the chat tools are heavy
    import ui  # noqa: PLC0415

    old = "The old doc check record stands."
    if doc_dir is None or not Path(doc_dir).is_dir():
        return DocRerun(False, None, "The doc check could not run again: no "
                                     f"Doc folder was found. {old}")
    count, refusal = survey_tools.count_doc_check(Path(doc_dir),
                                                  Path(docs_dir))
    if count is None:
        return DocRerun(False, None,
                        f"The doc check could not run again: {refusal} {old}")
    if count.fresh:
        if not may_ask:
            return DocRerun(False, None,
                            f"The doc check needs billable model calls for "
                            f"{len(count.fresh)} file(s), and "
                            f"{why_not_ask or 'no paid run is offered here'}. "
                            f"{old}", fresh=len(count.fresh))
        (panel or ui.confirm_panel)(
            "run doc check", survey_tools.doc_check_cost_lines(count, who))
        try:
            answer = confirm("  Type yes to spend the model calls: ")
        except EOFError:
            answer = ""
        if not ui.is_yes(answer):
            _record_spend_decline(Path(metadata_dir), survey_id)
            return DocRerun(False, None,
                            "The doc check did not run again: the model "
                            f"calls were not confirmed. {old}",
                            fresh=len(count.fresh))
        if before_paid is not None and not before_paid():
            return DocRerun(False, None,
                            f"The doc check did not run again: the sign-in "
                            f"stopped it. {old}", fresh=len(count.fresh))
    command = survey_tools.doc_check_command(count, Path(doc_dir),
                                             Path(docs_dir),
                                             Path(metadata_dir))
    returncode, stdout, stderr = survey_tools.run_doc_check_child(command)
    if returncode is None:
        return DocRerun(False, None,
                        "The doc check ran too long and was stopped. Every "
                        f"answer already paid for is in the cache. {old}",
                        fresh=len(count.fresh))
    if returncode == 2 and "REFUSED" in stderr and count.ceiling == 0:
        return DocRerun(False, None,
                        "The doc check could not run free: a document at the "
                        "top of Doc changed since the count, so it is not in "
                        f"the answer cache. {old}")
    if returncode not in (0, 1):
        # The last line the child said, so the failure has a reason.
        said = [line.strip() for line in (stderr or stdout).splitlines()
                if line.strip()]
        why = f" It said: {said[-1][:200]}" if said else ""
        return DocRerun(False, None,
                        f"The doc check failed (exit {returncode}).{why} "
                        f"{old}", fresh=len(count.fresh))
    state = _recorded_state(metadata_dir, "doc")
    cost = ("free from the answer cache" if count.ceiling == 0 else
            f"{len(count.fresh)} file(s) sent for billable calls, capped at "
            f"{count.ceiling}")
    return DocRerun(True, state,
                    f"The doc check ran again ({cost}): {state}.",
                    fresh=len(count.fresh))


# ---------------------------------------------------------------------------
# the courtesy check of harmonization-prep
# ---------------------------------------------------------------------------


@dataclass
class Courtesy:
    """The answer of courtesy_check. ``lines`` go on the screen.

    CHANGED (2026-10-28, the stop for two copies): ``copies`` holds the
    counts of two copies of one dataset that the copy count of the courtesy
    check found when data-check left no record that the rule can read
    (readiness_rule.hold_found_copies). It is {} otherwise."""

    ran: bool = False
    lines: list[str] = field(default_factory=list)
    before: dict[str, str | None] = field(default_factory=dict)
    after: dict[str, str | None] = field(default_factory=dict)
    copies: dict[str, int] = field(default_factory=dict)


def _recorded_state(metadata_dir: Path | str, which: str) -> str | None:
    """The last recorded state of a check, None when it never ran, or
    UNREADABLE_STATE when the run cannot read its log (added 2026-10-27)."""
    try:
        return readiness_rule.last_check_state(metadata_dir, which)
    except runlog.LogReadError:
        return UNREADABLE_STATE


# The state word of a run log that the run cannot read, in the courtesy
# lines. Added 2026-10-27 (check audit).
UNREADABLE_STATE = "unknown"


# Why the data record cannot answer the stops of the readiness rule. The
# courtesy check then runs data-check alone (added 2026-10-27, check
# audit). The words go into the courtesy line.
GAP_NO_RECORD = "data-check has no recorded run"
GAP_UNREADABLE = "the run could not read the data-check record"
GAP_NO_COUNTS = ("the last data-check record is not OK and does not name "
                 "its causes")


@dataclass
class _Records:
    """The two records that the courtesy check reads, read one time.

    ``data_entry`` is the newest data-check run entry, and
    ``data_unreadable`` is True when the run cannot read the data log.
    ``states`` holds the state word of each check, None for no record,
    and UNREADABLE_STATE for a log that the run cannot read."""

    states: dict[str, str | None]
    data_entry: dict[str, Any] | None = None
    data_unreadable: bool = False


def _read_records(metadata_dir: Path | str) -> _Records:
    try:
        entry = readiness_rule.last_run(metadata_dir, "data")
        unreadable = False
    except runlog.LogReadError:
        entry, unreadable = None, True
    data_state = (UNREADABLE_STATE if unreadable
                  else entry.get("state") if entry else None)
    return _Records(states={"data": data_state,
                            "doc": _recorded_state(metadata_dir, "doc")},
                    data_entry=entry, data_unreadable=unreadable)


def _data_gap(records: _Records) -> str:
    """Why the data record cannot answer the rule, or "" when it can.

    The rule finds two copies of one dataset only in the "stops" field of
    the data record. With no record, a log that the run cannot read, or
    a record that is not OK and has no "stops" field, the rule cannot see
    them. Added 2026-10-27 (check audit), for the stop that waits for the
    owner's decision. CHANGED (2026-10-28, the stop for two copies): the
    rule reads the record in the same way (readiness_rule.record_answers)."""
    if records.data_unreadable:
        return GAP_UNREADABLE
    entry = records.data_entry
    if entry is None:
        return GAP_NO_RECORD
    if not readiness_rule.record_answers(entry, False):
        return GAP_NO_COUNTS
    return ""


def _both_unclean(records: _Records) -> bool:
    """True when both checks have a record and one record is not clean.
    The owner, 2026-10-02: "only if BLOCKED/Review"."""
    states = records.states
    if any(state in (None, UNREADABLE_STATE) for state in states.values()):
        return False
    return any(states[which] != readiness_rule.CLEAN_STATE[which]
               for which in states)


def needs_courtesy(metadata_dir: Path | str, *,
                   records: _Records | None = None) -> bool:
    """True when the courtesy check runs a check again.

    Both checks run again when both have a record and one record is not
    clean. The owner, 2026-10-02: "only if BLOCKED/Review".

    CHANGED (2026-10-27, check audit): the free data-check also runs alone
    when the data record cannot answer the rule (_data_gap): no record, a
    data log that the run cannot read, or a record that is not OK and has
    no "stops" field. Before, nothing ran then, and prep stopped on the
    missing record. A missing or unreadable doc record still runs nothing,
    and the rule names it as a flag. ``records`` is the reading of
    courtesy_check, so the logs are read one time.
    """
    records = records or _read_records(metadata_dir)
    return _both_unclean(records) or bool(_data_gap(records))


def courtesy_check(survey: Path | str, metadata_dir: Path | str,
                   docs_dir: Path | str, *, doc_dir: Path | str | None = None,
                   confirm: Callable[[str], Any],
                   panel: Callable[[str, list[str]], None] | None = None,
                   may_ask: bool = True, why_not_ask: str = "",
                   before_paid: Callable[[], bool] | None = None) -> Courtesy:
    """prep's courtesy check: both checks again when a record is not clean.

    Nothing runs when both records are clean. CHANGED (2026-10-27, check
    audit): a missing record is a flag of the readiness rule now, and prep
    goes on. Before, prep said to run harmonization-readiness first and
    stopped. So when the data record cannot answer the rule (_data_gap),
    the free data-check runs alone, and the rule decides on its new
    record. A survey with no harmonization-readiness folder goes through
    _courtesy_without_folder, which makes the folder only for a record of
    two copies of one dataset. A missing or unreadable doc record runs
    nothing.

    The first line says that prep ran the courtesy check and what
    changed. A second line says why the doc check could not run, when it
    could not; prep then decides on the old record.
    """
    metadata_dir = Path(metadata_dir)
    # Added 2026-10-28 (the stop for two copies): each courtesy check starts
    # with no held counts of two copies for this folder.
    readiness_rule.drop_found_copies(metadata_dir)
    records = _read_records(metadata_dir)
    before = dict(records.states)
    result = Courtesy(before=before)
    if not needs_courtesy(metadata_dir, records=records):
        return result
    gap = "" if _both_unclean(records) else _data_gap(records)
    if gap == GAP_NO_RECORD and not metadata_dir.is_dir():
        return _courtesy_without_folder(survey, metadata_dir, result)
    result.ran = True
    data_started = _clock()
    code, data_after = rerun_data_check(survey, metadata_dir)
    # Added 2026-10-28 (copy count limit): the time that data-check left
    # for the copy count. The doc check below does not use it.
    left = _time_left(data_started)
    if gap:
        # Added 2026-10-27 (check audit): data-check alone. The doc record
        # stays as it is.
        result.after = {"data": data_after, "doc": before["doc"]}
        result.lines.append(
            f"Courtesy check: {gap}, so prep ran data-check: "
            f"{_data_words(before['data'], data_after, code)}.")
        _hold_copies_without_record(survey, metadata_dir, result, left)
        return result
    doc_dir = Path(doc_dir) if doc_dir else readiness_rule.find_doc_dir(survey)
    doc = rerun_doc_check(
        doc_dir=doc_dir, docs_dir=docs_dir, metadata_dir=metadata_dir,
        survey_id=Path(survey).name, who="harmonization-prep",
        confirm=confirm, panel=panel, may_ask=may_ask,
        why_not_ask=why_not_ask, before_paid=before_paid)
    doc_after = _recorded_state(metadata_dir, "doc")
    result.after = {"data": data_after, "doc": doc_after}

    data_words = _data_words(before["data"], data_after, code)
    doc_words = (_change("the doc check", before["doc"], doc_after)
                 if doc.ran else f"the doc check stays {doc_after}")
    result.lines.append(
        "Courtesy check: a recorded state was not clean, so prep ran the "
        f"checks again: {data_words}; {doc_words}.")
    if not doc.ran:
        result.lines.append(doc.said.replace(
            "The old doc check record stands.",
            "Prep decides on the old doc check record."))
    # Added 2026-10-28 (the stop for two copies): a record from before
    # 2026-10-02 has no "stops" field. When data-check fails again, that
    # record stays, and it cannot tell two copies either.
    _hold_copies_without_record(survey, metadata_dir, result, left)
    return result


# The courtesy line of two copies of one dataset that data-check found in
# this process with no record (added 2026-10-28, the stop for two copies).
COPIES_FOUND_LINE = ("Courtesy check: data-check left no record that the "
                     "readiness rule can read. A copy count in this run "
                     "found {detail}, so prep stops until you decide.")
# The error word of a copy count that the time limit stopped, and its
# courtesy line (added 2026-10-28, copy count limit). {limit} is the time
# of DATA_TIMEOUT_SECONDS in words, for example "15 minutes".
COPY_COUNT_LATE = "time limit"
COPY_COUNT_LATE_LINE = ("Courtesy check: the copy count did not finish in "
                        "the {limit} that prep gives data-check, so prep "
                        "cannot tell if a dataset has two copies. The flag "
                        "of the data-check record stays.")


def _time_left(started: float) -> float:
    """The seconds of DATA_TIMEOUT_SECONDS that are left after a data-check
    run that started at ``started`` (added 2026-10-28, copy count limit).
    Zero or less after a timeout."""
    return DATA_TIMEOUT_SECONDS - (_clock() - started)


def _limit_words() -> str:
    """DATA_TIMEOUT_SECONDS in words: "15 minutes", or "90 seconds" when
    the time is not a whole number of minutes (added 2026-10-28)."""
    seconds = DATA_TIMEOUT_SECONDS
    if seconds >= 60 and seconds % 60 == 0:
        minutes = int(seconds // 60)
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    return f"{seconds:g} second{'s' if seconds != 1 else ''}"


def _hold_copies_without_record(survey: Path | str, metadata_dir: Path,
                                result: Courtesy, seconds: float) -> None:
    """Look for two copies of one dataset when the new data record still
    cannot tell them (added 2026-10-28, the stop for two copies).

    data-check ran again, and the record of the rule still has a gap
    (_data_gap): the log cannot be read, data-check crashed or timed out
    and wrote no record, or the old record has no "stops" field. Then the
    two counts of data_check.copy_counts run (_copies_here). They read the
    names, the sizes, the digests and the headers of the data files, and
    the profiles of the .dta files that look alike. Counts above zero go to
    readiness_rule.hold_found_copies, so the rule stops prep in this
    process, and one courtesy line says so. When the counts are zero or
    cannot be found, nothing changes: the rule names the gap as a flag.

    CHANGED (2026-10-28, copy count limit): the count gets ``seconds``, the
    time that data-check left. Before, it had no time limit."""
    if not _data_gap(_read_records(metadata_dir)):
        return
    _count_and_hold(survey, metadata_dir, result, seconds)


def _count_and_hold(survey: Path | str, metadata_dir: Path,
                    result: Courtesy, seconds: float) -> None:
    """Run the copy count with ``seconds`` and hold counts above zero
    (_hold). A count that the time limit stopped holds nothing and adds
    the one courtesy line COPY_COUNT_LATE_LINE. A count that fails in
    another way holds nothing and adds no line, as before. Added
    2026-10-28 (copy count limit)."""
    counts, error = _copies_here(survey, seconds)
    if error == COPY_COUNT_LATE:
        result.lines.append(COPY_COUNT_LATE_LINE.format(limit=_limit_words()))
    elif not error:
        _hold(metadata_dir, counts, result)


def _hold(metadata_dir: Path, counts: dict[str, int],
          result: Courtesy) -> None:
    """Hold the counts of two copies above zero for the rule, and add the
    one courtesy line (added 2026-10-28, the stop for two copies). Zero
    counts hold nothing and add no line."""
    readiness_rule.hold_found_copies(metadata_dir, counts)
    result.copies = readiness_rule.found_copies(metadata_dir)
    if not result.copies:
        return
    detail = "; ".join(f"{number} {readiness_rule.DATA_STOP_WORDS[key]}"
                       for key, number in result.copies.items())
    result.lines.append(COPIES_FOUND_LINE.format(detail=detail))


def _copies_here(survey: Path | str,
                 seconds: float) -> tuple[dict[str, int], str]:
    """(the counts of STOP_KEYS above zero, "") from data_check.copy_counts,
    or ({}, COPY_COUNT_LATE) when ``seconds`` ran out, or ({}, the error
    words) when the count could not run. It writes nothing, and its screen
    text and warnings stay off the screen. Added 2026-10-28 (the stop for
    two copies).

    CHANGED (2026-10-28, copy count limit): the count runs in a child
    process (data_check.py --copy-counts) with ``seconds`` as its time
    limit, and the child stops when the time ends. Before, it ran in this
    process with no time limit. With no time left, no child starts. The
    counts still go to the rule in this process. As before, any other
    fault of the count gives ({}, the error words) and never stops prep."""
    if seconds <= 0:
        return {}, COPY_COUNT_LATE
    try:
        done = subprocess.run(
            [sys.executable, str(COPY_COUNT_SCRIPT),
             str(Path(survey).resolve()), "--copy-counts"],
            capture_output=True, text=True, errors="replace",
            timeout=seconds)
    except subprocess.TimeoutExpired:
        return {}, COPY_COUNT_LATE
    except Exception as error:  # noqa: BLE001 - a fault of the count is a flag
        return {}, type(error).__name__
    code = getattr(done, "returncode", None)
    if code != 0:
        return {}, f"exit {code}"
    stdout = done.stdout if isinstance(done.stdout, str) else ""
    said = [line for line in stdout.splitlines() if line.strip()]
    try:
        counts = json.loads(said[-1])
        if not isinstance(counts, dict):
            raise ValueError("the counts are not an object")
        return ({key: int(counts.get(key) or 0)
                 for key in readiness_rule.STOP_KEYS
                 if int(counts.get(key) or 0) > 0}, "")
    except (IndexError, TypeError, ValueError):
        return {}, "no counts"


# The datacheck folder, for the data-check that runs in this process.
DATACHECK_DIR = HERE.parent / "datacheck"
# The script of the copy count (added 2026-10-28, copy count limit). It is
# the script of DATA_CHECK, named apart so that a test can make data-check
# fail and keep the copy count.
COPY_COUNT_SCRIPT = DATACHECK_DIR / "data_check.py"


def _data_check_here(survey: Path | str
                     ) -> tuple[str | None, dict[str, int], str]:
    """data-check in this process, into a temporary folder that is removed
    after the run. (the state word, the counts of the stop keys above zero,
    "") or (None, {}, the error name) when the check could not run.

    Added 2026-10-27 (check audit), for a survey with no
    harmonization-readiness folder. The run writes nothing into the
    survey, and its screen text and warnings are kept off the screen.
    CHANGED (2026-10-28, the stop for two copies): it gives the counts of
    the stop keys, not only their names, so the courtesy check can hold
    them (readiness_rule.hold_found_copies)."""
    import contextlib  # noqa: PLC0415
    import io  # noqa: PLC0415
    import tempfile  # noqa: PLC0415
    import warnings  # noqa: PLC0415

    try:
        if str(DATACHECK_DIR) not in sys.path:
            sys.path.insert(0, str(DATACHECK_DIR))
        import data_check  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as scratch, \
                contextlib.redirect_stdout(io.StringIO()), \
                warnings.catch_warnings():
            warnings.simplefilter("ignore")
            summary = data_check.run_data_check(Path(survey).resolve(),
                                                Path(scratch))
        counts = summary.get("counts") or {}
        copies = {key: data_check.open_count(counts, key)
                  for key in readiness_rule.STOP_KEYS
                  if data_check.open_count(counts, key) > 0}
        status = summary.get("status", "")
        return data_check.STATUS_WORDS.get(status, status), copies, ""
    except (Exception, SystemExit) as error:  # noqa: BLE001 - a flag
        return None, {}, type(error).__name__


def _courtesy_without_folder(survey: Path | str, metadata_dir: Path,
                             result: Courtesy) -> Courtesy:
    """The courtesy check of a survey with no harmonization-readiness folder.

    Added 2026-10-27 (check audit). Prep makes nothing under
    Work/harmonization-readiness for its own outputs (the owner,
    2026-09-19: "it should just be in harmonization-prep in Work"). So
    data-check first runs in this process into a temporary folder. When it
    finds two copies of one dataset, data-check runs again for its record
    (rerun_data_check), which makes the metadata folder, so the rule sees
    the stop that waits for the owner. Otherwise prep keeps no data-check
    record, and the rule names the missing record as a flag. With no .dta
    in Data/Stata, nothing runs, because the rule stops on that itself.

    CHANGED (2026-10-28, the stop for two copies): when the run for the
    record fails (a crash or a timeout) and leaves no record, the counts of
    the run in this process are held (readiness_rule.hold_found_copies), so
    the rule still stops prep. Before, the rule then had no record, and the
    two copies gave only a flag.

    CHANGED (2026-10-28, copy count limit): that count gets the time that
    the run in this process left of DATA_TIMEOUT_SECONDS (_count_and_hold).
    """
    if not readiness_rule.has_stata_dta(readiness_rule.find_master(survey)):
        return result
    result.ran = True
    started = _clock()
    state, copies, error = _data_check_here(survey)
    head = f"Courtesy check: {GAP_NO_RECORD}, so prep ran data-check:"
    if error:
        result.after = {"data": None, "doc": result.before["doc"]}
        result.lines.append(
            f"{head} data-check could not run ({error}) and wrote no "
            "record.")
        # Added 2026-10-28 (the stop for two copies): the two counts alone
        # skip the slow steps of the check, so they can run when the whole
        # check crashed.
        _count_and_hold(survey, metadata_dir, result, _time_left(started))
        return result
    if not copies:
        result.after = {"data": None, "doc": result.before["doc"]}
        result.lines.append(
            f"{head} data-check says {state} and found no second copy of "
            "one dataset. The survey has no harmonization-readiness folder, "
            "so prep keeps no data-check record. Run harmonization-readiness "
            "to see the report.")
        return result
    code, data_after = rerun_data_check(survey, metadata_dir)
    result.after = {"data": data_after, "doc": result.before["doc"]}
    result.lines.append(f"{head} {_data_words(None, data_after, code)}.")
    if _data_gap(_read_records(metadata_dir)):
        # Added 2026-10-28 (the stop for two copies): the run for the
        # record left no record that the rule can read.
        _hold(metadata_dir, copies, result)
    return result


def _change(name: str, old: str | None, new: str | None) -> str:
    """"data-check REVIEW -> OK", "data-check still REVIEW", or, with no
    record before, "data-check now OK" (added 2026-10-27)."""
    if old is None:
        return (f"{name} now {new}" if new is not None
                else f"{name} has no record")
    return f"{name} {old} -> {new}" if old != new else f"{name} still {new}"


def _data_words(old: str | None, new: str | None, code: int) -> str:
    """The data part of the courtesy line. A data-check run that failed
    says its exit code."""
    if code in (0, 1):
        return _change("data-check", old, new)
    if new is None:
        return f"data-check failed (exit {code}) and wrote no record"
    return f"data-check failed (exit {code}) and stays {new}"
