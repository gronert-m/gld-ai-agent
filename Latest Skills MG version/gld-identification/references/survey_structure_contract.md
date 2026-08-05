# Survey Structure Contract

Write these files directly under `Work/2 - Identification/`:

```text
[CCC]_[YYYY]_[SurveyName]_survey_structure_report.md
[CCC]_[YYYY]_[SurveyName]_survey_structure_decision.json
```

Use this report shape:

```markdown
# Survey Structure and Universe

| element | decision | evidence/status | downstream note |
|---|---|---|---|
| structure | cross-sectional / repeated cross-sectional / panel / rotating panel / spell-job / mixed / unclear | supported / unsupported / insufficient_evidence | short note |
| periods | variable and values / none / unclear | status | short note |
| representation | independently representative by period / other / unclear | status | short note |
| universe | documented population and age / unclear | status | short note |

## User Review Items
```

The JSON sidecar uses:

```json
{
  "schema_version": "survey-structure-draft-1",
  "structure": "panel",
  "period_variables": ["quarter"],
  "periods_present": ["1", "2", "3", "4"],
  "independently_representative_by_period": "yes|no|unclear",
  "population_universe": "persons age 15+",
  "evidence_status": "supported|unsupported|insufficient_evidence",
  "harmonizer_note": "Preserve repeated person-period records.",
  "user_review_items": []
}
```

Do not create a separate approval workflow. The assembler collects these review
items into the same consolidated Step 2 report as the seven concept sections.
