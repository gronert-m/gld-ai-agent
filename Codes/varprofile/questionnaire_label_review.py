"""Human review for questionnaire-derived variable labels.

Questionnaire label discovery and workbook editing are deliberately separate.
The discovery artifact explains which printed question supports each label;
this module turns that artifact into the proposal shape understood by
``workbook_labels``, shows the changes that are still applicable, and records
the person's decisions by stable source identity.

No data file is opened here.  The only mutable target is the harmonizer
workbook, and it is changed only after a final confirmation (or the caller's
explicit ``apply_all`` authorization). Rejecting a blank label records the
workbook tombstone used by ``reviewed_labels``. Deferring leaves the workbook
untouched; in a mixed confirmed review, its candidate is archived as explicitly
unapproved in the receipt before the live proposal packet is retired. A caller
can name a receipt folder; every confirmed review is preserved there with its
source evidence and revision hashes.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import category_labels
import workbook_labels


REVIEW_RECEIPT_PREFIX = "questionnaire-label-review-"
# CHANGED (2026-10-09, approve all): the answers that accept every label
# with no answer yet, at the first question or at one label. Owner,
# 2026-10-09: "it asked me to approve each one by one... there should be an
# option to approve all."
ALL_ANSWERS = {"all", "accept all"}
EXACT_ANSWERS = {"exact", "all exact"}
# The certainties of a proposal that the review counts as marked unsure.
UNSURE_CERTAINTIES = {"medium", "low"}


class QuestionnaireLabelReviewError(ValueError):
    """The review input or a human review response is malformed."""


def _item_id(key: tuple) -> str:
    encoded = json.dumps(list(key), ensure_ascii=False, separators=(",", ":"))
    return "qlr-" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:20]


def _candidate_mark(_certainty: Any) -> str:
    # The label becomes authoritative only because a person accepts it here.
    # Its confidence and evidence remain in the proposal artifact.
    return workbook_labels.REVIEWED


def proposals_from_artifact(document: Mapping[str, Any]) -> dict[str, dict]:
    """Convert one validated questionnaire artifact to workbook proposals.

    Conflicts are intentionally absent: the artifact's ``proposals`` array is
    the consolidated, nonconflicting set, while disagreements remain in its
    separate ``conflicts`` array for investigation.

    CHANGED (2026-10-02, label fill build): the artifact holds variable
    labels only, so ``values`` is always empty. A category mapping in an
    artifact is not read. Owner, 2026-10-01: "make sure it only does the
    label for the variable not the categories".
    """
    if not isinstance(document, Mapping):
        raise QuestionnaireLabelReviewError("questionnaire label artifact is malformed")
    source_proposals = document.get("proposals")
    if not isinstance(source_proposals, list):
        raise QuestionnaireLabelReviewError("questionnaire label artifact has no proposals")

    variables: dict[tuple[str, str], tuple[str, str]] = {}
    for proposal in source_proposals:
        if not isinstance(proposal, Mapping):
            raise QuestionnaireLabelReviewError("questionnaire label proposal is malformed")
        dataset = proposal.get("source_dataset")
        variable = proposal.get("source_variable")
        if not isinstance(dataset, str) or not dataset \
                or not isinstance(variable, str) or not variable:
            raise QuestionnaireLabelReviewError("questionnaire label proposal has no source identity")

        candidate = proposal.get("proposed_variable_label")
        if candidate is not None:
            if not isinstance(candidate, Mapping) \
                    or not isinstance(candidate.get("text"), str) \
                    or not candidate["text"].strip():
                raise QuestionnaireLabelReviewError("variable label proposal is malformed")
            key = (dataset, variable)
            value = (candidate["text"].strip(), _candidate_mark(candidate.get("certainty")))
            if key in variables and variables[key] != value:
                raise QuestionnaireLabelReviewError(f"questionnaire labels disagree for {key}")
            variables[key] = value
    return {
        "variables": variables,
        "values": {},
        "value_kinds": {},
        "collided_datasets": [],
        "exact_sources": {"variables": {}, "values": {}},
    }


def _artifact_details(document: Mapping[str, Any] | None) -> dict[tuple, dict]:
    """Evidence and bulk-accept eligibility keyed like a workbook plan."""
    details: dict[tuple, dict] = {}
    if document is None:
        return details
    for proposal in document.get("proposals") or []:
        dataset = proposal["source_dataset"]
        variable = proposal["source_variable"]
        question = proposal.get("question") or {}
        binding = proposal.get("source_binding") or {}
        options = {
            str(option.get("option_id") or ""): deepcopy(dict(option))
            for option in question.get("options") or []
            if isinstance(option, Mapping)
        }
        proposal_issues = list(proposal.get("limitations") or [])
        for unmatched in proposal.get("unmatched_stored_codes") or []:
            code = unmatched.get("stored_code") or {}
            proposal_issues.append(
                f"stored {code.get('raw_value_text', '?')}: "
                f"{unmatched.get('reason', 'unmatched')}"
            )
        for unmatched in proposal.get("unmatched_questionnaire_options") or []:
            option_id = str(unmatched.get("option_id") or "")
            option_text = str((options.get(option_id) or {}).get("text_en") or "")
            display = f"{option_id} ({option_text})" if option_text else option_id
            proposal_issues.append(
                f"question option {display}: "
                f"{unmatched.get('reason', 'unmatched')}"
            )
        common = {
            "document_id": str(question.get("document_id") or ""),
            "page": question.get("page"),
            "question_id": question.get("question_id"),
            "question_text": str(question.get("text_en") or ""),
            "binding_basis": str(binding.get("basis") or ""),
            "binding_evidence": str(binding.get("evidence") or ""),
            "proposal_issues": proposal_issues,
        }
        candidate = proposal.get("proposed_variable_label")
        if candidate is not None:
            limitations = list(candidate.get("limitations") or [])
            key = (dataset, variable)
            details[key] = {
                **common,
                "certainty": candidate.get("certainty") or proposal.get("certainty") or "",
                "limitations": [*limitations, *proposal_issues],
                "mapping_basis": "",
                "mapping_evidence": "",
                "bulk_exact": (
                    binding.get("basis") == "exact_question_id"
                    and binding.get("certainty") == "high"
                    and proposal.get("certainty") == "high"
                    and candidate.get("certainty") == "high"
                    and not limitations
                    and not (proposal.get("limitations") or [])
                ),
            }
        for mapping in proposal.get("category_mappings") or []:
            code = mapping.get("stored_code") or {}
            identity = code.get("code_identity")
            if not isinstance(identity, str):
                continue
            limitations = list(mapping.get("limitations") or [])
            option_id = str(mapping.get("option_id") or "")
            option = options.get(option_id) or {}
            key = (dataset, variable, identity)
            details[key] = {
                **common,
                "certainty": mapping.get("certainty") or proposal.get("certainty") or "",
                "limitations": [*limitations, *proposal_issues],
                "mapping_basis": str(mapping.get("mapping_basis") or ""),
                "mapping_evidence": deepcopy(mapping.get("mapping_evidence")),
                "option_id": option_id,
                "option_printed_code": option.get("printed_code"),
                "option_text": str(option.get("text_en") or ""),
                "bulk_exact": (
                    binding.get("basis") == "exact_question_id"
                    and binding.get("certainty") == "high"
                    and proposal.get("certainty") == "high"
                    and mapping.get("mapping_basis") == "exact_code"
                    and mapping.get("certainty") == "high"
                    and not limitations
                    and not (proposal.get("limitations") or [])
                ),
            }
    return details


def build_review_items(workbook_path: Path | str, proposals: Mapping[str, Any],
                       artifact: Mapping[str, Any] | None = None) -> list[dict]:
    """Return deterministic, actionable review items from the current workbook.

    ``workbook_labels.plan`` removes labels that are already filled or whose
    stable identity no longer exists.  As a result, the screen and the final
    write always describe the same kind of operation even if a workbook was
    refreshed between proposal generation and review.
    """
    outcome = workbook_labels.plan(workbook_path, dict(proposals))
    evidence = _artifact_details(artifact)
    items = []
    for sheet_name, detail in outcome.get("sheets", {}).items():
        for change in detail.get("changes", []):
            if change.get("label") is None:
                continue
            key = tuple(change["key"])
            extra = evidence.get(key, {})
            is_category = len(key) == 3
            raw_value = change.get("raw_value") if is_category else None
            item = {
                "item_id": _item_id(key),
                "key": key,
                "kind": "category" if is_category else "variable",
                "sheet": sheet_name,
                "source_dataset": key[0],
                "source_variable": key[1],
                "raw_value": raw_value,
                "code_identity": key[2] if is_category else None,
                "candidate_text": change["label"],
                "proposal_mark": change["mark"],
                "certainty": extra.get("certainty") or (
                    "exact" if change["mark"] == workbook_labels.RECOVERED
                    else ""
                ),
                "limitations": deepcopy(extra.get("limitations") or []),
                "document_id": extra.get("document_id", ""),
                "page": extra.get("page"),
                "question_id": extra.get("question_id"),
                "question_text": extra.get("question_text", ""),
                "binding_basis": extra.get("binding_basis", ""),
                "mapping_basis": extra.get("mapping_basis", ""),
                "mapping_evidence": extra.get("mapping_evidence", ""),
                "binding_evidence": extra.get("binding_evidence", ""),
                "option_id": extra.get("option_id", ""),
                "option_printed_code": extra.get("option_printed_code"),
                "option_text": extra.get("option_text", ""),
                "bulk_exact": bool(
                    extra.get("bulk_exact")
                    or change["mark"] == workbook_labels.RECOVERED
                ),
            }
            items.append(item)
    items.sort(key=lambda item: (
        item["source_dataset"].casefold(),
        item["source_variable"].casefold(),
        0 if item["kind"] == "variable" else 1,
        str(item.get("code_identity") or ""),
    ))
    for number, item in enumerate(items, 1):
        item["number"] = number
    return items


def group_review_items(items: Iterable[Mapping[str, Any]]) -> list[dict]:
    """Group review items by dataset and then variable, preserving order."""
    grouped: list[dict] = []
    datasets: dict[str, dict] = {}
    for raw in items:
        item = deepcopy(dict(raw))
        dataset = item["source_dataset"]
        variable = item["source_variable"]
        if dataset not in datasets:
            group = {"dataset": dataset, "variables": []}
            grouped.append(group)
            datasets[dataset] = group
        variable_groups = datasets[dataset]["variables"]
        if not variable_groups or variable_groups[-1]["variable"] != variable:
            variable_groups.append({"variable": variable, "items": []})
        variable_groups[-1]["items"].append(item)
    return grouped


def review_table_rows(items: Iterable[Mapping[str, Any]]) -> list[list[str]]:
    """Compact proposal cells for a dataset's questionnaire label table."""
    rows = []
    for item in items:
        subject = "variable label"
        if item["kind"] == "category":
            subject = f"value {item.get('raw_value')}"
        rows.append([
            str(item["number"]),
            str(item["source_variable"]),
            subject,
            str(item["candidate_text"]),
            str(item.get("certainty") or ""),
        ])
    return rows


