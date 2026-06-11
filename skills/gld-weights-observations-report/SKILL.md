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

Do not replace this benchmark table with a custom format. The `Status` row must contain only `🟢` or `🔴`. Put any explanation for the status in the paragraph before or after the table, not inside the status cell.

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

If raw geography labels, urban/rural categories, sex labels, completion-status categories, or other raw labels used in this section are not in English, preserve the original wording and add a separate English translation in the report. For tables, add the English translation column immediately after the original raw-label or category column. This is the only permitted extra column when the table format says to use exactly the listed columns.

## Implementation Code

Use this Stata template to create the inputs for the benchmark, coverage, missingness, and completion-status parts of the section. Adapt only the local macros at the top and the raw-data assembly block. Do not change the calculation logic unless the survey structure requires it and the reason is documented in the report.

This code intentionally uses the raw weight variable as observed in the raw file. It does not use harmonized output, imputed weights, rescaled weights, or weights created by the GLD do-file.

Save the diagnostic CSVs in the harmonized survey `Work` folder, beside `{ISO3}_{year}_report.md`. Use `/tmp` only for scratch testing that will not be shared.

```stata
clear all
set more off
set linesize 255

* ---- User inputs ----
local iso3 "GEO"
local year 2023
local wdi_population 3715483
local workdir "/path/to/GEO_2023_LFS_V01_M_V03_A_GLD/Work"
local outdir "`workdir'"
local assembled_file "/path/to/assembled_raw_file.dta"

capture mkdir "`outdir'"

* Start from the assembled raw analysis file.
* If the survey has multiple raw files, merge them here before running the diagnostics.
use "`assembled_file'", clear

* Raw variables. Leave a local blank if the variable is unavailable.
local raw_weight "P_Weights"
local raw_age "Age"
local raw_sex "Sex"
local raw_urban "Urban_Rural"
local raw_geo "Region"

* Variables excluded from the missingness denominator.
local id_admin_vars "UID MemberNo DiaryID QuarterNo Year Month"

* Confirm that the raw weight exists before using it.
local report_weight ""
if "`raw_weight'" != "" {
    capture confirm variable `raw_weight'
    if !_rc local report_weight "`raw_weight'"
}

* ---- Helper program for one coverage row ----
capture program drop _post_coverage_row
program define _post_coverage_row
    syntax, Handle(name) Group(string) [Ifcond(string) Weightvar(string)]

    local cond "1"
    if `"`ifcond'"' != "" local cond `"`ifcond'"'

    quietly count if `cond'
    local n = r(N)

    local w = .
    local miss_w = .
    if "`weightvar'" != "" {
        quietly count if `cond' & missing(`weightvar')
        local miss_w = r(N)
        quietly summarize `weightvar' if `cond' & !missing(`weightvar'), meanonly
        if r(N) > 0 local w = r(sum)
    }

    local note ""
    if "`weightvar'" != "" & `miss_w' > 0 {
        local note "`miss_w' observations have missing raw weight."
    }

    post `handle' (`"`group'"') (`n') (`w') (`"`note'"')
end

* ---- Coverage rows ----
tempfile coverage
postfile cover str120 group double unweighted double weighted str244 notes using `coverage', replace

_post_coverage_row, handle(cover) group("Total sample") weightvar("`report_weight'")

if "`raw_age'" != "" {
    capture confirm variable `raw_age'
    if !_rc {
        _post_coverage_row, handle(cover) group("Age 0-14") ifcond("inrange(`raw_age', 0, 14)") weightvar("`report_weight'")
        _post_coverage_row, handle(cover) group("Age 15+") ifcond("`raw_age' >= 15 & !missing(`raw_age')") weightvar("`report_weight'")
    }
}

