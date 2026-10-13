*===============================================================================
* GLD adjacent-year reuse — raw-to-reference diagnostic
*
* Purpose : Produce the runnable diagnostics for the adjacent-year reuse report:
*           compare the TARGET raw survey year against a completed REFERENCE year
*           to decide which harmonization code blocks can be reused, adapted, or
*           must be rebuilt. This is the "diagnostic contract" — it must perform
*           all 14 steps below.
*
* Run by  : gld-adjacent-year-reuse-report (SKILL.md)
*
* Evidence rule (do not change):
*   - Raw data is the evidence for raw-variable availability. Do NOT use
*     harmonized target-year output as evidence.
*   - Do NOT inspect the target-year harmonization do-file unless the user
*     explicitly asks for comparison/review.
*   - Unweighted counts for mapping decisions, route checks, and raw cross-tabs;
*     weighted counts only for distribution/coverage/comparability.
*
* Inputs  : set every local in the USER INPUTS block. Placeholders on purpose so
*           a reviewer can audit exactly what was run.
*
* Outputs (written to the TARGET-year harmonized Work folder):
*   - {ISO3}_{TARGET_YEAR}_vs_{REFERENCE_YEAR}_raw_variable_metadata.csv
*   - {ISO3}_{TARGET_YEAR}_vs_{REFERENCE_YEAR}_key_variable_reuse_check.csv
*   - {ISO3}_{TARGET_YEAR}_vs_{REFERENCE_YEAR}_gld_variable_reuse_matrix.csv
*   - the .log of this run
*
* CODING LOGIC — DO NOT ALTER (flagged in SKILL.md): the reuse-status assignment
*   (green / light green / yellow / red), the source priority for the reuse
*   matrix (reference report > reference do-file > reference schema for inventory
*   only), the ID-construction candidate tests, and the labor-status route
*   sensitive check are harmonization decision logic. The status values written
*   to CSV must be exactly: green, light green, yellow, red.
*
* NOTE (pending decision): GLD diagnostics may move out of Stata to Python/R.
*   Until confirmed, this Stata version is the reference implementation. Keep the
*   logic identical if ported.
*===============================================================================

clear all
set more off
set linesize 255

* ---- USER INPUTS (replace every placeholder) ----------------------------------
local iso3        ""   // FILL: ISO3 country code, e.g. "HND"
local ref_year    .    // FILL: completed reference year, e.g. 2023
local tgt_year    .    // FILL: target year to adapt to, e.g. 2022
local ref_raw     ""   // FILL: reference raw data .dta (absolute path)
local tgt_raw     ""   // FILL: target raw data .dta (absolute path)
local workdir     ""   // FILL: TARGET-year harmonized Work folder (absolute path)
local outdir "`workdir'"

* Key variables required by the reference-year harmonization logic. FILL from the
* reference report or reference do-file (NOT the harmonized schema for this).
local key_vars    ""   // FILL: space-separated raw variable names, e.g. "age sex ..."

* Reference-year person ID construction expression to test in the target data.
local ref_id_expr ""   // FILL: e.g. "string(hhid) + string(pid)"
* Plausible target ID candidate variables to try if the reference ID is absent.
local tgt_id_candidates ""  // FILL: e.g. "hh_id person_id folio"

* Reference-year weight variable name(s) to look for in the target data.
local ref_weight_vars ""    // FILL: e.g. "weight wgt"

* Target-year summary labor/activity variable to cross-tab routes against.
local tgt_activity_var ""   // FILL: e.g. "CONDACT" (leave "" if none)
* ------------------------------------------------------------------------------

capture mkdir "`outdir'"

*-------------------------------------------------------------------------------
* Step 1: open reference and target raw data; capture file-level counts.
*-------------------------------------------------------------------------------
use "`ref_raw'", clear
local ref_nobs = _N
quietly ds
local ref_nvar : word count `r(varlist)'

use "`tgt_raw'", clear
local tgt_nobs = _N
quietly ds
local tgt_nvar : word count `r(varlist)'

*-------------------------------------------------------------------------------
* Steps 3-5: extract per-variable metadata for each file and merge by name.
* For each variable: storage type, value label, variable label, nonmissing count.
*-------------------------------------------------------------------------------
* <!-- REVIEW: implement the metadata extraction below. For each file, loop over
*      varlist and post (name, type, value-label name, variable label, nonmissing
*      count) to a tempfile, then merge reference vs target by variable name.
*      Logic to PRESERVE: nonmissing counts unweighted; compare type and label
*      differences. -->
tempfile refmeta tgtmeta
* ... build refmeta from `ref_raw' and tgtmeta from `tgt_raw' ...
* merge 1:1 variable using refmeta vs tgtmeta -> classify each as:
*   common / only-in-reference / only-in-target / type-diff / label-diff
* Step 5: export the full metadata comparison.
* export delimited using "`outdir'/`iso3'_`tgt_year'_vs_`ref_year'_raw_variable_metadata.csv", replace

