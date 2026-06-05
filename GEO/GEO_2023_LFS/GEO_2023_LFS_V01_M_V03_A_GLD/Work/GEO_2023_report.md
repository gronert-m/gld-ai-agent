# Intake materials

| Item | Response | Notes |
|---|---|---|
| Questionnaire | Yes | Main questionnaire, demographic questionnaire, and refusal sheet are available in `Doc/Questionnaires`. |
| Official report | Yes | `Indicators-of-the-Labour-Force-(Employment-and-Unemployment)---2023.pdf` is available in `Doc/Technical`, but it is an indicators release and does not describe the sampling design. |
| Methodology note | No | No standalone GEO 2023 sample-design note or full PSU/strata/two-stage sampling description was identified. Operational questionnaire fields such as enumeration area, rotation, household, visit timing, and refusal reasons are not counted as a methodology note. |
| Variable and value labels | Partial yes | `LFS_Demographic_ENG_2023` and `LFS_ECSTAT_ENG_2023` have variable labels; `add_1` and `add_2` do not. Value labels are present for many demographic and ECSTAT variables but absent in the add-on files. |
| Prior harmonized dataset | Yes | Same-year earlier harmonized versions are available in `GEO_2023_LFS_V01_M_V01_A_GLD` and `GEO_2023_LFS_V01_M_V02_A_GLD`; prior GEO LFS years are also harmonized. |

# Variable availability status

The GLD variables that are in the GEO 2023 raw data are the following:

| GLD variable/block | Description | Status | Raw variable name(s) | Notes |
|---|---|---:|---|---|
| `weight` | Expansion weight | 🟢 | `P_Weights` |  |
| `hhid` | Household identifier | 🟢 | `DiaryID` `QuarterNo` | Multiple raw variables are needed to construct the annual household ID. |
| `pid` | Person identifier | 🟢 | `MemberNo` |  |
| `hhid pid` | Unique observation key | 🟢 | `DiaryID` `QuarterNo` `MemberNo`; also `UID` `MemberNo` | The assembled dataset is unique by `UID MemberNo` and by `DiaryID QuarterNo MemberNo`. |
| `age` | Age in completed years | 🟢 | `Age` |  |
| `male` | Sex | 🟢 | `Sex` |  |
| `urban` | Urban/rural residence | 🟢 | `Urban_Rural` |  |
| `subnatid1/subnatid2/subnatid3` | Subnational geography | 🟢 | `Region` |  |
| `school` | Current school attendance | 🟢 | `I5_Formal_education` `I6_Non_formal_education` |  |
| `educat7/educat5/educat4` | Highest education level | 🟢 | `Education` |  |
| `lstatus` | Current labor-force status | 🟢 | `A1` `A1_5` `A1_6` `A2` `A3` `A4` `A5` `A6` `A7` `A8` `A9` `Unemployed` | Includes both raw activity variables and a derived unemployment variable. |
| `nlfreason` | Reason outside labor force | 🟢 | `OutsidetheLabourForce_disabled` `OutsidetheLabourForce_emp_agency` `OutsidetheLabourForce_pensioner` `OutsidetheLabourForce_student` `OutsidetheLabourForce_homemaker` `OutsidetheLabourForce_discourage` `OutsidetheLabourForce_other` | Derived outside-labor-force reason indicators found. |
| `potential_lf` | Potential labor force | 🟢 | `PLF_Seeking_not_available` `PLF_Available_not_seeking` `Potential_Labour_Force_PLF` `G3_*` `_v8` `_v9` | Derived potential-labor-force indicators and search/availability variables found. |
| `underemployment` | Time-related underemployment | 🟢 | `Time_related_underemployment_TRU` | Derived underemployment indicator found. |
| `empstat` | Main-job employment status | 🟢 | `Status` |  |
| `ocusec` | Public/private sector | 🟢 | `Sector_ownership` |  |
| `industry_orig/industrycat_isic/industrycat10` | Main-job industry | 🟢 | `Brunch` `Brunch_converted` |  |
| `occup_orig/occup_isco/occup` | Main-job occupation | 🟢 | `Occupation` `Occupation_converted` |  |
| `whours` | Main-job hours | 🟢 | `M_Actually_worked` `M_Usually_hours` |  |
| `wage_no_compen/unitwage` | Main-job earnings | 🟢 | `B24_1` `B24_2` `B25` `B24_B25_Net_earnings` | Exact earnings and earnings bracket variables found. |
| `_2 job variables` | Secondary job activity and details | 🟡 | `Second_Job` `Second_Sector_ownership` `Second_Status` `Second_Brunch` `Second_Brunch_converted` `Second_Ocupation` `Second_Ocupation_converted` `S_Usually_hours` `S_Actually_worked` | Secondary-job status, sector, industry, occupation, and hours variables found; no secondary-job earnings variable was identified. |
| `_year variables` | Full-year/usual activity status | 🔴 |  |  |
| `migrated_*` | Migration information | 🟢 | `YYYY_Q15` `MM_Q15` `Q16` `Q17` `Q18` |  |

