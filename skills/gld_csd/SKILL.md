---
name: gld_csd
description: Use when drafting or revising GLD Country Survey Details (CSD) files, especially the main introduction page and the decision of what belongs in the intro versus a separate country-survey-specific note.
---

# GLD Country Survey Details

## When to use
- Draft a new GLD Country Survey Details (CSD) introduction page.
- Revise an existing CSD to match the house style.
- Decide whether a survey-specific issue belongs in the intro or in a separate note.
- Summarize noteworthy harmonization issues for users outside the do-file.

## Bundled resources
- `assets/csd_section_templates.md` — copy-and-fill skeletons for the intro structure and for the sampling, significance-level, industry, and occupation sections.
- `references/sources.md` — the CSD readme, quality-reference example intros, and pattern references, with filename-discovery instructions instead of hardcoded paths.

## Core purpose
The CSD folder documents country- and survey-specific background that is useful for understanding the harmonization but does not belong inside the harmonization do-file itself. Its two main use cases are background details uncovered during harmonization, and additional files used in harmonization. See the CSD readme in `references/sources.md`.

## Repository structure in practice
The CSD repository is organized primarily at the **country/survey-series** level, not the survey-year level.

The dominant pattern is:
- `<country>/<survey>/1. Introduction to ... .md`
- `<country>/<survey>/<additional shared note>.md`

This means:
- usually **one intro per country-survey series**, not one per year
- usually **one shared note per issue/topic**, updated as new rounds are harmonized
- sample-size tables and caveats usually summarize the covered rounds inside the same intro

A few legacy exceptions exist where files sit directly under the country folder or duplicate intros exist. Treat those as legacy structure, not the model to copy.

Default rule:
- Do **not** create year-specific intros such as `1. Introduction to MNG 2024 LFS.md` unless the user explicitly asks for a temporary working draft outside the main repo convention.
- Instead, update the existing series-level intro, for example `MNG/LFS/1. Introduction to MNG LFS.md`.
- If a year-specific issue matters, describe it inside the shared intro or a shared topical note that explains which round(s) are affected.

## Where to put files
Default target for a new CSD:
- `Support/B - Country Survey Details/<country>/<survey>/`

Default file pattern:
- `Support/B - Country Survey Details/<country>/<survey>/1. Introduction to <country/survey>.md`

Additional topical notes live in the same folder, for example `Employment status.md`, `Education.md`, `Industry.md`.

Default placement rules:
- Never create a year subfolder such as `.../<country>/<survey>/2024/` by default.
- Never create a year-specific intro by default.
- If the country-survey folder already exists, update the existing intro and notes there.
- Only create a temporary year-specific working draft if the user explicitly asks.
- When updating an existing CSD, preserve what is already there unless there is a clear reason to change it. For routine updates, prefer extending year coverage, refreshing counts, and adding the new issue that matters rather than rewriting or pruning existing content.

## Style contract
Follow `gld-language-style` for all CSD prose. In practice: no em-dashes, no over-polished AI transitions, and no caveats that are not tied to survey documentation, raw data, or a clear user-facing consequence.

The intro should be:
- written in plain, neutral, explanatory prose
- concise but still informative
- focused on helping a user interpret the harmonized data
- organized around survey facts, comparability, and major caveats
- written at the survey-series level
- updated conservatively when revising an existing file

The intro should **not** become a changelog of harmonization edits, a do-file narrative, a file inventory, a year-by-year derivation memo, an implementation diary, a dump of every issue encountered, or an unnecessary rewrite of a serviceable CSD.

The preferred voice is explanatory rather than procedural, concrete rather than abstract, calm and matter-of-fact rather than defensive, interpretive rather than code-centered, and evidence-bound rather than over-balanced.

Good recurring phrasing patterns in the repository:
- `The GLD codes ...`
- `For this reason, ...`
- `This implies that ...`
- `The precise details are covered in a separate document [here](...).`

## House style
- Write in plain explanatory prose; front-load the point before the evidence.
- Keep the intro focused on survey facts and genuinely useful caveats.
- Do not turn the intro into a changelog of harmonization edits.
- Do not describe local folder structure in the intro unless the note is specifically about data assembly.
- In `Where can the data be found?`, refer to access to the raw data, not the analyst's local workspace.
- Reuse the common restricted-access language where appropriate:
  - `The datasets are not accessible to the public and researchers have to request the data from ...`
  - `The World Bank has been granted access to the datasets, if you work or are part of the World Bank Group, kindly contact the Jobs Group with a formal request for access to gld@worldbank.org`
- If data are public, say so directly and link to the official source.
- Avoid bolding keywords unless the emphasis is genuinely necessary for interpretation; the stronger CSD examples rely mostly on plain prose.
- Do not use em-dashes.

## GLD versus GMD, SARMD, or other comparisons
Use the comparison template owned by `gld-language-style` under "GLD Versus GMD Or SARMD Notes". Do not restate it here. The short version of the rhythm: state the practical issue, explain the questionnaire or raw categories, state what GLD codes, state what the comparator codes or appears to code, and explain why the difference matters for users.

For a single-source noteworthy aspect (no comparator), use the paragraph pattern: what the issue is, why it matters for interpretation or comparability, what GLD did, and where the detailed note is, if one exists.

## What belongs in the intro
Keep in the intro: what the survey is and its type; years covered and sample sizes; basic sampling and representativeness; major series breaks; major classification issues; major questionnaire-vs-raw mismatches; and the major caveats that affect interpretation of headline GLD variables.

Typical worthwhile topics: ICLS change or employment-definition break, weights or sample-design changes, industry/occupation classification issues, variables missing in the raw data despite appearing in the questionnaire, geography changes over time, wage comparability issues, age-universe restrictions.

