#!/usr/bin/env python3
"""The request log of the harmonization sessions, and the free diagnosis.

    python3 Codes/harmonization/request_log.py <survey folder> --diagnose

The request log is one JSON Lines file per run day (UTC) under the
survey's durable Work folder, in Work/harmonization/request-log/. The
section agent (candidates and audit) and the variable agent write it
through the runner's request observer (readiness_chat.build_runner).
One line per model request holds the runner record: the request
number, the status and incomplete reason, the token numbers, the tool
names, one outcome per call, whether the reply was empty, and the
seconds the request took. The session adds the step, the section, the
variable (variable agent only) and the attempt id. One more line per
session end holds the status and the reason.

The name "run log" belongs to the survey memory files of the readiness
chat (Codes/readiness/runlog.py), and that module owns the Python name
``runlog``. This file and every text call this record the request log.

Every line is value-free by construction. A line holds names, counts,
statuses and token numbers only. It never holds the model's text or a
tool call's arguments. A write failure never breaks a session: the
line is lost, and the session goes on.

This module also keeps the turn guards of the sessions (TurnWatch).
A turn whose only calls were cut off at the output limit, or had
malformed arguments, is a cut-off turn. It is not an idle turn, and it
counts on its own guard: three cut-off turns with no tool call run
between them end the session. A turn with a text reply or an empty
reply and no tool call is an idle turn: two of them end the session,
and the reason says which kind they were.

The diagnosis reads only. It prints the chain status summary line,
every current failed section attempt with its last requests, the
reason of every failed variable card, and the last 40 request-log
lines. It writes nothing in the survey and makes no model call.
"""
from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Callable, Iterable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.append(str(_folder))

LOG_DIRNAME = "request-log"
DIAGNOSE_LINES = 40
LAST_REQUESTS = 5

# The two guards of a session. Neither is a budget: each counts turns
# that did no work since the last tool call ran.
MAX_IDLE_TURNS = 2
MAX_CUT_OFF_TURNS = 3

# The runner record fields, as readiness_chat.request_record writes
# them. A line keeps these fields and nothing else.
RECORD_FIELDS = ("request_no", "status", "incomplete_reason",
                 "input_tokens", "output_tokens", "reasoning_tokens",
                 "tool_calls", "outcomes", "empty_reply", "elapsed_seconds",
                 "error_type")
OUTCOMES = ("dispatched", "cut_off", "malformed", "skipped")
CONTEXT_FIELDS = ("step", "section", "variable", "attempt_id")
STEPS = ("candidates", "audit", "variable")

# The incomplete reasons that mean the output limit. The Responses API
# says max_output_tokens; chat completions says length. A missing
# reason on an incomplete reply counts as the output limit too.
LIMIT_REASONS = frozenset({"max_output_tokens", "length", None})

_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}")
_HANDLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
_SENTENCE = re.compile(r"[a-z][a-z0-9 ,'()/-]{0,199}")
_STATUS_CODE = re.compile(r"Error code: (\d{3})")

# The reasons the guards write. Each is a code sentence.
CUT_OFF_REASON = ("the model's replies were cut off at the output limit "
                  "three times")
MALFORMED_REASON = ("the model's tool calls had malformed arguments three "
                    "times")
STOPPED_REASON = "the gateway stopped the model's replies early three times"
MIXED_CUT_REASON = ("the model's replies were cut off or had malformed tool "
                    "calls three times")
IN_A_ROW = " in a row"
NOT_IN_A_ROW = " with no tool call run between them"
TEXT_REASON = "the model replied with text and no tool call twice"
EMPTY_REASON = "the gateway returned an empty reply twice"
MIXED_IDLE_REASON = ("the model sent no tool call twice: once with a text "
                     "reply and once with an empty reply")

# A code sentence with a colon stays whole only when it is listed here.
_WHOLE_REASONS = frozenset({MIXED_IDLE_REASON})