# Subnational ID

The Georgia administrative structure is organized into nine regions, two autonomous republics, and the capital city of Tbilisi as a special first-level unit. This structure is consistent with external administrative references such as [Statoids](https://www.statoids.org/en/ge/admin-levels/l1/map/georgia/regions) and [Wikipedia](https://en.wikipedia.org/wiki/Administrative_divisions_of_Georgia_(country)). Abkhazia is one of the autonomous republics, but it is not observed in the raw `Region` values; this is relevant for coverage because Abkhazia is outside Georgia's effective control.

The official 2023 labour-force indicators release presents estimates nationally, by urban/rural settlement, and by region. Specifically, the release gives unemployment by urban/rural in Chart 4 and unemployment by region in Chart 5. It does not present estimates by region crossed with urban/rural. This supports coding first-level geography from `Region`, while treating urban/rural as a separate variable rather than as part of `subnatidsurvey`.

| Raw geography variable | Level represented | Observed units | Notes |
|---|---|---:|---|
| `Region` | First administrative level / survey reporting region | 11 | Observed values are Tbilisi, Adjara, Guria, Imereti, Kakheti, Mtskheta-Mtianeti, Racha-Lechkhumi and Kvemo Svaneti, Samegrelo-Zemo Svaneti, Samtskhe-Javakheti, Kvemo Kartli, and Shida Kartli. Abkhazia is not observed. |
| `Urban_Rural` | Urban/rural settlement | 2 | Available for the same age-eligible/nonmissing geography universe as `Region`; raw value labels appear contaminated in Stata output, but the do-file codes `1` as urban and `2` as rural. |

| GLD field | Recommended coding | Rationale |
|---|---|---|
| `subnatid1` | Code from `Region` as `code - name` | The official report presents regional estimates, and the raw data contain first-level region codes. |
| `subnatid2` | Leave missing | No second-level geography is identified for harmonization in the raw data. |
| `subnatid3` | Leave missing | No third-level geography is identified for harmonization in the raw data. |
| `subnatidsurvey` | `subnatid1` | The official report presents estimates by region and separately by urban/rural, but not by region crossed with urban/rural. |

For `subnatid_prev`, the last major first-level administrative change relevant to Georgia's current regional structure predates the GEO 2023 survey by several decades. Statoids' Georgia region history notes that FIPS-1995 listed Georgia without subdivisions, that the cities and regions appear in FIPS-1998, and that on August 24, 1995, under the new constitution, the name/status of South Ossetia was changed to Tskhinvali. Other administrative references similarly describe the current region framework as established by presidential decrees from 1994 to 1996. Because these changes occurred long before the 2023 LFS, they are not relevant for current-year harmonization, and `subnatid1_prev`, `subnatid2_prev`, and `subnatid3_prev` can remain missing.

# Weights and observations

There are 72,825 observations in the GEO 2023 raw data before the current do-file drop of age-eligible records without labor-module information. The raw weighted population among records with nonmissing `P_Weights` is 11,988,351. This is substantially different from the WDI total population estimate of 3,715,483 for 2023 because raw `P_Weights` appear to be quarterly weights in a stacked annual file and are missing for children age 0-14 and for 1,763 age-eligible records.

| Benchmark | Value |
|---|---:|
| Total raw observations | 72,825 |
| Raw weighted population | 11,988,351 |
| WDI population | 3,715,483 |
| Difference from WDI | 8,272,868 |
| Percent difference from WDI | 222.7% |
| Status | 🔴 |

This diagnostic uses only raw-file information and does not use the constructed GLD `weight`. `Urban_Rural` and `Region` are missing for the 12,664 age 0-14 records, so the urban/rural and geography rows describe the nonmissing geography universe rather than the full sample.

The observed geography is broadly consistent with Georgia's first-level administrative structure: the data include Tbilisi, Adjara, and the nine regions listed in external administrative references. Abkhazia is not observed in the raw `Region` values; this is noteworthy because it is one of Georgia's two autonomous republics in [Statoids](https://www.statoids.org/en/ge/admin-levels/l1/map/georgia/regions) and [Wikipedia](https://en.wikipedia.org/wiki/Administrative_divisions_of_Georgia_(country)), though Wikipedia notes that Abkhazia is outside Georgia's effective control.

| Population group | Unweighted observations | Raw weighted population | Share of raw weighted population | Status | Notes |
|---|---:|---:|---:|---:|---|
| Total sample | 72,825 | 11,988,351 | 100.0% | 🔴 | Raw `P_Weights` sum to about 3.2 times WDI population in the stacked annual file. |
| Age 0-14 | 12,664 |  |  | 🔴 | Raw `P_Weights` are missing for all children. |
| Age 15+ | 60,161 | 11,988,351 | 100.0% | 🔴 | Raw `P_Weights` are missing for 1,763 age-eligible records. |
| Urban | 23,875 | 6,992,071 | 58.3% | 🟢 |  |
| Rural | 34,523 | 4,996,280 | 41.7% | 🟢 |  |
| Male | 35,232 | 5,535,507 | 46.2% | 🟢 |  |
| Female | 37,593 | 6,452,845 | 53.8% | 🟢 |  |
| Geography: Tbilisi | 7,272 | 3,799,098 | 31.7% | 🟢 |  |
| Geography: Adjara | 6,420 | 1,096,024 | 9.1% | 🟢 |  |
| Geography: Guria | 3,886 | 367,360 | 3.1% | 🟢 |  |
| Geography: Imereti | 6,427 | 1,655,913 | 13.8% | 🟢 |  |
| Geography: Kakheti | 5,688 | 946,833 | 7.9% | 🟢 |  |
| Geography: Mtskheta-Mtianeti | 3,320 | 305,896 | 2.6% | 🟢 |  |
| Geography: Racha-Lechkhumi and Kvemo Svaneti | 2,915 | 100,889 | 0.8% | 🟢 |  |
| Geography: Samegrelo-Zemo Svaneti | 6,228 | 1,009,767 | 8.4% | 🟢 |  |
| Geography: Samtskhe-Javakheti | 4,306 | 495,950 | 4.1% | 🟢 |  |
| Geography: Kvemo Kartli | 5,417 | 1,345,856 | 11.2% | 🟢 |  |
| Geography: Shida Kartli | 6,519 | 864,767 | 7.2% | 🟢 |  |

Record completion was also checked before the current do-file drop. The broad `>50% missing` threshold is not very informative here because many labor variables are conditional skip-pattern items. The `>75% missing`, `>90% missing`, and missing-weight columns show that the high-missingness issue is concentrated among children and the 1,763 age-eligible records with missing `A1`, which are removed by the current do-file.

| Group | Observations | >50% missing | >75% missing | >90% missing | Missing weights |
|---|---:|---:|---:|---:|---:|
| Total raw sample | 72,825 | 96.8% | 19.8% | 19.8% | 19.8% |
| Age 0-14 | 12,664 | 100.0% | 100.0% | 100.0% | 100.0% |
| Age 15+ | 60,161 | 96.2% | 2.9% | 2.9% | 2.9% |
| Male | 35,232 | 97.1% | 21.5% | 21.5% | 21.5% |
| Female | 37,593 | 96.6% | 18.2% | 18.2% | 18.2% |
| Urban | 23,875 | 97.3% | 0.0% | 0.0% | 0.0% |
| Rural | 34,523 | 95.2% | 0.0% | 0.0% | 0.0% |

No raw variable directly identifying survey completion status was identified in the raw data. Candidate name/label hits such as `Status`, `Second_Status`, `Marital_Status`, and `H1_Self_estimation_of_status` refer to employment, marital, or self-assessed labor status rather than interview completion.

# Labor status

## Minimum labor age

The main labor questionnaire is for household members aged 15 years and above. This is consistent with the raw data: the minimum age with nonmissing `A1` is 15, no person below age 15 has nonmissing `A1`, and 58,398 people age 15+ have observed `A1`. There are 1,763 people age 15+ with missing `A1`; these are the high-missingness age-eligible records described in the observations section.

## Employment

The employment definition follows the questionnaire route into the B main-job module. The agricultural screen explicitly separates market-oriented household agricultural/fishery production from production mainly or only for own/family use. Own/family-use production is therefore not counted as employment unless another paid/income employment route applies.

| Employment block | Questionnaire logic | Cases |
|---|---|---:|
| Market-oriented family agricultural/fishery production | `A1_5` or `A1_6` is only/mainly sold. | 6,833 |
| Work for salary or other labor compensation | Not already employed above and `A2 == 1`. | 18,042 |
| Own business for income | Not already employed above and `A3 == 1`. | 749 |
| Helped household member in paid/income activity | Not already employed above and `A4 == 1`. | 35 |
| Temporary absence: protected reason | Not already employed above and `A6` is own illness/injury, holiday/day off, annual leave/vacation, or maternity/child-care/newborn-adoption leave. | 607 |
| Temporary absence: low/off season with preparatory work | Not already employed above and `A7 == 1`. | 27 |
| Temporary absence: expected absence 3 months or less | Not already employed above and `A8 == 1`. | 268 |
| Temporary absence: more than 3 months but receives at least half compensation | Not already employed above and `A9 == 1`. | 4 |
| Total employed from employment blocks | Sum of mutually exclusive employment blocks above. | 26,565 |

Additional own-consumption check:

| Own-use agriculture check | Cases |
|---|---:|
| Own/family-use agricultural production not counted as employment | 10,555 |

## Unemployment

The questionnaire unemployment route is conceptually consistent with the ILO rule: a person is unemployed if not employed, either looked for work/tried to start a business or is a future starter, and is available to start within two weeks. The questionnaire asks current search in `G1`, routes current searchers to `G3` search methods, routes people who already found a job to `G2` expected start, and asks availability in `G10`.

In the received raw data, `G1` and `G2` are not retained, so future starters cannot be fully reconstructed from observed questionnaire variables alone. The raw file retains a derived `Unemployed` indicator, which captures 183 available future starters with no observed `G3` search method. The final count below equals the retained raw `Unemployed` indicator.

| Unemployment component | Cases |
|---|---:|
| Looking for work / tried to start business in last 4 weeks | 4,677 |
| Future starters inferred from raw derived unemployment | 183 |
| Looking for work or future starter | 4,860 |
| Available to start within 2 weeks | 11,597 |
| Looking for work or future starter and available to work | 4,833 |

# Employment status and sector

## Employment status

The main-job employment-status source is `Status`, and the secondary-job source is `Second_Status`. These variables are asked among employed respondents with a main or secondary job. The main-job value labels in the Stata file appear to be contaminated by unrelated disability labels, so the mapping below uses the questionnaire wording for B8 and the correctly labeled secondary-job categories as the source labels. For own-business workers, the GLD mapping uses the local-unit employment count: own-business workers with only one person employed at the local unit are treated as self-employed, while the remaining own-business workers are treated as employers.

| Raw empstat variable | Raw variable code | Raw variable label | GLD `empstat` mapping |
|---|---|---|---|
| `Status`; `Second_Status` | 1 | Employee | 1 Paid employee |
| `Status`; `Second_Status` | 2 | In own business activity | 3 Employer; 4 Self-employed if only one person is employed at the local unit |
| `Status`; `Second_Status` | 3 | Helping in a family or household business/farm | 2 Non-paid employee |
| `Status`; `Second_Status` | 4 | As an apprentice, intern | 1 Paid employee |
| `Status`; `Second_Status` | 5 | Helping a family member who works for someone else | 5 Other, workers not classifiable by status |
| `Status`; `Second_Status` | 97 | Other | 5 Other, workers not classifiable by status |

## Sector of activity

The main-job sector source is `Sector_ownership`, and the secondary-job source is `Second_Sector_ownership`. The questionnaire distinguishes state ownership, private ownership, NGO/non-profit/church, international organization or foreign embassy, other, and do not know. The GLD coding keeps state ownership as public sector and groups private ownership, NGO/non-profit/church, and international organization/foreign embassy into private/NGO. Other and do-not-know responses are left missing.

| Raw ocusec variable | Raw variable code | Raw variable label | GLD `ocusec` mapping |
|---|---|---|---|
| `Sector_ownership`; `Second_Sector_ownership` | 1 | State ownership | 1 Public Sector, Central Government, Army |
| `Sector_ownership`; `Second_Sector_ownership` | 2 | Private ownership | 2 Private, NGO |
| `Sector_ownership`; `Second_Sector_ownership` | 3 | An NGO, non-profit institution, church | 2 Private, NGO |
| `Sector_ownership`; `Second_Sector_ownership` | 4 | An international organization or a foreign embassy | 2 Private, NGO |
| `Sector_ownership`; `Second_Sector_ownership` | 97 | Other type | Missing / unresolved |
| `Sector_ownership`; `Second_Sector_ownership` | 98 | Do not know | Missing / unresolved |

# Industry and occupation classifications

## Industry

The raw industry variable is `Brunch`. Its variable label says it records kind of economic activity according to NACE Rev. 2 at the four-digit level, and the questionnaire includes coding boxes for NACE Rev. 1.1 and NACE Rev. 2 to be filled by Geostat. The raw codes are stored numerically, so leading zeros are suppressed in the observed raw values. For example, raw `111` should be interpreted as `0111`, not as a three-digit classification.

| Classification area | Evidence source | What it says | Interpretation |
|---|---|---|---|
| Industry | Raw variable label and questionnaire | `Brunch` is labeled as NACE Rev. 2 four-digit level; the questionnaire has Geostat coding boxes for NACE Rev. 1.1 and NACE Rev. 2. | Industry is documented as NACE Rev. 2, so GLD needs a NACE Rev. 2 to ISIC crosswalk rather than a direct raw-code-to-ISIC recode. |
| Industry | Technical crosswalk file | `nace2_isic4_crosswalk.dta` is included in the raw Stata folder. | The available crosswalk supports mapping NACE Rev. 2 to ISIC Rev. 4. |

| Raw variable | Label / meaning | Nonmissing employed cases | Distinct raw codes | Observed raw code lengths | Notes |
|---|---|---:|---:|---|---|
| `Brunch` | Main-job economic activity, NACE Rev. 2 four-digit level | 26,565 | 381 | 3 digits: 6,509 cases; 4 digits: 20,056 cases | Numeric storage suppresses leading zeros. |
| `Second_Brunch` | Secondary-job economic activity, NACE Rev. 2 | 2,162 | 113 | 3 digits: 1,365 cases; 4 digits: 797 cases | Same coding structure as main job. |

The `gld_isic_check` results show that treating `Brunch` directly as ISIC is not defensible at the detailed level. The best detailed configuration is to first restore NACE Rev. 2 as a four-digit string and then apply the NACE Rev. 2 to ISIC Rev. 4 crosswalk available in the raw Stata folder. A two-digit fallback also matches ISIC Rev. 4 perfectly, but it discards detail that the crosswalk can preserve.

| Classification | Candidate configuration | Candidate code example | Version tested | Matched codes | Unmatched codes | Match rate | Assessment |
|---|---|---|---|---:|---:|---:|---|
| ISIC | Raw `Brunch` zero-padded to 4 digits | `111` -> `0111` | `isic_4` | 213 | 168 | 55.9% | Not sufficient: raw NACE is not always valid ISIC. |
| ISIC | First two digits plus `00` | `0111` -> `0100` | `isic_4` | 85 | 0 | 100.0% | Valid broad fallback, but loses detail. |
| ISIC | NACE Rev. 2 to ISIC Rev. 4 crosswalk | `9609` -> `9609` | `isic_4` | 280 | 0 | 100.0% | Best detailed configuration. |
| ISIC | Secondary-job NACE Rev. 2 to ISIC Rev. 4 crosswalk | `9609` -> `9609` | `isic_4` | 113 | 0 | 100.0% | Best secondary-job configuration. |

Conclusion: the survey industry coding is NACE Rev. 2 and is compatible with ISIC Rev. 4 through the provided crosswalk. The defensible detailed GLD approach is to code `isic_version = "isic_4"` and construct `industrycat_isic` from the NACE Rev. 2 to ISIC Rev. 4 crosswalk. No unmatched industry codes remain after the crosswalk for the main-job or secondary-job code sets.

## Occupation

The raw occupation variable is `Occupation`. The variable label says the main-job occupation is recorded according to an international standard classification, but the questionnaire text available here does not state the ISCO version. The observed code set identifies the version empirically: after restoring leading zeros to a four-digit string, all distinct main-job occupation codes match ISCO-08.

| Classification area | Evidence source | What it says | Interpretation |
|---|---|---|---|
| Occupation | Raw variable label | `Occupation` is labeled as occupation at the main job according to an international standard classification. | The data document that an international occupation classification is used, but the label does not state the ISCO version. |
| Occupation | Questionnaire | The questionnaire asks Geostat to fill occupation codes, but the available text does not identify the ISCO version. | ISCO version must be inferred from empirical matching. |

| Raw variable | Label / meaning | Nonmissing employed cases | Distinct raw codes | Observed raw code lengths | Notes |
|---|---|---:|---:|---|---|
| `Occupation` | Main-job occupation according to international standard classification | 26,563 | 369 | 3 digits: 223 cases; 4 digits: 26,340 cases | Numeric storage suppresses leading zeros for codes such as `110` -> `0110`. |
| `Second_Ocupation` | Secondary-job occupation according to international standard classification | 2,162 | 150 | 3 digits: 11 cases; 4 digits: 2,151 cases | Same coding structure as main job. |

The `gld_isco_check` results show that the raw four-digit occupation format is fully compatible with ISCO-08. Collapsing to three-digit-plus-zero or two-digit-plus-`00` also matches ISCO-08, but that would unnecessarily discard detail because the full raw four-digit code already matches.

| Classification | Candidate configuration | Candidate code example | Version tested | Matched codes | Unmatched codes | Match rate | Assessment |
|---|---|---|---|---:|---:|---:|---|
| ISCO | Raw `Occupation` zero-padded to 4 digits | `1111` -> `1111`; `110` -> `0110` | `isco_2008` | 369 | 0 | 100.0% | Best detailed configuration. |
| ISCO | First three digits plus trailing `0` | `1111` -> `1110` | `isco_2008` | 124 | 0 | 100.0% | Valid but loses detail. |
| ISCO | First two digits plus `00` | `1111` -> `1100` | `isco_2008` | 43 | 0 | 100.0% | Valid broad fallback, but loses more detail. |
| ISCO | Secondary raw occupation zero-padded to 4 digits | `1111` -> `1111` | `isco_2008` | 150 | 0 | 100.0% | Best secondary-job configuration. |

Conclusion: the occupation coding is generally compatible with ISCO-08 at the detailed four-digit level. The defensible GLD approach is to code `isco_version = "isco_2008"` and keep the zero-padded four-digit occupation code in `occup_isco` and `occup_isco_2`. No unmatched occupation codes remain after zero-padding for the main-job or secondary-job code sets.

# Education

## Education age

The education questions are in the LFS Main Questionnaire, which the questionnaire cover page defines as being for household members aged 15 years and above. This is consistent with the raw data: the minimum age with nonmissing `Education` is 15, no person below age 15 has nonmissing `Education`, and 58,398 people age 15+ have observed education information. There are 1,763 people age 15+ with missing `Education`; these are the same high-missingness age-eligible records described in the observations section.

## Education mapping

The raw attainment source is `Education`, labeled as educational attainment level and asked in the questionnaire as `I1. What is your highest educational attainment level?` This is a single highest-attainment variable for the individual questionnaire, not a split construction where attendees and non-attendees use separate attainment variables. The attendance variables `I5_Formal_education` and `I6_Non_formal_education` describe formal and non-formal education attended during the last four weeks, but they are not needed to construct `educat7`.

| Raw educat variable | Raw variable code | Raw educ var label | `educat7` mapping |
|---|---|---|---|
| `Education` | 1 | Illiterate | 1 No education |
| `Education` | 2 | Has no education but can read and write | 1 No education |
| `Education` | 3 | Pre-primary education | 2 Primary incomplete |
| `Education` | 4 | Primary education | 3 Primary complete |
| `Education` | 5 | Basic general education_lower secondary | 4 Secondary incomplete |
| `Education` | 6 | Secondary general education_upper secondary | 5 Secondary complete |
| `Education` | 7 | Vocational education without secondary general education | 4 Secondary incomplete |
| `Education` | 8 | Vocational education on the base of lower secondary education with secondary general education certificate | 5 Secondary complete |
| `Education` | 9 | Vocational education on the base of secondary general education_except higher pofessional education | 5 Secondary complete |
| `Education` | 10 | Higher professional education or equivalent | 6 Higher than secondary but not university |
| `Education` | 11 | Bachelor or equivalent | 7 University incomplete or complete |
| `Education` | 12 | Master or equivalent | 7 University incomplete or complete |
| `Education` | 13 | Doctor or equivalent | 7 University incomplete or complete |
