# Dataset interpretation

A model read the survey's metadata and its own documents and proposed how the datasets relate. Every hypothesis here is a proposal, not a fact: the measurement in the relationships check decides, and nothing here creates a merge.

- Survey: `IND_1999_EUS`
- Status: `proposals_ready`
- Hypotheses: 12 (8 sure, 4 unsure)
- Model calls: 1, answered from cache: 0

## Calls

- call 1: 49054 tokens in, 5049 tokens out

## Roles

| Dataset | Role | Evidence |
|---|---|---|
| `Block3-sch10--Household-Characteristics-records.dta` | household file | Questionnaire: Block 3 is “household characteristics”; Key_hhold is labeled “Key to locate Household.” |
| `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` | household file | Questionnaire: Block 3.1 covers “indebtedness of rural labour household”; Key_hhold locates the household. |
| `Block4-sch10-and-10dot1-Records-combined.dta` | person roster | Questionnaire: Block 4 contains “demographic and migration particulars of household members”; Key_prsn identifies a person. |
| `Block4-sch10-persons-demographic-migration-records.dta` | person roster | Questionnaire: Block 4 contains “demographic and migration particulars of household members”; key_prsn identifies a person. |
| `Block51-sch10-and-10dot1-Records-combined.dta` | person roster | Questionnaire: Block 5.1 contains “usual principal activity particulars of household members”; Key_prsn identifies a person. |
| `Block51-sch10-Persons-usual-principal-activity-Records.dta` | person roster | Questionnaire: Block 5.1 contains principal activity particulars of household members; Key_prsn identifies a person. |
| `Block52-sch10-and-10dot1-Records-combined.dta` | unknown | Questionnaire: Block 5.2 records subsidiary activities, potentially multiple per person; metadata includes Key_Prsn_subacty. |
| `Block52-sch10-Persons-subsidiary-activity-Records.dta` | unknown | Filename identifies subsidiary-activity records, while no columns are supplied to establish a person-roster structure. |
| `Block53-sch10-and-10dot1-Records-combined.dta` | unknown | Questionnaire: Block 5.3 records time disposition by activity; metadata includes a separate activity serial key. |
| `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta` | unknown | Questionnaire: Block 5.3 records multiple current-day activities; Key_acty_Slno identifies person activity serials. |
| `Block6-sch10-persons-unemployed-7daysweek-Records.dta` | person roster | Filename identifies person records, and Key_Prsn_slno is labeled “Key to locate Person.” |
| `Block71-sch10-Persons-availability-for-work-Records.dta` | person roster | Filename identifies person records, and Key_prsn_slno is labeled “Key to identify Person.” |
| `Block72-sch10-Persons-change-of-work-Records.dta` | person roster | Filename identifies person records, and Key_Prsn_slno is labeled “Key to identify Person.” |
| `Block8-sch10-Females-domestic-duties-Records.dta` | person roster | Filename identifies female records, and metadata supplies Key_Prsn_slno as the person-level key. |
| `India_occup_correspondences.dta` | lookup table | Dataset filename identifies occupation correspondences. |

## Hypotheses (unmeasured proposals)

| Kind | Left | Right | Left key | Right key | Expected | Certainty | Evidence |
|---|---|---|---|---|---|---|---|
| merge | `Block31-sch10-Indebtedness-rural-labour-households-Records.dta` | `Block3-sch10--Household-Characteristics-records.dta` | Key_hhold | Key_hhold |  | sure | Questionnaire: Block 3.1 applies to households classified in item 4 of Block 3; both keys are labeled household locators. |
| merge | `Block4-sch10-persons-demographic-migration-records.dta` | `Block3-sch10--Household-Characteristics-records.dta` | key_Hhold | Key_hhold | m:1 | sure | Questionnaire: Block 4 lists household members under the household schedule; both columns are labeled household identifiers. |
| merge | `Block4-sch10-and-10dot1-Records-combined.dta` | `Block3-sch10--Household-Characteristics-records.dta` | Key_Hhold | Key_hhold | m:1 | sure | Questionnaire: Block 4 lists household members; metadata labels Key_Hhold and Key_hhold as household identifiers. |
| merge | `Block51-sch10-Persons-usual-principal-activity-Records.dta` | `Block4-sch10-persons-demographic-migration-records.dta` | Key_prsn | key_prsn | 1:1 | sure | Questionnaire: Block 5.1 records principal activity for household members and takes serial number and age from Block 4. |
| merge | `Block51-sch10-and-10dot1-Records-combined.dta` | `Block4-sch10-and-10dot1-Records-combined.dta` | Key_prsn | Key_prsn | 1:1 | sure | Questionnaire: Block 5.1 records principal activity for each household member, using the member serial from Block 4. |
| merge | `Block52-sch10-and-10dot1-Records-combined.dta` | `Block51-sch10-and-10dot1-Records-combined.dta` | Key_Prsn | Key_prsn | m:1 | sure | Questionnaire: Block 5.2 is for Block 5.1 members and permits subsidiary status numbers I and II. |
| merge | `Block53-sch10-Persons-daily-activity-time-disposition-Records.dta` | `Block4-sch10-persons-demographic-migration-records.dta` | Key_PRSN | key_prsn | m:1 | sure | Questionnaire: Block 5.3 repeats activity rows and states its person serial number is “as in col. 1, bl. 4.” |
| merge | `Block53-sch10-and-10dot1-Records-combined.dta` | `Block4-sch10-and-10dot1-Records-combined.dta` | Key_prsn_slno | Key_prsn | m:1 | sure | Questionnaire: Block 5.3 repeats activity rows per person and references the Block 4 person serial number. |
| merge | `Block6-sch10-persons-unemployed-7daysweek-Records.dta` | `Block4-sch10-and-10dot1-Records-combined.dta` | Key_Prsn_slno | Key_prsn |  | unsure | Metadata labels both columns as person locators; the Block 6 filename identifies person records. |
| merge | `Block71-sch10-Persons-availability-for-work-Records.dta` | `Block4-sch10-and-10dot1-Records-combined.dta` | Key_prsn_slno | Key_prsn |  | unsure | Metadata labels both columns as person identifiers; the Block 7.1 filename identifies person records. |
| merge | `Block72-sch10-Persons-change-of-work-Records.dta` | `Block4-sch10-and-10dot1-Records-combined.dta` | Key_Prsn_slno | Key_prsn |  | unsure | Metadata labels both columns as person identifiers; the Block 7.2 filename identifies person records. |
| merge | `Block8-sch10-Females-domestic-duties-Records.dta` | `Block4-sch10-and-10dot1-Records-combined.dta` | Key_Prsn_slno | Key_prsn |  | unsure | Metadata supplies a person serial key in Block 8 and a person identifier in Block 4. |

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
