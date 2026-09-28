# GLD variable contract/output audit

Official baseline: `worldbank/gld` `origin/main` at `29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca`.
The official source files and SHA-256 hashes are pinned in `schema-sources.json` and repeated in the JSON audit.

Authority order: approved decisions and explicit overrides; pinned official manual/template; pinned dictionary; pinned enriched variable guidance; descriptive historical frequencies.

## Scope result

- Initial inventory: **73** variables.
- Active contract/output pairs: **65**.
- Closed automatic formula derivatives: **6**.
- Deferred/dependent blanks: **2**.
- Constructive active-schema probes passed: **65/65**.
- Forbidden-strategy probes rejected: **65/65**.
- Unsupported-operation probes rejected: **65/65**.

- Missing dependency-revision maps rejected: **65/65**.
- Extra dependency-revision entries rejected: **65/65**.
- Malformed dependency-revision entries rejected: **65/65**.

The six true automatic derivatives are `educat4`, `educat5`, `industrycat4`, `industrycat4_2`, `occup_skill`, and `occup_skill_2`. Their formulas exist in the official template. `educat_isced` remains deferred by approved decision; `isced_version` is also deferred because it must be blank while `educat_isced` is blank.

The four former exclusions `subnatidsurvey`, `t_hours_others`, `t_hours_total`, and `njobs` now have active schemas. The official template only creates blank placeholders for them. GEO 2024 demonstrates survey-specific code, not closed formulas. The hours contracts expose the official seven-day versus last-12-month ambiguity and require explicit reference-period and annualization evidence.

Runtime compatibility is audited against adapter commit `9211703240befdfa4da03b7566830b7c08a2f270`. The adapter executes verified/direct copy, recode, fixed values, a defined arithmetic/string-expression subset, single-choice routes, interval imputation, and supplied crosswalk rows. Schema-allowed donor means, date/group/normalization operations, and multi-response storage remain review-required and must fail explicitly rather than be reported as executable.

Proposal schema `3.0` separates documentary `related_variables` from executable `dependencies`. A dependency is present only when a proposal condition or expression actually references that GLD output, and `dependency_revisions` binds every such dependency to one approved-result SHA-256 fingerprint. Missing, extra, and malformed revision entries are rejected.

## Template labels and value labels

Every one of the 73 variables has exactly one `**variable**` heading in its mapped official manual and exactly one `<_variable_>` block in the official template. These checks are generated from the pinned bytes; missing or duplicate headings/tags stop audit generation.

The pre-correction guidance comparison reproduces the prior result: among the original 62 active pairs, **55** canonical labels differ exactly from the template and **7** match. After applying approved semantic overrides, **56** of 65 active canonical labels differ and **9** match. `canonical_label` describes schema semantics; the exact template `label var` remains execution scaffolding. Adapter commit `9211703` pins that scaffolding, so display differences never authorize rewriting standard GLD labels.

Exact canonical/template label differences:

