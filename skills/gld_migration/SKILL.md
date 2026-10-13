---
name: gld_migration
description: Use when creating, reviewing, or debugging GLD migration variables such as `migrated_binary`, `migrated_years`, `migrated_ref_time`, `migrated_from_cat`, `migrated_from_code`, `migrated_from_urban`, `migrated_from_country`, and `migrated_reason`. Helps turn raw migration questions into a signed-off GLD migration construction rather than guessing from variable availability alone.
---

# GLD Migration

Use this skill when a GLD harmonization task involves migration variables or when a report identifies raw migration leads but does not yet spell out the harmonized coding rule.

## Bundled resources
- `references/sources.md` — GLD Manual Migration + Geography + data dictionary links (authority for the `migrated_*` variable definitions and category codes).

## Output goal

This skill should produce one of two outcomes:

- a cleared migration construction for the relevant `migrated_*` variables
- a hold decision that keeps migration variables missing until the migration concept, origin geography, and category mapping are approved

Do not code migration from variable names alone. Migration questions often mix lifetime residence, previous residence, place of birth, date of move, last move, foreign origin, and internal administrative origin.

## Required migration sign-off table

Before writing code, prepare this table in the report, issue log, or Work note.

| Item | Evidence | Decision |
|---|---|---|
| Migration concept | What the questionnaire asks: ever moved, moved in last N years, place of previous residence, place of birth, current residence duration | Decide which GLD migration variables are supported |
| Universe | Age group or respondent group asked the migration questions | Code `migrated_mod_age`; set younger/out-of-universe cases missing |
| Reference period | Exact reference period, such as ever, since birth, since year X, last N years, or unknown | Code `migrated_ref_time`; use `99` if not known |
| Binary migration | Raw codes for no move, same residence, moved, missing, don't know, year of move | Code `migrated_binary` only after all special codes are understood |
| Years since migration | Raw year/month/duration variables and calendar year used | Code `migrated_years` only for migrants |
| Origin geography | Whether origin is same admin1/admin2/admin3, previous district, previous province, country, or free text | Code `migrated_from_cat` and `migrated_from_code` only at the comparable level |
| Current geography comparison | Raw current geography variable at the same level as origin | Do not compare district to province or province to district |
| Foreign origin | Raw code or country variable for foreign origin | Code `migrated_from_cat = 5`; code `migrated_from_country` only if country is available |
| Urban/rural origin | Raw previous urban/rural variable and labels | Code `migrated_from_urban` if available |
| Reason for migration | Raw reason labels and GLD grouping | Code `migrated_reason` only for migrants with reason data |

If the origin and current geography are not at the same administrative level, do not infer same/other admin categories. Preserve the raw origin code in `migrated_from_code` only if it is interpretable and useful, and document the limitation.

## GLD variable rules

### `migrated_mod_age`

Code the minimum age or module universe for migration questions. If the question applies to all individuals, use `0`. If it applies only to household members above a threshold, use that threshold.

### `migrated_ref_time`

Code the reference period only when the questionnaire is clear.

Common examples:

- `13` can be used for a 13-year window if the questionnaire asks for moves since 2010 in a 2023 survey.
- `99` should be used when the migration reference period is not known or cannot be expressed cleanly.

Do not infer `migrated_ref_time` only from observed data values unless the questionnaire supports the interpretation.

### `migrated_binary`

Start by tabulating the raw migration variable with missing values. Identify every special code.

Typical logic:

```stata
gen migrated_binary = .
replace migrated_binary = 0 if raw_migration_code indicates no move
replace migrated_binary = 1 if raw_migration_code indicates move
replace migrated_binary = . if age < migrated_mod_age
```

If a raw variable stores actual migration years for movers and separate numeric codes for nonmovers, document this explicitly. Do not treat all numeric values as years.

### `migrated_years`

Code years since migration only for migrants. If the raw source is a calendar year:

```stata
gen migrated_years = survey_year - raw_migration_year
replace migrated_years = . if migrated_binary != 1
replace migrated_years = . if age < migrated_mod_age
```

