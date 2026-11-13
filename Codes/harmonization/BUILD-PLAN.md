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

CHANGED (2026-11-12, section 10): the owner restored the second job and added
a tenth agent, Secondary activity, after the wage agent: "I want another find
and fill a section after wage for secondary activity" and "whatever I said
about second job variables, forget about that." Now 62 variables are coded, 6
automatic variables are computed by code (industrycat4_2 and occup_skill_2
too), and 7 variables are deferred. The catalog total is 75, because
wage_no_compen_2 and unitwage_2 are new.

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
| 10 | Secondary activity (from 2026-11-12) | empstat_2, ocusec_2, whours_2, industry_orig_2, industrycat_isic_2, industrycat10_2, occup_orig_2, occup_isco_2, occup_2, wage_no_compen_2, unitwage_2 |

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

The labor-status agent follows the same path since 2026-10-05 (option B).
Owner: "move lstatus onto the normal LS fill with the coming routes". With
a document, its find is the questionnaire read, and code builds the find
from the extract. With no document, its find is the model find from the
column index. One fill gives minlaborage, lstatus and icls_v. Code keeps
the labor-age rule and its wait, the provided comparison, the labor
universe, the routing-only approval with its free copy, and the row-unit
gate of lstatus. The lstatus session, its own page and its own payload
are gone.

The find covers only the variables that go to the model (the find
variables, from 2026-10-04). The variables that code builds with no model
call leave it: the six folder constants that fit, hhid and pid with a clear
prep key, hsize and the two versions. Owner, 2026-10-04: "Ok make sure that
the find also does not happen for the 8 of the 14 SUR variables... that
indeed doesnt make sense!"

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
- subnatid1 follows the rule "code - name" (2026-10-05). A run gave
  "Western" where the earlier runs gave "1 - Western", and the owner
  approved the rule: "ok add it in the next things to do". When the source
  column has codes with names, the value is "<code> - <name>". The agent
  chooses the source column and the construction, and code writes the text
  from the stored code and its label. The documented code width and its
  leading zeros stay. The value is code-only only when the source has no
  names, and name-only only when the source has no codes. A code column
  with no names and a separate name column cannot be joined yet: the agent
  copies the code column and names the name column in a limitation.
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
- Build D2a (2026-10-04) codes them: hsize in DEM, the other three in JOB.
  The waiting list is empty, and the summary line has no waiting line.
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
- CHANGED 2026-10-01: when only leading zeros are missing, the agent keeps
  every digit with the operation `pad_full` (the full-detail rule, R1 in
  "The rulings of 2026-10-01" below). The two-digit rule stays for codes
  that need a crosswalk.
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
  match two versions, the run uses the earlier version. CHANGED
  2026-10-01: the documented version wins (R2). The full match decides
  only when no checked document names the version.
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

**The rulings of 2026-10-01 (build B3)**
- The short fixes F1 to F5. Owner: "On the short-fix: yes do them". A
  recode that keeps an unlisted code ends its LOGIC with "otherwise -> keep
  the source code" (F1). The review line `metadata_value` shows only on
  `isic_version` and `isco_version`, where its text applies (F2). A new
  approval of the detailed parent makes `industrycat10`, `isic_version`,
  `occup` and `isco_version` stale through the pin in result.json, with no
  code change (F3). The fill prompt asks for every digit level of a numeric
  classification code, and for a question as the evidence of a fixed value
  (F4). The summary line says "18 deferred by the plan", and a card says
  "1 row", "1 code" and "fully matches" (F5).
- R1, the full-detail rule. Owner: "Yes, they should keep to 4 digits, if
  only the 0 is missing in the beginning, and everything matches then lets
  keep it to four digits." The operation `pad_full` pads the code on the
  left to the width and keeps every digit. The agent uses it when every
  padded code is in the code list of the version, because then only leading
  zeros were lost. The two-digit rule stays for codes that need a crosswalk
  (for example NACE codes against ISIC Rev. 4).
- R2, the documented version. Owner: "Yes, the documented version wins!" A
  version with checked evidence (a questionnaire quote or a column label
  that the runtime finds in the text) is the version. The full-match rule
  decides only when no checked document names a version, and the earlier
  version breaks a tie only then. When a full match gives another version,
  the card flags it and keeps the documented version.
- R4, the codes of a period key. Owner: "Yes". The payload shows the codes
  and labels of a key column whose prep role is period (for example
  QuarterNo), and the cross-tab tool accepts it. The other key columns
  (household, person line) stay hidden. `wave` stays first in SUR.
- R6, the numbers in the saved payloads. Owner: "Keep". The saved payloads
  keep the min, max and mean of each numeric column. This is the same
  exception as the summary statistics on the cards ("min and max",
  2026-09-30). A row key that is not a period key keeps no numeric summary.
- R7, the classification tool. Owner: "Yes it should accept only industry
  and occupation..." The tool `analyze_gld_classification` accepts only a
  column that the find shortlisted for `industry_orig`, `industrycat_isic`,
  `industrycat10`, `occup_orig`, `occup_isco` or `occup`. Any other column
  gets a refusal with the reason.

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

**Wages (the GLD wage guidance, as the owner summarized it on 2026-10-01)**
- Use the exact reported cash wage when available.
- For a range with no exact amount, estimate from the exact wages of
  comparable workers (same occupation or industry), not the midpoint, when
  such workers exist (build D). With no exact wages in the survey, use the
  midpoint, and the lower bound of the open top band (B4).
- Keep wage_no_compen and unitwage together, so that the amount and the
  period agree. Preserve a provided wage variable for comparison.
- For the self-employed, use documented net revenue or the salary taken from
  the business. Non-paid employees get wage_no_compen = 0. In-kind pay goes
  into wage_total, not wage_no_compen.

## 5. The builds

