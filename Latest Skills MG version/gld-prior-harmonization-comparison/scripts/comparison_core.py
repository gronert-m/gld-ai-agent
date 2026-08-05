"""Deterministic primitives for GLD prior-harmonization comparison."""

from __future__ import annotations

import difflib
import fnmatch
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Iterable

SURVEY_RE = re.compile(
    r"^(?P<country>[A-Z]{3})_(?P<year>[0-9]{4})_(?P<survey>[A-Za-z0-9-]+)$"
)
VERSION_RE = re.compile(r"_V(?P<mast>[0-9]+)_M_V(?P<alt>[0-9]+)_A_GLD$", re.I)
OPEN_TEMPLATE = r"^\s*\*<_{tag}_>\s*$"
CLOSE_TEMPLATE = r"^\s*\*</_{tag}_>\s*$"
IDENTIFIER = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)(?![A-Za-z0-9_])")
WILDCARD = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*[?*][A-Za-z0-9_?*]*)(?![A-Za-z0-9_])")
VAR_RANGE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)-([A-Za-z_][A-Za-z0-9_]*)(?![A-Za-z0-9_])")

MANUAL_TARGETS = ["subnatid1", "marital", "{education}", "lstatus", "empstat", "whours"]
AI_TARGETS = [
    "hhid", "pid", "weight", "weight_q", "weight_m", "subnatidsurvey",
    "{education}", "migrated_binary", "migrated_years", "isic_version",
    "isco_version", "industrycat_isic", "occup_isco", "lstatus", "lstatus_year",
]

# Tokens that are Stata language rather than implicit raw-variable references.
# An explicitly mapped source with one of these unusual names is still retained.
STATA_SYNTAX_IDENTIFIERS = {
    "append", "assert", "by", "bysort", "capture", "clonevar", "collapse",
    "cond", "contract", "decode", "destring", "drop", "egen", "else",
    "encode", "foreach", "forvalues", "generate", "gen", "global", "if", "in",
    "inlist", "inrange", "keep", "label", "local", "merge", "missing",
    "noisily", "order", "preserve", "quietly", "recode", "rename", "replace",
    "reshape", "restore", "sort", "string", "substr", "tempfile", "tempname",
    "tempvar", "using", "values", "variable", "while",
}


def read_text(path: Path) -> str:
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def stable_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_survey_id(value: str) -> dict[str, Any]:
    match = SURVEY_RE.fullmatch(value)
    if not match:
        raise ValueError(
            "Survey id must match CCC_YYYY_Survey using a single four-digit year "
            "and letters, digits, or hyphens in Survey"
        )
    result: dict[str, Any] = match.groupdict()
    result["year"] = int(result["year"])
    result["id"] = value
    return result


def parse_version(name: str) -> tuple[int, int] | None:
    match = VERSION_RE.search(name)
    if not match:
        return None
    return int(match.group("mast")), int(match.group("alt"))


def select_prior_survey(corpus_root: Path, current: dict[str, Any]) -> dict[str, Any] | None:
    if not corpus_root.exists():
        raise ValueError(
            f"--corpus-root {corpus_root} does not exist. This is a configuration error, "
            "not evidence of a first-year survey with no prior harmonization: fix the path "
            "(it must be the folder whose immediate children are COUNTRYCODE folders, e.g. "
            "the parent of 'ZAF/') rather than letting Step 4 silently report 'no_prior'."
        )
    country_root = corpus_root / current["country"]
    if not country_root.exists():
        return None
    candidates: list[dict[str, Any]] = []
    pattern = re.compile(
        rf"^{re.escape(current['country'])}_(?P<year>[0-9]{{4}})_{re.escape(current['survey'])}$",
        re.I,
    )
    for group in country_root.iterdir():
        if not group.is_dir():
            continue
        match = pattern.fullmatch(group.name)
        if not match:
            continue
        year = int(match.group("year"))
        if not current["year"] - 6 <= year < current["year"]:
            continue
        versions = [
            (version, child)
            for child in group.iterdir()
            if child.is_dir() and (version := parse_version(child.name)) is not None
        ]
        if not versions:
            continue
        # Latest version = highest (vermast, veralt) tuple, e.g. V02_M_V01_A_GLD
        # outranks V01_M_V99_A_GLD, and V01_M_V03_A_GLD outranks V01_M_V02_A_GLD.
        version, version_dir = max(versions, key=lambda item: item[0])
        candidates.append({
            "countrycode": current["country"],
            "year": year,
            "survey": current["survey"],
            "survey_id": group.name,
            "version": f"V{version[0]:02d}_M_V{version[1]:02d}_A_GLD",
            "vermast": version[0],
            "veralt": version[1],
            "group_dir": group,
            "version_dir": version_dir,
        })
    return max(candidates, key=lambda item: item["year"]) if candidates else None


