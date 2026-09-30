---
name: gld_isic_industry
description: Use when identifying `isic_version` and creating `industrycat_isic` in GLD harmonization do-files. Helps compare raw survey industry codes to the shared ISIC helper file, test ambiguous leading-zero, trailing-zero, truncation, and extra-digit hypotheses, triangulate against broad industry variables, decide whether the survey uses `isic_2`, `isic_3`, `isic_3.1`, or `isic_4`, and determine when `industrycat_isic` can retain the raw detailed code versus when it should fall back to a higher-level grouping.
---

# GLD ISIC Industry

## When to use
- Review or write `isic_version`.
- Review or write `industrycat_isic`.
- Compare a survey's raw industry codes against the shared ISIC helper file.
- Decide whether the survey industry classification is an exact ISIC match or only a grouped adaptation.

## Bundled resources
- `references/sources.md` — link to the shared ISIC/ISCO universe tool (master `isic_codes.txt`) and the helper-file discovery + existence-check commands.
- `scripts/gld_isic_check.ado` — Stata helper that tests a candidate industry-code variable against every ISIC version in the GLD helper universe and reports the share of distinct codes that match each version.
- `scripts/industrycat10_from_isic.do` — Stata copy/paste template that derives `industrycat10` from the chosen `isic_version` and `industrycat_isic` value.

## Core reference
Use the shared `isic_codes.txt` helper file as the master lookup. Do not hardcode an absolute path — discover it in your local checkout and confirm it exists:

```bash
ISIC_HELPER=$(find / -name 'isic_codes.txt' 2>/dev/null | head -1)
test -f "$ISIC_HELPER" && echo "found: $ISIC_HELPER" || echo "MISSING — fetch from the ISIC/ISCO universe tool (see references/sources.md)"
```

It contains:
- `Code`
- `Label`
- `Version`

The `Version` field is the reference for:
- `isic_2`
- `isic_3`
- `isic_3.1`
- `isic_4`

Write `isic_3.1` in the GLD do-file, the same token as the helper file and the GLD manual (Survey & ID module).

## Working rule
There are two separate decisions:

1. What is the survey's `isic_version`?
2. Can `industrycat_isic` retain the detailed raw industry code?

Do not treat those as the same question.

Do not manually map or revise `industrycat5` or `industrycat4`. Treat them as given downstream GLD variables. This skill focuses on `isic_version`, `industrycat_isic`, and the evidence needed for `industrycat10`.

Always test the detailed source code before using a broad derived classification. A broad industry, section, or derived category may confirm, flag, or explain the detailed-code decision, but it should not replace the detailed code unless the report documents why the detailed code is unavailable, invalid after all defensible transformations, or contradicted by source documentation.

After choosing the source for `industrycat_isic`, derive `industrycat10` from that same coded value. Do not derive `industrycat10` from a separate broad variable when that broad variable disagrees with the detailed-code source. If the report recommends using a separate broad variable anyway, it must document the disagreement and why the broad source is more defensible.

## Step 1: Inspect the survey industry variables
Find the raw industry variables first. In many surveys there are three levels:
- a detailed raw industry code, often used for `industry_orig`
- a grouped intermediate code
- a broad 1-digit code used for `industrycat10`

Typical commands:

```bash
python3 - <<'PY'
import pandas as pd
from pathlib import Path
p = Path('/path/to/h_12.dta')
df = pd.read_stata(p, columns=['q12_16','q12_16_a','q12_16_b'], convert_categoricals=True)
for col in ['q12_16','q12_16_a','q12_16_b']:
    s = df[col].dropna()
    print('\\nCOLUMN', col)
    print('n_unique', s.nunique())
    print(s.cat.categories.tolist()[:50] if hasattr(s, 'cat') else sorted(s.unique())[:50])
PY
```

Look at:
- the number of digits in the raw code
- whether labels are standard ISIC wording or survey-specific grouped wording
- whether there is already a grouped 2-digit or 1-digit version in the raw data
- whether there is a broad industry, section, or derived industry variable that can triangulate the detailed code

Detailed-code-first rule:
- identify the most detailed raw industry code available
- test that detailed code before considering a broad industry or section variable as the coding source
- use broad variables to triangulate the detailed-code decision, not as the default source for `industrycat_isic` or `industrycat10`
- switch to the broad variable only when the detailed code is unavailable, invalid after all defensible transformations, or contradicted by documentation, and document that decision in the report and do-file note

