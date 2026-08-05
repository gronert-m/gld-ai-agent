# GLD Identification Report Contract

The assembled identification report is a short human-validation packet. It
appends the survey-structure assessment and seven concept reports in a fixed
order. It remains the only human-review artifact for Step 2.

## Output Files

```text
<...>_GLD/Work/2 - Identification/
  [CCC]_[YYYY]_[SurveyName]_Identification_Report.md
  [CCC]_[YYYY]_[SurveyName]_Identification_Decisions.json
```

All per-concept files under `Work/2 - Identification/<concept>/` are likewise
prefixed with `[CCC]_[YYYY]_[SurveyName]_`.

## Report Structure

Use exactly these headings:

```markdown
# GLD Identification Report

## Survey Structure and Universe

## IDs

## Weights

## Geographic Significance

## Education

## Migration

## Industry and Occupation Classification

## lstatus

## User Review Items

## Reviewer Notes

## Review Approval
```

The `Reviewer Notes` section is the machine-parseable human-in-the-loop channel.
The assembler assigns one stable sequential id to every collected review item in
fixed concept order: `REV-001` through `REV-nnn`. The example below is one
instantiated item, not a single generic response block:

```markdown
### [REV-001] <topic>

- Decision:    <<< allowed decision 1 | allowed decision 2 | custom >>>
- Explanation: <<<  >>>
```

Do not change item ids or field names. When nothing needs flagging, write that no
issue-specific responses are required. Every report also contains an overall
`Review Approval` block; approval is required even when there are no review
items. `gld-identification-review` validates the completed report and writes
the approval JSON required by the automatic Step 3+ chain.

Each section should contain the compact table/report from the corresponding
subskill. Do not expand the report with long evidence summaries unless there is a
specific unresolved review item.

## JSON Sidecar

Use one object with one key per concept:

```json
{
  "schema_version": "gld-identification-draft-1",
  "survey": {"countrycode": "CCC", "year": 0, "survey": "SURVEY"},
  "survey_structure": {},
  "ids": {},
  "weights": {},
  "geo_significance": {},
  "education": {},
  "migration": {},
  "ind_occ_class": {},
  "lstatus": {},
  "user_review_items": [
    {
      "id": "REV-001",
      "concept": "education",
      "topic": "Highest safe education target",
      "question": "Should the target be educat7 or educat5?",
      "allowed_decisions": ["educat7", "educat5", "custom"]
    }
  ]
}
```

A concept object may also carry advisory `corpus_consulted` / `corpus_evidence`
fields when the corpus was consulted under doubt; see `corpus_learning.md`.
Validate the assembled sidecar against `identification_decisions.schema.json`.
Assembly fails when the survey-structure assessment or any of the seven concept
reports or decision sidecars is missing, and `--survey-json` is required.
