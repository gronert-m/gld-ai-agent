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

## Core purpose
The CSD folder documents country- and survey-specific background that is useful for understanding
the harmonization but does not belong inside the harmonization do-file itself.

Start from:
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/Readme.md`

That readme explains the two main use cases:
- background details uncovered during harmonization
- additional files used in harmonization

## Repository structure in practice
The GitHub CSD repository is organized primarily at the **country/survey-series**
level, not at the survey-year level.

The dominant pattern is:
- `<country>/<survey>/1. Introduction to ... .md`
- `<country>/<survey>/<additional shared note>.md`

Examples:
- `MNG/LFS/1. Introduction to MNG LFS.md`
- `MNG/LFS/Employment Status.md`
- `BGD/LFS/1. Introduction to BGD LFS.md`
- `BGD/LFS/Employment status.md`
- `RWA/LFS/1. Introduction to RWA LFS.md`
- `RWA/LFS/Deriving employment variables.md`

This means:
- there is usually **one intro per country-survey series**, not one intro per year
- there is usually **one shared note per issue/topic**, updated as new rounds are harmonized
- sample-size tables and caveats should usually summarize the covered rounds inside the same intro

There are a few legacy exceptions in the repository where files sit directly under the
country folder or where duplicate intros exist. Treat those as legacy structure, not as
the model to copy for new work.

Default rule:
- Do **not** create files such as `1. Introduction to MNG 2024 LFS.md` or other year-specific
  intros unless the user explicitly asks for a temporary working draft outside the main repo
  convention.
- Instead, update the existing series-level intro, for example
  `MNG/LFS/1. Introduction to MNG LFS.md`.
- If a year-specific issue matters, describe it inside the shared intro or in a shared
  topical note that explains which round(s) are affected.

## Where to put files
For a new CSD, the default target location is:
- `Support/B - Country Survey Details/<country>/<survey>/`

Default file pattern:
- `Support/B - Country Survey Details/<country>/<survey>/1. Introduction to <country/survey>.md`

Additional topical notes should live in the same folder:
- `Support/B - Country Survey Details/<country>/<survey>/Employment status.md`
- `Support/B - Country Survey Details/<country>/<survey>/Education.md`
- `Support/B - Country Survey Details/<country>/<survey>/Industry.md`

Concrete examples:
- `Support/B - Country Survey Details/MNG/LFS/1. Introduction to MNG LFS.md`
- `Support/B - Country Survey Details/NPL/LFS/1. Introduction to Nepal LFS.md`
- `Support/B - Country Survey Details/BRA/PNADC/1. Introduction to PNADC.md`

Default placement rules:
- Never create a year subfolder such as `.../<country>/<survey>/2024/` by default.
- Never create a year-specific intro such as `1. Introduction to MNG 2024 LFS.md` by default.
- If the country-survey folder already exists, update the existing intro and notes there.
- Only create a temporary year-specific working draft if the user explicitly asks for it.
- When updating an existing CSD, preserve what is already there unless there is a clear reason to change it.
- For routine updates, prefer extending year coverage, refreshing counts, and adding the new issue that matters rather than rewriting or pruning existing content.

## Main references for style
Use these as the **primary quality references** for tone, scope, and structure:

- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/KEN/KCHS/1. Introduction to Kenya Continuous Household Survey.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/RWA/LFS/1. Introduction to RWA LFS.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/TZA/ILFS/1. Introduction to TZA ILFS.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/BGD/LFS/Employment status.md`

Use these as **secondary references** when you need examples of particular topics or file structures:

- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/RWA/LFS/1. Introduction to RWA LFS.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/BGD/LFS/1. Introduction to BGD LFS.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/BGD/QLFS/1. Introduction to BGD QLFS.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/ARM/LFS/1. Introduction to Armenia LFS.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/GEO/LFS/1. Introduction to Georgian LFS.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/GAB/EGEP/1. Introduction to Gabon EGEP.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/BRA/PNAD/1. Introduction to PNAD.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/GMB/LFS/1. Introduction to Gambia  LFS.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/MNG/LFS/1. Introduction to MNG LFS.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/COL/GEIH/1. Introduction to GEIH.md`

Do not use the Philippines examples as style references if the user asked not to.

## Style contract
When writing or revising a CSD, aim to match the better-quality examples above.

Also follow `gld-language-style` when drafting or revising CSD prose. In practice, this means no em-dashes, no over-polished AI transitions, and no caveats that are not tied to survey documentation, raw data, or a clear user-facing consequence.

The intro should be:
- written in plain, neutral, explanatory prose
- concise but still informative
- focused on helping a user interpret the harmonized data
- organized around survey facts, comparability, and major caveats
- written at the survey-series level
- updated conservatively when revising an existing file

The intro should **not** become:
- a changelog of harmonization edits
- a do-file narrative
- a file inventory
- a year-by-year derivation memo
- an implementation diary
- a dump of every issue encountered during harmonization
- an unnecessary rewrite of an existing CSD that was already serviceable

The preferred voice is:
- explanatory rather than procedural
- concrete rather than abstract
- calm and matter-of-fact rather than defensive
- interpretive rather than code-centered
- evidence-bound rather than over-balanced

Good recurring phrasing patterns used in the repository include:
- `The GLD codes ...`
- `For this reason, ...`
- `This implies that ...`
- `The precise details are covered in a separate document [here](...).`

## Standard structure of the intro file
The intro page usually follows this structure:

1. `What is the survey?`
2. `What does the survey cover?`
3. `Where can the data be found?`
4. `What is the sampling procedure?`
5. `What is the significance level?`
6. `Other noteworthy aspects`

The file name typically follows:
- `1. Introduction to <country/survey>.md`

In practice, that file name refers to the **survey series**, not a specific year.
The intro should usually cover all harmonized rounds for that country-survey combination.

## House style
- Write in plain explanatory prose.
- Keep the intro page focused on survey facts and genuinely useful caveats.
- Front-load the point before giving the evidence.
- Do not turn the intro into a changelog of harmonization edits.
- Do not describe local folder structure in the CSD intro unless the note is specifically about data assembly.
- In `Where can the data be found?`, refer to access to the raw data, not the analyst's local workspace.
- Reuse the common restricted-access language where appropriate:
  - `The datasets are not accessible to the public and researchers have to request the data from ...`
  - `The World Bank has been granted access to the datasets, if you work or are part of the World Bank Group, kindly contact the Jobs Group with a formal request for access to gld@worldbank.org`
- If data are public, say so directly and link to the official source.
- Avoid bolding keywords or phrases unless the emphasis is genuinely necessary for interpretation; the stronger CSD examples rely mostly on plain prose.
- Do not use em-dashes. Use commas, parentheses, colons, or separate sentences.

Preferred paragraph pattern for noteworthy aspects:
- what the issue is
- why it matters for interpretation or comparability
- what GLD did
- where the detailed note is, if one exists

For GLD versus GMD, SARMD, or other coding comparisons, use the same paragraph rhythm but make the comparator explicit:
- what the practical issue is
- what the questionnaire or raw categories mean
- what GLD codes
- what the comparator codes or appears to code
- why the difference matters for users

## What belongs in the intro
Keep in the intro:
- what the survey is and what kind of survey it is
- years covered and sample sizes
- basic sampling and representativeness
- major series breaks
- major classification issues
- major questionnaire-vs-raw mismatches
- major caveats that affect interpretation of headline GLD variables
- only the most important harmonization caveats

Typical worthwhile intro topics:
- ICLS change or employment-definition break
- weights or sample-design changes
- industry or occupation classification issues
- missing variables in the raw data despite appearing in the questionnaire
- geography changes over time
- wage comparability issues
- age-universe restrictions

If a topic does not materially affect interpretation, comparability, or availability of a
headline GLD variable, it usually does not belong in the intro.

## What should usually NOT be in the intro
Do not include a topic in the intro just because it exists.

Usually exclude from the intro:
- implementation details with no user-facing consequence
- topics where there is no real issue
- routine merges or IDs when they work cleanly and do not create a caveat
- normal second-job coding if it does not create a comparability or availability issue
- neutral metadata that does not change interpretation

Example:
- If household identifiers work cleanly, no need to add a household-ID section.
- If second-job variables are available and straightforward, no need to flag them.

Additional exclusions:
- routine variable construction steps
- raw-to-harmonized mappings that only matter for coders
- local temporary files or working folders
- merge logic unless it creates a visible user-facing caveat
- edge cases that affect only a handful of observations and do not alter interpretation

## When to create a dedicated section in the intro
Keep a short dedicated subsection under `Other noteworthy aspects` when:
- the issue affects interpretation of a core GLD variable
- the issue is important enough that users should see it immediately
- the explanation fits in one or two short paragraphs

Examples:
- `Employment: Industry Classification`
- `Employment: Occupation Classification`
- `Concept of employment`
- `Wages`

## When to create a separate note instead
Create a separate markdown file when one of these is true:

- the issue is too detailed for the intro
- the issue needs tables, screenshots, or crosswalks
- the issue contains year-by-year logic
- the issue explains a full derivation process
- the issue relies on additional files, codebooks, or correspondence tables
- the issue is important, but only for users who want more detail

Common separate-note topics seen in the repo:
- converting between ICLS definitions
- industry/occupation correspondence notes
- wage derivation notes
- employment status mapping notes
- panel construction issues
- missing-variable inventories
- geography crosswalks
- data assembly notes

These separate notes should also usually be **series-level notes**, not year-by-year files.
For example, prefer:
- `Employment status.md`
- `Converting between ICLS Definitions.md`
- `Geographic Information.md`

and explain inside the note which years are affected.

The separate note can be more technical than the intro. It may include:
- mapping tables
- year-by-year logic
- screenshots
- evidence from reports or questionnaires
- formulas or coding logic
- discussion of alternative interpretations

Even so, the note should still be written as explanation for a user of the harmonized data,
not as raw do-file commentary.

Examples:
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/RWA/LFS/Deriving employment variables.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/RWA/LFS/Missing variables.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/BGD/LFS/Employment status.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/GEO/LFS/Correspondence_in_Industrial_Classification.md`
- `/Users/angelosantos/Documents/GitHub/gld/Support/B - Country Survey Details/GAB/EGEP/Industry codes.md`