## Step 2: Determine `isic_version`
Start with the first two digits of the detailed or grouped industry code.

This is the preferred workflow:

1. Extract the first two digits of the survey industry classification.
2. Create candidate formatted code variables for plausible transformations.
3. Run `gld_isic_check` on each candidate variable.
4. Compare the percent of distinct codes matched by `Version`.
5. Choose the version and transformation with the strongest evidence.

Practical rule:
- if the survey's first-two-digit industry groups completely match one ISIC version, use that version for `isic_version`
- if multiple versions are plausible, prefer the one whose labels and structure match the survey wording best
- if the survey is clearly a national adaptation of an ISIC family, set `isic_version` to that family even if the detailed codes are grouped rather than official full-detail codes
- a 100 percent `gld_isic_check` match is strong evidence that the candidate codes exist in that ISIC version, but it does not override contradictory documentation, labels, or broad-variable triangulation

For the GLD do-file, valid values are usually:
- `isic_2`
- `isic_3`
- `isic_3.1`
- `isic_4`

## Step 3: Handle leading zeros before matching detailed codes
Detailed ISIC codes are often stored numerically in the survey.

That means:
- `0100` appears as `100`
- `0111` appears as `111`

Before matching detailed codes to the helper file, pad them with leading zeros to 4 digits.

Examples:
- `100` -> `0100`
- `111` -> `0111`
- `500` -> `0500`

Do not compare raw numeric industry codes to the helper file without zero-padding first.

## Step 3A: Run the ISIC universe check

When Stata is available, run the bundled `gld_isic_check.ado` during analysis.
This is the preferred way to compare candidate industry-code variables across
all ISIC versions.

Add the skill's script folder to the Stata adopath:

```stata
adopath ++ "/path/to/gld_isic_industry/scripts"
```

For each plausible candidate variable, run:

```stata
gld_isic_check, industry(candidate_industrycat_isic)
gld_isic_check, industry(candidate_industrycat_isic) show
```

The command reports the percent of distinct nonmissing candidate codes that match
each ISIC version. With `show`, it lists codes not found in each version.

Use the output as follows:

- If one candidate transformation gives a 100 percent match for one ISIC version
  and source documentation or labels do not contradict it, treat that as strong
  evidence for `isic_version` and the candidate coding level.
- If several versions give 100 percent matches, use documentation, labels, code
  structure, and broad-variable triangulation to choose among them.
- If no candidate gives a 100 percent match, list the unmatched codes from
  `show`, count affected observations in the raw data, and decide whether the
  defensible coding level is detailed, first two digits plus `00`, or missing.
- Do not choose a version from the highest percent alone if the remaining
  unmatched codes are substantively important or contradict documentation.

The check is code-level, not observation-weighted. Always supplement it with
unweighted affected-case counts for unmatched codes.

Human-review rule for unmatched industry codes:

- Use the denominator of nonmissing detailed source industry observations in the
  relevant universe before invalid values are recoded to missing.
- If any one invalid or unmatched raw code accounts for more than 1 percent of
  that denominator, flag the code for human review.
- If all invalid or unmatched raw codes together account for more than 1 percent
  of that denominator, flag the industry coding decision for human review.
- In the report, include a table with raw code, candidate formatted code,
  label or raw description, cases, share of nonmissing source, action, and
  reason.
- In the do-file note, state how many distinct codes and cases were recoded to
  missing after all defensible transformations and fallbacks.

## Step 4: Build `industrycat_isic`
This variable should retain the detailed raw industry code only when the match is complete at the 4-digit level.

Rule:
- always check the existing raw industry codes against the chosen ISIC version before deciding how to code `industrycat_isic`
- if the detailed survey industry code can be matched completely to the helper file at 4 digits within the chosen ISIC version, retain that detailed code in `industrycat_isic`
- if the detailed code does not match completely at 4 digits, do not force a fake detailed ISIC value
- instead, fall back to the first two digits
- `industrycat_isic` should still be stored as a 4-digit string, so when using the first two digits append `00`

In other words:
- exact 4-digit match -> keep the detailed 4-digit ISIC code as a string
- no exact 4-digit match -> use the first two digits and append `00`

This protects the GLD variable from looking more precise than the survey classification really is.

Operational rule:

- apply the two-digit plus `00` fallback only for nonmissing raw industry codes
- after building `industrycat_isic`, check again that the retained values are consistent with the chosen ISIC version
- if some cases are still inconsistent after the fallback, document those cases in the do-file note and set `industrycat_isic` to missing for those observations
- when setting values to missing because the code is not defensible, mention the number of affected cases in the comment

