version 16.0

/*
Example config: Mauritius 2012 CMPHS.

The raw Stata folder contains the assembled 2012 file. This is a useful smoke
test because the file includes the adult weight supplement merged into the full
sample.
*/

global GLDVP_project_root "/Users/angelosantos/Documents/GitHub/gld-ai-agent/Codes/Summarized Data/gld_var_profile"
global GLDVP_raw_stata_dir "/Users/angelosantos/Downloads/MUS/MUS_2012_CMPHS/MUS_2012_CMPHS_V01_M/Data/Stata"
global GLDVP_output_stub "smoke_mus_2012_raw"
global GLDVP_workbook_xlsx "${GLDVP_project_root}/output/smoke_mus_2012_harmonizer_workbook.xlsx"

global GLDVP_raw_files ///
    `" "CMPHS2012.dta" "'
