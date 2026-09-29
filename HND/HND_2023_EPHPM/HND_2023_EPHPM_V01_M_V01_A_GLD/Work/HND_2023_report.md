# Intake materials

| Item | Response | Notes |
|---|---|---|
| Questionnaire | Yes | `Boleta de la Encuesta de Hogares junio 2023.xlsx` (Household Survey questionnaire, June 2023) is available in `Doc/Questionnaires` and `Doc/Technical`. |
| Official report | Yes | `Resumen-EjecutivoJunio-2023.pdf` (Executive Summary, June 2023) and `Consolidada-EPHPM-2023.pdf` (Consolidated EPHPM 2023) are available in `Doc/Technical`. |
| Methodology note | Yes | `Metodologia-Junio-2023.pdf` and the methodology chapter of `Consolidada-EPHPM-2023.pdf` document coverage, sampling frame, sample size, domains, sample design, and expansion factors. |
| Variable and value labels | Yes | The raw Stata file has 364 variables with variable labels and 135 value-label sets. The data dictionary workbook, `Diccionario de datos Encuesta de Hogares junio 2023.xlsx`, has separate variable-label and value-label sheets. |
| Prior harmonized dataset | Yes | A same-year harmonized folder exists as `HND_2023_EPHPM_V01_M_V01_A_GLD`, with `Data/Harmonized/HND_2023_EPHPM_V01_M_V01_A_GLD_ALL.dta`. It was identified as inventory only and was not used as evidence for raw-variable availability. |

# Variable availability status

The GLD variables that are in the HND 2023 raw data are the following:

| GLD variable/block | Description | Status | Raw variable name(s) | Notes |
|---|---|---:|---|---|
| `weight` | Expansion weight | 🟢 | `FACTOR` | Nonmissing for all 20,308 person records. |
| `hhid` | Household identifier | 🟢 | `ID` | `ID` identifies 5,342 households. Two households have no observed head in `RELA_J`; otherwise one head is observed. |
| `pid` | Person identifier | 🟢 | `NPER` | `ID NPER` is unique for all 20,308 records. |
| `age` | Age in completed years | 🟢 | `EDAD` | Observed range is 0 to 106. |
| `male` | Sex | 🟢 | `SEXO` | `1 Hombre` (male), `2 Mujer` (female). |
| `relationharm` | Relationship to household head | 🟢 | `RELA_J` | Relationship categories identify head, spouse, children, parents, other relatives, non-relatives, and domestic service. |
| `marital` | Marital status | 🟢 | `CIVIL` | Categories cover married, widowed, divorced, separated, single, and free union. |
| `disability` | Disability status | 🟢 | `CH307` | Single-category difficulty variable, including walking, seeing, speaking, hearing, self-care, attention or learning, mental limitation, psychosocial difficulty, and none. It supports binary GLD disability indicators but not severity. |
| `urban` | Urban/rural residence | 🟢 | `UR` | `1` urban, `2` rural. |
| `subnatid1/subnatid2/subnatid3` | Subnational geography | 🟡 | `DOMINIO` `UR` | The raw file has survey domains and urban/rural status, but no current department or municipality variable. |
| `school` | Current school attendance | 🟢 | `ED03` | Current attendance in a center or virtual education, asked for persons age 3 and above. |
| `educat7/educat5/educat4` | Highest education level | 🟢 | `ED05` `ED08` `ED10` `ED13` `NIVEL` `ANOSEST` | `educat7` can be constructed. `educat5` and `educat4` should be treated as downstream GLD derivations. |
| `lstatus` | Current labor-force status | 🟢 | `CONDACT` plus `CA501`-`CA525` | The raw file retains a derived condition-of-activity variable. Questionnaire labor screens are also retained. |
| `nlfreason` | Reason outside labor force | 🟢 | `CA514` | Asked on the non-employed route. |
| `potential_lf` | Potential labor force | 🟢 | `CA510` `CA511` `CA512` `CA513` `TIPINAC` | `TIPINAC` is retained but has an unlabeled observed value `3`; the questionnaire variables should be used for a transparent construction. |
| `underemployment` | Time-related underemployment | 🟢 | `CA522` `CA523` `CA524` `CA525` `ACTIVIDA` | `ACTIVIDA=2` identifies time-related underemployment. The raw questions on wanting and being available for more hours are retained. |
| `empstat` | Main-job employment status | 🟢 | `OC609` `CATEGOP` | `OC609` is the detailed main-job status variable. |
| `ocusec` | Public/private sector | 🟢 | `OC609` | Public, private, domestic, and household-sector distinctions are embedded in the status categories. |
| `firmsize` | Firm or establishment size | 🟢 | `OC608` `OC_608_CUANTAS` | Bracket and exact employee-count variables are retained for the main job. |
| `industry_orig/industrycat_isic/industrycat10` | Main-job industry | 🟢 | `O02_CODIGO` `RAMAOP` `RRAMAOP` | Detailed raw industry code and broad section are retained. |
| `occup_orig/occup_isco/occup` | Main-job occupation | 🟢 | `O01_CODIGO` `OCUPAOP` | Detailed raw occupation code and broad occupation group are retained. |
| `whours` | Main-job hours | 🟢 | `OC_605_LUNES` `OC_605_MARTES` `OC_605_MIERCOLES` `OC_605_JUEVES` `OC_605_VIERNES` `OC_605_SABADO` `OC_605_DOMINGO` | Daily usual hours are retained for the main job. |
| `wage_no_compen/unitwage` | Main-job earnings | 🟢 | `YTRAOP` `YSMOP` `YSEOP` `YCMOP` `YCEOP` plus `OC615`-`OC639` | Monthly total labor income and its cash/in-kind wage and self-employment components are retained. |
| `secondary job indicator` | Whether respondent has a secondary job/activity | 🟢 | `CA519` | Number of jobs or occupations last week. Values above 1 identify secondary activity. |
| `empstat_2/ocusec_2` | Secondary-job employment status and sector | 🟢 | `OC6091` | The secondary occupation module repeats the main-job status variable. |
| `industrycat10_2/occup_2` | Secondary-job industry and occupation | 🔴 |  | No secondary detailed industry or occupation code was identified. The duplicated occupation module begins at hours and status, not at `O01_CODIGO1` or `O02_CODIGO1`. |
| `whours_2` | Secondary-job hours | 🟢 | `OC_605_LUNES1` `OC_605_MARTES1` `OC_605_MIERCOLES1` `OC_605_JUEVES1` `OC_605_VIERNES1` `OC_605_SABADO1` `OC_605_DOMINGO1` | Daily usual hours are retained for the secondary job. |
| `wage_no_compen_2/unitwage_2` | Secondary-job earnings | 🟢 | `YTRAOS` `YSMOS` `YSEOS` `YCMOS` `YCEOS` plus `OC6151`-`OC6391` | Monthly total secondary labor income and components are retained. |
| `whours_year/annual hours` | Annual, usual, or full-year hours | 🔴 |  | No annual or full-year work-hours module was identified. |
| `_year variables` | Full-year/usual activity status | 🔴 |  | No annual labor-status decision tree was identified. |
| `migrated_*` | Migration information | 🟢 | `CD01` `CD02_DEPT` `CD02_PAIS` `CD03` `CD03_2_TIEMPO` `CD04_DEPT` `CD04_PAIS` `CD05` | Internal migration status, previous residence, origin country, and reason are available. Current department is not retained. |
| `survey metadata` | Survey year, round, wave, quarter, visit, module, or panel metadata | 🟡 | `DOMINIO` `COR_PRE` `NUM_REC` `NUM_HOG` | No interview month, quarter, visit, wave, or panel variable was identified in the raw person file. |
| `classification metadata` | ISCED, ISIC, ISCO, ICLS, or national-classification metadata | 🟡 | `O01_CODIGO` `O02_CODIGO` `OCUPAOP` `RAMAOP` | Classification version is not named in a retained raw metadata variable. Version is inferred from helper-file matching and source labels. |
| `other constructible GLD variables` | Other GLD variables visible in the raw data but not listed above | 🟢 | `ED01` `ANOSEST` `MESESEST` `OC620`-`OC627` `ASAL` `ESTRAB` | Literacy, years of schooling, unemployment duration, benefit entitlement, salary-worker status, and school-work status are visible. |