If a topic does not materially affect interpretation, comparability, or availability of a headline GLD variable, it usually does not belong in the intro.

## What should usually NOT be in the intro
Do not include a topic just because it exists. Usually exclude: implementation details with no user-facing consequence; topics with no real issue; routine merges or IDs that work cleanly; normal second-job coding without a comparability or availability issue; neutral metadata that does not change interpretation; routine variable construction steps; raw-to-harmonized mappings that only matter for coders; local temporary files; and edge cases affecting only a handful of observations.

Example: if household identifiers work cleanly, no household-ID section is needed; if second-job variables are available and straightforward, no need to flag them.

## Intro subsection vs separate note
Keep a short dedicated subsection under `Other noteworthy aspects` when the issue affects interpretation of a core GLD variable, users should see it immediately, and the explanation fits in one or two short paragraphs. Examples: `Employment: Industry Classification`, `Employment: Occupation Classification`, `Concept of employment`, `Wages`.

Create a separate markdown file when the issue is too detailed for the intro, needs tables/screenshots/crosswalks, contains year-by-year logic, explains a full derivation, relies on additional files or correspondence tables, or is important only for users who want more detail. Common separate-note topics: converting between ICLS definitions, industry/occupation correspondence notes, wage derivation notes, employment status mapping notes, panel construction issues, missing-variable inventories, geography crosswalks, data assembly notes.

Separate notes should also usually be **series-level** notes (for example `Employment status.md`, `Converting between ICLS Definitions.md`, `Geographic Information.md`) and explain inside which years are affected. A separate note can be more technical than the intro (mapping tables, year-by-year logic, screenshots, evidence, formulas, alternative interpretations), but should still read as explanation for a user of the harmonized data, not raw do-file commentary.

Decision rule:
- If the issue changes how a user should read the harmonized data at a high level, mention it in the intro.
- If it requires a method explanation, mapping table, or evidence chain, create a separate note.
- If both, give a short intro summary and point to the note with `The precise details are covered in a separate document [here](...).`

Operational test:
- A paragraph that mainly explains how the code was written probably belongs nowhere in the CSD.
- A paragraph that explains how the harmonized data should be interpreted likely belongs in the intro.
- A paragraph that explains why a mapping or derivation was chosen and needs evidence likely belongs in a separate note.

## Section templates
Use the copy-and-fill skeletons in `assets/csd_section_templates.md` for the intro structure and for the sampling-procedure, significance-level, industry-classification, and occupation-classification sections. Pattern references for each are in `references/sources.md`.

Guidance for those sections:
- **Sampling procedure**: state the stable core design, then one short sentence or paragraph on the most important over-time change. Do not turn it into a year-by-year chronology unless the redesign is itself central to interpretation. Do not describe GLD processing or merge logic.
- **Significance level**: state the official level of representativeness first, then mention over-time changes or microdata limitations only when they materially affect interpretation. Do not speculate about representativeness not stated in the reports.
- **Industry and occupation**: state what the survey uses, show the mapping in a compact table, keep wording factual, and avoid saying rounds are "not comparable" unless comparability truly breaks down. If the mapping is approximate, say so in one short sentence after the table. Do not reproduce full correspondence tables in the intro.

## Writing guidance for `Other noteworthy aspects`
- Prefer only the subsections that matter for the survey at hand; do not force the same set across countries.
- If there is no issue, omit the subsection.
- Each subsection should answer: what the issue is, why it matters for the harmonization or interpretation, what GLD did, and whether a separate note has more detail.

## Suggested workflow
1. Read the CSD readme and 3 to 5 relevant intro examples (see `references/sources.md`).
2. Read `gld-language-style` before drafting or revising prose.
3. Check whether the country-survey series already has an intro and related notes.
4. Default to updating those shared files rather than creating year-specific new ones.
5. Use the primary quality references first (KEN/KCHS, RWA/LFS, TZA/ILFS for intros, BGD/LFS for a topical note).
6. Draft the intro skeleton first, then list candidate noteworthy aspects.
7. Remove any item that does not describe a real user-facing issue.
8. For each remaining item, decide whether it belongs in the intro only, the intro plus a separate note, or a separate note only.
9. Write the intro in concise prose and add links to separate notes only where they truly help.
10. Run the final checklist before treating the CSD as done.

## Final checklist
- The file lives at the country/survey-series level and is written for the whole series, not a single round.
- The intro covers survey identity, coverage, access, sampling, and significance level.
- Sample sizes or covered rounds are summarized when useful.
- Only the most important caveats are included, and each noteworthy subsection explains what the issue is and why it matters.
- Detailed mappings or derivations have been moved to a separate note.
- The prose reads like an explanation for users of the harmonized data, not instructions for coders, and follows `gld-language-style` with no em-dashes.
- GLD versus GMD/SARMD comparison text explains questionnaire meaning and user consequence, not only coding differences.
- There is no local workspace or file-management discussion, and no routine merge or ID discussion unless it creates a genuine interpretive caveat.
- If this is an update, existing useful content has been preserved unless there was a clear reason to change it.

## Preferred wording patterns
- `The datasets are not accessible to the public and researchers have to request the data from ...`
- `The World Bank has been granted access to the datasets...`
- `The GLD codes ...`
- `The precise details are covered in a separate document [here](...).`
- `For this reason, ...`
- `This implies that ...`

## Avoid
- local-path explanations in the intro
- file-by-file inventories
- internal harmonization jargon
- comments about the coding process that do not affect interpretation
- overexplaining topics that do not represent a real issue
