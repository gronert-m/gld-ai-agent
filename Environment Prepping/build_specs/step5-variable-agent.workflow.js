// Historical build recipe. Current integration contracts: harmonization_block_design.md section 11
// and harmonization_build_plan.md. Original worktree/commit references below record build context.
export const meta = {
  name: 'harmz-variable-agent',
  description: 'Build step 5 of the harmonization block: the variable agent, a bounded model session per variable that classifies from facts, iterates its Stata block through the engine, and fills a validated variable card',
  phases: [
    { title: 'Build', detail: 'the session, the tools, the two-stage answer, the card handoff' },
    { title: 'Check', detail: 'one checker' },
    { title: 'Fix', detail: 'only when the checker blocks' },
  ],
}

const WT = '/Users/angelosantos/Downloads/gld-harmz-qindex'
const SP = '/private/tmp/claude-501/-Users-angelosantos-Downloads/9c95aadc-feeb-4bc5-8c03-3b25a805b5ea/scratchpad/varagent'

const SPEC = `
Worktree ${WT}, branch feat/question-index, HEAD da75a23, clean. It holds the harmonization block steps 1 to 4
(Codes/harmonization: question_index.py, the schemas, classification.py, card.py, brief.py, engine.py,
fidelity.py). No other build runs there. No commits, no pushes, NEVER a real model call and never a network call:
scripted fakes only, in the pattern of Codes/assembly/tests/agent_fakes.py. PYTHONDONTWRITEBYTECODE=1 and -p
no:cacheprovider. Plain complete sentences, Simplified Technical English, no em-dashes. Declare every changed test
assertion with the reason. Never commit .pyc or __pycache__. One CHANGELOG.md entry, new GLOSSARY.md terms. Scratch
work in ${SP}.

READ FIRST: "Environment Prepping/harmonization_block_design.md" sections 3 (the agents), 5 and 5.1 (retrieval and
the prompt anatomy), 8 and 8.1 (the cases, the transforms, the classification facts object). Also read
Codes/assembly/key_agent.py (THE PATTERN: the bounded session, the budgets, build_runner, the dispatch, the
scripted fakes) and Codes/harmonization/classification.py, card.py, brief.py and engine.py (the machinery this
agent drives; do not duplicate any of it).

WHAT STEP 5 IS. The variable agent: one fresh, bounded model session per GLD variable. Input: one brief from
brief.py. The session runs in two stages. Stage one, CLASSIFY: the agent submits the classification facts object;
code verifies the groundings (classification.verify_facts against the inventory and the question index), derives
the case (derive_case), checks VALID_PAIRS; a fault bounces back ONCE with the named fault, and a second fault
ends the session with the variable flagged for the person. Stage two, CODE: the agent iterates its Stata block
through the engine and submits the coding answer; code runs the block (engine.run_coding on the assembled frame),
fills numbers.engine (engine.card_numbers), builds the card (card.build_card) with the duty tables; a duty refusal
bounces back with the duty named, bounded; an accepted card is saved pending review. The model reasons; code
computes, verifies and never pre-selects.

INTEGRATION UPDATE: execution_context.py validates a completed approved assembly, its row key, source-column
mapping, current upstream approvals and crosswalk inventory. Both Python and fidelity use that same input.
At final submission evidence.py recomputes comparisons and transform duties from the final block; trial
statistics and model-authored numbers cannot certify different code. Imputation bounds need printed evidence.
Keep the original answer, measured receipts and input revision in provenance. Preserve flag_reasons as
agent_flags; checker defaults to not_run. revisions.py retires the prior current card as soon as a retry
starts, while retaining historical approvals. Setup/model failures publish a failed attempt. read_page
attaches actual PDF bytes through the transport. Request/deadline limits are checked before every HTTP send,
including failed/recovered attempts; hidden SDK retries are disabled for bounded sessions.

THE BUILD, new module Codes/harmonization/variable_agent.py:

1. THE SESSION, the key-agent idiom: a VariableSession object holding the brief, the reader and the frame, the
   budgets (named constants: requests, turns, tool calls per turn, seconds; modest, a variable is small), the
   spend bookkeeping, and the dispatch. The runner comes from the existing build_runner convention (provider
   "company" only); the tests inject scripted fakes that drive dispatch directly.
2. THE TOOLS, schema-forced, counts and metadata only, each with its cap:
   - submit_classification(facts): stage one's answer; runs verify_facts, derive_case, VALID_PAIRS; the answer
     names the derived case or the faults;
   - try_block(stata_block): the iteration loop; engine.run_coding on a scratch copy; returns the stats or the
     refusal with its line; never a raw value;
   - crosstab(a, b): engine.crosstab on the frame as the last try_block left it, for the B1 comparison and the I
     twins duties;
   - read_question(id) and read_page(page): from the question index and its one-page PDFs;
   - search_variables(words): a bounded lookup over the inventory's names and labels, metadata only;
   - read_manual(section?): the variable's GLD schema page, or a named section of it;
   - submit_coding(answer): stage two's answer, validated against coding-answer.schema.json, then the engine run,
     card_numbers, build_card; the answer names the acceptance or the refusal with the duty.
3. THE PROMPTS: the system text and the turn texts follow the brief's six blocks (brief.prompt_parts); the task
   text states the two stages, the subset the engine accepts, the flag rule (a flagged column needs its sentence)
   and the give-up rule: an agent that cannot ground a mapping says so through submit_classification's not_asked
   or absent facts rather than inventing one.
4. THE OUTCOME, run_variable_agent(brief, reader, runner, ...): returns and saves the card (state
   "pending_review"), the facts object stored on the card under provenance, the path of attempts (every
   try_block with its outcome in counts, the path idiom of the key agent) stored on the card so the review can
   show the whole argument; a session that ends without an accepted card saves a card with state "agent_failed"
   and the measured reason (the budget, the second fault, the model failure), never nothing. A small CLI for ONE
   variable behind a typed yes (BILLABLE, the pattern of the encoder), for the laptop trial.
5. TESTS, both directions, scripted fakes only, in Codes/harmonization/tests:
   - the happy path, case A: classify, one try_block, submit, the card lands pending_review with numbers filled
     and the path recorded;
   - case B1: the fake rebuilds, calls crosstab, and the comparison duty lands in case_evidence; the same fake
     without the comparison is refused with the duty named;
   - the grounding fault: a wrong quote bounces once with the fault named; a second fault ends with agent_failed
     and the reason;
   - the subset refusal: a try_block outside the engine's subset returns the line-named refusal to the agent, and
     the session survives it;
   - the budgets: a fake that loops runs out and the card says which budget;
   - the boundary: a planted raw value in the frame reaches no tool answer, no prompt text, no card field (the
     stats allow-list already proves most of this; assert it end to end here);
   - the give-up path: not_asked facts produce the case D or F card with gen x = . and the evidence, no coding
     stage tricks;
   - purity: the reader's cached frame is unchanged after a session; briefs and cards land under
     Work/harmonization with no drive alias.
6. Run python3 -m pytest Codes wba -q -p no:cacheprovider and paste the tail. The known failure is
   test_runs_with_no_question_and_caps_at_zero. Nothing existing may break.`

