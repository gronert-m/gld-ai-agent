// Historical build recipe. Current integration contracts: harmonization_block_design.md section 11
// and harmonization_build_plan.md. Original worktree/commit references below record build context.
export const meta = {
  name: 'harmz-question-index-builder',
  description: 'Build the questionnaire encoding step: the model reads every page as a one-page PDF and encodes the question list with options, universes and skips into question_index.json',
  phases: [
    { title: 'Build', detail: 'the encoder, the consent, the stitching, the tests' },
    { title: 'Check', detail: 'one checker' },
    { title: 'Fix', detail: 'only when the checker blocks' },
  ],
}

const WT = '/Users/angelosantos/Downloads/gld-harmz-qindex'
const SP = '/private/tmp/claude-501/-Users-angelosantos-Downloads/9c95aadc-feeb-4bc5-8c03-3b25a805b5ea/scratchpad/qindex'

const SPEC = `
Worktree ${WT}, branch feat/question-index, cut from harmonization-prep-2 at 7575cda, clean except the untracked
design note. No other build runs there. No commits, no pushes, NEVER a real model call and never a network call:
fake adapters only. PYTHONDONTWRITEBYTECODE=1 and -p no:cacheprovider. Plain complete sentences, Simplified
Technical English, no em-dashes. Declare every changed test assertion with the reason. Never commit .pyc or
__pycache__. One CHANGELOG.md entry, new GLOSSARY.md terms defined. Scratch work in ${SP}.

READ FIRST: "Environment Prepping/harmonization_block_design.md" in the worktree, sections 1, 4 and 5. It is the
owner's design note for the harmonization block. This build is the block's FIRST piece: the questionnaire encoding.
Follow the note where it speaks; this spec narrows it.

WHAT THE STEP IS, in the owner's words: the AI encodes the questionnaire into the question list. The model reads
EVERY questionnaire; code never parses one (the owner: "I would rather just use ai for the reading and encoding the
questionnaire than the code parsing. I think majority of the questionnaires are a mess."). And there is NO tiered
input either (the owner, later: "most of them in boxes with weird layouts that are also inconsistent, make sure
were using a model to read not tiered approach like deterministic code if good, etc... just stick to llm"): every
page is sent AS THE PAGE, a one-page PDF, never as code-extracted text, because extracting the text layer of a
boxed form scrambles the reading order. One mode, one code path. The output is the JSON only; there is no
human-readable render ("No need for human version bec thats the questionnaire"). The step never reads the survey
data: no .dta is opened, and linking variables to questions happens later in another step.

THE BUILD. A new package Codes/harmonization with:

1. question_index.py, the module and its command line:
   python3 question_index.py <survey_dir> [--document <path>] [--encode | --no-encode]
   - The questionnaire document: --document names it; without the flag, offer the candidates that doc-review's
     classification filed as questionnaires for this survey when that report exists, and otherwise ask for the path.
     Never guess silently.
   - THE CONSENT, before any call, in the pattern of the other billable steps (a typed yes; --encode IS the consent
     for a run with no person; --no-encode refuses and exits): it names the document, the page count, the estimated
     tokens, and BILLABLE. It states plainly: the pages of the
     questionnaire are sent to the World Bank gateway; no survey data is sent, and this step never opens a dataset.
   - THE INPUT, one mode only: every page goes as a small PDF of that page (split with pypdf), sent as document
     bytes the way the doc check already sends PDFs through the gateway adapter stack. Never code-extracted text,
     also when a text layer exists. NO new dependency: no rasterizer, no poppler; pypdf splitting only.
   - THE CALLS: 3 to 5 pages per call (a named constant), each call carries the same instruction and the entry
     schema, and the answer is schema-forced JSON. Use doc-review's adapter stack (the same road dataset_classification
     took), provider wb_gateway only. Retries and invalid-answer handling follow the existing adapter conventions. A
     failed call after retries stops the step with a plain sentence; a partial index is saved with its state so a
     rerun continues from the unread pages instead of paying again.
   - THE ENTRY SCHEMA, from the design note section 4, exactly:
     {"id", "block", "number", "page", "text", "text_orig"?, "options": [{"code", "label", "label_orig"?, "goto"?}],
      "universe", "universe_orig"?, "goto",
      "source" (the constant "page_model"), "sure", "continues_from"}
     plus, per entry, nothing else. THE LANGUAGE RULE (the owner, 2026-09-21): "text", every "label" and "universe"
     are ALWAYS English. When the printed language is not English, the _orig fields keep the wording as printed, so
     a later step can match the data's value labels against the form. On a bilingual page the printed English is
     "text" and the other column is "text_orig". The index header gains "language" (the document's language, or
     "multi"), answered by the model. Doubt about a translation is the entry's sure flag, like every other doubt. The skips are encoded AS PRINTED, never computed: goto on an option is the
     printed arrow, goto on the entry is the unconditional jump, universe is the printed ask-condition. An encoder
     unsure of anything sets sure false, and doubt on a skip arrow belongs to the entry's sure flag.
   - STITCHING, in code: an entry whose continues_from names the previous entry merges into it (text appended,
     options appended, the earlier page number kept, sure = both sure). Duplicate ids from overlapping calls keep
     the first and record the second in the receipts.
   - OUTPUTS, all under the survey's durable Work/harmonization (create the folder; reuse prep_paths conventions so
     no path ever shows the Windows drive alias):
     question_index.json: {"survey", "document", "language", "pages", "encoded_on", "schema": 1, "entries": [...],
                           "unread_pages": [], "doubtful": <count>}
     encode/receipts.jsonl: one line per call: the pages sent, the mode, the request size, the raw answer, retries.
     The screen prints one summary line: pages read, entries, doubtful count, where the file landed. Nothing else.
   - INTEGRATION UPDATE: fingerprint PDF bytes, the prompt, schema and encoder version before complete reuse
     or partial resume. A mismatch requires --replace-index, archives the old index after consent, and encodes
     the replacement. Checkpoint each successful batch atomically and preserve all continuation page numbers.
2. A fake adapter for the tests (the pattern of dataset_classification's FakeAdapter), scripted per call.
3. TESTS, both directions, in Codes/harmonization/tests:
   - a three-page invented questionnaire fixture (build the PDF with pypdf in the fixture, text-layer pages and
     pages with no text layer) with the nasty shapes: a question split across pages (continues_from), options with
     printed gotos, a universe line, a doubtful entry, and one page in an invented non-English wording whose
     scripted answer carries text_orig and label_orig, so the tests prove the English-plus-original rule and the
     language field in both directions (an English page carries no _orig fields);
   - one mode: a page WITH a text layer is still sent as a one-page PDF, never as extracted text (assert on the
     fake adapter's received payloads);
   - the consent: declined means no call and no file; --encode consents; --no-encode exits;
   - the schema: an invalid model answer is retried, a valid one lands as given; the skips land as printed; the
     stitch merges the split question; the doubtful count is right;
   - the resume: a failed second call saves the partial state, and a rerun sends only the unread pages;
   - THE BOUNDARY: the step never opens a dataset (guard: a reader trap on pyreadstat/read_stata proves no data
     file is touched) and never runs without the consent;
   - no path in any output or screen line contains a drive-letter alias (reuse the existing durable-path helpers).
4. The design note stays untouched. CHANGELOG: one entry, what the step does, what is sent, what it costs, that the
   output is JSON only. GLOSSARY: "Question index" and "Encoding receipt".
5. Run python3 -m pytest Codes wba -q -p no:cacheprovider and paste the tail. The known failure is
   test_runs_with_no_question_and_caps_at_zero. The new package must not break any existing test.`

