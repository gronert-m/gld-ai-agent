"""Read the questionnaire once for the labor-status agent.

CHANGED (2026-09-29, questionnaire read): the first step of the labor-status
run is a short model session that reads the full questionnaire files and
submits one extract: the questionnaire items that the labor-status agent
needs, and the printed universe filter of the labor module. Code validates
the extract and saves it once per payload revision. The labor-status session
and its revision then get the extract as text and not the full PDFs.

The extract uses the question shape of the lstatus output schema, so there is
no second format. The saved file holds the extract and the payload revision
only. The payload revision already covers every questionnaire file.
"""
from __future__ import annotations

import copy
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import readiness_chat  # noqa: E402
import section_session  # noqa: E402
from section_session import SectionSessionError  # noqa: E402

VARIABLE = "lstatus"
AGENT_NAME = "lstatus-questionnaire-reader"
PROMPT = HERE / "prompts" / "lstatus-questionnaire-reader.md"
TOOL_NAME = "submit_questionnaire_extract"
MAX_READ_REQUESTS = 3
FOLDER = "questionnaire-extracts"
MAX_LOCATIONS = 40


class SavedExtractError(SectionSessionError):
    """A saved extract exists for this payload revision, but it is not valid."""


def extract_schema(output_schema: Mapping[str, Any]) -> dict[str, Any]:
    """The object-root schema of one extract, from the output schema.

    A question keeps the output-schema shape without ``applies_if`` and
    ``evidence_refs``, which describe the data, and adds ``text_original``.
    """
    try:
        question = copy.deepcopy(dict(output_schema["$defs"]["question"]))
        properties = question["properties"]
        option = properties["options"]["items"]
    except (KeyError, TypeError) as error:
        raise SectionSessionError(
            "The output schema has no question shape for the extract"
        ) from error
    for name in ("applies_if", "evidence_refs"):
        properties.pop(name, None)
    original = {"type": ["string", "null"], "description": (
        "The text as printed when it is not in English. Null when the "
        "questionnaire prints it in English.")}
    properties["text_original"] = dict(original)
    properties["universe"] = {"type": ["string", "null"], "description": (
        "Who is asked this question, in questionnaire terms (the printed "
        "'asked if' rule)."), }
    properties["routing"] = {"type": ["string", "null"], "description": (
        "The printed skip instruction of the question or its options.")}
    properties["reference_period"] = {"type": ["string", "null"], "description": (
        "The recall period printed in the question.")}
    question["required"] = [name for name in question.get("required", [])
                            if name in properties] + ["text_original"]
    option["properties"]["text_original"] = dict(original)
    option["required"] = [*option.get("required", []), "text_original"]
    if "$ref" in json.dumps(question):
        raise SectionSessionError("The extract question shape has a reference")
    universe = {
        "type": "object",
        "description": (
            "The universe filter printed for the labor module, for example "
            "an age filter, with its page."),
        "properties": {
            "document_id": {"type": "string", "minLength": 1},
            "page": {"type": "integer", "minimum": 1},
            "text_original": dict(original),
            "text_en": {"type": "string", "minLength": 1},
        },
        "required": ["document_id", "page", "text_original", "text_en"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "questions": {"type": "array", "items": question, "minItems": 0},
            "labor_universe": {"oneOf": [universe, {"type": "null"}]},
        },
        "required": ["questions", "labor_universe"],
        "additionalProperties": False,
    }


def _schema_names(schema: Any) -> set[str]:
    """Every property name of the schema, for value-free error locations."""
    names: set[str] = set()
    if isinstance(schema, Mapping):
        for key, value in schema.items():
            if key == "properties" and isinstance(value, Mapping):
                names.update(str(name) for name in value)
            names |= _schema_names(value)
    elif isinstance(schema, list):
        for item in schema:
            names |= _schema_names(item)
    return names


def _location(parts: Sequence[Any], names: set[str]) -> str:
    safe: list[str] = []
    for part in parts:
        if isinstance(part, int) and not isinstance(part, bool) and part >= 0:
            safe.append(str(part))
        elif isinstance(part, str) and part in names:
            safe.append(part)
        else:
            break
    return "/" + "/".join(safe)


