# References — Country Survey Details (CSD)

Canonical CSD docs live in the worldbank/gld repo under
`Support/B - Country Survey Details/`. Do not hardcode a local checkout path.
Find a file by name in the checkout, for example:

```bash
rg --files -g "1. Introduction to *.md" "Support/B - Country Survey Details"
find "Support/B - Country Survey Details" -name "Readme.md"
```

CSD base on GitHub:
https://github.com/worldbank/gld/tree/main/Support/B%20-%20Country%20Survey%20Details

## Start here

- CSD Readme (explains the two use cases: background details, and additional
  files used in harmonization):
  `Support/B - Country Survey Details/Readme.md`

## Primary quality references (tone, scope, structure)

Use these first as the model for a strong intro or topical note:

- KEN/KCHS — `1. Introduction to Kenya Continuous Household Survey.md`
- RWA/LFS — `1. Introduction to RWA LFS.md`
- TZA/ILFS — `1. Introduction to TZA ILFS.md`
- BGD/LFS — `Employment status.md` (topical note example)

## Secondary references (examples of particular topics or file structures)

- BGD/LFS — `1. Introduction to BGD LFS.md`
- BGD/QLFS — `1. Introduction to BGD QLFS.md`
- ARM/LFS — `1. Introduction to Armenia LFS.md`
- GEO/LFS — `1. Introduction to Georgian LFS.md`
- GAB/EGEP — `1. Introduction to Gabon EGEP.md`
- BRA/PNAD — `1. Introduction to PNAD.md`
- BRA/PNADC — `1. Introduction to PNADC.md`
- GMB/LFS — `1. Introduction to Gambia  LFS.md`
- MNG/LFS — `1. Introduction to MNG LFS.md`
- NPL/LFS — `1. Introduction to Nepal LFS.md`
- COL/GEIH — `1. Introduction to GEIH.md`

## Separate-note examples

- RWA/LFS — `Deriving employment variables.md`
- RWA/LFS — `Missing variables.md`
- BGD/LFS — `Employment status.md`
- GEO/LFS — `Correspondence_in_Industrial_Classification.md`
- GAB/EGEP — `Industry codes.md`

## Pattern references for the section templates in assets/

- Sampling design: TUR/HLFS, MKD/LFS, COL/GEIH, PSE/LFS
- Geographic significance level: ROU AMIGO, MKD/LFS, TUR/HLFS, IDN/SAKERNAS,
  PAK/LFS, COL/GEIH, XKX/LFS
- Industry/occupation classification: BGD/LFS, MKD/LFS, RWA/LFS, TZA/ILFS, EGY/LFS

## Provenance template (separate skill)

The provenance readme template is owned by `gld_folder_structure`; locate it by
filename rather than hardcoding a path.