## Decision rule for partial or grouped survey codes
Use this logic:

- If raw detailed codes are really grouped national categories based on ISIC, they may still support `isic_version` but not a valid 4-digit `industrycat_isic`.
- If the raw codebook uses labels that collapse several official ISIC categories into one survey category, keep the version identification, but truncate `industrycat_isic` to the first two digits.
- Do not invent four-digit codes from labels.
- When truncating to the first two digits, format the result as a 4-digit string:
  - `11` -> `1100`
  - `01` -> `0100`
  - `50` -> `5000`
  - `96` -> `9600`

Important:

- if the raw industry code is numeric, do not append `00` to the raw integer directly
- first restore the code to a zero-padded 4-digit string
- only then take the first two characters and append `00`

Examples:

- raw numeric `100` may actually represent `0100`, so the fallback must produce `0100`, not `10000`
- raw numeric `111` may represent `0111`, so the fallback should come from `substr("0111",1,2) + "00"` -> `0100`

## Ambiguous formatting and triangulation protocol

When raw industry codes have unexpected length or fail the helper check, do not declare them
invalid until plausible formatting explanations have been tested.

Test the relevant hypotheses:

- raw code as stored
- numeric code padded to 4 digits with leading zeros
- first 4 digits of a longer source code
- first two digits plus `00`
- two-digit raw code plus `00`
- other documentation-supported transformations from the codebook or questionnaire

For each candidate, inspect:

- distinct codes matched and unmatched against the helper file
- observation count attached to unmatched codes
- whether the implied two-digit group or ISIC section agrees with any broad industry variable
- whether labels, questionnaire wording, or coder instructions support or contradict the candidate
- whether the same logic works for secondary-job industry variables, if present

Do not choose a candidate only because it gives a high helper-file match rate. Prefer the
candidate supported by this hierarchy:

1. explicit source documentation
2. helper-file match results for the full observed code set
3. agreement with broad or section-level industry variables in the raw data
4. label meaning
5. consistency between main-job and secondary-job variables

If a broad industry or section variable disagrees with the detailed code, do not automatically
prefer the broad variable. Inspect whether the broad variable appears derived, stale, less
detailed, or inconsistently coded. Prefer the detailed code when it has stronger helper-file and
documentation support, but document the mismatch and affected cases.

If `industrycat_isic` is based on the detailed code, derive `industrycat10` from the same
`industrycat_isic` source so the two GLD outputs remain internally aligned. Do not use a broad
industry variable for `industrycat10` only because it is cleaner or easier to map when it
disagrees with the detailed-code source.

If a code is still invalid after the defensible transformation and after two-digit fallback, set
`industrycat_isic` to missing for those observations and document the raw values and counts.

Do not repair industry codes by guessing from nearby valid codes, labels alone, or smoother
year-to-year distributions. Triangulation can support a defensible broad-level code, but it
cannot create detailed ISIC precision that the source does not support.

## Deriving `industrycat10` from `industrycat_isic`

First determine `isic_version`. Then derive `industrycat10` from
`industrycat_isic`, not from a separate broad industry variable, unless the
report documents why the separate broad source is more defensible. This keeps
`industrycat_isic` and `industrycat10` internally aligned.

For numeric ISIC Rev. 3 or Rev. 3.1 codes, derive `industrycat10` from the first
one or two digits of `industrycat_isic`:

- first digit `0` -> 1 Agriculture
- two digits `10`-`14` -> 2 Mining
- two digits `15`-`37` -> 3 Manufacturing
- two digits `40`-`41` -> 4 Public utilities
- two digits `45` -> 5 Construction
- first digit `5` -> 6 Commerce
- two digits `60`-`64` -> 7 Transport and Communications
- two digits `65`-`74` -> 8 Financial and Business Services
- two digits `75` -> 9 Public Administration
- two digits `80`-`99` -> 10 Other Services, Unspecified

For numeric ISIC Rev. 4 codes, derive `industrycat10` from the first two digits
of `industrycat_isic`:

- `01`-`03` -> 1 Agriculture
- `05`-`09` -> 2 Mining
- `10`-`33` -> 3 Manufacturing
- `35`-`39` -> 4 Public utilities
- `41`-`43` -> 5 Construction
- `45`-`47` and `55`-`56` -> 6 Commerce
- `49`-`53` and `58`-`63` -> 7 Transport and Communications
- `64`-`82` -> 8 Financial and Business Services
- `84` -> 9 Public Administration
- `85`-`99` -> 10 Other Services, Unspecified

