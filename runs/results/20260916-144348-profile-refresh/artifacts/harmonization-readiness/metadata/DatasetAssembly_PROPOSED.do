* DatasetAssembly_PROPOSED.do
* Written by the dataset-relationships check. A PROPOSAL: read it,
* disagree with it, run it only when you agree. The save at the end
* is commented out on purpose. Nothing has been written anywhere.
*
* Verdicts this assembly rests on:
*   Block52-sch10-Persons-subsidiary-activity-Records.dta: SUPERSEDED. Block52-sch10-and-10dot1-Records-combined.dta holds the same people (92% of the smaller file's variables are in it) with 37 variables to 37 and 26,207 rows to 19,228, and every shared column agrees on the sampled shared ids. Keep the fuller one.
*   India_occup_correspondences.dta: DISMISS. no variable has a GLD shape (no weight, age, sex-like code or stratum) and no id links it to a considered dataset (id-shaped: nco_68). A lookup table or an extract, not a source.

version 16.0
clear all
cd "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata"

* ---- merge set A (11 datasets) ----
* Block4-sch10-and-10dot1-Records-combined.dta needs its key aligned first:
use "Block4-sch10-and-10dot1-Records-combined.dta", clear
rename Key_prsn Key_prsn_slno
destring Key_Hhold, replace
destring Key_prsn, replace
destring Key_prsn_slno, replace
tempfile fixed_A_1
save "`fixed_A_1'"
* Block51-sch10-and-10dot1-Records-combined.dta needs its key aligned first:
use "Block51-sch10-and-10dot1-Records-combined.dta", clear
destring Key_Hhold, replace
tempfile fixed_A_2
save "`fixed_A_2'"
* Block52-sch10-and-10dot1-Records-combined.dta needs its key aligned first:
use "Block52-sch10-and-10dot1-Records-combined.dta", clear
destring Key_Hhold, replace
destring Key_Prsn, replace
tempfile fixed_A_3
save "`fixed_A_3'"
* Block53-sch10-Persons-daily-activity-time-disposition-Records.dta needs its key aligned first:
use "Block53-sch10-Persons-daily-activity-time-disposition-Records.dta", clear
destring Key_Hhold, replace
destring Key_PRSN, replace
destring Key_acty_Slno, replace
tempfile fixed_A_4
save "`fixed_A_4'"
* Block53-sch10-and-10dot1-Records-combined.dta needs its key aligned first:
use "Block53-sch10-and-10dot1-Records-combined.dta", clear
destring Key_prsn_slno, replace
tempfile fixed_A_5
save "`fixed_A_5'"
* Block6-sch10-persons-unemployed-7daysweek-Records.dta needs its key aligned first:
use "Block6-sch10-persons-unemployed-7daysweek-Records.dta", clear
rename Key_Prsn_slno Key_prsn
destring Key_Prsn_slno, replace
destring Key_prsn, replace
tempfile fixed_A_6
save "`fixed_A_6'"
* Block71-sch10-Persons-availability-for-work-Records.dta needs its key aligned first:
use "Block71-sch10-Persons-availability-for-work-Records.dta", clear
rename Key_prsn_slno Key_prsn
destring Key_prsn, replace
tempfile fixed_A_7
save "`fixed_A_7'"
* Block72-sch10-Persons-change-of-work-Records.dta needs its key aligned first:
use "Block72-sch10-Persons-change-of-work-Records.dta", clear
rename Key_Prsn_slno Key_prsn
destring Key_Prsn_slno, replace
destring Key_prsn, replace
tempfile fixed_A_8
save "`fixed_A_8'"
* Block8-sch10-Females-domestic-duties-Records.dta needs its key aligned first:
use "Block8-sch10-Females-domestic-duties-Records.dta", clear
rename Key_Prsn_slno Key_prsn
destring Key_Prsn_slno, replace
destring Key_prsn, replace
tempfile fixed_A_9
save "`fixed_A_9'"
use "`fixed_A_5'", clear
merge 1:1 Key_acty_Slno using "`fixed_A_4'", generate(_mrg1)
* tab _mrg1 lists the orphans; drop _mrg1 when reviewed.
* key proposed by the interpretation step, confirmed by measurement
merge m:1 Key_prsn_slno using "`fixed_A_1'", generate(_mrg2)
* tab _mrg2 lists the orphans; drop _mrg2 when reviewed.
merge m:1 Key_prsn using "`fixed_A_2'", generate(_mrg3)
* tab _mrg3 lists the orphans; drop _mrg3 when reviewed.
merge m:1 Key_prsn_slno using "`fixed_A_7'", generate(_mrg4)
* tab _mrg4 lists the orphans; drop _mrg4 when reviewed.
merge m:1 Key_Prsn_slno using "`fixed_A_8'", assert(match) nogenerate
merge m:1 Key_Prsn_slno using "`fixed_A_9'", generate(_mrg6)
* tab _mrg6 lists the orphans; drop _mrg6 when reviewed.
* the master must be unique on Key_prsn at this point; it is, by the measured keys above.
* key proposed by the interpretation step, confirmed by measurement
merge 1:m Key_prsn using "`fixed_A_6'", generate(_mrg7)
* tab _mrg7 lists the orphans; drop _mrg7 when reviewed.
* Block31-sch10-Indebtedness-rural-labour-households-Records.dta links on Key_Hhold, but neither the assembled frame nor the file is unique on it (m:m): no merge is proposed. See the issues.
merge m:1 Key_hhold using "Block3-sch10--Household-Characteristics-records.dta", generate(_mrg8)
* tab _mrg8 lists the orphans; drop _mrg8 when reviewed.
* Block52-sch10-and-10dot1-Records-combined.dta links on Key_Prsn, but neither the assembled frame nor the file is unique on it (m:m): no merge is proposed. See the issues.
tempfile assembled_A
save "`assembled_A'"

* ---- merge set B (2 datasets) ----
* Block51-sch10-Persons-usual-principal-activity-Records.dta needs its key aligned first:
use "Block51-sch10-Persons-usual-principal-activity-Records.dta", clear
destring Key_prsn, replace
tempfile fixed_B_1
save "`fixed_B_1'"
use "`fixed_B_1'", clear
* the master must be unique on Key_prsn at this point; it is, by the measured keys above.
merge 1:m Key_prsn using "Block4-sch10-persons-demographic-migration-records.dta", assert(match) nogenerate
tempfile assembled_B
save "`assembled_B'"

* ---- settle these BEFORE running ----
*   Block3-sch10--Household-Characteristics-records.dta and Block4-sch10-and-10dot1-Records-combined.dta match on Key_Hhold for 99.8% of ids; about 193 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Key_Hhold is text in one of Block3-sch10--Household-Characteristics-records.dta / Block4-sch10-and-10dot1-Records-combined.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Block3-sch10--Household-Characteristics-records.dta and Block51-sch10-and-10dot1-Records-combined.dta match on Key_Hhold for 99.8% of ids; about 193 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Key_Hhold is text in one of Block3-sch10--Household-Characteristics-records.dta / Block51-sch10-and-10dot1-Records-combined.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Block3-sch10--Household-Characteristics-records.dta and Block52-sch10-and-10dot1-Records-combined.dta match on Key_Hhold for 73.1% of ids; about 4983 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Key_Hhold is text in one of Block3-sch10--Household-Characteristics-records.dta / Block52-sch10-and-10dot1-Records-combined.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Block3-sch10--Household-Characteristics-records.dta and Block53-sch10-Persons-daily-activity-time-disposition-Records.dta match on Key_Hhold for 99.8% of ids; about 193 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Key_Hhold is text in one of Block3-sch10--Household-Characteristics-records.dta / Block53-sch10-Persons-daily-activity-time-disposition-Records.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Key_Hhold is text in one of Block31-sch10-Indebtedness-rural-labour-households-Records.dta / Block4-sch10-and-10dot1-Records-combined.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Key_Hhold is text in one of Block31-sch10-Indebtedness-rural-labour-households-Records.dta / Block51-sch10-and-10dot1-Records-combined.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Key_Hhold is text in one of Block31-sch10-Indebtedness-rural-labour-households-Records.dta / Block53-sch10-Persons-daily-activity-time-disposition-Records.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Block4-sch10-and-10dot1-Records-combined.dta and Block51-sch10-and-10dot1-Records-combined.dta match on Key_prsn for 99.9% of ids; about 1147 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block4-sch10-and-10dot1-Records-combined.dta and Block52-sch10-and-10dot1-Records-combined.dta match on Key_Prsn for 99.8% of ids; about 53 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Key_Prsn is text in one of Block4-sch10-and-10dot1-Records-combined.dta / Block52-sch10-and-10dot1-Records-combined.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Block4-sch10-and-10dot1-Records-combined.dta and Block53-sch10-Persons-daily-activity-time-disposition-Records.dta match on Key_PRSN for 99.8% of ids; about 1134 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Key_PRSN is text in one of Block4-sch10-and-10dot1-Records-combined.dta / Block53-sch10-Persons-daily-activity-time-disposition-Records.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Key_prsn is text in one of Block4-sch10-persons-demographic-migration-records.dta / Block51-sch10-Persons-usual-principal-activity-Records.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Key_Prsn is text in one of Block51-sch10-and-10dot1-Records-combined.dta / Block52-sch10-and-10dot1-Records-combined.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Key_PRSN is text in one of Block51-sch10-and-10dot1-Records-combined.dta / Block53-sch10-Persons-daily-activity-time-disposition-Records.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Block52-sch10-and-10dot1-Records-combined.dta and Block53-sch10-Persons-daily-activity-time-disposition-Records.dta match on Key_PRSN for 73.5% of ids; about 6364 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Key_PRSN is text in one of Block52-sch10-and-10dot1-Records-combined.dta / Block53-sch10-Persons-daily-activity-time-disposition-Records.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Key_acty_Slno is text in one of Block53-sch10-and-10dot1-Records-combined.dta / Block53-sch10-Persons-daily-activity-time-disposition-Records.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Block53-sch10-and-10dot1-Records-combined.dta and Block6-sch10-persons-unemployed-7daysweek-Records.dta match on Key_Prsn_slno for 99.7% of ids; about 29 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Key_Prsn_slno is text in one of Block53-sch10-and-10dot1-Records-combined.dta / Block6-sch10-persons-unemployed-7daysweek-Records.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Block53-sch10-and-10dot1-Records-combined.dta and Block71-sch10-Persons-availability-for-work-Records.dta match on Key_prsn_slno for 99.8% of ids; about 364 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block53-sch10-and-10dot1-Records-combined.dta and Block72-sch10-Persons-change-of-work-Records.dta match on Key_Prsn_slno for 99.8% of ids; about 364 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Key_Prsn_slno is text in one of Block53-sch10-and-10dot1-Records-combined.dta / Block72-sch10-Persons-change-of-work-Records.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Block53-sch10-and-10dot1-Records-combined.dta and Block8-sch10-Females-domestic-duties-Records.dta match on Key_Prsn_slno for 99.8% of ids; about 578 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Key_Prsn_slno is text in one of Block53-sch10-and-10dot1-Records-combined.dta / Block8-sch10-Females-domestic-duties-Records.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Key_Prsn_slno is text in one of Block71-sch10-Persons-availability-for-work-Records.dta / Block72-sch10-Persons-change-of-work-Records.dta and numeric in the other; the ids match once aligned, and the proposed do-file destrings the text side before the merge.
*   Block53-sch10-and-10dot1-Records-combined.dta and Block4-sch10-and-10dot1-Records-combined.dta match on Key_prsn_slno for 99.9% of ids; about 1147 id(s) on the smaller side match nothing. Merge and list the orphans.
*   the 1-column key Key_prsn_slno joins Block53-sch10-and-10dot1-Records-combined.dta and Block4-sch10-and-10dot1-Records-combined.dta, with text components aligned first: Block4-sch10-and-10dot1-Records-combined.dta destrings Key_prsn_slno; Block53-sch10-and-10dot1-Records-combined.dta destrings Key_prsn_slno.
*   Block6-sch10-persons-unemployed-7daysweek-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta match on Key_prsn for 99.7% of ids; about 29 id(s) on the smaller side match nothing. Merge and list the orphans.
*   the 1-column key Key_prsn joins Block6-sch10-persons-unemployed-7daysweek-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta, with text components aligned first: Block4-sch10-and-10dot1-Records-combined.dta destrings Key_prsn; Block6-sch10-persons-unemployed-7daysweek-Records.dta destrings Key_prsn.
*   Block71-sch10-Persons-availability-for-work-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta match on Key_prsn for 99.8% of ids; about 364 id(s) on the smaller side match nothing. Merge and list the orphans.
*   the 1-column key Key_prsn joins Block71-sch10-Persons-availability-for-work-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta, with text components aligned first: Block4-sch10-and-10dot1-Records-combined.dta destrings Key_prsn; Block71-sch10-Persons-availability-for-work-Records.dta destrings Key_prsn.
*   Block72-sch10-Persons-change-of-work-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta match on Key_prsn for 99.8% of ids; about 364 id(s) on the smaller side match nothing. Merge and list the orphans.
*   the 1-column key Key_prsn joins Block72-sch10-Persons-change-of-work-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta, with text components aligned first: Block4-sch10-and-10dot1-Records-combined.dta destrings Key_prsn; Block72-sch10-Persons-change-of-work-Records.dta destrings Key_prsn.
*   Block8-sch10-Females-domestic-duties-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta match on Key_prsn for 99.8% of ids; about 578 id(s) on the smaller side match nothing. Merge and list the orphans.
*   the 1-column key Key_prsn joins Block8-sch10-Females-domestic-duties-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta, with text components aligned first: Block4-sch10-and-10dot1-Records-combined.dta destrings Key_prsn; Block8-sch10-Females-domestic-duties-Records.dta destrings Key_prsn.
*   Block3-sch10--Household-Characteristics-records.dta and Block4-sch10-persons-demographic-migration-records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_hhold, Nss, Region, Sub_round, Sub_sample
*   Block3-sch10--Household-Characteristics-records.dta and Block51-sch10-Persons-usual-principal-activity-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_hhold, Nss, Region, Sub_round, Sub_sample
*   Block3-sch10--Household-Characteristics-records.dta and Block6-sch10-persons-unemployed-7daysweek-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Nss, Region, Sub_round, Sub_sample, fsu_no
*   Block3-sch10--Household-Characteristics-records.dta and Block6-sch10-persons-unemployed-7daysweek-Records.dta share fsu_no with 100% of values in common, but neither side is unique on it (an m:m shape): no merge is proposed. A person decides what the pair means.
*   Block31-sch10-Indebtedness-rural-labour-households-Records.dta and Block4-sch10-persons-demographic-migration-records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_hhold, Nss, Region, Sub_sample, sub_round
*   Block31-sch10-Indebtedness-rural-labour-households-Records.dta and Block51-sch10-Persons-usual-principal-activity-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_hhold, Nss, Region, Sub_sample, sub_round
*   Block31-sch10-Indebtedness-rural-labour-households-Records.dta and Block52-sch10-and-10dot1-Records-combined.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_hhold, Nss, Region, Sub_sample, fsu_no, sub_round
*   Block31-sch10-Indebtedness-rural-labour-households-Records.dta and Block52-sch10-and-10dot1-Records-combined.dta share fsu_no with 56% of values in common, but neither side is unique on it (an m:m shape): no merge is proposed. A person decides what the pair means.
*   Block31-sch10-Indebtedness-rural-labour-households-Records.dta and Block6-sch10-persons-unemployed-7daysweek-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Nss, Region, Sub_sample, fsu_no, sub_round
*   Block4-sch10-and-10dot1-Records-combined.dta and Block4-sch10-persons-demographic-migration-records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: B4_q3, B4_q7, Key_Hhold, Key_prsn, Nss, Sub_sample
*   Block4-sch10-and-10dot1-Records-combined.dta and Block51-sch10-Persons-usual-principal-activity-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_Hhold, Key_prsn, Nss, Region, Sub_sample, sub_round
*   Block4-sch10-persons-demographic-migration-records.dta and Block51-sch10-and-10dot1-Records-combined.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Nss, Region, Sub_sample, key_Hhold, key_prsn, sub_round
*   Block4-sch10-persons-demographic-migration-records.dta and Block52-sch10-and-10dot1-Records-combined.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Nss, Region, Sub_sample, key_Hhold, key_prsn, sub_round
*   Block4-sch10-persons-demographic-migration-records.dta and Block53-sch10-Persons-daily-activity-time-disposition-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Nss, Region, Sub_sample, key_Hhold, key_prsn, sub_round
*   Block51-sch10-and-10dot1-Records-combined.dta and Block51-sch10-Persons-usual-principal-activity-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: B51_q3, Key_Hhold, Key_prsn, Nss, Region, Sub_sample
*   Block51-sch10-Persons-usual-principal-activity-Records.dta and Block52-sch10-and-10dot1-Records-combined.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_hhold, Key_prsn, Nss, Region, Sub_sample, sub_round
*   Block51-sch10-Persons-usual-principal-activity-Records.dta and Block53-sch10-Persons-daily-activity-time-disposition-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_hhold, Key_prsn, Nss, Region, Sub_sample, sub_round
*   Block52-sch10-and-10dot1-Records-combined.dta and Block6-sch10-persons-unemployed-7daysweek-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Nss, Region, Sub_sample, fsu_no, sub_round
*   Block6-sch10-persons-unemployed-7daysweek-Records.dta and Block71-sch10-Persons-availability-for-work-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_Hhold_slno, Key_Prsn_slno, Nss, Region, Sub_sample, sub_round
*   Block6-sch10-persons-unemployed-7daysweek-Records.dta and Block71-sch10-Persons-availability-for-work-Records.dta share Key_Hhold_slno with 94% of values in common, but neither side is unique on it (an m:m shape): no merge is proposed. A person decides what the pair means.
*   Block6-sch10-persons-unemployed-7daysweek-Records.dta and Block72-sch10-Persons-change-of-work-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_Hhold_slno, Key_Prsn_slno, Nss, Region, Sub_sample, sub_round
*   Block6-sch10-persons-unemployed-7daysweek-Records.dta and Block72-sch10-Persons-change-of-work-Records.dta share Key_Hhold_slno with 94% of values in common, but neither side is unique on it (an m:m shape): no merge is proposed. A person decides what the pair means.
*   Block6-sch10-persons-unemployed-7daysweek-Records.dta and Block8-sch10-Females-domestic-duties-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_Hhold_slno, Key_Prsn_slno, Nss, Region, Sub_sample, sub_round
*   Block6-sch10-persons-unemployed-7daysweek-Records.dta and Block8-sch10-Females-domestic-duties-Records.dta share Key_Hhold_slno with 98% of values in common, but neither side is unique on it (an m:m shape): no merge is proposed. A person decides what the pair means.
*   Block71-sch10-Persons-availability-for-work-Records.dta and Block8-sch10-Females-domestic-duties-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_hhold_slno, Key_prsn_slno, Nss, Region, Sub_sample, sub_round
*   Block71-sch10-Persons-availability-for-work-Records.dta and Block8-sch10-Females-domestic-duties-Records.dta share Key_hhold_slno with 96% of values in common, but neither side is unique on it (an m:m shape): no merge is proposed. A person decides what the pair means.
*   Block72-sch10-Persons-change-of-work-Records.dta and Block8-sch10-Females-domestic-duties-Records.dta: single columns and pairs of columns were searched and no key links them; a key of three or more columns may exist among: Key_Hhold_slno, Key_Prsn_slno, Nss, Region, Sub_sample, sub_round
*   Block72-sch10-Persons-change-of-work-Records.dta and Block8-sch10-Females-domestic-duties-Records.dta share Key_Hhold_slno with 96% of values in common, but neither side is unique on it (an m:m shape): no merge is proposed. A person decides what the pair means.
*   Block4-sch10-and-10dot1-Records-combined.dta names the key parts differently from Block53-sch10-and-10dot1-Records-combined.dta, and 100% of the values match once aligned. Rename Key_prsn to Key_prsn_slno before the merge; the proposed do-file does this in a tempfile copy.
*   Block6-sch10-persons-unemployed-7daysweek-Records.dta names the key parts differently from Block4-sch10-and-10dot1-Records-combined.dta, and 100% of the values match once aligned. Rename Key_Prsn_slno to Key_prsn before the merge; the proposed do-file does this in a tempfile copy.
*   Block71-sch10-Persons-availability-for-work-Records.dta names the key parts differently from Block4-sch10-and-10dot1-Records-combined.dta, and 100% of the values match once aligned. Rename Key_prsn_slno to Key_prsn before the merge; the proposed do-file does this in a tempfile copy.
*   Block72-sch10-Persons-change-of-work-Records.dta names the key parts differently from Block4-sch10-and-10dot1-Records-combined.dta, and 100% of the values match once aligned. Rename Key_Prsn_slno to Key_prsn before the merge; the proposed do-file does this in a tempfile copy.
*   Block8-sch10-Females-domestic-duties-Records.dta names the key parts differently from Block4-sch10-and-10dot1-Records-combined.dta, and 100% of the values match once aligned. Rename Key_Prsn_slno to Key_prsn before the merge; the proposed do-file does this in a tempfile copy.

* When you agree with all of the above:
* save "assembled_survey.dta", replace
