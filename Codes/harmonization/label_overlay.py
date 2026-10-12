"""Apply reviewed raw-label evidence to an assembled profile.

The assembled dataset remains the source of all statistics.  This module only
adds labels from the separate harmonization-prep review artifact, and only
through exact source-to-output lineage.  A label carried by ``assembled.dta``
wins unless its exact source label was rejected or multiple contributors have
conflicting or incomplete reviewed meaning.  Conflicting reviewed labels are
reported and never selected by guessing.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping, Sequence


PROVENANCE_ORDER = {
    "source_data": 0,
    "exact_recovery": 1,
    "human_reviewed": 2,
    "model_proposal_sure": 3,
    "model_proposal_unsure": 4,
}

_MULTI_ORIGIN_WITHHOLD_ISSUES = {
    "conflicting_reviewed_labels",
    "incomplete_reviewed_label_coverage",
}


class LabelOverlayError(ValueError):
    """The reviewed-label artifact or lineage has an invalid shape."""


def _normalize(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


def _real_variable_label(variable: str, label: Any) -> bool:
    # Keep this dependency local.  The payload builder already exposes the
    # varprofile folder, but unit callers can import this module on its own.
    try:
        import category_labels  # noqa: PLC0415
        return bool(category_labels.is_real_variable_label(variable, label))
    except ImportError:
        text = str(label or "").strip()
        folded_name = "".join(char for char in variable.casefold()
                              if char.isalnum())
        folded_label = "".join(char for char in text.casefold()
                               if char.isalnum())
        return bool(text and folded_label != folded_name)


def _real_value_label(raw_value: Any, label: Any) -> bool:
    try:
        import category_labels  # noqa: PLC0415
        return bool(str(label or "").strip()
                    and not category_labels.is_value_as_label(raw_value, label))
    except ImportError:
        return bool(str(label or "").strip()
                    and _normalize(raw_value) != _normalize(label))


def _code_identity(value: Any, kind: str) -> str:
    try:
        import reviewed_labels  # noqa: PLC0415
        return str(reviewed_labels.code_identity(value, kind))
    except (ImportError, AttributeError):
        # The normal application path always has reviewed_labels.  This branch
        # keeps a clear error instead of silently matching a code approximately.
        raise LabelOverlayError(
            "The typed category-identity helper is unavailable."
        ) from None


def _artifact_index(artifact: Mapping[str, Any]) \
        -> dict[tuple[str, str], dict[str, Any]]:
    variables = artifact.get("variables")
    if artifact.get("status") == "missing":
        if variables not in ([], None):
            raise LabelOverlayError("A missing reviewed-label artifact has entries.")
        return {}
    if artifact.get("status") != "ready" or not isinstance(variables, list):
        raise LabelOverlayError("The reviewed-label artifact is malformed.")
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for raw in variables:
        if not isinstance(raw, Mapping):
            raise LabelOverlayError("A reviewed-label entry is malformed.")
        dataset = raw.get("source_dataset")
        variable = raw.get("source_variable")
        key = (dataset, variable)
        if (not isinstance(dataset, str) or not dataset
                or not isinstance(variable, str) or not variable
                or key in result):
            raise LabelOverlayError("Reviewed-label source identities are invalid.")
        result[(dataset, variable)] = dict(raw)
    return result


def _origins(lineage: Mapping[str, Sequence[Mapping[str, str]]],
             variable: str) -> list[tuple[str, str, bool]]:
    raw = lineage.get(variable) or []
    found: list[tuple[str, str, bool]] = []
    positions: dict[tuple[str, str], int] = {}
    for origin in raw:
        if not isinstance(origin, Mapping):
            raise LabelOverlayError("An assembly-lineage origin is malformed.")
        dataset, source = origin.get("dataset"), origin.get("variable")
        if not isinstance(dataset, str) or not dataset \
                or not isinstance(source, str) or not source:
            raise LabelOverlayError("An assembly-lineage identity is invalid.")
        key = (dataset, source)
        value_identity = origin.get("value_identity", "unchanged")
        if value_identity not in {"unchanged", "transformed"}:
            raise LabelOverlayError(
                "An assembly-lineage value identity is invalid."
            )
        value_safe = value_identity == "unchanged"
        if key in positions:
            place = positions[key]
            prior = found[place]
            found[place] = (prior[0], prior[1], prior[2] and value_safe)
        else:
            positions[key] = len(found)
            found.append((dataset, source, value_safe))
    return found


def _candidate(label: Mapping[str, Any], identity: tuple[str, str]) \
        -> dict[str, Any] | None:
    text, provenance = label.get("text"), label.get("provenance")
    if not isinstance(text, str) or not text.strip():
        return None
    if provenance not in PROVENANCE_ORDER:
        raise LabelOverlayError("A reviewed label has unknown provenance.")
    return {
        "text": text.strip(),
        "provenance": str(provenance),
        "rank": PROVENANCE_ORDER[str(provenance)],
        "identity": identity,
    }


def _choose(candidates: Sequence[Mapping[str, Any]],
            expected_identities: set[tuple[str, str]] | None = None) \
        -> tuple[dict[str, Any] | None, list[str]]:
    if not candidates:
        if expected_identities is not None and len(expected_identities) > 1:
            return None, ["incomplete_reviewed_label_coverage"]
        return None, []
    if expected_identities is not None and {
            tuple(item["identity"]) for item in candidates
    } != expected_identities:
        return None, ["incomplete_reviewed_label_coverage"]
    # Provenance ranks attribution after agreement; it is never permission
    # to discard a different meaning carried by another appended/merged
    # contributor.
    texts = {_normalize(item["text"]) for item in candidates}
    if len(texts) != 1:
        return None, ["conflicting_reviewed_labels"]
    rank = min(int(item["rank"]) for item in candidates)
    leading = [dict(item) for item in candidates if int(item["rank"]) == rank]
    chosen = sorted(leading, key=lambda item: (
        str(item["identity"][0]).casefold(),
        str(item["identity"][1]).casefold(),
        str(item["text"]).casefold(),
    ))[0]
    return chosen, []


def _withhold_assembled_label(
    origins: Sequence[tuple[str, str, bool]],
    issues: Sequence[str],
) -> bool:
    """Whether an inherited assembled label has ambiguous source meaning."""
    return len(origins) > 1 and bool(
        _MULTI_ORIGIN_WITHHOLD_ISSUES.intersection(issues)
    )


def reviewed_code_identities(
    artifact: Mapping[str, Any],
    lineage: Mapping[str, Sequence[Mapping[str, str]]],
    variable: str,
    kind: str,
) -> set[str]:
    """Typed codes whose reviewed meaning is exact and nonconflicting."""
    return reviewed_code_assessment(
        artifact, lineage, variable, kind
    )["accepted"]


def reviewed_code_assessment(
    artifact: Mapping[str, Any],
    lineage: Mapping[str, Sequence[Mapping[str, str]]],
    variable: str,
    kind: str,
) -> dict[str, Any]:
    """Return safe enumeration codes and code-level conflict flags.

    The conflict flag deliberately carries no raw string code.  This lets a
    withheld free-text profile tell the agent that reviewed meanings disagree
    without disclosing the values that the privacy boundary withheld.
    """
    if kind not in {"numeric", "string"}:
        raise LabelOverlayError("A categorical profile has an invalid kind.")
    index = _artifact_index(artifact)
    overlay_missing = artifact.get("status") == "missing"
    grouped: dict[str, list[dict[str, Any]]] = {}
    rejected: set[str] = set()
    origins = _origins(lineage, variable)
    expected = None if overlay_missing else {
        (dataset, source) for dataset, source, value_safe in origins
        if value_safe
    }
    for dataset, source, value_safe in origins:
        if not value_safe:
            continue
        identity = (dataset, source)
        entry = index.get(identity) or {}
        for tombstone in entry.get("rejected_value_labels") or []:
            if not isinstance(tombstone, Mapping) \
                    or tombstone.get("value_kind") != kind:
                continue
            code = tombstone.get("code_identity")
            if not isinstance(code, str):
                raise LabelOverlayError(
                    "A rejected category identity is malformed."
                )
            rejected.add(code)
        for label in entry.get("value_labels") or []:
            if not isinstance(label, Mapping) or label.get("value_kind") != kind:
                continue
            code = label.get("code_identity")
            if not isinstance(code, str):
                raise LabelOverlayError("A reviewed category identity is malformed.")
            found = _candidate(label, identity)
            if found is not None:
                grouped.setdefault(code, []).append(found)
    accepted = set()
    found_issues: set[str] = set()
    for code, candidates in grouped.items():
        if code in rejected:
            found_issues.add("reviewed_label_rejected")
            continue
        selected, issues = _choose(candidates, expected)
        if selected is not None:
            accepted.add(code)
        found_issues.update(issues)
    if expected is not None and len(expected) > 1 and not grouped:
        found_issues.add("incomplete_reviewed_label_coverage")
    if rejected:
        found_issues.add("reviewed_label_rejected")
    return {
        "accepted": accepted,
        "issues": sorted(found_issues),
    }


def apply_reviewed_labels(
    columns: Sequence[Mapping[str, Any]],
    categories: Sequence[Mapping[str, Any]],
    artifact: Mapping[str, Any],
    lineage: Mapping[str, Sequence[Mapping[str, str]]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return profile copies with effective labels and honest provenance.

    ``lineage`` is the only bridge from a raw workbook identity to an
    assembled column.  An entry with the same variable name in a dataset that
    did not contribute to that column is therefore invisible here.
    """
    index = _artifact_index(artifact)
    overlay_missing = artifact.get("status") == "missing"
    output_columns: list[dict[str, Any]] = []
    by_variable: dict[str, list[tuple[str, str, bool]]] = {}

    for raw in columns:
        row = deepcopy(dict(raw))
        variable = row.get("variable")
        if not isinstance(variable, str) or not variable:
            raise LabelOverlayError("An assembled profile column has no identity.")
        origins = _origins(lineage, variable)
        by_variable[variable] = origins
        candidates = []
        rejected = False
        for dataset, source, _ in origins:
            identity = (dataset, source)
            entry = index.get(identity) or {}
            marker = entry.get("variable_label_rejected", False)
            if not isinstance(marker, bool):
                raise LabelOverlayError(
                    "A reviewed variable-label rejection is malformed."
                )
            rejected = rejected or marker is True
            label = entry.get("variable_label")
            if isinstance(label, Mapping):
                found = _candidate(label, identity)
                if found is not None:
                    candidates.append(found)
        expected = None if overlay_missing else {
            (dataset, source) for dataset, source, _ in origins
        }
        selected, issues = _choose(candidates, expected)
        if selected is not None and not _real_variable_label(
                variable, selected["text"]):
            selected = None
            issues.append("reviewed_label_repeats_assembled_name")
        if rejected:
            selected = None
            issues.append("reviewed_label_rejected")

        source = str(row.get("variable_label") or "")
        source_is_real = _real_variable_label(variable, source)
        reviewed = selected["text"] if selected is not None else None
        if rejected:
            effective = ""
            label_source = "rejected"
            status = "rejected"
        elif source_is_real and not _withhold_assembled_label(origins, issues):
            effective = source
            label_source = "assembled_data"
            status = "source"
            if reviewed is not None and _normalize(reviewed) != _normalize(source):
                issues.append("reviewed_label_differs_from_assembled_source")
        elif selected is not None:
            effective = reviewed
            label_source = selected["provenance"]
            status = "accepted"
        else:
            effective = ""
            label_source = "conflict" if "conflicting_reviewed_labels" in issues \
                else "missing"
            status = label_source

        row.update({
            "source_variable_label": source,
            "reviewed_variable_label": reviewed,
            "effective_variable_label": effective,
            "variable_label": effective,
            "variable_label_source": label_source,
            "label_review_status": status,
            "label_issues": sorted(set(issues)),
        })
        output_columns.append(row)

    output_categories: list[dict[str, Any]] = []
    for raw in categories:
        profile = deepcopy(dict(raw))
        variable, kind = profile.get("variable"), profile.get("kind")
        if not isinstance(variable, str) or variable not in by_variable \
                or kind not in {"numeric", "string"}:
            raise LabelOverlayError("A categorical profile has an invalid identity.")
        values = profile.get("values")
        if not isinstance(values, list):
            raise LabelOverlayError("A categorical profile has invalid values.")
        enriched = []
        for raw_value in values:
            if not isinstance(raw_value, Mapping):
                raise LabelOverlayError("A categorical value is malformed.")
            value = deepcopy(dict(raw_value))
            code = _code_identity(value.get("raw_value"), str(kind))
            candidates = []
            rejected = False
            for dataset, source, value_safe in by_variable[variable]:
                if not value_safe:
                    continue
                identity = (dataset, source)
                entry = index.get(identity) or {}
                for tombstone in entry.get("rejected_value_labels") or []:
                    if not isinstance(tombstone, Mapping) \
                            or tombstone.get("value_kind") != kind \
                            or tombstone.get("code_identity") != code:
                        continue
                    rejected = True
                for label in entry.get("value_labels") or []:
                    if not isinstance(label, Mapping) \
                            or label.get("code_identity") != code:
                        continue
                    found = _candidate(label, identity)
                    if found is not None:
                        candidates.append(found)
            expected = None if overlay_missing else {
                (dataset, source)
                for dataset, source, value_safe in by_variable[variable]
                if value_safe
            }
            selected, issues = _choose(candidates, expected)
            if rejected:
                selected = None
                issues.append("reviewed_label_rejected")
            source = str(value.get("value_label") or "")
            source_is_real = _real_value_label(value.get("raw_value"), source)
            reviewed = selected["text"] if selected is not None else None
            if rejected:
                effective = ""
                label_source = "rejected"
                status = "rejected"
            elif source_is_real and not _withhold_assembled_label(
                    by_variable[variable], issues):
                effective = source
                label_source = "assembled_data"
                status = "source"
                if reviewed is not None and _normalize(reviewed) != _normalize(source):
                    issues.append("reviewed_label_differs_from_assembled_source")
            elif selected is not None:
                effective = reviewed
                label_source = selected["provenance"]
                status = "accepted"
            else:
                effective = ""
                label_source = "conflict" if "conflicting_reviewed_labels" in issues \
                    else "missing"
                status = label_source
            value.update({
                "value_kind": kind,
                "code_identity": code,
                "source_value_label": source,
                "reviewed_value_label": reviewed,
                "effective_value_label": effective,
                "value_label": effective,
                "value_label_source": label_source,
                "label_review_status": status,
                "label_issues": sorted(set(issues)),
            })
            enriched.append(value)
        profile["values"] = enriched
        output_categories.append(profile)
    return output_columns, output_categories


__all__ = [
    "LabelOverlayError",
    "PROVENANCE_ORDER",
    "apply_reviewed_labels",
    "reviewed_code_assessment",
    "reviewed_code_identities",
]