_REPEAT_PREFIX = "the agent repeated the same call three times"
_MODEL_FAILED = "the model call failed"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _word(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if _WORD.fullmatch(text) else "other"


def _number(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _seconds(value: Any) -> float:
    try:
        return round(max(float(value), 0.0), 3)
    except (TypeError, ValueError):
        return 0.0


def clean_record(record: Any) -> dict[str, Any]:
    """The runner record with typed, value-free fields only.

    The runner already builds a value-free record. This second pass
    keeps a line value-free even when a caller hands in more: an
    unknown field is dropped, a word that is not one short identifier
    becomes "other", and a number that is not a number becomes None.
    """
    source = record if isinstance(record, dict) else {}
    calls = source.get("tool_calls")
    outcomes = source.get("outcomes")
    clean: dict[str, Any] = {
        "request_no": _number(source.get("request_no")),
        "status": _word(source.get("status")) or "unknown",
        "incomplete_reason": _word(source.get("incomplete_reason")),
        "input_tokens": _number(source.get("input_tokens")),
        "output_tokens": _number(source.get("output_tokens")),
        "reasoning_tokens": _number(source.get("reasoning_tokens")),
        "tool_calls": ([_word(name) or "unknown_tool" for name in calls]
                       if isinstance(calls, (list, tuple)) else []),
        "outcomes": ([outcome if outcome in OUTCOMES else "skipped"
                      for outcome in outcomes]
                     if isinstance(outcomes, (list, tuple)) else []),
        "empty_reply": bool(source.get("empty_reply")),
        "elapsed_seconds": _seconds(source.get("elapsed_seconds")),
    }
    if source.get("error_type") is not None:
        clean["error_type"] = _word(source.get("error_type"))
    return clean


def value_free_reason(reason: Any) -> str | None:
    """A session-end reason with nothing but code words.

    The guard reasons and the other code sentences stay whole. A
    model-call failure keeps the error class and the HTTP status code.
    The repeat guard keeps the tool name when it is one identifier.
    For any other reason, the code sentence before its first colon
    stays; the rest of the text is dropped.
    """
    if reason is None:
        return None
    text = str(reason).strip()
    if text in _WHOLE_REASONS:
        return text
    head, _, tail = text.partition(": ")
    if head == _MODEL_FAILED:
        kind = tail.split(":", 1)[0].strip()
        shown = f"{head}: {kind if _WORD.fullmatch(kind) else 'other'}"
        code = _STATUS_CODE.search(tail)
        return shown + (f" (status {code.group(1)})" if code else "")
    if head == _REPEAT_PREFIX:
        tool = tail.strip()
        return f"{head}: {tool if _WORD.fullmatch(tool) else 'unknown_tool'}"
    if _SENTENCE.fullmatch(text):
        return text
    if tail and _SENTENCE.fullmatch(head):
        return head
    return "the session failed; the attempt record holds the reason"


# ---------------------------------------------------------------------------
# the writer
# ---------------------------------------------------------------------------


def log_folder(survey: Path | str) -> Path:
    """<the survey's durable Work>/harmonization/request-log. Nothing
    is created here."""
    import prep_paths  # noqa: PLC0415 - the one Work folder rule

    return prep_paths.work_folder(survey) / "harmonization" / LOG_DIRNAME


def _handle(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if _HANDLE.fullmatch(text) else "other"


class RequestLog:
    """One session's writer into the survey's request log.

    ``step`` is candidates, audit or variable. ``variable`` is given
    by the variable agent only. Each append is one write of one line
    to a file opened for appending, so two sessions cannot interleave
    parts of lines. A failed write is counted in ``failures`` and
    never raises.
    """

    def __init__(self, survey: Path | str, *, step: str,
                 section: str | None = None, variable: str | None = None,
                 attempt_id: str | None = None,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        if step not in STEPS:
            raise ValueError(f"unknown request-log step: {step!r}")
        self.survey = Path(survey)
        self._folder: Path | None = None
        self.context: dict[str, Any] = {"step": step,
                                        "section": _handle(section)}
        if variable is not None:
            self.context["variable"] = _handle(variable)
        self.context["attempt_id"] = _handle(attempt_id)
        self._clock = clock
        self.failures = 0
        self.written = 0

    @property
    def folder(self) -> Path:
        if self._folder is None:
            self._folder = log_folder(self.survey)
        return self._folder

    def path_for(self, moment: datetime) -> Path:
        return self.folder / f"{moment.strftime('%Y-%m-%d')}.jsonl"

    def write(self, record: Any) -> bool:
        """Append one runner record with the session context."""
        moment = self._clock()
        line = {"at": moment.isoformat(timespec="seconds"),
                **clean_record(record), **self.context}
        return self._append(moment, line)

    def end(self, status: Any, reason: Any) -> bool:
        """Append the session-end line: the status and the reason."""
        moment = self._clock()
        line = {"at": moment.isoformat(timespec="seconds"),
                "event": "session_end",
                "status": _word(status) or "unknown",
                "reason": value_free_reason(reason), **self.context}
        return self._append(moment, line)

    def _append(self, moment: datetime, line: dict[str, Any]) -> bool:
        try:
            path = self.path_for(moment)
            folder = path.parent
            if folder.is_symlink() or path.is_symlink():
                raise OSError("the request log must not be a link")
            folder.mkdir(parents=True, exist_ok=True)
            data = (json.dumps(line, ensure_ascii=True,
                               separators=(",", ":"), allow_nan=False)
                    + "\n").encode("ascii")
            flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
            flags |= getattr(os, "O_BINARY", 0)
            handle = os.open(str(path), flags, 0o644)
            try:
                os.write(handle, data)
                try:
                    os.fsync(handle)
                except OSError:
                    pass
            finally:
                os.close(handle)
        except Exception:  # noqa: BLE001 - a log line never stops a session
            self.failures += 1
            return False
        self.written += 1
        return True


# ---------------------------------------------------------------------------
# the turn guards
# ---------------------------------------------------------------------------


def reply_kind(record: dict[str, Any]) -> str:
    """What one model reply was.

    ``limit``: the reply stopped at the output limit. ``stopped``: the
    gateway stopped it for another reason. ``malformed``: a call had
    malformed arguments and no call ran. ``calls``: a call ran or was
    skipped. ``empty``: no call and no text. ``text``: text and no
    call. ``error``: the request failed.
    """
    status = record.get("status")
    outcomes = record.get("outcomes") or []
    if status == "error":
        return "error"
    if status == "incomplete":
        return ("limit" if record.get("incomplete_reason") in LIMIT_REASONS
                else "stopped")
    if "dispatched" in outcomes:
        return "calls"
    if "cut_off" in outcomes:
        return "limit"
    if "malformed" in outcomes:
        return "malformed"
    if outcomes:
        return "calls"
    return "empty" if record.get("empty_reply") else "text"


CUT_KINDS = frozenset({"limit", "stopped", "malformed"})
IDLE_KINDS = frozenset({"text", "empty", "silent"})


class TurnWatch:
    """The turn guards of one session, fed by the runner's observer.

    ``observe`` is the observer: the runner gives it one record per
    model request. A cut-off reply sets ``turn_break``; the session's
    ``finished`` reads it, so the runner sends no further request in
    that turn. ``end_turn`` classifies the turn and returns the reason
    that ends the session, or an empty string.

    ``note`` gives the next turn's note from the classified kind of the
    last turn. A turn that ran a tool call gets no note, because it
    made progress. The one exception is a progress turn whose final
    reply was cut off: the next turn then says what to do about the
    cut. A cut-off turn and an idle turn get the note of their kind.

    A runner that gives no records (a scripted test fake) leaves every
    turn "silent". A silent turn keeps the old idle rule and the old
    reason, ``silent_reason``.
    """

    def __init__(self, *, silent_reason: str,
                 cut_hint: str = "Keep each call shorter.",
                 ready_hint: str = "Submit what is ready.",
                 keep: int = LAST_REQUESTS) -> None:
        self.silent_reason = silent_reason
        self.cut_hint = cut_hint
        self.ready_hint = ready_hint
        self.log: RequestLog | None = None
        self.turn_break = False
        self.cut_off_turns = 0
        self.idle_turns = 0
        # The classified kind of the last finished turn, and the kind
        # of the reply that ended it. The note reads these two only.
        self.last_turn: str | None = None
        self.last_turn_ending: str | None = None
        self._turn: list[dict[str, Any]] = []
        self._last: deque = deque(maxlen=keep)
        self._streak: list[str] = []

    # -- the observer --------------------------------------------------

    def observe(self, record: Any) -> None:
        clean = clean_record(record)
        self._turn.append(clean)
        self._last.append(clean)
        if self.log is not None:
            self.log.write(clean)
        if reply_kind(clean) in CUT_KINDS:
            self.turn_break = True

    # -- the turn ------------------------------------------------------

    def begin_turn(self) -> None:
        self._turn = []
        self.turn_break = False

    def classify(self, progress: bool) -> str:
        if progress:
            return "progress"
        kinds = [reply_kind(record) for record in self._turn]
        cut = [kind for kind in kinds if kind in CUT_KINDS]
        if cut:
            return cut[-1]
        if not kinds:
            return "silent"
        last = kinds[-1]
        return last if last in ("text", "empty") else "silent"

    def end_turn(self, progress: bool) -> str:
        """Classify the turn that just ended. Return the reason that
        ends the session, or an empty string."""
        kind = self.classify(progress)
        self.last_turn = kind
        self.last_turn_ending = (reply_kind(self._turn[-1]) if self._turn
                                 else None)
        self._turn = []
        self.turn_break = False
        if kind == "progress":
            self._streak = []
            return ""
        self._streak.append(kind)
        if kind in CUT_KINDS:
            self.cut_off_turns += 1
        else:
            self.idle_turns += 1
        cut = [item for item in self._streak if item in CUT_KINDS]
        idle = [item for item in self._streak if item in IDLE_KINDS]
        if len(cut) >= MAX_CUT_OFF_TURNS:
            return self._cut_reason(cut)
        if len(idle) >= MAX_IDLE_TURNS:
            return self._idle_reason(idle)
        return ""

    def _cut_reason(self, cut: list[str]) -> str:
        kinds = set(cut)
        if kinds == {"limit"}:
            reason = CUT_OFF_REASON
        elif kinds == {"malformed"}:
            reason = MALFORMED_REASON
        elif kinds == {"stopped"}:
            reason = STOPPED_REASON
        else:
            reason = MIXED_CUT_REASON
        recent = self._streak[-MAX_CUT_OFF_TURNS:]
        in_a_row = all(item in CUT_KINDS for item in recent)
        return reason + (IN_A_ROW if in_a_row else NOT_IN_A_ROW)

    def _idle_reason(self, idle: list[str]) -> str:
        kinds = set(idle)
        if "silent" in kinds:
            return self.silent_reason
        if kinds == {"text"}:
            return TEXT_REASON
        if kinds == {"empty"}:
            return EMPTY_REASON
        return MIXED_IDLE_REASON

    # -- what the next turn says --------------------------------------

    def note(self) -> str:
        """The note for the next turn, from the last turn, or "".

        The kind of the last turn decides the note, not the last reply
        alone. A turn that ran a tool call normally ends with a text
        reply, and that reply is not an idle turn.
        """
        kind = self.last_turn
        if kind == "progress":
            ending = self.last_turn_ending
            kind = ending if ending in CUT_KINDS else None
        if kind == "limit":
            return ("Your last reply was cut off at the output limit "
                    "before it finished, so no call in it ran. "
                    + self.cut_hint)
        if kind == "stopped":
            return ("The gateway stopped your last reply early, so no "
                    "call in it ran. " + self.cut_hint)
        if kind == "malformed":
            return ("Your last tool call had malformed arguments, so it "
                    "did not run. Make the call again with complete JSON "
                    "arguments. " + self.cut_hint)
        if kind == "text":
            return ("You replied with text and no tool call. Call a tool "
                    "now. " + self.ready_hint)
        if kind == "empty":
            return ("The gateway returned an empty reply. Call a tool "
                    "now. " + self.ready_hint)
        return ""

    # -- what the records keep ----------------------------------------

    def last_requests(self) -> list[dict[str, Any]]:
        """The final runner records, value-free, oldest first."""
        return [dict(record) for record in self._last]

    def finish(self, status: Any, reason: Any) -> None:
        """Write the session-end line. It never raises."""
        if self.log is not None:
            self.log.end(status, reason)


def attach(runner: Any, watch: TurnWatch) -> bool:
    """Give the watch's observer to a runner that can report requests.

    A runner without set_observer (a scripted test fake) is left as it
    is, and every turn then reads as silent.
    """
    setter = getattr(runner, "set_observer", None)
    if not callable(setter):
        return False
    try:
        return bool(setter(watch.observe))
    except Exception:  # noqa: BLE001 - a missing record never stops a run
        return False


# ---------------------------------------------------------------------------
# the free diagnosis (read-only)
# ---------------------------------------------------------------------------


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def chain_line(survey: Path) -> str:
    """The chain status as one line: each step with its state."""
    try:
        import harmonize  # noqa: PLC0415

        steps = harmonize.chain_status(harmonize.discover(survey))
        held = harmonize.next_step(steps)
    except Exception as exc:  # noqa: BLE001 - the diagnosis goes on
        return f"chain status: unreadable ({type(exc).__name__})"
    parts = [f"{step['name']}: {step['state']}" for step in steps]
    ending = (f"next: {held['name']}" if held is not None
              else "the chain is complete")
    return "chain status: " + "; ".join(parts) + "; " + ending


# The token totals a failure record keeps. A record written before the
# request log existed carries only these totals, and they still tell
# the causes apart: many requests with few dispatched calls point to
# cut-off replies, and a few requests point to text replies.
SPEND_KEYS = ("requests", "input_tokens", "output_tokens",
              "reasoning_tokens")


def spend_numbers(details: Any) -> dict[str, int]:
    """The whole numbers of a failure record's spend, nothing else."""
    numbers: dict[str, int] = {}
    spend = details.get("spend") if isinstance(details, dict) else None
    if not isinstance(spend, dict):
        return numbers
    sources = [spend.get("transport"), spend]
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in SPEND_KEYS:
            value = source.get(key)
            if key not in numbers and isinstance(value, int) \
                    and not isinstance(value, bool):
                numbers[key] = value
    return numbers


def failed_section_attempts(work: Path) -> list[dict[str, Any]]:
    """Every current failed section attempt, value-free."""
    rows: list[dict[str, Any]] = []
    root = work / "section-revisions"
    try:
        folders = sorted(path for path in root.iterdir() if path.is_dir())
    except OSError:
        return rows
    for folder in folders:
        if folder.name == "critical-gate":
            continue
        for kind in ("candidates", "audit"):
            current = _read_json(folder / kind / "current.json")
            if not current or current.get("status") != "failed":
                continue
            attempt = _handle(current.get("attempt_id"))
            failure = (_read_json(folder / kind / str(attempt)
                                  / "failure.json")
                       if attempt and attempt != "other" else None) or {}
            details = failure.get("details") or {}
            last = details.get("last_requests") \
                if isinstance(details, dict) else None
            rows.append({
                "section": _handle(current.get("section")) or folder.name,
                "kind": kind,
                "reason": value_free_reason(
                    failure.get("reason") or current.get("reason")),
                "last_requests": [clean_record(record) for record in
                                  (last if isinstance(last, list) else [])],
                "spend": spend_numbers(details),
            })
    return rows


def failed_variable_cards(work: Path) -> list[dict[str, Any]]:
    """Every variable whose current revision failed: the reason only."""
    rows: list[dict[str, Any]] = []
    root = work / "revisions"
    try:
        folders = sorted(path for path in root.iterdir() if path.is_dir())
    except OSError:
        return rows
    for folder in folders:
        current = _read_json(folder / "current.json")
        if not current or current.get("status") != "failed":
            continue
        attempt = _handle(current.get("attempt_id"))
        card = (_read_json(folder / str(attempt) / "card.json")
                if attempt and attempt != "other" else None) or {}
        rows.append({"variable": _handle(folder.name),
                     "reason": value_free_reason(card.get("reason"))})
    return rows


def _clean_line(text: str) -> dict[str, Any] | None:
    try:
        value = json.loads(text)
    except ValueError:
        return None
    if not isinstance(value, dict):
        return None
    if value.get("event") == "session_end":
        line: dict[str, Any] = {"event": "session_end",
                                "status": _word(value.get("status")),
                                "reason": value_free_reason(
                                    value.get("reason"))}
    else:
        line = clean_record(value)
    for field in CONTEXT_FIELDS:
        if field in value:
            line[field] = _handle(value.get(field))
    at = str(value.get("at") or "")
    if re.fullmatch(r"[0-9T:+.-]{10,40}", at):
        line = {"at": at, **line}
    return line


def request_log_tail(folder: Path, count: int = DIAGNOSE_LINES
                     ) -> tuple[list[str], int, list[str]]:
    """The last ``count`` request-log lines, value-free, oldest first.

    Returns the lines, the total number of lines, and the file names.
    """
    try:
        files = sorted(path for path in folder.glob("*.jsonl")
                       if path.is_file() and not path.is_symlink())
    except OSError:
        return [], 0, []
    lines: list[str] = []
    for path in files:
        try:
            lines.extend(line for line in
                         path.read_text(encoding="utf-8").splitlines()
                         if line.strip())
        except OSError:
            continue
    tail = lines[-count:] if count > 0 else []
    shown = []
    for text in tail:
        clean = _clean_line(text)
        shown.append(json.dumps(clean, ensure_ascii=True,
                                separators=(",", ":"))
                     if clean is not None else "(an unreadable line)")
    return shown, len(lines), [path.name for path in files]


def diagnose(survey: Path | str, *, lines: int = DIAGNOSE_LINES,
             out: Callable[[str], None] = print) -> int:
    """Print the value-free diagnosis of one survey. Writes nothing."""
    survey = Path(survey)
    if not survey.is_dir():
        out(f"no survey folder at {survey}; nothing was read.")
        return 2
    try:
        work = log_folder(survey).parent
    except Exception as exc:  # noqa: BLE001 - say it and stop
        out(f"the Work folder of {survey.name} could not be found "
            f"({type(exc).__name__}).")
        return 2
    out(f"harmonization diagnosis: {survey.name} "
        "(read-only; nothing was written, no model call was made)")
    out(chain_line(survey))
    out("")
    sections = failed_section_attempts(work)
    out(f"failed section attempts: {len(sections)}")
    for row in sections:
        out(f"  {row['section']} {row['kind']}: {row['reason']}")
        spend = row.get("spend") or {}
        if spend:
            out("    spend: " + ", ".join(
                f"{spend[key]:,} {key.replace('_', ' ')}"
                for key in SPEND_KEYS if key in spend))
        out(f"    last requests: {len(row['last_requests'])}")
        for record in row["last_requests"]:
            out("      " + json.dumps(record, ensure_ascii=True,
                                      separators=(",", ":")))
    out("")
    cards = failed_variable_cards(work)
    out(f"failed variable cards: {len(cards)}")
    for row in cards:
        out(f"  {row['variable']}: {row['reason']}")
    out("")
    shown, total, files = request_log_tail(work / LOG_DIRNAME, lines)
    if not files:
        out("request log: none yet under Work/harmonization/"
            f"{LOG_DIRNAME}")
    else:
        out(f"request log: the last {len(shown)} of {total} lines "
            f"(files: {', '.join(files)})")
        for text in shown:
            out("  " + text)
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=("Print the free, read-only diagnosis of one survey's "
                     "harmonization sessions: the chain status, the "
                     "failed attempts and the request log."))
    parser.add_argument("survey", type=Path,
                        help="the survey folder on this machine")
    parser.add_argument("--diagnose", action="store_true",
                        help="print the diagnosis (the default action)")
    parser.add_argument("--lines", type=int, default=DIAGNOSE_LINES,
                        help="how many request-log lines to print "
                             f"(default {DIAGNOSE_LINES})")
    args = parser.parse_args(list(argv) if argv is not None else None)
    return diagnose(args.survey, lines=max(args.lines, 0))


if __name__ == "__main__":
    raise SystemExit(main())