If the raw data include month of move and the user wants more precision, document whether partial years are rounded or ignored. Do not mix month precision into `migrated_years` without approval.

### `migrated_from_cat`

Only compare origin to current residence when both are at the same administrative level.

Use GLD categories (full set, per the GLD Migration module in `references/sources.md`):

- `1`: from same admin3 area
- `2`: from same admin2 area
- `3`: from same admin1 area
- `4`: from other admin1 area
- `5`: from other country
- `6`: within country, admin unknown
- `7`: wholly unknown

Use `1` or `2` only when origin and current residence can be compared at admin3 or admin2 respectively. Code the most specific category the geography actually supports: if origin is only comparable at admin1, use `3`/`4`, not `1`/`2`.

Example for origin and current region at admin1:

```stata
gen migrated_from_cat = .
replace migrated_from_cat = 3 if migrated_binary == 1 & origin_admin1 == current_admin1
replace migrated_from_cat = 4 if migrated_binary == 1 & origin_admin1 != current_admin1 & origin_admin1 != foreign_code & !missing(origin_admin1)
replace migrated_from_cat = 5 if migrated_binary == 1 & origin_admin1 == foreign_code
replace migrated_from_cat = . if age < migrated_mod_age
```

If foreign origin is known but country is not available, code `migrated_from_cat = 5` and leave `migrated_from_country` blank.

### `migrated_from_code`

Code the origin area as `zero-padded code - name` when names are available and the code level matches `migrated_from_cat`. Use the same string format as the corresponding `subnatid*` variable, for example `01 - Atlantida`.

Do not fabricate origin names. If only codes are available, decide whether code-only is useful. If the code system is unclear or not comparable to current geography, leave the harmonized variable missing and document the raw source for future users.

### `migrated_from_urban`

Code from the raw previous-residence urban/rural question, not current `urban`.

```stata
gen migrated_from_urban = .
replace migrated_from_urban = 1 if raw_previous_area == urban_code
replace migrated_from_urban = 0 if raw_previous_area == rural_code
replace migrated_from_urban = . if migrated_binary != 1
replace migrated_from_urban = . if age < migrated_mod_age
```

### `migrated_reason`

Map raw reasons to GLD reason categories only after reading labels. A common grouping is:

- `1`: family reasons
- `2`: educational reasons
- `3`: employment
- `4`: forced, political reasons, natural disaster
- `5`: other reasons

Do not assume raw numeric order matches GLD numeric order.

## Recommended validation checks

Run these after coding migration:

```stata
tab migrated_binary, missing
count if migrated_binary == 1
count if migrated_binary == 1 & missing(migrated_years)
count if migrated_binary != 1 & !missing(migrated_years)
tab migrated_from_cat if migrated_binary == 1, missing
count if migrated_from_cat == 5 & migrated_from_code != ""
count if migrated_binary == 1 & missing(migrated_from_cat)
tab migrated_reason if migrated_binary == 1, missing
tab migrated_from_urban if migrated_binary == 1, missing
```

Also compare raw counts to harmonized counts:

```stata
tab raw_migration_variable, missing
tab raw_origin_variable if migrated_binary == 1, missing
tab raw_reason_variable if migrated_binary == 1, missing
```

Treat migration as suspicious if:

- `migrated_binary` is nonmissing for people outside the module universe
- `migrated_years` is nonmissing for nonmigrants
- same/other admin coding compares different geographic levels
- foreign-origin cases are left as unknown when a clear foreign-origin code exists
- raw special codes such as don't know, missing, never moved, or born here are treated as calendar years

## Comment pattern

Use a short note only for non-obvious choices:

```stata
/* <_migrated_binary_note_>
	The raw migration variable records nonmovers with special codes and movers
	with the calendar year of the last move. Codes [x/y] are treated as no
	migration, while observed years [range] are treated as migration events.
	Origin geography is coded at the same admin1 level as current residence.
</_migrated_binary_note_> */
```
