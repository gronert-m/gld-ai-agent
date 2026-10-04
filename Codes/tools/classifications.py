"""The ISIC and ISCO code-format sweep: analyze_gld_classification.

The sweep tests how the codes of a column match the official code lists.
Every format except raw pads the code on the left to its full width first.
A code that lost its leading zero (111 for 0111, cereals, division 01)
must never become 1100 (beverages, division 11). 1100 is also a valid
code, so the match rate would show 100% and hide the error.

CHANGED (2026-10-04, build D2b, the crosswalk step): the reader of the
bundled correspondence tables (crosswalk_links). Owner, 2026-10-04: "1 2 6 7
... I think pretty much they are all important" (item 7 of BUILD-PLAN.md
section D: "The crosswalk step (four-digit NACE to ISIC)"). The harmonization
operation crosswalk reads the tables with this one function.
"""
from __future__ import annotations

import csv
import functools
import hashlib
import io
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Iterable, NamedTuple

from safety import resolve_inside_workspace


# The lists that come with the tool. See resources/README.md.
RESOURCES = Path(__file__).resolve().parent / "resources"
RESOURCES_SHOWN = "Codes/tools/resources"


class CrosswalkFile(NamedTuple):
    """One bundled correspondence table: its file, the SHA-256 of its bytes,
    the form of its rows, and the GLD version of its target codes."""

    file: str
    sha256: str
    form: str
    target: str


# CHANGED (2026-10-04, build D2b): the bundled correspondence tables. Each
# file is byte-identical to its source; resources/README.md gives the URL,
# the date and the SHA-256. schema_catalog.CROSSWALK_TABLES names the same
# tables for the proposal schema, and a test checks that the two agree.
CROSSWALK_FILES = {
    "nace2_isic4": CrosswalkFile(
        "NACE2_ISIC4.txt",
        "1220d7f920783418b82d0da6d35cf90a31d69efae47e41835417f5a3bdd5ebfe",
        "unsd_nace2", "isic_4"),
    "isic31_isic4": CrosswalkFile(
        "ISIC31_ISIC4.txt",
        "5edbf40aa5e75dd778782896dc2054a76bcd252c2fbad9f704d00a883a3f66a5",
        "unsd_isic31", "isic_4"),
    "isco88_isco08": CrosswalkFile(
        "from_isco_88_to_isco_08_direct.txt",
        "1c0b0e733c451dd938a6f79ee18d77b8b20e9f8c8f9707606505766a4c58debe",
        "gld_isco", "isco_2008"),
}
_FOUR_DIGITS = re.compile(r"[0-9]{4}")
_NACE_CLASS = re.compile(r"[0-9]{2}\.[0-9]{2}")
_SHORT_DIGITS = re.compile(r"[0-9]{1,4}")


def _table_code(text: str, table: str) -> str:
    """One 4-digit code of a table row, or ValueError."""
    if not _FOUR_DIGITS.fullmatch(text):
        raise ValueError(f"The crosswalk table {table} has a code that is not 4 digits")
    return text


