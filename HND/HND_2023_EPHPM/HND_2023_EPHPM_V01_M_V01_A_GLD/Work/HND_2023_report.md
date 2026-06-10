# Intake materials

| Item | Response | Notes |
|---|---|---|
| Questionnaire | Yes | The raw package includes `Doc/Questionnaires/Boleta de la Encuesta de Hogares junio 2023.xlsx` and the same questionnaire is copied into the harmonized `Doc/Questionnaires` folder. |
| Official report | Yes | The raw `Doc/Technical` folder includes `Resumen-EjecutivoJunio-2023.pdf` and `Consolidada-EPHPM-2023.pdf`, both for the June 2023 EPHPM. |
| Methodology note | Yes | `Metodologia-Junio-2023.pdf` describes the sampling frame, study domains, sample size, expansion-factor construction, field processing, and coding of occupation, activity branch, and education. |
| Variable and value labels | Yes | The raw Stata file has 364 labelled variables and labelled categories for the main demographic, migration, education, labor, employment, and income variables. The package also includes `Diccionario de datos Encuesta de Hogares junio 2023.xlsx`. |
| Prior harmonized dataset | Yes | The same country-year harmonized folder contains `Data/Harmonized/HND_2023_EPHPM_V01_M_V01_A_GLD_ALL.dta`, `Programs/HND_2023_EPHPM_V01_M_V01_A_GLD_ALL.do`, quality-check output, and prior review notes. These are used only as checks, not as evidence for raw-variable availability. |

# Variable availability status

The GLD variables that are in the HND 2023 raw data are the following:

| GLD variable/block | Description | Status | Raw variable name(s) | Notes |
|---|---|---:|---|---|
| `weight` | Expansion weight | 🟢 | `FACTOR` | Raw `FACTOR` is nonmissing for all 20,308 observations; weighted total is 9,744,744. |
| `hhid` | Household identifier | 🟢 | `ID` | `ID` identifies 5,342 households and is not unique alone. |
| `pid` | Person identifier | 🟢 | `NPER` | `NPER` is person order within household. |
| `hhid pid` | Unique observation key | 🟢 | `ID` `NPER` | `ID NPER` is unique in the raw file; duplicate count is zero. |
| `age` | Age in completed years | 🟢 | `EDAD` | Nonmissing for all observations; observed ages span 0 to 102. |
| `male` | Sex | 🟢 | `SEXO` | Labelled `1 Hombre`, `2 Mujer`; nonmissing for all observations. |
| `urban` | Urban/rural residence | 🟢 | `DOMINIO` | `DOMINIO==5` is rural; other domains are urban estimation domains. |
| `subnatid1/subnatid2/subnatid3` | Subnational geography | 🟡 | `DOMINIO`; possible: `COR_PRE` | `DOMINIO` directly identifies survey domains and should inform strata/domain coding. `COR_PRE` is a coded current-geography/PSU field; the available Work-folder map links it to department, but the raw variable alone does not provide department or municipality labels. |
| `school` | Current school attendance | 🟢 | `ED03` | Current attendance question is nonmissing for 19,392 observations; minimum observed age is 3. |
| `educat7/educat5/educat4` | Highest education level | 🟢 | `ED05` `ED08` `ED10` `ED13` | Attainment and current-study level/grade variables support a full education ladder; mapping needs the full ladder, not category-by-category guessing. |
| `lstatus` | Current labor-force status | 🟢 | `CONDACT`; `CA501`-`CA519` | Producer activity status exists, and detailed labor-flow variables are also present. |
| `nlfreason` | Reason outside labor force | 🟢 | `CA514` | Non-labor-force reasons include studying, household chores, retirement/pension/rent, age, illness, disability, doing nothing, and other. |
| `potential_lf` | Potential labor force | 🟢 | `CA510` `CA511` `CA512` | Desire, availability, and search variables are present. |
| `underemployment` | Time-related underemployment | 🟢 | `CA522` `CA523` `CA524` `CA525` | Desire for more hours, availability, additional hours, and active search for more work are present. |
| `empstat` | Main-job employment status | 🟢 | `CATEGOP` `OC609` | Both producer category and detailed job-status variables are present. |
| `ocusec` | Public/private sector | 🟢 | `OC609` | `OC609` distinguishes public employees and public-sector dependent contractors from private/household/self-employment categories. |
| `industry_orig/industrycat_isic/industrycat10` | Main-job industry | 🟢 | `O02_CODIGO` `OCUPAOP` sector-map variables | `O02_CODIGO` has 7,667 nonmissing observations and 340 distinct codes. |
| `occup_orig/occup_isco/occup` | Main-job occupation | 🟢 | `O01_CODIGO` `OCUPAOP` | `O01_CODIGO` has 7,674 nonmissing observations and 790 distinct codes; `OCUPAOP` gives broad occupation. |
| `whours` | Main-job hours | 🟢 | `OC_605_LUNES`-`OC_605_DOMINGO` | Daily main-job hours are available for 7,677 observations. |
| `wage_no_compen/unitwage` | Main-job earnings | 🟢 | `OC616` `OC617` `OC617_TIPO_DE_MONEDA` `OC618` `OC624` `OC625` `OC628` `CAMBIO` | Exact amount and frequency variables are present. No wage-bracket variable was identified. |
| `_2 job variables` | Secondary job activity and details | 🟢 | `CA519`; `OC6091`; `OC_605_*1`; `OC6161` `OC6171` `OC6181` `OC6241` `OC6251` `OC6281` | Secondary-job status, hours, and earnings exist for a smaller universe; no secondary detailed industry or occupation code equivalent to `O01_CODIGO`/`O02_CODIGO` was identified. |
| `_year variables` | Full-year/usual activity status | 🔴 |  | No clear full-year labor-status, annual occupation, annual industry, or annual wage module was identified in the raw data. |
| `migrated_*` | Migration information | 🟢 | `CD01` `CD02_DEPT` `CD02_MUNI` `CD02_PAIS` `CD03` `CD03_2_TIEMPO` `CD04_DEPT` `CD04_MUNI` `CD04_PAIS` `CD05` | Birthplace, current-residence duration, previous residence, foreign country, and reason variables are present. |

