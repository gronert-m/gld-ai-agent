# Classification crosswalks

A classification band table is data, not code. These files hold the ISIC and
ISCO consistency rules that `scripts/validate_step3_dataset.py` applies when it
checks a harmonized dataset's derived categories against its raw classification
codes.

`index.json` is the registry: it maps a version token (the value carried in the
harmonized `isic_version` / `isco_version` variables, as constrained by
`gld-schema/gld_schema_seed.yaml`) to the file holding its rule. A version that
is not in the registry has no crosswalk and is rejected loudly; it is never
silently defaulted to another version's table.

Every file declares `consistency`:

- `supported` — the file carries a rule and the gate applies it.
- `not_applicable` — the gate does not auto-verify this version, either because
  GLD has no usable rule for it or because auto-verifying it here would make
  Step 3 and Step 5 disagree for the whole version. The gate emits an explicit
  `not_applicable` record naming the version and the reason. A `not_applicable`
  record is not a passing check: the relationship is unverified and needs a
  human. The file states its reason in `not_applicable_reason`.

The rules are the same ones Step 5 applies in
`gld-single-year-validation/scripts/gld_validation/checks_bivariate.py`
(`_correct_isic3`, `_correct_isic4`, `isco_map`). Each file records that
lineage in `derived_from` so the two gates stay one rule, not two.

Before this directory existed, `validate_step3_dataset.py` hardcoded the ISIC
Rev.3 division bands and applied them to every survey, so a correct ISIC Rev.4
harmonization (division 10, food manufacturing, is `industrycat10 = 3` under
Rev.4 and 2 under Rev.3) could not pass Step 3, which blocked Steps 4, 5 and 6.

## Adding a version

1. Write the file with `$id`, `classification`, `version`, `consistency`, the
   variable names it relates, and the band or prefix table.
2. Add it to `index.json` under its classification.
3. Add the version token to `allowed_values` for `isic_version` / `isco_version`
   in `gld-schema/gld_schema_seed.yaml` if it is not already there.
4. Mirror the rule in Step 5's `checks_bivariate.py`, or the two gates diverge.
