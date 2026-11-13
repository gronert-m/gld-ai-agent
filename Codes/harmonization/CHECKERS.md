# Deterministic proposal and result checks

> **Integration status:** connected for the harmonization run (build B1).
> The default `harmonization "<survey-folder>"` command runs the 10 agents of
> the agent table, and it runs these checks after restricted local Python
> calculates each carded variable. The waiting and deferred variables get no
> check in the run.

`checker_layer.check_result()` checks one locally computed variable. It never
executes model-written code, edits a dataset or grants approval. Registry coverage
is 62 active variables, six deterministic template derivatives and 7 deferred
outputs. The deferred outputs are `educat_isced`, its dependent `isced_version`,
and the 5 variables that the owner deferred on 2026-09-30 and did not restore
(`subnatidsurvey`, `panel`, `t_hours_total`, `t_hours_others` and `njobs`). The
owner restored the second job on 2026-11-12. The check `second_job_universe`
of a second-job variable gives a review line, never a stop.
`check_registry()` compares active assignments with `schema-policies.json` and
refuses scope drift. It also compares the handlers with the groups of `GROUPS`.
A group whose variables are all deferred (Job count) keeps its handler, so the
check accepts it.

```python
report = check_result(
    "age", before_columns, after_columns,
    proposal=validated_proposal,
    context={
        "expected_revision": approved_revision,
        "actual_revision": independently_verified_current_revision,
        "expected_survey_id": "GEO_2024_LFS",
        "row_keys": ["hhid", "pid"],
        "approved_dependencies": {
            "lstatus": {
                "survey_id": "GEO_2024_LFS",
                "input_revision": approved_revision,
                "shared_payload_sha256": generating_shared_payload_sha256,
                "result_revision": approved_lstatus_sha256,
                "approval_scope": "complete",
            },
        },
        "actual_dependency_revisions": {
            "lstatus": current_lstatus_sha256,
        },
        "evidence_documents": {"questionnaire:demography": english_text},
    },
)
```

Columns are mappings of column names to equally sized sequences of scalar Python
values. `None`, numeric NaN, pandas `NA`/`NaT` and blank strings are missing. A
pandas caller can use `frame.to_dict("list")`. Preserve the pre-execution snapshot: it is needed to
check unchanged input columns, supplied-variable preservation and row order.

The context is constructed by application code, never copied from the agent's
answer. In particular, `actual_revision`, `expected_values`, approved dependency
lists, code references and comparison mappings must be independently obtained.
The checker receives already opened data; it does not follow proposal paths.

## Findings

Each finding has a check ID, status, message and aggregate metrics:

- `pass`: the named check ran successfully on the supplied evidence.
- `fail`: measured values or the proposal contradict a check.
- `blocked`: required data, revision information or an independent calculation is
  unavailable, so the check cannot establish success.
- `review`: an ambiguity, incomplete coverage, disagreement or semantic duty
  remains for review.

Overall status uses `fail`, then `blocked`, then `review`, then `pass` precedence.
CHANGED (2026-10-02, lighter checks): the report also lists `checks_ran`, the
check ids of its findings in the order that they ran.
Every report has `approved: false`. Reports retain counts and column names, not
respondent records or source values embedded in validation exceptions.

CHANGED (2026-10-01, B4b item 15): the card shows no finding and has no
CHECKER block. Owner, 2026-10-01: "Can we also remove the checker in the
output? we dont need that". The overall status still decides [a]: a pass or
review result can be approved, and a fail or blocked result cannot. Each
failed or blocked check gives one check line under the verdict of the card,
with its reason. Review findings stay in checker.json and decide nothing but
the status. The approved default: the review lines do not move to NOTES.

CHANGED (2026-10-27, check audit): the content checks that gave fail on a
value that Stata can store give review with their count now, and [a] stays
open. Owner, 2026-10-17: "checks flag, never block"; 2026-10-26: "Override
that! I'm already telling you what to do." The checks are
`geography_code_coverage`, `weight_rule` (a construction that differs from
the verdict, with the metric `differs`), `blank_part`, `labor_age_universe`,
`employment_priority`, `unknown_labor_routes`, `household_heads`,
`household_identifiers`, `household_size_consistency`, `hhid_household`,
`identifier_blank`, `pid_unique`, `person_key` (its count; the blocked line
with no keys stays) and `metadata_value` (with the metric `documented`, the
documented value). The card shows one flag line for each such review with
its count, for example "no head, or more than one head: 3 households"
(`proposal_review.content_review_text`). The review lines of
`classification_inventory` (the names of the columns) and
`original_industry_zero` (the count) show too. The group cards of the
constants and the keys show the lines in NUMBERS, with the member name
first, and the pair card of a version shows its line in NOTES. A review
starts no automatic paid revision. These checks still give fail and refuse
[a]: `classification_reference`, `paired_interval` and `wage_unit_pair` (they
wait for the decision of the owner), `automatic_formula`, the integrity
checks of the result, `type_domain` for a type fault, and the deferred
checks.

## Common checks

### The lighter checks (2026-10-02)

CHANGED (2026-10-02, lighter checks): the owner asked about the 11 common
checks, "Are these useful bec some of them could be excessive and not really
value adding...", and approved the plan of four groups with "Ok". On the age
card he said: "It should just show me the numbers rather than deny the
coding proposal." The checks fall into four groups.

1. **Kept as they are:** `revision`, `dependencies`, `dependency_revision`,
   `limitations` and every group check (the check `evidence` is gone since
   2026-10-27, check audit). The plausibility checks
   of the groups are the one exception (group 2).
