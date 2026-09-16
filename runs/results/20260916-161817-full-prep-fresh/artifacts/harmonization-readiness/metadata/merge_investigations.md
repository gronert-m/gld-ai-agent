# Merge investigations: IND_1999_EUS

Updated 2026-09-16T18:04:36Z. Rendered from `merge_investigations.json`; edit that file's tools, never this file.
The playbook is `Environment Prepping/merge_investigation_playbook.md`: evidence before hypothesis, one typed yes per run, at most 3 hypotheses per pair, both outcomes documented.

## Block3-sch10--Household-Characteristics-records.dta + Block31-sch10-Indebtedness-rural-labour-households-Records.dta

### Hypothesis 1 - dead end

- hypothesis: merge Block31-sch10-Indebtedness-rural-labour-households-Records.dta with Block3-sch10--Household-Characteristics-records.dta on Key_hhold
- evidence: Questionnaire: Block 3.1 applies to households classified in item 4 of Block 3; both keys are labeled household locators.
- recorded: 2026-09-15T16:23:21Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block31-sch10-Indebtedness-rural-labour-households-Records.dta and Block3-sch10--Household-Characteristics-records.dta on Key_hhold / Key_hhold; dropped before any read: it duplicates an edge the shape search already found. (2026-09-15T16:23:21Z)

### Hypothesis 2 - dead end

- hypothesis: merge Block31-sch10-Indebtedness-rural-labour-households-Records.dta with Block3-sch10--Household-Characteristics-records.dta on Key_hhold (expected 1:1)
- evidence: Questionnaire: Block 3.1 applies to qualifying households in Block 3; both keys are labeled as locating households.
- recorded: 2026-09-16T18:04:36Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block31-sch10-Indebtedness-rural-labour-households-Records.dta and Block3-sch10--Household-Characteristics-records.dta on Key_hhold / Key_hhold; dropped before any read: it duplicates an edge the shape search already found. (2026-09-16T18:04:36Z)

## Block3-sch10--Household-Characteristics-records.dta + Block4-sch10-persons-demographic-migration-records.dta

### Hypothesis 1 - dead end

- hypothesis: merge Block4-sch10-persons-demographic-migration-records.dta with Block3-sch10--Household-Characteristics-records.dta on key_Hhold=Key_hhold (expected m:1)
- evidence: Questionnaire: Block 4 lists household members under the household schedule; both columns are labeled household identifiers.
- recorded: 2026-09-15T16:23:21Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block4-sch10-persons-demographic-migration-records.dta and Block3-sch10--Household-Characteristics-records.dta on key_Hhold / Key_hhold; measured overlap 0.00 is under 0.5; not used. (2026-09-15T16:23:21Z)

### Hypothesis 2 - dead end

- hypothesis: merge Block4-sch10-persons-demographic-migration-records.dta with Block3-sch10--Household-Characteristics-records.dta on key_Hhold=Key_hhold (expected m:1)
- evidence: Questionnaire Block 4 lists household members; labels identify key_Hhold and Key_hhold as household identifiers.
- recorded: 2026-09-16T18:04:36Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block4-sch10-persons-demographic-migration-records.dta and Block3-sch10--Household-Characteristics-records.dta on key_Hhold / Key_hhold; measured overlap 0.00 is under 0.5; not used. (2026-09-16T18:04:36Z)

## Block3-sch10--Household-Characteristics-records.dta + Block4-sch10-and-10dot1-Records-combined.dta

### Hypothesis 1 - dead end

- hypothesis: merge Block4-sch10-and-10dot1-Records-combined.dta with Block3-sch10--Household-Characteristics-records.dta on Key_Hhold=Key_hhold (expected m:1)
- evidence: Questionnaire: Block 4 lists household members; metadata labels Key_Hhold and Key_hhold as household identifiers.
- recorded: 2026-09-15T16:23:21Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block4-sch10-and-10dot1-Records-combined.dta and Block3-sch10--Household-Characteristics-records.dta on Key_Hhold / Key_hhold; dropped before any read: it duplicates an edge the shape search already found. (2026-09-15T16:23:21Z)

### Hypothesis 2 - dead end

