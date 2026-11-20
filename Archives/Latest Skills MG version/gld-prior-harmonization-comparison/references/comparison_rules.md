# Step 4 Comparison Rules

## Survey identity and prior selection

The current id must match `CCC_YYYY_Survey`, where the survey component contains
letters, digits, or hyphens. Survey folders whose year component is a range such
as `2017-2023` are ignored.

Search only the same country and survey series in the cached `GLD/` corpus.
Eligible years are `current year - 6` through `current year - 1`. Select:

1. the greatest eligible survey year;
2. within that year, greatest `vermast`;
3. within that master version, greatest `veralt`;
4. only a folder ending `_A_GLD`.

No eligible prior is a successful `no_prior` result. Do not fetch or refresh the
large corpus automatically.

## Prior classification and questionnaire status

Look for a prior `*_source_data_schema.json` under:

```text
[archive]/CCC/CCC_YYYY_Survey/*_A_GLD/Work/1 - Metadata Comparison/
```

If present, classify the prior as `ai_assisted`. Project both source schemas to
stable questionnaire fields only:

- normalized unit structure;
- raw variable name and type;
- normalized raw variable label;
- value-label code and normalized value-label text;
- normalized universe.

Exclude file paths, filenames, record/variable counts, missingness, observed
ranges, dates, and order. Order changes may be discussed as context but do not
make the projected questionnaire different.

If no prior source schema exists, classify it as `manual`. Determine
questionnaire status from the source signatures of all manual targets. A
questionnaire is unchanged only when every target uses exactly the same raw
variables as the current mapping: all current sources occur in the prior block,
and no other prior/current raw variable occurs there.

## Hard-coded targets

Manual comparison targets:

```text
subnatid1, marital, <highest-safe education target>, lstatus, empstat, whours
```

AI-assisted comparison targets:

```text
hhid, pid, weight, weight_q, weight_m, subnatidsurvey,
<highest-safe education target>, migrated_binary, migrated_years,
isic_version, isco_version, industrycat_isic, occup_isco,
lstatus, lstatus_year
```

The education target is exactly the Step 2 `highest_safe_target`: `educat7`,
`educat5`, or `educat4`. If Step 2 records `none`, omit the dynamic education
entry. The target lists are code constants, not read from the current template.

## Stata preprocessing and tag integrity

For source detection and code comparison, remove comments outside quoted
strings:

- a line whose first non-space character is `*`;
- `//` and everything after it;
- everything from `/*` through `*/`, including multiline blocks.

Then ignore line endings, blank lines, tabs, indentation, and redundant
whitespace outside quoted strings. Preserve quoted-string contents.

Each comparison target must have exactly one canonical `*<_target_>` /
`*</_target_>` block in each harmonization. Missing, duplicate, unclosed, or
multiply defined blocks stop the comparison.

## Comparison branches

If the questionnaire changed, record source-signature evidence and ask the AI
for a brief high-level note per target. Do not perform or report detailed code
equivalence.

If the questionnaire is unchanged, compare the normalized executable code in
each tagged block. Python records equality, hashes, and a bounded diff. The AI
explains only meaningful differences.

Country Survey Details from GLD GitHub `main` and the previous master folder's
documentation are context for explanatory notes. They never alter deterministic
selection or equality results.
