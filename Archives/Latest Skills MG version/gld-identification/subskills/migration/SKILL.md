---
name: gld-identification-migration
description: >-
  GLD identification subskill for determining whether a survey has a migration
  section, the migration reference time frame, and the raw migration variables
  and labels. Produces a compact report and JSON sidecar; does not write
  harmonization code.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# Migration Identification

Identify whether the survey contains a migration module or retained migration
questions. If it does, record the time frame, list the raw migration variables,
and produce decision tables for `migrated_binary` and `migrated_years`.

This subskill decides only `migrated_binary` and `migrated_years` as tabular
decision rows. It leaves the richer origin/category/reason coding to the later
migration harmonization subskill and to human reviewer notes.

## Scope

Determine only:

1. Whether a migration section or migration questions are present.
2. The reference time frame, for example since birth, ever, last N years, since a
   named year, previous residence, or unknown.
3. The raw variables that inquire about migration, preferably with labels or
   question wording.
4. The decision rows for `migrated_binary` (migrant yes/no) and `migrated_years`
   (years since latest migration), each as target | raw variable | condition |
   notes.

## Sources

Use the validated metadata-comparison outputs, questionnaire/codebook wording,
raw variable labels and value labels, and any survey reports or technical notes.

Official reference:

- GLD Migration manual: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Migration.md

## Decision Rules

- Do not infer a migration section from variable names alone; confirm from
  questionnaire, codebook, labels, or documentation.
- Keep the time-frame statement close to the questionnaire wording.
- If different migration questions use different time frames, list all relevant
  frames and identify which variables they apply to.
- Record questionnaire/documentation presence separately from released-data
  availability. A questionnaire section may exist even when no corresponding
  variables are released. In that case, identify the documented questions but
  mark harmonization availability as `unavailable` or `insufficient_evidence`.
- If no migration section exists in the available evidence, say so and leave the
  variable list empty. Do not interpret missing documentation as proof that the
  survey collected no migration information.
- Decide only `migrated_binary` and `migrated_years` here, as decision rows.
  Richer categories (origin, urban, reason) belong to harmonization and human
  reviewer notes.

## Corpus Learning (Advisory, When In Doubt)

If this decision would otherwise be `confidence: low` or raise a review item, you
MAY consult the GLD corpus read-only for the range of past codings:
`py gld-identification/scripts/query_corpus_by_tag.py --tag migrated_binary --country CCC --survey SURV`.
Never copy a prior decision; set `corpus_consulted: true`, record `corpus_evidence`,
and raise a review item. See `../../references/corpus_learning.md`.

## Output

Write:

```text
<...>_GLD/Work/2 - Identification/migration/
  [CCC]_[YYYY]_[SurveyName]_migration_report.md
  [CCC]_[YYYY]_[SurveyName]_migration_decision.json
```

Use `references/report_contract.md` for the exact compact report shape.
