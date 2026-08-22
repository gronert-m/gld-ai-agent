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
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence
from unittest.mock import patch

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