def review_evidence_rows(items: Iterable[Mapping[str, Any]]) -> list[list[str]]:
    """Question wording, binding basis, and limitations for proposal rows."""

    def evidence_text(value: Any) -> str:
        if not isinstance(value, Mapping):
            return str(value or "").strip()
        source = str(value.get("document_id") or "").strip()
        if value.get("page") is not None:
            source += f" p.{value['page']}"
        quote = str(value.get("quote") or "").strip()
        if source and quote:
            return f"{source}: {quote}"
        return source or quote

    rows = []
    for item in items:
        evidence = str(item.get("document_id") or "")
        if item.get("page") is not None:
            evidence += f" p.{item['page']}"
        if item.get("question_id"):
            evidence += f" ({item['question_id']})"
        basis = str(item.get("mapping_basis") or item.get("binding_basis") or "")
        notes = list(item.get("limitations") or [])
        supporting = evidence_text(
            item.get("mapping_evidence") or item.get("binding_evidence")
        )
        if supporting:
            notes.insert(0, f"evidence: {supporting}")
        if item.get("kind") == "category" and item.get("option_id"):
            option = f"option {item['option_id']}"
            if item.get("option_printed_code") is not None:
                option += f"; printed code {item['option_printed_code']}"
            if item.get("option_text"):
                option += f'; "{item["option_text"]}"'
            notes.insert(0, option)
        rows.append([
            str(item["number"]),
            str(item.get("question_text") or ""),
            evidence.strip(),
            basis,
            "; ".join(dict.fromkeys(str(note) for note in notes if str(note))),
        ])
    return rows


