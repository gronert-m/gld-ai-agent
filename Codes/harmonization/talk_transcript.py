"""The talk transcript: every step of one [s] talk on a card, in one file.

Added (2026-11-12, talk transcript). Owner, 2026-11-12: "i want eveeything
in the loop recorded when i ask a question and it does several round of
calls, i want all the information sent back by the AI as instructions or
tools recorded somewhere. That should not consume extra tokens right".

The card log (card_log.py) keeps the message of the person, the reply and
the proposals. One message can take up to 10 model requests, each with tool
calls, and the card log keeps none of them. The transcript keeps them all.

The file of one talk is

    <Work>/harmonization/talk-transcripts/<variable>/<UTC time>-<card attempt id>.jsonl

with one JSON object for each step, in the order of the talk. Each line has
``n`` (the number of the line), ``at`` (UTC) and ``step``:

    talk            the survey, the variable, the section and the card attempt
    session         the model, the system prompt (name, SHA-256, length and
                    the text in full) and the tools (names, SHA-256, length
                    and each tool in full: its name, its description and
                    its input schema). A person then sees what the model
                    was told. A later session of the same file with the
                    same prompt or the same tools gives the hash only.
    person_message  the message as the person typed it
    resolve_turn    the first turn of an unresolved card, which has no
                    typed message
    sent            the text that the tool sent to the model for the
                    message, in full (the opening holds the card facts and
                    the first message)
    model_reply     one reply of the model: the request number, its text and
                    each tool call with its name and its full arguments.
                    ``other_items`` holds each item of the reply that is no
                    message and no call, for example a reasoning item: its
                    type, and its summary and text when the reply gives
                    them. ``reasoning_tokens`` is there when the usage
                    reports it.
    documents       the files that the runtime attached to a request, by
                    name and size
    note            a line that the runtime added to a request, in full
    tool_result     the answer that one tool call got, in full, with the
                    status and the reason of a refusal. A page file that
                    went to the model is named with its size; its bytes are
                    not written.
    request         the end of one request: the status, the token counts
                    and the seconds, as the runner reports them
    turn_end        the reply that the runner gave back for the message
    stop            the message used its requests, or made no progress
    cut             Escape stopped the message
    talk_end        why the talk ended

The transcript uses no token. It makes no model request and changes no
request. It writes what already passes through the runner: the hook of
readiness_chat (ChatRunner.set_transcript) hands over the reply that the
turn holds and the answer that the tool gave, and card_conversation hands
over the text that it sends and the request record that it gets.

The file stays in the Work folder on the computer. No code sends it to a
model or to the mailbox. The report (--report) reads it and gives counts
and names only. It never holds a header, a key or a token of the sign-in,
or the gateway address: the writer never reads the client or a request.

A write uses file_retry.append, so a short OneDrive lock does not lose a
line. A line that still fails waits for the next write. After 3 failed
writes in a row the transcript stops for the rest of the talk, so a folder
that cannot be written does not slow each step. A failed write never stops
the talk: warn() prints FAILED_LINE one time.

A text can hold a character that UTF-8 cannot encode, for example half of
an emoji in a reply that the model cut. The line holds it as its JSON
escape, so the write does not fail and the reader gets the same text back.

The reader prints one transcript, or every transcript of one variable:

    python Codes/harmonization/talk_transcript.py "<survey folder>" --show VARIABLE [--full]
    python Codes/harmonization/talk_transcript.py "<transcript file>" [--full]

It is free and read only. Without --full, a long text shows its start and
its length.

CHANGED (2026-11-12, session record). Owner, 2026-11-12: "I want to audit
everything at some point, how the agent thinks and uses tools, and I want
it to be more efficient in token use. [...] I need to see exactly
everything." Three additions.

1. The session step holds the system prompt and each tool in full.

2. Each agent session of the harmonization run writes a file of the same
   form (record_session): the find and the fill of a section, the
   questionnaire read, the variable session, the second look and the repair
   of the export. The file of one session is

       <Work>/harmonization/session-transcripts/<agent>/<UTC time>-<id>.jsonl

   Its first step is ``agent_session`` (the survey, the agent and the id).
   The runner writes the steps sent, model_reply, tool_result, documents,
   note, request and turn_end. A turn that ends with an error writes
   turn_error with the class name of the error. A session that sends no
   turn makes no file. The card talk keeps its folder.

3. The report counts where the tokens go. It is free and read only:

       python Codes/harmonization/talk_transcript.py "<survey folder>" --report [--csv FILE]

   It reads every transcript of the survey. It holds counts, names of
   tools and the first words of a refusal only. It holds no tool result
   text, so it can leave the computer.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import threading
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import card_log  # noqa: E402
import file_retry  # noqa: E402

TRANSCRIPT_VERSION = 1
FOLDER = "talk-transcripts"
# Added (2026-11-12, session record): the folder of the agent sessions.
SESSION_FOLDER = "session-transcripts"
FAILED_LINE = "The talk transcript could not record a step. The talk goes on."
# The failed writes in a row after which the transcript stops for the talk.
GIVE_UP = 3
# The characters of a long text that the reader shows without --full.
SHORT = 300
_PDF = "data:application/pdf;base64,"


def folder(survey: Path | str, variable: str) -> Path:
    """The transcript folder of one variable. Nothing is created here."""
    return card_log.harmonization_root(survey) / FOLDER / str(variable)


def sha256_text(text: Any) -> str:
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def canonical(value: Any) -> str:
    """The JSON text of the hash of a tool list: the form of
    section_session._canonical_json."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _attachment(document: Any) -> dict[str, Any]:
    """The name and the size of a file that went to the model with a tool
    answer. The name holds the document and the pages. The bytes stay out."""
    document = document if isinstance(document, Mapping) else {}
    data = str(document.get("file_data") or "")
    encoded = data[len(_PDF):] if data.startswith(_PDF) else data
    size = len(encoded) * 3 // 4 - encoded[-2:].count("=")
    return {"filename": str(document.get("filename") or ""), "bytes": max(size, 0)}


