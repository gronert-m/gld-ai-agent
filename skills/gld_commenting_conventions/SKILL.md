---
name: gld_commenting_conventions
description: Use when writing or revising comments and note blocks in GLD harmonization do-files. Helps document case counts, describe conservative missing-value decisions, and keep labor-status comments structured and decision-oriented without relying on internal QC benchmark language.
---

# GLD Commenting Conventions

## When to use
- Write or revise do-file note blocks.
- Document harmonization issues inside the code.
- Explain conservative recodes, drops, or unresolved mappings.
- Add labour-status comments that are readable and reproducible.

## General rule
Comments should explain the harmonization decision, not just restate the code.

Good comments usually answer:
- what the raw issue is
- how many cases it affects
- what decision was taken
- why that decision is reasonable

For line-by-line coding blocks, especially `lstatus`, comments should also answer:
- why the next line is being coded
- what conceptual group that line is trying to capture

## Case counts
When there is an issue, always document the number of affected cases in the note or comment.

Examples:
- invalid detailed code affects 14 cases
- unresolved education category affects 265 cases
- special missing value affects 170 cases

If the affected count is very small relative to the survey, the comment can say that it is a small share and unlikely to materially affect results. Keep that judgment plain-language and brief.

## Missing and drop decisions
If values are set to missing or dropped, always document the number of affected cases.

Examples:
- `14 cases are set to missing because the raw code has no defensible exact ISCO match.`
- `265 cases are recoded from the survey-specific category into the closest GLD education ladder based on completed grade.`

Do not silently drop or blank values without a case-count comment when the issue is known.

## Questionnaire-versus-raw mismatch notes

When the questionnaire design is richer than the received raw data, say that directly.

Good note structure:

- what the questionnaire asks
- what the received raw file actually retains
- what consequence that has for harmonization
- what approximation or conservative decision was taken

This is especially important for:

- wage questions
- future-starter or search-routing variables
- migration modules
- exact-versus-grouped classification variables

## Trusting a derived source variable

If the harmonization relies on a derived raw variable rather than reconstructing the concept
fully from questionnaire items, explain why that is reasonable.

Good cases:

- the received raw file omits key routing questions
- the derived raw variable appears consistent with the questionnaire flow
- the narrower reconstruction would clearly exclude a conceptual group such as future starters

## What not to mention
Do not mention:
- helper-file thresholds
- internal QC benchmark thresholds
- internal screening cutoffs

Also avoid note blocks for metadata placeholders unless they carry a real
harmonization decision. For variables such as `isced_version`, a comment is
usually unnecessary if the code simply leaves the variable blank or fills it
with a standard value. Add a metadata note only when the survey presents a
substantive classification ambiguity that future reviewers need to understand.

Those may guide the work, but they do not belong in user-facing do-file comments.

## Labour-status comments
For `lstatus`, comments should be structured by branch so the logic is easy to audit.

Preferred structure in the code:
- employed branch
- unemployed branch
- non-labour-force branch
- age restriction

Do not rely only on one long note at the top of the block. Prefer immediate comments above
each `replace` line or small cluster of lines so the reader does not have to jump back and forth
between the note and the code.

The employed branch should be split into non-overlapping pieces where possible, such as:
- worked in the last 7 days
- own farm / livestock work
- own-account or household business work
- production of goods for household use, if treated as employment
- temporary absence with job attachment

Keep these branches mutually exclusive in the logic design even if the code uses repeated
`replace lstatus = 1 if ...` statements.

Suggested style:

```stata
***************************
* Define those employed
***************************

* E1 - Worked in the last 7 days. We code these cases as employed because the
* survey places them directly in current work.
replace lstatus = 1 if ...
```

## ICLS note
If the survey design or documentation raises an ICLS issue, note it in the labour-status comment.

Especially document when the survey distinguishes between:
- production mainly for sale
- production mainly for own consumption

If that distinction matters for subsistence farmers, mention that it was reviewed and explain
whether employment includes only market-oriented production or a broader concept.

## Tone
Keep comments:
- factual
- short
- specific
- reproducible

Avoid:
- vague comments like `fixed issue`
- internal process language
- references to hidden validation rules

## Example style
```stata
/* <_occup_isco_note>

Raw occupation code 119 affects 14 cases. It does not have a defensible exact
4-digit ISCO-08 match in the survey coding, so these cases are collapsed to
1100 to preserve the manager major-group classification without retaining an
invalid detailed code.

</_occup_isco_note> */
```

```stata
/* <_lstatus_note>

Employed:
- worked for an employer in the last 7 days
- did farm, livestock, or other own-account work in the last 7 days
- produced household goods in the last 7 days when the questionnaire treats
  that activity as work
- was temporarily absent from a job but reported a job to return to

Unemployed:
- not employed
- available for work
- looked for work or had already found a future job start

Non-labour force:
- everyone else age 14+

</_lstatus_note> */
```