## Decision rule: intro vs separate note
Use this rule:

- If the issue changes how a user should read the harmonized data at a high level, mention it in the intro.
- If the issue requires a method explanation, mapping table, or evidence chain, create a separate note.
- If both are true, give a short summary in the intro and point to the separate note with:
  - `The precise details are covered in a separate document [here](...).`

Additional rule on file scope:
- If the issue affects one or more rounds within the same survey series, prefer updating the
  existing shared intro or shared note.
- Create a year-specific working note only when the user explicitly wants a temporary
  year-specific artifact outside the standard CSD convention.

Additional rule on updates:
- When revising an existing CSD, default to minimal edits.
- Keep existing sections, tables, and wording unless they are incorrect, obsolete, or clearly inconsistent with the current repository standard.
- Prefer targeted changes such as:
  - extending the end year in prose or tables
  - adding newly harmonized rounds to sample-size tables
  - adding one new noteworthy issue for the newly covered rounds
  - updating links or dates when needed
- Do not remove existing content merely because you would structure it differently today.

Operational test:
- If a paragraph mainly explains how the code was written, it probably belongs nowhere in the CSD.
- If a paragraph explains how the harmonized data should be interpreted, it likely belongs in the intro.
- If a paragraph explains why a mapping or derivation was chosen and requires evidence, it likely belongs in a separate note.


## Standard pattern: sampling procedure when designs change over time
Write the sampling-design section using one of the templates below. Do not invent a new structure unless the survey truly requires it.

Rule:
- start with the stable core design
- then add one short sentence or paragraph on the most important over-time change
- do not turn the section into a year-by-year chronology unless the redesign is itself central to interpretation

Copy-and-fill template for surveys with a mostly stable design:

```md
## What is the sampling procedure?

The survey uses a [one-stage / two-stage / multi-stage] [stratified / clustered / stratified cluster] sampling design. In the first stage, [PSUs] are selected from the sampling frame, and in the second stage [households / dwellings / lower-level units] are selected within sampled areas.

While the general design is comparable across rounds, some features of the sampling frame, stratification, rotation scheme, or level of representativeness changed over time. [Insert one sentence on the main change.] For further details, users should consult the survey documentation for the relevant years.
```

Copy-and-fill template for a clear before/after redesign:

```md
## What is the sampling procedure?

The survey uses a [core design]. [Up to year X], the sample followed [design feature]. [From year Y onwards], it followed [new design feature]. These changes affect [rotation / geographic representativeness / frame comparability], so users should keep them in mind when comparing estimates over time.
```

Copy-and-fill template when documentation is thin:

```md
## What is the sampling procedure?

The survey follows a [one-stage / two-stage / multi-stage] sampling design. Based on the available documentation, [PSUs] are selected first, followed by [households / dwellings / lower-level units] within sampled areas. The survey is designed to support estimates at the [national / regional / urban-rural / other] level.

Detailed information on the exact sampling mechanics is limited in the materials available for harmonization.
```

