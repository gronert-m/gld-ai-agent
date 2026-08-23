"""A minimal but real survey root, so the weight guard is proven by an executed run.

The fixtures deliberately carry no ``countrycode`` and no ``year``. That is not laziness:
``run_external_checks`` returns ``[]`` the moment either is missing, before it reaches any
of its own slots, so a survey shaped like this is precisely the one on which a guard
placed inside the external family would be silently skipped. It also means no test in
this directory can reach the network, because no external fetch is ever attempted.

The same property makes the default root the graceful-degradation case for the Wave-2
output-side checks: it has no ``Work/`` folder, so every mapping-dependent and
source-schema-dependent check must report ``not_applicable``. Build the upstream artifacts
explicitly with ``with_mapping`` / ``with_source_schema`` when a test needs them.

ANY fixture that grows a ``countrycode`` AND a ``year`` reaches the external family for
real. Such a test MUST call ``no_network`` (to prove nothing is attempted) or
``offline_external`` (to stub the fetches without a crash). ``no_network`` makes a fetch
raise, which the external family records as an execution FAILURE; use ``offline_external``
whenever the test needs ``execution_failed`` to stay False.
"""

from __future__ import annotations

import argparse
import json
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

SEED = ROOT.parents[0] / "gld-schema" / "gld_schema_seed.yaml"
RULES = ROOT / "references" / "validation_rules.json"

import run_single_year_validation  # noqa: E402
from gld_validation import checks_external, external  # noqa: E402

#: age / lstatus / educat4 for a frame the bivariate family can chew on without the
#: weight column deciding the answer.
PEOPLE = [
    (17, 3, 1), (19, 3, 1), (22, 1, 2), (24, 2, 2),
    (27, 1, 3), (33, 1, 4), (38, 1, 3), (45, 1, 4), (50, 2, 2), (54, 3, 1),
    (57, 1, 3), (61, 2, 2), (65, 3, 1), (70, 3, 2),
]

MAPPING_FOLDER = "3 - Harmonization"
SOURCE_SCHEMA_FOLDER = "1 - Metadata Comparison"

#: A weight that ``survey_weight_usable`` accepts: present, numeric, strictly positive and
#: not a fabricated unit constant. Any fixture that needs the run to reach ``exit 0`` must
#: carry one, because the weight guard is the FIRST content block and it fires before
#: anything else in the ledger is interesting.
USABLE_WEIGHTS = [float(10 + index) for index in range(len(PEOPLE))]


def frame(weights: list[Any] | None) -> pd.DataFrame:
    columns: dict[str, list[Any]] = {"age": [], "lstatus": [], "educat4": [], "male": []}
    for index, (age, lstatus, educat4) in enumerate(PEOPLE):
        columns["age"].append(age)
        columns["lstatus"].append(lstatus)
        columns["educat4"].append(educat4)
        columns["male"].append(index % 2)
    built = pd.DataFrame(columns)
    if weights is not None:
        built["weight"] = weights
    return built


def frame_with(weights: list[Any] | None = None, **columns: Any) -> pd.DataFrame:
    """``frame`` plus any extra columns, for the checks that need wages, hours or identity.

    Each keyword is either a scalar (broadcast over all 14 rows) or a sequence of exactly
    14 values. Passing ``weight=...`` or an existing column name overrides it.

        frame_with([1.0] * 14, wage_no_compen=[...], unitwage=5, whours=40)
        frame_with(VARYING, countrycode="TST", year=2025)   # then call offline_external!

    Adding ``countrycode`` and ``year`` makes the external family run for real: stub it.
    """
    built = frame(weights)
    rows = len(built)
    for name, value in columns.items():
        if isinstance(value, (str, bytes)) or not isinstance(value, (Sequence, pd.Series)):
            built[name] = [value] * rows
            continue
        values = list(value)
        if len(values) != rows:
            raise ValueError(f"column '{name}' has {len(values)} values, expected {rows}")
        built[name] = values
    return built


