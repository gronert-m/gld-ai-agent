export const meta = {
  name: 'theme-layer',
  description: 'Build the styled terminal theme for the review screens: a print-time layer over the plain renderer, goldens stay plain, --plain falls back exactly',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const RULES = `
STANDING RULES (do not relax):
- Worktree: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration (HEAD e99b45e). Work ONLY there. Never commit, never push; the session owner lands the work.
- Code lives in Codes/harmonization. Tests in Codes/harmonization/tests.
- Run tests with: PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests -p no:cacheprovider -q. Never leave .pyc or __pycache__.
- NEVER make a real model call or a real network call in tests.
- All prose is Simplified Technical English: short sentences, active voice, no em-dashes (the long dash), never the "not X, just Y" shape.
- If you change what an existing test asserts, declare it with the reason. Never weaken a test.
- One CHANGELOG.md entry with "(hash: pending)". GLOSSARY terms: theme, plain form.
- The owner-approved 7.1 screens and their goldens are the PLAIN form and must not change. The theme is chrome at print time only.
`

const DESIGN = `
THE SPECIFICATION is the owner-approved mock in "Environment Prepping/harmonization_theme_mock.md" on this branch. Read it first; it is ground truth for the look. The design rules it fixes:
- Cyan is structure only: the box header, section rules, block labels, the case chip. Yellow, green and red keep their judgment meanings from card.colorize and are never chrome.
- The flag carries the glyph so a flagged card differs in shape, on the checker line and the flags summary.
- A progress bar answers how much is left; rare keys sit on a dim second line.
- Box and bar characters need a modern console; the fallback is the plain form.

WHAT TO BUILD:
1. NEW MODULE Codes/harmonization/theme.py (you own it): a print-time transformer. themed(text, stream) takes the PLAIN rendered text (a card screen, a section banner, a key row, a progress line) and returns the themed form: the box header, the cyan block labels and rules, the dim separators, the bar, the glyph, the dim second key line, per the mock. It builds ON TOP of card.colorize's judgment colors and never changes which lines are red, yellow or green. Pure text-in text-out, deterministic, no state beyond the text given plus explicit arguments (counts for the bar come from arguments, never parsed guesses; where the plain text lacks a number the theme leaves that element out).
2. WIRING (Codes/harmonization/review.py, you own it): the review loop's _print seam routes through theme.themed when the theme is on. The theme is ON for a tty unless --plain or GLD_PLAIN is set; it is OFF otherwise (a pipe, a log, a golden). A --plain flag on review.py's CLI gives exactly the unthemed look. On Windows, enable VT once at loop start (colorama-free: ctypes SetConsoleMode with ENABLE_VIRTUAL_TERMINAL_PROCESSING, wrapped so any failure means plain); on this Mac that path is import-safe and tested by unit, not by running Windows.
3. FALLBACK: when the stream is not a tty, or GLD_PLAIN is set, or --plain is given, or VT enabling fails, the output is byte-identical to today's plain form. The log files and the saved cards never see theme bytes.
4. simulate.py (you own the one-line wiring change only): the simulator's review stage honors the same flag so the free walk shows the themed screens on a tty and plain otherwise.

TESTS (tests/test_theme.py):
- Smoke equality: for a set of real rendered screens (build them through render_card and the review loop's banner and key rows on a small fixture), themed(text) with ANSI stripped AND the box/bar/glyph chrome removed equals the plain text content line for line: no word of content is added, dropped, reordered or truncated. Truncation is forbidden by owner rule; prove a long LOGIC line passes through whole.
- Judgment colors preserved: a line card.colorize paints red stays red inside the theme; a FLAG line stays yellow; the section-complete line stays green; cyan never appears on a judgment line's text.
- Off paths byte-identical: non-tty, GLD_PLAIN=1, and --plain each give exactly the plain form (compare bytes).
- The golden tests of 7.1 keep passing untouched (run them; they must not know the theme exists).
- Windows VT: the enabling function is called once on a fake Windows (monkeypatched platform and ctypes), and a raising ctypes means plain, proven by a test.
- The simulator wiring: its scripted run with a non-tty stream stays plain (its existing transcript assertions keep passing).
`

phase('Build')
let feedback = ''
let build = null
for (let round = 1; round <= 3; round++) {
  build = await agent(`You are the builder for the styled theme layer of the GLD harmonization review screens.
${RULES}
${DESIGN}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Read the mock, card.py's colorize and render_card, review.py's _print seam and simulate.py first. Match their idiom. Build, then run the new tests and the full suite.
Return: what you built, the test command with its tail output, and every declared test-assertion change with its reason.`, {
    label: `build:round${round}`, phase: 'Build',
    schema: { type: 'object', properties: {
      summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
      test_output_tail: { type: 'string' }, declared_test_changes: { type: 'string' },
      open_questions: { type: 'string' } }, required: ['summary', 'files_changed', 'test_output_tail'] } })
  if (!build) throw new Error('builder died')

  const check = await agent(`You are the checker for the theme layer build in /Users/angelosantos/Downloads/gld-harmonization-fixes (branch fix/harmonization-integration, base e99b45e). Distrust the builder claim below. Verify by running, not by reading.
${RULES}
${DESIGN}
BUILDER CLAIM:\n${JSON.stringify(build)}
Your duties, each proven by execution:
1. Run the full suite. Only test_runs_with_no_question_and_caps_at_zero may fail, if it appears.
2. Red-proof no-truncation: make themed() cut a long line (temporary sabotage) and confirm a test goes red, then restore, rerun green.
3. Red-proof the off path: make GLD_PLAIN leak one theme byte and confirm a test catches it, then restore.
4. Prove byte-identity yourself: render a real card screen on this machine, pass it through the plain path with GLD_PLAIN=1, and cmp the bytes against the untouched render.
5. Prove the look on a pty: run the review loop (or the simulator's review stage) under a pseudo-terminal with scripted keys and capture the output; confirm the box header, cyan labels, the bar, the glyph and the dim key line appear, and that a FLAG line is yellow, not cyan.
6. Prove the goldens did not change: git diff must show no golden file touched, and the 7.1-bound tests pass.
7. Check prose: no added em-dash in any changed line, STE in CHANGELOG and GLOSSARY.
8. Check git: no .pyc, no __pycache__, nothing committed, HEAD still e99b45e.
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