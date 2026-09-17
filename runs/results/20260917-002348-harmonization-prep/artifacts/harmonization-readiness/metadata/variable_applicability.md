# Variable applicability

A model mapped the open GLD concepts onto each dataset's labelled variables, first match accepted. Every line here is a proposal for a person to review. "Not used" is a review verdict, never a delete instruction.

- Survey: `IND_1999_EUS`
- Status: `applicability_ready`
- Concepts: 150 scanned (10 closed, 32 provisional, 108 open), 26 derived, not scanned
- Model calls: 15, answered from cache: 0

## Membership

The assembly kept these datasets. A sure acceptance outside them was reopened, not written as accepted.

- Kept: `Block3-sch10--Household-Characteristics-records.dta`, `Block31-sch10-Indebtedness-rural-labour-households-Records.dta`, `Block4-sch10-and-10dot1-Records-combined.dta`, `Block51-sch10-and-10dot1-Records-combined.dta`, `Block52-sch10-and-10dot1-Records-combined.dta`, `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta`, `Block53-sch10-and-10dot1-Records-combined.dta`, `Block6-sch10-persons-unemployed-7daysweek-Records.dta`, `Block71-sch10-Persons-availability-for-work-Records.dta`, `Block72-sch10-Persons-change-of-work-Records.dta`, `Block8-sch10-Females-domestic-duties-Records.dta`, `Block4-sch10-persons-demographic-migration-records.dta`, `Block51-sch10-Persons-usual-principal-activity-Records.dta`
- Set aside: `Block52-sch10-Persons-subsidiary-activity-Records.dta`, `India_occup_correspondences.dta`

## Scan order

The order is variable count, then bytes, then name.

| # | Dataset | Variables | Bytes | Outcome |
|---|---|---|---|---|
| 1 | `Block8-sch10-Females-domestic-duties-Records.dta` | 45 | 28915206 | answered |
| 2 | `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` | 43 | 900039 | answered |
| 3 | `Block51-sch10-and-10dot1-Records-combined.dta` | 39 | 84364567 | answered |
| 4 | `Block51-sch10-Persons-usual-principal-activity-Records.dta` | 39 | 59078348 | answered |
| 5 | `Block4-sch10-and-10dot1-Records-combined.dta` | 38 | 81907372 | answered |
| 6 | `Block4-sch10-persons-demographic-migration-records.dta` | 38 | 57288128 | answered |
| 7 | `Block52-sch10-and-10dot1-Records-combined.dta` | 37 | 3046122 | answered |
| 8 | `Block52-sch10-Persons-subsidiary-activity-Records.dta` | 37 | 2236558 | answered |
| 9 | `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta` | 36 | 93930836 | answered |
| 10 | `Block72-sch10-Persons-change-of-work-Records.dta` | 36 | 22102742 | answered |
| 11 | `Block53-sch10-and-10dot1-Records-combined.dta` | 34 | 123890645 | answered |
| 12 | `Block71-sch10-Persons-availability-for-work-Records.dta` | 33 | 20507642 | answered |
| 13 | `Block3-sch10--Household-Characteristics-records.dta` | 31 | 11460048 | answered |
| 14 | `Block6-sch10-persons-unemployed-7daysweek-Records.dta` | 29 | 865219 | answered |
| 15 | `India_occup_correspondences.dta` | 3 | 7055 | answered |

## Acceptances

