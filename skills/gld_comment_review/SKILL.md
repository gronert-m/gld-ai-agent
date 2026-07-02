---
name: gld_comment_review
description: Use when reviewing, pruning, or rewriting comments in GLD harmonization do-files, especially when comments are vague, repetitive, or low-value. Helps decide which comments to retain, which to delete, and how to rewrite comments so they preserve harmonization decisions rather than narrate obvious code.
---

# GLD Comment Review

Use this skill when the task is not just to add comments, but to review whether
existing comments are worth keeping.

This skill is for situations like:
- "the comments are too fluffy"
- "some comments are meaningless blurbs"
- "which comments should be retained"
- "clean up the do-file comments"
- "review this file and remove low-value comments"

## Core Rule

Retain comments that preserve survey knowledge or a harmonization decision.

Delete comments that only narrate what the next line of code obviously does.

If a comment does not help a future reviewer understand:
- the raw-data problem
- the harmonization choice
- the conceptual branch
- the affected cases

then it should usually be deleted.

## One-Sentence Test

Ask:

`If I delete this comment, do I lose any knowledge about the survey, the raw data problem, or the harmonization decision?`

- If `yes`, keep it or rewrite it.
- If `no`, delete it.

## Keep These Comments

### 1. Decision comments

Keep comments that explain:
- what the raw issue is
- what was decided
- why that decision is reasonable

Good examples:

```stata
Raw code 119 affects 14 cases and has no defensible exact ISCO match. These
cases are collapsed to 1100 to preserve the major-group classification without
retaining invalid detail.
```

```stata
The questionnaire asks for exact wage first and a bracket only if the respondent
cannot report the amount. The received raw data retain only the bracket, so
wage_no_compen is approximated from the bracket values.
```

### 2. Case-count comments

Keep comments that document how many cases are affected by:
- setting values to missing
- dropping observations
- collapsing detail
- using an approximation
- relying on a derived variable

Good examples:

```stata
14 cases are set to missing because the code cannot be mapped defensibly.
```

```stata
265 cases use the grouped fallback because the exact 4-digit code is not valid.
```

### 3. Questionnaire-versus-raw mismatch comments

Keep comments that explain when the questionnaire is richer than the delivered
raw data.

Good examples:

```stata
The questionnaire distinguishes future starters from active jobseekers, but the
received raw file does not retain the routing item. We therefore rely on the
survey-derived unemployment indicator.
```

```stata
The questionnaire asks both exact earnings and wage brackets, but only the
bracket variable is retained in the raw file.
```

### 4. Conceptual branch comments

Keep comments that explain what conceptual group a branch is coding, especially
in:
- `lstatus`
- `empstat`
- `wage_no_compen`
- `industrycat_isic`
- `occup_isco`
- `educat7`

Good examples:

```stata
* E1 - Worked in the last 7 days for an employer or in own-account activity.
```

```stata
* U2 - Not employed, available for work, and already arranged to start a job.
```

### 5. Conservative-mapping comments

Keep comments that explain why the code uses a less detailed classification than
the raw variable might superficially suggest.

Good examples:

```stata
The raw industry code behaves like grouped survey coding rather than exact
4-digit ISIC. We therefore keep only the defensible grouped level.
```

```stata
The occupation codebook does not support a full detailed ISCO match, so the GLD
retains only the major-group detail.
```

## Delete These Comments

Delete comments that only restate the code or provide no substantive
information.

Common delete targets:
- `Create helper variable`
- `Generate variable`
- `Replace values`
- `Clean data`
- `Fix issue`
- `Define employed`
- `Set missing values`
- `This creates the variable`
- `This part recodes industry`

Bad examples:

```stata
* Generate helper variable
gen x = ...
```

```stata
* Replace missing values
replace x = . if ...
```

```stata
* Recode industry
replace industrycat10 = 1 if ...
```

```stata
* This fixes the issue
replace ...
```

These comments add no survey knowledge and no harmonization reasoning.

Also delete note blocks on metadata placeholders when they do not preserve a
real survey-specific decision. Variables such as `isced_version`,
`isco_version`, or similar preamble metadata usually do not need a note just to
say they are left blank or filled with a standard value. Keep a metadata note
only when it preserves a substantive ambiguity or coding choice that matters
for future review.

## Rewrite Instead of Delete

Some comments have the right location but the wrong content. Rewrite them if the
underlying issue matters.

Bad:

```stata
* Recode occupation
replace occup = ...
```

Better:

```stata
* Raw occupation codes 91 and 92 are grouped in the survey instrument, so they
* are retained at the broad GLD occupation level rather than assigned fake
* detailed ISCO codes.
replace occup = ...
```

Bad:

```stata
* Set to missing
replace industrycat_isic = ""
```

Better:

```stata
* 14 employed cases are set to missing because the raw industry code cannot be
* mapped to a defensible grouped ISIC category after fallback.
replace industrycat_isic = ""
```

## Priority Areas

When reviewing comments, be strict everywhere, but be especially careful not to
delete useful comments in these blocks:
- labour status
- wage construction
- industry mapping
- occupation mapping
- education harmonization
- subnational IDs
- missing-value decisions
- questionnaire/raw inconsistencies

These are the places where comments often carry real survey knowledge.

## Review Workflow

When reviewing comments in a GLD do-file:

1. Read the comment and the next few lines of code together.
2. Decide whether the comment preserves survey knowledge or only narrates code.
3. If it only narrates code, delete it.
4. If it points to a real issue but is vague, rewrite it.
5. If values are set to missing or collapsed, add a case count when known.
6. Keep note blocks focused on decisions, not process chatter.

## Explicit Rules for a Low-Quality Agent

If you are unsure, follow these rules exactly:

- Keep comments that mention a raw-data problem.
- Keep comments that mention the questionnaire.
- Keep comments that mention an approximation.
- Keep comments that mention a conservative choice.
- Keep comments that mention a case count.
- Keep comments that explain a conceptual labour-status branch.
- Delete comments that only say what the code line literally does.
- Delete comments that could be guessed by reading the line itself.
- Delete comments with vague words like `fix`, `clean`, `prepare`, `adjust`,
  `process`, unless they also explain what was fixed and why.

## Final Output Style

When asked to review comments, report findings using this structure:

- `Keep` for comments that preserve harmonization knowledge.
- `Rewrite` for comments that point to a real issue but are too vague.
- `Delete` for comments that are meaningless narration.

Example:

```text
Delete: "Generate helper variable." It only narrates the next line.
Rewrite: "Recode industry." This should explain the classification issue and the
fallback choice.
Keep: The wage note explaining that the exact earnings variable is absent from
the received raw data and all wages are approximated from brackets.
```