def survey_root_with(base: Path, data: pd.DataFrame, name: str = "TST_2025_DEMO") -> Path:
    """Write ``data`` as the one harmonized file of a survey root and return the root."""
    root = base / name
    harmonized = root / "Data" / "Harmonized"
    harmonized.mkdir(parents=True, exist_ok=True)
    data.to_csv(harmonized / f"{name}_harmonized.csv", index=False)
    return root


def survey_root(base: Path, weights: list[Any] | None, name: str = "TST_2025_DEMO") -> Path:
    return survey_root_with(base, frame(weights), name)


def frame_with_universe(
    gate_column: str,
    gate_values: Any,
    *,
    empty_targets: Iterable[str] = (),
    weights: list[Any] | None = None,
    **columns: Any,
) -> pd.DataFrame:
    """A frame where a UNIVERSE GATE variable is populated and gated targets are empty.

    This is C1's shape, and the three cases it has to tell apart are all built from it by
    varying ``gate_values`` alone:

        frame_with_universe("migrated_binary", 0, empty_targets=["migrated_ref_time"])
            gate populated, nobody qualifies -> the empty target is LEGITIMATELY empty
        frame_with_universe("migrated_binary", [1] + [0] * 13, empty_targets=[...])
            one record qualifies and carries nothing -> the block must STAND
        frame_with_universe("migrated_binary", None, empty_targets=[...])
            the gate is itself unpopulated -> the block must STAND (anti-forgery)

    ``gate_values`` is a scalar broadcast over all rows or a sequence of exactly as many
    values as ``PEOPLE``; ``None`` broadcasts to an entirely missing gate column.
    ``empty_targets`` are written as all-missing columns, which is what "the mapping ran
    and produced nothing" looks like in the data. ``weights`` defaults to
    ``USABLE_WEIGHTS`` so the weight guard does not block first and mask the result; pass
    an explicit list to override, and note that ``weights=[]`` is not the same thing --
    only ``frame(None)`` omits the column entirely.

    Nothing here touches ``PEOPLE``, so every existing fixture is unaffected.
    """
    built = frame_with(USABLE_WEIGHTS if weights is None else weights, **columns)
    rows = len(built)
    if isinstance(gate_values, (str, bytes)) or not isinstance(gate_values, (Sequence, pd.Series)):
        built[gate_column] = [gate_values] * rows
    else:
        values = list(gate_values)
        if len(values) != rows:
            raise ValueError(f"gate column '{gate_column}' has {len(values)} values, expected {rows}")
        built[gate_column] = values
    for target in empty_targets:
        built[target] = [None] * rows
    return built


# ---------------------------------------------------------------------------
# Stata fixtures: the ONLY .dta fixtures in this suite
# ---------------------------------------------------------------------------
#
# Every other fixture in this file is CSV, which is why the extended-missing half of
# W2-E is ``not_applicable`` on all of them -- correct graceful degradation, and the
# reason a real .dta fixture is mandatory rather than nice to have.

#: Stata's byte (int8) storage: 0-100 are data, 101 is plain ``.``, and 102-127 are the
#: extended missing codes ``.a`` through ``.z``. Only BYTE columns are patchable by the
#: recipe below; wider types encode their missing values differently.
STATA_BYTE_MAX = 100
EXTENDED_MISSING_BYTES = {".": 101, **{f".{chr(ord('a') + i)}": 102 + i for i in range(26)}}

#: ``<variable_types>`` codes in a dta 117/118 header, and the width each one occupies in
#: every observation record. Anything else (str## is its own length, strL is 32768) is
#: handled explicitly in ``_stata_widths``.
STATA_TYPE_WIDTHS = {65526: 8, 65527: 4, 65528: 4, 65529: 2, 65530: 1}


