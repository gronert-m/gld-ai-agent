"""The card log: one event for each step in the life of a variable card.

Added (2026-10-15, card log step 1). Owner, 2026-10-15: "i want an
automatic log for proposal and approved in the variable cards... so there
will be a proposed, then the interactions about that file will be
recorded... because we want to use this later to see the lessons we can
pick up from... like maybe something we can put in postgres later on?".
The owner then chose: "add only the missing events to the runs". The
design is gld-designs/card-log/DESIGN.md. This module changes no run
behaviour. It has two parts.

append_event(survey, event) is the event writer. It checks one card event
against schemas/card_event.schema.json and adds one line to
<Work>/harmonization/card-log.jsonl with file_retry.append. It never
raises into a run: it returns False, and the caller can print FAILED_LINE
as one dim line. Step 2 of the build calls it for the events that no
record keeps today: the [s] messages and replies, the refused revisions,
and the reasons of the approvals and skips. CHANGED (2026-10-16, resume
change): run_start.record_answer calls it for the event resume_answer, the
answer to the resume question.

export(survey) rebuilds the card events of a survey from the records that
already exist in <Work>/harmonization. It writes them, one per line and
sorted by time, to <Work>/harmonization/card-log-history.jsonl or to
--out. It is free: it sends no model request and uses no network.

    python Codes/harmonization/card_log.py "<survey folder>" [--out FILE] [--merge]

The records and the events that they give:

    attempts/<id>/task.json       person_message from human_review_feedback
                                  (the only free text, in payload.text), and
                                  the parent attempt (conversation_of,
                                  revision_of, model_attempt, or a retry.json
                                  of an earlier attempt that holds the same
                                  instructions)
    acceptance.json               proposal_accepted, or revision_accepted for
                                  a revision. payload.changed names the parts
                                  that differ from the parent proposal.
    task.json with an origin      the same with the actor code: a card that
                                  code made with no model acceptance
    checker.json                  the check results of the accepted event
    failure.json                  proposal_refused or revision_refused
    local-failure.json            the same, with the stage of the failure
    approval.json, skip.json      approved, skipped
    retry.json                    retry_requested, and person_message (retry)
    automatic/<id>/               approved and skipped of an automatic card,
                                  also in its replaced/<n>/ folders
    request-log/<day>.jsonl       payload.cost of the attempt, summed by the
                                  attempt id of the lines
    full-test-run/<run>/<iteration>/export.json
                                  exported, one for each variable of a card

current.json gives no event. A run rewrites that pointer in place, so it
holds no history. result.json gives its path and hash only, never a row.
A rebuilt event has a stable id (stable_id), so a second export gives the
same ids and a database load can skip the events that it already has. A
file that cannot be read gives one flag line and is skipped. The export
never stops on one bad file.

CHANGED (2026-10-16, card log step 2). Owner, 2026-10-16: "you should
document directly what was set in the conversation rather than making me
approve and provide a reason... Just log all the chats, and maybe like a
summary of the change from the proposal... Then that should be also put in
log", and after the mockup: "Yes that looks good. Ok maybe no need to have
an output for reason for change. Only the log". The card does not change.
The [s] talk (card_conversation.talk) writes the events that no record
keeps, at the moment they happen, with TalkLog:

    person_message      each message that the person types (mode, text)
    agent_reply         each reply (mode, the full text, the tools by
                        name and the cost of the requests of the message)
    revision_submitted  each submit or repair call of change mode
    revision_refused    each refused call: the check and its safe message
    revision_accepted   the accepted revision: reason_for_change (the
                        sentence of the agent, else the last message of
                        the person, with reason_source), changed (the
                        exact change, exact_changes) and moved (the counts
                        that change between categories, or the missing
                        count of a result with no categories,
                        moved_counts)

revision_accepted waits for the result of the revised attempt
(hold_revision), and the card loop writes it after the execution
(release_revision). Its event id is the stable id of acceptance.json, so a
merge keeps one copy. ``--show VARIABLE`` prints the history of one card
in plain words (history_lines). It is free and read only.

CHANGED (2026-10-27, the card agent). Owner, 2026-10-26: "Don't add a check
on what I'm saying." The talk has no length cap now, but the schema keeps a
person_message text to 4,000 characters (MESSAGE_PART). So a longer message
goes into several person_message events, in order, with "part" and
"parts", and no text is cut (message_parts). The rebuild splits a long
human_review_feedback in the same way. The resolve turn of an unresolved
card has no typed message, so it writes no person_message, and its
revision_accepted gives the sentence of the agent or RESOLVE_REASON. The
field ``mode`` stays "change" for every message of the talk, so the readers
of the log do not change.

CHANGED (2026-11-12, talk transcript). The [s] talk writes each request of
a message to its transcript file (talk_transcript.py). The card log keeps
its events and its size. agent_reply has one new optional field,
``payload.transcript``: the path of that file below Work/harmonization.
"""
from __future__ import annotations

import argparse
import atexit
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import textwrap
import threading
from typing import Any, Iterable, Mapping, Sequence
import uuid

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "readiness", CODES / "questionnaire_index"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import file_retry  # noqa: E402

SCHEMA_VERSION = 1
SCHEMA_PATH = HERE / "schemas" / "card_event.schema.json"
LOG_NAME = "card-log.jsonl"
HISTORY_NAME = "card-log-history.jsonl"
REBUILT_RUN = "rebuilt"
UNKNOWN_AGENT = "unknown"
FAILED_LINE = "The card log could not record this step. The run goes on."
# The namespace of the stable ids. Never change it: a new namespace gives
# new ids to every rebuilt event.
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "gld-ai-agent/card-log")

# The event types, in the order that a card lives (DESIGN.md section 3,
# with retry_requested for a retry.json). Events at the same time sort in
# this order.
EVENT_TYPES = (
    "proposal_submitted", "proposal_refused", "proposal_accepted",
    "card_shown",
    "person_message", "agent_reply", "change_requested",
    "revision_submitted",
    # CHANGED (2026-11-04, the override question): the override question of
    # a draft (actor code) and the answer of the person (actor person),
    # between the submit and its outcome. Owner, 2026-11-03: "do you want
    # to override this rule?"
    "override_asked", "override_answered",
    "revision_refused", "revision_accepted",
    # CHANGED (2026-10-27, the card agent marks): code_approval, the
    # approval of a reused card by code at the end of the whole run
    # (record_code_approval). It was an approved event of the person.
    "approved", "code_approval", "skipped", "reopened", "retry_requested",
    "result_changed", "exported",
    # CHANGED (2026-10-28, second look): one event for each variable of a
    # second look after a fill (second_look_event): the triggers, the
    # outcome and the requests of the session. Owner, 2026-10-28: "Yes,
    # good Lets try to do everything".
    "second_look",
    # CHANGED (2026-10-16, resume change): the answer of the person to the
    # resume question (run_start.confirm_rebuild): yes, fresh or stop, with
    # the changes. The run writes it at the start, so it has no attempt.
    "resume_answer",
)
ACTORS = ("model", "code", "person")
_RANK = {name: index for index, name in enumerate(EVENT_TYPES)}
_SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_VARIABLE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
_SHA = re.compile(r"[0-9a-f]{64}")
_RUN_TIME = re.compile(r"(\d{8}T\d{6})")
# The parents that make an attempt a revision of its parent. A code card
# that names its model attempt (model_attempt) keeps the link, but it is
# not a revision.
_REVISION_LINKS = ("conversation_of", "revision_of", "retry")
# The proposal keys that never count as a change: they name the variable
# and the schema, which a revision keeps.
_SAME_KEYS = {"schema_version", "variable"}
# The attempt records that the rebuild reads as JSON. result.json is only
# hashed, never read.
# CHANGED (2026-10-26, set to missing): and missing.json, the record of [m].
# CHANGED (2026-11-04, the override question): and override.json, the
# answer of the person to the override question, in the attempt that the
# yes made. The rebuild gives its override_answered event.
_RECORDS = ("acceptance.json", "failure.json", "local-failure.json",
            "checker.json", "approval.json", "skip.json", "retry.json",
            "missing.json", "override.json")
# The payload of the approved event of a missing.json: the decision is final
# like an approval, and the reason names it (Added 2026-10-26).
MISSING_REASON = "set to missing by the reviewer"
# The export.json reason of a variable that is not a card.
_NOT_A_CARD = "outside active scope"
# CHANGED (2026-10-16, card log step 2): the optional argument of the submit
# tool of the [s] change mode, its source words, and the text of a GLD
# value in the exact change.
REASON_FIELD = "reason_for_change"
REASON_AGENT = "agent"
REASON_PERSON = "person_message"
MAX_REASON_CHARS = 4000
# CHANGED (2026-10-27, the card agent): the longest text of one
# person_message event (the schema), and the reason of an accepted revision
# of the resolve turn that has no sentence of the agent.
MESSAGE_PART = 4000
RESOLVE_REASON = "The agent settled the issues of the unresolved card."
# CHANGED (2026-10-27, the card agent marks): the payload field of the parts
# that the person directed in a revision_accepted, the record of a code
# approval (reuse_cards.CODE_APPROVAL_NAME) and the gate fields that its
# event keeps.
DIRECTED_FIELD = "directed"
CODE_APPROVAL_RECORD = "code-approval.json"
GATE_FIELDS = ("status", "rows", "agree", "share", "text")
MISSING_TEXT = ". missing"
KEEP_TEXT = "keep the source code"
OUTSIDE_TEXT = "outside the codes"
SUBMIT_TOOL = "submit_variable_proposal"
REPAIR_TOOL = "repair_variable_proposal"
# Added (2026-11-12, patch of the card proposal): the optional field of a
# revision_submitted of a patch of the proposal of the card, and its value.
PATCH_FIELD = "patch_of"
PATCH_OF_CARD = "card_proposal"
# The statuses of a submit or repair reply that refuse the revision.
_REFUSED = {"repair_required", "repair_failed", "refused"}
# The check name at the end of a safe check message, for example
# "(ValidationError at proposal:/construction)".
_CHECK_NAME = re.compile(r"\(([A-Z][A-Za-z]{2,60}?)(?: at proposal:[^)]*)?\)\s*$")
# A name of a column or a strategy in a submitted proposal. Another text
# stays out of the event.
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_.$-]{0,79}")
_WORD = re.compile(r"[a-z][a-z0-9_]{0,59}")
_KEEP = object()


class CardLogError(Exception):
    """The card history cannot be made. The message holds no value."""


@dataclass(frozen=True)
class ExportResult:
    """The written file, its events in order, and the flag lines."""

    path: Path
    events: tuple[dict[str, Any], ...]
    flags: tuple[str, ...]


# ---------------------------------------------------------------------------
# the event, its check and the writer
# ---------------------------------------------------------------------------