2. **Flags with counts, never a fail:**
   - `universe`: a value outside the declared universe gives 'review' with
     `affected_rows`. The card shows "N people outside the universe have a
     value". A malformed trusted universe mask still fails. The count
     against a trusted mask (`trusted_universe`, the automatic cards) keeps
     its fail, because the template formula decides those values.
   - `provided_comparison` of labor status: more than
     `PROVIDED_GROUP_MAX_DISAGREEMENTS` (10) disagreements in a group give
     'review' with the counts of each group. The card line keeps the counts
     and has a flag mark. The automatic paid revision does not start on this
     check. It starts only on a real fail of another check or on a partial
     proposal, as before.
   - `type_domain` stays a flag (the domain flag build).
   - The plausibility checks of the groups
     (`specialized_checks.PLAUSIBILITY_CHECKS`): `household_size_positive`,
     `interval_nonnegative`, `weekly_hours` (below 0, or 168 or more),
     `wage_nonnegative`, `weight_positive`, and the checks of the deferred
     variables `annual_hours_nonnegative`, `job_count`, `job_count_integer`
     and `job_count_documented_maximum`. Each gives 'review' with its count.
     The card shows the count with a flag mark: the band line of the numbers
     card ("168+ (impossible)"), the weight line ("below 0 (impossible)"), or
     one line of its own, for example "household size below 1: 2 people".
     A value that is not a number is a type fault, and `type_domain` still
     fails it. The pair check `paired_interval` (a lower bound above its
     upper bound) is a check of two variables, and it keeps its fail.
3. **Folded into the submit step:** `proposal`, `sources` and
   `row_stability` repeat what the runtime checks when the agent submits.
   `proposal_runtime.run_submission` puts the receipt of its validation into
   the checker context (`submission_receipt`: the SHA-256 of the proposal and
   of the sorted column names, from `checker_layer.submission_receipt`). The
   runtime always sets this key itself, so a caller cannot supply it. When
   the receipt covers the exact proposal and input inventory, the checker
   writes one line, "The proposal is well formed", with the metrics
   `basis: submission` and `covers` (`proposal`, `sources` and, when the row
   key receipt also matches, `row_stability`). It runs no second schema
   validation and no column walk. A proposal that differs from the receipt,
   for example a hand-edited file, gets the full validation, so a proposal
   that no longer validates still fails. A difference in the row counts and
   an absent derived source still fail.
4. **Removed from each card:**
   - `input_preservation` compares no assembled column row by row in the
     run. The executor passes the read-only input columns into the result,
     and a column that is the same read-only object in the input and the
     result cannot have changed, because the read-only flag stops every
     write. Any other column (a replaced column, a writable array, a plain
     list, a preserved copy) keeps the row-by-row comparison. A lost input
     column and an input with the name of the variable that has no
     preserved name still fail. The executor tests prove that the executor
     never writes an input column (`test_light_checks.py`).
   - `mapping` no longer computes the whole result a second time for the
     trusted in-process executor of the run (`defensive_copy_before=False`
     in `section_run.py`, and in `lstatus_pilot.py` before 2026-10-05). It keeps
     the comparison with trusted `expected_values` (the automatic
     variables), the 'blocked' line of a construction that the executor does
     not run (for example an unresolved proposal), and the count of the
     observed source codes of a recode that no mapping row lists
     (`unmapped_codes`, review). The `route_states` finding is gone; the
     executor saves the same route counts in `result.json`, and the card
     reads them there. The Python-Stata parity tests and the executor tests
     prove the operations. An outside executor (`run_submission` with the
     default `defensive_copy_before=True`) keeps the full replay, with
     `route_states`, because nothing else proves its result. The runtime
     sets the trusted context key `outside_executor` itself, so a caller
     cannot turn the replay off (verifier round 1).
   - The skip-rule check (`question_universe`) computes the usable skip rule
     of each question once per card, not once per row, and it reads a rule
     only on a row with a stored answer. The counts do not change.

The report keeps a record of the checks that ran: `checks_ran` lists the
check ids in their order. The proposal line names the checks that it covers.
On two replays of the GEO run before and two after (a busy machine), the
checks of the 42 card waits took 19.7 s and 19.1 s, down from 258.6 s and
266.1 s, and the median wait before a one-variable card went from 5.17 s
and 5.71 s to 0.92 s and 0.91 s.

The checker validates the proposal with `schema_catalog`, source columns,
proposal-authored executable dependencies, trusted assembly revisions, row identity, unchanged
inputs, contract literal domains, mapping execution, variable and question
applicability and comparisons with provided variables. CHANGED (2026-10-27,
check audit): it no longer checks the evidence quotes (the finding
`evidence` is gone).

CHANGED (2026-10-01, B4b item 14): the recode label rule runs at acceptance,
in the fill session, before any check. A meaning recode (strategy
`recode_or_standardize`, no operation, unmapped `missing_and_flag`) that maps
an observed stored code with no value label must take the label from a code
label source: a question, codebook entry or sheet row of `questions` that a
matched binding `code_map` pairs with the code, with a quote that the runtime
finds on the cited page or in the find or extract text of that page. Else the
session refuses the proposal with a repair message, so the agent binds the
source or leaves the code out and the code stays missing. An accepted
proposal therefore has a label for every observed mapped code. Owner,
2026-10-01: "How did it know that 1 is no education?". A column whose profile
is withheld (for example free text) is not gated.

CHANGED (2026-10-17, the label checks flag): the recode label rule never
refuses a proposal, in the fill and in the [s] revision. Each fault becomes
a label flag (`source_labels.flag_texts`): one limitation for each column,
with every code, in plain words, and with the needed_evidence
`source_labels.FLAG_EVIDENCE`. The proposal, the acceptance receipt
(`source_label_override`, basis `label_check` or `person_instruction`) and
the card keep it. The code keeps the agent's mapping, and the person
decides on the card. An accepted proposal can therefore map an observed
code with no checked label. Owner, 2026-10-17: "Please stop having so
strict checks. Remove the checks. Checking the page and the code, and
letting that block the proposal."

