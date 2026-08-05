---
name: gld-identification
description: >-
  Stage 2 concept-identification layer for the GLD pipeline. Use after
  gld-metadata-comparison has been human-validated and before gld-harmonization
  writes code. Identifies key survey concepts and variables needed downstream:
  household/person IDs, survey weights, geographic significance, education
  mapping, migration inventory, ISIC/ISCO source classification family and
  version, and lstatus/ICLS logic. Produces short report contracts and JSON
  decision sidecars, then assembles them into one human-validation report. Does
  not write harmonization do-files.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

## Year/survey self-containment

This skill's review artifacts describe and instruct only the current
`[CCC]_[YYYY]_[SurveyName]` survey-year being processed. Do not write review
text, reviewer notes, lessons learned, or instructions that direct changes to
any other survey-year's files (a prior year, a later year, or a different
country) -- including prior-year do-files, crosswalks, or reports. If a review
surfaces a defect or lesson relevant to another survey-year, state it only as
an observation in this survey-year's own report; raising or fixing it in that
other survey-year is a separate, explicit request to the user, never an
automatic instruction embedded in this report.

# GLD Identification

Identify the key survey concepts needed before harmonization code is written.
This skill consumes the human-validated output from `gld-metadata-comparison` and
produces a human-validation packet for downstream `gld-harmonization`.

It does not write the harmonization do-file.

## Pipeline Position

```text
1. gld-metadata-comparison     data/metadata/documentation alignment + data schema
   HARD STOP: human validation
2. gld-identification          THIS SKILL: key concept decisions
   HARD STOP: human validation
3. gld-harmonization           write section code and mapping JSON
4. previous-harmonization review, when prior code exists
5. gld-single-year-validation
```

The process may later add steps between these stages. Treat the hard stops as
real handoffs, not informal suggestions.

## Subskills

| Concept | Subskill | Output |
|---|---|---|
| Household/person IDs | `subskills/ids` | `ids_report.md`, `ids_decision.json` |
| Survey weights | `subskills/weights` | `weights_report.md`, `weights_decision.json` |
| Geographic significance | `subskills/geo-significance` | `geo_significance_report.md`, `geo_significance_decision.json` |
| Education mapping | `subskills/education` | `education_report.md`, `education_decision.json` |
| Migration inventory | `subskills/migration` | `migration_report.md`, `migration_decision.json` |
| Industry/occupation classifications | `subskills/ind-occ-class` | `ind_occ_class_report.md`, `ind_occ_class_decision.json` |
| Labour status concept | `subskills/lstatus` | `lstatus_report.md`, `lstatus_decision.json` |

## Inputs

Use the accepted outputs from `gld-metadata-comparison`:

- `Work/1 - Metadata Comparison/[CCC]_[YYYY]_[SurveyName]_source_data_schema.json`
- variable names, labels, value labels, ranges, and missing codes
- questionnaire/data alignment outputs
- DDI/codebooks/reports/questionnaires and other metadata
- filled reviewer notes from the metadata report (`<<< ... >>>` items), consumed
  as overrides
- `Work/1 - Metadata Comparison/[CCC]_[YYYY]_[SurveyName]_Metadata_Review_Approval.json`
  produced by `gld-metadata-review`, with `status: approved`
- loaded/assembled data extracts created by the upstream process when a
  deterministic helper needs them

If the metadata-review approval artifact is missing, invalid, or not approved,
stop before running any concept subskill.

## Workflow

This `SKILL.md` is the top-level Step 2 orchestrator. Before reading source
evidence, verify the human gate:

```powershell
py gld-identification/scripts/check_metadata_review_approval.py `
  --approval-json "<...>_Metadata_Review_Approval.json" `
  --report "<...>_Metadata_Comparison.md" `
  --comparison-json "<...>_Metadata_Comparison.json"
```

Then:

1. Read the metadata-comparison outputs and identify which source files/units are
   in scope.
2. Before the seven concepts, record a compact survey-structure assessment:
   cross-sectional, repeated cross-sectional, panel, rotating panel, spell/job
   file, or mixed; periods present; stable identifiers versus record keys;
   intended population/age universe; and whether each period is independently
   representative. Use `supported`, `unsupported`, or `insufficient_evidence`
   when the available materials do not justify a stronger conclusion. Write
   `[CCC]_[YYYY]_[SurveyName]_survey_structure_report.md` and
   `[CCC]_[YYYY]_[SurveyName]_survey_structure_decision.json` directly under
   `Work/2 - Identification/`.
3. Run the seven subskills only to the level supported by available evidence.
   When several variables relate to the same concept, consider whether they
   provide complementary detail, routing, interpretation, or validation before
   selecting among them as alternatives.
4. Write each compact report and JSON sidecar to its own folder under:

```text
<...>_GLD/Work/2 - Identification/
```

All output filenames are prefixed with `[CCC]_[YYYY]_[SurveyName]_`.

5. Assemble the survey-structure assessment and seven reports into one packet:

```text
<...>_GLD/Work/2 - Identification/[CCC]_[YYYY]_[SurveyName]_Identification_Report.md
<...>_GLD/Work/2 - Identification/[CCC]_[YYYY]_[SurveyName]_Identification_Decisions.json
```

6. Stop for human validation. Run `gld-identification-review` on the completed
   report. The automatic Step 3+ chain requires its approved handoff artifact.

## Output Contract

See `references/report_contract.md` for the assembled report shape. Use
`scripts/assemble_identification_report.py` to concatenate the individual reports
and JSON sidecars into the validation packet. Every concept that raises an issue
must follow `references/review_item_contract.md`.

The assembled report is always the single human-review artifact. Collect every
issue from survey structure and the seven concepts into one stable sequential
`REV-nnn` list with one response block per item and one final approval block,
matching the Step 1 item-by-item review process.

## Corpus Learning (Advisory)

When a concept decision would otherwise be low-confidence, a subskill MAY consult
the published GLD corpus read-only to understand the range of past codings, using
`scripts/query_corpus_by_tag.py` (canonical latest version per survey only). This
is advisory, never authority: it never overrides survey evidence and never copies
a prior decision. Any corpus-informed decision sets `corpus_consulted: true`,
records `corpus_evidence`, and raises a `user_review_items` entry for human
validation. See `references/corpus_learning.md`. `gld-harmonization` (Step 3) does
not use the corpus.