def _runner_step(step: Mapping[str, Any]) -> dict[str, Any]:
    """One step of the runner hook in the form of the file.

    A tool call keeps its arguments as the model wrote them: the JSON value,
    or the raw text when it is no JSON. A tool answer keeps its text in
    full, and its status and reason when it is a JSON object with a status
    (a refusal of the runtime has both)."""
    fields = dict(step)
    if fields.get("step") == "model_reply":
        calls = []
        for call in fields.get("tool_calls") or []:
            call = dict(call)
            try:
                call["arguments"] = json.loads(call.get("arguments") or "{}")
            except (TypeError, ValueError):
                call["arguments_text"] = str(call.pop("arguments", ""))
            calls.append(call)
        fields["tool_calls"] = calls
    elif fields.get("step") == "tool_result":
        output = fields.pop("output", None)
        fields["result"] = "" if output is None else str(output)
        try:
            answer = json.loads(fields["result"])
        except ValueError:
            answer = None
        if isinstance(answer, dict) and isinstance(answer.get("status"), str):
            fields["status"] = answer["status"]
            reason = answer.get("reason") or answer.get("detail")
            if isinstance(reason, str):
                fields["reason"] = reason
        documents = getattr(output, "documents", None)
        if documents:
            fields["attachments"] = [_attachment(item) for item in documents]
    elif fields.get("step") == "documents":
        # Added (2026-11-12, session record): the files that the runtime
        # attached to a request. The bytes stay out.
        fields["attachments"] = [_attachment(item)
                                 for item in fields.pop("documents", None) or []]
    return fields


class TalkTranscript:
    """The transcript file of one [s] talk on one card.

    write() adds one step. It never raises. The file and its folder are
    made at the first step, so a talk that the person leaves with an empty
    line makes no file. The turn of a message runs in a worker thread, so
    the writes hold a lock and the dim line of a failed write comes in the
    main thread (warn)."""

    def __init__(self, survey: Path | str, *, variable: str, section: str,
                 card_attempt: Path | str,
                 moment: datetime | None = None) -> None:
        if not card_log._VARIABLE.fullmatch(str(variable)):
            raise ValueError("The variable name is not a plain name")
        card = Path(card_attempt).name
        moment = moment or datetime.now(timezone.utc)
        name = f"{moment.strftime('%Y%m%d-%H%M%S')}-{card}.jsonl"
        self._open(folder(survey, variable) / name,
                   f"{FOLDER}/{variable}/{name}", "talk",
                   {"transcript_version": TRANSCRIPT_VERSION,
                    "survey_id": card_log.survey_id(survey),
                    "run_id": card_log.run_id(), "variable": str(variable),
                    "section": str(section), "card_attempt": card})

    def _open(self, path: Path, relative: str, first: str,
              head: Mapping[str, Any]) -> None:
        """The file, its path below Work/harmonization (for the card log),
        and its first step."""
        self.path = path
        self.relative = relative
        self._first = first
        self._head = dict(head)
        # The steps that wait for the first write (hold), and the hashes of
        # the texts that the file holds in full (session_fields).
        self._held: list[tuple[str, dict[str, Any]]] = []
        self._in_full: set[str] = set()
        self.failed = False
        self.stopped = False
        self._warned = False
        self._lock = threading.Lock()
        self._lines = 0
        self._waiting: list[str] = []
        self._misses = 0

    @property
    def started(self) -> bool:
        """True when the file holds a step."""
        return self._lines > 0

    def _line(self, step: str, fields: Mapping[str, Any]) -> str:
        number = self._lines + len(self._waiting) + 1
        item = {"n": number, "at": card_log.utc_text(datetime.now(timezone.utc)),
                "step": step, **{key: value for key, value in fields.items()
                                 if key != "step"}}
        text = json.dumps(item, ensure_ascii=False, separators=(",", ":"),
                          default=str)
        # A reply that the model cut can end with half of an emoji, and
        # UTF-8 cannot encode that half. Such a line would fail at each
        # write and hold back every line after it. The half goes into the
        # file as its JSON escape, so the reader gets the same text back.
        return text.encode("utf-8", "backslashreplace").decode("utf-8") + "\n"

    def write(self, step: str, **fields: Any) -> bool:
        """Add one step to the file. False when the line is not written."""
        try:
            with self._lock:
                if self.stopped:
                    return False
                if not self._lines and not self._waiting:
                    self._waiting.append(self._line(self._first, self._head))
                for kind, kept in self._held:
                    self._waiting.append(self._line(kind, kept))
                self._held = []
                self._waiting.append(self._line(step, fields))
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    file_retry.append(self.path, "".join(self._waiting))
                except Exception:  # noqa: BLE001 - the lines wait
                    self.failed = True
                    self._misses += 1
                    self.stopped = self._misses >= GIVE_UP
                    return False
                self._lines += len(self._waiting)
                self._waiting = []
                self._misses = 0
                return True
        except Exception:  # noqa: BLE001 - a failed write never stops a talk
            self.failed = True
            return False

    def hold(self, step: str, **fields: Any) -> None:
        """Keep one step for the first write of the file. A session that
        makes no request then makes no file. Added (2026-11-12, session
        record)."""
        with self._lock:
            self._held.append((step, dict(fields)))

    def session_fields(self, *, session_attempt: Any, model: Any, system: Any,
                       tools: Sequence[Mapping[str, Any]],
                       prompt_name: str | None = None,
                       request_limit: Any = None,
                       model_steps: bool = True) -> dict[str, Any]:
        """The fields of the step ``session``: what the model was told.

        Added (2026-11-12, session record). The system prompt and each tool
        (its name, its description and its input schema) are written in
        full, beside the hashes and the lengths. ``tools.characters`` is
        the length of the tool list as JSON. A later session of the same
        file with the same prompt or the same tools gives the hash only,
        so the file holds each text one time."""
        system = "" if system is None else str(system)
        listed = json.loads(canonical([dict(tool) for tool in tools]))
        packed = canonical(listed)
        prompt: dict[str, Any] = {"name": prompt_name,
                                  "sha256": sha256_text(system),
                                  "characters": len(system)}
        if prompt["sha256"] not in self._in_full:
            prompt["text"] = system
        offered: dict[str, Any] = {
            # A tool in the wrapper form of chat completions holds its name
            # one level down.
            "names": [tool.get("name") or (tool.get("function") or {}).get("name")
                      for tool in tools],
            "sha256": sha256_text(packed), "characters": len(packed)}
        if offered["sha256"] not in self._in_full:
            offered["list"] = [dict(tool) for tool in tools]
        self._in_full.update((prompt["sha256"], offered["sha256"]))
        return {"session_attempt": session_attempt, "model": model,
                "system_prompt": prompt, "tools": offered,
                "request_limit": request_limit, "model_steps": model_steps}

    def runner_step(self, step: Mapping[str, Any]) -> None:
        """The transcript hook of the runner (ChatRunner.set_transcript)."""
        fields = _runner_step(step)
        self.write(str(fields.pop("step", "runner_step")), **fields)

    def end(self, reason: str, **fields: Any) -> None:
        """The end of the talk. A talk with no step gets no file."""
        if self._lines or self._waiting:
            self.write("talk_end", reason=reason, **fields)

    def warn(self, screen: Any) -> None:
        """One dim FAILED_LINE after the first failed write of the talk."""
        if not self.failed or self._warned:
            return
        self._warned = True
        try:
            screen.dim(FAILED_LINE)
        except Exception:  # noqa: BLE001 - the line is only a display
            pass


