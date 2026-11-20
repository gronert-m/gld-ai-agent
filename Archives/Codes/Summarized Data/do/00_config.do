version 16.0

/*
Edit this file first when reusing the profiling workflow for another survey.

The workflow assumes that the raw files have already been converted to Stata
and stored in the raw `_V##_M/Data/Stata` folder. This keeps metadata extraction
separate from harmonization: the code below only describes the raw package and
does not create GLD variables.
*/

global GLDVP_project_root "/path/to/gld-ai-agent/Codes/Summarized Data"
global GLDVP_raw_stata_dir "/path/to/COUNTRY/COUNTRY_YEAR_SURVEY/COUNTRY_YEAR_SURVEY_V01_M/Data/Stata"
global GLDVP_output_stub "country_year_raw"
global GLDVP_workbook_xlsx "${GLDVP_project_root}/output/country_year_harmonizer_workbook.xlsx"

/*
List every raw Stata file that should be profiled. Use quotes around each file
name. This makes the list safe for filenames with spaces and keeps the survey
package definition in one place.
*/
global GLDVP_raw_files ///
    `" "raw_file_1.dta" "raw_file_2.dta" "'
