# Variable contract and output schemas

This catalog contains **62 active variable pairs**. The historical construction
table still covers the 73 GEO priority variables minus ten automatic derivatives;
`educat_isced` is currently deferred and left missing. The catalog defines
the coding agent's proposals. It does not connect a new runner, execute survey
data, approve a proposal, or claim that a model has produced these examples.

## Files

- `contract schema/contract_<variable>.json`: a JSON Schema constraint layer plus
  the variable's pinned GLD guidance, requirements and provenance in `x-gld`.
- `output schema/output_<variable>.json`: the complete, standalone JSON Schema
  for that variable's proposed answer. It includes the matching contract's
  assertions and requires the fields appropriate to the selected strategy.
- `schema-policies.json`: reviewed per-variable strategy permissions, semantic
  requirements and any explicit supplemental literal-value constraints.
- `schema-sources.json`: exact guidance commit, paths and construction-table
  provenance. The guidance is pinned to `feat/variable-domain-tools` commit
  `b01a19839ebaf2536302f80a61e8eca653316109`, which contains the newer age,
  wage and classification work. Some adjacent Markdown pages on the
  `harmonization-2` branch are older. The contract links to the exact source
  version and records its byte hash; it does not pretend the older page matches.
- `construction-strategies.csv`: the historical 50-survey summary used to inform
  this catalog. It is not a strategy whitelist or verified availability audit.

The excluded automatic derivatives are `educat4`, `educat5`, `industrycat4`,
`industrycat4_2`, `njobs`, `occup_skill`, `occup_skill_2`, `subnatidsurvey`,
`t_hours_others` and `t_hours_total`. A declared prerequisite may be supplied by
the approved data or another reviewed output; these schemas do not manufacture
missing dependencies or require a new agent per variable.

The deferred-variable list is separate from the historical construction table.
This retains the evidence collected for `educat_isced` while preventing a catalog
contract or output proposal from being generated for it. Rebuilding the catalog also
removes stale generated schemas for deferred variables. The existing runner remains
unconnected to this catalog, as described above.

## Contract versus output

Both files are actual Draft-07 JSON Schemas. A contract is a constraint layer,
not a substitute for complete output validation. `x-gld` retains the definition,
source selection guidance, prerequisites, strategy reasons and review duties.
Those annotations are instructions and evidence for review; their existence is
not a proof that the proposed coding satisfies them.

The output schema provides the full answer format. Its contract assertions are
compiled inline, so it has no external schema reference or network dependency.
Tests compare the compiled assertions and literal-value definitions with the
matching contract to prevent the two files from drifting. A future model adapter
must check its own structured-output dialect; this catalog does not claim that
every API supports recursive Draft-07 schemas unchanged.

Version 2 of the output envelope starts after dataset assembly. Every proposal
has an `input_revision` that identifies and hashes both the approved assembly
manifest and the assembled dataset. A source record contains only `id`, `kind`
and `missing_codes`; `id` is the exact column name used for execution. Raw file,
original-column and rename provenance belongs in the assembly manifest and is
not repeated as a second naming layer in every variable proposal. Consequently,
synthetic aliases such as `src_sex` have no role unless that is literally a
column in the approved assembled dataset.

## Construction strategies

The eight canonical strategies keep their agreed meanings:

| Machine ID | Canonical name |
| --- | --- |
| `verified_gld_variable_retained` | Verified GLD variable retained |
| `direct_copy` | Direct copy |
| `recode_or_standardize` | Recode or standardize |
| `multi_question_construction` | Multi-question construction |
| `calculation_or_derivation` | Calculation or derivation |
| `imputation` | Imputation |
| `classification_crosswalk` | Classification crosswalk |
| `fixed_value_or_metadata` | Fixed value or metadata |

`unresolved` is an answer status, not a ninth construction strategy. It requires
a limitation and permits null construction. `partial` permits a supported subset
with explicit gaps. Preserve-and-compare is separate from the primary strategy.

Allowed strategies vary by variable. The historical table includes questionable
fixed-age classifications and all-unavailable metadata columns; those observations
do not permit arbitrary constant ages or prohibit verified metadata assignments.
Unobserved strategies can still be valid when GLD guidance supports them, such as
age-band imputation. Source-specific disagreements and unresolved guidance wording
are retained under each contract's `cautions` instead of silently inventing policy.

## Where questionnaire routing fits

Questionnaire content is part of only eight output schemas: `lstatus`;
`ed_mod_age`, `school`, `literacy`, `educat7` and `educat_orig`; and
`wage_no_compen` and `unitwage`. These are the variables
where wording, response options, reference periods or routing materially affect
the construction. Their agents select only the relevant material from the
original questionnaire. They do not need a global question index or a manually
defined dictionary of concepts such as "recent search."

The other 54 output schemas contain no `questions` or `bindings` and do not
allow `question_id` as an input. They may still cite a questionnaire through the
generic evidence record: document reference, page and checked quote. That is a
lightweight citation, not a second question index or an executable route. This
keeps an empty questionnaire template from being repeated while preserving
unexpected evidence that matters to review.

For the nine questionnaire-bearing outputs, `bindings` connect questions/options
to assembled source columns/stored codes. A question
can map to several columns, and a missing answer column is an explicit binding
status. Numeric and date questions do not need fabricated categorical options.
An input reference distinguishes `question_id`, `source_id` and `gld_variable`.
Every `source_id` is therefore a direct reference to a source record whose `id`
is an assembled column name; it is not a private alias chosen by an agent.

For multi-question construction, one authoritative `construction.routes` array
holds the relevant questionnaire paths. Each path has a nested `when` condition,
an explicit `assign.variable` and value (or supported expression for noncategorical
targets), evidence and an explanation. There is no second model-authored executable
rule set. Simple copying or recoding does not need a fictitious questionnaire route.