# Other constructible GLD variables

This section records constructible GLD variables that are not fully covered by the specialist sections below. These rules use only the received raw file and source questionnaire labels.

| GLD variable/block | Raw source variable(s) | Availability | Construction note | Report-to-code action |
|---|---|---|---|---|
| `relationharm` | `RELA_J` | Available | Map `1 Jefe(a) del Hogar` to head, `2 Esposa(o) o compañera(o)` to spouse, `3 Hijos(as)` and `4 Hijastros(as)` to children, `5 Padres` to parents, `6 Hermanos(as)`, `7 Yernos y nueras`, and `8 Otros parientes` to other relatives, and `9 Otros no parientes` plus `10 Servicio doméstico` to other and non-relatives. | Code-ready. Check two households with no observed head before finalizing household-head diagnostics. |
| `marital` | `CIVIL` | Available | Map `1 Casado(a)` and `6 Unión libre` to married or union, `2 Viudo(a)` to widowed, `3 Divorciado(a)` and `4 Separado(a)` to divorced or separated, and `5 Soltero(a)` to never married. | Code-ready. |
| Disability indicators | `CH307` | Available | Code binary indicators from the single difficulty category: walking from `1`, seeing from `2`, communication from `3`, hearing from `4`, self-care from `5`, concentration or learning from `6`, mental limitation from `7`, psychosocial from `8`, and no difficulty from `9`. Because only one category is stored, multiple difficulties cannot be recovered. | Code-ready with the single-response limitation documented. |
| `literacy` | `ED01` | Available | Code literate for `ED01=1 Si`, not literate for `ED01=2 No`, missing when `ED01` is missing. | Code-ready. |
| `school` | `ED03` | Available | Code current attendance for `ED03=1 Si`; code not attending for `ED03=2 No`; missing where the education module is not observed. | Code-ready. |
| `educy` | `ANOSEST` | Available | Use years of study where `ANOSEST` is 0 through 22. Treat `99` and `111` as unresolved special values unless source confirmation is added. | Code-ready with special values held missing. |
| `nlfreason` | `CA514` | Available | Among persons coded outside the labor force, map `1 Jubilado`, `2 Pensionado`, and `3 Rentista` to retired or pensioner, `4 Solo estudiar` to student, `5 Quehaceres del hogar` to household duties, `6 Edad no puede trabajar` to too young or old, `7 Enfermo de gravedad` and `8 Discapacitado` to illness or disability, `9 No hace nada` and `97 Otra` to other. | Code-ready. |
| `potential_lf` | `CA510` `CA511` `CA512` `CA513` | Available | For persons not employed and not unemployed, code potential labor force when they either searched or tried to start a business but were not available, or did not search but were available or wanted work. Use `CA512` for search in the last four weeks and `CA511` for availability. Treat `CA511=9 No sabe` as missing in the availability test. | Code-ready, but validate against the retained `TIPINAC` distribution. |
| `underemployment` | `ACTIVIDA` `CA522` `CA523` `CA524` | Available | Code time-related underemployment from `ACTIVIDA=2 Subocupados por tiempo de trabajo`. Cross-check with `CA522=1` wanted more hours and `CA523=1` available to work more. `CA524` gives additional hours desired. Do not code income-related underemployment from `ACTIVIDA=3` as time-related underemployment. | Code-ready. |
| `unempldur_l/unempldur_u` | `CA516TIEMPO` `CA516DSM` | Available | `CA516TIEMPO` gives the quantity and `CA516DSM` gives units: days, weeks, or months. Convert days and weeks to month bounds using the project convention. Use only for unemployed searchers with nonmissing duration. | Code-ready after unit-conversion convention is selected. |
| `firmsize_l/firmsize_u` | `OC608` `OC_608_CUANTAS` | Available | Use `OC608=1` as 1-10, `2` as 11-50, `3` as 51-150, and `4` as 151 or more. Use `OC_608_CUANTAS` only as a validation or exact source when it is not the special value `99999`. Apply the same rule to `OC6081` and `OC_608_CUANTAS1` for secondary firm size. | Code-ready. |
| `whours` | `OC_605_*` main daily hours | Available | Sum the seven main-job daily usual-hours variables. Set missing when all seven are missing. Validate extreme daily values before final code. | Code-ready. |
| `whours_2` | `OC_605_*1` secondary daily hours | Available | Sum the seven secondary-job daily usual-hours variables for secondary-job records. Set missing when all seven are missing. | Code-ready. |
| `t_hours_total` | Main and secondary daily hour sums | Available | Sum `whours` and `whours_2` when at least one is nonmissing. | Code-ready. |
| `whours_year` and annual labor variables | none identified | Not available | No annual hours, months worked, weeks worked, or annual labor-status module was identified. | Leave missing. |
| `contract`, `socialsec`, `healthins`, `union` | `OC610`-`OC614`, `OC620`-`OC627` | Partial | The raw file has decision-maker, payment, social security or pension dependency, income periodicity, and entitlement questions. It does not identify a written contract or union membership variable in the available metadata. | Hold except for variables that a later coding reviewer can tie directly to GLD definitions. |
| `wmonths` | none identified | Not available | No months-worked variable was identified for current or annual work. | Leave missing. |
| Survey constants | folder metadata | Available | Set `countrycode=HND`, `survey=EPHPM`, `year=2023`, and survey version fields from the folder name. No raw interview month variable was identified. | Code-ready for constants. |
| Classification version constants | `O01_CODIGO` `O02_CODIGO` plus helper-file checks | Available | Use `isic_version="isic_4"` and `isco_version="isco_2008"` based on the classification section. ISCED is not directly documented in the data. | Code-ready for ISIC and ISCO; leave ISCED version undocumented unless a project standard is approved. |

# Subnational ID

The Honduras administrative structure is organized into departments and municipalities. Statoids lists Honduras with department as the primary subdivision and municipality as the secondary subdivision, and a general administrative reference identifies 18 departments. The received raw person file does not retain current department or municipality. It retains survey domain and urban-rural status only.

The official methodology states that the EPHPM frame was divided into four domains: Distrito Central, San Pedro Sula, resto urbano, and rural. The consolidated 2023 report also says the 2023 sample added Islas de la Bahia and Gracias a Dios and presents departmental estimates in the consolidated publication. This means the published materials support departmental reporting, but the received raw file does not contain current department. The report-to-code agent should not invent `subnatid1` from origin variables such as `CD02_DEPT` or `CD04_DEPT`; those are birthplace and previous-residence geography, not current residence.

| Raw geography variable | Level represented | Observed units | Notes |
|---|---|---:|---|
| `DOMINIO` | Survey domain | 5 | Data labels: `1 Distrito Central`, `2 San Pedro Sula`, `3 Ciudades Medianas`, `4 Ciudades Pequeñas`, `5 Rural`. The official methodology discusses four design domains, with the urban remainder split in the raw labels into medium and small cities. |
| `DOMI` | Survey domain, coarser retained derived variable | 4 | Labels: `1 Distrito Central`, `2 San Pedro Sula`, `3 Resto Urbano`, `4 Rural`. |
| `UR` | Urban-rural residence | 2 | `1` urban and `2` rural. |
| `CD02_DEPT` | Birthplace department | 20 | Includes 18 departments, `50 Otro pais`, and `99 Ns/Nr`. It should not be used as current residence. |
| `CD04_DEPT` | Previous-residence department | 20 | Includes 18 departments, `50 Otro pais`, and `99 Ns/Nr`. It should not be used as current residence. |

