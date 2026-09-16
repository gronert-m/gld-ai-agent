* DatasetAssembly_VERIFY.do
* The verification twin of DatasetAssembly_PROPOSED.do,
* emitted from the same analysis. It measures instead of
* trusting: every merge keeps its result in a _vrfyN
* variable and never asserts, and a sentinel line after
* every merge and append reports the counts for the
* verification pass to parse. The save at the end is
* commented out on purpose. Nothing is written into the
* survey.
*
* Verdicts this assembly rests on:
*   Block52-sch10-Persons-subsidiary-activity-Records.dta: SUPERSEDED. Block52-sch10-and-10dot1-Records-combined.dta holds the same people (92% of the smaller file's variables are in it) with 37 variables to 37 and 26,207 rows to 19,228, and every shared column agrees on the sampled shared ids. Keep the fuller one.
*   India_occup_correspondences.dta: DISMISS. no variable has a GLD shape (no weight, age, sex-like code or stratum) and no id links it to a considered dataset (id-shaped: nco_68). A lookup table or an extract, not a source.

version 16.0
clear all

* ---- merge set A (11 datasets) ----
* Block3-sch10--Household-Characteristics-records.dta needs its key aligned first:
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block3-sch10--Household-Characteristics-records.dta", clear
rename Key_hhold Key_Hhold
tempfile fixed_A_1
save "`fixed_A_1'"
* Block31-sch10-Indebtedness-rural-labour-households-Records.dta needs its key aligned first:
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block31-sch10-Indebtedness-rural-labour-households-Records.dta", clear
rename Key_hhold Key_Hhold
tempfile fixed_A_2
save "`fixed_A_2'"
* Block4-sch10-and-10dot1-Records-combined.dta needs its key aligned first:
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block4-sch10-and-10dot1-Records-combined.dta", clear
rename Key_prsn Key_prsn_slno
destring Key_prsn_slno, replace
tempfile fixed_A_3
save "`fixed_A_3'"
* Block51-sch10-and-10dot1-Records-combined.dta needs its key aligned first:
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block51-sch10-and-10dot1-Records-combined.dta", clear
rename Key_prsn Key_prsn_slno
destring Key_prsn_slno, replace
tempfile fixed_A_4
save "`fixed_A_4'"
* Block52-sch10-and-10dot1-Records-combined.dta needs its key aligned first:
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block52-sch10-and-10dot1-Records-combined.dta", clear
rename Key_Prsn Key_prsn_slno
destring Key_prsn_slno, replace
tempfile fixed_A_5
save "`fixed_A_5'"
* Block53-sch10-Persons-daily-activity-time-disposition-Records.dta needs its key aligned first:
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block53-sch10-Persons-daily-activity-time-disposition-Records.dta", clear
rename Key_PRSN Key_prsn_slno
rename Key_acty_Slno Key_acty_slno
destring Key_prsn_slno, replace
tempfile fixed_A_6
save "`fixed_A_6'"
* Block53-sch10-and-10dot1-Records-combined.dta needs its key aligned first:
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block53-sch10-and-10dot1-Records-combined.dta", clear
destring Key_prsn_slno, replace
tempfile fixed_A_7
save "`fixed_A_7'"
* Block6-sch10-persons-unemployed-7daysweek-Records.dta needs its key aligned first:
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block6-sch10-persons-unemployed-7daysweek-Records.dta", clear
rename Key_Prsn_slno Key_prsn_slno
destring Key_prsn_slno, replace
tempfile fixed_A_8
save "`fixed_A_8'"
* Block71-sch10-Persons-availability-for-work-Records.dta needs its key aligned first:
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block71-sch10-Persons-availability-for-work-Records.dta", clear
destring Key_prsn_slno, replace
tempfile fixed_A_9
save "`fixed_A_9'"
* Block72-sch10-Persons-change-of-work-Records.dta needs its key aligned first:
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block72-sch10-Persons-change-of-work-Records.dta", clear
rename Key_Prsn_slno Key_prsn_slno
destring Key_prsn_slno, replace
tempfile fixed_A_10
save "`fixed_A_10'"
* Block8-sch10-Females-domestic-duties-Records.dta needs its key aligned first:
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block8-sch10-Females-domestic-duties-Records.dta", clear
rename Key_Prsn_slno Key_prsn_slno
destring Key_prsn_slno, replace
tempfile fixed_A_11
save "`fixed_A_11'"
use "`fixed_A_7'", clear
merge 1:1 Key_acty_slno using "`fixed_A_6'", generate(_vrfy1)
quietly count if _vrfy1 == 3
local vrfy_matched = r(N)
quietly count if _vrfy1 == 1
local vrfy_master = r(N)
quietly count if _vrfy1 == 2
local vrfy_using = r(N)
display "VERIFY set=A step=1 matched=`vrfy_matched' master=`vrfy_master' using=`vrfy_using'"
* key proposed by the interpretation step, confirmed by measurement
merge m:1 Key_prsn_slno using "`fixed_A_3'", generate(_vrfy2)
quietly count if _vrfy2 == 3
local vrfy_matched = r(N)
quietly count if _vrfy2 == 1
local vrfy_master = r(N)
quietly count if _vrfy2 == 2
local vrfy_using = r(N)
display "VERIFY set=A step=2 matched=`vrfy_matched' master=`vrfy_master' using=`vrfy_using'"
merge m:1 Key_prsn_slno using "`fixed_A_4'", generate(_vrfy3)
quietly count if _vrfy3 == 3
local vrfy_matched = r(N)
quietly count if _vrfy3 == 1
local vrfy_master = r(N)
quietly count if _vrfy3 == 2
local vrfy_using = r(N)
display "VERIFY set=A step=3 matched=`vrfy_matched' master=`vrfy_master' using=`vrfy_using'"
merge m:1 Key_prsn_slno using "`fixed_A_9'", generate(_vrfy4)
quietly count if _vrfy4 == 3
local vrfy_matched = r(N)
quietly count if _vrfy4 == 1
local vrfy_master = r(N)
quietly count if _vrfy4 == 2
local vrfy_using = r(N)
display "VERIFY set=A step=4 matched=`vrfy_matched' master=`vrfy_master' using=`vrfy_using'"
merge m:1 Key_prsn_slno using "`fixed_A_10'", generate(_vrfy5)
quietly count if _vrfy5 == 3
local vrfy_matched = r(N)
quietly count if _vrfy5 == 1
local vrfy_master = r(N)
quietly count if _vrfy5 == 2
local vrfy_using = r(N)
display "VERIFY set=A step=5 matched=`vrfy_matched' master=`vrfy_master' using=`vrfy_using'"
merge m:1 Key_prsn_slno using "`fixed_A_11'", generate(_vrfy6)
quietly count if _vrfy6 == 3
local vrfy_matched = r(N)
quietly count if _vrfy6 == 1
local vrfy_master = r(N)
quietly count if _vrfy6 == 2
local vrfy_using = r(N)
display "VERIFY set=A step=6 matched=`vrfy_matched' master=`vrfy_master' using=`vrfy_using'"
merge m:1 Key_Hhold using "`fixed_A_2'", generate(_vrfy7)
quietly count if _vrfy7 == 3
local vrfy_matched = r(N)
quietly count if _vrfy7 == 1
local vrfy_master = r(N)
quietly count if _vrfy7 == 2
local vrfy_using = r(N)
display "VERIFY set=A step=7 matched=`vrfy_matched' master=`vrfy_master' using=`vrfy_using'"
merge m:1 Key_Hhold using "`fixed_A_1'", generate(_vrfy8)
quietly count if _vrfy8 == 3
local vrfy_matched = r(N)
quietly count if _vrfy8 == 1
local vrfy_master = r(N)
quietly count if _vrfy8 == 2
local vrfy_using = r(N)
display "VERIFY set=A step=8 matched=`vrfy_matched' master=`vrfy_master' using=`vrfy_using'"
* Assembly set A: Block52-sch10-and-10dot1-Records-combined.dta: current-frame uniqueness is not established on a measured joining key (m:m or lost after an outer merge); not merged; review the grain.
* Assembly set A: Block6-sch10-persons-unemployed-7daysweek-Records.dta: current-frame uniqueness is not established on a measured joining key (m:m or lost after an outer merge); not merged; review the grain.
tempfile assembled_A
save "`assembled_A'"

* ---- merge set B (2 datasets) ----
* Block4-sch10-persons-demographic-migration-records.dta needs its key aligned first:
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block4-sch10-persons-demographic-migration-records.dta", clear
rename key_prsn Key_prsn
tempfile fixed_B_1
save "`fixed_B_1'"
use "C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Stata\Block51-sch10-Persons-usual-principal-activity-Records.dta", clear
merge 1:1 Key_prsn using "`fixed_B_1'", generate(_vrfy1)
quietly count if _vrfy1 == 3
local vrfy_matched = r(N)
quietly count if _vrfy1 == 1
local vrfy_master = r(N)
quietly count if _vrfy1 == 2
local vrfy_using = r(N)
display "VERIFY set=B step=1 matched=`vrfy_matched' master=`vrfy_master' using=`vrfy_using'"
tempfile assembled_B
save "`assembled_B'"

* ---- settle these BEFORE running ----
*   Block3-sch10--Household-Characteristics-records.dta and Block4-sch10-and-10dot1-Records-combined.dta match on Key_Hhold for 99.8% of ids; about 193 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block3-sch10--Household-Characteristics-records.dta and Block51-sch10-and-10dot1-Records-combined.dta match on Key_Hhold for 99.8% of ids; about 193 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block3-sch10--Household-Characteristics-records.dta and Block52-sch10-and-10dot1-Records-combined.dta match on Key_Hhold for 73.1% of ids; about 4983 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block3-sch10--Household-Characteristics-records.dta and Block53-sch10-Persons-daily-activity-time-disposition-Records.dta match on Key_Hhold for 99.8% of ids; about 193 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block4-sch10-and-10dot1-Records-combined.dta and Block51-sch10-and-10dot1-Records-combined.dta match on Key_prsn for 99.9% of ids; about 1147 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block4-sch10-and-10dot1-Records-combined.dta and Block52-sch10-and-10dot1-Records-combined.dta match on Key_Prsn for 99.8% of ids; about 53 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block4-sch10-and-10dot1-Records-combined.dta and Block53-sch10-Persons-daily-activity-time-disposition-Records.dta match on Key_PRSN for 99.8% of ids; about 1134 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block52-sch10-and-10dot1-Records-combined.dta and Block53-sch10-Persons-daily-activity-time-disposition-Records.dta match on Key_PRSN for 73.5% of ids; about 6364 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block53-sch10-and-10dot1-Records-combined.dta and Block6-sch10-persons-unemployed-7daysweek-Records.dta match on Key_Prsn_slno for 99.7% of ids; about 29 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block53-sch10-and-10dot1-Records-combined.dta and Block71-sch10-Persons-availability-for-work-Records.dta match on Key_prsn_slno for 99.8% of ids; about 364 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block53-sch10-and-10dot1-Records-combined.dta and Block72-sch10-Persons-change-of-work-Records.dta match on Key_Prsn_slno for 99.8% of ids; about 364 id(s) on the smaller side match nothing. Merge and list the orphans.
*   Block53-sch10-and-10dot1-Records-combined.dta and Block8-sch10-Females-domestic-duties-Records.dta match on Key_Prsn_slno for 99.8% of ids; about 578 id(s) on the smaller side match nothing. Merge and list the orphans.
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
*   Block3-sch10--Household-Characteristics-records.dta names its id Key_hhold where Block4-sch10-and-10dot1-Records-combined.dta says Key_Hhold, and 100% of the values match. Rename Key_hhold to Key_Hhold before the merge.
*   Block3-sch10--Household-Characteristics-records.dta names its id Key_hhold where Block51-sch10-and-10dot1-Records-combined.dta says Key_Hhold, and 100% of the values match. Rename Key_hhold to Key_Hhold before the merge.
*   Block3-sch10--Household-Characteristics-records.dta names its id Key_hhold where Block52-sch10-and-10dot1-Records-combined.dta says Key_Hhold, and 73% of the values match. Rename Key_hhold to Key_Hhold before the merge.
*   Block3-sch10--Household-Characteristics-records.dta names its id Key_hhold where Block53-sch10-Persons-daily-activity-time-disposition-Records.dta says Key_Hhold, and 100% of the values match. Rename Key_hhold to Key_Hhold before the merge.
*   Block31-sch10-Indebtedness-rural-labour-households-Records.dta names its id Key_hhold where Block4-sch10-and-10dot1-Records-combined.dta says Key_Hhold, and 100% of the values match. Rename Key_hhold to Key_Hhold before the merge.
*   Block31-sch10-Indebtedness-rural-labour-households-Records.dta names its id Key_hhold where Block51-sch10-and-10dot1-Records-combined.dta says Key_Hhold, and 100% of the values match. Rename Key_hhold to Key_Hhold before the merge.
*   Block31-sch10-Indebtedness-rural-labour-households-Records.dta names its id Key_hhold where Block53-sch10-Persons-daily-activity-time-disposition-Records.dta says Key_Hhold, and 100% of the values match. Rename Key_hhold to Key_Hhold before the merge.
*   Block4-sch10-and-10dot1-Records-combined.dta names its id Key_prsn where Block52-sch10-and-10dot1-Records-combined.dta says Key_Prsn, and 100% of the values match. Rename Key_prsn to Key_Prsn before the merge.
*   Block4-sch10-and-10dot1-Records-combined.dta names its id Key_prsn where Block53-sch10-Persons-daily-activity-time-disposition-Records.dta says Key_PRSN, and 100% of the values match. Rename Key_prsn to Key_PRSN before the merge.
*   Block4-sch10-persons-demographic-migration-records.dta names its id key_prsn where Block51-sch10-Persons-usual-principal-activity-Records.dta says Key_prsn, and 100% of the values match. Rename key_prsn to Key_prsn before the merge.
*   Block51-sch10-and-10dot1-Records-combined.dta names its id Key_prsn where Block52-sch10-and-10dot1-Records-combined.dta says Key_Prsn, and 100% of the values match. Rename Key_prsn to Key_Prsn before the merge.
*   Block51-sch10-and-10dot1-Records-combined.dta names its id Key_prsn where Block53-sch10-Persons-daily-activity-time-disposition-Records.dta says Key_PRSN, and 100% of the values match. Rename Key_prsn to Key_PRSN before the merge.
*   Block52-sch10-and-10dot1-Records-combined.dta names its id Key_Prsn where Block53-sch10-Persons-daily-activity-time-disposition-Records.dta says Key_PRSN, and 74% of the values match. Rename Key_Prsn to Key_PRSN before the merge.
*   Block53-sch10-and-10dot1-Records-combined.dta names its id Key_acty_slno where Block53-sch10-Persons-daily-activity-time-disposition-Records.dta says Key_acty_Slno, and 100% of the values match. Rename Key_acty_slno to Key_acty_Slno before the merge.
*   Block53-sch10-and-10dot1-Records-combined.dta names its id Key_prsn_slno where Block6-sch10-persons-unemployed-7daysweek-Records.dta says Key_Prsn_slno, and 100% of the values match. Rename Key_prsn_slno to Key_Prsn_slno before the merge.
*   Block53-sch10-and-10dot1-Records-combined.dta names its id Key_prsn_slno where Block72-sch10-Persons-change-of-work-Records.dta says Key_Prsn_slno, and 100% of the values match. Rename Key_prsn_slno to Key_Prsn_slno before the merge.
*   Block53-sch10-and-10dot1-Records-combined.dta names its id Key_prsn_slno where Block8-sch10-Females-domestic-duties-Records.dta says Key_Prsn_slno, and 100% of the values match. Rename Key_prsn_slno to Key_Prsn_slno before the merge.
*   Block71-sch10-Persons-availability-for-work-Records.dta names its id Key_prsn_slno where Block72-sch10-Persons-change-of-work-Records.dta says Key_Prsn_slno, and 100% of the values match. Rename Key_prsn_slno to Key_Prsn_slno before the merge.
*   Block4-sch10-and-10dot1-Records-combined.dta names the key parts differently from Block53-sch10-and-10dot1-Records-combined.dta, and 100% of the values match once aligned. Rename Key_prsn to Key_prsn_slno before the merge; the proposed do-file does this in a tempfile copy.
*   Block6-sch10-persons-unemployed-7daysweek-Records.dta names the key parts differently from Block4-sch10-and-10dot1-Records-combined.dta, and 100% of the values match once aligned. Rename Key_Prsn_slno to Key_prsn before the merge; the proposed do-file does this in a tempfile copy.
*   Block71-sch10-Persons-availability-for-work-Records.dta names the key parts differently from Block4-sch10-and-10dot1-Records-combined.dta, and 100% of the values match once aligned. Rename Key_prsn_slno to Key_prsn before the merge; the proposed do-file does this in a tempfile copy.
*   Block72-sch10-Persons-change-of-work-Records.dta names the key parts differently from Block4-sch10-and-10dot1-Records-combined.dta, and 100% of the values match once aligned. Rename Key_Prsn_slno to Key_prsn before the merge; the proposed do-file does this in a tempfile copy.
*   Block8-sch10-Females-domestic-duties-Records.dta names the key parts differently from Block4-sch10-and-10dot1-Records-combined.dta, and 100% of the values match once aligned. Rename Key_Prsn_slno to Key_prsn before the merge; the proposed do-file does this in a tempfile copy.
*   Assembly set A: Block52-sch10-and-10dot1-Records-combined.dta: current-frame uniqueness is not established on a measured joining key (m:m or lost after an outer merge); not merged; review the grain.
*   Assembly set A: Block6-sch10-persons-unemployed-7daysweek-Records.dta: current-frame uniqueness is not established on a measured joining key (m:m or lost after an outer merge); not merged; review the grain.

* When you agree with all of the above:
* save "assembled_survey.dta", replace