# Subnational ID

Honduras is organized into 18 first-level administrative departments, with municipalities below the department level. The external administrative reference reviewed for this report was the Departments of Honduras page, which lists 18 departments and points to Statoids as an administrative-division reference: https://en.wikipedia.org/wiki/Departments_of_Honduras. The official 2023 EPHPM consolidated report also presents department-level outputs. The last first-level department listed in that reference was created in 1957, so no recent first-level administrative split was identified as requiring a previous-classification variable for the 2023 survey.

The official methodology note defines four study domains for the sampling design: Distrito Central, San Pedro Sula, resto urbano, and rural; the raw `DOMINIO` variable records these as five categories because `Ciudades Medianas` and `Ciudades Pequeñas` separately identify the rest-urban domain components in the data. The consolidated official report also publishes labor-market tables by department, including participation rates, labor force/employed/unemployed counts, occupation rate, and employment category by department. No labor table disaggregated simultaneously by department and urban/rural was identified in the reviewed official report. Therefore, `subnatidsurvey` should be department. `DOMINIO` should still be retained as the survey domain/strata input, not substituted for the subnational representativeness field.

| Raw geography variable | Level represented | Observed units | Notes |
|---|---|---:|---|
| `DOMINIO` | Survey domain / strata input | 5 | Distrito Central, San Pedro Sula, ciudades medianas, ciudades pequeñas, rural. Use for `strata`/domain documentation. |
| `COR_PRE` + region map | Current department | 18 | Work-folder map `hnd_ephpm_2023_region_map.csv` maps all 1,162 observed `COR_PRE` values to department labels. |
| `region_est3` / `COR_PRE` map | Current municipality candidate | Partial | A municipality candidate exists in the map, but the reviewed materials do not sufficiently document which municipalities are represented by all codes; 1,336 records have missing `region_est3`. |
| `CD02_DEPT` / `CD04_DEPT` | Birthplace / previous-residence department | 20 labelled codes | Includes 18 departments plus `50 Otro pais` and `99 Ns/Nr`; these are migration-origin variables, not current residence. |

| GLD field | Recommended coding | Rationale |
|---|---|---|
| `subnatid1` | `region_est2` from `COR_PRE` map | Honduras first-level administrative geography is department, and all raw `COR_PRE` values map to a department. |
| `subnatid2` | Missing | `region_est3` is a municipality candidate, but the current evidence does not clearly document which municipalities are represented by each code for all records; leave missing rather than partially coding municipality. |
| `subnatid3` | Missing | No lower current-residence geography below municipality was identified for general use. |
| `subnatidsurvey` | `subnatid1` / department | The official consolidated report publishes key labor-market estimates by department. No reviewed official table required a department-by-urban/rural representativeness level. |
| `strata` | `DOMINIO` | `DOMINIO` is the survey-domain variable and should be retained in the survey design/strata field rather than used as `subnatidsurvey`. |

For `subnatid_prev`, no first-level administrative change close to 2023 was identified in the available materials. Unless the team is harmonizing a long historical series requiring older department boundaries, `subnatid1_prev`, `subnatid2_prev`, and `subnatid3_prev` can remain missing.

# Weights and observations

There are 20,308 observations in the HND 2023 raw data. The raw weighted population from `FACTOR` is 9,744,744. This is about 900,107 people below the WDI total population estimate of 10,644,851 for 2023, or -8.5 percent. The survey-weighted total aligns with the INE EPHPM scale in the local official report materials, so the WDI gap should be read as a benchmark difference rather than a proof of missing survey records.

| Benchmark | Value |
|---|---:|
| Total raw observations | 20,308 |
| Raw weighted population | 9,744,744 |
| WDI population | 10,644,851 |
| Difference from WDI | -900,107 |
| Percent difference from WDI | -8.5% |
| Status | Weighted total is below WDI but internally consistent with the EPHPM expansion factor scale. |

| Coverage check | Unweighted observations | Weighted population | Notes |
|---|---:|---:|---|
| Total | 20,308 | 9,744,744 | `FACTOR` nonmissing for all records. |
| Ages 0-14 | 5,847 | 2,788,910 | Raw age is nonmissing for all records. |
| Ages 15+ | 14,461 | 6,955,834 | This equals the universe with nonmissing `CONDACT`. |
| Ages 15-64 | 12,563 | 6,024,105 |  |
| Ages 65+ | 1,898 | 931,729 |  |
| Male | 9,670 | 4,618,183 | `SEXO==1`. |
| Female | 10,638 | 5,126,562 | `SEXO==2`. |
| Urban domains | 10,053 | 5,417,736 | `DOMINIO` 1-4. |
| Rural domain | 10,255 | 4,327,009 | `DOMINIO==5`. |

