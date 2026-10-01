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

1. Every category, band and "blank" row counts only the people inside the
   universe. The percentages are shares of the people inside the universe,
   and they add up to 100%.
2. "Blank" is a person inside the universe with no value: asked, no
   answer, or no route fits.
3. Below a line, "not asked (outside the universe)" gives the count of
   the people outside the universe. It is not part of any percentage.
4. Under "not asked", "of which answered anyway" gives the people outside
   the universe who still have a value in a source column of the proposal.
   A count above zero is flagged. It points to a wrong universe rule or to
   data-entry errors.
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

## 4. Bands for numbers

| Variables | Bands | Flags |
|---|---|---|
| age | 0-14, 15-24, 25-64, 65+ | below 0 or above 120 |
| hsize | 1, 2, 3, 4, 5, 6, 7-9, 10+ | 0 or below; hsize equals the member count of the household |
| whours, whours_2 (per week) | 0, 1-14, 15-29, 30-39, 40-48, 49-60, 61-84, 85-111 | 112-167 implausible (16 x 7); 168+ impossible (24 x 7) |
| t_hours_total, t_hours_others (per year) | 0, 1-499, 500-999, 1,000-1,999, 2,000-2,999, 3,000-5,823 | 5,824-8,735 implausible (16 x 7 x 52); 8,736+ impossible (24 x 7 x 52) |
| unempldur_l and unempldur_u (months), one shared table | the survey's own lower-upper pairs, with counts | lower above upper |
| firmsize_l and firmsize_u (workers), one shared table | the survey's own lower-upper pairs, with counts | lower above upper |
| weight, weight_q | positive, zero, blank | below 0; the sum of the weights for the whole file and for each period of a pooled file, next to the WDI total population (SP.POP.TOTL), with the ratio |
| wage_no_compen | no bands: the summary statistics, per pay period in unitwage | below 0; the pay period in unitwage |

The weight rule is from the owner, 2026-09-30: "Yes lets add that
population" and "Yes agree with the sum for each period". A blank weight
is not an error by itself: people outside the weight universe stay blank.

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
- Built on feat/run-loop (build B1, hash: pending): the unresolved card
  (WHAT, SOURCE when a column is named, one LOGIC line with the reason,
  NOTES, a flag, and the keys [s] and [k] only), and the label of the code
  map on the recode table of a column with no value labels, for example
  `1 "widowed" (D2) -> 5 (widowed)`. A job card reads the approved lstatus,
  and the first card of a pair has the review line "Checked with its pair
  on the next card."
- Not built yet: rules 2, 4 and 5 (with the SUR, DEM and LAB builds).
