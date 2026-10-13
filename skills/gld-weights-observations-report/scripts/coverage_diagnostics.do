*===============================================================================
* GLD weights & observations — coverage diagnostics
*
* Purpose : Produce the inputs for the "# Weights and observations" report
*           section: benchmark, coverage, missingness, and completion-status
*           CSVs. This is a coverage DIAGNOSTIC, not a harmonization step.
*
* Run by  : gld-weights-observations-report (SKILL.md)
*
* Evidence rule (do not change): this script intentionally uses the RAW weight
*           variable as observed in the raw file. It must not use harmonized
*           output, imputed/rescaled weights, or any weight created by the GLD
*           do-file.
*
* Inputs  : set every local in the "USER INPUTS" block below. They are
*           placeholders on purpose so a reviewer can audit exactly what was
*           run and spot any deviation. Leave a raw-variable local BLANK ("")
*           when that variable is not available in the data.
*
* Outputs (written to `outdir`, beside {ISO3}_{year}_report.md):
*   - {iso3}_{year}_benchmark_table.csv
*   - {iso3}_{year}_coverage_table.csv
*   - {iso3}_{year}_missingness_table.csv
*   - {iso3}_{year}_completion_status_candidates.csv
*
* NOTE (pending decision): the GLD direction is to keep diagnostics out of
*           Stata and reserve Stata for final harmonization execution. Until
*           the team confirms the diagnostics language (Python/R), this Stata
*           version is the reference implementation. Keep the calculation logic
*           identical if it is ported.
*===============================================================================

clear all
set more off
set linesize 255

* ---- USER INPUTS (replace every placeholder) ----------------------------------
local iso3            ""   // FILL: ISO3 country code, e.g. "GEO"
local year           .    // FILL: survey year, e.g. 2023
local wdi_population  .    // FILL: WDI SP.POP.TOTL total for `iso3' in `year'
local workdir         ""   // FILL: harmonized survey Work folder (absolute path)
local assembled_file  ""   // FILL: assembled raw analysis .dta (absolute path)
local outdir "`workdir'"

* Raw variables — FILL each, or leave "" if the variable is unavailable.
local raw_weight ""   // FILL: raw person/household weight as named in raw data
local raw_age    ""   // FILL: raw age variable
local raw_sex    ""   // FILL: raw sex variable
local raw_urban  ""   // FILL: raw urban/rural variable
local raw_geo    ""   // FILL: raw top-level geography variable

* Variables excluded from the missingness denominator (IDs / admin fields).
local id_admin_vars "UID MemberNo DiaryID QuarterNo Year Month"  // ADAPT to this survey
* ------------------------------------------------------------------------------

capture mkdir "`outdir'"

* Start from the assembled raw analysis file.
* If the survey has multiple raw files, merge them here before the diagnostics.
use "`assembled_file'", clear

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
gen str5 status = ""
replace status = "flag" if group == "Total sample" & !missing(weighted) ///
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
    post bench ("Status") ("flag")
}
else {
    post bench ("Raw weighted population") (string(`weighted_pop', "%15.0fc"))
    post bench ("WDI population") (string(`wdi_population', "%15.0fc"))
    local diff = `weighted_pop' - `wdi_population'
    local diff_pct = 100 * `diff' / `wdi_population'
    post bench ("Difference from WDI") (string(`diff', "%15.0fc"))
    post bench ("Percent difference from WDI") (string(`diff_pct', "%9.1f") + "%")
    post bench ("Status") (cond(abs(`diff_pct') > 10, "flag", ""))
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
