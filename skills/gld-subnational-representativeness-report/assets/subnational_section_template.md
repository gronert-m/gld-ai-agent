<!--
Template for the "# Subnational ID" report section.
Copy this into the report and fill the placeholders and table cells.
Do not change the table columns.

If raw geography labels, administrative names, official-report geography labels,
methodology text, or source categories are not in English, preserve the original
wording and add a separate English-translation column immediately after the
original raw-label / geography-label / source-text column (the only permitted
extra column).
-->

# Subnational ID

[Administrative-structure paragraph: how [country]'s first level is organized
(regions/provinces/states), any autonomous/capital/special units, and any relevant
administrative change, territorial-control issue, or excluded unit. Cite the durable
admin reference used (see references/admin-references.md). Keep it to what affects
survey geography or coverage.]

[Official-report estimate-geography paragraph: at what level the official report
presents estimates (national / urban-rural / region / region-by-urban-rural / lower
level), and the representativeness level this implies, with any caveat.]

| Raw geography variable | Level represented | Observed units | Notes |
|---|---|---:|---|

<!--
Coverage table column guidance (generic description, then a country EXAMPLE):
  Raw geography variable — literal raw variable name.    Example: `DPTO`
  Level represented — admin level it maps to.            Example: admin1 (province)
  Observed units — count of distinct units in the data.  Example: 18
  Notes — e.g. whether it can be crossed with urban/rural. Example: "urban/rural
    variable present and crossable with this level."
-->

| GLD field | Recommended coding | Rationale |
|---|---|---|
| `subnatid1` | [raw variable / missing] | [reason] |
| `subnatid2` | [raw variable / missing] | [reason] |
| `subnatid3` | [raw variable / missing] | [reason] |
| `subnatidsurvey` | [e.g. `subnatid1`, `urban`, `subnatid1 + urban`, blank] | [official-report representativeness evidence] |

<!--
Recommendation table column guidance (generic description, then a country EXAMPLE):
  GLD field — fixed rows above.
  Recommended coding — the raw variable to use, or "missing". When a field can carry
    both codes and names, the GLD string uses "zero-padded code - name" format.
    Example: `subnatid1` -> `PROVINCIA` (coded as `01 - Atlantida`)
  Rationale — short reason. For subnatidsurvey, cite the official-report
    representativeness evidence, not just the deepest raw geography available.
    Example: "Official report tabulates by province only, so subnatidsurvey = subnatid1."
-->

For `subnatid_prev`, [short paragraph: the last major change to [country]'s first-level
administrative structure and its year; whether it is relevant to this survey year; and
which `subnatid*_prev` field (if any) should be coded. Cite the durable admin reference.]
