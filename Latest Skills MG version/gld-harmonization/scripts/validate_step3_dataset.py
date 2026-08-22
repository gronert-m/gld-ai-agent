#!/usr/bin/env python3
"""Narrow hard-stop semantic gate for a freshly harmonized Step 3 dataset.

Classification consistency (industrycat_isic -> industrycat10/industrycat4 and
occup_isco -> occup/occup_skill) depends on WHICH classification version the
survey was coded in. The band and prefix tables live as data under
``references/crosswalks/`` and are selected by ``isic_version`` / ``isco_version``.
They are the same rules Step 5 applies in ``checks_bivariate.py``.

Version resolution, per classification, in order:

1. the explicit ``--isic-version`` / ``--isco-version`` argument;
2. the value carried in the dataset's own ``isic_version`` / ``isco_version``
   column (the canonical GLD location, and what Step 5 reads);
3. undetermined.

An explicit argument that disagrees with the data is a hard error. A version
with no crosswalk file is a hard error. A version whose crosswalk declares no
rule (``isic_2``, ``isco_1968``) produces an explicit ``not_applicable`` record,
never a silent skip. A version that stays undetermined while the check's inputs
are present is a violation, so the gate cannot pass without one.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

SCHEMA_VERSION = "gld-step3-semantic-gate-1.1"
CROSSWALK_DIR = Path(__file__).resolve().parents[1] / "references" / "crosswalks"


class CrosswalkError(ValueError):
    """A classification version cannot be resolved to a crosswalk."""


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def read_data(path: Path) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix == ".dta": return pd.read_stata(path, convert_categoricals=False)
    if suffix == ".csv": return pd.read_csv(path)
    if suffix == ".parquet": return pd.read_parquet(path)
    if suffix == ".feather": return pd.read_feather(path)
    raise ValueError(f"Unsupported harmonized format: {suffix}")


def numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").dropna()


# --------------------------------------------------------------------------- #
# Crosswalk registry                                                          #
# --------------------------------------------------------------------------- #

def load_index(directory: Path | None = None) -> dict[str, Any]:
    directory = directory or CROSSWALK_DIR
    path = directory / "index.json"
    if not path.is_file():
        raise CrosswalkError(f"Crosswalk registry is absent: {path}")
    return load_json(path)


def known_versions(index: dict[str, Any], classification: str) -> list[str]:
    entries = index.get("classifications", {}).get(classification, {}).get("entries", [])
    return [str(entry.get("version")) for entry in entries]


def load_crosswalk(classification: str, version: str, directory: Path | None = None,
                   index: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return the crosswalk for one version, or raise loudly."""
    directory = directory or CROSSWALK_DIR
    index = index or load_index(directory)
    entries = index.get("classifications", {}).get(classification, {}).get("entries", [])
    for entry in entries:
        if str(entry.get("version")) == version:
            path = directory / str(entry.get("file"))
            if not path.is_file():
                raise CrosswalkError(
                    f"{classification} version '{version}' is registered as '{entry.get('file')}' "
                    f"but that crosswalk file is absent: {path}"
                )
            return load_json(path)
    raise CrosswalkError(
        f"No crosswalk is registered for {classification} version '{version}'. "
        f"Registered versions: {', '.join(known_versions(index, classification)) or 'none'}. "
        f"Add the version to {directory / 'index.json'} with its band table; "
        f"the gate will not substitute another version's table."
    )


def read_version_column(frame: pd.DataFrame, column: str) -> str | None:
    """First nonblank value of a declared-invariant version column, or None."""
    if column not in frame:
        return None
    present = frame[column].dropna()
    for value in present:
        text = str(value).strip()
        if text:
            return text
    return None


def resolve_version(frame: pd.DataFrame, column: str, explicit: str | None) -> tuple[str | None, str]:
    """Return (version, source). Disagreement between argument and data is fatal."""
    in_data = read_version_column(frame, column)
    declared = explicit.strip() if isinstance(explicit, str) and explicit.strip() else None
    if declared and in_data and declared != in_data:
        raise CrosswalkError(
            f"Declared {column} '{declared}' disagrees with the value carried in the harmonized "
            f"data ('{in_data}'). The gate will not guess which one the harmonization used."
        )
    if declared:
        return declared, "argument"
    if in_data:
        return in_data, "data"
    return None, "undetermined"


# --------------------------------------------------------------------------- #
# Crosswalk application                                                       #
# --------------------------------------------------------------------------- #

