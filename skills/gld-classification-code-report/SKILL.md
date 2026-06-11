---
name: gld-classification-code-report
description: Use when adding or recreating a GLD report section that documents industry and occupation code inspection. Guides raw code-length checks, candidate zero-padding/truncation configurations, `gld_isic_check` and `gld_isco_check` runs, and a table explaining the best ISIC/ISCO mapping choice.
---

# GLD Classification Code Report

## Purpose

Create a human-readable report section explaining how raw industry and occupation codes line up with ISIC and ISCO.

This skill documents the process, not just the final coding decision. The goal is for a reviewer to see:

- what the raw code format looks like
- whether the data, questionnaire, codebook, or technical documents identify the classification system
- which formatting options were tested
- which ISIC/ISCO version/configuration matched best
- what remains unmatched or ambiguous
- why the chosen GLD coding is defensible

Use alongside:

- `gld_isic_industry` for ISIC version and `industrycat_isic` rules.
- `gld_isco_occupation` for ISCO version and `occup_isco` rules.

Do not use this report section to propose survey-specific mappings for `industrycat5` or `industrycat4`. Those are given downstream GLD variables. The industry evidence should support `isic_version`, `industrycat_isic`, and the defensibility of `industrycat10`.

## Placement

Add the section after `# Labor status` unless the user gives another order.

Use this top-level heading:

```markdown
# Industry and occupation classifications
```

Then include:

```markdown
## Industry
## Occupation
```

## Required evidence

Use raw data first, but do not stop there. Check whether the classification system is stated in raw variable labels, value labels, questionnaire coding boxes, interviewer/coder instructions, codebooks, data dictionaries, methodology notes, classification annexes, or crosswalk files included with the raw package.

The report must say whether the classification is documented or only inferred from empirical matching.

Collect:

- raw industry and occupation variables
- raw secondary-job industry and occupation variables, if present
- value labels or category labels
- questionnaire/codebook/technical-document evidence on the classification system, if available
- whether the source names ISIC/ISCO directly, a national classification, NACE, or another regional classification
- observed nonmissing code lengths
- minimum and maximum observed codes
- counts by code length
- whether codes are numeric or string
- candidate formatted strings, such as raw, leading-zero padded, trailing-zero appended, first-two-digits plus `00`
- match results from `gld_isic_check` or `gld_isco_check`
- unmatched codes after the best candidate configuration
- do-file coding only as a comparison/check

If secondary-job industry or occupation variables are present, state whether they use the same source classification and code format as the main-job variables. If they do, the report may say the secondary variables follow the same classification logic. If they differ or are missing, say so explicitly.

All counts should be unweighted unless the user explicitly asks otherwise.

If raw categories, value labels, questionnaire wording, codebook labels, classification descriptions, or technical-document text are not in English, preserve the original wording and add a separate English translation in the report. For classification tables, add the English translation column immediately after the original raw-label, raw-description, or source-text column. This is the only permitted extra column when the table format says to use exactly the listed columns.

## Step 0: Identify documented classification evidence

Before testing matches, document what the source materials say.

Use this table:

```markdown
| Classification area | Evidence source | What it says | Interpretation |
|---|---|---|---|
| Industry | [data labels / questionnaire / codebook / technical note / none found] | [e.g., "NACE Rev. 2 four-digit level"] | [Documented as NACE Rev. 2, then crosswalk to ISIC needed.] |
| Occupation | [data labels / questionnaire / codebook / technical note / none found] | [e.g., "international standard classification" / "ISCO-08"] | [Version documented / version not documented and must be inferred.] |
```

Rules:

- If the data labels and questionnaire explicitly identify the classification, say so.
- If the source identifies a family but not a version, say which part is documented and which part is inferred.
- If no source identifies the classification, say "No explicit classification statement found" and rely on empirical matching.
- If the survey uses a regional or national classification such as NACE, document that before discussing the ISIC crosswalk.
- Do not let a 100% helper-file match override contradictory documentation without flagging the contradiction.

## Step 1: Inspect raw code shape

For each raw classification variable, report whether observed nonmissing codes are:

- 1 digit
- 2 digits
- 3 digits
- 4 digits
- more than 4 digits
- mixed length

