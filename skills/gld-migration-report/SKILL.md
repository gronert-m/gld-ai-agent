---
name: gld-migration-report
description: Use when adding or recreating the migration section of a GLD intake/report Markdown file. Produces a human-readable migration construction note covering migration definition, reference years, raw migration questions, migration reasons, previous-residence geography, `migrated_from_code`, `migrated_from_cat`, origin urban/rural, and validation checks.
---

# GLD Migration Report

## Purpose

Create a concise, human-readable migration section for a GLD survey report.

This section should give enough approved evidence for a future agent to code `migrated_*` variables without guessing from variable names alone. Use this skill together with `gld_migration` when writing do-file code.

## Placement

Add the section after `# Weights and observations` and before `# Labor status`, unless the user gives another order.

Use this top-level heading:

```markdown
# Migration
```

Then include exactly:

```markdown
## Migration definition
## Migration reason
## Migration from where
## Migration validation checks
```

## Required evidence

Use questionnaire and raw data together.

Collect:

- exact questionnaire wording used to identify migrants
- age or respondent universe for the migration questions
- raw variable that identifies migration status or year/month of move
- raw codes for nonmigrants, pre-reference-period movers, migrants, missing, don't know, and refusal
- survey year and migration reference period
- raw origin geography variable and its administrative level
- current geography variable at the comparable administrative level
- raw previous urban/rural variable, if available
- raw migration-reason variable and labels
- foreign-origin code and country-origin variable, if any
- counts for each migration status, origin category, and reason category

All counts should be unweighted unless the user explicitly asks otherwise.

If raw categories, value labels, questionnaire wording, or codebook labels are not in English, preserve the original wording and add a separate English translation in the report. For migration tables, add the English translation column immediately after the original raw-meaning or raw-label column. This is the only permitted extra column when the table format says to use exactly the listed columns.

## Section 1: Migration definition

Start with a paragraph that answers:

- What question identifies migration?
- What time window does it use?
- Who is asked?
- Which raw codes are nonmigrants, and which raw values are migrants?
- How are missing and special codes treated?

Then include this table:

```markdown
| Raw variable | Raw code/value | Raw meaning | GLD migration treatment | Cases |
|---|---|---|---|---:|
```

Rules:

- If the raw variable stores both special nonmigrant codes and calendar years, say so explicitly.
- Do not treat all numeric values as years.
- Do not treat missing as no migration unless the questionnaire or raw data gives a clear reason.
- State `migrated_ref_time` and `migrated_mod_age` in prose.

## Section 2: Migration reason

Describe the reason variable and universe. Then include:

```markdown
| Raw reason variable | Raw code | Raw reason label | GLD `migrated_reason` mapping |
|---|---:|---|---|
```

Use GLD categories:

- `1 Family reasons`
- `2 Educational reasons`
- `3 Employment`
- `4 Forced (political reasons, natural disaster, etc.)`
- `5 Other reasons`

Do not assume raw numeric order matches GLD numeric order.

## Section 3: Migration from where

Start with a paragraph that answers:

- Does the survey identify the previous residence as a specific subnational unit?
- At what administrative level is it coded?
- Does that level align with `subnatid1`, `subnatid2`, or another current geography variable?
- Is there a foreign-origin category?
- Is previous urban/rural available?
- Can `migrated_from_code` be constructed using the same strings as `subnatid1` or `subnatid2`?

Then include:

```markdown
| Raw origin variable | Raw code/value | Raw label | GLD treatment |
|---|---|---|---|
```

Rules:

- If origin and current geography are at the same level, compare them to code same/other admin category.
- If origin is admin1 and current geography is admin1, code `migrated_from_cat = 3` for same admin1 and `4` for other admin1.
- If origin is foreign and no country variable exists, code `migrated_from_cat = 5` and leave `migrated_from_country` blank.
- If origin is a specific subnational code, construct `migrated_from_code` using the same `zero-padded code - name` strings used for the corresponding `subnatid*`, for example `01 - Atlantida`.
- If origin and current geography are not comparable, do not infer same/other admin categories. Document the limitation.

## Section 4: Migration validation checks

Include checks that code generation must run:

```markdown
| Check | Expected result |
|---|---|
```

Required checks:

- `migrated_binary` distribution matches raw migration status/year logic
- `migrated_years` is nonmissing only for migrants
- nonmigrants do not have origin, reason, or origin urban/rural values
- origin categories cover all migrants with valid origin information
- foreign-origin cases do not receive a domestic `migrated_from_code`
- `migrated_from_code` strings align with `subnatid1` or `subnatid2` strings when applicable
- missing raw migration status remains visible rather than being silently coded as no migration

## Output skeleton

```markdown
# Migration

## Migration definition

[Concise paragraph on questionnaire wording, reference period, age universe, and migrant/nonmigrant treatment.]

| Raw variable | Raw code/value | Raw meaning | GLD migration treatment | Cases |
|---|---|---|---|---:|

## Migration reason

[Concise paragraph on reason universe and raw variable.]

| Raw reason variable | Raw code | Raw reason label | GLD `migrated_reason` mapping |
|---|---:|---|---|

## Migration from where

[Concise paragraph on origin geography, comparable current geography, foreign-origin handling, and whether `migrated_from_code` can be constructed.]

| Raw origin variable | Raw code/value | Raw label | GLD treatment |
|---|---|---|---|

## Migration validation checks

| Check | Expected result |
|---|---|
```

## Guardrails

- Do not code migration from variable names alone.
- Do not compare origin and current geography unless they are at the same administrative level.
- Do not create `migrated_from_code` names that are not supported by raw labels or the subnational-ID mapping.
- Do not treat foreign-origin cases as domestic unknowns when a foreign code exists.
- Do not treat missing migration status as no migration without evidence.