@functools.lru_cache(maxsize=None)
def crosswalk_links(table: str) -> dict[str, tuple[str, ...]]:
    """The target codes of each source code of one bundled table.

    Added (2026-10-04, build D2b). The keys and the targets are 4-digit
    codes. A source code with two or more targets is a split code. The
    file must have the SHA-256 of CROSSWALK_FILES, so a changed table never
    runs. The function reads resources/ only and never downloads a table.

    - nace2_isic4: the class rows of the UNSD table (NACE2code "01.11"). The
      source code is the class without its dot ("0111").
    - isic31_isic4: every row of the UNSD table.
    - isco88_isco08: the rows of the GLD table (isco_08_4dig;isco_88_4dig;
      ...), which lost the leading zeros; both codes are padded to 4."""
    entry = CROSSWALK_FILES.get(table)
    if entry is None:
        raise ValueError(f"{table} is not a bundled crosswalk table")
    data = (RESOURCES / entry.file).read_bytes()
    if hashlib.sha256(data).hexdigest() != entry.sha256:
        raise ValueError(f"The crosswalk table {table} changed: its SHA-256 differs "
                         f"from resources/README.md")
    text = data.decode("utf-8-sig")
    found: dict[str, set[str]] = defaultdict(set)
    if entry.form in ("unsd_nace2", "unsd_isic31"):
        source, target = (("NACE2code", "ISIC4code") if entry.form == "unsd_nace2"
                          else ("ISIC31code", "ISIC4code"))
        for row in csv.DictReader(io.StringIO(text)):
            code = (row.get(source) or "").strip()
            if entry.form == "unsd_nace2":
                if not _NACE_CLASS.fullmatch(code):
                    continue
                code = code.replace(".", "")
            found[_table_code(code, table)].add(
                _table_code((row.get(target) or "").strip(), table))
    else:
        reader = csv.reader(io.StringIO(text), delimiter=";")
        header = next(reader, None)
        if not header or header[:2] != ["isco_08_4dig", "isco_88_4dig"]:
            raise ValueError(f"The crosswalk table {table} has another header")
        for row in reader:
            if not row:
                continue
            target, source = (part.strip() for part in row[:2])
            if not (_SHORT_DIGITS.fullmatch(source) and _SHORT_DIGITS.fullmatch(target)):
                raise ValueError(f"The crosswalk table {table} has a code that is not "
                                 "a number")
            found[left_pad(source, 4)].add(left_pad(target, 4))
    if not found:
        raise ValueError(f"The crosswalk table {table} has no row")
    return {code: tuple(sorted(targets)) for code, targets in sorted(found.items())}
MIN_WIDTH = 2
MAX_WIDTH = 6
MAX_PAD_EXAMPLES = 20
UNMATCHED_SHARE_FLAG = 0.01


def left_pad(code: str, width: int) -> str:
    """The code padded on the left with zeros to the width.

    Added (2026-10-01, B2 new constructions). The sweep and the
    harmonization operation pad_two_digit use this one rule. A code that is
    already as wide as the width, or wider, does not change."""
    return code.zfill(width)


def two_digit_code(code: str, width: int) -> str:
    """The two-digit rule: pad the code to the width, keep the first two
    digits and add "00".

    Added (2026-10-01, B2 new constructions). Owner, 2026-09-30: "take the
    first two digit of the industry and occupation code ... because we can
    recode that to 0100 to 9800"."""
    return left_pad(code, width)[:2] + "00"


def pad_direction_shift(raw_counts: Counter[str] | dict[str, int],
                        width: int) -> dict[str, int]:
    """The codes whose division depends on the pad direction, with counts.

    Added (2026-10-01, B2 new constructions). The division is the first two
    digits. It is compared as stored and padded on the left to the width.
    A code whose two divisions differ is in the result. The result holds
    codes and counts only."""
    return {
        code: cases
        for code, cases in raw_counts.items()
        if code[:2] != left_pad(code, width)[:2]
    }


def code_lists(classification: str) -> dict[str, frozenset[str]]:
    """The codes of each version in the bundled list of ``classification``
    (isic or isco).

    Added (2026-10-01, B2 new constructions). The harmonization run reads
    the lists with this function: the check that every output code is in
    the list of the declared version, and the full-match rule of
    isic_version and isco_version. It reads resources/ only and never
    downloads a list."""
    name = str(classification).lower()
    if name not in {"isic", "isco"}:
        raise ValueError("classification must be 'isic' or 'isco'")
    universes, _labels = _read_helper(RESOURCES / f"{name}_codes.txt")
    return {version: frozenset(codes) for version, codes in universes.items()}


