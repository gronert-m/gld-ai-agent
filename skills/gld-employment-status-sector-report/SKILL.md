---
name: gld-employment-status-sector-report
description: Use when adding or recreating the employment-status and sector section of a GLD intake/report Markdown file. Produces raw-code mapping tables for `empstat` and `ocusec`, including primary and secondary job variables when available.
---

# GLD Employment Status And Sector Report

## Purpose

Create a concise, human-readable report section explaining how raw employment status and employer/sector ownership categories map to GLD `empstat` and `ocusec`.

This skill documents the evidence behind the mapping. It does not replace GLD label protection or harmonization coding rules. Use `gld_label_protection` when editing do-files so standard GLD labels are not rewritten.

## Placement

Add the section after `# Labor status` and before `# Industry and occupation classifications`.

Use this top-level heading:

```markdown
# Employment status and sector
```

Then include exactly:

```markdown
## Employment status
## Sector of activity
```

## Required evidence

Use questionnaire and raw data together.

Collect:

- raw main-job employment-status variable
- raw secondary-job employment-status variable, if present
- raw main-job sector/ownership variable
- raw secondary-job sector/ownership variable, if present
- raw variable labels and value labels
- questionnaire wording for employment status and sector/ownership questions, if available
- universe restrictions, such as employed only or secondary-job holders only
- do-file coding only as a comparison/check

All counts should be unweighted unless the user explicitly asks otherwise.

If raw categories, value labels, questionnaire wording, or codebook labels are not in English, preserve the original wording and add a separate English translation in the report. For mapping tables, add the English translation column immediately after the original raw-label column. This is the only permitted extra column when the table format says to use exactly the listed columns.

## Section 1: Employment status

Start with a short paragraph describing the raw source and universe.

The paragraph must answer:

- Which raw variable(s) map to `empstat`?
- Is the mapping for main job only, secondary job only, or both?
- Is the universe employed respondents only?
- Are any categories corrected using another variable, such as local-unit employee count or incorporation status?

Then provide the mapping table.

Use exactly these columns:

```markdown
| Raw empstat variable | Raw variable code | Raw variable label | GLD `empstat` mapping |
|---|---|---|---|
```

Rules:

- Include one row for every raw category used to construct `empstat`.
- If main and secondary job use separate raw variables with the same labels, include both variable names or state in the paragraph that the secondary variable follows the same mapping.
- Use the raw value label wording, translated to English if necessary.
- Map to GLD `empstat` labels, not just numbers, unless the user asks for numeric-only output.
- If a raw category requires a condition or correction, state that in the mapping cell.
- If a raw category is set to missing or unresolved, say so explicitly.

Use GLD `empstat` labels:

- `1 Paid employee`
- `2 Non-paid employee`
- `3 Employer`
- `4 Self-employed`
- `5 Other, workers not classifiable by status`

## Section 2: Sector of activity

Start with a short paragraph describing the raw source and universe.

The paragraph must answer:

- Which raw variable(s) map to `ocusec`?
- Is the mapping for main job only, secondary job only, or both?
- Does the questionnaire or value label distinguish public, private, state-owned, NGO, international organization, foreign embassy, or other ownership?
- Are public and state-owned distinguishable, or are they combined?

Then provide the mapping table.

Use exactly these columns:

```markdown
| Raw ocusec variable | Raw variable code | Raw variable label | GLD `ocusec` mapping |
|---|---|---|---|
```

Rules:

- Include one row for every raw category used to construct `ocusec`.
- If main and secondary job use separate raw variables with the same labels, include both variable names or state in the paragraph that the secondary variable follows the same mapping.
- Use the raw value label wording, translated to English if necessary.
- Map to GLD `ocusec` labels, not just numbers, unless the user asks for numeric-only output.
- If categories such as NGO, foreign embassy, or international organization are grouped with private, say so.
- If a raw category is set to missing or unresolved, say so explicitly.

Use GLD `ocusec` labels:

- `1 Public Sector, Central Government, Army`
- `2 Private, NGO`
- `3 State owned`
- `4 Public or State-owned, but cannot distinguish`

## Quality checks before writing

Before adding the section, verify:

- all raw status and sector variables used for `empstat` and `ocusec` are listed or described
- main-job and secondary-job variables are both considered when present
- raw labels are shown, not only raw codes
- raw labels are cross-checked against the questionnaire; if value labels look inconsistent with the variable meaning, use questionnaire/codebook labels and note the inconsistency
- the universe is clear
- corrections or conditional recodes are visible in the mapping table
- standard GLD labels are preserved

## Output skeleton

```markdown
# Employment status and sector

## Employment status

[Concise paragraph on raw status variables, universe, and any conditional recodes.]

| Raw empstat variable | Raw variable code | Raw variable label | GLD `empstat` mapping |
|---|---|---|---|

## Sector of activity

[Concise paragraph on raw sector variables, universe, and grouping choices.]

| Raw ocusec variable | Raw variable code | Raw variable label | GLD `ocusec` mapping |
|---|---|---|---|
```