| Concept | Dataset | Variable | Certainty | Companions | First-accept guard |
|---|---|---|---|---|---|
| `age` | `Block8-sch10-Females-domestic-duties-Records.dta` | `B8_q2` | sure |  | accepted B8_q2 as first match |
| `male` | `Block4-sch10-and-10dot1-Records-combined.dta` | `B4_q4` | sure |  | accepted B4_q4 as first match |
| `educat_isced` | `Block4-sch10-and-10dot1-Records-combined.dta` | `B4_q7` | unsure |  | accepted B4_q7 as first match; also plausible, not examined: B4_q8 |
| `educat_orig` | `Block4-sch10-and-10dot1-Records-combined.dta` | `B4_q7` | unsure |  | accepted B4_q7 as first match; also plausible, not examined: B4_q8 |
| `school` | `Block4-sch10-and-10dot1-Records-combined.dta` | `B4_q9` | unsure |  | accepted B4_q9 as first match |
| `strata` | `Block8-sch10-Females-domestic-duties-Records.dta` | `Stratum` | sure |  | accepted Stratum as first match; also plausible, not examined: Stg2_stratm |
| `subnatid1` | `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` | `State` | sure |  | accepted State as first match; also plausible, not examined: Region |
| `subnatid2` | `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` | `District` | sure |  | accepted District as first match |
| `subnatid3` | `Block8-sch10-Females-domestic-duties-Records.dta` | `District` | unsure |  | accepted District as first match |
| `subnatidsurvey` | `Block8-sch10-Females-domestic-duties-Records.dta` | `District` | unsure |  | accepted District as first match |
| `firmsize_l_2_year` | `Block52-sch10-Persons-subsidiary-activity-Records.dta` | `B52_q10` | unsure |  | accepted B52_q10 as first match |
| `firmsize_l_year` | `Block51-sch10-and-10dot1-Records-combined.dta` | `B51_q12` | unsure |  | accepted B51_q12 as first match |
| `firmsize_u_2_year` | `Block52-sch10-Persons-subsidiary-activity-Records.dta` | `B52_q10` | unsure |  | accepted B52_q10 as first match |
| `firmsize_u_year` | `Block51-sch10-and-10dot1-Records-combined.dta` | `B51_q12` | unsure |  | accepted B51_q12 as first match |
| `industry_orig` | `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta` | `B53_q21` | unsure |  | accepted B53_q21 as first match |
| `industry_orig_2_year` | `Block52-sch10-Persons-subsidiary-activity-Records.dta` | `B52_q5` | unsure |  | accepted B52_q5 as first match |
| `industry_orig_year` | `Block51-sch10-and-10dot1-Records-combined.dta` | `B51_q5` | unsure |  | accepted B51_q5 as first match |
| `njobs` | `Block51-sch10-and-10dot1-Records-combined.dta` | `B51_q8` | unsure | B51_q3, B51_q7 | accepted B51_q8 as first match |
| `occup_orig` | `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta` | `B53_q22` | unsure |  | accepted B53_q22 as first match |
| `occup_orig_2_year` | `Block52-sch10-Persons-subsidiary-activity-Records.dta` | `B52_q6` | unsure |  | accepted B52_q6 as first match |
| `occup_orig_year` | `Block51-sch10-and-10dot1-Records-combined.dta` | `B51_q6` | unsure |  | accepted B51_q6 as first match |
| `socialsec_year` | `Block72-sch10-Persons-change-of-work-Records.dta` | `B72_q8` | unsure |  | accepted B72_q8 as first match |
| `underemployment_year` | `Block71-sch10-Persons-availability-for-work-Records.dta` | `B71_q10` | unsure |  | accepted B71_q10 as first match; also plausible, not examined: B71_q12 |
| `unempldur_l` | `Block6-sch10-persons-unemployed-7daysweek-Records.dta` | `B6_q4` | unsure |  | accepted B6_q4 as first match |
| `unempldur_l_year` | `Block51-sch10-and-10dot1-Records-combined.dta` | `B51_q20` | unsure |  | accepted B51_q20 as first match |
| `unempldur_u` | `Block6-sch10-persons-unemployed-7daysweek-Records.dta` | `B6_q4` | unsure |  | accepted B6_q4 as first match |
| `unempldur_u_year` | `Block51-sch10-and-10dot1-Records-combined.dta` | `B51_q20` | unsure |  | accepted B51_q20 as first match |
| `union_year` | `Block72-sch10-Persons-change-of-work-Records.dta` | `B72_q6` | unsure |  | accepted B72_q6 as first match |
| `wmonths_year` | `Block71-sch10-Persons-availability-for-work-Records.dta` | `B71_q7` | unsure |  | accepted B71_q7 as first match |
| `migrated_binary` | `Block4-sch10-and-10dot1-Records-combined.dta` | `B4_q11` | unsure |  | accepted B4_q11 as first match; also plausible, not examined: B4_q12, B4_q13 |
| `migrated_from_code` | `Block4-sch10-and-10dot1-Records-combined.dta` | `B4_q17` | sure |  | accepted B4_q17 as first match |
| `migrated_from_urban` | `Block4-sch10-and-10dot1-Records-combined.dta` | `B4_q15` | unsure |  | accepted B4_q15 as first match |
| `migrated_years` | `Block4-sch10-and-10dot1-Records-combined.dta` | `B4_q14` | unsure |  | accepted B4_q14 as first match |
| `hhid` | `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` | `Key_hhold` | sure |  | accepted Key_hhold as first match; also plausible, not examined: Hhold_Slno |
| `pid` | `Block51-sch10-and-10dot1-Records-combined.dta` | `Key_prsn` | sure |  | accepted Key_prsn as first match; also plausible, not examined: B51_q1 |
| `psu` | `Block8-sch10-Females-domestic-duties-Records.dta` | `fsu_no` | sure |  | accepted fsu_no as first match |
| `ssu` | `Block8-sch10-Females-domestic-duties-Records.dta` | `Seg_no` | unsure |  | accepted Seg_no as first match; also plausible, not examined: Hhold_Slno |
| `visit_no` | `Block8-sch10-Females-domestic-duties-Records.dta` | `Visit_no` | sure |  | accepted Visit_no as first match |
| `wave` | `Block8-sch10-Females-domestic-duties-Records.dta` | `Round_sch` | unsure |  | accepted Round_sch as first match; also plausible, not examined: Sub_round |
| `weight` | `Block8-sch10-Females-domestic-duties-Records.dta` | `Wgt` | unsure |  | accepted Wgt as first match; also plausible, not examined: Wgt_SR_comb |
| `weight_q` | `Block52-sch10-Persons-subsidiary-activity-Records.dta` | `Wgt` | unsure |  | accepted Wgt as first match |
| `vocational` | `Block4-sch10-and-10dot1-Records-combined.dta` | `B4_q8` | unsure |  | accepted B4_q8 as first match |

