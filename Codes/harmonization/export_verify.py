"""Verify one generated export locally before publishing its exact bytes.

The assembly and final program run in Stata's guarded scratch folder. The
generated output-directory setup and final save are removed; the runner
owns both scratch saves. Validation-only row and key columns survive the
final keep so sorting cannot hide row mismatches. Reports contain counts
and column names, never data values.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from typing import Any, Callable, Mapping
import uuid

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness", HERE.parent / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import stata_exec  # noqa: E402
# Added (2026-11-14, table of differences): the path of a saved file. The
# import is at the top, because a test replaces sys.modules during a run.
import approved_values  # noqa: E402

ROW_TOKEN = "_gld_export_row"
ASSEMBLY_END = "* GLD_EXPORT_ASSEMBLY_END"
FINAL_KEEP = "* GLD_EXPORT_FINAL_KEEP"
FINAL_SAVE = "* GLD_EXPORT_FINAL_SAVE"
OUTPUT_SETUP_BEGIN = "* GLD_EXPORT_OUTPUT_SETUP_BEGIN"
OUTPUT_SETUP_END = "* GLD_EXPORT_OUTPUT_SETUP_END"


class ExportVerificationError(ValueError):
    """The export cannot be verified or safely published."""

    def __init__(self, message: str, *, details: dict | None = None,
                 mismatches: list | None = None):
        super().__init__(message)
        self.details = details or {}
        # Added (2026-11-14, table of differences): each variable of the
        # final compare that differs, from _compare_final.
        self.mismatches = mismatches or []


def _get(result: Any, name: str, default=None):
    return result.get(name, default) if isinstance(result, Mapping) else getattr(result, name, default)


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _report_path(result) -> Path:
    return Path(_get(result, "path")).with_suffix(".verification.json")


def _snapshots(result, text: str) -> dict[str, str]:
    """Pin the candidate, its manifest, approved data, inputs and decisions."""
    import template_locals

    paths = {Path(_get(result, "path")), Path(_get(result, "dataset_path")),
             Path(_get(result, "manifest_path"))}
    folders, problem = template_locals.folders(text)
    # The export has no prep local; path_in_stata still expands normally.
    raw = folders.get("path_in_stata")
    if not raw:
        raise ExportVerificationError("The generated input directory cannot be resolved.")
    plan = _get(result, "plan", {}) or {}
    names = [plan.get("master"), *(s.get("input") for s in plan.get("steps", []))]
    for name in names:
        if name:
            source = (Path(raw) / str(name)).resolve()
            if not source.is_relative_to(Path(raw).resolve()):
                raise ExportVerificationError("An assembly input escapes its input directory.")
            paths.add(source)
    if any(not p.is_file() or p.is_symlink() for p in paths):
        raise ExportVerificationError("A verification input is missing or is a symbolic link.")
    snapshots = {str(p.absolute()): _sha(p) for p in sorted(paths)}
    # Absence is a decision input too: a new pointer or a revoked skip must
    # invalidate the export even when all included approvals are unchanged.
    for path in _get(result, "control_paths", ()):
        path = Path(path)
        if _get(result, "report_path") and path == Path(_get(result, "report_path")):
            continue
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ExportVerificationError("An export control file is not a regular file.")
        snapshots[str(path.absolute())] = _sha(path) if path.is_file() else "absent"
    return snapshots


def _validation_code(text: str, row_key: tuple[str, ...] = (),
                     output_dirs: tuple[Path, ...] = ()) -> tuple[str, str]:
    """Modify only exact generated markers, leaving the candidate untouched."""
    if output_dirs:
        expected = "\n".join([OUTPUT_SETUP_BEGIN,
            *[f'capture mkdir "{Path(directory).as_posix()}"' for directory in output_dirs],
            OUTPUT_SETUP_END])
        if (text.count(expected) != 1 or text.count(OUTPUT_SETUP_BEGIN) != 1
                or text.count(OUTPUT_SETUP_END) != 1):
            raise ExportVerificationError("The generated output-directory setup changed.")
        # CHANGED (2026-10-28, readable export): the comment of the check copy
        # reads like a comment of a GLD harmonizer. It read "* Output
        # directories are not created during verification."
        # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        text = text.replace(expected, "* The check makes no output folder", 1)
    elif OUTPUT_SETUP_BEGIN in text or OUTPUT_SETUP_END in text:
        raise ExportVerificationError("The generated output-directory setup has no pinned directories.")
    lines = text.splitlines()
    markers = [line.strip() for line in lines]
    for marker in (ASSEMBLY_END, FINAL_KEEP, FINAL_SAVE):
        if markers.count(marker) != 1:
            raise ExportVerificationError("The candidate lacks unique generated validation markers.")
    assembly, keep, save = (markers.index(m) for m in (ASSEMBLY_END, FINAL_KEEP, FINAL_SAVE))
    if not assembly < keep < save or keep + 1 >= len(lines) or save + 1 >= len(lines):
        raise ExportVerificationError("The generated validation markers are out of order.")
    if not lines[keep + 1].lstrip().startswith("keep ") or "///" in lines[keep + 1]:
        raise ExportVerificationError("The generated final keep is not one complete command.")
    if lines[save + 1].strip() != 'save "`path_output\'/`out_file\'", replace':
        raise ExportVerificationError("The generated final save has changed.")
    key_tokens = [f"_gld_export_k{i}" for i in range(len(row_key))]
    if any(token in text for token in [ROW_TOKEN, *key_tokens]):
        raise ExportVerificationError("The candidate already uses the validation row token.")
    if not row_key or any(not re.fullmatch(r"[^\W\d]\w*", key) for key in row_key):
        raise ExportVerificationError("A valid stable assembly row key is required.")
    prefix = "\n".join(lines[:assembly]) + "\n"
    lines[keep + 1] += " " + " ".join([ROW_TOKEN, *key_tokens])
    # CHANGED (2026-10-28, readable export): the words of the comment. They
    # were "* Final save supplied by the isolated verification runner."
    # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
    lines[save + 1] = "* The check saves the final data in its own folder"
    lines[assembly + 1:assembly + 1] = [f"generate long {ROW_TOKEN} = _n", *(
        f"clonevar {token} = {key}" for key, token in zip(row_key, key_tokens))]
    final = "\n".join(lines) + "\n"
    # Both runs must pass the existing disk-write and command guard before
    # Stata starts. A second save or any unmarked output is never rewritten.
    if stata_exec.lint(prefix) or stata_exec.lint(final):
        raise ExportVerificationError("The generated export fails the Stata execution guard.")
    return prefix, final


def _read(path: Path):
    import pyreadstat
    return pyreadstat.read_dta(str(path), apply_value_formats=False,
                              disable_datetime_conversion=True, user_missing=True)


def _missing(value: Any) -> bool:
    if value is None:
        return True
    try:
        return bool(math.isnan(value))
    except (TypeError, ValueError):
        return False


def _cell(value: Any):
    return ("missing",) if _missing(value) else ("value", value)


def _align(expected, actual, keys: tuple[str, ...]) -> list[int]:
    """Map actual assembly rows to approved rows by a unique, stable key."""
    if not keys or any(k not in expected or k not in actual for k in keys):
        raise ExportVerificationError("A shared stable assembly row key is required.")
    if len(expected) != len(actual):
        raise ExportVerificationError("The compact assembly has a different row count.")
    def index(frame):
        rows = [tuple(_cell(v) for v in row) for row in frame[list(keys)].itertuples(index=False, name=None)]
        if len(set(rows)) != len(rows):
            raise ExportVerificationError("The assembly row key is not unique; alignment is unverified.")
        return rows
    approved, generated = index(expected), index(actual)
    lookup = {key: row for row, key in enumerate(approved)}
    if set(approved) != set(generated):
        raise ExportVerificationError("The compact assembly has different row keys.")
    return [lookup[key] for key in generated]


def _compare_assembly(expected, actual, expected_meta, actual_meta, keys) -> list[int]:
    if list(expected.columns) != list(actual.columns):
        raise ExportVerificationError("The compact assembly has different columns or column order.")
    mapping = _align(expected, actual, tuple(keys))
    for name in expected.columns:
        values = expected[name].tolist()
        if any(_cell(values[row]) != _cell(value)
               for row, value in zip(mapping, actual[name].tolist())):
            raise ExportVerificationError(f"The compact assembly differs in column {name}.")
    for field in ("readstat_variable_types", "column_names_to_labels", "variable_value_labels"):
        if getattr(expected_meta, field, None) != getattr(actual_meta, field, None):
            raise ExportVerificationError(f"The compact assembly has different {field} metadata.")
    return mapping


def _same_result(expected, actual, storage: str) -> bool:
    if _missing(expected):
        return _missing(actual) or (storage == "string" and actual == "")
    if isinstance(expected, str):
        return isinstance(actual, str) and expected == actual
    if _missing(actual) or isinstance(actual, str):
        return False
    try:
        left, right = float(expected), float(actual)
    except (TypeError, ValueError):
        return False
    if storage == "float":
        import struct
        left = struct.unpack("f", struct.pack("f", left))[0]
    return left == right or (math.isfinite(left) and math.isfinite(right)
                             and abs(left - right) <= 8 * math.ulp(left))


# Added (2026-11-14, table of differences): a data minimum. For these
# variables the table also shows the youngest ages on each side.
DATA_MINIMUMS = frozenset({"minlaborage", "ed_mod_age"})
TABLE_PAIRS = 10


def _shown(value: Any) -> str:
    if _missing(value) or value == "":
        return "blank"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _mismatch(name: str, pairs: list, kind: str, ages, mapping) -> dict:
    """One row of the table of differences. Added (2026-11-14, table of
    differences). pairs holds (replay value, final value) for each final row.
    The entry holds the row count, up to TABLE_PAIRS distinct pairs with
    their row counts (most rows first) and, for a data minimum, the three
    youngest ages with a value on each side. Only report.md and the screen
    show the pairs and the ages. The verification record keeps no value."""
    counts: dict[tuple[str, str], int] = {}
    differ = []
    for index, (left, right) in enumerate(pairs):
        if not _same_result(left, right, kind):
            differ.append(index)
            key = (_shown(left), _shown(right))
            counts[key] = counts.get(key, 0) + 1
    entry = {"variable": name, "rows": len(differ),
             "pairs": sorted(counts.items(), key=lambda item: -item[1])[:TABLE_PAIRS]}
    if name in DATA_MINIMUMS and ages is not None:
        def youngest(side: int) -> list[str]:
            found = sorted({ages[mapping[i]] for i, pair in enumerate(pairs)
                            if not _missing(pair[side]) and pair[side] != ""
                            and not _missing(ages[mapping[i]])})
            return [_shown(age) for age in found[:3]]
        entry["youngest"] = (youngest(0), youngest(1))
    return entry


def _mismatch_table(mismatches: list) -> list[str]:
    """The lines of the table of differences for report.md and the screen."""
    lines = []
    for entry in mismatches:
        lines.append(f"- {entry['variable']}: {entry['rows']} rows differ "
                     f"(replay value -> final value).")
        for (left, right), rows in entry["pairs"]:
            lines.append(f"  - {left} -> {right}: {rows} rows")
        if "youngest" in entry:
            replay, final = (", ".join(ages) or "none" for ages in entry["youngest"])
            lines.append(f"  - The youngest ages with a replay value: {replay}.")
            lines.append(f"  - The youngest ages with a final value: {final}.")
    return lines


def _mismatch_record(result, mismatches: list, final_path) -> list[dict]:
    """The value-free part of the table for the verification record: the
    name, the row count, the two paths and saved_file."""
    entries = []
    for entry in mismatches:
        saved = approved_values.path_of(Path(_get(result, "survey")), entry["variable"])
        entries.append({"variable": entry["variable"], "rows": entry["rows"],
                        "final_path": str(final_path), "saved_path": str(saved),
                        "saved_file": saved.is_file()})
    return entries


def _compare_final(expected: Mapping[str, list], actual, meta,
                   approved, keys: tuple[str, ...], aliases: Mapping[str, str],
                   alias_values: Mapping[str, list] | None = None) -> dict:
    if ROW_TOKEN not in actual or len(actual) != len(approved):
        raise ExportVerificationError("The final dataset lost its validation row identity.")
    tokens = actual[ROW_TOKEN].tolist()
    if any(_missing(v) or not float(v).is_integer() for v in tokens):
        raise ExportVerificationError("The final validation row identity is invalid.")
    rows = [int(v) - 1 for v in tokens]
    if set(rows) != set(range(len(approved))) or len(set(rows)) != len(rows):
        raise ExportVerificationError("The final dataset changed or duplicated assembly rows.")
    key_tokens = [f"_gld_export_k{i}" for i in range(len(keys))]
    if any(token not in actual for token in key_tokens):
        raise ExportVerificationError("The final dataset lost its stable assembly key.")
    keyed = actual[key_tokens].rename(columns=dict(zip(key_tokens, keys)))
    mapping = _align(approved, keyed, keys)
    types = getattr(meta, "readstat_variable_types", {})
    # CHANGED (2026-11-14, table of differences): the loop collects each
    # variable that differs and raises one error after the loop. The first
    # sentence of the reason still names the first variable, because
    # _comparison_diagnostics reads the name from it.
    mismatches = []
    for name, values in expected.items():
        if len(values) != len(approved):
            raise ExportVerificationError(f"The replay has a different row count for {name}.")
        if name not in actual:
            if all(_missing(v) or v == "" for v in values):
                continue
            raise ExportVerificationError(f"The final dataset is missing approved variable {name}.")
        pairs = [(values[row], value) for row, value in zip(mapping, actual[name].tolist())]
        if any(not _same_result(left, right, types.get(name, "")) for left, right in pairs):
            mismatches.append(_mismatch(name, pairs, types.get(name, ""),
                                        expected.get("age"), mapping))
    if mismatches:
        names = [entry["variable"] for entry in mismatches]
        reason = f"The final dataset differs from approved replay for {names[0]}."
        if len(names) > 1:
            reason += f" It also differs for {', '.join(names[1:])}."
        raise ExportVerificationError(reason, mismatches=mismatches)
    for alias, raw in aliases.items():
        source = (alias_values or {}).get(alias)
        if source is None and raw in approved:
            source = approved[raw].tolist()
        if source is None or len(source) != len(approved):
            raise ExportVerificationError("A preserved raw-column alias is missing.")
        if alias not in actual:
            if all(_missing(v) or v == "" for v in source):
                continue
            raise ExportVerificationError("A preserved raw-column alias is missing.")
        if any(not _same_result(source[row], value, types.get(alias, ""))
               for row, value in zip(mapping, actual[alias].tolist())):
            raise ExportVerificationError(f"The preserved raw-column alias {alias} changed.")
    return {"rows": len(rows), "variables_compared": len(expected),
            "aliases_compared": len(aliases)}


def _alias_values(result, replay: Mapping[str, list], approved) -> dict[str, list]:
    """Preservation reads the same approved-input overlay as its owning block."""
    values = {}
    for alias, source in (_get(result, "aliases", {}) or {}).items():
        owners = [record for record in _get(result, "records", ())
                  if any(entry.get("name") == alias for entry in
                         ((_get(record, "proposal", {}) or {}).get("preserve_and_compare", {})
                          or {}).get("preserved_names", []))]
        if len(owners) == 1 and source in _get(owners[0], "inputs", ()):
            if source not in replay:
                raise ExportVerificationError("A preserved alias needs an unavailable approved input.")
            values[alias] = list(replay[source])
        elif source in approved:
            values[alias] = approved[source].tolist()
        else:
            raise ExportVerificationError("A preserved alias source cannot be replayed.")
    return values


def _compare_pending(pending: Mapping, actual, meta) -> None:
    """Skipped and deferred variables may never acquire values during repair."""
    types = getattr(meta, "readstat_variable_types", {})
    for name in pending:
        if name not in actual:
            continue
        if any(not _missing(value) and not (types.get(name) == "string" and value == "")
               for value in actual[name].tolist()):
            raise ExportVerificationError(f"The final dataset fills pending variable {name}.")


def _template_labels(template) -> dict[str, tuple[str, dict]]:
    """Read the pinned template's literal label commands, without Stata eval."""
    labels, attached, definitions = {}, {}, {}
    text = re.sub(r"/\*.*?\*/", "", template.text, flags=re.S)
    text = re.sub(r"///[^\n]*\n", " ", text)
    for line in text.splitlines():
        variable = re.fullmatch(r'\s*(?:label|la)\s+var(?:iable)?\s+(\w+)\s+"([^"]*)"\s*', line)
        values = re.fullmatch(r"\s*(?:label|la)\s+val(?:ues)?\s+(\w+)\s+(\w+)\s*", line)
        define = re.fullmatch(r"\s*(?:label|la)\s+(?:de|define)\s+(\w+)\s+(.+)", line)
        if variable:
            labels[variable[1]] = variable[2]
        elif values:
            attached[values[1]] = values[2]
        elif define:
            body = re.sub(r",\s*replace\s*$", "", define[2])
            pairs = list(re.finditer(r'(-?\d+)\s+"([^"]*)"', body))
            remainder = re.sub(r'-?\d+\s+"[^"]*"', "", body).strip()
            if not pairs or remainder:
                raise ExportVerificationError("Pinned template labels cannot be verified.")
            definitions[define[1]] = {int(pair[1]): pair[2] for pair in pairs}
    if set(template.blocks) - set(labels) or set(attached.values()) - set(definitions):
        raise ExportVerificationError("Pinned template labels are incomplete; verification is unavailable.")
    return {name: (labels[name], definitions.get(attached.get(name), {})) for name in template.blocks}