CHANGED (2026-10-05, the subnatid1 rule "code - name"): the code - name rule
runs at acceptance in the fill session, after every other check
(`code_name.py`, `proposal_transport._apply_code_rule`). In a subnatid1
recode of a code column with names, code writes the target of each row as
"<code> - <name>" from the stored code and its label, and every check runs
again on the written proposal. A copy of a column with a value label for
every observed code gets a repair message. The saved proposal, the checker,
the card and the Stata block see
the written proposal only. Owner, 2026-10-05, on the rule "code - name":
"ok add it in the next things to do".

CHANGED (2026-10-01, B4b item 19): the review check `scope_printed`. The
scope holds only the universe that the questionnaire prints (owner, decision
5, approved "yes aprpove"). The check collects the assembled columns that
the scope tests (`checker_layer.scope_columns`: a `source_id` input gives
its column, a `question_id` input gives the columns of its matched binding,
a `gld_variable` input gives none) and the columns that the printed filters
(`applies_if`) of the proposal's questions test. A scope column that no
printed filter tests gives one review finding with the metric `columns`.
The check compares columns, not operators or values. It skips lstatus, a
proposal with no construction and an `always` scope, and a printed scope
adds no finding. The card shows the flag under the scope line.

CHANGED (2026-10-04, routes for every category variable): the check
`route_reach` of the routes of a category variable other than lstatus. For
each route it reads the answers that the questionnaire chain
(`questionnaire_when`) fixes, from an `all` of tests on question ids. A
route cannot be reached when the chain needs two different answers to one
question, or when the printed filter (`applies_if`) of a question in the
chain is false under those answers. Such a route gives a review finding with
the metric `unreachable` (the route, the question and the reason), and the
card shows one flag for each route. Every reachable route gives a pass. The
check decides only what the chain fixes, so an unknown filter gives no
finding. Owner, 2026-10-04: "yes do that".

CHANGED (2026-10-04, routes build, additions C and D): the route rules of
the fill check (route_chain.route_problems), a repairable refusal of the
transport (RouteRuleError). Routes for a variable that the find marked "one
question" are refused, except in the [s] conversation, where the person's
message is the basis. When the decision order found no skip rule, a route
with a step and another chain source than "data" is refused, and so is a
step with no data step. A data step whose people outside the condition who
answered are more than 2% of them is refused unless it is marked no_skip.
The catalog refuses a data step that names an unknown question, a question
with no matched binding, two equal questions, or no asked_if and no
no_skip, and a route with the chain source data and no data step.

CHANGED (2026-10-27, check audit): the route rules and the question rule of
the fill give flags, and the transport accepts the proposal. Owner,
2026-10-17: "checks flag, never block". Routes for a "one question" variable
and a chain from the questionnaire when no document prints a skip rule each
give one limitation with the needed_evidence
`schema_catalog.FILL_FLAG_EVIDENCE`, and the card shows it in NOTES with the
flag mark. So does a proposal that cites no question when the task needs one
(the refusal QuestionnaireEvidenceError is gone). The checker then gives the
review `limitations`. A route that the person directed, a construction that
the person directed and the talk of [s] get no such flag. A data step is no
rule of the fill now: a step above 2% and a step with no column are flags of
the card (the counts of the step), and the catalog no longer refuses a data
step with no matched binding or with no asked_if and no no_skip. A data step
changes no value, because the executor and the template never read it. The
binding rule of a data condition (a route `when`) stays, because the do-file
runs it. The refusals of an unknown question, of two equal questions and of
a data chain with no data step stay.

CHANGED (2026-10-04, build D2a): the check `blank_part` of the routes of
`potential_lf` and `underemployment`. For each person with a code, it
evaluates the route that gave the code again, with each blank answer (and
each stored code outside the code map) read as unknown. A route that stays
true does not need the blank answer, for example the other branch of an
`any`. A route that becomes unknown needs it, and the person counts. Any
count fails the check (a review with its count since 2026-10-27, check
audit), because the owner's rule gives no code when a part is
blank: "Potential_lf shoud just be seeking but not available or those not
seeking but available" and "Underemployment should basically be a question
among the employed, who still want to work more work". A skipped question
(a verified skip) and an approved GLD column read as before. `nlfreason`
has no such check: its search-reason routes test that the availability
reason is blank on purpose. The check `household_size_consistency` of
`hsize` also gives the metric `sizes`: the households and their people in
the bands 1, 2, 3, 4, 5, 6, 7-9 and 10+, and the households with two sizes
or none. The hsize card shows it as "households by size".

CHANGED (2026-10-04, the rule check of potential_lf and nlfreason): the
check `labor_rule` of a route result of `potential_lf` or `nlfreason`. It
reads `construction.question_roles`: the job search question and the
availability question, each with the codes of yes and of no, and for
nlfreason the two reason questions too (a role is null when the survey asks
no such question). For potential_lf it computes the owner's rule again for
each person with lstatus 3: 1 when the person looked but could not start,
or could start but did not look; 0 when both answers are known and neither
case is true; blank when an answer is blank. The template lines then clear
the same people as in the executor, and each person whose code differs
counts, with the metric `differences` (the proposed code, the code of the
rule and the people). For nlfreason it counts each person with lstatus 3
whose code comes from the reason for no job search although the rule does
not allow it, with the metric `wrong_question`. A code comes from that
question when its route does not stay true with the answer (the question
id or its column) read as unknown. Each person counts once, in the first
cause that applies: a reason for no availability, could not start work, no
availability answer, looked for work, no job-search answer. The metric
`unchecked` names a null search or availability question. The finding is a
review, never a fail: the check of build D2a found that no code check
enforced the two rules, and the owner said on 2026-10-02: "It should just
show me the numbers rather than deny the coding proposal". A route result
with no question roles, or with a role on a question that has not exactly
one matched binding, gets a review with `roles` "missing" or "unbound".
A copy or a recode gets no finding. The check never changes a value.