def _validate_isic_crosswalk(crosswalk: dict[str, Any]) -> None:
    """Fail loudly on a malformed supported ISIC crosswalk before applying it.

    JSON Schema 2020-12 cannot compare two positional items, so the [lo, hi]
    ordering rule for a division range (see crosswalk.schema.json
    $defs/division_range) is delegated to this loader. A band whose range is
    reversed (lo > hi) would silently match no code in ``isic_band`` -- every
    observation would count as ``codes_outside_crosswalk`` and a genuinely
    inconsistent industrycat10 could slip through unchecked -- so a reversed or
    ill-shaped range is a hard CrosswalkError, never a silent no-match.
    """
    for band in crosswalk.get("bands", []):
        for bounds in band.get("divisions", []):
            if len(bounds) != 2 or bounds[0] > bounds[1]:
                raise CrosswalkError(
                    f"crosswalk '{crosswalk.get('$id')}' band "
                    f"industrycat10={band.get('industrycat10')} carries a malformed division "
                    f"range {bounds}: a division range must be [lo, hi] with lo <= hi"
                )


def isic_band(code: str, crosswalk: dict[str, Any]) -> dict[str, Any] | None:
    """Match on the first two characters: a numeric division or a letter section."""
    token = code[:2]
    bands = crosswalk.get("bands", [])
    if token.isdigit():
        division = int(token)
        for band in bands:
            for bounds in band.get("divisions", []):
                if bounds[0] <= division <= bounds[1]:
                    return band
        return None
    for band in bands:
        if token in band.get("sections", []):
            return band
    return None


def isco_prefix(code: str, crosswalk: dict[str, Any]) -> dict[str, Any] | None:
    token = code[:1]
    for entry in crosswalk.get("prefixes", []):
        if str(entry.get("major_digit")) == token:
            return entry
    return None


def _check_record(check: str, classification: str, version: str | None, source: str,
                  crosswalk: dict[str, Any] | None, status: str, reason: str,
                  **extra: Any) -> dict[str, Any]:
    record = {
        "check": check,
        "classification": classification,
        "version": version,
        "version_source": source,
        "crosswalk": (crosswalk or {}).get("$id"),
        "status": status,
        "reason": reason,
    }
    record.update(extra)
    return record


def _undetermined(classification: str, column: str, variables: str) -> str:
    return (
        f"{column} could not be determined: it was not supplied as an argument and the harmonized "
        f"data carries no value for it, so no {classification.upper()} crosswalk can be selected "
        f"and {variables} consistency cannot be verified"
    )


def _pairs(frame: pd.DataFrame, code_col: str, *category_cols: str):
    columns = [frame[code_col].astype("string")] + [frame[col] for col in category_cols]
    for row in zip(*columns):
        code = row[0]
        if pd.isna(code) or not str(code).strip():
            continue
        yield str(code).strip(), row[1:]


