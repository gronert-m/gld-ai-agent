"""Compare complete profile inventories, then page their cited evidence.

Exact names join variables; matching names do not establish equal meaning.
Declared value-label domains and observed category domains stay distinct.
"""
from __future__ import annotations

import json
import math
from numbers import Real

MAX_RESPONSE_CHARS = 18_000
MAX_LIMIT = 100
RELATIVE_TOLERANCE = 1e-12
ABSOLUTE_TOLERANCE = 1e-12
SCHEMA_FIELDS = ("label", "label_source", "storage_type", "display_format", "value_label_name")
STATISTICS_FIELDS = ("total_obs", "nonmissing", "missing", "distinct_nonmissing", "mean", "min", "max")
COUNT_FIELDS = {"total_obs", "nonmissing", "missing", "distinct_nonmissing", "n_obs"}
FILTERS = {"differences", "all", "current_only", "reference_only", "changed", "unchanged"}


def _number(value) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value)


def _family(storage) -> str:
    if not isinstance(storage, str) or not storage:
        return "unknown"
    text = storage.lower()
    if text.startswith("str") or text in {"string", "character", "text"}:
        return "string"
    if text in {"byte", "int", "long", "float", "double", "numeric", "number",
                "integer", "int8", "int16", "int32", "int64", "float32", "float64"}:
        return "numeric"
    return "unknown"


def _known(record: dict, field: str) -> bool:
    if field not in record or record[field] is None:
        return False
    return not (field == "label_source" and record[field] in {"", "unspecified"})


def _values(current, reference) -> dict:
    return {"current": current, "reference": reference}


def _statistics(current: dict, reference: dict) -> tuple[list, list, dict]:
    left, right = current.get("statistics") or {}, reference.get("statistics") or {}
    changes, unavailable = [], []
    current_family = _family(current.get("storage_type"))
    reference_family = _family(reference.get("storage_type"))
    types = {"current_family": current_family, "reference_family": reference_family,
             "same_storage_type": current.get("storage_type") == reference.get("storage_type"),
             "numeric_statistics_comparable": current_family == reference_family == "numeric"}
    for field in STATISTICS_FIELDS:
        a, b = left.get(field), right.get(field)
        reason = ""
        if not (_number(a) and _number(b)):
            reason = "numeric statistic unavailable in one or both sources"
        elif field not in COUNT_FIELDS and not types["numeric_statistics_comparable"]:
            reason = "numeric distributions require numeric storage on both sides"
        if reason:
            unavailable.append({"field": field, **_values(a, b), "reason": reason})
            continue
        equal = a == b if field in COUNT_FIELDS else math.isclose(
            a, b, rel_tol=RELATIVE_TOLERANCE, abs_tol=ABSOLUTE_TOLERANCE)
        if not equal:
            changes.append({"field": field, **_values(a, b), "delta": a - b})
    rates = []
    for stats in (left, right):
        missing, total = stats.get("missing"), stats.get("total_obs")
        rates.append(100 * missing / total
                     if _number(missing) and _number(total) and total > 0 and 0 <= missing <= total
                     else None)
    if all(rate is not None for rate in rates):
        if not math.isclose(rates[0], rates[1], rel_tol=RELATIVE_TOLERANCE,
                            abs_tol=ABSOLUTE_TOLERANCE):
            changes.append({"field": "missing_rate", **_values(*rates),
                            "delta": rates[0] - rates[1], "unit": "percentage_points"})
    else:
        unavailable.append({"field": "missing_rate", **_values(*rates),
                            "reason": "a positive total_obs and valid missing count are required on both sides"})
    return changes, unavailable, types


def _categories_available(profile: dict, variable: dict | None) -> bool:
    if variable is None:
        return True
    if "categories_available" in variable:
        return variable["categories_available"] is True
    if profile.get("category_basis") == "defined_labels":
        return isinstance(variable.get("categories"), dict)
    return bool(variable.get("categories"))