CHANGED (2026-10-01, B2 new constructions, stage 3): `type_domain` checks a
numpy scalar as its Python value. Late addition L1 of the B1 free
simulation: a direct copy of Year gave numpy int64 values, and the JSON
Schema validator did not count them as "integer", so a correct `int_year`
failed every row. A fraction still fails "integer".

CHANGED (2026-10-02, domain flag): `type_domain` fails only a type fault: a
value of another storage kind than the contract value (text in a number, a
number in a text, True or False, a non-finite number), because the output
column cannot store it. A value of the right kind outside the contract is a
review with its count: outside the range (`range_rows`, with `range` from the
contract minimum and maximum), outside the codes (`codes_rows`), not a whole
number (`whole_rows`, so a fraction in an integer variable is a review now)
or outside the text pattern (`format_rows`). The card shows one flag line for
each kind, for example "outside the GLD range (0 to 200): 1 person". Owner,
2026-10-02: "It should just show me the numbers rather than deny the coding
proposal." The automatic codes of a template block keep their fail: an
automatic card shows no review line. The range checks that repeat the
contract range are review lines with their counts too: `interview_month`
(`int_month` 1 to 12), `education_module_age` (`ed_mod_age` 0 or more) and
`minimum_labor_age` (`minlaborage` 0 or more).

CHANGED (2026-10-01, B2 new constructions): the row identity check reads a
row key with the name of the variable from its preserved name. When the
assembled row key is `hhid` and the code-built `hhid` takes its place, the
assembled values stay in `hhid_src` (decision B2-D24), and the check reads
them there. Every other row key keeps its own name, and `input_preservation`
still checks the preserved column. Without this rule a correct `hhid` of a
survey whose row key is named `hhid` would fail the row check.

Contract `related_variables` remain semantic review guidance. They do not become
execution prerequisites. A `derived_source` must be named in the proposal's
`dependencies`, carry the same approved-result SHA-256 in
`dependency_revisions`, and have a materialized, approved column.

CHANGED (2026-10-02, lighter checks): the mapping replay of this paragraph
and of the next ones is gone from the checker of the run. Only an outside
executor keeps it (see "The lighter checks" above). The executor applies the same rules, and its tests and the
Python-Stata parity tests prove them. The data logic of conditions still
applies to the checker's reader, which reads the universe and the skip
rules. Before 2026-10-02:
direct copy, retention, recoding, fixed values and literal questionnaire routes
had local independent checks. CHANGED (2026-09-30, household fill): the
mapping replay had two passes. The first gives the expected value of each
in-scope row; for a proposal with a `household_fill`, the shared rule
`household_fill` then fills the expected values, and the comparison runs last.
A replay error row is neither a household value nor filled. An absent key
column blocks the mapping check. A copy reads a blank as Stata does (None, NaN
or `""`), so a text of spaces is a value. Complex calculations require `expected_values`
from an independent implementation. The data logic uses the owner's blank
reading (2026-09-29). A blank is its own value and equals only a blank. A test
for a listed answer (`eq`, `in`), a range or `contains` is false on a blank. A
`ne` or `not_in` test is true on a blank. A literal-null `eq` or `ne` condition
tests the blank. A stored code outside the reviewed code map reads as blank.
Only an unresolved condition or an unknown column, for example a question
without a matched binding, stays unknown.
Under first-conclusive routing, an earlier unknown blocks a later true route. An
earlier unknown or an all-false route list invokes the proposal's declared
`unresolved_missing` fallback. The checker expects a missing output for that row.
A nonmissing output fails the mapping check. The `route_states` finding counts
these rows.
Questionnaire answers are bound through the
proposal's stored-code maps. Circular or unresolved questionnaire routing remains
unknown rather than recursing indefinitely.

A stored answer for a person whom a resolvable skip rule says was not asked
gives one `question_universe` review line. The line holds the count and the
question id. It never fails the result, so it starts no automatic revision.

CHANGED (2026-10-01, B2 new constructions): an operation of the closed set
(`schema_catalog.OPERATIONS`) had its own mapping replay until 2026-10-02
(the lighter checks removed it from the run, and an outside executor keeps
it; the mapping line names the operation). The checker calls
the Python form of the operation (`constructions.row_function`) on the
in-scope rows, then the fixed lines of the template block, then the
comparison, as the executor does. The branch comes before the strategy
test, because `pad_two_digit` has the strategy `recode_or_standardize` and no
mapping. The date operations need the trusted display formats of the
context key `column_formats`; without them the mapping is blocked. A
derived operation (`isic_broad_group`, `isco_major_group`) reads its
detailed variable from `after` only when the trusted context key
`approved_columns` names it; else the mapping is blocked. The replay uses the
same functions as the executor, so it proves the scope and the plumbing. The
independent proofs of the rules are the Python-Stata parity tests and the
test of the maps against the contract table. CHANGED (2026-10-01, B3, R1):
the replay covers `pad_full` (the full-detail rule) in the same way, and
`pad_full` has the strategy `recode_or_standardize` and no mapping too.

Added (2026-09-29, card): the `unmapped_stored_codes` check. A code map can
point a printed answer at a stored code that nobody has. The real stored code
then reads as blank, and those people fall to a later route. For each
single-choice question that the data logic uses, the check counts the in-scope
rows whose stored code is not in the code map and is not a declared missing
code of the column. The questions that the data logic uses are the questions
in the scope, in each route condition, and in the usable skip rule of such a
question. A count above zero gives one review line with the column, the
question id and the count, never a value. It never fails the result. A
multiple-choice question is not counted, because its column can hold a code
for "not chosen" that a correct map does not list.

### Skipped questions in routes