| GLD field | Recommended coding | Rationale |
|---|---|---|
| `subnatid1` | Leave missing | Current department is not retained in the raw person file. |
| `subnatid2` | Leave missing | Current municipality is not retained in the raw person file. |
| `subnatid3` | Leave missing | Current lower-level geography is not retained in the raw person file. |
| `subnatidsurvey` | Use `DOMI` or `DOMINIO` only if GLD accepts survey-domain strings; otherwise leave missing and document the loss | The official methodology supports domain-level design, and the consolidated report supports departmental publication. The received raw file supports only survey domains and urban-rural status. |

For `subnatid_prev`, no administrative change close to the 2023 survey year was identified from the materials reviewed. Because current department is absent, `subnatid1_prev`, `subnatid2_prev`, and `subnatid3_prev` should remain missing unless a separate current-geography source is added.

# Weights and observations

There are 20,308 observations in the HND 2023 raw data. The weighted population is 9,744,744. This is negligibly different from the WDI total population estimate of 10,644,851 for 2023 under the GLD report threshold because the absolute gap is below 10 percent. The difference is 8.5 percent below WDI. The raw weight variable is `FACTOR`; it is nonmissing for all 20,308 raw records and sums to 9,744,744. The survey methodology says the expansion factor is adjusted to Honduras population projections as of July 1, 2023, so the weighted total should be read as the raw survey-weighted population and not as a harmonized or rescaled GLD weight.

| Benchmark | Value |
|---|---:|
| Total raw observations | 20,308 |
| Raw weighted population | 9,744,744 |
| WDI population | 10,644,851 |
| Difference from WDI | -900,107 |
| Percent difference from WDI | -8.5% |
| Status | 🟢 |

| Population group | Unweighted observations | Raw weighted population | Share of raw weighted population | Status | Notes |
|---|---:|---:|---:|---:|---|
| Total sample | 20,308 | 9,744,744 | 100.0% | 🟢 |  |
| Age 0-14 | 5,847 | 2,788,910 | 28.6% | 🟢 |  |
| Age 15+ | 14,461 | 6,955,834 | 71.4% | 🟢 |  |
| Urban | 10,053 | 5,417,736 | 55.6% | 🟢 |  |
| Rural | 10,255 | 4,327,009 | 44.4% | 🟢 |  |
| Male | 9,670 | 4,618,183 | 47.4% | 🟢 |  |
| Female | 10,638 | 5,126,562 | 52.6% | 🟢 |  |
| Geography: Distrito Central | 3,227 | 1,132,551 | 11.6% | 🟢 | Survey domain, not admin1. |
| Geography: San Pedro Sula | 2,053 | 663,018 | 6.8% | 🟢 | Survey domain, not admin1. |
| Geography: Ciudades Medianas | 1,713 | 1,458,400 | 15.0% | 🟢 | Survey domain, not admin1. |
| Geography: Ciudades Pequeñas | 3,060 | 2,163,767 | 22.2% | 🟢 | Survey domain, not admin1. |
| Geography: Rural | 10,255 | 4,327,009 | 44.4% | 🟢 | Survey domain and rural area. |

Record-level missingness was also checked across raw survey variables after excluding core identifiers and administrative fields. High missingness above 50 percent is expected in this person file because many variables are valid skip-pattern variables from labor, education, migration, remittances, housing, and income modules. The diagnostic does not show records with more than 90 percent missing variables, and no records have missing raw weights.

| Group | Observations | >50% missing | >75% missing | >90% missing | Missing weights |
|---|---:|---:|---:|---:|---:|
| Total raw sample | 20,308 | 100.0% | 15.4% | 0.0% | 0.0% |
| Age 0-14 | 5,847 | 100.0% | 36.5% | 0.0% | 0.0% |
| Age 15+ | 14,461 | 99.9% | 6.8% | 0.0% | 0.0% |
| Male | 9,670 | 99.9% | 13.3% | 0.0% | 0.0% |
| Female | 10,638 | 100.0% | 17.3% | 0.0% | 0.0% |
| Urban | 10,053 | 100.0% | 12.1% | 0.0% | 0.0% |
| Rural | 10,255 | 99.9% | 18.6% | 0.0% | 0.0% |

No raw variable directly identifying survey completion status was identified in the raw data. A search for completion or interview-result terms produced no valid completion-status variable; `OC610` and `OC6101` are income-tax payer variables and are not survey completion indicators.

# Migration

## Migration definition

The internal migration construction should use `CD03`, asked in the demographic and internal-migration module for persons age 5 and above after the filter in the questionnaire. The question is `CD03 ¿Cuánto tiempo tiene de vivir en este lugar?` (How long have you lived in this place?). Code `CD03=1 Siempre ha vivido aquí` as nonmigrant, and code `CD03=2` with `CD03_2_TIEMPO` as migrant with years since moving. The questionnaire records `Menos de 1 año=00`, so `CD03_2_TIEMPO=0` should be valid and should mean less than one year. `migrated_mod_age` should be 5. `migrated_ref_time` should be documented as lifetime or duration-since-arrival in current place, not as a fixed one-year or five-year migration window.

| Raw variable | Raw code/value | Raw meaning | GLD migration treatment | Cases |
|---|---|---|---|---:|
| `CD03` | `1` | `Siempre ha vivido aqui` (always lived here) | `migrated_binary=0`; `migrated_years=0` or missing following project convention for nonmigrants | 14,879 |
| `CD03` | `2` | `Menos de 1 año =0 o mas de 1 año` (less than one year equals 0, or more than one year) | `migrated_binary=1`; set `migrated_years=CD03_2_TIEMPO` | 4,192 |
| `CD03` | missing | Not asked or not observed | Leave `migrated_binary` and dependent migration variables missing | 1,237 |
| `CD03_2_TIEMPO` | `0` | Less than one year in current place | Valid `migrated_years=0` among migrants | 225 |
| `CD03_2_TIEMPO` | `1`-`90` | Years in current place | Use as reported for `migrated_years` among `CD03=2` | 3,960 |
| `CD03_2_TIEMPO` | `99` | Unlabeled special value in data | Treat as missing unless confirmed in source | 8 |

`CD01` and `CD02_*` also identify place of birth. They are useful for a lifetime birthplace check, but they are not the preferred source for the GLD current-residence migration variables because `CD03` and `CD04_*` directly ask how long the person has lived in the current place and where they lived before.

## Migration reason

The reason variable is `CD05`, asked for movers with previous residence information. It records the reason the person came to the current place. The mapping below preserves the Spanish source labels and gives the GLD reason category.

| Raw reason variable | Raw code | Raw reason label | GLD `migrated_reason` mapping |
|---|---:|---|---|
| `CD05` | 1 | `Busqueda de trabajo` (job search) | `3 Employment` |
| `CD05` | 2 | `Traslado por trabajo` (work transfer) | `3 Employment` |
| `CD05` | 3 | `Estudios` (studies) | `2 Educational reasons` |
| `CD05` | 4 | `Problemas de salud` (health problems) | `5 Other reasons` |
| `CD05` | 5 | `Motivos familiares` (family reasons) | `1 Family reasons` |
| `CD05` | 6 | `Matrimonio` (marriage) | `1 Family reasons` |
| `CD05` | 7 | `Desastres naturales` (natural disasters) | `4 Forced` |
| `CD05` | 8 | `Inseguridad ciudadana` (citizen insecurity) | `4 Forced` |
| `CD05` | 9 | `Su familia lo trajo` (family brought them) | `1 Family reasons` |
| `CD05` | 10 | `Finalizó sus estudios` (finished studies) | `2 Educational reasons` |
| `CD05` | 11 | `Violencia` (violence) | `4 Forced` |
| `CD05` | 12 | `Otra` (other) | `5 Other reasons` |