def _expected_labels(result, manifest: Mapping, approved_meta) -> dict[str, tuple[str, dict]]:
    # Minimal programmatic fixtures may omit template provenance. Every real
    # exporter result carries it, and selection snapshots pin that template.
    if "template" not in manifest:
        return {}
    import template_adapter
    template = template_adapter.Template.from_path()
    if manifest["template"] != dict(template.provenance or {}):
        raise ExportVerificationError("The export template provenance changed.")
    canonical = _template_labels(template)
    expected = {name: canonical[name] for name in _get(result, "included", ())}
    for alias, source in (_get(result, "aliases", {}) or {}).items():
        owners = [record for record in _get(result, "records", ())
                  if any(entry.get("name") == alias for entry in
                         ((_get(record, "proposal", {}) or {}).get("preserve_and_compare", {})
                          or {}).get("preserved_names", []))]
        if len(owners) == 1 and source in _get(owners[0], "inputs", ()):
            expected[alias] = canonical[source]
        else:
            expected[alias] = (approved_meta.column_names_to_labels.get(source) or "",
                               approved_meta.variable_value_labels.get(source, {}))
    return expected


# Added (2026-10-27, check audit): the flags of a label difference. The
# origin is ORIGIN_TEMPLATE for a variable of the template and ORIGIN_SOURCE
# for a preserved raw-column alias.
VARIABLE_LABEL_FLAG = "{name}: the variable label differs from {origin}."
VALUE_LABELS_FLAG = "{name}: the value labels differ from {origin} in {count} {codes}."
ORIGIN_TEMPLATE = "the GLD template"
ORIGIN_SOURCE = "its source column"
# CHANGED (2026-10-28, night merge): "Label differences", because
# "Label flag" already names the NOTES line of the recode label rule.
LABEL_FLAGS_HEAD = "Label differences"
LABEL_FLAGS_NOTE = ("The do-file keeps these labels. A label difference does not "
                    "change a value, so the do-file can go to Programs.")
