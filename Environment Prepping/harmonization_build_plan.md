# The harmonization block: build plan and handoff

Written 2026-09-22 so any session can continue this work. The full
design is in `harmonization_block_design.md`, in this folder. Read it
before building anything; it is the specification, and section 7.1
holds the screen renderings Angelo approved, which golden tests
enforce.

## Where the work lives

- Branch `harmonization-prep-2` (pushed) holds everything finished.
- Branch `feat/question-index` is the working branch for the block;
  it fast-forwards into harmonization-prep-2 after each step.
- Worktrees on this Mac: `~/Downloads/gld-prep2` (harmonization-prep-2)
  and `~/Downloads/gld-harmz-qindex` (feat/question-index). The code
  is `Codes/harmonization`.
- The laptop pulls harmonization-prep-2 in GitHub Desktop; a watcher
  may commit to it, so fetch and merge before every push.

## How a step is built

One workflow per step: one builder, one checker (up to three rounds),
fake adapters only, never a real model call in tests, real Stata only
behind skip-if-absent guards. PYTHONDONTWRITEBYTECODE=1 and
-p no:cacheprovider. Simplified Technical English, no em-dashes, no
Co-Authored-By line, one CHANGELOG entry per step with the commit hash
stamped, GLOSSARY terms defined, never commit .pyc. After the check
passes: commit on feat/question-index, stamp the hash, push, merge
(fast-forward) into harmonization-prep-2, run the harmonization tests
there, push. The known suite failure is
test_runs_with_no_question_and_caps_at_zero; everything else must
pass.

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
3. IN PROGRESS (worktree gld-harmz-qindex): engine.py, the execution
   engine. THE FULL SPECIFICATION of this build, the builder's task
   and the checker's instructions word for word, is
   "Environment Prepping/build_specs/step3-engine.workflow.js" (the
   SPEC constant inside it). The specs of the two finished steps sit
   beside it. In short: a STRICT interpreter of a small Stata subset
   over pandas executes the card's stata_block itself (one source of
   truth), with Stata's missing-sorts-high semantics, proved equal to
   real Stata by skip-if-absent tests; plus engine.stats, crosstab
   (the B1 and I duties), sensitivity (the imputation duty),
   universe_counts and run_coding.
   TO CONTINUE THIS BUILD FROM ANOTHER SESSION: the worktree
   ~/Downloads/gld-harmz-qindex holds whatever the builder wrote,
   committed or not; git status shows it. Judge the state by running
   PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider
   Codes/harmonization/tests, then audit against the checker section
   of the spec file (its numbered checks 0 to 4), with your own
   fixtures, before committing. Land it with the routine above. If
   the build never started, run the spec from scratch: one builder,
   one checker.
4. NEXT: the Stata fidelity run. Per section, put the agents' Stata
   blocks into a scratch do-file, run in batch Stata through prep-2's
   guarded runner (Codes/readiness/stata_exec.py, the marker
   conventions of Codes/assembly/stata_run.py), read the counts back,
   compare with engine.stats number for number, and set
   numbers.stata_agrees per card. No model.
5. The variable agent: a bounded session in the key-agent pattern
   (Codes/assembly/key_agent.py is the model), fresh per variable,
   input one brief (brief.py), output the classification facts object
   then the coding answer, tools capped (read_question, read_page,
   search_variables, read_manual, run_stats through the engine).
   Scripted fakes in tests.
6. The section agent: the checker-supervisor. Opening view = the FULL
   variable inventory (the model chooses candidates; no word list
   selects, Angelo's standing rule). Produces the candidates file;
   after the variable agents, audits with counts-only tools and
   flags. Also the critical variables gate (design note section 6):
   weight and lstatus, red flag, confirm, draft-email agent or waive.
7. The review loop and the template builder: render cards one at a
   time, keys [a]pprove / [s]pawn agent with a note / [k]skip,
   approvals stamped into cards, approved blocks assembled into the
   GLD template do-file (template_locals conventions from prep-2).
   Works offline from the card files.
8. The change agent: the dependency graph (the GLD Schema folder's
   derived_from fields, one filling pass pending), recompute
   dependents through the engine, re-approval flow.
9. Ground truth: run Demography on a survey GLD already harmonized
   and compare with the published do-file and data.

## Pending small passes (no model, any time)

- Fill the 149 empty derivation graphs and the 114 boilerplate
  construction notes in "Environment Prepping/GLD Schema" (build
  order: DEM first).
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

Survey data values never go to a model; metadata and disclosed
aggregates only. The World Bank gateway is the only model route.
Billable steps ask a typed yes and Angelo launches real runs himself.
Merges, appends and data edits happen only in Stata in prep-2's
assembly; in the harmonization engine, Python computes numbers in
memory and saves no dataset. Every prep output lives under the
survey's durable Work folder; no path shows the Windows drive alias.
The model reasons and chooses by meaning; code measures, verifies and
never pre-selects. Only measured facts block; words flag.
