---
name: gld-variable-availability-checklist
description: Use when preparing a dataset-only GLD constructability checklist that checks whether raw variables are available for harmonization, including weights, IDs, demographics, household relationship, marital status, disability, geography, education, labor status, firm size, secondary jobs, full-year or annual hours, industry, occupation, wages, migration, and metadata.
---

# GLD Variable Availability Checklist

Use this skill when the user asks whether a raw survey has the information needed for GLD harmonization, especially during intake, triage, recycle/inherit review, or before drafting variable mappings.

The output is a dataset-evidence section in a Markdown report, not a harmonization decision. It should tell the human reviewer whether the raw dataset contains variables or variable blocks that can support core GLD variables.

## Report File

Create or update a Markdown file named:

```text
{ISO3}_{year}_report.md
```

Examples:

- `GEO_2023_report.md`
- `HND_2022_report.md`
- `MUS_2012_report.md`

This report file can contain other harmonization notes later. This skill owns the `# Variable availability status` section and provides the source checklist for `# Other constructible GLD variables` in the full survey report. If the report already exists, update or insert only those sections unless the user asks for broader edits.

The section must start exactly as follows:

```markdown
# Variable availability status

The GLD variables that are in the {ISO3} {year} raw data are the following:

{insert table here}
```

Replace `{ISO3}` and `{year}` with the actual country ISO3 code and survey year. For example:

```markdown
The GLD variables that are in the GEO 2023 raw data are the following:
```

## Evidence Boundary

Base the status only on the dataset or dataset-derived metadata:

- raw variable names
- raw variable labels
- value labels or observed categories
- nonmissing counts and universes
- uniqueness checks from the data
- summarized metadata workbooks such as raw-variable profiles and categorical-values sheets

Do not mark a variable green because it appears in a questionnaire, prior-year do-file, codebook, or harmonized output. Those materials can suggest leads only if the user asks for a broader review; they are not evidence that the current dataset contains a usable raw variable.

When the dataset does not prove availability, use yellow or red and explain the limited evidence in `Notes`.

## Status Symbols

Use exactly these status symbols:

- `🟢` = raw variable, derived variable, or clear variable block found in the dataset
- `🟡` = possible candidate found, but availability is unclear from dataset evidence alone
- `🔴` = no dataset variable or dataset-derived evidence found

This section is an availability inventory. Do not downgrade a status only because the variable applies to a module, age group, or expected respondent universe; those nuances belong in later specialist notes unless they make the variable impossible to identify.

## Section Format

Under `# Variable availability status`, produce a compact table with these columns:

| GLD variable/block | Description | Status | Raw variable name(s) | Notes |
|---|---|---:|---|---|

If raw variable labels, value labels, or category names are not in English and are included in the table or notes, preserve the original wording and add a separate English translation. An English translation column is the only permitted extra column when non-English raw text needs to be shown.

Keep the `Raw variable name(s)` column literal and concise. Use raw names such as `FACTOR`, `EDAD`, `SEXO`, `CA522`, or `ED05 ED08`. If the exact variable is unknown but there is a lead, write `possible: ...`.

The `Notes` column should stay blank when there is nothing noteworthy. Do not write generic notes such as "variable found" or "raw variable found." Add a note only for dataset-level information that changes how a reviewer reads the row:

- whether the variable is directly observed or derived
- whether multiple raw variables are needed as a block
- whether only a possible candidate was found
- whether no candidate variable was found, if the absence is not self-explanatory from the red status
- whether the raw name exists but labels are sparse or unclear
- whether the variable is present but only part of the expected GLD block is found

## Required Rows

Include these rows unless the user narrows the scope.

