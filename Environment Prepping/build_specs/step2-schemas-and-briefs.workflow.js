// Historical build recipe. Current integration contracts: harmonization_block_design.md section 11
// and harmonization_build_plan.md. Original worktree/commit references below record build context.
export const meta = {
  name: 'harmz-schemas-and-brief-builder',
  description: 'Build step 2 of the harmonization block: the three frozen schemas, the variable card builder and renderer with the duty tables, the classification decision tree, and the brief builder with its two free input passes',
  phases: [
    { title: 'Build', detail: 'schemas, card, tree, brief builder, crosswalk inventory, survey context' },
    { title: 'Check', detail: 'one checker' },
    { title: 'Fix', detail: 'only when the checker blocks' },
  ],
}

const WT = '/Users/angelosantos/Downloads/gld-harmz-qindex'
const SP = '/private/tmp/claude-501/-Users-angelosantos-Downloads/9c95aadc-feeb-4bc5-8c03-3b25a805b5ea/scratchpad/briefs'

const SPEC = `
Worktree ${WT}, branch feat/question-index, HEAD 5d026f9, clean. It holds the questionnaire encoder
(Codes/harmonization/question_index.py) and the design note. No other build runs there. No commits, no pushes,
NEVER a real model call and never a network call. PYTHONDONTWRITEBYTECODE=1 and -p no:cacheprovider. Plain complete
sentences, Simplified Technical English, no em-dashes. Declare every changed test assertion with the reason. Never
commit .pyc or __pycache__. One CHANGELOG.md entry, new GLOSSARY.md terms defined. Scratch work in ${SP}.

READ FIRST, it is the specification: "Environment Prepping/harmonization_block_design.md", sections 5.1 (the prompt
anatomy), 6 (the interface), 7 (the variable card), 7.1 (THE APPROVED RENDERINGS, the ground truth the renderer
must match in shape: the header line "-- <section> <n> of <m>: <variable> ---[ <display_case> ]--[card <k>]--",
the block order, the blank lines, the exact table layouts, the "rejected:" line, the empty-side conventions and
the key-row variants), 8 and 8.1 (the typology, the transforms, the classification object and the decision tree). This build implements those sections as code and frozen schemas, with NO model
anywhere: everything here is pure code, and the tests use hand-written fixtures.

ALSO READ: "Environment Prepping/GLD Schema/DEM/VAR-marital.md" and VAR-age.md (the GLD knowledge pages this build
reads), and Codes/harmonization/question_index.py (the index this build consumes).

INTEGRATION UPDATE: numbers.engine holds only harmonized output statistics (statistics_version 2, explicit
numeric/string kind, rows, missing-code split, numeric mean and optional separate weighted forms).
numbers.source_counts holds raw response counts. Original source names remain citations; execution_variable
names the approved assembly column. Candidate profiling uses the approved execution context when available.
The section supervisor and full-inventory candidate selection remain build 6; no word-list shortlisting.

THE BUILD, new modules under Codes/harmonization:

1. THE THREE SCHEMAS, frozen as JSON schema files under Codes/harmonization/schemas:
   - variable-card.schema.json: the card of note section 7, with "case" (A to I), "transforms" (required list of
     {type: arithmetic|lookup|imputation, component?, detail}), "display_case" (string), mapping.sources (one row
     per pairing: variable?, dataset?, question {id, text, page}?, note), case_evidence, logic (universe,
     stata_block, response_map, missing_tokens, depends_on, feeds), numbers (engine, stata_agrees, prior_year and
     benchmark nullable), checker (verdict, flags), review (state, history, approved_by, approved_at).
   - classification.schema.json: the facts object of note 8.1, exactly: per fact an answer plus its grounding
     (variable+quote, question+quote, searched lists, why), expected_transforms, sure, note.
   - coding-answer.schema.json: what a variable agent will return to fill the card: the mapping sources with
     evidence and alternatives_rejected, case_evidence, the logic block, and flag_reasons-style notes. (No agent
     exists yet; the schema is the contract.)
2. classification.py:
   - derive_case(facts) -> the letter, through the decision tree of note 8.1, written ONCE as a data table the
     tests can read; a contradictory or incomplete facts object raises with a plain sentence naming the fault.
   - verify_facts(facts, index, inventory): the free checks: a named variable must exist in the inventory, a named
     question must be in the question index, a quote must match the real label or question text (case-folded,
     whitespace-collapsed), a false with no searched list is refused.
   - VALID_PAIRS: case D, F or H with a non-empty transform list is invalid.
3. card.py:
   - build_card(...) assembles a card from the parts and validates it against the schema plus the duty tables:
     SOURCE_REQUIREMENTS (nine rows, from note section 8: B1 owes the provided-versus-rebuilt comparison fields,
     B2 owes the no-rebuild statement, C owes the construction order, D owes the searched lists, E owes the derived
     reason, F owes the index-searched evidence, I owes the twins with measured disagreement; A and H owe nothing
     extra) and TRANSFORM_REQUIREMENTS (three rows: arithmetic owes the formula, lookup owes the crosswalk file
     and the unmatched counts, imputation owes the assumption sentence, the three-point sensitivity and the
     top-bracket rule). A card missing a duty is refused with the duty named.
   - display_case(card) -> the header string ("B2 + imputation(brackets)"), a fixed function.
   - render_card(card, legend, place) -> the terminal rendering EXACTLY as note section 7.1 shows, header line
     included ("place" carries the section name, the position n of m and the card number): the eight
     blocks WHAT, SOURCE (the pairing table with the D1 dataset handles), UNIVERSE, LOGIC, MAP, NUMBERS, TRANSFORM
     (only when the list is non-empty, directly above the key row), CHECKER, then the key row "[a]pprove   [s]pawn
     agent with a note   [k]skip"; one blank line between blocks; tables never wrap (truncate with a count); the
     MAP table joins logic.response_map with numbers.source_counts.by_category for the rows column, shows every observed
     raw code, and renders an unhandled observed code as "?? unmapped"; a MAP over 15 rows truncates to the 15
     biggest plus "N more rows in the card file"; the approve key reads "[a]pprove (this accepts the stated
     assumption)" when any transform is an imputation; a completed clean checker renders ok. A new card defaults
     to checker.verdict not_run. Agent flag_reasons survive separately as agent_flags and render as AGENT NOTES.
     Rendering is
     report-by-exception: an empty universe row, a null benchmark and an empty transform list print nothing.
4. brief.py, the brief builder of note 5.1:
   - build_brief(variable, paths) assembles the six blocks from files on disk: (1) the fixed system text, one
     module constant; (2) the GLD knowledge page for the variable, read from "Environment Prepping/GLD Schema"
     (front matter plus the sections, passed through, not parsed cleverly); (3) the survey context file; (4) the
     candidates entry for the variable from the candidates file; (5) the evidence pack: the question entries the
     candidates cite from question_index.json, the one-page PDF references for their pages, the response card, and
     the upstream variables' card states; (6) the task text and the two schemas. The brief is SAVED as
     Work/harmonization/briefs/<variable>.json, and a second function renders it to the prompt parts (text blocks
     plus input_file references) without sending anything.
   - The response card comes from the data through prep-2's profile machinery (the same code variable_profile
     uses), metadata and counts only; no raw value may enter a brief (sentinel test).
   - candidates file schema: {"section", "made_by", "entries": {variable: {provided?, components?, not_found?,
     reason}}}; hand-written in the tests; the section agent will produce it later.
5. The two free input passes, small modules with command lines:
   - survey_context.py: writes Work/harmonization/survey_context.json from prep-2's outputs: the survey id parsed
     by template_locals, the dataset legend (D1..) from assembly-plan.json, currency left null with a note when
     unknown. No model.
   - crosswalk_inventory.py: writes Work/harmonization/crosswalks.json from dataset-classification.json and
     assembly-plan.json: the datasets classified as lookups or crosswalks, each with its key columns and its
     measured key status from the plan's key records. No model.
6. TESTS, both directions, in Codes/harmonization/tests, hand-written fixtures only:
   - derive_case: every letter reachable, the examples of note 8.1 land right (the bracket wage facts give B2),
     contradictions raise;
   - verify_facts: a wrong quote, a missing variable, a missing question, a false without searched lists all
     refuse; correct ones pass;
   - the duty tables: a B1 card without the comparison refuses with the duty named; a lookup transform without the
     unmatched counts refuses; an imputation without the sensitivity refuses; complete cards pass; VALID_PAIRS
     holds both ways;
   - render_card: golden-text tests for the THREE CARDS OF NOTE SECTION 7.1, reproduced with the note's own
     invented values, asserting the whole rendered text matches the note's screens line for line (the header line,
     the block order, the blank lines, the table columns, the "rejected:" line, the empty-side rows, the MAP rows
     column, the key-row variants), plus one card with an "?? unmapped" row and one with the truncation line; the
     golden texts live in the test file and cite note section 7.1 as their source;
   - build_brief: on a fixture survey with a hand-written index, candidates file, GLD schema pages and a small
     .dta, the brief holds the six blocks, the saved file equals the returned brief, the response card carries
     counts and labels and no raw data row (plant a sentinel value in the .dta and assert it appears nowhere in
     the brief or the prompt parts), and a missing artifact gives a plain sentence naming the file;
   - the two passes: golden outputs from fixture inputs; no drive alias in any written path (reuse durable_text).
7. Run python3 -m pytest Codes wba -q -p no:cacheprovider and paste the tail. The known failure is
   test_runs_with_no_question_and_caps_at_zero. Nothing existing may break.`

