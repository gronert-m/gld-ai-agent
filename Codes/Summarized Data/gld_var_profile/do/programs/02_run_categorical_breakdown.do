version 16.0
clear all
set more off
set varabbrev off

capture log close
args config_file

/*
Step 2 creates the category dictionary for variables that Step 1 classified as
binary or categorical. The purpose is to put the raw categories, decoded value
labels, and counts in one review table before harmonization decisions are made.

This step depends on the variable profile because the profile decides which
variables are likely categorical. If a variable was classified as continuous or
text, it is not expanded into the category dictionary unless the classification
rules are changed in the profiling program.
*/

if `"`config_file'"' == "" {
    capture confirm file "do/00_config.do"
    if !_rc {
        local config_file "do/00_config.do"
    }
    else {
        capture confirm file "00_config.do"
        if !_rc {
            local config_file "00_config.do"
        }
        else {
            display as error "No config file was provided, and the default config was not found."
            error 601
        }
    }
}
do `"`config_file'"'

foreach d in logs output output/categorical_dta output/categorical_csv output/categorical_xlsx {
    capture mkdir "${GLDVP_project_root}/`d'"
}

local profile_dta "${GLDVP_project_root}/output/dta/${GLDVP_output_stub}_variable_profile_combined.dta"
local combined_dta "${GLDVP_project_root}/output/categorical_dta/${GLDVP_output_stub}_categorical_breakdown_combined.dta"
local combined_csv "${GLDVP_project_root}/output/categorical_csv/${GLDVP_output_stub}_categorical_breakdown_combined.csv"
local combined_xlsx "${GLDVP_project_root}/output/categorical_xlsx/${GLDVP_output_stub}_categorical_breakdown_combined.xlsx"
local log_file "${GLDVP_project_root}/logs/${GLDVP_output_stub}_categorical_breakdown.log"

log using "`log_file'", replace text

do "${GLDVP_project_root}/do/programs/categorical_value_breakdown_program.do"

capture confirm file "`profile_dta'"
if _rc != 0 {
    display as error "Profile file not found. Run 01_run_variable_profile.do first."
    error 601
}

local combined_started = 0

foreach f in $GLDVP_raw_files {

    use "`profile_dta'", clear
    keep if source_dataset == "`f'"
    keep if inlist(rule_based_type, "binary", "binary_string", "categorical", "categorical_string")
    levelsof variable, local(catvars) clean

    if "`catvars'" == "" {
        display as text "No categorical variables selected for `f'."
        continue
    }

    display as text "Building categorical breakdown for `f'..."
    use "${GLDVP_raw_stata_dir}/`f'", clear

    local stub = subinstr("`f'", ".dta", "", .)
    local out_dta "${GLDVP_project_root}/output/categorical_dta/`stub'_categorical_breakdown.dta"

    categorical_value_breakdown `catvars', dataset("`f'") saving("`out_dta'")

    if `combined_started' == 0 {
        save "`combined_dta'", replace
        local combined_started = 1
    }
    else {
        append using "`combined_dta'"
        save "`combined_dta'", replace
    }
}

if `combined_started' == 0 {
    display as error "No categorical breakdown was produced. Review the profile classification rules."
    error 498
}

use "`combined_dta'", clear
sort source_dataset variable raw_value

/*
Flatten control characters so category labels can be reviewed in Excel without
accidental line breaks or hidden tabs.
*/
foreach s in source_dataset variable variable_label raw_value value_label {
    replace `s' = subinstr(`s', char(10), " ", .)
    replace `s' = subinstr(`s', char(13), " ", .)
    replace `s' = subinstr(`s', char(9),  " ", .)
}

save "`combined_dta'", replace

export delimited using "`combined_csv'", replace

capture erase "`combined_xlsx'"
shell "${GLDVP_python_exe}" "${GLDVP_project_root}/scripts/csv_to_xlsx.py" ///
    "`combined_csv'" ///
    "`combined_xlsx'" ///
    "categorical_values"

capture confirm file "`combined_xlsx'"
if _rc != 0 {
    display as error "Python did not create the expected Excel output: `combined_xlsx'"
    display as error "Check that python3, pandas, and openpyxl are available."
    error 603
}

log close

display as result "Done. Categorical breakdown written to:"
display as result "`combined_dta'"
display as result "`combined_csv'"
display as result "`combined_xlsx'"
