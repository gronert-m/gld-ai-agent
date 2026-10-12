"""The fidelity gate of harmonize-compare: a translated draft must give the
reference result on the reference data before code may build its card.

Added (2026-10-07, harmonize-compare, part B). The skeptic's point 4: "Make
check 3 a gate that the command runs, not a one-time test. Run each
translated draft on the reference raw data and compare it with the
reference harmonized file. Below 99.9% agreement, send the card to its
agent."

The steps:

1. The reference rows. The gate opens the raw files that the do-file loads
   before its first block (``use``, then each ``merge``), with only the
   columns it needs, and merges them as Stata does: the master values win
   for a shared name. It rebuilds ``pid`` from the hhid and pid blocks
   (``tostring ..., gen() format(%0Nf)``, ``egen ... = concat(...),
   punct()`` and a plain copy). It joins the raw rows to the rows of the
   reference harmonized file by ``pid``. The rows that a sample rule of the
   assembly dropped are not in the harmonized file, so the join leaves them
   out.
2. For each draft, the gate builds the proposal as the run builds it and
   runs the executor of the run (proposal_executor.execute_variable) on the
   joined rows. The GLD inputs (lstatus, age and the others) come from the
   harmonized file. The gate compares the result with the harmonized column
   of the variable, row by row. A draft passes with 99.9% or more of the
   rows equal.

The harmonized file is survey 1's own output. The gate never reads a file
of survey 2. It keeps counts only: no row and no value leaves this module.

When the harmonized file is older than the do-file, the gate still decides,
and the page says so. A refusal then sends a card to its agent, which is the
run of today. (The skeptic proposed to use the gate for information only in
that case. This build keeps the refusal, because a card that code builds with
no working check is the larger risk.)
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import compare_inventory as inventory
import compare_logic
import compare_translate as translate

AGREEMENT = 0.999
# The share of the harmonized rows that the join must find.
MATCHED_SHARE = 0.99
FAKE_SHA = "0" * 64
_FORMAT = re.compile(r'format\(\s*"?%0?(?P<width>\d+)\.0f"?\s*\)')
_GEN = re.compile(r"\bgen(?:erate)?\(\s*(" + compare_logic.NAME + r")\s*\)")
_PUNCT = re.compile(r'punct\(\s*"?(?P<text>[^")]*)"?\s*\)')
_CONCAT = re.compile(r"^egen\s+(?:str\d*\s+)?(?P<target>" + compare_logic.NAME
                     + r")\s*=\s*concat\((?P<names>[^()]*)\)\s*(?:,(?P<options>.*))?$")
_COPY = re.compile(r"^gen(?:erate)?\s+(?:\w+\s+)?(?P<target>" + compare_logic.NAME
                   + r")\s*=\s*(?P<source>" + compare_logic.NAME + r")\s*$")
_TOSTRING = re.compile(r"^tostring\s+(?P<source>" + compare_logic.NAME
                       + r")\s*,(?P<options>.*)$")


class GateError(RuntimeError):
    """The gate cannot run. The text is one line for the person."""


@dataclass
class Rows:
    """The joined reference rows: the raw columns, their kinds, and the GLD
    columns of the harmonized file. Held in memory only."""

    raw: dict[str, list[Any]]
    kinds: dict[str, str]
    gld: dict[str, list[Any]]
    rows: int
    harmonized_rows: int
    harmonized: Path
    older: bool
    missing_gld: list[str] = field(default_factory=list)


def harmonized_file(gld: Path, do_file: Path) -> Path | None:
    """The harmonized file of the reference GLD folder: the .dta in
    Data/Harmonized whose name is the name of the do-file."""
    folder = gld / "Data" / "Harmonized"
    if not folder.is_dir():
        return None
    found = [path for path in sorted(folder.iterdir())
             if path.is_file() and path.suffix.lower() == ".dta"
             and path.stem.casefold() == do_file.stem.casefold()]
    return found[0] if len(found) == 1 else None


def _plain(value: Any) -> Any:
    """A data value as Python: None for a missing number."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, "item"):
        value = value.item()
        if isinstance(value, float) and math.isnan(value):
            return None
    return value


