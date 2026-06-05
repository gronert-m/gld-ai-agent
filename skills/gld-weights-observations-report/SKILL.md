---
name: gld-weights-observations-report
description: Use when adding a GLD intake report section on survey observations, weights, and population coverage. Produces a Markdown section comparing unweighted and weighted observations to WDI population and checking whether coverage appears limited by age, sex, urban/rural status, or geography.
---

# GLD Weights and Observations Report

Use this skill when the user asks to add or review a `# Weights and observations` section in a GLD intake report, especially to check whether a survey file appears to cover the full population or only a subgroup.

This is a coverage diagnostic, not a harmonization decision. It should help the human reviewer see whether the raw data look population-representative, age-limited, geography-limited, sex-skewed, or missing weights.

## Report File

Create or update the same Markdown report used for intake notes:

```text
{ISO3}_{year}_report.md
```

Insert or update only the section headed:

```markdown
# Weights and observations
```

Do not rewrite other sections unless the user asks.

## Required Opening

Start the section with a short paragraph:

```markdown
# Weights and observations

There are {N} observations in the {ISO3} {year} raw data. The weighted population is {weighted_population}. This is {gap_assessment} from the WDI total population estimate of {wdi_population} for {year}.
```

Use `not available` when no usable weight exists. If no usable weight exists, do not compare the survey to WDI as if it were weighted.

Immediately after the opening paragraph, add a compact benchmark table:

| Benchmark | Value |
|---|---:|
| Total raw observations |  |
| Raw weighted population |  |
| WDI population |  |
| Difference from WDI |  |
| Percent difference from WDI |  |
| Status |  |

This table should let the reviewer see the main WDI comparison without reading the paragraph or detailed breakdown.

## Evidence Boundary

Base the section only on:

- raw data
- dataset-derived metadata
- survey weights observed in the data
- WDI population series retrieved from the World Bank API or another clearly named WDI source

Do not use harmonized outputs, constructed GLD variables, or do-file-created weights for this section. If a harmonization do-file fills or rescales raw weights, mention that only as later harmonization context if the user asks; do not use it to compute this intake report.

Do not infer exclusions from the questionnaire alone. Use the questionnaire only as supporting context if the data show a coverage pattern.

## WDI Lookup

Use WDI indicator `SP.POP.TOTL` for total population.

When possible and relevant, use WDI subgroup indicators to interpret large gaps:

- `SP.POP.0014.TO` for population ages 0-14
- `SP.POP.1564.TO` for population ages 15-64
- `SP.POP.65UP.TO` for population ages 65 and above
- `SP.POP.TOTL.MA.IN` for male population
- `SP.POP.TOTL.FE.IN` for female population
- `SP.URB.TOTL` for urban population
- `SP.RUR.TOTL` for rural population

If the survey spans more than one year, use the main interview year if one is available. If interview year is unavailable, use the survey year in the folder name and note the choice only if it affects interpretation.

## Core Calculations

Compute these from the data:

- total unweighted observations
- total weighted population, if a usable raw weight exists
- age 0-14 unweighted and weighted population, if age exists
- age 15+ unweighted and weighted population, if age exists
- urban and rural unweighted and weighted population, if urban/rural exists
- male and female unweighted and weighted population, if sex exists
- geographic-location unweighted and weighted population, if subnational geography exists

Use all observations for the total sample. For weighted totals, use only the raw weight variable as observed in the raw files. If the raw weight is missing for a subgroup, leave the weighted population and weighted share blank for that subgroup. For subgroup rows, use the nonmissing subgroup variable denominator and note only if missingness materially affects interpretation.

## Gap Assessment

Calculate:

```text
gap_pct = 100 * (weighted_population - WDI_population) / WDI_population
abs_gap_pct = abs(gap_pct)
```

Use this language:

- `negligibly different` if `abs_gap_pct <= 10`
- `substantially different` if `abs_gap_pct > 10`

If there is no usable weight, write:

```markdown
No usable weight variable was identified, so the raw file cannot be compared to WDI population totals on a weighted basis.
```

## Status Rules

