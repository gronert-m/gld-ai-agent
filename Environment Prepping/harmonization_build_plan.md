# The harmonization block: build plan and handoff

> **Removed on harmonization-2 (2026-09-25).** The harmonization-2 branch
> removed the code that this note describes (Codes/harmonization), and
> the design will restart. The questionnaire encoder moved to
> Codes/questionnaire_index and the benchmark fetch to Codes/benchmarks.
> This note stays as history.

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
2. DONE (e5ce9a5): the three frozen schemas, classification.py (the
   facts object, derive_case, verify_facts, VALID_PAIRS), card.py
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

## Integration corrections to builds 1 to 5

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

- Review the 149 empty derivation graphs and 114 boilerplate construction
  notes recorded at the initial inventory of "Environment Prepping/GLD
  Schema" (DEM first). Direct variables may legitimately have no
  dependencies; do not invent them merely to fill an empty field.
- Replace the encoder's invented token-estimate constants with
  measured numbers after the first real run.

## Waiting on Angelo

- The laptop run of the encoder on IND_1999_EUS (billable through the
  bank gateway) and the eyeball check of ten entries against the
  printed pages; this calibrates everything downstream.
- The open decisions in design note section 12 (fidelity timing,
  re-approval policy, batch-approve for clean cards, tolerance bands,
  dup_seq name, case B default, default imputation rule).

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
