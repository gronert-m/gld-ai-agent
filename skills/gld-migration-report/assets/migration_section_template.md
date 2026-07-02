<!--
Template for the "# Migration" report section.
Copy this into the report and fill the paragraphs and table cells.
Do not change the table columns, and keep exactly the four subsections below.

All counts are unweighted unless the user explicitly asks otherwise.

If raw categories, value labels, questionnaire wording, or codebook labels are not
in English, preserve the original wording and add a separate English-translation
column immediately after the original raw-meaning / raw-label column (the only
permitted extra column when a table specifies exact columns).
-->

# Migration

## Migration definition

[Concise paragraph: which question identifies migration, its time window, who is
asked, which raw codes are nonmigrants vs migrants, and how missing/special codes are
treated. State `migrated_ref_time` and `migrated_mod_age` in prose.]

| Raw variable | Raw code/value | Raw meaning | GLD migration treatment | Cases |
|---|---|---|---|---:|

<!--
Column guidance (generic description, then a country EXAMPLE):
  Raw variable — literal raw name.                Example: `mig_year`
  Raw code/value — the stored code or value.      Example: 9998
  Raw meaning — what that code means in the raw.  Example: "always lived here"
  GLD migration treatment — how GLD reads it.     Example: nonmigrant
  Cases — unweighted count.                        Example: 41,233
-->

## Migration reason

[Concise paragraph: the reason variable and its universe.]

| Raw reason variable | Raw code | Raw reason label | GLD `migrated_reason` mapping |
|---|---:|---|---|

<!--
GLD migrated_reason categories (do not assume raw numeric order matches GLD order):
  1 Family reasons
  2 Educational reasons
  3 Employment
  4 Forced (political reasons, natural disaster, etc.)
  5 Other reasons
Column EXAMPLE: `mig_reason` | 2 | "marriage/family" | 1 Family reasons
-->

## Migration from where

[Concise paragraph: whether previous residence is a specific subnational unit and at
what admin level; whether it aligns with `subnatid1`/`subnatid2`; foreign-origin
handling; whether previous urban/rural is available; and whether `migrated_from_code`
can be built from the same strings as the corresponding `subnatid*`.]

| Raw origin variable | Raw code/value | Raw label | GLD treatment |
|---|---|---|---|

<!--
Column EXAMPLE: `prev_prov` | 07 | "Cortes" | same admin1 as current -> migrated_from_cat = 3
-->

## Migration validation checks

| Check | Expected result |
|---|---|

<!--
Column EXAMPLE: "migrated_years nonmissing only for migrants" | "0 nonmigrants with a value"
-->
