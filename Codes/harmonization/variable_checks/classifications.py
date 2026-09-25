"""Versioned ISIC and ISCO family checks."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .common import (CheckError, column, domain_faults, flag, map_codes,
                     mismatch_count, numeric, present, result)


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


def _crosswalk(frame: pd.DataFrame, source_name: str, output_name: str,
               rows: list[dict[str, Any]]) -> tuple[int, int, int, int]:
    if not rows:
        return 0, 0, 0, 0
    source = column(frame, source_name, "source")
    output = column(frame, output_name, "output")
    expected = map_codes(source, rows, target="target")
    observed = present(source)
    unmapped = int((observed & expected.isna()).sum())
    compared = expected.notna() & present(output)
    missing = int((expected.notna() & ~present(output)).sum())
    disagreements = mismatch_count(output, expected, compared)
    return int(compared.sum()), disagreements, unmapped, missing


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
    return result(
        f"Checked the {family} revision token, invariance, and linked-output presence.",
        {"rows": len(frame), "populated": int(use.sum()),
         "invalid": invalid, "distinct_revisions": distinct,
         "declared_revision_disagreements": disagreements,
         "linked_output_count": len(linked),
         "linked_presence_fault": linked_presence_fault},
        flags, review=not bool(linked))


def _source_inventory(frame: pd.DataFrame, args: dict[str, Any], *,
                      family: str) -> dict[str, Any]:
    output = column(frame, args.get("output"), "output")
    values = _text(output)
    use = present(output)
    numeric_rows = int((use & values.str.fullmatch(r"[0-9]+", na=False)).sum())
    text_rows = int(use.sum()) - numeric_rows
    lengths = values[use].str.len()
    return result(
        f"Counted the full {family} source classification shape; its meaning and revision still need documentation.",
        {"rows": len(frame), "populated": int(use.sum()),
         "distinct_codes": int(values[use].nunique()),
         "numeric_code_rows": numeric_rows, "text_code_rows": text_rows,
         "one_character_rows": int((lengths == 1).sum()),
         "two_character_rows": int((lengths == 2).sum()),
         "three_character_rows": int((lengths == 3).sum()),
         "four_character_rows": int((lengths == 4).sum()),
         "longer_code_rows": int((lengths > 4).sum())},
        [], review=True)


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

    values = _text(output)
    use = present(output)
    numeric4 = values.str.fullmatch(r"[0-9]{4}", na=False) & use
    letter_pattern = r"[A-Q]" if revision in {"isic_3", "isic_3.1"} else r"[A-U]"
    letters = (values.str.fullmatch(letter_pattern, na=False) & use
               if revision != "isic_2" else
               pd.Series(False, index=frame.index))
    rev2_sections = (values.str.fullmatch(r"[0-9]", na=False) & use
                     if revision == "isic_2" else
                     pd.Series(False, index=frame.index))
    valid_shape = numeric4 | letters | rev2_sections
    invalid_shape = int((use & ~valid_shape).sum())
    scheme_count = sum(bool(mask.any()) for mask in
                       (numeric4, letters, rev2_sections))
    mixed_scheme = int(scheme_count > 1)
    levels = set()
    for text in values[numeric4].unique().tolist():
        if text.endswith("00"):
            levels.add(2)
        elif text.endswith("0"):
            levels.add(3)
        else:
            levels.add(4)
    mixed_detail = int(len(levels) > 1)
    compared, disagreements, unmapped, missing = _crosswalk(
        frame, str(args.get("source") or ""), output_name,
        args.get("crosswalk") or []) if args.get("source") else (0, 0, 0, 0)
    flags: list[dict[str, str]] = []
    if invalid_shape:
        flags.append(flag("code_shape", "ISIC output contains an unsupported section or numeric code", "error"))
    if mixed_scheme or mixed_detail:
        flags.append(flag("classification_level", "ISIC output mixes section/numeric schemes or numeric detail levels", "error"))
    if unmapped or disagreements or missing:
        flags.append(flag("crosswalk", "the approved ISIC crosswalk is incomplete or disagrees with the output", "error"))
    return result(
        "Checked ISIC revision, storage shape, detail consistency, and approved crosswalk coverage.",
        {"rows": len(frame), "populated": int(use.sum()),
         "numeric_codes": int(numeric4.sum()),
         "section_codes": int(letters.sum() + rev2_sections.sum()),
         "invalid_shape": invalid_shape, "mixed_scheme": mixed_scheme,
         "mixed_detail": mixed_detail, "crosswalk_compared": compared,
         "crosswalk_disagreements": disagreements,
         "crosswalk_unmapped": unmapped,
         "crosswalk_missing_output": missing}, flags,
        review=not bool(args.get("crosswalk")))


def isco(frame: pd.DataFrame, args: dict[str, Any]) -> dict[str, Any]:
    """Check the relevant member of the ISCO variable family."""
    target = _target(args)
    if target == "isco_version":
        return _version_check(frame, args, family="ISCO", allowed=_ISCO_REVISIONS)
    if "occup_orig" in target:
        return _source_inventory(frame, args, family="occupation")
    _require_revision(args, _ISCO_REVISIONS, "ISCO")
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

    values = _text(output)
    use = present(output)
    valid_shape = values.str.fullmatch(r"[0-9]{4}", na=False)
    invalid_shape = int((use & ~valid_shape).sum())
    source_name = str(args.get("source") or "")
    compared, disagreements, unmapped, missing = _crosswalk(
        frame, source_name, output_name, args.get("crosswalk") or []) \
        if source_name else (0, 0, 0, 0)
    source_one_digit = 0
    if source_name:
        source_raw = column(frame, source_name, "source")
        source = _text(source_raw)
        source_one_digit = int((source.str.fullmatch(r"[0-9]", na=False)
                                & present(source_raw)).sum())
    flags: list[dict[str, str]] = []
    if invalid_shape:
        flags.append(flag("code_shape", "ISCO output must contain four-digit strings", "error"))
    if source_one_digit and int(use.sum()):
        flags.append(flag("unsupported_depth", "a one-digit source cannot by itself support occup_isco", "error"))
    if unmapped or disagreements or missing:
        flags.append(flag("crosswalk", "the approved ISCO crosswalk is incomplete or disagrees with the output", "error"))
    return result(
        "Checked ISCO revision, four-digit normalization, source depth, and approved crosswalk coverage.",
        {"rows": len(frame), "populated": int(use.sum()),
         "invalid_shape": invalid_shape,
         "one_digit_source_rows": source_one_digit,
         "crosswalk_compared": compared,
         "crosswalk_disagreements": disagreements,
         "crosswalk_unmapped": unmapped,
         "crosswalk_missing_output": missing}, flags,
        review=not bool(args.get("crosswalk")))
