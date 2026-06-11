---
name: "gld_isic_industry"
description: "Use when identifying `isic_version` and creating `industrycat_isic` in GLD harmonization do-files. Helps compare raw survey industry codes to the shared ISIC helper file, decide whether the survey uses `isic_2`, `isic_3`, `isic_3_1`, or `isic_4`, and determine when `industrycat_isic` can retain the raw detailed code versus when it should fall back to a higher-level grouping."
---

# GLD ISIC Industry

## When to use
- Review or write `isic_version`.
- Review or write `industrycat_isic`.
- Compare a survey's raw industry codes against the shared ISIC helper file.
- Decide whether the survey industry classification is an exact ISIC match or only a grouped adaptation.

## Core reference
Use this file as the master lookup:

- `/Users/angelosantos/Documents/GitHub/gld/Support/D - Q Checks/Single survey checks/Helper_programs_1.5/isic_codes.txt`

It contains:
- `Code`
- `Label`
- `Version`

The `Version` field is the reference for:
- `isic_2`
- `isic_3`
- `isic_3.1`
- `isic_4`

When writing GLD output, normalize `isic_3.1` to:
- `isic_3_1`

## Working rule
There are two separate decisions:

1. What is the survey's `isic_version`?
2. Can `industrycat_isic` retain the detailed raw industry code?

Do not treat those as the same question.

Do not manually map or revise `industrycat5` or `industrycat4`. Treat them as given downstream GLD variables. This skill focuses on `isic_version`, `industrycat_isic`, and the evidence needed for `industrycat10`.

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

## Step 2: Determine `isic_version`
Start with the first two digits of the detailed or grouped industry code.

This is the preferred workflow:

1. Extract the first two digits of the survey industry classification.
2. Compare that set to the helper file by `Version`.
3. Choose the version that gives the cleanest complete match.

Practical rule:
- if the survey's first-two-digit industry groups completely match one ISIC version, use that version for `isic_version`
- if multiple versions are plausible, prefer the one whose labels and structure match the survey wording best
- if the survey is clearly a national adaptation of an ISIC family, set `isic_version` to that family even if the detailed codes are grouped rather than official full-detail codes

For the GLD do-file, valid values are usually:
- `isic_2`
- `isic_3`
- `isic_3_1`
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
- `isic_3.1` in the helper file is converted to `isic_3_1` in the GLD do-file.
- `isic_version` is chosen from the survey's full set of first-two-digit groups, not from a few examples.
- `industrycat_isic` keeps 4-digit detail only when the 4-digit match is exact.
- Grouped or ambiguous survey codes are truncated to the first two digits and stored as `XX00`.
- The fallback is applied only to nonmissing raw industry codes.
- If raw codes are numeric, leading zeros are restored before taking the first two digits.
- Any cases still inconsistent after fallback are documented and left missing.
- `industrycat_isic` is restricted to the employed universe where appropriate.
- `industrycat5` and `industrycat4` are not manually mapped or revised.

## Search tips
Find the helper file quickly:

```bash
rg -n "\"Version\"" "/Users/angelosantos/Documents/GitHub/gld/Support/D - Q Checks/Single survey checks/Helper_programs_1.5/isic_codes.txt"
```

Inspect industry variables in GLD scripts:

```bash
rg -n "industry_orig|industrycat_isic|isic_version" /Users/angelosantos/Documents/GitHub/gld/GLD -g '*_ALL.do'
```

Check raw survey industry values:

```bash
python3 - <<'PY'
import pandas as pd
df = pd.read_stata('/path/to/file.dta', columns=['raw_industry_var'], convert_categoricals=True)
print(df['raw_industry_var'].dropna().unique()[:100])
PY
```
