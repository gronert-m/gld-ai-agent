*===============================================================================
* GLD industry/occupation — code shape inspection + ISIC/ISCO match sweep
*
* Purpose : Produce the runnable inputs for the "# Industry and occupation
*           classifications" report section: (1) raw code-shape (length/padding)
*           inspection and (2) the candidate-configuration match sweep using the
*           helper ados gld_isic_check / gld_isco_check against the shared
*           ISIC/ISCO universe files. This DOCUMENTS the mapping evidence; it is
*           not the harmonization step itself.
*
* Run by  : gld-classification-code-report (SKILL.md)
*
* Evidence rule (do not change): match rates are CODE-LEVEL (distinct raw codes
*           matching the universe file), not observation-weighted, unless the
*           user asks otherwise. All counts unweighted unless the user asks
*           otherwise. Inspect the ORIGINAL raw code even when a derived/
*           converter variable exists.
*
* CODING LOGIC, DO NOT ALTER (flagged in SKILL.md). The candidate set below
*           is harmonization decision logic. It is the same set as the Python
*           tool Codes/tools/classifications.py. Preserve it identically if
*           ported. Every candidate except raw pads the code on the left to the
*           documented width first. The owner removed the unpadded first two
*           digits + "00" on 2026-09-30: it moved 111 (really 0111) to 1100.
*           Test BOTH leading and trailing padding when code length is
*           ambiguous; do not assume one.
*
* Inputs  : set every local in the "USER INPUTS" block. They are placeholders on
*           purpose so a reviewer can audit exactly what was run. Leave a raw
*           variable local BLANK ("") when that variable is not in the data.
*
* Outputs (written to `outdir`, beside {ISO3}_{year}_report.md):
*   - {iso3}_{year}_code_shape.csv          (Step 1: code shape per raw variable)
*   - {iso3}_{year}_isic_match_sweep.csv    (Step 2: ISIC candidate match rates)
*   - {iso3}_{year}_isco_match_sweep.csv    (Step 2: ISCO candidate match rates)
*
* NOTE (pending decision): GLD diagnostics may move out of Stata to Python/R.
*           Until the team confirms the language, this Stata version is the
*           reference implementation. Keep the calculation logic identical if
*           ported.
*===============================================================================

clear all
set more off
set linesize 255

* ---- USER INPUTS (replace every placeholder) ----------------------------------
local iso3            ""   // FILL: ISO3 country code, e.g. "GEO"
local year           .    // FILL: survey year, e.g. 2023
local workdir         ""   // FILL: harmonized survey Work folder (absolute path)
local assembled_file  ""   // FILL: assembled raw analysis .dta (absolute path)
local outdir "`workdir'"

* Raw classification variables — FILL each, or leave "" if unavailable.
* Inspect the ORIGINAL raw code even if a derived/converter variable exists.
local raw_industry      ""   // FILL: raw main-job industry code variable
local raw_occupation    ""   // FILL: raw main-job occupation code variable
local raw_industry_sec  ""   // FILL: raw secondary-job industry code, if present
local raw_occupation_sec ""  // FILL: raw secondary-job occupation code, if present

* Versions to test against the ISIC/ISCO universe files. FILL the candidate
* versions to sweep (the helper ados read the shared universe; see references/).
local isic_versions  ""   // FILL: e.g. "isic_3 isic_3.1 isic_4"
local isco_versions  ""   // FILL: e.g. "isco_1988 isco_2008"
* The full width of the codes, from the documentation (4 for a four-digit
* code, 2 for division codes 1 to 98). A match rate cannot choose it.
local industry_width   4   // FILL: documented width of the industry codes
local occupation_width 4   // FILL: documented width of the occupation codes
* ------------------------------------------------------------------------------

capture mkdir "`outdir'"
use "`assembled_file'", clear

