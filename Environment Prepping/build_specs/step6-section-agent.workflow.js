// Build recipe for step 6. The current product contract is also recorded in
// harmonization_block_design.md section 6 and harmonization_build_plan.md.
export const meta = {
  name: 'harmz-section-agent',
  description: 'Build step 6 of the harmonization block: full-inventory candidate selection, the weight/lstatus critical gate, and the adversarial audit of finished variable cards',
  phases: [
    { title: 'Build', detail: 'schemas, prompts, section sessions, critical gate and revision-safe artifacts' },
    { title: 'Check', detail: 'one independent checker, fake gateway calls only' },
    { title: 'Fix', detail: 'only when the checker finds a reproducible fault' },
  ],
}

const SPEC = `
Build step 6 in the current harmonization worktree. Read harmonization_block_design.md sections 3, 5, 5.1, 6,
7, 8, 9 and 11, then harmonization_build_plan.md and the existing execution_context.py, brief.py,
variable_agent.py, revisions.py, fidelity.py and card.py contracts. Keep steps 1 to 5 working. Tests use scripted
fake model adapters only. Never call a real model or the network. Real Stata remains behind the existing
skip-if-absent guard. Use PYTHONDONTWRITEBYTECODE=1 and -p no:cacheprovider. Use Simplified Technical English and
no em dash. Do not commit .pyc or __pycache__.

WHAT STEP 6 IS

The section agent is one role with two independently consented phases because the inputs change while
variable agents run. The candidate phase reads the complete inventory and proposes sources for every GLD variable
in one section. The audit phase runs after current variable cards exist and checks them adversarially. Between the
two phases, the critical gate resolves missing weight and lstatus. The section agent never writes variable code,
changes a mapping, approves a card, sends an email or invents a measured number. Build 7 owns the a/s/k review
loop and template assembly.

ARTIFACTS AND SCHEMAS

1. Codes/harmonization/schemas/section_candidates.schema.json is the candidate answer and saved-file contract.
   The model supplies section and entries. Code adds schema_version, survey, made_by, created_at, input_revision
   and question_leftovers. There is exactly one entry for every GLD variable in the section. Each entry contains
   provided (source or null), components, not_found, reason, rejected, sure and flags. Source rows keep the keys
   dataset, variable and question that brief.py already reads, plus exact variable/question quotes and why.
2. Codes/harmonization/schemas/section_audit.schema.json is the audit answer and saved-file contract. The model
   supplies one card review per current card, section flags and the ranking. It supplies grounded flags, never an
   authoritative checker verdict. The model omits card_reviews[].checker. Code adds input_revision,
   output_revision, status, tool receipts, spend and each exact derived checker to the saved artifact.
3. Work/harmonization/candidates-<section>.json is published atomically only after the complete candidate answer
   passes schema and grounding checks. A current-attempt pointer under Work/harmonization/section-revisions retires
   a former candidate result as soon as a retry begins. History remains readable, but consumers refuse running or
   failed current attempts.
4. Work/harmonization/critical-gate.json records one state for weight and lstatus. It is versioned against the
   same assembly and candidate evidence. Work/harmonization/emails holds a requested draft. The pipeline never
   sends it.
5. Work/harmonization/audits/<section>.json records pre-audit and post-audit card hashes, candidate/gate/fidelity
   hashes, counts-only tool receipts, final flags, ranking and spend. The audit pointer publishes last. Review must
   refuse a running, failed, incomplete or stale audit.

FULL-INVENTORY CANDIDATE PASS

Build the inventory once from the approved ExecutionContext. Include every source column from every survey file,
its D handle, source filename, original name and label, approved execution column or null, execution role, storage
and display metadata, label-set name, and safe aggregate profile fields. Include approved crosswalk metadata. A
raw respondent value must never enter the prompt. The complete inventory reaches the model before any semantic
choice. Code may split it by deterministic byte size but may not shortlist by names, labels, keywords or section.

The question input is the complete current index unless a previously stored, explicit question-to-section map
provides a slice. Do not make a lexical slice. Include a compact GLD manifest for every target variable, parsed
deterministically from its schema page. The output is one packet: every target variable of the section in file
order, beside the same full inventory, and the answer must cover the exact section key set.

The candidate tools are read_page, read_gld_variable and submit_candidate_batch. The complete question index is
already in the opening packet. Code validates dataset
handles, source names, question ids, normalized exact quotes and approved source-column mappings. provided null
plus empty components is exactly not_found true. Any other combination is false. Rejected candidates may be empty
only when there was no plausible alternative; code never asks the model to invent one. The saved file remains
compatible with brief._candidate_rows and becomes the candidates path passed to the existing variable CLI.

The candidate session has no request, turn or time budget (the owner's decision, 2026-09-23). It runs until the
model submits or fails. The stuck-agent guards stay: MAX_TOOL_CALLS_PER_TURN = 8, MAX_IDLE_TURNS = 2,
MAX_PAGE_PULLS = 6 and MAX_MANUAL_PULLS = 8. The shared runner always disables hidden SDK retries and stops
further requests after completion.

CRITICAL GATE

Before any section coding, run the same full-inventory reasoning for CRITICAL_VARIABLES = (weight, lstatus). Reuse
a current candidate entry when its input revision matches. A source exists when provided is non-null or components
is nonempty. Found variables make no finding. When both are found, the gate records clear and prints nothing.

A missing variable prints one red exception with the candidate reason, rejected alternatives and flags. The person
must explicitly confirm that it is truly missing. A no answer leaves the gate unresolved and starts a candidate
rerun; the new candidate receipt makes the old gate stale. A yes answer requires one of two logged resolutions:
draft an email or waive. Drafting spawns one model session behind its own BILLABLE consent; the model drafts the
request from the survey's facts (the survey id, the round, the missing variable, and what GLD needs it for) as one
schema-forced answer, and code writes the editable file under Work/harmonization/emails. No send tool exists. It
resolves only after the file exists; a declined consent drafts nothing and the gate still resolves by waiver. A
waiver is local and requires nonempty typed reasoning. Either resolution lets the run continue. When a gate
resolution exists, brief.py adds the gate summary string to the brief's survey-context block. A confirmed missing
weight is stated as unweighted on dependent cards until a later change-agent run replaces it.

ADVERSARIAL AUDIT

Audit only current succeeded cards for the section. Verify their card schemas, current input receipts and current
candidate hash before a model call. Missing cards make the audit incomplete; stale, running or failed cards are
not revived. Present deterministic compact projections of every card in one opening packet. Questionnaire
and GLD prose stay behind explicit retrieval tools. The same role checks every card exactly once.

The audit tools are variable_stats(variable), crosstab(a,b), universe_check(variable,condition), read_question,
read_page and read_manual. They execute locally on the approved assembled input with current approved upstream
cards and return aggregates only. There is no benchmark_compare tool in this build because ILOSTAT/WDI retrieval
is deferred. Every tool result gets a receipt id. A measured flag must name its receipt. Code rejects unsupported
numeric prose and adds mandatory measured flags, including a Stata disagreement. A null fidelity value stays
visible as not run and is never converted to agreement.

The checker enforces card.SOURCE_REQUIREMENTS, card.TRANSFORM_REQUIREMENTS, observed response-map coverage,
question universes and skips, agent_flags, critical-gate consequences and cross-variable consistency. The model
submits semantic/measured flags and review ranking only. Code derives checker.verdict: flag when any validated
model or mandatory code flag remains, otherwise ok. Code projects the result through revisions.save_current
without changing logic, mapping, numbers or review state. The section audit pointer publishes after every card
update. A crash or failed retry therefore cannot make a partial audit reviewable.

The audit session has no request, turn or time budget (the owner's decision, 2026-09-23). It runs until the model
submits or fails. The stuck-agent guards stay: MAX_TOOL_CALLS_PER_TURN = 8, MAX_IDLE_TURNS = 2,
MAX_AUDIT_TOOL_CALLS = 24 and MAX_PAGE_PULLS = 6.

CONSENT AND CLI

Create Codes/harmonization/section_agent.py with subcommands:

  python3 Codes/harmonization/section_agent.py <survey> candidates --section LAB --gld-schema <folder>
  python3 Codes/harmonization/section_agent.py <survey> critical --gld-schema <folder>
  python3 Codes/harmonization/section_agent.py <survey> audit --section LAB --gld-schema <folder>

Each BILLABLE phase has its own typed yes and --run/--no-run behavior matching variable_agent.py. The consent panel
names the survey, section, dataset/variable/question/card counts, the absence of session budgets, the data
boundary (the sandboxed deployment lets the model read raw data rows; persisted outputs carry no raw values) and
the output path. --run still prints the panel. Decline and every setup or model failure exit nonzero and write no
successful current artifact. The local missing confirmation and the waiver make no model call. The email draft is
one BILLABLE model call behind its own consent.

TESTS

Use fake adapters and planted sentinels. Prove: the opening inventory contains every variable, including a valid
candidate with no lexical overlap; raw cell sentinels never enter prompt/tool/artifact text; exact GLD key coverage;
source/question/quote/mapping groundings; not_found equivalence; atomic current-attempt retirement; stale input
refusal; both critical variables found is silent; a missing critical variable needs confirmation and draft/waive;
a rejected missing judgment requires candidate rerun; the email draft comes from a scripted fake, is saved and is
never sent, and a declined draft consent makes zero calls while the waiver still resolves; unresolved/stale gates
block coding; all cards are audited once; missing/stale cards make an incomplete audit; invented receipt ids and
numbers are refused; measured failures become mandatory flags; code derives verdicts; checker updates preserve card
logic, numbers, review state and prior revisions; a failed audit never exposes a partial/old result; the sessions
run until submission with only stuck-agent guards; declines make zero calls; external benchmarks are never claimed.
Run the full existing suite and the new focused suite. No existing failure is exempt.
`

