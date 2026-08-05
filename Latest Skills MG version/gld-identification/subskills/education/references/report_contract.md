# Education Report Contract

The report must be brief. It identifies the highest GLD `educat#` target that can
be safely mapped and the raw survey variables/conditions supporting it.

## Output Files

```text
<...>_GLD/Work/2 - Identification/education/
  [CCC]_[YYYY]_[SurveyName]_education_report.md
  [CCC]_[YYYY]_[SurveyName]_education_decision.json
```

## Report Shape

Use exactly this shape:

```markdown
# Education

Highest safe target: `educat#`

| educat# level | variable | condition | notes |
|---|---|---|---|
| target level/code | raw variable(s) | raw condition/code | short note |
```

Use one row per raw category or condition needed to construct the highest safe
`educat#` target. If no education mapping is defensible, write `none` as the
highest safe target and explain briefly in the table.

When selecting a lower-detail target despite the presence of a more detailed
education variable, briefly explain in the existing notes why the additional
detail could not be used after considering the other available education
variables.

## Example

```markdown
# Education

Highest safe target: `educat5`

| educat# level | variable | condition | notes |
|---|---|---|---|
| educat5 = 1 | edu_level | code 0 | No schooling. |
| educat5 = 2 | edu_level | code 1 | Some primary; primary completion not separable. |
| educat5 = 3 | edu_level | code 2 | Primary completed or some secondary. |
| educat5 = 4 | edu_level | code 3 | Secondary completed. |
| educat5 = 5 | edu_level | codes 4-6 | Post-secondary or tertiary. |
```

## JSON Sidecar

Use this shape:

```json
{
  "schema_version": "education-decision-draft-1",
  "highest_safe_target": "educat7|educat5|educat4|none",
  "rows": [
    {
      "educat_level": "educat5 = 1",
      "variable": "edu_level",
      "condition": "code 0",
      "notes": "No schooling."
    }
  ],
  "user_review_items": []
}
```

The assembled decision also records required_downstream_targets and derivation_chain. The deterministic contracts are: educat7 -> educat5 and educat4; educat5 -> educat4; educat4 and none have no further derivation. Conflicting supplied dependencies are rejected.


