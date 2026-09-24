export const meta = {
  name: 'template-builder',
  description: 'Build the GLD template do-file writer: approved card blocks assembled in template order with GLD markers and the prep-2 path locals',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const RULES = `
STANDING RULES (do not relax):
- Worktree: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration (HEAD is the benchmark-mutability stamp). Work ONLY there. Never commit, never push.
- Code in Codes/harmonization, tests in Codes/harmonization/tests.
- Run tests with: PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests -p no:cacheprovider -q. Never leave .pyc or __pycache__.
- NEVER a real model call or network call in tests; scripted fakes only. Real Stata only behind a skip-if-absent guard.
- Prose in Simplified Technical English, no em-dashes, never "not X, just Y".
- Persisted outputs stay free of raw data values by construction: the do-file carries card blocks and metadata only, never a data value beyond what a block's own code states.
- Declare any changed test assertion. One CHANGELOG.md entry with "(hash: pending)". GLOSSARY terms: template do-file, template order.
`

const DESIGN = `
THE GAP: review.py stamps approvals and computes template_places, but no module writes the GLD template do-file. The build plan's step 7 promised "approved blocks assembled into the GLD template do-file (template_locals conventions from prep-2)". Build that writer now.

NEW MODULE Codes/harmonization/template_builder.py (you own it) with:
1. build_do(survey_dir) -> str: the whole do-file text, deterministic (no clock, no random; the newest approval stamp among the cards may serve as the generated-at line so two runs on the same cards give the same text).
   - Cards come from revisions.load_current(cards_dir) with execution_context.default_paths(survey) giving cards_dir.
   - Order: review.template_places (import review; the stable GLD template order). Only cards whose review.state is "approved" contribute their block. A pending, skipped or failed card contributes a comment line inside its markers: "* <variable> is not approved yet (state: <state>); the block is withheld." so the file is honest about holes.
   - Each variable's block sits inside the GLD markers, exactly the published convention:
     *<_<variable>_>
     <the card's logic.stata_block>
     *</_<variable>_>
     with a preceding note comment when the card carries agent flags or checker flags: /* <_<variable>_note> ... </_<variable>_note> */ holding the flag texts (they are prose, value-free).
   - The header: a comment block naming the survey, the GLD stage, the card counts (approved / withheld), then the prep-2 path locals convention:
     local path_prep "<the survey's durable Work/harmonization-prep>"
     local path_work "<the survey's durable Work/harmonization>"
     use "\`path_prep'/assembly/assembled.dta", clear
     The durable paths go through the same durable-path helper the other modules use (grep for _durable / short_paths.durable_text); no Windows drive alias may appear.
   - The footer: keep the GLD variables in template order (a "keep" line listing every variable that has a block, approved or not: withheld ones are absent from the data, so keep only the approved ones; state that rule in a comment), then
     save "\`path_work'/<SURVEY>_ALL.dta", replace
     where <SURVEY> is the survey folder name. NOTE the boundary: the harmonization engine itself saves nothing, but this do-file is the DELIVERABLE the person runs in Stata; writing the file to disk is allowed, RUNNING it is the person's act. The module never runs Stata.
2. write_do(survey_dir, out_path=None) -> Path: writes the text to Work/harmonization/<SURVEY>_ALL.do by default (the durable Work folder through the convention helper), atomically.
3. CLI: python3 Codes/harmonization/template_builder.py <survey_dir> [--out PATH] printing the saved path and the approved/withheld counts.
4. review.py wiring (you own the small touch): when a section completes, the loop already prints the section-complete line; extend the RUN's end (after the last section) to call template_builder.write_do and print "template: <path> (<approved> of <total> variables)". Only when at least one card is approved. Keep the goldens: check which golden tests bind the section-complete screens; the new line prints after the loop's existing output, and if a golden binds the exact final screen, extend the golden and DECLARE it.
5. harmonize.py (you own the small touch): the D8 discovery probe currently looks for Work/harmonization/template.do; point it at the new default name <SURVEY>_ALL.do so the status screen sees the real file.

TESTS (tests/test_template_builder.py):
- A fixture cards_dir with approved, pending and skipped cards: the do-file holds the approved blocks inside correct markers in template order, the withheld comment for the others, the note comments for flagged cards, the locals header, the keep rule and the save line.
- Determinism: two builds give byte-identical text.
- No drive alias and no raw data value: the text holds no "X:" style alias (use the repo's existing alias test idiom) and no value beyond the blocks' own code.
- The CLI writes the file and prints the counts; --out honored.
- review wiring: the loop's scripted test (or a new one) approving everything produces the template file and prints the line; a run with zero approvals writes nothing.
- The full suite passes.
`

phase('Build')
let feedback = ''
let build = null
for (let round = 1; round <= 3; round++) {
  build = await agent(`You are the builder for the GLD template do-file writer.
${RULES}
${DESIGN}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Read review.py (template_places, the loop's end), revisions.py (load_current), execution_context.py (default_paths), harmonize.py (the D8 probe) and one published GLD do-file's marker style if present under "Environment Prepping". Build, run the new tests and the full suite.
Return: what you built, the test command with tail output, declared test changes, and open questions.`, {
    label: `build:round${round}`, phase: 'Build',
    schema: { type: 'object', properties: {
      summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
      test_output_tail: { type: 'string' }, declared_test_changes: { type: 'string' },
      open_questions: { type: 'string' } }, required: ['summary', 'files_changed', 'test_output_tail'] } })
  if (!build) throw new Error('builder died')

  const check = await agent(`You are the checker for the template builder in /Users/angelosantos/Downloads/gld-harmonization-fixes (branch fix/harmonization-integration). Distrust the claim below; verify by running.
${RULES}
${DESIGN}
BUILDER CLAIM:\n${JSON.stringify(build)}
Duties, each proven by execution:
1. Full suite green (only test_runs_with_no_question_and_caps_at_zero may fail, if it appears).
2. Red-proof the approved-only rule: sabotage the writer to include a pending card's block, confirm a test goes red, restore, rerun green.
3. Red-proof determinism: sabotage with a real clock call, confirm a test catches it, restore.
4. Build a real do-file yourself from a fixture with three cards (two approved, one pending) and READ the whole text: markers, order, header locals, withheld comment, keep, save. Paste the text in your proofs.
5. Prove the review wiring: run the scripted loop test and confirm the template file exists after and the line printed; and that zero approvals writes nothing.
6. Prose check: no em-dash in changed lines, STE in CHANGELOG and GLOSSARY, complete sentences in the do-file's comments.
7. Git: no .pyc, nothing committed.
Verdict fail on ANY unproven duty. Precise findings.`, {
    label: `check:round${round}`, phase: 'Check',
    schema: { type: 'object', properties: {
      verdict: { type: 'string', enum: ['pass', 'fail'] },
      findings: { type: 'array', items: { type: 'string' } },
      proofs: { type: 'string' } }, required: ['verdict', 'findings', 'proofs'] } })
  if (!check) throw new Error('checker died')
  if (check.verdict === 'pass') return { rounds: round, build, check }
  feedback = check.findings.join('\n')
  log(`round ${round} failed: ${check.findings.length} findings`)
}
return { rounds: 3, exhausted: true, build, last_findings: feedback }