const REPORT = {
  type: 'object',
  properties: {
    files_written: { type: 'array', items: { type: 'string' } },
    candidate_contract: { type: 'string' },
    critical_gate_contract: { type: 'string' },
    audit_contract: { type: 'string' },
    consent_and_budgets: { type: 'string' },
    changed_assertions: { type: 'array', items: { type: 'string' } },
    test_output_tail: { type: 'string' },
    deviations: { type: 'array', items: { type: 'string' } },
  },
  required: ['files_written', 'candidate_contract', 'critical_gate_contract', 'audit_contract',
    'consent_and_budgets', 'changed_assertions', 'test_output_tail', 'deviations'],
}

const VERDICT = {
  type: 'object',
  properties: {
    findings: { type: 'array', items: { type: 'string' } },
    blocking: { type: 'array', items: { type: 'string' } },
    evidence: { type: 'string' },
    verdict: { type: 'string', enum: ['commit', 'fix_first'] },
    required_fixes: { type: 'array', items: { type: 'string' } },
  },
  required: ['findings', 'blocking', 'evidence', 'verdict'],
}

phase('Build')
let build = await agent(`${SPEC}\n\nYOUR TASK: implement step 6 and return the report.`,
  { label: 'build:section-agent', phase: 'Build', schema: REPORT })

for (let round = 1; round <= 3; round++) {
  phase('Check')
  const verdict = await agent(`${SPEC}\n\nThe builder reported:\n${JSON.stringify(build, null, 2)}\n\n` +
    `Act as the independent checker. Do not edit. Build your own fake inventory, candidate ambiguity, critical ` +
    `failure and adversarial card fixtures. Verify the contracts and run the full suite. Commit only when no ` +
    `reproducible fault remains.`,
    { label: `check:section-agent:r${round}`, phase: 'Check', schema: VERDICT })
  if (!verdict || verdict.verdict === 'commit') return { build, verdict }
  if (round === 3) return { build, verdict }
  phase('Fix')
  build = await agent(`${SPEC}\n\nEarlier report:\n${JSON.stringify(build, null, 2)}\n\n` +
    `Checker findings:\n${JSON.stringify(verdict, null, 2)}\n\nFix every blocking item, add a regression test, ` +
    `and return the same report shape.`,
    { label: 'fix:section-agent', phase: 'Fix', schema: REPORT })
}
