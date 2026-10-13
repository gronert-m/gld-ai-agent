---
name: gld_subnational_ids
description: Use when creating or reviewing GLD subnational geography variables such as `subnatid1`, `subnatid2`, and `subnatid3`. Helps format subnational IDs as readable strings like `01 - name`, identify when names are available in raw value labels or crosswalks, and decide when deeper geographic levels should be left uncoded.
---

# GLD Subnational IDs

## Bundled resources
- `references/sources.md` — GLD Manual Geography module + data dictionary links (authority for the `subnatid*` and `subnatidsurvey` definitions below).

## When to use
- Review or write `subnatid1`, `subnatid2`, or `subnatid3`.
- Review or write `subnatidsurvey`.
- Format geographic IDs into readable GLD strings.
- Check whether province, district, or lower-level names are available in the raw data.

## Core rule
Prefer readable string geography IDs over bare numeric codes when the raw data provides both:
- the code
- the administrative name

Recommended format:
- `zero-padded code - name`

Example:
- `01 - Atlantida`
- `02 - Colon`
- `32 - Herat`

## Typical workflow
1. Identify the raw geography code variables in the survey.
2. Check whether the file includes value labels or a separate crosswalk with names.
3. If names are available, code the GLD subnational variable as:
   - `zero-padded string code + " - " + name`
   - for one- and two-digit numeric admin codes, use two digits, for example `01 - Atlantida`
4. If names are not available, decide whether:
   - code-only is acceptable for now, or
   - the variable should remain unresolved until a crosswalk is found
5. Do not fabricate names.

## Variable-specific guidance

### `subnatid1`
- This is usually the province, state, or first administrative level.
- If a province/state name exists in the raw file, format it as `zero-padded code - name`.

### `subnatid2`
- This is usually the district, county, or second administrative level.
- Use the same `zero-padded code - name` format when a district-name source exists.
- If only district codes are present and no district-name crosswalk is available, still code `subnatid2` as a string using the code alone.
- Do not invent names.

### `subnatid3`
- This is often not coded in GLD workflows unless a stable third-level geography is clearly available and needed.
- If third-level geography is not standard or not useful for harmonization, it is acceptable to leave `subnatid3` empty.

### `subnatidsurvey`
- This preserves the administrative level at which the survey is representative.
- It may equal `subnatid1`, but it does not have to.

Common patterns:
- `subnatidsurvey = subnatid1`
- `subnatidsurvey = subnatid1 + urban/rural`
- blank when representativeness is known conceptually but cannot be defensibly coded from the received files

Do not fill `subnatidsurvey` mechanically. Check survey reports, technical documentation, or
established country practice first.

## Recommended code shape

```stata
*<_subnatid1_>
gen strL subnatid1 = ""
replace subnatid1 = "01 - Example" if raw_code == 1
label var subnatid1 "Subnational ID at First Administrative Level"
*</_subnatid1_>

*<_subnatid2_>
gen strL subnatid2 = ""
replace subnatid2 = "01 - Example district" if raw_code2 == 1
label var subnatid2 "Subnational ID at Second Administrative Level"
*</_subnatid2_>

*<_subnatid3_>
gen strL subnatid3 = ""
label var subnatid3 "Subnational ID at Third Administrative Level"
*</_subnatid3_>
```

## Validation checklist
- `subnatid1` is a string, not just a numeric code.
- `subnatid1` uses `zero-padded code - name` when a name source exists.
- `subnatid2` uses `zero-padded code - name` only when a district-name source exists.
- `subnatid2` is still stored as a string even when only the code is available.
- No geographic names are invented.
- `subnatid3` is left blank when the third administrative level is not being harmonized.
- `subnatidsurvey` reflects survey representativeness rather than duplicating another field by habit.
- If `subnatidsurvey` is blank, the reason should be documented in the do-file or CSD.

## Search tips
Look for geography labels and names in the raw files:

```bash
rg -n "province|district|state|region|adm" /path/to/survey
```

If Stata value labels may hold the names, inspect them directly in Stata:

```stata
describe raw_geo_var
label dir
label list label_name
```