A question in a route has one of four states for a row. It is answered, asked
but not answered, skipped by its verified `applies_if` condition, or of unknown
applicability. A route that tests only a skipped question is not applicable. It
does not stop the walk, so a later route can classify the row. An asked
question without an answer has a blank answer. A test for a listed answer is
then false, so a later route can classify the row. A question of unknown
applicability stays unknown. It stops the walk and never becomes a negative
answer. The walk does not evaluate a question in a route after the deciding
route. The data logic uses a question's `applies_if` only when every question
that the rule names has a matched binding. Otherwise it treats the question as
asked.

Inside an `applies_if` condition, a skipped earlier question has no answer. A
test for a listed answer or a range is false there. A `ne`, `not_in` or
literal-null `eq` test is true. A null in an `in` or `not_in` list also tests
the missing answer, so `in [1, null]` is true there and `not_in [2, null]` is
false. For example, "search is asked if the person did
not work and was not absent" then holds for a person routed past the absence
question. In a route condition, the skipped question stays not applicable. A
route of the form `not(skipped question)` therefore never classifies a row.

The executor walks the routes with the shared class
`checker_layer.RouteDiagnostics`. CHANGED (2026-10-02, lighter checks): the
checker walks them only for an outside executor, so the report of the run
has no `route_states` finding;
the counts below are in `result.json`. The six counts are
for the in-scope rows: `applicable_missing_rows`, `structural_skip_rows`,
`unresolved_applicability_rows`, `unresolved_route_rows`, `no_true_route_rows`
and `later_route_rows`. The last count is the rows that a later route classified
after an earlier route was not applicable. The executor saves the counts in
`result.json`. The review card shows them in the route table of NUMBERS: the
people that no route fits and, above zero, the people for whom a route could
not be decided.

Every proposal dependency needs an approval record containing exactly
`survey_id`, `input_revision`, `shared_payload_sha256`, `result_revision`, and
`approval_scope`. The scope must be `complete`; a `routing_only` identity is a
real human approval but is not a complete materialized result and cannot satisfy
a downstream dependency.
The survey, assembly, and proposal's `dependency_revisions` pin are compatibility
checks. The shared-payload hash
records which exact payload generated the approved result; it is validated as a
SHA-256 but does not need to equal the downstream section payload. The current
independently observed result revision is also required. A missing approval or
current revision blocks the check; an invalid identity or any compatibility or
result-revision mismatch fails it.

For labor status, the checker compares every provided classification with the
result by code in each run. The list holds `provided_source_ids` and, for a
constructed result, every source of kind `provided_classification`. The proposal
need not repeat a provided classification in `provided_source_ids`, and a code
alignment may name any provided classification. A direct copy or a retained
variable adds no source to the list. The code alignment comes from the proposal's
`preserve_and_compare.code_alignment`. A reviewed `comparison_maps` entry in the
trusted context overrides the alignment of its source. The `provided_comparison`
finding groups the disagreements by the lstatus result: employed, unemployed,
outside and missing. CHANGED (2026-10-02, lighter checks): more than 10
disagreements in a group give 'review' with the counts, so no automatic
revision starts on this check. A provided source without an alignment gets one
review finding. For the other variables, a supplied comparator needs an explicit
`comparison_maps` entry, even when its codes appear to resemble GLD codes. The
report calculates disagreements; it does not assume equivalent definitions,
overwrite a source or silently reconcile them.

## Specialized coverage

