export const meta = {
  name: 'no-session-budgets',
  description: 'Remove the hidden session budgets from the section and variable agents and replace them with a repeat-call stuck guard',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const RULES = `
STANDING RULES (do not relax):
- Worktree: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration (HEAD 783a751). Work ONLY there. Never commit, never push.
- Code in Codes/harmonization, tests in Codes/harmonization/tests. Run:
  PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests Codes/remote/tests -p no:cacheprovider -q. Never leave .pyc or __pycache__.
- NEVER a real model call or network call in tests; scripted runners only.
- Prose in Simplified Technical English, no em-dashes, never "not X, just Y".
- Declare EVERY changed test assertion with its reason. One CHANGELOG.md entry with "(hash: pending)". GLOSSARY term: repeat guard (and revise any glossary entry that describes the removed caps).
`

const DESIGN = `
THE FAULT (owner's laptop, THA_2003_LFS-Q1, a REAL billable run, 2026-09-25): the section agent's candidates session for SUR (23 targets, 63 variables, 179 question entries) failed with "the tool calls per turn budget of 8 is spent", and the pilot stopped. The model was doing normal work: reading GLD target pages, more than 8 in one turn. The owner ruled on 2026-09-23 "I dont want budget in sessions"; the code kept count caps and labeled them "stuck-agent guards", but a count cap that normal work reaches is a budget.

THE OWNER'S RULE, applied to BOTH agents:
- Codes/harmonization/section_agent.py: remove MAX_TOOL_CALLS_PER_TURN as a fatal cap (candidates AND audit sessions), MAX_AUDIT_TOOL_CALLS, and the per-tool count caps MAX_PAGE_PULLS and MAX_MANUAL_PULLS (the tools then always answer). Remove every tool-description text that promises those caps (the model reads them), and the consent text line that already says no budget stays true.
- Codes/harmonization/variable_agent.py: remove MAX_REQUESTS, MAX_TURNS, MAX_SECONDS, MAX_TOOL_CALLS_PER_TURN as session limits, and the per-tool count caps (MAX_QUESTION_PULLS, MAX_TRY_BLOCKS, MAX_CROSSTABS, MAX_SEARCHES, MAX_MANUAL_READS). Keep MAX_SEARCH_RESULTS (a result-size shape, not a budget) and FAULT_BOUNCES (a quality rule: a submission fault bounces once). Keep MAX_IDLE_TURNS in both agents: two turns with no tool call is the true "stuck" signal. The consent text "Budget: at most ..." line must go and the consent must say the session has no request, turn, or time budget (mirror the section agent's sentence). Remove the tool-description texts and the brief/system text that promise the caps (grep the prompts folder and brief.py too).
- runner.configure_limits calls: stop passing max_requests/deadline; keep should_stop.

THE REPLACEMENT STUCK GUARD (both agents), "the repeat guard": the session remembers each tool call as (name, canonical JSON of its arguments). The SAME call a second time answers with its cached answer prefixed by one sentence ("you asked this before; the answer is the same") and costs nothing new; the SAME call a THIRD time ends the session with the measured reason "the agent repeated the same call three times: <name>". Submit tools are exempt from caching (a resubmission after a fault is legitimate) but a byte-identical resubmission of an answer that was already refused counts toward the repeat guard. The guard never counts different calls.

TESTS: remove or re-point every test that asserted the removed caps (declare each), and add:
- a candidates session whose scripted model makes 30 distinct read_gld_variable calls in one turn and then submits: it succeeds (this is the THA fault reproduced with 23+ targets).
- a variable session that runs 10 try_block calls with different blocks and 8 turns and then submits: it succeeds.
- the repeat guard both directions in each agent: a repeat answers from cache with the sentence; the third repeat ends the session with the reason; distinct calls never trip it.
- the idle-turn guard still ends a silent session.
- the consent texts carry no "Budget: at most" line and do carry the no-budget sentence.
- the full suites green.
`

phase('Build')
let feedback = ''
let build = null
for (let round = 1; round <= 3; round++) {
  build = await agent(`You are the builder removing the hidden session budgets from the harmonization agents.
${RULES}
${DESIGN}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Read section_agent.py (both sessions, dispatch, the tool tables), variable_agent.py (the session, dispatch, run_variable_agent, consent_lines, tool schemas), brief.py and the prompts folder for cap promises, and every test that binds a cap. Build, run both suites.
Return: what you built, every removed cap and every removed promise text by file, the test tail, every declared test change with its reason, open questions.`, {
    label: `build:round${round}`, phase: 'Build',
    schema: { type: 'object', properties: {
      summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
      removed: { type: 'string' },
      test_output_tail: { type: 'string' }, declared_test_changes: { type: 'string' },
      open_questions: { type: 'string' } }, required: ['summary', 'files_changed', 'test_output_tail'] } })
  if (!build) throw new Error('builder died')

  const check = await agent(`You are the checker for the budget removal in /Users/angelosantos/Downloads/gld-harmonization-fixes (branch fix/harmonization-integration, base 783a751). Distrust the claim; verify by running.
${RULES}
${DESIGN}
BUILDER CLAIM:\n${JSON.stringify(build)}
Duties, proven by execution:
1. Both suites green.
2. Reproduce the THA fault's shape: a scripted candidates session with 23 targets whose model reads all 23 GLD pages in one turn, then submits. It must succeed. Paste the result. Then prove the OLD code (git stash is forbidden; use git show 783a751:Codes/harmonization/section_agent.py into a scratch module) fails that same script with the budget reason, so the test is a real regression test.
3. Red-proof the repeat guard: sabotage it to never fire, confirm a test goes red, restore, green.
4. grep the whole of Codes/harmonization (code, prompts, brief) for any remaining promise of a removed cap (words like "at most", "cap", "budget" near tool or session) and list every hit with a verdict.
5. Prose and hygiene: no em-dash in changed lines, STE in CHANGELOG/GLOSSARY, no .pyc, nothing committed.
IMPORTANT: when you sabotage and restore, copy the file to a scratch backup FIRST and restore from the backup; never use git checkout on a modified file (it discards the builder's uncommitted work).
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