# Build plan: one survey run for every relevant GLD variable

This file is the plan of record for the harmonization run. Every ruling of
the owner (Angelo) goes here with his words and the date. A build reads this
file before it starts. The card rules live in CARD-RULES.md.

The code is general. It has no survey-specific rule or word. GEO_2024_LFS is
only the test survey. Owner, 2026-09-30: "We're not building this for GEO...
we're building the underlying code."

## 1. The goal

One command, `harmonization "<folder>"`, codes every relevant GLD variable of
one survey and shows one card per variable in the console. Owner, 2026-09-30:
"our goal today is to have a one survey run that could run all the relevant
gld variables and show in the console."

## 2. The scope

- 51 variables are coded, by a model or by code.
- 4 automatic variables are computed by code from their approved parent:
  educat4 and educat5 from educat7, industrycat4 from industrycat10, and
  occup_skill from occup.
- 18 variables are deferred and stay missing:
  - educat_isced and isced_version (earlier ruling);
  - subnatidsurvey: "that requires looking into the official report to
    determine how they disaggregated the results" (2026-09-30);
  - panel: "lets ignore panel for now" (2026-09-30);
  - every second-job variable: "Lets not code secondary employment for now"
    (2026-09-30). These are empstat_2, ocusec_2, industry_orig_2,
    industrycat_isic_2, industrycat10_2, occup_orig_2, occup_isco_2,
    occup_2 and whours_2, and the automatic industrycat4_2 and
    occup_skill_2;
  - t_hours_total, t_hours_others and njobs: "can we remove t_hours_total
    and t_hours-others here and njobs?" (2026-09-30).
- The catalog total stays 73.

## 3. The agents, in run order

| Order | Agent | Variables |
|---:|---|---|
| 1 | SUR | Code: harmonization, countrycode, year, survname, vermast, veralt, hhid, pid. Model: wave, int_year, int_month, weight, weight_q, survey |
| 2 | DEM | age, hsize, male, marital, relationcs, relationharm |
| 3 | GEO | subnatid1, urban |
| 4 | EDU | ed_mod_age, educat7, educat_orig, literacy, school |
| 5 | Labor status | minlaborage, icls_v, lstatus |
| 6 | LAB main job | empstat, ocusec, contract, firmsize_l, firmsize_u, whours, unempldur_l, unempldur_u, nlfreason, potential_lf, underemployment |
| 7 | Industry agent | isic_version, industry_orig, industrycat_isic, industrycat10 |
| 8 | Occupation agent | isco_version, occup_orig, occup_isco, occup |
| 9 | Wage agent | wage_no_compen, then unitwage |

Owner, 2026-09-30:
- "we need a separate agent for isic-version and isic, industrycat... and
  the isco-version and isco, occupisco, all the occupations."
- "wage_no_compen and unitwage should be last... and be separate. lets call
  it wage agent."
- DEM runs before GEO, because the household fill of GEO uses the household
  head from the approved relationharm: "Yes add that into build B".
  The household-head rule moved to build D (section 4, 2026-09-30). DEM
  stays before GEO in the run order, because the order does no harm and D
  needs it.

Each agent runs a find session, then a fill session, then one card per
variable. The run makes one pass through all cards, and the owner decides
each card as it comes (confirmed 2026-09-30: "yes").

## 4. The rulings by topic

**Code-built variables**
- The six folder constants are filled by code from the folder names, with
  one summary card and one approval: "Yes, I think that can be done
  deterministically. Yes, lets have one approval for all of them."
- hhid and pid are built by code from the unique-key roles that
  harmonization-prep found (household, person line, period): "We already
  have the unique keys in harmonization-prep right? Maybe we can utilize
  that." The period goes into hhid for now: "Yes it should go for now for
  hhid". Example: hhid = DiaryID-QuarterNo, pid = hhid-MemberNo, each part
  padded to its widest value, separator "-", then a uniqueness check.
