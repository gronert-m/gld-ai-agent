# GLD AI Agent Architecture Specification

## Purpose

This document defines the first-pass architecture for GLD AI agents that assist with survey harmonization and validation. The design is intentionally modular so later GLD documentation, such as master-folder file naming conventions, can be added as references without changing the core agent structure.

## Core Principles

- Keep harmonization and validation as separate agent responsibilities.
- Treat `GLD_Dictionary_v01.xlsx` as authoritative for variable names, labels, value labels, and variable order.
- Treat the markdown manual files as procedural guidance for coding rules, edge cases, and interpretation.
- Flag differences between the Excel dictionary and markdown manual files for human review.
- Do not require humans in the loop during an agent run. Agents should make the best defensible decision, record uncertainty, and emit issues for review or a later iteration.
- Use Python as the default orchestration language.
- Generate Stata harmonization code and execute it through `C:/Program Files/Stata18/StataMP-64.exe`.
- Store generated Stata harmonization code in `Programs`.
- Store harmonized outputs in `Data/Harmonized`.
- Store AI working logs, generated orchestration files, scratch artifacts, and review reports under `Work/ai`.

## Agent Families

Each GLD module should have two separate skills or agents:

- Harmonization agent: infers source-variable mappings, writes orchestration code, generates Stata code, executes Stata, and records structured mapping uncertainty.
- Validation agent: independently checks harmonized outputs against dictionary and manual expectations, classifies failures, and writes structured validation and issue logs.

The harmonization agent may understand validation logic so it can make sensible coding choices, but deterministic checks belong to the validation agent.

## Initial Skill Set

Recommended initial skills:

- `gld-harmonize-survey-id`
- `gld-validate-survey-id`
- `gld-harmonize-geography`
- `gld-validate-geography`
- `gld-harmonize-demography`
- `gld-validate-demography`
- `gld-harmonize-education`
- `gld-validate-education`
- `gld-harmonize-migration`
- `gld-validate-migration`
- `gld-harmonize-labor`
- `gld-validate-labor`

Labor should be implemented as one harmonization skill and one validation skill, with internal references split by topic rather than separate top-level skills.

## Labor Reference Split

The Labor module is large and internally repetitive. Use one Labor skill with references such as:

- `status_7day.md`
- `primary_job_7day.md`
- `secondary_job_7day.md`
- `earnings_hours_7day.md`
- `status_12month.md`
- `primary_job_12month.md`
- `secondary_job_12month.md`
- `earnings_hours_12month.md`
- `crosswalks_industry_occupation.md`
- `labor_validation_checks.md`

## Survey Folder Assumption

For each altered GLD survey folder:

```text
[COUNTRY]_[YEAR]_[SURVNAME]_V01_M_V01_A_GLD/
  Data/
    Harmonized/
    Additional Data/
  Doc/
    Questionnaires/
    Technical/
  Programs/
  Work/
```

The AI process should use:

```text
Work/
  ai/
    logs/
      mapping/
      validation/
      issues/
    generated/
      orchestration/
      stata_fragments/
    scratch/
    reports/
```

## Runtime Responsibilities

### Harmonization Agent

The harmonization agent should:

1. Read the GLD dictionary and relevant module manual reference.
2. Inspect available data files, codebooks, questionnaires, and technical documents.
3. Infer source variables for GLD variables where possible.
4. Generate Python orchestration code in `Work/ai/generated/orchestration`.
5. Generate Stata harmonization code in `Programs`.
6. Execute Stata through `C:/Program Files/Stata18/StataMP-64.exe`.
7. Write harmonized data to `Data/Harmonized`.
8. Write a mapping and uncertainty log to `Work/ai/logs/mapping`.
9. Write issue records to `Work/ai/logs/issues`.

The harmonization agent should not stop for ambiguity. It should record uncertainty and continue.

### Validation Agent

The validation agent should:

1. Read the GLD dictionary and relevant module manual reference.
2. Inspect harmonized data in `Data/Harmonized`.
3. Run deterministic checks on variable presence, type, value ranges, missingness, skip-pattern consistency, and cross-variable consistency.
4. Compare variable order and labels against `GLD_Dictionary_v01.xlsx`.
5. Emit validation logs to `Work/ai/logs/validation`.
6. Emit issue logs to `Work/ai/logs/issues`.
7. Recommend whether to update source mapping, generated Stata code, documentation notes, or request human decision in a later review cycle.

## Mapping Log Schema

Canonical format: CSV.

Human-facing export: XLSX.

Recommended columns:

```text
run_id
module
gld_variable
data_vars
questionnaire_refs
technical_doc_refs
confidence
status
notes
code_location
needs_user_decision
issue_id
```

Recommended `confidence` values:

```text
direct
inferred
not_done
```

Recommended `status` values:

```text
coded
coded_with_assumption
missing_in_data
missing_in_questionnaire
blocked_by_ambiguity
needs_review
```

## Validation Log Schema

Canonical format: CSV.

Human-facing export: XLSX.

Recommended columns:

```text
run_id
module
gld_variable
check_id
severity
check_result
observed
expected
affected_n
affected_share
likely_cause
recommended_action
issue_id
```

Recommended `severity` values:

```text
error
warning
info
```

Recommended `check_result` values:

```text
passed
failed
not_applicable
not_run
```

## Issue Log Schema

Canonical format: CSV.

Human-facing export: XLSX.

Recommended columns:

```text
issue_id
run_id
module
gld_variable
source
severity
status
summary
details
agent_recommendation
human_response
attachments
next_action
created_at
updated_at
```

Recommended `source` values:

```text
harmonization
validation
dictionary_manual_diff
runtime_error
human_feedback
```

Recommended `status` values:

```text
open
resolved
accepted_assumption
requires_data_update
requires_code_update
requires_documentation_update
deferred
```

## Example Harmonization Record

```text
run_id,module,gld_variable,data_vars,questionnaire_refs,technical_doc_refs,confidence,status,notes,code_location,needs_user_decision,issue_id
2026-06-03T120000,Geography,urban,area_type,HH Q3,,direct,coded,"Raw codes 1 urban and 2 rural mapped to GLD 1/0.",Programs/geography.do,false,
2026-06-03T120000,Education,educat_orig,"EDU_03; EDU_04","Education Q3/Q4",,inferred,coded_with_assumption,"Union of current and past attendance variables.",Programs/education.do,false,
2026-06-03T120000,Labor,icls_v,"questionnaire skip pattern","Labor section S2",,inferred,coded_with_assumption,"Own-use production is routed away from employment questions; treated as ICLS-19.",Programs/labor.do,true,ICLS001
```

## Example Validation Record

```text
run_id,module,gld_variable,check_id,severity,check_result,observed,expected,affected_n,affected_share,likely_cause,recommended_action,issue_id
2026-06-03T120000,Geography,urban,GEO_URBAN_RANGE,error,failed,"values: 0,1,2","0/1/missing only",124,0.03,"Semi-urban left as 2","Map semi-urban to urban unless documentation says otherwise.",GEO001
```

## Dictionary and Manual Diffing

Agents should compare dictionary and manual sources for:

- variable presence;
- variable spelling;
- variable order;
- value labels;
- allowed values;
- required type;
- reference-period wording.

Differences should not silently change generated code. They should be logged as `dictionary_manual_diff` issues.

Known example to check in future implementation:

- `Labor.md` contains `industry_isic_2_year` in one heading, while the surrounding pattern and overview suggest `industrycat_isic_2_year`.

## Open Design Items

- Exact file naming conventions inside `_V01_M` master folders.
- Exact naming convention for generated Stata files in `Programs`.
- Whether each module writes a separate harmonized dataset or updates one shared harmonized file.
- Whether validation should run after each module or after all modules.
- How human email responses and attachments will be converted into structured issue-log updates.
- Whether the issue log should be one survey-level file or one file per module plus a combined export.