* ===== Step 1: raw code shape (length/padding) inspection ======================
* For each raw classification variable report distinct codes, observed code
* lengths, numeric-vs-string storage, and min/max. Numeric storage can hide
* leading zeros, so inspect the zero-padded string form too.
tempfile shape
postfile shp str32 variable str8 storage double nonmissing double distinct ///
    str40 lengths str20 mincode str20 maxcode using `shape', replace

foreach v in "`raw_industry'" "`raw_occupation'" "`raw_industry_sec'" "`raw_occupation_sec'" {
    if "`v'" == "" continue
    capture confirm variable `v'
    if _rc continue

    capture confirm numeric variable `v'
    local is_num = (_rc == 0)
    local storage = cond(`is_num', "numeric", "string")

    quietly count if !missing(`v')
    local nonmiss = r(N)

    * String representation: zero-padded if numeric (reveals hidden leading zeros).
    tempvar s
    if `is_num' {
        quietly gen `s' = string(`v', "%05.0f") if !missing(`v')
        * strip the pad to recover the natural digit count for length reporting
        quietly replace `s' = ltrim(itrim(subinstr(string(`v'), ".", "", .))) if !missing(`v')
        capture drop `s'
        quietly gen `s' = strofreal(`v') if !missing(`v')
    }
    else {
        quietly gen `s' = `v' if !missing(`v')
    }

    quietly levelsof `s' if !missing(`s'), local(codes)
    local ndist : word count `codes'

    * Observed code lengths (set of distinct string lengths).
    tempvar len
    quietly gen `len' = length(`s') if !missing(`s')
    quietly levelsof `len' if !missing(`len'), local(lenset)
    local lenstr ""
    foreach L of local lenset {
        local lenstr "`lenstr' `L'"
    }
    local lenstr = trim("`lenstr'")

    quietly summarize `s' if !missing(`s')
    * min/max on the underlying value when numeric, else first/last code
    if `is_num' {
        quietly summarize `v', meanonly
        local mn = r(min)
        local mx = r(max)
    }
    else {
        local mn ""
        local mx ""
    }

    post shp ("`v'") ("`storage'") (`nonmiss') (`ndist') ("`lenstr'") ("`mn'") ("`mx'")
    capture drop `s' `len'
}
postclose shp
use `shape', clear
export delimited using "`outdir'/`iso3'_`year'_code_shape.csv", replace

* ===== Step 2: candidate-configuration match sweep ============================
* Build candidate formatted strings for each raw code, then run the helper ado
* per (version x candidate) and record the code-level match rate.
*
* CODING LOGIC — DO NOT ALTER. The candidate set is the harmonization decision
* space. Preserve identically if ported.
*
* Candidate configs (industry & occupation):
*   raw          : raw code as stored (string form)
*   padded       : code left-padded with zeros to the documented width
*   two_digit    : first two digits of the padded code + "00"
*   first4       : first 4 digits of the padded code (only width above 4)
*   group_plus_0 : 3-digit code + trailing "0" (only width 3)
*
* gld_isic_check / gld_isco_check usage:
*   These ados compare a candidate variable against the shared ISIC/ISCO
*   universe file for a given version (see references/sources.md).
*
*   <!-- REVIEW: the original skill said "If the ado requires a version option
*        or a specific variable name, inspect its help/source and call it
*        accordingly." This "figure out the ado's args yourself" hedge is a gap:
*        the exact gld_isic_check / gld_isco_check call signature (version option
*        flag, expected variable name/type) is not pinned. Confirm the signature
*        from the ISIC/ISCO universe tool and replace the placeholder calls
*        below before running. Do NOT guess silently. -->

* ---- helper: build candidate formatted string variables for a raw code -------
capture program drop _make_candidates
program define _make_candidates
    syntax, Raw(string) Prefix(string) Width(integer)
    capture confirm variable `raw'
    if _rc exit

    capture confirm numeric variable `raw'
    local is_num = (_rc == 0)

    * raw (string form)
    capture drop `prefix'_raw
    if `is_num' quietly gen str8 `prefix'_raw = strofreal(`raw') if !missing(`raw')
    else        quietly gen str8 `prefix'_raw = `raw' if !missing(`raw')

    * padded: leading-zero pad to the documented width
    capture drop `prefix'_padded
    quietly gen str8 `prefix'_padded = substr("000000",1,max(0,`width'-length(`prefix'_raw))) + `prefix'_raw if !missing(`raw')

    * two_digit: first two digits of the padded code + "00"
    capture drop `prefix'_two_digit
    quietly gen str8 `prefix'_two_digit = substr(`prefix'_padded,1,2) + "00" if !missing(`raw')

    * first4: first 4 digits of the padded code, only for a width above 4
    capture drop `prefix'_first4
    if `width' > 4 quietly gen str8 `prefix'_first4 = substr(`prefix'_padded,1,4) if !missing(`raw')

    * group_plus_0: 3-digit code + trailing "0", only for a width of 3
    capture drop `prefix'_group_plus_0
    if `width' == 3 quietly gen str8 `prefix'_group_plus_0 = `prefix'_padded + "0" if !missing(`raw')
end

* ---- helper: run one match attempt and record code-level rate ----------------
* Records distinct-code match rate of `candvar' against `version' universe.
capture program drop _record_match
program define _record_match
    syntax, Handle(name) Class(string) Version(string) Config(string) Candvar(string)

    * distinct candidate codes present
    quietly levelsof `candvar' if !missing(`candvar'), local(_cands)
    local ntotal : word count `_cands'

    * <!-- REVIEW: replace this placeholder match call with the confirmed
    *      gld_isic_check / gld_isco_check signature. The ado must flag, for the
    *      given `version', which candidate codes are IN the universe. The line
    *      below assumes it leaves a tempvar/return identifying matches; adapt to
    *      the real interface. DO NOT GUESS — see references/sources.md. -->
    local nmatch = .   // FILL after confirming ado return: count of matched distinct codes
    local rate = cond(`ntotal' > 0 & !missing(`nmatch'), 100*`nmatch'/`ntotal', .)

    post `handle' ("`class'") ("`version'") ("`config'") (`ntotal') (`nmatch') (`rate')
end

* ---- ISIC sweep --------------------------------------------------------------
* Step 1 left the code-shape table in memory. Load the survey data again.
use "`assembled_file'", clear
tempfile isicsweep
postfile isw str8 classification str20 version str12 config ///
    double distinct_codes double matched double match_rate using `isicsweep', replace

if "`raw_industry'" != "" {
    _make_candidates, raw(`raw_industry') prefix(_ind) width(`industry_width')
    foreach ver of local isic_versions {
        foreach cfg in raw padded two_digit first4 group_plus_0 {
            capture confirm variable _ind_`cfg'
            if _rc continue
            _record_match, handle(isw) class("ISIC") version("`ver'") config("`cfg'") candvar(_ind_`cfg')
        }
    }
}
postclose isw
use `isicsweep', clear
format match_rate %9.1f
export delimited using "`outdir'/`iso3'_`year'_isic_match_sweep.csv", replace

* ---- ISCO sweep --------------------------------------------------------------
use "`assembled_file'", clear
tempfile iscosweep
postfile icw str8 classification str20 version str12 config ///
    double distinct_codes double matched double match_rate using `iscosweep', replace

if "`raw_occupation'" != "" {
    _make_candidates, raw(`raw_occupation') prefix(_occ) width(`occupation_width')
    foreach ver of local isco_versions {
        foreach cfg in raw padded two_digit first4 group_plus_0 {
            capture confirm variable _occ_`cfg'
            if _rc continue
            _record_match, handle(icw) class("ISCO") version("`ver'") config("`cfg'") candvar(_occ_`cfg')
        }
    }
}
postclose icw
use `iscosweep', clear
format match_rate %9.1f
export delimited using "`outdir'/`iso3'_`year'_isco_match_sweep.csv", replace

* If secondary-job variables exist, repeat Steps 1-2 for them and note in the
* report whether they use the same source classification and code format.
