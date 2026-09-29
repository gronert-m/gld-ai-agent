"""Run evidence-bound questionnaire label proposal sessions.

This is the billable model boundary for label completion.  It sends only
aggregate raw-profile records, attaches the survey's verified questionnaire
PDFs, and accepts a proposal only after :mod:`questionnaire_labels` validates
every source, page, typed code, and input revision.  The resulting JSON remains
a proposal until the separate human review queue writes accepted labels into
the workbook.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import uuid
from typing import Any, Callable, Iterable, Mapping, Sequence


HERE = Path(__file__).resolve().parent
CODES = HERE.parent
HARMONIZATION = CODES / "harmonization"
READINESS = CODES / "readiness"
for _folder in (HARMONIZATION, READINESS):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import payload_builder  # noqa: E402
import questionnaire_labels  # noqa: E402
import readiness_chat  # noqa: E402
import reviewed_labels  # noqa: E402
import section_session  # noqa: E402


AGENT_NAME = "questionnaire-label-specialist"
TOOL_NAME = "submit_questionnaire_label_batch"
ARTIFACT_NAME = "questionnaire-label-proposals.json"
MAX_VARIABLES_PER_BATCH = 20
PROMPT = HERE / "prompts" / "questionnaire-label-specialist.md"


class QuestionnaireLabelSessionError(RuntimeError):
    """A label proposal session could not publish a current valid artifact."""


class NoQuestionnaireAvailable(QuestionnaireLabelSessionError):
    """The survey has no usable questionnaire PDF; callers may use fallback."""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    )


def _submit_schema() -> dict[str, Any]:
    """The model submits answers; revision and conflicts remain local."""
    with questionnaire_labels.SCHEMA_PATH.open(encoding="utf-8") as handle:
        schema = json.load(handle)
    return {
        "name": TOOL_NAME,
        "description": (
            "Submit one evidence-backed label answer or one unresolved answer "
            "for every assigned raw source identity."
        ),
        "input_schema": {
            "type": "object",
            "required": ["proposals", "unresolved"],
            "properties": {
                "proposals": {
                    "type": "array",
                    "items": {"$ref": "#/$defs/proposal"},
                },
                "unresolved": {
                    "type": "array",
                    "items": {"$ref": "#/$defs/unresolved"},
                },
            },
            "additionalProperties": False,
            "$defs": deepcopy(schema["$defs"]),
        },
    }


def _answered_keys(document: Mapping[str, Any]) -> set[tuple[str, str]]:
    keys = {
        (item["source_dataset"], item["source_variable"])
        for field in ("proposals", "unresolved")
        for item in document.get(field) or []
    }
    keys.update(
        (item["source_dataset"], item["source_variable"])
        for item in document.get("conflicts") or []
    )
    return keys


def _proposal_candidates(value: Any) -> list[Mapping[str, Any]]:
    """Proposal-shaped answers, including candidates inside conflicts."""
    if isinstance(value, Mapping) and "question" in value:
        return [value]
    if isinstance(value, Mapping):
        proposals = [item for item in value.get("proposals") or []
                     if isinstance(item, Mapping)]
        for conflict in value.get("conflicts") or []:
            if not isinstance(conflict, Mapping):
                continue
            proposals.extend(
                item for item in conflict.get("candidates") or []
                if isinstance(item, Mapping) and "question" in item
            )
        return proposals
    if isinstance(value, Iterable) and not isinstance(value, (str, bytes)):
        return [item for item in value
                if isinstance(item, Mapping) and "question" in item]
    return []


def _questionnaire_page_texts(
        provider: section_session.QuestionnaireToolProvider,
        value: Any,
) -> dict[str, dict[int, str | None]]:
    """Exact local page text for every page cited by proposal claims."""
    references: set[tuple[str, int]] = set()
    for proposal in _proposal_candidates(value):
        question = proposal.get("question") or {}
        document_id, page = question.get("document_id"), question.get("page")
        if isinstance(document_id, str) and isinstance(page, int) \
                and not isinstance(page, bool):
            references.add((document_id, page))
        for mapping in proposal.get("category_mappings") or []:
            evidence = mapping.get("mapping_evidence") or {}
            document_id, page = evidence.get("document_id"), evidence.get("page")
            if isinstance(document_id, str) and isinstance(page, int) \
                    and not isinstance(page, bool):
                references.add((document_id, page))
    result: dict[str, dict[int, str | None]] = {}
    for document_id, page in sorted(references):
        result.setdefault(document_id, {})[page] = provider.library.page_text(
            document_id, page
        )
    return result


def _partitioned(items: Sequence[dict[str, Any]], size: int) \
        -> Iterable[list[dict[str, Any]]]:
    if isinstance(size, bool) or not isinstance(size, int) or size < 1:
        raise ValueError("batch size must be a positive integer")
    for start in range(0, len(items), size):
        yield [deepcopy(item) for item in items[start:start + size]]


@dataclass(frozen=True)
class QuestionnaireLabelResult:
    artifact_path: Path
    artifact: dict[str, Any]
    candidate_count: int
    batch_count: int
    usage: dict[str, int]


class QuestionnaireLabelBatchSession:
    """One bounded model session over a batch of unresolved source columns."""

    def __init__(
        self,
        *,
        survey_id: str,
        manifest: Mapping[str, Any],
        questionnaire_paths: Mapping[str, Path | str],
        batch: Sequence[Mapping[str, Any]],
        profile_rows: Sequence[Mapping[str, Any]],
        category_rows: Sequence[Mapping[str, Any]],
        reviewed_document: Mapping[str, Any] | None,
        request_log_path: Path | str,
        output_root: Path | str,
        attempt_id: str,
        runner_factory: Callable[..., Any] | None = None,
    ) -> None:
        if not isinstance(survey_id, str) or not survey_id:
            raise QuestionnaireLabelSessionError("The survey id is missing")
        if not batch:
            raise QuestionnaireLabelSessionError("A label batch is empty")
        expected: list[tuple[str, str]] = []
        for record in batch:
            key = (record.get("source_dataset"), record.get("source_variable"))
            if not all(isinstance(value, str) and value for value in key):
                raise QuestionnaireLabelSessionError(
                    "A label batch has an invalid source identity"
                )
            expected.append(key)  # type: ignore[arg-type]
        if len(set(expected)) != len(expected):
            raise QuestionnaireLabelSessionError(
                "A label batch repeats a source identity"
            )
        self.survey_id = survey_id
        self.manifest = deepcopy(dict(manifest))
        self.batch = [deepcopy(dict(record)) for record in batch]
        self.profile_rows = [deepcopy(dict(row)) for row in profile_rows]
        self.category_rows = [deepcopy(dict(row)) for row in category_rows]
        self.reviewed_document = (
            None if reviewed_document is None else deepcopy(dict(reviewed_document))
        )
        self.expected_keys = set(expected)
        self.submissions = 0
        self.accepted: dict[str, Any] | None = None
        self.questionnaires = section_session.QuestionnaireToolProvider(
            {"questionnaires": self.manifest}, questionnaire_paths
        )
        self.tools = [*self.questionnaires.tool_schemas(), _submit_schema()]
        readiness_chat.assert_no_gated_tools(self.tools)
        self.output_root = Path(output_root)
        self.request_logger = section_session.ValueFreeRequestLog(
            request_log_path,
            agent=AGENT_NAME,
            section="labels",
            variable=f"batch-{attempt_id}",
            attempt_id=attempt_id,
            output_root=self.output_root,
        )
        factory = runner_factory or readiness_chat.build_runner
        self.runner = factory(
            "company",
            PROMPT.read_text(encoding="utf-8"),
            self.tools,
            self.dispatch,
            observer=self.request_logger,
        )
        attachments = self.questionnaires.full_attachments()
        if attachments:
            self.runner.queue_documents(attachments)
        self._initial_text = _canonical_json({
            "message_type": "questionnaire_label_batch",
            "survey_id": survey_id,
            "questionnaire_manifest": self.manifest,
            "assigned_sources": self.batch,
            "rules": {
                "one_answer_per_assigned_source": True,
                "proposal_is_not_approval": True,
                "raw_data_writable": False,
            },
        })

    def dispatch(self, name: str, arguments: Mapping[str, Any]):
        if self.questionnaires.handles(name):
            return self.questionnaires.dispatch(name, arguments)
        if name != TOOL_NAME:
            raise QuestionnaireLabelSessionError("Unknown label-specialist tool")
        if self.accepted is not None:
            return _canonical_json({
                "status": "refused",
                "reason": "This batch already has an accepted proposal.",
            })
        if self.submissions >= 2:
            return _canonical_json({
                "status": "refused",
                "reason": "The one correction attempt has already been used.",
            })
        self.submissions += 1
        try:
            proposals = arguments.get("proposals")
            unresolved = arguments.get("unresolved")
            if not isinstance(proposals, list) or not isinstance(unresolved, list):
                raise questionnaire_labels.QuestionnaireLabelsError(
                    "proposals and unresolved must be arrays"
                )
            document = questionnaire_labels.build_artifact(
                self.survey_id,
                proposals,
                unresolved=unresolved,
                profile_rows=self.profile_rows,
                category_rows=self.category_rows,
                questionnaire_manifest=self.manifest,
                questionnaire_page_texts=_questionnaire_page_texts(
                    self.questionnaires, proposals
                ),
                reviewed_labels=self.reviewed_document,
            )
            answered = _answered_keys(document)
            if answered != self.expected_keys:
                missing = sorted(self.expected_keys - answered)
                extra = sorted(answered - self.expected_keys)
                detail = []
                if missing:
                    detail.append("missing " + ", ".join(
                        f"{dataset}:{variable}" for dataset, variable in missing
                    ))
                if extra:
                    detail.append("outside batch " + ", ".join(
                        f"{dataset}:{variable}" for dataset, variable in extra
                    ))
                raise questionnaire_labels.QuestionnaireLabelsError(
                    "batch coverage is incomplete: " + "; ".join(detail)
                )
        except (questionnaire_labels.QuestionnaireLabelsError,
                TypeError, ValueError) as error:
            return _canonical_json({
                "status": "repair_required" if self.submissions == 1 else "refused",
                "attempt": self.submissions,
                "detail": str(error),
            })
        self.accepted = document
        return _canonical_json({
            "status": "accepted",
            "answers": len(answered),
            "proposals": len(document["proposals"]),
            "unresolved": len(document["unresolved"]),
        })

    def _rehydrate(self) -> str:
        if self.accepted is not None:
            return (
                "This batch is already accepted locally. Do not call another "
                "tool; end the turn."
            )
        if self.submissions:
            raise QuestionnaireLabelSessionError(
                "The gateway lost the session during a label correction; "
                "nothing was saved. Start this batch again."
            )
        attachments = self.questionnaires.full_attachments()
        if attachments:
            self.runner.queue_documents(attachments)
        return self._initial_text

    def run(self) -> tuple[dict[str, Any], dict[str, Any]]:
        self.runner.run_turn(self._initial_text, retry_text=self._rehydrate)
        usage = dict(self.runner.usage())
        try:
            requests = int(usage.get("requests", 0))
        except (TypeError, ValueError):
            requests = -1
        if requests < 1 or self.request_logger.records != requests:
            raise QuestionnaireLabelSessionError(
                "The value-free request audit is incomplete; nothing was saved."
            )
        if self.accepted is None:
            raise QuestionnaireLabelSessionError(
                "The label specialist ended without a valid complete batch; "
                "nothing was saved."
            )
        return deepcopy(self.accepted), usage


def _current_reviewed_document(
    survey: Path,
    output_dir: Path | str | None = None,
    workbook_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Return a reviewed overlay only when it matches the live workbook.

    A fresh profile workbook can sit beside an older reviewed-label artifact.
    That older artifact must not suppress candidates merely because its path
    still exists.  Rebuild the live document and compare the revision before
    accepting the stored overlay.  Prep may use a Windows short-path alias, so
    derive the same durable/active prep-root pair used by reviewed_labels.
    """
    durable_path = reviewed_labels.artifact_path(survey)
    path = (Path(output_dir) / reviewed_labels.ARTIFACT_NAME
            if output_dir is not None else durable_path)
    if not path.is_file() or workbook_path is None:
        return None
    try:
        stored = reviewed_labels.load_artifact(path)
        durable_prep = Path(os.path.abspath(durable_path.parent.parent))
        active_prep = Path(os.path.abspath(path.parent.parent))
        roots = () if durable_prep == active_prep else (durable_prep, active_prep)
        current = reviewed_labels.build_artifact(
            survey, workbook_path=workbook_path, output_roots=roots
        )
    except (OSError, ValueError):
        # An unverifiable overlay is treated as absent.  Re-proposing a label
        # is safer than hiding a current gap with stale review state.
        return None
    if (stored.get("survey_id") != current.get("survey_id")
            or stored.get("status") != current.get("status")
            or stored.get("input_revision") != current.get("input_revision")):
        return None
    return stored


