version 16.0

/*
Edit this file first when reusing the profiling workflow for another survey.

The workflow assumes that the raw files have already been converted to Stata
and stored in the raw `_V##_M/Data/Stata` folder. This keeps metadata extraction
separate from harmonization: the code below only describes the raw package and
does not create GLD variables.
*/

capture confirm file "do/RUN_ME.do"
if !_rc {
    global GLDVP_project_root "`c(pwd)'"
}
else {
    display as error "GLDVP_project_root could not be inferred from the current directory."
    display as error "Change to the gld_var_profile folder before running this config."
    error 601
}

global GLDVP_raw_stata_dir "/Users/angelosantos/Downloads/GEO/GEO_2023_LFS/GEO_2023_LFS_V01_M/Data/Stata"
global GLDVP_output_stub "geo_2023_raw"
global GLDVP_workbook_xlsx "${GLDVP_project_root}/output/geo_2023_harmonizer_workbook.xlsx"

/*
List every raw Stata file that should be profiled. Use quotes around each file
name. This makes the list safe for filenames with spaces and keeps the survey
package definition in one place.
*/
global GLDVP_raw_files ///
    `" "LFS_Demographic_ENG_2023.dta" "LFS_ECSTAT_ENG_2023.dta" "add_1.dta" "add_2.dta" "'