def _stata_widths(raw: bytes, n_vars: int) -> list[int]:
    """Per-variable record widths, read from the file's own ``<variable_types>`` block.

    Read rather than inferred from dtypes on purpose: a string column's width is the
    longest value pandas found, which no dtype tells you, and guessing it would silently
    patch the wrong byte.
    """
    start = raw.find(b"<variable_types>")
    end = raw.find(b"</variable_types>")
    if start < 0 or end < 0:
        raise ValueError("not a dta 117/118 file: no <variable_types> block")
    start += len(b"<variable_types>")
    codes = struct.unpack(f"<{n_vars}H", raw[start:end])
    widths = []
    for code in codes:
        if code == 32768:
            raise ValueError("strL columns cannot be byte-patched; use short fixed strings")
        widths.append(STATA_TYPE_WIDTHS.get(code, code))
    return widths


def dta_with_extended_missing(
    path: Path,
    columns: Mapping[str, Sequence[Any]],
    extra: pd.DataFrame | Mapping[str, Sequence[Any]] | None = None,
    version: int = 118,
) -> dict[str, dict[str, int]]:
    """Write a ``.dta`` whose byte columns really carry Stata extended missing codes.

    THE PROBLEM THIS SOLVES. pandas cannot write ``.a`` directly: an int8 array holding
    102 is upcast to int16 on the way out, which changes the storage type and destroys the
    marker. So there is no pandas-only path to a fixture carrying extended missings, and
    without one the whole extended-missing half of W2-E is untestable in a suite that has
    no Stata.

    THE RECIPE, measured on pandas 2.2.3:
      1. build each patched column as ``numpy.int8`` using IN-RANGE sentinels (100, 99,
         98, ... -- all <= 100, so pandas keeps the byte type), one sentinel per marker;
      2. ``df.to_stata(path, write_index=False, version=118)``;
      3. reopen the file as a ``bytearray``, take the slice between ``<data>`` and
         ``</data>``, and overwrite each sentinel with its real Stata code at the EXACT
         byte offset of that column inside each observation record. Offsets come from the
         file's own ``<variable_types>`` block, never from a scan for the sentinel value:
         a blind scan would corrupt any float or string byte that happened to equal it.

    Round-trip, asserted in ``tests/test_hours_ledger.py``:
      ``read_stata(convert_missing=False)``  -> float64, plain ``NaN``  (the SHIPPED read)
      ``read_stata(convert_missing=True)``   -> object, ``StataMissingValue`` with
                                                ``.string == ".a"``
    That difference is the entire point: the shipped read cannot see these codes, so a
    check that wants them must read the file again itself.

    ``columns`` is ``{name: values}``. Each value is an ``int`` in 0-100 (real data), or
    ``None`` / ``"."`` (plain missing), or ``".a"`` .. ``".z"``. THESE COLUMNS ARE BYTE
    COLUMNS -- that is a hard limit of the recipe, not a simplification. A real value above
    100 raises rather than silently upcasting.

    ``extra`` adds unpatched columns of any type (the weight, ``age``, ``lstatus``, ...) so
    the file can be a plausible harmonized dataset rather than three byte columns.

    Returns the marker census actually written, ``{column: {".a": 2, ".": 1}}``, so a test
    asserts against what the file holds rather than against what it meant to hold.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    frames: dict[str, Any] = {}
    census: dict[str, dict[str, int]] = {}
    patches: dict[str, dict[int, int]] = {}
    for name, values in columns.items():
        listed = list(values)
        markers: list[str] = []
        real: list[int] = []
        for value in listed:
            if value is None:
                markers.append(".")
            elif isinstance(value, str):
                markers.append(value)
            elif isinstance(value, bool):
                raise ValueError(f"column '{name}': booleans are ambiguous here; use 0/1")
            elif isinstance(value, (int, np.integer)):
                real.append(int(value))
            else:
                raise ValueError(
                    f"column '{name}': {value!r} is neither a byte value nor a missing "
                    f"marker. Byte columns hold ints 0-100, None, '.', or '.a'..'.z'."
                )
        if real and (max(real) > STATA_BYTE_MAX or min(real) < -127):
            raise ValueError(
                f"column '{name}': byte columns hold -127..100. pandas upcasts anything "
                f"larger to int16 and the extended-missing marker is lost."
            )
        unknown = sorted({m for m in markers if m not in EXTENDED_MISSING_BYTES})
        if unknown:
            raise ValueError(f"column '{name}': not Stata missing markers: {unknown}")
        used = set(real)
        sentinel_for: dict[str, int] = {}
        candidate = STATA_BYTE_MAX
        for marker in dict.fromkeys(markers):
            while candidate in used:
                candidate -= 1
            if candidate < 0:
                raise ValueError(f"column '{name}': no free byte sentinel left")
            sentinel_for[marker] = candidate
            used.add(candidate)
            candidate -= 1
        frames[name] = np.array(
            [sentinel_for["." if v is None else v] if (v is None or isinstance(v, str)) else int(v)
             for v in listed],
            dtype=np.int8,
        )
        patches[name] = {sentinel: EXTENDED_MISSING_BYTES[marker] for marker, sentinel in sentinel_for.items()}
        counts: dict[str, int] = {}
        for marker in markers:
            counts[marker] = counts.get(marker, 0) + 1
        census[name] = counts

    built = pd.DataFrame(frames)
    if extra is not None:
        addition = extra if isinstance(extra, pd.DataFrame) else pd.DataFrame(dict(extra))
        if len(addition) != len(built):
            raise ValueError(f"extra has {len(addition)} rows, patched columns have {len(built)}")
        built = pd.concat([built, addition.reset_index(drop=True)], axis=1)

    built.to_stata(path, write_index=False, version=version)

    raw = bytearray(path.read_bytes())
    start = raw.find(b"<data>")
    end = raw.find(b"</data>")
    if start < 0 or end < 0:
        raise ValueError("not a dta 117/118 file: no <data> block")
    start += len(b"<data>")
    widths = _stata_widths(bytes(raw), len(built.columns))
    record = sum(widths)
    observations = len(built)
    if record * observations != end - start:
        raise ValueError(
            f"computed record length {record} x {observations} observations does not match "
            f"the {end - start}-byte data section; simplify the frame rather than guessing"
        )
    offsets = {}
    running = 0
    for name, width in zip(built.columns, widths):
        offsets[name] = running
        running += width
    for name, mapping in patches.items():
        offset = offsets[name]
        for row in range(observations):
            position = start + row * record + offset
            replacement = mapping.get(raw[position])
            if replacement is not None:
                raw[position] = replacement
    path.write_bytes(bytes(raw))
    return census


def survey_root_dta(
    base: Path,
    data: pd.DataFrame,
    name: str = "TST_2025_DEMO",
    extended_missing: Mapping[str, Sequence[Any]] | None = None,
) -> Path:
    """``survey_root_with``, but the one harmonized file is ``.dta`` instead of ``.csv``.

    ``io.find_harmonized_file`` demands EXACTLY ONE data file under ``Data/Harmonized``,
    so a root is either the CSV kind or this kind, never both.

    With ``extended_missing`` the file is built by ``dta_with_extended_missing`` -- those
    columns become byte columns carrying real ``.a``/``.b`` codes and ``data`` supplies the
    rest. The marker census is not returned here; call ``dta_with_extended_missing``
    directly when a test needs it.
    """
    root = base / name
    harmonized = root / "Data" / "Harmonized"
    harmonized.mkdir(parents=True, exist_ok=True)
    target = harmonized / f"{name}_harmonized.dta"
    if extended_missing:
        dta_with_extended_missing(target, extended_missing, extra=data)
    else:
        data.to_stata(target, write_index=False, version=118)
    return root


# ---------------------------------------------------------------------------
# Upstream artifacts: what the Wave-2 output-side checks compare the data against
# ---------------------------------------------------------------------------

def mapping_row(target: str, **overrides: Any) -> dict[str, Any]:
    """One ``variables[]`` row of a Step 3 mapping, with the schema's required keys filled.

    ``sources: []`` is the default and is a CLAIM -- nothing in the source builds this
    target. It is what every Step 2 constant carries, and W2-C treats those rows as out of
    scope, so pass ``sources=["raw_var"]`` for a target that must be populated.
    """
    row: dict[str, Any] = {
        "target": target,
        "block": "1. Overall",
        "sources": [],
        "universe": "whole sample",
        "confidence": "high",
    }
    row.update(overrides)
    return row


def with_mapping(
    root: Path,
    variables: Mapping[str, Mapping[str, Any] | None] | Iterable[Mapping[str, Any]],
    name: str | None = None,
) -> Path:
    """Write ``Work/3 - Harmonization/<prefix>_mapping.json`` and return its path.

    ``variables`` is either ``{target: {row overrides}}`` (the common case) or a list of
    complete rows::

        with_mapping(root, {"age": {"sources": ["p_age"]}, "icls_v": None})
    """
    if isinstance(variables, Mapping):
        rows = [mapping_row(target, **(overrides or {})) for target, overrides in variables.items()]
    else:
        rows = [dict(row) for row in variables]
    payload = {
        "schema_version": "gld-harmonization-mapping-draft-1",
        "survey": {"countrycode": "TST", "year": 2025, "survey": "DEMO"},
        "variables": rows,
        "user_review_items": [],
    }
    return _write_artifact(root, MAPPING_FOLDER, f"{name or root.name}_mapping.json", payload)


def source_variable(name: str, **overrides: Any) -> dict[str, Any]:
    """One ``units[].variables[]`` record of a Step 1 source-data schema."""
    variable: dict[str, Any] = {
        "name": name,
        "order": 0,
        "label": f"raw {name}",
        "type": "numeric",
        "value_labels": {},
        "range": None,
        "n_valid": 0,
        "n_missing": 0,
        "universe": "",
    }
    variable.update(overrides)
    return variable


def source_unit(
    unit_id: str = "person",
    n_obs: int = 0,
    variables: Iterable[Mapping[str, Any] | str] | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    """One ``units[]`` record, carrying the real source row count at ``source.n_obs``."""
    built = [
        source_variable(item) if isinstance(item, str) else dict(item)
        for item in (variables or [])
    ]
    unit: dict[str, Any] = {
        "unit_id": unit_id,
        "authoritative_file": f"{unit_id}.dta",
        "data_files": [f"{unit_id}.dta"],
        "source": {
            "kind": "data",
            "path": f"original/{unit_id}.dta",
            "format": "dta",
            "n_obs": n_obs,
            "n_vars": len(built),
            "n_households": None,
            "n_adults": None,
            "age_var": None,
            "quarter_key": None,
        },
        "variables": built,
    }
    source_overrides = overrides.pop("source", None)
    if source_overrides is not None:
        unit["source"] = dict(source_overrides)
    unit.update(overrides)
    return unit


def with_source_schema(
    root: Path,
    units: Iterable[Mapping[str, Any]],
    name: str | None = None,
) -> Path:
    """Write ``Work/1 - Metadata Comparison/<prefix>_source_data_schema.json``.

    Multi-unit schemas are the norm (person / household / quarterly files); pass several
    ``source_unit(...)`` records to build one.
    """
    payload = {
        "schema_version": "source-data-schema-draft-1",
        "survey": {"countrycode": "TST", "year": "2025", "survey": "DEMO"},
        "units": [dict(unit) for unit in units],
    }
    return _write_artifact(
        root, SOURCE_SCHEMA_FOLDER, f"{name or root.name}_source_data_schema.json", payload
    )


def _write_artifact(root: Path, folder: str, filename: str, payload: dict[str, Any]) -> Path:
    directory = root / "Work" / folder
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / filename
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Network discipline
# ---------------------------------------------------------------------------

def no_network(case: Any) -> None:
    """Fail loudly rather than reach out, if any fixture ever grows a country and a year.

    Patches the fetchers in BOTH modules that hold a reference to them: ``external`` (used
    by anything that calls ``external.fetch_wdi`` through the module) and
    ``checks_external``, which binds ``fetch_wdi``/``fetch_ilostat`` by name at import time
    and therefore does not see a patch applied only to ``external``.

    A refusal RAISES, which the external family records as a per-check execution failure.
    That is the right answer for a test asserting nothing is attempted, and the wrong one
    for a test that needs ``execution_failed`` False -- use ``offline_external`` there.
    """
    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("a test attempted a network call")

    for module in (external, checks_external):
        for target in ("fetch_wdi", "fetch_ilostat"):
            patcher = patch.object(module, target, side_effect=refuse)
            patcher.start()
            case.addCleanup(patcher.stop)


def benchmark_frame(value: float, year: int, source: str = "WDI", country: str = "TST") -> pd.DataFrame:
    """A one-row external series shaped like ``external.fetch_wdi``'s return value."""
    return pd.DataFrame([{"year": int(year), "value": float(value), "countrycode": country, "source": source}])