| `DOMINIO` code | Label | Unweighted observations | Weighted population |
|---:|---|---:|---:|
| 1 | Distrito Central | 3,227 | 1,132,551 |
| 2 | San Pedro Sula | 2,053 | 663,018 |
| 3 | Ciudades Medianas | 1,713 | 1,458,400 |
| 4 | Ciudades Pequeñas | 3,060 | 2,163,767 |
| 5 | Rural | 10,255 | 4,327,009 |

The World Bank API values used for the external benchmark were `SP.POP.TOTL = 10,644,851`, male population `5,359,700`, female population `5,285,151`, urban population `6,207,357`, and rural population `4,437,494` for Honduras in 2023, retrieved from the WDI API endpoint pattern `https://api.worldbank.org/v2/country/HND/indicator/{indicator}?date=2023&format=json`. These are used only for coverage checks.

# Migration

The raw file contains a usable internal/lifetime residence migration block. `CD01` records whether the person was born in the same place or another place; `CD03` records whether the person has always lived in the current place or has lived there for less/more time; `CD03_2_TIEMPO` records years in the current place for movers; `CD04_*` records previous department, municipality, village, or foreign country; and `CD05` records the reason for moving.

The questionnaire workbook places the internal migration block under `CARACTERISTICAS DEMOGRAFICAS MIGRACION INTERNA (PARA TODAS LAS PERSONAS)` and then includes a filter after the birthplace questions: `VERIFIQUE LA EDAD DE LA PERSONA EN LA COMPOSICION DEL HOGAR`; persons age `5 años o más` continue to `CD03`. Therefore, `CD03`, `CD03_2_TIEMPO`, `CD04_*`, and `CD05` should be treated as age-5-plus migration variables, while birthplace variables `CD01`/`CD02_*` are broader demographic items. The raw data show `CD03` nonmissing for 18,641 persons aged 5+ and also for 430 children under age 5; the under-5 values should not drive GLD migration coding without an explicit routing justification.

| Raw source | Meaning | Observed cases | Coding implication |
|---|---|---:|---|
| `CD01==2` | Born in another place | 5,941 | Supports birthplace-move context. |
| `CD03==2` among age 5+ | Has not always lived in current place | 4,070 | Main candidate for `migrated_binary==1` under the questionnaire age-5-plus filter. |
| `CD03_2_TIEMPO` | Time living in current place | 4,193 | Candidate for `migrated_years`; values should be checked against respondent age. |
| `CD04_DEPT` | Previous residence department | 4,192 | Candidate domestic previous-origin source. |
| `CD04_MUNI` | Previous residence municipality | 4,117 | Candidate more detailed domestic origin source. |
| `CD04_PAIS` | Previous foreign country | 75 | Candidate `migrated_from_country` source. |
| `CD05` | Reason for moving | 4,192 | Supports migration-reason grouping. |

| `CD05` reason code | Raw label | Unweighted observations | Weighted population | GLD interpretation |
|---:|---|---:|---:|---|
| 1 | Busqueda de trabajo | 932 | 418,971 | Employment-related. |
| 2 | Traslado por trabajo | 188 | 98,563 | Employment-related. |
| 3 | Estudios | 177 | 83,263 | Education-related. |
| 4 | Problemas de salud | 35 | 18,160 | Other/health; GLD category needs confirmation. |
| 5 | Motivos familiares | 866 | 436,674 | Family-related. |
| 6 | Matrimonio | 649 | 294,992 | Family-related. |
| 7 | Desastres naturales | 25 | 13,061 | Forced/environmental. |
| 8 | Inseguridad ciudadana | 39 | 28,844 | Forced/security. |
| 9 | Su familia lo trajo | 1,223 | 583,547 | Family-related. |
| 10 | Finalizó sus estudios | 5 | 1,745 | Education/other; low count. |
| 11 | Violencia | 5 | 3,069 | Forced/security; low count. |
| 12 | Otra | 48 | 22,985 | Other. |

Recommended construction: use `CD03` as the main current-residence migration indicator for persons age 5+; use `CD03_2_TIEMPO` for years since arrival with a logical age check; compare previous `CD04_MUNI`/`CD04_DEPT` to the current `COR_PRE` geography map for domestic origin categories; use `CD04_PAIS` when previous department is foreign country; use `CD05` for reason categories. `migrated_from_urban` was not identified in the raw migration block and should remain missing unless an origin-urban field is found elsewhere.

# Labor status

## Minimum labor age

The official EPHPM labor-market tabulations use the working-age population (`Población en Edad de Trabajar`) as the labor-force base, and the raw producer activity variable `CONDACT` is nonmissing for 14,461 persons, exactly the age-15-plus raw universe. The questionnaire labor screening variable `CA501` is broader in the microdata: it is nonmissing for 18,641 persons and has a minimum observed age of 4. For GLD `lstatus`, the defensible minimum labor age is therefore 15, using the producer labor universe as the binding evidence and treating younger `CA501` values as questionnaire-screening records that should not expand the labor-force universe.

| Raw variable/block | Meaning | Unweighted observations | Weighted population |
|---|---|---:|---:|
| `CONDACT==1` | Occupied / employed | 7,500 | 3,639,597 |
| `CONDACT==2` | Unemployed | 540 | 250,668 |
| `CONDACT==3` | Inactive / outside labor force | 6,421 | 3,065,570 |
| `CONDACT` missing | Mostly children outside producer status universe | 5,847 | 2,788,910 |

