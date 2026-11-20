---
name: gld-identification-ids
description: >-
  Decision helper for identifying the GLD household identifier (`hhid`) and
  person identifier (`pid`). Uses metadata and survey documentation to choose
  direct or constructed identifiers, then tests uniqueness with deterministic
  code. Part of the gld-identification skill.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# IDs (HHID And PID)

This subskill identifies identifiers and record structure needed before harmonization:

- `hhid`: household identifier
- `pid`: person identifier
- `record_key`: variables that uniquely identify an observation when `pid`
  legitimately repeats
- `period`: wave, visit, month, quarter, spell, or other repeated-record dimension

It does not decide weights, PSU, or strata. It records period variables only to
distinguish stable persons from unique observations.

## Manual Reference

Use the GLD Survey & ID module from the `worldbank/gld` GitHub repository as the
canonical source:

<https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Survey%20%26%20ID%20module.md>

## Evidence To Inspect

Use metadata and documentation from the accepted upstream steps:

- raw microdata variable names and labels
- DDI/codebook variable descriptions
- questionnaire rosters and household/member numbering
- survey reports and methodology notes
- file structure and module relationships when several files exist
- Stage 1 metadata comparison artifacts when available

These sources matter because identifiers also determine how files can be linked.

## Decision Hierarchy

Use this hierarchy for both `hhid` and `pid`:

1. **direct**: a variable is directly named or labelled as the household/person ID.
2. **documentation**: construct the ID from variables using logic explicitly stated
   in the documentation.
3. **deduced**: construct the ID from survey structure or methodology when the
   documentation supports the idea but not an exact formula. For example, in a
   two-stage sample, household ID may be EA/PSU plus within-EA household number.

Do not be overly deterministic. If the evidence is not sufficient, report the
uncertainty instead of forcing a construction.

## Validation Test

Use `scripts/id_uniqueness.py` to describe the chosen identifiers.

- Do not require `pid` to be unique. A stable person identifier should repeat
  when the same person appears across periods, visits, jobs, or spells.
- Test a separate `record_key` when row uniqueness matters. This commonly adds
  period, visit, job, or spell variables to `pid`.
- `hhid` is tested for uniqueness only when a household-level file is available.
  If only person-level data are available, `hhid` uniqueness is `NA` because the
  same household should appear on multiple person records.

Report nonmissingness, distinct IDs, repeated IDs, maximum records per ID, and
the share of records whose ID appears once. Interpret these statistics against
the documented survey structure; repetition is not itself a failure.

## Corpus Learning (Advisory, When In Doubt)

If this decision would otherwise be `confidence: low` or raise a review item, you
MAY consult the GLD corpus read-only for the range of past codings:
`py gld-identification/scripts/query_corpus_by_tag.py --tag hhid --country CCC --survey SURV`.
Never copy a prior decision; set `corpus_consulted: true`, record `corpus_evidence`,
and raise a review item. See `../../references/corpus_learning.md`.

## Outputs

Write both files to the survey Work area, preferably:

```text
<...>_GLD/Work/2 - Identification/ids/
  [CCC]_[YYYY]_[SurveyName]_ids_report.md
  [CCC]_[YYYY]_[SurveyName]_ids_decision.json
```

See `references/report_contract.md` for the short report structure and compact
JSON sidecar fields.

## Common Pitfalls

- Do not add a period variable to `pid` merely to force uniqueness; preserve the
  stable person key and report a separate unique `record_key`.
- Do not mark `hhid` invalid just because it repeats in a person-level file.
- Do not construct IDs from sampling variables unless the documentation or survey
  structure supports that logic.
- Do not hide uncertainty. Use `direct`, `documentation`, or `deduced`, and add a
  short note when the logic is not obvious.


