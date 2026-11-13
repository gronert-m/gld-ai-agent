# Variable contract and output schemas

For a plain-language, field-by-field explanation of the contract, output,
payload, and provenance layers, start with
[README.md](README.md).

This catalog contains **62 active variable pairs**. 60 of them come from an
audited inventory of 73 GEO priority variables, and the owner added
`wage_no_compen_2` and `unitwage_2` on 2026-11-12, so the catalog holds 75
variables. Six variables have closed formulas in the official template. Seven
variables are deferred. On 2026-11-12 the owner restored the nine second-job
variables and their two automatic variables for the agent Secondary activity
("whatever I said about second job variables, forget about that").
`educat_isced` is deferred by an approved
decision, and `isced_version` is a dependent blank because it must be blank
while `educat_isced` is blank. The owner deferred `subnatidsurvey` on
2026-09-30, because it needs the official report to see how the results were
disaggregated. On the same day, the owner deferred `panel` ("lets ignore panel
for now"), every second-job variable ("Lets not code secondary employment for
now") and `t_hours_total`, `t_hours_others` and `njobs` ("can we remove
t_hours_total and t_hours-others here and njobs?"). The second-job variables
are `empstat_2`, `ocusec_2`, `industry_orig_2`, `industrycat_isic_2`,
`industrycat10_2`, `occup_orig_2`, `occup_isco_2`, `occup_2`, `whours_2` and
the automatic `industrycat4_2` and `occup_skill_2`. The catalog defines the coding agent's proposals. It
does not connect a new runner, execute survey data, approve a proposal, or claim
that a model has produced these examples.

## Files

- `contract schema/contract_<variable>.json`: a JSON Schema constraint layer plus
  the variable's pinned GLD guidance, requirements and provenance in `x-gld`.
- `output schema/output_<variable>.json`: the complete, standalone JSON Schema
  for that variable's proposed answer. It includes the matching contract's
  assertions and requires the fields appropriate to the selected strategy.
- `schema-policies.json`: reviewed per-variable strategy permissions, semantic
  requirements and any explicit supplemental literal-value constraints.
  CHANGED (2026-10-01, B2 new constructions): a policy may list `operations`,
  the named constructions of the closed set that code runs (for example
  `date_year` for int_year). The contract copies them into
  `x-gld.operations`, and the output schema adds one shape for each. A
  code-only shape has `"x-code-only": true`. See README.md, "The closed
  operations (build B2)".
- `schema-sources.json`: exact guidance commit, paths and construction-table
  provenance. The default guidance remains pinned to
  `feat/variable-domain-tools` commit
  `b01a19839ebaf2536302f80a61e8eca653316109`. Five corrected pages use explicit
  per-variable overrides pinned to `codex/variable-contract-output-schemas`
  commit `3e7c3da6d2e8f9a58bc14f48bad82fd532afbfc2`. Each contract links to its exact
  source version and records its byte hash; changing one page does not silently
  replace unrelated guidance from another development line.
- `construction-strategies.csv`: the historical 50-survey summary used to inform
  this catalog. It is not a strategy whitelist or verified availability audit.
- `contract-output-audit.csv`, `.json` and `.md`: the reproducible 73-row
  structural audit of scope, labels, literal domains, official headings/template
  blocks, schema probes, and declared runtime compatibility. It does not compare
  general semantic requirement prose with the manuals. Targeted regression tests
  cover selected high-risk semantic rules. The CSV is intended for machine
  analysis; the Markdown gives the readable findings.
- `official-manual-template-extract.json`: exact headings, template tags,
  `label var` text, value-label code/text and formula evidence extracted from the
  pinned official GLD bytes. Audit generation stops on a missing or duplicate
  manual heading or template tag.

The audit pins `worldbank/gld` `origin/main` at
`29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca`, including byte hashes for the
manual modules, data dictionary, template and GEO 2024 comparison do-file. Its
authority order is explicit: approved user decisions and catalog overrides;
pinned official manual and executable template; official dictionary; enriched
guidance; then historical frequencies. Each exception is named in the audit, so
an approved override is not presented as an official rule.

The four closed automatic derivatives are `educat4`, `educat5`, `industrycat4`
and `occup_skill`. Their exact formulas are in the pinned official template.
The template also has formulas for `industrycat4_2` and `occup_skill_2`, but
the owner deferred them with the second job. A declared prerequisite may be supplied by the
approved data or another reviewed output; these schemas do not manufacture
missing dependencies or require a new agent per variable.

Four variables previously treated as automatic were restored to active scope,
because their official template blocks contain blank placeholders rather than
formulas: `subnatidsurvey`, `t_hours_others`, `t_hours_total` and `njobs`. Each
needs a survey-specific decision. The owner deferred all four on 2026-09-30, so
no restored variable stays active. Their domains stay in `schema_catalog.py`
for the day the owner restores them. Their domains bind the representativeness design,
job scope, reference period, annualization, routing and double-count decisions
that a reviewer must be able to inspect. GEO 2024 is evidence that such
survey-specific code exists, not a canonical formula. In particular, its use of
secondary-job hours for `t_hours_others` conflicts with the official definition
of hours in jobs other than the primary and secondary jobs.

The deferred-variable list is separate from the historical construction table.
This retains the evidence collected for the 7 deferred variables while
preventing a catalog contract or output proposal from being generated for them.
A deferred variable must be in the historical table or have an entry in
`deferred_guidance_files` (`subnatidsurvey`, `t_hours_total`,
`t_hours_others`, `njobs`, `industrycat4_2` and `occup_skill_2` are not in the
table, because they were restored or automatic variables).
`isced_version` is deferred because of the approved dependent-blank rule, not because the
survey's ISCED revision is assumed unavailable. Rebuilding the catalog also
removes stale generated schemas for deferred variables. The existing runner
remains unconnected to this catalog, as described above.

## Contract versus output

Both files are actual Draft-07 JSON Schemas. A contract is a constraint layer,
not a substitute for complete output validation. `x-gld` retains the definition,
source selection guidance, prerequisites, strategy reasons and review duties.
Those annotations are instructions and evidence for review; their existence is
not a proof that the proposed coding satisfies them.

Contract `x-gld.related_variables` records semantic and consistency relationships.
It may contain cycles or variables outside this 73-variable catalog, including
annual counterparts. It is documentary metadata and never defines execution order.
The former `x-gld.dependencies` name was removed because it incorrectly suggested
that every related variable was a runnable prerequisite.

The output schema provides the full answer format. Its contract assertions are
compiled inline, so it has no external schema reference or network dependency.
Tests compare the compiled assertions and literal-value definitions with the
matching contract to prevent the two files from drifting. A future model adapter
must check its own structured-output dialect; this catalog does not claim that
every API supports recursive Draft-07 schemas unchanged.

Version 3.4 of the output envelope starts after dataset assembly. Every proposal
has an `input_revision` that identifies and hashes both the approved assembly
manifest and the assembled dataset. It also holds the task's exact
`shared_payload_sha256`, which binds the proposal to the confirmed assembly and
the shared evidence referenced by that task. The runtime fills both fields, the
variable, the survey id and the row unit from the task, so the model does not
copy them. Exact file hashes in the payload
manifest bind profiles, reviewed labels, questionnaires, crosswalks and the
embedded output schema without treating unrelated implementation files as
evidence. A source record contains only `id`, `kind` and `missing_codes`; `id`
is the exact column name used for execution.
Raw file, original-column and rename provenance belongs in the assembly manifest
and is not repeated as a second naming layer in every variable proposal.
Consequently, synthetic aliases such as `src_sex` have no role unless that is
literally a column in the approved assembled dataset.

Proposal `dependencies` has a narrower executable meaning: it lists exactly the
GLD outputs referenced through `gld_variable` inputs in that proposal's conditions
or expressions. Every entry must have one lowercase 64-character approved-result
SHA-256 fingerprint in `dependency_revisions`, with no missing or extra keys.
Declared dependencies that the proposal never references are refused. These
fingerprints bind the proposal to reviewed upstream results; they do not turn
contract `related_variables` into a dependency graph.

`validate_proposal` checks dependency membership and fingerprint shape. It does
not own the approval store, so the runtime must compare each recorded fingerprint
with the currently approved result before executing the proposal. A well-shaped
but superseded hash is stale and must be refused at that boundary.

`schema_catalog.catalog_scopes()` is the single code API for catalog membership.
It reads the 62 active variables from `schema-policies.json`, the six automatic
formula variables and 7 deferred variables from `schema-sources.json`, returns
sorted collections, and refuses overlap or a total other than 75. A variable
that is active and outside the historical table must be in
`catalog_scope_restorations` or in `catalog_scope_additions` (the two
variables that the owner added on 2026-11-12).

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

Every output schema contains `questions` and `bindings` arrays. The agent selects
only material relevant to its variable rather than building a global question
index. The arrays may be empty when no questionnaire item is needed.

Eight structured-routing variables may use `question_id` as an executable input:
`lstatus`; `ed_mod_age`, `school`, `literacy`, `educat7` and
`educat_orig`; and `wage_no_compen` and `unitwage`. For the other 57
variables, selected questions can support source meaning, coding, universe,
reference period or another ambiguity, but executable logic must refer to an
assembled `source_id` or an approved `gld_variable`.

`bindings` connect questions/options to assembled source columns/stored codes. A question
can map to several columns, and a missing answer column is an explicit binding
status. Numeric and date questions do not need fabricated categorical options.
For a structured-routing variable, an input reference distinguishes
`question_id`, `source_id` and `gld_variable`.
Every `source_id` is therefore a direct reference to a source record whose `id`
is an assembled column name; it is not a private alias chosen by an agent.

For multi-question construction, one authoritative `construction.routes` array
holds the relevant questionnaire paths. Each path has a nested `when` condition,
an explicit `assign.variable` and value (or supported expression for noncategorical
targets), evidence and an explanation. There is no second model-authored executable
rule set. Simple copying or recoding does not need a fictitious questionnaire route.

Conditions support `all`, `any`, `not`, numeric comparisons and selected-option-set
tests. Applicability is structured in `scope.applies_if` and each question's
`applies_if`. In the data logic a blank is its own value, and only an unresolved
condition or an unknown column stays unknown. A labor-status route also holds
`questionnaire_when`, the printed chain of questions, which is never executed,
and an optional `label`, the short name of its result. A future interpreter must implement these semantics, including the
non-employment prerequisite before unemployment and conclusive negatives before
an outside-LF residual. Schema validation alone cannot establish exhaustive routing
or prove that an asserted policy was followed.

## Examples

Validated synthetic examples are in
[`Codes/harmonization/tests/schema_fixtures`](../../Codes/harmonization/tests/schema_fixtures).
They are illustrations of proposal structure, not real survey harmonizations.

- Age: exact age (including lossless numeric-text conversion), completed years
  from supported birth/interview inputs, band imputation, and unresolved.
- Age values range from zero through 200, the owner's cap of 2026-10-02 (the
  official manual rejects ages above 120). Fractions are allowed only below age
  five; completed-year values from age five onward must be integers.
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