def _parsed_at(logic: compare_logic.Logic, number: int) -> compare_logic.Parsed | None:
    for parsed in logic.parsed:
        if parsed.line.number == number:
            return parsed
    return None


def _key_steps(logic: compare_logic.Logic) -> list[compare_logic.Line]:
    lines: list[compare_logic.Line] = []
    for block in ("hhid", "pid"):
        if block not in logic.blocks:
            raise GateError(f"The do-file has no {block} block, so the gate "
                            "cannot join the rows.")
        lines.extend(logic.block_lines(block))
    return lines


def _key_names(logic: compare_logic.Logic) -> set[str]:
    names: set[str] = set()
    for block in ("hhid", "pid"):
        names |= {name for name in logic.variable(block).inputs}
    return names


def _rebuild_pid(lines: Sequence[compare_logic.Line],
                 frame: Mapping[str, Sequence[Any]], rows: int) -> list[str]:
    """pid from the hhid and pid blocks. Three line forms are read; any
    other line that is not a label stops the gate."""
    env: dict[str, list[Any]] = {name: list(values) for name, values in frame.items()}
    for line in lines:
        parsed = compare_logic.parse_line(line)
        if parsed.quiet:
            continue
        code = line.code.strip()
        match = _TOSTRING.match(code)
        if match:
            made = _GEN.search(match.group("options") or "")
            width = _FORMAT.search(match.group("options") or "")
            source = match.group("source")
            if made is None or width is None or source not in env:
                raise GateError(f"Line {line.number} of the ID blocks is not in "
                                "a form that the gate reads.")
            size = int(width.group("width"))
            env[made.group(1)] = [
                "." if _plain(value) is None else format(float(value), f"0{size}.0f")
                for value in env[source]]
            continue
        match = _CONCAT.match(code)
        if match:
            names = match.group("names").split()
            punct = _PUNCT.search(match.group("options") or "")
            joiner = punct.group("text") if punct else ""
            if any(name not in env for name in names):
                raise GateError(f"Line {line.number} of the ID blocks reads a "
                                "name that the gate does not hold.")
            env[match.group("target")] = [
                joiner.join(_text(env[name][row]) for name in names)
                for row in range(rows)]
            continue
        match = _COPY.match(code)
        if match and match.group("source") in env:
            env[match.group("target")] = list(env[match.group("source")])
            continue
        raise GateError(f"Line {line.number} of the ID blocks is not in a form "
                        "that the gate reads.")
    if "pid" not in env:
        raise GateError("The ID blocks make no pid.")
    return [str(value) for value in env["pid"]]


def _text(value: Any) -> str:
    value = _plain(value)
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return inventory.canonical_code(value) or ""


def _merge(frames: list[tuple[str, Any, list[str], list[str] | None]]) -> Any:
    """Merge the loaded frames in order. The master values win for a shared
    name, as Stata's merge keeps them; a row of the using file alone takes
    the using values."""
    import pandas as pd  # noqa: PLC0415

    _command, merged, _keys, _keep = frames[0]
    for _command, frame, keys, keep in frames[1:]:
        if keep is not None:
            frame = frame[[name for name in frame.columns
                           if name in keys or name in keep]]
        shared = [name for name in frame.columns
                  if name in merged.columns and name not in keys]
        joined = merged.merge(frame, on=keys, how="outer", indicator="_gate_merge",
                              suffixes=("", "__using"))
        from_master = joined["_gate_merge"] != "right_only"
        for name in shared:
            joined[name] = joined[name].where(from_master, joined[name + "__using"])
            joined = joined.drop(columns=[name + "__using"])
        merged = joined.drop(columns=["_gate_merge"])
    return merged


