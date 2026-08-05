# lstatus Report Contract

The lstatus report should answer two questions:

1. Which ICLS employment concept is encoded by the survey?
2. Which raw variables and conditions map to GLD `lstatus`?

## Output Files

```text
<...>_GLD/Work/2 - Identification/lstatus/
  [CCC]_[YYYY]_[SurveyName]_lstatus_report.md
  [CCC]_[YYYY]_[SurveyName]_lstatus_decision.json
```

## Report Structure

Use exactly these headings:

```markdown
# lstatus Decision Report

## ICLS Decision

## 7-Day lstatus Coding

## 12-Month lstatus Coding

## User Review Items
```

## ICLS Decision

Keep this short:

- ICLS version: `ICLS-13`, `ICLS-19`, `mixed`, or `unclear`.
- Encoded concept: one sentence.
- Defining variables: raw variable names.
- Question wording / labels: quote or paraphrase the decisive wording.
- Confidence: `high`, `medium`, or `low`.

## 7-Day lstatus Coding

Use one table:

| lstatus | variable | condition | notes |
|---:|---|---|---|
| 1 | `s3q1` | code 1 | Paid employment binary. |
| 1 | `s3q6` | code 1 | Has job/business and will return within 3 months. |
| 1 | `s3q7` | code 1 | Return is 3+ months but person is still paid. |
| 2 | `s4q1`, `s4q2` | searched and available | Unemployed only if not already employed. |
| 3 | fallback | not employed and not unemployed | In-scope residual. |

Rules:

- Use `lstatus` values `1`, `2`, and `3` only.
- Use one row per variable-condition assignment.
- Repeat a variable if different values map to different statuses.
- Keep notes short and operational.

## 12-Month lstatus Coding

Use the same table only if the survey supports a 12-month `lstatus` decision.
If not, write one sentence explaining why it is not coded or why user guidance is
needed.

## User Review Items

List only unresolved issues. If none, write `None`.

## JSON Sidecar

Use the same information in machine-readable form:

```json
{
  "schema_version": "lstatus-decision-draft-1",
  "survey": {"countrycode": "CCC", "year": 0, "survey": "SURVEY"},
  "icls_decision": {
    "version": "ICLS-19",
    "encoded_concept": "Employment excludes own-use production unless production is mainly for sale/barter.",
    "variables": ["s3q1", "s3q4"],
    "wording": [
      {"variable": "s3q4", "text": "Were the products mainly for sale or barter?"}
    ],
    "confidence": "high",
    "note": "Market-orientation question separates own-use production from employment."
  },
  "lstatus_7day": [
    {
      "lstatus": 1,
      "variable": "s3q1",
      "condition": "code 1",
      "notes": "Worked for pay/profit in the last 7 days."
    },
    {
      "lstatus": 2,
      "variable": "s4q1; s4q2",
      "condition": "searched and available, if not employed",
      "notes": "Unemployment branch after employment has been assigned."
    },
    {
      "lstatus": 3,
      "variable": "fallback",
      "condition": "not employed and not unemployed",
      "notes": "In-scope residual."
    }
  ],
  "lstatus_12month": [],
  "user_review_items": []
}
```