const SCHEMA = {
  type: 'object',
  properties: {
    files_written: { type: 'array', items: { type: 'string' } },
    design: { type: 'string' },
    consent_text: { type: 'string' },
    example_entry: { type: 'string' },
    follow_ups: { type: 'array', items: { type: 'string' } },
    changed_assertions: { type: 'array', items: { type: 'string' } },
    test_output_tail: { type: 'string' },
    deviations: { type: 'array', items: { type: 'string' } },
  },
  required: ['files_written', 'design', 'consent_text', 'example_entry', 'follow_ups', 'changed_assertions', 'test_output_tail', 'deviations'],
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

YOUR TASK: build it. Paste the consent text verbatim in consent_text and one encoded entry with a printed goto in
example_entry.`, { label: 'build:question-index', phase: 'Build', schema: SCHEMA })

for (let round = 1; round <= 3; round++) {
  phase('Check')
  const verdict = await agent(`${SPEC}

The builder reported:
${JSON.stringify(build, null, 2)}

YOU ARE THE ONE CHECKER. Do not edit the worktree. Work in ${SP}/check, with your own invented questionnaire fixture,
different from the builder's.
0. THE ENCODING: build your own three-page PDF (text pages and blank-layer pages), script your own fake adapter, run
   the command end to end, and verify the JSON: the entries, the printed gotos, the universe, the split-question
   stitch, the doubtful count, the receipts.
1. THE CALLS: every page, a text-layer page included, went as a one-page PDF and never as extracted text; the
   pages-per-call cap held; an invalid answer was retried; a dead call left a resumable partial state and the rerun
   paid only for the unread pages.
2. THE CONSENT AND THE BOUNDARY: no call and no file without the yes; --encode and --no-encode behave; the step opens
   no dataset (trap the readers); no drive-letter alias in any path; the consent text says what is sent and BILLABLE.
3. NOTHING BROKE: python3 -m pytest Codes wba -q passes except the known failure; the diff stays inside
   Codes/harmonization, CHANGELOG and GLOSSARY (git status against 7575cda; the untracked design note is the owner's).
Verdict "commit" only when nothing blocks; otherwise "fix_first" with exact fixes. Do not block on style.${'$'}{round >= 3 ? ' THIS IS THE LAST CHECK: check the earlier blocking items and what sits near them, run the suite, block only on a real fault.' : ''}`,
    { label: `check:question-index:r${round}`, phase: 'Check', schema: VERDICT })
  if (!verdict || verdict.verdict === 'commit') return { build, verdict }
  if (round === 3) { log('The checker still blocks; stopping for review.'); return { build, verdict } }
  phase('Fix')
  build = await agent(`${SPEC}

Your earlier report:
${JSON.stringify(build, null, 2)}

The checker blocked with:
${JSON.stringify(verdict, null, 2)}

YOUR TASK: fix every blocking item and required fix, add a test for each, prove each fails before the fix, and rerun
the suite. Return the same report shape.`, { label: 'fix:question-index', phase: 'Fix', schema: SCHEMA })
}