## Employment

The cleanest employment bucket for `lstatus` is `CONDACT==1`, with 7,500 employed observations. The detailed questionnaire blocks confirm the expected employment paths but do not add up exactly to the final producer classification when counted as simple raw conditions, so they should be used as validation evidence rather than as a replacement for `CONDACT` without a full skip-pattern reconstruction.

| Employment block | Questionnaire logic | Cases |
|---|---|---:|
| Final producer employment bucket | `CONDACT==1` | 7,500 |
| Worked or carried out an economic activity last week | `CA501==1` | 7,497 |
| Listed one-hour economic activity despite not reporting work | `CA501` negative route and `CA503` activity not equal to none/no-response | 151 |
| Temporary absence from job or business | Negative work/activity route and `CA504==1` | 153 |
| Unpaid family help route | Negative work/activity/absence route and `CA508==1` | 229 |

These raw route counts are unweighted mapping checks. Their sum exceeds the final `CONDACT` employed count, which indicates that the detailed route cannot be treated as mutually exclusive without applying the exact questionnaire skips and producer consistency edits. Use `CONDACT==1` for `lstatus==1`; preserve the raw-route evidence in code comments or checks if the do-file reconstructs `lstatus` from the `CA` variables.

Because the raw file retains the producer labor-status variable `CONDACT`, the raw employment buckets should be compared directly against `CONDACT==1`. The comparison shows which simple questionnaire-route candidates are not counted as employed by the producer variable, and whether the producer variable includes any employed people missed by the simple route.

| Employment bucket | Total cases | `CONDACT==1` employed | `CONDACT==2` unemployed | `CONDACT==3` inactive | `CONDACT` missing |
|---|---:|---:|---:|---:|---:|
| Worked or carried out an economic activity last week | 7,497 | 7,149 | 26 | 166 | 156 |
| Listed one-hour economic activity despite not reporting work | 151 | 136 | 0 | 2 | 13 |
| Temporary absence from job or business | 153 | 117 | 10 | 26 | 0 |
| Unpaid family help route | 229 | 96 | 18 | 63 | 52 |
| Any simple raw employment route | 8,030 | 7,498 | 54 | 257 | 221 |

The simple employment route captures 7,498 of the 7,500 `CONDACT==1` employed cases and also flags 532 people who are not employed under `CONDACT` (54 unemployed, 257 inactive, and 221 outside the retained producer-status universe). Conversely, `CONDACT==1` includes 2 employed people not captured by the simple route used here. This gap is the main reason to use `CONDACT` as the final `lstatus` source unless the full skip pattern and producer edits are reconstructed.

## Unemployment

The final producer unemployment bucket is `CONDACT==2`, with 540 observations. The raw unemployment questions support the standard search/availability logic, but a strict observed-condition reconstruction identifies fewer cases than `CONDACT`, so the final producer status remains the safest `lstatus` source unless the full unemployment routing is reconstructed and reconciled.

| Unemployment component | Cases |
|---|---:|
| Final producer unemployment bucket, `CONDACT==2` | 540 |
| Looked for work, `CA512==1` | 589 |
| Future starter / waiting to start work, `CA513` in start-work categories | 5 |
| Looked for work or future starter | 594 |
| Available now or within 15 days, `CA511` in availability categories | 1,310 |
| Looked/future starter and available under the strict observed-condition check | 535 |

As with employment, the retained producer status should be compared to the strict raw unemployment route. The strict search/future-starter plus availability route captures 532 of the 540 `CONDACT==2` unemployed cases and includes 3 cases with missing `CONDACT`. `CONDACT==2` also includes 8 unemployed people not captured by the strict observed-condition check. This suggests that `CONDACT` includes producer edits or routing details not fully captured by the simple observed-condition rule.

| Unemployment route check | Total cases | `CONDACT==1` employed | `CONDACT==2` unemployed | `CONDACT==3` inactive | `CONDACT` missing |
|---|---:|---:|---:|---:|---:|
| Looked for work, `CA512==1` | 589 | 0 | 532 | 50 | 7 |
| Future starter / waiting to start work | 5 | 0 | 5 | 0 | 0 |
| Looked for work or future starter | 594 | 0 | 537 | 50 | 7 |
| Available now or within 15 days | 1,310 | 0 | 533 | 722 | 55 |
| Strict search/future-starter plus availability route | 535 | 0 | 532 | 0 | 3 |

For related GLD labor outputs, `potential_lf` can be built from `CA510` desire, `CA511` availability, and `CA512` search if the team wants a detailed construction. `underemployment` is supported by `CA522` wanted more hours, `CA523` availability, `CA524` additional hours, and `CA525` active search; 2,714 employed persons wanted and were available for more hours, and 2,471 of them also reported positive additional hours. `unempldur_l/u` can use `CA516TIEMPO` and `CA516DSM`; 531 of 540 unemployed observations have a search-duration quantity.