- `educat_isced`: a later unsure acceptance of `B4_q7` in `Block4-sch10-persons-demographic-migration-records.dta` was recorded and did not replace the first
- `educat_orig`: a later unsure acceptance of `B4_q7` in `Block4-sch10-persons-demographic-migration-records.dta` was recorded and did not replace the first
- `school`: a later unsure acceptance of `B4_q9` in `Block4-sch10-persons-demographic-migration-records.dta` was recorded and did not replace the first
- `subnatid1`: a later sure acceptance superseded the provisional `State` in `Block8-sch10-Females-domestic-duties-Records.dta`
- `subnatid2`: a later sure acceptance superseded the provisional `Region` in `Block8-sch10-Females-domestic-duties-Records.dta`
- `subnatid3`: a later unsure acceptance of `District` in `Block51-sch10-and-10dot1-Records-combined.dta` was recorded and did not replace the first
- `subnatid3`: a later unsure acceptance of `District` in `Block51-sch10-Persons-usual-principal-activity-Records.dta` was recorded and did not replace the first
- `subnatid3`: a later unsure acceptance of `District` in `Block4-sch10-and-10dot1-Records-combined.dta` was recorded and did not replace the first
- `subnatidsurvey`: a later unsure acceptance of `District` in `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` was recorded and did not replace the first
- `subnatidsurvey`: a later unsure acceptance of `District` in `Block51-sch10-and-10dot1-Records-combined.dta` was recorded and did not replace the first
- `subnatidsurvey`: a later unsure acceptance of `District` in `Block51-sch10-Persons-usual-principal-activity-Records.dta` was recorded and did not replace the first
- `firmsize_l_year`: a later unsure acceptance of `B51_q12` in `Block51-sch10-Persons-usual-principal-activity-Records.dta` was recorded and did not replace the first
- `firmsize_u_year`: a later unsure acceptance of `B51_q12` in `Block51-sch10-Persons-usual-principal-activity-Records.dta` was recorded and did not replace the first
- `industry_orig`: a later unsure acceptance of `B53_q21` in `Block53-sch10-and-10dot1-Records-combined.dta` was recorded and did not replace the first
- `industry_orig_year`: a later unsure acceptance of `B51_q5` in `Block51-sch10-Persons-usual-principal-activity-Records.dta` was recorded and did not replace the first
- `njobs`: a later unsure acceptance of `B51_q8` in `Block51-sch10-Persons-usual-principal-activity-Records.dta` was recorded and did not replace the first
- `occup_orig`: a later unsure acceptance of `B53_q22` in `Block53-sch10-and-10dot1-Records-combined.dta` was recorded and did not replace the first
- `occup_orig`: a later unsure acceptance of `nco_68` in `India_occup_correspondences.dta` was recorded and did not replace the first
- `occup_orig_year`: a later unsure acceptance of `B51_q6` in `Block51-sch10-Persons-usual-principal-activity-Records.dta` was recorded and did not replace the first
- `unempldur_l_year`: a later unsure acceptance of `B51_q20` in `Block51-sch10-Persons-usual-principal-activity-Records.dta` was recorded and did not replace the first
- `unempldur_u_year`: a later unsure acceptance of `B51_q20` in `Block51-sch10-Persons-usual-principal-activity-Records.dta` was recorded and did not replace the first
- `migrated_binary`: a later unsure acceptance of `B4_q11` in `Block4-sch10-persons-demographic-migration-records.dta` was recorded and did not replace the first
- `migrated_from_urban`: a later unsure acceptance of `B4_q15` in `Block4-sch10-persons-demographic-migration-records.dta` was recorded and did not replace the first
- `migrated_years`: a later unsure acceptance of `B4_q14` in `Block4-sch10-persons-demographic-migration-records.dta` was recorded and did not replace the first
- `hhid`: a later sure acceptance superseded the provisional `Key_Hhold_slno` in `Block8-sch10-Females-domestic-duties-Records.dta`
- `pid`: a later sure acceptance superseded the provisional `Key_Prsn_slno` in `Block8-sch10-Females-domestic-duties-Records.dta`
- `ssu`: a later unsure acceptance of `Hhold_Slno` in `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` was recorded and did not replace the first
- `ssu`: a later unsure acceptance of `seg_no` in `Block4-sch10-and-10dot1-Records-combined.dta` was recorded and did not replace the first
- `ssu`: a later unsure acceptance of `seg_no` in `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta` was recorded and did not replace the first
- `wave`: a later unsure acceptance of `sub_round` in `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` was recorded and did not replace the first
- `wave`: a later unsure acceptance of `Round_sch` in `Block51-sch10-and-10dot1-Records-combined.dta` was recorded and did not replace the first
- `wave`: a later unsure acceptance of `Round_sch` in `Block51-sch10-Persons-usual-principal-activity-Records.dta` was recorded and did not replace the first
- `weight`: a later unsure acceptance of `Wgt` in `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` was recorded and did not replace the first
- `weight`: a later unsure acceptance of `Wgt` in `Block51-sch10-and-10dot1-Records-combined.dta` was recorded and did not replace the first
- `weight`: a later unsure acceptance of `Wgt` in `Block51-sch10-Persons-usual-principal-activity-Records.dta` was recorded and did not replace the first
- `weight_q`: a later unsure acceptance of `Wgt` in `Block6-sch10-persons-unemployed-7daysweek-Records.dta` was recorded and did not replace the first

## Shape refusals

The deterministic check refused these acceptances and kept the concepts open.

