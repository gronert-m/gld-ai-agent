# Migration Report Contract

The report must be brief. It identifies whether migration information exists, the
reference time frame, and the raw variables/questions involved.

## Output Files

```text
<...>_GLD/Work/2 - Identification/migration/
  [CCC]_[YYYY]_[SurveyName]_migration_report.md
  [CCC]_[YYYY]_[SurveyName]_migration_decision.json
```

## Report Shape

Use exactly this shape:

```markdown
# Migration

Questionnaire/documentation section: yes/no/unclear
Released variables: yes/no/unclear
Harmonization availability: supported/unsupported/insufficient_evidence
Time frame: brief description

| variable | label/question | notes |
|---|---|---|
| raw variable | raw label or question wording | short note |

## migrated_binary / migrated_years

| target | variable | condition | notes |
|---|---|---|---|
| migrated_binary = 1 | raw variable | raw condition/code | short note |
| migrated_binary = 0 | raw variable | raw condition/code | short note |
| migrated_years | raw variable | years since latest migration | short note |
```

If there is no migration section, use empty table bodies and a short note.
Decide only `migrated_binary` and `migrated_years` in the decision table; leave
richer origin/category/reason coding to harmonization and human reviewer notes.

## Example

```markdown
# Migration

Questionnaire/documentation section: yes
Released variables: yes
Harmonization availability: supported
Time frame: last 5 years

| variable | label/question | notes |
|---|---|---|
| mig_01 | Lived in this locality five years ago? | Determines recent migration concept. |
| mig_02 | Previous district of residence | Origin geography for movers. |
```

## JSON Sidecar

Use this shape:

```json
{
  "schema_version": "migration-decision-draft-1",
  "questionnaire_section": "yes|no|unclear",
  "released_variables": "yes|no|unclear",
  "harmonization_availability": "supported|unsupported|insufficient_evidence",
  "time_frame": "brief description",
  "variables": [
    {
      "variable": "mig_01",
      "label_or_question": "Lived in this locality five years ago?",
      "notes": "Determines recent migration concept."
    }
  ],
  "decision_rows": [
    {
      "target": "migrated_binary = 1",
      "variable": "mig_01",
      "condition": "code 1",
      "notes": "Moved within reference window."
    },
    {
      "target": "migrated_years",
      "variable": "mig_03",
      "condition": "years since latest migration",
      "notes": "Only for migrants."
    }
  ],
  "user_review_items": []
}
```
