// Historical build recipe. Current integration contracts: harmonization_block_design.md section 11
// and harmonization_build_plan.md. Original worktree/commit references below record build context.
export const meta = {
  name: 'harmz-stata-fidelity',
  description: 'Build step 4 of the harmonization block: the per-section Stata fidelity run that executes the cards\' blocks in guarded batch Stata and stamps stata_agrees on every card by comparing with the engine, number for number',
  phases: [
    { title: 'Build', detail: 'the do-file writer, the guarded run, the comparison, the stamp' },
    { title: 'Check', detail: 'one checker' },
    { title: 'Fix', detail: 'only when the checker blocks' },
  ],
}

const WT = '/Users/angelosantos/Downloads/gld-harmz-qindex'
const SP = '/private/tmp/claude-501/-Users-angelosantos-Downloads/9c95aadc-feeb-4bc5-8c03-3b25a805b5ea/scratchpad/fidelity'

const SPEC = `
Worktree ${WT}, branch feat/question-index, HEAD c4c60ca, clean. It holds the harmonization block so far
(Codes/harmonization: the encoder, the schemas, card.py, brief.py, engine.py). No other build runs there. No
commits, no pushes, NEVER a model call and never a network call. Real Stata is at /Applications/Stata; use it in
tests behind the existing skipUnless(find_stata_exe()) guard, through stata_exec.run_guarded. PYTHONDONTWRITEBYTECODE=1
and -p no:cacheprovider. Plain complete sentences, Simplified Technical English, no em-dashes. Declare every changed
test assertion with the reason. Never commit .pyc or __pycache__. One CHANGELOG.md entry, new GLOSSARY.md terms.
Scratch work in ${SP}.

READ FIRST: "Environment Prepping/harmonization_block_design.md" section 1 (principle 2: Python iterates, Stata
verifies, the deliverable is the do-file) and the build plan's step 4. Also read Codes/harmonization/engine.py (the
numbers to compare against, and test_engine_stata_agreement.py, whose marker pattern this step industrializes),
Codes/readiness/stata_exec.py (the guarded runner) and Codes/assembly/stata_run.py (the marker and log-parsing
conventions).

WHAT STEP 4 IS. The fidelity run: once per section, the cards' Stata blocks run in real batch Stata against the
assembled dataset, Stata computes the same statistics the engine computed, and code compares them number for
number. Each card's numbers.stata_agrees becomes a measured true or false, with the differences named. No model
call anywhere; the only consent is the typed yes before the Stata run, in the pattern of prep-2's Stata panels.

THE BUILD, new module Codes/harmonization/fidelity.py:

1. THE DO-FILE WRITER. write_fidelity_do(cards, assembled_path, out_dir) builds one scratch do-file:
   - "use" the assembled dataset (the path prep-2 saves: Work/harmonization-prep/assembly/assembled.dta in real
     runs; a fixture path in tests);
   - first the blocks of the ALREADY APPROVED upstream cards, in dependency order (logic.depends_on, a topological
     sort; a cycle or a missing dependency refuses with the names), because a section's variables may read
     variables earlier sections created;
   - then the section's candidate blocks, same ordering rule;
   - after each candidate block, the statistics markers for that card's variable, the pattern of
     test_engine_stata_agreement: the row count, the missing count with the extended codes split, one count per
     harmonized output category the ENGINE observed, plus one count of rows in none of those categories (so a code Stata produces
     that the engine never saw is caught), min, max and mean for a numeric, and the weighted forms when the card's
     numbers are weighted;
   - THE FILE SAVES NOTHING: no save, no export, no outfile; the guard's lint must refuse a save if one ever
     appears. Fidelity verifies; only prep-2's assembly saves datasets.
2. THE RUN. run_fidelity(cards, survey, ...) first verifies current card revisions and their approved assembly
   receipts, including upstream blocks and the same file fingerprints Python used. It refuses stale/failed
   attempts, missing receipts and legacy ambiguous statistics. It then writes the do-file, shows the typed-yes panel (what runs, how many
   blocks, the do-file sha, that nothing is saved and no model is called), runs through stata_exec.run_guarded
   with the data read-only, parses the log with the stata_run marker conventions, and refuses to interpret a log
   whose run hit any r() error: the error names the variable whose block was running, from the markers.
3. THE COMPARISON AND THE STAMP. compare(engine_numbers, stata_numbers) number for number; each card gets
   numbers.stata_agrees true or false and, on false, numbers.stata_diffs: a list of {statistic, engine, stata}
   biggest difference first. The cards are updated on disk through the card machinery (validated again), and a
   fidelity report lands at Work/harmonization/fidelity/<section>.json: per variable the verdict, the diffs, the
   do-file sha and the log path. Card updates preserve earlier revisions and approvals. Screen output: one line per variable, verdict by exception (a disagreeing
   variable prints its biggest diff; an agreeing one prints nothing beyond the section summary line).
4. THE CLI: python3 fidelity.py <survey_dir> --section <name> [--yes], reading the cards from
   Work/harmonization/cards, refusing plainly when the assembled dataset or the cards are missing. --yes is the
   typed consent for a run with no person, as elsewhere.
5. TESTS, both directions, in Codes/harmonization/tests:
   - the do-file writer: golden do-file for a three-card fixture (one card with a dependency, one categorical, one
     weighted numeric), the ordering, the markers, the none-of-these count, and the refusal on a cycle and on a
     missing dependency; the writer never emits save (and a test proves the lint refuses an injected save);
   - the log parser: a hand-written log parses to the right numbers; a log with an r() error names the variable;
     a marker missing from the log refuses rather than guesses;
   - the comparison: agree, disagree with the diff list ordered, and the none-of-these catch (Stata found a code
     the engine never saw) reads as a disagreement naming that code's count;
   - REAL STATA END TO END (skip if absent): a fixture survey with a small assembled .dta, three cards whose
     numbers came from engine.run_coding, the panel auto-answered, the run agrees on every number and stamps
     stata_agrees true; then the divergence direction: tamper one card's engine numbers and prove the run stamps
     false with the named diff; consent declined runs nothing and writes nothing;
   - purity: the fixture survey's data folder is byte-identical after the run; the only writes are the scratch,
     the report and the updated cards; no path shows a drive alias.
6. Run python3 -m pytest Codes wba -q -p no:cacheprovider and paste the tail. The known failure is
   test_runs_with_no_question_and_caps_at_zero. Nothing existing may break.`

