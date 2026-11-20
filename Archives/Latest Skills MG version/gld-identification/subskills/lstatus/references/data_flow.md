# lstatus Data Flow

The lstatus subskill runs after metadata comparison and before downstream
harmonization code is written.

## Inputs

Use the loaded metadata and documentation, not only the data values:

- variable names, labels, and value labels
- questionnaire wording and skip patterns
- DDI/codebook text
- survey reports and methodology notes
- any source derived labour-status or labour-force-status variables

## Output Handoff

The report and JSON are decision artifacts. They tell downstream harmonization
which variables and conditions to apply; they do not modify the do-file.

Recommended location:

```text
<...>_GLD/Work/2 - Identification/lstatus/
  [CCC]_[YYYY]_[SurveyName]_lstatus_report.md
  [CCC]_[YYYY]_[SurveyName]_lstatus_decision.json
```

## Steps

1. Identify the labour-module universe and `minlaborage` if available.
2. Find all current/7-day work, temporary absence, job attachment, job search,
   availability, and future-starter questions.
3. Inspect agriculture, own-use production, sale/barter, and household business
   questions to decide the ICLS concept.
4. Fill the 7-day `lstatus` condition table in branch order.
5. Inspect 12-month questions and fill the annual table only if the survey
   supports it.
6. Validate the JSON handoff with `scripts/lstatus_decision_check.py`.