def check_industry(frame: pd.DataFrame, version: str | None, source: str,
                   directory: Path | None, index: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """industrycat_isic -> industrycat10 (and industrycat4 when present)."""
    violations: list[str] = []
    if not {"industrycat_isic", "industrycat10"} <= set(frame):
        return violations, _check_record(
            "industry_consistency", "isic", version, source, None, "not_applicable",
            "industrycat_isic and industrycat10 are not both present in the dataset",
        )

    assumed = False
    if version is None:
        violations.append(_undetermined("isic", "isic_version", "industrycat_isic/industrycat10"))
        version = str(index.get("undetermined_fallback", {}).get("isic") or "")
        assumed = True
        if not version:
            return violations, _check_record(
                "industry_consistency", "isic", None, source, None, "not_verified",
                "isic_version undetermined and no fallback is declared in the crosswalk registry",
            )

    crosswalk = load_crosswalk("isic", version, directory, index)
    if crosswalk.get("consistency") != "supported":
        return violations, _check_record(
            "industry_consistency", "isic", version, source, crosswalk, "not_applicable",
            crosswalk.get("not_applicable_reason", f"no consistency rule for isic version '{version}'"),
            unverified=True,
            consequence=crosswalk.get("consequence"),
        )
    _validate_isic_crosswalk(crosswalk)

    has_cat4 = "industrycat4" in frame
    columns = ("industrycat10", "industrycat4") if has_cat4 else ("industrycat10",)
    evaluated = bad_cat10 = bad_cat4 = unresolved = 0
    for code, categories in _pairs(frame, "industrycat_isic", *columns):
        band = isic_band(code, crosswalk)
        if band is None:
            # The code matches no division or section of the declared revision, so every
            # industry category derived from it rests on nothing. Step 5 flags this row as
            # an error; skipping it here would let a wholly invalid industrycat_isic column
            # pass the gate with evaluated == 0. Only count it when a category was actually
            # derived from the code, which is the population Step 5 evaluates.
            if any(not pd.isna(value) for value in categories):
                unresolved += 1
            continue
        category = categories[0]
        if not pd.isna(category):
            evaluated += 1
            if int(category) != int(band["industrycat10"]):
                bad_cat10 += 1
        if has_cat4:
            aggregate = categories[1]
            if not pd.isna(aggregate) and int(aggregate) != int(band["industrycat4"]):
                bad_cat4 += 1

    if bad_cat10:
        violations.append("industrycat10 is inconsistent with industrycat_isic")
    if bad_cat4:
        violations.append("industrycat4 is inconsistent with industrycat_isic")
    if unresolved:
        violations.append(
            f"industrycat_isic: {unresolved} observation(s) carry a code that matches no division "
            f"or section of the {version} crosswalk, so the industry categories derived from them "
            f"cannot be verified (usually isic_version is wrong or the code was never recoded)"
        )

    status = "failed" if (bad_cat10 or bad_cat4 or unresolved) else "passed"
    reason = "consistent" if status == "passed" else "derived industry categories disagree with the ISIC code"
    if assumed:
        status = "not_verified"
        reason = f"evaluated against the declared fallback crosswalk '{version}' because isic_version is undetermined"
    return violations, _check_record(
        "industry_consistency", "isic", version, source, crosswalk, status, reason,
        assumed_version=assumed,
        evaluated=evaluated,
        inconsistent_industrycat10=bad_cat10,
        inconsistent_industrycat4=(bad_cat4 if has_cat4 else None),
        industrycat4_checked=has_cat4,
        codes_outside_crosswalk=unresolved,
    )


def check_occupation(frame: pd.DataFrame, version: str | None, source: str,
                     directory: Path | None, index: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """occup_isco -> occup (and occup_skill when present)."""
    violations: list[str] = []
    if not {"occup_isco", "occup"} <= set(frame):
        return violations, _check_record(
            "occupation_consistency", "isco", version, source, None, "not_applicable",
            "occup_isco and occup are not both present in the dataset",
        )

    assumed = False
    if version is None:
        violations.append(_undetermined("isco", "isco_version", "occup_isco/occup"))
        version = str(index.get("undetermined_fallback", {}).get("isco") or "")
        assumed = True
        if not version:
            return violations, _check_record(
                "occupation_consistency", "isco", None, source, None, "not_verified",
                "isco_version undetermined and no fallback is declared in the crosswalk registry",
            )

    crosswalk = load_crosswalk("isco", version, directory, index)
    if crosswalk.get("consistency") != "supported":
        return violations, _check_record(
            "occupation_consistency", "isco", version, source, crosswalk, "not_applicable",
            crosswalk.get("not_applicable_reason", f"no consistency rule for isco version '{version}'"),
            unverified=True,
            consequence=crosswalk.get("consequence"),
        )

    has_skill = "occup_skill" in frame
    columns = ("occup", "occup_skill") if has_skill else ("occup",)
    evaluated = bad_occup = bad_skill = unresolved = 0
    for code, categories in _pairs(frame, "occup_isco", *columns):
        entry = isco_prefix(code, crosswalk)
        if entry is None:
            # Same hole as the industry check: a first digit outside the crosswalk means the
            # derived occupation rests on nothing, and Step 5 flags it.
            if any(not pd.isna(value) for value in categories):
                unresolved += 1
            continue
        category = categories[0]
        if not pd.isna(category):
            evaluated += 1
            if int(category) != int(entry["occup"]):
                bad_occup += 1
        if has_skill and entry.get("occup_skill") is not None:
            skill = categories[1]
            if not pd.isna(skill) and int(skill) != int(entry["occup_skill"]):
                bad_skill += 1

    if bad_occup:
        violations.append("occup is inconsistent with occup_isco")
    if bad_skill:
        violations.append("occup_skill is inconsistent with occup_isco")
    if unresolved:
        violations.append(
            f"occup_isco: {unresolved} observation(s) carry a code whose first digit matches no "
            f"major group of the {version} crosswalk, so the occupation categories derived from "
            f"them cannot be verified (usually isco_version is wrong or the code was never recoded)"
        )

    status = "failed" if (bad_occup or bad_skill or unresolved) else "passed"
    reason = "consistent" if status == "passed" else "derived occupation categories disagree with the ISCO code"
    if assumed:
        status = "not_verified"
        reason = f"evaluated against the declared fallback crosswalk '{version}' because isco_version is undetermined"
    return violations, _check_record(
        "occupation_consistency", "isco", version, source, crosswalk, status, reason,
        assumed_version=assumed,
        evaluated=evaluated,
        inconsistent_occup=bad_occup,
        inconsistent_occup_skill=(bad_skill if has_skill else None),
        occup_skill_checked=has_skill,
        codes_outside_crosswalk=unresolved,
    )


# --------------------------------------------------------------------------- #
# Gate                                                                        #
# --------------------------------------------------------------------------- #

def validate(frame: pd.DataFrame, schema: dict[str, Any], isic_version: str | None = None,
             isco_version: str | None = None, crosswalk_dir: Path | None = None,
             checks: list[dict[str, Any]] | None = None,
             classifications: dict[str, Any] | None = None) -> list[str]:
    """Return the violation messages. ``checks`` and ``classifications``, if given,
    are filled with the structured records for the JSON sidecar."""
    violations: list[str] = []
    for name, rule in schema.get("variables", {}).items():
        if name not in frame: continue
        series = frame[name]
        if rule.get("type") == "string" and rule.get("allowed_string_lengths"):
            present = series.astype("string").dropna()
            present = present[present.str.strip() != ""]
            bad = ~present.str.len().isin(rule["allowed_string_lengths"])
            if bad.any(): violations.append(f"{name}: nonmissing strings have disallowed lengths")
        if rule.get("type") == "numeric":
            values = numeric(series)
            bounds = rule.get("allowed_range") or rule.get("range")
            if bounds and not values.empty and ((values < bounds[0]) | (values > bounds[1])).any():
                violations.append(f"{name}: values outside allowed range {bounds}")
            allowed = rule.get("allowed_values")
            if allowed and not values.empty and (~values.isin(allowed)).any():
                violations.append(f"{name}: values outside allowed set")

    index = load_index(crosswalk_dir)
    isic, isic_source = resolve_version(frame, "isic_version", isic_version)
    isco, isco_source = resolve_version(frame, "isco_version", isco_version)
    if classifications is not None:
        classifications["isic"] = {"version": isic, "source": isic_source}
        classifications["isco"] = {"version": isco, "source": isco_source}

    for found, record in (
        check_industry(frame, isic, isic_source, crosswalk_dir, index),
        check_occupation(frame, isco, isco_source, crosswalk_dir, index),
    ):
        violations.extend(found)
        if checks is not None:
            checks.append(record)
        if classifications is not None:
            classifications[record["classification"]]["crosswalk"] = record["crosswalk"]

    for l_var, u_var in [
        ("firmsize_l", "firmsize_u"),
        ("firmsize_l_2", "firmsize_u_2"),
        ("firmsize_l_year", "firmsize_u_year"),
        ("firmsize_l_2_year", "firmsize_u_2_year"),
    ]:
        if {l_var, u_var} <= set(frame):
            l = pd.to_numeric(frame[l_var], errors="coerce")
            u = pd.to_numeric(frame[u_var], errors="coerce")
            both = l.notna() & u.notna()
            if (u[both] < l[both]).any():
                violations.append(f"{u_var} is less than {l_var} for some observations")
    return violations


def write_result(out: Path, payload: dict[str, Any]) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--isic-version", default=None,
                        help="ISIC version token, e.g. isic_4. Defaults to the dataset's isic_version column; "
                             "a disagreement between the two is a hard error.")
    parser.add_argument("--isco-version", default=None,
                        help="ISCO version token, e.g. isco_2008. Defaults to the dataset's isco_version column; "
                             "a disagreement between the two is a hard error.")
    parser.add_argument("--crosswalk-dir", type=Path, default=None,
                        help=f"Directory holding index.json and the crosswalks (default: {CROSSWALK_DIR}).")
    args = parser.parse_args()
    checks: list[dict[str, Any]] = []
    classifications: dict[str, Any] = {}
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "status": "failed",
        "data": str(args.data.resolve()),
        "classifications": classifications, "checks": checks,
        "unverified_checks": [], "violations": [],
    }
    try:
        violations = validate(
            read_data(args.data), load_json(args.schema),
            isic_version=args.isic_version, isco_version=args.isco_version,
            crosswalk_dir=args.crosswalk_dir, checks=checks, classifications=classifications,
        )
        unverified = [
            f"{item['check']} is {item['status']} for {item.get('version') or 'an undetermined version'}"
            for item in checks if item.get("unverified") or item["status"] == "not_verified"
        ]
        result["status"] = "failed" if violations else "passed"
        result["unverified_checks"] = unverified
        result["violations"] = violations
        write_result(args.out, result)
        if violations: raise ValueError("; ".join(violations))
        for note in unverified:
            print(f"STEP 3 SEMANTIC GATE UNVERIFIED: {note}; a human must check it", file=sys.stderr)
    except CrosswalkError as exc:
        result["status"] = "failed"
        result["violations"] = [f"crosswalk selection failed: {exc}"]
        try: write_result(args.out, result)
        except OSError: pass
        print(f"STEP 3 SEMANTIC GATE FAILED: {exc}", file=sys.stderr); return 2
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"STEP 3 SEMANTIC GATE FAILED: {exc}", file=sys.stderr); return 2
    print(f"STEP 3 SEMANTIC GATE PASSED: {args.data}"); return 0

if __name__ == "__main__": raise SystemExit(main())