| `CA514` code | Raw label | Unweighted observations among inactive | Weighted population |
|---:|---|---:|---:|
| 1 | Está jubilado | 142 | 73,490 |
| 2 | Está pensionado | 20 | 8,639 |
| 3 | Es rentista | 16 | 6,845 |
| 4 | Se dedica solo a estudiar | 990 | 471,712 |
| 5 | Se dedica a los quehaceres del hogar | 3,472 | 1,647,989 |
| 6 | Por su edad no puede trabajar | 624 | 302,262 |
| 7 | Está enfermo de gravedad | 216 | 105,572 |
| 8 | Está discapacitado | 300 | 143,007 |
| 9 | No hace nada | 362 | 174,093 |
| 97 | Otra | 225 | 108,393 |

Evidence gap: the raw labor module is rich, but this report did not reconstruct the full skip path from the questionnaire workbook cell-by-cell. Before code generation, validate any replacement of `CONDACT` against the questionnaire routing, especially temporary absence, unpaid family work, availability, and first-time job-seeker treatment.

# Employment status and sector

## Employment status

Employment status is supported by both the producer `CATEGOP` variable and the detailed job-status variable `OC609`. Among the 7,500 employed observations, the raw categories cover wage employees, domestic employees, self-employed, employers, unpaid/family workers, apprentices, and dependent contractors.

| Raw source | Raw label | English translation | Unweighted observations among employed | Weighted population | GLD `empstat` implication |
|---|---|---|---:|---:|---|
| `CATEGOP==1` | Empleado u obrero público | Public employee or worker | 508 | 258,366 | Paid employee. |
| `CATEGOP==2` | Empleado u obrero privado | Private employee or worker | 3,859 | 1,871,878 | Paid employee. |
| `CATEGOP==3` | Empleado doméstico | Domestic employee | 181 | 88,683 | Paid employee. |
| `CATEGOP==4` | Cuenta propia | Own-account worker | 2,362 | 1,136,980 | Split with `OC609`: employers to employer, own-account to self-employed. |
| `CATEGOP==5` | Aprendiz | Apprentice | 8 | 4,622 | Non-paid employee under the existing GLD convention unless the paid-apprentice branch in `OC609` is preferred. |
| `CATEGOP==6` | Trabajador familiar | Family worker | 300 | 143,765 | Non-paid employee / unpaid family worker. |
| `CATEGOP==7` | Contratista dependiente | Dependent contractor | 282 | 135,303 | Self-employed unless GLD country guidance treats dependent contractors separately. |

Recommended construction: code `empstat` from `CATEGOP`, with `OC609` used to separate employers from own-account workers within `CATEGOP==4` and to clarify the dependent-contractor and paid-apprentice cases. `CATEGOP==4` splits into 367 employers (`OC609==6`) and 1,995 own-account workers (`OC609==7`) in the employed raw universe.

## Sector of activity

`OC609` is the best source for `ocusec` because it distinguishes public-sector wage employees and public-sector dependent contractors from private, household, employer, own-account, and family-worker categories.

| `OC609` code | Raw label | English translation | Unweighted observations among employed | Weighted population | Sector implication |
|---:|---|---|---:|---:|---|
| 1 | Empleado u obrero en el sector público | Employee or worker in the public sector | 508 | 258,366 | Public. |
| 2 | Empleado u obrero en el sector privado | Employee or worker in the private sector | 3,859 | 1,871,878 | Private. |
| 3 | Empleado doméstico | Domestic employee | 181 | 88,683 | Private/households. |
| 4 | Pasante/aprendiz/practicante remunerado en el sector público | Paid intern/apprentice/trainee in the public sector | 0 | 0 | Public if observed. |
| 5 | Pasante/aprendiz/practicante remunerado en el sector privado | Paid intern/apprentice/trainee in the private sector | 8 | 4,622 | Private. |
| 6 | Empleador, patrón o socio activo | Employer, owner, or active partner | 367 | 191,439 | Private/non-public. |
| 7 | Trabajador independiente o por cuenta propia | Independent or own-account worker | 1,995 | 945,541 | Private/non-public. |
| 8 | Trabajador familiar auxiliar | Auxiliary family worker | 300 | 143,765 | Private/non-public family work. |
| 9 | Contratista dependiente en el sector público | Dependent contractor in the public sector | 10 | 4,800 | Public. |
| 10 | Contratista dependiente en el sector privado | Dependent contractor in the private sector | 218 | 103,477 | Private. |
| 11 | Contratista dependiente en el sector de los hogares | Dependent contractor in the household sector | 54 | 27,026 | Private/households. |

Code `ocusec` from `OC609`: public for codes 1, 4 if observed, and 9; private/non-public for codes 2, 3, 5, 6, 7, 8, 10, and 11. This gives 518 public-sector employed observations and 6,982 private/non-public employed observations in the raw file.

Evidence gap: no direct written-contract, union-membership, or broad health-insurance item was identified in the main-job block. `OC613` exists but applies to a narrow contractor/dependent-contractor branch about responsibility for social security and retirement plans, so it should not be treated as broad social-security coverage without a strong note.

# Wages

## Wage universe and concept

The raw wage block supports exact-value wage construction, but the construction is multi-source. For wage employees, `OC616` records the pay period (`Mes`, `Quincena`, `Semana`, `Día`), `OC617` records the amount paid, `OC617_TIPO_DE_MONEDA` records currency, and `OC618` records the number of periods/units. For self-employed or independent workers, `OC628` records average monthly net income in the last three months. `OC625` records monthly salary assigned to the worker in own business when `OC624` indicates such a salary exists. No bracketed wage variable was identified.

