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
   the people outside the universe. It is not part of any percentage.
4. Under "not asked", "of which answered anyway" gives the people outside
   the universe who still have an answer in a column that gives the
   variable's value: a raw answer that the construction reads. A column
   that only a printed filter or the scope reads does not count (B4b
   simulation fix F2, 2026-10-01). A count above zero is flagged. It points
   to a wrong universe rule or to data-entry errors.
5. The weighted column uses the same universe.

For lstatus, employed, unemployed, outside the labor force and no status
are all inside the universe. On GEO_2024_LFS:

    NUMBERS    universe: Age >= 15 · 58,978 people asked
               Employed                      27,351   46.4%
               Unemployed                     4,190    7.1%
               Outside the labor force       26,005   44.1%
               No status (no route fits)      1,432    2.4%
               ---------------------------------------------
               not asked (outside the universe)  11,838
                 of which answered anyway             0

The four rows inside the universe add up to 58,978. The 11,838 people
under 15 are outside the universe and outside the percentages.

## 2. Weighted results after weight

After the owner approves the GLD weight, every later card adds a weighted
share next to each count. SUR, which holds weight, runs first. A person
with no weight is left out of the weighted column, and a flag gives the
count. Before the approval, the card says that it is not weighted yet.

## 3. The middle of a card follows the data type

- Routes (lstatus): the questionnaire chain and the data logic of each
  route, the route table and the comparison with provided NSO variables.
- A categorical recode (for example marital, urban, male): a table of
  each stored code and label and the GLD code it maps to; NUMBERS gives
  the count of each GLD code.
- A number: LOGIC gives the rule (a copy or a derivation); NUMBERS gives
  counts in bands where section 4 has them, and the summary statistics
  mean, median, min, max and SD. Min and max are one person's value each.
  The owner approved them as an exception to the data rule on 2026-09-30:
  "min and max".
- A version constant (isic_version, isco_version, icls_v) shows on the card
  of its classification variable (industrycat_isic, occup_isco, lstatus),
  and [c] shows the code of both. Owner: "so when we show the code, we
  show the code for isic_version, industrycat_isic as well."
- A detailed classification (industrycat_isic, occup_isco): LOGIC gives
  the rule in one line, then the version with its match share, then only
  the codes that match no list. The card does not list every stored code.
  Owner, 2026-09-30: "Why do we need to see the codes for industry and
  occupation?" and then "Yes".
- A constant of the survey (year, int_year, minlaborage, ed_mod_age): the
  value itself, because it is a setting of the survey and not an answer.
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
| hsize | 1, 2, 3, 4, 5, 6, 7-9, 10+ | 0 or below; hsize equals the member count of the household |
| whours, whours_2 (per week) | 0, 1-14, 15-29, 30-39, 40-48, 49-60, 61-84, 85-111 | 112-167 implausible (16 x 7); 168+ impossible (24 x 7) |
| t_hours_total, t_hours_others (per year) | 0, 1-499, 500-999, 1,000-1,999, 2,000-2,999, 3,000-5,823 | 5,824-8,735 implausible (16 x 7 x 52); 8,736+ impossible (24 x 7 x 52) |
| unempldur_l and unempldur_u (months), one shared table | the survey's own lower-upper pairs, with counts | lower above upper |
| firmsize_l and firmsize_u (workers), one shared table | the survey's own lower-upper pairs, with counts | lower above upper |
| weight, weight_q | positive, zero, blank | below 0; the sum of the weights for the whole file and for each period of a pooled file, next to the WDI total population (SP.POP.TOTL) and the WDI population aged 15 and over, with the ratio; the rule line of the weight rule |
| wage_no_compen | no bands: the summary statistics, per pay period in unitwage | below 0; the pay period in unitwage |

The sums on the card are from the owner, 2026-09-30: "Yes lets add that
population" and "Yes agree with the sum for each period". A blank weight
is not an error by itself: people outside the weight universe stay blank.

The weight rule (build B4b, item 16). Owner, 2026-10-01: "compare the sums
with the population of the weight's universe; within 10% is close; an
annual source weight gives weight = source and no weight_q; a period weight
gives weight_q = source and weight = source / k; any other result shows the
ratios, and the agent reasons. The benchmark step also fetches the
population aged 15 and over." The card shows the line "WDI population aged
15+ <year>" after the total population when benchmarks.json holds it. Each
ratio uses the population of the rule, or the total population when the
rule names none. The last line of NUMBERS is the rule line, for example
"rule: a weight for each quarter period (k = 4). Each period sum is within
10% of the population aged 15 and over, so weight_q = wgt and weight = wgt
/ 4." With no population the rule line is absent, and the flag of the
missing population stays.

