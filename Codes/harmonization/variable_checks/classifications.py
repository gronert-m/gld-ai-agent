"""Versioned ISIC and ISCO family checks."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .classification_universe import (FORMATS, candidate_series,
                                      load_reference, profile_formats)
from .common import (CheckError, code_key, column, domain_faults, flag,
                     map_codes, mismatch_count, numeric, present, result,
                     universe_mask)


_ISIC_REVISIONS = {"isic_2", "isic_3", "isic_3.1", "isic_4"}
_ISCO_REVISIONS = {"isco_1968", "isco_1988", "isco_2008"}


def _text(series: pd.Series) -> pd.Series:
    text = series.astype("string").fillna("").str.strip()
    if pd.api.types.is_numeric_dtype(series.dtype):
        numbers = pd.to_numeric(series, errors="coerce")
        integer_like = numbers.notna() & np.isclose(numbers % 1, 0)
        text.loc[integer_like] = numbers.loc[integer_like] \
            .astype("Int64").astype("string")
    return text


def _target(args: dict[str, Any]) -> str:
    return str(args.get("_target_variable") or "")


def _require_revision(args: dict[str, Any], allowed: set[str], family: str) -> str:
    revision = str(args.get("revision") or "")
    if revision not in allowed:
        raise CheckError(f"revision must name a supported {family} revision")
    return revision


def _text_mismatch(left: pd.Series, right: pd.Series,
                   mask: pd.Series) -> int:
    """Compare classification codes as exact strings, including zeroes."""
    use = mask & present(left) & present(right)
    return int((_text(left)[use] != _text(right)[use]).sum())


def _version_check(frame: pd.DataFrame, args: dict[str, Any], *,
                   family: str, allowed: set[str]) -> dict[str, Any]:
    output = column(frame, args.get("output"), "output")
    declared = _require_revision(args, allowed, family)
    values = _text(output)
    use = present(output)
    invalid = int((use & ~values.isin(allowed)).sum())
    disagreements = int((use & values.ne(declared)).sum())
    distinct = int(values[use].nunique())
    linked = [column(frame, name, "linked output")
              for name in (args.get("linked_outputs") or [])]
    any_linked = any(bool(present(series).any()) for series in linked)
    linked_presence_fault = 0
    if linked:
        linked_presence_fault = int((any_linked and not bool(use.all()))
                                    or (not any_linked and bool(use.any())))
    flags: list[dict[str, str]] = []
    if invalid or disagreements or distinct > 1:
        flags.append(flag("revision_value",
                          f"{family} version is invalid, inconsistent, or differs from the declared revision",
                          "error"))
    if linked_presence_fault:
        flags.append(flag("revision_presence",
                          f"{family} version presence disagrees with the linked standardized outputs",
                          "error"))
    counts = {"rows": len(frame), "populated": int(use.sum()),
              "invalid": invalid, "distinct_revisions": distinct,
              "declared_revision_disagreements": disagreements,
              "linked_output_count": len(linked),
              "linked_presence_fault": linked_presence_fault}
    source_name = str(args.get("source") or "")
    if not source_name:
        return result(
            f"Checked the {family} revision token, invariance, and linked-output presence.",
            counts, flags, review=not bool(linked))

    family_key = family.lower()
    source = column(frame, source_name, "source")
    scope = universe_mask(frame, args.get("universe"))
    profile = profile_formats(source, family_key, mask=scope)
    counts.update(profile["counts"])
    source_use = profile["use"]
    source_text = profile["source_text"]
    crosswalk_column = str(args.get("crosswalk_column") or "")
    crosswalk_rows = args.get("crosswalk") or []
    if crosswalk_column and crosswalk_rows:
        raise CheckError("use crosswalk_column or crosswalk rows, not both")
    has_crosswalk = bool(crosswalk_column or crosswalk_rows)
    semantic_review = not has_crosswalk
    if has_crosswalk:
        if crosswalk_column:
            target = column(frame, crosswalk_column, "crosswalk_column")
            covered = present(target)
            duplicate_rows = 0
        else:
            keys = [code_key(row["raw"]) for row in crosswalk_rows]
            duplicate_rows = len(keys) - len(set(keys))
            mapping = {code_key(row["raw"]): row["target"]
                       for row in crosswalk_rows}
            covered = source.map(lambda value: code_key(value) in mapping)
            target = source.map(
                lambda value: mapping.get(code_key(value), np.nan))
        target_text = _text(target)
        target_present = present(target)
        valid_target = target_present & target_text.isin(
            profile["universes"][declared])
        missing = int((source_use & ~covered).sum())
        null_target = int((source_use & covered & ~target_present).sum())
        invalid_target = int(
            (source_use & target_present & ~valid_target).sum())
        counts.update({"crosswalk_used": 1,
                       "crosswalk_duplicate_rows": duplicate_rows,
                       "crosswalk_covered_rows": int(
                           (source_use & covered).sum()),
                       "crosswalk_unmapped_rows": missing,
                       "crosswalk_null_target_rows": null_target,
                       "crosswalk_invalid_target_rows": invalid_target})
        if duplicate_rows:
            flags.append(flag(
                "crosswalk_duplicate",
                "the explicit crosswalk repeats a source code",
                "error"))
        if missing or invalid_target:
            flags.append(flag(
                "crosswalk_revision",
                f"the crosswalk does not produce complete valid {declared} codes",
                "error"))
        semantic_review = bool(null_target)
    else:
        counts["crosswalk_used"] = 0
        selected = str(args.get("selected_format") or "")
        if selected:
            candidate = profile["candidates"][selected]
            matched = source_use & candidate.isin(
                profile["universes"][declared])
            unmatched = source_use & ~matched
            counts.update({"selected_format_matched_rows": int(matched.sum()),
                           "selected_format_unmatched_rows": int(
                               unmatched.sum())})
            if unmatched.any():
                flags.append(flag(
                    "revision_evidence",
                    f"the selected format does not fully match {declared}",
                    "error"))
    if family_key == "isco" and args.get("source_width") == 1 \
            and bool(use.any()):
        counts["one_digit_version_claim"] = 1
        flags.append(flag(
            "unsupported_depth",
            "a true one-digit ISCO source cannot establish isco_version",
            "error"))
    else:
        counts["one_digit_version_claim"] = 0
    return result(
        f"Checked the {family} revision token and profiled the full source code set against every official revision.",
        counts, flags, review=semantic_review,
        reference_hashes=profile["reference_hashes"])


def _source_inventory(frame: pd.DataFrame, args: dict[str, Any], *,
                      family: str) -> dict[str, Any]:
    output = column(frame, args.get("output"), "output")
    values = _text(output)
    use = present(output)
    numeric_rows = int((use & values.str.fullmatch(r"[0-9]+", na=False)).sum())
    text_rows = int(use.sum()) - numeric_rows
    lengths = values[use].str.len()
    family_key = family.lower().replace("industry", "isic") \
        .replace("occupation", "isco")
    profile = profile_formats(
        output, family_key, mask=universe_mask(frame, args.get("universe")))
    counts = {
        "rows": len(frame), "populated": int(use.sum()),
        "distinct_codes": int(values[use].nunique()),
        "numeric_code_rows": numeric_rows, "text_code_rows": text_rows,
        "one_character_rows": int((lengths == 1).sum()),
        "two_character_rows": int((lengths == 2).sum()),
        "three_character_rows": int((lengths == 3).sum()),
        "four_character_rows": int((lengths == 4).sum()),
        "longer_code_rows": int((lengths > 4).sum()),
    }
    counts.update(profile["counts"])
    return result(
        f"Counted the full {family} source classification shape; its meaning and revision still need documentation.",
        counts, [], review=True,
        reference_hashes=profile["reference_hashes"])


def _isic10_value(value: Any, revision: str) -> float:
    text = str(value).strip().upper()
    section_maps = {
        "isic_3": {"A": 1, "B": 1, "C": 2, "D": 3, "E": 4,
                   "F": 5, "G": 6, "H": 6, "I": 7, "J": 8,
                   "K": 8, "L": 9, "M": 10, "N": 10, "O": 10,
                   "P": 10, "Q": 10},
        "isic_3.1": {"A": 1, "B": 1, "C": 2, "D": 3, "E": 4,
                     "F": 5, "G": 6, "H": 6, "I": 7, "J": 8,
                     "K": 8, "L": 9, "M": 10, "N": 10, "O": 10,
                     "P": 10, "Q": 10},
        "isic_4": {"A": 1, "B": 2, "C": 3, "D": 4, "E": 4,
                   "F": 5, "G": 6, "H": 7, "I": 6, "J": 7,
                   "K": 8, "L": 8, "M": 8, "N": 8, "O": 9,
                   "P": 10, "Q": 10, "R": 10, "S": 10, "T": 10,
                   "U": 10},
    }
    if text in section_maps.get(revision, {}):
        return float(section_maps[revision][text])
    if revision == "isic_2" and len(text) == 1 and text.isdigit():
        if text in "012345678":
            return float(10 if text == "0" else int(text))
        return np.nan
    if not (len(text) == 4 and text.isdigit()):
        return np.nan
    division = int(text[:2])
    ranges = {
        "isic_2": [(1, range(11, 14)), (2, [21, 22, 23, 29]),
                   (3, range(31, 40)), (4, [41, 42]), (5, [50]),
                   (6, range(61, 64)), (7, [71, 72]),
                   (8, range(81, 84)), (9, [91]),
                   (10, [0, 92, 93, 94, 95, 96])],
        "isic_3": [(1, [1, 2, 5]), (2, range(10, 15)),
                   (3, range(15, 38)), (4, [40, 41]), (5, [45]),
                   (6, [50, 51, 52, 55]), (7, range(60, 65)),
                   (8, list(range(65, 68)) + list(range(70, 75))),
                   (9, [75]), (10, [80, 85, 90, 91, 92, 93, 95, 99])],
        "isic_3.1": [(1, [1, 2, 5]), (2, range(10, 15)),
                     (3, range(15, 38)), (4, [40, 41]), (5, [45]),
                     (6, [50, 51, 52, 55]), (7, range(60, 65)),
                     (8, list(range(65, 68)) + list(range(70, 75))),
                     (9, [75]), (10, [80, 85, 90, 91, 92, 93, 95, 99])],
        "isic_4": [(1, range(1, 4)), (2, range(5, 10)),
                   (3, range(10, 34)), (4, range(35, 40)),
                   (5, range(41, 44)),
                   (6, list(range(45, 48)) + [55, 56]),
                   (7, list(range(49, 54)) + list(range(58, 64))),
                   (8, list(range(64, 67)) + list(range(68, 83))),
                   (9, [84]),
                   (10, [85, 86, 87, 88, 90, 91, 92, 93, 94, 95, 96,
                          97, 98, 99])],
    }
    for target, divisions in ranges[revision]:
        if division in divisions:
            return float(target)
    return np.nan


def _derived_check(frame: pd.DataFrame, args: dict[str, Any], *,
                   allowed: list[int], expected: pd.Series,
                   source_observed: pd.Series, summary: str,
                   unmapped_is_error: bool) -> dict[str, Any]:
    output = column(frame, args.get("output"), "output")
    use = present(output)
    invalid = domain_faults(output, allowed)
    source_expected = expected.notna()
    compared = source_expected & use
    missing = int((source_expected & ~use).sum())
    unmapped = int((source_observed & ~source_expected).sum())
    unexpected = int((~source_expected & use).sum())
    disagreements = mismatch_count(output, expected, compared)
    flags: list[dict[str, str]] = []
    if invalid:
        flags.append(flag("output_domain", "the derived classification contains noncanonical values", "error"))
    if disagreements or missing:
        flags.append(flag("canonical_derivation", "the derived classification disagrees with its declared parent", "error"))
    if unexpected or (unmapped_is_error and unmapped):
        flags.append(flag("unsupported_source",
                          "the derived classification uses an unsupported or unmapped parent value",
                          "error"))
    return result(summary,
                  {"rows": len(frame), "populated": int(use.sum()),
                   "invalid_output": invalid,
                   "source_supported": int(source_expected.sum()),
                   "compared": int(compared.sum()),
                   "disagreements": disagreements,
                   "missing_expected": missing,
                   "unmapped_source": unmapped,
                   "unexpected_output": unexpected}, flags, review=False)


def _broad_check(frame: pd.DataFrame, args: dict[str, Any], *,
                 family: str, revision: str, output: pd.Series,
                 scope: pd.Series) -> tuple[dict[str, int], list[dict[str, str]]]:
    source_name = str(args.get("broad_source") or "")
    if not source_name:
        return ({"broad_compared": 0, "broad_disagreements": 0,
                 "broad_unmapped": 0, "broad_missing_standard": 0}, [])
    source = column(frame, source_name, "broad_source")
    rows = args.get("broad_mapping") or []
    expected = (map_codes(source, rows, target="target") if rows
                else numeric(source))
    expected = numeric(expected)
    supported = scope & present(source) & expected.isin(range(1, 11))
    unmapped = int((scope & present(source) & ~supported).sum())
    if family == "isic":
        standardized = _text(output).map(
            lambda value: _isic10_value(value, revision))
    else:
        standardized = _text(output).map(
            lambda value: (10 if value[:1] == "0" else int(value[:1]))
            if len(value) == 4 and value.isdigit() else np.nan)
    compared = supported & standardized.notna()
    disagreements = mismatch_count(expected, standardized, compared)
    missing = int((supported & standardized.isna()).sum())
    flags: list[dict[str, str]] = []
    if disagreements:
        flags.append(flag(
            "broad_triangulation",
            f"the selected {family.upper()} codes disagree with the source broad classification",
            "warning"))
    if unmapped:
        flags.append(flag(
            "broad_mapping",
            "the source broad classification is not fully interpretable for triangulation",
            "warning"))
    return ({"broad_compared": int(compared.sum()),
             "broad_disagreements": disagreements,
             "broad_unmapped": unmapped,
             "broad_missing_standard": missing}, flags)


def _detailed_classification(frame: pd.DataFrame, args: dict[str, Any], *,
                             family: str, revision: str) -> dict[str, Any]:
    """Validate one detailed ISIC or ISCO output against official codes."""
    output_name = str(args.get("output") or "")
    output = column(frame, output_name, "output")
    scope = universe_mask(frame, args.get("universe"))
    universes, digest, filename = load_reference(family)
    valid_codes = universes[revision]
    output_text = _text(output)
    output_use = scope & present(output)
    invalid_output = int((output_use & ~output_text.isin(valid_codes)).sum())
    outside = int((~scope & present(output)).sum())
    crosswalk_column = str(args.get("crosswalk_column") or "")
    crosswalk_rows = args.get("crosswalk") or []
    if crosswalk_column and crosswalk_rows:
        raise CheckError("use crosswalk_column or crosswalk rows, not both")
    has_crosswalk = bool(crosswalk_column or crosswalk_rows)
    counts: dict[str, int] = {
        "rows": len(frame), "universe_rows": int(scope.sum()),
        "populated": int(output_use.sum()),
        "invalid_reference_code": invalid_output,
        "outside_universe_populated": outside,
        "crosswalk_used": int(has_crosswalk),
    }
    flags: list[dict[str, str]] = []
    if invalid_output:
        flags.append(flag(
            "reference_universe",
            f"the output contains codes outside the official {revision} universe",
            "error"))
    if outside:
        flags.append(flag(
            "output_universe",
            "the standardized classification is populated outside its declared universe",
            "error"))

    source_name = str(args.get("source") or "")
    if not source_name:
        return result(
            f"Checked output codes against the official {revision} universe; no source was supplied for format or crosswalk verification.",
            counts, flags, review=True,
            reference_hashes={filename: digest})

    source = column(frame, source_name, "source")
    source_width = args.get("source_width")
    profile = profile_formats(source, family, mask=scope)
    counts.update(profile["counts"])
    source_use = profile["use"]
    source_text = profile["source_text"]
    one_digit = source_use & source_text.str.fullmatch(r"[0-9]", na=False)
    forbidden_depth = (source_use if family == "isco" and source_width == 1
                       else one_digit if family == "isco" and not has_crosswalk
                       else pd.Series(False, index=frame.index))
    counts["one_digit_source_rows"] = int(one_digit.sum()) if family == "isco" else 0
    counts["one_digit_output_rows"] = int(
        (forbidden_depth & present(output)).sum()) if family == "isco" else 0
    if bool((forbidden_depth & present(output)).any()):
        flags.append(flag(
            "unsupported_depth",
            "a true one-digit ISCO source cannot support occup_isco",
            "error"))

    eligible = source_use & ~forbidden_depth
    if has_crosswalk:
        if crosswalk_column:
            expected = column(frame, crosswalk_column, "crosswalk_column")
            covered = present(expected)
            duplicate_rows = 0
            row_count = 0
        else:
            keys = [code_key(row["raw"]) for row in crosswalk_rows]
            duplicate_rows = len(keys) - len(set(keys))
            mapping = {code_key(row["raw"]): row["target"]
                       for row in crosswalk_rows}
            covered = source.map(lambda value: code_key(value) in mapping)
            expected = source.map(
                lambda value: mapping.get(code_key(value), np.nan))
            row_count = len(crosswalk_rows)
        expected_text = _text(expected)
        has_target = present(expected)
        valid_target = has_target & expected_text.isin(valid_codes)
        unresolved = eligible & (~covered | (has_target & ~valid_target))
        null_target = eligible & covered & ~has_target
        supported = eligible & covered & valid_target
        compared = supported & present(output)
        missing = supported & ~present(output)
        disagreements = _text_mismatch(output, expected, compared)
        unexpected = eligible & ~supported & present(output)
        denominator = int(source_use.sum())
        problem = unresolved | null_target
        problem_counts = source_text[problem].value_counts(dropna=False)
        counts.update({
            "crosswalk_rows": row_count,
            "crosswalk_column_used": int(bool(crosswalk_column)),
            "crosswalk_duplicate_rows": duplicate_rows,
            "crosswalk_covered_rows": int((eligible & covered).sum()),
            "crosswalk_unmapped_rows": int((eligible & ~covered).sum()),
            "crosswalk_null_target_rows": int(null_target.sum()),
            "crosswalk_invalid_target_rows": int(
                (eligible & has_target & ~valid_target).sum()),
            "crosswalk_compared": int(compared.sum()),
            "crosswalk_disagreements": disagreements,
            "crosswalk_missing_output": int(missing.sum()),
            "crosswalk_unexpected_output": int(unexpected.sum()),
            "crosswalk_problem_codes_over_1pct": int(sum(
                int(value) * 100 > denominator
                for value in problem_counts.tolist())) if denominator else 0,
            "crosswalk_total_problem_over_1pct": int(
                int(problem.sum()) * 100 > denominator) if denominator else 0,
        })
        if duplicate_rows:
            flags.append(flag(
                "crosswalk_duplicate",
                "the explicit crosswalk repeats a source code",
                "error"))
        if counts["crosswalk_unmapped_rows"]:
            flags.append(flag(
                "crosswalk_coverage",
                "the explicit crosswalk does not cover every observed source code",
                "error"))
        if counts["crosswalk_invalid_target_rows"]:
            flags.append(flag(
                "crosswalk_target",
                f"the explicit crosswalk contains targets outside the official {revision} universe",
                "error"))
        if disagreements or missing.sum() or unexpected.sum():
            flags.append(flag(
                "crosswalk_output",
                "the output does not follow the explicit crosswalk exactly",
                "error"))
        if counts["crosswalk_total_problem_over_1pct"]:
            flags.append(flag(
                "crosswalk_review_threshold",
                "crosswalk problems affect more than one percent of source observations",
                "error"))
        semantic_review = bool(null_target.any())
    else:
        selected = str(args.get("selected_format") or "")
        if selected not in FORMATS:
            raise CheckError(
                "selected_format is required when no explicit crosswalk is supplied")
        expected = candidate_series(source, selected)
        supported = eligible & expected.isin(valid_codes)
        unmatched = eligible & ~supported
        compared = supported & present(output)
        missing = supported & ~present(output)
        disagreements = _text_mismatch(output, expected, compared)
        unexpected = source_use & ~supported & present(output)
        prefix = f"profile__{selected}__{revision.replace('.', '_')}__"
        counts.update({
            "selected_format_supported_rows": int(supported.sum()),
            "selected_format_unmatched_rows": int(unmatched.sum()),
            "selected_format_unmatched_distinct": int(
                source_text[unmatched].nunique()),
            "selected_format_compared": int(compared.sum()),
            "selected_format_disagreements": disagreements,
            "selected_format_missing_output": int(missing.sum()),
            "selected_format_unexpected_output": int(unexpected.sum()),
            "selected_format_unmatched_codes_over_1pct":
                profile["counts"][prefix + "unmatched_codes_over_1pct"],
            "selected_format_total_unmatched_over_1pct":
                profile["counts"][prefix + "total_unmatched_over_1pct"],
        })
        if unmatched.any():
            flags.append(flag(
                "selected_format_coverage",
                f"the selected format does not map every eligible source code into {revision}",
                "error"))
        if disagreements or missing.any() or unexpected.any():
            flags.append(flag(
                "selected_format_output",
                "the output does not follow the selected code format consistently",
                "error"))
        if counts["selected_format_total_unmatched_over_1pct"]:
            flags.append(flag(
                "format_review_threshold",
                "unmatched source codes affect more than one percent of observations",
                "error"))
        semantic_review = True

    broad_counts, broad_flags = _broad_check(
        frame, args, family=family, revision=revision,
        output=output, scope=scope)
    counts.update(broad_counts)
    flags.extend(broad_flags)
    semantic_review = semantic_review or bool(broad_flags)
    basis = "the explicit crosswalk" if has_crosswalk else "the selected format"
    return result(
        f"Profiled every supported code format against every official {family.upper()} revision and checked {basis} against {revision}.",
        counts, flags, review=semantic_review,
        reference_hashes=profile["reference_hashes"])


def isic(frame: pd.DataFrame, args: dict[str, Any]) -> dict[str, Any]:
    """Check the relevant member of the ISIC variable family."""
    target = _target(args)
    if target == "isic_version":
        return _version_check(frame, args, family="ISIC", allowed=_ISIC_REVISIONS)
    if "industry_orig" in target:
        return _source_inventory(frame, args, family="industry")
    revision = _require_revision(args, _ISIC_REVISIONS, "ISIC")
    output_name = str(args.get("output") or "")
    output = column(frame, output_name, "output")

    if "industrycat4" in target:
        source_name = str(args.get("source") or "")
        if not source_name:
            raise CheckError("industrycat4 check needs industrycat10 as source")
        source = numeric(column(frame, source_name, "source"))
        expected = source.map({1: 1, 2: 2, 3: 2, 4: 2, 5: 2,
                               6: 3, 7: 3, 8: 3, 9: 3, 10: 4})
        return _derived_check(frame, args, allowed=[1, 2, 3, 4],
                              expected=expected, source_observed=present(
                                  column(frame, source_name, "source")),
                              summary="Checked the closed industrycat10-to-industrycat4 derivation.",
                              unmapped_is_error=False)
    if "industrycat10" in target:
        source_name = str(args.get("source") or "")
        if not source_name:
            raise CheckError("industrycat10 check needs its chosen classification source")
        source = column(frame, source_name, "source")
        rows = args.get("crosswalk") or []
        expected = (map_codes(source, rows, target="target") if rows else
                    source.map(lambda value: _isic10_value(value, revision)))
        return _derived_check(frame, args, allowed=list(range(1, 11)),
                              expected=expected, source_observed=present(source),
                              summary="Checked the declared ISIC-to-industrycat10 derivation.",
                              unmapped_is_error=True)

    return _detailed_classification(
        frame, args, family="isic", revision=revision)


def isco(frame: pd.DataFrame, args: dict[str, Any]) -> dict[str, Any]:
    """Check the relevant member of the ISCO variable family."""
    target = _target(args)
    if target == "isco_version":
        return _version_check(frame, args, family="ISCO", allowed=_ISCO_REVISIONS)
    if "occup_orig" in target:
        return _source_inventory(frame, args, family="occupation")
    revision = _require_revision(args, _ISCO_REVISIONS, "ISCO")
    output_name = str(args.get("output") or "")
    output = column(frame, output_name, "output")

    if "occup_skill" in target:
        source_name = str(args.get("source") or "")
        if not source_name:
            raise CheckError("occup_skill check needs occup as source")
        source = numeric(column(frame, source_name, "source"))
        expected = source.map({1: 3, 2: 3, 3: 3, 4: 2, 5: 2,
                               6: 2, 7: 2, 8: 2, 9: 1})
        return _derived_check(frame, args, allowed=[1, 2, 3],
                              expected=expected, source_observed=present(
                                  column(frame, source_name, "source")),
                              summary="Checked the closed occup-to-occup_skill derivation.",
                              unmapped_is_error=False)
    if "occup_isco" not in target and target.startswith("occup"):
        source_name = str(args.get("source") or "")
        if not source_name:
            raise CheckError("occup check needs its chosen occupation source")
        source_raw = column(frame, source_name, "source")
        source = _text(source_raw)
        rows = args.get("crosswalk") or []
        if rows:
            expected = map_codes(source_raw, rows, target="target")
        else:
            expected = source.map(
                lambda value: (10 if value[:1] == "0" else int(value[:1]))
                if len(value) == 4 and value.isdigit() else np.nan)
        return _derived_check(frame, args,
                              allowed=[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 99],
                              expected=expected, source_observed=present(source_raw),
                              summary="Checked the declared ISCO-to-occup derivation.",
                              unmapped_is_error=True)

    return _detailed_classification(
        frame, args, family="isco", revision=revision)