| Raw source | Meaning | Observed cases | Coding implication |
|---|---|---:|---|
| `OC617` | Employee amount paid | 4,337 nonmissing among employed | Exact employee pay amount; 78 zero reports require zero/missing review. |
| `OC618` | Number of pay units/periods | 4,555 nonmissing among employed | Needed to monthly-scale employee pay. |
| `OC625` | Own-business monthly salary | 323 nonmissing among employed | Candidate for own-business salary branch, but may overlap with `OC628`. |
| `OC628` | Self-employment / independent monthly income | 2,339 nonmissing among employed | Main exact-value source for own-account/dependent contractor income. |
| `YTRAOP` | Producer total work income, primary occupation | 6,604 nonmissing among employed | Useful validation variable; do not use as raw evidence for a component without understanding construction. |

## Monetary unit and transformations

Use lempiras as the target unit. `OC617_TIPO_DE_MONEDA==1` identifies 4,537 employed cases reported in lempiras. `OC617_TIPO_DE_MONEDA==2` identifies 18 employed cases reported in dollars. Because the wage block has only 18 dollar cases and the reviewed materials do not document that `CAMBIO` should be used as the official wage conversion rate, set the dollar cases to missing for `wage_no_compen` rather than converting them. This keeps the construction auditable and avoids introducing a currency assumption into the harmonized wage.

`OC618` appears to record the number of pay periods or work units in the month/reference period. The raw pattern supports this interpretation: monthly workers overwhelmingly report one period, fortnightly workers mostly report two, weekly workers mostly report four, and daily workers report a broader number of days.

| `OC616` pay period | Main `OC618` pattern | Interpretation for monthly scaling |
|---|---|---|
| Month | 1,048 cases have `OC618==1` | Monthly amount is already monthly. |
| Fortnight | 1,007 cases have `OC618==2`; 82 have `OC618==1` | Multiply the period amount by the reported number of fortnights. |
| Week | 1,209 cases have `OC618==4`; 408 have values 1-3 | Multiply the weekly amount by the reported number of weeks. |
| Day | 29 distinct observed values | Treat as reported days/units in the month; values need range checks before multiplication. |

Daily `OC618` values are too numerous for a short code table, so the distribution is summarized as a histogram-style check:

| Daily `OC618` range | Unweighted observations |
|---|---:|
| 1-5 | 138 |
| 6-10 | 190 |
| 11-15 | 193 |
| 16-20 | 122 |
| 21-25 | 95 |
| 26-31 | 144 |

## Exact and bracketed earnings

All identified wage and self-employment earnings variables are exact-value sources. No bracketed employee-wage, self-employment-income, or business-income variable was identified in the reviewed raw data and documentation. Therefore, donor-cell or midpoint construction is not needed unless a bracket source is later found.

| Component | Raw variable | Currency | Raw scale/unit in source | Transformation for `wage_no_compen` | Evidence |
|---|---|---|---|---|---|
| Employee periodic pay | `OC616` `OC617` `OC617_TIPO_DE_MONEDA` `OC618` | Mostly lempiras; 18 employed observations report dollars | Amount per reported period; period values are month, fortnight, week, day | Convert lempira cases to monthly amount using period/count logic; leave dollar cases missing | Raw labels and methodology note state worker income is captured as salary, wage, day wage, benefit, or gain. |
| Self-employment monthly income | `OC628` | Not explicitly restated in the variable label; treated as local currency unless currency evidence says otherwise | Average monthly income in the last three months | Use as monthly amount after zero/missing checks | Raw variable label. |
| Own-business assigned salary | `OC624` `OC625` | Not explicitly restated in variable label | Monthly salary without discounts/deductions | Candidate source when worker reports receiving/assigning a salary in own business; relation to `OC628` needs reviewer decision | Raw labels. |
| In-kind/bonus components | `OC619_*` `OC620` `OC621` `OC622` `OC623` | Local currency not always explicit in label | Last-month in-kind or extra compensation values/entitlements | Add only to monthly employee periodic pay if GLD chooses a broader compensation concept; otherwise exclude from `wage_no_compen` | Raw labels show food, housing, clothing, transport, commission, bonus, tips, overtime, 13th/14th salary, vacation bonus. |

For workers whose employee periodic pay is monthly (`OC616==1`), the following last-month in-kind or extra-pay components are nonzero/nonmissing in the raw file: food 93, housing 24, clothing/footwear 8, transport 11, commission 6, bonus 7, tips 1, and overtime 4. These components can be added on top of monthly periodic pay only if the intended wage concept includes compensation beyond base periodic pay. For non-monthly employee periodic pay, do not add these bonus/in-kind components without additional timing evidence, because the periodic pay and extra components may not be on the same reference period.

## Proposed wage construction

| Step | Rule |
|---|---|
| Monetary unit and scale | Use lempiras as the target unit. Leave `OC617_TIPO_DE_MONEDA==2` dollar cases missing rather than converting them. |
| Exact values | For wage employees/domestic employees, derive monthly pay from lempira `OC616`, `OC617`, and `OC618`. For self-employed/dependent contractors, use `OC628` as monthly average income unless the `OC625` own-business salary branch is explicitly preferred. |
| Bracket-only values | No bracket-only wage variable was identified. |
| Donor cells / midpoint | Not applicable unless a bracket source is later found. |
| Business/self-employment income | `OC628` supports a monthly self-employment/independent income concept; document that it is not employee base wages. |
| In-kind income | Exclude from `wage_no_compen` if the target concept is base cash pay. If broader compensation is approved, add `OC619_*`/extra-pay components only to monthly periodic pay cases where timing is compatible. |
| Universe restriction | Restrict to employed persons with wage/self-employment evidence; unpaid apprentices/family workers can be zero only if GLD convention explicitly uses zero rather than missing for unpaid work. |
| `unitwage` | Monthly if the constructed `wage_no_compen` is a monthly amount; leave missing where wage is missing or zero is a structural unpaid-work code that should not carry a wage unit. |