# Added (2026-10-27, check audit): the refusal of a draft with no standard
# GLD file name (export_do.NAME_FLAG).
NAME_REFUSAL = "The do-file has no standard GLD file name, so it stays in Work."


def _compare_labels(expected: Mapping[str, tuple[str, dict]], actual, meta,
                    template_names=frozenset()) -> list[str]:
    """The flags of the labels of the final dataset that differ from
    ``expected``, in the order of ``expected``. An empty list means that
    every label matches.

    CHANGED (2026-10-27, check audit): a difference is a flag. Before, it
    failed the verification as repairable, so a paid repair started that
    cannot write a label line, and the do-file stayed in Work. A label
    difference does not make Stata fail and changes no value, so the
    verification passes and the report lists the flags. The flags hold the
    variable name and a count of codes, and no label text. Owner,
    2026-10-26: "checks flag, never block"."""
    flags = []
    for name, (label, values) in expected.items():
        if name not in actual:  # The value checks already require nonmissing outputs.
            continue
        origin = ORIGIN_TEMPLATE if name in template_names else ORIGIN_SOURCE
        if (meta.column_names_to_labels.get(name) or "") != label:
            flags.append(VARIABLE_LABEL_FLAG.format(name=name, origin=origin))
        found = meta.variable_value_labels.get(name, {})
        if found != values:
            count = sum(found.get(code) != values.get(code)
                        for code in {*found, *values})
            flags.append(VALUE_LABELS_FLAG.format(
                name=name, origin=origin, count=count,
                codes="code" if count == 1 else "codes"))
    return flags


