"""Run evidence-bound questionnaire label proposal sessions.

This is the billable model boundary for label completion.  It sends only
aggregate raw-profile records and a list of the survey's documents, and it
accepts a proposal only after :mod:`questionnaire_labels` validates every
source, page and input revision.  The resulting JSON remains a proposal until
the separate human review queue writes accepted labels into the workbook.

CHANGED (2026-10-02, label fill build): the fill proposes variable labels
only. No document is attached in full: the model gets the document list of
label_fill_sources (Doc/Questionnaires and Doc/Technical), and it fetches
only the pages and rows that it needs, within a page budget for each batch.
The session logs where it found each question in
labels/questionnaire-reads.jsonl, and later batches and later runs start
from those findings. A failed batch no longer discards the other batches.
Owner, 2026-10-01: "we have to let the agent decide where to look not
impose that it should look for the questionnaire" and "I wanted it to log
information from the questionnaire and read previous conversations if it's
applicable".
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

import label_fill_sources  # noqa: E402
# label_fill_sources builds the manifest with payload_builder. The name
# stays here, so a caller can reach the same module object.
import payload_builder  # noqa: E402,F401
import questionnaire_labels  # noqa: E402
import readiness_chat  # noqa: E402
import reviewed_labels  # noqa: E402
import section_session  # noqa: E402


AGENT_NAME = "questionnaire-label-specialist"
TOOL_NAME = "submit_questionnaire_label_batch"
ARTIFACT_NAME = "questionnaire-label-proposals.json"
MAX_VARIABLES_PER_BATCH = 20
PROMPT = HERE / "prompts" / "questionnaire-label-specialist.md"
# The pages that read_questionnaire_pages may send in one batch: 4 full
# reads of 12 pages. The value is a choice, and the paid run checks it.
MAX_PAGES_PER_BATCH = 48
PAGE_BUDGET_USED = ("The page budget of this batch is used. Search, or "
                    "submit unresolved entries.")
PAGE_BUDGET_LEFT = ("The page budget of this batch has {left} page(s) "
                    "left. Ask for fewer pages, search, or submit "
                    "unresolved entries.")
SCAN_NOT_READ = ("Read the cited page with read_questionnaire_pages before "
                 "you cite it.")
# The append-only log of where the fill found each question. Prep keeps
# the file: it removes only named files from the labels folder.
READS_LOG_NAME = "questionnaire-reads.jsonl"
# The batches that may fail in a row before the loop stops. The owner's
# rule for paid loops: stop after 3 failures with no progress.
MAX_FAILED_BATCHES_IN_ROW = 3
BATCH_FAILED_TEXT = "The batch stopped: {error}. Run prep again to retry."
BATCH_NOT_RUN_TEXT = "The batch did not run. Run prep again to retry."
# CHANGED (2026-10-09, labels progress): the step of the live line while
# the session checks a submitted batch. The other steps use the words of
# the section sessions (section_session: "signing in", "preparing the
# request", "reading pages 12-15 of q.pdf"; run_common: "waiting for the
# gateway"). Owner, 2026-10-09: "maybe it should provide update on wahts
# happening like whats in the section agents...".
CHECKING_LABELS = "checking the labels"


class QuestionnaireLabelSessionError(RuntimeError):
    """A label proposal session could not publish a current valid artifact."""


class NoQuestionnaireAvailable(QuestionnaireLabelSessionError):
    """The document list holds no document; callers may use the fallback."""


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
    result: dict[str, dict[int, str | None]] = {}
    for document_id, page in sorted(references):
        result.setdefault(document_id, {})[page] = provider.page_text(
            document_id, page
        )
    return result


def _partitioned(items: Sequence[dict[str, Any]], size: int) \
        -> Iterable[list[dict[str, Any]]]:
    if isinstance(size, bool) or not isinstance(size, int) or size < 1:
        raise ValueError("batch size must be a positive integer")
    for start in range(0, len(items), size):
        yield [deepcopy(item) for item in items[start:start + size]]


def _variable_word(proposal: Mapping[str, Any]) -> str:
    """"name (question id)", or the name alone when no id is printed."""
    variable = str(proposal.get("source_variable") or "")
    question_id = (proposal.get("question") or {}).get("question_id")
    return f"{variable} ({question_id})" if question_id else variable


def _add_findings(findings: dict[tuple[str, int], set[str]],
                  proposals: Iterable[Mapping[str, Any]]) -> None:
    """Add the document id, the page and "name (id)" of each citation.

    A finding holds ids, pages, variable names and question ids. It holds
    no label, no wording and no data value.
    """
    for proposal in proposals:
        question = proposal.get("question") or {}
        document_id, page = question.get("document_id"), question.get("page")
        if isinstance(document_id, str) and isinstance(page, int) \
                and not isinstance(page, bool):
            findings.setdefault((document_id, page), set()).add(
                _variable_word(proposal))


def _findings_list(findings: Mapping[tuple[str, int], set[str]]) \
        -> list[dict[str, Any]]:
    return [
        {"document_id": document_id, "page": page, "variables": sorted(words)}
        for (document_id, page), words in sorted(findings.items())
    ]


def _manifest_records(manifest: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [*(manifest.get("documents") or []), *(manifest.get("files") or [])]


def read_findings_log(path: Path | str, manifest: Mapping[str, Any]) \
        -> dict[tuple[str, int], set[str]]:
    """The findings of earlier runs for the documents that ``manifest`` lists.

    A line counts only when its sha256 matches a listed document; the line
    then maps to the current id of that document. A changed document has a
    new sha256, so its old lines drop out. A line that does not parse is
    skipped.
    """
    by_sha: dict[str, tuple[str, int]] = {}
    for item in _manifest_records(manifest):
        by_sha.setdefault(str(item["sha256"]),
                          (str(item["id"]), int(item.get("pages", 1))))
    findings: dict[tuple[str, int], set[str]] = {}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return findings
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        target = by_sha.get(record.get("document_sha256"))
        page = record.get("page")
        variable = record.get("source_variable")
        if (target is None or not isinstance(page, int)
                or isinstance(page, bool) or not 1 <= page <= target[1]
                or not isinstance(variable, str) or not variable
                or len(variable) > 128):
            continue
        question_id = record.get("question_id")
        if not isinstance(question_id, str) or len(question_id) > 64:
            question_id = None
        findings.setdefault((target[0], page), set()).add(
            f"{variable} ({question_id})" if question_id else variable)
    return findings


def append_findings_log(path: Path | str, artifact: Mapping[str, Any],
                        manifest: Mapping[str, Any]) -> int:
    """Append one line for each published proposal. Returns the lines.

    The line holds the document's sha256 and ref, the page, the question id,
    the quoted wording, the source variable and the grounding. It holds no
    proposed label and no data value. A log that cannot be written loses
    the note and keeps the work, so an OSError returns 0.
    """
    by_id = {str(item["id"]): item for item in _manifest_records(manifest)}
    now = datetime.now(timezone.utc).isoformat()
    lines = []
    for proposal in artifact.get("proposals") or []:
        question = proposal.get("question") or {}
        document = by_id.get(question.get("document_id"))
        if document is None:
            continue
        visual = questionnaire_labels.VISUAL_ONLY_LIMITATION in (
            proposal.get("limitations") or [])
        lines.append(_canonical_json({
            "logged_at": now,
            "document_sha256": document["sha256"],
            "document_ref": document["ref"],
            "page": question.get("page"),
            "question_id": question.get("question_id"),
            "text_en": question.get("text_en"),
            "text_original": question.get("text_original"),
            "source_dataset": proposal.get("source_dataset"),
            "source_variable": proposal.get("source_variable"),
            "grounding": "visual_only" if visual else "verified",
        }))
    if not lines:
        return 0
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(lines) + "\n")
    except OSError:
        return 0
    return len(lines)


def _action_words(name: str, arguments: Any,
                  documents: Mapping[str, str]) -> str:
    """The tool call in the plain words of the section sessions: document
    names and page numbers only. The live line never shows a search text,
    a wording or a label.

    Added (2026-10-09, labels progress). The words are those of
    section_session.VariableAgentSession._action_words for the
    questionnaire tools. ``documents`` maps a document id to its file name.
    """
    held = arguments if isinstance(arguments, Mapping) else {}
    if name == "search_questionnaire":
        return "searching the questionnaire"
    if name not in {"read_questionnaire_pages", section_session.FILE_TOOL}:
        return CHECKING_LABELS
    document = documents.get(str(held.get("document_id")), "a questionnaire")
    if name == section_session.FILE_TOOL:
        part = held.get("part")
        if held.get("search") is not None:
            return f"searching {document}"
        if isinstance(part, int) and not isinstance(part, bool) and part > 1:
            return f"reading part {part} of {document}"
        return f"reading {document}"
    pages = held.get("pages")
    pages = [page for page in pages if isinstance(page, int)
             and not isinstance(page, bool)] if isinstance(pages, list) else []
    if not pages:
        return f"reading {document}"
    import progress  # noqa: PLC0415 - Codes/readiness

    return f"reading pages {progress.page_ranges(pages)} of {document}"


def _report(display: Any, name: str, *args: Any, **kwargs: Any) -> None:
    """Call the method ``name`` of the fill display, when it has one.

    Added (2026-10-09, labels progress). A missing display, a missing
    method or a display error never stops the fill: the live line is only
    a display."""
    method = getattr(display, name, None) if display is not None else None
    if not callable(method):
        return
    try:
        method(*args, **kwargs)
    except Exception:  # noqa: BLE001 - the live line is only a display
        pass


def _file_reply(reply: Any) -> Any:
    """The file tool's reply with the citation text of the label session.

    The file tool says "write the evidence reference as
    {document_id}:<sheet name>". The validator refuses that form as an
    unknown document, and two refusals fail the batch (spec 5.9.4).
    """
    try:
        value = json.loads(reply)
    except (TypeError, ValueError):
        return reply
    if isinstance(value, dict) and "citation" in value \
            and isinstance(value.get("document_id"), str):
        value["citation"] = (
            f"Cite this file as document_id {value['document_id']}, page 1."
        )
        return _canonical_json(value)
    return reply


@dataclass(frozen=True)
class QuestionnaireLabelResult:
    artifact_path: Path
    artifact: dict[str, Any]
    candidate_count: int
    batch_count: int
    usage: dict[str, int]
    # Added (2026-10-02, label fill build): the batches that the loop
    # planned, and one {"number", "error", "variables"} for each batch that
    # failed or did not run.
    planned_batches: int = 0
    failed_batches: tuple[dict[str, Any], ...] = ()
    findings_logged: int = 0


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
        document_list: Sequence[Mapping[str, Any]] = (),
        earlier_findings: Sequence[Mapping[str, Any]] = (),
        status: Callable[..., None] | None = None,
    ) -> None:
        """CHANGED (2026-10-09, labels progress): ``status`` is the tell of
        a live line, as in the section sessions: ``status(action=...)``,
        ``status(phase=...)``, ``status(waiting=n)``, ``status(tokens=n)``
        and ``status(notice=...)``. With it, the runner is built under the
        start steps (section_session.build_signed_in, with the sign-in hint
        after 20 seconds) and gets the wait hook of the gateway
        (section_session.set_wait_hook). Without it, the build is as
        before."""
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
        self.questionnaire_paths = dict(questionnaire_paths)
        self.questionnaires = section_session.QuestionnaireToolProvider(
            {"questionnaires": self.manifest}, self.questionnaire_paths
        )
        # The pages that read_questionnaire_pages sent in this batch, and
        # the (document id, page) pairs that the model can see now.
        self.pages_sent = 0
        self.fetched: set[tuple[str, int]] = set()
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
        self.status = status
        self._documents = {
            str(item.get("id")): Path(item["ref"]).name
            for item in _manifest_records(self.manifest)
            if isinstance(item.get("ref"), str)
        }
        self._watch_provider()
        factory = runner_factory or readiness_chat.build_runner
        arguments = ("company", PROMPT.read_text(encoding="utf-8"),
                     self.tools, self.dispatch)
        if status is None:
            self.runner = factory(*arguments, observer=self.request_logger)
        else:
            self.runner = section_session.build_signed_in(
                factory, self._tell, readiness_chat.start_clock(),
                *arguments, observer=self._observe_request)
            section_session.set_wait_hook(self.runner, self._tell)
        # CHANGED (2026-10-02, label fill build): no document is attached
        # at open. The model fetches pages with read_questionnaire_pages,
        # which attaches exactly the pages it asks for.
        self._initial_text = _canonical_json({
            "message_type": "questionnaire_label_batch",
            "survey_id": survey_id,
            "questionnaire_manifest": self.manifest,
            "document_list": [deepcopy(dict(item)) for item in document_list],
            "earlier_findings": [deepcopy(dict(item))
                                 for item in earlier_findings],
            "assigned_sources": self.batch,
            "rules": {
                "one_answer_per_assigned_source": True,
                "proposal_is_not_approval": True,
                "raw_data_writable": False,
            },
        })

    def _tell(self, **fields: Any) -> None:
        """Report to the live line. A failed report never stops the batch.
        Added (2026-10-09, labels progress)."""
        if self.status is None:
            return
        try:
            self.status(**fields)
        except Exception:  # noqa: BLE001 - the live line is only a display
            pass

    def _watch_provider(self) -> None:
        """Let a search of the questionnaire provider name its page on the
        live line. Added (2026-10-09, labels progress)."""
        if self.status is not None:
            self.questionnaires.progress = lambda text: self._tell(action=text)

    def _observe_request(self, record: Mapping[str, Any]) -> None:
        """Write the value-free audit row, then tell the tokens of the
        reply. Added (2026-10-09, labels progress)."""
        self.request_logger(record)
        tokens = sum(value for value in (record.get("input_tokens"),
                                         record.get("output_tokens"))
                     if isinstance(value, int) and not isinstance(value, bool))
        self._tell(tokens=tokens)

    def _read_pages(self, arguments: Mapping[str, Any]):
        """read_questionnaire_pages within the page budget of the batch."""
        pages = arguments.get("pages") if isinstance(arguments, Mapping) else None
        asked = len(pages) if isinstance(pages, (list, tuple)) else 0
        left = MAX_PAGES_PER_BATCH - self.pages_sent
        if left <= 0:
            return _canonical_json({"status": "refused",
                                    "reason": PAGE_BUDGET_USED})
        if asked > left:
            return _canonical_json({"status": "refused",
                                    "reason": PAGE_BUDGET_LEFT.format(left=left)})
        result = self.questionnaires.dispatch(
            "read_questionnaire_pages", arguments)
        document_id = arguments.get("document_id")
        self.pages_sent += asked
        self.fetched.update((document_id, page) for page in pages)
        return result

    def _unread_scans(self, proposals: Any,
                      page_texts: Mapping[str, Mapping[int, str | None]]) -> bool:
        """True when a proposal cites a PDF page with no text layer that
        this batch did not fetch."""
        pdf_ids = set(self.questionnaires.document_ids)
        for proposal in _proposal_candidates(proposals):
            question = proposal.get("question") or {}
            document_id, page = question.get("document_id"), question.get("page")
            if document_id not in pdf_ids:
                continue
            text = (page_texts.get(document_id) or {}).get(page)
            if (text is None or not str(text).strip()) \
                    and (document_id, page) not in self.fetched:
                return True
        return False

    def dispatch(self, name: str, arguments: Mapping[str, Any]):
        # CHANGED (2026-10-09, labels progress): the live line names the
        # tool call.
        self._tell(action=_action_words(name, arguments, self._documents))
        if self.questionnaires.handles(name):
            if name == "read_questionnaire_pages":
                return self._read_pages(arguments)
            reply = self.questionnaires.dispatch(name, arguments)
            if name == section_session.FILE_TOOL:
                return _file_reply(reply)
            return reply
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
            page_texts = _questionnaire_page_texts(self.questionnaires, proposals)
            if self._unread_scans(proposals, page_texts):
                # With no attachment, the model could otherwise cite a scan
                # that it never saw.
                raise questionnaire_labels.QuestionnaireLabelsError(SCAN_NOT_READ)
            document = questionnaire_labels.build_artifact(
                self.survey_id,
                proposals,
                unresolved=unresolved,
                profile_rows=self.profile_rows,
                category_rows=self.category_rows,
                questionnaire_manifest=self.manifest,
                questionnaire_page_texts=page_texts,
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
        # CHANGED (2026-10-02, label fill build): a lost connection queues
        # nothing. A new provider clears the file-read ledger, which would
        # otherwise refuse a second read of a file part that the lost chain
        # took with it. The fetched pages are gone from the new chain too.
        # The page counter stays, because the budget belongs to the batch.
        self.questionnaires = section_session.QuestionnaireToolProvider(
            {"questionnaires": self.manifest}, self.questionnaire_paths
        )
        self._watch_provider()
        self.fetched.clear()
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
    *,
    include: Iterable[str] = (),
) -> None:
    """Fail closed unless ``artifact`` still matches every live input.

    Review can remain open while a questionnaire, profiler workbook, or
    reviewed-label artifact changes.  Call this immediately before review and
    again immediately before writing a decision so a stale screen can never
    authorize a workbook mutation.

    CHANGED (2026-10-02, label fill build): the manifest is the one of the
    fill's document list (label_fill_sources), with Doc/Technical.
    ``include`` names the flagged files that the person included.
    """
    survey = Path(survey_root).resolve()
    output = Path(output_dir)
    profiles, categories = questionnaire_labels.read_workbook_context(
        workbook_path
    )
    manifest = label_fill_sources.fill_sources(
        survey, [row["variable"] for row in profiles], include=include
    ).manifest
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


def _proposed_count(document: Mapping[str, Any]) -> int:
    """The proposals of ``document`` with a proposed variable label, as prep
    counts them. Added (2026-10-09, labels progress)."""
    return sum(isinstance(item, Mapping)
               and item.get("proposed_variable_label") is not None
               for item in document.get("proposals") or [])


def _failed_answers(batch: Sequence[Mapping[str, Any]], text: str) \
        -> list[dict[str, Any]]:
    return [{
        "source_dataset": record["source_dataset"],
        "source_variable": record["source_variable"],
        "reason": "batch_failed",
        "needed_evidence": text,
    } for record in batch]


def run_questionnaire_label_proposals(
    survey_root: Path | str,
    workbook_path: Path | str,
    output_dir: Path | str,
    *,
    runner_factory: Callable[..., Any] | None = None,
    batch_size: int = MAX_VARIABLES_PER_BATCH,
    sources: "label_fill_sources.FillSources | None" = None,
    exact_variables: Iterable[tuple[str, str]] = (),
    progress: Any = None,
) -> QuestionnaireLabelResult:
    """Build and atomically publish the current survey-level proposal artifact.

    The previous artifact is removed before the first model request.  A
    failure before publication leaves no current artifact that a later
    unattended run could mistake for fresh results.

    CHANGED (2026-10-02, label fill build):

    - ``sources`` is the document list of label_fill_sources. Prep builds it
      once for each run; without it the session builds it. The session
      raises NoQuestionnaireAvailable only when the list holds no document.
    - ``exact_variables`` names the (dataset, variable) pairs that an exact
      source labels. The model does not get them.
    - A batch that fails becomes one batch_failed answer for each of its
      variables, and the other batches are kept. After
      MAX_FAILED_BATCHES_IN_ROW failed batches in a row, no further batch
      starts, and its variables get "The batch did not run".
    - Batch 2 and later get the findings of the earlier batches, and every
      batch gets the findings of earlier runs from the reads log.

    CHANGED (2026-10-09, labels progress): ``progress`` is the display of
    the fill (prep_screen.LabelFillProgress), or None. The fill calls its
    methods: ``tell(**fields)`` (the live line of the section sessions),
    ``fill_planned(variables, batches, size)``, ``batch_started(number,
    total)``, ``batch_ended(number, total, proposed, not_found,
    conflicts)``, ``batch_failed(number, total, reason)``,
    ``batch_not_run(number, total)`` and ``fill_ended(proposed, not_found,
    stopped, conflicts, batches, requests)``. They get counts, numbers and
    error types only. Owner, 2026-10-09: "maybe it should provide update on
    wahts happening like whats in the section agents...".
    """
    _report(progress, "tell", phase=section_session.PREPARING_SESSION)
    status = getattr(progress, "tell", None) if progress is not None else None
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
    profile_rows, category_rows = questionnaire_labels.read_workbook_context(
        workbook
    )
    names = [row["variable"] for row in profile_rows]
    if sources is None:
        sources = label_fill_sources.fill_sources(
            survey, names, with_readability=True)
    manifest = deepcopy(sources.manifest)
    if not manifest.get("documents") and not manifest.get("files"):
        raise NoQuestionnaireAvailable(
            "No survey document is listed for label completion"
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
        exclude=exact_variables,
    )
    log_path = output / READS_LOG_NAME
    findings = read_findings_log(log_path, manifest)
    documents: list[dict[str, Any]] = []
    failed_answers: list[dict[str, Any]] = []
    failed_batches: list[dict[str, Any]] = []
    usage_total: dict[str, int] = {}
    attempt_root = output / "questionnaire-label-requests"
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f") \
        + "-" + uuid.uuid4().hex[:8]
    batches = list(_partitioned(candidates, batch_size))
    _report(progress, "fill_planned", len(candidates), len(batches), batch_size)
    failed_in_row = 0
    for number, batch in enumerate(batches, 1):
        if failed_in_row >= MAX_FAILED_BATCHES_IN_ROW:
            failed_answers.extend(_failed_answers(batch, BATCH_NOT_RUN_TEXT))
            failed_batches.append({"number": number, "error": "not run",
                                   "variables": len(batch)})
            _report(progress, "batch_not_run", number, len(batches))
            continue
        _report(progress, "batch_started", number, len(batches))
        attempt_id = f"{run_id}-b{number:03d}"
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", attempt_id):
            raise QuestionnaireLabelSessionError("The label attempt id is invalid")
        session = None
        try:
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
                document_list=sources.document_list,
                earlier_findings=_findings_list(findings),
                status=status,
            )
            document, usage = session.run()
        except Exception as error:  # noqa: BLE001 - the batch fails alone
            failed_in_row += 1
            error_type = type(error).__name__
            failed_answers.extend(_failed_answers(
                batch, BATCH_FAILED_TEXT.format(error=error_type)))
            failed_batches.append({"number": number, "error": error_type,
                                   "variables": len(batch)})
            if session is not None:
                try:
                    _usage_total(usage_total, session.runner.usage())
                except Exception:  # noqa: BLE001 - a usage read is optional
                    pass
            _report(progress, "batch_failed", number, len(batches), error_type)
            continue
        failed_in_row = 0
        documents.append(document)
        _add_findings(findings, _proposal_candidates(document))
        _usage_total(usage_total, usage)
        _report(progress, "batch_ended", number, len(batches),
                _proposed_count(document), len(document.get("unresolved") or []),
                len(document.get("conflicts") or []))
    if failed_answers:
        documents.append(questionnaire_labels.build_artifact(
            survey.name,
            [],
            unresolved=failed_answers,
            profile_rows=profile_rows,
            category_rows=category_rows,
            questionnaire_manifest=manifest,
            questionnaire_page_texts={},
            reviewed_labels=reviewed_document,
        ))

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
    fresh_manifest = label_fill_sources.fill_sources(
        survey, [row["variable"] for row in fresh_profiles],
        include=sources.included,
    ).manifest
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
    # The log line is written in the same run as the artifact, before prep
    # can retire the artifact after its review.
    logged = append_findings_log(log_path, artifact, manifest)
    unresolved = artifact.get("unresolved") or []
    stopped = sum(item.get("reason") == "batch_failed" for item in unresolved)
    _report(progress, "fill_ended", _proposed_count(artifact),
            len(unresolved) - stopped, stopped,
            len(artifact.get("conflicts") or []), len(batches),
            usage_total.get("requests", 0))
    return QuestionnaireLabelResult(
        artifact_path=artifact_path,
        artifact=artifact,
        candidate_count=len(candidates),
        batch_count=len(documents) - (1 if failed_answers else 0),
        usage=usage_total,
        planned_batches=len(batches),
        failed_batches=tuple(failed_batches),
        findings_logged=logged,
    )