## Migration from where

`CD04_DEPT`, `CD04_MUNI`, `CD04_ALDEA`, and `CD04_PAIS` identify previous residence. `CD04_DEPT` uses Honduran department codes plus `50 Otro pais` and `99 Ns/Nr`. `CD04_PAIS` identifies the country for foreign previous residence. There is no raw previous urban-rural variable. Because current department and municipality are not retained, the report-to-code agent cannot compare previous and current residence to code same admin1 versus other admin1. For domestic movers, code `migrated_from_code` from `CD04_DEPT` using zero-padded department strings, but leave the same-versus-other domestic `migrated_from_cat` distinction unresolved. For foreign previous residence, code `migrated_from_cat=5`, use `CD04_PAIS` for country when available, and leave domestic `migrated_from_code` blank.

| Raw origin variable | Raw code/value | Raw label | GLD treatment |
|---|---|---|---|
| `CD04_DEPT` | `1`-`18` | Honduran department codes | Use to construct `migrated_from_code` as `01 - Atlantida` through `18 - Yoro`. Do not code same or other admin1 without current department. |
| `CD04_DEPT` | `50` | `Otro pais` (other country) | Code foreign origin category. Use `CD04_PAIS` for country when nonmissing. |
| `CD04_DEPT` | `99` | `Ns/Nr` (do not know or no response) | Leave origin category and code missing. |
| `CD04_MUNI` | numeric municipality codes | Previous municipality | Retained, but current municipality is absent. Do not code same or other municipality. |
| `CD04_PAIS` | country code | Previous country | Use for `migrated_from_country` when `CD04_DEPT=50` or a foreign previous residence is otherwise indicated. |

## Migration validation checks

| Check | Expected result |
|---|---|
| `migrated_binary` distribution matches `CD03` logic | 14,879 nonmigrants, 4,192 migrants, and 1,237 missing before age or universe restrictions. |
| `migrated_years` is nonmissing only for migrants | `CD03_2_TIEMPO` should be used only when `CD03=2`; value `0` is valid for less than one year. |
| Nonmigrants do not have origin, reason, or origin urban-rural values | `CD04_*` and `CD05` should be missing for `CD03=1`. Any exceptions should be listed before coding. |
| Origin categories cover all migrants with valid origin information | Domestic department codes, foreign origin, and `99` unknown should be explicitly handled. |
| Foreign-origin cases do not receive a domestic `migrated_from_code` | `CD04_DEPT=50` should leave domestic origin code blank and use `CD04_PAIS` when available. |
| `migrated_from_code` strings align with subnational coding when applicable | If a current department source is later added, use the same zero-padded department-name strings for previous and current admin1. |
| Missing raw migration status remains visible | Missing `CD03` should remain missing, not be silently coded as nonmigrant. |

# Labor status

## Minimum labor age

The labor screening questions begin for household members age 5 and above. This is consistent with the raw data: `CA501` is nonmissing for 18,641 records, the same as the number of persons age 5 and above except for one age-eligible record with missing `CA501`. One below-age record has a nonmissing `CA501`; this should be checked and then excluded by the age rule.

The retained raw activity-status variable `CONDACT` is observed only for persons age 15 and above. It is missing for all 5,847 persons age 0-14 and nonmissing for all 14,461 persons age 15 and above. For GLD `lstatus`, use age 15 as the activity-status universe for this report. The age 5-14 labor-screening responses should remain documented as questionnaire evidence but should not be used to assign GLD labor force status unless a reviewer explicitly decides to code child labor measures outside the standard `lstatus` universe.

## Employment

The questionnaire route into employment starts with `CA501` on work or economic activity during at least one hour last week, asks payment in `CA502`, screens additional one-hour economic activities in `CA503`, checks temporary absence in `CA504`-`CA507`, and checks unpaid family work and market orientation in `CA508`-`CA509`. Because the retained derived activity-status variable `CONDACT` does not exactly match the reconstructed questionnaire buckets, the code-ready employment rule should use the reconstructed buckets and keep `CONDACT` as a comparison variable.

| Employment block | Questionnaire logic | Cases |
|---|---|---:|
| Worked or performed economic activity | Age 15+ and `CA501=1`. | 7,341 |
| Additional one-hour economic activity after initial no-work response | Age 15+, not already employed above, and `CA503` in `1`-`9`. Code `CA503=98` as no additional activity. | 138 |
| Temporary absence from paid job or own business | Age 15+, not already employed above, and `CA504=1`. | 153 |
| Market-oriented unpaid family work | Age 15+, not already employed above, and `CA508=1` with `CA508A=1`. | 96 |
| Total employed from employment blocks | Sum of mutually exclusive employment blocks above. | 7,728 |

Additional own-consumption check:

| Own-use production check | Cases |
|---|---:|
| Family activity mainly for own consumption in `CA508A=2`, not counted as employment by default among persons age 15+ | 115 |

## Unemployment

The questionnaire unemployment route is conceptually consistent with the ILO rule: a person is unemployed if not employed, either looked for work or tried to start a business in the last four weeks, or is a near future starter, and is available to work. `CA512` asks whether the person looked for work or tried to establish a business or farm during the last four weeks. `CA511` asks whether the person was available to work if work or clients had been obtained in the previous week, with categories for immediate availability and availability within 15 days. `CA513` includes future-starter reasons among those who did not search.

| Unemployment component | Cases |
|---|---:|
| Looking for work / tried to start business in last four weeks, `CA512=1` | 582 |
| Future starters, `CA513=1` or `CA513=2` | 5 |
| Looking for work or future starter | 587 |
| Available to work within the survey availability period, `CA511=1` or `CA511=2` | 1,255 |
| Looking for work or future starter and available to work, after excluding reconstructed employed persons | 496 |
| Retained raw unemployed status, `CONDACT=2` | 540 |

Summary labor-status comparison:

| Summary labor status | Constructed employed | Constructed unemployed | Constructed residual/not LF | Constructed missing/outside age | Total |
|---|---:|---:|---:|---:|---:|
| `CONDACT=1 Ocupados` | 7,498 | 0 | 2 | 0 | 7,500 |
| `CONDACT=2 Desocupados` | 36 | 496 | 8 | 0 | 540 |
| `CONDACT=3 Inactivos` | 194 | 0 | 6,227 | 0 | 6,421 |
| `CONDACT` missing | 0 | 0 | 0 | 5,847 | 5,847 |

Mismatch review:

| Mismatch group | Raw questionnaire pattern | Cases | Interpretation | Coding implication |
|---|---|---:|---|---|
| Summary employed, reconstructed residual/not LF | One case has `CA503=98`, `CA504=2`, `CA508=2`, `CA511=4`, `CA512=2`, `CA513=10`; one case has missing labor-route variables and zero-coded search/availability fields. | 2 | The retained summary status has two employed cases that are not supported by the retained route variables. | Use reconstructed buckets and leave these cases outside employment unless a source document explains the summary status. |
| Summary unemployed, reconstructed employed | Mainly `CA501=1`, `CA512=1`, and `CA511=1`, plus temporary-absence and own-use-pattern cases. | 36 | These records meet retained employment-route conditions before unemployment is evaluated. | Code employed because employment is assigned before unemployment. |
| Summary unemployed, reconstructed residual/not LF | Mostly no employment route, no search, and future-starter or other nonsearch reasons that do not satisfy the search/future-starter plus availability rule. | 8 | The retained route variables do not support unemployment for these cases. | Code residual/not in labor force unless a source document explains the summary status. |
| Summary inactive, reconstructed employed | Mostly `CA501=1` or `CA504=1`, plus market-oriented unpaid family work cases. | 194 | These records meet retained employment-route conditions even though `CONDACT` marks them inactive. | Code employed because retained route variables support employment. |