Repository examples that follow this pattern include:
- `TUR/HLFS` for a stable baseline design plus a short over-time caveat
- `MKD/LFS` for a baseline design plus one main transition
- `COL/GEIH` for a general design plus an explicit note that details vary by year
- `PSE/LFS` when a before/after redesign is central enough to state directly

Use the sampling-procedure section to say:
- what the core design is
- what change matters most for interpretation
- where to look for year-specific detail if needed

Do not use the sampling-procedure section to:
- list every historical tweak in the sample design
- describe GLD processing or merge logic
- copy long methodological text from reports unless it materially helps users

## Standard pattern: geographic significance level
Write the significance-level section using one of the templates below. State the official level of representativeness first, then mention over-time changes or microdata limitations only when they materially affect interpretation.

Copy-and-fill template when representativeness is stable:

```md
## What is the geographic significance level?

The survey is designed to produce representative estimates at the [national / regional / provincial / district] level. [If applicable: Results are also disaggregated by urban and rural areas / by sex / by major regions.]
```

Copy-and-fill template when representativeness changes over time:

```md
## What is the geographic significance level?

The level of representativeness changes across survey rounds. [Up to year X], the survey is representative at the [level]. [From year Y onwards], it is representative at the [new level]. [Optional: This reflects a change in sample design or sample size.]
```

Copy-and-fill template when official significance is broader than what the received microdata preserve:

```md
## What is the geographic significance level?

The survey is designed to produce representative estimates at the [official level]. However, the microdata received for harmonization do not consistently retain all of the geographic identifiers needed to reproduce that full level of disaggregation in the harmonized files. As a result, the usable level of geographic detail in GLD is more limited in some rounds.
```

Copy-and-fill template when multiple domain levels coexist:

```md
## What is the geographic significance level?

The survey is nationally representative and supports disaggregation at more than one geographic level. In particular, it provides [monthly / quarterly / annual] estimates at the [domain 1] level and [annual / less frequent] estimates at the [domain 2] level. Users should interpret subnational estimates according to the domain structure supported by the sample design.
```

Copy-and-fill template when the survey is representative in principle but the harmonized geography is incomplete:

```md
## What is the geographic significance level?

The survey is designed to produce representative estimates at the [official level]. In the harmonized files, however, the available geography varies across rounds because some of the geographic identifiers are not retained in the received microdata. Users should therefore interpret the usable level of geographic disaggregation in GLD with reference to the variables actually available in each round.
```

Repository examples that follow these patterns include:
- `ROM/ROU AMIGO` and `MKD/LFS` for stable significance-level write-ups
- `TUR/HLFS`, `IDN/SAKERNAS`, and `PAK/LFS` for before/after changes in representativeness
- `COL/GEIH` for multiple domain levels operating at once
- `XKX/LFS` for the case where official representativeness is broader than what the received microdata preserve

Use the significance-level section to say:
- what level the survey officially supports
- whether that level changes over time
- whether the received microdata limit what GLD can preserve

Do not use the significance-level section to:
- speculate about representativeness not stated in the reports
- repeat the full sampling-design discussion
- list all available geography variables unless that availability itself is the caveat

## Standard pattern: industry and occupation classification
Write the industry and occupation sections using a short paragraph plus a compact table whenever the classification changes across rounds or differs from the international standard.

Rule:
- state what the survey uses
- then show the mapping in a table
- keep the wording factual and restrained
- avoid saying rounds are "not comparable" unless comparability truly breaks down
- if the mapping is approximate, say so in one short sentence after the table

Copy-and-fill template for industry classification:

```md
### Employment: Industry classification

The harmonized [survey] rounds use [the international classification directly / a national or customized industry classification / different source classifications across years]. In the GLD harmonization, the survey coding is mapped to the corresponding international industry classification.

| Year(s) | Classification in survey | ISIC revision mapped to | Level of compatibility |
|---------|---------------------------|-------------------------|------------------------|
| [year]  | [national version / ISIC / unknown] | [ISIC revision] | [4 digits / 2 digits / approximate / correspondence table] |
| [year]  | [national version / ISIC / unknown] | [ISIC revision] | [4 digits / 2 digits / approximate / correspondence table] |
```

Optional follow-up sentence for industry:

