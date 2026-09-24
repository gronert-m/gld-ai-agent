export const meta = {
  name: 'benchmark-attach-wiring',
  description: 'Wire the benchmark attach into the flow: at the variable save when the needed cards exist, and a code sweep at section completion for holes and stale blocks',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const RULES = `
STANDING RULES (do not relax):
- Worktree: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration (HEAD abf941d). Work ONLY there. Never commit, never push.
- Code in Codes/harmonization, tests in Codes/harmonization/tests.
- Tests: PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests -p no:cacheprovider -q. Never leave .pyc or __pycache__.
- NEVER a real model call or network call in tests; the benchmark cache in tests is a written fixture file, never a fetch.
- Prose in Simplified Technical English, no em-dashes, never "not X, just Y".
- Declare any changed test assertion. One CHANGELOG.md entry with "(hash: pending)". GLOSSARY term: benchmark sweep.
`

const DESIGN = `
THE OWNER'S RULING (2026-09-24): the BENCHMARK block attaches by CODE, never by a model, in two places. First, at the variable's save: when submit_coding is accepted for a variable whose GLD schema page declares benchmark rows, and the cache file exists, and the sibling cards its measures need are present, the code computes ours and attaches the block before the card is saved. Second, a code sweep at section completion fills the holes (cards saved before their dependencies existed) and refreshes stale blocks (the cache changed, or a dependency card changed). The GEO run proved the pieces work when driven by hand (a side script); this build makes the pipeline do it.

THE PIECES THAT EXIST (benchmarks.py): page_rows(var_page) reads the declaration; cache_path + read_cache find the cache; ours_numbers(frame, weight_col, rows) computes the weighted ours from a frame carrying the harmonized columns; attach_benchmark(card, cache, rows_mapping) attaches and flags breaches; revisions.save_current accepts the benchmark member.

WHAT TO BUILD:
1. A helper in benchmarks.py: attach_if_declared(card, survey_dir, cards_dir, frame) -> (card, status). status is one of "attached", "no_declaration", "no_cache", "missing_columns" (with the missing names). It resolves the card's GLD page from the survey's schema folder path... the schema folder is not stored on the card; take gld_schema as an argument instead (the caller has it). The frame is the session's execution frame, which under option b already carries the replayed pending cards' columns; the weight column resolves through the weight card when present (execution variable), else "missing_columns" names weight.
2. THE VARIABLE SAVE HOOK (variable_agent.py): after submit_coding is accepted and before the card is saved, call attach_if_declared with the session's frame. "attached" puts the block and its breach flags on the card the agent's session RETURNS, so the closing answer the agent sees names the breaches (the agent may then add its own flag_reasons in no further turn; just make the dispatch answer sentence carry the breach count). Any other status lands as card["benchmark_status"] (a short code-written string) so the sweep and the reviewer know why the block is absent. No fetch happens here, ever: no cache file means "no_cache" and move on.
3. THE SWEEP (benchmarks.py + review.py): sweep_section(survey_dir, gld_schema, section) -> report. For every current card of the section that declares rows: attach when absent, refresh when stale. Stale means: the cache file's fingerprint differs from the one recorded on the block (record cache_sha256 on the block when attaching), or any card the measures depend on (lstatus, male, age, weight, the card's own variable) has a different card_sha256 than recorded (record a small upstream map on the block, mirroring the option-b receipts). The sweep builds its frame by replaying the current cards through the execution loader (the option-b loader already does this). Saves go through revisions.save_current. The review loop calls sweep_section when it OPENS a section (before showing the first card), prints one line when anything changed ("benchmarks: N attached, M refreshed"), and never blocks on a sweep error (one plain warning line, the loop continues).
4. The harmonize.py status screen's D6 line gains the per-card state: "benchmarks: fetched, on 5 of 5 declared cards" or "... 3 of 5 (2 pending sweep)". Derive from the current cards.

TESTS:
- The save hook: a fixture session for a declared variable with the cache fixture and sibling cards present ends with the block on the returned card and the breach count in the dispatch sentence; without the cache the card carries benchmark_status "no_cache"; with a missing sibling, "missing_columns" naming it.
- The sweep: a section with one hole and one stale block (change the cache fixture) ends with both fixed, the report counts them, and save_current holds them; an unrelated card is untouched (byte-identical).
- Staleness via a changed dependency card: change the lstatus fixture card, sweep refreshes the lstatus-dependent block.
- The review loop's scripted test shows the sweep line; a sweep error (unreadable cache) prints the warning and the loop continues.
- The status screen line, both states.
- The full suite green.
`

phase('Build')
let feedback = ''
let build = null
for (let round = 1; round <= 3; round++) {
  build = await agent(`You are the builder wiring the benchmark attach into the pipeline.
${RULES}
${DESIGN}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Read benchmarks.py (the pieces), variable_agent.py (submit_coding acceptance and the card save), execution_context.py (the option-b replay), review.py (section opening), revisions.py (save_current), harmonize.py (D6). Build, run the new tests and the full suite.
Return: what you built, the test tail, declared test changes, open questions.`, {
    label: `build:round${round}`, phase: 'Build',
    schema: { type: 'object', properties: {
      summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
      test_output_tail: { type: 'string' }, declared_test_changes: { type: 'string' },
      open_questions: { type: 'string' } }, required: ['summary', 'files_changed', 'test_output_tail'] } })
  if (!build) throw new Error('builder died')

  const check = await agent(`You are the checker for the benchmark attach wiring in /Users/angelosantos/Downloads/gld-harmonization-fixes (branch fix/harmonization-integration, base abf941d). Distrust the claim; verify by running.
${RULES}
${DESIGN}
BUILDER CLAIM:\n${JSON.stringify(build)}
Duties, proven by execution:
1. Full suite green.
2. Red-proof the no-fetch rule: sabotage attach_if_declared to call the network opener when the cache is missing, and confirm a test (socket guard or fake-opener assertion) goes red, restore, green.
3. Red-proof staleness: sabotage the sweep to skip the cache-fingerprint check, confirm a test goes red, restore, green.
4. Hand-prove on the REAL GEO scratch survey (/private/tmp/claude-501/-Users-angelosantos-Downloads/9c95aadc-feeb-4bc5-8c03-3b25a805b5ea/scratchpad/GEO_2024_LFS, which has 176 cards, the cache, and blocks already attached by the earlier side script): run sweep_section for LAB and paste the report; it must refresh or keep the five declared cards without corrupting them (spot-read lstatus's block after).
5. Prove the unrelated-card safety: byte-compare an undeclared card before and after the sweep.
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