const SCHEMA = {
  type: 'object',
  properties: {
    files_written: { type: 'array', items: { type: 'string' } },
    design: { type: 'string' },
    system_prompt_excerpt: { type: 'string' },
    example_path: { type: 'string' },
    follow_ups: { type: 'array', items: { type: 'string' } },
    changed_assertions: { type: 'array', items: { type: 'string' } },
    test_output_tail: { type: 'string' },
    deviations: { type: 'array', items: { type: 'string' } },
  },
  required: ['files_written', 'design', 'system_prompt_excerpt', 'example_path', 'follow_ups', 'changed_assertions', 'test_output_tail', 'deviations'],
}
const VERDICT = { type: 'object', properties: {
  findings: { type: 'array', items: { type: 'string' } },
  blocking: { type: 'array', items: { type: 'string' } },
  evidence: { type: 'string' },
  verdict: { type: 'string', enum: ['commit', 'fix_first'] },
  required_fixes: { type: 'array', items: { type: 'string' } },
}, required: ['findings', 'blocking', 'evidence', 'verdict'] }

phase('Build')
let build = await agent(`${SPEC}

YOUR TASK: build it. Paste the system text's core rules in system_prompt_excerpt and, in example_path, the recorded
path of the scripted B1 fake as the card stores it.`,
  { label: 'build:variable-agent', phase: 'Build', schema: SCHEMA })

for (let round = 1; round <= 3; round++) {
  phase('Check')
  const verdict = await agent(`${SPEC}

The builder reported:
${JSON.stringify(build, null, 2)}

YOU ARE THE ONE CHECKER. Do not edit the worktree. Work in ${SP}/check, with your own fixture survey, your own
scripted fakes and your own planted sentinels, different from the builder's.
0. THE TWO STAGES: your own scripted fakes drive the happy path, the B1 duty, the bounce-once-then-fail grounding
   fault, the give-up path and the budget exhaustion; every outcome saves a card that says what happened.
1. THE VERIFICATION IS REAL: a fake that submits an ungrounded mapping, a wrong quote, an invalid pair or a missing
   duty is caught by CODE, not by prompt hope; nothing lands pending_review without passing build_card.
2. THE BOUNDARY: plant your own raw values; no tool answer, prompt text or card field carries one; the path holds
   counts only.
3. PURITY AND PATHS: the frame unchanged, the outputs under Work/harmonization, no drive alias anywhere.
4. NOTHING BROKE: python3 -m pytest Codes wba -q passes except the known failure; the diff stays inside
   Codes/harmonization, CHANGELOG and GLOSSARY (git diff --name-only da75a23).
Verdict "commit" only when nothing blocks; otherwise "fix_first" with exact fixes. Do not block on style.${'$'}{round >= 3 ? ' THIS IS THE LAST CHECK: check the earlier blocking items and what sits near them, run the suite, block only on a real fault.' : ''}`,
    { label: `check:variable-agent:r${round}`, phase: 'Check', schema: VERDICT })
  if (!verdict || verdict.verdict === 'commit') return { build, verdict }
  if (round === 3) { log('The checker still blocks; stopping for review.'); return { build, verdict } }
  phase('Fix')
  build = await agent(`${SPEC}

Your earlier report:
${JSON.stringify(build, null, 2)}

The checker blocked with:
${JSON.stringify(verdict, null, 2)}

YOUR TASK: fix every blocking item and required fix, add a test for each, prove each fails before the fix, and rerun
the suite. Return the same report shape.`, { label: 'fix:variable-agent', phase: 'Fix', schema: SCHEMA })
}