- hypothesis: merge Block4-sch10-and-10dot1-Records-combined.dta with Block3-sch10--Household-Characteristics-records.dta on Key_Hhold=Key_hhold (expected m:1)
- evidence: Questionnaire Block 4 lists household members; both column labels identify their respective columns as household keys.
- recorded: 2026-09-16T18:04:36Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block4-sch10-and-10dot1-Records-combined.dta and Block3-sch10--Household-Characteristics-records.dta on Key_Hhold / Key_hhold; dropped before any read: it duplicates an edge the shape search already found. (2026-09-16T18:04:36Z)

## Block4-sch10-persons-demographic-migration-records.dta + Block51-sch10-Persons-usual-principal-activity-Records.dta

### Hypothesis 1 - dead end

- hypothesis: merge Block51-sch10-Persons-usual-principal-activity-Records.dta with Block4-sch10-persons-demographic-migration-records.dta on Key_prsn=key_prsn (expected 1:1)
- evidence: Questionnaire: Block 5.1 records principal activity for household members and takes serial number and age from Block 4.
- recorded: 2026-09-15T16:23:21Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block51-sch10-Persons-usual-principal-activity-Records.dta and Block4-sch10-persons-demographic-migration-records.dta on Key_prsn / key_prsn; dropped before any read: it duplicates an edge the shape search already found. (2026-09-15T16:23:21Z)

### Hypothesis 2 - dead end

- hypothesis: merge Block51-sch10-Persons-usual-principal-activity-Records.dta with Block4-sch10-persons-demographic-migration-records.dta on Key_prsn=key_prsn (expected 1:1)
- evidence: Questionnaire Block 5.1 says its serial number is “as in col. 1, bl. 4”; both labels identify person keys.
- recorded: 2026-09-16T18:04:36Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block51-sch10-Persons-usual-principal-activity-Records.dta and Block4-sch10-persons-demographic-migration-records.dta on Key_prsn / key_prsn; dropped before any read: it duplicates an edge the shape search already found. (2026-09-16T18:04:36Z)

## Block4-sch10-and-10dot1-Records-combined.dta + Block51-sch10-and-10dot1-Records-combined.dta

### Hypothesis 1 - dead end

- hypothesis: merge Block51-sch10-and-10dot1-Records-combined.dta with Block4-sch10-and-10dot1-Records-combined.dta on Key_prsn (expected 1:1)
- evidence: Questionnaire: Block 5.1 records principal activity for each household member, using the member serial from Block 4.
- recorded: 2026-09-15T16:23:21Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block51-sch10-and-10dot1-Records-combined.dta and Block4-sch10-and-10dot1-Records-combined.dta on Key_prsn / Key_prsn; dropped before any read: it duplicates an edge the shape search already found. (2026-09-15T16:23:21Z)

### Hypothesis 2 - dead end

- hypothesis: merge Block51-sch10-and-10dot1-Records-combined.dta with Block4-sch10-and-10dot1-Records-combined.dta on Key_prsn (expected 1:1)
- evidence: Questionnaire Block 5.1 references each member’s Block 4 serial number; Key_prsn uniquely identifies persons in both files.
- recorded: 2026-09-16T18:04:36Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block51-sch10-and-10dot1-Records-combined.dta and Block4-sch10-and-10dot1-Records-combined.dta on Key_prsn / Key_prsn; dropped before any read: it duplicates an edge the shape search already found. (2026-09-16T18:04:36Z)

## Block51-sch10-and-10dot1-Records-combined.dta + Block52-sch10-and-10dot1-Records-combined.dta

### Hypothesis 1 - dead end

- hypothesis: merge Block52-sch10-and-10dot1-Records-combined.dta with Block51-sch10-and-10dot1-Records-combined.dta on Key_Prsn=Key_prsn (expected m:1)
- evidence: Questionnaire: Block 5.2 is for Block 5.1 members and permits subsidiary status numbers I and II.
- recorded: 2026-09-15T16:23:21Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block52-sch10-and-10dot1-Records-combined.dta and Block51-sch10-and-10dot1-Records-combined.dta on Key_Prsn / Key_prsn; dropped before any read: it duplicates an edge the shape search already found. (2026-09-15T16:23:21Z)

### Hypothesis 2 - dead end

