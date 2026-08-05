# Cross-Year Precedent (Step 4)

Stage 3 remains self-contained. It harmonizes the current survey from the
current template, schema, manuals, validated identification decisions, and the
survey's own documentation.

Comparing the completed result with a prior same-series survey belongs to
`gld-prior-harmonization-comparison`. Step 4:

- selects the most recent eligible prior survey and canonical master/altered
  version deterministically;
- checks source-variable signatures and, when questionnaires match, normalized
  tagged Stata code;
- uses previous documentation and live Country Survey Details only to explain
  deterministic evidence;
- writes the Step 4 report and JSON sidecar for the later combined review.

Do not use Step 4 precedent to reopen or silently rewrite Step 3 decisions. A
later reconciliation stage or human review may request an explicit correction.

`scripts/index_prior_harmonizations.py` remains a general corpus-inspection
utility. It is not the Step 4 selection or comparison engine.
