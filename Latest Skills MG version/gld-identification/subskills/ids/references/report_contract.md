# IDs Report Contract

The IDs report should answer the identification questions for `hhid`, stable
`pid`, and, when records repeat, `record_key` and `period`:

1. Which raw variable(s) were chosen?
2. What logic was used: `direct`, `documentation`, or `deduced`?
3. What do nonmissingness, repetition, and record-key uniqueness show?
4. Is user review needed?

## Output Files

```text
<...>_GLD/Work/2 - Identification/ids/
  [CCC]_[YYYY]_[SurveyName]_ids_report.md
  [CCC]_[YYYY]_[SurveyName]_ids_decision.json
```

## Report Structure

Use exactly these headings:

```markdown
# Identification Decision Report

## Summary

## HHID

## PID

## Record Key and Repetition

## User Review Items
```

## Summary

Use one compact table:

| Identifier | Chosen variable(s) | Logic | Repetition / uniqueness | Assessed on | Confidence | Review? |
|---|---|---|---|---|---|---|
| `hhid` | `ea` + `hhnum` / none | direct / documentation / deduced | 100.0% / NA | household file / NA | high / medium / low | yes / no |
| `pid` | `person_id` / none | direct / documentation / deduced | stable; repeats / unique / unclear | person file | high / medium / low | yes / no |
| `record_key` | `person_id + wave` / none | direct / documentation / deduced | 100.0% / NA | person file | high / medium / low | yes / no |

## HHID

Keep to bullets:

- Chosen variable(s): `name` / `var1 + var2` / `none`.
- Logic: `direct`, `documentation`, or `deduced`.
- Uniqueness: percent from `id_uniqueness.py`, or `NA` if not assessable.
- Assessed on: file or extract used for the test.
- Note: one or two sentences.

## PID

Use the same fields as `hhid`, but state whether repetition is expected and why.

## Record Key and Repetition

State the period variable and unique record key, if relevant. Add a concise
downstream note telling the harmonizer to preserve stable IDs and how to identify
unique person-period, visit, job, or spell records.

## User Review Items

List only unresolved issues. If none, write `None`.

## JSON Sidecar

Use the same fields in machine-readable form:

```json
{
  "schema_version": "ids-decision-draft-1",
  "survey": {"countrycode": "CCC", "year": 0, "survey": "SURVEY"},
  "hhid": {
    "chosen_variables": ["ea", "hhnum"],
    "logic": "documentation",
    "uniqueness_percent": 100.0,
    "assessed_on": "household_file",
    "assessable": true,
    "confidence": "high",
    "note": "Documentation says household number is unique within EA."
  },
  "pid": {
    "chosen_variables": ["person_id"],
    "logic": "direct",
    "uniqueness_percent": 100.0,
    "assessed_on": "person_file",
    "assessable": true,
    "confidence": "high",
    "repetition_expected": false,
    "note": "Variable label identifies it as the person identifier."
  },
  "record_key": {
    "chosen_variables": ["person_id", "wave"],
    "uniqueness_percent": 100.0,
    "assessed_on": "person_file",
    "assessable": true,
    "note": "Unique person-wave observation key."
  },
  "period": {"variable": "wave", "type": "wave"},
  "harmonizer_note": "Preserve stable pid; use pid plus wave for unique records.",
  "user_review_items": []
}
```
