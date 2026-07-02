<!--
Template for the "# Variable availability status" report section.
Copy this into {ISO3}_{year}_report.md and fill the table. Do not change the columns.
Replace {ISO3} and {year} with the actual country ISO3 and survey year.

Status symbols (use exactly one per row):
  🟢 = raw variable, survey-derived variable, or clear set of source variables found in the dataset
  🟡 = possible candidate found, but availability is unclear from dataset evidence alone
  🔴 = no dataset variable or dataset-derived evidence found

If raw labels/value labels/category names are not in English and are shown here,
preserve the original wording and add a separate English-translation column (the
only permitted extra column).
-->

# Variable availability status

The GLD variables that are in the {ISO3} {year} raw data are the following:

| GLD variable/block | Description | Status | Raw variable name(s) | Notes |
|---|---|---:|---|---|
| `weight` | Expansion weight |  |  | Name the weight variable if found. |
| `hhid` | Household identifier |  |  | Note whether unique alone or only with cluster/segment variables. |
| `pid` | Person identifier |  |  | Confirm whether unique within household. If not unique, check whether IDs are reused across quarters, waves, visits, panels, or other repeated records. |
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
| `_year variables` | Full-year/usual activity status |  |  | Name full-year/usual activity variables if found; if none, leave raw variable name(s) and notes blank. |
| `migrated_*` | Migration information |  |  | Name migration timing, origin, destination, or reason variables if found. |
| `survey metadata` | Survey year, round, wave, quarter, visit, module, or panel metadata |  |  | Name metadata variables that affect IDs, weights, or pooled-period interpretation. |
| `classification metadata` | ISCED, ISIC, ISCO, ICLS, or national-classification metadata |  |  | Name raw/documented metadata variables if present in the dataset. If only documentation supports this, keep the row yellow or red because this section is dataset-only. |
| `other constructible GLD variables` | Other GLD variables visible in the raw data but not listed above |  |  | Use this row to avoid silently missing constructible variables outside the main specialist sections. |

<!--
Column guidance (generic description, then a country EXAMPLE):

GLD variable/block — fixed row labels above; do not rename.

Description — fixed above.

Status — one of 🟢 / 🟡 / 🔴 per the symbol rules.
  Example: 🟢

Raw variable name(s) — literal, concise raw names. If more than one raw variable is
jointly needed, list them in the same cell. If the exact variable is unknown but
a lead exists, write "possible: ...".
  Examples: `FACTOR`  |  `EDAD`  |  `ED05 ED08`  |  possible: `P12`

Notes — only dataset-level information that changes how a reviewer reads the row
(directly observed vs derived; multiple raw variables needed as a block; only a
possible candidate; non-obvious absence; sparse or absent labels; partial block). Leave blank
when there is nothing noteworthy; do not write "variable found".
  Example (pid): "Candidate person ID exists, but uniqueness within household must be
  checked; if duplicates remain, inspect whether IDs repeat across quarters or waves."

Short worked example (a few rows):
| `weight` | Expansion weight | 🟢 | `FACTOR` |  |
| `pid` | Person identifier | 🟡 | `HOGAR` `PERSONA` | Uniqueness within household must be checked. |
| `firmsize` | Firm or establishment size | 🟢 | `P45` | Firm-size bracket found for employed respondents. |
| `secondary job indicator` | Whether respondent has a secondary job/activity | 🔴 |  |  |
-->