- `marital` <- `B4_q6` in `Block4-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `marital` <- `B4_q6` in `Block4-sch10-persons-demographic-migration-records.dta`: is_categorical false against data_type categorical_unordered
- `relationcs` <- `B4_q3` in `Block4-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `relationcs` <- `B4_q3` in `Block4-sch10-persons-demographic-migration-records.dta`: is_categorical false against data_type categorical_unordered
- `educat7` <- `B4_q7` in `Block4-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_ordered
- `educat7` <- `B4_q7` in `Block4-sch10-persons-demographic-migration-records.dta`: is_categorical false against data_type categorical_ordered
- `urban` <- `Sector` in `Block8-sch10-Females-domestic-duties-Records.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block31-sch10-Indebtedness-rural-labour-households-Records.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block51-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block51-sch10-Persons-usual-principal-activity-Records.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block4-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block4-sch10-persons-demographic-migration-records.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block52-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block52-sch10-Persons-subsidiary-activity-Records.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block72-sch10-Persons-change-of-work-Records.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block53-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block71-sch10-Persons-availability-for-work-Records.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block3-sch10--Household-Characteristics-records.dta`: is_categorical false against data_type categorical_unordered
- `urban` <- `Sector` in `Block6-sch10-persons-unemployed-7daysweek-Records.dta`: is_categorical false against data_type categorical_unordered
- `empstat` <- `B53_q20` in `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta`: is_categorical false against data_type categorical_unordered
- `empstat` <- `B53_q20` in `Block53-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `empstat_2_year` <- `B52_q3` in `Block52-sch10-Persons-subsidiary-activity-Records.dta`: is_categorical false against data_type categorical_unordered
- `empstat_2_year` <- `B72_q4` in `Block72-sch10-Persons-change-of-work-Records.dta`: is_categorical false against data_type categorical_unordered
- `empstat_2_year` <- `B71_q4` in `Block71-sch10-Persons-availability-for-work-Records.dta`: is_categorical false against data_type categorical_unordered
- `empstat_year` <- `B51_q3` in `Block51-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `empstat_year` <- `B51_q3` in `Block51-sch10-Persons-usual-principal-activity-Records.dta`: is_categorical false against data_type categorical_unordered
- `empstat_year` <- `B72_q3` in `Block72-sch10-Persons-change-of-work-Records.dta`: is_categorical false against data_type categorical_unordered
- `empstat_year` <- `B71_q3` in `Block71-sch10-Persons-availability-for-work-Records.dta`: is_categorical false against data_type categorical_unordered
- `lstatus` <- `B53_q20` in `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta`: is_categorical false against data_type categorical_unordered
- `lstatus` <- `B53_q20` in `Block53-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `lstatus_year` <- `B51_q3` in `Block51-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `lstatus_year` <- `B51_q3` in `Block51-sch10-Persons-usual-principal-activity-Records.dta`: is_categorical false against data_type categorical_unordered
- `lstatus_year` <- `B72_q3` in `Block72-sch10-Persons-change-of-work-Records.dta`: is_categorical false against data_type categorical_unordered
- `lstatus_year` <- `B71_q3` in `Block71-sch10-Persons-availability-for-work-Records.dta`: is_categorical false against data_type categorical_unordered
- `nlfreason` <- `B53_q20` in `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta`: is_categorical false against data_type categorical_unordered
- `nlfreason_year` <- `B51_q3` in `Block51-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `nlfreason_year` <- `B51_q3` in `Block51-sch10-Persons-usual-principal-activity-Records.dta`: is_categorical false against data_type categorical_unordered
- `nlfreason_year` <- `B71_q3` in `Block71-sch10-Persons-availability-for-work-Records.dta`: is_categorical false against data_type categorical_unordered
- `ocusec_2_year` <- `B52_q8` in `Block52-sch10-Persons-subsidiary-activity-Records.dta`: is_categorical false against data_type categorical_unordered
- `ocusec_year` <- `B51_q10` in `Block51-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `ocusec_year` <- `B51_q10` in `Block51-sch10-Persons-usual-principal-activity-Records.dta`: is_categorical false against data_type categorical_unordered
- `migrated_from_cat` <- `B4_q15` in `Block4-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `migrated_from_cat` <- `B4_q15` in `Block4-sch10-persons-demographic-migration-records.dta`: is_categorical false against data_type categorical_unordered
- `migrated_reason` <- `B4_q20` in `Block4-sch10-and-10dot1-Records-combined.dta`: is_categorical false against data_type categorical_unordered
- `migrated_reason` <- `B4_q20` in `Block4-sch10-persons-demographic-migration-records.dta`: is_categorical false against data_type categorical_unordered

## Unmatched concepts