_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]+")


def _name_part(value: Any, fallback: str) -> str:
    """``value`` as one safe part of a file name."""
    return _UNSAFE.sub("_", str(value or "")).strip("._")[:80] or fallback


class SessionTranscript(TalkTranscript):
    """The transcript file of one agent session of the harmonization run.

    Added (2026-11-12, session record). ``root`` is Work/harmonization of
    the survey. The file is
    session-transcripts/<agent>/<UTC time>-<session id>.jsonl below it, and
    its first step is ``agent_session``."""

    def __init__(self, root: Path | str, *, agent: str, session_id: str,
                 survey_id: Any = None, section: Any = None,
                 moment: datetime | None = None) -> None:
        moment = moment or datetime.now(timezone.utc)
        place = _name_part(agent, "agent")
        name = (f"{moment.strftime('%Y%m%d-%H%M%S')}-"
                f"{_name_part(session_id, 'session')}.jsonl")
        head = {"transcript_version": TRANSCRIPT_VERSION,
                "survey_id": None if survey_id is None else str(survey_id),
                "run_id": card_log.run_id(), "agent": str(agent),
                "session_id": str(session_id)}
        if section is not None:
            head["section"] = str(section)
        self._open(Path(root) / SESSION_FOLDER / place / name,
                   f"{SESSION_FOLDER}/{place}/{name}", "agent_session", head)


def record_session(runner: Any, root: Path | str, *, agent: str,
                   session_id: str, system: Any,
                   tools: Sequence[Mapping[str, Any]],
                   survey_id: Any = None, section: Any = None,
                   prompt_name: str | None = None,
                   request_limit: Any = None) -> SessionTranscript | None:
    """Turn the record on for one agent session, and give its transcript.

    Added (2026-11-12, session record). It sets the transcript hook of the
    runner with the turns (ChatRunner.set_transcript). The runner then
    gives each text that it sends, each reply, each tool answer and each
    request record to the file. The step ``session`` waits for the first
    step of the runner, so a session with no request makes no file.

    It makes no model request and changes no request. It returns None, and
    the session runs with no record, when the runner has no hook (a custom
    runner) or when anything here fails. It never raises."""
    try:
        set_hook = getattr(runner, "set_transcript", None)
        if not callable(set_hook):
            return None
        transcript = SessionTranscript(root, agent=agent, session_id=session_id,
                                       survey_id=survey_id, section=section)
        fields = transcript.session_fields(
            session_attempt=session_id, model=getattr(runner, "model", None),
            system=system, tools=tools, prompt_name=prompt_name,
            request_limit=request_limit)
        if set_hook(transcript.runner_step, turns=True) is not True:
            return None
        transcript.hold("session", **fields)
        return transcript
    except Exception:  # noqa: BLE001 - the session runs with no record
        return None


def for_talk(survey: Path | str, *, variable: str, section: str,
             card_attempt: Path | str) -> TalkTranscript | None:
    """The transcript of a talk, or None when it cannot be made. It never
    raises into the talk."""
    try:
        return TalkTranscript(survey, variable=variable, section=section,
                              card_attempt=card_attempt)
    except Exception:  # noqa: BLE001 - the talk runs with no transcript
        return None


# ---------------------------------------------------------------------------
# the reader
# ---------------------------------------------------------------------------