| Group | Checks and remaining review duties |
| --- | --- |
| Age | Ages from zero through the cap of the age contract (200, owner, 2026-10-02: "Use 200 as the age cap"), fractional ages allowed below five, whole years from age five, independent imputation result and source precedence. A negative age, an age above the cap and a fraction from age five are review lines with their counts, never a fail |
| Household relationships/size | Household-period grouping, constant size and a count against a confirmed complete roster. These checks run for `hsize`; a size below 1 (`household_size_positive`) is a review with its count (2026-10-02, lighter checks). For `relationcs` they wait for build D, because `hhid` does not exist before build B2. The owner, 2026-09-30: "can we move the household checks of relationharm to build D?" Its card shows one review line, "The household checks wait for build D.", and the line does not block the card. CHANGED (2026-10-02, build D head rule): code gives each household one head after the `relationharm` construction (owner: "So there should be one household head"), so `relationharm` gets the check `household_heads`. It reads the households from the approved `hhid` and fails when a household with a `relationharm` value does not have exactly one head. A household with no value does not count. The rule of preserved reported heads is gone. CHANGED (2026-10-27, check audit): `household_heads`, `household_identifiers` and `household_size_consistency` give review with the count of the households or rows, where they gave fail |
| Marital status | Review against a supplied age threshold; no invented legal marriage age |
| Education | Country-specific attainment ages, completion versus attendance and documented participation universe |
| Labor status | Labor age (when `age` and `minlaborage` are approved), employment precedence, unknown routes, outside-LF universe, incomplete components and the eligible-coverage limit below |
| Employment arrangement | Employed universe. The second-job membership check stays in the code, but the owner deferred `empstat_2` and `ocusec_2` on 2026-09-30 ("Lets not code secondary employment for now"), so the deferred rule checks them |
| Employed binary | Contract/underemployment domains and applicable job universe |
| Intervals | Lower/upper ordering, nonnegative bounds (`interval_nonnegative`, a review with its count since 2026-10-02) and documented open ends. Decision D6 of build B1: "A pair is checked on its second card." The first card of a pair (`firmsize_l`, `unempldur_l`) gets one review line, "Checked with its pair on the next card.", in place of the blocked pair check. The second card gets the approved first column from the run. Build B2 (2026-10-01): on the second card, `paired_interval` has the metric `pairs`: the survey's own lower and upper pairs with their rows, sorted by the lower bound, at most 12 pairs; more pairs give `pair_count` only, because they are exact values (spec S6, decision B2-D25) |
| Work time | Weekly bounds for `whours`. Build B2 (2026-10-01, decision B2-D18): `weekly_hours` counts the hours below 0 and at 168 or more ("168+ impossible (24 x 7)"), a review with its count since 2026-10-02 (lighter checks; it was a fail), and the new `weekly_hours_implausible` is a review line from 112 to below 168 ("112-167 implausible (16 x 7)"). Before B2 the upper bound 168 passed. The checks of `whours_2`, `t_hours_total` and `t_hours_others` (annual totals with their own period and universe; `t_hours_others` excludes the primary and secondary jobs) stay in the code, but the owner deferred the three variables on 2026-09-30, so the deferred rule checks them |
| Wage/unit | Amount/unit pairing, nonnegative amount (`wage_nonnegative`, a review with its count since 2026-10-02), preserved exact responses, donor/bracket review and amount period versus payment frequency. The pairing check runs on the `unitwage` card with the approved `wage_no_compen`; the `wage_no_compen` card gets the D6 review line. Build B2 (2026-10-01): on the `unitwage` card, `wage_unit_pair` has the metric `wage_by_unit`: the count, mean, median, min, max and sample SD of `wage_no_compen` for each `unitwage` code ("the summary statistics, per pay period in unitwage", CARD-RULES.md section 4). Build B4b (2026-10-01, item 17): the operation `band_midpoint` gives `wage_no_compen` from earnings bands (the midpoint of each closed band, the lower bound of the open top band, 0 for approved `empstat` 2). The executor reads the approved `empstat`, which the run gives as an approved column (`schema_catalog.OPERATION_INPUTS`); the run has no mapping replay since 2026-10-02. B4b simulation fix F1 (2026-10-01): when a condition of the proposal names `empstat`, `empstat` is a declared dependency, and the executor reads the declared column that the runtime pins in `actual_dependency_revisions`. The donor review `wage_imputation` runs only for an imputation with no operation |
| ISIC/ISCO | Original zero preservation, full-code and per-digit matches against a revision-specific reference, independent candidate inventory and crosswalk result. Build B2 (2026-10-01, spec S7): the run gives `industrycat_isic` and `occup_isco` the context `classification_reference` (the declared `target_revision` and its bundled list, `classifications.code_lists`) and `classification_candidate_columns` (the saved find shortlist of the variable, decision B2-D19), so `classification_reference` and `classification_inventory` run in place of "blocked". CHANGED (2026-10-27, check audit): `classification_inventory` gives review with the names of the missing candidates (it gave fail), and no line when no find was saved (it gave blocked). `original_industry_zero` gives review with its count (it gave fail), and it also counts a zero that becomes another code, for example 9999. `classification_matches` has the metrics `unmatched` (the output codes outside the list, with rows, at most 20) and `unmatched_codes` (their count) for the short classification card. For a derived `industrycat10` or `occup` the executor runs its operation with the approved detailed column (the checker replays the operation only for an **outside executor**, since 2026-10-02), and `provided_comparison` compares it with the broad column through the model's map (the context `comparison_maps`). Build D2b (2026-10-04; owner: "1 2 6 7 ... I think pretty much they are all important"): for the operation `crosswalk`, `classification_crosswalk` passes with the metrics `table` and `split_rule`, because the bundled table passes its SHA-256 check before it runs and the Stata block lists the same links (the parity test); a crosswalk with no operation stays blocked, as before. A version of the pair card that comes from a crosswalk gets its table target as the trusted value of `metadata_value` (task.json `table_version`) |
| Weights | Finite weights that are not below 0 (`weight_positive` counts a value below 0 or a value that is not a finite number; a review with its count since 2026-10-02, and `type_domain` fails the value that is not finite), a review line for each zero weight (`weight_zero`; the weight contract: "Review nonpositive weights"), the weight sum and, when the context `period_keys` names one key with two or more values, the sum of each period (`weight_summary`, at most 12 periods; more give the period count only), and the weight rule (`weight_rule`). Build B2 (2026-10-01): spec S5, "below 0 flagged as impossible" and "A blank weight is not an error by itself". Build B4b (2026-10-01, item 16): `weight_rule` replaces the documented benchmark line `weight_population_total`. It reads the context `weight_rule` (code_built.weight_facts): "annual" passes a copy of the source for weight and fails any weight_q; "period" passes `divide_by_periods` of the source with the period column for weight and a copy for weight_q; "other", "no_population" and no context give a review. The metrics hold the verdict, the source, the population, k, the period column, the 10% limit and the ratios. CHANGED (2026-10-27, check audit): a construction that differs from the verdict gives review with the metric `differs` and the construction of the rule in the message, where it gave fail |
| Identifiers/panel | Missingness and unique documented person/person-period keys. In the run, the key checks of `wave` get `person_keys` (the confirmed unique key of the master dataset in `unique-id-findings.json`, when each key is an assembled column) and `period_keys` (the shared period column of the assembly plan when it is in that key). With no file the check stays blocked. Build B2 (2026-10-01), for `hhid` and `pid` that code builds from the confirmed key: `identifier_blank` fails a blank value (with `household_keys` in the context); `hhid_household` fails when one household (the tuple of `household_keys`) has two `hhid` values or two households share one `hhid`; `pid_unique` fails a repeated `pid` (with `unique_pid` in the context). Spec S2: "pid is unique; hhid is never blank; the members of one household share one hhid". CHANGED (2026-10-27, check audit): `identifier_blank`, `hhid_household`, `pid_unique` and the count of `person_key` give review with their counts, where they gave fail |
| Geography | A count against a trusted code lookup when the context supplies one; every stored source code of a `subnatid1` or `urban` recode has a mapping (`geography_code_coverage`, a declared missing code excepted). The trusted in-process executor of the run applies the household fill, and the checker does not replay it (2026-10-02, lighter checks). For an **outside executor** the mapping replay includes the household fill. The owner deferred `subnatidsurvey` on 2026-09-30, so the deferred rule checks it (every value missing); its design check stays in the code but the run does not use it. The owner removed the two review lines "geography codes" and "geography representativeness" on 2026-09-30: "Yes, remove that its useless" |
| Survey metadata | Trusted values, classification revisions, interview month and survey-constant checks |
| lstatus groups | The universe checks of the three **lstatus groups** (GLOSSARY.md): `employed_universe` (lstatus = 1; empstat, ocusec, contract, underemployment, firmsize_l, firmsize_u, whours, wage_no_compen, unitwage, industry_orig, industrycat_isic, industrycat10, occup_orig, occup_isco and occup), `unemployment_duration_universe` (lstatus = 2; unempldur_l and unempldur_u) and `labor_status_universe` (lstatus = 3; potential_lf and nlfreason). Each counts the values outside the group, and a blank lstatus is outside every group. Since 2026-10-09 each is a review with its count, never a fail (owner: "not add a layer here that would block. Just flag that"); without an lstatus column it stays blocked. `checker_layer.LSTATUS_GROUP_TABLE` is the one table of the groups, and the checks read their code from it. The run applies the group rule first, so the count is 0 on a result of the run. `second_job_universe` does not change (`job_count_employment` is gone since 2026-10-27) |
| Job count | Nonnegative integers and the proposal-declared questionnaire maximum (reviews with their counts since 2026-10-02), current counts require at least one for employed people and missing values outside confirmed employment; historical periods remain review. The owner deferred `njobs` on 2026-09-30 ("can we remove t_hours_total and t_hours-others here and njobs?"), so the deferred rule checks it. The handler stays for the day the owner restores it |