- `comm_dsablty` (MOD-DEM): Difficulty communicating
- `conc_dsord` (MOD-DEM): Difficulty concentrating
- `eye_dsablty` (MOD-DEM): Difficulty seeing
- `hear_dsablty` (MOD-DEM): Difficulty hearing
- `marital` (MOD-DEM): Marital status
- `relationcs` (MOD-DEM): Relationship to head of household country/region specific
- `slfcre_dsablty` (MOD-DEM): Difficulty w/ selfcare
- `walk_dsablty` (MOD-DEM): Difficulty walking / steps
- `ed_mod_age` (MOD-EDU): Education module minumum age
- `educat7` (MOD-EDU): Level of education 7 categories
- `educy` (MOD-EDU): Years of education
- `literacy` (MOD-EDU): Individual can read and write
- `gaul_adm1_code` (MOD-GEO): GAUL ADM1 code
- `gaul_adm2_code` (MOD-GEO): GAUL ADM2 code
- `gaul_adm3_code` (MOD-GEO): GAUL ADM3 code
- `subnatid1_prev` (MOD-GEO): Subnatid previous - [ith] level
- `subnatid2_prev` (MOD-GEO): Subnatid previous - [ith] level
- `subnatid3_prev` (MOD-GEO): Subnatid previous - [ith] level
- `urban` (MOD-GEO): Binary - Individual in urban area
- `contract` (MOD-LAB): Contract (7-day ref period)
- `contract_year` (MOD-LAB): Contract (12-mon ref period)
- `empstat` (MOD-LAB): Employment status, primary job, 7-day reference period
- `empstat_2` (MOD-LAB): Employment status, secondary job (7-day ref period)
- `empstat_2_year` (MOD-LAB): Employment status, secondary job (12-mon ref period)
- `empstat_year` (MOD-LAB): Employment status, primary job (12-mon ref period)
- `firmsize_l` (MOD-LAB): Firm size (lower bracket), primary job (7-day ref period)
- `firmsize_l_2` (MOD-LAB): Firm size (lower bracket), secondary job (7-day ref period)
- `firmsize_u` (MOD-LAB): Firm size (upper bracket), primary job (7-day ref period)
- `firmsize_u_2` (MOD-LAB): Firm size (upper bracket), secondary job (7-day ref period)
- `healthins` (MOD-LAB): Health insurance (7-day ref period)
- `healthins_year` (MOD-LAB): Health insurance (12-mon ref period)
- `industry_orig_2` (MOD-LAB): Original industry code, secondary job (7-day ref period)
- `industrycat_isic_2` (MOD-LAB): ISIC code of the classification, secondary job (7-day ref period)
- `industrycat_isic_2_year` (MOD-LAB): ISIC code of the classification, secondary job (12 month ref period)
- `industrycat_isic_year` (MOD-LAB): ISIC code of the classification, primary job (12 month ref period)
- `linc_nc` (MOD-LAB): Total annual wage income in all jobs, excl. bonuses, etc.
- `lstatus` (MOD-LAB): Labor status (7-day ref period)
- `lstatus_year` (MOD-LAB): Labor status (12-mon ref period)
- `minlaborage` (MOD-LAB): Labor module application age
- `nlfreason` (MOD-LAB): Reason not in the labor force (7-day ref period)
- `nlfreason_year` (MOD-LAB): Reason not in the labor force (12-mon ref period)
- `occup_orig_2` (MOD-LAB): Original occupational classification, secondary job (7-day ref period)
- `ocusec` (MOD-LAB): Sector of activity, primary job (7-day ref period)
- `ocusec_2` (MOD-LAB): Sector of activity, secondary job (7-day ref period)
- `ocusec_2_year` (MOD-LAB): Sector of activity, secondary job (12-mon ref period)
- `ocusec_year` (MOD-LAB): Sector of activity, primary job (12-mon ref period)
- `potential_lf` (MOD-LAB): Potential labour force (7-day ref period)
- `potential_lf_year` (MOD-LAB): Potential labour force (12-mon ref period)
- `socialsec` (MOD-LAB): Social security (7-day ref period)
- `t_hours_annual` (MOD-LAB): Total hours worked in all jobs in the previous 12 months
- `t_hours_others` (MOD-LAB): Total hours of work in the last 12 months in other jobs excluding the primary and secondary ones
- `t_hours_others_year` (MOD-LAB): Annualized hours worked in all but primary and secondary jobs (12-mon ref period)
- `t_hours_total` (MOD-LAB): Annualized hours worked in all jobs (7-day ref period)
- `t_hours_total_year` (MOD-LAB): Annualized hours worked in all jobs (12-mon ref period)
- `t_wage_nocompen_others` (MOD-LAB): Annualized wage in all jobs excluding the primary and secondary ones (excluding tips, bonuses, etc.).
- `t_wage_nocompen_others_year` (MOD-LAB): Annualized wage in all but primary & secondary jobs excl. bonuses, etc. (12-mon ref period)
- `t_wage_nocompen_total` (MOD-LAB): Annualized wage in all jobs excl. bonuses, etc. (7-day ref period)
- `t_wage_nocompen_total_year` (MOD-LAB): Annualized wage in all jobs excl. bonuses, etc. (12-mon ref period)
- `t_wage_others` (MOD-LAB): Annualized wage (including tips, bonuses, etc.) in all other jobs excluding the primary and secondary ones. (7 day ref).
- `t_wage_others_year` (MOD-LAB): Annualized wage in all but primary and secondary jobs (12-mon ref period)
- `t_wage_total` (MOD-LAB): Annualized total wage for all jobs (7-day ref period)
- `t_wage_total_year` (MOD-LAB): Annualized total wage for all jobs (12-mon ref period)
- `underemployment` (MOD-LAB): Underemployment (7-day ref period)
- `union` (MOD-LAB): Union membership (7-day ref period)
- `unitwage` (MOD-LAB): Time unit of last wages payment, primary job (7-day ref period)
- `unitwage_2` (MOD-LAB): Time unit of last wages payment, secondary job (7-day ref period)
- `unitwage_2_year` (MOD-LAB): Time unit of last wages payment, secondary job (12-mon ref period)
- `unitwage_year` (MOD-LAB): Time unit of last wages payment, primary job (12-mon ref period)
- `wage_no_compen` (MOD-LAB): Last wage payment, primary job, excl. bonuses, etc. (7-day ref period)
- `wage_no_compen_2` (MOD-LAB): wage payment, secondary job, excl. bonuses, etc. (7-day ref period)
- `wage_no_compen_2_year` (MOD-LAB): last wage payment, secondary job, excl. bonuses, etc. (12-mon ref period)
- `wage_no_compen_year` (MOD-LAB): Last wage payment, primary job, excl. bonuses, etc. (12-mon ref period)
- `wage_total` (MOD-LAB): Annualized total wage, primary job (7-day ref period)
- `wage_total_2` (MOD-LAB): Annualized total wage, secondary job (7-day ref period)
- `wage_total_2_year` (MOD-LAB): Annualized total wage, secondary job (12-mon ref period)
- `wage_total_year` (MOD-LAB): Annualized total wage, primary job (12-mon ref period)
- `whours` (MOD-LAB): Hours of work in last week, primary job (7-day ref period)
- `whours_2` (MOD-LAB): Hours of work in last week, secondary job (7-day ref period)
- `whours_2_year` (MOD-LAB): Hours of work in last week, secondary job (12-mon ref period)
- `whours_year` (MOD-LAB): Hours of work in last week, primary job (12-mon ref period)
- `wmonths` (MOD-LAB): Months worked in the last 12 months, primary job (7-day ref period)
- `wmonths_2` (MOD-LAB): Months worked in the last 12 months, secondary job (7-day ref period)
- `wmonths_2_year` (MOD-LAB): Months worked in the last 12 months, secondary job (12-mon ref period)
- `migrated_from_cat` (MOD-MIG): Category of migration area
- `migrated_from_country` (MOD-MIG): Code of migration country
- `migrated_mod_age` (MOD-MIG): Migration module application age
- `migrated_reason` (MOD-MIG): Reason for migrating
- `migrated_ref_time` (MOD-MIG): Reference time applied to migration questions
- `countrycode` (MOD-SUR): ISO 3 Letter country code
- `harmonization` (MOD-SUR): Kind of harmonization
- `icls_v` (MOD-SUR): Version of the ICLS followed
- `int_month` (MOD-SUR): Month of interview start
- `int_year` (MOD-SUR): Year of interview start
- `isced_version` (MOD-SUR): Version of ISCED used
- `isco_version` (MOD-SUR): Version of ISCO used
- `isic_version` (MOD-SUR): Verstion of ISIC used
- `panel` (MOD-SUR): Panel the indvidual belongs to
- `survey` (MOD-SUR): Survey long name
- `survname` (MOD-SUR): Survey acronym
- `veralt` (MOD-SUR): Alternate (Harmonized) data version
- `vermast` (MOD-SUR): Master (Source) data version
- `weight_m` (MOD-SUR): Survey weights for each month
- `year` (MOD-SUR): Year of survey start
- `vocational_field_orig` (MOD-TRN): Field of training
- `vocational_financed` (MOD-TRN): How training was financed
- `vocational_length_l` (MOD-TRN): Length of training in months, lower limit
- `vocational_length_u` (MOD-TRN): Length of training in months, upper limit
- `vocational_type` (MOD-TRN): Type of vocational training