Conditions support `all`, `any`, `not`, numeric comparisons and selected-option-set
tests. Applicability is structured in `scope.applies_if` and each question's
`applies_if`. Missingness must remain unknown unless a documented skip establishes
its meaning. A future interpreter must implement these semantics, including the
non-employment prerequisite before unemployment and conclusive negatives before
an outside-LF residual. Schema validation alone cannot establish exhaustive routing
or prove that an asserted policy was followed.

## Examples

Validated synthetic examples are in
[`Codes/harmonization/tests/schema_fixtures`](../../Codes/harmonization/tests/schema_fixtures).
They are illustrations of proposal structure, not real survey harmonizations.

- Age: exact age (including lossless numeric-text conversion), completed years
  from supported birth/interview inputs, band imputation, and unresolved.
- Age bands: prefer exact age, then supported dates; use the lower integer median
  of a closed band and the lower bound of the final open upper band. Open lower
  bands are unsupported. This proposal requests a calculation; it does not report
  invented imputed values or statistics.
- Labor status: a partial employment path combines farm work and market purpose,
  with explicit `lstatus = 1`. Omitted paths remain unresolved.
- Wage: bracket imputation carries currency, scale and amount period. Donor-based
  proposals additionally require exact reporters, minimum donor support and
  documented fallback; previously imputed observations cannot be donors.
- Classification: the same rules apply to primary and secondary job variants.
  Numeric classification proposals request whole-code-set and per-digit checks,
  documented candidate formats and consistent detail. Every declared classification
  source is listed as a coding candidate or a broad triangulation check. The selected
  source must be the most detailed supported candidate: numeric four-, three-, then
  two-digit detail, followed by an ISIC section letter when no supported numeric
  candidate remains. Every skipped higher level needs an evidence-backed review
  saying that it is unavailable, invalid after supported formatting, or contradicted
  by documentation. Padding `XX00` or `XXX0` does not turn a two- or three-digit
  source into genuine four-digit detail. ISCO-88/08 literals use four numeric
  characters; ISCO-68 requires its own documented representation and reference-code
  checks. A documented available crosswalk must be used. Requests are not measured
  results.
- Original industry codes: an observed numeric or string zero is preserved as an
  original code. It can be declared missing only when cited source documentation says
  that zero is a missing, nonresponse or not-applicable code. Original-industry
  recodes preserve every other nonmissing source value, so zero and other legitimate
  codes cannot disappear through the unmapped fallback.

## Validation and limits

`Codes/harmonization/schema_catalog.py` checks the complete output schema and
internal references. When its caller supplies the approved assembly's column
inventory, it also refuses raw answers and provided classifications that do not
exist there. Derived sources may come from approved upstream cards and are
checked when those cards are materialized. The caller must verify the known
manifest and dataset against the hashes and size in `input_revision` before
passing that inventory; the validator never opens a proposal-controlled path.

The validator catches nonexistent referenced IDs, invented categorical
question codes, missing age-source precedence declarations, invalid interval
bounds, inconsistent date-input roles, malformed classification literals,
selection of a broad classification while a more detailed declared candidate is
supported, silent loss of an original-industry zero, and provided-variable alias
collisions. For the eight questionnaire-bearing outputs,
missing questionnaire bindings are returned as a derived finding rather than
represented as executable data availability.

If a questionnaire or another authoritative source exposes a case that the
contract cannot represent, the proposal must not force it through the nearest
allowed strategy. Use `partial` when a defensible supported subset remains, or
`unresolved` when the gap blocks construction, and describe the fact and needed
decision in `limitations`. After the contract is reviewed and rebuilt, rerun the
proposal against the new contract. A limitation records the stop; it does not
override a contract assertion.

It does **not** read the survey dataset or PDF, prove an evidence quote, perform
calendar arithmetic, assess a classification crosswalk, calculate donor counts,
run a model or produce harmonized data. Literal output domains can be enforced;
actual copied/calculated values still need checks after execution. Semantic duties
in `x-gld` remain obligations for the model, domain tools and reviewer. In particular,
the boolean policy declarations in labor-status and classification proposals are
not evidence that those checks ran.

The detailed-first validator compares every candidate declared in the proposal.
The approved column inventory supplies names but does not identify which columns
contain industry or occupation classifications. The packet builder must therefore
populate the candidate list from the complete variable profile, and review must
confirm the `all_sources_reviewed` claim. Until an upstream candidate inventory is
connected, validation cannot detect a detailed classification column omitted from
the proposal entirely.

Keep source variables intact. When reconstructing alongside a provided target,
request comparison or explain why it is unavailable. If the provided column uses
the target name, give it a collision-free preserved alias, such as `lstatus_provided`.
An already verified retained output does not need an unnecessary rename.

## Reproduce

The helper needs `jsonschema`; generation additionally needs `PyYAML` and the
pinned guidance commit in the local Git object database. It performs no fetch.
From the repository root:

```sh
python Codes/harmonization/schema_catalog.py --build
python Codes/harmonization/schema_catalog.py --validate Codes/harmonization/tests/schema_fixtures/age-bands.json
python -m unittest discover -s Codes/harmonization/tests -p test_schema_catalog.py -v
```

Changing a policy, pinned guidance or the shared proposal envelope requires
rebuilding both schema folders and rerunning the catalog tests. Version 1
proposal sources used `dataset_id`, `source_variable` and `execution_variable`;
they must be migrated to version 2 by resolving the actual assembled column and
using it as `id`. The existing harmonization CLI is unchanged.