def read_steps(path: Path | str) -> tuple[list[dict[str, Any]], list[str]]:
    """The steps of one transcript file, and one flag line for each line
    that is no JSON object."""
    steps: list[dict[str, Any]] = []
    flags: list[str] = []
    text = Path(path).read_text(encoding="utf-8")
    # CHANGED (2026-11-12, session record): the lines end at the line feed
    # only. str.splitlines() also cuts at U+2028, U+2029 and U+0085, which
    # the writer keeps as they are inside a text, and the step of such a
    # text was lost.
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            step = json.loads(line)
        except ValueError:
            step = None
        if isinstance(step, dict):
            steps.append(step)
        else:
            flags.append(f"Line {number} of {Path(path).name} cannot be read.")
    return steps, flags


def files_of(survey: Path | str, variable: str) -> list[Path]:
    """The transcript files of one variable, the oldest first."""
    place = folder(survey, variable)
    return sorted(place.glob("*.jsonl")) if place.is_dir() else []


def _clock(step: Mapping[str, Any]) -> str:
    moment = card_log.parse_time(step.get("at"))
    return moment.strftime("%Y-%m-%d %H:%M:%S") if moment else "unknown time"


def _number(value: Any) -> str:
    return f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) \
        else "unknown"


def _text(value: Any) -> str:
    return value if isinstance(value, str) \
        else json.dumps(value, ensure_ascii=False, default=str)


def _shown(lines: list[str], indent: int, label: str, value: Any,
           full: bool) -> None:
    """``label`` and a text. Without ``full``, a long text shows its first
    SHORT characters on one line and its length."""
    pad = " " * indent
    text = _text(value)
    if not full:
        flat = " ".join(text.split())
        if len(flat) > SHORT:
            flat = (f"{flat[:SHORT]} ... ({len(text):,} characters, "
                    "--full prints all)")
        lines.append(f"{pad}{label}: {flat}")
        return
    if "\n" not in text and len(text) <= 100:
        lines.append(f"{pad}{label}: {text}")
        return
    lines.append(f"{pad}{label}:")
    lines.extend(f"{pad}  {line}" for line in text.splitlines())


_STOPS = {"request_limit": "the message used its requests",
          "no_progress": "the requests made no progress"}
_ENDS = {"end_of_input": "the end of input", "empty_message": "an empty message",
         "accepted": "the runtime accepted a revised proposal",
         "error": "an error", "interrupted": "the run was interrupted",
         # Added (2026-11-14, go back to a card).
         "go_back": "the person went back to an earlier card"}


def transcript_lines(steps: Sequence[Mapping[str, Any]], *,
                     full: bool = False) -> list[str]:
    """One transcript in plain lines: each message, then each request with
    the text of the agent, its tool calls and their results."""
    lines: list[str] = []
    # The request whose heading is on the page.
    shown: Any = None

    def heading(number: Any) -> None:
        nonlocal shown
        if number != shown or number is None:
            lines.append(f"  request {number if number is not None else '?'}")
        shown = number

    for step in steps:
        kind = step.get("step")
        if kind == "talk":
            lines.append(f"Talk on {step.get('variable')} ({step.get('section')}), "
                         f"card {step.get('card_attempt')}")
            lines.append(f"Survey {step.get('survey_id')}, started "
                         f"{_clock(step)} UTC")
        elif kind == "agent_session":
            lines.append(f"Session of {step.get('agent')}"
                         + (f" ({step['section']})" if step.get("section") else "")
                         + f", id {step.get('session_id')}")
            lines.append(f"Survey {step.get('survey_id')}, started "
                         f"{_clock(step)} UTC")
        elif kind == "session":
            prompt = step.get("system_prompt") or {}
            tools = step.get("tools") or {}
            names = tools.get("names") or []
            lines.append(
                f"  session {step.get('session_attempt')}: model "
                f"{step.get('model')}, {len(names)} tools, prompt "
                f"{str(prompt.get('sha256'))[:12]} "
                f"({_number(prompt.get('characters'))} characters)")
            if full:
                lines.append("    tools: " + ", ".join(str(name) for name in names))
                if isinstance(prompt.get("text"), str):
                    _shown(lines, 4, "system prompt", prompt["text"], True)
                for tool in tools.get("list") or []:
                    _shown(lines, 4, f"tool {tool.get('name')}",
                           {key: value for key, value in tool.items()
                            if key != "name"}, True)
            if step.get("model_steps") is False:
                lines.append("    This runner does not report the replies and "
                             "the tool results.")
        elif kind == "person_message":
            lines.append("")
            lines.append(f"{_clock(step)}  person:")
            lines.extend(f"  {line}" for line in str(step.get("text")).splitlines())
            shown = None
        elif kind == "resolve_turn":
            lines.append("")
            lines.append(f"{_clock(step)}  resolve turn, with no typed message")
            shown = None
        elif kind == "sent":
            text = str(step.get("text") or "")
            if full:
                _shown(lines, 2, f"sent ({step.get('kind')})", text, True)
            else:
                lines.append(f"  sent: {step.get('kind')}, "
                             f"{len(text):,} characters")
        elif kind == "model_reply":
            heading(step.get("request_no"))
            if str(step.get("text") or "").strip():
                _shown(lines, 4, "agent", step.get("text"), full)
            for call in step.get("tool_calls") or []:
                arguments = call.get("arguments", call.get("arguments_text"))
                _shown(lines, 4, f"call {call.get('name')}", arguments, full)
            for item in step.get("other_items") or []:
                item = item if isinstance(item, Mapping) else {"type": item}
                words = item.get("summary") or item.get("text")
                if words:
                    _shown(lines, 4, str(item.get("type")), words, full)
                else:
                    lines.append(f"    ({item.get('type')} item, no text)")
            if step.get("reasoning_tokens") is not None:
                lines.append(f"    reasoning: "
                             f"{_number(step.get('reasoning_tokens'))} tokens")
        elif kind == "tool_result":
            heading(step.get("request_no"))
            label = f"result of {step.get('name')}"
            # A call that did not run says why: malformed, cut_off, skipped.
            notes = ([] if step.get("outcome") == "dispatched"
                     else [str(step.get("outcome"))])
            if step.get("status"):
                notes.append(str(step["status"]))
            if notes:
                label += f" ({', '.join(notes)})"
            if step.get("reason") and not full:
                _shown(lines, 4, label, step["reason"], False)
            else:
                _shown(lines, 4, label, step.get("result"), full)
            for item in step.get("attachments") or []:
                lines.append(f"    file to the model: {item.get('filename')}, "
                             f"{_number(item.get('bytes'))} bytes (not stored)")
        elif kind == "documents":
            for item in step.get("attachments") or []:
                lines.append(f"  file to the model: {item.get('filename')}, "
                             f"{_number(item.get('bytes'))} bytes (not stored)")
        elif kind == "note":
            _shown(lines, 2, "note of the runtime", step.get("text"), full)
        elif kind == "request":
            heading(step.get("request_no"))
            parts = [str(step.get("status"))]
            if step.get("incomplete_reason"):
                parts.append(str(step["incomplete_reason"]))
            if step.get("error_type"):
                parts.append(str(step["error_type"]))
            if step.get("input_tokens") is not None:
                parts.append(f"{_number(step.get('input_tokens'))} tokens in")
            if step.get("output_tokens") is not None:
                parts.append(f"{_number(step.get('output_tokens'))} tokens out")
            if step.get("cached_tokens") is not None:
                parts.append(f"{_number(step.get('cached_tokens'))} cached")
            parts.append(f"{step.get('elapsed_seconds')} seconds")
            if step.get("after_cut"):
                parts.append("the reply came after the cut")
            lines.append("    end of the request: " + ", ".join(parts))
        elif kind == "turn_end":
            _shown(lines, 2, "reply", step.get("reply"), full)
        elif kind == "turn_error":
            lines.append(f"  the turn ended with an error: {step.get('error_type')}")
        elif kind == "stop":
            lines.append("  stop: " + _STOPS.get(str(step.get("reason")),
                                                 str(step.get("reason"))))
        elif kind == "cut":
            lines.append("  cut: Escape stopped the message")
        elif kind == "talk_end":
            reason = _ENDS.get(str(step.get("reason")), str(step.get("reason")))
            extra = step.get("error") or step.get("attempt")
            lines.append("")
            lines.append(f"{_clock(step)}  end of the talk: {reason}"
                         + (f" ({extra})" if extra else ""))
        else:
            _shown(lines, 2, str(kind), {key: value for key, value in step.items()
                                         if key not in ("n", "at", "step")}, full)
    return lines


