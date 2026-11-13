# GLD variable schemas: fields and provenance

This guide explains the per-variable schema system used by the harmonization
workflow. It is written for someone who needs to understand what the files mean,
what an agent receives, which fields the agent must return, and where each rule
came from.

The current generated formats are:

- contract knowledge version **1.0**;
- variable proposal output version **3.4**; and
- variable task payload version **1.3**.

Some VAR pages also carry their own front-matter schema_version. That version
belongs to the narrative page format and is not the contract or proposal
version.

The schemas describe proposed harmonization logic after dataset assembly. They do
not run the logic, approve it, or prove that a source citation is correct.

## The five objects people often confuse

| Object | Plain-language role | Reused across surveys? |
| --- | --- | --- |
| VAR page | Narrative knowledge about one GLD variable | Yes |
| Contract schema | The allowed meaning, values, strategies, and review duties for one GLD variable | Yes |
| Output schema | The complete shape of one survey-specific proposal for that GLD variable | Yes |
| Variable task | The actual packet sent to an agent for one survey and variable | No |
| Proposal | The agent's completed answer, validated against the output schema | No |

The processing flow is:

    pinned VAR page + reviewed policy + historical evidence
                              |
                              v
                     schema_catalog.py
                       /           \
                      v             v
            contract_<var>.json   output_<var>.json
                      \             /
                       v           v
                       payload_builder.py
                              |
             shared-section.json + tasks/<var>.json
                              |
                              v
                         model agent
                              |
                              v
                   survey-specific proposal

The **contract schema** answers: “What is this GLD variable, and what kinds of
construction are acceptable?”

The **output schema** answers: “Exactly what must an agent return for this
survey?”

The **task payload** answers: “What knowledge, evidence identity, output format,
and instructions does this particular agent receive?”

## Catalog scope

The module folders contain many more narrative pages than the current generated
catalog. There are 176 VAR pages across the repository, while this catalog covers
75 variables: an audited 73-variable priority inventory and two variables that
the owner added on 2026-11-12 (wage_no_compen_2 and unitwage_2):

- **62 active variables** have both a contract and an output schema.
- **6 automatic derivatives** are calculated by closed formulas in the official
  template and do not need an agent proposal: educat4, educat5, industrycat4,
  occup_skill, industrycat4_2 and occup_skill_2.