def _transform_stata(
    text: str, *, remove_comments: bool, mask_strings: bool,
) -> str:
    """Lex Stata comments plus simple and compound quoted strings."""
    output: list[str] = []
    index = 0
    in_block = False
    quote: str | None = None
    line_has_nonspace = False
    while index < len(text):
        char = text[index]
        next_char = text[index + 1] if index + 1 < len(text) else ""
        if in_block:
            if char == "*" and next_char == "/":
                in_block = False
                index += 2
            else:
                if char == "\n":
                    output.append("\n")
                    line_has_nonspace = False
                index += 1
            continue
        if quote == "compound":
            if char == '"' and next_char == "'":
                output.extend((" ", " ") if mask_strings else (char, next_char))
                quote = None
                index += 2
                continue
            output.append(" " if mask_strings and char != "\n" else char)
            if char == "\n":
                line_has_nonspace = False
            index += 1
            continue
        if quote == "simple":
            if char == '"':
                output.append(" " if mask_strings else char)
                quote = None
                index += 1
                continue
            if char == "\n":
                raise ValueError("Unclosed simple quoted string before end of line")
            output.append(" " if mask_strings else char)
            index += 1
            continue
        if char == "`" and next_char == '"':
            output.extend((" ", " ") if mask_strings else (char, next_char))
            quote = "compound"
            line_has_nonspace = True
            index += 2
            continue
        if char == '"':
            output.append(" " if mask_strings else char)
            quote = "simple"
            line_has_nonspace = True
            index += 1
            continue
        if remove_comments and char == "/" and next_char == "*":
            in_block = True
            index += 2
            continue
        if remove_comments and char == "/" and next_char == "/":
            while index < len(text) and text[index] != "\n":
                index += 1
            continue
        if remove_comments and char == "*" and not line_has_nonspace:
            while index < len(text) and text[index] != "\n":
                index += 1
            continue
        output.append(char)
        if char == "\n":
            line_has_nonspace = False
        elif not char.isspace():
            line_has_nonspace = True
        index += 1
    if in_block:
        raise ValueError("Unclosed /* */ Stata block comment")
    if quote:
        raise ValueError(f"Unclosed {quote} Stata quoted string")
    return "".join(output)


def strip_stata_comments(text: str) -> str:
    """Remove *, //, and /* */ comments outside Stata quoted strings."""
    return _transform_stata(text, remove_comments=True, mask_strings=False)


def mask_quoted_strings(text: str) -> str:
    return _transform_stata(text, remove_comments=False, mask_strings=True)


def collapse_code_whitespace(text: str) -> str:
    lines: list[str] = []
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line: list[str] = []
        in_quote = False
        pending_space = False
        for char in raw_line.strip():
            if char == '"':
                if pending_space and line:
                    line.append(" ")
                pending_space = False
                in_quote = not in_quote
                line.append(char)
            elif char.isspace() and not in_quote:
                pending_space = True
            else:
                if pending_space and line:
                    line.append(" ")
                pending_space = False
                line.append(char)
        normalized = "".join(line).strip()
        if normalized:
            lines.append(normalized)
    return "\n".join(lines)


def normalize_code(block: str) -> str:
    return collapse_code_whitespace(strip_stata_comments(block))


def extract_tag_block(program_files: Iterable[Path], target: str) -> dict[str, Any]:
    hits: list[dict[str, Any]] = []
    open_re = re.compile(OPEN_TEMPLATE.format(tag=re.escape(target)), re.MULTILINE)
    close_re = re.compile(CLOSE_TEMPLATE.format(tag=re.escape(target)), re.MULTILINE)
    for path in sorted(program_files, key=lambda item: str(item).lower()):
        text = read_text(path)
        opens = list(open_re.finditer(text))
        for opening in opens:
            closing = close_re.search(text, opening.end())
            if not closing:
                raise ValueError(f"Missing closing tag for {target} in {path}")
            hits.append({
                "path": path,
                "block": text[opening.end():closing.start()],
            })
    if len(hits) != 1:
        raise ValueError(f"Expected exactly one {target} tag block; found {len(hits)}")
    return hits[0]