## Wage validation checks

| Check | Expected result |
|---|---|
| Nonmissing `wage_no_compen` among employed with exact wage evidence | Nonmissing for paid employees with valid lempira `OC617`/`OC618` and independent workers with valid `OC628`. |
| Currency check | Dollar cases are missing and separately counted; no implicit conversion is applied. |
| Zero check | Zero exact amounts are separated into true zero, unpaid work, and missing/refusal handling. |
| Unit check | `unitwage` is populated only where the constructed monthly wage is nonmissing. |
| Validation against `YTRAOP` | Constructed wage should be compared to producer total work income, but differences should not automatically be treated as errors because `YTRAOP` may include broader components. |

# Industry and occupation classifications

## Industry

| Classification area | Evidence source | What it says | Interpretation |
|---|---|---|---|
| Industry | `Metodologia-Junio-2023.pdf`; raw `O02_CODIGO`; prior helper-file diagnostics | The methodology note describes branch of economic activity as coded according to the OIT activity table and lists A-U activity sections. | The labels and helper comparison support treating `O02_CODIGO` as a national extension compatible with ISIC Rev. 4, with a few fallback groups. |

| Raw variable | Label / meaning | Nonmissing cases | Distinct codes | Observed code lengths | Notes |
|---|---|---:|---:|---|---|
| `O02_CODIGO` | Código de Rama | 7,667 | 340 | 4 digits: 2,025 cases; 5 digits: 5,595 cases; 6 digits: 47 cases | Numeric storage hides leading zeros; zero-pad to five digits before extracting the first four digits. |

| Classification | Candidate configuration | Candidate code example | Version tested | Matched codes | Unmatched codes | Match rate | Assessment |
|---|---|---|---|---:|---:|---:|---|
| ISIC | First four digits after five-digit zero padding | `1111` -> `0111` | `isic_4` | Not restated in raw diagnostics | 4 candidate groups before fallback | 98.5% | Best empirical fit and consistent with A-U section documentation. |
| ISIC | Same candidate |  | `isic_3` / `isic_3.1` / `isic_2` | Not restated in raw diagnostics | More unmatched | 22.1%, 22.4%, 9.9% | Not preferred. |

Unresolved/fallback industry groups from prior helper diagnostics:

| Unmatched raw candidate | Fallback formatted code | Cases | Treatment |
|---|---|---:|---|
| `9998` | `9900` | 47 | Valid after fallback to two-digit group plus `00`. |
| `9999` | `9900` | 4 | Valid after fallback to two-digit group plus `00`. |
| `1213` | `1200` | 1 | Valid after fallback to two-digit group plus `00`. |
| `4222` | `4200` | 1 | Valid after fallback to two-digit group plus `00`. |

Conclusion: `O02_CODIGO` can be used for `industry_orig` and a detail-preserving `industrycat_isic` under ISIC Rev. 4. The report should state that the source is an INE/OIT national extension and that the ISIC version is supported by methodology text plus helper-file matching, not by an explicit `ISIC Rev. 4` label in the raw variable name.

## Occupation

| Classification area | Evidence source | What it says | Interpretation |
|---|---|---|---|
| Occupation | `Metodologia-Junio-2023.pdf`; raw `O01_CODIGO`; prior helper-file diagnostics | The methodology note says occupation is coded according to the international labor classification used by the OIT at four digits. | The first four digits of zero-padded `O01_CODIGO` align best with ISCO-08; raw storage is a six-digit national extension. |

| Raw variable | Label / meaning | Nonmissing cases | Distinct codes | Observed code lengths | Notes |
|---|---|---:|---:|---|---|
| `O01_CODIGO` | Código de Ocupación | 7,674 | 790 | 5 digits: 19 cases; 6 digits: 7,655 cases | The 5-digit cases appear to be leading-zero six-digit codes; use six-digit zero padding before extracting four-digit ISCO candidates. |

| Classification | Candidate configuration | Candidate code example | Version tested | Matched codes | Unmatched codes | Match rate | Assessment |
|---|---|---|---|---:|---:|---:|---|
| ISCO | First four digits after six-digit zero padding | `11015` -> `0110` | `isco_2008` | Not restated in raw diagnostics | 21 candidate groups before fallback | 93.5% | Best empirical fit and consistent with the OIT four-digit classification statement. |
| ISCO | Same candidate |  | `isco_1988` / `isco_1968` | Not restated in raw diagnostics | More unmatched | 41.5%, 2.2% | Not preferred. |

Unresolved/fallback occupation groups from prior helper diagnostics:

| Unmatched raw candidate | Fallback formatted code | Cases | Treatment |
|---|---|---:|---|
| `1119`, `1129`, `2121`, `2439`, `3319`, `3451`, `3452`, `3453`, `3454`, `3456`, `3457`, `3515`, `5170`, `6115`, `6117`, `6124`, `7235`, `7236`, `7325` | First two digits plus `00` | 93 | Valid after fallback where the `XX00` code exists. |
| `9899` | `9800` | 27 | Not in ISCO-08 helper; leave missing. |
| `9999` | `9900` | 2 | Not in ISCO-08 helper; leave missing. |