# ---------------------------------------------------------------------------
# the report
# ---------------------------------------------------------------------------

# Added (2026-11-12, session record). Owner, 2026-11-12: "I want it to be
# more efficient in token use. How do I do that?" The report counts, for
# each session, what each request cost and which calls gave nothing. It
# reads the transcript files only. It holds numbers, names of tools and
# the first words of a refusal. It never holds the text of a tool result,
# of a reply or of a message.

# The words of a refusal reason that the report shows.
REASON_WORDS = 12
# The tool results of the last list of the report.
LARGEST = 10
# The statuses of a tool answer that are a refusal of the runtime.
_REFUSED = frozenset({"refused", "repair_required", "stopped", "failed"})
_PROPOSAL = re.compile(r"(submit|repair)_")
NOTHING = (
    ("repeated_page_reads", "the same page read two times"),
    ("repeated_searches", "the same search two times"),
    ("empty_searches", "a search with no result"),
    ("refused_calls", "a tool call that the runtime refused"),
    ("refused_proposals", "a proposal that the runtime refused"),
)
CSV_FIELDS = ("file", "agent", "section", "variable", "session", "message",
              "request", "status", "input_tokens", "output_tokens",
              "cached_tokens", "reasoning_tokens", "seconds", "tools",
              "fixed_characters", "input_characters")


def survey_files(survey: Path | str) -> list[tuple[str, Path]]:
    """Every transcript file of the survey, the talks and the agent
    sessions, each with its path below Work/harmonization."""
    root = card_log.harmonization_root(survey)
    found = []
    for name in (FOLDER, SESSION_FOLDER):
        place = root / name
        if place.is_dir():
            found.extend((f"{name}/{path.parent.name}/{path.name}", path)
                         for path in sorted(place.glob("*/*.jsonl")))
    return found


def _whole(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) \
        else None


def _size(value: Any) -> int:
    """The characters of one text or JSON value of a step."""
    if value is None or value == "":
        return 0
    return len(_text(value))


def _first_words(value: Any) -> str:
    words = str(value or "").split()
    return " ".join(words[:REASON_WORDS]) + (" ..." if len(words) > REASON_WORDS
                                             else "")


def _new_session(name: str, head: Mapping[str, Any],
                 step: Mapping[str, Any] | None = None) -> dict[str, Any]:
    step = step or {}
    prompt = step.get("system_prompt") or {}
    tools = step.get("tools") or {}
    listed = tools.get("characters")
    return {
        "file": name, "kind": head.get("step") or "unknown",
        "agent": head.get("agent") or ("card talk" if head.get("step") == "talk"
                                       else None),
        "section": head.get("section"), "variable": head.get("variable"),
        "session": step.get("session_attempt"), "model": step.get("model"),
        "fixed": {"system_prompt": _whole(prompt.get("characters")) or 0,
                  "tools": _whole(listed) or 0, "opening": 0},
        # False when the file gives no size for the tool list (a file of
        # before the session record).
        "tools_known": _whole(listed) is not None,
        "requests": [], "messages": [],
        # CHANGED (2026-11-14, card procedure): the tool calls of each
        # message, and if the agent wrote text before the first call.
        "tool_calls": [], "plan_written": [],
        "nothing": {"repeated_page_reads": 0, "repeated_searches": 0,
                    "empty_searches": 0, "refused_calls": [],
                    "refused_proposals": []},
        "results": [], "files": 0, "file_bytes": 0,
        # The working values of the count, removed at the end.
        "_grown": 0, "_opened": False, "_calls": {}, "_pages": set(),
        "_searches": set(), "_input": {}, "_said": False,
    }