def issue_table_rows(document: Mapping[str, Any] | None) -> list[list[str]]:
    """Renderer-ready unresolved and conflict rows for the same review screen."""
    if document is None:
        return []
    rows = []
    for item in document.get("unresolved") or []:
        rows.append([
            str(item.get("source_dataset") or ""),
            str(item.get("source_variable") or ""),
            "unresolved",
            str(item.get("reason") or ""),
            str(item.get("needed_evidence") or ""),
        ])
    for item in document.get("conflicts") or []:
        candidates = item.get("candidates") or []
        rows.append([
            str(item.get("source_dataset") or ""),
            str(item.get("source_variable") or ""),
            "conflict",
            str(item.get("reason") or ""),
            f"{len(candidates)} different answers require investigation",
        ])
    return sorted(rows, key=lambda row: (row[0].casefold(), row[1].casefold(), row[2]))


def parse_review_action(answer: Any) -> str | None:
    """Normalize one item answer; ``None`` means ask again."""
    text = str(answer or "").strip().casefold()
    actions = {
        "": "defer", "d": "defer", "defer": "defer", "skip": "defer",
        "a": "accept", "accept": "accept", "yes": "accept", "y": "accept",
        "e": "edit", "edit": "edit",
        "r": "reject", "reject": "reject", "no": "reject", "n": "reject",
    }
    return actions.get(text)


