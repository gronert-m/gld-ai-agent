export const meta = {
  name: 'entry-command',
  description: 'Build the harmonization entry command: discover a survey folder, report the chain status with next commands, and enter the free review when cards exist',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const RULES = `
STANDING RULES (do not relax):
- Worktree: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration (HEAD f2071ce). Work ONLY there. Never commit, never push; the session owner lands the work.
- Code lives in Codes/harmonization. Tests in Codes/harmonization/tests.
- Run tests with: PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests -p no:cacheprovider -q. Never leave .pyc or __pycache__.
- NEVER make a real model call or a real network call in tests, and the entry command itself NEVER starts a billable step: the owner launches paid runs himself, so the command prints the command line instead.
- All prose is Simplified Technical English: short sentences, active voice, no em-dashes (the long dash), never the "not X, just Y" shape.
- If you change what an existing test asserts, declare it with the reason. Never weaken a test.
- One CHANGELOG.md entry with "(hash: pending)". GLOSSARY terms: entry command, chain status.
- No output path shows a Windows drive alias. Persisted outputs stay free of raw data values.
`

const DESIGN = `
THE GOAL (owner, 2026-09-23): "I type in harmonization then the location of the survey folder and I see the output based on the actual contents of the folder." A code-grounded trace on GEO 2024 showed today's truth: five separate refusals, one raw FileNotFoundError, and no view of where a survey stands. This build gives the block one front door.

WHAT TO BUILD:
1. NEW MODULE Codes/harmonization/harmonize.py (you own it), CLI: python3 Codes/harmonization/harmonize.py <survey_dir> [--plain]. Also Codes/harmonization/__main__.py so python3 -m Codes.harmonization <survey_dir> works from the repo root.
2. DISCOVERY (read-only, no model, no network, fast): walk the survey folder for
   - raw datasets (Data/Original under any *_V01_M style folder; count and names),
   - questionnaires (Doc/Questionnaires PDFs, plus the doc-review filed list when present),
   - technical reports (Doc/Technical),
   - prep-2 artifacts (Work/harmonization-prep/assembly-plan.json and dataset-classification.json),
   - question indexes (question_index/manifest.json and the encoded state from question_index.encoded_state),
   - benchmarks.json (Work/harmonization/benchmarks.json),
   - cards (Work/harmonization/cards, count and approved/flagged/pending counts through revisions or the card files),
   - the template do-file when present.
3. THE CHAIN STATUS: one screen. First the discovery banner (what the folder holds, D1.. handles). Then one line per chain step in order: prep-2 classification, prep-2 assembly, encode questionnaires (per document, encoded or pending), fetch benchmarks (optional, "not fetched" is not a blocker), section candidates, variable coding (cards), Stata fidelity, review. Each line says done, pending or blocked-on-what, and the FIRST pending step prints the exact command to run, ready to paste. A billable step's command line is printed with the word "billable" so the owner knows before running. The screen goes through the theme on a tty (theme.themed / the review loop's convention, --plain and GLD_PLAIN honored) and is plain otherwise.
4. THE FREE PATH RUNS: when cards exist, the command offers one key: [enter] opens the review loop (review.ReviewLoop, free, offline) and any other input exits after the status. It never starts the encoder, the section agent, the variable agent, fidelity or a benchmark fetch itself.
5. POLITE PREFLIGHTS EVERYWHERE (Codes/harmonization/section_agent.py, small touch, you own it this build): the candidates preflight that today leaks "candidate preflight failed: FileNotFoundError: ..." must print the same polite sentence pattern the siblings use ("the assembly plan <path> does not exist. Run harmonization-prep first; nothing was written.") and exit 1. Keep the traceback out of the screen. Grep the module for other bare exception prints on missing inputs and give them the same sentence pattern; declare each.
6. NEXT-COMMAND TRUTH: every printed command must be real: build it from the module's own argparse (the module path, the flags that exist). A test imports each printed command's module and parses the printed flags against its parser, so a renamed flag breaks the test.

TESTS (tests/test_harmonize.py): fixture surveys in temp dirs at each stage of the chain:
- An empty GEO-shaped folder (raw .sav names, two questionnaire PDFs, a report, no Work): the status shows every step pending, blocked on prep-2, and the first command printed is the prep-2 one.
- Prep-2 artifacts present, no indexes: the next command is the encoder with --document, marked billable, one line per unencoded questionnaire.
- Indexes present, no cards: the next command is the section agent candidates, billable.
- Cards present: the status counts approved/flagged/pending, the offer line appears, [enter] with scripted stdin opens the review loop (scripted keys drive one approve), any other key exits 0.
- benchmarks.json absent: the benchmark line says optional and not fetched, and it is never the blocking step.
- The whole test module runs under a refusing socket (the test_benchmarks.py setUpModule pattern) and with a fake model adapter that raises on any call, proving read-only.
- Theme on a pty shows the box and cyan labels; a pipe gives plain bytes; --plain on a tty gives plain.
- The section_agent preflight: the missing assembly plan now prints the polite sentence and exit 1, and a test proves the raw FileNotFoundError text is gone.
- Command truth: each printed command parses against its own module's argparse.
- The full existing suite passes.
`

phase('Build')
let feedback = ''
let build = null
for (let round = 1; round <= 3; round++) {
  build = await agent(`You are the builder for the harmonization entry command.
${RULES}
${DESIGN}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Read question_index.py (encoded_state), review.py, theme.py, section_agent.py's preflights, benchmarks.py and the test fixtures other modules use. Match their idiom. Build, then run the new tests and the full suite.
Return: what you built, the test command with its tail output, every declared test-assertion change, every preflight sentence you changed, and open questions.`, {
    label: `build:round${round}`, phase: 'Build',
    schema: { type: 'object', properties: {
      summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
      test_output_tail: { type: 'string' }, declared_test_changes: { type: 'string' },
      preflight_changes: { type: 'string' }, open_questions: { type: 'string' } },
      required: ['summary', 'files_changed', 'test_output_tail'] } })
  if (!build) throw new Error('builder died')

  const check = await agent(`You are the checker for the entry command build in /Users/angelosantos/Downloads/gld-harmonization-fixes (branch fix/harmonization-integration, base f2071ce). Distrust the builder claim below. Verify by running, not by reading.
${RULES}
${DESIGN}
BUILDER CLAIM:\n${JSON.stringify(build)}
Your duties, each proven by execution:
1. Run the full suite. Only test_runs_with_no_question_and_caps_at_zero may fail, if it appears.
2. Run the entry command yourself against a GEO-shaped fixture you build in the scratchpad (raw .sav names, two questionnaire PDFs, a report, no Work) and against a cards-present fixture; show both screens and confirm the blocked-on-prep-2 line, the billable markers, and the [enter]-into-review offer.
3. Red-proof command truth: rename a flag in one printed command inside harmonize.py (temporary sabotage) and confirm the command-truth test goes red, then restore, rerun green.
4. Red-proof read-only: make the entry command call the model adapter or open a socket (temporary sabotage) and confirm a test catches it, then restore.
5. Prove the preflight fix: run section_agent.py candidates on a folder with no assembly plan and show the polite sentence, exit 1, and no FileNotFoundError text.
6. Prove the theme wiring: run the entry command under a pty and show the box header and cyan labels; run it through a pipe and confirm plain bytes.
7. Check prose: no added em-dash in any changed line, STE in CHANGELOG and GLOSSARY, every printed screen sentence is a complete sentence.
8. Check git: no .pyc, no __pycache__, nothing committed, HEAD still f2071ce.
Verdict fail on ANY unproven duty. List findings precisely.`, {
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