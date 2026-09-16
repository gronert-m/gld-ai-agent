# Dataset interpretation

A model read the survey's metadata and its own documents and proposed how the datasets relate. Every hypothesis here is a proposal, not a fact: the measurement in the relationships check decides, and nothing here creates a merge.

- Survey: `IND_1999_EUS`
- Status: `proposals_ready`
- Hypotheses: 12 (8 sure, 4 unsure)
- Model calls: 1, answered from cache: 0

## Calls

- call 1: 51075 tokens in, 6023 tokens out

## Roles

| Dataset | Role | Evidence |
|---|---|---|
| `Block3-sch10--Household-Characteristics-records.dta` | household file | Questionnaire Block 3 is titled “household characteristics”; Key_hhold is labeled “Key to locate Household.” |
| `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` | household file | Questionnaire Block 3.1 covers indebtedness of rural labour households; Key_hhold uniquely locates households. |
| `Block4-sch10-and-10dot1-Records-combined.dta` | person roster | Questionnaire Block 4 contains demographic particulars of household members; Key_prsn uniquely identifies persons. |
| `Block4-sch10-persons-demographic-migration-records.dta` | person roster | Filename and Questionnaire Block 4 describe demographic and migration particulars of household members. |
| `Block51-sch10-and-10dot1-Records-combined.dta` | person roster | Questionnaire Block 5.1 contains usual principal activity particulars of household members; Key_prsn uniquely identifies persons. |
| `Block51-sch10-Persons-usual-principal-activity-Records.dta` | person roster | Filename and Questionnaire Block 5.1 identify person-level usual principal activity records. |
| `Block52-sch10-and-10dot1-Records-combined.dta` | unknown | Questionnaire Block 5.2 permits multiple subsidiary activities per person, so it is not a one-row person roster. |
| `Block52-sch10-Persons-subsidiary-activity-Records.dta` | unknown | Filename identifies subsidiary-activity records; no columns are supplied to establish a standard roster role. |
| `Block53-sch10-and-10dot1-Records-combined.dta` | unknown | Key_acty_slno uniquely locates activities while Key_prsn_slno repeats, indicating an activity-level file. |
| `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta` | unknown | Questionnaire Block 5.3 records multiple current-day activities per person, identified by Key_acty_Slno. |
| `Block6-sch10-persons-unemployed-7daysweek-Records.dta` | person roster | Filename identifies records for unemployed persons, and Key_Prsn_slno is labeled “Key to locate Person.” |
| `Block71-sch10-Persons-availability-for-work-Records.dta` | person roster | Filename identifies person availability records; Key_prsn_slno uniquely identifies persons. |
| `Block72-sch10-Persons-change-of-work-Records.dta` | person roster | Filename identifies person change-of-work records; Key_Prsn_slno uniquely identifies persons. |
| `Block8-sch10-Females-domestic-duties-Records.dta` | person roster | Filename identifies female person records; Key_Prsn_slno is unique despite its reversed household label. |
| `India_occup_correspondences.dta` | lookup table | Dataset name identifies occupation correspondences. |

## Hypotheses (unmeasured proposals)