### Labor-status review limit

The limit adds one finding with counts. A coverage share under the limit is a
review item. It never approves or rejects a result.

| Finding | Counts | Review when |
| --- | --- | --- |
| `eligible_coverage` | Eligible, classified and unclassified rows | Coverage is below 95 percent |

Eligible rows are the in-scope rows. When approved `age` and `minlaborage`
columns exist, rows below the labor age are not eligible. The percent limit is a
default that the owner can change. The route counts of `result.json` count the
rows that no route classifies. The `provided_comparison` finding compares the
result with the provided classifications, and it is a review above 10
disagreements in a group (CHANGED 2026-10-02, lighter checks). The limit of 10
comes from the lstatus contract.

The owner removed the all-missing flag, the ambiguous-row limit, the route limit,
the supplied-status groups, the route-overlap line, the fixed semantic line and
the pending labor-age line on 2026-09-29. Each repeated another count or
changed no labor-status number.

A `partial` proposal always adds a `limitations` review finding. A partial
result therefore goes to a person, also when every limit passes.

## Context for additional checks

- `row_ids_before` / `row_ids_after`: independent unique row IDs when no stable
  unchanged key columns are available.
- `expected_survey_id`: trusted survey identity used to validate every approved
  dependency record.
- `approved_dependencies`: mapping from dependency name to exact `survey_id`,
  `input_revision`, generating `shared_payload_sha256`, and lowercase SHA-256
  `result_revision`, plus required `approval_scope: complete`.
- `actual_dependency_revisions`: current independently observed result SHA-256
  for every dependency, used to detect stale upstream outputs.
- `universe_mask`: an independent Boolean/unknown mask for expected applicability.
- `expected_values`: independent expected column for complex constructions.
- `column_formats` (B2): the trusted display format of each column, for the
  date operations.
- `automatic_codes` (B2): the value-label codes of the template block of an
  automatic variable.
- `evidence_documents`: document reference or `(reference, page)` to source text.
  CHANGED (2026-10-27, check audit): the checker no longer reads it, because the
  finding `evidence` is gone. The text below says what that finding did.
  Quote lookup normalizes harmless PDF extraction differences. An unmatched quote
  is a review finding identified by evidence ID, reference and page; quote matching
  does not prove interpretation or translation accuracy. Only questionnaire items
  are counted, because only they have page text. A column profile item is not a
  missing quote. A quote that matches only the questionnaire extract is counted
  in `extract_matched_quotes` and gets no separate line.
- `comparison_maps`: comparator column to reviewed `source_codes`/`target` records.
  For labor status, an entry overrides the proposal's `code_alignment` of that
  source. Build B2: for a derived `industrycat10` or `occup`, the run gives
  the map of the model's broad proposal (task.json `model_attempt`), and the
  card names it "the model's map". `provided_comparison` of another variable
  now also counts `both_missing_rows`, so the card can count the rows that
  agree with a value.
- `period_keys`, `person_keys`, `reported_relation_values`:
  household, panel and head-preservation evidence.
- `second_job_mask`: the applicability of the second job.
- CHANGED (2026-10-27, check audit): seven keys are gone with their checks,
  because no caller supplied them: `complete_roster` (household_roster_size),
  `marital_review_age` (marital_age), `attainment_minimum_ages`
  (education_age), `hours_reference_days` (annual_hours_reference_bound),
  `valid_exact_wages` (exact_wage_preservation), `geography_codes`
  (geography_codes) and `job_count_current_reference` (job_count_employment).
  The fixed review lines of these checks and education_completion are gone too.
- `classification_reference`: documented `revision` and valid `codes`;
  `classification_candidate_columns`: candidate columns identified independently
  from the full profile. The checker cannot discover omitted candidates from a
  proposal's own candidate list.