The final code-ready GLD `lstatus` rule should be: set `lstatus=1` for age 15+ if any reconstructed employment block is true; set `lstatus=2` for age 15+ if not employed, `CA512=1` or `CA513` in `1`-`2`, and `CA511` in `1`-`2`; set `lstatus=3` for age 15+ if neither employed nor unemployed; and set `lstatus` missing for age below 15 or when the retained route variables needed for the rule are missing. Keep `CONDACT` as a comparison variable only because it does not exactly match the reconstructed buckets.

# Employment status and sector

## Secondary activity information

The raw file has a secondary-job trigger and a repeated secondary occupation-detail module. `CA519` asks how many occupations the person performed or was absent from during the previous week. Values greater than 1 identify a secondary job. The secondary module includes hours, firm size, employment status, sector, and earnings variables with a `1` suffix. It does not include secondary detailed occupation or industry codes equivalent to `O01_CODIGO` or `O02_CODIGO`.

| Secondary activity item | Raw variable(s) | Universe / trigger | Observed cases | Coding implication |
|---|---|---|---:|---|
| Secondary-job trigger | `CA519` | Employed persons with number of occupations last week or from which absent last week | 691 persons have `CA519>1`; 513 have secondary status detail in `OC6091` | Code secondary job indicator from `CA519>1`; check why 178 triggered cases lack `OC6091`. |
| `empstat_2` | `OC6091` | Secondary occupation module | 513 | Code `empstat_2` with the same mapping as `OC609`. |
| `ocusec_2` | `OC6091` | Secondary occupation module | 513 | Code `ocusec_2` with the same public/private mapping as `OC609`. |
| Secondary industry and occupation | none identified | Secondary occupation module | 0 | Leave `industry_orig_2`, `industrycat_isic_2`, `industrycat10_2`, `occup_orig_2`, `occup_isco_2`, `occup_skill_2`, and `occup_2` missing. |
| Secondary hours | `OC_605_LUNES1`-`OC_605_DOMINGO1` | Secondary occupation module | 513 | Code `whours_2` as the sum of the seven daily usual-hours variables. |
| Secondary firm size | `OC6081` `OC_608_CUANTAS1` | Secondary occupation module | 513 | Code secondary firm-size lower and upper bounds using the same bracket rule as main job. |
| Secondary earnings | `YTRAOS` `YSMOS` `YSEOS` `YCMOS` `YCEOS` plus `OC6151`-`OC6391` | Secondary occupation module and retained income totals | 436 with `YTRAOS` nonmissing | Code `wage_no_compen_2` from monthly secondary labor income. |

## Employment status

Use `OC609` for main-job `empstat` and `OC6091` for secondary-job `empstat_2`. The questionnaire asks `OC.609 En esta ocupacion, ¿[NOMBRE] trabaja como:` (In this occupation, does [name] work as...). The universe is employed persons in the occupation module, with the secondary variable applying only to the secondary occupation module.

| Raw empstat variable | Raw variable code | Raw variable label | GLD `empstat` / `empstat_2` mapping |
|---|---|---|---|
| `OC609` / `OC6091` | 1 | `Empleado u obrero en el sector público` (public-sector employee or worker) | `1 Paid employee` |
| `OC609` / `OC6091` | 2 | `Empleado u obrero en el sectorprivado` (private-sector employee or worker) | `1 Paid employee` |
| `OC609` / `OC6091` | 3 | `Empleado doméstico` (domestic employee) | `1 Paid employee` |
| `OC609` / `OC6091` | 4 | `Pasante / aprendiz / practicante remunerado en el sector público` (paid intern, apprentice, or trainee in public sector) | `1 Paid employee` |
| `OC609` / `OC6091` | 5 | `Pasante / aprendiz / practicante remunerado en el sector privado` (paid intern, apprentice, or trainee in private sector) | `1 Paid employee` |
| `OC609` / `OC6091` | 6 | `Empleador, patrón o socio activo` (employer, owner, or active partner) | `3 Employer` |
| `OC609` / `OC6091` | 7 | `Trabajador independiente o por cuenta propia` (independent or own-account worker) | `4 Self-employed` |
| `OC609` / `OC6091` | 8 | `Trabajador familiar auxiliar` (contributing family worker) | `2 Non-paid employee` |
| `OC609` / `OC6091` | 9 | `Contratista dependiente en el sector público` (dependent contractor in public sector) | `1 Paid employee` |
| `OC609` / `OC6091` | 10 | `Contratista dependiente en el sector privado` (dependent contractor in private sector) | `1 Paid employee` |
| `OC609` / `OC6091` | 11 | `Contratista dependiente en el sector de los hogares` (dependent contractor in household sector) | `1 Paid employee` |

## Sector of activity

Use the sector wording embedded in `OC609` and `OC6091` for `ocusec` and `ocusec_2`. The raw categories distinguish public sector from private sector, domestic employment, and household-sector dependent contracting. They do not distinguish state-owned enterprises from central government, and no NGO or international-organization category was identified.

| Raw ocusec variable | Raw variable code | Raw variable label | GLD `ocusec` / `ocusec_2` mapping |
|---|---|---|---|
| `OC609` / `OC6091` | 1 | `Empleado u obrero en el sector público` (public-sector employee or worker) | `1 Public Sector, Central Government, Army` |
| `OC609` / `OC6091` | 2 | `Empleado u obrero en el sectorprivado` (private-sector employee or worker) | `2 Private, NGO` |
| `OC609` / `OC6091` | 3 | `Empleado doméstico` (domestic employee) | `2 Private, NGO` |
| `OC609` / `OC6091` | 4 | `Pasante / aprendiz / practicante remunerado en el sector público` (paid intern, apprentice, or trainee in public sector) | `1 Public Sector, Central Government, Army` |
| `OC609` / `OC6091` | 5 | `Pasante / aprendiz / practicante remunerado en el sector privado` (paid intern, apprentice, or trainee in private sector) | `2 Private, NGO` |
| `OC609` / `OC6091` | 6 | `Empleador, patrón o socio activo` (employer, owner, or active partner) | `2 Private, NGO` |
| `OC609` / `OC6091` | 7 | `Trabajador independiente o por cuenta propia` (independent or own-account worker) | `2 Private, NGO` |
| `OC609` / `OC6091` | 8 | `Trabajador familiar auxiliar` (contributing family worker) | `2 Private, NGO` |
| `OC609` / `OC6091` | 9 | `Contratista dependiente en el sector público` (dependent contractor in public sector) | `1 Public Sector, Central Government, Army` |
| `OC609` / `OC6091` | 10 | `Contratista dependiente en el sector privado` (dependent contractor in private sector) | `2 Private, NGO` |
| `OC609` / `OC6091` | 11 | `Contratista dependiente en el sector de los hogares` (dependent contractor in household sector) | `2 Private, NGO` |

# Wages

## Wage universe and concept

The questionnaire asks labor-income questions for both main and secondary occupations. For wage employees it asks pay period (`OC616`), amount paid for that period (`OC617`), currency (`OC617_TIPO_DE_MONEDA`), number of pay periods worked last month (`OC618`), and several in-kind or additional payment components (`OC619_*`). For employers and own-account workers it asks business, farm, and nonfarm income and withdrawals, including `OC628`, `OC630`, `OC631`-`OC639`. The raw file also retains monthly labor-income totals and components. `YTRAOP` equals `YSMOP + YSEOP + YCMOP + YCEOP` for all nonmissing cases, and `YTRAOS` equals `YSMOS + YSEOS + YCMOS + YCEOS` for all nonmissing cases. This supports coding monthly `wage_no_compen` for employed people with observed labor income and `wage_no_compen_2` for secondary jobs with observed secondary labor income.

