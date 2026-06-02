version 16.0
clear all
set more off
set varabbrev off

args config_file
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

/*
Run the full metadata workflow in order:
1. profile raw variables
2. list observed categorical values
3. build GLD candidate hints and the harmonizer workbook

The steps are kept separate because each output has a distinct review purpose.
If a later step fails, the earlier outputs can still be inspected.
*/

do "${GLDVP_project_root}/do/programs/01_run_variable_profile.do" `"`config_file'"'
do "${GLDVP_project_root}/do/programs/02_run_categorical_breakdown.do" `"`config_file'"'
do "${GLDVP_project_root}/do/programs/03_build_harmonizer_workbook.do" `"`config_file'"'