If codes are numeric, inspect both the numeric value and the zero-padded string representation. Numeric storage can hide leading zeros.

Use this table:

```markdown
| Raw variable | Label / meaning | Nonmissing cases | Distinct codes | Observed code lengths | Notes |
|---|---|---:|---:|---|---|
| `RAW_VAR` | [label] | N | N | [e.g., 3 digits only / mixed 1-4 digits] | [numeric storage, label clues, etc.] |
```

## Step 2: Test candidate configurations

Test plausible formatting configurations before choosing a mapping.

Industry examples:

- raw code as stored
- numeric code padded to 4 digits with leading zeros
- first two digits plus `00`
- if raw is 2 digits, two digits plus `00`

Occupation examples:

- raw code as stored
- numeric code padded to 4 digits with leading zeros
- numeric 3-digit code padded to 3 digits plus trailing `0`
- first two digits plus `00`
- if raw is only 1 digit, no separate `occup_isco`

Run the user's helper ado when available:

```stata
gld_isic_check industrycat_isic
gld_isco_check occup_isco
```

If the ado requires a version option or a specific variable name, inspect its help/source and call it accordingly.

Use this table:

```markdown
| Classification | Candidate configuration | Candidate code example | Version tested | Matched codes | Unmatched codes | Match rate | Assessment |
|---|---|---|---|---:|---:|---:|---|
| ISIC | [e.g., leading-zero 4-digit] | `111` -> `0111` | `isic_4` | N | N | XX.X% | [best / not defensible / fallback] |
| ISCO | [e.g., 3-digit plus trailing zero] | `214` -> `2140` | `isco_2008` | N | N | XX.X% | [best / not defensible / fallback] |
```

Use code-level match rates, not observation-weighted rates, unless the user asks for case-weighted analysis.

## Step 3: List unresolved codes

If any codes remain unmatched under the best configuration, list them.

Use compact tables:

```markdown
| Unmatched raw code | Candidate formatted code | Cases | Label / raw description |
|---|---|---:|---|
```

If there are many unmatched codes, show the highest-case codes and summarize the rest.

## Step 4: State the conclusion

For each classification, answer:

- Does the data label, questionnaire, codebook, or technical documentation say which classification system is used?
- Is the classification directly ISIC/ISCO, a national/regional system, or only empirically inferred?
- Is the raw code generally compatible with ISIC/ISCO?
- Which version fits best?
- At what level can it be mapped defensibly?
- Should GLD keep detailed codes, collapse to first two digits plus `00`, or leave unresolved codes missing?

Use concise prose after each results table.

## Guardrails

- Do not invent more detailed ISIC/ISCO codes from labels.
- Do not compare numeric raw codes to helper files without testing leading-zero padding.
- Do not assume padding at the beginning or end; test both plausible configurations when code length suggests ambiguity.
- Do not choose a version from a few examples; use the full observed code set.
- If detailed codes are not defensible for the survey as a whole, document the fallback.
- If using a derived/converter variable from the raw file, still inspect the original raw code.
- Do not propose manual mappings for `industrycat5` or `industrycat4`.

## Output skeleton

```markdown
# Industry and occupation classifications

## Industry

[Short paragraph on raw industry variable, documented classification evidence, and code shape.]

| Classification area | Evidence source | What it says | Interpretation |
|---|---|---|---|

| Raw variable | Label / meaning | Nonmissing cases | Distinct codes | Observed code lengths | Notes |
|---|---|---:|---:|---|---|

| Classification | Candidate configuration | Candidate code example | Version tested | Matched codes | Unmatched codes | Match rate | Assessment |
|---|---|---|---|---:|---:|---:|---|

[Conclusion.]

## Occupation

[Short paragraph on raw occupation variable, documented classification evidence, and code shape.]

| Classification area | Evidence source | What it says | Interpretation |
|---|---|---|---|

| Raw variable | Label / meaning | Nonmissing cases | Distinct codes | Observed code lengths | Notes |
|---|---|---:|---:|---|---|

| Classification | Candidate configuration | Candidate code example | Version tested | Matched codes | Unmatched codes | Match rate | Assessment |
|---|---|---|---|---:|---:|---:|---|

[Conclusion.]
```