def is_unsure(item: Mapping[str, Any]) -> bool:
    """True for a review item marked unsure: a proposal with the certainty
    medium or low, or the mark "proposed (unsure)".

    Added (2026-10-09, approve all). An exact item is never unsure: its
    certainty is high or exact."""
    return (str(item.get("certainty") or "").casefold() in UNSURE_CERTAINTIES
            or item.get("proposal_mark") == workbook_labels.UNSURE)


def _labels(count: int) -> str:
    return f"{count:,} label" + ("" if count == 1 else "s")


def decisions_for_all(items: Iterable[Mapping[str, Any]],
                      action: str = "accept") -> list[dict]:
    """One explicit decision for every item, used by unattended flags."""
    if action not in {"accept", "reject", "defer"}:
        raise QuestionnaireLabelReviewError("bulk review action is invalid")
    return [{"key": tuple(item["key"]), "action": action}
            for item in items]


def decision_counts(decisions: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """Count explicit decisions in the order used by the confirmation."""
    counts = {name: 0 for name in ("accept", "edit", "reject", "defer")}
    for decision in decisions:
        action = decision.get("action")
        if action not in counts:
            raise QuestionnaireLabelReviewError("review decision is malformed")
        counts[action] += 1
    return counts


def _default_render(title: str, columns: list[str], rows: list[list[str]]) -> None:
    readiness = Path(__file__).resolve().parents[1] / "readiness"
    if str(readiness) not in sys.path:
        sys.path.insert(0, str(readiness))
    import ui  # noqa: PLC0415 - keep varprofile usable without the prep UI

    ui.detail_table(title, columns, rows)


def _default_yes(answer: Any) -> bool:
    return str(answer or "").strip().casefold() in {
        "y", "ye", "yes", "yeas", "yess", "yesss", "ys", "yse", "yes'",
        "yeah", "yep", "sure", "ok", "okay",
    }


def _edited_label_problem(item: Mapping[str, Any], text: str) -> str | None:
    """Explain why a human edit cannot be written, or return ``None``.

    Questionnaire proposals are validated before this screen is shown.  A
    replacement typed at the screen needs the same guardrails: Stata variable
    labels cannot exceed 80 characters, a variable label must say more than
    its variable name, and a category label must say more than its raw code.
    """
    if item.get("kind") == "variable":
        if len(text) > workbook_labels.STATA_VARIABLE_LABEL_MAX:
            return (
                "Variable labels can contain at most "
                f"{workbook_labels.STATA_VARIABLE_LABEL_MAX} characters."
            )
        if not category_labels.is_real_variable_label(
                item.get("source_variable"), text):
            return "The label must describe the variable, not repeat its name."
        return None
    if len(text) > workbook_labels.CATEGORY_LABEL_MAX:
        return (
            "Category labels can contain at most "
            f"{workbook_labels.CATEGORY_LABEL_MAX} characters."
        )
    if category_labels.is_value_as_label(item.get("raw_value"), text):
        return "The category label must describe the value, not repeat its raw code."
    return None


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    )


def _sanitized_artifact_issues(
        artifact: Mapping[str, Any]) -> tuple[list[dict], list[dict]]:
    """Preserve investigation facts without retaining unapproved label text."""
    unresolved = [
        {
            "source_dataset": item.get("source_dataset"),
            "source_variable": item.get("source_variable"),
            "reason": item.get("reason"),
            "needed_evidence": item.get("needed_evidence"),
        }
        for item in artifact.get("unresolved") or []
        if isinstance(item, Mapping)
    ]
    conflicts = []
    for item in artifact.get("conflicts") or []:
        if not isinstance(item, Mapping):
            continue
        candidate_evidence = []
        for candidate in item.get("candidates") or []:
            if not isinstance(candidate, Mapping):
                continue
            if isinstance(candidate.get("question"), Mapping):
                question = candidate["question"]
                binding = candidate.get("source_binding") or {}
                candidate_evidence.append({
                    "kind": "proposal",
                    "document_id": question.get("document_id"),
                    "page": question.get("page"),
                    "question_id": question.get("question_id"),
                    "question_text": question.get("text_en"),
                    "binding_basis": binding.get("basis"),
                    "binding_evidence": binding.get("evidence"),
                })
            else:
                candidate_evidence.append({
                    "kind": "unresolved",
                    "reason": candidate.get("reason"),
                    "needed_evidence": candidate.get("needed_evidence"),
                })
        conflicts.append({
            "source_dataset": item.get("source_dataset"),
            "source_variable": item.get("source_variable"),
            "reason": item.get("reason"),
            "candidate_count": len(item.get("candidates") or []),
            "candidate_evidence": candidate_evidence,
        })
    return unresolved, conflicts