def normalize_document_text(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", text))


def normalize_unit(value: Any, year: int) -> str:
    text = str(value or "").casefold().replace(str(year), "{year}")
    return normalize_document_text(text)


def project_source_schema(schema: dict[str, Any]) -> dict[str, Any]:
    survey_year = int(schema.get("survey", {}).get("year", 0) or 0)
    units: list[dict[str, Any]] = []
    for unit in schema.get("units", []):
        variables = []
        for variable in unit.get("variables", []):
            labels = variable.get("value_labels") or {}
            variables.append({
                "name": variable.get("name", ""),
                "type": variable.get("type", ""),
                "label": normalize_document_text(variable.get("label")),
                "value_labels": {
                    str(code): normalize_document_text(label)
                    for code, label in sorted(labels.items(), key=lambda item: str(item[0]))
                },
                "universe": normalize_document_text(variable.get("universe")),
            })
        variables.sort(key=lambda item: item["name"].casefold())
        units.append({
            "unit": normalize_unit(unit.get("unit_id"), survey_year),
            "variables": variables,
        })
    units.sort(key=lambda item: item["unit"])
    return {"units": units}


def compare_schema_projections(previous: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    old = project_source_schema(previous)
    new = project_source_schema(current)
    old_text = json.dumps(old, sort_keys=True, ensure_ascii=False, indent=2)
    new_text = json.dumps(new, sort_keys=True, ensure_ascii=False, indent=2)
    diff = list(difflib.unified_diff(
        old_text.splitlines(), new_text.splitlines(),
        fromfile="previous_schema", tofile="current_schema", lineterm="",
    ))
    return {
        "same": old == new,
        "previous_hash": stable_hash(old_text),
        "current_hash": stable_hash(new_text),
        "diff": diff[:200],
    }


def ordered_raw_variables(schema: dict[str, Any]) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for unit in schema.get("units", []):
        ordered = sorted(unit.get("variables", []), key=lambda item: item.get("order", 0))
        for variable in ordered:
            name = str(variable.get("name", ""))
            if name and name not in seen:
                seen.add(name)
                names.append(name)
    return names


def referenced_raw_variables(
    code: str,
    raw_orders: list[list[str]],
    known_targets: set[str],
    explicit_sources: set[str],
) -> set[str]:
    cleaned = mask_quoted_strings(strip_stata_comments(code))
    inventories = [list(dict.fromkeys(order)) for order in raw_orders]
    raw_set = {name for order in inventories for name in order}
    implicit = {
        name for name in raw_set - known_targets
        if name not in STATA_SYNTAX_IDENTIFIERS
    }
    candidates = implicit | explicit_sources
    tokens = set(IDENTIFIER.findall(cleaned))
    found = candidates & tokens
    for pattern in WILDCARD.findall(cleaned):
        found.update(name for name in candidates if fnmatch.fnmatchcase(name, pattern))
    for first, last in VAR_RANGE.findall(cleaned):
        for order in inventories:
            if first in order and last in order:
                start, end = order.index(first), order.index(last)
                if start <= end:
                    found.update(name for name in order[start:end + 1] if name in candidates)
    return found


def source_signature(
    current_sources: Iterable[str],
    prior_code: str,
    raw_orders: list[list[str]],
    known_targets: set[str],
) -> dict[str, Any]:
    expected = {str(value) for value in current_sources}
    observed = referenced_raw_variables(prior_code, raw_orders, known_targets, expected)
    return {
        "same": expected == observed,
        "expected_current_sources": sorted(expected),
        "observed_prior_sources": sorted(observed),
        "missing_in_prior": sorted(expected - observed),
        "additional_in_prior": sorted(observed - expected),
    }


def compare_code(previous_block: str, current_block: str) -> dict[str, Any]:
    previous = normalize_code(previous_block)
    current = normalize_code(current_block)
    diff = list(difflib.unified_diff(
        previous.splitlines(), current.splitlines(),
        fromfile="previous", tofile="current", lineterm="",
    ))
    return {
        "same": previous == current,
        "previous_hash": stable_hash(previous),
        "current_hash": stable_hash(current),
        "diff": diff[:120],
    }


def resolve_targets(template: list[str], education_target: str | None) -> list[str]:
    return [
        education_target if target == "{education}" else target
        for target in template
        if target != "{education}" or education_target is not None
    ]
