---
name: stata-inlist-limits
description: Use when reading, writing, or debugging Stata code that uses inlist(), especially in GLD do-files. Helps avoid Stata's "expression too long" errors by keeping inlist() calls short, splitting long membership checks across multiple lines, and preferring safer alternatives for long lists of string codes.
---

# Stata inlist Limits

Use this skill whenever a task involves Stata `inlist()` expressions.

The main failure mode is:
- `r(130)` / `expression too long`

This often happens when:
- `inlist()` is used with many string literals
- the expression appears inside `replace`, `gen`, or `count`
- long code lists are packed into one line

## Default rule

Keep `inlist()` calls short.

Preferred rule of thumb:
- no more than 4 string values per `inlist()` call
- no more than 5 numeric values per `inlist()` call unless the expression is clearly short

If the list is longer:
- split it into multiple `replace` lines, or
- use `|` across smaller `inlist()` calls, or
- use a temporary flag variable

## Preferred patterns

Instead of:

```stata
replace occup_isco = "" if inlist(occup_isco, "0100", "0200", "0400", "0500", "0700", "0900", "1500", "3600")
```

Use:

```stata
replace occup_isco = "" if inlist(occup_isco, "0100", "0200", "0400", "0500")
replace occup_isco = "" if inlist(occup_isco, "0700", "0900", "1500", "3600")
```

Or:

```stata
gen byte bad_isco = 0
replace bad_isco = 1 if inlist(occup_isco, "0100", "0200", "0400", "0500")
replace bad_isco = 1 if inlist(occup_isco, "0700", "0900", "1500", "3600")
replace occup_isco = "" if bad_isco == 1
drop bad_isco
```

## Guidance

- Prefer repeated simple `replace` statements over one clever long expression.
- Be extra careful with string-coded ISCO, ISIC, and survey classification variables.
- If the code list is conceptually one set, keep the note comment above it and split only the executable lines.
- Do not assume a line is safe just because it looks short visually; Stata evaluates full expression length, not just line wrapping.

## Good use cases

- cleaning residual invalid ISCO or ISIC codes
- recoding several survey-specific residual categories
- dropping a set of bad string codes
- debugging `r(130)` in harmonization or QC do-files

