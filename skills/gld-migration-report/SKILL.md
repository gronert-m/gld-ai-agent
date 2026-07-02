---
name: gld-migration-report
description: Use when adding or recreating the migration section of a GLD intake/report Markdown file. Produces a human-readable migration construction note covering migration definition, reference years, raw migration questions, migration reasons, previous-residence geography, `migrated_from_code`, `migrated_from_cat`, origin urban/rural, and validation checks.
---

# GLD Migration Report

Create a concise, human-readable `# Migration` section for a GLD survey report. It must give enough approved evidence for a future agent to code `migrated_*` variables without guessing from variable names alone. Use together with `gld_migration` when writing do-file code.

Terms used here:
- **Questionnaire**: the survey instrument; its routing/skip patterns define who is asked the migration questions.
- **Raw data**: the record-level survey file as delivered, before harmonization.

## Bundled resources

- `assets/migration_section_template.md` — the exact section skeleton (the four required subsections, their paragraphs, and tables) to copy and fill. Do not invent a different format.
- `references/sources.md` — GLD Manual links (Migration.md, Geography.md, data dictionary), the `gld_migration` pointer, and the evidence rule.

## Workflow

Place this section after the last preceding section present in the report (canonical order owned by gld-full-survey-report). Keep exactly these four subsections: `## Migration definition`, `## Migration reason`, `## Migration from where`, `## Migration validation checks`.

1. **Collect evidence** from the questionnaire and raw data together: exact migrant-identifying question wording; age/respondent universe; the raw status or year/month-of-move variable; raw codes for nonmigrants, pre-reference-period movers, migrants, missing, don't-know, refusal; survey year and reference period; raw origin geography and its admin level; comparable current geography; raw previous urban/rural; raw reason variable and labels; foreign-origin code and country-origin variable; and counts per status, origin, and reason category. Counts are unweighted unless the user asks otherwise.
2. **Write the four subsections** using the template, following the coding rules below.
3. **List the validation checks** the code generation must run.

## Coding rules (preserve — do not alter logic)

Migration definition:
- If the raw variable stores both special nonmigrant codes and calendar years, say so explicitly. Do not treat all numeric values as years.
- Do not treat missing as no migration unless the questionnaire or raw data gives a clear reason.

Migration reason — map to GLD `migrated_reason`: `1 Family reasons`, `2 Educational reasons`, `3 Employment`, `4 Forced (political reasons, natural disaster, etc.)`, `5 Other reasons`. Do not assume raw numeric order matches GLD numeric order.

Migration from where (`migrated_from_cat`) — full GLD category set (per the Migration module in `references/sources.md`): `1` same admin3, `2` same admin2, `3` same admin1, `4` other admin1, `5` other country, `6` within country admin unknown, `7` wholly unknown.
- Code the most specific category the geography actually supports: only use `1`/`2` when origin and current residence are directly comparable at admin3/admin2; otherwise use `3`/`4` at admin1.
- If origin is admin1 and current geography is admin1, code `3` for same admin1 and `4` for other admin1.
- If origin is foreign and no country variable exists, code `5` and leave `migrated_from_country` blank.
- If origin is a specific subnational code, build `migrated_from_code` using the same `zero-padded code - name` strings used for the corresponding `subnatid*` (e.g. `01 - Atlantida`). `migrated_from_code` is missing when `migrated_from_cat` is `5` or higher.
- If origin and current geography are not comparable, do not infer same/other admin categories — code `6` (within country, admin unknown) or `7` (wholly unknown) and document the limitation.

## Validation checks

The section must list these checks for code generation to run:
- `migrated_binary` distribution matches raw migration status/year logic
- `migrated_years` is nonmissing only for migrants
- nonmigrants have no origin, reason, or origin urban/rural values
- origin categories cover all migrants with valid origin information
- foreign-origin cases do not receive a domestic `migrated_from_code`
- `migrated_from_code` strings align with `subnatid1` or `subnatid2` strings when applicable
- missing raw migration status stays visible rather than being silently coded as no migration

## Guardrails

- Do not code migration from variable names alone.
- Do not compare origin and current geography unless they are at the same administrative level.
- Do not create `migrated_from_code` names unsupported by raw labels or the subnational-ID mapping.
- Do not treat foreign-origin cases as domestic unknowns when a foreign code exists.
- Do not treat missing migration status as no migration without evidence.

## Translation

If raw categories, value labels, questionnaire wording, or codebook labels are not in English, preserve the original wording and add a separate English-translation column immediately after the original raw-meaning/raw-label column (the only permitted extra column when a table specifies exact columns).