def _category_rows(name: str, current_profile: dict, reference_profile: dict,
                   current: dict | None, reference: dict | None) -> tuple[list, dict, str]:
    left, right = (current or {}).get("categories") or {}, (reference or {}).get("categories") or {}
    basis = current_profile.get("category_basis")
    other_basis = reference_profile.get("category_basis")
    reason = ""
    if basis not in {"observed_codes", "defined_labels"} or other_basis not in {"observed_codes", "defined_labels"}:
        reason = "category coverage unavailable in one or both sources"
    elif basis != other_basis:
        reason = "declared value-label definitions and observed codes cover different domains"
    elif not (_categories_available(current_profile, current) and
              _categories_available(reference_profile, reference)):
        reason = "this variable's exported category coverage is unavailable"
    elif current is not None and reference is not None:
        current_family = _family(current.get("storage_type"))
        reference_family = _family(reference.get("storage_type"))
        if "unknown" in {current_family, reference_family}:
            reason = "category code types cannot be compared because storage type is unavailable"
        elif current_family != reference_family:
            reason = "numeric and string storage give category codes different domains"
    counts = {key: 0 for key in ("current_only", "reference_only", "changed", "unchanged", "unavailable")}
    rows = []
    for code in sorted(left.keys() | right.keys()):
        a, b = left.get(code), right.get(code)
        missing = []
        changes = []
        if reason:
            status = "unavailable"
        elif a is None:
            status = "reference_only"
        elif b is None:
            status = "current_only"
        else:
            for field in ("label", "label_source"):
                if not (_known(a, field) and _known(b, field)):
                    missing.append(field)
                elif a[field] != b[field]:
                    changes.append({"field": field, **_values(a[field], b[field])})
            if _number(a.get("n_obs")) and _number(b.get("n_obs")):
                if a["n_obs"] != b["n_obs"]:
                    changes.append({"field": "n_obs", **_values(a["n_obs"], b["n_obs"]),
                                    "delta": a["n_obs"] - b["n_obs"]})
            elif basis == "observed_codes":
                missing.append("n_obs")
            status = "changed" if changes else "unchanged"
        counts[status] += 1
        shown = (a or b).get("code", code)
        row = {"type": "category", "variable": name, "code": shown,
               "canonical_code": code, "status": status, "changes": changes,
               "current": a, "reference": b,
               "comparison_complete": not reason and not missing}
        if reason:
            row["unavailable_reason"] = reason
        if missing:
            row["unavailable_fields"] = missing
        rows.append(row)
    return rows, counts, reason


def _status_matches(row: dict, status: str) -> bool:
    value = row["status"]
    if status == "all":
        return True
    if status == "differences":
        return value not in {"unchanged", "shared_unchanged"} or not row["comparison_complete"]
    if status == "changed":
        return value in {"changed", "shared_changed"}
    if status == "unchanged":
        return value in {"unchanged", "shared_unchanged"}
    return value == status


def _clip(value, width: int, path: str, clipped: list):
    if isinstance(value, str):
        if len(value) > width:
            clipped.append(path)
            return value[:width]
        return value
    if isinstance(value, dict):
        pairs = list(value.items())
        if len(pairs) > 24:
            clipped.append(path)
        return {str(key)[:100]: _clip(item, width, f"{path}.{key}", clipped)
                for key, item in pairs[:24]}
    if isinstance(value, (list, tuple)):
        if len(value) > 24:
            clipped.append(path)
        return [_clip(item, width, f"{path}[{index}]", clipped)
                for index, item in enumerate(value[:24])]
    if isinstance(value, Real):
        return value if math.isfinite(value) else None
    if value is None or isinstance(value, bool):
        return value
    return str(value)[:width]


def _size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False))


def _source_notes(profile: dict) -> dict:
    notes = profile.get("notes") or []
    if not isinstance(notes, (list, tuple)):
        notes = [notes]
    return {"notes": [str(note)[:150] for note in notes[:3]],
            "truncated": len(notes) > 3 or any(len(str(note)) > 150 for note in notes[:3])}