def harmonization_root(survey: Path | str) -> Path:
    """<Work>/harmonization of the survey. Nothing is created here."""
    import plan_choices  # noqa: PLC0415

    return Path(plan_choices.plan_file(Path(survey).resolve())).parent


def log_path(survey: Path | str) -> Path:
    """The live card log of the survey."""
    return harmonization_root(survey) / LOG_NAME


def survey_id(survey: Path | str) -> str:
    """The survey id of the events: the name of the survey folder, as the
    payload builder names the survey."""
    return Path(survey).resolve().name


def utc_text(moment: datetime) -> str:
    """One time as ISO 8601 in UTC with six decimals and the letter Z, so
    that the texts sort in time order."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_time(value: Any) -> datetime | None:
    """The time of an ISO 8601 text, in UTC, or None. A text with no zone
    is UTC, as the records write it."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


@lru_cache(maxsize=1)
def _validator() -> Any:
    from jsonschema import Draft7Validator  # noqa: PLC0415

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft7Validator.check_schema(schema)
    return Draft7Validator(schema)


def validate(event: Any) -> list[str]:
    """The problems of one card event, or [] for a good event.

    A problem names the place and the rule of the schema, for example
    "payload: required". It never holds the value, because a value of a
    bad event can be anything."""
    if not isinstance(event, Mapping):
        return ["(event): type"]
    try:
        json.dumps(event, allow_nan=False)
    except (TypeError, ValueError):
        return ["(event): not JSON"]
    problems = []
    for error in _validator().iter_errors(dict(event)):
        place = "/".join(str(part) for part in error.absolute_path) or "(event)"
        problems.append(f"{place}: {error.validator}")
    return sorted(set(problems))


def override_event_id(request_id: Any) -> str:
    """The event id of the override_answered event of one override
    question, from its request id. The live event and the rebuilt event of
    override.json share it, so merge() keeps one event. Added (2026-11-04,
    the override question)."""
    return str(uuid.uuid5(NAMESPACE, f"override_answered:{request_id}"))


def make_event(*, survey_id: str, run_id: str, agent: str, variable: str,
               event: str, actor: str, payload: Mapping[str, Any] | None = None,
               attempt_id: str | None = None,
               parent_attempt_id: str | None = None, at: str | None = None,
               event_id: str | None = None) -> dict[str, Any]:
    """One card event with the envelope of DESIGN.md section 2. The id is
    a new random UUID and the time is now, unless the caller gives them."""
    return {
        "event_id": event_id or str(uuid.uuid4()),
        "schema_version": SCHEMA_VERSION,
        "at": at or utc_text(datetime.now(timezone.utc)),
        "survey_id": survey_id,
        "run_id": run_id,
        "agent": agent,
        "variable": variable,
        "attempt_id": attempt_id,
        "parent_attempt_id": parent_attempt_id,
        "event": event,
        "actor": actor,
        "payload": dict(payload or {}),
    }


def _line(event: Mapping[str, Any]) -> str:
    return json.dumps(event, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False) + "\n"


def append_event(survey: Path | str, event: Mapping[str, Any]) -> bool:
    """Add one card event to the live card log of the survey.

    The event must pass the schema. The append is file_retry.append, which
    tries the open again while Windows or OneDrive holds the file. True
    when the line is written. False for a bad event, a survey with no
    Work/harmonization folder, or a failed write: the function never
    raises into a run, and the caller can print FAILED_LINE."""
    try:
        if validate(event):
            return False
        path = log_path(survey)
        if not path.parent.is_dir():
            return False
        file_retry.append(path, _line(event))
        return True
    except Exception:  # noqa: BLE001 - a failed append never stops a run
        return False


def stable_id(survey: str, variable: str, attempt_id: str | None,
              event: str, source_sha256: str | None) -> str:
    """The id of a rebuilt event: the uuid5 of the survey, the variable,
    the attempt, the event type and the hash of the record that gives the
    event. A second export gives the same id.

    Step 2 can give a live event of a saved record (for example the
    approved event of approval.json) this id, so that merge keeps one
    event."""
    name = "\x1f".join([survey, variable, attempt_id or "", event,
                        source_sha256 or ""])
    return str(uuid.uuid5(NAMESPACE, name))


# ---------------------------------------------------------------------------
# the live events of the [s] talk (Added 2026-10-16, card log step 2)
# ---------------------------------------------------------------------------

_RUN: list[str] = []
_RUN_LOCK = threading.Lock()


def run_id() -> str:
    """The run id of the live events of this process: the UTC time of the
    first call, in the form of runlog.new_run_id. One harmonization command
    is one process, so its events share one run id."""
    with _RUN_LOCK:
        if not _RUN:
            _RUN.append(datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))
        return _RUN[0]


def cost(requests: int, input_tokens: int, output_tokens: int,
         logged_as: str) -> dict[str, Any]:
    """The payload.cost of the schema: the requests and the tokens, and the
    attempt id of the request-log lines."""
    return {"requests": _count(requests), "input_tokens": _count(input_tokens),
            "output_tokens": _count(output_tokens), "logged_as": str(logged_as)}


class TalkLog:
    """The live card events of one [s] talk on one card.

    Every event names the card attempt (the attempt that the person talks
    to). A revision event names the attempt of the revision and has the
    card attempt as its parent. A write never raises: a failed write sets
    ``failed``, and warn() then prints FAILED_LINE once in the talk. The
    writes of the worker thread of a turn only set the flag, so the dim
    line comes in the main thread."""

    def __init__(self, survey: Path | str, *, variable: str, section: str,
                 card_attempt: Path | str) -> None:
        self.survey = Path(survey)
        self.variable = str(variable)
        self.card = Path(card_attempt)
        self.agent = _agent(self.variable, {"section": str(section)})
        self.survey_id = survey_id(self.survey)
        self.run_id = run_id()
        self.failed = False
        self._warned = False

    def event(self, event: str, actor: str, payload: Mapping[str, Any], *,
              attempt_id: str | None = None, parent: str | None = None,
              at: str | None = None, event_id: str | None = None) -> dict[str, Any]:
        """One event of this talk. The attempt is the card attempt unless
        the caller gives another one."""
        return make_event(
            survey_id=self.survey_id, run_id=self.run_id, agent=self.agent,
            variable=self.variable, event=event, actor=actor, payload=payload,
            attempt_id=attempt_id if attempt_id is not None else self.card.name,
            parent_attempt_id=parent, at=at, event_id=event_id)

    def append(self, event: Mapping[str, Any]) -> bool:
        try:
            written = append_event(self.survey, event)
        except Exception:  # noqa: BLE001 - a failed append never stops a run
            written = False
        if not written:
            self.failed = True
        return written

    def write(self, event: str, actor: str, payload: Mapping[str, Any],
              **envelope: Any) -> bool:
        try:
            item = self.event(event, actor, payload, **envelope)
        except Exception:  # noqa: BLE001 - a failed append never stops a run
            self.failed = True
            return False
        return self.append(item)

    def message(self, mode: str, text: str) -> bool:
        """person_message: one message that the person typed, in full.

        CHANGED (2026-10-27, the card agent): a message of more than
        MESSAGE_PART characters gives one event for each part
        (message_parts), with "part" and "parts". True when every part is
        written."""
        parts = message_parts(text)
        written = True
        for number, part in enumerate(parts, start=1):
            payload: dict[str, Any] = {"mode": str(mode), "text": part}
            if len(parts) > 1:
                payload.update(part=number, parts=len(parts))
            written = self.write("person_message", "person", payload) and written
        return written

    def reply(self, mode: str, text: str, tools: Sequence[str],
              spent: Mapping[str, Any] | None,
              transcript: str | None = None) -> bool:
        """agent_reply: the full reply of one message, the tools that its
        requests used, and their cost. An empty reply has no text.

        CHANGED (2026-11-12, talk transcript): ``transcript`` is the path of
        the transcript file of the talk below Work/harmonization
        (talk_transcript.TalkTranscript.relative), or None. The file holds
        every request of the message."""
        payload: dict[str, Any] = {"mode": str(mode),
                                   "tools": [str(name) for name in tools]}
        if str(text).strip():
            payload["text"] = str(text)
        if spent is not None:
            payload["cost"] = dict(spent)
        if transcript:
            payload["transcript"] = str(transcript)
        return self.write("agent_reply", "model", payload)

    def warn(self, screen: Any) -> None:
        """One dim FAILED_LINE after the first failed write of the talk."""
        if not self.failed or self._warned:
            return
        self._warned = True
        try:
            screen.dim(FAILED_LINE)
        except Exception:  # noqa: BLE001 - the line is only a display
            pass


def message_parts(text: Any, size: int = MESSAGE_PART) -> list[str]:
    """The text in parts of at most ``size`` characters, in order. Added
    (2026-10-27, the card agent). A part ends at a space or a line end when
    one is in reach, so a word stays whole. The parts give back the whole
    text when they are joined, so nothing is cut. A text of ``size`` or
    fewer characters is one part."""
    text = str(text)
    parts: list[str] = []
    while len(text) > size:
        cut = max(text.rfind(" ", 0, size + 1), text.rfind("\n", 0, size + 1))
        cut = cut + 1 if cut > 0 else size
        parts.append(text[:cut])
        text = text[cut:]
    parts.append(text)
    return [part for part in parts if part] or [text]


def _reply_object(reply: Any) -> dict[str, Any]:
    try:
        value = json.loads(str(reply))
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def revision_status(reply: Any) -> str | None:
    """The status of the reply of a submit or repair call, or None."""
    return _text(_reply_object(reply).get("status"))


def submitted_payload(tool: str, arguments: Any) -> dict[str, Any]:
    """The payload of revision_submitted: the tool, and for a submission
    the strategy, the source columns and the count of mapping rows. A name
    that is not a plain name stays out."""
    payload: dict[str, Any] = {"tool": tool if tool in (SUBMIT_TOOL, REPAIR_TOOL)
                               else "unknown_tool"}
    arguments = arguments if isinstance(arguments, Mapping) else {}
    if tool == SUBMIT_TOOL and isinstance(arguments.get("proposal"), Mapping):
        proposal = arguments["proposal"]
        strategy = _strategy(proposal)
        if strategy and _WORD.fullmatch(strategy):
            payload["strategy"] = strategy
        payload["source_ids"] = [name for name in _source_ids(proposal)
                                 if _NAME.fullmatch(name)]
        mapping = (_construction(proposal) or {}).get("mapping")
        payload["mapping_rows"] = len(mapping) if isinstance(mapping, list) else 0
    if tool == REPAIR_TOOL and isinstance(arguments.get("patch"), list):
        payload["operations"] = len(arguments["patch"])
    return payload


