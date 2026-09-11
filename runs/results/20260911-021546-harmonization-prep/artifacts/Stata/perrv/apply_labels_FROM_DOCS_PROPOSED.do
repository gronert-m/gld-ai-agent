* Proposed labels INFERRED FROM SURVEY DOCUMENTS by a model.
* NOTHING HAS BEEN RUN.
*
* Unlike apply_labels_PROPOSED.do, nothing below is exact: a model
* read the documents named in the comments and worked these labels
* out. Only proposals the model marked "sure" appear here; the
* "unsure" ones are in document_label_proposals.md. Check each
* label against the document it cites, then run this yourself if
* you agree.
*
* dataset: IND_2023_PLFS_V01_M\Data\Stata\perrv.dta
* written: 2026-09-11T02:41:50.132893+00:00

version 16.0
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_2023_PLFS\IND_2023_PLFS_V01_M\Data\Stata\perrv.dta", clear

* b6q6_act2_3pt1_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours actuallly worked for activity 2 on 7 th day.”
label define b6q6_act2_3pt1_perrv_lbl 0 "0 hours" 1 "1 hour" 2 "2 hours" 3 "3 hours" 4 "4 hours" 5 "5 hours" 6 "6 hours" 7 "7 hours" 8 "8 hours" 9 "9 hours" 10 "10 hours", replace
label values b6q6_act2_3pt1_perrv b6q6_act2_3pt1_perrv_lbl

* b6q8_3pt1_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours available for aditional worked on 7th day.”
label define b6q8_3pt1_perrv_lbl 0 "0 hours" 1 "1 hour" 2 "2 hours" 3 "3 hours" 4 "4 hours" 5 "5 hours", replace
label values b6q8_3pt1_perrv b6q8_3pt1_perrv_lbl

* b6q6_act2_3pt2_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours actuallly worked for activity 2 on 6 th day.”
label define b6q6_act2_3pt2_perrv_lbl 0 "0 hours" 1 "1 hour" 2 "2 hours" 3 "3 hours" 4 "4 hours" 5 "5 hours" 6 "6 hours" 7 "7 hours" 8 "8 hours" 9 "9 hours" 10 "10 hours", replace
label values b6q6_act2_3pt2_perrv b6q6_act2_3pt2_perrv_lbl

* b6q8_3pt2_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours available for aditional worked on 6th day.”
label define b6q8_3pt2_perrv_lbl 0 "0 hours" 1 "1 hour" 2 "2 hours" 3 "3 hours" 4 "4 hours" 5 "5 hours" 6 "6 hours", replace
label values b6q8_3pt2_perrv b6q8_3pt2_perrv_lbl

* b6q6_act2_3pt3_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours actuallly worked for activity 2 on 5 th day.”
label define b6q6_act2_3pt3_perrv_lbl 0 "0 hours" 1 "1 hour" 2 "2 hours" 3 "3 hours" 4 "4 hours" 5 "5 hours" 6 "6 hours" 7 "7 hours" 8 "8 hours" 9 "9 hours" 10 "10 hours", replace
label values b6q6_act2_3pt3_perrv b6q6_act2_3pt3_perrv_lbl

* b6q8_3pt3_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours available for aditional worked on 5th day.”
label define b6q8_3pt3_perrv_lbl 0 "0 hours" 1 "1 hour" 2 "2 hours" 3 "3 hours" 4 "4 hours" 5 "5 hours" 6 "6 hours", replace
label values b6q8_3pt3_perrv b6q8_3pt3_perrv_lbl

* b6q6_act2_3pt4_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours actuallly worked for activity 2 on 4th day.”
label define b6q6_act2_3pt4_perrv_lbl 0 "0 hours" 1 "1 hour" 2 "2 hours" 3 "3 hours" 4 "4 hours" 5 "5 hours" 6 "6 hours" 7 "7 hours" 8 "8 hours" 9 "9 hours" 10 "10 hours", replace
label values b6q6_act2_3pt4_perrv b6q6_act2_3pt4_perrv_lbl

* b6q8_3pt4_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours available for aditional worked on 4th day.”
label define b6q8_3pt4_perrv_lbl 0 "0 hours" 1 "1 hour" 2 "2 hours" 3 "3 hours" 4 "4 hours" 5 "5 hours" 7 "7 hours", replace
label values b6q8_3pt4_perrv b6q8_3pt4_perrv_lbl

* b6q6_act2_3pt5_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours actuallly worked for activity 2 on 3rd day.”
label define b6q6_act2_3pt5_perrv_lbl 0 "0 hours" 1 "1 hour" 2 "2 hours" 3 "3 hours" 4 "4 hours" 5 "5 hours" 6 "6 hours" 7 "7 hours" 8 "8 hours" 9 "9 hours", replace
label values b6q6_act2_3pt5_perrv b6q6_act2_3pt5_perrv_lbl

* b6q8_3pt5_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours available for aditional worked on 3rd day.”
label define b6q8_3pt5_perrv_lbl 0 "0 hours" 1 "1 hour" 2 "2 hours" 3 "3 hours" 4 "4 hours" 5 "5 hours" 6 "6 hours", replace
label values b6q8_3pt5_perrv b6q8_3pt5_perrv_lbl

* b6q6_act2_3pt6_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours actuallly worked for activity 2 on 2nd day.”
label define b6q6_act2_3pt6_perrv_lbl 0 "0 hours" 1 "1 hour" 2 "2 hours" 3 "3 hours" 4 "4 hours" 5 "5 hours" 6 "6 hours" 7 "7 hours" 8 "8 hours" 9 "9 hours" 10 "10 hours", replace
label values b6q6_act2_3pt6_perrv b6q6_act2_3pt6_perrv_lbl

* b6q8_3pt6_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: Block 6 item 8/3.6 records hours available for additional work on the 2nd day.
label define b6q8_3pt6_perrv_lbl 0 "0 hours" 1 "1 hour" 2 "2 hours" 3 "3 hours" 4 "4 hours" 5 "5 hours" 7 "7 hours", replace
label values b6q8_3pt6_perrv b6q8_3pt6_perrv_lbl

* no_qtr_perrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “Count of contributing State x Sector x Stratum x SubStratum in 4 Quarters,” remark No_Qtr.
label define no_qtr_perrv_lbl 1 "1 contributing quarter" 2 "2 contributing quarters" 3 "3 contributing quarters" 4 "4 contributing quarters", replace
label values no_qtr_perrv no_qtr_perrv_lbl

* When you are satisfied, save the dataset yourself:
* save "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_2023_PLFS\IND_2023_PLFS_V01_M\Data\Stata\perrv.dta", replace