def compare_profiles(current: dict, reference: dict, *, query: str = "",
                     status: str = "differences", offset: int = 0,
                     limit: int = 30) -> dict:
    """Compare all variables/categories before filtering and paging evidence."""
    if not isinstance(query, str) or len(query) > 500:
        return {"status": "error", "error": "query must be a string of at most 500 characters"}
    if not isinstance(status, str) or status not in FILTERS:
        return {"status": "error", "error": "unsupported comparison status filter"}
    if (isinstance(offset, bool) or not isinstance(offset, int) or offset < 0 or
            isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT):
        return {"status": "error", "error": "offset must be a nonnegative integer; limit must be an integer from 1 to 100"}
    if not (isinstance(current, dict) and isinstance(reference, dict)
            and isinstance(current.get("variables"), dict)
            and isinstance(reference.get("variables"), dict)):
        return {"status": "error", "error": "both profiles must contain complete variable inventories"}
    left, right = current["variables"], reference["variables"]
    if not all(isinstance(name, str) and isinstance(record, dict)
               for name, record in list(left.items()) + list(right.items())):
        return {"status": "error", "error": "variable inventories must map exact names to profile objects"}
    union = sorted(left.keys() | right.keys())
    common = left.keys() & right.keys()
    summary = {"current_variables": len(left), "reference_variables": len(right),
               "common_variables": len(common), "union_variables": len(union),
               "overlap_percent": 100 * len(common) / len(union) if union else None,
               "current_only": 0, "reference_only": 0, "shared_changed": 0, "shared_unchanged": 0,
               "schema_changed_variables": 0, "statistics_changed_variables": 0,
               "categories_changed_variables": 0, "incomplete_variables": 0,
               "category_status_counts": {key: 0 for key in
                                          ("current_only", "reference_only", "changed", "unchanged", "unavailable")}}
    rows = []
    for name in union:
        a, b = left.get(name), right.get(name)
        categories, category_counts, category_reason = _category_rows(name, current, reference, a, b)
        schema_changes, schema_unavailable, statistics_changes, statistics_unavailable = [], [], [], []
        types = None
        if a is None:
            variable_status = "reference_only"
        elif b is None:
            variable_status = "current_only"
        else:
            for field in SCHEMA_FIELDS:
                if not (_known(a, field) and _known(b, field)):
                    schema_unavailable.append({"field": field, **_values(a.get(field), b.get(field)),
                                               "reason": "field or provenance unavailable in one or both sources"})
                elif a[field] != b[field]:
                    schema_changes.append({"field": field, **_values(a[field], b[field])})
            statistics_changes, statistics_unavailable, types = _statistics(a, b)
            category_changed = any(category_counts[key] for key in ("current_only", "reference_only", "changed"))
            variable_status = "shared_changed" if schema_changes or statistics_changes or category_changed else "shared_unchanged"
            summary["schema_changed_variables"] += bool(schema_changes)
            summary["statistics_changed_variables"] += bool(statistics_changes)
            summary["categories_changed_variables"] += category_changed
        complete = not (schema_unavailable or statistics_unavailable or category_reason
                        or any(not row["comparison_complete"] for row in categories))
        summary[variable_status] += 1
        summary["incomplete_variables"] += not complete
        for key, count in category_counts.items():
            summary["category_status_counts"][key] += count
        row = {"type": "variable", "variable": name, "status": variable_status,
               "comparison_complete": complete,
               "current_citation": (a or {}).get("citation"),
               "reference_citation": (b or {}).get("citation"),
               "current_label": (a or {}).get("label"), "reference_label": (b or {}).get("label"),
               "current_schema": {field: a.get(field) for field in SCHEMA_FIELDS} if a is not None else None,
               "reference_schema": {field: b.get(field) for field in SCHEMA_FIELDS} if b is not None else None,
               "schema_changes": schema_changes, "schema_unavailable": schema_unavailable,
               "statistics_changes": statistics_changes, "statistics_unavailable": statistics_unavailable,
               "category_counts": category_counts}
        if types:
            row["type_comparison"] = types
        if category_reason:
            row["categories_unavailable_reason"] = category_reason
        base_search = " ".join(str(value or "") for value in (name, (a or {}).get("label"), (b or {}).get("label")))
        category_search = " ".join(str(entry.get("label") or "")
                                   for record in (a or {}, b or {})
                                   for entry in (record.get("categories") or {}).values())
        row["_search"] = f"{base_search} {category_search}"
        rows.append(row)
        for detail in categories:
            detail["_search"] = " ".join((base_search, str(detail["code"]),
                                            str((detail["current"] or {}).get("label") or ""),
                                            str((detail["reference"] or {}).get("label") or "")))
            rows.append(detail)
    summary["coverage_complete"] = summary["incomplete_variables"] == 0
    summary["no_detected_changes"] = not any(summary[key] for key in ("current_only", "reference_only", "shared_changed"))
    summary["no_changes"] = summary["no_detected_changes"] and summary["coverage_complete"]
    selected = [row for row in rows if _status_matches(row, status)
                and (not query or query.casefold() in row["_search"].casefold())]
    result = {"status": "ok", "summary": summary,
              "filters": {"query": query, "status": status}, "total_items": len(rows),
              "matched_items": len(selected), "offset": offset, "returned": 0,
              "next_offset": None, "items": [], "truncated": False,
              "source_notes": {"current": _source_notes(current), "reference": _source_notes(reference)},
              "comparison_policy": {"variable_join": "exact case-sensitive name; no rename inference",
                                    "count_comparison": "exact", "numeric_distribution_relative_tolerance": RELATIVE_TOLERANCE,
                                    "numeric_distribution_absolute_tolerance": ABSOLUTE_TOLERANCE,
                                    "source_kind": _values((current.get("source") or {}).get("kind"),
                                                           (reference.get("source") or {}).get("kind")),
                                    "category_basis": _values(current.get("category_basis"), reference.get("category_basis"))},
              "notes": ["This compares profiles and metadata, not observation values or semantic equivalence.",
                        "shared_unchanged means no detected change in comparable fields; comparison_complete identifies unavailable coverage.",
                        "Counts describe the full inventories before query, status filtering, or evidence pagination."]}
    for position in range(offset, min(len(selected), offset + limit)):
        raw = {key: value for key, value in selected[position].items() if key != "_search"}
        width = 400
        while True:
            paths = []
            item = _clip(raw, width, "item", paths)
            if paths:
                item.update(item_clipped=True, clipped_fields=[path[:120] for path in paths[:20]])
            if _size(result) + _size(item) + 200 <= MAX_RESPONSE_CHARS:
                result["items"].append(item)
                result["truncated"] |= bool(paths)
                break
            if result["items"] or width <= 25:
                break
            width //= 2
        if not result["items"] or len(result["items"]) < position - offset + 1:
            break
    result["returned"] = len(result["items"])
    following = offset + result["returned"]
    if following < len(selected):
        result.update(next_offset=following, truncated=True)
    if result["truncated"]:
        result["status"] = "partial"
    return result
