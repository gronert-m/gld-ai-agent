---
name: gld-classification-code-report
description: Use when adding or recreating a GLD report section that documents industry and occupation code inspection. Guides raw code-length checks, candidate zero-padding/truncation configurations, broad-variable triangulation, gld_isic_check and gld_isco_check runs, and a table explaining the best ISIC/ISCO mapping choice.
---

# GLD Classification Code Report

Use this skill to add or review the `# Industry and occupation classifications`
section of `{ISO3}_{YEAR}_report.md`. It documents the *process* by which raw industry
and occupation codes are matched to ISIC and ISCO — not just the final coding
decision. A reviewer should be able to see what the raw code looks like, what the
documentation says, which formatting options were tested, which version matched
best, what stays unmatched, and why the chosen GLD coding is defensible.

This is an **evidence/documentation** section. The harmonization rules
themselves live in the companion coding skills `gld_isic_industry` (ISIC version +
`industrycat_isic`) and `gld_isco_occupation` (ISCO version + `occup_isco`).
Those skills also point to the shared helper files used by the local `gld_isic_check`
and `gld_isco_check` ado programs. Use those coding skills and helper checks for
the actual coding logic; use this skill to show the work in the report.

Terms used here:
- **Code shape**: the digit-length and structure of raw classification codes
  (e.g. 3 digits only, or mixed 1-4 digits; numeric vs string storage).
- **Helper-file match**: the share of distinct raw industry/occupation codes
  that match the shared ISIC/ISCO universe file for a candidate version + padding
  config. `gld_isic_check` / `gld_isco_check` compute this against the universe
  tool (see `references/sources.md`).
- **Candidate formatted string**: a test version of the raw code converted to a
  standardized string before matching, for example by preserving leading zeros,
  padding to four digits, truncating extra digits, or appending trailing zeros.
- **Justified mapping**: a version/level choice backed by the full observed code
  set plus documentation, not a few examples or a single high match rate.

## Bundled resources

- `scripts/code_shape_and_match.do` — inspects raw code shape and runs the
  candidate-configuration match sweep (`gld_isic_check` / `gld_isco_check`) for
  each version, writing three CSVs. Fill the USER INPUTS block; do not change the
  padding/match logic.
- `assets/classification_section_template.md` — the exact section template to
  copy and fill from the CSVs. Do not invent a different table format.
- `references/sources.md` — the ISIC/ISCO universe-check tool and GLD Manual
  links, plus the code-level (unweighted) evidence rule.

## Workflow

1. **Document the classification evidence (Step 0).** Before testing matches,
   record what the source materials say. Check raw variable/value labels,
   questionnaire coding boxes, interviewer/coder instructions, codebooks, data
   dictionaries, methodology notes, classification annexes, and crosswalk files.
   State whether the classification is *documented* or only *inferred* from
   matching, and whether it names ISIC/ISCO directly, a national classification,
   NACE, or another regional system.
2. **Inspect raw code shape (Step 1) and run the match sweep (Step 2).** Run
   `scripts/code_shape_and_match.do`. It reports code shape per raw variable and
   the match rate of each candidate configuration against each tested version.
   Save the CSVs in the harmonized survey `Work` folder beside
   `{ISO3}_{year}_report.md`. Always test the detailed source code before using
   a broad derived classification. Broad industry, section, occupation, or
   major-group variables are triangulation sources, not the default source for
   `industrycat_isic` or `occup_isco`.
3. **Fill the candidate decision table (Step 3).** The report must include the
   literal candidate decision table from the template. At minimum, test raw as
   stored, leading-zero padding, first two digits of the padded code plus
   `00`, and any other
   candidate that is plausible from the raw code shape or documentation. The
   agent may and should add other candidates when the survey evidence makes them
   relevant, such as first four digits, three digits plus trailing `0`,
   section-letter mapping, or a documented national crosswalk. For each
   candidate, summarize match evidence, triangulation evidence, and the reason
   it was chosen or rejected.
4. **List unresolved codes (Step 4).** If codes remain unmatched under the best
   configuration, list the highest-case ones and summarize the rest. For
   industry and occupation, use the denominator of nonmissing detailed source
   observations in the relevant universe before recoding invalid values to
   missing. If any single invalid or unmatched code, or all invalid or unmatched
   codes together, account for more than 1 percent of that denominator, flag the
   issue for human review.
5. **Fill the template and conclude (Step 5).** Copy
   `assets/classification_section_template.md` into the report, populate it from
   the CSVs, and write the conclusion prose after each results table.

For secondary-job industry/occupation variables, state whether they use the same
source classification and code format as the main-job variables; if they differ
or are missing, say so explicitly.

If raw labels, value labels, questionnaire wording, codebook labels, or
technical-document text are not in English, preserve the original and add an
English-translation column immediately after the raw-label/raw-description/
source-text column. That is the only permitted extra column.

## Placement

Place this section after the last preceding section present in the report. The
canonical section order and heading-to-skill map are owned by
`gld-full-survey-report` — defer to it rather than naming a specific neighboring
section here. Use the top-level heading `# Industry and occupation
classifications`, with `## Industry` and `## Occupation` subsections.

## Scope boundary