def _fixed(session: Mapping[str, Any]) -> int:
    return sum(session["fixed"].values())


def _next_message(session: dict[str, Any]) -> None:
    """Start the counts of the next message of the session.

    Added (2026-11-14, card procedure)."""
    session["messages"].append(0)
    session["tool_calls"].append(0)
    session["plan_written"].append(None)
    session["_said"] = False


def _nothing(session: dict[str, Any], step: Mapping[str, Any]) -> None:
    """Count one tool answer in the calls that gave nothing."""
    name = str(step.get("name"))
    arguments = session["_calls"].get(step.get("call_id"))
    counts = session["nothing"]
    if isinstance(arguments, Mapping):
        pages = arguments.get("pages")
        if isinstance(pages, list) and "document_id" in arguments:
            for page in pages:
                key = (str(arguments.get("document_id")), str(page),
                       bool(arguments.get("image")))
                if key in session["_pages"]:
                    counts["repeated_page_reads"] += 1
                session["_pages"].add(key)
        elif "search" in name or isinstance(arguments.get("query"), str) \
                or isinstance(arguments.get("search"), str):
            key = (name, json.dumps(arguments, sort_keys=True, default=str))
            if key in session["_searches"]:
                counts["repeated_searches"] += 1
            session["_searches"].add(key)
            try:
                answer = json.loads(step.get("result") or "")
            except (TypeError, ValueError):
                answer = None
            if isinstance(answer, Mapping) and (
                    answer.get("results") == []
                    or answer.get("matches") in (0, [])):
                counts["empty_searches"] += 1
    outcome = step.get("outcome")
    if outcome not in (None, "dispatched") or step.get("status") in _REFUSED:
        entry = {"tool": name, "request": _whole(step.get("request_no")),
                 "reason": _first_words(step.get("reason") or step.get("status")
                                        or outcome)}
        counts["refused_proposals" if _PROPOSAL.match(name)
               else "refused_calls"].append(entry)


def file_sessions(name: str, steps: Sequence[Mapping[str, Any]]
                  ) -> list[dict[str, Any]]:
    """The sessions of one transcript file, each with its counts.

    A file of a talk can hold more than one session (a talk builds a new
    one after a cut that lost the chain). A message is one message of the
    person in a talk, and one turn in an agent session.

    ``input_characters`` of a request is an estimate from the file: the
    fixed load (the system prompt, the tool list and the opening) and
    every text of the session before the request. An attached file is not
    in it.

    ``tool_calls`` and ``plan_written`` hold one value for each message, as
    ``messages`` does: the tool calls of the agent, and True when the agent
    wrote text before its first tool call (None when the message has no
    tool call)."""
    head: Mapping[str, Any] = {}
    sessions: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    waiting = False

    def session() -> dict[str, Any]:
        nonlocal current, waiting
        if current is None:
            current = _new_session(name, head)
            sessions.append(current)
        if waiting:
            _next_message(current)
            waiting = False
        return current

    for step in steps:
        kind = step.get("step")
        if kind in ("talk", "agent_session"):
            head, current = step, None
        elif kind == "session":
            current = _new_session(name, head, step)
            sessions.append(current)
            session()
        elif kind in ("person_message", "resolve_turn"):
            waiting = True
        elif kind == "sent":
            if head.get("step") != "talk" \
                    and step.get("kind") in ("opening", "message"):
                waiting = True
            now = session()
            size = _size(step.get("text"))
            if not now["_opened"] or step.get("kind") == "retry_after_lost_chain":
                # A retry after a lost chain starts the chain again.
                now["fixed"]["opening"], now["_grown"] = size, 0
                now["_opened"] = True
            elif step.get("kind") != "retry_after_sign_in":
                now["_grown"] += size
        elif kind == "model_reply":
            now = session()
            now["_input"].setdefault(step.get("request_no"),
                                     _fixed(now) + now["_grown"])
            now["_grown"] += _size(step.get("text"))
            # CHANGED (2026-11-14, card procedure): count the tool calls of
            # the message, and note if text came before the first call.
            if not now["messages"]:
                _next_message(now)
            said = bool(str(step.get("text") or "").strip())
            calls = len(step.get("tool_calls") or [])
            now["tool_calls"][-1] += calls
            if calls and now["plan_written"][-1] is None:
                now["plan_written"][-1] = now["_said"] or said
            now["_said"] = now["_said"] or said
            now["_calls"] = {}
            for call in step.get("tool_calls") or []:
                arguments = call.get("arguments", call.get("arguments_text"))
                now["_calls"][call.get("call_id")] = arguments
                now["_grown"] += _size(arguments)
            for item in step.get("other_items") or []:
                if isinstance(item, Mapping):
                    now["_grown"] += _size(item.get("text"))
        elif kind == "tool_result":
            now = session()
            size = _size(step.get("result"))
            now["_grown"] += size
            now["results"].append({"tool": str(step.get("name")),
                                   "characters": size,
                                   "request": _whole(step.get("request_no"))})
            for item in step.get("attachments") or []:
                now["files"] += 1
                now["file_bytes"] += _whole(item.get("bytes")) or 0
            _nothing(now, step)
        elif kind == "documents":
            now = session()
            for item in step.get("attachments") or []:
                now["files"] += 1
                now["file_bytes"] += _whole(item.get("bytes")) or 0
        elif kind == "note":
            session()["_grown"] += _size(step.get("text"))
        elif kind == "request":
            now = session()
            number = step.get("request_no")
            row = {
                "request": _whole(number), "status": str(step.get("status")),
                "input_tokens": _whole(step.get("input_tokens")),
                "output_tokens": _whole(step.get("output_tokens")),
                "cached_tokens": _whole(step.get("cached_tokens")),
                "reasoning_tokens": _whole(step.get("reasoning_tokens")),
                "seconds": step.get("elapsed_seconds")
                if isinstance(step.get("elapsed_seconds"), (int, float))
                and not isinstance(step.get("elapsed_seconds"), bool) else None,
                "tools": [str(tool) for tool in step.get("tool_calls") or []],
                "input_characters": now["_input"].pop(
                    number, _fixed(now) + now["_grown"]),
                "fixed_characters": _fixed(now),
            }
            # The late record of a cut request takes the place of the row
            # that the talk wrote for it at the cut.
            late = [index for index, old in enumerate(now["requests"])
                    if step.get("after_cut") and old["request"] == row["request"]
                    and old["status"] == "interrupted"]
            if late:
                row["message"] = now["requests"][late[-1]]["message"]
                now["requests"][late[-1]] = row
                continue
            if not now["messages"]:
                _next_message(now)
            now["messages"][-1] += 1
            row["message"] = len(now["messages"])
            now["requests"].append(row)
    for item in sessions:
        for key in [key for key in item if key.startswith("_")]:
            del item[key]
        fixed = sum(row["fixed_characters"] for row in item["requests"])
        whole = sum(row["input_characters"] for row in item["requests"])
        item["fixed"]["total"] = _fixed(item)
        item["fixed"]["share"] = round(fixed / whole, 4) if whole else None
    return sessions