- The hhid contract rule that says the opposite must be changed: for a file
  that pools periods, add the period to hhid.

**Survey dates**
- Owner, 2026-09-30: "year is the survey start date, int_year is the
  interview year if the interview date is provided". year is the year in
  which the survey started. int_year is the year of the interview, only
  when the data holds the interview date. Else int_year stays missing.

**Demography**
- Owner, 2026-09-30, on gld#802: "there is no marital age cap, leave it
  missing if children and no marital status". marital has no age cap. A
  child with no marital status stays missing.
- Owner, 2026-09-30, on gld#803: "relationcs should be the same whatever the
  original source variable format is". relationcs is the same as its source,
  whatever the storage of the source (a number or text).

**Codes and labels in the fill**
- When a source column has no value labels, the fill takes the meaning of
  each code from the printed options of its question (the code map), and
  the card shows that label with its question. Owner, 2026-09-30: "yes, we
  should use the label that was extracted from the questionnaire, done by
  the fill step."
- A code that no document explains stays missing: "lets just mention to
  leave that missing".
- When a column clearly matches the variable but its codes cannot be read,
  the card flags it. Owner, 2026-09-30: "Lets say there is a clear variable
  label match but the labels are unknown, then we just flag that in the
  card... This is a highly plausible variable but the codes cannot be
  interpreted. We have the spawn agent feature that the human can use to
  derive that.. Sometimes there is an external crosswalk that need to be
  used that the human needs to look for".

**Household-level variables**
- subnatid1 and urban are coded at the household level: "if the same member
  dont have it then we should impute it." A member with no value takes the
  household's one value. A household whose members hold two values is not
  filled, and the card counts it.
- Owner, 2026-09-30: "ok i think we should just get the household head's
  location and fill it with that?" and "Yes add that into build B". When
  the members of a household hold two or more values, each blank member
  takes the value of the household head. A member's own value never
  changes. When the household has no head, two heads, or a head with no
  value, the blank members stay blank, and the card counts them. The head
  comes from the approved relationharm.
- This household-head rule moved from build B2 to build D. Owner,
  2026-09-30: "same thing with the urban filling, when there is missing and
  there is inconsistency within the household (bec when building taht we
  dont have hhid defined yet), lets also move that to D." The household
  fill of build A stays as it is.
- The household checks of relationcs and relationharm also wait for build
  D, because hhid does not exist before build B2. Owner, 2026-09-30: "can
  we move the household checks of relationharm to build D?" In B1 these
  checks do not run and do not block the card. The card shows one review
  line: "The household checks wait for build D."

**Variables that wait for build D**
- Owner, 2026-09-30: "Yes lets just do Option B." Build B1 holds back
  nlfreason, potential_lf, underemployment and hsize. It makes no model
  call for them and shows no card. The summary line at the end names them
  as "waiting for build D". The first run after D codes them.
- If the model proposes a construction that cannot run yet for another
  variable, that variable gets an unresolved card with the reason.

**nlfreason (build D)**
- Owner, 2026-09-30: "nlfreason should just look at the code to understand
  from the questionnaire and dataset which questions asks why not looking
  for work, and why not available to work, those are two separate
  questions often, but start with why not available to work, if those
  people who are available to work are not looking for work, then we go
  and see what their reason was and fill that out. But among the outside
  the LF, we should start first with the reason why not available to work,
  then work back towards why not looking for work for those who reported
  available to work"
- nlfreason applies to the people outside the labor force. The agent finds
  two questions in the questionnaire and the data: the reason for no
  availability and the reason for no job search.
- The agent codes the reason for no availability first. For a person who
  is available to work but did not look for work, it codes the reason for
  no job search.

**Version constants**
- Each version constant goes with its classification variable, on one card,
  and [c] shows the code of both: "the version constants should be in
  industrycat_isic, etc... wherever they are... so when we show the code, we
  show the code for isic_version, industrycat_isic as well." The pairs are
  isic_version with industrycat_isic, isco_version with occup_isco, and
  icls_v with lstatus.