The band rows of the wage card (build B4b, item 17). Owner, 2026-10-01: "Ok
if no exact amount then lets impute the wage_no_compen using the midpoint,
for the top band, just use the minimum". A wage_no_compen from earnings
bands (the operation band_midpoint) shows one LOGIC line for the rule, then
one row for each band: the band code with its label (the dataset label or
the code label source), the bounds and the value, for example
`1 "Below 1,000"  0 to 1,000  -> 500`, and `2,000 and over` for the open
top band.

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
  ratio to the WDI total population, or a flag when `benchmarks.json` has no
  population); and the automatic cards in the run, each after the card of
  its parent.
- Built on harmonization-2 (build B2, stage 3, ad1e94c): the
  number row of rule 3 and the rows of rule 4 for `age`, `whours`, the
  pairs and `wage_no_compen` (the numbers card: one count for each value of a
  number with 12 values or fewer; else the bands, the flagged rows and
  "mean · median · min · max · SD"; the pair table on the card of the upper
  bound, at most 12 pairs; the wage statistics of each pay period on the
  `unitwage` card); the detailed classification row of rule 3 (the short
  card of `industrycat_isic` and `occup_isco`: the rule in one line, the
  version with its match share and only the codes that are not in the
  list); the version card computed by code after its partner, and the
  derived `industrycat10` and `occup` cards with the comparison line of a
  broad column; and one LOGIC line for each fixed line of the template
  block.
- Built on harmonization-2 (build B4a, hash bf9f718): the unresolved card
  of a variable that the fill did not reach ("not looked at" or "not
  finished").
- Built on harmonization-2 (build B4b, hash e5c90ee): items 13 to 28 of
  SPEC.md part B4b. A card has no CHECKER block, magenta block labels and
  a thin rule between its blocks. A fail or blocked result gives one check
  line for each failed check. A recode row shows its code label source.
  The lstatus card shows the variable label in "codes used" and the whole
  interpretation and chain. A card can show the scope flag, the weight
  rule line, the band rows of `wage_no_compen` and the last-request note.
  [s] on a model card opens a conversation with the agent (section 7, rule
  8).
- Not built yet: rule 2 (build D), the version pairs on one card of rule 3
  (build D), and the rows of rule 4 for `hsize`, `whours_2` and the annual
  hours, whose variables are deferred.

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
2. The block labels (WHAT, SOURCE, UNIVERSE, LOGIC, MAP, NUMBERS, NOTES)
   are magenta in the styled screen. Owner: "magenta!". The plain screen
   does not change.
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
   Records1-5 (7 codes)`. The recode label rule (CHECKERS.md) makes sure
   that an accepted recode has a checked label for every observed mapped
   code.
7. A card whose proposal came from the last allowed request of its session
   shows "submitted on the last allowed request of the fill" as the first
   NOTES line. Owner: "i also want a note in the card saying submitted on
   the last allowe request of the fill".
8. [s] on a model card opens a conversation with the agent of the
   variable (the **card conversation**). Owner: "lets just do A... then
   that convesatoin agent can also revise the proposal".
   - A model card is the variable card and the unresolved card of a model
     proposal, or of the reasons no_source, find_failed, fill_failed,
     fill_stopped, cannot_run and result_changed.
   - [s] asks: "Ask the agent a question or ask for a change (an empty
     line ends the talk): ". The agent answers a question in text. When
     the person asks for a change, the agent sends a revised proposal
     through the normal checks. The program then says "Revised <variable>
     proposal received" and shows the new card with its keys.
   - The question is cyan, so it does not look like the reply (owner,
     2026-10-02: "i mix that up with the response"). One dim help line
     comes first. The reply comes under the dim label "agent". The styled
     screen renders it as the readiness and prep chats do (markdown in a
     dim panel). The plain screen puts "│ " before each reply line and
     removes the markers ** and backticks; a bullet stays a bullet.
   - A message offers the search and read tools only when it asks for a
     look-up: a word that starts with look, search, find, check,
     questionnaire, codebook, page or document. A direct instruction gives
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
     message waits until it ends." Ctrl-C stops the run, at the question
     and while the agent works, and the completed work is kept. On
     Windows, Ctrl-C copies text, and Ctrl-Break stops the run. Owner,
     2026-10-02: "can we not use control C to stop one message can we use
     escape?".
   - An empty line ends the conversation, and the key row of the same card
     comes back. A message holds at most 4,000 characters.
   - Each message allows 10 requests, and a message stops after 3 requests
     with no progress. Every request is paid, and the end line counts it.
     A failed request ends the conversation with one line ("The
     conversation stopped: ..."), and the card stays.
   - [s] keeps the note ("What should the agent change? ") on the lstatus
     card, the local-failure card, every "waits for" card, a card whose
     parent has no approval, the keys_unclear card, and the cards that code
     rules decide: `isic_version`, `isco_version`, and `industrycat10` and
     `occup` when the detailed variable is approved. A card that code
     built has no [s].