def formats_for_width(width: int) -> tuple[tuple[str, Callable[[str], str]], ...]:
    """The formats the sweep tests for codes of the full width ``width``.

    raw is the code as stored. padded pads it on the left with zeros to
    the width. two_digit pads, then keeps the first two digits and adds
    "00" (the owner's rule for now). first4 pads, then keeps the first
    four digits, only when the width is more than 4. group_plus_0 pads to
    3, then adds "0", only when the width is 3.
    """

    def pad(value: str) -> str:
        return left_pad(value, width)

    formats: list[tuple[str, Callable[[str], str]]] = [
        ("raw", lambda value: value),
        ("padded", pad),
        ("two_digit", lambda value: two_digit_code(value, width)),
    ]
    if width > 4:
        formats.append(("first4", lambda value: pad(value)[:4]))
    if width == 3:
        formats.append(("group_plus_0", lambda value: value.zfill(3) + "0"))
    return tuple(formats)


def analyze_gld_classification(
    *,
    workspace: Path,
    classification: str,
    helper_path: str | None = None,
    codes: list[str] | None = None,
    counts: dict[str, int] | None = None,
    data_path: str | None = None,
    variable: str | None = None,
    documented_version: str | None = None,
    width: int | None = None,
    max_unmatched: int = 20,
) -> dict[str, Any]:
    """Run the GLD ISIC/ISCO code-shape and format match sweep.

    ``width`` is the full width of the code (2 to 6), from the
    documentation. When it is not given, the sweep uses the length of the
    longest observed code and reports width_source "inferred".
    """

    workspace = Path(workspace).resolve()
    classification = classification.lower()
    if classification not in {"isic", "isco"}:
        raise ValueError("classification must be 'isic' or 'isco'")
    if max_unmatched < 1 or max_unmatched > 100:
        raise ValueError("max_unmatched must be between 1 and 100")
    if isinstance(width, float) and width.is_integer():
        # JSON Schema counts 4.0 as an integer, so a chat can send it.
        width = int(width)
    if width is not None and (
        isinstance(width, bool)
        or not isinstance(width, int)
        or not MIN_WIDTH <= width <= MAX_WIDTH
    ):
        raise ValueError(f"width must be a whole number from {MIN_WIDTH} to {MAX_WIDTH}")
    if data_path and codes is not None:
        raise ValueError("Provide either data_path or codes, not both")
    if data_path and not variable:
        raise ValueError("variable is required when data_path is provided")
    if not data_path and codes is None and counts is None:
        raise ValueError("Provide codes, counts, or a data_path and variable")

    helper, helper_shown, helper_source = _resolve_helper(
        workspace, classification, helper_path
    )
    universes, labels = _read_helper(helper)
    raw_counts, storage = _load_raw_counts(
        workspace=workspace,
        codes=codes,
        counts=counts,
        data_path=data_path,
        variable=variable,
    )
    if not raw_counts:
        raise ValueError("No nonmissing classification codes were supplied")

    total_cases = sum(raw_counts.values())
    lengths = sorted({len(code) for code in raw_counts})
    if width is None:
        width = max(lengths)
        width_source = "inferred"
    else:
        width_source = "documented"
    formats = formats_for_width(width)
    sweep: list[dict[str, Any]] = []
    details: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for version, universe in sorted(universes.items()):
        for config, transform in formats:
            formatted = {raw: transform(raw) for raw in raw_counts}
            distinct = set(formatted.values())
            matched = distinct & universe
            unmatched = distinct - universe
            unmatched_rows = _unmatched_rows(
                raw_counts,
                formatted,
                unmatched,
                labels.get(version, {}),
                total_cases,
            )
            unmatched_cases = sum(row["cases"] for row in unmatched_rows)
            unmatched_share = unmatched_cases / total_cases if total_cases else 0.0
            any_code_over_threshold = any(
                row["share"] > UNMATCHED_SHARE_FLAG for row in unmatched_rows
            )
            row = {
                "version": version,
                "configuration": config,
                "distinct_codes": len(distinct),
                "matched_codes": len(matched),
                "match_rate": round(100 * len(matched) / len(distinct), 3),
                "unmatched_cases": unmatched_cases,
                "unmatched_share": round(unmatched_share, 6),
                "human_review": any_code_over_threshold
                or unmatched_share > UNMATCHED_SHARE_FLAG,
            }
            sweep.append(row)
            details[(version, config)] = unmatched_rows

    best_rate = max(row["match_rate"] for row in sweep)
    best_rows = [row for row in sweep if row["match_rate"] == best_rate]
    best_matches = [
        {
            **row,
            "unmatched": details[(row["version"], row["configuration"])][
                :max_unmatched
            ],
        }
        for row in best_rows[:10]
    ]

    documented_matches: list[dict[str, Any]] = []
    if documented_version:
        canonical_documented = _canonical_version(documented_version)
        candidates = [
            row
            for row in sweep
            if _canonical_version(row["version"]) == canonical_documented
        ]
        if candidates:
            documented_best = max(row["match_rate"] for row in candidates)
            documented_matches = [
                {
                    **row,
                    "unmatched": details[(row["version"], row["configuration"])][
                        :max_unmatched
                    ],
                }
                for row in candidates
                if row["match_rate"] == documented_best
            ]

    return {
        "ok": True,
        "classification": classification,
        "helper_path": helper_shown,
        "helper_source": helper_source,
        "source": {
            "data_path": data_path,
            "variable": variable,
            "storage": storage,
        },
        "code_shape": {
            "nonmissing_cases": total_cases,
            "distinct_codes": len(raw_counts),
            "observed_lengths": lengths,
            "minimum_code": min(raw_counts),
            "maximum_code": max(raw_counts),
        },
        "width": width,
        "width_source": width_source,
        "formats": [name for name, _ in formats],
        "pad_direction_warning": _pad_direction_warning(
            raw_counts, width, width_source, lengths
        ),
        "candidate_sweep": sweep,
        "best_match_rate": best_rate,
        "best_matches": best_matches,
        "documented_version": documented_version,
        "documented_version_best_matches": documented_matches,
        "decision_required": True,
        "decision_note": (
            "Match rates are code-level evidence, not an automatic version choice. "
            "Confirm documentation, labels, detailed-code shape, and broad-variable "
            "triangulation before choosing a version or coding level. Every "
            "format except raw pads the code on the left to the width first, "
            "so give the documented width."
        ),
    }