## Derived concepts, not scanned

These concepts carry mapping_role derived_preferred. The pass skips them. Check this list for a precoded column the survey may already carry.

- `hsize` (MOD-DEM): Household size
- `relationharm` (MOD-DEM): Relationship to head of household harmonized across all regions
- `educat4` (MOD-EDU): Highest education level, 4 categories
- `educat5` (MOD-EDU): Level of education 5 categories
- `industrycat10` (MOD-LAB): 1 digit industry classification, primary job (7-day ref period)
- `industrycat10_2` (MOD-LAB): 1 digit industry classification, secondary job (7-day ref period)
- `industrycat10_2_year` (MOD-LAB): 1 digit industry classification, secondary job (12-mon ref period)
- `industrycat10_year` (MOD-LAB): 1 digit industry classification, primary job (12-mon ref period)
- `industrycat4` (MOD-LAB): 4-category industry classification, primary job (7-day ref period)
- `industrycat4_2` (MOD-LAB): 4-category industry classification, secondary job (7-day ref period)
- `industrycat4_2_year` (MOD-LAB): 4-category industry classification, secondary job (12-mon ref period)
- `industrycat4_year` (MOD-LAB): 4-category industry classification primary job (12-mon ref period)
- `industrycat_isic` (MOD-LAB): ISIC code of the classification, primary job (7-day ref period)
- `laborincome` (MOD-LAB): Total annual individual labor income in all jobs, incl. bonuses, etc.
- `occup` (MOD-LAB): 1 digit occupational classification, primary job (7-day ref period)
- `occup_2` (MOD-LAB): 1 digit occupational classification, secondary job (7-day ref period)
- `occup_2_year` (MOD-LAB): 1 digit occupational classification, secondary job (12-mon ref period)
- `occup_isco` (MOD-LAB): ISCO code of the classification, primary job (7-day ref period)
- `occup_isco_2` (MOD-LAB): ISCO code of the classification, secondary job (7-day ref period)
- `occup_isco_2_year` (MOD-LAB): ISCO code of the classification, secondary job (12 month ref period)
- `occup_isco_year` (MOD-LAB): ISCO code of the classification, primary job (12 month ref period)
- `occup_skill` (MOD-LAB): Skill level based on ISCO standard
- `occup_skill_2` (MOD-LAB): Skill level based on ISCO standard
- `occup_skill_2_year` (MOD-LAB): Skill level based on ISCO standard
- `occup_skill_year` (MOD-LAB): Skill level based on ISCO standard
- `occup_year` (MOD-LAB): 1 digit occupational classification, primary job (12-mon ref period)

## Conflicts

A variable claimed by several concepts stands, and a person must decide.

- `District` in `Block31-sch10-Indebtedness-rural-labour-households-Records.dta`: claimed by `subnatid2`, `subnatidsurvey`
- `B4_q7` in `Block4-sch10-and-10dot1-Records-combined.dta`: claimed by `educat_isced`, `educat_orig`
- `B4_q7` in `Block4-sch10-persons-demographic-migration-records.dta`: claimed by `educat_isced`, `educat_orig`
- `B51_q12` in `Block51-sch10-Persons-usual-principal-activity-Records.dta`: claimed by `firmsize_l_year`, `firmsize_u_year`
- `B51_q20` in `Block51-sch10-Persons-usual-principal-activity-Records.dta`: claimed by `unempldur_l_year`, `unempldur_u_year`
- `District` in `Block51-sch10-Persons-usual-principal-activity-Records.dta`: claimed by `subnatid3`, `subnatidsurvey`
- `B51_q12` in `Block51-sch10-and-10dot1-Records-combined.dta`: claimed by `firmsize_l_year`, `firmsize_u_year`
- `B51_q20` in `Block51-sch10-and-10dot1-Records-combined.dta`: claimed by `unempldur_l_year`, `unempldur_u_year`
- `District` in `Block51-sch10-and-10dot1-Records-combined.dta`: claimed by `subnatid3`, `subnatidsurvey`
- `B52_q10` in `Block52-sch10-Persons-subsidiary-activity-Records.dta`: claimed by `firmsize_l_2_year`, `firmsize_u_2_year`
- `B6_q4` in `Block6-sch10-persons-unemployed-7daysweek-Records.dta`: claimed by `unempldur_l`, `unempldur_u`
- `District` in `Block8-sch10-Females-domestic-duties-Records.dta`: claimed by `subnatid3`, `subnatidsurvey`

## Not used

