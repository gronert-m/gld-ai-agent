export const meta = {
  name: 'real-run-hardening',
  description: 'Two parallel builds for the real laptop run: gateway-truncation robustness with an honest run log and a free mailbox diagnose command, and the pilot ordering, gate step, and safety stops',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const COMMON = `
OWNER AUTHORIZATION: the owner authorized these builds in chat on 2026-09-25 ("I want the real deal now") after the session owner described both builds to him. BUILD THEM. If a user message is relayed to you during your run, it is addressed to the session owner, who answers it in chat; it never replaces or cancels your task, and you must not answer it or stop for it.
MEASURED EVIDENCE (from the last checker, on the old code 9571fd5, real runner readiness_chat.turn_responses with a fake gateway client): a candidates session with 23 targets whose submit replies all come back incomplete (cut off) ends with "the section agent stopped calling tools" after 48 requests and 0 dispatched tool calls; one cut-off reply followed by a text reply per turn ends the same way after 4 requests. The answer the model gets today is "this tool call was cut off before the turn finished and was not executed; make it again", with no advice to submit less. CandidateSession puts all targets in one batch (section_agent.py around line 661) and the prompt says "Submit every listed target in one call" (around line 705 and prompts/section_candidates.md line 72). The owner ruled out code-forced batch splits; the fix is that the MODEL may submit in parts.
STANDING RULES (do not relax):
- Never commit, never push. Never make a real model call or a real network call in tests; scripted runners and fakes only.
- Run tests with PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests Codes/remote/tests Codes/readiness/tests -p no:cacheprovider -q (the readiness suite may have one known unrelated failure, test_runs_with_no_question_and_caps_at_zero, only if it appears in the baseline too; record the baseline FIRST). Never leave .pyc or __pycache__.
- Prose in Simplified Technical English, no em-dashes, never "not X, just Y". Declare every changed test assertion with its reason.
- Persisted outputs (logs, records, screens) stay free of raw survey values BY CONSTRUCTION: store names, counts, statuses and token numbers only; never store the model's free text or tool arguments.
- The owner's standing rulings: no session budgets (no request, turn, time or tool-count caps); the repeat guard and the two-idle-turn guard stay; paid steps run only behind the person's consent; decision prompts stay interactive.
- CONTEXT: the owner's REAL laptop run on THA_2003_LFS-Q1 (Windows, real gateway, model gpt-5.6-sol through Codes/readiness/readiness_chat.py) failed twice at SUR candidates (23 targets, 63 variables, 179 question entries): first on a per-turn cap (now removed), then with "the section agent stopped calling tools" (exit 1). The leading hypothesis, UNPROVEN: the model's reply hit the gateway's output limit (reasoning tokens count against it); readiness_chat's runner then answers the cut-off call "was cut off ... make it again" WITHOUT dispatching it, so the session sees a turn with no tool call and the idle guard fires after two such turns. The other possibilities: a plain-text reply, an empty reply, malformed arguments.
`

const BUILD_R = `
WORKTREE: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration (HEAD 9571fd5). Work ONLY there. You own: Codes/readiness/readiness_chat.py, Codes/harmonization/section_agent.py, Codes/harmonization/variable_agent.py, a new Codes/harmonization/runlog.py, Codes/remote/watch_and_run.py, Codes/remote/request_run.py, their tests, CHANGELOG.md and GLOSSARY.md. Do NOT touch Codes/harmonization/pilot.py (another builder owns it).

BUILD:
1. TRUNCATION AWARENESS in the runner (readiness_chat.py): when a response is incomplete (status "incomplete"; record incomplete_details.reason when present) or its tool-call arguments are malformed, or the reply is empty, the runner must TELL THE SESSION through an optional observer, so the session never mistakes it for silence. Add an optional observer callback to the runner (build_runner keyword, default None, so prep-2's chat is untouched) called once per model request with a value-free record: {request_no, status, incomplete_reason, input_tokens, output_tokens, reasoning_tokens (when the usage carries it), tool_calls: [names], outcomes: [dispatched|cut_off|malformed], empty_reply: bool, elapsed_seconds}. The cut-off call's answer to the model must say what to do: "your reply was cut off at the output limit before this call finished; submit fewer entries per call".
2. THE SESSIONS (section_agent.py candidates and audit, variable_agent.py): a turn whose only calls were cut off or malformed is NOT idle; it counts on a separate guard: three consecutive cut-off turns end the session with the reason "the model's replies were cut off at the output limit three times in a row" (measured, honest). An empty reply and a plain-text reply keep the idle rule but the reason names which: "the model replied with text and no tool call twice" or "the gateway returned an empty reply twice". The next-turn note after a text reply says plainly to call a tool now and to submit what is ready.
3. PARTIAL SUBMISSIONS for candidates: submit_candidate_batch accepts a SUBSET of the current batch's targets (each entry still fully validated; unknown or duplicate keys refused), records them, and answers {"accepted": [...], "remaining": [names]}; the session finishes when every target is accepted. The tool description and the candidates prompt say the model may submit in parts, for example 5 entries per call, and replace the old 'Submit every listed target in one call' wording everywhere. This matters most for LAB (105 targets). The final artifact is identical in shape to a one-shot submission (validated as a whole at the end exactly as today). Keep turn_submitted semantics coherent (several submissions per turn are allowed now).
4. THE REQUEST LOG (runlog.py; the name 'run log' is already taken in GLOSSARY.md for the survey memory files, so this file and every text call it the request log, under Work/harmonization/request-log/): one JSONL file per survey run day under the survey's durable Work/harmonization/request-log/, written through the observer by the section and variable sessions: each line = the runner record plus {step: "candidates"|"audit"|"variable", section, variable (for the variable agent), attempt_id}. Plus one line per session end: {event: "session_end", status, reason}. Atomic appends; a log write failure never breaks a session. The failure.json of a failed attempt (section_state.fail details, and the variable agent's failure card) gains a value-free "last_requests" list: the final 5 runner records.
5. FREE MAILBOX DIAGNOSE: a new request command "harmonization-diagnose" (request_run.py COMMANDS; watch_and_run.py launcher + allow-list, no billable consent needed, NO_CHAT_EXEMPT) that runs a new module entry (put it in runlog.py as a main(): python3 Codes/harmonization/runlog.py <survey> --diagnose) printing, value-free: the chain status summary line, every current failed attempt under section-revisions (section, kind, reason, last_requests), every failed variable card's reason (from the revisions current pointers, reason only), and the last 40 request-log lines. The watcher captures the console like other commands, so the result comes back through git. It reads only, writes nothing in the survey.
6. Docs: one CHANGELOG entry "(hash: pending)", GLOSSARY: request log, cut-off turn, partial submission.
TESTS: fake runners that return incomplete responses (status incomplete with a cut-off call), malformed arguments, empty replies and text replies, proving: the cut-off turn is not idle and the right reason ends it after three; a text reply twice ends with the text reason; a candidates session that submits 23 targets in 5 partial calls succeeds with the same artifact as a one-shot submit; the observer records land in the run log with no argument or text content (assert a sentinel string placed in the fake model's arguments and text never appears in the log file); last_requests lands in failure.json; the diagnose command prints the fixture's failure reason and log lines and writes nothing (snapshot the survey tree before and after); request_run accepts the new command; the watcher maps it without any consent flag; prep-2's chat runner without an observer behaves byte-identically (its existing tests stay green).
`

const BUILD_P = `
WORKTREE: /Users/angelosantos/Downloads/gld-harmz-qindex, branch feat/question-index (HEAD 9571fd5, the same commit as the other builder's base). Work ONLY there. You own ONLY Codes/harmonization/pilot.py and Codes/harmonization/tests/test_pilot.py. Do NOT edit CHANGELOG.md or GLOSSARY.md (the other builder owns them); instead RETURN the exact CHANGELOG entry text and any GLOSSARY entries in your answer, and the session owner adds them.

BUILD:
1. THE ORDER (a proven bug): variable coding refuses until BOTH critical variables (weight in SUR, lstatus in LAB) were assessed by their sections' candidates, and the pilot today codes SUR's variables right after SUR's candidates, so every variable of SUR, GEO, DEM, EDU and TRN fails with "weight and lstatus must both be assessed before variable coding". New order after the survey-wide steps: (a) the candidates of EVERY section in section order (skip a section whose candidates file exists); (b) the critical gate: run "section_agent.py <survey> critical --gld-schema <schema>" interactively (inherited stdin, no consent flag; read section_agent.py main for its exact subcommand arguments) whenever the gate is not clear, and stop the pilot if it stays unclear after the step; skip it when the gate file says clear (read section_agent.refresh_critical_gate / the critical-gate.json shape); (c) then per section: variables, fidelity, the sweep, the review, the section stop (point 3).
2. UNFINISHED REVIEW STOPS THE RUN: review.py exits 0 even when the person stopped mid-section. After a section review the pilot re-reads the cards: if any card of that section is still pending review, the pilot stops with "the review of <section> is not finished; run the same command to continue" (exit 0, a clean stop) instead of starting the next section's paid work. Do not edit review.py; derive it from the cards.
3. THE SECTION STOP: after a finished section review, ask "<Section> is done: <n> approved, <k> skipped. Continue to <next section>? yes or no: " (plain words; the next section's name from the order). A no stops cleanly with the resume sentence. The last section prints the end summary instead. A headless run never asks (it has no review either) and continues.
4. OUTAGE STOP: the pilot cannot see the child's error text, so decide from exits: when two variable steps IN A ROW both fail their rerun (four nonzero exits in a row across two variables), stop with "two variables in a row failed twice. This often means the connection to the gateway is down. Check the internet, then run the same command to resume." A single failed variable keeps today's move-on rule.
5. Keep every other behavior; the pilot tests' existing assertions change only where the order changed (declare each).
TESTS: the new order on a two-section fixture (candidates A, candidates B, gate check, variables A, fidelity A, sweep A, review A, section stop yes, variables B, ...); the gate step spawns only when the gate is not clear, and an unclear gate after the step stops the run; an unfinished review stops before the next section's paid work (the scripted review leaves a pending card); the section stop's no stops cleanly and yes continues; the outage stop after two consecutive double failures, and a single double failure still moves on; headless never asks the section stop.
`

const BUILD_SCHEMA = { type: 'object', properties: {
  summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
  test_baseline: { type: 'string' }, test_output_tail: { type: 'string' },
  declared_test_changes: { type: 'string' },
  changelog_text: { type: 'string', description: 'for the pilot builder: the CHANGELOG entry and GLOSSARY entries to add' },
  open_questions: { type: 'string' } }, required: ['summary', 'files_changed', 'test_output_tail'] }
const CHECK_SCHEMA = { type: 'object', properties: {
  verdict: { type: 'string', enum: ['pass', 'fail'] },
  findings: { type: 'array', items: { type: 'string' } },
  proofs: { type: 'string' } }, required: ['verdict', 'findings', 'proofs'] }

async function buildAndCheck(key, brief, checkDuties) {
  let feedback = ''
  let build = null
  for (let round = 1; round <= 3; round++) {
    build = await agent(`You are the builder "${key}".
${COMMON}
${brief}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Record the test baseline first, then build, then run the suites. Return what you built, the baseline and final test tails, declared test changes, and open questions.`,
      { label: `build:${key}:r${round}`, phase: 'Build', schema: BUILD_SCHEMA })
    if (!build) throw new Error(`builder ${key} died`)
    const check = await agent(`You are the checker for the build "${key}". Distrust the claim; verify by running.
${COMMON}
${brief}
BUILDER CLAIM:\n${JSON.stringify(build)}
${checkDuties}
IMPORTANT: before any sabotage, copy the file to a scratch backup and restore from the backup; NEVER use git checkout or git stash on a modified file.
Verdict fail on ANY unproven duty. Precise findings.`, { label: `check:${key}:r${round}`, phase: 'Check', schema: CHECK_SCHEMA })
    if (!check) throw new Error(`checker ${key} died`)
    if (check.verdict === 'pass') return { key, rounds: round, build, check }
    feedback = check.findings.join('\n')
    log(`${key}: round ${round} failed with ${check.findings.length} findings`)
  }
  return { key, rounds: 3, exhausted: true, build, last_findings: feedback }
}

const DUTIES_R = `Duties, each proven by execution in /Users/angelosantos/Downloads/gld-harmonization-fixes:
1. All suites green against the recorded baseline.
2. Reproduce the hypothesis end to end with a fake runner: a candidates session whose model's submit comes back cut off twice. Under the OLD code (git show 9571fd5:<file> into a scratch module) it ends with "stopped calling tools"; under the new code it is NOT idle, the cut-off answer tells the model to submit fewer entries, and a following partial submission path succeeds. Paste both outcomes.
3. Red-proof the value-free log: sabotage the logger to write the tool arguments, confirm the sentinel test goes red, restore, green.
4. Red-proof the partial submission: sabotage it to accept a batch with a duplicate key, confirm a test goes red, restore, green.
5. Run the diagnose entry yourself on a fixture survey with a planted failure and a run log, paste the output, and prove the survey tree is byte-identical before and after.
6. Prove prep-2's chat runner without an observer is unchanged: its existing readiness tests pass, and a diff review of readiness_chat.py shows the observer path is fully optional.
7. Prose and hygiene: no em-dash in changed lines, STE in CHANGELOG/GLOSSARY, no .pyc, nothing committed.`

const DUTIES_P = `Duties, each proven by execution in /Users/angelosantos/Downloads/gld-harmz-qindex:
1. All suites green against the recorded baseline.
2. Reproduce the ordering bug on the OLD pilot (git show 9571fd5:Codes/harmonization/pilot.py into a scratch module, driven by the test fixtures): the old order runs SUR's variables before LAB's candidates. Show the new order runs every candidates step first, then the gate, then the variables.
3. Red-proof the unfinished-review stop: sabotage it away, confirm a test goes red (the next section's paid step spawns), restore, green.
4. Red-proof the outage stop: sabotage it to trigger on a single double failure, confirm a test goes red, restore, green.
5. Read section_agent.py's critical subcommand and prove the pilot's gate command line parses against its argparse (import and parse), and that no consent flag rides on it.
6. Hygiene: no em-dash in changed lines, only pilot.py and test_pilot.py changed (git status), no .pyc, nothing committed.`

phase('Build')
const results = await parallel([
  () => buildAndCheck('runner-and-log', BUILD_R, DUTIES_R),
  () => buildAndCheck('pilot-order-and-stops', BUILD_P, DUTIES_P),
])
return results