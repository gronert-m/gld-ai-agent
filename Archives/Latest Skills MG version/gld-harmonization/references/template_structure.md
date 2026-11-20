# GLD Harmonization Template Structure

The GLD harmonization `.do` follows a fixed shape. The orchestrator and every
subskill emit code that slots into this structure.

## Canonical Template

The concrete skeleton is the current GLD harmonization template:

<https://raw.githubusercontent.com/worldbank/gld/refs/heads/main/Support/C%20-%20Templates/GLD_Harmonization_Template.do>

Start from a copy of the current template. It already contains the section
headers, variable tags, labels, value-label definitions, fixed derived-variable
logic, and embedded note guidance. The online file is the authority.

## Preamble

Before any code, the commented preamble records:

1. Program name, application/version, authors, and date created.
2. Survey context: country, survey title, year, study ID, collection dates,
   source, sample sizes, sampling method, geographic coverage, and currency.
3. Classification versions: ICLS, ISCED, ISCO, national occupation, ISIC, and
   national industry when present in the current template.
4. Version-control history.

## The 9 Sections

| Section | Content |
|---|---|
| 1 | Set file/folder paths and assemble the working dataset from raw files. |
| 2 | Survey and ID block variables. |
| 3 | Geography block. |
| 4 | Demography block. |
| 5 | Migration block. |
| 6 | Education block. |
| 7 | Training block. |
| 8 | Labour block. |
| 9 | Final cleanup: drop all-missing dictionary variables, order, compress, drop unused value labels, save. |

## Template-Derived Variables (Closed List — Do Not Code From Source)

The current template computes these variables deterministically from another
already-harmonized variable. Do **not** map them from the raw survey data and do
**not** re-derive them with different logic. Code only their parent variable and
let the template's own code produce them:

| Derived variable | Derived from | Template logic |
|---|---|---|
| `educat5` | `educat7` | `recode (4=3)(5=4)(6 7=5)` |
| `educat4` | `educat7`, or `educat5` when that is highest safe | From `educat7`: `recode (2 3 4=2)(5=3)(6 7=4)`; from `educat5`: `recode (2 3=2)(4=3)(5=4)` |
| `industrycat4` | `industrycat10` | `recode (1=1)(2 3 4 5=2)(6 7 8 9=3)(10=4)` |
| `industrycat4_2` | `industrycat10_2` | same recode, secondary job |
| `industrycat4_year` | `industrycat10_year` | same recode, 12-month |
| `industrycat4_2_year` | `industrycat10_2_year` | same recode, secondary 12-month |
| `occup_skill` | `occup` | `1-3=3, 4-8=2, 9=1` |
| `occup_skill_2` | `occup_2` | same, secondary job |
| `occup_skill_year` | `occup_year` | same, 12-month |
| `occup_skill_2_year` | `occup_2_year` | same, secondary 12-month |
| `laborincome` | `t_wage_total_year` | direct assignment |

Section 9 cleanup (keep/order, drop-all-missing, drop-unused-labels, compress,
save) and the education/labour minimum-age corrections are likewise template
logic. Do not encode survey-specific behaviour into them.

The single exception is education: if the survey cannot support the full
`educat7` split, identification selects a lower highest-safe target (`educat5` or
`educat4`) and that target is coded directly; the template still derives the
levels below the highest safe target. See the education subskills.

Always verify the exact code in the current online template before writing the
section.

## Mapping To Subskills

Sections 2-8 correspond to section subskills. Identification decisions are inputs
to these sections, not replacement code.

## Notes

- Harmonize one survey at a time.
- Do not backport later conventions into an old survey unless the current
  template requires them.
- Section 9 is deterministic cleanup and should not encode survey-specific logic.