| Variable | Canonical semantic label | Exact template label |
| --- | --- | --- |
| `countrycode` | ISO 3 Letter country code | Country code |
| `icls_v` | Version of the ICLS followed | ICLS version underlying questionnaire questions |
| `year` | Year of survey start | Year of survey |
| `vermast` | Master (Source) data version | Version of master data |
| `veralt` | Alternate (Harmonized) data version | Version of the alt/harmonized data |
| `harmonization` | Kind of harmonization | Type of harmonization |
| `int_year` | Year of interview start | Year of the interview |
| `int_month` | Month of interview start | Month of the interview |
| `pid` | Personal ID | Individual ID |
| `weight` | Survey weights | Survey sampling weight |
| `weight_q` | Survey weights for each quarter | Survey sampling weight to obtain national estimates for each quarter |
| `wave` | Wave of the survey (e.g., Q1 for quarter 1) | Survey wave |
| `panel` | Panel the indvidual belongs to | Panel individual belongs to |
| `urban` | Binary - Individual in urban area | Location is urban |
| `subnatid1` | Subnational ID - first level | Subnational ID at First Administrative Level |
| `age` | Age in years | Individual age |
| `male` | Sex of household member | Sex - Ind is male |
| `relationharm` | Relationship to head of household harmonized across all regions | Relationship to the head of household - Harmonized |
| `relationcs` | Relationship to head of household country/region specific | Relationship to the head of household - Country original |
| `ed_mod_age` | Education module minimum age | Education module application age |
| `school` | Currently in school | Attending school |
| `literacy` | Individual can read and write | Individual can read & write |
| `educat7` | Level of education 7 categories | Level of education 1 |
| `educat_orig` | Original education code | Original survey education code |
| `lstatus` | Labor status (7-day ref period) | Labor status |
| `potential_lf` | Potential labour force (7-day ref period) | Potential labour force status |
| `underemployment` | Underemployment (7-day ref period) | Underemployment status |
| `nlfreason` | Reason not in the labor force (7-day ref period) | Reason not in the labor force |
| `unempldur_l` | Unemployment duration (months) lower bracket (7-day ref period) | Unemployment duration (months) lower bracket |
| `unempldur_u` | Unemployment duration (months) upper bracket (7-day ref period) | Unemployment duration (months) upper bracket |
| `empstat` | Employment status, primary job, 7-day reference period | Employment status during past week primary job 7 day recall |
| `ocusec` | Sector of activity, primary job (7-day ref period) | Sector of activity primary job 7 day recall |
| `contract` | Contract (7-day ref period) | Employment has contract primary job 7 day recall |
| `firmsize_l` | Firm size (lower bracket), primary job (7-day ref period) | Firm size (lower bracket) primary job 7 day recall |
| `firmsize_u` | Firm size (upper bracket), primary job (7-day ref period) | Firm size (upper bracket) primary job 7 day recall |
| `whours` | Hours of work in last week, primary job (7-day ref period) | Hours of work in last week primary job 7 day recall |
| `industry_orig` | Original industry code, primary job (7-day ref period) | Original survey industry code, main job 7 day recall |
| `industrycat_isic` | ISIC code of the classification, primary job (7-day ref period) | ISIC code of primary job 7 day recall |
| `industrycat10` | 1 digit industry classification, primary job (7-day ref period) | 1 digit industry classification, primary job 7 day recall |
| `occup_orig` | Original occupational classification, primary job (7-day ref period) | Original occupation record primary job 7 day recall |
| `occup_isco` | ISCO code of the classification, primary job (7-day ref period) | ISCO code of primary job 7 day recall |
| `occup` | 1 digit occupational classification, primary job (7-day ref period) | 1 digit occupational classification, primary job 7 day recall |
| `wage_no_compen` | Last wage payment, primary job, excl. bonuses, etc. (7-day ref period) | Last wage payment primary job 7 day recall |
| `unitwage` | Time unit of last wages payment, primary job (7-day ref period) | Last wages' time unit primary job 7 day recall |
| `empstat_2` | Employment status, secondary job (7-day ref period) | Employment status during past week secondary job 7 day recall |
| `ocusec_2` | Sector of activity, secondary job (7-day ref period) | Sector of activity secondary job 7 day recall |
| `industry_orig_2` | Original industry code, secondary job (7-day ref period) | Original survey industry code, secondary job 7 day recall |
| `industrycat_isic_2` | ISIC code of the classification, secondary job (7-day ref period) | ISIC code of secondary job 7 day recall |
| `industrycat10_2` | 1 digit industry classification, secondary job (7-day ref period) | 1 digit industry classification, secondary job 7 day recall |
| `occup_orig_2` | Original occupational classification, secondary job (7-day ref period) | Original occupation record secondary job 7 day recall |
| `occup_isco_2` | ISCO code of the classification, secondary job (7-day ref period) | ISCO code of secondary job 7 day recall |
| `occup_2` | 1 digit occupational classification, secondary job (7-day ref period) | 1 digit occupational classification secondary job 7 day recall |
| `whours_2` | Hours of work in last week, secondary job (7-day ref period) | Hours of work in last week secondary job 7 day recall |
| `subnatidsurvey` | Lowest level of Subnational ID | Administrative level at which survey is representative |
| `t_hours_others` | Total hours of work in the last 12 months in other jobs excluding the primary and secondary ones | Annualized hours worked in all but primary and secondary jobs 7 day recall |
| `t_hours_total` | Annualized hours worked in all jobs (7-day ref period) | Annualized hours worked in all jobs 7 day recall |

Value-label comparisons use code-to-text sets, not only display order. `display_text_difference` and `display_order_difference` preserve the same code domain; `semantic_code_domain_conflict` means the code sets differ. String-token contract domains may have no Stata value label by design.