def offline_external(
    case: Any,
    wdi: Mapping[str, pd.DataFrame | None] | Callable[..., Any] | None = None,
    ilostat: Mapping[str, pd.DataFrame | None] | Callable[..., Any] | None = None,
) -> None:
    """Stub both fetchers: no network, no crash, and an access event either way.

    ``wdi``/``ilostat`` are ``{series: DataFrame or None}`` maps, or callables taking the
    fetcher's own arguments. Anything not named returns ``None``, which the checks record
    as ``not_accessible`` -- never as a failure. Patched in both ``external`` and
    ``checks_external`` for the reason given in ``no_network``.
    """
    def stub(behaviour: Any, label: str) -> Callable[..., Any]:
        def call(series: str, *args: Any, **kwargs: Any) -> Any:
            if callable(behaviour):
                result = behaviour(series, *args, **kwargs)
            elif isinstance(behaviour, Mapping):
                result = behaviour.get(series)
            else:
                result = None
            external.record_access_event(
                label, series,
                "accessible" if result is not None else "not_accessible",
                "stubbed by the test suite",
            )
            return result
        return call

    for module in (external, checks_external):
        for target, behaviour, label in (
            ("fetch_wdi", wdi, "WDI"),
            ("fetch_ilostat", ilostat, "ILOSTAT"),
        ):
            patcher = patch.object(module, target, side_effect=stub(behaviour, label))
            patcher.start()
            case.addCleanup(patcher.stop)