Use only these status symbols:

- `🟢` = coverage looks consistent or the subgroup is not suspicious
- `🔴` = suspicious gap, missing expected subgroup, or strong evidence the sample excludes a population group

Apply red sparingly. Use it only when the row is actually weird or likely to require reviewer attention:

- Total weighted population vs WDI: green if within 10%; red if above 10% unless the gap is clearly explained by the expected survey universe.
- Age: red if the data clearly exclude children or adults and this is not expected, or if the weighted age group is far from the WDI age-group benchmark.
- Urban/rural: red if only urban or only rural observations are present and the survey is expected to be national.
- Sex: red if only one sex is present in a general population survey or if the sex split is clearly implausible.
- Geography: red if major expected regions are absent or if the survey is clearly limited to a subset of regions.

Do not use yellow. If a subgroup is partial but explainable, keep it green and explain the shared caveat once in the paragraph above the table. Do not add a note for ordinary rows where the status is self-explanatory.

## Output Table

After the benchmark table, include one compact coverage table:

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

For geography, add one row per available top-level geographic category. If the geography variable is not available, include one row:

```markdown
| Geography |  |  |  | 🔴 |  |
```

If a subgroup variable is unavailable, leave counts blank, set status red, and leave notes blank unless there is a useful candidate or ambiguity.

## Record Completion Diagnostic

If the user asks whether some people did not continue with the survey, add a short record-completion diagnostic after the coverage table.

Compute each record's missing-variable share across raw survey variables, excluding core identifiers and administrative fields such as household ID, person ID, year, quarter, and month. Use this as a diagnostic only: high missingness can be caused by valid questionnaire skip patterns.

Report the share of records with:

- more than 50% missing variables
- more than 75% missing variables
- more than 90% missing variables

Use a compact table focused on the main demographic groups:

| Group | Observations | >50% missing | >75% missing | >90% missing | Missing weights |
|---|---:|---:|---:|---:|---:|
| Total raw sample |  |  |  |  |  |
| Age 0-14 |  |  |  |  |  |
| Age 15+ |  |  |  |  |  |
| Male |  |  |  |  |  |
| Female |  |  |  |  |  |
| Urban |  |  |  |  |  |
| Rural |  |  |  |  |  |

Interpretation rules:

- Do not mark high `>50% missing` as red by itself; this often reflects valid skip patterns.
- Separately inspect age-eligible records with missing first labor question if age 15+ has high `>75% missing`, high `>90% missing`, or nontrivial missing weights.
- Interpret sex and urban/rural rows relative to the variables available for those groups. If urban/rural is missing for children because geography is only observed in the labor file, explain this once in prose.
- Explain the pattern in the paragraph before or after the table rather than adding many row-level notes.

## Survey Completion Status

Check whether the raw dataset includes a variable that directly identifies respondent, household, or person-level survey completion status. Search raw variable names and labels for terms such as `complete`, `completion`, `interview status`, `interview result`, `response status`, `outcome`, `result`, `responded`, and related local-language equivalents when available.

If a completion-status variable is found, add a short table:

| Completion status | Observations | Percent |
|---|---:|---:|
| {raw category} |  |  |

If no completion-status variable is found, add one sentence:

```markdown
No raw variable directly identifying survey completion status was identified in the raw data.
```

Do not confuse ordinary variables such as marital status, employment status, previous employment status, or self-assessed labor status with survey completion status.

## Formatting

- Use thousands separators for counts.
- Round weighted populations to whole numbers.
- Round shares and WDI gaps to one decimal place.
- Round record-completion percentages to one decimal place.
- Use blank cells rather than `NA` where a statistic cannot be computed.
- Keep notes short and only include information that changes interpretation.

## Validation

Before finalizing:

- confirm the weight variable is actually nonmissing for the relevant records
- confirm weighted totals are calculated only from raw-file weight variables, not from a harmonized output or a do-file-created weight
- confirm WDI country and year match the survey ISO3 and year
- confirm subgroup rows use observed data, not assumptions from documentation
- confirm red status rows are not over-explained when the absence is obvious
