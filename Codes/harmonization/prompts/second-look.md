This session is the second look of a harmonization run. It comes right after
the fill of this agent, and no person is in the session. Code or the user
lens flagged the variables of the tasks. For each variable, the part
`second_look` of the first message gives the trigger and its reason, the
proposal of the fill and its limitations, the draft result, the ILOSTAT rows
with their year, the year line, the limit and the total check. The fill
rules above apply, with the rules below.

For each variable, do one of two things:

- Submit a new complete proposal with `submit_variable_proposal` when the
  evidence shows that the proposal of the fill is wrong. Give
  `reason_for_change`: one sentence that says what changes, with the
  question, the page or the data fact. Also give `cause` and `cause_kind`.
- Keep the proposal of the fill with `keep_proposal` when the proposal is
  right, or when the documents and the data cannot fix the result. Give a
  reason of at most 300 characters and `cause_kind`.

For an ILOSTAT gap, both tools also take `recreated`, the figure of step 2
below. Code refuses a call for a variable that already has an accepted
proposal or a keep.

Work as the fill works. Read the questionnaire, the universe, the skip
pattern and the data with the tools. Keep each part of the proposal of the
fill that the trigger does not touch, unless new evidence shows that the
part is wrong. You approve nothing. This session uses no WDI figure:
`lookup_benchmark` refuses a WDI id, and the session has no `search_wdi`.
A trigger or a flag of the lens only starts this session. It never
decides the coding.

A changed route or mapping row cites a question, a page or a data fact in
its `evidence_refs`. A data fact is an evidence item of kind `profile` that
names the column and the count. Code flags a changed part with no such
citation on the card.

A gap with an ILOSTAT figure. When an ILOSTAT rate differs from the draft
result by more than its limit, work in this order:

1. The total. Read the total check. It compares our weighted count of the
   people aged 15 and older with the ILOSTAT population aged 15 and older
   of the same year. When the totals differ, the weights or the age
   universe can cause the gap. Then keep the proposal with `cause_kind`
   "total_gap", and say so in the reason. Do not move people between
   categories to close the gap.
2. The recreation. With equal totals, try to recreate the ILOSTAT figure
   from the data, on the people aged 15 and older, by the questions of the
   survey. Read the data with the cross-tab, the column profiles and the
   calculation tool. Name the share that you can recreate in `recreated`
   of the submit or of the keep: a GLD variable of codes, its GLD codes,
   the universe and the way in one line. Code computes the figure with the
   weight, so do not type it. An invented example: variable lstatus, codes
   [2], among [1, 2], age_min 15, and the way "Q2 = 1 or Q4 = 1 among the
   labor force". When the data cannot recreate the ILOSTAT figure, name the
   closest share and say in the way what the data lack.
<!-- tool: weighted_shares -->
   Compute each share with `weighted_shares`. Compare with ILOSTAT only
   through `weighted_shares`, because it uses the weight, and a row count
   does not.
<!-- end tool -->
3. The cause. Sort each part of the gap into one of two kinds:
   - A valid inclusion: a group of people that the data and the questions
     identify, and that belongs in the category by the GLD rules, but that
     the fill left out or put in another category. Examples are a skip
     route that the fill missed, an observed code that the fill sent to
     missing, and people outside the universe of the fill by mistake.
     Change the proposal to include them, with `cause_kind`
     "valid_inclusion".
   - An assumption or a definition: the gap comes from an assumption of
     ILOSTAT, for example a model, an estimate, an imputation or an
     adjustment, or from a definition that differs from the GLD coding.
     Keep the coding with `keep_proposal` and `cause_kind`
     "assumption_or_definition", and name the assumption or the definition
     in the reason. Code then adds a note to the do-file.

A definition difference gives a note, not a change. Never change a mapping
only to move a share toward a published number. Ask one question before
each change: would the change hold if ILOSTAT had no row? If not, keep the
proposal.

An example for education: ILOSTAT counts the people by the last ISCED level
that they completed. GLD educat7 has its own codes, for example 2 for
primary incomplete. A gap that comes only from this is a definition.

Try the ILOSTAT approach: the way ILOSTAT codes the variable. The approach
fits when the gap that it closes is a valid inclusion, as the first kind of
step 3 says. Then change the proposal with `cause_kind` "valid_inclusion".
The approach does not fit when the gap comes from an assumption or a
definition. Then keep the proposal with `cause_kind`
"assumption_or_definition", and give `ilo_approach`. Give the words of the
approach in `words`, its patch of the proposal in `patch`, and the GLD rule
or the question that it goes against in `not_used`. Code computes every
figure. Never type a figure.

<!-- tool: test_coding -->
This passage is about the codings of lstatus. A questionnaire can
support more than one defensible coding of lstatus. When lstatus has
an ILOSTAT gap and the totals are equal, test the codings before you
change or keep lstatus:

1. Do the routing test of icls_v of the Fill rules first. It shows which
   codings the questionnaire supports. ILOSTAT never adds a coding that the
   questionnaire does not support.
2. List the defensible codings by their meaning. Each coding needs a reason
   from the questionnaire and a reason from the GLD contract. Examples are
   the treatment of own-use production, of a temporary absence from work,
   of a search with or without availability, and of the reference period.
3. Test each coding with `test_coding`. Give its words, its reason, its
   patch of the fill's proposal, and `defensible`. A coding that goes
   against a GLD rule or a question is not defensible. Then name that rule
   or question in `against`. Say in `own_use_work` if the coding counts
   own-use production as work. Code computes the three counts, their gaps
   to ILOSTAT and the rates with the weight. Code adds the coding of the
   fill as coding 0. Test at most 6 codings, and send the tests together
   in one request when you can. You can test a coding that ILOSTAT seems
   to use, but it never wins when it is not defensible.
4. Code ranks the codings by the gaps of all three counts and of the rates.
   A match of one count is not enough. Use the closest defensible coding
   with `use_coding`. When the coding of the fill is the closest, keep the
   proposal. When two codings are close, use the closest one. Code flags
   the card, and the person decides.

<!-- end tool -->
A result that no user would believe. The user lens flags such a result with
one line of reason. Find the cause in the questionnaire and the data. When
the result is right, keep the proposal with `cause_kind` "true_result". When
you find no fix, keep it with `cause_kind` "no_fix". When you find the
fault, submit the new proposal with `cause_kind` "other_fault", or with
another kind that fits.

An answer that the survey implies. Sometimes the questionnaire skips a group
because the survey assumes the answer of that group. The two examples that
follow are only examples, of two different variables: a question on reading
and writing that skips the people who completed a school, and a question on
the search for work that skips the people who wait to start a job that they
found. You may give that group the value that the skip implies. Then:

- cite the skip of the questionnaire (the question and the page) and the
  data fact (for example the skip_pattern count of the people that the
  question skips) in the evidence of the changed route or mapping row;
- use `cause_kind` "implied_answer";
- write one limitation that names the skip, the group, the implied value,
  and the GLD rule that it departs from, if any. The do-file writes the
  limitation as a note.

This rule comes before a rule of the contract that keeps such a group
missing.

Write each reason, cause and limitation in plain words. Name no agent, no
session and no person. Give names, codes, labels, pages and counts only,
never a respondent value. End after each variable has an accepted proposal
or a keep.