def refused_payload(tool: str, reply: Any = None,
                    error: BaseException | None = None) -> dict[str, Any] | None:
    """The payload of revision_refused, or None when the reply does not
    refuse the call. It holds the status, the check that refused it (the
    error code at the end of the safe message of the local check, or
    "submission rule" for a refusal of the call) and that message. The
    runtime builds the message from the validator metadata and never from
    the rejected value. An error that went up gives its type only."""
    tool = tool if tool in (SUBMIT_TOOL, REPAIR_TOOL) else "unknown_tool"
    if error is not None:
        return {"tool": tool, "status": "failed",
                "check": type(error).__name__[:80]}
    answer = _reply_object(reply)
    status = _text(answer.get("status"))
    if status not in _REFUSED:
        return None
    payload: dict[str, Any] = {"tool": tool, "status": status}
    message = _text(answer.get("detail")) or _text(answer.get("reason"))
    found = _CHECK_NAME.search(message or "")
    payload["check"] = found.group(1) if found else (
        "submission rule" if status == "refused" else "local check")
    if message:
        # CHANGED (2026-11-14, card text has no limit): the whole message.
        # The history of the card shows it, and it was cut at 600 characters.
        payload["message"] = " ".join(message.split())
    locations = answer.get("locations")
    if isinstance(locations, list):
        payload["locations"] = [item for item in locations
                                if isinstance(item, str) and len(item) <= 200][:20]
    return payload


def _key_order(key: str) -> tuple:
    """Numeric code keys by value, the other keys as text (the order of
    the recode table of the card, proposal_review._key_order)."""
    try:
        number = Decimal(key)
    except (InvalidOperation, ValueError):
        return (1, Decimal(0), key)
    return (0, number, "") if number.is_finite() else (1, Decimal(0), key)


def _numeric_key(key: str) -> bool:
    return _key_order(key)[0] == 0


def _stored(value: Any, kind: Any = None) -> str:
    try:
        import source_labels  # noqa: PLC0415

        return source_labels.stored_key(value, kind)
    except Exception:  # noqa: BLE001 - a plain text key then
        return str(value)


@lru_cache(maxsize=None)
def _labels(variable: str) -> tuple[tuple[Any, str], ...]:
    """The GLD codes of the contract of a variable and their labels."""
    try:
        import checker_layer  # noqa: PLC0415

        record = checker_layer.contract(variable) or {}
    except Exception:  # noqa: BLE001 - no label then
        return ()
    knowledge = record.get("x-gld") if isinstance(record, Mapping) else None
    items = knowledge.get("value_labels") if isinstance(knowledge, Mapping) else None
    return tuple((item.get("value"), " ".join(item["label"].split()))
                 for item in items or []
                 if isinstance(item, Mapping) and isinstance(item.get("label"), str)
                 and not isinstance(item.get("value"), bool))


def _number_text(value: int | float) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value) if isinstance(value, int) else f"{value:g}"


def _code_label(variable: str, code: Any) -> str | None:
    """"1 Paid employee": a GLD code of the contract with its label, or
    None when the code is not a code of the contract."""
    if isinstance(code, bool) or not isinstance(code, (int, float)):
        return None
    for value, label in _labels(variable):
        if isinstance(value, (int, float)) and value == code:
            return f"{_number_text(code)} {label}"
    return None


def _value_text(variable: str, value: Any) -> str | None:
    """The text of one target of a recode row: a GLD code with its label,
    ". missing", "keep the source code", or a short GLD text value. None
    for another value, so the row gives its part only."""
    if value is None:
        return MISSING_TEXT
    if value is _KEEP:
        return KEEP_TEXT
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return _code_label(variable, value) or _number_text(value)
    if isinstance(value, str) and 0 < len(value) <= 80 and value.isprintable():
        return value
    return None


def _recode(construction: Any) -> bool:
    return (isinstance(construction, Mapping)
            and isinstance(construction.get("source_id"), str)
            and isinstance(construction.get("mapping"), list))


def _recode_targets(proposal: Mapping[str, Any], kind: Any
                    ) -> tuple[dict[str, Any], set[str], Any]:
    """{stored key: target} of a recode, the declared missing codes of its
    source, and the target of a code that the table does not list."""
    construction = _construction(proposal) or {}
    source = construction.get("source_id")
    entry = next((item for item in proposal.get("sources") or []
                  if isinstance(item, Mapping) and item.get("id") == source), {})
    declared = {_stored(code, kind) for code in entry.get("missing_codes") or []
                if code is not None}
    targets: dict[str, Any] = {}
    for item in construction.get("mapping") or []:
        if not isinstance(item, Mapping):
            continue
        for code in item.get("source_codes") or []:
            key = _stored(code, kind)
            if key not in targets:
                targets[key] = None if key in declared else item.get("target")
    fallback = _KEEP if construction.get("unmapped") == "preserve_nonmissing_source" \
        else None
    return targets, declared, fallback


def _same(left: Any, right: Any) -> bool:
    """True when two targets are the same: 1 and 1.0 are, 1 and True and
    1 and "1" are not."""
    if left is _KEEP or right is _KEEP:
        return left is right
    if all(isinstance(value, (int, float)) and not isinstance(value, bool)
           for value in (left, right)):
        return left == right
    return type(left) is type(right) and left == right


def _names_text(values: Sequence[str]) -> str:
    return ", ".join(values) if values else "none"


def exact_changes(old: Mapping[str, Any], new: Mapping[str, Any], *,
                  variable: str, observed: Iterable[str] | None = None,
                  kind: Any = None) -> list[dict[str, str]]:
    """The exact change from the parent proposal ``old`` to the revised
    proposal ``new``: a list of {part, source, from, to}.

    A recode row that changes its target gives its row of the recode table
    of LOGIC ("LOGIC row 4"), the source code ("q31 == 4") and the targets
    as GLD codes with their contract labels ("1 Paid employee", ". missing").
    The rows are the source codes of both proposals and the observed codes
    of the profile (``observed``), in the order of the card. A row whose
    source code is text from the data gives its part only. The strategy and
    the source columns give their names. Every other part that differs
    gives its name only, as changed_parts names it. No value of the data
    is read."""
    items: list[dict[str, str]] = []
    if _strategy(old) != _strategy(new):
        items.append({"part": "strategy", "from": _strategy(old) or "none",
                      "to": _strategy(new) or "none"})
    if _source_ids(old) != _source_ids(new):
        items.append({"part": "source_ids", "from": _names_text(_source_ids(old)),
                      "to": _names_text(_source_ids(new))})
    before, after = _construction(old), _construction(new)
    rows = (_recode(before) and _recode(after)
            and before.get("source_id") == after.get("source_id"))
    if rows:
        source = str(after["source_id"])
        old_targets, old_declared, old_fallback = _recode_targets(old, kind)
        new_targets, new_declared, new_fallback = _recode_targets(new, kind)
        keys = set(old_targets) | set(new_targets) | {
            str(key) for key in observed or ()}
        for number, key in enumerate(sorted(keys, key=_key_order), start=1):
            left = old_targets.get(key, None if key in old_declared else old_fallback)
            right = new_targets.get(key, None if key in new_declared else new_fallback)
            if _same(left, right):
                continue
            item = {"part": f"LOGIC row {number}"}
            shown = (_value_text(variable, left), _value_text(variable, right))
            if _numeric_key(key) and None not in shown \
                    and _NAME.fullmatch(source):
                item.update({"source": f"{source} == {key}",
                             "from": shown[0], "to": shown[1]})
            items.append(item)
    for name in changed_parts(old, new):
        if name in ("strategy", "source_ids") or (
                rows and name.startswith("mapping row ")):
            continue
        items.append({"part": name})
    return items


def card_codes(root: Path | str, source: str) -> tuple[list[str] | None, Any]:
    """The observed codes of a source column in the categorical profile of
    an attempt, by stored key, and the profile kind of the column, as the
    recode table of the card reads them. (None, None) when the profile
    cannot tell. Counts, codes and labels only: no data row is read."""
    try:
        import proposal_review  # noqa: PLC0415

        root = Path(root)
        observed = proposal_review._observed_codes(root, str(source))
        kind = proposal_review._column_kinds(root).get(str(source))
    except Exception:  # noqa: BLE001 - the rows are the listed codes then
        return None, None
    return (list(observed) if observed is not None else None), kind


def _mapping_targets(proposal: Any) -> set[str]:
    """The text targets of the recode table of a proposal: the GLD values
    that a values result can count."""
    construction = _construction(proposal) if isinstance(proposal, Mapping) else None
    if not _recode(construction):
        return set()
    return {item["target"] for item in construction["mapping"]
            if isinstance(item, Mapping) and isinstance(item.get("target"), str)}


def _category_counts(variable: str, result: Any, proposal: Any = None
                     ) -> tuple[dict[str, int], bool] | None:
    """The count of each category of a result summary and True, or only
    the missing count and False for a form with no categories, or None.

    The codes form gives each GLD code of the contract, with the contract
    label, then ". missing" and the rows outside the codes. The lstatus
    summary has no form, but it has the codes form. The values form, and
    the short text table of the counts form, give each value and
    ". missing" when each listed value is a target of the recode table of
    ``proposal`` (the proposal of the result). Else, and for another form
    with missing_rows (numbers, long text, weights), the result gives
    ". missing" only. The names come from the contract or the proposal,
    never from result.json alone, so no respondent value comes out."""
    summary = result.get("summary") if isinstance(result, Mapping) else None
    if not isinstance(summary, Mapping):
        return None

    def rows(value: Any) -> int | None:
        return value if isinstance(value, int) and not isinstance(value, bool) \
            and value >= 0 else None

    form = summary.get("form")
    if form is None and "form" not in summary \
            and {"distribution", "unexpected_rows"} <= set(summary):
        form = "codes"
    if form == "codes":
        counts: dict[str, int] = {}
        for item in summary.get("distribution") or []:
            if not isinstance(item, Mapping) or rows(item.get("rows")) is None:
                continue
            code = item.get("code")
            name = MISSING_TEXT if code is None else _code_label(variable, code)
            if name is not None:
                counts[name] = counts.get(name, 0) + item["rows"]
        outside = rows(summary.get("unexpected_rows"))
        if outside:
            counts[OUTSIDE_TEXT] = outside
        return counts, True
    missing, total = rows(summary.get("missing_rows")), rows(summary.get("total_rows"))
    if missing is None or total is None or missing > total:
        return None
    listed = summary.get("distribution") if form == "values" \
        else summary.get("values") if form == "counts" else None
    if isinstance(listed, list):
        targets, counts = _mapping_targets(proposal), {}
        for item in listed:
            value = item.get("value") if isinstance(item, Mapping) else None
            name = _value_text(variable, value) \
                if isinstance(value, str) and value in targets else None
            if name is None or rows(item.get("rows")) is None:
                break
            counts[name] = counts.get(name, 0) + item["rows"]
        else:
            counts[MISSING_TEXT] = missing
            return counts, True
    return {MISSING_TEXT: missing}, False