def validate_extract(
    extract: Any,
    schema: Mapping[str, Any],
    page_counts: Mapping[str, int],
) -> list[str]:
    """The value-free error locations of one extract. Empty means valid.

    A location names schema properties and array indexes only, with the
    schema keyword that failed. It never holds a submitted value.
    """
    from jsonschema import Draft7Validator  # noqa: PLC0415

    names = _schema_names(schema)
    found: list[str] = []
    for error in Draft7Validator(schema).iter_errors(extract):
        text = f"{_location(list(error.absolute_path), names)} ({error.validator})"
        if text not in found:
            found.append(text)
    if found:
        return found[:MAX_LOCATIONS]
    seen: set[str] = set()

    def place(prefix: str, item: Mapping[str, Any]) -> None:
        document_id = item.get("document_id")
        if document_id not in page_counts:
            found.append(f"{prefix}/document_id (unknown document id)")
        elif item.get("page", 0) > page_counts[document_id]:
            found.append(f"{prefix}/page (page outside 1-{page_counts[document_id]})")

    for index, question in enumerate(extract["questions"]):
        if question["id"] in seen:
            found.append(f"/questions/{index}/id (repeated id)")
        seen.add(question["id"])
        place(f"/questions/{index}", question)
    if extract["labor_universe"] is not None:
        place("/labor_universe", extract["labor_universe"])
    return found[:MAX_LOCATIONS]


def page_texts(extract: Mapping[str, Any] | None, document_id: str,
               page: int) -> list[str]:
    """The extract texts of one page: question and option texts, original
    and English, and the printed labor universe filter."""
    if not isinstance(extract, Mapping):
        return []
    texts: list[str] = []
    items = [item for item in extract.get("questions") or []
             if isinstance(item, Mapping)]
    universe = extract.get("labor_universe")
    if isinstance(universe, Mapping):
        items.append(universe)
    for item in items:
        if item.get("document_id") != document_id or item.get("page") != page:
            continue
        texts += [item.get("text_original"), item.get("text_en")]
        for option in item.get("options") or []:
            if isinstance(option, Mapping):
                texts += [option.get("text_original"), option.get("text_en")]
    return [text for text in texts if isinstance(text, str) and text.strip()]


def tool_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "name": TOOL_NAME,
        "description": (
            "Submit the questionnaire extract for the labor-status agent. The "
            "runtime checks the document ids, the pages and the required fields."
        ),
        "input_schema": dict(schema),
    }