**Classification codes: the two-digit rule for now**
- Owner, 2026-09-30: "there are some cases where a crosswalk is needed, but
  we can simplify the process and take the first two digit of the industry
  and occupation code, and that's fine if lets say codes go from 1 to 98 or
  100 to 9800 or 0101 to 9811 whatever... because we can recode that to 0100
  to 9800. Lets just do that for now for as long as the first two digits
  recode match the isic... So in a way the isic and isco agents should have
  access to the isco and isic codes."
- When a source code needs a crosswalk to reach ISIC or ISCO, the agent
  uses the two-digit level for now: pad the code on the left to its full
  width, take the first two digits, and add "00".
- Every output code must exist in the official list for the declared
  version. The card reports unmatched codes.
- The industry and occupation agents get the official code lists and a tool
  that tests code formats against them. The lists are
  `isic_codes.txt` and `isco_codes.txt`, the GLD quality-check lists (GLD
  repository, Support/D - Q Checks/Single survey checks/Helper_programs_1.5);
  our copy is on the branch feat/variable-domain-tools, commit 7ff875e, at
  Codes/harmonization/variable_checks/resources/. The spelling of ISIC 3.1 is
  `isic_3.1` (GLD manual, Survey & ID module).
- The tool and the lists are in `Codes/tools`. The tool is
  `analyze_gld_classification` in `Codes/tools/classifications.py`. The
  lists are in `Codes/tools/resources`, byte-identical to the GLD lists
  (worldbank/gld main, commit 43433bb). The tool never downloads a list.
- Every format pads the code on the left to its full width first. The
  width comes from the documentation, for example 4 for NACE Rev.2 or
  ISCO-08. Without it, the tool uses the length of the longest code and
  warns when the pad direction decides the division of a code. Owner,
  2026-09-30: "Yes the flaw about first2 needs fixes."
- The industry and occupation agents get the tool in build B2.
- The crosswalk step comes later.
- A full match sets the version, for isic_version and isco_version. Owner,
  2026-09-30: "Yes, a full match of the codes set isic_version", and for
  isco_version: "Yes, if full match for two version, lets say 100% match for
  isic3 and isic 3.1, just use the earlier version." When the codes fully
  match two versions, the run uses the earlier version.
- The card of industrycat_isic and occup_isco shows the rule in one line,
  the version with its match share, and only the codes that match no list.
  It does not list every stored code. Owner, 2026-09-30: "Why do we need to
  see the codes for industry and occupation?" and then "Yes".
- When the documentation gives no code width, the tool takes it from the
  data: the length of the longest code. The owner asked "it can determine
  the code width from the data right?" The tool does this today
  (width_source "inferred") and warns when the pad direction decides the
  division of a code. No other tool is needed.
- ISIC sections P (education) and Q (human health and social work) go to
  industrycat10 = 10: "Then yes it should be 10".

**Weights and benchmarks (build D)**
- The weighted column shows weighted shares: "weighted shares". It uses the
  GLD weight, not weight_q: "weight for the weighted column because we're
  reporting annual".
- The lstatus card shows the weighted employment rate and unemployment
  rate next to WDI and ILOSTAT from benchmarks.json. Owner, 2026-09-30:
  "Yes lets add that as well the employment and unemployment rate, we
  compare it with WDI and ILOSTAT".

**Weights**
- "everything after weight, we should give weighted": after the weight is
  approved, every later card adds weighted shares.
- The weight card compares the sum of the weights with the population.
  Owner, 2026-09-30: "Yes lets add that population" and "Yes agree with
  the sum for each period". The benchmark step also fetches the WDI total
  population (SP.POP.TOTL). The card shows the sum for the whole file and,
  for a file that pools periods (quarters or waves), the sum for each
  period. Each sum shows next to the population, with the ratio.

**Checker lines**
- Remove the two review lines "geography codes" and "geography
  representativeness", which show on every GEO card: "Yes, remove that its
  useless" (2026-09-30).