def reference_rows(logic: compare_logic.Logic, do_file: Path, harmonized: Path,
                   raw_names: set[str], gld_names: set[str]) -> Rows:
    """The joined reference rows, or GateError."""
    loads = [load for load in logic.loads if load.line < logic.first_block]
    if not loads or loads[0].command != "use":
        raise GateError("The do-file opens no raw file before its first block.")
    for load in loads:
        if load.command == "append":
            raise GateError("The do-file appends files, which the gate does "
                            "not rebuild.")
        if load.path is None or load.lookup:
            raise GateError(f"The gate cannot open the file of line {load.line}.")
    key_lines = _key_steps(logic)
    needed = set(raw_names) | _key_names(logic)
    merge_keys = {key for load in loads for key in load.keys}
    frames = []
    for load in loads:
        dataset = inventory.read_dataset(load.path, load.path.parent.name)
        keep = None
        parsed = _parsed_at(logic, load.line)
        if parsed is not None and parsed.keepusing:
            keep = list(parsed.keepusing)
        wanted = [name for name in dataset.names
                  if name in needed or name in merge_keys]
        if not wanted:
            continue
        frame, _meta = inventory._read(load.path, usecols=wanted)
        frames.append((load.command, frame, list(load.keys), keep))
    if not frames or frames[0][0] != "use":
        raise GateError("The master file holds none of the needed columns.")
    merged = _merge(frames)
    absent = sorted(name for name in needed if name not in merged.columns)
    if absent:
        raise GateError("The loaded files do not hold "
                        + ", ".join(absent[:4]) + ".")
    rows = len(merged)
    columns = {name: merged[name].tolist() for name in merged.columns}
    pids = _rebuild_pid(key_lines, columns, rows)
    if len(set(pids)) != len(pids):
        raise GateError("The rebuilt pid is not unique in the raw rows.")
    _, meta = inventory._read(harmonized, metadataonly=True)
    names = set(meta.column_names or [])
    if "pid" not in names:
        raise GateError("The reference harmonized file has no pid.")
    present = sorted(name for name in gld_names if name in names)
    frame, _meta = inventory._read(harmonized, usecols=["pid", *present])
    their = [_text(value) for value in frame["pid"].tolist()]
    if len(set(their)) != len(their):
        raise GateError("The pid of the reference harmonized file is not unique.")
    index = {pid: row for row, pid in enumerate(pids)}
    pairs = [(row, index[pid]) for row, pid in enumerate(their) if pid in index]
    if len(pairs) < MATCHED_SHARE * len(their) or not pairs:
        raise GateError(f"The gate matched {len(pairs)} of {len(their)} "
                        "reference rows.")
    raw = {name: [_plain(columns[name][raw_row]) for _, raw_row in pairs]
           for name in raw_names if name in columns}
    kinds = {name: ("string" if str(merged[name].dtype) == "object" else "numeric")
             for name in raw}
    gld = {}
    for name in present:
        values = frame[name].tolist()
        gld[name] = [_plain(values[row]) for row, _ in pairs]
    older = harmonized.stat().st_mtime < do_file.stat().st_mtime
    return Rows(raw=raw, kinds=kinds, gld=gld, rows=len(pairs),
                harmonized_rows=len(their), harmonized=harmonized, older=older,
                missing_gld=sorted(set(gld_names) - names))


def _same(left: Any, right: Any) -> bool:
    """Two values agree: the same code as text, or both missing."""
    one, two = _text(left), _text(right)
    return one == two


def _schema_version(variable: str) -> str:
    import schema_catalog  # noqa: PLC0415

    path = schema_catalog.ROOT / "output schema" / f"output_{variable}.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    return ((schema.get("properties") or {}).get("schema_version") or {}).get(
        "const", schema_catalog.PROPOSAL_SCHEMA_VERSION)