| Kind | Left | Right | Left key | Right key | Expected | Certainty | Evidence |
|---|---|---|---|---|---|---|---|
| merge | `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` | `Block3-sch10--Household-Characteristics-records.dta` | Key_hhold | Key_hhold | 1:1 | sure | Questionnaire: Block 3.1 applies to qualifying households in Block 3; both keys are labeled as locating households. |
| merge | `Block4-sch10-persons-demographic-migration-records.dta` | `Block3-sch10--Household-Characteristics-records.dta` | key_Hhold | Key_hhold | m:1 | sure | Questionnaire Block 4 lists household members; labels identify key_Hhold and Key_hhold as household identifiers. |
| merge | `Block4-sch10-and-10dot1-Records-combined.dta` | `Block3-sch10--Household-Characteristics-records.dta` | Key_Hhold | Key_hhold | m:1 | sure | Questionnaire Block 4 lists household members; both column labels identify their respective columns as household keys. |
| merge | `Block51-sch10-Persons-usual-principal-activity-Records.dta` | `Block4-sch10-persons-demographic-migration-records.dta` | Key_prsn | key_prsn | 1:1 | sure | Questionnaire Block 5.1 says its serial number is “as in col. 1, bl. 4”; both labels identify person keys. |
| merge | `Block51-sch10-and-10dot1-Records-combined.dta` | `Block4-sch10-and-10dot1-Records-combined.dta` | Key_prsn | Key_prsn | 1:1 | sure | Questionnaire Block 5.1 references each member’s Block 4 serial number; Key_prsn uniquely identifies persons in both files. |
| merge | `Block52-sch10-and-10dot1-Records-combined.dta` | `Block51-sch10-and-10dot1-Records-combined.dta` | Key_Prsn | Key_prsn | m:1 | sure | Questionnaire Block 5.2 covers persons flagged in Block 5.1 and provides subsidiary status numbers I and II. |
| merge | `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta` | `Block4-sch10-persons-demographic-migration-records.dta` | Key_PRSN | key_prsn | m:1 | sure | Questionnaire Block 5.3 says person serial number is as in Block 4 and allows multiple activity rows. |
| merge | `Block53-sch10-and-10dot1-Records-combined.dta` | `Block4-sch10-and-10dot1-Records-combined.dta` | Key_prsn_slno | Key_prsn | m:1 | sure | Questionnaire Block 5.3 links person serial numbers to Block 4; labels identify these columns as person keys. |
| merge | `Block6-sch10-persons-unemployed-7daysweek-Records.dta` | `Block4-sch10-and-10dot1-Records-combined.dta` | Key_Prsn_slno | Key_prsn |  | unsure | Column labels call both fields person keys, but the excerpt does not explicitly state Block 6’s linkage. |
| merge | `Block71-sch10-Persons-availability-for-work-Records.dta` | `Block4-sch10-and-10dot1-Records-combined.dta` | Key_prsn_slno | Key_prsn |  | unsure | Labels identify both columns as person identifiers; no supplied document explicitly states the relationship. |
| merge | `Block72-sch10-Persons-change-of-work-Records.dta` | `Block4-sch10-and-10dot1-Records-combined.dta` | Key_Prsn_slno | Key_prsn |  | unsure | Labels identify both columns as person identifiers; no supplied document explicitly states the relationship. |
| merge | `Block8-sch10-Females-domestic-duties-Records.dta` | `Block4-sch10-and-10dot1-Records-combined.dta` | Key_Prsn_slno | Key_prsn |  | unsure | Key_Prsn_slno is unique and person-shaped, but its label says household; the proposed link is therefore inferred. |

## Metadata trimmed to fit the budget

- value_label_pairs
- key_meta_stats
- labels_of_other_columns
- other_columns_capped

## Documents the model was shown

- `IND_1999_EUS_V01_M\Doc\Questionnaires\NSS-55 Round-schedule-10.pdf`: 25000 characters
- `IND_1999_EUS_V01_M_V02_A_GLD\Doc\Questionnaires\NSS-55 Round-schedule-10.pdf`: 25000 characters
- `IND_1999_EUS_V01_M_V03_A_GLD\Doc\Questionnaires\NSS-55 Round-schedule-10.pdf`: 25000 characters
- `IND_1999_EUS_V01_M_V04_A_GLD\Doc\Questionnaires\NSS-55 Round-schedule-10.pdf`: 5000 characters

## Documents skipped

- `IND_1999_EUS_V01_M_V05_A_GLD\Doc\Questionnaires\NSS-55 Round-schedule-10.pdf`: budget reached
- `IND_1999_EUS_V01_M_V06_A_GLD\Doc\Questionnaires\NSS-55 Round-schedule-10.pdf`: budget reached
- `IND_1999_EUS_V01_M\Doc\Technical\Report No.469-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V01_A_GLD\Doc\Technical Documents\Report No.469-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V02_A_GLD\Doc\Technical\Report No.469-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V03_A_GLD\Doc\Technical\Report No.469-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V04_A_GLD\Doc\Technical\Report No.469-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V05_A_GLD\Doc\Technical\Report No.469-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V06_A_GLD\Doc\Technical\Report No.469-final.pdf`: budget reached
- `IND_1999_EUS_V01_M\Doc\Technical\Report No.458-part1-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V01_A_GLD\Doc\Technical Documents\Report No.458-part1-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V02_A_GLD\Doc\Technical\Report No.458-part1-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V03_A_GLD\Doc\Technical\Report No.458-part1-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V04_A_GLD\Doc\Technical\Report No.458-part1-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V05_A_GLD\Doc\Technical\Report No.458-part1-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V06_A_GLD\Doc\Technical\Report No.458-part1-final.pdf`: budget reached
- `IND_1999_EUS_V01_M\Doc\Technical\Report No.458-part2-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V01_A_GLD\Doc\Technical Documents\Report No.458-part2-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V02_A_GLD\Doc\Technical\Report No.458-part2-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V03_A_GLD\Doc\Technical\Report No.458-part2-final.pdf`: budget reached
- `IND_1999_EUS_V01_M_V04_A_GLD\Doc\Technical\Report No.458-part2-final.pdf`: budget reached