**Cards**: see CARD-RULES.md. The rulings below from 2026-09-30 are in
CARD-RULES.md sections 3 and 4:
- firmsize_l and firmsize_u form their own band (the survey's lower-upper
  pairs with counts): "firmsize_l and _u jointly create the band btw, so we
  dont need a predefined band for that unlike in others, age, hsize hours."
  The same holds for unempldur_l and unempldur_u: "Yes same case for
  unempldur_l and _u."
- When a survey records an exact number, and for wage_no_compen, the card
  shows predefined bands where they exist and the summary statistics mean,
  median, min, max and SD: "yes, lets have pre-defined bands, or maybe just
  do summary statistics... mean median min max SD", and "same thing for
  wage_no_compen because units are different". Min and max are one
  person's value each; the owner approved them as an exception to the data
  rule on 2026-09-30: "min and max".
- The version pairs above show on one card.

## 5. The builds

| Build | Status | Contents |
|---|---|---|
| A. Household fill | Landed (f27a5e3) | The household fill for subnatid1 and urban; the universe rule on every card; subnatidsurvey deferred |
| B1. The run loop | Built on branch feat/run-loop (hash: pending); waits for the verifier and the free simulation | One command runs the 9 agents in order, each with a find and a fill, then one card per variable in one pass; the agent table of section 3 (the version constants go with their agents); labor status inside the loop, on its route path; approved results passed to later agents (for example lstatus sets the LAB universe); the deferrals above (51 coded, 4 automatic, 18 deferred); the four variables that wait for D get no model call, and the summary line names them; the unresolved card for a variable with no source, or with a proposal that needs a construction that cannot run yet; the codes and labels rules above (the card shows the label from the code map; a code that no document explains stays missing; a flag for a clear column whose codes cannot be read); the two geography checker lines removed; only the four constructions that run today (keep a GLD column, copy, recode, fixed value) |
| B2. The new constructions | After B1 | SUR by code (the six constants on one card, hhid and pid from the prep keys on one card, the hhid contract rule); the ID join and date strategies; the weight card (the sum for the whole file and for each period, next to the WDI total population); the automatic variables; the whole numbers card (the bands, and the mean, median, min, max and SD; owner, 2026-09-30: "Yes, move the whole number card to B2."); the two-digit rule, the code lists and the tool for the industry and occupation agents, with the check that every output code is in the list; the full-match rule for the versions (the earlier version when two match fully); industrycat10 and occup derived by code from the approved detailed codes (the section letters of each ISIC version, P and Q to 10), the model's broad map only when no detailed code exists, and the count of disagreements with a broad column on the card; the short classification card |
| D. The harder constructions | Later | Routes for any variable (nlfreason, potential_lf, underemployment; nlfreason codes the reason for no availability first, then the reason for no job search); calculations (hsize per household); the household head's value for the blank members of a household with two values (moved from B2); the household checks of relationcs and relationharm; the version pairs on one card; the crosswalk step; the weighted column (weighted shares, with the GLD weight); the WDI and ILOSTAT employment and unemployment rates on the lstatus card |

Owner, 2026-09-30: "Yes split it into B1 and B2". B1 gives the whole-survey
run in the console first. Each part of B2 turns some unresolved cards into
real cards.

Each build is one planner, one plan check, one builder and one verifier, and
it ends on the verifier. After B1, after B2 and after D, a free simulation runs the
whole test survey before any paid run.

## 6. Other work

- The ISIC study of 50 GLD surveys: the pilot on 3 surveys is done. Four
  schema changes and the list of 50 surveys wait for the owner's approval.

## 7. Open questions

1. Settled: hold the four variables back until D ("Yes lets just do Option B").
2. Settled: one pass through all cards ("yes").
3. Settled: min and max on the summary-statistics cards ("min and max").
4. The ISIC study: approve the four schema changes and then the survey list.