```md
[If needed: Detailed industry comparisons should be interpreted with this change in source classification in mind.]
```

Copy-and-fill template for occupation classification:

```md
### Employment: Occupation classification

The harmonized [survey] rounds use [the international classification directly / a national or customized occupation classification / different source classifications across years]. In the GLD harmonization, the survey coding is mapped to the corresponding international occupation classification.

| Year(s) | Classification in survey | ISCO revision mapped to | Level of compatibility |
|---------|---------------------------|-------------------------|------------------------|
| [year]  | [national version / ISCO / unknown] | [ISCO revision] | [4 digits / 2 digits / approximate / correspondence table] |
| [year]  | [national version / ISCO / unknown] | [ISCO revision] | [4 digits / 2 digits / approximate / correspondence table] |
```

Optional follow-up sentence for occupation:

```md
[If needed: This matters mainly for detailed occupation comparisons rather than broad major-group analysis.]
```

Typical values for the last column include:
- `4 digits`
- `2 digits`
- `correspondence table`
- `approximate 2-digit mapping`
- `closest defensible level`

Repository patterns that support this approach include:
- `BGD/LFS` for explicit year-by-year classification tables
- `MKD/LFS` for compact chronology by classification version
- `RWA/LFS` for a short paragraph plus mapping explanation
- `TZA/ILFS` for factual chronology across rounds
- `EGY/LFS` when the survey already uses the international classifications directly

Use these sections to say:
- what source classification the survey uses
- what GLD maps it to
- the practical level of compatibility available in the harmonized data

Do not use these sections to:
- reproduce full correspondence tables in the intro
- over-explain code-level mapping decisions
- overstate comparability problems when the classifications can still be mapped at a workable level

## Writing guidance for `Other noteworthy aspects`
- Prefer only the subsections that matter for the survey at hand.
- Do not force the same set of subsections across countries.
- If there is no issue, omit the subsection.
- Each subsection should answer:
  - what the issue is
  - why it matters for the GLD harmonization or interpretation
  - what GLD did about it
  - whether there is a separate note with more detail

## AFG 2019 example of what matters
For AFG IELFS 2019, examples of issues that likely belong in the intro are:
- labour status and temporary absence / job attachment
- annual labour variables are only partially supportable
- industry classification is inferred and grouped
- occupation classification is inferred and grouped
- documentation gaps if they materially affected coding
- wages only if the note states the concrete limitation clearly

Examples of topics that do not need to be in the intro unless they become problematic:
- household/person IDs
- second jobs, if coded cleanly and without a comparability issue
- ordinary merge structure

## Suggested workflow
1. Read the CSD readme and 3 to 5 relevant intro examples.
2. Read `gld-language-style` before drafting or revising prose.
3. Check whether the country-survey series already has an intro and related notes.
4. Default to updating those shared files rather than creating year-specific new ones.
5. Use the primary quality references first, especially KEN/KCHS, RWA/LFS, and TZA/ILFS for intros, and BGD/LFS for a topical note.
6. Draft the intro skeleton first.
7. List the candidate noteworthy aspects.
8. Remove any item that does not describe a real user-facing issue.
9. For each remaining item, decide whether it belongs:
   - in the intro only
   - in the intro plus a separate note
   - in a separate note only
10. Write the intro in concise prose.
11. Add links to separate notes only where they truly help.
12. Run the final checklist below before treating the CSD as done.

## Final checklist
Before finalizing a CSD intro, verify all of the following:

- The file lives at the country/survey-series level.
- The intro is written for the whole survey series, not a single round.
- The intro covers survey identity, coverage, access, sampling, and significance level.
- Sample sizes or covered rounds are summarized when useful.
- Only the most important caveats are included.
- Each noteworthy subsection explains what the issue is and why it matters.
- Detailed mappings or derivations have been moved to a separate note.
- The prose reads like an explanation for users of the harmonized data, not instructions for coders.
- The prose follows `gld-language-style`.
- No em-dashes remain.
- GLD versus GMD, SARMD, or other comparison text explains questionnaire meaning and user consequence, not only coding differences.
- There is no local workspace or file-management discussion.
- There is no routine merge or ID discussion unless it creates a genuine interpretive caveat.
- The final result is closer in tone and scope to KEN/KCHS, RWA/LFS, and TZA/ILFS than to the more sprawling legacy examples.
- If this is an update rather than a new file, the existing useful content has been preserved unless there was a clear reason to change it.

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