class QuestionnaireReadSession:
    """One short model session that returns one validated extract.

    The full questionnaire PDFs are attached once. A listed file that is not
    a PDF is read with read_questionnaire_file. There is no search tool and
    no page tool, because the PDFs are attached whole. A bad extract gets a
    repair reply, and the model sends the full extract again under the
    MAX_REPAIRS rule of the variable sessions.
    """

    def __init__(
        self,
        *,
        shared_payload: Mapping[str, Any],
        task_payload: Mapping[str, Any],
        questionnaire_paths: Mapping[str, Path | str],
        request_log_path: Path | str,
        output_root: Path | str,
        attempt_id: str,
        runner_factory: Callable[..., Any] | None = None,
        status: Callable[..., None] | None = None,
    ) -> None:
        self.status = status
        self.provider = section_session.QuestionnaireToolProvider(
            shared_payload, questionnaire_paths)
        self.page_counts = section_session.questionnaire_page_counts(
            shared_payload)
        output = task_payload.get("output")
        output_schema = output.get("schema") if isinstance(output, Mapping) else None
        if not isinstance(output_schema, Mapping):
            raise SectionSessionError("The variable task has no exact output schema")
        self.schema = extract_schema(output_schema)
        self.tools = [
            *([section_session._file_tool_schema(self.provider.file_ids)]
              if self.provider.file_ids else []),
            tool_schema(self.schema),
        ]
        readiness_chat.assert_no_gated_tools(self.tools)
        survey = shared_payload.get("survey")
        survey_id = survey.get("id") if isinstance(survey, Mapping) else None
        self.request_logger = section_session.ValueFreeRequestLog(
            request_log_path, agent=AGENT_NAME,
            section=str(shared_payload.get("section")), variable=VARIABLE,
            attempt_id=attempt_id, output_root=output_root,
        )
        self.extract: dict[str, Any] | None = None
        self.submissions = 0
        self._error_counts: list[int] = []
        self.last_check_message: str | None = None
        self.observed_requests = 0
        self.consecutive_no_progress = 0
        self._progress = False
        self._stalled = False
        self._file_reads: set[str] = set()
        self.request_audit_failed = False
        build = runner_factory or readiness_chat.build_runner
        self.runner = build(
            "company", PROMPT.read_text(encoding="utf-8"), self.tools,
            self.dispatch, observer=self._observe_request,
        )
        section_session.set_prompt_cache_key(
            self.runner, section_session.prompt_cache_key(survey_id, VARIABLE))
        configure_limits = getattr(self.runner, "configure_limits", None)
        if not callable(configure_limits):
            raise SectionSessionError(
                "The model runner does not expose the required request limit.")
        configure_limits(max_requests=MAX_READ_REQUESTS,
                         should_stop=self.should_stop)
        self._queue_questionnaires()
        contract = task_payload.get("contract")
        documents = [
            {"document_id": str(item.get("id")),
             "file": Path(str(item.get("ref"))).name,
             **({"pages": item["pages"]} if "pages" in item else {})}
            for item in [*self.provider.manifest, *self.provider.file_manifest]
        ]
        self._initial_text = section_session._canonical_json({
            "message_type": "questionnaire_read_task",
            "agent": AGENT_NAME,
            "variable": VARIABLE,
            "survey_id": survey_id,
            "contract": (contract.get("knowledge")
                         if isinstance(contract, Mapping) else None),
            "questionnaires": documents,
        })

    def _queue_questionnaires(self) -> None:
        attachments = self.provider.full_attachments()
        if attachments:
            self.runner.queue_documents(attachments)

    def _tell(self, **fields: Any) -> None:
        if self.status is None:
            return
        try:
            self.status(**fields)
        except Exception:  # noqa: BLE001 - the live line is only a display
            pass

    def _submit_allowed(self) -> bool:
        """The submission, the first repair, or a second repair that follows
        a repair with fewer errors."""
        if self.extract is not None:
            return False
        if self.submissions < 2:
            return True
        return (self.submissions - 1 < section_session.MAX_REPAIRS
                and len(self._error_counts) >= 2
                and self._error_counts[-1] < self._error_counts[-2])

    def should_stop(self) -> bool:
        return (self.extract is not None
                or (self.submissions > 0 and not self._submit_allowed())
                or self.request_audit_failed
                or self.consecutive_no_progress
                >= section_session.MAX_CONSECUTIVE_NO_PROGRESS
                or self.observed_requests >= MAX_READ_REQUESTS)

    def _observe_request(self, record: Mapping[str, Any]) -> None:
        """Log one value-free record and update the no-progress count."""
        self.observed_requests += 1
        cached = record.get("cached_tokens")
        extra = ({"cached": cached} if isinstance(cached, int)
                 and not isinstance(cached, bool) and cached > 0 else {})
        self._tell(tokens=sum(value for value in (
            record.get("input_tokens"), record.get("output_tokens"))
            if isinstance(value, int) and not isinstance(value, bool)), **extra)
        outcomes = record.get("outcomes")
        if (record.get("status") == "error"
                or (isinstance(outcomes, Sequence)
                    and not isinstance(outcomes, (str, bytes))
                    and any(item in {"failed", "malformed", "cut_off"}
                            for item in outcomes))
                or (record.get("status") == "incomplete" and not outcomes)):
            self._stalled = True
        if self._progress:
            self.consecutive_no_progress = 0
        elif self._stalled:
            self.consecutive_no_progress += 1
        self._progress = self._stalled = False
        try:
            self.request_logger(record)
        except Exception:
            self.request_audit_failed = True
            raise

    def dispatch(self, name: str, arguments: Mapping[str, Any]) -> Any:
        if self.should_stop():
            return section_session._canonical_json({
                "status": "stopped",
                "reason": "The read has ended; no further tool call was executed.",
            })
        if name == section_session.FILE_TOOL and self.provider.handles(name):
            self._tell(action="reading a questionnaire file")
            result = self.provider.dispatch(name, arguments)
            document_id = str(arguments.get("document_id", ""))
            if document_id in self._file_reads:
                self._stalled = True
            else:
                self._file_reads.add(document_id)
                self._progress = True
            return result
        if name == TOOL_NAME:
            return self._submit(arguments)
        raise SectionSessionError("Unknown questionnaire read tool")

    def _submit(self, arguments: Mapping[str, Any]) -> str:
        if not self._submit_allowed():
            self._stalled = True
            return section_session._canonical_json({
                "status": "refused",
                "reason": "No extract submission is left.",
            })
        self.submissions += 1
        self._tell(action="checking the questionnaire extract")
        errors = validate_extract(arguments, self.schema, self.page_counts)
        if not errors:
            self.extract = copy.deepcopy(dict(arguments))
            self._progress = True
            return section_session._canonical_json({"status": "accepted"})
        self._error_counts.append(len(errors))
        self.last_check_message = (
            f"{len(errors)} error{'' if len(errors) == 1 else 's'} at "
            + ", ".join(errors[:5]))
        self._tell(action=f"repairing {len(errors):,} "
                          f"error{'' if len(errors) == 1 else 's'}")
        if self._submit_allowed():
            self._progress = True
            return section_session._canonical_json({
                "status": "repair_required",
                "detail": ("Send the complete corrected extract again with "
                           f"{TOOL_NAME}."),
                "error_count": len(errors),
                "locations": errors,
            })
        self._stalled = True
        return section_session._canonical_json({
            "status": "repair_failed",
            "reason": "The allowed extract repairs did not pass the check.",
            "locations": errors,
        })

    def _rehydrate(self) -> str:
        if self.extract is not None:
            return ("A valid questionnaire extract is already accepted. Do not "
                    "call any tool again; end this turn now.")
        self._queue_questionnaires()
        return self._initial_text

    def run(self) -> dict[str, Any]:
        self.runner.run_turn(self._initial_text, retry_text=self._rehydrate)
        try:
            requests = int(dict(self.runner.usage()).get("requests", 0))
        except (TypeError, ValueError):
            requests = -1
        if requests > MAX_READ_REQUESTS:
            raise SectionSessionError(
                "The questionnaire read exceeded its three-request limit.")
        if (self.request_audit_failed or requests < 1
                or self.request_logger.records != requests):
            raise SectionSessionError(
                "The value-free request audit of the questionnaire read is "
                "incomplete.")
        if self.extract is None:
            reason = (f" The last check found {self.last_check_message}."
                      if self.last_check_message else "")
            raise SectionSessionError(
                "The questionnaire read gave no valid extract." + reason)
        return copy.deepcopy(self.extract)


