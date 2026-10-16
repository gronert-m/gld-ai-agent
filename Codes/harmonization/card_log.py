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
    automatic/<id>/               approved and skipped of an automatic card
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
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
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
    "revision_submitted", "revision_refused", "revision_accepted",
    "approved", "skipped", "reopened", "retry_requested",
    "result_changed", "exported",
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
_RECORDS = ("acceptance.json", "failure.json", "local-failure.json",
            "checker.json", "approval.json", "skip.json", "retry.json")
# The export.json reason of a variable that is not a card.
_NOT_A_CARD = "outside active scope"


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
    approval)."""
    by_id: dict[str, dict[str, Any]] = {}
    for event in rebuilt:
        by_id[str(event.get("event_id"))] = dict(event)
    for event in live:
        by_id[str(event.get("event_id"))] = dict(event)
    return sorted(by_id.values(), key=_sort_key)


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
            self.emit("person_message", "person", **common, attempt_id=on,
                      parent=on_parent,
                      at=self.reader.when(task_path, task.get("started_at_utc")),
                      source_sha256=self.reader.sha(task_path), payload=payload)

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
        for name, event, key in (("approval.json", "approved", "approval"),
                                 ("skip.json", "skipped", "skip"),
                                 ("retry.json", "retry_requested", "retry")):
            record = records.get(name)
            if record is None:
                continue
            path = folder / name
            at = self.reader.when(path, record.get("decided_at_utc"))
            sha = self.reader.sha(path)
            payload: dict[str, Any] = {key: self.reader.pointer(path)}
            if event == "approved":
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
        """The decisions of the cards of an automatic variable."""
        if not folder.is_dir():
            return
        for path in sorted(folder.iterdir(), key=lambda item: item.name):
            if not path.is_dir() or not _SAFE.fullmatch(path.name):
                continue
            derivation = self.reader.json(path / "derivation.json") or {}
            for name, event, key in (("approval.json", "approved", "approval"),
                                     ("skip.json", "skipped", "skip")):
                record = self.reader.json(path / name)
                if record is None:
                    continue
                parent = _text(derivation.get("parent")) \
                    or _text(record.get("parent")) or _text(record.get("waits_for"))
                payload: dict[str, Any] = {"card": "automatic",
                                           key: self.reader.pointer(path / name)}
                if parent:
                    payload["parent_variable"] = parent
                if _text(record.get("waits_for")):
                    payload["waits_for"] = record["waits_for"]
                if event == "approved":
                    if _text(record.get("checker_status")):
                        payload["checker_status"] = record["checker_status"]
                    payload["review_acknowledged"] = \
                        record.get("review_acknowledged") is True
                self.emit(event, "person", variable=variable,
                          agent=_agent(variable, parent=parent),
                          attempt_id=path.name, parent=None,
                          at=self.reader.when(path / name,
                                              record.get("decided_at_utc")),
                          source_sha256=self.reader.sha(path / name),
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
                        "skipped" if reason == "skipped" else "unresolved"),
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
    args = parser.parse_args(argv)
    survey = Path(args.survey)
    if not survey.is_dir():
        print("card_log: the survey folder does not exist.", file=sys.stderr)
        return 2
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