| Dataset | Not used | Variables |
|---|---|---|
| `Block3-sch10--Household-Characteristics-records.dta` | 31 | `Key_hhold`, `RecID`, `Round_sch`, `Sector`, `State`, `Region`, `Stratum`, `District`, `Sub_round`, `Sub_sample`, `fsu_no`, `Visit_no`, `Seg_no`, `Stg2_stratm`, `Survey_code`, `Reasn_substn`, `B2_q4`, `Hhhold_Slno`, `B3_q2`, `B3_q3` and 11 more |
| `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` | 37 | `RecID`, `Round_sch`, `Sector`, `Region`, `Stratum`, `Sub_sample`, `fsu_no`, `visit_no`, `seg_no`, `Stg2_stratm`, `B31_Q2_cd1`, `B31_Q2_cd2`, `B31_Q2_cd3`, `B31_Q2_cd4`, `B31_Q2_other`, `B31_Q3_cd1`, `B31_Q3_cd2`, `B31_Q3_cd3`, `B31_Q3_cd4`, `B31_Q3_cd5` and 17 more |
| `Block4-sch10-and-10dot1-Records-combined.dta` | 28 | `Key_Hhold`, `Key_prsn`, `RecID`, `Round_sch`, `Sector`, `State`, `Region`, `Stratum`, `sub_round`, `Sub_sample`, `fsu_no`, `visit_no`, `Stg2_stratm`, `Hhold_Slno`, `B4_q1`, `B4_q3`, `B4_q5`, `B4_q6`, `B4_q10`, `B4_q12` and 8 more |
| `Block4-sch10-persons-demographic-migration-records.dta` | 33 | `key_Hhold`, `key_prsn`, `RecID`, `Round_sch`, `Sector`, `State`, `Region`, `Stratum`, `District`, `sub_round`, `Sub_sample`, `fsu_no`, `visit_no`, `seg_no`, `Stg2_stratm`, `Hhold_Slno`, `Prsn_Slno_B4_q1`, `B4_q3`, `B4_q4`, `B4_q5` and 13 more |
| `Block51-sch10-Persons-usual-principal-activity-Records.dta` | 30 | `Key_hhold`, `Key_prsn`, `FileID`, `Sector`, `State`, `Region`, `Stratum`, `sub_round`, `Sub_sample`, `fsu_no`, `visit_no`, `seg_no`, `Stg2_stratm`, `Hhold_Slno`, `Prsn_slno_B51_q1`, `B51_q2`, `B51_q7`, `B51_q9`, `B51_q10`, `B51_q11` and 10 more |
| `Block51-sch10-and-10dot1-Records-combined.dta` | 28 | `Key_Hhold`, `FileID`, `Sector`, `State`, `Region`, `Stratum`, `sub_round`, `Sub_sample`, `fsu_no`, `visit_no`, `seg_no`, `Stg2_stratm`, `Hhold_Slno`, `B51_q1`, `B51_q2`, `B51_q9`, `B51_q10`, `B51_q11`, `B51_q13`, `B51_q14` and 8 more |
| `Block52-sch10-Persons-subsidiary-activity-Records.dta` | 33 | `Key_Hhold`, `Key_prsn`, `Key_prsn_subacty`, `FileID`, `Round_sch`, `Sector`, `State`, `Region`, `Stratum`, `District`, `sub_round`, `Sub_sample`, `fsu_no`, `visit_no`, `seg_no`, `Stg2_stratm`, `Hhold_Slno`, `Prsn_Slno_B52_q1`, `B52_q2`, `B52_q3` and 13 more |
| `Block52-sch10-and-10dot1-Records-combined.dta` | 37 | `Key_Hhold`, `Key_Prsn`, `Key_Prsn_subacty`, `FileID`, `Round_sch`, `Sector`, `State`, `Region`, `Stratum`, `District`, `sub_round`, `Sub_sample`, `fsu_no`, `visit_no`, `seg_no`, `Stg2_stratm`, `samp_hholdno`, `B52_q1`, `B52_q2`, `B52_q3` and 17 more |
| `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta` | 33 | `Key_Hhold`, `Key_PRSN`, `Key_acty_Slno`, `FileID`, `Round_sch`, `Sector`, `State`, `Region`, `Stratum`, `District`, `sub_round`, `Sub_sample`, `fsu_no`, `visit_no`, `Stg2_stratm`, `Hhold_Slno`, `Prsn_Slno_B53_q1`, `B53_q2`, `B53_q3`, `B53_q4` and 13 more |
| `Block53-sch10-and-10dot1-Records-combined.dta` | 32 | `Key_Hhold_slno`, `Key_prsn_slno`, `Key_acty_slno`, `RecID`, `Round_sch`, `Sector`, `State`, `Region`, `Stratum`, `District`, `sub_round`, `Sub_sample`, `fsu_no`, `visit_no`, `seg_no`, `Stg2_stratm`, `Hhold_Slno`, `Prsn_slno_B53_q1`, `B53_q2`, `B53_q3` and 12 more |
| `Block6-sch10-persons-unemployed-7daysweek-Records.dta` | 27 | `Key_Hhold_slno`, `Key_Prsn_slno`, `RecID`, `Round_sch`, `Sector`, `State`, `Region`, `Stratum`, `District`, `sub_round`, `Sub_sample`, `fsu_no`, `visit_no`, `seg_no`, `Stg2_stratm`, `Hhhold_Slno`, `Prsn_Slno_B6_q1`, `B6_q2`, `B6_q3`, `B6_q5` and 7 more |
| `Block71-sch10-Persons-availability-for-work-Records.dta` | 31 | `Key_hhold_slno`, `Key_prsn_slno`, `FileID`, `Round_sch`, `Sector`, `State`, `Region`, `Stratum`, `District`, `sub_round`, `Sub_sample`, `fsu_no`, `visit_no`, `seg_no`, `Stg2_stratm`, `Hhold_Slno`, `Prsn_Slno_B71_q1`, `B71_q2`, `B71_q3`, `B71_q4` and 11 more |
| `Block72-sch10-Persons-change-of-work-Records.dta` | 34 | `Key_Hhold_slno`, `Key_Prsn_slno`, `FileID`, `Round_sch`, `Sector`, `State`, `Region`, `Stratum`, `District`, `sub_round`, `Sub_sample`, `fsu_no`, `visit_no`, `seg_no`, `Stg2_stratm`, `Hhold_Slno`, `B72_q1`, `B72_q2`, `B72_q3`, `B72_q4` and 14 more |
| `Block8-sch10-Females-domestic-duties-Records.dta` | 33 | `RecID`, `Sector`, `Sub_round`, `Sub_sample`, `Stg2_stratm`, `Hhold_Slno`, `Prsn_Slno_B8_q1`, `B8_q3`, `B8_q4`, `B8_q5`, `B8_q6`, `B8_q7`, `B8_q8`, `B8_q9`, `B8_q10`, `B8_q11`, `B8_q12`, `B8_q13`, `B8_q14`, `B8_q15` and 13 more |
| `India_occup_correspondences.dta` | 2 | `nco_04`, `isco_88` |

