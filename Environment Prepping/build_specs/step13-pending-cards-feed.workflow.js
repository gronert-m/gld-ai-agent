export const meta = {
  name: 'pending-cards-feed',
  description: 'Option b: pending cards feed the coding session frame, with revision receipts on every upstream card a block uses',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const RULES = `
STANDING RULES (do not relax):
- Worktree: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration (HEAD dd8b5fd). Work ONLY there. Never commit, never push.
- Code in Codes/harmonization, tests in Codes/harmonization/tests.
- Tests: PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests -p no:cacheprovider -q. Never leave .pyc or __pycache__.
- NEVER a real model call or network call in tests. Real Stata only behind skip-if-absent guards.
- Prose in Simplified Technical English, no em-dashes, never "not X, just Y".
- Declare any changed test assertion with the reason. One CHANGELOG.md entry with "(hash: pending)". GLOSSARY term: upstream receipt.
`

const DESIGN = `
THE OWNER'S RULING (2026-09-24, option b): during variable coding, the session frame carries the outputs of the CURRENT SAVED cards, pending review included, so a block may write "if lstatus == 1" while lstatus still waits for approval. Approval still gates the template: template_builder keeps its approved-only rule untouched.

TODAY'S BEHAVIOR: execution_context replays only APPROVED cards into the frame (find the exact spot: the loader that applies earlier cards' blocks before a session). On the GEO 2024 run, empstat's block was refused with "the variable lstatus does not exist" because every card was pending, and the agents inlined the raw rule instead.

WHAT TO BUILD:
1. execution_context (you own it): the replay takes every CURRENT card from revisions.load_current whose state is not failed/retired/skipped, pending included, in review.template_places order (the stable template order; import the order helper the way template_builder does). A card whose block the engine refuses during replay is skipped with its variable noted, and the session still starts; the note reaches the session as context, so the agent knows that upstream column is absent.
2. UPSTREAM RECEIPTS: when a session's accepted coding answer names upstream GLD variables (logic.depends_on, plus any GLD variable name its stata_block actually references from the replayed set; measure the block, do not trust depends_on alone), the saved card records, per upstream variable, the upstream card's revision hash (the card_sha256 revisions already tracks). Member name: "upstream" on the card, {variable: sha256}. The card schema gains this optional code-written member if the schema refuses unknown members.
3. STALENESS: a helper stale_upstreams(card, cards_dir) returns the upstream variables whose current card hash no longer matches the receipt. review.py surfaces it: the card screen's CHECKER area gains one yellow line "FLAG (upstream): <variable> changed after this card was coded" when stale (through the existing flag machinery so the FLAG key row appears), and the resume banner counts stale cards. Approving a stale card stays possible (the approve key already overrides open flags).
4. fidelity.py already runs blocks in dependency order against the assembled data; confirm it works with pending-card dependencies (its ordering uses the cards, not the review state) and add a test if none covers a pending upstream.

TESTS (extend the right test files):
- A pending lstatus card plus an empstat block "replace empstat = 1 if lstatus == 1": the session frame carries lstatus, the block runs, the saved empstat card's upstream member records lstatus's current hash.
- The template still withholds pending cards (template_builder tests must stay green and one test proves the combination: pending upstream feeds coding, approved-only feeds the template).
- Staleness: change the lstatus card through a new attempt, then stale_upstreams names lstatus on the empstat card, and the review screen shows the upstream flag line (extend the review-loop scripted test).
- A refused replay block: the session still starts and the refusal note names the variable.
- The full suite passes.
`

phase('Build')
let feedback = ''
let build = null
for (let round = 1; round <= 3; round++) {
  build = await agent(`You are the builder for option b: pending cards feed the coding session frame, with upstream revision receipts.
${RULES}
${DESIGN}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Read execution_context.py (the card replay), revisions.py (card_sha256, load_current), review.py (flags machinery, resume banner), variable_agent.py (where the accepted answer becomes the card), template_builder.py and fidelity.py. Build, run the new tests and the full suite.
Return: what you built, the test command with tail output, declared test changes, open questions.`, {
    label: `build:round${round}`, phase: 'Build',
    schema: { type: 'object', properties: {
      summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
      test_output_tail: { type: 'string' }, declared_test_changes: { type: 'string' },
      open_questions: { type: 'string' } }, required: ['summary', 'files_changed', 'test_output_tail'] } })
  if (!build) throw new Error('builder died')

  const check = await agent(`You are the checker for the option-b build in /Users/angelosantos/Downloads/gld-harmonization-fixes (branch fix/harmonization-integration, base dd8b5fd). Distrust the claim below; verify by running.
${RULES}
${DESIGN}
BUILDER CLAIM:\n${JSON.stringify(build)}
Duties, proven by execution:
1. Full suite green (only test_runs_with_no_question_and_caps_at_zero may fail, if it appears).
2. Red-proof the receipt: sabotage the saver to skip the upstream member, confirm a test goes red, restore, green.
3. Red-proof the template boundary: sabotage template_builder to include a pending card and confirm its own tests still catch it (they exist from step 12), restore.
4. Hand-prove the flow on a fixture: pending lstatus + an empstat session whose block uses lstatus; show the session frame carries the column, the card carries the receipt, then change lstatus and show stale_upstreams plus the review screen's upstream flag line. Paste the outputs.
5. Prose and hygiene: no em-dash in changed lines, STE in CHANGELOG/GLOSSARY, no .pyc, nothing committed.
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