## Monetary unit and transformations

| Component | Raw variable | Currency | Raw scale/unit in source | Transformation for `wage_no_compen` / `wage_no_compen_2` | Evidence |
|---|---|---|---|---|---|
| Main-job salary cash | `YSMOP` | Lempiras | Monthly local-currency amount | Use as reported, included in `YTRAOP` | Variable label: `Ingreso Salario Monetario Ocupación Principal`; questionnaire uses lempira wage amounts, with `OC617_TIPO_DE_MONEDA` for reported pay-period amount. |
| Main-job salary in kind | `YSEOP` | Lempiras | Monthly local-currency value | Use as reported, included in `YTRAOP` | Variable label: `Ingreso Salario en Especies Ocupación Principal`; questionnaire `OC619_*` asks in-kind and additional payment values for the previous month. |
| Main-job self-employment cash | `YCMOP` | Lempiras | Monthly local-currency amount | Use as reported, included in `YTRAOP` | Variable label: `Ingreso Cuenta Propia Salario Monterario Ocupación Principal`; questionnaire business-income items ask average monthly income or withdrawals. |
| Main-job self-employment in kind | `YCEOP` | Lempiras | Monthly local-currency value | Use as reported, included in `YTRAOP` | Variable label: `Ingreso Cuenta Propia Salario Especies Ocupación Principal`. |
| Main-job total labor income | `YTRAOP` | Lempiras | Monthly local-currency amount | Use as reported for `wage_no_compen`; no multiplier | Equals the four main-job cash and in-kind labor-income components in the raw data. |
| Secondary-job total labor income | `YTRAOS` | Lempiras | Monthly local-currency amount | Use as reported for `wage_no_compen_2`; no multiplier | Equals `YSMOS + YSEOS + YCMOS + YCEOS` in the raw data. |
| Foreign-currency pay-period reports | `OC617_TIPO_DE_MONEDA` `OC617` `OC6171` | Lempiras, dollars, euros | Pay-period amount, not monthly total | Do not use directly when `YTRAOP` or `YTRAOS` is available; use only for validation of currency conversion | The raw monthly totals are already in lempiras. |

## Exact and bracketed earnings

| Raw source | Meaning | Observed cases | Coding implication |
|---|---|---:|---|
| `YTRAOP` | Main-job monthly total labor income from cash and in-kind salary and self-employment components | 6,698 | Preferred source for `wage_no_compen` among employed persons. |
| `YTRAOS` | Secondary-job monthly total labor income from cash and in-kind salary and self-employment components | 436 | Preferred source for `wage_no_compen_2` among secondary-job holders. |
| `YSMOP` | Main-job monetary salary income | 4,418 | Component of `YTRAOP`; use for validation. |
| `YSEOP` | Main-job in-kind salary income | 4,151 | Component of `YTRAOP`; use for validation. |
| `YCMOP` | Main-job monetary self-employment income | 2,352 | Component of `YTRAOP`; use for validation. |
| `YCEOP` | Main-job in-kind self-employment income | 2,591 | Component of `YTRAOP`; use for validation. |
| `OC616` `OC617` `OC618` | Pay period, pay amount, and number of periods worked last month for wage employees | 4,636 with pay period; 4,418 with pay amount | Use for validation if rebuilding salary components is needed. |
| `OC6161` `OC6171` `OC6181` | Secondary pay period, pay amount, and number of periods worked last month | 103 with pay period; 102 with pay amount | Use for validation if rebuilding secondary salary components is needed. |
| Bracket earnings | none identified | 0 | No bracket imputation is needed. |

| Raw bracket variable | Raw code | Raw label | Point value or imputation use |
|---|---:|---|---|
| Not identified |  |  | No wage bracket variable was identified. |

## Proposed wage construction

The proposed construction is:

| Step | Rule |
|---|---|
| Monetary unit and scale | Use the raw monthly lempira totals `YTRAOP` and `YTRAOS` as reported. No multiplier, deflator, or currency conversion is needed for these retained totals. |
| Exact values | Set `wage_no_compen=YTRAOP` when `lstatus=1` and `YTRAOP` is nonmissing. Set `wage_no_compen_2=YTRAOS` for secondary-job holders when `YTRAOS` is nonmissing. |
| Bracket-only values | Not applicable. No bracket wage variable was identified. |
| Donor cells / midpoint | Not applicable. |
| Business/self-employment income | Include self-employment monetary and in-kind components because they are included in `YTRAOP` and `YTRAOS` and have monthly concepts. |
| In-kind income | Include in-kind salary and self-employment components because `YSEOP`, `YCEOP`, `YSEOS`, and `YCEOS` are in monthly lempira values and are included in the retained totals. |
| Universe restriction | Restrict main-job labor income to employed persons. Set `wage_no_compen` missing when `lstatus!=1`. For secondary earnings, require a secondary job indicator such as `CA519>1` or nonmissing secondary module variables. |
| `unitwage` | Code monthly unit for nonmissing `wage_no_compen`; leave missing when `wage_no_compen` is missing. |
| Secondary-job earnings | Use `YTRAOS` as monthly secondary labor income. Validate that it equals the sum of `YSMOS`, `YSEOS`, `YCMOS`, and `YCEOS`. |
| `unitwage_2` | Code monthly unit for nonmissing `wage_no_compen_2`; leave missing when `wage_no_compen_2` is missing. |

## Wage validation checks

| Check | Expected result |
|---|---|
| Nonmissing `wage_no_compen` among employed | No more than 6,698 main-job monthly labor-income cases before GLD universe restrictions. |
| Nonmissing `wage_no_compen` by employment status | Salaried, self-employed, employer, and contractor categories should be represented according to `OC609`; unpaid family workers should mostly remain missing unless labor income is explicitly observed. |
| Nonmissing `wage_no_compen` outside approved wage/income universe | No values outside `lstatus=1`. |
| Nonmissing `unitwage` when `wage_no_compen` is missing | None. |
| Nonmissing `wage_no_compen_2` among secondary-job holders | No more than 436 secondary monthly labor-income cases. |
| Nonmissing `unitwage_2` when `wage_no_compen_2` is missing | None. |
| Wage distribution looks like monetary amounts | `YTRAOP` ranges from 30 to 96,000 lempiras and has no zero values among nonmissing cases; `YTRAOS` ranges from 0 to 37,000. |
| Scale validation | `YTRAOP` equals `YSMOP + YSEOP + YCMOP + YCEOP`; `YTRAOS` equals `YSMOS + YSEOS + YCMOS + YCEOS`. |
| Currency validation | Foreign currency appears in `OC617_TIPO_DE_MONEDA` for 18 main-job pay-period reports, but retained monthly totals are in lempiras. |
| Component frequency validation | All included retained total and component variables are monthly concepts. |

# Industry and occupation classifications

## Industry

The main detailed industry variable is `O02_CODIGO`, labeled `Código de Rama`. The retained broad industry variable is `RAMAOP`, labeled `Rama Ocupación Principal`. The questionnaire asks `OC.604 ¿Qué produce o a qué se dedica principalmente el establecimiento, negocio o finca donde [NOMBRE] trabaja?` (What does the establishment, business, or farm where [name] works mainly produce or do?). The source materials reviewed do not explicitly name the ISIC version. The broad labels in `RAMAOP` follow ISIC Rev. 4 section wording, and helper-file matching supports `isic_4`.

