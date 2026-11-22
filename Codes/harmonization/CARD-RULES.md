# Console card rules

This file records the owner's rules for the review cards that the
harmonization run shows in the console. Angelo set them on 2026-09-30.
Each rule applies to every GLD variable, unless the rule names a variable.
Some rules are not built yet; the last section says which.

## 1. NUMBERS follows the universe

The universe of a variable is the rule of who is asked. It is the scope
of the proposal, and it comes from the questionnaire: the printed "asked
if" rule or the printed filter of the module. It is not a fixed age. For
GEO_2024_LFS the labor module prints "For the Household Members Aged 15
Years and Above", so the lstatus universe is Age >= 15. Another survey can
print another age.

The scope rule (build B4b, item 19; owner, decision 5, approved "yes
aprpove"): the scope holds only the universe that the questionnaire
prints. A data condition goes into the construction, so the people that it
excludes show as blank inside the universe. A test of the answer itself,
or a test that a column is blank, is a data condition. When the scope
tests a column that no printed filter of the cited questions tests, LOGIC
shows a flag under the scope line, for example "The scope tests Education,
which no printed filter of the cited questions tests." The flag is a
review: it does not block [a].

1. Every category, band and "blank" row counts only the people inside the
   universe. The percentages are shares of the people inside the universe,
   and they add up to 100%.
2. "Blank" is a person inside the universe with no value: asked, no
   answer, or no route fits.
3. Below a line, "not asked (outside the universe)" gives the count of
   the people outside the universe. It is not part of any percentage. On a
   card whose universe is everyone, the line and "not asked" do not show
   when this count and the count of rule 4 are zero.
4. Under "not asked", "of which answered anyway" gives the people outside
   the universe who still have an answer in a column that gives the
   variable's value: a raw answer that the construction reads. A column
   that only a printed filter or the scope reads does not count (B4b
   simulation fix F2, 2026-10-01). A count above zero is flagged. It points
   to a wrong universe rule or to data-entry errors. On a card whose
   universe is everyone, this line does not show when both counts are
   zero. A count that is not zero always shows, and an old result that has
   no count shows "not counted".
5. The weighted column uses the same universe.
6. The NUMBERS block opens with two fact lines: "universe" with the
   universe, and "people asked" (or "rows asked") with the count of the
   people inside the universe. A card line holds one fact, so no line
   inside a block joins two facts with " · ". The title box keeps its
   " · ".

Rules 3, 4 and 6 changed on 2026-10-02 (card cuts, option C6 of the screens
brainstorm, and the universe split). Owner, 2026-10-02: "Card universe line
two lines yes" and "Yes to the four options in screen report". Before, the
universe line was "universe: Age >= 15 · 58,978 people asked", and a card
whose universe is everyone showed "not asked (outside the universe) 0" and
"of which answered anyway 0".

For lstatus, employed, unemployed, outside the labor force and no status
are all inside the universe. On GEO_2024_LFS:

    NUMBERS    universe       column Age >= 15
               people asked   58,978
               labor-age rule missing when approved age < minlaborage or blank: 0 people
               Employed                      27,351   46.4%
               Unemployed                     4,190    7.1%
               Outside the labor force       26,005   44.1%
               No status (no route fits)      1,432    2.4%
               These shares count rows. Code has no weighted share for this card.
               ---------------------------------------------
               not asked (outside the universe)  11,838
                 of which answered anyway             0

The four rows inside the universe add up to 58,978. The 11,838 people
under 15 are outside the universe and outside the percentages.

This example shows the block with no weighted counts, as a test renders
it, so its last row line says that the shares count rows. In a run
where the weight has an approval, code computes the weighted counts
before the card shows, and the lstatus block gets the columns "rows" and
"weighted" of section 2 (2026-11-04).

The lstatus card has no UNIVERSE block (2026-10-04, lstatus fix A3). Owner,
2026-10-04: "yes" to "remove the UNIVERSE block". It repeated the universe
of NUMBERS in other words ("UNIVERSE always" over "universe everyone"). Its
facts moved:
- The universe fact of the lstatus card names the input of the scope, as
  the scope line of every card does: "column Age >= 15" tests the
  assembled column, and "approved age >= 15" would test the approved age.
  The lstatus proposal declares no approved dependency (the LAB payload of
  before option B had none, and the LS fill keeps the rule), so the
  lstatus scope tests the assembled column.
- The labor-age rule is the line after the people asked. It tests the
  approved age and minlaborage, and it gives the people that it set to
  missing. A pending rule keeps its flag "labor-age rule pending, so
  approval applies to routing logic only".
- The recall period is the first fact line of LOGIC.
- The route table counts each route after the labor-age rule. The people
  that the rule set to missing have their own row, "labor-age rule: age <
  minlaborage or blank", above zero, before "no route fits" (CHANGED
  2026-10-04 in the join with the route table after the template lines;
  the row was "set to missing by the labor-age rule", after "no route
  fits").

The cards of the education variables (school, literacy, educat7,
educat_orig, and the code cards of educat5 and educat4) follow the
education-age rule of the template (2026-10-08). With age and ed_mod_age
approved, a person with an approved age below ed_mod_age is outside the
universe. The universe line says who is left, and the line after the people
asked names the rule. With an invented ed_mod_age of 6:

    NUMBERS    universe       approved age >= ed_mod_age or blank
               people asked   3
               age rule       missing when approved age < ed_mod_age: 1 person
               1 Yes                              2   66.7%
               ...
               not asked (outside the universe)       1

A person with a blank age stays inside, as in the template
(`!missing(age)`). The route card adds the line "education-age rule:
approved age >= ed_mod_age or blank" under UNIVERSE, and the row of the
people outside the universe names "approved age < ed_mod_age". When age or
ed_mod_age is not approved, the card keeps everyone and shows the flag
"education-age rule pending, so approval applies to the coding only".
Owner report, 2026-10-08: "the universe of the educat7 is saying all... but
i already stipulated in edmodage that the minimum age is... but still
calcuates for all".

## 2. Weighted results after weight

After the owner approves the GLD weight, every later card adds a weighted
share next to each count. SUR, which holds weight, runs first. A person
with no weight is left out of the weighted column, and a flag gives the
count. Before the approval, the card says that it is not weighted yet.

Since 2026-11-04 the NUMBERS block of each category card follows this rule.
Owner, 2026-11-04: "some population estimates dont use weighted when
reporting against benchmarks", then "Yes please do the weights fix adn the
spacing". A head line names the columns: "count" (the rows), "rows" (the
share of rows of the people asked) and "weighted" (the weighted share). The
weighted share uses the approved weight in the same way as COMPARE: a
person counts with a weight above 0, and the base is the people with a
value. The blank row has no weighted share ("-"). One line under the
rows says that the column "rows" counts the blank rows in its total and
the column "weighted" leaves them out, so a reader does not take the
whole gap between the columns as the effect of the weight. A card with
both rows of other values ("not a GLD code" and "set by you") shows "-"
in both, because code cannot split their weight, and one line gives
their weighted share together. The counts and the shares below are
invented:

    NUMBERS    universe       everyone
               people asked   1,000
                                              count    rows   weighted
               0 Rural                          560   56.0%      33.0%
               1 Urban                          420   42.0%      67.0%
               Blank                             20    2.0%          -
               The column rows counts the 20 blank rows in its total. The column weighted
               leaves them out, as COMPARE does.

A card with no weighted share keeps the share of rows and gets one plain
line under the rows: "These shares count rows. No approved weight exists
yet." when the weight has no approval, "These shares count rows. The column
weight is blank, or 0 or less, in every row, so code gives no weighted
figure." for a weight of blanks, the reason of code when it cannot
compute the share, and "These shares count rows. Code has no weighted
share for this card." when code did not compute the shares for the card.
The lstatus block of section 1 is such a card. A weight that is blank in
some rows gives a flag with the count of the people with a value and no
weight. Code computes the weighted shares before the card shows
(stored_compare.refresh) and keeps them in memory only. The card of an
automatic variable has no weighted share yet.

A route card with an approved weight also gives weighted counts (release
26). Owner, 2026-11-16: "the route table on number of people in numbers
should have also weighted totals". The owner chose the form from the mockup
on 2026-11-19. NUMBERS and the route table get the column "weighted count":
the sum of the approved weight of the people of each row. A person counts
with a weight above 0, as in the column "weighted". Each route, the people
outside the universe, each template line, the residual, the head rule rows
and the row "no route fits" get a weighted count. The lines "people asked",
"not asked (outside the universe)" and "of which answered anyway" get one
each. The weighted rows add up as the people rows do. Each figure is a whole
number with thousands separators. A draft weight gives no weighted count. A
card with no approved weight, a card with no route table and a card of a
number route keep the NUMBERS of before. Code computes the weighted counts
in memory when the card shows and writes them to no file.

