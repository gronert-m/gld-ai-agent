---
name: gld_hh_head_recode
description: Use when creating or reviewing GLD relationharm coding and the household head count is not exactly one within household. Checks first whether each household has exactly one head, and if not, applies the standard GLD fallback rule using sex and age to reconcile headship.
---

# GLD Household Head Recode

Use this skill when coding or reviewing `relationharm` and there is any chance that the delivered file has no household head or more than one household head within household.

## Core rule

First check whether each household has exactly one head.

- if each household has exactly one head, do not recode headship
- if any household has zero heads or more than one head, apply the GLD fallback rule

## GLD fallback rule

When headship must be reconciled, use a simple within-household priority ranking.

Create a ranking that prioritizes:

- current head status first
- then male over female
- then older over younger

In practice, the shortcut is to sort households by:

- `relationharm` head status
- sex
- age

and use the household rank `1` person as the determinant for the most likely head.

### Concrete example

Suppose one household has these four people after the initial `relationharm` recode:

| pid | relationharm | male | age |
|---|---:|---:|---:|
| A | 1 | 0 | 62 |
| B | 1 | 1 | 55 |
| C | 3 | 1 | 28 |
| D | 5 | 0 | 25 |

This household has more than one reported head because both `A` and `B` have
`relationharm == 1`.

Build the priority ranking by sorting within household on:

1. current head status first
2. male before female
3. older before younger

That gives this ranking:

| rank | pid | relationharm | male | age |
|---:|---|---:|---:|---:|
| 1 | B | 1 | 1 | 55 |
| 2 | A | 1 | 0 | 62 |
| 3 | C | 3 | 1 | 28 |
| 4 | D | 5 | 0 | 25 |

Then apply the rule:

- keep rank `1` (`B`) as `relationharm = 1`
- recode the other reported head (`A`) to `relationharm = 5`
- leave `C` and `D` unchanged

For a zero-head household, do the same ranking, then simply assign
`relationharm = 1` to rank `1`.

### Stata pattern

Use a compact pattern like this:

```stata
gen byte reported_head = relationharm == 1 if !missing(relationharm)
bys hhid: egen byte nheads = total(reported_head)
gen byte head_priority = reported_head
gsort hhid -head_priority -male -age
by hhid: gen long hh_rank = _n

replace relationharm = 1 if nheads == 0 & hh_rank == 1
replace relationharm = 5 if nheads > 1 & reported_head == 1
replace relationharm = 1 if nheads > 1 & hh_rank == 1

sort hhid pid
drop reported_head nheads head_priority hh_rank
```

This example assumes:

- `relationharm == 1` means head
- `male == 1` means male
- larger `age` means older
- `pid` can be used to restore a stable order after `gsort`

Then apply:

- if a household has zero heads, assign category `1` to the rank `1` person
- if a household has more than one reported head, keep only the rank `1` person as category `1`
- recode the other reported heads to category `5` (`Other relatives`)

## Important scope rule

Only touch household head assignments.

- in zero-head households, assign one head using the fallback rule
- in multiple-head households, demote only the extra reported heads
- do not rewrite the rest of the relationship structure unnecessarily

## Documentation

Whenever this rule is used:

- add a short note in the `relationharm` block of the do-file
- document the issue in the harmonization notes workbook if that workflow is being used

The note should say:

- the delivered file did not yield exactly one head per household
- GLD house style was applied
- the fallback uses eldest male, otherwise eldest female
- zero-head households are assigned one head using the rank `1` person
- extra reported heads are recoded to `5`

## Validation

- after recoding, each household should have exactly one `relationharm == 1`
- only the head assignments should change
- households that already had exactly one head should remain unchanged
- delete any helper variables created for the ranking before leaving the block
