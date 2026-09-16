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
* dataset: IND_1999_EUS_V01_M\Data\Stata\Block53-sch10-Persons-daily-activity-time-disposition-Records.dta
* written: 2026-09-16T16:50:50.066952+00:00

version 16.0
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block53-sch10-Persons-daily-activity-time-disposition-Records.dta", clear

* B53_q19  <- proposed from the survey documents; evidence: NSS-55 Round-schedule-10.pdf, Block 5.3, column 19: “no. of days with nominal work.”
label define B53_q19_lbl 0 "0 days" 1 "1 day" 2 "2 days" 3 "3 days" 4 "4 days" 5 "5 days" 6 "6 days" 7 "7 days", replace
label values B53_q19 B53_q19_lbl

* When you are satisfied, save the dataset yourself:
* save "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block53-sch10-Persons-daily-activity-time-disposition-Records.dta", replace
