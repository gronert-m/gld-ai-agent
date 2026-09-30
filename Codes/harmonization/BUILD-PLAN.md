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
| 2 | GEO | subnatid1, urban |
| 3 | DEM | age, hsize, male, marital, relationcs, relationharm |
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

**Household-level variables**
- subnatid1 and urban are coded at the household level: "if the same member
  dont have it then we should impute it." A member with no value takes the
  household's one value. A household whose members hold two values is not
  filled, and the card counts it.

**Variables that wait for build D**
- Owner, 2026-09-30: "Yes lets just do Option B." Build B holds back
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
- The industry and occupation agents get the tool in build B.
- The crosswalk step comes later.

**Weights**
- "everything after weight, we should give weighted": after the weight is
  approved, every later card adds weighted shares.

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
| B. The whole-survey run | Next | All 9 agents in order, each with a find and a fill; approved results feed later sections (for example lstatus sets the LAB universe); every variable gets a card, except the four that wait for D (nlfreason, potential_lf, underemployment, hsize), which the summary line names; a variable whose proposal needs a construction that cannot run yet gets an unresolved card with the reason; the automatic variables; SUR by code (constants, hhid, pid), the ID join and date strategies, the weight card; the deferrals above; the two-digit rule and the code lists for the industry and occupation agents |
| D. The harder constructions | Later | Routes for any variable (nlfreason, potential_lf, underemployment; nlfreason codes the reason for no availability first, then the reason for no job search); calculations (hsize per household); the band and summary-statistics cards; the version pairs on one card; the crosswalk step; the weighted column |

Each build is one planner, one plan check, one builder and one verifier, and
it ends on the verifier. After B and after D, a free simulation runs the
whole test survey before any paid run.

## 6. Other work

- The ISIC study of 50 GLD surveys: the pilot on 3 surveys is done. Four
  schema changes and the list of 50 surveys wait for the owner's approval.

## 7. Open questions

1. Settled: hold the four variables back until D ("Yes lets just do Option B").
2. Settled: one pass through all cards ("yes").
3. Settled: min and max on the summary-statistics cards ("min and max").
4. The ISIC study: approve the four schema changes and then the survey list.