if "`raw_urban'" != "" {
    capture confirm variable `raw_urban'
    if !_rc {
        levelsof `raw_urban' if !missing(`raw_urban'), local(urban_levels)
        foreach level of local urban_levels {
            local label "`level'"
            local vl : value label `raw_urban'
            if "`vl'" != "" {
                local label : label `vl' `level'
            }
            _post_coverage_row, handle(cover) group("`label'") ifcond("`raw_urban' == `level'") weightvar("`report_weight'")
        }
    }
}

if "`raw_sex'" != "" {
    capture confirm variable `raw_sex'
    if !_rc {
        levelsof `raw_sex' if !missing(`raw_sex'), local(sex_levels)
        foreach level of local sex_levels {
            local label "`level'"
            local vl : value label `raw_sex'
            if "`vl'" != "" {
                local label : label `vl' `level'
            }
            _post_coverage_row, handle(cover) group("`label'") ifcond("`raw_sex' == `level'") weightvar("`report_weight'")
        }
    }
}

if "`raw_geo'" != "" {
    capture confirm variable `raw_geo'
    if !_rc {
        levelsof `raw_geo' if !missing(`raw_geo'), local(geo_levels)
        foreach level of local geo_levels {
            local label "`level'"
            local vl : value label `raw_geo'
            if "`vl'" != "" {
                local label : label `vl' `level'
            }
            _post_coverage_row, handle(cover) group("Geography: `label'") ifcond("`raw_geo' == `level'") weightvar("`report_weight'")
        }
    }
}

postclose cover