| Classification area | Evidence source | What it says | Interpretation |
|---|---|---|---|
| Industry | Raw variable label | `O02_CODIGO` is `Código de Rama` (industry branch code). | Detailed raw industry code is retained. |
| Industry | Questionnaire | `OC.604` asks what the establishment, business, or farm produces or does. | The questionnaire captures industry text for coding, but does not name a classification version in the visible sheet. |
| Industry | Raw broad labels | `RAMAOP` uses categories such as agriculture, mining, manufacturing, construction, commerce, education, health, and household activities. | Broad labels align with ISIC Rev. 4 sections. |
| Industry | Helper-file check | A length-aware normalization of `O02_CODIGO` matches 259 of 261 candidate codes in `isic_4`. First-two-digits plus `00` matches all but code `8990`. | `isic_version` should be `isic_4`; detailed retention is partial and should use the fallback rule below. |

| Raw variable | Label / meaning | Nonmissing cases | Distinct codes | Observed code lengths | Notes |
|---|---|---:|---:|---|---|
| `O02_CODIGO` | `Código de Rama` (industry code) | 7,667 | 340 | 2,025 four-digit values, 5,595 five-digit values, 47 six-digit values | Numeric storage. Some four-digit agriculture codes need a leading zero before ISIC matching. Codes beginning `999` are nonresponse or not classifiable. |
| `RAMAOP` | `Rama Ocupación Principal` (main-job industry section) | 7,818 | 23 | 1 and 2 digits | Broad section variable supports `industrycat10` after excluding `23 Busca trabajo por primera vez` and `99 Ns/Nr`. |
| Secondary industry | Not identified | 0 | 0 |  | No secondary industry code equivalent to `O02_CODIGO` was found. |

| Classification | Candidate configuration | Candidate code example | Version tested | Matched codes | Unmatched codes | Match rate | Assessment |
|---|---|---|---|---:|---:|---:|---|
| ISIC | Raw numeric code as stored | `47111` -> `47111` | `isic_4` | 9 | 328 | 2.7% | Not defensible. |
| ISIC | First four characters | `47111` -> `4711` | `isic_4` | 232 | 48 | 82.9% | Useful but misses agriculture codes that need leading zero. |
| ISIC | Length-aware normalization | `1111` -> `0111`; `47111` -> `4711`; `41001` -> `4100` | `isic_4` | 259 | 2 | 99.2% | Best detailed candidate. |
| ISIC | First two digits plus `00` after restoring leading zeros | `0111` -> `0100`; `47111` -> `4700` | `isic_4` | 74 | 1 | 98.7% | Conservative fallback for nonmatching detailed codes. |

Unmatched code under the conservative first-two-digits plus `00` fallback:

| Unmatched raw code | Candidate formatted code | Cases | Label / raw description |
|---|---|---:|---|
| `8990` | `8900` | 2 | No source label beyond the raw code was identified. Leave missing after fallback unless a codebook confirms its meaning. |

The recommended industry rule is: set `industry_orig` to the original `O02_CODIGO` string for employed persons with valid codes, excluding `99999` and `999999`. Set `isic_version="isic_4"`. For `industrycat_isic`, normalize the raw code by restoring the leading zero for four-digit agriculture codes and taking the first four digits from five- or six-digit national extensions. Keep the normalized four-digit code when it matches ISIC Rev. 4. If a detailed normalized code does not match, use the first two digits plus `00` after leading-zero restoration. Leave unresolved code `8990` missing unless a source codebook later confirms it. For `industrycat10`, use `RAMAOP` categories 1 through 21 as the broad ISIC section evidence; set `23 Busca trabajo por primera vez`, `22 Rama sin especificar`, and `99 Ns/Nr` missing for employed main-job industry. Do not manually map `industrycat5` or `industrycat4`; treat them as downstream GLD derivations.

## Occupation

The main detailed occupation variable is `O01_CODIGO`, labeled `Código de Ocupación`. The retained broad occupation variable is `OCUPAOP`, labeled `Ocupación Principal`. The questionnaire asks `OC.601 ¿Cuál es su ocupación principal (secundaria)? (Escriba textualmente)` and `OC.602` asks for tasks performed last week. The source materials reviewed do not explicitly name the ISCO version in the visible questionnaire or data dictionary. Helper-file matching and the broad `OCUPAOP` labels support ISCO-08.

| Classification area | Evidence source | What it says | Interpretation |
|---|---|---|---|
| Occupation | Raw variable label | `O01_CODIGO` is `Código de Ocupación` (occupation code). | Detailed raw occupation code is retained. |
| Occupation | Questionnaire | `OC.601` records the principal or secondary occupation text and `OC.602` records tasks. | The questionnaire captures occupation text for coding, but does not name a classification version in the visible sheet. |
| Occupation | Raw broad labels | `OCUPAOP` labels match ISCO-08 major groups: managers, professionals, technicians, clerical support, services and sales, skilled agriculture, craft, machine operators, elementary, and armed forces. | Broad labels align with ISCO-08. |
| Occupation | Helper-file check | First-four-digit matching gives 301 matched and 22 unmatched candidate codes under `isco_2008`; first-three-digits plus trailing `0` gives 117 matched and 3 unmatched candidate codes. | `isco_version` should be `isco_2008`; `occup_isco` should use the grouped three-digit-plus-zero configuration unless a fuller national codebook supports four-digit retention. |

| Raw variable | Label / meaning | Nonmissing cases | Distinct codes | Observed code lengths | Notes |
|---|---|---:|---:|---|---|
| `O01_CODIGO` | `Código de Ocupación` (occupation code) | 7,674 | 790 | 19 five-digit values and 7,655 six-digit values | Numeric national extension. Codes beginning `999` are not classifiable or nonresponse. |
| `OCUPAOP` | `Ocupación Principal` (main occupation group) | 7,818 | 12 | 1 and 2 digits | Broad occupation group supports `occup` and `occup_skill`. |
| Secondary occupation | Not identified | 0 | 0 |  | No secondary detailed occupation code equivalent to `O01_CODIGO` was found. |

| Classification | Candidate configuration | Candidate code example | Version tested | Matched codes | Unmatched codes | Match rate | Assessment |
|---|---|---|---|---:|---:|---:|---|
| ISCO | Raw numeric code as stored | `523002` -> `523002` | `isco_2008` | 0 | 789 | 0.0% | Not defensible. |
| ISCO | First four characters | `523002` -> `5230` | `isco_2008` | 301 | 22 | 93.2% | Good but leaves several national groups unmatched. |
| ISCO | First three characters plus trailing `0` | `523002` -> `5230`; `11015` -> `1100` | `isco_2008` | 117 | 3 | 97.5% | Best grouped candidate. |
| ISCO | First two digits plus `00` | `523002` -> `5200` | `isco_2008` | 39 | 1 | 97.5% | More conservative fallback with less detail. |

Unmatched code under the first-three-digits plus trailing `0` configuration:

| Unmatched raw code | Candidate formatted code | Cases | Label / raw description |
|---|---|---:|---|
| `989901` | `9890` | 27 | No source label beyond the raw code was identified. Leave missing unless a national codebook confirms the group. |

The recommended occupation rule is: set `occup_orig` to the original `O01_CODIGO` string for employed persons with valid codes, excluding `999999`. Set `isco_version="isco_2008"`. For `occup_isco`, use the first three digits of the raw detailed code plus a trailing zero for all valid nonmissing main-job codes, and leave `989901` missing unless a national occupation codebook is added. For `occup`, use `OCUPAOP` categories 1 through 10 as ISCO major groups. Set `23 Busca trabajo por primera vez`, `99 NS/NR`, and missing values to missing outside the employed occupation universe. `occup_skill` should be derived from the coded ISCO-08 major group using the standard GLD occupation-skill derivation; no separate raw skill variable was identified.

