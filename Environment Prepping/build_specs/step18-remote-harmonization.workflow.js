export const meta = {
  name: 'remote-harmonization',
  description: 'Run harmonization through the mailbox: a headless pilot mode, the request and watcher allow-list entry, and the results write-back',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const RULES = `
STANDING RULES (do not relax):
- Worktree: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration (HEAD 3761179). Work ONLY there. Never commit, never push.
- Code in Codes/harmonization and Codes/remote; tests in each package's tests folder. Run BOTH:
  PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests Codes/remote/tests -p no:cacheprovider -q. Never leave .pyc or __pycache__.
- NEVER a real model call or network call in tests; git operations in remote tests follow that package's existing local-fixture-repo idiom (read its tests first).
- Prose in Simplified Technical English, no em-dashes, never "not X, just Y".
- Declare any changed test assertion. One CHANGELOG.md entry with "(hash: pending)". GLOSSARY terms: headless run, remote harmonization.
- CONSENT DOCTRINE: a requested run has no keyboard. The request file records the consents; the watcher passes them on; an interactive question that nobody answered DECLINES its action. Paid steps run ONLY when the request recorded --allow-billable harmonization. The review keys are a person's act and never run remotely.
`

const DESIGN = `
THE OWNER'S ASK (2026-09-25): he triggers runs through the git mailbox (Codes/remote/request_run.py writes runs/requests/, the laptop's watch_and_run.py pulls every minute, runs, pushes runs/results/<id>/ back). He wants harmonization to run that way too: request from anywhere, the laptop drives the chain, and the cards wait for his review.

WHAT TO BUILD:
1. PILOT HEADLESS MODE (Codes/harmonization/pilot.py, you own it): a headless=True argument (CLI flag --headless on harmonize.py, plus --allow-billable yes/no knowledge passed as consent_recorded=True/False).
   - headless with consent_recorded=True: the plan prints, no question is asked, and the run proceeds exactly as after a typed yes, EXCEPT the per-section review is skipped: after fidelity and the sweep, the section reports "<section>: N cards pending review" and the pilot moves to the next section. At the end it prints the review instruction: the exact command to review on the laptop.
   - headless with consent_recorded=False: the free steps run (prep-2 entry is free at its door, the context CLIs, the fetch), and the run STOPS at the first billable step with the sentence naming the missing consent ("the request recorded no billable consent; the encoder is billable. Nothing billable was run.").
   - Ctrl-C semantics unchanged; resume works the same.
2. THE REQUEST SIDE (Codes/remote/request_run.py, you own it): "harmonization" joins COMMANDS. --allow-billable gains the label "harmonization" with a docstring sentence saying what it admits (the encoder pages to the gateway, the section and variable model calls). The request file shape follows the existing convention.
3. THE WATCHER SIDE (Codes/remote/watch_and_run.py, you own it): "harmonization" maps to the front door command line with --headless, plus the consent flag derived from the request's recorded allow-billable labels. The console capture and the results push follow the existing path untouched. The watcher's own allow-list check covers the new command.
4. RESULTS: whatever the pilot prints lands in the captured console output like every other run; additionally the watcher copies the survey's chain-status render (the --status screen, plain) into the result folder as status.txt at the end, so the mailbox reader sees where the chain stands without opening the survey.
5. Docs: request_run.py's module docstring gains the harmonization example; CHANGELOG explains the flow in the owner's words ("request from the chat machine, the laptop runs, the cards wait for review").

TESTS:
- pilot headless with consent: no ask call happens, the review command is absent from the spawned list, the pending-review counts and the closing review instruction print (extend test_pilot.py with a Headless class using the existing fixtures).
- pilot headless without consent: stops before the first billable step, names it, exit 0 (a clean stop, the mailbox result must not read as a crash) with the free steps run.
- request_run accepts --command harmonization and records the billable label; refuses an unknown label as today.
- watch_and_run maps the command with the flags; the consent flag appears ONLY when the request recorded the label (both directions tested through the package's existing fixture-repo idiom).
- status.txt lands in the result folder (fixture run).
- Both suites green.
`

phase('Build')
let feedback = ''
let build = null
for (let round = 1; round <= 3; round++) {
  build = await agent(`You are the builder for remote harmonization through the mailbox.
${RULES}
${DESIGN}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Read Codes/remote/request_run.py and watch_and_run.py end to end (the request shape, the allow-list enforcement, the console capture, the results push, the tests' fixture-repo idiom), then pilot.py and harmonize.py. Build, run both suites.
Return: what you built, the test tail, declared test changes, open questions.`, {
    label: `build:round${round}`, phase: 'Build',
    schema: { type: 'object', properties: {
      summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
      test_output_tail: { type: 'string' }, declared_test_changes: { type: 'string' },
      open_questions: { type: 'string' } }, required: ['summary', 'files_changed', 'test_output_tail'] } })
  if (!build) throw new Error('builder died')

  const check = await agent(`You are the checker for the remote harmonization build in /Users/angelosantos/Downloads/gld-harmonization-fixes (branch fix/harmonization-integration, base 3761179). Distrust the claim; verify by running.
${RULES}
${DESIGN}
BUILDER CLAIM:\n${JSON.stringify(build)}
Duties, proven by execution:
1. Both suites green.
2. Red-proof the consent doctrine: sabotage the watcher to pass the billable consent flag without the recorded label, confirm a test goes red, restore, green.
3. Red-proof the no-review rule: sabotage the headless pilot to spawn the review command, confirm a test goes red, restore, green.
4. Hand-prove headless on the real GEO scratch survey (/private/tmp/claude-501/-Users-angelosantos-Downloads/9c95aadc-feeb-4bc5-8c03-3b25a805b5ea/scratchpad/GEO_2024_LFS, chain complete): harmonize.py --headless must print the complete-chain sentence and exit 0 without asking anything; paste the output.
5. Prove the request path end to end in a fixture repo: write a harmonization request with the billable label, run the watcher's dispatch on it (the package's test idiom), and show the command line it would run, with the consent flag present; then the same without the label, flag absent.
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