def validate_current_questionnaire_label_artifact(
    survey_root: Path | str,
    workbook_path: Path | str,
    output_dir: Path | str,
    artifact: Mapping[str, Any],
) -> None:
    """Fail closed unless ``artifact`` still matches every live input.

    Review can remain open while a questionnaire, profiler workbook, or
    reviewed-label artifact changes.  Call this immediately before review and
    again immediately before writing a decision so a stale screen can never
    authorize a workbook mutation.
    """
    survey = Path(survey_root).resolve()
    output = Path(output_dir)
    profiles, categories = questionnaire_labels.read_workbook_context(
        workbook_path
    )
    manifest = payload_builder.questionnaire_manifest(survey)
    questionnaire_paths = section_session.resolve_questionnaire_paths(
        survey, {"questionnaires": manifest}
    )
    provider = section_session.QuestionnaireToolProvider(
        {"questionnaires": manifest}, questionnaire_paths
    )
    reviewed_document = _current_reviewed_document(survey, output, workbook_path)
    try:
        questionnaire_labels.validate_artifact(
            artifact,
            profile_rows=profiles,
            category_rows=categories,
            questionnaire_manifest=manifest,
            questionnaire_page_texts=_questionnaire_page_texts(provider, artifact),
            reviewed_labels=reviewed_document,
        )
    except questionnaire_labels.QuestionnaireLabelsError as error:
        raise QuestionnaireLabelSessionError(
            "Questionnaire label evidence changed before approval; "
            "nothing was written. Run label completion again."
        ) from error