A new decision on the weight or the age reaches the approved cards after it
(release 26). Owner, 2026-11-19: "Yes add that, it should be like
recalculate". Code computes the stored comparison of each later approved
card again, in run order, so the COMPARE block and the BENCHMARKS table show
figures with the new weight and age. No agent runs, and no model request
goes. Each approval stays. A gap of more than 10 points gets its
flag, and a gap that is now small loses its flag.

## 3. The middle of a card follows the data type

- Routes (lstatus): the questionnaire chain and the data logic of each
  route, the route table and the comparison with provided NSO variables.
  Since 2026-10-05 (option B) the LS fill fills lstatus, and its chain can
  come from the data: the questionnaire table then has the title and the
  "steps of the chain" of a chain from the data (below). A printed chain
  gives the card of before, line for line (the parity test,
  test_ls_normal_path.py).
- Routes of another category variable (for example educat7 from "ever
  attended", "completed" and "level"): the blocks of the mockup that the
  owner approved on 2026-10-04 ("ok that looks good"). UNIVERSE gives the
  scope in words. LOGIC gives the questionnaire table (question numbers and
  answers joined by "->", and the route label with its GLD code), the data
  table (the data condition and the GLD map) and "codes used", one line for
  each column. MAP shows only when a stored code needs attention. NUMBERS
  gives the GLD codes, "No <word> (no route fits)", "not asked", the route
  table, one flag for each of the three largest groups of people whom no
  route fits (for example "3 people said Yes to E1 and No to E2 but have no
  answer to E3"), and one flag for each route that the questionnaire chain
  cannot reach. NOTES starts with "routes: 8 from 3 questions (E1, E2,
  E3)". [c] shows one `replace` line for each route and one line that
  clears the people outside the universe.
- Routes of a number (2026-10-05, the number routes): firmsize_l,
  firmsize_u and wage_no_compen. A route gives a fixed number or the value
  of a route column (the GLOSSARY). The card has the blocks of the route
  card of a category variable. LOGIC concludes each route with its number
  or its column, for example "5 to 9 workers (5)" and "exact count (value of
  f2)", and the GLD map names the column ("firmsize_l == f2"). NUMBERS
  gives the numbers of a number (one row for each of 12 values or fewer,
  else the bands of section 4 with the statistics), then the route table.
  The route table has one row for each route column with blank values, for
  example "route 1: no value in f2", before "no route fits", so the rows
  inside the universe add up to the people asked. A value outside the
  domain (a count or a wage below 0) is a flag with its count, never a
  fail. The card of firmsize_u ends with the pair table of section 4. [c]
  shows one gen line and one replace line for each route. A route after a
  route column also tests that the condition of that route is false, so
  the first true route wins when the column is blank. Owner, 2026-10-05:
  "we should dadd that fo rall variables taht allow
  multi_question_construction", and the choice "Two steps".
  CHANGED (2026-10-07, the later list): a route of firmsize_u may give a
  blank for the open top band of a firm-size question. LOGIC concludes it
  with "blank", for example "50 or more workers (blank)", the GLD map says
  "firmsize_u == .", and the route table counts its people in its row.
- The route table after the template lines (2026-10-04, the D2a check).
  Each route row of every route card counts its people after the fixed
  template lines. The lstatus card is included. Each line that cleared
  people after a route gets a row of its own after the row of the people
  outside the universe, with the reason: "template line: lstatus is not
  3", "template line: age < minlaborage", "template line: wage_no_compen
  is blank", or on the lstatus card "labor-age rule: age < minlaborage or
  blank". The route rows of each code add up to the NUMBERS row of that
  code, and the rows inside the universe add up to the people asked. A
  line that clears nobody has no row. Owner, 2026-09-29: "I want to see
  that route result and people table".
  CHANGED (2026-10-08, the lstatus universe): with the approved lstatus,
  the line "lstatus != k" has no row. Its people are outside the universe
  (the next item).
- The universe of a route variable with the template line "lstatus !=
  k" (2026-10-08, the lstatus universe): potential_lf and nlfreason
  (`if lstatus != 3`), unempldur_l and unempldur_u (`if lstatus != 2`),
  and the job variables with `if lstatus != 1` (empstat, ocusec,
  contract, underemployment, firmsize_l, firmsize_u, whours,
  wage_no_compen, industrycat_isic, industrycat10, occup_isco and occup).
  CHANGED (2026-10-09): the list was incomplete, and it put
  underemployment next to potential_lf and nlfreason. On the route card,
  with the approved lstatus, the
  universe is the **template universe** (GLOSSARY.md). UNIVERSE and the
  universe line of NUMBERS name the group with the lstatus label of the
  card and the code: "outside the labor force (lstatus = 3)" or
  "employed (lstatus = 1)". A narrower scope of the proposal follows
  with "and", for example "outside the labor force (lstatus = 3) and
  column zone = 1". The people asked are
  the people of the group and the scope. The others count with "not
  asked", and in the route table in the row "outside the universe
  (lstatus != 3)", not in a template row. No route runs for them, so the
  route rows, the people whom no route fits and their flags count the
  people of the group only, and the route rows add up to the people
  asked. "Of which answered anyway" still counts only the people outside
  the scope of the proposal, because an unemployed person can answer a
  job search question. When the run had no approved lstatus, the card
  keeps its lines and UNIVERSE adds "universe pending: lstatus not
  approved yet". A result saved before 2026-10-08 keeps its lines. Only
  the display and the counts change: the values, the do-file, the
  contracts and the prompts stay the same. Owner, 2026-10-08: "the
  universe for potential_lf and nlfreason should be the out of labor
  force".
  CHANGED (2026-10-08, check round 1): a card with no routes (a recode,
  a copy or an operation) of such a variable takes the same universe
  line, people asked and "not asked". A narrower scope follows in the
  Stata-like words of that card, for example "outside the labor force
  (lstatus = 3) and zone == 1". That card has no UNIVERSE block, so the
  pending line goes into NUMBERS, under the universe line. The run still
  computes the value of a person outside the group, so the unmapped
  count and the household fill do not change.
  CHANGED (2026-10-08, check round 2): the card of an automatic variable
  copies the counts of its parent, so it takes the universe line of the
  parent card too. With the template universe on the result of
  industrycat10 or occup, the card of industrycat4 or occup_skill says
  "employed (lstatus = 1)". The pending line shows on the card of the
  parent only.
  CHANGED (2026-10-09, the lstatus group): the universe of every labor
  variable is its **lstatus group** (GLOSSARY.md), also of industry_orig,
  occup_orig and unitwage, whose blocks have no line "lstatus != 1": their
  slot ends with the group rule, and Python applies it. "Of which answered
  anyway" also counts the people outside the group whose value the
  proposal gave before the rule blanked it, and when they are more than 0
  a flag follows under the line, wrapped at words, as in the mockup that
  the owner approved:

  ```
  LOGIC      copy s4aq41a3 to industry_orig (lossless string)
  ------------------------------------------------------------------
  NUMBERS    universe       employed (lstatus = 1)
             people asked   53,100
             distinct values                1,498
             with a value                  52,496   98.9%
             Blank                            604    1.1%
             ---------------------------------------------
             not asked (outside the universe)      68,565
               of which answered anyway             2,411
             flag 2,411 people outside employment answered s4aq41a3
                  (lstatus is not 1 or is blank). The do-file sets
                  them to blank, as for the other job variables.
  ```

  The employed count 53,100 of the mockup and the counts that come from
  it are invented; 121,665 and 2,411 are from the owner's photo. The card
  keeps the column widths of the code. The unemployed group says "outside
  unemployment" and the group outside the labor force says "inside the
  labor force"; only the employed group adds "as for the other job
  variables". The flag never blocks [a]. The mark "flag" of the line stays
  for the people outside the scope of the proposal, as before. The card of
  an automatic variable shows no such flag. The three universe checks are
  review lines with their counts ("2 people outside employment have a
  value (lstatus is not 1 or is blank)"), never a fail. "Observed source
  code was not mapped" and the counts of an operation count the people
  asked only. Owner, 2026-10-09: "if there are outside lf or non employed
  w values we should just show that in the numbers, not add a layer here
  that would block. Just flag that".
- The route table after the head rule (2026-10-04, the D2a check, round
  1). On the relationharm route card, each route row counts its people
  after the head rule. The people whose code the rule changed get the
  head rule rows after the row of the people outside the universe: "head
  rule: no head -> head (1)" and "head rule: extra head -> other relatives
  (5)". A new head who had no value before the rule leaves the row "no
  route fits" or "could not be decided". The route rows of each code add
  up to the NUMBERS row of that code here too. A rule that changes nobody
  has no row.
- The GLD column of the route table (2026-10-08). Every route table has
  the column "GLD <variable>" between the result and the count. A route
  row gives the GLD code of its route with the contract label, for example
  "2 primary incomplete", and two routes with the same code both give it.
  A number route gives its number or "value of f2". A blank route and each
  row whose people get no value give ". missing". The head rule rows give
  "1 head" and "5 other relatives". No text is cut with "...": the result
  and the GLD cell wrap at words inside their columns, and the count stays
  on the first line of the row, right-aligned. The table keeps the width of
  the card. Owner, 2026-10-08: "tehre is the route in numbers, but we need
  to also show how this maps to the GLD variable", "Yes" to the mockup, and
  "we don't like trunctation.... dont put ...".
- The classification (2026-10-04, addition C): a "several questions"
  variable has the WHAT line "built from 3 questions (E1, E2, E3)". A copy
  or a recode of it has the WHAT flag "the find named 3 questions (E1, E2,
  E3); the proposal uses 1". A "one question" variable has no line. A
  change in the [s] conversation adds "as you asked in the conversation".