def _iteration_scratch(result, name: str) -> Path:
    """A verification stays beside its candidate, under this survey's Work."""
    survey = Path(_get(result, "survey")).absolute()
    work = stata_exec._work_path(survey).absolute()
    iteration = Path(_get(result, "path")).absolute().parent
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ExportVerificationError("The verification scratch name is invalid.")
    target = iteration / "stata" / name
    # macOS may spell the same temporary root /var or /private/var. Allow
    # that root alias, but reject links inside the survey and iteration.
    base = work if target.is_relative_to(work) else work.resolve()
    if not target.is_relative_to(base) or not target.resolve().is_relative_to(work.resolve()):
        raise ExportVerificationError("The iteration candidate must be inside this survey's Work folder.")
    for path in (target, *target.parents):
        if path.is_relative_to(base) and path.is_symlink():
            raise ExportVerificationError("The iteration path contains a symbolic link.")
    if any(path.is_symlink() for path in (work, *work.parents) if path.is_relative_to(survey)):
        raise ExportVerificationError("The Work path contains a symbolic link.")
    return target.resolve()


def _instrument(code: str, candidate: str, phase: str) -> tuple[str, dict]:
    """Add value-free checkpoints only at known generated block boundaries."""
    original = {}
    for number, line in enumerate(candidate.splitlines(), 1):
        original.setdefault(line.strip(), []).append(number)
    nonce = uuid.uuid4().hex
    points, lines = {}, []

    def checkpoint(block, source):
        number = len(points) + 1
        locations = original.get(source.strip(), [])
        points[str(number)] = {"block": block,
                              "candidate_line": locations[0] if len(locations) == 1 else None}
        lines.append(f'noisily display "GLD_EXPORT_POINT {nonce} {number}"')

    checkpoint("assembly" if phase == "assembly_run" else "setup", "")
    for line in code.splitlines():
        stripped = line.strip()
        tag = re.fullmatch(r"\*<_([A-Za-z][A-Za-z0-9_]*)_>", stripped)
        step = re.match(r"\* Step (\d+)\.", stripped)
        block = (tag.group(1) if tag else
                 "assembly" if step or stripped.startswith("* Load the master dataset,")
                 or stripped == ASSEMBLY_END else
                 "final_cleanup" if stripped == FINAL_KEEP else
                 "final_save" if stripped == FINAL_SAVE else None)
        lines.append(line)
        if block:
            checkpoint(block, line)
    return "\n".join(lines) + "\n", {"nonce": nonce, "points": points}