def _sum(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, Any]:
    """The sum of one count over the requests that report it, and the
    number of requests that do not."""
    known = [row[key] for row in rows if row.get(key) is not None]
    return {"sum": round(sum(known), 3) if known else None,
            "unknown": len(rows) - len(known)}


def report(survey: Path | str) -> dict[str, Any]:
    """The report of every transcript of the survey, as one value. It
    holds counts, names and the first words of a refusal only."""
    sessions: list[dict[str, Any]] = []
    flags: list[str] = []
    for name, path in survey_files(survey):
        try:
            steps, bad = read_steps(path)
        except (OSError, UnicodeDecodeError) as error:
            flags.append(f"{name} cannot be read ({type(error).__name__}).")
            continue
        flags.extend(bad)
        sessions.extend(file_sessions(name, steps))
    rows = [row for item in sessions for row in item["requests"]]
    largest = sorted(
        ({"file": item["file"], **result} for item in sessions
         for result in item["results"]),
        key=lambda result: (-result["characters"], result["file"],
                            result["request"] or 0, result["tool"]))[:LARGEST]
    for item in sessions:
        del item["results"]
    total = {"sessions": len(sessions), "requests": len(rows),
             **{key: _sum(rows, key) for key in (
                 "input_tokens", "output_tokens", "cached_tokens",
                 "reasoning_tokens", "seconds")},
             "nothing": {key: sum(
                 item["nothing"][key] if isinstance(item["nothing"][key], int)
                 else len(item["nothing"][key]) for item in sessions)
                 for key, _words in NOTHING}}
    whole = sum(row["input_characters"] for row in rows)
    total["fixed_share"] = (round(sum(row["fixed_characters"] for row in rows)
                                  / whole, 4) if whole else None)
    return {"survey_id": card_log.survey_id(survey), "sessions": sessions,
            "total": total, "largest_results": largest, "flags": flags}


def _tokens(value: Mapping[str, Any]) -> str:
    """A sum of the report in words, with the requests that gave none."""
    if value["sum"] is None:
        return "unknown"
    text = f"{value['sum']:,}"
    if value["unknown"]:
        text += f" ({value['unknown']} of the requests gave none)"
    return text


def _share(value: Any) -> str:
    return "unknown" if value is None else f"{round(value * 100)}%"