| GLD variable/block | Description | Status | Raw variable name(s) | Notes |
|---|---|---:|---|---|
| `weight` | Expansion weight |  |  | Name the weight variable if found. |
| `hhid` | Household identifier |  |  | Note whether unique alone or only with cluster/segment variables. |
| `pid` | Person identifier |  |  | Confirm whether the person identifier is unique within household. If not unique, check whether IDs are reused across quarters, waves, visits, panels, or other repeated records. |
| `age` | Age in completed years |  |  | Confirm completed years and missing/special codes. |
| `male` | Sex |  |  | Confirm categories and missing/special codes. |
| `relationharm` | Relationship to household head |  |  | Name relationship variables if found; note whether household head can be identified. |
| `marital` | Marital status |  |  | Name marital-status variables if found. |
| `disability` | Disability status |  |  | Name disability, functional-difficulty, or health-limitation variables if found. |
| `urban` | Urban/rural residence |  |  | Name the urban/rural variable if found. |
| `subnatid1/subnatid2/subnatid3` | Subnational geography |  |  | Note the available geography variable and level if clear from labels. |
| `school` | Current school attendance |  |  | Name current-attendance or education-participation variables if found. |
| `educat7/educat5/educat4` | Highest education level |  |  | Name education level and grade variables if found. Map evidence to `educat7`; `educat5` and `educat4` are downstream givens and should not be mapped separately. |
| `lstatus` | Current labor-force status |  |  | Name worked, absence, search, availability, or derived labor-status variables if found. |
| `nlfreason` | Reason outside labor force |  |  | Name reason variables or derived reason indicators if found. |
| `potential_lf` | Potential labor force |  |  | Name search, availability, or derived potential-labor-force variables if found. |
| `underemployment` | Time-related underemployment |  |  | Name hours, desire/availability, or derived underemployment variables if found. |
| `empstat` | Main-job employment status |  |  | Wage employee, self-employed, employer, unpaid worker. |
| `ocusec` | Public/private sector |  |  | Name public/private/ownership-sector variables if found. |
| `firmsize` | Firm or establishment size |  |  | Name number-of-workers, establishment-size, or firm-size bracket variables if found. |
| `industry_orig/industrycat_isic/industrycat10` | Main-job industry |  |  | Name industry code or label variables if found. |
| `occup_orig/occup_isco/occup` | Main-job occupation |  |  | Name occupation code or label variables if found. |
| `whours` | Main-job hours |  |  | Name actual or usual hours variables if found. |
| `wage_no_compen/unitwage` | Main-job earnings |  |  | Name exact earnings, earnings bracket, and pay-period variables if found. |
| `secondary job indicator` | Whether respondent has a secondary job/activity |  |  | Name the raw secondary-job trigger, routing, or count variable if found. |
| `empstat_2/ocusec_2` | Secondary-job employment status and sector |  |  | Name secondary status and ownership/sector variables if found; note if only one is available. |
| `industrycat10_2/occup_2` | Secondary-job industry and occupation |  |  | Name secondary industry and occupation variables if found; note if only one is available. |
| `whours_2` | Secondary-job hours |  |  | Name secondary actual or usual hours variables if found. |
| `wage_no_compen_2/unitwage_2` | Secondary-job earnings |  |  | Name secondary exact earnings, earnings bracket, and pay-period variables if found. |
| `whours_year/annual hours` | Annual, usual, or full-year hours |  |  | Name annual, usual, months-worked, weeks-worked, or full-year hours variables if found. |
| `_year variables` | Full-year/usual activity status |  |  | Name full-year/usual activity variables if found; if none are found, leave raw variable name(s) and notes blank. |
| `migrated_*` | Migration information |  |  | Name migration timing, origin, destination, or reason variables if found. |
| `survey metadata` | Survey year, round, wave, quarter, visit, module, or panel metadata |  |  | Name metadata variables that affect IDs, weights, or pooled-period interpretation. |
| `classification metadata` | ISCED, ISIC, ISCO, ICLS, or national-classification metadata |  |  | Name raw/documented metadata variables if present in the dataset. If only documentation supports this, keep the row yellow or red because this section is dataset-only. |
| `other constructible GLD variables` | Other GLD variables visible in the raw data but not listed above |  |  | Use this row to avoid silently missing constructible variables outside the main specialist sections. |

## Routing Guidance

Use the checklist to route work:

- Green simple rows can usually move to general mapping after human clearance.
- Yellow rows need a targeted data check to confirm whether the candidate really supports the GLD variable.
- Red rows should usually be left missing unless another dataset variable is found.
- Nuanced mapping decisions belong in later specialist notes, not in this availability section.

## Short Example

| GLD variable/block | Description | Status | Raw variable name(s) | Notes |
|---|---|---:|---|---|
| `weight` | Expansion weight | 🟢 | `FACTOR` |  |
| `pid` | Person identifier | 🟡 | `HOGAR` `PERSONA` | Candidate person ID exists, but uniqueness within household must be checked; if duplicates remain, inspect whether IDs repeat across quarters or waves. |
| `relationharm` | Relationship to household head | 🟢 | `PARENTESCO` |  |
| `firmsize` | Firm or establishment size | 🟢 | `P45` | Firm-size bracket found for employed respondents. |
| `lstatus` | Current labor-force status | 🟢 | `CA501` `CA503` `CA511` `CA512` |  |
| `secondary job indicator` | Whether respondent has a secondary job/activity | 🔴 |  |  |
| `wage_no_compen_2/unitwage_2` | Secondary-job earnings | 🔴 |  |  |

## Validation

Before finalizing the checklist:

- confirm every required row has one status symbol
- confirm every green row has a raw variable name or an explicit construction source
- confirm every yellow row names the candidate variable and explains why availability is unclear
- confirm red rows are not over-explained; leave notes blank unless a nuance is important for review
- confirm household and person identifiers are checked with data, not inferred from variable names alone
- if `pid` is not unique within household, confirm whether reuse reflects quarters, waves, visits, panels, or another repeated-record structure
- confirm constructible non-labor variables such as `relationharm`, `marital`, `disability`, and metadata are not omitted merely because they are outside the main labor sections
- confirm constructible job-detail variables such as `firmsize`, secondary-job variables, and annual hours are checked explicitly
- confirm no status relies only on a questionnaire, codebook, prior-year do-file, or existing harmonized output
