# The harmonization block: build plan and handoff

Written 2026-09-22 so any session can continue this work. The full
design is in `harmonization_block_design.md`, in this folder. Read it
before building anything; it is the specification, and section 7.1
holds the screen renderings Angelo approved, which golden tests
enforce.

## Where the work lives

- Target branch: `harmonization-prep-2`. Main is not the target.
- Builds 1 to 5 originally came from `feat/question-index`.
- Integration corrections are developed on `fix/harmonization-integration`
  in `~/Downloads/gld-harmonization-fixes`, for a pull request into
  `harmonization-prep-2`. The base checkout is `~/Downloads/gld-prep2`.
- Product code is `Codes/harmonization`; shared request limits also touch
  the existing readiness chat transport.
- The laptop pulls harmonization-prep-2 in GitHub Desktop; a watcher
  may commit to it, so fetch and merge before every push.

## How a step is built

One workflow per step: one builder, one checker (up to three rounds),
fake adapters only, never a real model call in tests, real Stata only
behind skip-if-absent guards. PYTHONDONTWRITEBYTECODE=1 and
-p no:cacheprovider. Simplified Technical English, no em-dashes, no
Co-Authored-By line, one CHANGELOG entry per step with the commit hash
stamped, GLOSSARY terms defined, never commit .pyc. After the check
passes: commit on a separate topic branch, push it, and open a pull
request into harmonization-prep-2. Keep unrelated laptop changes intact.
Do not merge into main. Record the actual test results in the pull
request; old build specifications mention a historical test failure,
which is not a standing exemption for a new failure.

## The steps

1. DONE (02f9be1): the questionnaire encoder, question_index.py. The
   model reads every page as a one-page PDF; JSON out; consent first;
   never opens a dataset; resumable.
2. DONE (e5ce9a5, with the 2026-09-24 contract correction): the four
   core frozen schemas, including `variable-contract.schema.json`, and
   `variable_contract.py`, which deterministically compiles the binding
   contract from each GLD knowledge page's YAML front matter. The other
   modules are classification.py (the facts object, derive_case,
   verify_facts, VALID_PAIRS), card.py
   (duty tables SOURCE_REQUIREMENTS and TRANSFORM_REQUIREMENTS,
   build_card, render_card held to note 7.1 by golden tests),
   brief.py (the six prompt blocks from disk), survey_context.py and
   crosswalk_inventory.py.
3. DONE: engine.py, the execution engine. The spec is
   "Environment Prepping/build_specs/step3-engine.workflow.js". A
   strict interpreter of a small Stata subset executes the card's
   stata_block itself, with Stata's measured semantics (missing sorts
   high and is true to if, gen stores single precision, round breaks
   ties up), proved equal to real Stata by agreement tests. Plus
   stats, crosstab, sensitivity, universe_counts, run_coding and
   card_numbers. Integration tests also check the actual card-to-fidelity
   handoff, not independently reconstructed statistics.
4. DONE (65a5450): fidelity.py. Per section, the cards' blocks run in
   guarded batch Stata against the assembled dataset, upstream blocks
   first in dependency order; markers carry the statistics back; code
   compares number for number and stamps numbers.stata_agrees, with
   the diffs on a false. Saves nothing; the lint refuses any save.
   Integration tests cover real Stata where installed, including recodes,
   digit-coded strings, extended missing values, weights and imputation.
5. DONE: variable_agent.py, spec in build_specs/step5. Two stages
   (classify from verified facts, then code through the engine), the
   enumeration boundary in code (a tool lists values only for coded
   categoricals, at most 40 codes; free text and continuous withhold),
   every outcome a saved card with the path of attempts. The laptop
   trial of one real variable is Angelo's:
   python3 Codes/harmonization/variable_agent.py <survey> <variable>
   --gld-schema <folder> --candidates <file>. It now requires a current,
   completed approved assembly and a versioned questionnaire index.
   The one-variable CLI consumes the section agent's candidates file.
   It now enforces the compiled variable contract at classification,
   coding, trial execution and final submission. The saved card carries
   the contract receipt and hashes.
