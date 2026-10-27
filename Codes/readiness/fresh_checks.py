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
  * harmonization-prep, at its readiness gate. When the last recorded
    state of a check is not clean (REVIEW, BLOCKED, NOT RUN or another
    word), prep runs both checks again before the rule decides. When a
    state was never recorded, nothing runs: prep says to run
    harmonization-readiness first, as before.

data-check is free and local. The doc check runs free from the answer
cache (--max-model-calls 0). When it needs fresh paid calls, it asks first
with the cost text of the chat's run_doc_check (survey_tools.
doc_check_cost_lines), and a no leaves the old record. The doc check runs
with --no-ask, so it files nothing and asks nothing in the child.

The module writes no record of its own. data-check and the doc check
write their run entries, and a declined spend is one consent entry in
the data log, as run_doc_check writes it.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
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
DATA_TIMEOUT_SECONDS = 900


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
    return code, readiness_rule.last_check_state(metadata_dir, "data")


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
    state = readiness_rule.last_check_state(metadata_dir, "doc")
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
    """The answer of courtesy_check. ``lines`` go on the screen."""

    ran: bool = False
    lines: list[str] = field(default_factory=list)
    before: dict[str, str | None] = field(default_factory=dict)
    after: dict[str, str | None] = field(default_factory=dict)


def needs_courtesy(metadata_dir: Path | str) -> bool:
    """True when both checks have a record and one record is not clean."""
    states = {which: readiness_rule.last_check_state(metadata_dir, which)
              for which in ("data", "doc")}
    if any(state is None for state in states.values()):
        return False
    return any(states[which] != readiness_rule.CLEAN_STATE[which]
               for which in states)


def courtesy_check(survey: Path | str, metadata_dir: Path | str,
                   docs_dir: Path | str, *, doc_dir: Path | str | None = None,
                   confirm: Callable[[str], Any],
                   panel: Callable[[str, list[str]], None] | None = None,
                   may_ask: bool = True, why_not_ask: str = "",
                   before_paid: Callable[[], bool] | None = None) -> Courtesy:
    """prep's courtesy check: both checks again when a record is not clean.

    Nothing runs when both records are clean, or when a check was never
    recorded (prep then says to run harmonization-readiness first). The
    first line says that prep ran the courtesy check and what changed. A
    second line says why the doc check could not run, when it could not;
    prep then decides on the old record.
    """
    metadata_dir = Path(metadata_dir)
    before = {which: readiness_rule.last_check_state(metadata_dir, which)
              for which in ("data", "doc")}
    result = Courtesy(before=before)
    if not needs_courtesy(metadata_dir):
        return result
    result.ran = True
    code, data_after = rerun_data_check(survey, metadata_dir)
    doc_dir = Path(doc_dir) if doc_dir else readiness_rule.find_doc_dir(survey)
    doc = rerun_doc_check(
        doc_dir=doc_dir, docs_dir=docs_dir, metadata_dir=metadata_dir,
        survey_id=Path(survey).name, who="harmonization-prep",
        confirm=confirm, panel=panel, may_ask=may_ask,
        why_not_ask=why_not_ask, before_paid=before_paid)
    doc_after = readiness_rule.last_check_state(metadata_dir, "doc")
    result.after = {"data": data_after, "doc": doc_after}

    def change(name: str, old: str | None, new: str | None) -> str:
        return (f"{name} {old} -> {new}" if old != new
                else f"{name} still {new}")

    data_words = change("data-check", before["data"], data_after)
    if code not in (0, 1):
        data_words = (f"data-check failed (exit {code}) and stays "
                      f"{data_after}")
    doc_words = (change("the doc check", before["doc"], doc_after)
                 if doc.ran else f"the doc check stays {doc_after}")
    result.lines.append(
        "Courtesy check: a recorded state was not clean, so prep ran the "
        f"checks again: {data_words}; {doc_words}.")
    if not doc.ran:
        result.lines.append(doc.said.replace(
            "The old doc check record stands.",
            "Prep decides on the old doc check record."))
    return result
