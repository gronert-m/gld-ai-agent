"""Household relationship and composition checks."""
from __future__ import annotations

from typing import Any

import pandas as pd

from .common import (code_mask, column, domain_faults, flag, numeric, present,
                     result)


def relationship(frame: pd.DataFrame, args: dict[str, Any]) -> dict[str, Any]:
    """Audit relationship mapping and the no-reported-head replacement rule."""
    hhid_name = str(args.get("hhid") or "")
    relation_name = str(args.get("relationharm") or "")
    hhid = column(frame, hhid_name, "hhid")
    relation = column(frame, relation_name, "relationharm")
    valid_rows = present(hhid)
    work = frame.loc[valid_rows].copy()
    groups = work.groupby(hhid_name, dropna=False)
    head_code = args.get("head_code", 1)
    heads = groups[relation_name].apply(
        lambda values: int(code_mask(values, [head_code]).sum()))
    no_head = int((heads == 0).sum())
    multiple = int((heads > 1).sum())
    flags: list[dict[str, str]] = []
    invalid_output = domain_faults(relation, [1, 2, 3, 4, 5, 6], valid_rows)
    if invalid_output:
        flags.append(flag("output_domain", "relationharm contains a noncanonical populated code", "error"))
    if multiple:
        flags.append(flag("multiple_heads", "some households have more than one harmonized head", "error"))

    reported_no_head = replacement_wrong = preserved_head_fault = 0
    raw_name = str(args.get("relationcs") or "").strip()
    if raw_name:
        raw = column(frame, raw_name, "relationcs")
        raw_head_codes = args.get("raw_head_codes") or []
        raw_spouse_codes = args.get("raw_spouse_codes") or []
        raw_heads = frame.assign(_raw_head=code_mask(raw, raw_head_codes).astype(int)) \
            .loc[valid_rows].groupby(hhid_name, dropna=False)["_raw_head"].sum()
        reported_no_head = int((raw_heads == 0).sum())
        for group_value, group in work.groupby(hhid_name, dropna=False):
            source = frame.loc[group.index, raw_name]
            source_heads = code_mask(source, raw_head_codes)
            output_heads = code_mask(group[relation_name], [head_code])
            if source_heads.any():
                if int(output_heads.sum()) != int(source_heads.sum()) \
                        or not output_heads[source_heads.index].equals(source_heads):
                    preserved_head_fault += 1
                continue
            if int(output_heads.sum()) != 1:
                continue
            chosen = output_heads[output_heads].index[0]
            spouses = code_mask(source, raw_spouse_codes)
            candidates = list(spouses[spouses].index) if spouses.any() else list(group.index)
            age_name = str(args.get("age") or "").strip()
            if age_name and candidates:
                ages = numeric(column(frame, age_name, "age")).loc[candidates]
                if ages.notna().any():
                    maximum = ages.max()
                    candidates = list(ages[ages == maximum].index)
            male_name = str(args.get("male") or "").strip()
            if len(candidates) > 1 and male_name:
                males = code_mask(column(frame, male_name, "male").loc[candidates],
                                  [args.get("male_code", 1)])
                if int(males.sum()) == 1:
                    candidates = list(males[males].index)
            if len(candidates) != 1 or chosen != candidates[0]:
                replacement_wrong += 1

    hsize_disagreements = 0
    hsize_name = str(args.get("hsize") or "").strip()
    if hsize_name:
        hsize = numeric(column(frame, hsize_name, "hsize"))
        measured = frame.loc[valid_rows].groupby(hhid_name, dropna=False)[hhid_name].transform("size")
        compare = valid_rows & hsize.notna()
        hsize_disagreements = int((hsize[compare] != measured).sum())

    if preserved_head_fault:
        flags.append(flag("reported_heads", "reported head assignments were not preserved", "error"))
    if replacement_wrong:
        flags.append(flag("replacement_head", "a no-head household violates the spouse/age/sex hierarchy", "error"))
    if hsize_disagreements:
        flags.append(flag("household_size", "hsize disagrees with the observed roster count", "error"))
    if no_head:
        flags.append(flag("headless_households", "some households remain without a harmonized head"))
    return result(
        "Checked household head preservation, replacement hierarchy, and roster size.",
        {"rows": len(frame), "households": int(len(heads)),
         "households_without_head": no_head,
         "households_with_multiple_heads": multiple,
         "reported_households_without_head": reported_no_head,
         "reported_head_preservation_faults": preserved_head_fault,
         "replacement_faults": replacement_wrong,
         "hsize_disagreements": hsize_disagreements,
         "invalid_output": invalid_output}, flags, review=True)