def gate_frame(variable: str, survey_id: str) -> dict[str, Any]:
    """The frame of a gate proposal. It has the shape of a run proposal
    (code_built.proposal_frame) with fixed fingerprints, because no payload
    exists for the reference year."""
    return {
        "schema_version": _schema_version(variable),
        "variable": variable, "survey_id": survey_id,
        "input_revision": {
            "assembly_manifest": {"ref": "reference", "sha256": FAKE_SHA},
            "assembled_dataset": {"ref": "reference", "sha256": FAKE_SHA,
                                  "size": 1}},
        "shared_payload_sha256": FAKE_SHA, "status": "proposed",
        "scope": {"row_unit": "person", "applies_if": {"always": True},
                  "reference_period": None},
        "dependencies": [], "dependency_revisions": {},
        "sources": [], "evidence": [], "questions": [], "bindings": [],
        "construction": None, "domain": {},
        "preserve_and_compare": {
            "provided_source_ids": [], "preserved_names": [],
            "comparison": "not_needed",
            "reason": "Code built this result; no provided comparator."},
        "limitations": [],
    }


def check(variable: str, draft: Mapping[str, Any], rows: Rows, *,
          survey_id: str, reference: str) -> dict[str, Any]:
    """Run one draft on the reference rows. The record holds counts only:
    {"status": "pass" | "fail", "rows", "agree", "share", "text"}."""
    import proposal_executor  # noqa: PLC0415
    import schema_catalog  # noqa: PLC0415

    if variable not in rows.gld:
        return {"status": "fail", "rows": 0, "agree": 0, "share": 0.0,
                "text": f"The reference harmonized file has no {variable}."}
    source = draft.get("source")
    if source is not None and source not in rows.raw:
        return {"status": "fail", "rows": 0, "agree": 0, "share": 0.0,
                "text": f"The gate does not hold {source}."}
    dependencies = list(draft.get("dependencies") or [])
    absent = [name for name in dependencies if name not in rows.gld]
    if absent:
        return {"status": "fail", "rows": 0, "agree": 0, "share": 0.0,
                "text": "The reference harmonized file has no "
                        + ", ".join(absent) + "."}
    parts = translate.proposal_parts(
        variable, draft, source_column=source,
        source_kind=rows.kinds.get(source) if source else None,
        target_kind=proposal_executor._target_kind(variable),
        revisions={name: FAKE_SHA for name in dependencies},
        reference=reference,
        unmapped=schema_catalog.recode_unmapped_rule(variable))
    proposal = translate.apply_parts(gate_frame(variable, survey_id), parts)
    before: dict[str, list[Any]] = {"_gate_row": list(range(rows.rows))}
    if source is not None:
        before[source] = rows.raw[source]
    approved = {name: rows.gld[name]
                for name in schema_catalog.NEEDS.get(variable, ())
                if name in rows.gld and name not in dependencies
                and name != variable}
    try:
        execution = proposal_executor.execute_variable(
            proposal, before, copy_inputs=False,
            dependency_columns={name: rows.gld[name] for name in dependencies},
            dependency_revisions={name: FAKE_SHA for name in dependencies},
            approved_columns=approved,
            column_types={name: rows.kinds.get(name, "numeric") for name in before})
    except proposal_executor.ProposalExecutionError as error:
        # The executor's messages hold names and fixed text only.
        return {"status": "fail", "rows": rows.rows, "agree": 0, "share": 0.0,
                "text": f"The draft does not run: {str(error)[:160]}."}
    except Exception as error:  # noqa: BLE001 - the card goes to its agent
        return {"status": "fail", "rows": rows.rows, "agree": 0, "share": 0.0,
                "text": f"The draft does not run: {type(error).__name__}."}
    values = execution.result.after[variable]
    expected = rows.gld[variable]
    agree = sum(1 for one, two in zip(values, expected) if _same(one, two))
    share = agree / rows.rows if rows.rows else 0.0
    passed = share >= AGREEMENT
    text = (f"{agree:,} of {rows.rows:,} reference rows agree "
            f"({100 * share:.2f}%).")
    return {"status": "pass" if passed else "fail", "rows": rows.rows,
            "agree": agree, "share": round(share, 6), "text": text}
