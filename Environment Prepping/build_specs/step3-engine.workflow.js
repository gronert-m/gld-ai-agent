// Historical build recipe. Current integration contracts: harmonization_block_design.md section 11
// and harmonization_build_plan.md. Original worktree/commit references below record build context.
export const meta = {
  name: 'harmz-execution-engine',
  description: 'Build step 3 of the harmonization block: the execution engine, a strict Stata-subset interpreter over pandas with Stata missing-value semantics, and the statistics that fill the variable card',
  phases: [
    { title: 'Build', detail: 'the interpreter, the statistics, the comparisons, real-Stata semantic tests' },
    { title: 'Check', detail: 'one checker' },
    { title: 'Fix', detail: 'only when the checker blocks' },
  ],
}

const WT = '/Users/angelosantos/Downloads/gld-harmz-qindex'
const SP = '/private/tmp/claude-501/-Users-angelosantos-Downloads/9c95aadc-feeb-4bc5-8c03-3b25a805b5ea/scratchpad/engine'

const SPEC = `
Worktree ${WT}, branch feat/question-index, HEAD 2f88a55, clean. It holds the questionnaire encoder, the schemas,
the card and the brief builder (Codes/harmonization). No other build runs there. No commits, no pushes, NEVER a
model call and never a network call. Real Stata is at /Applications/Stata; use it ONLY in tests behind a
skip-if-absent guard, through the existing guarded runner conventions. PYTHONDONTWRITEBYTECODE=1 and -p
no:cacheprovider. Plain complete sentences, Simplified Technical English, no em-dashes. Declare every changed test
assertion with the reason. Never commit .pyc or __pycache__. One CHANGELOG.md entry, new GLOSSARY.md terms. Scratch
work in ${SP}.

READ FIRST: "Environment Prepping/harmonization_block_design.md" sections 1 (the principles: the model reasons,
code computes; Python is the iteration engine, Stata verifies), 7 (the card's numbers), 8 (the duties the engine's
numbers must feed: the B1 comparison, the imputation sensitivity, the I twins disagreement). Also read
Codes/harmonization/card.py (the numbers the card renders) and Codes/assembly/key_tools.py (the reader and profile
conventions to reuse).

WHAT STEP 3 IS. The execution engine: the code that runs a candidate coding against the data and computes every
number a variable card shows. The AI never computes; this engine does. The deliverable code the agents write is
Stata, so the engine EXECUTES THE STATA BLOCK ITSELF, through a strict interpreter of a small Stata subset over
pandas. One source of truth: the block on the card is the thing that runs, in Python today and in Stata at the
fidelity run (step 4, not this build). Anything outside the subset is refused with a plain sentence naming the
line, never guessed.

THE BUILD, new module Codes/harmonization/engine.py (plus helpers if needed), all pure code:

1. THE INTERPRETER. It executes a Stata block, a list of lines, against a pandas frame and returns the new or
   changed columns. The subset, and nothing more:
   - gen [type] NAME = EXPR [if EXPR]; replace NAME = EXPR [if EXPR];
   - expressions: numbers, strings, variable names, + - * / ^, == != > >= < <=, & | !, parentheses,
     missing(x), mi(x), inlist(x, ...), inrange(x, a, b), cond(a, b, c), int(x), floor(x), ceil(x), round(x[, u]),
     abs(x), the dot missing literal and the extended missing literals .a to .z;
   - merge m:1 KEY using "PATH", keep(master match) (resolved against the crosswalk inventory or a fixtures folder; brings the using
     columns; refuses when the using side is not unique on KEY, with counts);
   - label var, label define, label values: recorded into a labels map, no data effect;
   - drop NAME and keep NAME only for helper columns the block itself created, never for rows: any row-dropping
     command (drop if, keep if, duplicates) is refused, because variable coding must never change the row set.
   STATA SEMANTICS EXACTLY, this is the point of the build:
   - numeric missing sorts HIGH: . compares greater than every number, and .a to .z greater than .; so
     "age > 98" is TRUE for a missing age, which is why real do-files write "if age > 98 & age != .";
   - any arithmetic on a missing operand yields missing; logical & and | follow Stata: missing is nonzero,
     so a missing condition in an "if" includes the row;
   - inlist and inrange follow Stata's own missing behavior;
   - == between a string and a number is a type error, refused with the line named;
   - gen creates; replace requires the column to exist; a gen of an existing column is refused (as Stata refuses).
   A REFUSAL is a plain sentence with the line number and the reason; the engine never skips a line silently.
2. THE STATISTICS, engine.stats(frame, variable, weight=None): n, missing (Stata missing and the extended codes),
   by_category for a categorical (code -> count, joined with the labels map), min, max and mean for a numeric,
   each weighted when a weight column is given and unweighted otherwise, and the result says which. The output
   is projected through engine_numbers into unweighted card.numbers.engine. card_numbers keeps raw MAP counts
   separately in numbers.source_counts, preserves explicit output type and missing codes, and adds requested
   weighted summaries without relabeling weight sums as row counts. Fidelity refuses legacy ambiguous stats.
3. THE COMPARISONS the duties need:
   - engine.crosstab(frame, a, b): the cross table as counts, the agreement share on the matched codes, and the
     "who differs" cells, for the B1 provided-versus-rebuilt duty and the I twins duty;
   - engine.sensitivity(frame, bracket_column, brackets, rules): brackets is {code: [low, high or null]}, rules
     the three point choices (lower, midpoint, upper) plus the top-bracket rule ("factor x lower bound"); returns
     the statistic under each, for the imputation duty's three-point sensitivity;
   - engine.universe_counts(frame, block_universe_expr, variable): how many rows sit inside and outside the
     universe expression (evaluated by the same interpreter) and how the variable's missingness splits across
     that line, for the universe checks.
4. THE RUN WRAPPER, engine.run_coding(reader, dataset, stata_block, ...): loads the frame through the existing
   reader conventions (key_tools.DatasetReader or the same read path), executes the block on a COPY, never writes
   any file, never mutates the reader's cached frame, and returns {columns_created, labels, stats, refusal}. A
   block that raises names its line. Wire card-building: a small helper that takes a coding answer plus the frame
   and fills numbers.engine, so step 5 (the variable agent) plugs in without touching the engine.
5. TESTS, both directions, hand-written fixtures, in Codes/harmonization/tests:
   - semantics goldens computed BY HAND in comments: the missing-sorts-high trap ("age > 98" catches missing; the
     guarded form does not), arithmetic with missing, extended missings, inlist/inrange with missing, cond, string
     equality, if-qualifiers including nonzero missing conditions;
   - the subset boundary: every refused construct (drop if, duplicates, bysort, egen, a gen of an existing column,
     replace of a absent column, string==number, an unknown function) refuses with its line named;
   - merge m:1: brings the columns, refuses a non-unique using side with counts, resolves through the crosswalk
     inventory file;
   - stats, crosstab, sensitivity and universe_counts against hand-computed numbers, weighted and unweighted;
   - REAL STATA AGREEMENT (skip if absent): write small fixtures to .dta, run the same blocks in batch Stata
     through the existing guarded conventions, read the counts back with display markers, and assert the
     interpreter's numbers equal Stata's, for the semantics traps above ESPECIALLY: this is the pre-proof of the
     step 4 fidelity idea, and the most valuable tests of the build;
   - the engine writes no file and mutates nothing: run twice, same input frame hash, same output;
   - a planted raw value appears in no stats output beyond its own category code (stats are counts, min, max,
     mean; by_category keys are the codes the data holds, which is the agreed aggregate boundary).
6. Run python3 -m pytest Codes wba -q -p no:cacheprovider and paste the tail. The known failure is
   test_runs_with_no_question_and_caps_at_zero. Nothing existing may break.`