- `weight_rule`, `metadata_expected`: independently
  sourced benchmarks. Build B4b (item 16): the run gives weight and weight_q
  `weight_rule`, the facts of code_built.weight_facts for the source column
  (the sums, k and the ratios to the total population and the population
  aged 15 and over, each from WDI, or from ILOSTAT when WDI gives none). It
  replaces `weight_population_total` and `weight_population_tolerance`.
  Build B2: the run
  gives the six survey constants `metadata_expected`, the values of the
  folder names (`code_built.expected_constants`), so `metadata_value`
  compares each value with its folder. Build B3 (F2): with no
  `metadata_expected` value, only `isic_version` and `isco_version` get the
  review line `metadata_value`: "No checked document names the version. The
  full match of the codes set it, or the declared version stands." The
  other survey metadata variables (for example `int_year`, `int_month`,
  `survey` and `icls_v`) get no `metadata_value` line, because a text about
  classification versions does not apply to them. Owner, 2026-10-01: "On
  the short-fix: yes do them". Build B3 (R2): when a checked document names
  the version (`code_built.documented_version`), the version step writes
  `documented_version` in task.json, and the run gives the version card
  `metadata_expected` with that version. `metadata_value` then compares
  each value with it. Owner, 2026-10-01: "Yes, the documented version
  wins!"
- `household_keys` (the parts of `hhid`: the household parts and the period
  part) and `unique_pid` (pid only): build B2. The run gives them, with
  `person_keys` (every part of the key) and `period_keys` (the period part),
  to `hhid` and `pid` when the confirmed key of prep is clear (the key plan,
  `code_built.key_plan`). `weight` and `weight_q` get the same
  `period_keys`. These keys come after the B1 keys, so they win; `wave`
  keeps the B1 keys (B2 plan, decision B2-D32).
- `sampling_design` (not used while `subnatidsurvey` is deferred): trusted `subnatidsurvey` record containing
  `representative_level`, `representative_dimensions`, `component_source_ids`,
  and `intersection` (`used`, `supported_by_design`, `dimensions`). These core
  claims must exactly equal the proposal domain; evidence references are checked
  separately.

Four automatic derivatives require an exact executed `derivation` record and a
`trusted_derivation_registry` entry keyed by the variable, plus `expected_values`.
Both records must match exactly and contain `formula`, `parents`,
`has_formula: true`, a verified `formula_sha256`, and pinned `provenance`
(`repository`, `commit`, `path`, `sha256`). The adapter obtains these from the
pinned official GLD template. The audit baseline is
`worldbank/gld@29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca`. The checker does not invent
parent lists or duplicate the template formulas. The owner deferred the four
formerly excluded blank template placeholders (`subnatidsurvey`, `njobs`,
`t_hours_others`, `t_hours_total`) on 2026-09-30, so they must stay missing.
The owner also deferred the automatic `industrycat4_2` and `occup_skill_2` with
the second job.

CHANGED (2026-10-01, B2 new constructions): the cards of the automatic
variables (`code_cards.py`) give the check the trusted revision and row-key
context, the approval identity of the parent, `universe_mask` (the
nonmissing rows of the parent) and the new context key `automatic_codes`
(the value-label codes of the pinned template block). With
`automatic_codes`, `type_domain` counts each value outside these codes and
fails; without it, the review line stays. An automatic variable has no
proposal. Its `evidence` pass line is gone since 2026-10-27 (check audit). The
executed values come from the parsed pinned formula and `expected_values`
from a hand map of the same template, so the mapping check compares two
independent forms.

## Approved columns in the run (build B1)

Spec R5: "Give the checker the approved columns that its checks read
(lstatus, age, the partner of a pair) as trusted context, also inside one
agent." After [a], the run keeps the approved result column in memory
(`approved_columns.py`). Until 2026-11-12 it wrote no row value. Since then
it also writes the column to the values file of the variable,
`Work/harmonization/approved-values/<variable>.jsonl`, for the export. The
owner chose this on 2026-11-12. The file stays on the computer and goes to
no model. The executor of a later
card gets the approved columns of the parents of its variable
(`schema_catalog.NEEDS`) and of its declared dependencies. They go into
`after`, so a check such as the employed universe reads the approved
`lstatus`. The context key `approved_columns` lists the names of the parents
that the executor took. The checker replay and the labor-age check trust only
these names and the declared, approved dependencies, never a raw assembled
column with the same name.

An approved column can have the name of an assembled column, for example a
raw column `age` and the approved GLD `age` with the code 99 as a blank. The
Stata block of the earlier variable keeps the raw column under its preserved
name and gives the GLD result the name of the variable (`clonevar age_orig =
age`, `drop age`, `rename ... age`), so a later block reads the GLD column.
The run gives the later card the same view:
`proposal_executor.columns_for_block` puts the approved column in the place
of the raw column, for the executor, the checker and the replay. The names
stay the names of the assembly. A direct call of the executor with the raw
column and another approved column is still refused (verifier round 1,
2026-10-01). A declared dependency takes the place of the raw column in the
same way, and the executor accepts a dependency that is equal to the
assembled column with its name. A raw column with other values is still
refused (verifier round 2, 2026-10-01).

An unresolved proposal of a variable whose raw column has its name, for
example a raw `weight`, has no construction. Its result is a missing column,
so the check `input_preservation` names the raw column, and a person cannot
approve the card. The Stata block of that card is one comment, because the
template never writes an unresolved block over an assembled column.

A proposal may declare an approved result as a dependency, for example the
scope `lstatus == 1` of a job variable. The payload of a later agent lists the
complete approvals of the earlier agents in `approved_dependencies`, and the
transport fills `dependency_revisions` from them, so the model does not copy
the pins. A name without an approval keeps the model's pins and is refused.
result.json records the result revision of each approved column that the
result used (`approved_inputs`), with names and fingerprints only.

When age and minlaborage are approved, the run gives them to the lstatus
executor, applies the labor-age rule in Python and in the Stata block, and the
lstatus approval is complete (`complete_lstatus_result`). Without them, the
lstatus card waits for them and no paid session runs. A saved lstatus result
with the rule pending, from before, has the detailed approval
`lstatus_routing_pending_labor_age_rule` and the nested dependency identity
`routing_only`, so this checker and the other downstream boundaries will not
accept it as complete input. The run copies such a result into a new attempt
for free and runs it with the rule. Synthetic tests establish checks on
controlled inputs; they are not a GEO run, model evaluation or proof of
successful harmonization.