*-------------------------------------------------------------------------------
* Steps 6-8: build the key-variable list from the reference report/do-file,
* check each exists in the target raw data, export the key-variable reuse check.
*-------------------------------------------------------------------------------
use "`tgt_raw'", clear
tempfile keycheck
postfile kc str32 key_variable str16 target_status using `keycheck', replace
foreach v of local key_vars {
    capture confirm variable `v'
    local st = cond(_rc==0, "present", "absent")
    post kc ("`v'") ("`st'")
}
postclose kc
use `keycheck', clear
export delimited using "`outdir'/`iso3'_`tgt_year'_vs_`ref_year'_key_variable_reuse_check.csv", replace

*-------------------------------------------------------------------------------
* Steps 9-10: build the GLD-variable reuse matrix for EVERY GLD variable
* harmonized in the reference year, then export it.
*
* CODING LOGIC — DO NOT ALTER. reuse_status must be exactly one of:
*   green       : target supports the same raw variables; same code reusable.
*   light green : same concept and logic, but raw variable names changed.
*   yellow      : information exists, but categories/routing/labels/units/
*                 universes/construction logic changed.
*   red         : target lacks the information needed to construct the variable.
* Source priority for what raw sources a GLD variable needs:
*   1) reference report  2) reference do-file  3) reference schema (inventory only).
* Do NOT use the reference harmonized schema to prove raw-variable construction.
*-------------------------------------------------------------------------------
* <!-- REVIEW: assemble the GLD-variable inventory and per-variable reuse_status
*      using the source priority above and target raw-variable availability. The
*      CSV columns must be exactly:
*      gld_variable,reference_raw_sources,target_raw_sources,reuse_status,target_year_implication,evidence_note -->
* export delimited using "`outdir'/`iso3'_`tgt_year'_vs_`ref_year'_gld_variable_reuse_matrix.csv", replace

*-------------------------------------------------------------------------------
* Steps 11-12: test the reference-year person ID construction in the target data;
* if absent, test plausible target ID candidates and record each result.
*-------------------------------------------------------------------------------
use "`tgt_raw'", clear
* Try the reference ID expression first.
* <!-- REVIEW: build the ID from `ref_id_expr' if its inputs exist, then check
*      uniqueness (duplicates report). If it cannot be built, loop over
*      `tgt_id_candidates' and record, for each, whether it is unique (and the
*      duplicate count if not). PRESERVE: report tested candidate + duplicate
*      count concretely. -->

*-------------------------------------------------------------------------------
* Step 13: check reference-year weight variables exist in target with comparable
*          names and types.
*-------------------------------------------------------------------------------
foreach w of local ref_weight_vars {
    capture confirm variable `w'
    * record present/absent and storage type comparability.
}

*-------------------------------------------------------------------------------
* Step 14: run sensitive checks where reuse is risky.
*
* ALWAYS run the labor-status check if the reference year constructs `lstatus'
* from questionnaire routes. CODING LOGIC — DO NOT ALTER:
*   - Apply the reference-year route logic to target raw data where variables
*     are available.
*   - Skip only routes whose raw variables are absent; STATE which were skipped.
*   - Tabulate the resulting target-year route status.
*   - Cross-tab route status against `tgt_activity_var' if one exists.
* Run additional sensitive checks only when reference logic depends on variables
* that are missing/renamed/type-changed/label-changed in the target year.
*-------------------------------------------------------------------------------
* <!-- REVIEW: implement the labor-status route replay against the target raw
*      data. If any required route variable is missing/renamed/not testable, the
*      REPORT (not this script) must add a full target-year labor-status
*      reconstruction per gld-labor-status-report + gld-employment-blocks. -->

* End of diagnostic contract. Confirm all CSV outputs were written before
* writing the report.