# ---------------------------------------------------------------------------
# Running the validator
# ---------------------------------------------------------------------------

def run_validation(root: Path) -> dict[str, Any]:
    """Run Step 5 in-process against an already-built survey root and return the summary."""
    return run_single_year_validation.run(argparse.Namespace(
        survey_root=str(root), schema=str(SEED), rules=str(RULES),
    ))


def validate(base: Path, weights: list[Any] | None) -> dict[str, Any]:
    return run_validation(survey_root(base, weights))


def run_cli(root: Path) -> subprocess.CompletedProcess:
    """Run Step 5 as the pipeline runs it, so the PROCESS EXIT CODE can be asserted.

    Exit 2 covers both a content block and an execution failure; exit 0 means the run may
    advance to Step 6.
    """
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "run_single_year_validation.py"),
         "--survey-root", str(root), "--schema", str(SEED), "--rules", str(RULES)],
        capture_output=True, text=True, cwd=str(SCRIPTS),
    )


def record(summary_or_root: Any, check_id: str, base: Path | None = None) -> dict[str, Any]:
    """Return the ledger row for ``check_id`` from the checks CSV the run wrote."""
    checks = pd.read_csv(summary_or_root["outputs"]["checks_csv"])
    rows = checks[checks["check_id"] == check_id]
    assert len(rows) == 1, f"expected exactly one ledger row for {check_id}, got {len(rows)}"
    return rows.iloc[0].to_dict()


def findings(summary: dict[str, Any]) -> pd.DataFrame:
    return pd.read_csv(summary["outputs"]["findings_csv"])


def access_events(summary: dict[str, Any]) -> pd.DataFrame:
    """The External Access ledger the run wrote: one row per attempted external series."""
    return pd.read_csv(summary["outputs"]["external_csv"])
