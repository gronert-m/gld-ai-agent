"""W2-D: wage and hours distribution sanity, on the RAW series.

FLAG ONLY. A fat right tail is often real (one genuine high earner in a small sample, a
currency-unit mismatch other checks already catch), and the thresholds here are judgement,
not contract. This check infers that a declared transformation was not applied by observing
its EFFECT, and an effect-based inference does not get to block. Its rule carries no
``content_block`` key, by construction.

THE DESIGN NOTE THAT MAKES OR BREAKS THIS CHECK: ``checks_wage`` winsorizes 1/99 BEFORE it
looks (``_winsor_trim`` at checks_wage.py:56, applied at checks_wage.py:125), so the
existing wage family is structurally incapable of seeing an unapplied winsorization -- the
one thing it would most want to see. Everything below computes on the RAW, untrimmed
hourly-wage series. ``_winsor_trim`` is deliberately NOT imported: importing it is how the
blindness would come back.

What it replaces. The dropped G8 would have reconciled a declared transformation against
the executed Stata, which needs a Stata parser. This catches the EFFECT instead: a
winsorization that was written into ``mapping.variables[].transformation`` and never
applied leaves the extreme values in place, where they pull the mean while leaving the
median untouched. Cheaper, and it observes the data rather than the intent.

Non-duplication of the two hours rules that already ship (``checks_contract.py:181-190``):

- ``hours_over_168`` is a different quantity (primary PLUS secondary hours) and it runs
  only when ``whours_2`` is also present -- ``_has(df, first, second)`` at
  checks_contract.py:182. A survey carrying only ``whours`` has no upper bound on hours
  today at all. ``hours_extreme_tail`` is the raw main-job series, always available.
- ``normal_hours_share_low`` is a 70%-inside-15-65 SHARE, so a handful of impossible
  values never moves it. The band ``HOURS_EXTREME_MIN < h`` is invisible to both.

Shared contract authored by S0; ``metadata`` and ``rules`` are part of that signature and
this check needs neither -- its thresholds are tuning, not registry policy.

    run_distribution_checks(df, survey_root, metadata, rules) -> list[Issue]
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from .artifacts import CheckEvents
from .checks_wage import _hourly_wage, _resolve_wage_columns, _weighted_median
from .checks_weight import usable_weight
from .results import Issue, issue

#: The registered check_id. Mirrors references/validation_rules.json.
CHECK_ID = "wage_hours_distribution"

#: Finding ids this module may emit. Mirrors the rule's ``finding_ids``.
FINDING_IDS = (
    "wage_extreme_tail",
    "wage_implausible_zero_or_negative",
    "hours_extreme_tail",
)

#: Report block label. Deliberately NOT "5. Wage": that label is claimed by
#: ``wage_plausibility``'s ``finding_blocks``, and a finding carrying it would be absorbed
#: into that rule and reported under the wrong check.
BLOCK = "9. Distribution"

EVENTS = CheckEvents()

# --- Thresholds. TUNING, NOT CONTRACT. -------------------------------------------------
# Every number here is a judgement about where "unusual" becomes "worth a human look". None
# of them decides anything: this check flags and the run advances. Change them freely.

#: Flag when the raw maximum hourly wage exceeds this multiple of the WEIGHTED median.
#:
#: Measured, not guessed. The worst max/median of 40 draws from a pure lognormal hourly
#: wage (median 12, no fault of any kind), by log-wage SD and sample size:
#:
#:      SD      n=500    n=2000   n=20000  n=100000
#:      0.5       7.7       6.7      11.9      18.8
#:      0.8      19.4      26.3      65.8      55.7
#:      1.0      48.8      68.3     103.2     171.3
#:      1.2     146.8     191.0     269.0     485.3
#:
#: A correct body therefore reaches ~200 on its own in a large, very unequal survey, so
#: the 100 this check first carried would have flagged correct data. Real hourly-wage
#: dispersion is SD 0.45-0.9 (a 90/10 ratio of 3-10x); SD 1.2+ is not a labour market, it
#: is usually mixed currency units, which other checks catch. A sentinel or a mis-key
#: (999999 against a median of 12) is 10^4-10^5. 500 sits in the gap between the two.
#:
#: The cost is honest: a decimal-point slip on one row lands near 100-200, inside the body
#: noise, and is not separable by this statistic at any threshold.
WAGE_MAX_TO_MEDIAN = 500.0

#: A max/median ratio over three observations is not a tail, it is noise. Below this the
#: ratio finding is not computed at all.
MIN_TAIL_OBSERVATIONS = 5

#: REJECTED, recorded so it is not re-proposed: also requiring the max to stand clear of
#: p99 ("detachment") to suppress a genuine top earner. In a small survey p99 interpolates
#: onto the outlier itself -- for 6 observations ending 22, 22000 it is 20920, a detachment
#: of 1.05 -- so the condition silences the check on exactly the small surveys where one
#: mis-keyed cell moves a published number the most.

#: Weekly hours above this are not a long week, they are a data error: 16 waking hours a
#: day, 7 days a week. Between here and 168 no shipped rule looks (see the module
#: docstring), which is the gap this finding exists to close.
HOURS_EXTREME_MIN = 112.0

#: Hours in a week. Carried in the evidence so a reviewer can see how much of this finding
#: ``hours_over_168`` would also have caught, on the surveys where that rule applies.
HOURS_WEEK_MAX = 168.0


def reset_check_events() -> None:
    EVENTS.reset()


def get_check_events() -> list[dict[str, str]]:
    return EVENTS.events()


def _wage_universe(df: pd.DataFrame) -> pd.Series:
    """Paid employees, the universe a wage belongs to -- as ``checks_wage`` uses it."""
    if "empstat" in df.columns:
        return pd.to_numeric(df["empstat"], errors="coerce") == 1
    return pd.Series(True, index=df.index)


def _hours_universe(df: pd.DataFrame) -> pd.Series:
    """The employed. Broader than the wage universe on purpose: the self-employed work
    hours without drawing a wage, and an impossible hours value is impossible for them too.
    """
    if "lstatus" in df.columns:
        return pd.to_numeric(df["lstatus"], errors="coerce") == 1
    return pd.Series(True, index=df.index)


def _hours_column(df: pd.DataFrame) -> str | None:
    for column in ("whours", "whours_year"):
        if column in df.columns:
            return column
    return None


def _wage_findings(df: pd.DataFrame, issues: list[Issue]) -> bool:
    """Append the raw-wage findings. Returns whether the wage half actually ran."""
    columns = _resolve_wage_columns(df)
    if columns is None:
        return False
    wage_column, unit_column, hour_column = columns
    variable = f"{wage_column} {unit_column} {hour_column}"

    # RAW. No winsorization, no trimming, no clipping. See the module docstring.
    raw = _hourly_wage(df, wage_column, unit_column, hour_column)
    valid = raw.notna() & _wage_universe(df)
    if not bool(valid.any()):
        return False
    denominator = int(valid.sum())

    nonpositive = valid & (raw <= 0)
    if bool(nonpositive.any()):
        issues.append(issue(
            BLOCK,
            "wage_implausible_zero_or_negative",
            variable,
            "error",
            "Hourly wages at or below zero among paid employees",
            observed=int(nonpositive.sum()),
            expected={"rule": "hourly wage > 0 where a wage is reported",
                      "minimum": float(raw[valid].min())},
            denominator=denominator,
        ))

    positive = valid & (raw > 0)
    count = int(positive.sum())
    values = raw[positive]
    weights = usable_weight(df)[positive]
    median = _weighted_median(values, weights)
    if count < MIN_TAIL_OBSERVATIONS or median is None or median <= 0:
        # Not enough of a distribution to have a tail, or no usable weight to place its
        # middle. Never fabricate an unweighted median and present it as a weighted one.
        return True

    top = float(values.max())
    ratio = top / median
    if ratio > WAGE_MAX_TO_MEDIAN:
        finding = issue(
            BLOCK,
            "wage_extreme_tail",
            variable,
            "review",
            "Raw maximum hourly wage is far above the weighted median",
            observed=round(ratio, 1),
            expected={
                "rule": f"raw max / weighted median <= {WAGE_MAX_TO_MEDIAN}",
                "raw_max": top,
                "weighted_median": float(median),
                "p99": float(values.quantile(0.99)),
                "p99_9": float(values.quantile(0.999)),
                "observations": count,
            },
            denominator=count,
        )
        finding.context_notes = (
            "Computed on the RAW hourly wage. The wage family drops everything outside "
            "p1-p99 before it computes (checks_wage.py:125), so this tail is invisible "
            "there; a winsorization declared in mapping.variables[].transformation and "
            "never applied looks exactly like this."
        )
        issues.append(finding)
    return True


def _hours_findings(df: pd.DataFrame, issues: list[Issue]) -> bool:
    """Append the raw-hours finding. Returns whether the hours half actually ran."""
    column = _hours_column(df)
    if column is None:
        return False
    hours = pd.to_numeric(df[column], errors="coerce")
    valid = hours.notna() & _hours_universe(df)
    if not bool(valid.any()):
        return False

    extreme = valid & (hours > HOURS_EXTREME_MIN)
    if bool(extreme.any()):
        also_over_week = int((valid & (hours > HOURS_WEEK_MAX)).sum())
        finding = issue(
            BLOCK,
            "hours_extreme_tail",
            column,
            "review",
            "Weekly hours above a physically plausible maximum among the employed",
            observed=int(extreme.sum()),
            expected={
                "rule": f"{column} <= {HOURS_EXTREME_MIN} hours per week",
                "maximum": float(hours[valid].max()),
                "also_above_168": also_over_week,
            },
            denominator=int(valid.sum()),
        )
        finding.context_notes = (
            "Raw main-job hours. hours_over_168 tests primary PLUS secondary hours and "
            "runs only when whours_2 is present (checks_contract.py:182); "
            "normal_hours_share_low is a 70 percent share and a few impossible values "
            f"never move it. Values between {HOURS_EXTREME_MIN:.0f} and "
            f"{HOURS_WEEK_MAX:.0f} hours are seen by neither."
        )
        issues.append(finding)
    return True


def run_distribution_checks(
    df: pd.DataFrame,
    survey_root: Path,
    metadata: dict[str, Any],
    rules: list[dict[str, Any]],
) -> list[Issue]:
    """Report extreme raw wage and hours values the winsorized family cannot see."""
    issues: list[Issue] = []
    wage_ran = _wage_findings(df, issues)
    hours_ran = _hours_findings(df, issues)
    if not (wage_ran or hours_ran):
        # The rule's ``requires_any`` covers "no wage and no hours column at all". This
        # covers what a column list cannot express: the columns are there and carry no
        # usable value, or the wage triple is incomplete so no hourly wage exists.
        EVENTS.record(CHECK_ID, "not_applicable")
    return issues
