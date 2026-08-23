"""W2-A: working-age population level benchmark.

FLAG ONLY. This check must never enter the content-block channel: a weighted population
LEVEL is 5-25 percent noisy on correct data (closest-year drift, institutional and remote
population exclusions, 15+ versus 15-64 denominators, benchmark revisions), so blocking on
it would false-fail correct runs. Its rule in ``references/validation_rules.json`` carries
no ``content_block`` key, and that is by construction, not by omission.
``test_population_benchmark.py`` pins that absence so it cannot be added quietly.

What it does: compute the weighted number of people aged 15-64 in the harmonized dataset
and compare that LEVEL against a benchmark for the same country-year. Every other check in
this skill compares the data against itself; this one compares it against something outside
the model, which is the only way to notice a dataset that is internally consistent and
still wrong by a factor.

Benchmark resolution order:

1. the NSO override at ``references/population_benchmark_overrides.json``, keyed
   ``countrycode`` + ``year``, **exact-year match only** -- a national statistics office
   figure for the wrong year is not a better benchmark than WDI for the right one, so
   there is deliberately no closest-year fallback on this branch;
2. WDI ``SP.POP.1564.TO`` via ``external.fetch_wdi``. That is a LEVEL in persons (the
   World Bank mirror of UN WPP), NOT the ``.ZS`` share indicator that the already-shipping
   ``external_working_age_15_64_share`` uses. Closest-year selection applies here, and a
   gap beyond ``STALE_BENCHMARK_YEARS`` is annotated on the finding.

Ledger status, for a run that produced no finding but did not really RUN::

    EVENTS.record(CHECK_ID, "not_applicable")   # no countrycode / year / age / weight
    EVENTS.record(CHECK_ID, "not_accessible")   # benchmark could not be obtained

``passed`` is never recorded here; the ledger already reports it when a check runs and
finds nothing.

The fetchers are called through the module (``external.fetch_wdi``), never imported by
name, so a test patching ``external.fetch_wdi`` actually reaches this module.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from . import external
from .artifacts import CheckEvents
from .checks_weight import usable_weight
from .results import Issue

#: The registered check_id. Mirrors references/validation_rules.json.
CHECK_ID = "external_working_age_population"

#: Finding ids this module may emit. Mirrors the rule's ``finding_ids``.
FINDING_IDS = ("working_age_population_divergent",)

#: Report block label for the findings table. No rule claims this block via
#: ``finding_blocks``, so the finding lands on this check's own ledger row.
BLOCK = "2. External"

#: WDI indicator: population ages 15-64, total, as a LEVEL in persons.
WDI_INDICATOR = "SP.POP.1564.TO"

#: The NSO override file. Module-level so a test can point it somewhere else.
OVERRIDES_PATH = Path(__file__).resolve().parents[2] / "references" / "population_benchmark_overrides.json"

WORKING_AGE_LOW = 15
WORKING_AGE_HIGH = 64


# ---------------------------------------------------------------------------
# Thresholds -- PENDING HUMAN SIGN-OFF (OQ-1). One block, one place to change.
# ---------------------------------------------------------------------------
#
# OQ-1 is a live open question and these three numbers are NOT signed off. They are the
# plan's proposed values, kept verbatim rather than re-derived, so nobody has to reconcile
# a fourth number later. Read them together with the conflict below.
#
# THE CONFLICT, stated rather than smoothed over: ``external_total_population`` already
# compares a weighted population LEVEL against external benchmarks, and it decides via
# ``external.is_flagged``, whose +/-5 percent band-overlap arithmetic flags at roughly
# +10.5 percent / -9.5 percent. Shipping this check at 15 percent puts two population
# level comparisons in one report with different tolerances. That is a deliberate
# difference, not an oversight, and the reasons are:
#
#   1. Different concepts. ``external_total_population`` compares TOTAL population, where
#      both sides mean the same thing. This check compares an age-bounded SUBSET, and the
#      subset is exactly where the denominators legitimately disagree: labour force survey
#      frames commonly exclude the institutional population, age top-coding and bottom-
#      coding bite on the boundaries, and 15+ versus 15-64 conventions differ between the
#      survey and the benchmark. The noise floor on the age-bounded level is strictly
#      wider than on the total.
#   2. Different evidence. ``is_flagged`` averages MULTIPLE external sources (WDI plus two
#      ILOSTAT series), so disagreement between sources widens its effective band in
#      practice. This check has ONE source at a time, so an explicit, wider, stated
#      tolerance is the only slack it gets.
#
# ``external.is_flagged`` is deliberately NOT reused: its band is implicit in the
# arithmetic and would silently contradict whatever number this module declares.
#
# SIGNED OFF on 2026-08-22 by the GLD owner: 15 percent stands, and the two population
# level checks keep different tolerances for the reasons given above. 50 percent as the
# escalation point and 5 years as the staleness annotation point were accepted with it.
# The check stays FLAG ONLY, so a threshold that later proves wrong costs a reviewer one
# line of report, never a blocked run.

#: Absolute percentage divergence from the benchmark at or above which a finding is filed.
FLAG_DIVERGENCE_PCT = 15.0

#: Divergence at or above which the finding says so in its own message: at this distance
#: the likely cause is a scaling or universe error, not benchmark noise.
ESCALATED_DIVERGENCE_PCT = 50.0

#: Benchmark-year gap beyond which the finding is annotated as resting on a stale
#: benchmark. Annotation only: it never changes the verdict.
STALE_BENCHMARK_YEARS = 5

_TOLERANCE_STATUS = "signed off 2026-08-22"

EVENTS = CheckEvents()


def reset_check_events() -> None:
    EVENTS.reset()


def get_check_events() -> list[dict[str, str]]:
    return EVENTS.events()


@dataclass(frozen=True)
class Benchmark:
    """One resolved external population level, and where it came from."""

    value: float
    year: int
    source: str


# ---------------------------------------------------------------------------
# Benchmark resolution
# ---------------------------------------------------------------------------

def _load_overrides() -> tuple[list[dict[str, Any]], str]:
    """Return the NSO override rows, or an empty list and a reason. Never raises.

    Only the ``overrides`` array is read. Anything else in the file (documentation, an
    example row) is inert by construction, so the shipped file can explain its own shape
    without any risk of the explanation being mistaken for data.

    An ABSENT file is not a reason. The file ships empty, so "absent" and "empty" mean the
    same thing -- benchmark against WDI -- and reporting one of them as an inaccessible
    NSO benchmark would claim a configured override had failed when none was ever
    configured. A file that EXISTS but cannot be parsed is a real fault and does report.
    """
    path = Path(OVERRIDES_PATH)
    if not path.is_file():
        return [], ""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return [], f"{path.name} could not be read ({exc})"
    if not isinstance(payload, dict):
        return [], f"{path.name} is not a JSON object"
    rows = payload.get("overrides")
    if not isinstance(rows, list):
        return [], f"{path.name} carries no 'overrides' array"
    return [row for row in rows if isinstance(row, dict)], ""


def _override_benchmark(country: str, year: int) -> Benchmark | None:
    """Return the NSO override for this exact country-year, or ``None``.

    EXACT YEAR ONLY. A national figure for a neighbouring year is not automatically a
    better benchmark than WDI for the right year, and silently sliding one in would make
    the finding's stated benchmark year a fiction.
    """
    rows, reason = _load_overrides()
    if reason:
        # An override file that exists but cannot be read is a configuration fault worth
        # seeing. It degrades to "use WDI", never to a crash and never to a finding.
        external.record_access_event("NSO", "population_benchmark_overrides", "not_accessible", reason)
        return None
    for row in rows:
        if str(row.get("countrycode", "")).strip().upper() != country:
            continue
        try:
            row_year = int(row["year"])
        except (KeyError, TypeError, ValueError):
            continue
        if row_year != year:
            continue
        value = pd.to_numeric(row.get("working_age_population_15_64"), errors="coerce")
        if pd.isna(value) or float(value) <= 0:
            continue
        label = str(row.get("source") or "NSO override").strip() or "NSO override"
        external.record_access_event(
            "NSO", "population_benchmark_overrides", "accessible", f"{country} {year}",
        )
        return Benchmark(float(value), row_year, label)
    return None


def _wdi_benchmark(country: str, year: int) -> Benchmark | None:
    """Return the closest-year WDI ``SP.POP.1564.TO`` level, or ``None`` if unusable.

    ``external.fetch_wdi`` already records its own access event and already returns
    ``None`` on any transport fault, so an unreachable benchmark arrives here as ``None``
    rather than as an exception. Nothing is caught around it on purpose: the test suite's
    ``no_network`` guard RAISES, and swallowing that would let a real network attempt pass
    as a quiet ``not_accessible``.
    """
    frame = external.fetch_wdi(WDI_INDICATOR, country, "WDI")
    if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
        return None
    if "year" not in frame.columns or "value" not in frame.columns:
        return None
    frame = frame.copy()
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame = frame.dropna(subset=["year", "value"])
    if frame.empty:
        return None
    row = external.pick_closest_year(frame, year)
    if row.empty:
        return None
    value = float(row["value"].iloc[0])
    if value <= 0:
        return None
    return Benchmark(value, int(row["year"].iloc[0]), f"WDI {WDI_INDICATOR}")


def resolve_benchmark(country: str, year: int) -> Benchmark | None:
    """NSO override for the exact country-year first, then WDI. ``None`` if neither."""
    return _override_benchmark(country, year) or _wdi_benchmark(country, year)


# ---------------------------------------------------------------------------
# Survey side
# ---------------------------------------------------------------------------

def _survey_year(metadata: dict[str, Any]) -> int | None:
    try:
        return int(float(metadata.get("year")))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _survey_country(metadata: dict[str, Any]) -> str | None:
    country = metadata.get("countrycode")
    if country is None:
        return None
    text = str(country).strip().upper()
    return text or None


def run_benchmark_checks(
    df: pd.DataFrame,
    survey_root: Path,
    metadata: dict[str, Any],
    rules: list[dict[str, Any]],
) -> list[Issue]:
    """Compare the weighted 15-64 population level against an external benchmark."""
    country = _survey_country(metadata)
    year = _survey_year(metadata)
    if country is None or year is None or "age" not in df.columns:
        EVENTS.record(CHECK_ID, "not_applicable")
        return []

    weights = usable_weight(df)
    ages = pd.to_numeric(df["age"], errors="coerce")
    if weights.notna().sum() == 0 or ages.notna().sum() == 0:
        # No usable weight means every weighted total here is 0, and a 0 compared against
        # a benchmark is a -100 percent divergence that says nothing about the mapping.
        # The weight family owns that fault and already blocks the run through
        # ``survey_weight_usable``; repeating it as a benchmark finding would be noise.
        EVENTS.record(CHECK_ID, "not_applicable")
        return []

    working_age = float(weights.where(ages.between(WORKING_AGE_LOW, WORKING_AGE_HIGH)).sum())
    # The pipeline's own 15+ denominator, carried into the finding: every rate band in
    # this report divides by it, so a reviewer judging a working-age divergence needs to
    # see whether the 15+ base moved with it or stayed put.
    adults_15_plus = float(weights.where(ages >= WORKING_AGE_LOW).sum())

    benchmark = resolve_benchmark(country, year)
    if benchmark is None:
        EVENTS.record(CHECK_ID, "not_accessible")
        return []

    divergence = 100.0 * (working_age - benchmark.value) / benchmark.value
    if abs(divergence) < FLAG_DIVERGENCE_PCT:
        return []

    year_gap = abs(benchmark.year - year)
    stale = year_gap > STALE_BENCHMARK_YEARS
    escalated = abs(divergence) >= ESCALATED_DIVERGENCE_PCT

    message = (
        f"Weighted working-age (15-64) population is {divergence:+.1f}% away from the "
        f"{benchmark.source} benchmark for {country} {benchmark.year}."
    )
    if escalated:
        message += (
            f" A gap this large ({ESCALATED_DIVERGENCE_PCT:.0f}% or more) is usually a "
            "weight scale or universe error rather than benchmark noise."
        )

    notes = [
        f"Flag tolerance {FLAG_DIVERGENCE_PCT:.0f}% of the benchmark level, {_TOLERANCE_STATUS}. "
        "It is deliberately looser than the roughly 10.5% band external_total_population "
        "applies to TOTAL population, because the age-bounded subset carries extra "
        "legitimate divergence (institutional population exclusions, age top-coding, "
        "15+ versus 15-64 conventions).",
        f"GLD weighted 15+ population is {adults_15_plus:,.0f}; that is the denominator "
        "under the participation and employment rates in this same report.",
        "FLAG ONLY: this check never blocks Step 6.",
    ]
    if stale:
        notes.insert(1, (
            f"STALE BENCHMARK: the closest available benchmark year is {benchmark.year}, "
            f"{year_gap} years from the survey year {year} (annotated beyond "
            f"{STALE_BENCHMARK_YEARS}). Real population change over that gap can account "
            "for part of the divergence."
        ))

    return [Issue(
        block=BLOCK,
        check_id=FINDING_IDS[0],
        variable="age weight",
        severity="review",
        message=message,
        observed=round(working_age, 1),
        expected={
            "benchmark_working_age_15_64": round(benchmark.value, 1),
            "benchmark_source": benchmark.source,
            "benchmark_year": benchmark.year,
            "benchmark_year_gap": year_gap,
            "benchmark_stale": stale,
            "divergence_pct": round(divergence, 2),
            "flag_tolerance_pct": FLAG_DIVERGENCE_PCT,
            "escalated_tolerance_pct": ESCALATED_DIVERGENCE_PCT,
            "escalated": escalated,
            "gld_population_15_plus": round(adults_15_plus, 1),
            "tolerance_status": _TOLERANCE_STATUS,
        },
        denominator=round(adults_15_plus, 1),
        context_notes=" ".join(notes),
    )]
