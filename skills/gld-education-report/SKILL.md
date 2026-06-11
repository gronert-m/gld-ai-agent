---
name: gld-education-report
description: Use when adding or recreating the education section of a GLD intake/report Markdown file. Produces country education-system context, education age evidence, and a raw education-category to `educat7` mapping table, including cases where attendees and non-attendees use separate raw education variables.
---

# GLD Education Report

## Purpose

Create a concise, human-readable education section for a GLD survey report.

This skill documents the evidence behind the education mapping. It is not a replacement for the harmonization coding rules. Use `gld-education-levels` when deciding how to code `educat7`. Do not propose separate mappings for `educat5` or `educat4`; those are given downstream GLD variables.

## Placement

Add the section after `# Industry and occupation classifications` unless the user gives another order.

Use this top-level heading:

```markdown
# Education
```

Then include exactly:

```markdown
## Education system
## Education age
## Education information in the [country - year] dataset
```

Replace `[country - year]` with the actual country and year, for example `Mongolia 2023`.

## Required evidence

Use questionnaire and raw data together.

Collect:

- country education-system context from a credible source, such as the official report, questionnaire, national education documentation, UNESCO/UIS, or Wikipedia when sufficient
- questionnaire universe for education questions
- raw age variable
- minimum age with nonmissing education information
- all raw variables that contribute to highest educational attainment
- value labels for each raw education variable
- exact wording of the attainment question, especially whether it asks highest completed, highest attended, current level, or diploma/credential
- the full ordered list of education categories before mapping any individual category
- whether the raw variable is asked of everyone, only current attendees, only non-attendees, or another subgroup
- school attendance variables, if they determine which education variable applies
- do-file education coding only as a comparison/check

All counts should be unweighted unless the user explicitly asks otherwise. If country education-system context is looked up online, cite the source in the report.

If raw categories, value labels, questionnaire wording, or codebook labels are not in English, preserve the original wording and add a separate English translation in the report. For mapping tables, add the English translation column immediately after the original raw-label column. This is the only permitted extra column when the table format says to use exactly the listed columns.

## Section 1: Education system

Start with a short country-context paragraph before discussing the dataset mapping.

The paragraph must answer:

- What is the broad structure of the country education system around the survey year?
- Which levels correspond roughly to primary, lower/secondary, upper/high school, vocational/post-secondary, and tertiary?
- Is there an important national naming convention that affects mapping, such as `secondary` versus `high school`?
- Is the source country-specific and relevant for the survey year?

Use this context to interpret the raw ladder, not to override the questionnaire or raw data.
Wikipedia is acceptable for background context when official sources are not readily available,
but the actual mapping should still be grounded in the questionnaire wording and raw response
options.

## Section 2: Education age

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

## Section 3: Education information in the [country - year] dataset

Start with a short paragraph describing the raw education source.

The paragraph must answer:

- Which raw variable(s) capture highest educational attainment?
- Is highest attainment asked for all respondents, only those currently attending, only those not attending, or through separate attendee/non-attendee variables?
- If separate variables are used, how are they combined?
- Are there any important education sources that should not be ignored, such as completed grade, current grade, highest diploma, literacy, or attendance?
- What does the full raw education ladder look like before mapping?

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

## Full-ladder mapping rule

Do not map each raw category independently. First inspect the complete ordered response scale
and decide what kind of ladder the survey uses.

If the raw categories are broad completed levels, for example:

```text
None, Primary, Secondary, High school, Technical vocational,
Specialized secondary, Undergraduate, Postgraduate, Master, Doctor
```

then the source is not separately identifying primary incomplete versus primary complete. In
that setting:

- `Primary` usually maps to `Primary complete`
- `Secondary` usually maps to `Secondary incomplete` or lower secondary
- `High school` usually maps to `Secondary complete` or upper secondary
- post-secondary vocational or specialized secondary usually maps to `Higher than secondary but not university`
- tertiary categories map to `University incomplete or complete`

Use `Primary incomplete` only when the full response set or another raw variable explicitly
supports that distinction, such as an incomplete-primary label, completed grade below the
primary-completion grade, or current attendance without completion.

## Quality checks before writing

Before adding the section, verify:

- all raw education variables used for `educat7` are listed
- attendees and non-attendees are both accounted for if they have separate education questions
- country education-system context is briefly stated before the mapping table
- the education-age statement uses questionnaire evidence when available
- the raw minimum age with nonmissing education is checked from the data
- the full ordered raw education ladder is inspected before assigning any category
- every raw category has an `educat7` mapping or an explicit unresolved/missing note
- the mapping table uses raw labels, not only codes
- broad completed-level labels are not mapped mechanically to incomplete categories
- the section does not propose survey-specific mappings for `educat5` or `educat4`

## Output skeleton

```markdown
# Education

## Education system

[Concise country education-system context and why it matters for interpreting the raw categories. Cite source if looked up online.]

## Education age

[Concise paragraph on questionnaire minimum age, raw minimum observed age with education information, and consistency.]

## Education information in the [country - year] dataset

[Concise paragraph on raw education variables, whether attainment is asked for all respondents or split between attendees/non-attendees, and what the full raw education ladder implies.]

| Raw educat variable | Raw variable code | Raw educ var label | `educat7` mapping |
|---|---|---|---|
```