If the source uses ISIC Rev. 4 section letters rather than numeric codes, use
the section-letter mapping:

- `A` -> 1 Agriculture
- `B` -> 2 Mining
- `C` -> 3 Manufacturing
- `D` or `E` -> 4 Public utilities
- `F` -> 5 Construction
- `G` or `I` -> 6 Commerce
- `H` or `J` -> 7 Transport and Communications
- `K`, `L`, `M`, or `N` -> 8 Financial and Business Services
- `O`, `P`, or `Q` -> 9 Public Administration
- `R`, `S`, `T`, or `U` -> 10 Other Services, Unspecified

Use `scripts/industrycat10_from_isic.do` as a copy/paste template when writing
the `industrycat10` block. Preserve the standard GLD variable labels and value
labels from the do-file template; do not rewrite label definitions when the
template already defines them.

## Recommended code shape

```stata
*<_isic_version_>
gen strL isic_version = "isic_2"
label var isic_version "Version of ISIC used"
*</_isic_version_>

*<_industrycat_isic_>
/*
Use exact 4-digit ISIC codes only when the raw industry code matches the helper file
after zero-padding. Otherwise fall back to the first two digits.
*/
gen str4 industrycat_isic = ""

* Example pattern:
* tostring raw_industry, gen(raw_industry_str) format(%04.0f)
* replace industrycat_isic = raw_industry_str if exact_4digit_match == 1
* replace industrycat_isic = substr(raw_industry_str,1,2) + "00" if exact_4digit_match != 1 & !missing(raw_industry)
* replace industrycat_isic = "" if unresolved_after_fallback

replace industrycat_isic = "" if lstatus != 1
label var industrycat_isic "ISIC code of primary job 7 day recall"
*</_industrycat_isic_>
```

## Validation checklist
- The helper-file comparison uses zero-padded 4-digit codes.
- `gld_isic_check` is run on each plausible candidate transformation when Stata is available.
- The version/coding decision records the percent of distinct codes matched for each plausible candidate.
- Any unmatched codes from `gld_isic_check, show` have unweighted affected-case counts.
- The GLD do-file writes `isic_3.1`, the same token as the helper file and the GLD manual.
- `isic_version` is chosen from the survey's full set of first-two-digit groups, not from a few examples.
- `industrycat_isic` keeps 4-digit detail only when the 4-digit match is exact.
- Grouped or ambiguous survey codes are truncated to the first two digits and stored as `XX00`.
- The fallback is applied only to nonmissing raw industry codes.
- If raw codes are numeric, leading zeros are restored before taking the first two digits.
- Ambiguous code formats are tested before unresolved values are declared invalid.
- Broad industry or section variables are used as triangulation evidence when present, but not treated as automatically authoritative.
- The detailed industry code is tested before any broad or derived industry variable is used as a coding source.
- If a broad variable replaces the detailed code, the report documents why the detailed code is unavailable, invalid after defensible transformations, or contradicted by source documentation.
- `industrycat10` is derived from the same source chosen for `industrycat_isic`, unless a documented exception explains why a separate broad variable is more defensible.
- `industrycat10` is derived only after `isic_version` is determined, using the appropriate ISIC Rev. 3, Rev. 3.1, Rev. 4 numeric, or Rev. 4 section-letter rule.
- Invalid or unmatched codes recoded to missing are counted by raw code, and any single code or total unmatched group above 1 percent of nonmissing source observations is flagged for human review.
- Any cases still inconsistent after fallback are documented and left missing.
- `industrycat_isic` is restricted to the employed universe where appropriate.
- `industrycat5` and `industrycat4` are not manually mapped or revised.

## Search tips
Find the helper file quickly:

```bash
rg -n "\"Version\"" "$ISIC_HELPER"   # $ISIC_HELPER discovered above
```

Inspect industry variables in GLD scripts (`$GLD_ROOT` = your local clone's `GLD` directory, e.g. `find / -type d -name GLD 2>/dev/null`):

```bash
rg -n "industry_orig|industrycat_isic|isic_version" "$GLD_ROOT" -g '*_ALL.do'
```

Check raw survey industry values:

```bash
python3 - <<'PY'
import pandas as pd
df = pd.read_stata('/path/to/file.dta', columns=['raw_industry_var'], convert_categoricals=True)
print(df['raw_industry_var'].dropna().unique()[:100])
PY
```