| Variable | Value-label status | Semantic code/text | Template code/text |
| --- | --- | --- | --- |
| `isco_version` | contract_string_domain_no_template_value_label | `[{"value":"isco_1968","label":"ISCO-68"},{"value":"isco_1988","label":"ISCO-88"},{"value":"isco_2008","label":"ISCO-08"}]` | `[]` |
| `isic_version` | contract_string_domain_no_template_value_label | `[{"value":"isic_2","label":"ISIC Revision 2"},{"value":"isic_3","label":"ISIC Revision 3"},{"value":"isic_3.1","label":"ISIC Revision 3.1"},{"value":"isic_4","label":"ISIC Revision 4"}]` | `[]` |
| `int_month` | template_display_labels_without_contract_code_list | `[]` | `[{"value":1,"label":"January"},{"value":2,"label":"February"},{"value":3,"label":"March"},{"value":4,"label":"April"},{"value":5,"label":"May"},{"value":6,"label":"June"},{"value":7,"label":"July"},{"value":8,"label":"August"},{"value":9,"label":"September"},{"value":10,"label":"October"},{"value":11,"label":"November"},{"value":12,"label":"December"}]` |
| `urban` | display_order_difference | `[{"value":0,"label":"Rural"},{"value":1,"label":"Urban"}]` | `[{"value":1,"label":"Urban"},{"value":0,"label":"Rural"}]` |
| `relationharm` | display_text_difference | `[{"value":1,"label":"head"},{"value":2,"label":"spouse"},{"value":3,"label":"children"},{"value":4,"label":"parents"},{"value":5,"label":"other relatives"},{"value":6,"label":"non-relatives"}]` | `[{"value":1,"label":"Head of household"},{"value":2,"label":"Spouse"},{"value":3,"label":"Children"},{"value":4,"label":"Parents"},{"value":5,"label":"Other relatives"},{"value":6,"label":"Other and non-relatives"}]` |
| `marital` | display_text_difference | `[{"value":1,"label":"married"},{"value":2,"label":"never married"},{"value":3,"label":"living together"},{"value":4,"label":"divorced/separated"},{"value":5,"label":"widowed"}]` | `[{"value":1,"label":"Married"},{"value":2,"label":"Never Married"},{"value":3,"label":"Living together"},{"value":4,"label":"Divorced/Separated"},{"value":5,"label":"Widowed"}]` |
| `educat7` | display_text_difference | `[{"value":1,"label":"no education"},{"value":2,"label":"primary incomplete"},{"value":3,"label":"primary complete"},{"value":4,"label":"secondary incomplete"},{"value":5,"label":"secondary complete"},{"value":6,"label":"higher than secondary but not university"},{"value":7,"label":"university incomplete or complete"}]` | `[{"value":1,"label":"No education"},{"value":2,"label":"Primary incomplete"},{"value":3,"label":"Primary complete"},{"value":4,"label":"Secondary incomplete"},{"value":5,"label":"Secondary complete"},{"value":6,"label":"Higher than secondary but not university"},{"value":7,"label":"University incomplete or complete"}]` |
| `lstatus` | display_text_difference | `[{"value":1,"label":"Employed"},{"value":2,"label":"Unemployed"},{"value":3,"label":"Not-in-labor force"}]` | `[{"value":1,"label":"Employed"},{"value":2,"label":"Unemployed"},{"value":3,"label":"Non-LF"}]` |
| `ocusec` | display_text_difference | `[{"value":1,"label":"Public sector, Central Government, Army"},{"value":2,"label":"Private, NGO"},{"value":3,"label":"State owned"},{"value":4,"label":"Public or State-owned, but cannot distinguish"}]` | `[{"value":1,"label":"Public Sector, Central Government, Army"},{"value":2,"label":"Private, NGO"},{"value":3,"label":"State owned"},{"value":4,"label":"Public or State-owned, but cannot distinguish"}]` |
| `contract` | display_text_difference | `[{"value":0,"label":"No"},{"value":1,"label":"Yes"}]` | `[{"value":0,"label":"Without contract"},{"value":1,"label":"With contract"}]` |
| `industrycat10` | display_text_difference | `[{"value":1,"label":"Agriculture, Hunting, Fishing, etc"},{"value":2,"label":"Mining"},{"value":3,"label":"Manufacturing"},{"value":4,"label":"Public Utility Services"},{"value":5,"label":"Construction"},{"value":6,"label":"Commerce"},{"value":7,"label":"Transport and Communications"},{"value":8,"label":"Financial and Business Services"},{"value":9,"label":"Public Administration"},{"value":10,"label":"Other Services, Unspecified"}]` | `[{"value":1,"label":"Agriculture"},{"value":2,"label":"Mining"},{"value":3,"label":"Manufacturing"},{"value":4,"label":"Public utilities"},{"value":5,"label":"Construction"},{"value":6,"label":"Commerce"},{"value":7,"label":"Transport and Communications"},{"value":8,"label":"Financial and Business Services"},{"value":9,"label":"Public Administration"},{"value":10,"label":"Other Services, Unspecified"}]` |
| `occup` | display_text_difference | `[{"value":1,"label":"Managers"},{"value":2,"label":"Professionals"},{"value":3,"label":"Technicians and associate professionals"},{"value":4,"label":"Clerical support workers"},{"value":5,"label":"Service and sales workers"},{"value":6,"label":"Skilled agricultural, forestry and fishery workers"},{"value":7,"label":"Craft and related trades workers"},{"value":8,"label":"Plant and machine operators, and assemblers"},{"value":9,"label":"Elementary occupations"},{"value":10,"label":"Armed forces occupations"},{"value":99,"label":"Other/unspecified"}]` | `[{"value":1,"label":"Managers"},{"value":2,"label":"Professionals"},{"value":3,"label":"Technicians"},{"value":4,"label":"Clerks"},{"value":5,"label":"Service and market sales workers"},{"value":6,"label":"Skilled agricultural"},{"value":7,"label":"Craft workers"},{"value":8,"label":"Machine operators"},{"value":9,"label":"Elementary occupations"},{"value":10,"label":"Armed forces"},{"value":99,"label":"Others"}]` |
| `unitwage` | display_text_difference | `[{"value":1,"label":"Daily"},{"value":2,"label":"Weekly"},{"value":3,"label":"Every two weeks"},{"value":4,"label":"Twice monthly"},{"value":5,"label":"Monthly"},{"value":6,"label":"Quarterly"},{"value":7,"label":"Every six months"},{"value":8,"label":"Annually"},{"value":9,"label":"Hourly"},{"value":10,"label":"Other"}]` | `[{"value":1,"label":"Daily"},{"value":2,"label":"Weekly"},{"value":3,"label":"Every two weeks"},{"value":4,"label":"Bimonthly"},{"value":5,"label":"Monthly"},{"value":6,"label":"Trimester"},{"value":7,"label":"Biannual"},{"value":8,"label":"Annually"},{"value":9,"label":"Hourly"},{"value":10,"label":"Other"}]` |
| `ocusec_2` | display_text_difference | `[{"value":1,"label":"Public sector, Central Government, Army"},{"value":2,"label":"Private, NGO"},{"value":3,"label":"State owned"},{"value":4,"label":"Public or State-owned, but cannot distinguish"}]` | `[{"value":1,"label":"Public Sector, Central Government, Army"},{"value":2,"label":"Private, NGO"},{"value":3,"label":"State owned"},{"value":4,"label":"Public or State-owned, but cannot distinguish"}]` |
| `industrycat10_2` | display_text_difference | `[{"value":1,"label":"Agriculture, Hunting, Fishing, etc"},{"value":2,"label":"Mining"},{"value":3,"label":"Manufacturing"},{"value":4,"label":"Public Utility Services"},{"value":5,"label":"Construction"},{"value":6,"label":"Commerce"},{"value":7,"label":"Transport and Communications"},{"value":8,"label":"Financial and Business Services"},{"value":9,"label":"Public Administration"},{"value":10,"label":"Other Services, Unspecified"}]` | `[{"value":1,"label":"Agriculture"},{"value":2,"label":"Mining"},{"value":3,"label":"Manufacturing"},{"value":4,"label":"Public utilities"},{"value":5,"label":"Construction"},{"value":6,"label":"Commerce"},{"value":7,"label":"Transport and Communications"},{"value":8,"label":"Financial and Business Services"},{"value":9,"label":"Public Administration"},{"value":10,"label":"Other Services, Unspecified"}]` |
| `occup_2` | display_text_difference | `[{"value":1,"label":"Managers"},{"value":2,"label":"Professionals"},{"value":3,"label":"Technicians and associate professionals"},{"value":4,"label":"Clerical support workers"},{"value":5,"label":"Service and sales workers"},{"value":6,"label":"Skilled agricultural, forestry and fishery workers"},{"value":7,"label":"Craft and related trades workers"},{"value":8,"label":"Plant and machine operators, and assemblers"},{"value":9,"label":"Elementary occupations"},{"value":10,"label":"Armed forces occupations"},{"value":99,"label":"Other/unspecified"}]` | `[{"value":1,"label":"Managers"},{"value":2,"label":"Professionals"},{"value":3,"label":"Technicians"},{"value":4,"label":"Clerks"},{"value":5,"label":"Service and market sales workers"},{"value":6,"label":"Skilled agricultural"},{"value":7,"label":"Craft workers"},{"value":8,"label":"Machine operators"},{"value":9,"label":"Elementary occupations"},{"value":10,"label":"Armed forces"},{"value":99,"label":"Others"}]` |

