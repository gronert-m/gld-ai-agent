"""Age and functional-difficulty domain checks."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from .common import (CheckError, code_key, column, domain_faults, flag,
                     map_codes, mismatch_count, numeric, present, result)


def age(frame: pd.DataFrame, args: dict[str, Any]) -> dict[str, Any]:
    """Check exact, date-derived, or age-band construction."""
    output = column(frame, args.get("output"), "output")
    out_num = numeric(output)
    use = present(output)
    flags: list[dict[str, str]] = []
    nonnumeric = int((use & out_num.isna()).sum())
    noninteger = int((out_num.notna() & (out_num % 1 != 0)).sum())
    negative = int((out_num.notna() & (out_num < 0)).sum())
    if nonnumeric:
        flags.append(flag("output_type", "populated age values must be numeric", "error"))
    if noninteger:
        flags.append(flag("completed_years", "age contains noninteger populated values", "error"))
    if negative:
        flags.append(flag("range", "age contains negative values", "error"))

    mode = str(args.get("mode") or "")
    compared = disagreements = invalid_source = missing_expected = 0
    unexpected_output = 0
    if mode == "exact":
        source = column(frame, args.get("source"), "source")
        placeholders = args.get("placeholders") or []
        ordinary = present(source)
        if placeholders:
            ordinary &= ~source.map(lambda value: code_key(value) in
                                    {code_key(v) for v in placeholders})
        source_num = numeric(source)
        invalid_source = int((ordinary & source_num.isna()).sum())
        compared_mask = ordinary & source_num.notna() & out_num.notna()
        compared = int(compared_mask.sum())
        missing_expected = int((ordinary & source_num.notna()
                                & out_num.isna()).sum())
        unexpected_output = int((~(ordinary & source_num.notna()) & use).sum())
        disagreements = int((compared_mask & ~np.isclose(
            source_num, out_num, atol=0, rtol=0, equal_nan=True)).sum())
    elif mode == "dates":
        birth_y = numeric(column(frame, args.get("birth_year"), "birth_year"))
        int_y = numeric(column(frame, args.get("interview_year"), "interview_year"))
        valid = birth_y.notna() & int_y.notna()
        expected = int_y - birth_y
        complete_calendar = all(args.get(key) for key in (
            "birth_month", "birth_day", "interview_month", "interview_day"))
        if complete_calendar:
            birth_m = numeric(column(frame, args["birth_month"], "birth_month"))
            birth_d = numeric(column(frame, args["birth_day"], "birth_day"))
            int_m = numeric(column(frame, args["interview_month"], "interview_month"))
            int_d = numeric(column(frame, args["interview_day"], "interview_day"))
            valid &= (birth_m.between(1, 12) & int_m.between(1, 12)
                      & birth_d.between(1, 31) & int_d.between(1, 31))
            before_birthday = (int_m < birth_m) | ((int_m == birth_m) & (int_d < birth_d))
            expected = expected - before_birthday.astype(int)
        else:
            flags.append(flag("calendar_evidence",
                              "year-only dates cannot prove completed-years calendar logic"))
        invalid_source = int((present(column(frame, args.get("birth_year"), "birth_year"))
                              & ~valid).sum())
        compared_mask = valid & out_num.notna()
        compared = int(compared_mask.sum())
        missing_expected = int((valid & out_num.isna()).sum())
        unexpected_output = int((~valid & use).sum())
        disagreements = int((compared_mask & ~np.isclose(
            expected, out_num, atol=0, rtol=0, equal_nan=True)).sum())
    elif mode == "bands":
        source = column(frame, args.get("source"), "source")
        definitions = args.get("bands") or []
        by_code: dict[tuple[str, Any], float] = {}
        open_lower = 0
        for row in definitions:
            low, high = row.get("lower"), row.get("upper")
            if low is None:
                open_lower += 1
                continue
            point = float(low) if high is None else math.floor(
                (float(low) + float(high)) / 2)
            by_code[code_key(row.get("code"))] = point
        if open_lower:
            flags.append(flag("open_lower", "age bands include a forbidden open lower interval", "error"))
        expected = source.map(lambda value: by_code.get(code_key(value), np.nan))
        observed = present(source)
        invalid_source = int((observed & expected.isna()).sum())
        compared_mask = expected.notna() & out_num.notna()
        compared = int(compared_mask.sum())
        missing_expected = int((expected.notna() & out_num.isna()).sum())
        unexpected_output = int((expected.isna() & use).sum())
        disagreements = int((compared_mask & ~np.isclose(
            expected, out_num, atol=0, rtol=0, equal_nan=True)).sum())
    else:
        raise CheckError("age mode must be exact, dates, or bands")

    if invalid_source:
        flags.append(flag("source_coverage", "some populated source values cannot be interpreted", "error"))
    if disagreements or missing_expected or unexpected_output:
        flags.append(flag("construction", "the proposed age disagrees with the declared construction", "error"))
    counts = {"rows": len(frame), "populated": int(use.sum()),
              "nonnumeric": nonnumeric, "noninteger": noninteger,
              "negative": negative, "compared": compared,
              "disagreements": disagreements,
              "invalid_source": invalid_source,
              "missing_expected": missing_expected,
              "unexpected_output": unexpected_output}
    return result("Checked the declared age construction and output domain.",
                  counts, flags, review=(mode == "dates"))


def functional_difficulty(frame: pd.DataFrame,
                          args: dict[str, Any]) -> dict[str, Any]:
    """Check one Washington Group-style functional-difficulty domain."""
    source = column(frame, args.get("source"), "source")
    output = column(frame, args.get("output"), "output")
    mapping = args.get("mapping") or []
    expected = map_codes(source, mapping, target="target")
    covered = expected.notna()
    observed = present(source)
    unmapped = int((observed & ~covered).sum())
    compared = covered & present(output)
    disagreements = mismatch_count(output, expected, compared)
    missing_expected = int((covered & ~present(output)).sum())
    unexpected_output = int((~covered & present(output)).sum())
    invalid_output = domain_faults(output, [1, 2, 3, 4])
    flags: list[dict[str, str]] = []
    if unmapped:
        flags.append(flag("mapping_coverage", "observed source categories are missing from the declared map", "error"))
    if disagreements or missing_expected or unexpected_output:
        flags.append(flag("mapping", "the output disagrees with the declared severity map", "error"))
    if invalid_output:
        flags.append(flag("output_domain", "the output contains values outside the four canonical severity codes", "error"))
    domain = str(args.get("domain") or "").strip()
    if domain not in {"communicating", "concentrating", "seeing", "hearing",
                      "self_care", "walking"}:
        raise CheckError("domain must name one supported functional-difficulty domain")
    return result(
        f"Checked the {domain} severity mapping; questionnaire meaning still needs review.",
        {"rows": len(frame), "source_populated": int(observed.sum()),
         "mapped": int(covered.sum()), "unmapped": unmapped,
         "compared": int(compared.sum()), "disagreements": disagreements,
         "missing_expected": missing_expected,
         "unexpected_output": unexpected_output,
         "invalid_output": invalid_output}, flags, review=True)
