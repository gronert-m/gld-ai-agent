version 16.0
clear all
set more off
set varabbrev off

capture log close
args config_file

/*
Step 3 turns the two review tables into harmonizer-facing outputs.

First, it applies transparent keyword rules to suggest likely GLD targets for
raw variables. These are only hints for review. Then it combines the raw
variable profile and categorical-value dictionary into one workbook so the
harmonizer can inspect names, labels, categories, and candidate targets in a
single file.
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

foreach d in logs output output/candidate_csv output/candidate_xlsx {
    capture mkdir "${GLDVP_project_root}/`d'"
}

local log_file "${GLDVP_project_root}/logs/${GLDVP_output_stub}_harmonizer_workbook.log"
log using "`log_file'", replace text

local profile_csv "${GLDVP_project_root}/output/csv/${GLDVP_output_stub}_variable_profile_combined.csv"
local categorical_csv "${GLDVP_project_root}/output/categorical_csv/${GLDVP_output_stub}_categorical_breakdown_combined.csv"
local candidate_csv "${GLDVP_project_root}/output/candidate_csv/${GLDVP_output_stub}_gld_candidate_mapping.csv"
local candidate_xlsx "${GLDVP_project_root}/output/candidate_xlsx/${GLDVP_output_stub}_gld_candidate_mapping.xlsx"

capture confirm file "`profile_csv'"
if _rc != 0 {
    display as error "Profile CSV not found. Run 01_run_variable_profile.do first."
    error 601
}

capture confirm file "`categorical_csv'"
if _rc != 0 {
    display as error "Categorical CSV not found. Run 02_run_categorical_breakdown.do first."
    error 601
}

capture erase "`candidate_csv'"
capture erase "`candidate_xlsx'"
shell "${GLDVP_python_exe}" "${GLDVP_project_root}/scripts/build_candidate_mapping.py" ///
    --project-root "${GLDVP_project_root}" ///
    --output-stub "${GLDVP_output_stub}" ///
    --profile-csv "`profile_csv'" ///
    --out-csv "`candidate_csv'" ///
    --out-xlsx "`candidate_xlsx'"

capture confirm file "`candidate_csv'"
if _rc != 0 {
    display as error "Python did not create the expected candidate CSV: `candidate_csv'"
    display as error "Check that python3, pandas, and openpyxl are available."
    error 603
}

capture confirm file "`candidate_xlsx'"
if _rc != 0 {
    display as error "Python did not create the expected candidate workbook: `candidate_xlsx'"
    display as error "Check that python3, pandas, and openpyxl are available."
    error 603
}

capture erase "${GLDVP_workbook_xlsx}"
shell "${GLDVP_python_exe}" "${GLDVP_project_root}/scripts/build_harmonizer_workbook.py" ///
    --project-root "${GLDVP_project_root}" ///
    --output-stub "${GLDVP_output_stub}" ///
    --profile-csv "`profile_csv'" ///
    --categorical-csv "`categorical_csv'" ///
    --candidate-csv "`candidate_csv'" ///
    --out-xlsx "${GLDVP_workbook_xlsx}"

capture confirm file "${GLDVP_workbook_xlsx}"
if _rc != 0 {
    display as error "Python did not create the expected harmonizer workbook: ${GLDVP_workbook_xlsx}"
    display as error "Check that python3, pandas, and openpyxl are available."
    error 603
}

log close

display as result "Done. Harmonizer workbook written to:"
display as result "${GLDVP_workbook_xlsx}"
display as result "Candidate mapping written to:"
display as result "`candidate_csv'"
display as result "`candidate_xlsx'"
