version 16.0
clear all
set more off
set varabbrev off

capture log close
args config_file

/*
Step 1 profiles each raw Stata file. The output is a row-per-variable inventory
that helps the harmonizer see the raw package before writing GLD code.

This step is deliberately descriptive. It does not recode values, merge raw
files, or make harmonized variables. It only records metadata, missingness,
simple distributions, and a rule-based type flag for manual review.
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

foreach d in logs output output/dta output/csv output/xlsx {
    capture mkdir "${GLDVP_project_root}/`d'"
}

local log_file "${GLDVP_project_root}/logs/${GLDVP_output_stub}_variable_profile.log"
log using "`log_file'", replace text

do "${GLDVP_project_root}/do/programs/profile_variables_program.do"

local combined_dta "${GLDVP_project_root}/output/dta/${GLDVP_output_stub}_variable_profile_combined.dta"
local combined_csv "${GLDVP_project_root}/output/csv/${GLDVP_output_stub}_variable_profile_combined.csv"
local combined_xlsx "${GLDVP_project_root}/output/xlsx/${GLDVP_output_stub}_variable_profile_combined.xlsx"

local combined_started = 0

foreach f in $GLDVP_raw_files {
    display as text "Profiling `f'..."

    capture confirm file "${GLDVP_raw_stata_dir}/`f'"
    if _rc != 0 {
        display as error "Raw Stata file not found: ${GLDVP_raw_stata_dir}/`f'"
        error 601
    }

    use "${GLDVP_raw_stata_dir}/`f'", clear

    local stub = subinstr("`f'", ".dta", "", .)
    local out_dta "${GLDVP_project_root}/output/dta/`stub'_variable_profile.dta"

    profile_variables _all, dataset("`f'") saving("`out_dta'")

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
    display as error "No raw files were profiled. Check GLDVP_raw_files in 00_config.do."
    error 498
}

use "`combined_dta'", clear
sort source_dataset variable

/*
Line breaks and tabs in labels make CSV/Excel review hard. They are flattened
after profiling so the workbook is readable without changing the raw data.
*/
foreach s in source_dataset variable storage_type variable_label display_format ///
    value_label_name rule_based_type classification_reason review_flag {
    replace `s' = subinstr(`s', char(10), " ", .)
    replace `s' = subinstr(`s', char(13), " ", .)
    replace `s' = subinstr(`s', char(9),  " ", .)
}

save "`combined_dta'", replace

export delimited using "`combined_csv'", replace

/*
Python writes the Excel copy from the CSV. This avoids Stata export limits that
can appear when raw labels are long, while keeping the CSV as the transparent
intermediate file.
*/
capture erase "`combined_xlsx'"
shell "${GLDVP_python_exe}" "${GLDVP_project_root}/scripts/csv_to_xlsx.py" ///
    "`combined_csv'" ///
    "`combined_xlsx'" ///
    "raw_variable_profile"

capture confirm file "`combined_xlsx'"
if _rc != 0 {
    display as error "Python did not create the expected Excel output: `combined_xlsx'"
    display as error "Check that python3, pandas, and openpyxl are available."
    error 603
}

log close

display as result "Done. Variable profile written to:"
display as result "`combined_dta'"
display as result "`combined_csv'"
display as result "`combined_xlsx'"