| Build | Status | Contents |
|---|---|---|
| A. Household fill | Landed (f27a5e3) | The household fill for subnatid1 and urban; the universe rule on every card; subnatidsurvey deferred |
| B1. The run loop | Landed (6b5c8e0) | One command runs the 9 agents in order, each with a find and a fill, then one card per variable in one pass; the agent table of section 3 (the version constants go with their agents); labor status inside the loop, on its route path; approved results passed to later agents (for example lstatus sets the LAB universe); the deferrals above (51 coded, 4 automatic, 18 deferred); the four variables that wait for D get no model call, and the summary line names them; the unresolved card for a variable with no source, or with a proposal that needs a construction that cannot run yet; the codes and labels rules above (the card shows the label from the code map; a code that no document explains stays missing; a flag for a clear column whose codes cannot be read); the two geography checker lines removed; only the four constructions that run today (keep a GLD column, copy, recode, fixed value) |
| B2. The new constructions | Landed (ad1e94c) | SUR by code (the six constants on one card, hhid and pid from the prep keys on one card, the hhid contract rule); the ID join and date strategies; the weight card (the sum for the whole file and for each period, next to the WDI total population); the automatic variables; the whole numbers card (the bands, and the mean, median, min, max and SD; owner, 2026-09-30: "Yes, move the whole number card to B2."); the two-digit rule, the code lists and the tool for the industry and occupation agents, with the check that every output code is in the list; the full-match rule for the versions (the earlier version when two match fully); industrycat10 and occup derived by code from the approved detailed codes (the section letters of each ISIC version, P and Q to 10), the model's broad map only when no detailed code exists, and the count of disagreements with a broad column on the card; the short classification card |
| B3. The rulings of 1 October | Landed (5583455) | the short fixes F1 to F5; pad_full and its Python-Stata parity (R1); the documented version wins (R2); the codes of a period key (R4); the payload numbers kept (R6); the classification tool limited to industry and occupation columns (R7) |
| P1. A survey delivered as one Stata file | Landed (4a16a95) | a one-dataset plan: the master with its key and no step; Stata runs it after the typed yes and prep saves assembled.dta (owner, 2026-10-01: "Yes! please prioritize that one... thats super important") |
| B4a. Stopping, resuming and reading | Landed (bf9f718) | items 1 to 12 of SPEC.md part B4a: the resume prompt, gateway errors, no silent rebuild, Office owner files, not looked at, the questionnaire checker, no crosswalk candidates, and the cheaper reads (the layout extract, the file search, one read per part, the read budget) |
| B4b. The cards, the [s] conversation and the rules | Landed (e5c90ee) | items 13 to 28 of SPEC.md part B4b: the CHECKER block leaves the card, the source label on every recode row, the card display (magenta labels, blue again from build T, a line between blocks, the variable label in codes used, the whole interpretation and chain), the request log names the variables, the last-request notice; the weight rule, the wage bands, ed_mod_age, the scope rule, the icls_v rule, a limit of 10 requests; the [s] conversation |
| B4b fix. The faults of the B4b simulation | Landed (c8b8a13) | band_midpoint accepts empstat in its dependencies; the answered-anyway count reads only the value columns; the request maximum on a resumed plan page; whole column names on the lstatus card |
| R. One readiness rule and copy_file | Landed (fe0a243) | the readiness chat, prep and the readiness closing ask one rule; a data waiver does not count, and the chat offers Data/Archive for any file type; unfiled documents stop prep; no questionnaire is a flag; copy_file with warnings; the converter's .names.json is not a dataset |
| L. The column index in the lstatus opening | Landed (db938bc) | the lstatus opening carries the 5-field column index in place of the 22-field column list; the agent reads full profiles with read_column_profiles |
| G. The gateway sign-in | Landed (b41d385) | App or Desktop at every launch, with the network warning; credentials in ~/.gld-readiness/credentials.env; the model stays gpt-5.6-sol |
| F. Prep's label fill on every document | Landed (9d3434c) | variable labels only; .pdf, .xls, .xlsx, .csv, .txt and .docx in Doc/Questionnaires and Doc/Technical, fetched on demand; the read log questionnaire-reads.jsonl; exact labels first; a data-export table asks once; labelled codes only; the bulk rule; a failed batch keeps the others |
| U. The agent follow-ups | Landed (0eee460) | the checks run again after an agent change; prep's courtesy check; no questionnaire and a scanned questionnaire are flags; write_readme for every agent; the [s] colors, rendered reply, one-message stop and direct instructions; short text results tabulated; a value outside the GLD domain is a flag; the age cap of 200 (VAR-age.md pinned) |
| I. The readiness items of 2 October | Landed (9596fd4) | Data/Original/Archive and Data/Stata/Archive; optional label proposals (15 names, then a question); the stored-as-text note; the planning agent's file and assembly tools in its first tier; write_readme warnings in place of refusals |
| H. harmonization --fresh | Landed (1d684d5) | set the saved run aside to Work/harmonization/archive/<date-time>/ after a typed yes; --section <AGENT> --fresh; the "start fresh" answer at the resume prompt |
| J. Document access | Landed (8e1e698) | a document list with free facts in place of attached PDFs above 25 pages (GLD_ATTACH_MAX_PAGES); pages read as text, or as an image when the text is missing; search folds Unicode forms and spaced letters and reads each page once per session; the questionnaire log and its index; DDI .xml read by code before the PDF made from it; a data-export Technical file only after a yes; saved work stays valid |
| K. Lighter checks | Landed (689ad76) | a value outside the universe, more than 10 provided-variable disagreements in a group and the plausibility checks give a review with counts; one proposal line from the submission receipt; no second computation in the run (an outside executor keeps it); every observed source category in LOGIC; the lstatus contract and prompt state the review rule (LS rebuilds once) |
| E. Escape stops one message | Landed (c0ec859) | in the [s] conversation, Escape stops one message and Ctrl-C stops the run (owner, 2026-10-02: "can we not use control C to stop one message can we use escape?"); the key watcher (msvcrt on Windows, termios on a Mac); the request runs in a worker thread, and a late reply changes nothing; the arrow and function keys do not cut |
| T. Blue labels and short card titles | Landed (9899792) | the block labels are the blue of the title box again (owner, 2026-10-02: "no i like the blue"); the box "GLD HARMONIZATION · <survey>" shows once, before the first card of a command, and each card title is "<template name> (<agent>) <k>/<n> · <variable>" with the section names of the do-file template (owner: "Ys the so file trmplate names"); one fact a line (owner: "Card universe line two lines yes"); the card cuts of option C6: no questionnaire rows in SOURCE, no "proposal: proposed" line, no zero not-asked lines when the universe is everyone (owner: "Yes to the four options in screen report") |
| D1. One household head | Landed (710b472) | code gives each household exactly one head after the relationharm mapping: the spouse, else a known sex and age first, then male, then older, then the lowest pid, and extra heads get 5 (owner, 2026-10-02: "there should be one household head"); the same rule in Python, the checker and Stata; the head counts on the card; a parent-in-law and a foster child map to 5; VAR-relationharm.md pinned (DEM rebuilds once) |
| W. The benchmarks | Landed (1d4bf07) | the run asks the benchmark fetch question when the population is missing; the nearest year within 5 years; lookup_benchmark for the fills, lstatus and [s] (3 lookups a variable, cached); compute_shares and compare_with_report for educat7, the report before WDI, and the COMPARE block (owner: "we need to give the agent a WDI agent tool") |
| S. The vertical screens of readiness and prep | Landed (6071f77) | one block a step with a blue label (the card blue), one fact a line, one verdict with numbered items; convert, archive or the data agent for each file; the agent questions say "Type yes to open it"; the billable label line and the 15-name preview; back at a question; GLD_SCREEN=long keeps the old screens (owner: "i like how we organized the harmonization console, maybe we can align") |
| D1 ruling. One code for parents and parents-in-law | Landed (16821c3) | a source code that holds both the head's own parents and the parents-in-law maps to 5 (other relatives), because the data cannot separate them; a code with only the head's own parents stays 4; the relationharm contract changes, so DEM rebuilds once (owner, 2026-10-03: "Geo code 5, parents-in-law should be others") |
| X. The find hotfix | Landed (600b290) | the find and the LS read are saved at acceptance, and a later failure keeps them; a saved find fills the find_failed cards in the next run; [s] never starts a find or a read (owner, 2026-10-03: "when i spawned an agent, it just started readin g the questionnaire files and started doing the find again? Thats wrong"); "check" and "find" are not look-up words; the check and the questionnaire log fold each text once, and the live line counts the items; one last request before a stall stop; the gateway wait line and a time limit of 180 seconds; one server retry for each request; the reason line of a failed find |
| C. The comparison on request | Landed (83a018c) | in [s], a message with compare or benchmark gets the comparison tools and no submit tool, and a message that names a source gets them too; search_ilostat and search_wdi on catalogues that the run downloads once; lookup_benchmark for any annual ILOSTAT series with sex, classif1 and classif2; compute_shares for chosen codes, an age group and a sex; record_comparison and the COMPARE block on every card with rows, with a year flag; a note with compare on the lstatus card; no lookup question; the fetch question again after a failed fetch and after --fresh (owner, 2026-10-03: "Yes, we need that, not just for ILOSTAT, but also for WDI and the official report") |
| Q. The retry question | Landed (e0a0665) | the start check asks, after the benchmark questions and before the first paid step, whether to run a failed find again: each agent whose current find_failed cards have no decision and whose find has no saved result for the current payload, with the reason of its card, one billable line and "Type yes to run these finds again (Enter skips):"; a yes runs the find one time and the fill gives the cards; Enter runs nothing and keeps the cards; --section limits the list to its agent; --plan-only shows the list and asks nothing (owner, 2026-10-03: "yes" to "should a run ask 'The DEM find failed. Run it again? (billable)' at the start, so a failed find can be retried without --fresh?") |
| D1 list. The head rule before and after, and the household list | Landed (c13e968) | the NUMBERS table of the relationharm card has the counts before and after the head rule; household-heads.csv in the attempt folder has one row (hhid, pid, before, after, reason) for each person that the rule changed or flagged; result.json keeps the counts and the SHA-256 of the file, never a row; the card names the file and its row count, never an id; household_guard.py refuses the file by its name and by its header line in each tool that the model can call (owner, 2026-10-03: "the household id should he stored somewhere but not in the output bec its too long but if i pull it up i should be able to see the hhid.") |
| W2. The ILOSTAT population | Landed (1fb3956) | when WDI gives no population within 5 years of the survey year, the fetch takes it from ILOSTAT (UN estimates): POP_2WAP_SEX_AGE_NB_A for the population aged 15 and over, and that value plus CLD_2POP_SEX_AGE_NB_A (age 0 to 14) for the total population; WDI stays first and a WDI value is never replaced; benchmarks.json names the source and the year of each population; the weight card names the source; one dim line under the fetch line (owner, 2026-10-03: "Yes. take it from ILOSTAT") |
| D2b. The version pairs on one card, and the crosswalk step | Landed (64d7397) | isic_version on the card of industrycat_isic and isco_version on the card of occup_isco, with one decision for both; a version that code cannot set keeps its own unresolved card; the do-file keeps both blocks; the operation crosswalk with three bundled tables (NACE Rev. 2 and ISIC Rev. 3.1 to ISIC Rev. 4 from UNSD, ISCO-88 to ISCO-08 from the GLD copy of the ILO table), the split rule "unresolved", a recode list in Stata, the crosswalk counts on the card, and the version of the table; a national classification gives an unresolved card with its reason; the policies of industrycat_isic and occup_isco list the operation, so IND and OCC rebuild once (paid) (owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important") |
| D2a. nlfreason, potential_lf, underemployment and hsize | Landed (5240c3b; route table b156cdb; rule check 8ab8b95; VAR pages 4344be4 and b5def2c; check fixes 8d45ab0 and b68654f) | items 1 and 2 of section D: the three labor variables in JOB with routes (when the find marks them "several questions", as the routes build says) and the owner's rules as User decision statements (potential_lf: searched but not available, or available but did not search; underemployment: the wish alone; nlfreason: the availability reason first), the check blank_part, the rule line on each card; hsize counted by code from the approved hhid (household_count, every person record counts) with the households by size on its card; the waiting list is empty; DEM and JOB rebuild once (owner, 2026-10-04: "1 2 6 7... I think pretty much they are all important") |
| X2. The find variables | Landed (5537c27; check fixes 12ff307, 26f0de3 and 80cf181) | the find of each agent covers only the variables that go to the model: the six folder constants that fit, hhid and pid with a clear prep key, hsize and isic_version and isco_version leave it, because code builds them and no code reads their find entry; the brief, the output schema and the check name only the find variables, and the saved find lists them; a saved find of before still loads with no request; a variable that goes to the model and that the saved find does not cover gets an entry with no question, and no new find runs; an agent with no find variable makes no find request; the find check drops an entry for a variable of the agent that is not in the brief, with one dim line, and accepts the rest (owner, 2026-10-04: "Ok make sure that the find also does not happen for the 8 of the 14 SUR variables... that indeed doesnt make sense!") |
| O. Labor status on the normal path (option B) | Landed (899e49d; check round 1 6c0a6c2) | lstatus joins the LS find and fill (owner: "move lstatus onto the normal LS fill with the coming routes"); the find from the extract with a document, the model find from the column index with no document; the minlaborage card with the data minimum and "no document states a minimum age"; the lstatus routes take the data chain; the saved extract of the old LAB payload replays for free; with no LS payload, any saved lstatus attempt of the old LAB payload (a decision, a proposal with no decision or a failed attempt) gets the rebuild question (check round 1); the lstatus session, its prompt, its page and lstatus_pilot.py are gone, and its shared helpers moved to run_common.py; the LS rules of the prompts are LS section passages |
| S. subnatid1 as "<code> - <name>" | Landed (5699d55) | the code - name rule as a User decision of the subnatid1 contract (owner, 2026-10-05: "ok add it in the next things to do"); code writes the target of each row of a subnatid1 recode from the stored code and its label, with the documented width; a recode that groups codes and a row that maps a code to another code stay; a copy of a code column with a value label for every observed code is refused with a repair; GEO rebuilds once (paid); later: an operation that joins a code column and a separate name column |
| M. The minimum ages from the data | Landed (024e274) | when the documents state no minimum age after one look, the agent names the column and code sets minlaborage to the youngest approved age with an answer to the first question of the labour module, and ed_mod_age to the youngest approved age with an answer to the school attendance question (never attainment); the code-only operation data_minimum computes it in Python and in Stata from the approved age; the card says "from the data" with the three youngest ages, [a] approves it and [s] can give a documented age; a documented age wins and the data minimum stays a cross-check with its flag; with no column or no approved age the card stays unresolved and says why; the labor-age rule and the education universe of the do-file read the approved value; the look_once and data_minimum statements of the two contracts (and the attendance_age statement of ed_mod_age) follow the decision, so LS and EDU rebuild once (owner, 2026-10-05: "we just look at the minimum value where the education or labor questona are non missing", and the choice "Use the data minimum") |
| N. The number routes | Landed (ab23fc5) | the second step of "Two steps" after the hotfix of the strategy list (bb2b593): firmsize_l, firmsize_u and wage_no_compen are route variables (schema_catalog.NUMBER_ROUTE_VARIABLES); a route gives a fixed number or the value of a route column (assign.source_id, a raw_answer number column), and the expression form of their route assign is gone; they share the route walk, the classify-first rule, the chain from the data and the strategy list of the category variables; the executor, the Stata block (readable and compiled), the checker replay and the route card with the numbers of a number, the rows of a route column with blank values and the pair table of firmsize_u; a value outside the domain is a flag with its count, never a fail; the output schemas of the three changed, so JOB and WAGE rebuild once (paid) (owner, 2026-10-05: "we should dadd that fo rall variables taht allow multi_question_construction", and the choice "Two steps"); later: a route that gives a blank, for the open top band of firmsize_u (its people show as "no route fits" with a flag now) |
| N2. The arithmetic operation | Built (hash pending) | whours, unempldur_l, unempldur_u and wage_no_compen may use the operation arithmetic: a formula of ten node forms (column, number, add, subtract, multiply, divide, minimum, maximum, round, floor), a blank rule for each column (zero or blank), a declared missing code that always gives a blank, a row with every formula column blank that stays blank, a division by 0 and a value above the largest Stata number that give a blank; the Python half, the Stata half and the parity proof on byte, int, long, float and double columns; the narrowed schema check that points the repair into the formula; the formula and the blank rule in LOGIC and the count lines under Blank; the old expression form leaves the four output schemas (age keeps it); JOB and WAGE rebuild once (paid) (owner, 2026-10-08: "We should expouse artihmetic operations for the variables involving numbers, like wage, like unempldur_l, whours. etc...", and the choices "Ten parts" and "Per column, codes blank"); later: step B (a formula inside a number route), the lookup node of a unit column, a wage formula that converts the period, and the card flags of the spec's later list |
| N3. Shared numeric arithmetic | Built (hash pending) | Arithmetic is derived from each active numeric output type, including integer and numeric-category targets; no variable-name allowlist. The initial agent and card conversation use the same capability. Category and labor-status execution, saved counts and cards support formulas; labor-age and GLD output checks remain. Age retains its legacy date-expression schema separately. Existing payloads refresh through the normal rebuild prompt. Owner, 2026-10-14: "Ok no lets not have that restriction". |
| Y. harmonize-compare, part A | Built (hash pending) | the free command `harmonize-compare "<survey 1>" "<survey 2>"` (design steps 1 to 3, after the skeptic's review): the raw comparison with the match codes SS, SR, NS, NN and DR and the change codes C1 to C5, the datasets paired by name stem, the test for each code, E only for the expected pattern, the do-file reader (blocks, later lines, helpers, ranges, lookups), the reuse classes with their reasons, the partners, plan.json, comparison.json and report.md in Work/harmonization/reuse of the new year, and the launchers; every card source is agent or built_by_code (owner, 2026-10-06: "i also want to create a command called harmonize-compare [survey 1] [survey 2]... it only needs the one that are not recyclable") |
| Z. harmonize-compare, part B | Built (hash pending) | the reused cards for the safe forms only: the translator of a constant, a direct copy, or a recode or chain of one raw input whose scope reads only GLD variables, with Stata's rule for missing values; the fidelity gate on the reference rows (99.9% equal rows, or the variable goes to its agent); no reused card for a variable that needs questionnaire evidence from its agent; in the run, the origin `reused` after the code attempts and before the pre-pass, out of the find and the fill, with [a] [s] [k] [c] and "waits for"; the check of an out-of-date plan; the page and the report name the card source of each reusable variable (owner, 2026-10-06: "it only needs the one that are not recyclable, and it creates the variable cards built by the harmonization from there") |
| Y2. The earlier GLD years | Landed (hash pending, branch feat/earlier-years) | in [s] on every model card, a message that names a year in reach or asks for a do-file, an earlier year or an earlier GLD gets the read-only tool earlier_harmonization (earlier_years.py), and code runs one look-up before the first request: the newest GLD version of that year, the block of the variable with its line numbers, the raw columns (a varlist range expanded, with its count) and the helpers of the block, the raw columns profiled in the data of that year under the gate of the fill (a "keep if Year == 2022" of the do-file counts), and the same names in today's data; at most 8,000 characters, also with many helpers (check round 1); a block whose close marker has no slash ends at the next open marker, and a merge of a tempfile brings its files at its line (check round 1); the varlist of a recode counts also right before "(", a helper shows its in-place recode, and a refusal shows at most 32 characters of a survey argument (check round 2); a refusal lists at most 20 survey names, and every reply and refusal goes through the cap (check round 3); one dim source line under the reply; a repeat call is no progress; such a message with no source is no comparison and asks no token question; the fill never gets the tool; the root is the country folder, or GLD_EARLIER_ROOT (owner, 2026-10-06: "we need to have an agent that can look at previous GLD years for that country, and so if we ask, how did it harmonize in that year, then we can determine... so we can look at the do file, and it can run a variable profile to determine waht the variable is..."); later: the readiness chat with a cap of 6 calls, a full trace of helpers, the whole-year comparison (tool 3), the --earlier-root flag |
| D. The harder constructions | Later | Routes for any variable (nlfreason, potential_lf, underemployment; nlfreason codes the reason for no availability first, then the reason for no job search; landed in D2a); calculations (hsize per household; landed in D2a); the household head's value for the blank members of a household with two values (moved from B2); the household checks of relationcs (relationharm landed in D1); the weighted column (weighted shares, with the GLD weight); the WDI and ILOSTAT employment and unemployment rates on the lstatus card (the version pairs and the crosswalk step landed in D2b) |

Owner, 2026-09-30: "Yes split it into B1 and B2". B1 gives the whole-survey
run in the console first. Each part of B2 turns some unresolved cards into
real cards.

Each build is one planner, one plan check, one builder and one verifier, and
it ends on the verifier. After B1, after B2 and after D, a free simulation runs the
whole test survey before any paid run.

## 6. Other work

- The ISIC study of 50 GLD surveys: the pilot on 3 surveys is done. Four
  schema changes and the list of 50 surveys wait for the owner's approval.
- One readiness rule and the chat's copy_file (branch feat/ready-rule, not
  pushed). The owner asked: "how does the agent know that i am ready to go?
  That should be the same mechanism for the harmonization-prep to know im
  ready for prep". The chat, prep and the readiness closing call
  readiness_rule.decide_readiness. Freshness (the spec's section 3.4) is on
  the later list.

## 7. Open questions

1. Settled: hold the four variables back until D ("Yes lets just do Option B").
2. Settled: one pass through all cards ("yes").
3. Settled: min and max on the summary-statistics cards ("min and max").
4. The ISIC study: parked, "do this later" (2026-10-01).
5. Settled: the annual weight rule ("yes that makes sense", 2026-10-01). See
   section 8, B4 item 1.
6. Settled: the scope rule (decision 5 of 2026-10-01: "yes aprpove"). Built in
   B4b (e5c90ee).
7. Settled: `wage_no_compen` on a survey with only earnings bands: the
   midpoint, and the lower bound of the open top band ("Ok if no exact amount
   then lets impute the wage_no_compen using the midpoint, for the top band,
   just use the minimum"). See section 8, B4 item 2.
8. Settled: the reading of Doc/Technical waits for a later build ("lets leave
   that for a later build").
9. Settled: literacy keeps the GLD rule and does not infer literacy from
   attainment ("i think our current approach makes sense! lets just leave it
   to the user to make those assumptions... i think this is an edge case").
10. Settled: retry a gateway server error once inside the session; stop the
    run on a gateway error in a find (in place of D5); no carry-over of the
    approvals after a code update (the approved defaults, built in B4a,
    bf9f718).
11. Settled: the earlier GLD years (build Y). The owner, 2026-10-06: "So i
    want this to be an overnight run, after the design, please implement
    that so i can test the product tomorrow morning", with "Push after
    checks (Recommended)" and "All, tool 3 last (Recommended)". The build
    takes the recommended answers of the design (earlier-years-DESIGN.md,
    section 6): code looks in the country folder, and GLD_EARLIER_ROOT
    names another folder (no flag yet); the tool lives in [s] on every
    card, and not in the fill; the same survey name is the default, and
    another survey name of the country is listed and used only when the
    person names it; a look-up asks no typed yes, because the reply holds
    at most about 2,000 tokens and adds no request.

## 8. The later builds (compiled 2026-10-01)

### B4, the next build (the owner's rulings are given)

Status: items 0, 4, 6 and 11 landed in B4a (bf9f718). Items 1, 2, 3, 7, 8, 9
and 10 landed in B4b (e5c90ee). Item 5 is not in B4.

0. FIRST: the resume after an interruption. On the laptop, a gateway
   internal server error stopped a run, and the rerun started back at SUR
   instead of where the owner left off (cause under investigation:
   scratchpad/resume500). Owner, 2026-10-01: "The idea is that after
   harmonization, there should be a check if previous runs have been done to
   see where it is left off... then it should ask: continue where you left
   off at [variable]. If no previous run, no need to mention anything..."
   - At the start, code checks the saved run. If one exists, the page names
     the first variable with no decision, in run order, and asks: "Continue
     where you left off at <variable>?" The decided cards replay for free.
   - With no saved run, the page says nothing about it.
   - The owner confirmed later that the rerun went straight to DEM: SUR
     only replayed its approved results for free. So the resume works. The
     live line showed "SUR ..." during the replay, which looked like a
     restart. The replay lines must say that they replay for free.
   - A gateway server error stopped the run at relationharm ("failed
     safely"). The investigation in scratchpad/resume500 reports how the
     runner handles it. The fix (for example one retry of a server error
     before the safe stop) goes here.
   - The owner's rerun began with the relationharm card "the fill gave no
     valid proposal". That is the saved result of the fill that the server
     error interrupted. It blames the model, and the rerun did not try the
     fill again. Fix: a fill that a server error interrupts is saved as
     "interrupted by a server error"; on the rerun, the run repeats that fill
     for the variables with no proposal before it shows a card, and the page
     counts that request.
   - The owner says the GEO find did not run after DEM. That is correct only
     when a saved GEO find exists from an earlier run with the same tasks,
     data and questionnaires. Check it in the investigation; if no saved
     find existed, it is a second fault.
   - The page lists what the run reuses for free, per agent (decided cards
     and saved finds), before the "Continue where you left off" prompt.
   - The investigation (scratchpad/resume500) reproduced the owner's case
     exactly: a 500 after 4 DEM proposals; the rerun shows the 4 DEM cards,
     relationharm unresolved, then the GEO find. The fixes:
     (1) a gateway error (429, 500, 502, 503, 504, a connection error or a
         timeout) is saved as an interruption, not as a model failure, so
         the rerun repeats the fill by itself, as after a Ctrl-C;
     (2) the stop line names the agent, the step and the HTTP status, and
         says "Run the command again to retry it";
     (3) when a saved payload no longer loads (a code update, a new file in
         Doc/Questionnaires, a new prep run), the run names the agent and the
         cause before any paid find, instead of rebuilding with no message;
     (4) the questionnaire walk skips Office owner files "~$...", which today
         count as a new questionnaire and make all saved work stale.
     Open for the owner: retry a 5xx once inside the session; stop the run
     on a gateway error in a find (in place of D5); carry over the approvals
     of unchanged variables after a code update.

1. The weight rule: compare the sums with the population of the weight's
   universe; annual or period weight; else the card shows the ratios and the
   agent reasons. The benchmark step also fetches the population aged 15 and
   over.
2. wage_no_compen from earnings bands: the midpoint, the lower bound for the
   open top band, 0 for non-paid workers, and unitwage with it.
3. The scope rule (decision 5): approved (owner, 2026-10-01: "yes
   aprpove"). It is item 19 of B4b.
4. A variable that a session never reached says so. When a fill stops at its
   4-request limit, or after 3 requests with no progress, each variable left
   open gets the reason on its card ("not looked at: the fill reached its
   4-request limit", or "stopped after 3 requests with no progress"), and
   the agent's end line says that the limit was reached. Owner, 2026-10-01:
   "we need to know if the variable is missing because its not looked at."
6. The questionnaire checker. Owner, 2026-10-01: "Can we add a questionnaire
   checker -- that if there is multiple questionnaires, we should flag that
   in the beginning of harmonization and say, there are multiple
   questionnaires, please confirm they will be used? PLease ensure no
   duplicate questionnaire to avoid token waste".
   - The plan page lists the questionnaire files that every find will
     attach (name and pages). With 2 or more, a flag line names the count,
     the total pages and the tokens they add to each find request, and asks
     the person to confirm that they all belong to this survey, in a
     separate prompt after the plan page's yes and before any paid step
     (owner, 2026-10-01: "separate prompt"). With one questionnaire there is
     no prompt. An answer other than yes stops the run before any paid step
     and says how to leave a file out: move it out of Doc/Questionnaires and
     run again.
   - Code compares the files before the run: the same bytes (sha256), or the
     same text in another file (a re-saved PDF). A duplicate is attached
     once, and the plan page names the duplicate and the file that it keeps.
7. [s] opens a conversation with the variable's agent. Owner, 2026-10-01:
   "lets just do A... then that convesatoin agent can also revise the
   proposal". Today [s] only revises: it asks "What should the agent
   change?" and starts a new fill, and the agent cannot answer in text.
   - The agent gets the card's facts, the proposal, its evidence tools and
     the submit and repair tools. It answers the person's questions in
     text. When the person asks for a change, it submits a revised proposal
     through the normal checks, and the new card comes back with its keys.
   - The prompt asks for a question or a change. An empty line ends the
     conversation and returns to the card's keys.
   - Each person message allows a fixed number of model requests, and the
     conversation stops after 3 requests with no progress. Every turn is a
     paid request, and the live line counts it.
   - The agent shows no respondent value, as on the card.
8. The source label on every recode row. Owner, 2026-10-01, on the THA 2003
   educat7 card (re_ed, all 13 codes "(no label)"): "It says no label for the
   source variable but it was able to fill this up. How did it know that 1
   is no education? Maybe we need a map output there showing how those
   missing labels map to the labels in the questionnaire or codebook".
   - Today the card takes a label only from a dataset value label or from a
     bound question's printed option (proposal_review.py:2985 and
     _code_map_label at 2701). A meaning that the agent read in a codebook
     or data layout sheet shows as "(no label)".
   - When the dataset has no label, each recode row carries the label that
     the agent used and its source (the document, and the page or sheet).
     The runtime checks that the quoted label exists in that document. A
     code with no cited label stays missing.
   - The card shows it: 1 "no education" (DataLayout-Records1-5, sheet ...)
     -> 1 (no education). The MAP block names the source of the labels.
9. Remove the CHECKER block from the card. Owner, 2026-10-01: "Can we also
   remove the checker in the output? we dont need that". Proposed (waiting
   for his confirmation of the details): the checks still run and still
   decide whether [a] is offered; a failed or blocked check shows one line
   with the reason in place of the block; the "Type reviewed" prompt goes
   away. Open: whether the review lines (the flags) move into NOTES.
10. The rule for ed_mod_age. Owner, 2026-10-01: "can the minimum education
    question be based on what is the minimum age asked for school i..e,
    currently attending school not educational attainment? if no attending
    school source var, then lets use educ attainment."
    - ed_mod_age is the minimum age at which the questionnaire asks the
      school attendance question; with no attendance question, the minimum
      age of the educational attainment question.
    - Change the ed_mod_age policy statements in schema-policies.json and
      the same text in EDU/VAR-ed_mod_age.md (the page and the contract stay
      the same), and regenerate the contract. Today's rule is "the
      education-module age, one value only for a common threshold".
    - Effect: the EDU payload changes, so the EDU agent runs its find and
      fill again once on the next run. On GEO the value stays 15.
11. Check every payload source at the start. On the laptop (THA 2003 LFS
    Q1), the run stopped when it built the labor-status payload: "A payload
    source changed or disappeared: changwad_subnatid2_prev.dta"
    (payload_builder.py:240). The owner thinks it is a remnant of an earlier
    check. The run must check every source file of the assembly at the
    start, before any paid step, and name the missing file, the prep file
    that lists it, and the choices (restore it, keep it on the device, or run
    prep again at the cost of stale work).
    - Cause found: the file is a crosswalk candidate. Every payload carries
      the files that prep classified as crosswalks in Data/Stata
      (_crosswalk_manifest, payload_builder.py:1008) and hashes them on each
      build or reload (lines 1042 and 1967). The open failed (OSError, line
      240), most likely a lock (Stata, Excel or OneDrive), at the moment the
      labor-status payload was built. The owner: "we're supposed to be using
      the assembled data".
    - The owner: "why the crosswalk was relevant here when we have already
      merged it in assmebled.dta". _crosswalk_manifest keeps a crosswalk even
      when its assembly_use is merge (payload_builder.py:993 and 1052).
    - Fix, owner 2026-10-01 ("yes lets remove that"): remove the crosswalk
      candidates from every payload until build D. No B1 or B2 agent needs
      them; the crosswalk step of D brings back the crosswalks that prep left
      out, with a reason. The payload then no longer reads or hashes any
      crosswalk file.
5. [s] on the survey constants card: not in B4 (the default "no" of the B4
   spec). It would send the named variable with the note to the SUR agent
   for a fixed value.

### D, the harder constructions

Owner decisions of 2026-10-02 on the later builds: the construction of educat7 from two questions is scrapped from build D ("Scrap the educat7 in build D"); the exam set for a learning loop is scrapped ("exam set as well... scrap"); the do-file of the whole survey and its Stata run stay on the later list ("the do file is important but lets not do that yet").


1. Routes for nlfreason (the reason for no availability first, then the
   reason for no job search), potential_lf and underemployment. Landed in
   build D2a (5240c3b). Owner, 2026-10-04: "1 2 6 7. Potential_lf
   shoud just be seeking but not available or those not seeking but
   available. Underemployment should basically be a question among the
   employed, who still want to work more work. Nlfreason i think we talked
   about that. I think pretty much they are all important". The three are
   in JOB, after unempldur_u, as section 3 shows. The rules are User
   decision statements of their contracts: potential_lf is 1 for "searched
   but not available" or "available but did not search", 0 when both answers
   are known and neither is true, and missing when a part is blank;
   underemployment is 1 for an employed person who wants more work, with no
   availability test, and 0 for one who was asked and does not; nlfreason
   takes the reason for no availability first, then the reason for no job
   search for a person who could start work and did not look for work. The
   check blank_part fails a potential_lf or underemployment code that needs
   a blank answer. The rule check (labor_rule, 8ab8b95) reads the
   question roles of the routes of potential_lf and nlfreason and flags,
   with counts and never a fail, the people whose code differs from the
   owner's rule or comes from the wrong question. The VAR pages of
   underemployment and nlfreason state the owner's rules too, and
   schema-sources.json pins the two contracts to them (b5def2c). The
   stamp commit of this push pins the two pages to 4344be4, the commit of
   the pages on this branch.
2. hsize: a count per household. Landed in build D2a (5240c3b). Code
   counts the person records of each approved hhid (the operation
   household_count), with no model call. Every person record counts:
   VAR-hsize.md counts person records, and relationharm 6 holds unrelated
   household members. The card shows the households by size.
3. The household checks of relationcs. The relationharm check and the
   head rule landed in D1 (710b472).
4. The household-head rule for a household with two values.
5. empstat from several questions (in the simulation, 27.1% of the employed
   were blank).
6. The version pairs on one card. Landed in D2b (64d7397).
7. The crosswalk step (four-digit NACE to ISIC). Landed in D2b
   (64d7397), with the tables NACE Rev. 2 and ISIC Rev. 3.1 to ISIC Rev. 4
   and ISCO-88 to ISCO-08. A national classification has no bundled table
   yet.
8. The weighted column: weighted shares with the GLD weight.
9. The WDI and ILOSTAT employment and unemployment rates on the lstatus card,
   with an ILOSTAT employment series in the benchmark fetch.
10. The wage estimate from the exact wages of comparable workers, when the
    survey has exact wages for some workers.

### Later: what the agents read, and the cost

1. Doc/Technical for the industry and occupation agents.
2. One shared cache prefix for the PDF reads (about 297,000 uncached input
   tokens per run, an estimate).
3. One profile pass and one find for the whole survey.
4. Proposals cite questions by id (about 5,209 tokens less per lstatus
   proposal, a design estimate).
5. Code runs the usual cross-tabs before the fill.
6. A request cap for the whole run, and a payload rebuild after a changed
   approval.

### harmonize-compare, part B (after part A)

Owner, 2026-10-06: "if nothing suspicious with the summary statistics form
variable profile, it looks stable, nothing sharp, then nothing is flagged.
if there are different variable names, but we can track what it was before
in 2023, then we just suggest a new name... Then if there is a totally new
variable and totally new logic, then we need to specify that... it only
needs the one that are not recyclable, and it creates the variable cards
built by the harmonization from there". Part A writes the plan. Part B
builds a reused card only for a constant, a direct copy, or a recode or
chain of one raw input whose scope reads only GLD variables, behind the
fidelity gate of the skeptic's point 4. Any other form, and any variable
that the reference leaves missing, goes to its agent. The person approves a
reused card with [a], and [s], [k] and [c] work on it. The design and the
review are in gld-designs/harmonize-compare-DESIGN.md and
harmonize-compare-CHALLENGE.md.

Part B is built (row Z). These parts wait for the owner:

1. The questionnaire exception of the skeptic's point 6. Today a variable
   that needs questionnaire evidence from its agent (ed_mod_age, school,
   literacy, educat7, educat_orig, lstatus, wage_no_compen, unitwage) never
   gets a reused card.
2. One group card for the plain reused cards of an agent (the skeptic's
   point 5). Today each reused card has its own [a].
3. A rebuild of a reused card when its plan entry changes. Today a variable
   with a current attempt keeps it.
4. The reused names in session_limits.requests_left, the line of the plan
   page and the "N reused" of the summary line.
5. The carry fill for the reusable blocks that code does not translate.

### The output: one standalone do-file

Owner, 2026-10-12: combine the approved assembly with each approved variable
block in the GLD template. Retain assembly operations and required key
preparation; omit prep's internal reporting. Build this on harmonization-2
and align the installer source with it.

After the last GLD variable, the whole-survey review automatically creates
and checks the complete do-file. The separate `--export-do` command uses
the same flow with saved approvals; section-only runs do not finalize
automatically. Initial generation and Stata checks make no model calls.
Failed checks may start billable code repair, with a separate ceiling of
10 requests and 3 repair drafts, stopping after 3 consecutive requests
without progress. The new and resumed whole-survey plans disclose that
ceiling separately from the harmonization session maximum.

Each run keeps its drafts and reports under
Work/harmonization/full-test-run/<run-id>/iteration-001 and later numbered
iterations. Local Stata checks compare the compact assembly and final
approved values. Only a complete verified do-file goes to Programs.
Explicit skips and deferred variables stay missing. Unresolved, stale or
unverified work stays a draft; the user receives its report location.
Existing destination files are not overwritten. See
[export-do.md](export-do.md) for the behavior and installation release
boundary. The published `0.1.0-rc1` package does not include this flow.

### Section prerequisites and tier 1

Owner, 2026-10-15: JOB should begin with age, minimum labor age and labor
status when needed. A separate tier 1 run should use one shared find/fill
agent for the shortened selection. Reuse the existing infrastructure.

`run_selection.py` schedules missing prerequisites from the existing catalog,
including education age inputs and classification version companions.
The front door passes this selection to `section_run.run_agent`; prerequisite
groups expose only their needed variables to find/fill. Existing full section
payloads stay reusable. Current approved results load across regular and tier
runs, without resurrecting an older decision over a newer current pointer.

`--tier 1` selects 16 priorities and seven support variables through a virtual
TIER1 catalog entry; it does not enter the nine-agent full run. It uses the
existing find, fill, tools, schema validation and colored cards. The normal
find also records the cited labor universe, so this bundle needs no separate
labor questionnaire read. The find permits 200 requests (10 before
2026-10-20; owner: "20* and tier 1 200") and each fill 20, with the existing
stop after three requests without progress.

Since 2026-10-21 tier 1 also holds ocusec, whours, wage_no_compen and
unitwage (owner: "for tier 1 can we add whours empstat ocusec and
wage_no_compen?", then "Yes also unit wage"). Its fill is two sessions in the
same run, with no stop between them (`schema_catalog.TIER1_FILLS`). Fill 1
ends with lstatus and icls_v. Fill 2 is a new session for the variables that
need lstatus, and it gets the accepted drafts of fill 1 through
`saved_batch_proposals`. The most requests of a first tier 1 run is
200 + 20 + 20 = 240.

Same-batch dependencies stay draft references until their parents are
approved. Runtime binds them to the real approved result for calculation and
Stata rendering, while retaining the original accepted proposal and receipt.
Saved drafts participate in cycle checks on resume. Review follows dependency
order; skip never supplies a parent value. Current source modes participate in
the existing stale-work warning even when the user switches run mode.

Tier and section selections stop after review, as section runs did before.
The whole run and `--export-do` retain the finalization flow above. Validation
uses scripted model replies through real payload, dispatch, execution, card,
approval, replay and export stages; no paid calls are part of these checks.

### Activities (separate from the builds)

1. Audit the consistency between each VAR page and its contract. Owner,
   2026-10-01: "we need to audit the consisntecy between VAR.md and the
   contract that should be a separate one". The page files now hold the text
   that each contract names (8e37f09: all 51 coded contracts match their
   page). The audit checks that the rules of the contract (the policy
   statements in schema-policies.json, the strategies, the checks) agree with
   the rules of its page, and it decides whether the generator keeps reading
   the pinned commits b01a198 and 3e7c3da or reads harmonization-2.

### Parked

1. The ISIC study of 50 surveys: "do this later".
2. The metadata schema framework: "someone else is doing this".
3. Partial proposals: set aside at the owner's request on 2026-09-29.

### Done

1. The VAR pages on harmonization-2 now match their contracts: 8e37f09
   (stamp 0aa99e2). Owner: "yes, merge the v0.2 VAR pages".

### Deferred variables (they stay missing)

educat_isced, isced_version, subnatidsurvey, panel, the 9 second-job
variables and their 2 automatic variables, t_hours_total, t_hours_others and
njobs: 18 in all.

### Small items

The build notes of B1, B2 and B3 (scratchpad/b1, b2, b3: progress and fix
notes) hold the later-list items for polish, docs and edge cases.