## Findings requiring a change or recorded override

| Variable | Authority | Issue | Resolution |
| --- | --- | --- | --- |
| `countrycode` | official_contract_fix | The old nonempty-string contract accepted non-country strings and legacy codes. | Restrict output to current uppercase ISO alpha-3 codes plus the GLD-documented XKX exception; document legacy recodes. |
| `survey` | official_conflict_resolved | The manual overview calls survey a long name, while the variable definition and template call it survey type. | Use a nonempty survey-type value such as LFS or LSMS and keep it distinct from survname. |
| `isced_version` | approved_dependency_deferral | isced_version must be blank when educat_isced is blank, but educat_isced is deferred by approved decision. | Move isced_version from active output scope to the deferred/dependent-blank scope. This does not claim that the source ISCED revision is unavailable. |
| `isco_version` | approved_guidance_extension | The official manual lists 1988 and 2008, while approved enriched guidance also supports documented ISCO-1968 sources. | Retain isco_1968 as an approved extension only when documentation or a code list establishes that revision. |
| `int_month` | official_contract_fix | The old contract did not enforce the official calendar-month domain. | Require integer values 1-12. |
| `hsize` | approved_semantic_override | The official dictionary calls hsize continuous, although its definition is a count of person records. | Retain the approved integer contract; count semantics control over the dictionary storage-class shorthand. |
| `age` | official_contract_fix | The old integer 0-99 contract rejected official fractional ages for children younger than five and allowed no ages 100-120. | Accept numeric ages 0-120; require whole numbers from age five onward while allowing fractional under-five values. |
| `educat_isced` | approved_deferral | Construction was explicitly deferred by the approved workflow decision. | Keep educat_isced missing and generate no active proposal schema until the decision is revisited. |
| `minlaborage` | official_contract_fix | The old contract did not enforce the official integer and upper-review bound. | Require an integer from 0 through 20. |
| `unitwage` | official_conflict_resolved | The dictionary describes code 4 as every two months, while the Labor manual says twice monthly and uses a factor of two per month. | Use the Labor manual meaning: code 4 is twice monthly. Record the dictionary conflict. |
| `njobs` | false_automatic_exclusion_fixed | The template is blank; GEO 2024 derives one or two jobs from lstatus and Second_Job, which is survey-specific rather than a closed formula. | Restore an active integer-count schema requiring an exhaustive job definition, reference period, and double-count check. |
| `subnatidsurvey` | false_automatic_exclusion_fixed | The template is a blank placeholder; GEO 2024 uses subnatid1 and urban, but representativeness depends on survey design. | Restore an active schema requiring design evidence and explicit support for any geography intersection. |
| `t_hours_others` | false_automatic_exclusion_fixed | The template is blank and official text conflicts on period. GEO 2024 equates it to secondary-job hours, which conflicts with the other-than-primary-and-secondary definition. | Restore an active schema that requires other-job coverage plus explicit reference-period and annualization evidence; flag the official ambiguity. |
| `t_hours_total` | false_automatic_exclusion_fixed | The template is blank and official text conflicts on period. GEO 2024 adds weekly primary and secondary hours without annualization or other jobs. | Restore an active schema requiring all-job coverage, no double counting, and explicit reference-period and annualization evidence. |

