<!--
Template for the "# Weights and observations" report section.
Fill the {placeholders} and the blank table cells from the diagnostic CSVs
produced by scripts/coverage_diagnostics.do. Do not change the table columns.
Status cells use only blank or `flag`. Blank means no issue is flagged.
If a non-English raw label appears, keep the original and add an English
translation column immediately after the raw-label column (the only permitted
extra column).
-->

# Weights and observations

There are {N} observations in the {ISO3} {year} raw data. The weighted population is {weighted_population}. This is {gap_assessment} from the WDI total population estimate of {wdi_population} for {year}.

<!-- Use "not available" for the weighted population when no usable weight exists,
     and do NOT compare to WDI on a weighted basis in that case. -->

| Benchmark | Value |
|---|---:|
| Total raw observations |  |
| Raw weighted population |  |
| WDI population |  |
| Difference from WDI |  |
| Percent difference from WDI |  |
| Status |  |

<!-- Status cell holds only blank or `flag`. Put any explanation in the prose, not the cell. -->

## Coverage

| Population group | Unweighted observations | Raw weighted population | Share of raw weighted population | Status | Notes |
|---|---:|---:|---:|---:|---|
| Total sample |  |  | 100.0% |  |  |
| Age 0-14 |  |  |  |  |  |
| Age 15+ |  |  |  |  |  |
| Urban |  |  |  |  |  |
| Rural |  |  |  |  |  |
| Male |  |  |  |  |  |
| Female |  |  |  |  |  |
| Geography: {name/code} |  |  |  |  |  |

<!-- One geography row per top-level category. If geography is unavailable, use a
     single "Geography" row with `flag` status. -->

## Record completion diagnostic

<!-- Required for every weights section. High >50% missing is often valid skip-pattern
     behavior. Interpret it; do not auto-flag it. Explain patterns in prose, not row notes. -->

| Group | Observations | >50% missing | >75% missing | >90% missing | Missing weights |
|---|---:|---:|---:|---:|---:|
| Total raw sample |  |  |  |  |  |
| Age 0-14 |  |  |  |  |  |
| Age 15+ |  |  |  |  |  |
| Male |  |  |  |  |  |
| Female |  |  |  |  |  |
| Urban |  |  |  |  |  |
| Rural |  |  |  |  |  |

## Survey completion status

<!-- If a completion-status variable was found (see completion_status_candidates.csv),
     use the table below. Otherwise use the single-sentence fallback. -->

| Completion status | Observations | Percent |
|---|---:|---:|
| {raw category} |  |  |

<!-- Fallback if none found:
No raw variable directly identifying survey completion status was identified in the raw data.
-->
