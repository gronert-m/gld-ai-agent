export const meta = {
  name: 'engine-strings',
  description: 'Teach the engine the Stata string functions: tostring, string(), substr(), text concatenation, with agreement tests against real Stata',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const RULES = `
STANDING RULES (do not relax):
- Worktree: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration (HEAD bfc6ae0). Work ONLY there. Never commit, never push.
- Code in Codes/harmonization, tests in Codes/harmonization/tests.
- Tests: PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests -p no:cacheprovider -q. Never leave .pyc or __pycache__.
- NEVER a real model call or network call in tests. Real Stata (find_stata_exe in fidelity.py finds /Applications/Stata/StataMP.app/Contents/MacOS/stata-mp on this machine) ONLY behind the existing skip-if-absent guard, in the agreement-test style engine already uses.
- Prose in Simplified Technical English, no em-dashes, never "not X, just Y".
- Declare any changed test assertion. One CHANGELOG.md entry with "(hash: pending)". GLOSSARY terms: string function, agreement test (extend if already defined).
`

const DESIGN = `
THE OWNER'S RULING (2026-09-24): teach the engine the Stata string tools so a card can build text ids and codes, for example gen hhid = string(UID) + string(MemberNo). Today the engine refuses them and the GEO 2024 hhid and pid cards fell back to numeric forms with a template-pass flag. Two stand-in agents also disagreed about what string support exists; settle it with tests, not opinions.

WHAT TO TEACH (Codes/harmonization/engine.py, you own it). Each feature copies REAL Stata's measured behavior, including the corners; measure in real Stata first (guarded), then implement, then lock with an agreement test:
1. string(x) and its two-argument form string(x, "%fmt") for the common numeric formats (%9.0f, %02.0f style zero padding, %tdCCYY only if trivial, else refuse the format with a plain sentence). Corners to measure: string(missing) gives "." in Stata; string(1234567) default format; negative numbers; noninteger values under the default format.
2. Text concatenation with + between two string values, a string variable and a string literal included. Corner: missing string is the empty string "" in Stata, and "" + "a" is "a".
3. substr(s, start, length): Stata's 1-based indexing, negative start counting from the end, length beyond the end, and the empty result. Also strlen(s) if it is cheap, else leave it out and say so.
4. tostring varname, replace (the command form) with Stata's default format behavior; refuse the force option variants the subset cannot honor, with the usual plain refusal sentence.
5. gen str X = <string expression> already partially exists (one agent used gen str with literals): make the support uniform and documented in the module docstring's subset list, so the next reader knows exactly what is in.
6. Comparisons: == and != between two strings already may exist; make sure a string-to-number comparison still refuses with the current plain sentence (that refusal caught a real fault on GEO and must stay).

RULES OF THE GAME:
- The engine stays STRICT: anything not taught refuses with a sentence naming the line. Do not add functions beyond the list.
- Existing behavior must not shift: the whole existing suite must pass untouched except declared changes.
- Fidelity compatibility: whatever the engine accepts must round-trip through fidelity's real-Stata batch. Extend the guarded fidelity/engine agreement tests with string blocks (a string gen, a concatenation id, a substr recode) and prove engine == Stata number for number and string for string.
- After the build, prove the original motivating block works end to end in the engine: gen hhid = string(UID) plus a concatenated pid form, on a small fixture frame.

TESTS: unit tests for every corner (missing handling, padding, 1-based substr, negative start), refusal tests for the untaught (string-number comparison, unknown format, force options), the guarded real-Stata agreement tests, and the full suite green.
`

phase('Build')
let feedback = ''
let build = null
for (let round = 1; round <= 3; round++) {
  build = await agent(`You are the builder teaching the engine the Stata string functions.
${RULES}
${DESIGN}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Read engine.py first: the tokenizer, the expression parser, _compare, _store, the existing gen str support if any, and the agreement-test files. Measure the Stata corners in real Stata yourself (guarded scratch run) before implementing. Build, run the new tests and the full suite.
Return: what you built, the measured Stata corner behaviors (the actual outputs), the test command with tail output, declared test changes, open questions.`, {
    label: `build:round${round}`, phase: 'Build',
    schema: { type: 'object', properties: {
      summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
      measured_corners: { type: 'string' },
      test_output_tail: { type: 'string' }, declared_test_changes: { type: 'string' },
      open_questions: { type: 'string' } }, required: ['summary', 'files_changed', 'test_output_tail'] } })
  if (!build) throw new Error('builder died')

  const check = await agent(`You are the checker for the engine string build in /Users/angelosantos/Downloads/gld-harmonization-fixes (branch fix/harmonization-integration, base bfc6ae0). Distrust the claim; verify by running.
${RULES}
${DESIGN}
BUILDER CLAIM:\n${JSON.stringify(build)}
Duties, proven by execution:
1. Full suite green.
2. Verify the measured corners YOURSELF in real Stata (it is installed): string(.) as "." , "" + "a", substr 1-based and negative start, the default string(1234567) format. Compare with the engine's answers in a python one-liner. Paste both sides.
3. Red-proof strictness: make the engine silently accept an untaught function (sabotage), confirm a refusal test goes red, restore, green.
4. Red-proof the kept refusal: confirm the string-to-number comparison still refuses (run the exact GEO fault line: replace x = 1 if Employed == 1 with Employed a string) and that a test holds it.
5. Prove the motivating block: gen hhid = string(UID) and a concatenated pid on a fixture, engine against real Stata, identical.
6. Prose and hygiene: no em-dash in changed lines, STE in CHANGELOG/GLOSSARY, no .pyc, nothing committed.
Verdict fail on ANY unproven duty.`, {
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