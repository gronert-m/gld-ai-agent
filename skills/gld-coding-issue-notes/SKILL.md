---
name: "gld-coding-issue-notes"
description: "Use when writing GLD coding issue notes, comparison summaries, or review paragraphs about differences across coding approaches, data sources, versions, or harmonization choices. Useful for GLD versus SARMD/GMD, old versus new coding, raw versus harmonized interpretations, or any short note that compares two approaches or explains a harmonization caveat. Produces short human-readable notes that start with the issue, anchor the explanation in questionnaire or variable meaning, then explain the relevant approach(es) and the practical consequence."
---

# GLD Coding Issue Notes

## When to use
- The user asks for a coding issue summary.
- The user asks for a comparison note between GLD and another coding source.
- The user asks for a short paragraph explaining why two coding approaches differ.
- The user asks for wording to place in an email, memo, workbook, or issue log about a variable mismatch.
- The user asks for a note about an old versus new version, a raw-versus-harmonized difference, or a visible change in the data.
- The user asks for a short caveat note even when there is no formal comparator dataset.

## Goal
Write notes for humans, not audit logs for machines.

Also follow `gld-language-style`. These notes should be plain, evidence-bound, and free of em-dashes or over-polished AI transitions.

The note should help a reviewer understand:
1. what the issue is
2. what the questionnaire means
3. what the first approach did
4. what the second approach did, if there is one
5. why the difference or caveat matters

## Default structure
Use this order unless the user asks otherwise:

1. Start with the issue directly.
2. Cite the raw questionnaire categories or variable meanings.
3. State the GLD or preferred coding.
4. State the comparator coding, other source, earlier version, or alternative interpretation if there is one.
5. Explain the consequence or why one approach is preferable.

## Comparison note layout
When the user asks for a comparison note, a coding-issues markdown file, or a review note that should be easy to audit, use this layout unless the user asks for something else:

1. `## Variable name`
2. One short prose paragraph stating the issue in plain language.
3. `### Discrepancy summary`
4. A small markdown table that summarizes the raw category, what GLD does, what the comparator does, and why the difference matters.
5. `### GLD code`
6. A short code snippet from the GLD do-file.
7. `### Comparator code` if the comparator code exists.
8. `### Observed comparator treatment` if the comparator code does not exist and you only have the output data.
9. One short prose paragraph interpreting the difference.

If you cannot show real comparator code, say that plainly. Do not invent code. Use the observed treatment from the comparator dataset instead.

## Preferred style
- Write in short prose paragraphs.
- Put the conclusion first.
- Use variable names and value codes only where they help.
- Explain category meaning in plain English.
- Explain what kinds of people, jobs, categories, or observations move because of the coding difference.
- Avoid sounding like a code diff.
- Avoid hedging unless there is real uncertainty.
- Do not write like a robot or an audit export.
- Assume the reader is smart but busy, not technical.
- Prefer everyday words over statistical jargon.
- Keep sentences short.
- If a sentence could confuse a non-coder, rewrite it.
- Say who is being included, excluded, or left uncoded in plain English.
- Do not use the word `delivered`; use `given` instead.
- Do not use the word `field` when you mean a data column; use `variable` instead.

## Good template
Use this pattern:

`The [comparator] coding of [variable] in [survey/year] [issue statement]. In the questionnaire, [code/category meaning]. The GLD [what GLD does]. [Comparator], by contrast, [what comparator does], which [practical consequence].`

## No-comparator template
When there is no second source and the user just needs a harmonization caveat or change note, use this shorter pattern:

`The issue in [variable] for [survey/year or version] is [short statement]. In the questionnaire, [code/category meaning]. The GLD [what GLD does]. This means [practical consequence or caveat].`

## Even simpler writing rule
Write as if you were explaining the issue out loud to a colleague.

Use this rhythm:

1. What is wrong?
2. What does the question mean?
3. What did GLD do?
4. What did the other code do?
5. Why does that matter?

If the draft does not answer all five in plain language, rewrite it.

## Bad vs good
Bad:

`Variable ocusec is coded differently across GLD and SARMD.`

Good:

`The SARMD coding of ocusec in AFG 2013 leaves some employed people uncoded. In the questionnaire, q_11_13==3 means public-sector salaried worker, while the other employed categories are outside the public sector. The GLD codes q_11_13==3 as public and the remaining employed categories as non-public. SARMD only codes q_11_13==3 as public and q_11_13==2 as private, so some valid workers are left without a sector classification.`

## Plain-language substitutions
Prefer:
- `leaves some workers uncoded` instead of `results in missing classifications`
- `people who said they were available for work` instead of `available labor force participants`
- `people who reported doing some work` instead of `positive employment signal`
- `the survey asks` instead of `the instrument captures`
- `this group is left out` instead of `this branch is excluded`

## Example
`The SARMD coding of ocusec in AFG 2013 seems to leave some employed people uncoded. In the questionnaire, q_11_13==3 is "salaried worker, public sector," while q_11_13==1, 2, 4, 5, and 6 all clearly fall outside that category and should map to the non-public side. The GLD reflects that by coding q_11_13==3 as public and the remaining employed categories as private/non-public. SARMD, by contrast, only codes q_11_13==3 as public and q_11_13==2 as private, which leaves people in the other employed categories uncoded even though they are valid workers with observable job status.`

No-comparator example:

`The issue in educat7 for PHL 2016 is that the education coding changes across rounds. In the raw education variables, January and April follow one structure, while July and October follow the later K-12-related structure. The GLD codes the first pair and second pair separately rather than forcing one rule onto all four rounds. This means the harmonization preserves the meaning of the raw categories across the year instead of creating artificial jumps.`

## Comparison rule
When comparing two coding approaches:
- do not just say "GLD uses X, SARMD uses Y"
- do not just say "GLD uses X, GMD uses Y"
- explain what kinds of people are included or excluded
- if possible, name the affected branch of the questionnaire
- if counts are available and useful, mention them briefly

When comparing two versions or data sources:
- do not just say "the numbers changed"
- explain which categories moved and why
- say whether the change comes from a coding decision, a source-data difference, or a real shift in the sample
- if the difference is small, say that plainly

## What to avoid
- Long bullet lists when the user asked for a note or paragraph
- Raw code narration without interpretation
- Passive wording like "there is some difference"
- Mechanical phrasing like "Variable X is coded differently in source A and source B"
- Overly technical text that only a coder would understand
- Words like `signal`, `instrument`, `branch`, `universe`, or `defensible` unless they are truly needed
- Writing that assumes there must always be a second comparator when the user only needs a caveat note
- Notes that skip the summary table and jump straight into prose when the user wants a comparison file
- Notes that show GLD code but do not show the comparator code or the observed comparator treatment

## Escalation rule
If the difference depends on a disputed interpretation:
- say what the questionnaire appears to mean
- say what each coding approach assumes
- keep the prose neutral
- state what should be reviewed next