Do not use this section to propose survey-specific mappings for `industrycat5` or
`industrycat4`. Those are given downstream GLD variables. The industry evidence
should support `isic_version`, `industrycat_isic`, and the defensibility of
`industrycat10`.

## Decision rules

For each classification, the conclusion must answer:
- Does the data label, questionnaire, codebook, or technical documentation state
  which classification system is used — or is it only empirically inferred?
- Is the classification directly ISIC/ISCO, a national/regional system, or
  inferred?
- Is the raw code generally compatible with ISIC/ISCO, and which version fits
  best across the *full* observed code set?
- If the raw code has unexpected length or unresolved codes, what competing
  formatting hypotheses were tested in the candidate decision table and what
  triangulation evidence supports the final decision?
- Was the detailed source code tested before any broad derived classification
  was considered as a coding source?
- If a broad variable is used instead of the detailed code, why is the detailed
  code unavailable, invalid after defensible transformations, or contradicted by
  source documentation?
- At what level can it be mapped defensibly?
- Should GLD keep detailed codes, collapse to first two digits plus `00`, or
  leave unresolved codes missing (the documented fallback)?
- For industry, is `industrycat10` derived from the same source chosen for
  `industrycat_isic`? If not, what documented reason justifies the separate
  source?
- For industry, after `isic_version` is determined, is `industrycat10` derived
  from `industrycat_isic` using the ISIC Rev. 3, Rev. 3.1, Rev. 4 numeric, or
  Rev. 4 section-letter rule?
- For industry or occupation, do invalid or unmatched codes recoded to missing exceed the
  human-review threshold, either as one code above 1 percent of nonmissing
  source observations or as a combined unmatched group above 1 percent?

<!-- NOTE (preserved logic): the candidate set (raw, leading-zero pad to the documented width, first two digits of the padded code + "00", first four digits of the padded code for a width above 4, 3-digit + trailing "0" for a width of 3) and the version-choice rules are harmonization decisions, preserved in scripts/code_shape_and_match.do and Codes/tools/classifications.py. The owner removed the unpadded first two digits + "00" on 2026-09-30, because it moved 111 (really 0111) to 1100. -->

Prefer the GLD ISIC/ISCO universe-check tool (see `references/sources.md`) as the canonical way to test raw codes against the official code universe: it is the GLD ecosystem's single check for this and does not depend on a Stata ado. If you instead use a local `gld_isic_check` / `gld_isco_check` ado, confirm its exact call signature (version flag, expected variable name and type) from its own help or source before running — do not guess the arguments.

## Guardrails

- Do not invent more detailed ISIC/ISCO codes from labels.
- Do not compare numeric raw codes to helper files without testing leading-zero
  padding; numeric storage can hide leading zeros.
- Do not assume padding at the beginning or end — test both plausible
  configurations when code length is ambiguous.
- Do not stop with only the minimum candidate rows if the code shape suggests
  another plausible interpretation. Add survey-specific candidates and explain
  why each is chosen or rejected.
- Do not declare a code invalid before testing whether the mismatch is caused by
  leading zeros, trailing zeros, truncation, or extra source digits.
- Use broad or derived industry/occupation variables as triangulation evidence
  when present, but do not treat them as automatically authoritative.
- Do not use a broad industry, section, occupation, or major-group variable as
  the coding source only because it is cleaner, labeled, or easier to map.
- Always test the detailed source code first. A broad variable may confirm,
  flag, or explain the detailed-code decision, but it should not replace the
  detailed code unless the report documents why the detailed code is unusable.
- If broad variables disagree with detailed codes, document the mismatch and
  explain which source is more defensible.
- For industry, do not let aligned downstream variables come from conflicting
  sources. If `industrycat_isic` comes from the detailed code, `industrycat10`
  should be derived from that same coded value unless a documented exception is
  more defensible.
- Do not repair detailed codes from labels alone or from smoother year-to-year
  distributions.
- Do not choose a version from a few examples; use the full observed code set.
- Do not let a 100% helper-file match override contradictory documentation
  without flagging the contradiction.
- If using a derived/converter variable from the raw file, still inspect the
  original raw code.
- Do not propose manual mappings for `industrycat5` or `industrycat4`.
- Do not leave invalid or unmatched classification codes invisible. If any codes
  are recoded to missing after all defensible transformations and fallbacks,
  report the distinct codes, case counts, share of nonmissing source
  observations, action, and reason.

## Validation

Before finalizing, confirm: the classification-evidence row distinguishes
documented from inferred; code shape was checked on the original raw code (not
only a converter variable); match rates are code-level (distinct codes) unless
the user asked otherwise; broad or major-group variables were checked when
available as triangulation rather than default coding sources; the candidate
decision table includes the minimum required candidate rows plus any additional
survey-specific candidates made plausible by the raw code shape; the chosen
version reflects the full observed code set; unresolved
codes were not declared invalid before plausible formatting hypotheses were
tested; and any documentation/match contradiction is flagged rather than
silently resolved. Also confirm that the unmatched-code table is
present when any code is recoded to missing, the 1 percent human-review rule is
applied, and, for industry, `industrycat10` is derived from the chosen
`industrycat_isic` source after `isic_version` is determined.