_ERROR_MESSAGES = {
    1: "Execution was interrupted.", 9: "An assertion failed.",
    100: "A required variable list or expression is missing.",
    101: "This command does not allow the supplied variable list.",
    102: "Too few variables were specified.", 103: "Too many variables were specified.",
    109: "A command encountered a type mismatch.",
    110: "A variable or label is already defined.",
    111: "A referenced variable was not found.",
    130: "An expression is too long.",
    198: "Stata encountered invalid syntax or an unmatched delimiter.",
    199: "Stata did not recognize a command.",
    459: "A merge or uniqueness condition failed.",
    601: "An input file was not found.", 602: "An output file already exists.",
    603: "A file could not be opened.", 608: "A file is read-only.",
    901: "Stata could not allocate the required memory.",
    2000: "No observations remain for the command.",
}
_NONREPAIR_CODES = {1, *range(600, 700), *range(900, 1000)}


def _repair_diagnostics(run: Mapping, checkpoints: Mapping, phase: str, log: Path) -> dict:
    """Only known checkpoint identifiers and canonical messages leave the log."""
    last = {"block": None, "candidate_line": None}
    if log.is_file():
        pattern = re.compile(r"GLD_EXPORT_POINT " + re.escape(checkpoints["nonce"]) + r" (\d+)")
        with log.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                match = pattern.fullmatch(line.strip())
                if match and match.group(1) in checkpoints["points"]:
                    last = checkpoints["points"][match.group(1)]
    codes = list(dict.fromkeys(code for code in (run.get("r_codes") or [])
                              if isinstance(code, int) and not isinstance(code, bool)))
    messages = [_ERROR_MESSAGES.get(code, f"Stata stopped with return code r({code}).") for code in codes]
    if run.get("timed_out"):
        messages.append("The guarded Stata run timed out.")
    if run.get("refused"):
        messages.append("The execution guard refused the generated program.")
    if run.get("error"):
        messages.append("The local Stata process could not complete.")
    window = run.get("data_readonly_window") or {}
    if window.get("restored") is False or window.get("restore_errors"):
        messages.append("The input file permissions could not be restored.")
    if run.get("exit") not in (None, 0):
        messages.append("Stata returned a nonzero process exit status.")
    return {"phase": phase, **last, "location_kind": "last_started_block",
            "r_codes": codes, "messages": messages}


def _run(result, code: str, exe: str, scratch: str, filename: str, *,
         record: dict | None = None, before_stata: Callable | None = None) -> Path:
    import template_locals
    folders, _ = template_locals.folders(code)
    phase = "assembly_run" if filename == "assembly.dta" else "final_run"
    directory = _iteration_scratch(result, scratch) / Path(filename).stem
    directory.mkdir(parents=True, exist_ok=False)
    log = directory / "run.log"
    log.write_text(f"Preparing {phase}; Stata has not started.\n", encoding="utf-8")
    record = record if record is not None else {}
    record.update(phase=phase, status="started", log_path=str(log), scratch_dir=str(directory),
                  started_at=datetime.now(timezone.utc).isoformat())
    receipt = directory / "run.json"
    receipt.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    candidate = Path(_get(result, "path"))
    instrumented, checkpoints = _instrument(code, candidate.read_text(encoding="utf-8"), phase)
    (directory / "checkpoints.json").write_text(json.dumps(checkpoints, indent=2) + "\n", encoding="utf-8")
    # A named log writes in the already-confined scratch cwd. Precreation
    # leaves a durable receipt even if Stata cannot launch or is interrupted.
    instrumented = ('capture log close gld_export_verify\n'
                    'log using "run.log", text replace name(gld_export_verify)\n' + instrumented)
    event = {"phase": phase, "candidate_path": str(candidate),
             "candidate_sha256": _sha(candidate), "log_path": str(log), "scratch_dir": str(directory)}
    try:
        if before_stata is not None:
            before_stata(event)
        run = stata_exec.run_guarded(
            Path(_get(result, "survey")), instrumented, exe, scratch_name=str(directory),
            data_roots=[Path(folders["path_in_stata"]).parent],
            result_dta=filename, timeout_seconds=1200)
    except BaseException as error:
        record.update(status="interrupted" if isinstance(error, KeyboardInterrupt) else "failed",
                      error_type=type(error).__name__)
        receipt.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        raise
    record.update({key: run.get(key) for key in
                   ("staged_do", "r_codes", "timed_out", "refused", "exit")})
    record["batch_log_path"] = run.get("log_path")
    diagnostics = _repair_diagnostics(run, checkpoints, phase, log)
    changed = run.get("inventory_diff") or {}
    window = run.get("data_readonly_window") or {}
    permission_failed = window.get("restored") is False or bool(window.get("restore_errors"))
    failed = (run.get("refused") or run.get("timed_out") or run.get("error")
            or permission_failed
            or run.get("r_codes") or not run.get("result_dta")
            or run.get("exit") not in (None, 0)
            or any(changed.get(k) for k in ("added", "removed", "changed")))
    record["status"] = "failed" if failed else "passed"
    record["repair"] = diagnostics
    receipt.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    if failed:
        repairable = bool(diagnostics["r_codes"] and not any(code in _NONREPAIR_CODES for code in diagnostics["r_codes"])
                          and not run.get("refused") and not run.get("timed_out") and not run.get("error")
                          and not permission_failed
                          and not any(changed.get(k) for k in ("added", "removed", "changed")))
        raise ExportVerificationError(
            "Stata did not complete isolated export verification; inspect its scratch log.",
            details={**record, "repairable": repairable})
    return Path(run["result_dta"])