The owner deferred `t_hours_others` and `t_hours_total` on 2026-09-30, so the
build writes no schema for them now. Their domain stays in `schema_catalog.py`
for the day the owner restores them. The official labor sources disagree about
`t_hours_others` and `t_hours_total`: they appear in a seven-day section and their template labels say
annualized seven-day recall, while prose for `t_hours_others` describes the last
12 months. Those contracts therefore require the source and target periods,
annualization factor and basis, component coverage, exclusions and no-double-count
treatment. A proposal must expose the ambiguity instead of choosing silently.

Runtime compatibility is audited against adapter commit
`9211703240befdfa4da03b7566830b7c08a2f270`. It supports retained/direct values,
recodes, fixed values, a defined arithmetic/string-expression subset,
single-choice routes, interval imputation and supplied crosswalks. The schemas
also describe cases that adapter intentionally refuses: donor means, group counts,
normalization, date operators including `age_at_interview`, and unresolved
multi-response storage. The audit marks every such strategy or operation as
review-required; schema validity does not claim it can execute.

`canonical_label` records semantic meaning and is not a replacement for the exact
official template `label var`. The audit extracts and compares both labels for
every inventory row, and compares value-label code/text sets separately. The
adapter pins the official template scaffolding, so display-only wording, case or
order differences in this catalog do not authorize rewriting GLD labels.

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
python 'Environment Prepping/GLD Schema/build_contract_output_audit.py' --official-repo /path/to/worldbank-gld --adapter-repo /path/to/gld-ai-agent
python 'Environment Prepping/GLD Schema/build_contract_output_audit.py' --check --official-repo /path/to/worldbank-gld --adapter-repo /path/to/gld-ai-agent
python -m unittest discover -s Codes/harmonization/tests -p 'test_schema_*.py' -v
```

Changing a policy, pinned guidance or the shared proposal envelope requires
rebuilding both schema folders and rerunning the catalog tests. Version 1
proposal sources used `dataset_id`, `source_variable` and `execution_variable`;
they must be migrated to version 2 by resolving the actual assembled column and
using it as `id`. Version 2 proposals must be migrated to version 3 by adding
`dependency_revisions` and limiting `dependencies` to the GLD outputs actually
referenced in their conditions or expressions. The existing harmonization CLI is
unchanged.
