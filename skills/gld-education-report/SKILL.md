---
name: gld-education-report
description: Use when adding or recreating the education section of a GLD intake/report Markdown file. Produces education age evidence and a raw education-category to `educat7` mapping table, including cases where attendees and non-attendees use separate raw education variables.
---

# GLD Education Report

## Purpose

Create a concise, human-readable education section for a GLD survey report.

This skill documents the evidence behind the education mapping. It is not a replacement for the harmonization coding rules. Use `gld-education-levels` when deciding how to code `educat7`, `educat5`, and `educat4`.

## Placement

Add the section after `# Industry and occupation classifications` unless the user gives another order.

Use this top-level heading:

```markdown
# Education
```

Then include exactly:

```markdown
## Education age
## Education mapping
```

## Required evidence

Use questionnaire and raw data together.

Collect:

- questionnaire universe for education questions
- raw age variable
- minimum age with nonmissing education information
- all raw variables that contribute to highest educational attainment
- value labels for each raw education variable
- whether the raw variable is asked of everyone, only current attendees, only non-attendees, or another subgroup
- school attendance variables, if they determine which education variable applies
- do-file education coding only as a comparison/check

All counts should be unweighted unless the user explicitly asks otherwise.

## Section 1: Education age

Answer:

- What is the minimum education age described in the questionnaire?
- What is the minimum observed age with nonmissing education information in the raw data?
- Are the questionnaire universe and raw data consistent?
- If there are education records below the stated age, or age-eligible people with missing education, state the count.

Use concise prose.

Example:

```markdown
## Education age

The questionnaire asks education questions for household members aged XX and above. This is consistent with the raw data: the minimum age with nonmissing `RAW_EDUC_VAR` is XX. There are N age-eligible respondents with missing education information.
```

If the questionnaire does not state a minimum education age, say so and use the raw minimum observed age as data evidence, not as a questionnaire rule.

## Section 2: Education mapping

Start with a short paragraph describing the raw education source.

The paragraph must answer:

- Which raw variable(s) capture highest educational attainment?
- Is highest attainment asked for all respondents, only those currently attending, only those not attending, or through separate attendee/non-attendee variables?
- If separate variables are used, how are they combined?
- Are there any important education sources that should not be ignored, such as completed grade, current grade, highest diploma, literacy, or attendance?

Then provide the mapping table.

Use exactly these columns:

```markdown
| Raw educat variable | Raw variable code | Raw educ var label | `educat7` mapping |
|---|---|---|---|
```

Rules for the mapping table:

- Include one row for every raw category used to construct `educat7`.
- If two raw variables are needed, include both variable names in the first column across their respective rows.
- Use the raw value label wording, translated to English if necessary.
- Map to GLD `educat7` labels, not just numbers, unless the user asks for numeric-only output.
- If a raw category cannot be mapped cleanly, say `Missing / unresolved` and explain briefly in the label or mapping text.
- Do not collapse raw categories in the report table unless they are literally the same label and mapping.

Use GLD `educat7` labels:

- `1 No education`
- `2 Primary incomplete`
- `3 Primary complete`
- `4 Secondary incomplete`
- `5 Secondary complete`
- `6 Higher than secondary but not university`
- `7 University incomplete or complete`

## Quality checks before writing

Before adding the section, verify:

- all raw education variables used for `educat7` are listed
- attendees and non-attendees are both accounted for if they have separate education questions
- the education-age statement uses questionnaire evidence when available
- the raw minimum age with nonmissing education is checked from the data
- every raw category has an `educat7` mapping or an explicit unresolved/missing note
- the mapping table uses raw labels, not only codes

## Output skeleton

```markdown
# Education

## Education age

[Concise paragraph on questionnaire minimum age, raw minimum observed age with education information, and consistency.]

## Education mapping

[Concise paragraph on raw education variables and whether attainment is asked for all respondents or split between attendees/non-attendees.]

| Raw educat variable | Raw variable code | Raw educ var label | `educat7` mapping |
|---|---|---|---|
```