def _write_report(result, report: dict, table: list[str] | None = None) -> None:
    # CHANGED (2026-11-14, table of differences): table holds the lines of
    # the table of differences. They go to report.md only, never to the
    # verification record.
    _report_path(result).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    human = _get(result, "report_path")
    if not human:
        return
    path = Path(human)
    text = path.read_text(encoding="utf-8")
    text = text.replace("Stata verification has not run.", "Stata verification is recorded below.")
    start, end = "<!-- export-verification -->", "<!-- /export-verification -->"
    section = [start, "## Verification", "", f"Status: **{report['status']}**.", "",
               report["reason"], "", f"[Verification record]({_report_path(result).as_posix()})"]
    # Added (2026-10-27, check audit): the label flags of a passed report.
    if report.get("label_flags"):
        section += ["", f"### {LABEL_FLAGS_HEAD}", "", LABEL_FLAGS_NOTE, "",
                    *[f"- {flag}" for flag in report["label_flags"]]]
    # Added (2026-11-14, the minlaborage compare): the flags of the final compare.
    if report.get("compare_flags"):
        section += ["", "### Flags of the final compare", "",
                    *[f"- {flag}" for flag in report["compare_flags"]]]
    if table:
        section += ["", "### Variables that differ from the approved replay", "", *table]
    for run in report.get("runs", []):
        if run.get("log_path"):
            section += ["", f"[{run['phase']} log]({Path(run['log_path']).as_posix()})"]
    section += [end]
    if start in text and end in text:
        begin, finish = text.index(start), text.index(end) + len(end)
        text = text[:begin] + "\n".join(section) + text[finish:]
    else:
        text = text.rstrip() + "\n\n" + "\n".join(section) + "\n"
    path.write_text(text, encoding="utf-8")


def _comparison_diagnostics(result, text: str, phase: str, reason: str) -> dict:
    block = "assembly" if phase == "assembly_compare" else None
    if phase == "final_compare":
        match = re.search(r"(?:for|variable) ([A-Za-z][A-Za-z0-9_]*)\.", reason)
        if match and match.group(1) in {*_get(result, "included", ()), *(_get(result, "pending", {}) or {})}:
            block = match.group(1)
    lines = [n for n, line in enumerate(text.splitlines(), 1)
             if line.strip() == f"*<_{block}_>"] if block else []
    return {"phase": phase, "block": block, "candidate_line": lines[0] if len(lines) == 1 else None,
            "location_kind": "comparison", "r_codes": [], "messages": [reason]}


def verify_export(result, stata_exe: str | None = None, *,
                  before_stata: Callable[[dict], None] | None = None,
                  show_table: Callable[[list[str]], None] | None = None) -> dict:
    """Compare isolated Stata outputs with the approved assembly and replay."""
    report = {"status": "running", "reason": "Verification did not finish.",
              "path": str(_report_path(result)), "phase": "preflight", "repairable": False,
              "repair": {"phase": "preflight", "block": None, "candidate_line": None,
                         "r_codes": [], "messages": []}, "runs": []}
    text = ""
    table: list[str] = []
    final_path = None

    def starting(event):
        report["phase"] = event["phase"]
        _write_report(result, report)
        if before_stata is not None:
            before_stata(event)

    try:
        candidate = Path(_get(result, "path"))
        text = candidate.read_text(encoding="utf-8")
        manifest = json.loads(Path(_get(result, "manifest_path")).read_text(encoding="utf-8"))
        digest = _sha(candidate)
        if manifest.get("candidate_sha256") != digest:
            raise ExportVerificationError("The candidate differs from its generated manifest.")
        if manifest.get("dataset_sha256") != _sha(Path(_get(result, "dataset_path"))):
            raise ExportVerificationError("The approved assembly differs from the generated manifest.")
        report["candidate_sha256"] = digest
        before = _snapshots(result, text)
        controls = manifest.get("control_sha256", {})
        human = str(Path(_get(result, "report_path")).absolute()) if _get(result, "report_path") else ""
        if any(before.get(path) != digest for path, digest in controls.items() if path != human):
            raise ExportVerificationError("An export selection input changed after generation.")
        keys = tuple(_get(result, "row_key", ()))
        prefix, final_code = _validation_code(text, keys, tuple(_get(result, "output_dirs", ())))
        exe = stata_exe if stata_exe is not None else stata_exec.find_stata_exe()
        if not exe or not Path(exe).is_file():
            report.update(status="unavailable", reason="A local Stata executable is unavailable.")
        else:
            report["phase"] = "replay"
            import export_do
            expected_values = export_do.replay_export(result)
            if set(expected_values) != set(_get(result, "included", ())):
                raise ExportVerificationError("Approved replay does not cover every included variable.")
            approved, approved_meta = _read(Path(_get(result, "dataset_path")))
            if any(str(c).startswith("_gld_export_") for c in approved):
                raise ExportVerificationError("The input already contains the validation row token.")
            aliases = _alias_values(result, expected_values, approved)
            # Added (2026-11-14, the minlaborage compare): the final compare
            # gets the replay after the labor clean-up of the template.
            # _alias_values above keeps the original replay.
            import labor_cleanup
            compare_values, compare_flag = labor_cleanup.compare_values(expected_values)
            if compare_flag:
                report["compare_flags"] = [compare_flag]
            labels = _expected_labels(result, manifest, approved_meta)
            scratch = "check-" + uuid.uuid4().hex[:8]
            report["phase"] = "assembly_run"
            assembly_run = {"phase": "assembly_run"}
            report["runs"].append(assembly_run)
            assembly_path = _run(result, prefix, str(exe), scratch, "assembly.dta",
                                 record=assembly_run, before_stata=starting)
            report["phase"] = "assembly_compare"
            assembled, assembled_meta = _read(assembly_path)
            _compare_assembly(approved, assembled, approved_meta, assembled_meta, keys)
            report["phase"] = "final_run"
            final_run = {"phase": "final_run"}
            report["runs"].append(final_run)
            final_path = _run(result, final_code, str(exe), scratch, "final.dta",
                              record=final_run, before_stata=starting)
            report["phase"] = "final_compare"
            final, final_meta = _read(final_path)
            compared = _compare_final(compare_values, final, final_meta, approved, keys,
                                      _get(result, "aliases", {}) or {}, aliases)
            _compare_pending(_get(result, "pending", {}) or {}, final, final_meta)
            # CHANGED (2026-10-27, check audit): a label difference is a
            # flag of a passed report (_compare_labels).
            label_flags = _compare_labels(labels, final, final_meta,
                                          frozenset(_get(result, "included", ())))
            report["phase"] = "input_recheck"
            if before != _snapshots(result, text):
                raise ExportVerificationError("An export input changed during verification.")
            report.update(status="passed", reason="Assembly and approved variable values match.",
                          phase="complete",
                          inputs=before, assembly_path=str(assembly_path),
                          final_path=str(final_path), **compared)
            if label_flags:
                report["label_flags"] = label_flags
    except ExportVerificationError as error:
        report.update(status="failed", reason=str(error))
        if error.details:
            report["stata"] = error.details
            report["repair"] = error.details.get("repair", report["repair"])
            report["repairable"] = bool(error.details.get("repairable"))
        elif report["phase"] in {"assembly_compare", "final_compare"}:
            report["repair"] = _comparison_diagnostics(result, text, report["phase"], str(error))
            # Added (2026-11-14, table of differences): the record keeps the
            # names and the row counts. The pairs go to report.md and the
            # screen only.
            if error.mismatches:
                report["mismatches"] = _mismatch_record(result, error.mismatches, final_path)
                table = _mismatch_table(error.mismatches)
                if show_table is not None:
                    show_table(table)
            report["repairable"] = not any(word in str(error) for word in
                                          ("required", "unverified", "replay has a different row count"))
    except KeyboardInterrupt:
        report.update(status="interrupted", reason="Verification was interrupted; no program was published.")
        report["repair"]["phase"] = report["phase"]
        _write_report(result, report)
        raise
    except Exception as error:  # A missing dependency or unsupported replay is unverified.
        report.update(status="failed", reason=f"Export verification could not finish ({type(error).__name__}).")
    if report["repairable"]:
        # A Stata error must not invite repairs against approvals or inputs
        # that changed while that failing process was running.
        try:
            stable = before == _snapshots(result, text)
        except (OSError, ValueError):
            stable = False
        if not stable:
            report.update(phase="input_recheck", repairable=False,
                          reason="An export input changed during verification.")
            report["repair"] = {"phase": "input_recheck", "block": None,
                                "candidate_line": None, "r_codes": [],
                                "messages": [report["reason"]]}
    if not report["repairable"]:
        report["repair"]["phase"] = report["phase"]
        if report["status"] not in {"passed", "running"} and not report["repair"]["messages"]:
            report["repair"]["messages"] = [report["reason"]]
    _write_report(result, report, table)
    return report