Conclusion: `O01_CODIGO` can be used for `occup_orig` and a detail-preserving `occup_isco` under ISCO-08, with explicit fallback for listed nonmatching national detail codes and missing treatment for residual 98/99 groups.

# Education

## Education system

The official consolidated EPHPM report describes Honduras education results using basic education and media education age bands: basic education corresponds roughly to ages 6-14, and media education to ages 15-17. In the Honduran system, basic education covers the compulsory basic cycle after pre-basic education; for GLD mapping, `Básica` grades 1-6 correspond to primary and `Básica` grades 7-9 correspond to lower secondary. `Media/Diversificado` is the high-school or upper-secondary stage after basic education, generally the final school cycle before tertiary study. The raw education ladder also separates post-secondary options: `Técnico superior`, `Superior no universitaria`, `Superior universitaria`, `Especialidad`, `Maestria`, and `Doctorado`. The mapping should therefore treat `Media/Diversificado` as upper secondary depending on grade/year, and technical-superior or non-university superior as post-secondary non-university rather than as ordinary secondary schooling.

## Education age

The raw data show education variables `ED01` and `ED03` nonmissing for all persons aged 5 and above and also for some age-3 and age-4 children; there are zero persons age 5+ missing `ED01` or `ED03`. The minimum observed age with nonmissing `ED05`, `ED08`, `ED10`, or `ED13` is 3. Set `ed_mod_age` to 3, with a note that the raw coverage supports age 3 as the first observed education-module age while the module is complete for age 5 and above.

## Education information in the Honduras - 2023 dataset

Highest educational attainment is captured through two paths. For non-current students or those with completed/attained education, `ED05` gives the highest education level and `ED08` gives the last grade/year approved. For current students whose completed attainment is missing, `ED10` gives the current level and `ED13` gives the current grade/year. `ED01` supports literacy and `ED03` supports current school attendance. The full ladder must be inspected before mapping because the 2023 labels distinguish `Técnico superior` and `Superior no universitaria` separately from `Media/Diversificado`.

| Raw educat variable | Raw variable code | Raw educ var label | `educat7` mapping |
|---|---:|---|---|
| `ED05` | 1 | Ninguno | `1 No education` |
| `ED05` | 2 | Programa de alfabetización | `2 Primary incomplete` |
| `ED05` | 3 | Pre-básica | `1 No education` |
| `ED05` + `ED08` | 4 with grade 1-5 | Básica, grade 1-5 approved | `2 Primary incomplete` |
| `ED05` + `ED08` | 4 with grade 6 | Básica, grade 6 approved | `3 Primary complete` |
| `ED05` + `ED08` | 4 with grade 7-9 | Básica, grade 7-9 approved | `4 Secondary incomplete` |
| `ED05` + `ED08` | 5 with grade 1-2 | Media/Diversificado, grade/year 1-2 | `4 Secondary incomplete` |
| `ED05` + `ED08` | 5 with grade 3+ | Media/Diversificado, grade/year 3+ | `5 Secondary complete` |
| `ED05` | 6 | Técnico superior | `6 Higher than secondary but not university` |
| `ED05` | 7 | Superior no universitaria | `6 Higher than secondary but not university` |
| `ED05` | 8 | Superior universitaria | `7 University incomplete or complete` |
| `ED05` | 9 | Especialidad | `7 University incomplete or complete` |
| `ED05` | 10 | Maestria | `7 University incomplete or complete` |
| `ED05` | 11 | Doctorado | `7 University incomplete or complete` |
| `ED05` | 99 | No sabe / No responde | Missing / unresolved |
| `ED10` | 2 | Programa de alfabetización | `2 Primary incomplete` if used as current-student fallback |
| `ED10` | 3 | Pre-básica | `1 No education` if used as current-student fallback |
| `ED10` + `ED13` | 4 with current grade 1-6 | Básica, current grade 1-6 | `2 Primary incomplete` |
| `ED10` + `ED13` | 4 with current grade 7 | Básica, current grade 7 | `3 Primary complete` because grade 6 is the last completed grade |
| `ED10` + `ED13` | 4 with current grade 8-9 | Básica, current grade 8-9 | `4 Secondary incomplete` |
| `ED10` | 5 | Media/Diversificado | `4 Secondary incomplete` if current grade/year does not prove completion |
| `ED10` | 6 | Técnico superior | `6 Higher than secondary but not university` |
| `ED10` | 7 | Superior no universitaria | `6 Higher than secondary but not university` |
| `ED10` | 8 | Superior universitaria | `7 University incomplete or complete` |
| `ED10` | 9 | Especialidad | `7 University incomplete or complete` |
| `ED10` | 10 | Maestria | `7 University incomplete or complete` |
| `ED10` | 99 | No sabe / No responde | Missing / unresolved |

Key raw counts for mapping decisions: `ED05==6` (`Técnico superior`) has 54 observations, and `ED10==6` has 17 observations. These should not be copied from older HND code that treated code 6 as secondary/diversificado in earlier years. `ED05==99` has 64 observations and `ED10==99` has 5 observations; these should remain missing or unresolved unless another raw variable gives a defensible level.
