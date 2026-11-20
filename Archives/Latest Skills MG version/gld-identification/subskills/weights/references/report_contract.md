# Weights Report Contract

The weights report should answer five questions for each chosen weight mapping:

1. Which raw variable was chosen?
2. Which GLD variable does it map to: `weight`, `weight_q`, or `weight_m`?
3. What is its purpose and population universe?
4. What expanded population does it produce overall and by period?
5. When applicable, how does that compare with WDI total and WDI 15+ population?

## Output Files

```text
<...>_GLD/Work/2 - Identification/weights/
  [CCC]_[YYYY]_[SurveyName]_weights_report.md
  [CCC]_[YYYY]_[SurveyName]_weights_decision.json
  intermediate/weights_check_input.csv
```

The CSV is a small extract from the already-loaded survey data. It is not a new
raw source file; it is the reproducible input used by
`scripts/weight_population_check.py`.

## Report Structure

Use exactly these headings:

```markdown
# Weights Decision Report

## Summary

## Weight Decisions

## User Review Items
```

## Summary

Use one compact table:

| Raw variable | Purpose | Maps to | Logic | Expanded population / periods | WDI comparison | Confidence | Notes |
|---|---|---|---|---|---|---|---|
| `wgt_q` | cross-sectional person weight | `weight_q` | direct | Q1: 1,000,000; Q2: 1,010,000 | applicable; closer to WDI total | high | Quarterly source weight. |
| `panel_wgt` | longitudinal panel weight | none pending review | documentation | Wave 1: 500,000 | not applicable | medium | Not a population expansion weight. |

## Weight Decisions

Keep to bullets for each mapping:

- Raw variable: `name` or `none`.
- Maps to: `weight`, `weight_q`, or `weight_m`.
- Logic: `direct`, `documentation`, or `deduced`.
- Purpose and universe: documented weight purpose, unit, age, and coverage.
- Transformation: as-is or another documented rule (`scale_divisor` in the script/JSON); never divide by periods mechanically.
- Period sums: one per period when the file is stacked.
- Expanded population: sum from `weight_population_check.py`.
- WDI comparison: when applicable, total population, 15+ population, and which
  comparator is closer; otherwise `not_applicable` with the reason.
- Note: one or two sentences.

## User Review Items

List only unresolved issues. If none, write `None`.

## JSON Sidecar

Use the same fields in machine-readable form:

```json
{
  "schema_version": "weights-decision-draft-1",
  "survey": {"countrycode": "CCC", "year": 0, "survey": "SURVEY"},
  "wdi": {
    "total_population": 1020000,
    "population_15plus": 650000,
    "source": "World Bank WDI API"
  },
  "weights": [
    {
      "raw_variable": "wgt_q",
      "target": "weight_q",
      "logic": "direct",
      "purpose": "cross_sectional",
      "universe": "persons age 15+",
      "scale_divisor": 1,
      "expanded_population": 1000000,
      "period_sums": [],
      "comparison_applicable": true,
      "pct_diff_wdi_total": -1.96,
      "pct_diff_wdi_15plus": 53.85,
      "closer_to": "wdi_total",
      "confidence": "high",
      "note": "Quarterly expansion weight identified by label."
    }
  ],
  "user_review_items": []
}
```