def build_review_receipt(
        artifact: Mapping[str, Any],
        items: Iterable[Mapping[str, Any]],
        decisions: Iterable[Mapping[str, Any]],
        workbook_path: Path | str,
        *,
        confirmation_source: str,
        workbook_sha256: str | None = None,
) -> dict[str, Any]:
    """Build the durable audit record for one confirmed label review.

    Accepted and edited decisions keep the final text. Rejections keep only
    source identity and evidence. Deferrals retain their candidate inside an
    explicitly unapproved pending object, so a mixed review does not destroy
    a suggestion that the person postponed. The source packet and resulting
    workbook are both fingerprinted.
    """
    if not isinstance(artifact, Mapping):
        raise QuestionnaireLabelReviewError(
            "a questionnaire-label receipt needs its proposal artifact"
        )
    item_by_key = {tuple(item["key"]): item for item in items}
    records = []
    for raw in decisions:
        key = tuple(raw.get("key") or ())
        item = item_by_key.get(key)
        action = raw.get("action")
        if item is None or action not in {"accept", "edit", "reject", "defer"}:
            raise QuestionnaireLabelReviewError(
                "a questionnaire-label receipt decision is malformed"
            )
        record = {
            "item_id": item["item_id"],
            "kind": item["kind"],
            "source_dataset": item["source_dataset"],
            "source_variable": item["source_variable"],
            "decision": action,
            "evidence": {
                "document_id": item.get("document_id") or None,
                "page": item.get("page"),
                "question_id": item.get("question_id"),
                "question_text": item.get("question_text") or None,
                "binding_basis": item.get("binding_basis") or None,
                "binding_evidence": item.get("binding_evidence") or None,
                "mapping_basis": item.get("mapping_basis") or None,
                "mapping_evidence": deepcopy(item.get("mapping_evidence")) or None,
                "certainty": item.get("certainty") or None,
                "limitations": deepcopy(item.get("limitations") or []),
            },
        }
        if item["kind"] == "category":
            identity = str(item.get("code_identity") or "")
            record.update({
                "value_kind": identity.partition(":")[0] or None,
                "raw_value_text": str(item.get("raw_value")),
                "code_identity": identity,
            })
            record["evidence"]["questionnaire_option"] = {
                "option_id": item.get("option_id") or None,
                "printed_code": item.get("option_printed_code"),
                "text": item.get("option_text") or None,
            }
        if action == "accept":
            record["final_label"] = item["candidate_text"]
        elif action == "edit":
            record["final_label"] = str(raw.get("label") or "").strip()
        elif action == "defer":
            record["pending_candidate"] = {
                "status": "unapproved_deferred",
                "text": item["candidate_text"],
            }
        records.append(record)

    path = Path(workbook_path)
    current_workbook_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    if (workbook_sha256 is not None
            and current_workbook_sha256 != workbook_sha256):
        raise QuestionnaireLabelReviewError(
            "the workbook changed before its review receipt was written"
        )
    unresolved, conflicts = _sanitized_artifact_issues(artifact)
    return {
        "schema_version": "1.0",
        "survey_id": artifact.get("survey_id"),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "confirmation_source": confirmation_source,
        "proposal_revision": {
            "sha256": hashlib.sha256(
                _canonical_json(dict(artifact)).encode("utf-8")
            ).hexdigest(),
            "input_revision": deepcopy(artifact.get("input_revision") or {}),
        },
        "workbook_revision": {
            "name": path.name,
            "sha256": workbook_sha256 or current_workbook_sha256,
        },
        "counts": {
            name: sum(record["decision"] == name for record in records)
            for name in ("accept", "edit", "reject", "defer")
        },
        "decisions": records,
        "unresolved": unresolved,
        "conflicts": conflicts,
    }


def write_review_receipt(output_dir: Path | str,
                         receipt: Mapping[str, Any]) -> Path:
    """Publish one content-addressed review receipt atomically.

    The digest in the filename makes the record immutable: writing the same
    bytes again is harmless, while any different review receives a new path.
    """
    folder = Path(output_dir)
    folder.mkdir(parents=True, exist_ok=True)
    payload = (_canonical_json(dict(receipt)) + "\n").encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()
    target = folder / f"{REVIEW_RECEIPT_PREFIX}{digest[:20]}.json"
    temporary = folder / f".{target.name}.{uuid.uuid4().hex}.tmp"
    temporary.write_bytes(payload)
    try:
        try:
            os.link(temporary, target)
        except FileExistsError:
            if target.read_bytes() != payload:
                raise QuestionnaireLabelReviewError(
                    "an immutable questionnaire-label receipt path has different content"
                ) from None
    finally:
        temporary.unlink(missing_ok=True)
    return target


