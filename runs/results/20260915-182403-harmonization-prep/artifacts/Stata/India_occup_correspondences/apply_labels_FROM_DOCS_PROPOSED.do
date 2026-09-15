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
* dataset: IND_1999_EUS_V01_M\Data\Stata\India_occup_correspondences.dta
* written: 2026-09-15T15:30:27.884438+00:00

version 16.0
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\India_occup_correspondences.dta", clear

* nco_68  <- proposed from the survey documents; evidence: NSS-55 Round-schedule-10.pdf: “col. (6): occupation: 3-digit code as in NCO-1968.”
label variable nco_68 "Occupation code (3-digit), NCO-1968"

* When you are satisfied, save the dataset yourself:
* save "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\India_occup_correspondences.dta", replace