use `coverage', clear
quietly summarize weighted if group == "Total sample", meanonly
local total_weighted = r(mean)
gen share_weighted = cond(!missing(weighted) & `total_weighted' > 0, 100 * weighted / `total_weighted', .)
gen str5 status = "green"
replace status = "red" if group == "Total sample" & !missing(weighted) ///
    & abs(100 * (weighted - `wdi_population') / `wdi_population') > 10
format unweighted weighted %15.0fc
format share_weighted %9.1f
export delimited using "`outdir'/`iso3'_`year'_coverage_table.csv", replace

* ---- Benchmark table ----
tempfile benchmark
postfile bench str40 benchmark str40 value using `benchmark', replace
quietly summarize unweighted if group == "Total sample", meanonly
post bench ("Total raw observations") (string(r(mean), "%15.0fc"))
quietly summarize weighted if group == "Total sample", meanonly
local weighted_pop = r(mean)
if missing(`weighted_pop') {
    post bench ("Raw weighted population") ("")
    post bench ("WDI population") (string(`wdi_population', "%15.0fc"))
    post bench ("Difference from WDI") ("")
    post bench ("Percent difference from WDI") ("")
    post bench ("Status") ("red")
}
else {
    post bench ("Raw weighted population") (string(`weighted_pop', "%15.0fc"))
    post bench ("WDI population") (string(`wdi_population', "%15.0fc"))
    local diff = `weighted_pop' - `wdi_population'
    local diff_pct = 100 * `diff' / `wdi_population'
    post bench ("Difference from WDI") (string(`diff', "%15.0fc"))
    post bench ("Percent difference from WDI") (string(`diff_pct', "%9.1f") + "%")
    post bench ("Status") (cond(abs(`diff_pct') > 10, "red", "green"))
}
postclose bench
use `benchmark', clear
export delimited using "`outdir'/`iso3'_`year'_benchmark_table.csv", replace

* ---- Missingness diagnostic ----
use "`assembled_file'", clear

quietly ds
local missing_vars `r(varlist)'
foreach v of local id_admin_vars {
    local missing_vars : list missing_vars - v
}

gen double __miss_count = 0
gen double __miss_denom = 0
foreach v of local missing_vars {
    replace __miss_count = __miss_count + missing(`v')
    replace __miss_denom = __miss_denom + 1
}
gen double __miss_share = __miss_count / __miss_denom
gen byte __miss50 = __miss_share > .50 if __miss_denom > 0
gen byte __miss75 = __miss_share > .75 if __miss_denom > 0
gen byte __miss90 = __miss_share > .90 if __miss_denom > 0
gen byte __missing_weight = 1
if "`report_weight'" != "" {
    replace __missing_weight = missing(`report_weight')
}

capture program drop _post_missing_row
program define _post_missing_row
    syntax, Handle(name) Group(string) [Ifcond(string)]

    local cond "1"
    if `"`ifcond'"' != "" local cond `"`ifcond'"'

    quietly count if `cond'
    local n = r(N)
    foreach x in 50 75 90 {
        quietly summarize __miss`x' if `cond', meanonly
        local miss`x' = 100 * r(mean)
    }
    quietly summarize __missing_weight if `cond', meanonly
    local missw = 100 * r(mean)
    post `handle' (`"`group'"') (`n') (`miss50') (`miss75') (`miss90') (`missw')
end

tempfile missingness
postfile miss str80 group double observations miss50 miss75 miss90 missing_weight using `missingness', replace

_post_missing_row, handle(miss) group("Total raw sample")
if "`raw_age'" != "" {
    capture confirm variable `raw_age'
    if !_rc {
        _post_missing_row, handle(miss) group("Age 0-14") ifcond("inrange(`raw_age', 0, 14)")
        _post_missing_row, handle(miss) group("Age 15+") ifcond("`raw_age' >= 15 & !missing(`raw_age')")
    }
}
if "`raw_sex'" != "" {
    capture confirm variable `raw_sex'
    if !_rc {
        levelsof `raw_sex' if !missing(`raw_sex'), local(sex_levels)
        foreach level of local sex_levels {
            local label "`level'"
            local vl : value label `raw_sex'
            if "`vl'" != "" {
                local label : label `vl' `level'
            }
            _post_missing_row, handle(miss) group("`label'") ifcond("`raw_sex' == `level'")
        }
    }
}
if "`raw_urban'" != "" {
    capture confirm variable `raw_urban'
    if !_rc {
        levelsof `raw_urban' if !missing(`raw_urban'), local(urban_levels)
        foreach level of local urban_levels {
            local label "`level'"
            local vl : value label `raw_urban'
            if "`vl'" != "" {
                local label : label `vl' `level'
            }
            _post_missing_row, handle(miss) group("`label'") ifcond("`raw_urban' == `level'")
        }
    }
}

postclose miss
use `missingness', clear
format observations %15.0fc
format miss50 miss75 miss90 missing_weight %9.1f
export delimited using "`outdir'/`iso3'_`year'_missingness_table.csv", replace

* ---- Completion-status candidate search ----
use "`assembled_file'", clear
tempfile completion
postfile comp str32 variable str120 variable_label using `completion', replace
foreach v of varlist _all {
    local combined = lower("`v' `: variable label `v''")
    if regexm(`"`combined'"', "complete|completion|interview status|interview result|response status|outcome|responded|questionnaire status") {
        post comp ("`v'") (`"`: variable label `v''")
    }
}
postclose comp
use `completion', clear
export delimited using "`outdir'/`iso3'_`year'_completion_status_candidates.csv", replace
```

Convert the Stata `status` values to report symbols as follows:

| Stata status | Markdown status |
|---|---|
| `green` | `🟢` |
| `red` | `🔴` |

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

Do not replace this coverage table with a custom table format. The coverage table must use exactly these columns:

```markdown
| Population group | Unweighted observations | Raw weighted population | Share of raw weighted population | Status | Notes |
|---|---:|---:|---:|---:|---|
```

Use the phrase `Raw weighted population`, not only `Weighted population`, because this section uses the raw survey weight rather than any constructed GLD weight.

For geography, add one row per available top-level geographic category. If the geography variable is not available, include one row:

```markdown
| Geography |  |  |  | 🔴 |  |
```

If a subgroup variable is unavailable, leave counts blank, set status red, and leave notes blank unless there is a useful candidate or ambiguity.

## Record Completion Diagnostic

Always add a short record-completion diagnostic after the coverage table. This is required for every weights and observations section, even if the user did not separately ask about incomplete records.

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