def _restore_workbook_snapshot(path: Path, snapshot: bytes,
                               expected_written_sha256: str) -> None:
    """Roll back a review write without overwriting a later human edit."""
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.rollback")
    temporary.write_bytes(snapshot)
    try:
        current = hashlib.sha256(path.read_bytes()).hexdigest()
        if current != expected_written_sha256:
            raise QuestionnaireLabelReviewError(
                "the receipt failed and the workbook changed after the review; "
                "the automatic rollback was stopped to preserve the newer edit"
            )
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _apply_with_receipt(
        workbook_path: Path | str,
        proposals: Mapping[str, Any],
        artifact: Mapping[str, Any] | None,
        items: list[dict],
        decisions: list[dict],
        *,
        confirmation_source: str,
        receipt_dir: Path | str | None,
) -> tuple[dict, dict | None, Path | None]:
    """Commit workbook decisions and their required receipt as one operation."""
    path = Path(workbook_path)
    snapshot = path.read_bytes()
    outcome = workbook_labels.apply_review_decisions(
        path, dict(proposals), decisions
    )
    if artifact is None:
        return outcome, None, None
    try:
        receipt = build_review_receipt(
            artifact, items, decisions, path,
            confirmation_source=confirmation_source,
            workbook_sha256=outcome.get("workbook_sha256"),
        )
        receipt_path = (
            write_review_receipt(receipt_dir, receipt)
            if receipt_dir is not None else None
        )
    except Exception:
        if outcome.get("written"):
            written_sha = outcome.get("workbook_sha256")
            if not isinstance(written_sha, str):
                raise QuestionnaireLabelReviewError(
                    "the review changed the workbook without recording its revision"
                ) from None
            _restore_workbook_snapshot(path, snapshot, written_sha)
        raise
    return outcome, receipt, receipt_path