def _harmonization_root(survey: Path) -> Path:
    import plan_choices  # noqa: PLC0415

    return Path(plan_choices.plan_file(survey)).parent.absolute()


def extract_path(harmonization_root: Path, revision: str) -> Path:
    """The saved extract of one payload revision."""
    if not re.fullmatch(r"[0-9a-f]{64}", str(revision)):
        raise SectionSessionError("The trusted payload revision is invalid")
    return (harmonization_root / "variables" / VARIABLE / FOLDER
            / f"{revision}.json")


def _payload_records(payload: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    shared = section_session._load_json(Path(payload.shared_path))
    task = section_session._load_json(Path(payload.task_paths[VARIABLE]))
    if not isinstance(shared, dict) or not isinstance(task, dict):
        raise SectionSessionError("A persisted payload artifact is malformed")
    return shared, task


def saved_extract(
    survey: Path | str,
    payload: Any,
    shared: Mapping[str, Any],
    task: Mapping[str, Any],
) -> dict[str, Any] | None:
    """The saved extract of this payload revision, or None when none exists.

    A saved file that does not validate raises SavedExtractError, so a run
    never spends a second read without the person knowing.
    """
    root = _harmonization_root(Path(survey).resolve())
    path = extract_path(root, payload.revision)
    section_session._assert_confined_output(path, root)
    if not path.exists():
        return None
    relative = path.relative_to(root).as_posix()
    problem = SavedExtractError(
        f"The saved questionnaire extract is not valid: Work/harmonization/"
        f"{relative}. Delete it to read the questionnaire again.")
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise problem from None
    output = task.get("output")
    output_schema = output.get("schema") if isinstance(output, Mapping) else None
    if (not isinstance(record, Mapping)
            or record.get("variable") != VARIABLE
            or record.get("payload_revision") != payload.revision
            or not isinstance(output_schema, Mapping)):
        raise problem
    extract = record.get("extract")
    if validate_extract(extract, extract_schema(output_schema),
                        section_session.questionnaire_page_counts(shared)):
        raise problem
    return dict(extract)


def read_or_load(
    survey: Path | str,
    payload: Any,
    *,
    runner_factory: Callable[..., Any] | None = None,
    status: Callable[..., None] | None = None,
    before_read: Callable[[], None] | None = None,
) -> dict[str, Any] | None:
    """Return the extract of this payload revision, reading it once.

    None means the payload lists no questionnaire. A saved extract is reused
    without a model request. ``before_read`` runs just before a model read.
    """
    survey = Path(survey).resolve()
    shared, task = _payload_records(payload)
    holder = shared.get("questionnaires")
    if not isinstance(holder, Mapping) or not (holder.get("documents")
                                               or holder.get("files")):
        return None
    saved = saved_extract(survey, payload, shared, task)
    if saved is not None:
        return saved
    root = _harmonization_root(survey)
    path = extract_path(root, payload.revision)
    log_path = root / "request-log" / (
        datetime.now(timezone.utc).date().isoformat() + ".jsonl")
    section_session._assert_confined_output(path, root)
    section_session._assert_confined_output(log_path, root)
    if before_read is not None:
        before_read()
    session = QuestionnaireReadSession(
        shared_payload=shared,
        task_payload=task,
        questionnaire_paths=section_session.resolve_questionnaire_paths(
            survey, shared),
        request_log_path=log_path,
        output_root=root,
        attempt_id=f"questionnaire-read-{payload.revision[:12]}",
        runner_factory=runner_factory,
        status=status,
    )
    extract = session.run()
    section_session._atomic_json(path, {
        "schema_version": "1.0",
        "variable": VARIABLE,
        "agent": AGENT_NAME,
        "payload_revision": payload.revision,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "extract": extract,
    }, root=root)
    return extract
