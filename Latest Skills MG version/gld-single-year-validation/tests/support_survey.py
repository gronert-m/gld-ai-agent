"""A minimal but real survey root, so the weight guard is proven by an executed run.

The fixtures deliberately carry no ``countrycode`` and no ``year``. That is not laziness:
``run_external_checks`` returns ``[]`` the moment either is missing, before it reaches any
of its own slots, so a survey shaped like this is precisely the one on which a guard
placed inside the external family would be silently skipped. It also means no test in
this directory can reach the network, because no external fetch is ever attempted.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

SEED = ROOT.parents[0] / "gld-schema" / "gld_schema_seed.yaml"
RULES = ROOT / "references" / "validation_rules.json"

import run_single_year_validation  # noqa: E402
from gld_validation import external  # noqa: E402

#: age / lstatus / educat4 for a frame the bivariate family can chew on without the
#: weight column deciding the answer.
PEOPLE = [
    (17, 3, 1), (19, 3, 1), (22, 1, 2), (24, 2, 2),
    (27, 1, 3), (33, 1, 4), (38, 1, 3), (45, 1, 4), (50, 2, 2), (54, 3, 1),
    (57, 1, 3), (61, 2, 2), (65, 3, 1), (70, 3, 2),
]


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


def survey_root(base: Path, weights: list[Any] | None, name: str = "TST_2025_DEMO") -> Path:
    root = base / name
    harmonized = root / "Data" / "Harmonized"
    harmonized.mkdir(parents=True, exist_ok=True)
    frame(weights).to_csv(harmonized / f"{name}_harmonized.csv", index=False)
    return root


def no_network(case: Any) -> None:
    """Fail loudly rather than reach out, if any fixture ever grows a country and a year."""
    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("a test attempted a network call")

    for target in ("fetch_wdi", "fetch_ilostat"):
        patcher = patch.object(external, target, side_effect=refuse)
        patcher.start()
        case.addCleanup(patcher.stop)


def validate(base: Path, weights: list[Any] | None) -> dict[str, Any]:
    root = survey_root(base, weights)
    return run_single_year_validation.run(argparse.Namespace(
        survey_root=str(root), schema=str(SEED), rules=str(RULES),
    ))


def record(summary_or_root: Any, check_id: str, base: Path | None = None) -> dict[str, Any]:
    """Return the ledger row for ``check_id`` from the checks CSV the run wrote."""
    checks = pd.read_csv(summary_or_root["outputs"]["checks_csv"])
    rows = checks[checks["check_id"] == check_id]
    assert len(rows) == 1, f"expected exactly one ledger row for {check_id}, got {len(rows)}"
    return rows.iloc[0].to_dict()


def findings(summary: dict[str, Any]) -> pd.DataFrame:
    return pd.read_csv(summary["outputs"]["findings_csv"])