def _usage_total(total: dict[str, int], usage: Mapping[str, Any]) -> None:
    for field in ("requests", "input_tokens", "output_tokens", "reasoning_tokens"):
        value = usage.get(field, 0)
        if isinstance(value, bool):
            continue
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if number >= 0:
            total[field] = total.get(field, 0) + number


def run_questionnaire_label_proposals(
    survey_root: Path | str,
    workbook_path: Path | str,
    output_dir: Path | str,
    *,
    runner_factory: Callable[..., Any] | None = None,
    batch_size: int = MAX_VARIABLES_PER_BATCH,
) -> QuestionnaireLabelResult:
    """Build and atomically publish the current survey-level proposal artifact.

    The previous artifact is removed before the first model request.  Any
    failed batch leaves no current artifact that a later unattended run could
    mistake for fresh results.
    """
    survey = Path(survey_root).resolve()
    workbook = Path(workbook_path)
    output = Path(output_dir)
    artifact_path = output / ARTIFACT_NAME
    try:
        artifact_path.unlink(missing_ok=True)
    except OSError as error:
        raise QuestionnaireLabelSessionError(
            "The previous questionnaire-label artifact could not be removed"
        ) from error
    manifest = payload_builder.questionnaire_manifest(survey)
    if not manifest.get("documents"):
        raise NoQuestionnaireAvailable(
            "No questionnaire PDF is available for label completion"
        )
    profile_rows, category_rows = questionnaire_labels.read_workbook_context(
        workbook
    )
    reviewed_document = _current_reviewed_document(survey, output, workbook)
    questionnaire_paths = section_session.resolve_questionnaire_paths(
        survey, {"questionnaires": manifest}
    )
    evidence_provider = section_session.QuestionnaireToolProvider(
        {"questionnaires": manifest}, questionnaire_paths
    )
    candidates = questionnaire_labels.candidate_records(
        profile_rows,
        category_rows,
        reviewed_labels=reviewed_document,
        survey_id=survey.name,
    )
    documents: list[dict[str, Any]] = []
    usage_total: dict[str, int] = {}
    attempt_root = output / "questionnaire-label-requests"
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f") \
        + "-" + uuid.uuid4().hex[:8]
    for number, batch in enumerate(_partitioned(candidates, batch_size), 1):
        attempt_id = f"{run_id}-b{number:03d}"
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", attempt_id):
            raise QuestionnaireLabelSessionError("The label attempt id is invalid")
        session = QuestionnaireLabelBatchSession(
            survey_id=survey.name,
            manifest=manifest,
            questionnaire_paths=questionnaire_paths,
            batch=batch,
            profile_rows=profile_rows,
            category_rows=category_rows,
            reviewed_document=reviewed_document,
            request_log_path=attempt_root / f"{attempt_id}.jsonl",
            output_root=output,
            attempt_id=attempt_id,
            runner_factory=runner_factory,
        )
        document, usage = session.run()
        documents.append(document)
        _usage_total(usage_total, usage)

    if documents:
        page_texts = _questionnaire_page_texts(evidence_provider, [
            proposal
            for document in documents
            for proposal in _proposal_candidates(document)
        ])
        artifact = questionnaire_labels.consolidate_artifacts(
            documents,
            profile_rows=profile_rows,
            category_rows=category_rows,
            questionnaire_manifest=manifest,
            questionnaire_page_texts=page_texts,
            reviewed_labels=reviewed_document,
        )
    else:
        page_texts = {}
        artifact = questionnaire_labels.build_artifact(
            survey.name,
            [],
            unresolved=[],
            profile_rows=profile_rows,
            category_rows=category_rows,
            questionnaire_manifest=manifest,
            questionnaire_page_texts=page_texts,
            reviewed_labels=reviewed_document,
        )
    if _answered_keys(artifact) != {
        (record["source_dataset"], record["source_variable"])
        for record in candidates
    }:
        raise QuestionnaireLabelSessionError(
            "The consolidated label artifact does not cover every candidate"
        )

    # Re-read every bound input immediately before publication.  A workbook,
    # questionnaire, or reviewed-label change makes this run stale rather than
    # letting old evidence appear current.
    fresh_profiles, fresh_categories = questionnaire_labels.read_workbook_context(
        workbook
    )
    fresh_manifest = payload_builder.questionnaire_manifest(survey)
    fresh_reviewed = _current_reviewed_document(survey, output, workbook)
    if (fresh_profiles != profile_rows or fresh_categories != category_rows
            or fresh_manifest != manifest or fresh_reviewed != reviewed_document):
        raise QuestionnaireLabelSessionError(
            "Label evidence changed during the model run; nothing was published"
        )
    questionnaire_labels.write_artifact(
        artifact_path,
        artifact,
        profile_rows=fresh_profiles,
        category_rows=fresh_categories,
        questionnaire_manifest=fresh_manifest,
        questionnaire_page_texts=_questionnaire_page_texts(
            evidence_provider, artifact
        ),
        reviewed_labels=fresh_reviewed,
    )
    return QuestionnaireLabelResult(
        artifact_path=artifact_path,
        artifact=artifact,
        candidate_count=len(candidates),
        batch_count=len(documents),
        usage=usage_total,
    )