const SCHEMA = {
  type: 'object',
  properties: {
    files_written: { type: 'array', items: { type: 'string' } },
    design: { type: 'string' },
    semantics_example: { type: 'string' },
    stata_agreement: { type: 'string' },
    follow_ups: { type: 'array', items: { type: 'string' } },
    changed_assertions: { type: 'array', items: { type: 'string' } },
    test_output_tail: { type: 'string' },
    deviations: { type: 'array', items: { type: 'string' } },
  },
  required: ['files_written', 'design', 'semantics_example', 'stata_agreement', 'follow_ups', 'changed_assertions', 'test_output_tail', 'deviations'],
}
const VERDICT = { type: 'object', properties: {
  findings: { type: 'array', items: { type: 'string' } },
  blocking: { type: 'array', items: { type: 'string' } },
  evidence: { type: 'string' },
  verdict: { type: 'string', enum: ['commit', 'fix_first'] },
  required_fixes: { type: 'array', items: { type: 'string' } },
}, required: ['findings', 'blocking', 'evidence', 'verdict'] }

phase('Build')
let build = await agent(`${SPEC}

YOUR TASK: build it. In semantics_example show the missing-sorts-high trap with the interpreter's and Stata's
matching numbers; in stata_agreement summarize the real-Stata agreement tests and their results on this machine.`,
  { label: 'build:engine', phase: 'Build', schema: SCHEMA })

for (let round = 1; round <= 3; round++) {
  phase('Check')
  const verdict = await agent(`${SPEC}

The builder reported:
${JSON.stringify(build, null, 2)}

YOU ARE THE ONE CHECKER. Do not edit the worktree. Work in ${SP}/check, with your own fixtures and your own blocks,
different from the builder's.
0. SEMANTICS AGAINST REAL STATA: write your own tricky blocks (missing comparisons, extended missings, cond,
   inlist, arithmetic on missing, the if-qualifier), run them in real Stata yourself, and assert the interpreter
   matches Stata number for number. This is the check that matters most.
1. THE BOUNDARY OF THE SUBSET: your own refused constructs each name their line; nothing is skipped silently; no
   row-dropping command passes.
2. THE NUMBERS: stats, crosstab, sensitivity and universe_counts against your own hand-computed goldens, weighted
   and unweighted; merge m:1 through the crosswalk inventory; the non-unique using refusal.
3. PURITY: no file written, the input frame unchanged, two runs identical.
4. NOTHING BROKE: python3 -m pytest Codes wba -q passes except the known failure; the diff stays inside
   Codes/harmonization, CHANGELOG and GLOSSARY (git diff --name-only 2f88a55).
Verdict "commit" only when nothing blocks; otherwise "fix_first" with exact fixes. Do not block on style.${'$'}{round >= 3 ? ' THIS IS THE LAST CHECK: check the earlier blocking items and what sits near them, run the suite, block only on a real fault.' : ''}`,
    { label: `check:engine:r${round}`, phase: 'Check', schema: VERDICT })
  if (!verdict || verdict.verdict === 'commit') return { build, verdict }
  if (round === 3) { log('The checker still blocks; stopping for review.'); return { build, verdict } }
  phase('Fix')
  build = await agent(`${SPEC}

Your earlier report:
${JSON.stringify(build, null, 2)}

The checker blocked with:
${JSON.stringify(verdict, null, 2)}

YOUR TASK: fix every blocking item and required fix, add a test for each, prove each fails before the fix, and rerun
the suite. Return the same report shape.`, { label: 'fix:engine', phase: 'Fix', schema: SCHEMA })
}