def moved_counts(variable: str, before: Any, after: Any, *,
                 before_proposal: Any = None, after_proposal: Any = None
                 ) -> list[dict[str, Any]] | None:
    """The categories whose count changes from the result ``before`` to
    the result ``after``: [{category, before, after}], counts only. A form
    with no categories (numbers, weights, text that is not a recode target)
    gives the missing count only, changed or not, so the history names it.
    A text result counts the recode targets of its own proposal
    (``before_proposal``, ``after_proposal``). None when a result has no
    summary that code can read."""
    old = _category_counts(variable, before, before_proposal)
    new = _category_counts(variable, after, after_proposal)
    if old is None or new is None:
        return None
    (old, categories), (new, other) = old, new
    if not (categories and other):
        return [{"category": MISSING_TEXT, "before": old.get(MISSING_TEXT, 0),
                 "after": new.get(MISSING_TEXT, 0)}]
    names = list(dict.fromkeys([*old, *new]))
    return [{"category": name, "before": old.get(name, 0), "after": new.get(name, 0)}
            for name in names if old.get(name, 0) != new.get(name, 0)]


def _read_object(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def revision_event(log: TalkLog, attempt_root: Path | str, *,
                   reason: str | None, last_message: str | None,
                   spent: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The revision_accepted event of a revision that the runtime accepted
    in ``attempt_root``, with the card attempt of ``log`` as its parent, or
    None when its acceptance.json cannot be read.

    reason_for_change is the sentence of the agent (``reason``), else the
    last message of the person, with reason_source "agent" or
    "person_message". changed is exact_changes of the two proposal.json
    files. The event id is the stable id of acceptance.json, as the
    rebuild gives it, so a merge keeps one copy. moved comes at
    release_revision, after the result exists.

    CHANGED (2026-10-27, the card agent): ``last_message`` is None in the
    resolve turn, which has no typed message. The reason is then the
    sentence of the agent, else RESOLVE_REASON, with reason_source "agent".
    A last message of more than MAX_REASON_CHARS characters gives no
    reason_for_change, because the schema holds no longer reason; the
    person_message events keep the whole message."""
    attempt_root = Path(attempt_root)
    try:
        data = (attempt_root / "acceptance.json").read_bytes()
        acceptance = json.loads(data.decode("utf-8"))
        proposal_path = attempt_root / "proposal.json"
        pointer = {"path": proposal_path.resolve().relative_to(
                       harmonization_root(log.survey)).as_posix(),
                   "sha256": hashlib.sha256(proposal_path.read_bytes()).hexdigest()}
    except Exception:  # noqa: BLE001 - no event, the caller says so
        return None
    acceptance = acceptance if isinstance(acceptance, dict) else {}
    old = _read_object(log.card / "proposal.json") or {}
    new = _read_object(attempt_root / "proposal.json") or {}
    construction = _construction(new) or {}
    observed, kind = card_codes(log.card, construction.get("source_id")) \
        if _recode(construction) else (None, None)
    try:
        changed = exact_changes(old, new, variable=log.variable,
                                observed=observed, kind=kind)
    except Exception:  # noqa: BLE001 - the names of the parts then
        changed = [{"part": name} for name in changed_parts(old, new)]
    text = " ".join(str(reason or "").split())
    if text and len(text) <= MAX_REASON_CHARS:
        why, source = text, REASON_AGENT
    elif last_message is None:
        why, source = RESOLVE_REASON, REASON_AGENT
    else:
        why, source = str(last_message), REASON_PERSON
    payload: dict[str, Any] = {"proposal": pointer}
    if len(why) <= MAX_REASON_CHARS:
        payload.update({REASON_FIELD: why, "reason_source": source})
    payload["changed"] = changed
    # CHANGED (2026-10-27, the card agent marks): the parts that the person
    # directed (schema_catalog.person_parts), as JSON pointers. A revision
    # with no mark has no such field.
    directed = directed_parts(new)
    if directed:
        payload[DIRECTED_FIELD] = directed
    if spent is not None:
        payload["cost"] = dict(spent)
    moment = parse_time(acceptance.get("accepted_at_utc"))
    return log.event(
        "revision_accepted", "code", payload, attempt_id=attempt_root.name,
        parent=log.card.name,
        at=utc_text(moment or datetime.now(timezone.utc)),
        event_id=stable_id(log.survey_id, log.variable, attempt_root.name,
                           "revision_accepted", hashlib.sha256(data).hexdigest()))


def directed_parts(proposal: Any) -> list[str]:
    """The JSON pointers of the parts of a proposal that the person
    directed (schema_catalog.person_parts), or []. Added (2026-10-27, the
    card agent marks)."""
    try:
        import schema_catalog  # noqa: PLC0415

        return list(schema_catalog.person_parts(dict(proposal)))
    except Exception:  # noqa: BLE001 - the event then names no part
        return []


# ---------------------------------------------------------------------------
# the approval of a reused card by code (2026-10-27, the card agent marks)
# ---------------------------------------------------------------------------


def code_approval_payload(record: Mapping[str, Any]) -> dict[str, Any] | None:
    """The payload of a code_approval event from the record of a code
    approval (reuse_cards.save_code_approval), or None for another record.

    Added (2026-10-27, the card agent marks). The compare-to-run build
    approves a reused variable by code at the end of the whole run, and the
    card log gave that approval the actor person, which was wrong. The
    payload holds approved_by "code", the reference survey, the gate fields
    (counts and the share), plan_entry_sha256 and the checker status. It
    holds no respondent value."""
    if not isinstance(record, Mapping) or record.get("approved_by") != "code":
        return None
    gate = record.get("gate") if isinstance(record.get("gate"), Mapping) else {}
    payload: dict[str, Any] = {
        "approved_by": "code",
        "reference": str(record.get("reference") or "unknown"),
        "gate": {key: gate.get(key) for key in GATE_FIELDS if key in gate},
        "plan_entry_sha256": str(record.get("plan_entry_sha256") or ""),
    }
    if _text(record.get("checker_status")):
        payload["checker_status"] = record["checker_status"]
    if _text(record.get("kept_from")):
        payload["kept_from"] = record["kept_from"]
    return payload


def code_approval_event(survey: Path | str, attempt: Path | str,
                        record: Mapping[str, Any], *,
                        section: str | None = None) -> dict[str, Any] | None:
    """The code_approval event of one attempt, or None. Its id is the stable
    id of the record file, so the rebuild gives the same id and a merge
    keeps one copy. Its time is the time of the record."""
    payload = code_approval_payload(record)
    attempt = Path(attempt)
    variable = str(record.get("variable") or attempt.parent.parent.name)
    if payload is None or not _VARIABLE.fullmatch(variable):
        return None
    path = attempt / CODE_APPROVAL_RECORD
    try:
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        sha = None
    moment = parse_time(record.get("decided_at_utc"))
    name = survey_id(survey)
    return make_event(
        event_id=stable_id(name, variable, attempt.name, "code_approval", sha),
        survey_id=name, run_id=run_id(),
        agent=_agent(variable, {"section": section} if section else None),
        variable=variable, event="code_approval", actor="code", payload=payload,
        attempt_id=attempt.name, parent_attempt_id=None,
        at=utc_text(moment or datetime.now(timezone.utc)))


def record_code_approval(survey: Path | str, attempt: Path | str,
                         record: Mapping[str, Any], *,
                         section: str | None = None) -> bool:
    """Write the code_approval event of one attempt to the live card log.
    True when the line is written. It never raises into a run."""
    try:
        event = code_approval_event(survey, attempt, record, section=section)
    except Exception:  # noqa: BLE001 - a failed write never stops a run
        return False
    return event is not None and append_event(survey, event)


# The revision_accepted events that wait for the result of their attempt:
# {attempt folder: (the survey, the event, the card attempt folder)}.
_HELD: dict[str, tuple[Path, dict[str, Any], Path]] = {}
_HELD_LOCK = threading.Lock()


def second_look_event(survey: Path | str, *, agent: str, variable: str,
                      attempt_id: str | None, parent_attempt_id: str | None,
                      triggers: Sequence[str], outcome: str, cause_kind: str | None,
                      requests: int, input_tokens: int, output_tokens: int,
                      logged_as: str) -> bool:
    """Write the live event second_look of one variable (Added 2026-10-28,
    second look). ``attempt_id`` is the new attempt of a changed card, or
    the fill's attempt; ``parent_attempt_id`` is the fill's attempt. The
    payload holds the triggers, the outcome, the kind of cause and the cost
    of the session, never a data value. A failed write gives False and never
    raises."""
    try:
        event = make_event(
            survey_id=survey_id(survey), run_id=run_id(), agent=str(agent),
            variable=str(variable), event="second_look", actor="model",
            attempt_id=attempt_id, parent_attempt_id=parent_attempt_id,
            payload={"triggers": [str(item) for item in triggers],
                     "outcome": str(outcome), "cause_kind": cause_kind,
                     "cost": cost(requests, input_tokens, output_tokens, logged_as)})
    except Exception:  # noqa: BLE001 - the run goes on with no event
        return False
    return append_event(survey, event)


# The words of the outcome of a second look in the history of a card.
_LOOK_WORDS = {"changed": "The second look changed the proposal",
               "kept": "The second look kept the proposal",
               "stopped": "The second look stopped with no change"}


def _held_key(attempt_root: Path | str) -> str:
    try:
        return str(Path(attempt_root).resolve())
    except OSError:
        return str(attempt_root)


def hold_revision(survey: Path | str, attempt_root: Path | str,
                  event: Mapping[str, Any], card_attempt: Path | str) -> None:
    """Keep revision_accepted until release_revision of its attempt."""
    with _HELD_LOCK:
        _HELD[_held_key(attempt_root)] = (Path(survey), dict(event),
                                          Path(card_attempt))


def release_revision(survey: Path | str, attempt_root: Path | str) -> bool | None:
    """Write the held revision_accepted of ``attempt_root`` with moved, the
    counts that change from the result of the card attempt to the result
    of the revision. None when nothing is held for the attempt, else the
    result of the append. moved is None when a result cannot be read (for
    example a failed execution). ``survey`` is the survey of the caller;
    the event goes to the survey of the talk."""
    del survey
    with _HELD_LOCK:
        held = _HELD.pop(_held_key(attempt_root), None)
    if held is None:
        return None
    target, event, card = held
    payload = dict(event.get("payload") or {})
    try:
        payload["moved"] = moved_counts(
            str(event.get("variable")), _read_object(card / "result.json"),
            _read_object(Path(attempt_root) / "result.json"),
            before_proposal=_read_object(card / "proposal.json"),
            after_proposal=_read_object(Path(attempt_root) / "proposal.json"))
    except Exception:  # noqa: BLE001 - the event goes on with no counts
        payload["moved"] = None
    return append_event(target, {**event, "payload": payload})


def flush_held() -> None:
    """Write each held revision_accepted with moved None. It runs when the
    process ends, so a run that stops before the execution still logs the
    revision."""
    with _HELD_LOCK:
        items = list(_HELD.values())
        _HELD.clear()
    for target, event, _card in items:
        payload = {**dict(event.get("payload") or {}), "moved": None}
        append_event(target, {**event, "payload": payload})


atexit.register(flush_held)


def _sort_key(event: Mapping[str, Any]) -> tuple:
    moment = parse_time(event.get("at")) or datetime.min.replace(
        tzinfo=timezone.utc)
    return (moment, _RANK.get(str(event.get("event")), len(_RANK)),
            str(event.get("variable") or ""), str(event.get("attempt_id") or ""),
            str(event.get("event_id") or ""))


def merge(rebuilt: Iterable[Mapping[str, Any]],
          live: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The rebuilt history and the live card log as one list, one event
    for each event_id, sorted by time. The live event wins when both have
    the same id, because it can hold more (for example the reason of an
    approval).

    CHANGED (2026-10-16, card log step 2): when both have the same id, the
    payload is the rebuilt payload with the keys of the live payload on
    top, so a live revision_accepted keeps the checks and the result of the
    rebuilt one. Before, the live event replaced the whole rebuilt event. A
    rebuilt change message (the human_review_feedback of a revision, with
    revision_attempt) is dropped when the live log has the same message of
    the same card, because the [s] talk logs each message as it is typed.
    """
    by_id: dict[str, dict[str, Any]] = {}
    for event in rebuilt:
        by_id[str(event.get("event_id"))] = dict(event)
    said: set[tuple[str, str, str]] = set()
    for event in live:
        key = str(event.get("event_id"))
        held = by_id.get(key)
        event = dict(event)
        if held is not None and isinstance(held.get("payload"), Mapping) \
                and isinstance(event.get("payload"), Mapping):
            event["payload"] = {**held["payload"], **event["payload"]}
        by_id[key] = event
        payload = event.get("payload")
        if event.get("event") == "person_message" and isinstance(payload, Mapping):
            said.add((str(event.get("variable")), str(event.get("attempt_id")),
                      str(payload.get("text"))))

    def covered(event: Mapping[str, Any]) -> bool:
        payload = event.get("payload")
        return (event.get("event") == "person_message"
                and event.get("run_id") == REBUILT_RUN
                and isinstance(payload, Mapping)
                and "revision_attempt" in payload
                and (str(event.get("variable")), str(event.get("attempt_id")),
                     str(payload.get("text"))) in said)

    return sorted((event for event in by_id.values() if not covered(event)),
                  key=_sort_key)


def read_events(path: Path | str, flags: list[str] | None = None) -> list[dict[str, Any]]:
    """The good events of one JSON Lines file. A line that cannot be read,
    or that fails the schema, is skipped, and the file gives one flag line
    with the count. A missing file gives []."""
    path = Path(path)
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        if flags is not None:
            flags.append(f"flag: {path.name} could not be read "
                         f"({type(error).__name__}); skipped.")
        return []
    events, bad = [], 0
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            bad += 1
            continue
        if validate(event):
            bad += 1
            continue
        events.append(event)
    if bad and flags is not None:
        flags.append(f"flag: {path.name} has {bad} line(s) that are not card "
                     "events; those lines are skipped.")
    return events


# ---------------------------------------------------------------------------
# the rebuild from the saved records
# ---------------------------------------------------------------------------


class _Reader:
    """Reads the records of one Work/harmonization folder. A file that
    cannot be read gives one flag line."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.flags: list[str] = []
        self._hashes: dict[Path, str] = {}

    def rel(self, path: Path) -> str:
        try:
            return path.relative_to(self.root).as_posix()
        except ValueError:
            return path.name

    def flag(self, path: Path, why: str) -> None:
        self.flags.append(f"flag: {self.rel(path)} {why}; skipped.")

    def json(self, path: Path) -> dict[str, Any] | None:
        """The JSON object of a record, or None for a missing or bad file."""
        if not path.is_file():
            return None
        try:
            data = path.read_bytes()
            value = json.loads(data.decode("utf-8"))
        except (OSError, UnicodeError, ValueError) as error:
            self.flag(path, f"could not be read ({type(error).__name__})")
            return None
        if not isinstance(value, dict):
            self.flag(path, "is not a JSON object")
            return None
        self._hashes[path] = hashlib.sha256(data).hexdigest()
        return value

    def sha(self, path: Path) -> str | None:
        if path in self._hashes:
            return self._hashes[path]
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as error:
            self.flag(path, f"could not be read ({type(error).__name__})")
            return None
        self._hashes[path] = digest
        return digest

    def pointer(self, path: Path) -> dict[str, str] | None:
        digest = self.sha(path) if path.is_file() else None
        return {"path": self.rel(path), "sha256": digest} if digest else None

    def when(self, path: Path, *values: Any) -> str:
        """The first good time of the values, or the time of the file."""
        for value in values:
            moment = parse_time(value)
            if moment is not None:
                return utc_text(moment)
        try:
            return utc_text(datetime.fromtimestamp(path.stat().st_mtime,
                                                   timezone.utc))
        except OSError:
            return utc_text(datetime.fromtimestamp(0, timezone.utc))


@dataclass
class _Attempt:
    variable: str
    id: str
    folder: Path
    task: dict[str, Any]
    proposal: dict[str, Any] | None
    records: dict[str, dict[str, Any]]


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _count(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) \
        and value >= 0 else 0


@lru_cache(maxsize=None)
def _agent_of(variable: str) -> str | None:
    try:
        import schema_catalog  # noqa: PLC0415

        return schema_catalog.agent_of(variable)
    except Exception:  # noqa: BLE001 - the agent is "unknown"
        return None


def _agent(variable: str, task: Mapping[str, Any] | None = None,
           parent: str | None = None) -> str:
    """The agent code of a variable, or of the parent of an automatic
    variable, or the section of the task, or "unknown"."""
    code = _agent_of(variable) or (_agent_of(parent) if parent else None)
    if not code and isinstance(task, Mapping):
        code = _text(task.get("section"))
    return code or UNKNOWN_AGENT


def _costs(root: Path, reader: _Reader) -> dict[str, dict[str, int]]:
    """{attempt id of the lines: the requests and the input and output
    tokens}, summed over every day file of the request log."""
    totals: dict[str, dict[str, int]] = {}
    folder = root / "request-log"
    if not folder.is_dir():
        return totals
    for path in sorted(folder.glob("*.jsonl")):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            reader.flag(path, f"could not be read ({type(error).__name__})")
            continue
        bad = 0
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                bad += 1
                continue
            if not isinstance(row, dict) or not _text(row.get("attempt_id")):
                bad += 1
                continue
            total = totals.setdefault(row["attempt_id"], {
                "requests": 0, "input_tokens": 0, "output_tokens": 0})
            total["requests"] += 1
            total["input_tokens"] += _count(row.get("input_tokens"))
            total["output_tokens"] += _count(row.get("output_tokens"))
        if bad:
            reader.flags.append(f"flag: {reader.rel(path)} has {bad} line(s) "
                                "that could not be read; those lines are "
                                "skipped.")
    return totals


def _source_ids(proposal: Mapping[str, Any]) -> list[str]:
    sources = proposal.get("sources")
    return [item["id"] for item in sources or []
            if isinstance(item, Mapping) and _text(item.get("id"))] \
        if isinstance(sources, list) else []


def _construction(proposal: Mapping[str, Any]) -> Mapping[str, Any] | None:
    value = proposal.get("construction")
    return value if isinstance(value, Mapping) else None


def _strategy(proposal: Mapping[str, Any]) -> str | None:
    construction = _construction(proposal)
    return _text(construction.get("strategy")) if construction else None


def _rows(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(
        isinstance(item, Mapping) for item in value)


def changed_parts(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]:
    """The names of the parts of ``new`` that differ from ``old``, never
    their values: "strategy", "source_ids" (or "sources" when only the
    source facts differ), "<list> row N" for a row of a list of objects in
    the construction (for example "mapping row 4"), the name of another
    construction key, and the name of another proposal key (for example
    "bindings" or "limitations")."""
    parts: list[str] = []

    def add(name: str) -> None:
        name = name[:80]
        if name not in parts:
            parts.append(name)

    if _strategy(old) != _strategy(new):
        add("strategy")
    if _source_ids(old) != _source_ids(new):
        add("source_ids")
    elif old.get("sources") != new.get("sources"):
        add("sources")
    before, after = _construction(old), _construction(new)
    if before is not None and after is not None:
        for key in sorted(set(before) | set(after), key=str):
            if key == "strategy" or before.get(key) == after.get(key):
                continue
            left, right = before.get(key), after.get(key)
            if _rows(left) or _rows(right):
                left = left if isinstance(left, list) else []
                right = right if isinstance(right, list) else []
                for index in range(max(len(left), len(right))):
                    if (index >= len(left) or index >= len(right)
                            or left[index] != right[index]):
                        add(f"{key} row {index + 1}")
            else:
                add(str(key))
    elif old.get("construction") != new.get("construction"):
        add("construction")
    for key in sorted(set(old) | set(new), key=str):
        if key in _SAME_KEYS or key in ("construction", "sources"):
            continue
        if old.get(key) != new.get(key):
            add(str(key))
    return parts


def _checks(checker: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The check results of checker.json: the status, the count of each
    finding status, and the checks that did not pass (name and status).
    The messages and metrics stay in the file."""
    if checker is None:
        return None
    report = checker.get("report")
    report = report if isinstance(report, Mapping) else {}
    flagged: list[dict[str, str]] = []
    for finding in report.get("findings") or []:
        if not isinstance(finding, Mapping):
            continue
        check, status = _text(finding.get("check")), _text(finding.get("status"))
        if check and status and status != "pass":
            item = {"check": check, "status": status}
            if item not in flagged:
                flagged.append(item)
    summary = report.get("summary")
    counts = {key: value for key, value in (summary or {}).items()
              if isinstance(key, str) and isinstance(value, int)
              and not isinstance(value, bool)} \
        if isinstance(summary, Mapping) else {}
    return {"status": _text(checker.get("status")), "counts": counts,
            "flagged": flagged}


def _load_attempts(folder: Path, variable: str,
                   reader: _Reader) -> dict[str, _Attempt]:
    attempts: dict[str, _Attempt] = {}
    if not folder.is_dir():
        return attempts
    for path in sorted(folder.iterdir(), key=lambda item: item.name):
        if not path.is_dir() or not _SAFE.fullmatch(path.name):
            continue
        task = reader.json(path / "task.json") or {}
        proposal = reader.json(path / "proposal.json")
        records = {name: record for name in _RECORDS
                   if (record := reader.json(path / name)) is not None}
        attempts[path.name] = _Attempt(variable, path.name, path, task,
                                       proposal, records)
    return attempts


def _parents(attempts: Mapping[str, _Attempt]) -> dict[str, tuple[str | None, str]]:
    """{attempt id: (the parent attempt id, the link)}. The link is the
    task key (conversation_of, revision_of or model_attempt), "retry" for
    the attempt that follows a retry.json, or "" for no parent."""
    found: dict[str, tuple[str | None, str]] = {}
    for attempt in attempts.values():
        task = attempt.task
        link: tuple[str | None, str] = (None, "")
        for key in ("conversation_of", "revision_of", "model_attempt"):
            value = _text(task.get(key))
            if value and _SAFE.fullmatch(value) and value != attempt.id:
                link = (value, key)
                break
        feedback = _text(task.get("human_review_feedback"))
        if link[0] is None and feedback:
            started = parse_time(task.get("started_at_utc"))
            best: tuple[datetime, str] | None = None
            for other in attempts.values():
                retry = other.records.get("retry.json")
                instructions = _text(retry.get("instructions")) if retry else None
                if other.id == attempt.id or not instructions \
                        or instructions not in feedback:
                    continue
                decided = parse_time(retry.get("decided_at_utc")) \
                    or datetime.min.replace(tzinfo=timezone.utc)
                if started is not None and decided > started:
                    continue
                if best is None or decided > best[0]:
                    best = (decided, other.id)
            if best is not None:
                link = (best[1], "retry")
        found[attempt.id] = link
    return found


class _Builder:
    """Makes the rebuilt events of one survey."""

    def __init__(self, survey: Path, root: Path) -> None:
        self.survey = survey_id(survey)
        self.root = root
        self.reader = _Reader(root)
        self.events: list[dict[str, Any]] = []
        self.costs = _costs(root, self.reader)

    def emit(self, event: str, actor: str, *, variable: str, agent: str,
             attempt_id: str | None, parent: str | None, at: str,
             source_sha256: str | None, payload: Mapping[str, Any],
             run_id: str = REBUILT_RUN) -> None:
        self.events.append(make_event(
            event_id=stable_id(self.survey, variable, attempt_id, event,
                               source_sha256),
            survey_id=self.survey, run_id=run_id, agent=agent,
            variable=variable, event=event, actor=actor, payload=payload,
            attempt_id=attempt_id, parent_attempt_id=parent, at=at))

    def cost(self, attempt: _Attempt) -> dict[str, Any] | None:
        """The cost of the attempt, from the lines of its own id or of its
        section batch (shared by the variables of the batch)."""
        for key in (attempt.id, _text(attempt.task.get("section_batch"))):
            if key and key in self.costs:
                return {**self.costs[key], "logged_as": key}
        return None

    def variables(self) -> None:
        folder = self.root / "variables"
        if not folder.is_dir():
            return
        for path in sorted(folder.iterdir(), key=lambda item: item.name):
            if not path.is_dir() or not _VARIABLE.fullmatch(path.name):
                continue
            attempts = _load_attempts(path / "attempts", path.name, self.reader)
            parents = _parents(attempts)
            for attempt in attempts.values():
                self.attempt(attempt, attempts, parents)
            self.automatic(path / "automatic", path.name)

    def attempt(self, attempt: _Attempt, attempts: Mapping[str, _Attempt],
                parents: Mapping[str, tuple[str | None, str]]) -> None:
        task, records, folder = attempt.task, attempt.records, attempt.folder
        variable = attempt.variable
        agent = _agent(variable, task)
        parent, link = parents[attempt.id]
        revision = parent is not None and link in _REVISION_LINKS
        common = {"variable": variable, "agent": agent}

        # The text that the person typed, kept in task.json of the attempt
        # that it made. A message of a card conversation belongs to the
        # card that the person talked to.
        feedback = _text(task.get("human_review_feedback"))
        if feedback and link != "retry":
            task_path = folder / "task.json"
            if link == "conversation_of":
                on, on_parent = parent, parents.get(parent, (None, ""))[0]
                payload = {"mode": "change", "text": feedback,
                           "revision_attempt": attempt.id}
            else:
                on, on_parent = attempt.id, parent
                payload = {"mode": "note", "text": feedback}
            # CHANGED (2026-10-27, the card agent): a note of more than
            # MESSAGE_PART characters gives one event for each part, as the
            # live log writes it. The first part keeps the id of before.
            parts = message_parts(feedback)
            sha = self.reader.sha(task_path)
            for number, part in enumerate(parts, start=1):
                held = {**payload, "text": part}
                if len(parts) > 1:
                    held.update(part=number, parts=len(parts))
                self.emit("person_message", "person", **common, attempt_id=on,
                          parent=on_parent,
                          at=self.reader.when(task_path, task.get("started_at_utc")),
                          source_sha256=(sha if number == 1 or sha is None
                                         else f"{sha}:part{number}"),
                          payload=held)

        # CHANGED (2026-11-04, the override question): the answer of the
        # person to the override question, from override.json of the attempt
        # that the yes made. It has the id of the live event.
        answer = records.get("override.json")
        if answer is not None and _text(answer.get("request_id")):
            path = folder / "override.json"
            self.events.append(make_event(
                event_id=override_event_id(answer.get("request_id")),
                survey_id=self.survey, run_id=REBUILT_RUN, agent=agent,
                variable=variable, event="override_answered", actor="person",
                payload=dict(answer), attempt_id=attempt.id, parent_attempt_id=parent,
                at=self.reader.when(path, answer.get("at"))))

        cost = self.cost(attempt)
        acceptance = records.get("acceptance.json")
        origin = _text(task.get("origin"))
        if acceptance is not None or (origin and attempt.proposal is not None):
            proposal_path = folder / "proposal.json"
            pointer = self.reader.pointer(proposal_path) \
                if attempt.proposal is not None else None
            if pointer is None:
                # An unreadable proposal.json has its flag line already.
                if not proposal_path.is_file():
                    self.reader.flag(proposal_path, "is missing, so the "
                                     "accepted proposal has no event")
            else:
                self.accepted(attempt, attempts, parent, revision, pointer, cost,
                              common)
                cost = None

        for name in ("failure.json", "local-failure.json"):
            record = records.get(name)
            if record is None:
                continue
            path = folder / name
            payload: dict[str, Any] = {}
            keys = (("status", "error_type", "reason", "stop", "interruption",
                     "gateway_status", "stopped_by") if name == "failure.json"
                    else ("status", "stage", "error_type", "error_code"))
            for key in keys:
                if _text(record.get(key)):
                    payload[key] = record[key]
            for key in ("proposal_saved", "looked_at"):
                if isinstance(record.get(key), bool):
                    payload[key] = record[key]
            payload["failure"] = self.reader.pointer(path)
            if cost is not None:
                payload["cost"], cost = cost, None
            actor = "person" if payload.get("stopped_by") == "person" else "code"
            self.emit("revision_refused" if revision else "proposal_refused",
                      actor, **common, attempt_id=attempt.id, parent=parent,
                      at=self.reader.when(path, record.get("failed_at_utc")),
                      source_sha256=self.reader.sha(path), payload=payload)

        self.decisions(attempt, parent, common)

    def accepted(self, attempt: _Attempt, attempts: Mapping[str, _Attempt],
                 parent: str | None, revision: bool, pointer: dict[str, str],
                 cost: dict[str, Any] | None, common: Mapping[str, str]) -> None:
        task, records, folder = attempt.task, attempt.records, attempt.folder
        proposal = attempt.proposal or {}
        construction = _construction(proposal) or {}
        mapping = construction.get("mapping")
        limitations = proposal.get("limitations")
        payload: dict[str, Any] = {
            "strategy": _strategy(proposal),
            "status": _text(proposal.get("status")),
            "source_ids": _source_ids(proposal),
            "mapping_rows": len(mapping) if isinstance(mapping, list) else 0,
            "limitations": len(limitations) if isinstance(limitations, list) else 0,
            "proposal": pointer,
            "checks": _checks(records.get("checker.json")),
        }
        result = self.reader.pointer(folder / "result.json")
        if result is not None:
            payload["result"] = result
        acceptance = records.get("acceptance.json")
        for key, value in (("session", task.get("agent")),
                           ("batch", task.get("section_batch")),
                           ("origin", task.get("origin") if acceptance is None
                            else None)):
            if _text(value):
                payload[key] = value
        if acceptance is not None and acceptance.get("last_request_notice") is True:
            payload["last_request_notice"] = True
        if revision:
            earlier = attempts.get(parent or "")
            if earlier is not None and earlier.proposal is not None:
                payload["changed"] = changed_parts(earlier.proposal, proposal)
        if cost is not None:
            payload["cost"] = cost
        if acceptance is not None:
            path = folder / "acceptance.json"
            at = self.reader.when(path, acceptance.get("accepted_at_utc"),
                                  task.get("started_at_utc"))
        else:
            path = folder / "proposal.json"
            at = self.reader.when(path, task.get("started_at_utc"))
        self.emit("revision_accepted" if revision else "proposal_accepted",
                  "code", **common, attempt_id=attempt.id, parent=parent, at=at,
                  source_sha256=self.reader.sha(path), payload=payload)

    def decisions(self, attempt: _Attempt, parent: str | None,
                  common: Mapping[str, str]) -> None:
        records, folder = attempt.records, attempt.folder
        checks = _checks(records.get("checker.json")) or {}
        # CHANGED (2026-10-26, set to missing): a missing.json gives the
        # event approved with set_to_missing and its reason, so the history
        # treats it as decided.
        for name, event, key in (("approval.json", "approved", "approval"),
                                 ("missing.json", "approved", "missing"),
                                 ("skip.json", "skipped", "skip"),
                                 ("retry.json", "retry_requested", "retry")):
            record = records.get(name)
            if record is None:
                continue
            path = folder / name
            at = self.reader.when(path, record.get("decided_at_utc"))
            sha = self.reader.sha(path)
            # CHANGED (2026-10-27, the card agent marks): an approval that
            # code saved for a reused card (its code-approval.json) gives the
            # event code_approval of the actor code. It gave an approved
            # event of the person, which was wrong.
            if key == "approval":
                code_path = folder / CODE_APPROVAL_RECORD
                code_record = self.reader.json(code_path) \
                    if code_path.is_file() else None
                code_payload = code_approval_payload(code_record or {})
                if code_payload is not None:
                    self.emit("code_approval", "code", **common,
                              attempt_id=attempt.id, parent=parent,
                              at=self.reader.when(code_path,
                                                  code_record.get("decided_at_utc")),
                              source_sha256=self.reader.sha(code_path),
                              payload=code_payload)
                    continue
            payload: dict[str, Any] = {key: self.reader.pointer(path)}
            if key == "missing":
                payload.update(set_to_missing=True, reason=MISSING_REASON)
            elif event == "approved":
                for field in ("checker_status", "approval_scope"):
                    if _text(record.get(field)):
                        payload[field] = record[field]
                acknowledged = record.get("review_acknowledged") is True
                payload["review_acknowledged"] = acknowledged
                payload["acknowledged"] = [
                    item["check"] for item in checks.get("flagged") or []
                    if item["status"] == "review"] if acknowledged else []
            if event == "retry_requested":
                payload["automatic_feedback"] = bool(
                    _text(record.get("automatic_feedback")))
                instructions = _text(record.get("instructions"))
                if instructions:
                    self.emit("person_message", "person", **common,
                              attempt_id=attempt.id, parent=parent, at=at,
                              source_sha256=sha,
                              payload={"mode": "retry", "text": instructions})
            self.emit(event, "person", **common, attempt_id=attempt.id,
                      parent=parent, at=at, source_sha256=sha, payload=payload)

    def automatic(self, folder: Path, variable: str) -> None:
        """The decisions of the cards of an automatic variable.

        CHANGED (2026-10-27, the review of an automatic card): also the
        decisions that a later decision replaced, in the subfolders
        replaced/<n> of a record folder (code_cards._replace). Each keeps
        its own time, so the history shows the old decision before the new
        one."""
        if not folder.is_dir():
            return
        for path in sorted(folder.iterdir(), key=lambda item: item.name):
            if not path.is_dir() or not _SAFE.fullmatch(path.name):
                continue
            derivation = self.reader.json(path / "derivation.json") or {}
            replaced = path / "replaced"
            places = [path] + ([item for item in sorted(
                replaced.iterdir(), key=lambda item: item.name)
                if item.is_dir() and _SAFE.fullmatch(item.name)]
                if replaced.is_dir() else [])
            for place in places:
                self.automatic_records(place, variable, path.name, derivation)

    def automatic_records(self, place: Path, variable: str, record_id: str,
                          derivation: Mapping[str, Any]) -> None:
        """The approved and skipped events of the decision records in one
        folder of an automatic card: the record folder or one of its
        replaced/<n> folders."""
        for name, event, key in (("approval.json", "approved", "approval"),
                                 ("missing.json", "approved", "missing"),
                                 ("skip.json", "skipped", "skip")):
            record = self.reader.json(place / name)
            if record is None:
                continue
            parent = _text(derivation.get("parent")) \
                or _text(record.get("parent")) or _text(record.get("waits_for"))
            payload: dict[str, Any] = {"card": "automatic",
                                       key: self.reader.pointer(place / name)}
            if parent:
                payload["parent_variable"] = parent
            if _text(record.get("waits_for")):
                payload["waits_for"] = record["waits_for"]
            if key == "missing":
                payload.update(set_to_missing=True, reason=MISSING_REASON)
            elif event == "approved":
                if _text(record.get("checker_status")):
                    payload["checker_status"] = record["checker_status"]
                payload["review_acknowledged"] = \
                    record.get("review_acknowledged") is True
            self.emit(event, "person", variable=variable,
                      agent=_agent(variable, parent=parent),
                      attempt_id=record_id, parent=None,
                      at=self.reader.when(place / name,
                                          record.get("decided_at_utc")),
                      source_sha256=self.reader.sha(place / name),
                      payload=payload)

    def exports(self) -> None:
        """One exported event for each variable of a card in each
        export.json: the included variables and the pending ones, but not
        the variables outside the active scope, which have no card."""
        folder = self.root / "full-test-run"
        if not folder.is_dir():
            return
        for path in sorted(folder.glob("*/*/export.json")):
            manifest = self.reader.json(path)
            if manifest is None:
                continue
            run = path.parent.parent.name
            match = _RUN_TIME.match(run)
            started = None
            if match:
                try:
                    started = utc_text(datetime.strptime(
                        match.group(1), "%Y%m%dT%H%M%S"))
                except ValueError:
                    started = None
            at = self.reader.when(path, started)
            sha = self.reader.sha(path)
            candidate_sha = _text(manifest.get("candidate_sha256"))
            do_file = {"name": _text(manifest.get("candidate")),
                       "sha256": candidate_sha if candidate_sha
                       and _SHA.fullmatch(candidate_sha) else None}
            records = {item["variable"]: item
                       for item in manifest.get("records") or []
                       if isinstance(item, Mapping) and _text(item.get("variable"))}
            included = [name for name in manifest.get("included") or []
                        if isinstance(name, str)]
            pending = manifest.get("pending")
            pending = pending if isinstance(pending, Mapping) else {}
            names = included + [name for name, reason in pending.items()
                                if isinstance(name, str) and reason != _NOT_A_CARD
                                and name not in included]
            for name in names:
                if not _VARIABLE.fullmatch(name):
                    continue
                attempt = re.split(r"[\\/]", str(
                    (records.get(name) or {}).get("attempt") or ""))[-1]
                reason = pending.get(name)
                payload = {
                    "included": name in included,
                    "pending": None if name in included else (
                        "skipped" if reason == "skipped"
                        else "set to missing" if reason == MISSING_REASON
                        else "unresolved"),
                    "status": _text(manifest.get("status")),
                    "do_file": do_file,
                    "export": self.reader.pointer(path),
                }
                self.emit("exported", "code", variable=name, agent=_agent(name),
                          attempt_id=attempt if _SAFE.fullmatch(attempt) else None,
                          parent=None, at=at, source_sha256=sha, payload=payload,
                          run_id=run if _SAFE.fullmatch(run) else REBUILT_RUN)


def rebuild(survey: Path | str) -> tuple[list[dict[str, Any]], list[str]]:
    """The rebuilt card events of a survey, sorted by time, and the flag
    lines. An event that fails the schema gives a flag line and is left
    out, so every event that comes back passes the schema."""
    survey = Path(survey).resolve()
    root = harmonization_root(survey)
    if not root.is_dir():
        raise CardLogError("The survey has no Work/harmonization folder.")
    builder = _Builder(survey, root)
    builder.variables()
    builder.exports()
    events = []
    for event in builder.events:
        problems = validate(event)
        if problems:
            builder.reader.flags.append(
                f"flag: a rebuilt {event['event']} event of {event['variable']} "
                f"does not match the card event schema ({problems[0]}); skipped.")
            continue
        events.append(event)
    return sorted(events, key=_sort_key), builder.reader.flags


def _write_lines(target: Path, events: Sequence[Mapping[str, Any]]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="\n", dir=target.parent,
        prefix=".card-log-", suffix=".tmp", delete=False)
    try:
        with handle:
            handle.writelines(_line(event) for event in events)
        file_retry.replace(handle.name, target)
    except BaseException:
        file_retry.remove(handle.name)
        raise


def export(survey: Path | str, out: Path | str | None = None, *,
           merge_live: bool = False) -> ExportResult:
    """Write the card history of a survey, one event per line and sorted
    by time, to ``out`` or to <Work>/harmonization/card-log-history.jsonl.
    ``merge_live`` adds the events of the live card log (merge). The file
    is written whole and then replaces the old file. The live card log is
    never the output, because it is only added to."""
    events, flags = rebuild(survey)
    live = log_path(survey)
    if merge_live:
        events = merge(events, read_events(live, flags))
    target = Path(out) if out else harmonization_root(survey) / HISTORY_NAME
    if target.resolve() == live.resolve():
        raise CardLogError("--out cannot be the live card log, which is only "
                           "added to.")
    _write_lines(target, events)
    return ExportResult(target, tuple(events), tuple(flags))


# ---------------------------------------------------------------------------
# the plain history of one card (Added 2026-10-16, card log step 2)
# ---------------------------------------------------------------------------

SHOW_WIDTH = 79
_INDENT = " " * 7


def _fold(first: str, text: str) -> list[str]:
    """The lines of one entry: ``first`` (the time, or the indent) before
    the first line, the indent before the others. Each line of the text
    keeps its own line, and a blank line stays."""
    lines: list[str] = []
    for line in str(text).splitlines() or [""]:
        lead = first if not lines else _INDENT
        if not line.strip():
            lines.append(lead.rstrip())
            continue
        lines += textwrap.wrap(line, SHOW_WIDTH, initial_indent=lead,
                               subsequent_indent=_INDENT,
                               break_long_words=True, break_on_hyphens=False)
    return lines


def _number(value: Any) -> str:
    return f"{_count(value):,}"


def _people(count: int) -> str:
    return f"{count:,} {'person' if count == 1 else 'people'}"


def _change_line(item: Any) -> str:
    """One "Changed:" line of an item of payload.changed."""
    if isinstance(item, str):
        return f"Changed: {item}."
    if not isinstance(item, Mapping) or not _text(item.get("part")):
        return "Changed: a part of the proposal."
    words = [str(item["part"])]
    if _text(item.get("source")):
        words.append(str(item["source"]))
    if _text(item.get("from")) and _text(item.get("to")):
        words.append(f"from {item['from']} to {item['to']}")
    return "Changed: " + ", ".join(words) + "."


def _moved_lines(moved: Any) -> list[str]:
    """The counts that moved: one sentence when one category gives N people
    to one other category, else one line with each count. The missing
    count alone (a result with no categories) gives the missing rows
    before and after, because the other values can change with it."""
    if not isinstance(moved, list):
        return []
    items = [item for item in moved if isinstance(item, Mapping)
             and _text(item.get("category"))]
    if not items:
        return ["No count changed."]
    if len(items) == 1 and items[0]["category"] == MISSING_TEXT:
        return [f"Missing rows: {_number(items[0].get('before'))} before, "
                f"{_number(items[0].get('after'))} after."]
    if len(items) == 2:
        down, up = sorted(items, key=lambda item: _count(item.get("after"))
                          - _count(item.get("before")))
        lost = _count(down.get("before")) - _count(down.get("after"))
        gained = _count(up.get("after")) - _count(up.get("before"))
        if lost > 0 and lost == gained:
            return [f"{_people(lost)} moved from {down['category']} to "
                    f"{up['category']}."]
    return ["Counts: " + "; ".join(
        f"{item['category']} {_number(item.get('before'))} to "
        f"{_number(item.get('after'))}" for item in items) + "."]


def _words(value: Any) -> str:
    return str(value).replace("_", " ") if _text(value) else ""


def _entry(event: Mapping[str, Any], *, rules: int | None = None) -> list[str] | None:
    """The plain words of one event: the first line, then the more lines
    (each one a separate entry under the indent). None for an event that
    the view leaves out (revision_submitted, card_shown).

    CHANGED (2026-11-04, the override question, text fixes): ``rules`` is
    the number of rules of the override question of an override_answered
    event (history_lines gives it), or None when it is not known."""
    kind = event.get("event")
    payload = event.get("payload")
    payload = payload if isinstance(payload, Mapping) else {}
    if kind in ("proposal_accepted", "proposal_submitted"):
        sources = [name for name in payload.get("source_ids") or []
                   if isinstance(name, str)]
        strategy = _words(payload.get("strategy")) or "a proposal"
        rows = _count(payload.get("mapping_rows"))
        who = "Code made" if _text(payload.get("origin")) else "The agent proposed"
        text = f"{who} {strategy}" + (f" of {', '.join(sources)}" if sources else "")
        if rows:
            text += f" with {rows} mapping row{'' if rows == 1 else 's'}"
        return [text + "."]
    if kind in ("proposal_refused", "revision_refused"):
        what = "proposal" if kind == "proposal_refused" else "revision"
        check = _text(payload.get("check")) or _text(payload.get("error_type")) \
            or _text(payload.get("status")) or "a check"
        lines = [f"The check refused the {what} ({check})."]
        message = _text(payload.get("message")) or _text(payload.get("reason"))
        if message:
            lines.append(message)
        return lines
    if kind == "person_message":
        lead = {"note": "Your note", "retry": "You asked for a retry"}.get(
            payload.get("mode"), "You said")
        # CHANGED (2026-10-27, the card agent): a part of a long message
        # names its number.
        part, parts = payload.get("part"), payload.get("parts")
        if isinstance(part, int) and isinstance(parts, int) and parts > 1:
            lead += f" (part {part} of {parts})"
        return [f"{lead}: {payload.get('text', '')}"]
    if kind == "agent_reply":
        text = _text(payload.get("text"))
        return [f"The agent replied: {text}" if text
                else "The agent replied with no text."]
    if kind == "change_requested":
        return ["The agent asked for a change session."]
    if kind == "override_asked":
        # Added (2026-11-04, the override question).
        # CHANGED (2026-11-04, the override question, text fixes): a
        # question with more than one rule names the count. It said "a
        # rule" for any count.
        texts = [_text(item.get("text")) for item in payload.get("blocks") or []
                 if isinstance(item, Mapping) and _text(item.get("text"))]
        what = "a rule" if len(texts) < 2 else f"{len(texts)} rules"
        return [f"Code asked you whether to override {what} of the GLD contract."] \
            + [f"Rule: {text}" for text in texts]
    if kind == "override_answered":
        count = len([item for item in payload.get("overridden") or []
                     if isinstance(item, Mapping)])
        if payload.get("answer") in ("yes", "directed"):
            return [f"You overrode {count} rule{'' if count == 1 else 's'}."]
        # CHANGED (2026-11-04, the override question, text fixes): a no or
        # no answer says "these rules" when the question had more than one
        # rule (``rules``, from the override_asked event of the same
        # request). It said "the rule" for any count.
        many = (rules or 1) > 1
        if payload.get("answer") == "none":
            return ["You gave no answer, so these rules stayed." if many
                    else "You gave no answer, so the rule stayed."]
        return ["You kept these rules." if many else "You kept the rule."]
    if kind == "revision_accepted":
        lines = ["The agent revised the proposal."]
        reason = _text(payload.get(REASON_FIELD))
        if reason:
            lead = "Reason for change" if payload.get("reason_source") != REASON_PERSON \
                else "Reason for change (your message)"
            lines.append(f"{lead}: {reason}")
        changed = payload.get("changed")
        if isinstance(changed, list):
            shown = [item for item in changed
                     if isinstance(item, str) or (isinstance(item, Mapping)
                                                  and _text(item.get("from")))]
            names = [str(item.get("part")) for item in changed
                     if isinstance(item, Mapping) and not _text(item.get("from"))
                     and _text(item.get("part"))]
            lines += [_change_line(item) for item in shown]
            if names:
                lines.append("Other changed parts: " + ", ".join(names) + ".")
        return lines + _moved_lines(payload.get("moved"))
    if kind == "approved" and payload.get("set_to_missing") is True:
        # CHANGED (2026-10-26, set to missing): the words of a missing.json.
        return ["You set it to missing."]
    if kind == "code_approval":
        # CHANGED (2026-10-27, the card agent marks): the approval by code.
        reference = _text(payload.get("reference"))
        return ["Code approved it at the end of the run"
                + (f", from the reference survey {reference}." if reference else ".")]
    if kind == "approved":
        lines = ["You approved it."]
        checks = [name for name in payload.get("acknowledged") or []
                  if isinstance(name, str)]
        if checks:
            lines.append("Checks with a review mark: " + ", ".join(checks) + ".")
        return lines
    if kind == "skipped":
        return ["You skipped it."]
    if kind == "reopened":
        return ["You opened it again."]
    if kind == "retry_requested":
        return ["You asked for a retry."]
    if kind == "result_changed":
        return ["The result changed."]
    if kind == "exported":
        do_file = payload.get("do_file")
        name = _text(do_file.get("name")) if isinstance(do_file, Mapping) else None
        if payload.get("included") is True:
            return ["The export included it" + (f" in {name}." if name else ".")]
        return [f"The export left it out ({_words(payload.get('pending')) or 'pending'})."]
    if kind == "resume_answer":
        return [f"You answered the resume question: {payload.get('answer')}."]
    if kind == "second_look":
        # CHANGED (2026-10-28, second look): the words of the event of a
        # second look.
        triggers = [_words(item) for item in payload.get("triggers") or []
                    if _text(item)]
        text = _LOOK_WORDS.get(str(payload.get("outcome")), "The second look ran")
        return [text + (f" ({', '.join(triggers)})." if triggers else ".")]
    return None


def total_cost(events: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """The requests and the tokens of the events, each request once.

    The replies of a talk hold the cost of each message, and the revision
    of the talk holds the cost of its whole session with the same
    logged_as. A section fill gives the same batch cost to each variable of
    the batch. So each logged_as counts once: the sum of its replies when
    it has replies, else the largest cost of its other events."""
    replies: dict[str, dict[str, int]] = {}
    others: dict[str, dict[str, int]] = {}
    for event in events:
        payload = event.get("payload")
        spent = payload.get("cost") if isinstance(payload, Mapping) else None
        if not isinstance(spent, Mapping):
            continue
        key = str(spent.get("logged_as"))
        numbers = {name: _count(spent.get(name))
                   for name in ("requests", "input_tokens", "output_tokens")}
        if event.get("event") == "agent_reply":
            total = replies.setdefault(key, dict.fromkeys(numbers, 0))
            for name, value in numbers.items():
                total[name] += value
        elif key not in others or numbers["requests"] > others[key]["requests"]:
            others[key] = numbers
    total = {"requests": 0, "input_tokens": 0, "output_tokens": 0}
    for key in {**others, **replies}:
        for name, value in (replies.get(key) or others[key]).items():
            total[name] += value
    return total


def _count_rules(payload: Mapping[str, Any]) -> int:
    """The number of rules of one override question (its blocks). Added
    (2026-11-04, the override question, text fixes)."""
    return len([item for item in payload.get("blocks") or [] if isinstance(item, Mapping)])


def history_lines(survey: Path | str, variable: str) -> tuple[list[str], list[str]]:
    """The plain history of the card of ``variable`` and the flag lines.

    It merges the rebuilt card history and the live card log, keeps the
    events of the variable in time order, and gives one entry for each
    event: the time (UTC), then the plain words. The date comes on its own
    line when it changes. The last line gives the total cost. It writes
    nothing and sends no model request."""
    survey = Path(survey).resolve()
    rebuilt, flags = rebuild(survey)
    events = [event for event in merge(rebuilt, read_events(log_path(survey), flags))
              if event.get("variable") == variable]
    lines = [f"{variable}, {survey_id(survey)} (times in UTC)", ""]
    if not events:
        return lines + ["No card event names this variable."], flags
    # CHANGED (2026-11-04, the override question, text fixes): the number of
    # rules of each override question, by its request id, for the words of
    # its answer (_entry).
    asked = {_text(event["payload"].get("request_id")): _count_rules(event["payload"])
             for event in events
             if event.get("event") == "override_asked"
             and isinstance(event.get("payload"), Mapping)}
    day = None
    for event in events:
        payload = event.get("payload")
        request = _text(payload.get("request_id")) if isinstance(payload, Mapping) else ""
        entry = _entry(event, rules=asked.get(request) if request else None)
        if entry is None:
            continue
        moment = parse_time(event.get("at"))
        if moment is not None and moment.date() != day:
            day = moment.date()
            lines.append(day.isoformat())
        stamp = (moment.strftime("%H:%M") if moment is not None else "--:--") + "  "
        lines += _fold(stamp, entry[0])
        for more in entry[1:]:
            lines += _fold(_INDENT, more)
    spent = total_cost(events)
    lines += ["", f"Cost: {_number(spent['requests'])} request"
              f"{'' if spent['requests'] == 1 else 's'}, "
              f"{_number(spent['input_tokens'])} input tokens and "
              f"{_number(spent['output_tokens'])} output tokens."]
    return lines, flags


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="card_log.py",
        description=("Rebuild the card events of one survey from its saved "
                     "records. Free: no model request."))
    parser.add_argument("survey", help="the survey folder")
    parser.add_argument("--out", help=("the output file (default: "
                                       "<Work>/harmonization/" + HISTORY_NAME + ")"))
    parser.add_argument("--merge", action="store_true",
                        help="add the events of the live card log (" + LOG_NAME + ")")
    # CHANGED (2026-10-16, card log step 2): the plain history of one card.
    parser.add_argument("--show", metavar="VARIABLE",
                        help=("print the history of the card of VARIABLE in "
                              "plain words; it writes no file"))
    args = parser.parse_args(argv)
    survey = Path(args.survey)
    if not survey.is_dir():
        print("card_log: the survey folder does not exist.", file=sys.stderr)
        return 2
    if args.show is not None:
        if not _VARIABLE.fullmatch(args.show):
            print("card_log: --show needs a variable name, for example empstat.",
                  file=sys.stderr)
            return 2
        try:
            lines, flags = history_lines(survey, args.show)
        except (CardLogError, OSError) as error:
            print(f"card_log: {error}", file=sys.stderr)
            return 1
        for line in [*lines, *([""] + flags if flags else [])]:
            print(line)
        return 0
    try:
        result = export(survey, args.out, merge_live=args.merge)
    except (CardLogError, OSError) as error:
        print(f"card_log: {error}", file=sys.stderr)
        return 1
    for line in result.flags:
        print(line)
    count = len(result.events)
    print(f"Wrote {count} card event{'' if count == 1 else 's'} to {result.path}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
