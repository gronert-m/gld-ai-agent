# Deterministic proposal and result checks

> **Integration status:** connected for the harmonization run (build B1).
> The default `harmonization "<survey-folder>"` command runs the 9 agents of
> the agent table, and it runs these checks after restricted local Python
> calculates each carded variable. The waiting and deferred variables get no
> check in the run.

`checker_layer.check_result()` checks one locally computed variable. It never
executes model-written code, edits a dataset or grants approval. Registry coverage
is 51 active variables, four deterministic template derivatives and 18 deferred
outputs. The deferred outputs are `educat_isced`, its dependent `isced_version`,
and the 16 variables that the owner deferred on 2026-09-30 (`subnatidsurvey`,
`panel`, the second job, `t_hours_total`, `t_hours_others` and `njobs`).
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
Every report has `approved: false`. Reports retain counts and column names, not
respondent records or source values embedded in validation exceptions.

## Common checks

The checker validates the proposal with `schema_catalog`, source columns,
proposal-authored executable dependencies, trusted assembly revisions, row identity, unchanged
inputs, contract literal domains, mapping execution, variable and question
applicability, evidence quotes and comparisons with provided variables.

Contract `related_variables` remain semantic review guidance. They do not become
execution prerequisites. A `derived_source` must be named in the proposal's
`dependencies`, carry the same approved-result SHA-256 in
`dependency_revisions`, and have a materialized, approved column.

Direct copy, retention, recoding, fixed values and literal questionnaire routes
have local independent checks. CHANGED (2026-09-30, household fill): the
mapping replay has two passes. The first gives the expected value of each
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

The executor and the checker walk the routes with one shared class,
`checker_layer.RouteDiagnostics`. The `route_states` finding holds six counts
for the in-scope rows: `applicable_missing_rows`, `structural_skip_rows`,
`unresolved_applicability_rows`, `unresolved_route_rows`, `no_true_route_rows`
and `later_route_rows`. The last count is the rows that a later route classified
after an earlier route was not applicable. The executor saves the same counts in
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
outside and missing. More than 10 disagreements in a group fails the check, so
the automatic revision runs. A provided source without an alignment gets one
review finding. For the other variables, a supplied comparator needs an explicit
`comparison_maps` entry, even when its codes appear to resemble GLD codes. The
report calculates disagreements; it does not assume equivalent definitions,
overwrite a source or silently reconcile them.

## Specialized coverage