- **7 variables are deferred**: educat_isced, isced_version, subnatidsurvey,
  panel, t_hours_total, t_hours_others and njobs. isced_version stays blank
  while educat_isced is deferred. The owner deferred subnatidsurvey on
  2026-09-30, because it needs the official report to see how the results
  were disaggregated. On the same day, the owner deferred panel ("lets ignore
  panel for now") and the hours and job count ("can we remove t_hours_total
  and t_hours-others here and njobs?").
- **The second job.** On 2026-09-30 the owner deferred every second-job
  variable ("Lets not code secondary employment for now"). On 2026-11-12 he
  restored them for the agent Secondary activity ("whatever I said about
  second job variables, forget about that"). The 11 second-job variables are
  empstat_2, ocusec_2, whours_2, industry_orig_2, industrycat_isic_2,
  industrycat10_2, occup_orig_2, occup_isco_2, occup_2, wage_no_compen_2 and
  unitwage_2. Each one has the policy of its primary counterpart with the
  names changed, and its own VAR page gives the guidance of its contract.
  They use the isic_version and the isco_version of the primary job.

The active list is defined by schema-policies.json. The automatic and deferred
lists are defined by schema-sources.json. The generator refuses overlapping
groups or a total other than 75.

Four variables were once treated as automatic, but the official template
contains placeholders for them rather than complete formulas: subnatidsurvey,
t_hours_others, t_hours_total, and njobs. They were restored to active scope,
and the owner deferred all four on 2026-09-30. No restored variable stays
active.

## File map

| File or folder | Purpose |
| --- | --- |
| Module folders (SUR, GEO, DEM, EDU, LAB, MIG, and TRN) / VAR-*.md | Human-readable knowledge pages; the active 73-variable catalog currently draws from the first five modules |
| contract schema/contract_<variable>.json | Reusable constraint and knowledge layer |
| output schema/output_<variable>.json | Complete survey-specific proposal format |
| schema-policies.json | Reviewed strategy permissions, semantic requirements, cautions, and overrides |
| schema-sources.json | Pinned commits, paths, hashes, catalog scope, and official audit baseline |
| thesaurus/<variable>.json | The category thesaurus: the approved raw labels of a category variable and their GLD codes; thesaurus/thesaurus.schema.json is its schema |
| construction-strategies.csv | Descriptive evidence from 50 completed surveys |
| schema-catalog.md | Technical behavior, examples, and validator limits |
| contract-output-audit.md | Generated structural audit results |
| official-manual-template-extract.json | Generated facts extracted from pinned official GLD materials |
| Codes/harmonization/schema_catalog.py | Contract/output generator and proposal validator |
| Codes/harmonization/payload_builder.py | Builds the shared payload and per-variable tasks |
| Codes/harmonization/payload_schemas/ | Machine schemas for the shared payload, task, profiles, and manifest |
| Codes/harmonization/payload-session.md | Detailed payload publication and model-session behavior |
| Codes/harmonization/tests/schema_fixtures | Validated synthetic proposal examples |

## Where the rules come from

The project uses this authority order:

1. approved decisions and explicit catalog overrides;
2. the pinned official GLD manuals and executable template;
3. the pinned official GLD dictionary;
4. the pinned enriched VAR guidance pages; and
5. historical construction frequencies.

Historical frequencies describe what earlier do-files did. They do not permit a
strategy, prove that a variable is available, or override a GLD definition.

| Source | What it contributes | How it is protected |
| --- | --- | --- |
| Pinned VAR page | Definition, front-matter metadata, construction notes, consistency checks, escalation triggers, and common mistakes | Commit, path, and byte hash |
| schema-policies.json | Allowed strategies, reasons, semantic requirements, cautions, related variables, and selected overrides | Reviewed repository file and tests |
| construction-strategies.csv | Earlier observed construction frequencies and availability | Recorded as descriptive history only |
| Official GLD manuals | Released definitions and module rules | Pinned official repository commit and file hashes |
| Official dictionary | Labels, types, and value domains | Pinned workbook hash |
| Official template | Exact variable blocks, display labels, value labels, and automatic formulas | Pinned file hash |
| Approved assembly | Exact post-assembly columns and row unit | Assembly manifest and dataset hashes |
| Profiles and reviewed labels | Observed storage, missingness, categories, and human-approved label evidence | Content-addressed payload artifacts |
| Questionnaire and crosswalk files | Survey-specific wording, routes, response options, and classification evidence | File paths, sizes, page counts, and hashes |

The schema generator does **not** read the current working-tree VAR pages
directly. It uses git show with the commit and path recorded in
schema-sources.json. This prevents an unreviewed edit to a guidance page from
silently changing every generated contract.

From each pinned VAR page, the generator reads:

- front matter such as variable name, label, module, unit, data type, value
  codes, range, prerequisites, and source-binding guidance; and
- the Definition, Construction notes, Consistency checks, Escalation triggers,
  and Common mistakes sections.

Legacy Stata template snippets inside a VAR page are removed before the prose is
stored in the contract. The schema describes restricted operations rather than
asking the model to write Python or Stata.

The generator does not copy every field or heading from a VAR page. Fields such
as mapping_role, derived_from, derived_to, source_hints, and benchmarks, plus
sections such as Conceptual intent and Change log, enter the generated contract
only if a reviewed policy or one of the explicitly parsed fields represents
their rule. This boundary is deliberate and should be revisited when a skipped
field contains a binding requirement.

The official manuals, dictionary, and template are checked by the separate audit
builder. They inform reviewed policy and detect conflicts, but
schema_catalog.py does not silently merge arbitrary text from those files during
each build.

## A short JSON Schema primer

Both contract and output files use JSON Schema Draft-07. These keywords recur:

| Keyword | Meaning |
| --- | --- |
| **type** | The permitted JSON kind, such as object, array, string, or number |
| **properties** | The named fields allowed in an object |
| **required** | Fields that must be present |
| **additionalProperties: false** | Unlisted fields are rejected |
| **const** | The field must equal one exact value |
| **enum** | The field must be one of the listed values |
| **oneOf** | Exactly one listed shape must match |
| **allOf** | Every listed rule must match |
| **if / then / else** | A conditional rule |
| **$defs** | Reusable definitions stored inside the same file |
| **$ref** | A reference to one of those reusable definitions |
| **x-gld** | GLD knowledge and provenance annotations |
| **x-contract** | The output schema's link back to its compiled contract |

The x-gld annotations are instructions and review evidence. They are not proof
that the agent followed them. Machine-enforced constraints live in the regular
JSON Schema fields.

## Contract schema anatomy

A contract file is a reusable constraint layer. It deliberately does not contain
the full survey-specific answer envelope.

### Contract root

| Field | Meaning | Origin |
| --- | --- | --- |
| **$schema** | Declares Draft-07 | Generator constant |
| **$id** | Stable identity, urn:gld:contract:<variable>:1 | Variable name |
| **title** | Human-readable contract title | Variable name |
| **type** | Requires an object | Generator |
| **required** | Requires variable, status, and construction | Generator |
| **properties.variable** | Fixes the target variable with const | Variable policy entry |
| **properties.status** | Allows proposed, partial, or unresolved | Shared policy |
| **properties.construction** | Restricts the strategy and target values | Per-variable policy and value definition |
| **$defs.value** | Enforceable output value domain | VAR metadata plus reviewed literal constraints |
| **allOf** | Status and variable-specific conditional rules | Generator and hard-coded safety rules |
| **x-gld** | Knowledge, provenance, and review duties | Sources described below |

The contract's construction object is intentionally incomplete. It constrains:

- which strategy names are permitted;
- which literal values may be produced;
- mapping targets;
- route assignment targets; and
- special combinations such as age source precedence.

The output schema supplies the full fields required by each strategy.

### The x-gld knowledge block

| Field | Meaning | Primary origin |
| --- | --- | --- |
| **schema_version** | Version of the contract knowledge format | Generator; currently 1.0 |
| **source** | Repository, commit, path, SHA-256, and URL for the exact VAR page | schema-sources.json and pinned Git bytes |
| **canonical_label** | Semantic label used by the contract | VAR front matter, with an explicit policy override when present |
| **module** | GLD module identifier | VAR front matter |
| **unit_of_analysis** | Intended analytical unit in the guidance | VAR front matter |
| **data_type** | Categorical, continuous, string, or other declared type | VAR front matter, with a reviewed policy override where present |
| **value_labels** | Allowed coded values and meanings when the target is categorical | VAR front matter |
| **prerequisites** | Conditions that should hold before or while constructing the variable | VAR front matter |
| **related_variables** | Variables useful for semantic or consistency review | schema-policies.json |
| **related_variables_semantics** | States that related variables do not create execution order | Generator |
| **source_binding_policy** | Source-selection guidance recorded by the VAR page | VAR front matter |
| **family** | Policy family such as metadata, labor status, or classification | schema-policies.json |
| **literal_constraint_basis** | Explanation for an extra literal domain restriction | schema-policies.json |
| **guidance_metadata_overrides** | Reviewed changes to selected front-matter fields | schema-policies.json; present only where needed |
| **policy_precedence** | States how current approved decisions relate to older guidance and historical practice | Generator |
| **allowed_strategies** | Map from permitted strategy ID to the reason it is permitted | schema-policies.json |
| **semantic_requirements** | Named duties, each with id, statement, and source heading | schema-policies.json |
| **guidance** | The five retained prose sections from the pinned VAR page | Pinned VAR page |
| **cautions** | Known disagreements, uncertainty, or review boundaries | schema-policies.json |
| **historical_observations** | The variable's row from the 50-survey table when present; otherwise a scope-restoration marker. Since 2026-09-30 no active variable is a restoration, so every active variable has its table row | construction-strategies.csv or generator |
| **enforcement_note** | Separates machine assertions from human/model review duties | Generator |

Two distinctions matter:

- **related_variables** is documentary context. It may contain cycles and does
  not tell the runtime what to execute first.
- **dependencies** belongs to an individual proposal and contains only approved
  GLD outputs that the proposal actually uses.

The canonical label describes the contract's concept. It does not authorize a
change to the exact display label applied by the official GLD template.

### The value definition

The generator builds **$defs.value** from:

1. enumerated value codes in the pinned VAR metadata, when present;
2. otherwise the declared data or storage type;
3. declared minimum and maximum bounds;
4. reviewed literal constraints in schema-policies.json; and
5. a small number of explicit generator rules, such as nonblank original
   industry codes and the permitted ISIC/ISCO string forms.

Examples:

- lstatus is limited to 1, 2, or 3;
- int_month is an integer from 1 through 12;
- age is between 0 and 200 (the owner's cap of 2026-10-02; the official
  manual rejects ages above 120), with fractions allowed only below age five;
- the base occupation-classification value accepts two through four digits,
  while a separate conditional requires four digits for ISCO-1988 and
  ISCO-2008; and
- industrycat_isic accepts a supported four-digit code or ISIC section letter.

The exact value definition in each generated file is authoritative. This guide
summarizes the design but does not replace the JSON Schema.

## Output schema anatomy

The output schema is the complete format for one agent proposal. Every one of
the 62 output schemas requires the same 17 top-level fields. Arrays may be empty
and some objects may be empty when that is the honest answer, but the fields
must still be present.

| Field | Meaning | Who supplies it |
| --- | --- | --- |
| **schema_version** | Exact proposal format version, currently 3.4 | Fixed by schema |
| **variable** | Exact GLD target variable | Fixed by schema and task |
| **survey_id** | Survey identity for this proposal | Filled by the runtime from the task |
| **input_revision** | Exact assembly manifest and assembled-data identity | Filled by the runtime from the task |
| **shared_payload_sha256** | Hash of the shared section payload used by the agent | Filled by the runtime from the task |
| **status** | proposed, partial, or unresolved | Agent |
| **scope** | Row unit, applicability rule, and reference period | Agent from approved assembly and evidence |
| **dependencies** | GLD outputs actually referenced by this proposal | Agent, limited to approved dependencies |
| **dependency_revisions** | Approved result hash for every dependency | Copied from task |
| **sources** | Exact assembled columns or approved derived sources used | Agent |
| **evidence** | Citable support for decisions | Agent |
| **questions** | Relevant questionnaire items retained for this variable | Agent |
| **bindings** | Links between retained questions and assembled columns/codes | Agent |
| **construction** | One permitted construction strategy, or null when unresolved | Agent |
| **domain** | Variable-specific facts needed to judge the construction | Agent |
| **preserve_and_compare** | Plan for any provided variable that should be retained and checked | Agent |
| **limitations** | Evidence gaps and what would resolve them | Agent |

The output file also contains:

- **$defs**, the reusable nested objects described below;
- **allOf**, which compiles the contract guards and status rules into the
  standalone output schema; and
- **x-contract**, which records the matching contract path, source hash,
  compilation status, and runtime-integration status.

The output schema has no network reference to the contract. Its enforceable
contract rules are copied inline so one file can validate the complete answer.

### Identity fields

**input_revision** contains:

| Field | Meaning |
| --- | --- |
| assembly_manifest.ref | Relative reference to the approved assembly manifest |
| assembly_manifest.sha256 | Hash of that manifest |
| assembled_dataset.ref | Relative reference to the approved assembled dataset |
| assembled_dataset.sha256 | Hash of the dataset |
| assembled_dataset.size | Dataset byte size |

The runtime fills this object from the task, also after a repair. It prevents a
proposal prepared against one assembly from being mistaken for a proposal about
another.

**shared_payload_sha256** binds the proposal to the exact shared evidence packet.
The payload manifest hashes shared-section.json, the categorical-profile
artifact, the reviewed-label artifact, and each variable task. Questionnaire and
crosswalk hashes live inside shared-section.json. Contract and output-schema
hashes live inside each task. Together these links bind the evidence and schema
without treating unrelated source-code comments as proposal identity.

### Status

| Status | Meaning | Required consequence |
| --- | --- | --- |
| **proposed** | The evidence supports a complete construction | Construction and domain are objects; evidence is nonempty |
| **partial** | A supported subset can be constructed, but material gaps remain | Same as proposed, plus at least one limitation |
| **unresolved** | The evidence cannot support a defensible construction | Construction and domain are null; at least one limitation |

Unresolved is a valid answer. It is not a ninth construction strategy.

### Scope

| Field | Meaning |
| --- | --- |
| **row_unit** | person, person_period, household, or survey |
| **applies_if** | Structured condition defining which rows belong to the variable's universe |
| **reference_period** | Human-readable period, or null when it does not apply or cannot be established |

The row unit must agree with the approved assembly. Applicability is not a
license to turn unanswered items into negative responses.

## Reusable nested objects

### Source

Each source contains:

| Field | Meaning |
| --- | --- |
| **id** | Exact assembled-column name for raw/provided sources, or exact approved upstream output name for a derived source |
| **kind** | raw_answer, provided_classification, or derived_source |
| **missing_codes** | Source values documented as missing, nonresponse, or not applicable |

The agent does not invent aliases such as src_sex. If the assembled raw column is
named sex, its source id is sex.

A **provided_classification** is a source-created summary such as an existing
employed or lstatus variable. Its name does not prove GLD alignment.

A **derived_source** is an approved upstream GLD result. It must be backed by an
approved dependency identity.

### Evidence

Each evidence record contains:

| Field | Meaning |
| --- | --- |
| **id** | Proposal-local identifier referenced elsewhere |
| **kind** | questionnaire, profile, codebook, survey_document, gld_rule, or metadata |
| **reference** | Source document, profile, rule, or artifact reference |
| **page** | One-based page number when relevant, otherwise null |
| **quote** | Checked supporting text when relevant, otherwise null |

Evidence records support decisions. Their presence does not prove that a quote
matches a PDF; that requires a separate evidence check.

### Question

Every output schema has a questions array. A retained question contains:

| Field | Meaning |
| --- | --- |
| **id** | Proposal-local question identifier |
| **document_id** | Questionnaire document identity from the shared payload |
| **printed_id** | Printed question number or null when none exists |
| **page** | One-based questionnaire page |
| **text_en** | Exact English wording or verified English translation |
| **wording** | original_english or translated_to_english |
| **response_type** | single_choice, multiple_choice, numeric, date, text, or mixed |
| **options** | Questionnaire response codes and English response text |
| **universe** | Printed respondent universe, or null |
| **routing** | Printed skip/routing instruction, or null |
| **applies_if** | Structured applicability condition |
| **reference_period** | Question reference period, or null |
| **evidence_refs** | Evidence records supporting the transcription |

The workflow does not pre-encode the entire questionnaire. The agent selects and
records only the items relevant to its variable.

### Binding

A binding explains whether a retained question has a usable assembled-data
representation:

| Field | Meaning |
| --- | --- |
| **question_id** | ID of a retained question |
| **status** | matched, missing, or uncertain |
| **source_ids** | Assembled columns associated with the question |
| **code_map** | Mapping from questionnaire option codes to stored data codes |
| **explanation** | Why the binding is supported or uncertain |

Each code-map row contains question_code, source_id, and one or more
stored_codes. A matched binding needs at least one source. A missing binding must
have no sources and no code map.

### Input

An input points to exactly one of:

- **source_id**: a declared assembled-data source;
- **gld_variable**: an approved upstream GLD result; or
- **question_id**: a declared question and binding, available as an executable
  input only for the eight structured-routing variables listed below.

The catalog validator reports question inputs whose binding is missing or
uncertain. The structured-routing model session requires a confirmed matched
binding for acceptance when questionnaire evidence is available.

### Condition

A condition is restricted logic interpreted by software. It can be:

- **all**: every child condition must hold;
- **any**: at least one child condition must hold;
- **not**: negation of one child condition;
- **always: true**: unconditional;
- **unresolved: true** with a reason: the route cannot be decided;
- an input compared with a scalar using eq or ne;
- a numeric input compared using lt, le, gt, or ge;
- an input tested with in, not_in, contains_any, or contains_all; or
- one input compared with another using eq, ne, lt, le, gt, or ge.

In the data logic a blank input is its own value. A test for a listed value, a
range or contains is false on a blank, and ne and not_in are true. Only an
unresolved condition or an unknown column stays unknown, and multi-question
routes keep such a condition unknown.

### Expression

An expression is:

- one input;
- one literal; or
- an operator with recursive arguments and named parameters.

Allowed operators are add, subtract, multiply, divide, minimum, maximum, floor,
round, concatenate, extract_year, extract_month, completed_years,
age_at_interview, count_by_group, and normalize_weights.

The output schema can represent these operations. Execution support is a
separate concern and must fail explicitly when a later runtime does not implement
an allowed operation.

### Route

A route contains:

- **when**, a condition;
- **assign**, the target variable and literal value or allowed expression;
- **evidence_refs**; and
- **explanation**.

**label** (labor status only, optional): a short name of the route result, at
most 40 characters on one line. The review table and the Stata comment show
it. Without it they show the GLD label of the value.

The assigned variable is fixed to the target GLD variable. Categorical targets
receive an allowed literal value. Other targets may receive a literal or an
expression.

### Interval

An interval contains source_code, lower, upper, and evidence_refs. At least one
bound must exist, and the lower bound cannot exceed the upper bound. Age adds
stricter ordering and open-ended-band rules.

### Limitation

Each limitations item contains:

| Field | Meaning |
| --- | --- |
| **affected_refs** | Proposal-local sources, questions, evidence, routes, or other references affected by the gap; it may be empty for a proposal-wide issue |
| **issue** | Plain-language statement of what is unknown or unsupported |
| **needed_evidence** | The specific evidence or decision needed to resolve it |

Partial and unresolved proposals require at least one limitation.

## Construction strategies

Every non-unresolved proposal chooses exactly one strategy allowed by that
variable's policy. Every strategy also requires evidence_refs and an explanation.

### 1. verified_gld_variable_retained

Use this when the assembled data already contains the intended GLD variable and
it has been substantively verified.

Required fields:

- source_id; and
- alignment findings for definition, universe, reference_period, and
  codes_and_units.

Each alignment finding needs evidence. Matching the target variable's name is
not enough.

### 2. direct_copy

Use this when one source column already represents the target concept.

Required fields:

- source_id; and
- conversion: identity, lossless_numeric, or lossless_string.

This strategy cannot hide a conceptual recode.

### 3. recode_or_standardize

Use this when documented source categories or formatting must be mapped to the
GLD value domain.

Required fields:

- source_id;
- one or more mapping rows with source_codes, target, and evidence_refs; and
- unmapped handling.

Ordinarily, unmapped values become missing and are flagged. Original-industry
variables instead preserve every nonmissing source value so a valid zero or
unmapped original code is not lost.

### 4. multi_question_construction

Use this when several answers or routes jointly define the variable.

Required fields:

- ordered routes;
- assignment_policy fixed to first_conclusive_route;
- otherwise fixed to unresolved_missing; and
- unknown_conditions fixed to preserve_unknown.

This creates one authoritative route set. There is no second free-text or
model-written implementation.

### 5. calculation_or_derivation

Use this when the value comes from a restricted expression.

Required fields:

- expression; and
- input_units, identifying the unit or format of every input.

### 6. imputation

Use this only when the variable contract permits an explicit imputation.

Supported methods are age_band_median, interval_midpoint, and donor_mean.
Required information includes:

- band source and documented intervals;
- declared_imputation fixed to true;
- closed-, open-upper-, and open-lower-band rules; and
- for donor means only, the exact-reporting source, grouping sources, minimum
  donor count, permitted cell collapses, fallback, and within-interval rule.

Imputed observations can never become donors.

### 7. classification_crosswalk

Use this when a documented crosswalk converts one classification to another.

Required fields include:

- source_id;
- crosswalk_reference;
- source_classification and target_classification;
- mapping_direction fixed to source_to_target;
- ambiguous_matches fixed to flag_for_review; and
- unmatched fixed to missing_and_flag.

An available documented crosswalk must be used when the classification contract
requires it.

### 8. fixed_value_or_metadata

Use this for a survey-level or documented constant such as country identity,
survey year, or a declared standard version.

Required fields are value and context_basis. A fixed value must come from
documented context; it is not a substitute for unavailable respondent data.

## Variable-specific domain blocks

The domain object carries facts that cannot be expressed by a generic strategy
alone. Most variables use a strict empty object. The following groups have
specialized domains.

### Age

Records whether the source is exact age, supported date calculation, or age
bands. It also records:

- unit in years;
- why preferred sources were unavailable; and
- birth/interview inputs, formats, reference date, and calculation rule when
  dates are used.

Exact age has priority. Supported dates come next. Age bands are used only when
neither is available. A closed band uses the lower integer median; the final
open upper band uses its lower bound; an open lower band is unsupported.

### Labor status

Records the treatment of own-use production. The review card shows it. The
owner removed the restated ICLS fields on 2026-09-29, because no code read them.
The contract keeps the ICLS rules as review guidance.

The proposal must not assign outside the labor force until applicable employment
and unemployment routes are conclusively resolved.

### Wage and unit

wage_no_compen records currency, scale, amount period, job, seven-day reference
family, included components, exclusions, and the paired unitwage variable.

unitwage records the paired wage_no_compen variable, period evidence, and the
requirement that unitwage be missing when the wage amount is missing.

### Subnational survey identifier

subnatidsurvey records the representative level and dimensions, design
evidence, component sources, and whether a multidimensional intersection is
supported by the survey design. An identifiable geography is not automatically
representative. The owner deferred subnatidsurvey on 2026-09-30, so the build
writes no schema for it now. The domain stays in schema_catalog.py for the day
the owner restores it.

### Household-level geography

The policies of subnatid1 and urban have `household_level: true`. Their
contracts copy the mark into `x-gld`, and their `direct_copy` and
`recode_or_standardize` shapes get the optional `household_fill` step: the
household key columns (`key_source_ids`) and the rule
`single_household_value`. A member with no value takes the one value that the
other members of the household share; a household with two or more values
fills no member. No other variable has the step.

### Shared arithmetic and specialized operations

Added (2026-10-01, B2 new constructions). A policy may list `operations`:
the named constructions of the closed set that code runs in Python and in
Stata (decision E1 of the B2 spec). The registry is
`schema_catalog.OPERATIONS`. General arithmetic is available by output type.
The schema builder adds its calculation strategy to every numeric output,
including integer and numeric-category outputs. A new numeric variable does
not need a separate arithmetic permission. Specialized operations still
describe particular GLD methods, such as period-weight adjustment or an
industry crosswalk.

| Operation | Strategy | Variables | Who picks it |
|---|---|---|---|
| `date_year` | `calculation_or_derivation` | int_year | model |
| `date_month` | `calculation_or_derivation` | int_month | model |
| `pad_two_digit` | `recode_or_standardize` | industrycat_isic, occup_isco | model |
| `pad_full` | `recode_or_standardize` | industrycat_isic, occup_isco | model |
| `concatenate_padded` | `calculation_or_derivation` | hhid, pid | code only |
| `isic_broad_group` | `calculation_or_derivation` | industrycat10 | code only |
| `isco_major_group` | `calculation_or_derivation` | occup | code only |
| `divide_by_periods` | `calculation_or_derivation` | weight | model |
| `band_midpoint` | `imputation` | wage_no_compen | model |
| `crosswalk` | `classification_crosswalk` | industrycat_isic, occup_isco | model |
| `arithmetic` | `calculation_or_derivation` | Every active numeric output, including numeric categories | model |

The arithmetic build (2026-10-08; owner: "We should expouse artihmetic
operations for the variables involving numbers", and the choice "Ten
parts") added `arithmetic`: a formula of number columns in ten node forms.
The October 14 change removes its variable-name allowlist. The schema
builder derives the capability from the target value type, adds
`$defs.formula`, and makes the same capability available to the initial
agent and the change conversation. Numeric calculations use this executable
form instead of the older expression form. Age retains its separate legacy
date-expression schema; an ordinary arithmetic conversion does not have to
claim that it calculated age from birth and interview dates.

The result still has to meet the variable's GLD definition. Numeric category
codes retain their meaning and permitted domain, and integer requirements
still apply. Missing-code handling, source preservation, local checks and
the Python/Stata translation remain in place. A calculation requested in a
card conversation produces a new proposal and a newly calculated card; a
temporary calculation used to answer a question does not replace an approved
result. Deferred variables remain deferred, and string outputs do not accept
an arithmetic result.

Build B4b (2026-10-01) adds `divide_by_periods` (the weight rule: weight is
a weight for each period divided by k, the number of periods in the file)
and `band_midpoint` (wage_no_compen from earnings bands; it reads the
approved `empstat` through `schema_catalog.OPERATION_INPUTS`).

Build D2b (2026-10-04) adds `crosswalk` (owner, 2026-10-04: "1 2 6 7 ... I
think pretty much they are all important"). The proposal names a bundled
table of `schema_catalog.CROSSWALK_TABLES` in `table` (`nace2_isic4` and
`isic31_isic4` for industrycat_isic, `isco88_isco08` for occup_isco) and
the split rule `unresolved`. The output schema binds the domain to the
table: the numeric representation with four accepted detail digits, the
target version of the table in `target_revision`, and the crosswalk as
available with the table name as its `reference`. The policies of
industrycat_isic and occup_isco list the operation and the rule
`crosswalk_tables`. industry_orig and occup_orig keep the original codes,
so they have no crosswalk. A `classification_crosswalk` construction with
no operation keeps its old shape and its old reference checks.

The contract copies the list into `x-gld.operations`, and the output schema
adds one shape for each operation to the construction `oneOf`, next to the
strategy shapes. A code-only shape has `"x-code-only": true`; the fill does
not show it to the model. The build refuses an unknown operation, an
specialized operation that does not apply to the variable, and an operation
with an incompatible result type. Arithmetic does not require a per-variable
entry in `schema-policies.json`. A `pad_two_digit` proposal of
industrycat_isic or occup_isco declares the numeric representation with two
accepted detail digits. A `pad_full` proposal (build B3, the full-detail
rule) has the width 4 and declares the numeric representation with four
accepted detail digits. `PROPOSAL_SCHEMA_VERSION` stays 3.4, because the
shapes are additive. The calculation shape keeps its expression operators,
among them `extract_year`, `extract_month` and `concatenate`, and they stay
outside the run.

### Total and other-job hours

The owner deferred t_hours_others and t_hours_total on 2026-09-30, so the
build writes no schema for them now. The domain below stays in
schema_catalog.py for the day the owner restores them.

t_hours_others and t_hours_total require:

- **job_coverage**, fixed to excluding_primary_and_secondary for
  t_hours_others and all_jobs for t_hours_total;
- **component_source_ids**;
- **excluded_job_scopes**, exactly primary and secondary for t_hours_others and
  empty for t_hours_total;
- **source_reference_period**: seven_day, last_12_months, or
  mixed_documented_periods;
- **target_reference_period**, fixed to annual;
- **target_interpretation**;
- **annualization**, containing source_unit, output_unit fixed to annual_hours,
  a positive factor, basis, and evidence_refs;
- **missing_component_treatment**: missing_and_flag or documented_zero;
- **double_count_treatment**, fixed to deduplicate_or_flag;
- **official_ambiguity_acknowledged**, fixed to true; and
- **coverage_explanation**.

### Number of jobs

The owner deferred njobs on 2026-09-30, so the build writes no schema for it
now. The domain below stays in schema_catalog.py for the day the owner
restores it.

njobs requires:

- **job_definition** and **reference_periods_included**;
- **source_or_routing**: direct_total, job_records, or questionnaire_routing;
- **routing_exhaustive**, fixed to true;
- **documented_maximum** and **documented_maximum_evidence_refs**;
- **all_jobs_included**, fixed to true;
- **double_count_treatment**, fixed to deduplicate_or_flag;
- **outside_employed_universe**, fixed to missing; and
- **evidence_refs**.

An integer documented maximum requires evidence. A null maximum requires an
empty maximum-evidence list.

### Original industry

industry_orig records the selected source and explicit treatment of zero. A
zero can be marked missing only when a cited authoritative source documents
that meaning. The owner deferred industry_orig_2 on 2026-09-30 with the
second job. Its domain is the same and stays in schema_catalog.py.

### ISIC and ISCO classifications

industrycat_isic and occup_isco record the fields below. The owner deferred
industrycat_isic_2 and occup_isco_2 on 2026-09-30 with the second job. Their
domain is the same and stays in schema_catalog.py.

- **system**, **target_revision**, and **revision_evidence_refs**;
- **crosswalk**, with availability, reference, and reason;
- **inspection_request**, including all distinct codes, requested digit levels,
  reference revisions, per-level match counts, prefix consistency,
  within-person detail, leading-zero preservation, and candidate-format tests;
- **representation** and **accepted_detail_digits**;
- **source_selection.policy**, fixed to most_detailed_supported;
- **source_selection.all_sources_reviewed**, fixed to true;
- **source_selection.candidates**, where every entry records id, source_id,
  role, transformation, representation, target_detail_digits, assessment,
  evidence_refs, and explanation;
- **source_selection.selected_candidate_id**;
- **source_selection.higher_detail_reviews**, where every skipped level records
  detail_digits, status, candidate_ids, evidence_refs, and explanation; and
- **detail_policy**, fixed to
  most_detailed_supported_then_uniform_two_digit_fallback.

Padding a two- or three-digit code does not create genuine four-digit detail.
An ISIC section letter is a fallback only when no supported numeric source
remains. ISCO does not use a section-letter fallback.

## Questionnaire behavior

All 62 output schemas include questions and bindings arrays.

Eight variables may use question_id directly in executable conditions or
expressions:

- ed_mod_age;
- school;
- literacy;
- educat7;
- educat_orig;
- lstatus;
- wage_no_compen; and
- unitwage.

For those variables, the agent must inspect an available questionnaire before
finalizing routes and retain only relevant verified questions.

For every other variable, questionnaire material may still document meaning,
codes, universe, period, or ambiguity. Its questions and bindings are supporting
evidence only; executable logic must refer to assembled source columns or
approved GLD dependencies.

If no questionnaire exists, the arrays stay empty. When questionnaire evidence
is necessary to decide the variable, the proposal must be partial or unresolved
and record the gap.

## Preserving and comparing provided variables

preserve_and_compare separates the primary construction strategy from a useful
provided classification.

| Field | Meaning |
| --- | --- |
| **provided_source_ids** | Provided classifications found in the assembly |
| **preserved_names** | Collision-free aliases, each with source_id and retained name |
| **comparison** | requested, not_possible, or not_needed |
| **reason** | Explanation of the decision |

Example: if the raw assembly already contains a column named lstatus but the
agent reconstructs GLD lstatus from questionnaire components, the supplied
column should be preserved under a collision-free name such as
lstatus_provided. The constructed output can then be compared with the supplied
classification.

The validator rejects duplicate aliases, collisions with source or target names,
an alias of a source that is not a provided classification, and a reconstructed
target without a preserved alias. For labor status, the checker compares every
provided classification of a constructed result by code, so the proposal need
not list it in provided_source_ids.

## Dependencies

The proposal's dependencies array must equal the GLD outputs actually referenced
through gld_variable inputs **or** declared as sources with kind derived_source.
dependency_revisions must contain exactly the same keys, with one approved-result
SHA-256 for each.

This prevents three errors:

- declaring a dependency that the proposal never uses;
- using a GLD result without declaring it; and
- silently using an older approved result after the upstream variable changes.

The variable task carries a fuller dependency identity: survey_id,
input_revision, shared_payload_sha256, and result_revision. The model sees only
dependencies approved for the same survey, assembly, and shared payload.

## What the agent actually receives

For one variable, tasks/<variable>.json contains:

| Task field | Contents |
| --- | --- |
| schema_version | Task format version 1.3 |
| survey_id, section, variable | Assignment identity |
| input_revision | Approved assembly identity |
| shared_payload | Reference and hash for shared-section.json |
| contract.ref | Repository-relative contract path |
| contract.sha256 | Exact contract file hash |
| contract.knowledge | The contract's x-gld block |
| output.ref | Repository-relative output-schema path |
| output.sha256 | Exact output-schema hash |
| output.schema | The complete output JSON Schema |
| approved_dependencies | Structured identities for usable upstream GLD results |
| questionnaire_requirements | Whether structured routing is enabled and what question evidence to capture |
| submission_tool | Restricted submit-variable-proposal tool definition |
| instructions | Common and variable-specific task instructions |

The full contract file is not duplicated inside the task. Its knowledge block is
sent directly, while its enforceable assertions have already been compiled into
output.schema.

The shared payload supplies evidence common to the section:

- survey and section identity;
- row unit, row key, and row count;
- approved assembly summary;
- assembled column inventory and statistical profile summaries;
- references to categorical profiles and reviewed labels;
- questionnaire document identities;
- candidate crosswalk files; and
- approved dependency identities.

The model can retrieve detailed profiles or questionnaire pages through
restricted tools. Those tools read files from the trusted payload revision; the
model does not need every category table copied into its opening prompt.

## Build process

schema_catalog.py performs these steps:

1. read the active, automatic, and deferred scopes;
2. load exact VAR-page bytes from their pinned commits;
3. parse front matter and the five retained prose sections;
4. combine the guidance with reviewed policy and historical observations;
5. derive the target value domain;
6. add the allowed strategy shapes and any specialized domain;
7. compile contract guards into the standalone output schema;
8. remove stale generated schemas for inactive variables; and
9. write the 62 contract/output pairs.

The payload builder later:

1. verifies the approved assembly and profile artifacts;
2. loads and validates one contract/output pair;
3. copies x-gld into contract.knowledge;
4. embeds the complete output schema;
5. hashes every artifact;
6. writes immutable shared and task files; and
7. publishes current.json only after the complete revision is valid.

## Validation layers

### Layer 1: JSON Schema

Checks types, required fields, exact constants, enums, value domains, allowed
strategies, conditional fields, and unknown fields.

### Layer 2: proposal references

schema_catalog.validate_proposal checks:

- unique source, evidence, question, and binding IDs;
- all internal references;
- exact dependency/revision membership;
- no self-dependency;
- optional existence of sources in the approved assembly;
- questionnaire option links;
- interval ordering;
- age source precedence and date roles;
- classification candidate detail and crosswalk consistency;
- preservation of original-industry zero; and
- provided-variable preservation and alias safety.

### Layer 3: task and session identity

proposal_transport fills the exact variable, survey_id, input_revision,
shared-payload hash, and row unit from the active task. The decoder of a saved
proposal still refuses a proposal whose identity differs from the task. A
dependency without an approved result, or with another approved revision, is a
repairable error in the session. The questionnaire document IDs and pages are
not checked against the task manifest. For an available structured-routing
questionnaire, the question inputs of a data condition (a route when, the scope
or another executed condition) must have matched bindings before the session
accepts the proposal. A question's applies_if and a labor-status route's
questionnaire_when may name a question without a binding.

The session separately limits submissions and repairs, rejects a second complete
submission, and saves an accepted proposal immediately.

### Layer 4: execution and result checks

A later runtime must interpret the restricted operations, execute them against
the confirmed dataset, and compare the result with expected values and
invariants. The current output schemas declare their runtime integration as
not_connected.

### Layer 5: human review

Some questions remain semantic:

- Does a source actually mean the GLD concept?
- Is the quoted questionnaire passage accurate?
- Is a crosswalk authoritative?
- Does a skip imply a negative answer or only that the item was not asked?
- Is a fixed value supported by survey metadata?

The schema makes these decisions visible and evidence-linked. It does not claim
to automate them away.

## Worked miniature examples

### Exact age

An exact-age proposal usually has:

    status: proposed
    source: age_raw as raw_answer
    construction.strategy: direct_copy
    construction.conversion: identity
    domain.source_form: exact_age_years
    domain.unit: years
    limitations: []

The complete validated example is
Codes/harmonization/tests/schema_fixtures/age-exact.json.

### Labor status from questionnaire routes

A labor-status proposal may contain:

    Q1: worked on own farm
    Q2: production mainly for sale
    binding Q1 -> assembled column q1
    binding Q2 -> assembled column q2
    route: Q1 = yes AND Q2 = yes -> lstatus = 1
    otherwise: unresolved_missing

If other employment and unemployment routes are not yet represented, the
proposal is partial and records those omissions as limitations. The example is
Codes/harmonization/tests/schema_fixtures/lstatus-routing.json.

### Existing provided labor status

If an assembled source already contains lstatus:

- retain it directly only after checking definition, universe, period, and
  coding alignment; or
- preserve it as lstatus_provided, construct GLD lstatus from available
  components, and request a comparison; or
- use a documented fallback when components are unavailable and state the
  limitation.

## Safe update procedure

Generated contract and output files should not be hand-edited.

1. Update the appropriate VAR page, policy, source pin, or generator rule.
2. Commit the VAR guidance before changing its pinned commit in
   schema-sources.json.
3. Rebuild:

       python Codes/harmonization/schema_catalog.py --build

4. Validate representative fixtures:

       python Codes/harmonization/schema_catalog.py --validate Codes/harmonization/tests/schema_fixtures/age-exact.json

5. Rebuild or check the official audit with the pinned repositories:

       python 'Environment Prepping/GLD Schema/build_contract_output_audit.py' --check --official-repo /path/to/worldbank-gld --adapter-repo /path/to/gld-ai-agent

6. Run the schema and payload tests.
7. Review generated diffs, especially value domains, allowed strategies,
   variable-specific conditionals, and provenance hashes.

The category thesaurus (`thesaurus/<variable>.json`) is not generated. A
person adds an entry by hand, with its source and the owner's approval
(`approval.by`, `approval.date` and `approval.words`). Then run the
thesaurus tests (`Codes/harmonization/tests/test_thesaurus.py`), which
check every file of the folder, and commit. A file that fails the check
gives the fill no thesaurus match, so the fill runs as it did before.

## Limits to remember

- The catalog covers 75 variables (73 priority variables and the wage pair of
  the second job), not every VAR page.
- x-gld prose is knowledge and review duty, not machine proof.
- A historical percentage does not authorize a strategy.
- A source column name does not establish conceptual alignment.
- A questionnaire question is not executable unless it has an acceptable
  binding and the variable permits question_id inputs.
- Empty questions or bindings can be honest; invented mappings cannot.
- A partial or unresolved answer is preferable to unsupported code.
- Contract related_variables and proposal dependencies serve different purposes.
- The schema validates a proposal description; execution and post-execution
  statistical checks remain separate stages.

For exact technical rules, read schema-catalog.md and the generated JSON file for
the variable. For audit coverage and known differences from official sources,
read contract-output-audit.md.