- A chain from the data (2026-10-04, addition D): the questionnaire table
  is titled "chain inferred from the data (no questionnaire)", or "chain:
  printed steps and data steps" when the chain mixes the two. Under it,
  "steps of the chain" gives each data step ("E3 is asked if e1 = 1 (from
  the data; routes 2, 3, 4)"), the counts of code for each answer of the
  filter and for blank, the people who answered anyway, and the reason;
  then each printed step with its page; then the flag "Check the chain
  before you approve". The data table and the GLD map stay as in the
  mockup. CHANGED (2026-10-27, check audit): a step above 2% of answered
  anyway has a flag line, and a step with no column has the flag "no column
  of a question is in the data". The fill refused both before. A step whose
  routes the person directed shows the count as "answered anyway: ..." with
  no flag mark. A step with no asked_if reads "E3: the step names no answer
  of E1 (from the data; route 2)".
- potential_lf, underemployment and nlfreason (build D2a): LOGIC ends with
  the rule line of the owner's rule, then the template lines of the
  universe, on the route card and on a recode card. potential_lf: "rule: 1
  = searched but not available, or available but did not search; 0 = both
  answers known and neither case; blank when an answer is blank".
  underemployment: "rule: 1 = an employed person who wants more work (more
  hours, more work or another job); 0 = asked and does not; availability is
  not needed". nlfreason: "rule: the reason for no availability first; the
  reason for no job search only for a person who gave no reason for no
  availability, could start work and did not look for work" (owner,
  2026-09-30: "if those people who are available to work are not looking
  for work, then we go and see what their reason was"). A potential_lf or
  underemployment code that needs a blank answer fails the check
  blank_part, and the card shows its line under the verdict. Owner,
  2026-10-04: "Potential_lf shoud just be seeking but not available or those
  not seeking but available. Underemployment should basically be a question
  among the employed, who still want to work more work. Nlfreason i think we
  talked about that." The three follow the classification and the chain
  from the data of the routes build: a "several questions" card has the
  WHAT line "built from 2 questions (P1, P2)", and a chain from the data
  comes before the rule line.
- The rule check of potential_lf and nlfreason (2026-10-04, the D2a
  check): NUMBERS of the route card ends with the flags of the check
  labor_rule, counts only. potential_lf: "rule check: 2 of 12 people with
  lstatus 3 have a code that differs from the rule", then one line for each
  pair, for example "potential_lf 1 where the rule gives 0: 2 people".
  nlfreason: "rule check: 5 people get the reason for no job search against
  the rule", then one line for each cause ("they gave a
  reason for no availability: 1 person"). With no question roles: "code cannot check the rule: the routes
  name no question roles (question_roles)". A null search or availability
  question of nlfreason: "code cannot check who could start work and did not
  look for work: question_roles names no availability question and no search
  question". A correct card has no line, and every line is a flag, so the
  card stays "Ready for your decision". Owner, 2026-10-02: "It should just
  show me the numbers rather than deny the coding proposal".
  CHANGED (2026-10-07, the later list): underemployment too, with the role
  wish: "rule check: 1 of 6 people with lstatus 1 has a code that differs
  from the rule", then "underemployment 0 where the rule gives 1: 1 person".
- hsize (build D2a): code counts it from the approved hhid, with no model
  call. SOURCE names hhid as an approved GLD column. LOGIC gives
  "household_count: hsize = the people with the same approved hhid" and
  "every person record counts; a file without the whole roster gives smaller
  households". NUMBERS gives the people with each size (section 4), then
  "households by size": the households and their people in the bands 1, 2,
  3, 4, 5, 6, 7-9 and 10+, then the households in all. NOTES gives the
  basis "counted by code from the approved hhid, with no model call". The
  card has [a], [k] and [c], and no [s]. While hhid has no approval, the
  card says "waits for hhid". Owner, 2026-10-04: "1 2 6 7".
- A categorical recode (for example marital, urban, male): a table of
  each stored code and label and the GLD code it maps to; NUMBERS gives
  the count of each GLD code.
- subnatid1 with the code - name rule (2026-10-05): the recode table shows
  each stored code and label and the text that code wrote, for example
  `1 "Western" -> "1 - Western"`. The card has no other line for the rule.
  A copy of a column of names, or of a column of codes with no names, keeps
  its one copy line. Owner, 2026-10-05, on the rule "code - name": "ok add
  it in the next things to do".
- A number: LOGIC gives the rule (a copy or a derivation); NUMBERS gives
  counts in bands where section 4 has them, and the summary statistics
  mean, median, min, max and SD. Min and max are one person's value each.
  The owner approved them as an exception to the data rule on 2026-09-30:
  "min and max".
