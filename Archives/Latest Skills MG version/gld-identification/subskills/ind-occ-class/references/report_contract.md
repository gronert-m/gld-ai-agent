# Classification Report Contract

The classification report should answer these questions, once for ISIC/industry
and once for ISCO/occupation:

1. Which raw variable was chosen, if any?
2. Is it believed to be in the ISIC/ISCO family?
3. If yes, which version?
4. What documentation supports that decision?
5. When documentation is silent, what distinct-code and observation-weighted
   proximity scores result for each plausible ISIC/ISCO revision?

## Output Files

```text
<...>_GLD/Work/2 - Identification/ind-occ-class/
  [CCC]_[YYYY]_[SurveyName]_ind_occ_class_report.md
  [CCC]_[YYYY]_[SurveyName]_ind_occ_class_decision.json
```

The matcher uses cached helper files in `reference/` and observed-code extracts
in `intermediate/`.

## Report Structure

Use exactly these headings:

```markdown
# Classification Decision Report

## Summary

## ISIC / Industry

## ISCO / Occupation

## User Review Items
```

## Summary

Use one compact table:

| Area | Chosen variable | Documented family | Proposed family/version | Proximity scores | Evidence basis | Confidence | Review? |
|---|---|---|---|---|---|---|---|
| ISIC / Industry | named classification / none | ISIC / national / unclear | `isic_4` / unresolved | distinct and weighted scores | documentation / proximity / mixed | high / medium / low | yes / no |
| ISCO / Occupation | named classification / none | ISCO / national / unclear | `isco_2008` / unresolved | distinct and weighted scores | documentation / proximity / mixed | high / medium / low | yes / no |

## ISIC / Industry

Keep to bullets:

- Chosen variable: `name` or `none`.
- Family decision: yes, no, unclear, or not applicable.
- Version: `isic_2`, `isic_3`, `isic_3.1`, `isic_4`, or `null`.
- Proximity scores: candidate transform and revision, distinct matched/tested and
  percent, plus observation-weighted matched/tested and percent when counts exist.
- Evidence basis: documentation, proximity, or mixed.
- Crosswalk: not needed, needed, provided, or not applicable.
- Note: one or two sentences.

## ISCO / Occupation

Same fields as ISIC, with version limited to `isco_1968`, `isco_1988`,
`isco_2008`, or `null`.

## User Review Items

List only unresolved issues. If none, write `None`.

## JSON Sidecar

Use the same fields in machine-readable form:

```json
{
  "schema_version": "ind-occ-class-decision-draft-1",
  "survey": {"countrycode": "CCC", "year": 0, "survey": "SURVEY"},
  "industry": {
    "chosen_variable": "raw_industry",
    "family_decision": "yes",
    "recommended_version": "isic_4",
    "documented_classification": null,
    "evidence_basis": "proximity",
    "best_candidate": "zero_pad_4",
    "distinct_codes_matched": 85,
    "distinct_codes_tested": 85,
    "match_percent": 100.0,
    "cases_matched": 1000,
    "cases_tested": 1000,
    "weighted_match_percent": 100.0,
    "crosswalk_status": "not_needed",
    "confidence": "high",
    "note": "Short rationale."
  },
  "occupation": {
    "chosen_variable": "raw_occupation",
    "family_decision": "yes",
    "recommended_version": "isco_2008",
    "best_candidate": "three_digits_plus_trailing_0",
    "distinct_codes_matched": 120,
    "distinct_codes_tested": 120,
    "match_percent": 100.0,
    "crosswalk_status": "not_needed",
    "confidence": "high",
    "note": "Short rationale."
  },
  "user_review_items": []
}
```