def _resolve_helper(
    workspace: Path,
    classification: str,
    helper_path: str | None,
) -> tuple[Path, str, str]:
    """The code list to read, the path to show, and where it came from.

    A given helper_path wins. Else exactly one list in the workspace wins.
    Else the tool reads its own list in resources/. It never downloads.
    """
    if helper_path:
        helper = resolve_inside_workspace(workspace, helper_path)
        if not helper.is_file():
            raise FileNotFoundError(f"Helper file does not exist: {helper_path}")
        return helper, helper.relative_to(workspace).as_posix(), "workspace"

    filename = f"{classification}_codes.txt"
    matches = [
        path.resolve()
        for path in workspace.rglob(filename)
        if path.is_file() and workspace in path.resolve().parents
    ]
    if len(matches) > 1:
        relative = [path.relative_to(workspace).as_posix() for path in matches[:20]]
        raise ValueError(f"Multiple {filename} files found; choose helper_path: {relative}")
    if matches:
        return matches[0], matches[0].relative_to(workspace).as_posix(), "workspace"
    bundled = RESOURCES / filename
    if not bundled.is_file():
        raise FileNotFoundError(
            f"Could not find {filename} inside the workspace or in "
            f"{RESOURCES_SHOWN}; provide helper_path"
        )
    return bundled, f"{RESOURCES_SHOWN}/{filename}", "bundled"