- A version constant (isic_version, isco_version, icls_v) shows on the card
  of its classification variable (industrycat_isic, occup_isco, lstatus),
  and [c] shows the code of both. Owner: "so when we show the code, we
  show the code for isic_version, industrycat_isic as well."
  Built for isic_version and isco_version in build D2b (the version pair;
  owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all
  important"). The title names both variables, for example
  `Labour (IND) 2-3/4 · industrycat_isic, isic_version`. WHAT gets one line
  after the WHAT line of the partner, for example
  `version: "isic_4" (ISIC Revision 4), set by code from the codes` ("from
  the documentation", "from the declared version" or "from the crosswalk
  table" when that set it). NOTES gives `version basis: <the basis>` and the
  flag of the version rule. [a] approves both, [k] skips both and [c] shows
  the block of each. A version that code cannot set gets the WHAT line
  `version: none, code cannot set it` and one flagged NOTES line with the
  reason; it keeps its own unresolved card after the pair card. A version
  result that cannot be approved also keeps its own card. icls_v keeps its
  own card: the model sets it, not code.
- A crosswalk result (the operation crosswalk, build D2b) gives its counts
  under the rule line of LOGIC, one fact a line: `one target` (codes and
  people), `split codes` with the split rule (`blank (split rule:
  unresolved)`), `not in table`, and `not a code`. Under the split codes and
  the codes not in the table, at most 12 codes with their people (and the
  number of targets of a split code). A line of the last three groups with
  a count above zero is flagged. The rule line names the table, for example
  `crosswalk: NaceCode through nace2_isic4 (NACE Rev. 2 to isic_4)`. A
  classification with no bundled table gives the unresolved card with the
  LOGIC line `no bundled table maps the codes of <column>`.
- A detailed classification (industrycat_isic, occup_isco): LOGIC gives
  the rule in one line, then the version with its match share, then only
  the codes that match no list. The card does not list every stored code.
  Owner, 2026-09-30: "Why do we need to see the codes for industry and
  occupation?" and then "Yes".
- A constant of the survey (year, int_year, minlaborage, ed_mod_age): the
  value itself, because it is a setting of the survey and not an answer.
- minlaborage and ed_mod_age also show the data minimum under LOGIC, on a
  resolved and on an unresolved card: "youngest age with an answer to
  <column> (<question>): N", then the three youngest ages with their
  people, from the approved age. The column is the first raw_answer source
  of the proposal: the school attendance question for ed_mod_age, the first
  question of the labour module for minlaborage. A proposed value that
  differs from the data minimum gives a flag with both numbers. With no
  such column, or with no approved age, the line says so. An unresolved
  card whose questionnaire states no minimum age has the LOGIC line "the
  questionnaire states no minimum age". Owner, 2026-10-04: "it should still
  show unresolved, BUT somewhere it should show the minimum age with
  non-missing values".
- CHANGED (2026-10-05, the minimum ages from the data): when no document
  states the minimum age and the data minimum has a count, the card is the
  card of the value from the data. WHAT says "computed by code". LOGIC
  starts with "from the data: every row gets the youngest approved age with
  an answer to <column>", then the data minimum lines, with no flag. NOTES
  gives the basis ("the questionnaire states no minimum age, so code took
  the youngest approved age with an answer to <column>") and the reason.
  The keys are [a], [s], [k] and [c]: [s] opens the conversation, so the
  person can give a documented age, which wins. The card stays unresolved
  when code cannot take the value, and the data minimum line says why:
  "data minimum: age is not approved, so code cannot take the youngest age
  with an answer to <column>", or "no column of <the question> is named, so
  code cannot take the youngest age with an answer". A resolved card keeps
  "cannot show". Owner, 2026-10-05: "how about the PART WITH THE minimum
  age values? like if its not in the quesitonnaire in one go, we just look
  at the minimum value where the education or labor questona are non
  missing", and the choice "Use the data minimum".
- CHANGED (2026-10-07, the later list): code takes the value from the data
  for every unresolved minimum age with no value, whatever the words of its
  reason. Other words give the LOGIC line and the basis "the proposal gives
  no minimum age". On the ed_mod_age card, a flag shows when the column is
  one that the proposal of educat7 or educat_orig lists and the proposal of
  school does not: "e3 is a column of educat7 (the educational attainment
  question), not of school; the rule needs the school attendance question".
  The value does not change.
- CHANGED (2026-10-08, the data-minimum candidates): when the proposal
  names no column, code picks the **data-minimum candidates** itself, at
  most five, in this order. ed_mod_age: the raw_answer sources of the
  school proposal, the find shortlist of school, then the find shortlist of
  ed_mod_age, without a column that only an educat7 or educat_orig proposal
  lists. minlaborage: the find shortlist of minlaborage, then the first
  raw_answer source of the lstatus proposal. The first candidate with an
  answer gives the value. The no-source card of code gets the same step.
  The data minimum line names the place: "youngest age with an answer to
  s1 (from the school proposal): 6". The next line lists the other
  candidates with their youngest ages ("other candidates: s5 (the find
  shortlist of school): 4"). A candidate with another youngest age gives the
  flag "The candidates give other youngest ages: s1 6, s5 4". The basis
  ends with ", a column from the school proposal". With no candidate with
  an answer, or with no approved age, the card stays unresolved: "data
  minimum: no candidate column has an answer, so code cannot take the
  youngest age with an answer" (or "age is not approved, ..."), then
  "candidates tried: ...". With no candidate at all, the no-column line
  adds the places that code read. A resolved card with no column gets the
  same lines as its cross-check. A proposal that names its own column
  keeps the rules above. Owner, 2026-10-08: "it needs to identfiy out of
  all the candidates it addressed during the fill, it will check the
  minimum age, it should just present that".
- A text result (for example wave, hhid, subnatid1 as a copy): with at most
  12 distinct values, each of at most 30 characters, NUMBERS gives one row
  for each value with its count and share, as a categorical variable has
  (the 12 of decision E2). With more values, or with a longer value, it
  gives "distinct values" and "with a value" only, because the text can be
  free text. Owner, 2026-10-02: "For wave it should tabulate it not do
  this".

## 4. Bands for numbers

| Variables | Bands | Flags |
|---|---|---|
| age | 0-14, 15-24, 25-64, 65+ (to the cap of 200) | below 0 or above 200: rows of the table, and one flag line "outside the GLD range (0 to 200)" with the count (owner, 2026-10-02: "Use 200 as the age cap") |
| hsize | 1, 2, 3, 4, 5, 6, 7-9, 10+ (people, and households by size) | 0 or below; hsize equals the member count of the household (the check household_size_consistency) |
| whours, whours_2 (per week) | 0, 1-14, 15-29, 30-39, 40-48, 49-60, 61-84, 85-111 | 112-167 implausible (16 x 7); 168+ impossible (24 x 7) |
| t_hours_total, t_hours_others (per year) | 0, 1-499, 500-999, 1,000-1,999, 2,000-2,999, 3,000-5,823 | 5,824-8,735 implausible (16 x 7 x 52); 8,736+ impossible (24 x 7 x 52) |
| unempldur_l and unempldur_u (months), one shared table | the survey's own lower-upper pairs, with counts | lower above upper |
| firmsize_l and firmsize_u (workers), one shared table | the survey's own lower-upper pairs, with counts | lower above upper |
| weight, weight_q | positive, zero, blank | below 0; the sum of the weights for the whole file and for each period of a pooled file, next to the total population and the population aged 15 and over (WDI, or ILOSTAT when WDI gives none; the WDI total is SP.POP.TOTL), with the ratio; the rule line of the weight rule |
| wage_no_compen | no bands: the summary statistics, per pay period in unitwage | below 0; the pay period in unitwage |

The sums on the card are from the owner, 2026-09-30: "Yes lets add that
population" and "Yes agree with the sum for each period". A blank weight
is not an error by itself: people outside the weight universe stay blank.

The weight rule (build B4b, item 16). Owner, 2026-10-01: "compare the sums
with the population of the weight's universe; within 10% is close; an
annual source weight gives weight = source and no weight_q; a period weight
gives weight_q = source and weight = source / k; any other result shows the
ratios, and the agent reasons. The benchmark step also fetches the
population aged 15 and over." The card shows the population aged 15 and
over (WDI, or ILOSTAT when WDI gives none) after the total population when
benchmarks.json holds it. A WDI value has the label "WDI population aged
15+ <year>". A population from ILOSTAT has no "WDI" in its label, and the
line under it names the year and the source, for example "population aged
15+ of 2003, ILOSTAT (UN estimates)" (owner, 2026-10-03: "Yes. take it from
ILOSTAT"). Each ratio uses the population of the rule, or the total
population when the rule names none. The last line of NUMBERS is the rule
line, for example "rule: a weight for each quarter period (k = 4). Each
period sum is within 10% of the population aged 15 and over, so weight_q =
wgt and weight = wgt / 4." With no population the rule line is absent, and
the flag of the missing population stays.

The band rows of the wage card (build B4b, item 17). Owner, 2026-10-01: "Ok
if no exact amount then lets impute the wage_no_compen using the midpoint,
for the top band, just use the minimum". A wage_no_compen from earnings
bands (the operation band_midpoint) shows one LOGIC line for the rule, then
one row for each band: the band code with its label (the dataset label or
the code label source), the bounds and the value, for example
`1 "Below 1,000"  0 to 1,000  -> 500`, and `2,000 and over` for the open
top band.

The formula lines of the operation arithmetic (2026-10-08). Owner,
2026-10-08: "We should expouse artihmetic operations for the variables
involving numbers, like wage, like unempldur_l, whours. etc...". Since the
October 14 update, every active numeric output can use the same formula
and card display, including integer variables and numeric categories.
A variable constructed from a formula shows two LOGIC lines:
- `formula: unempldur_l = 12 x s5q2 (years) + s5q3 (months)`. x and / come
  before + and -. A term gets brackets when its form ranks lower than its
  parent, or when it is a later term of the same rank, for example
  `rev (cash) - (c1 (cash) + c2 (cash))`. Every argument of minimum,
  maximum, round and floor has brackets, and such a form has brackets as a
  term of +, -, x or /: "the smaller of (a (u)) and (b (u) + c (u))",
  "(x (u)) rounded to the nearest whole number", "(x (u)) rounded to the
  nearest 0.5", "rounded down to a whole number of (x (u))". So two formulas
  with different values never show the same words.
- `blank rule: ...`: "a blank X or Y counts as 0" for the zero columns, "a
  blank X or Y gives a blank <variable>" for the blank columns, "a missing
  code (X 99; Y 98) gives a blank <variable>" when a column has declared
  codes, "a division by 0 gives a blank" only when a divisor holds a column,
  and "with every column blank, <variable> is blank" only when a zero column
  exists.

The words hold column names, units, the codes and the numbers of the
proposal only, never a data value. Under the Blank row of NUMBERS, one line
for each reason with its count: `a missing code (s5q2 99 or s5q3 98): N`,
`every column blank: N`, `h1 or h2 blank: N` (the blank columns), `a
division by 0: N`, `flag above the largest Stata number, left blank: N` (a
flag) and `template line, lstatus is not 2: N`. These counts add up to the
Blank row, and a result.json whose counts do not add up is refused. Then
one line for each zero column: `s5q2 blank, counted as 0: N`, the people
with a value whose column was blank. A count of 0 shows no line.

A pair of bracket variables (a lower and an upper bound) has no
predefined bands. The survey's own pairs are the bands, in one table.
Owner: "firmsize_l and _u jointly create the band btw, so we dont need a
predefined band for that unlike in others, age, hsize hours", and "Yes
same case for unempldur_l and _u."

## 5. The survey constants

Code fills harmonization ("GLD"), countrycode, year, survname, vermast and
veralt from the folder names, with no model call. All six share one summary
card with one approval: a table of variable, value and basis, with [a]
approve all, [k] skip and [c] code. A folder name that does not fit the
pattern sends that variable to the SUR fill batch instead.

## 6. What is built

- harmonize-compare part A (2026-10-07) changes no card. It writes the
  reuse plan, and every card source in it is `agent` or `built_by_code`.
  Part B adds the reused card, with [a], [s], [k] and [c].
- harmonize-compare part B (2026-10-07): the reused card. Code builds it
  from the draft of the reuse plan (origin `reused`), after the code cards
  and before the find. WHAT adds "reused from <survey> <version>, lines
  <first> to <last>", and NOTES gives the basis. The card keeps all four
  keys: [a] approves, [s] opens the conversation with the agent (paid),
  [k] skips and [c] shows the code. A parent with no approval gives "waits
  for", as on a model card.
- The reuse assessment (2026-10-21, with fixes on 2026-10-22): the card of
  a variable that the reuse assessment covers gets a REUSE block after WHAT.
  The block shows the recommendation (the route in plain words), the
  reference survey, the reason, one line for each source mapping
  ("source: <previous name> -> <current names>") and one line for each
  change. Each flag of the decision shows as a flag line in the block,
  folded and never cut. A check of evidence gives a flag: a cited page that
  the agent did not read, a cited page or program line past the end, or an
  input of the previous construction with no mapping. An input that changed
  after the assessment gives a flag too, for example "The target file
  persons.dta changed after the reuse assessment." A flag never blocks
  [a]. After an [s] revision the block adds "This was the starting
  recommendation." The record of the block
  is `reuse-assessment.json` in the attempt folder. A failed write of that
  record gives one dim line, and the next run writes it again. The block
  shows on the variable card, the unresolved card and the failure card.
  The block also shows one line for each new-source finding ("new source:
  <column> (<disposition>): <reason>") and shared-setup finding ("shared
  setup (<kind>): <description>") that names the variable, and one line of
  what the run did ("run: Fill got the assessed sources, and Find did not
  run."). A reuse decision that adds a source or needs adjusted sources, a
  better source for a reused variable, and a proposal that reads other
  columns than the assessed sources each give a flag line. The run writes
  the record only when it used the assessment, so a card whose assessed
  source the run refused has no REUSE block. The unresolved card of an
  assessed `unresolved` or `unavailable` variable has the LOGIC line "the
  reuse assessment needs more evidence, and no Find ran" or "the reuse
  assessment found no usable source, and no Find ran".
- harmonize-compare, check round 1 (2026-10-07): NOTES of a reused card
  flags each rename of its plan entry, for example "rename: Sex in GEO 2023
  V03 is Gender in this survey." Owner, 2026-10-06: "If different name we
  have to flag it".
- Built on harmonization-2 (757909d): the lstatus card with the route
  table, the questionnaire chain, the data logic, the NSO comparison and
  the readable colored code under [c].
- Built on harmonization-2 (d13729c): a card for any variable, starting
  with GEO.
- Built on harmonization-2 (f27a5e3): rule 1 on every card, the lstatus card
  included. GEO has `subnatid1` and `urban`: the owner deferred
  `subnatidsurvey`, because it needs the official report to see how the
  results were disaggregated. `subnatid1` and `urban` are coded at the
  household level: a proposal can add the household fill, and the card
  shows it in LOGIC and in NUMBERS.
- Built on harmonization-2 (build B1, 6b5c8e0): the unresolved card
  (WHAT, SOURCE when a column is named, one LOGIC line with the reason,
  NOTES, a flag, and the keys [s] and [k] only), and the label of the code
  map on the recode table of a column with no value labels, for example
  `1 "widowed" (D2) -> 5 (widowed)`. A job card reads the approved lstatus,
  and the first card of a pair has the review line "Checked with its pair
  on the next card."
- Built on harmonization-2 (build B2, ad1e94c): the card of a
  result that code built (WHAT ends with "computed by code", NOTES gives the
  basis, and the keys are [a] [k] [c] with no [s]); one LOGIC line for each
  operation of the closed set, for example "pad Brunch to 4 (documented:
  column label), first two digits + 00"; the card of each automatic
  variable (the recode table of the official template, the counts by code
  and the checker, with the keys [a] [k] [c]) and its "waits for <parent>"
  card with the key [k] only.
- Built on harmonization-2 (build B2, stage 2, ad1e94c): rule 5,
  the constants card (a table of variable, value and basis, one decision
  with [a] approve all, [k] skip and [c] code, and the note that a wrong
  value means a wrong folder name); the keys card of `hhid` and `pid` (the
  parts with their prep roles and widths, the separator "-", the household
  count, the uniqueness of `pid` and the blank keys, with the same keys);
  the weight row of rule 4 (positive, zero, below 0 and Blank, then the sum
  of the weights for the whole file and for each period, each with its
  ratio to the total population (WDI, or ILOSTAT when WDI gives none), or a
  flag when `benchmarks.json` has no population); and the automatic cards
  in the run, each after the card of its parent.
- Built on harmonization-2 (build B2, stage 3, ad1e94c): the
  number row of rule 3 and the rows of rule 4 for `age`, `whours`, the
  pairs and `wage_no_compen` (the numbers card: one count for each value of a
  number with 12 values or fewer; else the bands, the flagged rows and
  the mean, median, min, max and SD, one a line since 2026-10-02; the pair
  table on the card of the upper bound, at most 12 pairs; the wage statistics of each pay period on the
  `unitwage` card); the detailed classification row of rule 3 (the short
  card of `industrycat_isic` and `occup_isco`: the rule in one line, the
  version with its match share and only the codes that are not in the
  list); the version card computed by code after its partner, and the
  derived `industrycat10` and `occup` cards with the comparison line of a
  broad column; and one LOGIC line for each fixed line of the template
  block.
- Built on fix/cards-waiting-occup-kept (hash pending, 2026-10-20; owner:
  "Yes"): the derivation fallback. When code cannot derive
  `industrycat10` or `occup` from the approved detailed variable, the card
  is a free copy of the fill agent's own proposal (origin
  `derive_refused`) with the NOTES flag "Code could not derive occup from
  occup_isco: <reason>. This card shows the agent's proposal." The reason
  is the message of the refusal, not only its error class. LOGIC has no
  "broad fallback" line on this card. With no agent proposal, the card is
  unresolved: LOGIC gives the reason, NOTES say "needed: A valid proposal
  from the agent ([s] on the card).", and [s] opens the conversation. The
  NOTES text "needed: A later version of the app" is gone from this path.
- Built on harmonization-2 (build B4a, hash bf9f718): the unresolved card
  of a variable that the fill did not reach ("not looked at" or "not
  finished").
- Built on feat/stop-one-variable (hash pending): the unresolved card of a
  variable that the person stopped with Escape during the fill (origin
  person_stopped). LOGIC says "stopped by you during the fill", NOTES says
  "needed: A new fill with your note ([s] on the card)." and "limit: You
  stopped this variable during the fill.", and the keys are [s] and [k]. A
  rerun treats this card with no decision as a skipped card. Owner,
  2026-10-06: "Yes, create a key to stop one variable".
- Built on harmonization-2 (build B4b, hash e5c90ee): items 13 to 28 of
  SPEC.md part B4b. A card has no CHECKER block, magenta block labels and
  a thin rule between its blocks. A fail or blocked result gives one check
  line for each failed check. A recode row shows its code label source.
  The lstatus card shows the variable label in "codes used" and the whole
  interpretation and chain. A card can show the scope flag, the weight
  rule line, the band rows of `wage_no_compen` and the last-request note.
  [s] on a model card opens a conversation with the agent (section 7, rule
  8).
- Built on harmonization-2 (build T, hash 9899792): the block labels are
  blue again (section 7, rule 2), and the short card titles (section 7,
  rule 9).
- Built on harmonization-2 (build D1, hash 710b472): NUMBERS of the
  `relationharm` card starts with the counts of the head rule, one count a
  line, and NOTES gives the head rule in one line.
- Built on harmonization-2 (build compare, hash 83a018c): the COMPARE
  block on every card whose attempt has comparison rows, the lstatus card
  included. One row is one line (source, year, published, ours, gap), then
  the pairing and the filters, a flag for a year that is not the survey
  year, and the flag of a gap of more than 10 points.
- Built on the branch routes (hash acc6d2e): the route card of every
  category variable (rule 3), the classification lines and the chain from
  the data (rule 3), and the data minimum of minlaborage and ed_mod_age
  (rule 3).
- Built on the branch lsfix (lstatus fix A, hash 9627133): the lstatus card
  follows the rules of every card. WHAT comes from the contract, and the
  decision lines say "lstatus approved" and "lstatus skipped for now". The
  UNIVERSE block is gone (section 1). NUMBERS flags a low eligible
  coverage ("labor status for 1 of 5 eligible people (20.0%, below 95%)")
  and a missing route ("no route gives unemployed (2)"). The comparison
  with the provided variables counts only the people inside the universe,
  and a comparison with no code alignment gives a flag. NOTES names the
  message of a conversation that revised the proposal.
- Built on harmonization-2 (build code compare, hash e8d3f13): the COMPARE
  block of the cards of lstatus, educat7, industrycat10, occup, empstat,
  urban and male starts with the stored series, computed by code with no
  model request (stored_compare.py): one table for each source and year
  (the measure, ours, the published value, the gap), the source line, a
  flag for a year that is not the survey year, and one line for each series
  with no value. Owner, 2026-10-04: "its just code you can run".
- Built in build D2b (branch d2b, hash 64d7397): the version pair of
  rule 3 (isic_version on the card of industrycat_isic, isco_version on the
  card of occup_isco, one decision for both), and the crosswalk counts of
  rule 3.
- Built on the branch d2a (hash 5240c3b; route table b156cdb; rule check 8ab8b95): the rule line and the template
  lines of potential_lf, underemployment and nlfreason (rule 3), the hsize
  card with the households by size (rules 3 and 4), the route table
  after the template lines on every route card (rule 3), and the flags of
  the rule check of potential_lf and nlfreason (rule 3).
- Built on harmonization-2 (option B, hash 899e49d): the lstatus card from
  the LS fill, with the chain from the data of rule 3 when no document
  prints the chain. The card of a printed chain is the card of 7a906b8,
  line for line.
- Built on harmonization-2 (the subnatid1 rule "code - name", hash
  5699d55): the subnatid1 recode table with the text "<code> - <name>"
  that code writes from the labels.
- Built on harmonization-2 (the minimum ages from the data, hash 024e274):
  the card of the value from the data of minlaborage and ed_mod_age
  (rule 3).
- Built on harmonization-2 (the number routes, hash ab23fc5): the route
  card of firmsize_l, firmsize_u and wage_no_compen (rule 3), with the
  numbers of section 4.
- Built on the branch feat/earlier-years (the earlier years, hash pending):
  the tool `earlier_harmonization` in [s] on every model card, and the
  source line under the reply (section 7, rule 8).
- Built in release 26: the key `[r] review the cards` on each card of the
  card order (the card of one variable, of a group, of a local failure,
  the automatic card and the card that waits for a parent). The key is the
  last key on the second line of the keys, so the first line does not
  change. `r` saves nothing and shows the list of the cards of the run: each
  earlier card with its decision, then the card on the screen with the
  words "this card". A number or a name opens an earlier card with all its
  keys. A new decision runs again each later card that reads it. `r` on an
  opened card closes it with no change, and Enter goes back to the card of
  before. A card that the end of the run opens, and a card that runs again
  after a change, have no `[r]`. Owner, 2026-11-15; mockup approved on
  2026-11-16.
- Built in release 26: the weighted counts of a route card and the new
  computation after a new weight or age (section 2).
- Built in release 26: the card list of a finished survey. When `Programs`
  holds the do-file with the standard GLD name, `harmonization "<folder>"`
  opens the list of all cards at once. A card with no decision shows as
  "undecided".
- Not built yet: rule 2 (build D), and the rows of rule 4 for `whours_2`
  and the annual hours, whose variables are deferred.

## 7. The checks and the display of the card (build B4b)

The owner set these rules on 2026-10-01. Each rule applies to every card,
unless the rule names a card.

1. No card has a CHECKER block. Owner: "Can we also remove the checker in
   the output? we dont need that". The checks still run, still decide
   [a], and stay in checker.json.
   - A pass or review result reads "Ready for your decision", and [a]
     approves it at once. The "Type reviewed" prompt is gone. The [a]
     answer is the acknowledgement of a review result, so approval.json
     keeps `review_acknowledged` true.
   - A fail or blocked result reads "Approval is unavailable for this
     result". Under that line, each failed or blocked check gives one
     check line with its reason: `<check words>: <message>`, or
     `<check words> (N findings): <message>` for two or more findings of
     one check with one message. A group card names the member first:
     `year: metadata value: <message>`.
   - A review finding gives no line. The approved default: the review
     lines do not move to NOTES. The flags inside LOGIC and NUMBERS stay,
     because they come from the checker metrics.
   - CHANGED (2026-10-27, check audit): a content check that gave fail
     gives review with its count now, so [a] stays open, and NUMBERS shows
     one flag line for it, for example "a blank identifier: 2 people", "no
     head, or more than one head: 3 households", "differs from the
     documented value 2023: 4 people" or "the construction differs from the
     weight rule: wgt is an annual weight: weight is a copy of wgt". The
     review of classification_inventory names the columns that the
     candidates leave out, and original_industry_zero gives its count. A
     group card puts the member name first in NUMBERS, and the pair card of
     a version puts its line in NOTES. Owner, 2026-10-17: "checks flag,
     never block".
   - CHANGED (2026-10-27, check audit): a flag of the fill is one note with
     the flag mark in NOTES: "The find marked <variable> as one question,
     but the proposal uses routes.", the flag of a route whose chain comes
     from the questionnaire when the documents print no skip rule, "Route
     N: no document prints the filter of E2, and the route has no data step
     for it." and "The proposal cites no question, although the survey has
     a questionnaire." These were refusals of the fill. A route or a
     construction that the person directed gets no such flag.
2. The block labels (WHAT, SOURCE, LOGIC, MAP, NUMBERS, NOTES, and
   COMPARE when a card has comparison rows) are blue in the styled screen:
   the same color as the title box and the verdict rule (ANSI 36, which
   the theme calls cyan). The plain screen does not change. The lstatus
   card had a UNIVERSE block until 2026-10-04 (section 1). Owner, 2026-10-02: "Change the color -- i dont think we
   used magenta for that i the harmonization consople? i think we used
   blue or something?", then "no i like the blue". (Build B4b made them
   magenta. Owner, 2026-10-01: "magenta!".)
3. A thin rule separates each block of a card from the next one. The rows
   inside a block keep their blank lines and get no rule. Owner: "maybe no
   need lines between rows, just line between WHAT SOURCE, etc...
   UNIVERSE LOGIC just to separate them? I think white space is enough to
   separate the rows". The rule takes the place of the blank line before
   each block but WHAT, so a card keeps its height.
4. On the lstatus card, "codes used" names each source column with its
   variable label in parentheses, for example `wklw (worked last week)`.
   A column with no variable label shows the name alone. Owner: "maybe
   here we could put the label in parentheses like wklw (label)".
5. On the lstatus card, the interpretation column of the data table and
   the questionnaire chain of each route show their whole text, folded
   over as many lines as they need, with no cut. Owner: "i think the
   interpretation column is not complete. its truncated" and "can we just
   show as many lines".
6. The label of every recode row. When the dataset has no value label for
   a stored code, the row shows the label that the agent used and its code
   label source. Owner: "How did it know that 1 is no education? Maybe we
   need a map output there showing how those missing labels map to the
   labels in the questionnaire or codebook". A printed question of a PDF
   keeps the B1 form, for example `1 "widowed" (D2)`. Another source names
   the document and the sheet or the page, for example
   `1 "no education" (DataLayout-Records1, sheet Records1-5)`. MAP starts
   with one line for each code label source, for example
   `labels of re_ed: Records1-5 on DataLayout-Records1.xlsx, sheet
   Records1-5 (7 codes)`. The recode label rule (CHECKERS.md) checks the
   label of every observed mapped code. Since 2026-10-17 a code with no
   checked label gives a label flag in NOTES, one line for each column with
   every code, for example (invented) `limit: Code 9 of q31 has no value
   label and no cited source. The agent mapped it to 1 Paid employee.` The
   flag shows the file name of the document and never stops [a].
7. A card whose proposal came from the last allowed request of its session
   shows "submitted on the last allowed request of the fill" as the first
   NOTES line. Owner: "i also want a note in the card saying submitted on
   the last allowe request of the fill".
8. [s] on a model card opens a conversation with the agent of the
   variable (the **card conversation**). Owner: "lets just do A... then
   that convesatoin agent can also revise the proposal".
   - A model card is the variable card and the unresolved card of a model
     proposal, or of the reasons no_source, find_failed, fill_failed,
     fill_stopped, cannot_run and result_changed, and the free copy of a
     changed result (result_changed_copy, 2026-10-27). The lstatus card is a
     model card too, and so is its free copy with the labor-age rule
     (labor_age_rule). CHANGED (2026-10-04, lstatus fix A1): before, the
     lstatus card kept the note. Owner, 2026-10-04: "the spawn agent still
     ask what should the agent change, you need to do a deep review of
     lstatus somethings wrong there".
   - The conversation of the lstatus card uses the LS payload (it used
     the LAB payload before 2026-10-05, option B). Its evidence is the LS
     find: every question of the saved questionnaire extract, or with no
     document the find from the column index, the column index and the
     printed labor universe. Its prompt adds the labor-status rules
     (prompts/card-conversation-lstatus.md). It never reads the
     questionnaire: with no saved extract, one dim line says so, and the
     agent works from the card and the message. A revised lstatus proposal
     gets no automatic revision.
   - [s] asks: "Ask the agent a question or ask for a change (an empty
     line ends the talk): ". The agent answers a question in text. When
     the person asks for a change, the agent sends a revised proposal
     through the normal checks. The program then says "Revised <variable>
     proposal received" and shows the new card with its keys.
   - CHANGED (2026-10-07, small [s] context): each message gets a mode
     from its words. Owner, 2026-10-06: "yes, we need to fix that [s]
     code". A question about the data, the documents or a comparison
     opens **question mode**: the agent gets the card facts, the column
     names, the document list and the message, the short prompt
     (prompts/card-question.md), and the data and look-up tools. It gets
     no output schema, no contract and no fill evidence, and it cannot
     change the proposal. A message with a change word at the start of a
     clause (for example set, use, change, recode, build) or a change
     phrase (should be, instead) opens **change mode**, the full context
     of before, with the look-up and compare tools that its words ask for.
     A comparison request (a word of compare or benchmark) is always a
     question. When in doubt, the mode is question mode.
   - CHANGED (2026-10-08, no word triggers): no word of a message picks the
     mode, the tools or a look-up. Owner, 2026-10-08: "Agree let th emodel
     judge by meaning not word rules. please no word triggers...". Every
     talk starts in question mode, and every message gets the data tools,
     the search and read tools, the comparison tools and, when a year is in
     reach, `earlier_harmonization`. The agent judges by meaning whether to
     read, to compare or to look at another year, and it calls
     `request_change` when the message asks for a change. Code runs no
     look-up of another year by itself. The token question of a comparison
     comes at the first comparison tool that the agent calls in a message
     ("The agent wants to compare with published figures."); after Enter,
     "No comparison tool runs for this message.". The help line is "The
     agent reads the documents, other GLD years and published figures when
     it judges them useful. Esc stops this message." The rules below that
     name look-up words, compare words or earlier-year words are the
     history of the rule.
   - CHANGED (2026-10-07, small [s] context): when the agent in question
     mode says that the message asks for a change (`request_change`), the
     screen says "The agent says that this message asks to change the
     proposal.", names the tokens of one request of a change session, and
     asks "Type yes to send the message as a change (Enter skips): ". Only
     a typed yes sends the message again, in change mode, with the earlier
     messages and the temporary variables of the question session. A
     change session stays in change mode.
   - CHANGED (2026-10-07, small [s] context): no tool definition lists the
     column names. A column argument is a string with a short description,
     and the tool refuses a name that is not a column. The first message of
     a fill and of question mode lists the column names once
     (`column_names`); the LS fill has the column index. Owner, 2026-10-06:
     "no thats fine... we need descriptions".
   - The question is cyan, so it does not look like the reply (owner,
     2026-10-02: "i mix that up with the response"). One dim help line
     comes first. The reply comes under the dim label "agent". The styled
     screen renders it as the readiness and prep chats do (markdown in a
     dim panel). The plain screen puts "│ " before each reply line and
     removes the markers ** and backticks; a bullet stays a bullet.
   - A message offers the search and read tools only when it asks for a
     look-up: "look up" (or "look it up"), or a word that starts with
     search, questionnaire, codebook, page or document. CHANGED
     (2026-10-03, hotfix): "find" and "check" are no longer look-up words,
     so "check the codes" asks about the card. CHANGED (2026-10-03,
     compare): "look" alone is no longer a look-up word, and a comparison
     word (compare, comparison, benchmark, official report, WDI, ILOSTAT)
     offers the comparison tools. A direct instruction gives
     the revised proposal in one request, and its card shows "set by you in
     the conversation: <the message>" in NOTES. Owner, 2026-10-02: "it
     should just do what i told it to do".
   - Escape while the agent works stops that message only: "Stopped. That
     message was not answered. The gateway may still bill the request that
     was cut." The help line says "Esc stops this message." The
     conversation keeps its state from before the message, and the
     question comes again. A reply that comes after the cut changes
     nothing. A next message that comes before the cut request ends waits
     for it, with one dim line: "The stopped request still runs. This
     message waits until it ends." Ctrl-C stops the run while the agent
     works, and the completed work is kept. On Windows, Ctrl-C copies
     text, and Ctrl-Break stops the run. Owner, 2026-10-02: "can we not
     use control C to stop one message can we use escape?". At the
     question, the message is typed in the chat box (2026-10-22): there
     Ctrl+C clears the draft and does not stop the run.
   - An empty line ends the conversation, and the key row of the same card
     comes back. A line with no printable character (an Escape and Enter)
     ends it too (2026-10-04, lstatus fix A1); before, it went to the agent
     as a paid message. CHANGED (2026-10-27, the card agent): a message has
     no length limit. It held at most 4,000 characters. Owner, 2026-10-26:
     "Don't add a check on what I'm saying."
   - CHANGED (2026-10-27, the card agent): the talk is one session with no
     modes. The agent reads, answers and changes the card in the same turn,
     and one dim status line under the label "agent" names each step. After
     an accepted change the talk shows the words of the agent, then
     "Applying the change...", and the card comes back. On an unresolved
     card `s` starts at once with no typed message. A part that the person
     directed carries an evidence item of kind `person_instruction`.
     Owner, 2026-10-26: "Yes please".
   - CHANGED (2026-11-12, chat box first): on an unresolved card `s` opens
     the chat box first, as on every other card. The box says "Ask the
     agent about this card, or press Enter and the agent tries to resolve
     it". A typed message is the first message of the talk. An empty Enter
     in this first box starts the agent on the card with no typed message,
     as `s` did before. The end of input ends the talk. In every later box
     an empty line ends the talk. This holds on the local-failure card
     too. Owner, 2026-11-12: "it doesnt let me ask a question... it just
     auto-prompts for me".
   - CHANGED (2026-10-27, the card agent marks): LOGIC shows the dim words
     "set by you" at the end of each mapping row, route and construction
     line that the person directed. The words are no flag: they have no
     flag color and no count. No check refuses or flags such a part; only a
     value of the wrong type for the do-file stops it. The content checks
     leave out the rows of such a part. A content check that counts a blank
     row as a fault (the household heads, a blank identifier, the eligible
     coverage) keeps the result of the same values with no mark, so a mark
     never makes a check result worse. In NUMBERS, the values outside the
     GLD codes that a directed part made have their own row, "Other values
     (set by you)", with no flag, so the table still adds up to the people
     asked. The row "Other values (not a GLD code)" and the line
     "Unexpected <variable> values" count only the other values outside
     the codes. A table with the "before" column of the head rule keeps
     one row for all of them. Owner, 2026-10-26: "Don't add a check on
     what I'm saying."
   - CHANGED (2026-10-27, do-file notes): the do-file gets no line "Coded
     by the reviewer" for a directed part, and no line of the do-file
     names the person. The placeholder of a variable that the person set
     to missing says "set to missing". The "Note:" line of a label flag
     has no words "Applied at your request."; the card keeps them. Owner,
     2026-10-27: "Not say or log that it was done by me."
   - CHANGED (2026-10-27, do-file notes): in the talk the person can ask in
     any words to add, change or remove a comment, a caveat or a note in
     the do-file. The agent sets the **do-file notes** of the variable with
     `set_do_file_notes`, in the person's meaning and close to the person's
     words. The talk confirms each change in one green line, "The do-file
     gets this note: <note>" or "The do-file no longer gets this note:
     <note>". The card shows again with each note in NOTES as "do-file
     note: <note>", after the other notes, so the person sees what the
     do-file will say before the decision. This works on every card with
     a talk: a model card, a card that code computed, an unresolved card,
     a local-failure card and a reopened card. The resolve turn cannot set
     a note, because no person has typed yet. The group cards of the survey
     constants and the keys, and the automatic cards, have no talk, so they
     get no note. Owner, 2026-10-27: "Let's say we have a missing
     variable. I want to add it a caveat in the do file as a note."
   - CHANGED (2026-10-27, do-file notes): the decision keeps the do-file
     notes that the card shows (`a`, `k` and `m`), and the do-file gets the
     notes of the decision. A note that changes after a decision needs a
     new decision on the card. The end of input on a reopened card keeps
     the decision of before with its notes, and one dim line says "<variable>
     keeps the do-file notes of its earlier decision. Decide on the card to
     change them." when the talk changed them.
   - CHANGED (2026-10-27, the card agent marks): `s` opens the talk on a
     card that code computed (also a version and the count of hsize), and
     on the local-failure card, where the agent starts at once with the
     failure text as its issue (since 2026-11-12, after an empty Enter in
     the first chat box). A broad variable that code derives from an
     approved detailed variable keeps no talk, because code builds it again.
   - CHANGED (2026-11-12, the talk on a derived card): `s` opens the talk
     also on the card of `industrycat10` and of `occup` that code derived
     from the approved detailed variable. A change that the runtime accepts
     stays: code does not derive the variable again in the same run or in
     a later run, and the do-file gets the change. When `industrycat_isic`
     or `occup_isco`, or its version, gets a new approved result after
     such a change, code derives the variable again. The new card has no
     decision, and NOTES says "Code derived <variable> again, for example
     after a new approved result of <detailed variable> or <version>. Your
     change of <variable> in the talk is not in this result. [s] opens the
     talk to make the change again." The attempt of the talk stays in its
     folder.
     The card that waits for the version keeps its one line, and a version
     and hsize do not change. Before, `s` on the derived card asked for a
     note and ran the same code again. Owner, 2026-11-12: "There ahould be
     spawn agent option for industrycat10 and occup".
   - A message that asks about an **earlier year** (a year in reach, or a
     word of do-file, do file, dofile, earlier year, previous year, earlier
     GLD, previous GLD) offers the read-only tool `earlier_harmonization`.
     Code runs one look-up before the first request and adds it to the
     message, so a typical question costs one request. Under the reply, one
     dim line names the source of each look-up, for example "Earlier year:
     GEO 2022, GEO_2022_LFS_V01_M_V03_A_GLD_ALL.do, lines 829 to 878". The
     help line names the words. Such a message with no source (WDI,
     ILOSTAT, a report) gets no comparison tool and no token question, and
     a word of compare still takes away the submit tool. Owner, 2026-10-06:
     "we need to have an agent that can look at previous GLD years for that
     country". CHANGED (2026-10-07, earlier years in both modes): question
     mode and change mode both offer the tool and the look-up. In question
     mode a word of compare also takes away `request_change`.
   - Each message allows 10 requests, and a message stops after 3 requests
     with no progress. Every request is paid, and the end line counts it.
     A failed request ends the conversation with one line ("The
     conversation stopped: ..."), and the card stays.
   - [s] kept the note ("What should the agent change? ") on the
     local-failure card, a card whose parent has no approval (other than a
     "waits for" card), the keys_unclear card, the person_stopped card
     (CHANGED 2026-10-06, Escape stops one variable: [s] there ran one
     small fill with the note, billable), and the cards that code rules
     decide: `isic_version`, `isco_version`, `hsize`, and `industrycat10`
     and `occup` when the detailed variable is approved. A card that code
     built had no [s]. On the version pair card (build D2b), [s] is the [s]
     of the detailed variable; the version attempt of the pair stays
     undecided, and the revised detailed card gets a new version attempt.
     A note with no printable character, for example an Escape and Enter,
     is no note. CHANGED (2026-11-14, [s] on every card): [s] opens the
     conversation on each of these cards, and they ask for no note. Only a
     "waits for" card of industrycat10 or occup whose parents have an
     approval now keeps the note. The card loop derives such a card before
     it shows.
   - CHANGED (2026-10-20, the waiting cards; owner, options A and B:
     "Yes do this"). [s] on every "waits for" card of a variable that an
     agent fills opens the conversation, the lstatus card included. While
     a parent has no approved result, the conversation answers questions:
     its first message holds `waits_for` (the parents and the route to the
     card of each parent: stop with Ctrl+Break, run the section of the
     parent, approve it, run again). A change request gets one plain line,
     "<variable> waits for <names>. The card does not change until it has
     an approved result.", and no change session starts. When every parent
     is approved now, the conversation is the normal one, so a change gives
     the card its proposal. On a "waits for" card of a variable that code
     makes, [s] showed one line, "<variable> waits for <names>. Code makes
     <variable> after it has an approved result, so no agent runs.", and
     saved no note. Before, [s] kept the note on every "waits for" card,
     and only the lstatus card got a line (2026-10-04, lstatus fix A1).
     CHANGED (2026-11-14, [s] on every card): [s] on a "waits for" card
     of a variable that code makes also opens the conversation with the
     wait. No card shows that line now. A "waits for" card of
     industrycat10 or occup whose parents have an approval now gets its
     result from code before it shows.
   - CHANGED (2026-10-20, the earlier decisions; owner, design B). A card that an earlier run decided shows no card, as before. At
     the end of the run (a section run, the Tier 1 run or the whole run),
     one list names each such card with the decision, the run mode and the
     date, and asks "Type a number to reopen a card, or press Enter to go
     on." A reopened card shows with its normal keys, and its new decision
     replaces the old one. No line of the list is cut. CHANGED (2026-10-27,
     check audit): a reopen is never refused. A card that changed since
     the list showed opens as it is now. A saved card that does not pass
     the check of this run opens as an unresolved card result_changed with
     the reason and [s]. Owner, 2026-10-26: "Stop being so anal".
   - CHANGED (2026-10-27, check audit). An approved result whose new run
     gives another result gets a free copy of the same proposal (origin
     result_changed_copy; a proposal that code built keeps code_built).
     NOTES shows the flag that starts "A new run of the approved
     <variable> proposal gave another result", and [a] approves the new
     result with no model call. [s] opens the conversation, as on the model card.
   - CHANGED (2026-10-27, check audit). A card says before [a] when the
     export keeps the do-file a draft. NOTES shows a flag when Stata cannot
     write the construction ("Stata cannot write these routes, so the
     do-file stays a draft until they change" on the lstatus card), and
     when a declared input comes later in the pinned GLD template ("The
     export holds <variable>, so the do-file stays a draft: approved input
     <later> appears after <variable> in the pinned template; revise the
     proposal or template before verification"). [a] stays open.
   - CHANGED (2026-10-20, the waiting cards). The key [s] says
     "(billable)" only when [s] can make a model call: a conversation, or
     a note that leads to a fill. The note of a card that code rules
     decide, the note of a card whose parent has no approval and the line
     of a "waits for" card that code makes showed "[s] spawn agent" with no
     "(billable)". One rule decides it for every card
     (section_run.spawn_billable). CHANGED (2026-11-14, [s] on every
     card): [s] opens the conversation on every card that shows, and every
     conversation is billable. So the key says "(billable)" on every such
     card. No card shows the line of a "waits for" card that code makes.
9. The box "GLD HARMONIZATION · <survey>" shows once, before the first card
   of one harmonization command. A resumed run is a new command, so it
   shows the box again before its first card. The title box of each card
   holds `<template name> (<agent>) <k>/<n> · <variable>`, for example
   `Survey & ID (SUR) 9/14 · wave` and `Labour (LS) 2/3 · lstatus`. Owner,
   2026-10-02: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every
   variable? Because we just want that at the very first... then in the
   succedding ones, it should jsut be Survey (SUR -- whatever SUR (say
   1/10) whatever space dot space WAVE is in the do file template".
   - The template name is the section title of the do-file template
     (`templates/GLD_Harmonization_Template.do`): SUR is Survey & ID, GEO
     is Geography, DEM is Demography, EDU is Education, and LS, JOB, IND,
     OCC and WAGE are Labour. Owner: "Ys the so file trmplate names". The
     map is `schema_catalog.TEMPLATE_SECTIONS`.
   - k is the place of the variable in the variables of its agent
     (`schema_catalog.AGENTS`), counted from 1, and n is the number of
     those variables. The variable is the GLD name, in lowercase.
   - A card of several variables shows the places and the names, for
     example `Survey & ID (SUR) 7-8/14 · hhid, pid`. A gap gives two runs,
     for example `1,3-6/14`. A title longer than 62 characters is cut with
     "...", so the box keeps its width of 68.
   - An automatic variable (`educat5`, `educat4`, `industrycat4`,
     `occup_skill`) is not in an agent. Its title has the template name and
     the agent of its parent and no k/n, for example
     `Education (EDU) · educat5`.
10. The card cuts (option C6 of the screens brainstorm). Owner, 2026-10-02:
    "Yes to the four options in screen report".
    - SOURCE has no "questionnaire <file>" rows. The plan page and the
      questionnaire prompt name the same files.
    - WHAT has no "proposal: proposed" line. A partial result keeps
      "proposal: partial", because on a partial card it is the only partial
      signal, and an unresolved card keeps "proposal: unresolved". A card
      that code built says "computed by code".
    - On a card whose universe is everyone, NUMBERS has no zero lines for
      "not asked" (section 1, rules 3 and 4).
    - The survey prefix of the title is gone (item 9).
    Every other line stays, and a count that is not zero always shows.
11. One fact a line (section 1, rule 6). Owner, 2026-10-02: "Card universe
    line two lines yes". A fact line has its name in a column of 15, then
    its value, for example `universe       everyone` and `people asked
    121,665`. The universe and the people asked, the recall period of the
    lstatus card (the first fact of LOGIC since 2026-10-04; it was in the
    UNIVERSE block), the comparison with the provided variables
    (the names, agree, disagree and each group) and the statistics of a
    number (mean, median, min, max, SD) each take one line a fact.
12. No cut with "..." in SOURCE and "codes used" (2026-10-08, card no
    cuts). Owner, 2026-10-08, on the mockup: "Yes tahts perfect!", and "we
    don't like trunctation.... dont put ...".
    - SOURCE: each cell wraps at its words inside its column (source
      variable 15, kind 15, question 35, each with a gap of 1). The next
      lines of the question start under the question, 32 spaces in. The page
      stays on the first line of the row. A name longer than its column
      folds after an underscore. A short row keeps its one line.
    - "codes used" of a route card stays horizontal, one line for each
      column (`e1   1 = Yes, 2 = No`). It shows every code of a column up
      to 50 (`CODES_USED_LIMIT`); above 50 the line ends with "and N more
      codes". A line wraps between two codes, never inside "code = label";
      a pair longer than a whole line wraps at its words. One blank line
      separates two columns. A column name longer than 20 characters has
      its own line. Owner: "i like it that way like horizontal because that
      saves space... but we don't like trunctation.... dont put ..." and
      "so up the limit is up to 50 codes".
    - "codes used" of the lstatus card stays vertical, one code a line
      (`  1 = Yes`). It has the same limit of 50 codes; above 50 the last
      line says "(N more codes in the profile)". A long code label wraps
      onto the next lines, under the label. The variable label after the
      column name (rule 4) wraps inside its parentheses, under the label.
    - The privacy gate of the profile does not change: a withheld column
      says "codes not listed" with its reason. MAP keeps its limit of 15
      rows.