def publish_export(result, replaced: list | None = None) -> Path:
    """Publish the exact verified bytes in Programs.

    CHANGED (2026-11-20, overwrite in Programs): a program of the same name
    is replaced, also when the letter case of its name differs. Before, the
    publication stopped and kept the old program. Each name that the new
    do-file replaced goes into ``replaced``, so the screen can name it.
    Owner, 2026-11-16: "If it already holds a file, then just overwrite."
    """
    if _get(result, "status") != "ready_for_verification":
        raise ExportVerificationError("The export is a draft with unresolved variables; it remains in Work.")
    # Added (2026-10-27, check audit): only a do-file with the standard GLD
    # file name goes to Programs. A draft with a fallback name stays in Work.
    if _get(result, "name_flag") or not _get(result, "programs_path"):
        raise ExportVerificationError(NAME_REFUSAL)
    candidate = Path(_get(result, "path"))
    try:
        report = json.loads(_report_path(result).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ExportVerificationError("The candidate has no successful verification record.") from None
    candidate_bytes = candidate.read_bytes()
    text = candidate_bytes.decode("utf-8")
    if (report.get("status") != "passed"
            or report.get("candidate_sha256") != hashlib.sha256(candidate_bytes).hexdigest()
            or report.get("inputs") != _snapshots(result, text)):
        raise ExportVerificationError("The candidate or its inputs changed; verify this candidate again.")
    target = Path(_get(result, "programs_path"))
    survey = Path(_get(result, "survey")).resolve()
    if target.parent.name != "Programs" or not target.resolve().is_relative_to(survey):
        raise ExportVerificationError("The publication path must be inside this survey's Programs folder.")
    if any(p.is_symlink() for p in [target, *target.parents] if p.is_relative_to(survey)):
        raise ExportVerificationError("The publication path contains a symbolic link.")
    target.parent.mkdir(parents=True, exist_ok=True)
    # A name can differ from the target only in its letter case. Windows and
    # macOS treat such a name as the same file. Other systems keep both, so
    # the old one goes, and Programs keeps one program of that name.
    existing = [p for p in target.parent.iterdir()
                if p.name.casefold() == target.name.casefold()]
    if any(p.is_symlink() or not p.is_file() for p in existing):
        raise ExportVerificationError("Programs holds a folder or a link with the name of "
                                      "this program, so the run did not replace it.")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".export-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(candidate_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        if report.get("inputs") != _snapshots(result, text):
            raise ExportVerificationError("An export input changed during publication; verify again.")
        for path in existing:
            if path.name != target.name:
                path.unlink()
        # os.replace puts the new bytes in place in one step. A reader sees
        # the old program or the new one, never a part of a file.
        os.replace(temporary, target)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    if replaced is not None:
        replaced.extend(path.name for path in existing)
    return target


# Added (2026-11-20, harmonized data): after the publication, Stata runs the
# do-file in Programs, and the do-file saves the harmonized data in the
# folder of its path_output local. The run has its own folder beside the
# draft in Work, with run.do, run.log and the receipt run.json.
# Owner, 2026-11-16: "we need to move the do file to programs and run it and
# create the data in harmonized."
HARMONIZED_FOLDER = "harmonized-data"
# The same time limit as each Stata check of the draft.
HARMONIZED_TIMEOUT_SECONDS = 1200
PROGRAM_REPLACED_FLAG = "Programs had {name}. The new do-file replaced it."
DATA_REPLACED_FLAG = "Data/Harmonized had {name}. The new data replaced it."
STATA_STOPPED_FLAG = ("Stata stopped with r({code}) in the do-file in Programs, so no new "
                      "harmonized data was made. The do-file stays in Programs. The log "
                      "names the line.")
NO_DATA_FLAG = ("Stata ran the do-file in Programs, but Data/Harmonized has no {name}. "
                "The log shows where the data went.")
TIMEOUT_FLAG = ("Stata did not finish the do-file in Programs in {minutes} minutes, so no "
                "new harmonized data was made. The do-file stays in Programs. The log "
                "shows where it stopped.")
NOT_STARTED_FLAG = ("Stata did not start, so no new harmonized data was made. The do-file "
                    "stays in Programs.")
OUTSIDE_FLAG = ("The do-file in Programs saves its data outside this survey folder or "
                "through a link, so Stata did not run it. The do-file stays in Programs.")
CHANGED_FLAG = ("The do-file in Programs differs from the checked do-file, so Stata did "
                "not run it.")
NOT_RUN_FLAG = ("Code could not run the do-file in Programs ({error}), so no new "
                "harmonized data was made. The do-file stays in Programs.")


def _same_name(folder: Path, name: str) -> dict[str, tuple[int, int, int]]:
    """Each file in ``folder`` with ``name`` in any letter case, with its
    inode, size and modification time. A file that Stata saves again gets a
    new time, so the two lists show which file is new."""
    found = {}
    if not folder.is_dir():
        return found
    for path in folder.iterdir():
        if path.name.casefold() == name.casefold() and path.is_file() and not path.is_symlink():
            state = path.stat()
            found[path.name] = (state.st_ino, state.st_size, state.st_mtime_ns)
    return found


def _counts(path: Path) -> tuple[int | None, int | None]:
    """The rows and the columns of a .dta file, from its header only."""
    try:
        import pyreadstat
        _, meta = pyreadstat.read_dta(str(path), metadataonly=True)
    except Exception:  # noqa: BLE001 - the counts only inform the screen
        return None, None
    return getattr(meta, "number_rows", None), getattr(meta, "number_columns", None)


def make_harmonized(result, program: Path, stata_exe: str | None = None, *,
                    before_stata: Callable[[dict], None] | None = None) -> dict:
    """Run the published do-file in Stata, and check its data.

    Added (2026-11-20, harmonized data). The do-file must have the bytes
    that passed the check, and it must save inside this survey folder. A
    file of the same name in the output folder is replaced. The record has
    the status "passed" with data_path, rows, columns and replaced, or
    "failed" with the flag line. A failed run keeps the do-file in Programs
    and the data that the output folder had before."""
    program = Path(program)
    folder = Path(_get(result, "path")).absolute().parent / HARMONIZED_FOLDER
    log = folder / "run.log"
    record: dict[str, Any] = {"status": "started", "program": str(program),
                              "log_path": str(log),
                              "started_at": datetime.now(timezone.utc).isoformat()}

    def finish(**fields) -> dict:
        record.update(fields)
        try:
            (folder / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass  # The receipt only informs. The screen shows the result.
        return record

    try:
        folder.mkdir(parents=True, exist_ok=True)
        finish()
        program_bytes = program.read_bytes()
        try:
            checked = json.loads(_report_path(result).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            checked = {}
        if checked.get("candidate_sha256") != hashlib.sha256(program_bytes).hexdigest():
            return finish(status="failed", flag=CHANGED_FLAG)
        import template_locals
        folders, _ = template_locals.folders(program_bytes.decode("utf-8"))
        survey = Path(_get(result, "survey")).resolve()
        output = Path(folders.get("path_output") or "")
        name = program.stem + ".dta"
        record.update(output_folder=str(output), data_name=name)
        inside = (output.is_absolute() and folders.get("path_output")
                  and output.resolve().is_relative_to(survey))
        links = [path for path in (output, *output.parents)
                 if path.resolve().is_relative_to(survey) and path.is_symlink()]
        if not inside or links:
            return finish(status="failed", flag=OUTSIDE_FLAG)
        exe = stata_exe if stata_exe is not None else stata_exec.find_stata_exe()
        if not exe or not Path(exe).is_file():
            return finish(status="failed", flag=NOT_STARTED_FLAG)
        before = _same_name(output, name)
        (folder / "run.do").write_text(f'do "{program.absolute().as_posix()}"\n', encoding="utf-8")
        log.unlink(missing_ok=True)
        if before_stata is not None:
            before_stata({"log_path": str(log), "program": str(program)})
        env = dict(os.environ)
        env["STATATMP"] = str(folder)
        timed_out = False
        try:
            # Batch mode writes run.log in the run folder while Stata runs,
            # so a stop keeps the log.
            process = subprocess.Popen(stata_exec._batch_command(str(exe), "run.do"),
                                       cwd=folder, env=env, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
        except OSError as error:
            return finish(status="failed", flag=NOT_STARTED_FLAG, error=type(error).__name__)
        try:
            record["exit"] = process.wait(timeout=HARMONIZED_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            timed_out = True
            stata_exec._kill(process)
        except KeyboardInterrupt:
            stata_exec._kill(process)
            finish(status="interrupted")
            raise
        codes = list(dict.fromkeys(stata_exec._r_codes(log)))
        after = _same_name(output, name)
        new = [found for found, state in after.items() if before.get(found) != state]
        record.update(r_codes=codes, timed_out=timed_out)
        if timed_out:
            return finish(status="failed", flag=TIMEOUT_FLAG.format(
                minutes=HARMONIZED_TIMEOUT_SECONDS // 60))
        if codes:
            return finish(status="failed", flag=STATA_STOPPED_FLAG.format(code=codes[-1]))
        if len(new) != 1:
            return finish(status="failed", flag=NO_DATA_FLAG.format(name=name))
        # An old file whose name differs only in its letter case stays on a
        # system that keeps both names. It is the old data, so it goes.
        for old in before:
            if old != new[0] and after.get(old) == before[old]:
                (output / old).unlink()
        data = output / new[0]
        rows, columns = _counts(data)
        return finish(status="passed", data_path=str(data), rows=rows, columns=columns,
                      replaced=sorted(before))
    except (OSError, ValueError) as error:
        return finish(status="failed", flag=NOT_RUN_FLAG.format(error=type(error).__name__))