def _read_helper(
    path: Path,
) -> tuple[dict[str, set[str]], dict[str, dict[str, str]]]:
    universes: dict[str, set[str]] = defaultdict(set)
    labels: dict[str, dict[str, str]] = defaultdict(dict)
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Helper file has no header: {path}")
        columns = {name.lower(): name for name in reader.fieldnames}
        if "code" not in columns or "version" not in columns:
            raise ValueError("Helper file must contain Code and Version columns")
        for row in reader:
            code = _raw_code(row.get(columns["code"]))
            version = (row.get(columns["version"]) or "").strip()
            if not code or not version:
                continue
            universes[version].add(code)
            if "label" in columns:
                labels[version][code] = (row.get(columns["label"]) or "").strip()
    if not universes:
        raise ValueError(f"Helper file contains no usable codes: {path}")
    return dict(universes), dict(labels)


def _load_raw_counts(
    *,
    workspace: Path,
    codes: list[str] | None,
    counts: dict[str, int] | None,
    data_path: str | None,
    variable: str | None,
) -> tuple[Counter[str], str]:
    if data_path:
        path = resolve_inside_workspace(workspace, data_path)
        if not path.is_file():
            raise FileNotFoundError(f"Data file does not exist: {data_path}")
        values = _read_data_column(path, variable or "")
        normalized = [_raw_code(value) for value in values]
        return Counter(value for value in normalized if value), path.suffix.lower()

    result: Counter[str] = Counter()
    if counts:
        for value, count in counts.items():
            normalized = _raw_code(value)
            if not normalized:
                continue
            if not isinstance(count, int) or count < 0:
                raise ValueError("counts values must be nonnegative integers")
            result[normalized] += count
    elif codes is not None:
        result.update(value for value in (_raw_code(item) for item in codes) if value)
    return result, "provided"


def _read_data_column(path: Path, variable: str) -> Iterable[Any]:
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None or variable not in reader.fieldnames:
                raise ValueError(f"Variable not found in CSV: {variable}")
            return [row.get(variable) for row in reader]
    if path.suffix.lower() == ".dta":
        try:
            import pandas as pd
        except ImportError as exc:
            raise RuntimeError("Install the gld extra to inspect Stata datasets") from exc
        frame = pd.read_stata(path, columns=[variable], convert_categoricals=False)
        return frame[variable].tolist()
    raise ValueError("Classification data_path must be a .csv or .dta file")


def _raw_code(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        if value.is_integer():
            return str(int(value))
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null"}:
        return ""
    return text


def _unmatched_rows(
    raw_counts: Counter[str],
    formatted: dict[str, str],
    unmatched: set[str],
    labels: dict[str, str],
    total_cases: int,
) -> list[dict[str, Any]]:
    rows = [
        {
            "raw_code": raw,
            "candidate_code": formatted[raw],
            "label": labels.get(formatted[raw], ""),
            "cases": cases,
            "share": round(cases / total_cases, 6) if total_cases else 0.0,
        }
        for raw, cases in raw_counts.items()
        if formatted[raw] in unmatched
    ]
    return sorted(rows, key=lambda row: (-row["cases"], row["raw_code"]))


def _canonical_version(value: str) -> str:
    normalized = value.strip().lower().replace("isic_3_1", "isic_3.1")
    if normalized == "isic_31":
        return "isic_3.1"
    return normalized


def _pad_direction_warning(
    raw_counts: Counter[str],
    width: int,
    width_source: str,
    lengths: list[int],
) -> dict[str, Any] | None:
    """The codes whose division depends on the pad direction.

    Only for mixed lengths with an inferred width. The division is the
    first two digits. It is compared as stored (padded to its own length,
    so unchanged) and padded on the left to the width. The examples are
    codes only, at most MAX_PAD_EXAMPLES of them.
    """
    if width_source != "inferred" or len(lengths) < 2:
        return None
    shifted = pad_direction_shift(raw_counts, width)
    if not shifted:
        return None
    distinct = len(shifted)
    cases = sum(shifted.values())
    examples = sorted(shifted, key=lambda code: (-shifted[code], code))
    return {
        "message": (
            f"the pad direction decides the division for {distinct} codes "
            f"({cases} cases): use the documented width"
        ),
        "distinct_codes": distinct,
        "cases": cases,
        "examples": examples[:MAX_PAD_EXAMPLES],
    }