- hypothesis: merge Block52-sch10-and-10dot1-Records-combined.dta with Block51-sch10-and-10dot1-Records-combined.dta on Key_Prsn=Key_prsn (expected m:1)
- evidence: Questionnaire Block 5.2 covers persons flagged in Block 5.1 and provides subsidiary status numbers I and II.
- recorded: 2026-09-16T18:04:36Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block52-sch10-and-10dot1-Records-combined.dta and Block51-sch10-and-10dot1-Records-combined.dta on Key_Prsn / Key_prsn; dropped before any read: it duplicates an edge the shape search already found. (2026-09-16T18:04:36Z)

## Block4-sch10-persons-demographic-migration-records.dta + Block53-sch10-Persons-daily-activity-time-disposition-Records.dta

### Hypothesis 1 - dead end

- hypothesis: merge Block53-sch10-Persons-daily-activity-time-disposition-Records.dta with Block4-sch10-persons-demographic-migration-records.dta on Key_PRSN=key_prsn (expected m:1)
- evidence: Questionnaire: Block 5.3 repeats activity rows and states its person serial number is “as in col. 1, bl. 4.”
- recorded: 2026-09-15T16:23:21Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block53-sch10-Persons-daily-activity-time-disposition-Records.dta and Block4-sch10-persons-demographic-migration-records.dta on Key_PRSN / key_prsn; measured overlap 0.00 is under 0.5; not used. (2026-09-15T16:23:21Z)

### Hypothesis 2 - dead end

- hypothesis: merge Block53-sch10-Persons-daily-activity-time-disposition-Records.dta with Block4-sch10-persons-demographic-migration-records.dta on Key_PRSN=key_prsn (expected m:1)
- evidence: Questionnaire Block 5.3 says person serial number is as in Block 4 and allows multiple activity rows.
- recorded: 2026-09-16T18:04:36Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block53-sch10-Persons-daily-activity-time-disposition-Records.dta and Block4-sch10-persons-demographic-migration-records.dta on Key_PRSN / key_prsn; measured overlap 0.00 is under 0.5; not used. (2026-09-16T18:04:36Z)

## Block4-sch10-and-10dot1-Records-combined.dta + Block53-sch10-and-10dot1-Records-combined.dta

### Hypothesis 1 - not yet run

- hypothesis: merge Block53-sch10-and-10dot1-Records-combined.dta with Block4-sch10-and-10dot1-Records-combined.dta on Key_prsn_slno=Key_prsn (expected m:1)
- evidence: Questionnaire: Block 5.3 repeats activity rows per person and references the Block 4 person serial number.
- recorded: 2026-09-15T16:23:21Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block53-sch10-and-10dot1-Records-combined.dta and Block4-sch10-and-10dot1-Records-combined.dta on Key_prsn_slno / Key_prsn; measured overlap 1.00, cardinality m:1; confirmed. (2026-09-15T16:23:21Z)

### Hypothesis 2 - not yet run

- hypothesis: merge Block53-sch10-and-10dot1-Records-combined.dta with Block4-sch10-and-10dot1-Records-combined.dta on Key_prsn_slno=Key_prsn (expected m:1)
- evidence: Questionnaire Block 5.3 links person serial numbers to Block 4; labels identify these columns as person keys.
- recorded: 2026-09-16T18:04:36Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block53-sch10-and-10dot1-Records-combined.dta and Block4-sch10-and-10dot1-Records-combined.dta on Key_prsn_slno / Key_prsn; measured overlap 1.00, cardinality m:1; confirmed. (2026-09-16T18:04:36Z)

## Block4-sch10-and-10dot1-Records-combined.dta + Block6-sch10-persons-unemployed-7daysweek-Records.dta

### Hypothesis 1 - not yet run

- hypothesis: merge Block6-sch10-persons-unemployed-7daysweek-Records.dta with Block4-sch10-and-10dot1-Records-combined.dta on Key_Prsn_slno=Key_prsn
- evidence: Metadata labels both columns as person locators; the Block 6 filename identifies person records.
- recorded: 2026-09-15T16:23:21Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block6-sch10-persons-unemployed-7daysweek-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta on Key_Prsn_slno / Key_prsn; measured overlap 1.00, cardinality m:1; confirmed. (2026-09-15T16:23:21Z)

### Hypothesis 2 - not yet run

