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
* dataset: IND_2023_PLFS_V01_M\Data\Stata\hhrv.dta
* written: 2026-09-11T02:41:02.777302+00:00

version 16.0
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_2023_PLFS\IND_2023_PLFS_V01_M\Data\Stata\hhrv.dta", clear

* no_qtr_hhrv  <- proposed from the survey documents; evidence: Data_LayoutPLFS_2023-24.xlsx, Data Layout: “Count of contributing State x Sector x Stratum x SubStratum in 4 Quarters”; remark: No_Qtr.
label define no_qtr_hhrv_lbl 1 "1 contributing quarter" 2 "2 contributing quarters" 3 "3 contributing quarters" 4 "4 contributing quarters", replace
label values no_qtr_hhrv no_qtr_hhrv_lbl

* When you are satisfied, save the dataset yourself:
* save "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_2023_PLFS\IND_2023_PLFS_V01_M\Data\Stata\hhrv.dta", replace
