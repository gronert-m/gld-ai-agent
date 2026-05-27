version 16.0

/*
Example config: Georgia 2023 LFS.

This is the original survey used to develop the profiler. The crosswalk file in
the same raw Stata folder is not included because it is a helper file, not a raw
survey module to be profiled.
*/

global GLDVP_project_root "/Users/angelosantos/Documents/GitHub/gld-ai-agent/Codes/Summarized Data/gld_var_profile"
global GLDVP_raw_stata_dir "/Users/angelosantos/Downloads/GEO/GEO_2023_LFS/GEO_2023_LFS_V01_M/Data/Stata"
global GLDVP_output_stub "smoke_geo_2023_raw"
global GLDVP_workbook_xlsx "${GLDVP_project_root}/output/smoke_geo_2023_harmonizer_workbook.xlsx"

global GLDVP_raw_files ///
    `" "LFS_Demographic_ENG_2023.dta" "LFS_ECSTAT_ENG_2023.dta" "add_1.dta" "add_2.dta" "'