6. DONE: The section-agent contract, spec in
   build_specs/step6-section-agent.workflow.js. The candidate phase sees
   the FULL variable inventory (the model chooses candidates; no word
   list selects, Angelo's standing rule), writes a brief-compatible
   candidates file and records its current input revision. The critical
   gate handles weight and lstatus by exception: red flag, explicit
   missing confirmation, explicitly requested email draft or typed
   waiver. A spawned model session drafts the email from the survey's
   facts, one BILLABLE call behind its own consent; the draft is saved
   for editing and never sent. After the variable agents, the audit
   phase uses counts-only tools, writes grounded flags and ranks
   cards. Code adds measured failures and derives the checker verdict.
   The audit never writes variable code or approves a card. Neither
   section phase has a session budget (Angelo, 2026-09-23).
7. PLANNED: The review loop and the template builder: render cards one at a
   time, keys [a]pprove / [s]pawn agent with a note / [k]skip,
   approvals stamped into cards, approved blocks assembled into the
   GLD template do-file (template_locals conventions from prep-2).
   Works offline from the card files.
8. PLANNED: The change agent: the dependency graph (the GLD Schema folder's
   derived_from fields, one filling pass pending), recompute
   dependents through the engine, re-approval flow.
9. PLANNED: Ground truth: run Demography on a survey GLD already harmonized
   and compare with the published do-file and data.
10. DONE: Fourteen variable-domain capabilities, specified in
   `build_specs/step21-variable-domain-tools.workflow.js`. The variable
   contract compiles a tool plan from the GLD variable family and any
   explicit `binding.checks`. One stable `run_variable_check` call exposes
   only the capabilities enabled for that variable. The checks cover age,
   functional difficulty, household relationships, education, labor status,
   employment arrangements, wages, work time, ISIC, ISCO, weights,
   identifiers and panels, geography, and migration. They run locally on the
   assembled frame and return counts, flags and hashes only. A called check is
   recomputed against the final coding block before its receipt enters the
   card. ISIC and ISCO use bundled official GLD code lists. They test unchanged,
   leading-zero, trailing-zero, truncation and both two-digit-collapse
   interpretations against every revision, with distinct-code and observation
   counts. A documented crosswalk has priority and may be supplied as a
   materialized scratch-data column. The checks validate its coverage and
   targets instead of asking the model to repeat a large mapping.

## Integration corrections to builds 1 to 5

- A GLD knowledge page now has a hard boundary between machine rules and
  explanation. `variable_contract.py` compiles only YAML front matter and
  validates the result against `variable-contract.schema.json`; the
  Markdown body remains guidance for the model and person. All 176 pages
  compile through this path. The compiled contract in the brief binds
  output presence, physical storage kind when declared or inferable,
  integer duty, allowed code domain, canonical numeric value labels and
  inclusive range. Boolean or non-finite populated outputs are refused.
  The contract also carries dependencies and any ordered source and
  imputation policy. Unknown or malformed rule fields fail closed.
- Every compiled variable contract carries a deterministic tool plan. The
  registry has fourteen versioned domain capabilities, and its manifest hash
  is part of the contract. A page may make an allow-listed check required and
  fix parts of its configuration through `binding.checks`; unknown check ids,
  fields or configuration values fail closed. The model never names a Python
  function. It calls `run_variable_check` with an enabled capability id.
  Results contain aggregates only and are recomputed on the final scratch
  frame before the card is written.
- When a contract declares ordered source options, classification must
  name its selected `contract_source` and the source names used by the
  verified facts. With an approved assembly these are materialized execution
  columns; the mapping separately preserves the original raw citation. Code
  resolves either spelling to one execution column, refuses ambiguous aliases,
  and requires the selected variables to feed the final coding block. A no-source option can produce only an
  all-missing output. A fallback must account for every
  higher-priority option as unavailable or unusable, with the places
  searched and a reason. Code checks that structural duty and the allowed
  transforms. It cannot prove a semantic evidence claim such as the unit
  of a selected source, or that a usable preferred source is absent, so
  that claim produces `review_required`, not a pass or failure. The card's
  code-written receipt contains counts-only checks,
  the canonical binding-contract hash and source-page hash separately; an
  explanatory Markdown edit changes only the latter. The review screen asks
  the person to confirm the source judgment.
- Age uses the first strict source policy: usable exact age in completed
  years takes precedence, followed by supported birth and interview date
  components. Only when both are unavailable or unusable may a documented
  age band be imputed. If none is usable, age remains missing. Closed
  integer bands use
  `floor((lower + upper) / 2)`; a final open upper band uses its lower
  bound; an open lower band is forbidden. The imputation and its bounds
  evidence must be declared on the card, and every observed interval code
  must be covered rather than silently left missing. Exact ages stored as
  numeric text may be normalized only when every ordinary value converts
  losslessly; declared placeholder tokens remain a human-review duty. Numeric
  and text age-band codes are both supported, with exact type-preserving
  category identity.
  For the date-component path, code verifies that all selected components
  feed the output and that the output satisfies the age constraints. It does
  not verify calendar semantics. The card therefore names, as explicit
  `review_required` duties, the birth/interview roles, date units and formats,
  interview reference date, and completed-years calendar logic.
- The GLD page fingerprint and compiled-contract hash are part of the coding
  input. Replay, fidelity and section audit freshly compile the current page
  and refuse stale or mismatched binding cards. A legacy card with no contract
  receipt remains readable for compatibility and is surfaced as a checker
  flag; recomputing it is required to gain the new binding guarantees.
- `execution_context.py` binds the approved assembly, its unique row key,
  source-column mappings, approved crosswalks and upstream cards. The
  variable CLI no longer executes whichever raw file appears first in
  its candidates. Fidelity checks the same current input revisions.
- `numbers.engine` version 2 contains output statistics: numeric/string
  type, row and missing counts, missing-code splits, numeric summaries,
  and optional weighted summaries. `numbers.source_counts` feeds MAP.
  Legacy cards can be read, but their ambiguous statistics must be
  recomputed before fidelity.
- `evidence.py` recomputes final-block comparison and transform duties.
  `imputation_bounds.py` checks declared ranges against printed metadata.
  Warnings remain in `agent_flags`; a new card's checker says `not_run`.
  The original coding answer and computed evidence remain in provenance.
- `revisions.py` preserves earlier cards and approvals while publishing
  an explicit current attempt. A running or failed retry retires the old
  result for consumers. Fidelity cannot revive that retired result.
- `questionnaire_pages.py` returns actual PDF page bytes, including
  continuation pages. The encoder fingerprints its PDF, prompt, schema
  and version; `--replace-index` archives stale indexes. Successful
  batches checkpoint before another batch starts.
- The shared chat transport enforces each session's request limit and
  deadline before every HTTP request. Hidden SDK retries are disabled
  for bounded sessions; failed sends count and completed sessions stop.
- The supported merge subset requires explicit `keep(master match)`.
  No silent Python reinterpretation of a bare Stata merge remains.
- `section_candidates.schema.json` and its prompt freeze the full-inventory
  opinion that `brief.py` consumes. Names, quotes, question citations and
  approved assembly mappings are checked before publication; a failed
  retry cannot leave its former candidates current.
- `critical-gate.json` records the weight/lstatus exception flow. A
  missing source blocks coding until the person rejects the judgment or
  confirms it and chooses a saved email draft or a reasoned waiver. The
  pipeline has no email-send action.
- `section_audit.schema.json` and its prompt freeze the adversarial
  checker boundary. Counts come from local tool receipts, model flags stay
  opinions, and code derives the final card verdict. Audit writes preserve
  variable logic, numbers, review state and revision history.

These changes do not implement human approval collection, template
generation or change propagation. The existing workflow files in
`build_specs/` are build recipes; the current contracts above and design
note section 11 supersede older interfaces. The corrected specifications
retain that context.

## Pending small passes (no model, any time)

- Review the 146 empty `derived_from` lists and 146 empty `derives_to`
  lists in "Environment Prepping/GLD Schema". The reviewed GLADA pass
  on 2026-09-24 enriched 149 of the 176 pages and reduced the exact
  boilerplate construction notes from 114 to 22. Direct variables may
  legitimately have no dependencies; do not invent them merely to fill
  an empty field.
- Replace the encoder's invented token-estimate constants with
  measured numbers after the first real run.

## Waiting on Angelo

- The laptop run of the encoder on IND_1999_EUS (billable through the
  bank gateway) and the eyeball check of ten entries against the
  printed pages; this calibrates everything downstream.
- The open decisions in design note section 12 (fidelity timing,
  re-approval policy, batch-approve for clean cards, tolerance bands,
  dup_seq name, case B default, and the default imputation rule only where
  a variable contract and GLD precedent specify none). Age's interval
  rule is already binding.

## Standing constraints (do not relax)

Survey data rows never go to a model; metadata, questionnaire pages,
and disclosed aggregates only. Coded category enumeration follows the
explicit boundary described in step 5. The World Bank gateway is the only model route.
Billable steps ask a typed yes and Angelo launches real runs himself.
Merges, appends and data edits happen only in Stata in prep-2's
assembly; in the harmonization engine, Python computes numbers in
memory and saves no dataset. Every prep output lives under the
survey's durable Work folder; no path shows the Windows drive alias.
The model reasons and chooses by meaning; code measures, verifies and
never pre-selects. Only measured facts block; words flag.
