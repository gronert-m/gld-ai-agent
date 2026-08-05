---
name: gld-prior-harmonization-comparison
description: >-
  Step 4 of the GLD pipeline. Use after a current survey harmonization has been
  written, executed, and dataset-validated to compare its tagged Stata blocks
  with the canonical prior survey from the same country and survey series. It
  deterministically selects the prior version, establishes whether the source
  questionnaire changed, checks raw-variable use and normalized code, then
  produces an AI-explained Markdown report and JSON evidence sidecar.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# GLD Prior Harmonization Comparison

Compare one completed current harmonization with the most recent eligible prior
harmonization. This is Step 4. It does not revise Step 3 code automatically.

## Year/survey self-containment

This skill reads the prior survey-year read-only, as comparison evidence only.
Its report and JSON sidecar describe and instruct only the current
survey-year's Step 3 output. Never write instructions that direct edits to the
prior survey-year's do-file, crosswalks, or reports; a defect noticed in the
prior year is stated only as an observation, and fixing it there is a separate,
explicit request to the user.

## Preconditions

- Step 3 has written and validated the current tagged Stata program and
  `mapping.json`.
- The program has run successfully and its harmonized dataset passed the basic
  `gld-schema` contract gate.
- The current Step 1 source schema and Step 2 identification decisions remain in
  their standard `Work` folders.
- The cached top-level `GLD/` corpus is available. Do not sync it implicitly.
- The historical local survey archive is available. Its current default is
  `C:\Users\wb529026\WBG\GLD - GLD Files`.

Read [references/comparison_rules.md](references/comparison_rules.md) before
running the comparison. Read [references/output_contract.md](references/output_contract.md)
before producing final artifacts.

## Workflow

1. Run `scripts/compare_prior_harmonization.py`. It selects the canonical prior,
   classifies it as manual or AI-assisted, creates deterministic comparison
   evidence, and writes a draft report plus JSON sidecar.
2. If there is no eligible prior survey, accept the successful `no_prior`
   result and continue the automatic chain.
3. For a comparison result, run `scripts/fetch_country_context.py` to download
   the relevant Country Survey Details Markdown from the live GLD `main` branch.
   Treat it as explanation context, never as deterministic verdict evidence.
4. Review the previous survey documentation, downloaded context, and JSON
   evidence. Write a small assessment JSON with a `summary` and `notes` keyed by
   GLD target. Do not change deterministic booleans or hashes.
5. Run `scripts/render_assessed_report.py` to render the final Markdown and add
   the assessment to the JSON sidecar.
6. Validate the final JSON with `scripts/validate_comparison.py`.

Example deterministic pass:

```powershell
py gld-prior-harmonization-comparison/scripts/compare_prior_harmonization.py `
  --current-survey-id CCC_2024_Survey `
  --current-gld-root "path/to/CCC_2024_Survey_V##_M_V##_A_GLD"
```

Example finalization:

```powershell
py gld-prior-harmonization-comparison/scripts/render_assessed_report.py `
  --evidence-json "..._Prior_Harmonization_Comparison.json" `
  --assessment-json assessment.json `
  --out "..._Prior_Harmonization_Comparison.md"

py gld-prior-harmonization-comparison/scripts/validate_comparison.py `
  "..._Prior_Harmonization_Comparison.json"
```

## Assessment Discipline

- Deterministic Python decides survey/version selection, tag integrity, schema
  projection equality, raw-source signatures, and normalized code equality.
- AI explains meaningful differences. It must not override those results.
- When questionnaires differ, provide one short high-level note for every
  configured comparison target; do not claim line-by-line code equivalence.
- When questionnaires match, explain only targets whose normalized executable
  code differs.
- Missing or duplicate canonical tags are structural failures, not AI judgment
  calls.
- An eligible prior that cannot be read is a failure. Only the genuine absence
  of a prior survey is a successful no-op.

## Outputs

Write both artifacts to:

```text
Work/4 - Prior Harmonization Comparison/
  CCC_YYYY_Survey_Prior_Harmonization_Comparison.md
  CCC_YYYY_Survey_Prior_Harmonization_Comparison.json
```

The report is intended for the eventual combined third human review packet.
Step 4 itself does not introduce a separate human gate.