| Group | Checks and remaining review duties |
| --- | --- |
| Age | Ages from zero through 120, fractional ages allowed below five, whole years from age five, independent imputation result and source precedence |
| Household relationships/size | Household-period grouping, constant size, count against a confirmed complete roster, no-head counts, preserved reported heads; multiple reported heads are allowed. These checks run for `hsize`. For `relationcs` and `relationharm` they wait for build D, because `hhid` does not exist before build B2. The owner, 2026-09-30: "can we move the household checks of relationharm to build D?" Their card shows one review line, "The household checks wait for build D.", and the line does not block the card |
| Marital status | Review against a supplied age threshold; no invented legal marriage age |
| Education | Country-specific attainment ages, completion versus attendance and documented participation universe |
| Labor status | Labor age (when `age` and `minlaborage` are approved), employment precedence, unknown routes, outside-LF universe, incomplete components and the eligible-coverage limit below |
| Employment arrangement | Employed universe. The second-job membership check stays in the code, but the owner deferred `empstat_2` and `ocusec_2` on 2026-09-30 ("Lets not code secondary employment for now"), so the deferred rule checks them |
| Employed binary | Contract/underemployment domains and applicable job universe |
| Intervals | Lower/upper ordering, nonnegative bounds and documented open ends. Decision D6 of build B1: "A pair is checked on its second card." The first card of a pair (`firmsize_l`, `unempldur_l`) gets one review line, "Checked with its pair on the next card.", in place of the blocked pair check. The second card gets the approved first column from the run |
| Work time | Weekly bounds for `whours`. The checks of `whours_2`, `t_hours_total` and `t_hours_others` (annual totals with their own period and universe; `t_hours_others` excludes the primary and secondary jobs) stay in the code, but the owner deferred the three variables on 2026-09-30, so the deferred rule checks them |
| Wage/unit | Amount/unit pairing, nonnegative amount, preserved exact responses, donor/bracket review and amount period versus payment frequency. The pairing check runs on the `unitwage` card with the approved `wage_no_compen`; the `wage_no_compen` card gets the D6 review line |
| ISIC/ISCO | Original zero preservation, full-code and per-digit matches against a revision-specific reference, independent candidate inventory and crosswalk result |
| Weights | Finite positive weights, weight sum and documented population/normalization benchmark |
| Identifiers/panel | Missingness and unique documented person/person-period keys. In the run, the key checks of `wave` get `person_keys` (the confirmed unique key of the master dataset in `unique-id-findings.json`, when each key is an assembled column) and `period_keys` (the shared period column of the assembly plan when it is in that key). With no file the check stays blocked |
| Geography | A count against a trusted code lookup when the context supplies one; every stored source code of a `subnatid1` or `urban` recode has a mapping (`geography_code_coverage`, a declared missing code excepted). The mapping replay includes the household fill. The owner deferred `subnatidsurvey` on 2026-09-30, so the deferred rule checks it (every value missing); its design check stays in the code but the run does not use it. The owner removed the two review lines "geography codes" and "geography representativeness" on 2026-09-30: "Yes, remove that its useless" |
| Survey metadata | Trusted values, classification revisions, interview month and survey-constant checks |
| Job count | Nonnegative integers, proposal-declared questionnaire maximum, current counts require at least one for employed people and missing values outside confirmed employment; historical periods remain review. The owner deferred `njobs` on 2026-09-30 ("can we remove t_hours_total and t_hours-others here and njobs?"), so the deferred rule checks it. The handler stays for the day the owner restores it |

### Labor-status review limit

The limit adds one finding with counts. A coverage share under the limit is a
review item. It never approves or rejects a result.

| Finding | Counts | Review when |
| --- | --- | --- |
| `eligible_coverage` | Eligible, classified and unclassified rows | Coverage is below 95 percent |

Eligible rows are the in-scope rows. When approved `age` and `minlaborage`
columns exist, rows below the labor age are not eligible. The percent limit is a
default that the owner can change. The `route_states` finding counts the rows
that no route classifies. The `provided_comparison` finding compares the result
with the provided classifications, and it fails above 10 disagreements in a
group. The limit of 10 comes from the lstatus contract.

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
- `evidence_documents`: document reference or `(reference, page)` to source text.
  Quote lookup normalizes harmless PDF extraction differences. An unmatched quote
  is a review finding identified by evidence ID, reference and page; quote matching
  does not prove interpretation or translation accuracy. Only questionnaire items
  are counted, because only they have page text. A column profile item is not a
  missing quote. A quote that matches only the questionnaire extract is counted
  in `extract_matched_quotes` and gets no separate line.
- `comparison_maps`: comparator column to reviewed `source_codes`/`target` records.
  For labor status, an entry overrides the proposal's `code_alignment` of that
  source.
- `period_keys`, `person_keys`, `complete_roster`, `reported_relation_values`:
  household, panel and head-preservation evidence.
- `marital_review_age`, `attainment_minimum_ages`, `second_job_mask`:
  documented thresholds and applicability.
- `hours_reference_days`, `job_count_current_reference`: reference-period evidence.
- `valid_exact_wages`: aligned valid exact amounts that fallback must preserve.
- `classification_reference`: documented `revision` and valid `codes`;
  `classification_candidate_columns`: candidate columns identified independently
  from the full profile. The checker cannot discover omitted candidates from a
  proposal's own candidate list.
- `weight_population_total`, `weight_population_tolerance`, `geography_codes`,
  `metadata_expected`: independently sourced benchmarks.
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

## Approved columns in the run (build B1)

Spec R5: "Give the checker the approved columns that its checks read
(lstatus, age, the partner of a pair) as trusted context, also inside one
agent." After [a], the run keeps the approved result column in memory
(`approved_columns.py`). It never writes a row value. The executor of a later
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