## Dropped from the model's answers

- subnatidsurvey <- District in Block4-sch10-and-10dot1-Records-combined.dta: more than 3 later unsure acceptances; not recorded
- wave <- Round_sch in Block4-sch10-and-10dot1-Records-combined.dta: more than 3 later unsure acceptances; not recorded
- weight <- Wgt in Block4-sch10-and-10dot1-Records-combined.dta: more than 3 later unsure acceptances; not recorded
- subnatid3 <- District in Block4-sch10-persons-demographic-migration-records.dta: more than 3 later unsure acceptances; not recorded
- subnatidsurvey <- District in Block4-sch10-persons-demographic-migration-records.dta: more than 3 later unsure acceptances; not recorded
- wave <- Round_sch in Block4-sch10-persons-demographic-migration-records.dta: more than 3 later unsure acceptances; not recorded
- weight <- Wgt in Block4-sch10-persons-demographic-migration-records.dta: more than 3 later unsure acceptances; not recorded
- subnatid3 <- District in Block52-sch10-and-10dot1-Records-combined.dta: more than 3 later unsure acceptances; not recorded
- subnatidsurvey <- District in Block52-sch10-and-10dot1-Records-combined.dta: more than 3 later unsure acceptances; not recorded
- wave <- sub_round in Block52-sch10-and-10dot1-Records-combined.dta: more than 3 later unsure acceptances; not recorded
- weight <- Wgt in Block52-sch10-and-10dot1-Records-combined.dta: more than 3 later unsure acceptances; not recorded
- subnatid3 <- District in Block52-sch10-Persons-subsidiary-activity-Records.dta: more than 3 later unsure acceptances; not recorded
- subnatidsurvey <- District in Block52-sch10-Persons-subsidiary-activity-Records.dta: more than 3 later unsure acceptances; not recorded
- wave <- sub_round in Block52-sch10-Persons-subsidiary-activity-Records.dta: more than 3 later unsure acceptances; not recorded
- weight <- Wgt in Block52-sch10-Persons-subsidiary-activity-Records.dta: more than 3 later unsure acceptances; not recorded
- subnatid3 <- District in Block53-sch10-Persons-daily-activity-time-disposition-Records.dta: more than 3 later unsure acceptances; not recorded
- subnatidsurvey <- District in Block53-sch10-Persons-daily-activity-time-disposition-Records.dta: more than 3 later unsure acceptances; not recorded
- wave <- Round_sch in Block53-sch10-Persons-daily-activity-time-disposition-Records.dta: more than 3 later unsure acceptances; not recorded
- weight <- Wgt in Block53-sch10-Persons-daily-activity-time-disposition-Records.dta: more than 3 later unsure acceptances; not recorded
- subnatidsurvey <- District in Block72-sch10-Persons-change-of-work-Records.dta: more than 3 later unsure acceptances; not recorded
- weight <- Wgt in Block72-sch10-Persons-change-of-work-Records.dta: more than 3 later unsure acceptances; not recorded
- subnatid3 <- District in Block53-sch10-and-10dot1-Records-combined.dta: more than 3 later unsure acceptances; not recorded
- subnatidsurvey <- District in Block53-sch10-and-10dot1-Records-combined.dta: more than 3 later unsure acceptances; not recorded
- ssu <- seg_no in Block53-sch10-and-10dot1-Records-combined.dta: more than 3 later unsure acceptances; not recorded
- wave <- Round_sch in Block53-sch10-and-10dot1-Records-combined.dta: more than 3 later unsure acceptances; not recorded
- weight <- Wgt in Block53-sch10-and-10dot1-Records-combined.dta: more than 3 later unsure acceptances; not recorded
- subnatid3 <- District in Block71-sch10-Persons-availability-for-work-Records.dta: more than 3 later unsure acceptances; not recorded
- subnatidsurvey <- District in Block71-sch10-Persons-availability-for-work-Records.dta: more than 3 later unsure acceptances; not recorded
- wave <- Round_sch in Block71-sch10-Persons-availability-for-work-Records.dta: more than 3 later unsure acceptances; not recorded
- weight <- Wgt in Block71-sch10-Persons-availability-for-work-Records.dta: more than 3 later unsure acceptances; not recorded
- subnatid3 <- District in Block3-sch10--Household-Characteristics-records.dta: more than 3 later unsure acceptances; not recorded
- subnatidsurvey <- District in Block3-sch10--Household-Characteristics-records.dta: more than 3 later unsure acceptances; not recorded
- ssu <- Seg_no in Block3-sch10--Household-Characteristics-records.dta: more than 3 later unsure acceptances; not recorded
- wave <- Sub_round in Block3-sch10--Household-Characteristics-records.dta: more than 3 later unsure acceptances; not recorded
- weight <- Wgt in Block3-sch10--Household-Characteristics-records.dta: more than 3 later unsure acceptances; not recorded
- subnatid3 <- District in Block6-sch10-persons-unemployed-7daysweek-Records.dta: more than 3 later unsure acceptances; not recorded
- subnatidsurvey <- District in Block6-sch10-persons-unemployed-7daysweek-Records.dta: more than 3 later unsure acceptances; not recorded
- ssu <- Key_Hhold_slno in Block6-sch10-persons-unemployed-7daysweek-Records.dta: more than 3 later unsure acceptances; not recorded
- wave <- Round_sch in Block6-sch10-persons-unemployed-7daysweek-Records.dta: more than 3 later unsure acceptances; not recorded
- weight <- Wgt in Block6-sch10-persons-unemployed-7daysweek-Records.dta: more than 3 later unsure acceptances; not recorded

## Boundary

This pass reads completeness reports and schema text only. It has no dataset reader, so no data cell can enter a packet by construction. The packets carried names, labels, code=label pairs, distinct counts and digit-width descriptors only, and never an observed minimum, maximum, mean or median.
