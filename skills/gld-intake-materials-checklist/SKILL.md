---
name: gld-intake-materials-checklist
description: Use when adding or reviewing the top-of-report GLD intake checklist that classifies whether core survey materials are available: questionnaires, official report, methodology note, raw data labels, and prior harmonized datasets.
---

# GLD Intake Materials Checklist

Use this skill when the user asks for a top-of-report intake summary before variable availability, weights, or specialist notes.

This section is a quick materials inventory. It should help the reviewer know what evidence exists before reading the rest of the report.

## Report File

Create or update:

```text
{ISO3}_{year}_report.md
```

Insert this section at the very top of the report, before `# Variable availability status`.

## Section Format

Use this heading and table:

```markdown
# Intake materials

| Item | Response | Notes |
|---|---|---|
| Questionnaire |  |  |
| Official report |  |  |
| Methodology note |  |  |
| Variable and value labels |  |  |
| Prior harmonized dataset |  |  |
```

Use only these responses:

- `Yes`
- `Partial yes`
- `No`

If document titles, folder names, report titles, questionnaire titles, or notes are not in English, preserve the original wording and add an English translation in the `Notes` column. If a longer table is needed, add a separate English translation column immediately after the original source-text column.

## Classification Rules

Questionnaire:

- `Yes` if questionnaire files for the target country-year are present.
- `Partial yes` if only questionnaires from nearby years, partial modules, or untranslated/questionable materials are present.
- `No` if no questionnaire material is found.

Official report:

- `Yes` if an official survey report or statistical bulletin for the target country-year is present.
- `Partial yes` if only a nearby-year report or related publication is present.
- `No` if no official report is found.

Methodology note:

- `Yes` if the target-year materials include an actual sampling or methodology description, such as sample design, PSU, strata, clustering, stages of selection, rotation scheme, weighting methodology, fieldwork methodology, or related design details.
- `Partial yes` if an actual sampling or methodology description exists only in a related external or nearby-year document.
- `No` if no sampling or methodology description is found. Do not count operational questionnaire fields such as enumeration area, household number, visit timing, or refusal reasons as a methodology note by themselves.

Variable and value labels:

- `Yes` if all or nearly all raw data files have variable labels and relevant categorical variables have value labels.
- `Partial yes` if some raw files have labels and others do not, or if variable labels exist but value labels are incomplete.
- `No` if raw files have no useful variable or value labels.

Prior harmonized dataset:

- `Yes` if there is a prior harmonized dataset for the same country-year, same survey series in prior years, or an earlier harmonized version in the same year.
- `Partial yes` if only a related but not directly comparable harmonization exists.
- `No` if no prior harmonized material is found.

## Notes Guidance

Keep notes short and concrete:

- Name key files or folders when useful.
- Mention nearby-year mismatch for `Partial yes`.
- For labels, summarize which files are labeled versus unlabeled.
- For prior harmonization, mention the relevant version or prior-year folders.

Leave notes blank only when the response is self-explanatory and no nuance is useful.

## Validation

Before finalizing:

- inspect `Doc/Questionnaires` and `Doc/Technical`
- inspect raw data files or metadata for variable and value labels
- check for existing `*_A_GLD` folders and `Data/Harmonized/*.dta`
- ensure this section appears before `# Variable availability status`