- hypothesis: merge Block6-sch10-persons-unemployed-7daysweek-Records.dta with Block4-sch10-and-10dot1-Records-combined.dta on Key_Prsn_slno=Key_prsn
- evidence: Column labels call both fields person keys, but the excerpt does not explicitly state Block 6’s linkage.
- recorded: 2026-09-16T18:04:36Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block6-sch10-persons-unemployed-7daysweek-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta on Key_Prsn_slno / Key_prsn; measured overlap 1.00, cardinality m:1; confirmed. (2026-09-16T18:04:36Z)

## Block4-sch10-and-10dot1-Records-combined.dta + Block71-sch10-Persons-availability-for-work-Records.dta

### Hypothesis 1 - not yet run

- hypothesis: merge Block71-sch10-Persons-availability-for-work-Records.dta with Block4-sch10-and-10dot1-Records-combined.dta on Key_prsn_slno=Key_prsn
- evidence: Metadata labels both columns as person identifiers; the Block 7.1 filename identifies person records.
- recorded: 2026-09-15T16:23:21Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block71-sch10-Persons-availability-for-work-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta on Key_prsn_slno / Key_prsn; measured overlap 1.00, cardinality 1:1; confirmed. (2026-09-15T16:23:21Z)

### Hypothesis 2 - not yet run

- hypothesis: merge Block71-sch10-Persons-availability-for-work-Records.dta with Block4-sch10-and-10dot1-Records-combined.dta on Key_prsn_slno=Key_prsn
- evidence: Labels identify both columns as person identifiers; no supplied document explicitly states the relationship.
- recorded: 2026-09-16T18:04:36Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block71-sch10-Persons-availability-for-work-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta on Key_prsn_slno / Key_prsn; measured overlap 1.00, cardinality 1:1; confirmed. (2026-09-16T18:04:36Z)

## Block4-sch10-and-10dot1-Records-combined.dta + Block72-sch10-Persons-change-of-work-Records.dta

### Hypothesis 1 - not yet run

- hypothesis: merge Block72-sch10-Persons-change-of-work-Records.dta with Block4-sch10-and-10dot1-Records-combined.dta on Key_Prsn_slno=Key_prsn
- evidence: Metadata labels both columns as person identifiers; the Block 7.2 filename identifies person records.
- recorded: 2026-09-15T16:23:21Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block72-sch10-Persons-change-of-work-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta on Key_Prsn_slno / Key_prsn; measured overlap 1.00, cardinality 1:1; confirmed. (2026-09-15T16:23:21Z)

### Hypothesis 2 - not yet run

- hypothesis: merge Block72-sch10-Persons-change-of-work-Records.dta with Block4-sch10-and-10dot1-Records-combined.dta on Key_Prsn_slno=Key_prsn
- evidence: Labels identify both columns as person identifiers; no supplied document explicitly states the relationship.
- recorded: 2026-09-16T18:04:36Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block72-sch10-Persons-change-of-work-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta on Key_Prsn_slno / Key_prsn; measured overlap 1.00, cardinality 1:1; confirmed. (2026-09-16T18:04:36Z)

## Block4-sch10-and-10dot1-Records-combined.dta + Block8-sch10-Females-domestic-duties-Records.dta

### Hypothesis 1 - not yet run

- hypothesis: merge Block8-sch10-Females-domestic-duties-Records.dta with Block4-sch10-and-10dot1-Records-combined.dta on Key_Prsn_slno=Key_prsn
- evidence: Metadata supplies a person serial key in Block 8 and a person identifier in Block 4.
- recorded: 2026-09-15T16:23:21Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block8-sch10-Females-domestic-duties-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta on Key_Prsn_slno / Key_prsn; measured overlap 1.00, cardinality 1:1; confirmed. (2026-09-15T16:23:21Z)

### Hypothesis 2 - not yet run

- hypothesis: merge Block8-sch10-Females-domestic-duties-Records.dta with Block4-sch10-and-10dot1-Records-combined.dta on Key_Prsn_slno=Key_prsn
- evidence: Key_Prsn_slno is unique and person-shaped, but its label says household; the proposed link is therefore inferred.
- recorded: 2026-09-16T18:04:36Z
- source: the interpretation step; the static check measured it, and it does not count against the per-pair bound
- measured: the interpretation proposed merge of Block8-sch10-Females-domestic-duties-Records.dta and Block4-sch10-and-10dot1-Records-combined.dta on Key_Prsn_slno / Key_prsn; measured overlap 1.00, cardinality 1:1; confirmed. (2026-09-16T18:04:36Z)