def report_lines(found: Mapping[str, Any]) -> list[str]:
    """The report in plain lines."""
    total = found["total"]
    lines = [f"Token report of {found['survey_id']}: "
             f"{total['sessions']} session{'' if total['sessions'] == 1 else 's'}, "
             f"{total['requests']} request{'' if total['requests'] == 1 else 's'}"]
    if not total["sessions"]:
        return [*lines, "The survey has no transcript.", *found["flags"]]
    lines.extend([
        f"  tokens in: {_tokens(total['input_tokens'])}",
        f"  of them cached: {_tokens(total['cached_tokens'])}",
        f"  tokens out: {_tokens(total['output_tokens'])}",
        f"  of them reasoning: {_tokens(total['reasoning_tokens'])}",
        f"  seconds of the requests: {_tokens(total['seconds'])}",
        f"  fixed load: {_share(total['fixed_share'])} of the input, by characters",
        "  calls that gave nothing:"])
    lines.extend(f"    {words}: {total['nothing'][key]}" for key, words in NOTHING)
    for item in found["sessions"]:
        fixed = item["fixed"]
        names = [str(item[key]) for key in ("agent", "section", "variable")
                 if item.get(key)]
        lines.extend([
            "", item["file"],
            f"  {', '.join(names) or 'session'}, session {item['session']}, "
            f"model {item['model']}",
            f"  requests: {len(item['requests'])}"])
        for row in item["requests"]:
            parts = [row["status"]]
            parts.extend(f"{label} {'unknown' if row[key] is None else format(row[key], ',')}"
                         for key, label in (("input_tokens", "in"),
                                            ("cached_tokens", "cached"),
                                            ("output_tokens", "out"),
                                            ("reasoning_tokens", "reasoning")))
            parts.append("seconds unknown" if row["seconds"] is None
                         else f"{row['seconds']} seconds")
            if row["tools"]:
                parts.append("tools " + " ".join(row["tools"]))
            lines.append(f"    request {row['request']}: " + ", ".join(parts))
        lines.append(
            f"  fixed load of each request: {fixed['total']:,} characters "
            f"(system prompt {fixed['system_prompt']:,}, tools "
            + (f"{fixed['tools']:,}" if item["tools_known"] else "unknown")
            + f", opening {fixed['opening']:,})")
        lines.append(f"  share of the fixed load in the input, by characters: "
                     f"{_share(fixed['share'])}")
        lines.append("  requests for each message: "
                     + (", ".join(str(count) for count in item["messages"])
                        or "none"))
        # CHANGED (2026-11-14, card procedure): the two counts of each message.
        lines.append("  tool calls for each message: "
                     + (", ".join(str(count) for count in item["tool_calls"])
                        or "none"))
        lines.append("  text before the first tool call: "
                     + (", ".join({True: "yes", False: "no", None: "no call"}[value]
                                  for value in item["plan_written"]) or "none"))
        if item["files"]:
            lines.append(f"  files to the model: {item['files']}, "
                         f"{item['file_bytes']:,} bytes")
        lines.append("  calls that gave nothing:")
        for key, words in NOTHING:
            value = item["nothing"][key]
            if isinstance(value, int):
                lines.append(f"    {words}: {value}")
                continue
            lines.append(f"    {words}: {len(value)}")
            lines.extend(f"      request {entry['request']}, {entry['tool']}: "
                         f"{entry['reason']}" for entry in value)
    lines.extend(["", f"The {LARGEST} largest tool results, by characters:"])
    lines.extend(f"  {number}. {result['characters']:,} characters: "
                 f"{result['tool']}, request {result['request']}, "
                 f"{result['file']}"
                 for number, result in enumerate(found["largest_results"], 1))
    if not found["largest_results"]:
        lines.append("  The transcripts hold no tool result.")
    lines.extend(found["flags"])
    return lines


def write_csv(found: Mapping[str, Any], target: Path | str) -> int:
    """One row for each request of the report. It gives the count of the
    rows."""
    rows = 0
    with open(target, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for item in found["sessions"]:
            for row in item["requests"]:
                writer.writerow({
                    **{key: item.get(key) for key in (
                        "file", "agent", "section", "variable", "session")},
                    **{key: row.get(key) for key in (
                        "message", "request", "status", "input_tokens",
                        "output_tokens", "cached_tokens", "reasoning_tokens",
                        "seconds", "fixed_characters", "input_characters")},
                    "tools": " ".join(row["tools"])})
                rows += 1
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="talk_transcript.py",
        description=("Print the transcript of an [s] talk on a card, or the "
                     "token report of a survey. Free: no model request. It "
                     "writes no file, but for the file of --csv."))
    parser.add_argument("place", help="the survey folder, or one transcript file")
    parser.add_argument("--show", metavar="VARIABLE",
                        help="print every transcript of VARIABLE of the survey")
    parser.add_argument("--full", action="store_true",
                        help="print each text in full")
    parser.add_argument("--report", action="store_true",
                        help=("print the token report of every transcript of "
                              "the survey: counts and names only"))
    parser.add_argument("--csv", metavar="FILE",
                        help="with --report: also write one row for each "
                             "request to FILE")
    args = parser.parse_args(argv)
    # An output that goes to a file or a pipe is not always UTF-8, and a
    # text can hold a character that the output cannot encode. Such a
    # character prints as its escape, so the reader does not stop.
    try:
        sys.stdout.reconfigure(errors="backslashreplace")
    except (AttributeError, ValueError, OSError):
        pass
    place = Path(args.place)
    if args.csv and not args.report:
        print("talk_transcript: --csv goes with --report.", file=sys.stderr)
        return 2
    if args.report:
        if not place.is_dir():
            print("talk_transcript: --report needs the survey folder.",
                  file=sys.stderr)
            return 2
        try:
            found = report(place)
            for line in report_lines(found):
                print(line)
            if args.csv:
                rows = write_csv(found, args.csv)
                print(f"Wrote {rows} rows to {args.csv}")
        except OSError as error:
            print(f"talk_transcript: {error}", file=sys.stderr)
            return 1
        return 0
    if place.is_file():
        files = [place]
    elif not place.is_dir():
        print("talk_transcript: the survey folder or the transcript file does "
              "not exist.", file=sys.stderr)
        return 2
    elif args.show is None or not card_log._VARIABLE.fullmatch(args.show):
        print("talk_transcript: --show needs a variable name, for example "
              "empstat.", file=sys.stderr)
        return 2
    else:
        try:
            files = files_of(place, args.show)
        except OSError as error:
            print(f"talk_transcript: {error}", file=sys.stderr)
            return 1
        if not files:
            print(f"No talk transcript for {args.show}.")
            return 0
    for number, path in enumerate(files):
        try:
            steps, flags = read_steps(path)
        except (OSError, UnicodeDecodeError) as error:
            print(f"talk_transcript: {error}", file=sys.stderr)
            return 1
        if number:
            print()
        print(f"File: {path}")
        for line in [*transcript_lines(steps, full=args.full), *flags]:
            print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
