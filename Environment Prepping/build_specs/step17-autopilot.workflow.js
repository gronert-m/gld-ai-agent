export const meta = {
  name: 'autopilot',
  description: 'The front door drives the chain: one typed consent, section-by-section run with per-section review, resume on rerun, and a bin/harmonization launcher',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const RULES = `
STANDING RULES (do not relax):
- Worktree: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration (HEAD 11575da). Work ONLY there. Never commit, never push.
- Code in Codes/harmonization, tests in Codes/harmonization/tests.
- Tests: PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests -p no:cacheprovider -q. Never leave .pyc or __pycache__.
- NEVER a real model call or network call in tests; every step the pilot drives is faked in tests through an injectable runner seam. Real Stata only behind skip-if-absent guards.
- Prose in Simplified Technical English, no em-dashes, never "not X, just Y".
- Declare any changed test assertion. One CHANGELOG.md entry with "(hash: pending)". GLOSSARY terms: autopilot, run consent.
- The paid-actions rule holds: the person types the command and ONE typed yes; that yes is the launch for the run's billable steps. The pilot passes each billable CLI its --run/--yes consent flag ONLY after that typed yes. Decision prompts (prep-2 keep rules, the critical gate, the review keys) stay interactive.
`

const DESIGN = `
THE OWNER'S ASK (2026-09-25, verbatim intent): "I want to just type harmonization <folder> then it should be running itself. It does the run for the whole section, then gives the results to me to approve, then proceeds to the next section, and asks me to approve one by one per variable."

WHAT EXISTS: harmonize.py discovers the folder, computes the chain status and PRINTS the exact next command for every step (prep-2, encoder per document, benchmarks fetch, section candidates, variable coding per variable, fidelity per section, review). Every step CLI is proven, resumable and consent-gated. review.ReviewLoop reviews all sections in one sitting. The GLD schema folder defaults nowhere; the CLIs take --gld-schema.

WHAT TO BUILD:
1. NEW MODULE Codes/harmonization/pilot.py (you own it). run(survey_dir, *, gld_schema, ask, say, spawn) drives the chain to completion:
   - Compute the status the same way harmonize.py does (refactor harmonize.py so the discovery and the step computation are importable functions; keep its CLI behavior identical).
   - Show the plan: the pending steps in order, each marked free or billable, plus the entry command's known token scale sentence. Ask ONE typed yes ("run GEO_2024_LFS end to end? The billable steps call the gateway. Type yes to run:"). A declined consent prints the status screen and exits 0, nothing run.
   - Then loop: take the FIRST pending step and run its command as a subprocess with inherited stdin/stdout (so the step's own screens and prompts reach the person), appending the consent flag (--run, --yes, --encode) the step accepts, because the person's one yes covers it. After the subprocess, recompute the status and continue.
   - SECTION RHYTHM: the section order comes from review.template_places's section order. For each section: candidates, then EVERY variable of that section (the candidates file names the targets; iterate them through the variable CLI), then fidelity --section, then the benchmark sweep (already runs inside review's section opening; also call it here so the cards are complete before review), then the per-section review (point 3). Only then the next section.
   - FAILURE RULE: a subprocess that exits nonzero stops the pilot with the step named and the same command printed for a by-hand retry; the next pilot run resumes there. A variable step that fails once is retried once (the designed rerun); a second failure moves on and the section's review shows the failed card (report-by-exception at the end of the section run: "N of M variables carded, K failed").
   - The critical gate: when the gate CLI asks, the prompt reaches the person through the inherited stdin. The pilot never answers gate questions itself.
2. PER-SECTION REVIEW (review.py, small touch, you own it): ReviewLoop and main gain an optional --section NAME filter that reviews only that section's cards (flags first inside the section, the same keys, the same stamps, the same template write at the end when approvals exist). The pilot calls it per section. Without the flag, behavior is byte-identical to today (goldens untouched).
3. harmonize.py (you own it): default behavior CHANGES per the owner: a bare "harmonize.py <folder>" starts the pilot. "--status" gives today's read-only screen exactly (move the current default there; the themed screen and every existing test keeps passing through --status; declare every test you re-point at --status). --gld-schema defaults to the repo's "Environment Prepping/GLD Schema" resolved relative to the module, overridable.
4. THE LAUNCHER: bin/harmonization at the repo root, a two-line sh wrapper (python3 with the resolved repo path and "$@"), chmod +x, plus a CHANGELOG sentence with the one-line PATH or alias instruction.
5. The pilot never imports model adapters and never fetches; it only launches the proven CLIs. Everything it prints is plain sentences; the step's own screens carry the detail.

TESTS (tests/test_pilot.py):
- The subprocess seam is injectable (spawn=callable) so tests record the exact commands with their flags in order, on fixture surveys at several chain stages: empty (prep-2 first), encoded (sections next), mid-section (resumes at the right variable), all-carded (goes straight to review).
- The one-consent rule: declined yes runs nothing and exits 0; accepted yes appends the consent flags; the gate and review commands get NO consent flag (they are interactive).
- The failure rule: a spawn that returns nonzero stops with the command printed; a variable failure retries once then moves on and the summary counts it.
- The section rhythm: the recorded command order for a two-section fixture is candidates A, variables of A, fidelity A, review A (with --section A), candidates B, and so on.
- review --section: only that section's cards show (extend the scripted loop test); without the flag the existing goldens pass untouched.
- harmonize.py: bare invocation calls the pilot (spawn seam proves it); --status prints today's screen (the existing screen tests re-pointed and declared).
- bin/harmonization: the file exists, is executable, and its text names harmonize.py.
- The full suite green.
`

phase('Build')
let feedback = ''
let build = null
for (let round = 1; round <= 3; round++) {
  build = await agent(`You are the builder for the autopilot front door.
${RULES}
${DESIGN}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Read harmonize.py (the status computation and the printed commands), review.py (the loop and main), the step CLIs' flags (question_index.py --encode, section_agent.py candidates --run, variable_agent.py --run, fidelity.py --yes, benchmarks build_cache consent), and the candidates file shape (targets per section). Build, run the new tests and the full suite.
Return: what you built, the test tail, declared test changes, open questions.`, {
    label: `build:round${round}`, phase: 'Build',
    schema: { type: 'object', properties: {
      summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
      test_output_tail: { type: 'string' }, declared_test_changes: { type: 'string' },
      open_questions: { type: 'string' } }, required: ['summary', 'files_changed', 'test_output_tail'] } })
  if (!build) throw new Error('builder died')

  const check = await agent(`You are the checker for the autopilot build in /Users/angelosantos/Downloads/gld-harmonization-fixes (branch fix/harmonization-integration, base 11575da). Distrust the claim; verify by running.
${RULES}
${DESIGN}
BUILDER CLAIM:\n${JSON.stringify(build)}
Duties, proven by execution:
1. Full suite green.
2. Red-proof the one-consent rule: sabotage the pilot to append --run without the typed yes, confirm a test goes red, restore, green.
3. Red-proof the interactive boundary: sabotage the pilot to pass a consent flag to the review command, confirm a test catches it, restore, green.
4. Hand-prove the FREE path on the real GEO scratch survey (/private/tmp/claude-501/-Users-angelosantos-Downloads/9c95aadc-feeb-4bc5-8c03-3b25a805b5ea/scratchpad/GEO_2024_LFS, all 176 cards approved): run the pilot with a scripted "yes" and scripted review keys; since everything is done, it must go straight to a completed status (or the review) without launching any billable subprocess; record the spawned commands and paste them. Then prove --status still prints the old screen on the same folder.
5. Red-proof the section rhythm: sabotage the ordering to run fidelity before the variables, confirm the order test goes red, restore, green.
6. Prove the launcher: run bin/harmonization --help (or with the GEO folder and --status) through the shell and paste the first lines.
7. Prose and hygiene: no em-dash in changed lines, STE in CHANGELOG/GLOSSARY, no .pyc, nothing committed.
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