## Per-variable machine audit

The CSV and JSON artifacts contain all 73 rows, strategy lists, constructive results, and explicit unsupported strategy/operation rejection results. This compact view shows scope and probe status.

| Variable | Post-audit status | Template label | Value labels | Constructive | Forbidden strategy | Unsupported operation | Dependency revisions | Runtime verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `countrycode` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `survname` | active_contract_output_pair | exact_match | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `survey` | active_contract_output_pair | exact_match | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `icls_v` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `isced_version` | deferred_or_dependency_blank | display_text_difference | contract_string_domain_no_template_value_label | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE/NOT_APPLICABLE/NOT_APPLICABLE | NOT_APPLICABLE |
| `isco_version` | active_contract_output_pair | exact_match | contract_string_domain_no_template_value_label | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `isic_version` | active_contract_output_pair | exact_match | contract_string_domain_no_template_value_label | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `year` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `vermast` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `veralt` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `harmonization` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `int_year` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `int_month` | active_contract_output_pair | display_text_difference | template_display_labels_without_contract_code_list | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `hhid` | active_contract_output_pair | exact_match | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `pid` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `weight` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `weight_q` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `wave` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `panel` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `urban` | active_contract_output_pair | display_text_difference | display_order_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `subnatid1` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `hsize` | active_contract_output_pair | exact_match | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `age` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `male` | active_contract_output_pair | display_text_difference | exact_match | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `relationharm` | active_contract_output_pair | display_text_difference | display_text_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `relationcs` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `marital` | active_contract_output_pair | exact_match | display_text_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `ed_mod_age` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `school` | active_contract_output_pair | display_text_difference | exact_match | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `literacy` | active_contract_output_pair | display_text_difference | exact_match | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `educat7` | active_contract_output_pair | display_text_difference | display_text_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `educat_orig` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `educat_isced` | deferred_or_dependency_blank | display_text_difference | not_applicable_no_value_labels | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE/NOT_APPLICABLE/NOT_APPLICABLE | NOT_APPLICABLE |
| `minlaborage` | active_contract_output_pair | exact_match | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `lstatus` | active_contract_output_pair | display_text_difference | display_text_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `potential_lf` | active_contract_output_pair | display_text_difference | exact_match | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `underemployment` | active_contract_output_pair | display_text_difference | exact_match | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `nlfreason` | active_contract_output_pair | display_text_difference | exact_match | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `unempldur_l` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `unempldur_u` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `empstat` | active_contract_output_pair | display_text_difference | exact_match | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `ocusec` | active_contract_output_pair | display_text_difference | display_text_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `contract` | active_contract_output_pair | display_text_difference | display_text_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `firmsize_l` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `firmsize_u` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `whours` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `industry_orig` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `industrycat_isic` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `industrycat10` | active_contract_output_pair | display_text_difference | display_text_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `occup_orig` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `occup_isco` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `occup` | active_contract_output_pair | display_text_difference | display_text_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `wage_no_compen` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `unitwage` | active_contract_output_pair | display_text_difference | display_text_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `empstat_2` | active_contract_output_pair | display_text_difference | exact_match | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `ocusec_2` | active_contract_output_pair | display_text_difference | display_text_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `industry_orig_2` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `industrycat_isic_2` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `industrycat10_2` | active_contract_output_pair | display_text_difference | display_text_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `occup_orig_2` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `occup_isco_2` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `occup_2` | active_contract_output_pair | display_text_difference | display_text_difference | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `whours_2` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `educat4` | closed_automatic_derivative | display_text_difference | exact_match | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE/NOT_APPLICABLE/NOT_APPLICABLE | NOT_APPLICABLE |
| `educat5` | closed_automatic_derivative | display_text_difference | display_text_difference | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE/NOT_APPLICABLE/NOT_APPLICABLE | NOT_APPLICABLE |
| `industrycat4` | closed_automatic_derivative | display_text_difference | exact_match | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE/NOT_APPLICABLE/NOT_APPLICABLE | NOT_APPLICABLE |
| `industrycat4_2` | closed_automatic_derivative | display_text_difference | exact_match | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE/NOT_APPLICABLE/NOT_APPLICABLE | NOT_APPLICABLE |
| `njobs` | active_contract_output_pair | exact_match | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `occup_skill` | closed_automatic_derivative | display_text_difference | exact_match | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE/NOT_APPLICABLE/NOT_APPLICABLE | NOT_APPLICABLE |
| `occup_skill_2` | closed_automatic_derivative | display_text_difference | exact_match | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE/NOT_APPLICABLE/NOT_APPLICABLE | NOT_APPLICABLE |
| `subnatidsurvey` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `t_hours_others` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |
| `t_hours_total` | active_contract_output_pair | display_text_difference | not_applicable_no_value_labels | PASS | PASS_REJECTED | PASS_REJECTED | PASS_REJECTED/PASS_REJECTED/PASS_REJECTED | REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES |

## Reproduce

```sh
python Codes/harmonization/schema_catalog.py --build
python 'Environment Prepping/GLD Schema/build_contract_output_audit.py' --official-repo /path/to/worldbank-gld --adapter-repo /path/to/gld-ai-agent
python 'Environment Prepping/GLD Schema/build_contract_output_audit.py' --check --official-repo /path/to/worldbank-gld --adapter-repo /path/to/gld-ai-agent
python -m unittest discover -s Codes/harmonization/tests -p 'test_schema_*.py' -v
```
