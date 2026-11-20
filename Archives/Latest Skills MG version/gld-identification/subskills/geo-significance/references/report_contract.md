# Geographic Significance Report Contract

The report must be brief. It identifies the survey significance level and the raw
survey variables that code it.

## Output Files

```text
<...>_GLD/Work/2 - Identification/geo-significance/
  [CCC]_[YYYY]_[SurveyName]_geo_significance_report.md
  [CCC]_[YYYY]_[SurveyName]_geo_significance_decision.json
```

## Report Shape

Use exactly this shape:

```markdown
# Geographic Significance

| level/domain | status | raw_variable(s) | evidence | notes |
|---|---|---|---|---|
| ISO3 or level/domain | representative / published / stratifier / available / insufficient_evidence | raw variable names or none | source type | short note |
```

## Examples

National only:

```markdown
# Geographic Significance

| significance_level | raw_variable(s) | notes |
|---|---|---|
| BOL | none | Nationally representative only. |
```

Province by urban/rural:

```markdown
# Geographic Significance

| significance_level | raw_variable(s) | notes |
|---|---|---|
| subnatid1 + urban/rural | region, area | Report tables are published by region and urban/rural. |
```

Contradictory documentation:

```markdown
# Geographic Significance

| significance_level | raw_variable(s) | notes |
|---|---|---|
| subnatid2 | district | Methodology says state; report tables and introduction present district results, so report evidence is used. |
```

## JSON Sidecar

Use this shape:

```json
{
  "schema_version": "geo-significance-draft-1",
  "significance_level": "ISO3 or level/domain",
  "raw_variables": ["var1", "var2"],
  "domain_rows": [],
  "evidence_basis": "report_tables|report_text|methodology|other_documentation|manual_review",
  "notes": "short note",
  "user_review_items": []
}
```

For national-only surveys, use the ISO3 country code as `significance_level` and
an empty `raw_variables` array.