const SCHEMA = {
  type: 'object',
  properties: {
    files_written: { type: 'array', items: { type: 'string' } },
    design: { type: 'string' },
    do_file_excerpt: { type: 'string' },
    screen_example: { type: 'string' },
    follow_ups: { type: 'array', items: { type: 'string' } },
    changed_assertions: { type: 'array', items: { type: 'string' } },
    test_output_tail: { type: 'string' },
    deviations: { type: 'array', items: { type: 'string' } },
  },
  required: ['files_written', 'design', 'do_file_excerpt', 'screen_example', 'follow_ups', 'changed_assertions', 'test_output_tail', 'deviations'],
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

YOUR TASK: build it. Paste the fidelity do-file for the three-card fixture in do_file_excerpt and the screen of the
real-Stata run, agreement and the tampered disagreement, in screen_example.`,
  { label: 'build:fidelity', phase: 'Build', schema: SCHEMA })

for (let round = 1; round <= 3; round++) {
  phase('Check')
  const verdict = await agent(`${SPEC}

The builder reported:
${JSON.stringify(build, null, 2)}

YOU ARE THE ONE CHECKER. Do not edit the worktree. Work in ${SP}/check, with your own fixture survey and your own
cards, different from the builder's.
0. REAL STATA END TO END: your own assembled .dta and three cards (a dependency chain, a categorical with labels, a
   weighted numeric), engine numbers from engine.run_coding, then run_fidelity with real Stata: every number agrees
   and the cards stamp true; tamper one engine number and the run stamps false with the right diff; plant a code the
   engine never saw and the none-of-these count catches it.
1. THE GUARDS: the do-file saves nothing and the lint refuses an injected save; a block with an error names its
   variable; a missing marker refuses; consent declined runs nothing; the data folder is byte-identical after every
   run; no drive alias in any path.
2. THE ORDERING: your own dependency chain orders right; a cycle and a missing dependency refuse with names.
3. NOTHING BROKE: python3 -m pytest Codes wba -q passes except the known failure; the diff stays inside
   Codes/harmonization, CHANGELOG and GLOSSARY (git diff --name-only c4c60ca).
Verdict "commit" only when nothing blocks; otherwise "fix_first" with exact fixes. Do not block on style.${'$'}{round >= 3 ? ' THIS IS THE LAST CHECK: check the earlier blocking items and what sits near them, run the suite, block only on a real fault.' : ''}`,
    { label: `check:fidelity:r${round}`, phase: 'Check', schema: VERDICT })
  if (!verdict || verdict.verdict === 'commit') return { build, verdict }
  if (round === 3) { log('The checker still blocks; stopping for review.'); return { build, verdict } }
  phase('Fix')
  build = await agent(`${SPEC}

Your earlier report:
${JSON.stringify(build, null, 2)}

The checker blocked with:
${JSON.stringify(verdict, null, 2)}

YOUR TASK: fix every blocking item and required fix, add a test for each, prove each fails before the fix, and rerun
the suite. Return the same report shape.`, { label: 'fix:fidelity', phase: 'Fix', schema: SCHEMA })
}