# Education

## Education system

The questionnaire itself gives the education ladder needed for the HND 2023 mapping. `ED05` asks `¿Cuál es el nivel educativo más alto que alcanzó?` (What is the highest educational level reached?) and lists `Ninguno`, `Programa de alfabetización`, `Pre-básica`, `Básica (1-9)`, `Media/Diversificado (1-4)`, `Técnico superior (1-3)`, `Superior no universitaria (1-4)`, `Superior universitaria (1-8)`, `Especialidad`, `Maestria`, and `Doctorado`. This means the source treats `Básica` as a nine-grade block, with grade 6 needed to identify primary completion and grades 7-9 treated as lower-secondary or secondary-incomplete evidence for GLD. `Media/Diversificado` is the upper-secondary block. Technical superior and superior non-university are above secondary but not university, while university and postgraduate categories map to university.

## Education age

The questionnaire asks education questions for household members age 3 and above. This is consistent with the raw data: `NIVEL` is nonmissing for all 19,392 persons age 3 and above and missing for 916 younger children. `ED05` is nonmissing for 14,283 persons, while `ED10` is nonmissing for 5,109 current students. This split means a code agent should not use `ED05` alone. The raw file also retains `NIVEL` and `ANOSEST`; `NIVEL` covers all age-eligible persons and `ANOSEST` gives years of schooling for 16,446 records age 5 and above.

## Education information in the Honduras 2023 dataset

The education construction should combine non-attendee attainment and current-attendance information. For persons with `ED05` and `ED08`, use the highest level reached and last grade or year approved. For current students with `ED10` and `ED13`, use the current level and current grade to infer the highest completed grade conservatively. The retained derived variables `NIVEL` and `ANOSEST` are useful because they combine attendee and non-attendee information: `NIVEL` has `1 Sin nivel`, `2 Primaria`, `3 Secundaria`, `4 Superior`, and `9 Ns/Nr`; `ANOSEST` gives years of study. The code-ready rule below prioritizes the raw questionnaire ladder and uses `ANOSEST` to split primary incomplete, primary complete, and secondary incomplete when the broad level is `Básica` or `Primaria`.

| Raw educat variable | Raw variable code | Raw educ var label | `educat7` mapping |
|---|---|---|---|
| `ED05` | 1 | `Ninguno` (none) | `1 No education` |
| `ED05` | 2 | `Programa de alfabetización` (literacy program) | `1 No education` unless project convention treats literacy programs as primary incomplete; document if changed. |
| `ED05` | 3 | `Pre-básica (1-3)` (pre-basic) | `1 No education` |
| `ED05` plus `ED08` or `ANOSEST` | 4 with grades or years 1-5 | `Básica (1-9)` with grade below 6 | `2 Primary incomplete` |
| `ED05` plus `ED08` or `ANOSEST` | 4 with grade or year 6 | `Básica (1-9)` with grade 6 | `3 Primary complete` |
| `ED05` plus `ED08` or `ANOSEST` | 4 with grades or years 7-9 | `Básica (1-9)` with grades 7-9 | `4 Secondary incomplete` |
| `ED05` plus `ED08` or `ED07` | 5 with incomplete media/diversificado | `Media/Diversificado (1-4)` not finalized | `4 Secondary incomplete` |
| `ED05` plus `ED07` | 5 and `ED07=1` | `Media/Diversificado (1-4)` finalized | `5 Secondary complete` |
| `ED05` | 6 | `Técnico superior` (higher technical) | `6 Higher than secondary but not university` |
| `ED05` | 7 | `Superior no universitaria` (non-university higher education) | `6 Higher than secondary but not university` |
| `ED05` | 8 | `Superior universitaria` (university higher education) | `7 University incomplete or complete` |
| `ED05` | 9 | `Especialidad` (specialization) | `7 University incomplete or complete` |
| `ED05` | 10 | `Maestria` (master's degree) | `7 University incomplete or complete` |
| `ED05` | 11 | `Doctorado` (doctorate) | `7 University incomplete or complete` |
| `ED05` | 99 | `No sabe / No responde` (does not know / no response) | Missing / unresolved |
| `ED10` plus `ED13` | 3 with current grade 1-3 | `Pre-básica` current attendance | Use conservative completed-attainment logic. If no prior completed formal grade is known, map to `1 No education`. |
| `ED10` plus `ED13` | 4 with current grade 1 | Current `Básica` grade 1 | `1 No education` or `2 Primary incomplete` only if project convention counts current attendance as attainment; preferred completed-attainment rule is `1 No education`. |
| `ED10` plus `ED13` | 4 with current grades 2-6 | Current `Básica`; completed grades 1-5 | `2 Primary incomplete` |
| `ED10` plus `ED13` | 4 with current grade 7 | Current `Básica`; completed grade 6 | `3 Primary complete` |
| `ED10` plus `ED13` | 4 with current grades 8-9 | Current `Básica`; completed grades 7-8 | `4 Secondary incomplete` |
| `ED10` plus `ED13` | 5 with current media/diversificado | Current `Media/Diversificado` | `4 Secondary incomplete` unless completion evidence exists. |
| `ED10` | 6 or 7 | Current higher technical or non-university higher education | `6 Higher than secondary but not university` |
| `ED10` | 8, 9, 10, or 11 | Current university or postgraduate level | `7 University incomplete or complete` |
| `NIVEL` plus `ANOSEST` | `NIVEL=1` | `Sin nivel` (no level) | `1 No education` |
| `NIVEL` plus `ANOSEST` | `NIVEL=2` and `ANOSEST=1`-`5` | Primary/basic years below grade 6 | `2 Primary incomplete` |
| `NIVEL` plus `ANOSEST` | `NIVEL=2` and `ANOSEST=6` | Six years of study | `3 Primary complete` |
| `NIVEL` plus `ANOSEST` | `NIVEL=2` and `ANOSEST=7`-`9` | Basic grades 7-9 | `4 Secondary incomplete` |
| `NIVEL` plus `ANOSEST` | `NIVEL=3` and `ANOSEST<12` | Secondary years below upper-secondary completion | `4 Secondary incomplete` |
| `NIVEL` plus `ANOSEST` | `NIVEL=3` and `ANOSEST>=12` | Secondary years at or above upper-secondary completion | `5 Secondary complete`, unless `ED05=6` or `7`, which should map to `6 Higher than secondary but not university`. |
| `NIVEL` | `4` | `Superior` (higher education) | `7 University incomplete or complete`, except where `ED05=6` or `7` provides non-university higher education and should map to `6`. |
| `NIVEL` | `9` | `Ns/Nr` | Missing / unresolved |

The preferred final code should build `educat7` with this priority. First, use `ED05`, `ED08`, and `ED07` for persons with nonmissing completed or highest-reached attainment. Second, use `ED10` and `ED13` for current students with missing `ED05`, applying the completed-attainment rule in the table above. Third, use `NIVEL` and `ANOSEST` as a fallback and consistency check: `NIVEL=1` maps to no education; `NIVEL=2` with `ANOSEST=1`-`5` maps to primary incomplete, `6` to primary complete, and `7`-`9` to secondary incomplete; `NIVEL=3` with `ANOSEST<12` maps to secondary incomplete and `ANOSEST>=12` to secondary complete unless `ED05` or `ED10` identifies technical or non-university higher education; `NIVEL=4` maps to university except where `ED05` or `ED10` identifies non-university higher education. Do not manually map `educat5` or `educat4`; derive them downstream from `educat7` using the standard GLD logic. `educat_isced` should remain missing unless a documented ISCED crosswalk is added.