def review_and_apply(
        workbook_path: Path | str,
        *,
        artifact: Mapping[str, Any] | None = None,
        proposals: Mapping[str, Any] | None = None,
        ask: Callable[[str], str] = input,
        render_table: Callable[[str, list[str], list[list[str]]], None] | None = None,
        say: Callable[[str], None] = print,
        offer_bulk_exact: bool = True,
        apply_all: bool = False,
        is_yes: Callable[[Any], bool] | None = None,
        validate_current: Callable[[], None] | None = None,
        receipt_dir: Path | str | None = None,
        show_items: Callable[[list[dict], list[list[str]]], None] | None = None,
        back_errors: tuple[type[BaseException], ...] = (),
        done: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Review questionnaire labels and apply only the confirmed decisions.

    ``ask``, ``render_table``, ``say`` and ``is_yes`` are injected so the same
    function drives PowerShell, the plain captured log, and deterministic
    tests.  ``apply_all`` is reserved for an already explicit unattended flag;
    it is the authorization and therefore does not ask a second question.
    When ``receipt_dir`` is set, a confirmed review cannot return until its
    immutable evidence receipt has been published there.

    CHANGED (2026-10-02, screens build, option A5): ``show_items(items,
    issues)`` replaces the two tables of each dataset and the issue table
    with one line for each item. ``back_errors`` are the exceptions that
    ``ask`` raises when the person types back (blocks.Back). Back returns
    to the question before: an item to the item before, the first item to
    the "exact" question, the write question to the last item. Each answer
    that back passes is removed, and nothing is written before the typed
    yes of the write question, so back changes no file. At the first
    question of the queue, back goes to the caller.

    CHANGED (2026-10-09, approve all): the first question names the counts
    ("66 labels are proposed: 12 exact, 54 from the documents (9 marked
    unsure).") and takes all, exact (only when an item is exact) or Enter.
    Before, it took exact or Enter, and only when an item was exact. Each
    label offers "all for the N left": the answer all accepts that label
    and every later label with no answer yet. Back undoes an all as one
    answer. The write question counts the accepted labels marked unsure
    (is_unsure). After the typed yes, ``done`` gets the line "Wrote N
    label decisions." (``say`` gets it when ``done`` is None). Nothing is
    written before the typed yes. ``offer_bulk_exact`` False asks no first
    question, as before. ``apply_all`` does not change. Owner,
    2026-10-09: "it asked me to approve each one by one... there should be
    an option to approve all."
    """
    if validate_current is not None:
        validate_current()
    if receipt_dir is not None and artifact is None:
        raise QuestionnaireLabelReviewError(
            "a review receipt requires the questionnaire-label artifact"
        )
    if receipt_dir is not None:
        Path(receipt_dir).mkdir(parents=True, exist_ok=True)
    if proposals is None:
        if artifact is None:
            raise QuestionnaireLabelReviewError("review needs an artifact or proposals")
        proposals = proposals_from_artifact(artifact)
    items = build_review_items(workbook_path, proposals, artifact)
    render = render_table or _default_render
    yes = is_yes or _default_yes

    issues = issue_table_rows(artifact)
    if show_items is not None:
        show_items(items, issues)
    else:
        for group in group_review_items(items):
            flat = [item for variable in group["variables"]
                    for item in variable["items"]]
            render(
                f"Questionnaire labels — {group['dataset']}",
                ["#", "variable", "label for", "proposed label", "confidence"],
                review_table_rows(flat),
            )
            render(
                f"Questionnaire evidence — {group['dataset']}",
                ["#", "exact question", "source", "match", "issues / evidence"],
                review_evidence_rows(flat),
            )
        if issues:
            render(
                "Questionnaire labels needing investigation",
                ["dataset", "variable", "status", "reason", "needed evidence"],
                issues,
            )
    if not items:
        return {
            "status": "nothing_to_review", "confirmed": False,
            "items": [], "decisions": [], "counts": decision_counts([]),
            "workbook_result": None,
        }

    if apply_all:
        # The unattended flag can apply only locally verified, exact,
        # conflict-free evidence. Anything visual, semantic, or limited stays
        # pending for item-level human review.
        decisions = [
            {"key": tuple(item["key"]),
             "action": "accept" if item["bulk_exact"] else "defer"}
            for item in items
        ]
        counts = decision_counts(decisions)
        if not counts["accept"]:
            return {
                "status": "deferred", "confirmed": False,
                "confirmation_source": "apply_all", "items": items,
                "decisions": decisions, "counts": counts,
                "workbook_result": None,
            }
        if validate_current is not None:
            validate_current()
        outcome, receipt, receipt_path = _apply_with_receipt(
            workbook_path, proposals, artifact, items, decisions,
            confirmation_source="apply_all", receipt_dir=receipt_dir,
        )
        return {
            "status": "applied", "confirmed": True,
            "confirmation_source": "apply_all", "items": items,
            "decisions": decisions, "counts": counts,
            "workbook_result": outcome, "review_receipt": receipt,
            "review_receipt_path": receipt_path,
        }

    decisions_by_key: dict[tuple, dict] = {}
    exact = [item for item in items if item["bulk_exact"]]
    # The questions in the order the person answered them, for back:
    # ("first", keys) or ("item", keys), with the keys that the answer
    # decided. CHANGED (2026-10-09, approve all): an all decides many keys
    # with one answer. Back removes the last answer and asks its question
    # again.
    answered: list[tuple[str, list[tuple]]] = []

    def go_back() -> bool:
        """Remove the last answer. False at the first question."""
        if not answered:
            return False
        _, keys = answered.pop()
        for held in keys:
            decisions_by_key.pop(held, None)
        return True

    def accept(chosen: Iterable[Mapping[str, Any]]) -> list[tuple]:
        keys = []
        for decision in decisions_for_all(chosen):
            decisions_by_key[tuple(decision["key"])] = decision
            keys.append(tuple(decision["key"]))
        return keys

    def ask_first() -> None:
        """The first question: all, exact (when an item is exact) or
        Enter. CHANGED (2026-10-09, approve all): it was the exact
        question only."""
        others = [item for item in items if not item["bulk_exact"]]
        unsure = sum(is_unsure(item) for item in others)
        parts = [f"{len(exact):,} exact"] if exact else []
        if others:
            parts.append(f"{len(others):,} from the documents"
                         + (f" ({unsure:,} marked unsure)" if unsure else ""))
        verb = "is" if len(items) == 1 else "are"
        say(f"   {_labels(len(items))} {verb} proposed: {', '.join(parts)}.")
        every = ("the 1 label" if len(items) == 1
                 else f"all {len(items):,}")
        if exact:
            ones = "one" if len(exact) == 1 else "ones"
            prompt = (f"  Type all to accept {every}, exact to accept the "
                      f"{len(exact):,} exact {ones}, or Enter to review each "
                      "label: ")
            again = "   Type all, exact, or press Enter."
        else:
            prompt = (f"  Type all to accept {every}, or Enter to review each "
                      "label: ")
            again = "   Type all or press Enter."
        while True:
            answer = str(ask(prompt) or "").strip().casefold()
            if not answer:
                answered.append(("first", []))
                return
            if answer in ALL_ANSWERS:
                answered.append(("first", accept(items)))
                return
            if exact and answer in EXACT_ANSWERS:
                answered.append(("first", accept(exact)))
                return
            say(again)

    def ask_item(item: Mapping[str, Any]) -> None:
        key = tuple(item["key"])
        subject = item["source_variable"]
        if item["kind"] == "category":
            subject += f" = {item['raw_value']}"
        # CHANGED (2026-10-09, approve all): this label and the later
        # labels with no answer yet, which an all accepts.
        position = next(index for index, held in enumerate(items)
                        if tuple(held["key"]) == key)
        rest = [held for held in items[position:]
                if tuple(held["key"]) not in decisions_by_key]
        offer = (f"all for the {len(rest):,} left, " if len(rest) > 1
                 else "")
        while True:
            while True:
                answer = ask(
                    f"  {item['source_dataset']} / {subject}: "
                    f"[a]ccept, [e]dit, [r]eject, {offer}or Enter to defer: "
                )
                if str(answer or "").strip().casefold() in ALL_ANSWERS:
                    answered.append(("item", accept(rest)))
                    return
                action = parse_review_action(answer)
                if action is not None:
                    break
                say("   Type a, e, r, all, or press Enter to defer." if offer
                    else "   Type a, e, r, or press Enter to defer.")
            decision = {"key": key, "action": action}
            if action == "edit":
                try:
                    while True:
                        text = ask("    Replacement label (Enter cancels the edit): ")
                        if not str(text or "").strip():
                            decision = {"key": key, "action": "defer"}
                            break
                        edited_text = str(text).strip()
                        problem = _edited_label_problem(item, edited_text)
                        if problem is not None:
                            say(f"   {problem}")
                            continue
                        decision["label"] = edited_text
                        break
                except tuple(back_errors) or ():
                    # Back at the replacement label asks the item again.
                    continue
            decisions_by_key[key] = decision
            answered.append(("item", [key]))
            return

    def next_question() -> tuple[str, Mapping[str, Any] | None] | None:
        """The first question with no answer, in the order of the queue.
        CHANGED (2026-10-09, approve all): the first question comes with
        no exact item too."""
        if offer_bulk_exact and not any(
                kind == "first" for kind, _ in answered):
            return ("first", None)
        for item in items:
            if tuple(item["key"]) not in decisions_by_key:
                return ("item", item)
        return None

    catch = tuple(back_errors) or ()
    while True:
        try:
            while True:
                question = next_question()
                if question is None:
                    break
                try:
                    if question[0] == "first":
                        ask_first()
                    else:
                        ask_item(question[1])
                except catch:
                    # Back: the answer before goes, and its question asks
                    # again. At the first question, back goes to the
                    # caller.
                    if not go_back():
                        raise
        except (EOFError, OSError):
            say("   nothing written: no keyboard. The label proposals wait for review.")
            return {
                "status": "no_keyboard", "confirmed": False,
                "items": items, "decisions": [], "counts": decision_counts([]),
                "workbook_result": None,
            }

        decisions = [decisions_by_key[tuple(item["key"])] for item in items]
        counts = decision_counts(decisions)
        if not (counts["accept"] or counts["edit"] or counts["reject"]):
            say("   nothing written: every label was deferred.")
            return {
                "status": "deferred", "confirmed": False,
                "items": items, "decisions": decisions, "counts": counts,
                "workbook_result": None,
            }

        # CHANGED (2026-10-09, approve all): the accepted labels marked
        # unsure, when there are any.
        unsure = sum(decisions_by_key[tuple(item["key"])]["action"] == "accept"
                     and is_unsure(item) for item in items)
        marked = f" ({unsure:,} of them marked unsure)" if unsure else ""
        say(
            "   Ready to record "
            f"{counts['accept']} accepted{marked}, {counts['edit']} edited, "
            f"{counts['reject']} rejected, and {counts['defer']} deferred label(s)."
        )
        try:
            answer = ask("  Type yes to write these label decisions: ")
        except (EOFError, OSError):
            say("   nothing written: no keyboard. The label proposals wait for review.")
            return {
                "status": "no_keyboard", "confirmed": False,
                "items": items, "decisions": decisions, "counts": counts,
                "workbook_result": None,
            }
        except catch:
            # Back at the write question: the last answer goes, and its
            # question asks again. Nothing was written.
            go_back()
            continue
        break
    if not yes(answer):
        say("   nothing written.")
        return {
            "status": "not_confirmed", "confirmed": False,
            "items": items, "decisions": decisions, "counts": counts,
            "workbook_result": None,
        }

    if validate_current is not None:
        validate_current()
    outcome, receipt, receipt_path = _apply_with_receipt(
        workbook_path, proposals, artifact, items, decisions,
        confirmation_source="typed_yes", receipt_dir=receipt_dir,
    )
    # CHANGED (2026-10-09, approve all): one line after the write.
    written = counts["accept"] + counts["edit"] + counts["reject"]
    line = f"Wrote {written:,} label decision{'' if written == 1 else 's'}."
    if done is not None:
        done(line)
    else:
        say("   " + line)
    return {
        "status": "applied", "confirmed": True,
        "confirmation_source": "typed_yes", "items": items,
        "decisions": decisions, "counts": counts,
        "workbook_result": outcome, "review_receipt": receipt,
        "review_receipt_path": receipt_path,
    }