const SCHEMA = {
  type: 'object',
  properties: {
    files_written: { type: 'array', items: { type: 'string' } },
    design: { type: 'string' },
    rendered_card_example: { type: 'string' },
    brief_example: { type: 'string' },
    follow_ups: { type: 'array', items: { type: 'string' } },
    changed_assertions: { type: 'array', items: { type: 'string' } },
    test_output_tail: { type: 'string' },
    deviations: { type: 'array', items: { type: 'string' } },
  },
  required: ['files_written', 'design', 'rendered_card_example', 'brief_example', 'follow_ups', 'changed_assertions', 'test_output_tail', 'deviations'],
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

YOUR TASK: build it. Paste the rendered B2-plus-imputation card verbatim in rendered_card_example and one built
brief's block list with sizes in brief_example.`, { label: 'build:briefs', phase: 'Build', schema: SCHEMA })

for (let round = 1; round <= 3; round++) {
  phase('Check')
  const verdict = await agent(`${SPEC}

The builder reported:
${JSON.stringify(build, null, 2)}

YOU ARE THE ONE CHECKER. Do not edit the worktree. Work in ${SP}/check, with your own fixtures, different from the
builder's: your own invented survey, your own facts objects, your own cards.
0. THE TREE AND THE FACTS: derive_case gives the right letter for every case including the note's examples; wrong
   quotes, missing groundings and contradictions refuse; VALID_PAIRS holds.
1. THE DUTIES: build cards that omit each duty in turn and confirm each refusal names the duty; complete cards pass.
2. THE RENDERING: render your own three cards and check the approved layout: block order, whitespace, the SOURCE
   pairing table with handles, the MAP counts and "?? unmapped", the TRANSFORM block placement and the changed
   approve key on imputation, report-by-exception silences.
3. THE BRIEF: build a brief on your own fixture survey end to end; the six blocks are right, the saved file matches,
   a planted raw value from the .dta reaches nothing, a missing artifact names itself.
4. THE PASSES: survey_context.json and crosswalks.json from your own fixture inputs; no alias in any path.
5. NOTHING BROKE: python3 -m pytest Codes wba -q passes except the known failure; the diff stays inside
   Codes/harmonization, CHANGELOG and GLOSSARY (git diff --name-only 5d026f9).
Verdict "commit" only when nothing blocks; otherwise "fix_first" with exact fixes. Do not block on style.${'$'}{round >= 3 ? ' THIS IS THE LAST CHECK: check the earlier blocking items and what sits near them, run the suite, block only on a real fault.' : ''}`,
    { label: `check:briefs:r${round}`, phase: 'Check', schema: VERDICT })
  if (!verdict || verdict.verdict === 'commit') return { build, verdict }
  if (round === 3) { log('The checker still blocks; stopping for review.'); return { build, verdict } }
  phase('Fix')
  build = await agent(`${SPEC}

Your earlier report:
${JSON.stringify(build, null, 2)}

The checker blocked with:
${JSON.stringify(verdict, null, 2)}

YOUR TASK: fix every blocking item and required fix, add a test for each, prove each fails before the fix, and rerun
the suite. Return the same report shape.`, { label: 'fix:briefs', phase: 'Fix', schema: SCHEMA })
}
