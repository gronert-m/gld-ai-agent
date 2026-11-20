version 16.0

/*
Example config: Afghanistan 2013 LCS.

The raw package is split across household-module files. Profiling all modules is
useful here because it checks that the workflow handles multi-file raw packages,
not only single assembled datasets.
*/

capture confirm file "do/RUN_ME.do"
if !_rc {
    global GLDVP_project_root "`c(pwd)'"
}
else {
    display as error "Change to the gld_var_profile folder before running this example config."
    error 601
}

global GLDVP_raw_stata_dir "/Users/angelosantos/Downloads/AFG/AFG_2013_LCS/AFG_2013_LCS_V01_M/Data/Stata"
global GLDVP_output_stub "smoke_afg_2013_raw"
global GLDVP_workbook_xlsx "${GLDVP_project_root}/output/smoke_afg_2013_harmonizer_workbook.xlsx"

global GLDVP_raw_files ///
    `" "H_01.dta" "H_02.dta" "H_03.dta" "H_04-09.dta" "H_10.dta" "H_11.dta" "H_12.dta" "H_13.dta" "H_22-23.dta" "H_24.dta" "H_25.dta" "H_26.dta" "'
