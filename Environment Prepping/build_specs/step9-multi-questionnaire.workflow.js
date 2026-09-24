export const meta = {
  name: 'multi-questionnaire',
  description: 'Let a survey hold several encoded questionnaires: per-document indexes, a manifest, document-aware tools and page key, and the readiness handoff',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const RULES = `
STANDING RULES (do not relax):
- Worktree: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration (HEAD d85be14). Work ONLY there. Never commit, never push; the session owner lands the work.
- Code lives in Codes/harmonization. Tests in Codes/harmonization/tests.
- Run tests with: PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests -p no:cacheprovider -q. Never leave .pyc or __pycache__.
- NEVER make a real model call or a real network call in tests. Tests use scripted fakes.
- All prose is Simplified Technical English: short sentences, active voice, no em-dashes (the long dash), complete sentences, never the "not X, just Y" shape.
- Persisted outputs stay free of raw data values by construction. Question text and options from a questionnaire are metadata and are allowed, as today.
- If you change what an existing test asserts, declare it with the reason. Never weaken a test to pass.
- One CHANGELOG.md entry with "(hash: pending)". Define new terms in GLOSSARY.md (document slug, index manifest).
- The design note is Environment Prepping/harmonization_block_design.md. Do not weaken the approved 7.1 screens. Record the new behavior in the note's encoder section and declare every note edit.
`

const DESIGN = `
THE PROBLEM (owner decision, 2026-09-23): a survey often has several questionnaires. GEO 2024 has a Main and a Demographic PDF. Today question_index.py keeps ONE question_index.json per survey, choose_document forces one pick, and --replace-index destroys the first index to encode a second document. Multi-questionnaire surveys are the common case, so the block must hold one index per document.

THE DESIGN:
1. STORAGE (question_index.py, you own it). Indexes move to <out_dir>/question_index/<document-slug>.json, one per encoded document, plus a manifest <out_dir>/question_index/manifest.json listing every encoded document: slug, source path as given, page count, encoded_utc, entry count. The slug comes from the document file name: lowercase, alnum and hyphen only, collisions get -2, -3. MIGRATION: a legacy single question_index.json at the old path is read as one document (slug "legacy" or derived from its recorded source when the file holds one), and the first run in the new layout moves it in place and writes the manifest; nothing is deleted. --replace-index takes effect per document: it archives and re-encodes ONLY the document named by --document, and refuses with a clear sentence when no --document is given and more than one index exists.
2. ENCODING RUNS PER DOCUMENT. Consent, the token estimate, and the resume state stay per document, as the code already does per run. Encoding a second document never touches the first index. Without --document the candidate offer (doc-review filed questionnaires) stays, and the chosen document encodes into its own slug file. The offer marks each candidate that already has an index: "(encoded)" after the name.
3. READINESS HANDOFF. A new function encoded_state(survey_dir) returns {"filed": [names doc-review filed as questionnaires], "encoded": [slugs with an index], "pending": [filed names with no index]}. The CLI gains --state: print one line per filed questionnaire with encoded or pending, exit 0 when none pending, exit 1 otherwise. The sentence "not ready: N filed questionnaires have no index" prints when pending. This gives readiness a truthful answer to "is this survey ready to harmonize".
4. LOOKUPS GAIN A DOCUMENT DIMENSION.
   - Codes/harmonization/variable_agent.py (you own it): the read_question and read_page tools address a question or page inside one document. A question id becomes unique across the survey as "<slug>:<id>"; a bare id still resolves when only one document holds it, and an ambiguous bare id returns the candidate list instead of a guess. read_page takes the slug plus the page number; with one encoded document the slug may be omitted. Tool answers keep the no-machine-paths rule.
   - Codes/harmonization/review.py (you own it): the [p] open-page key resolves the page through the card's source rows. A source row's question reference carries the slug, so [p] opens the right PDF's page. When the reference has no slug (an old card), the key falls back to the single encoded document and says so when there are several.
   - Codes/harmonization/brief.py (you own it): the brief's questionnaire block lists every encoded document (slug, name, pages, entries) so a variable agent knows a demographic question lives in the other questionnaire.
5. WHOEVER READS THE INDEX reads through one loader: load_indexes(survey_dir) returns {slug: index}. Grep for every reader of question_index.json (section_agent.py, simulate.py, evidence.py, any other) and move them to the loader so nothing still assumes the old single path. Touch those files only for the loader switch and say exactly what you changed in each.
6. SIMULATOR: simulate.py's invented survey should now exercise TWO questionnaires (a main and a small demographic one) so the whole chain proves the dimension end to end, including one card whose SOURCE rows point into different documents and the [p] key on it.

TESTS (extend tests, add tests/test_multi_questionnaire.py):
- Two-document fixture: encode both with a scripted model; two slug files plus the manifest; the second encode leaves the first file byte-identical.
- Migration: place a legacy question_index.json, run, prove the new layout appears, the manifest lists it, and no entry is lost (count and a spot entry).
- --replace-index without --document and two indexes: the refusal sentence, exit 1, nothing archived.
- The candidate offer marks an already-encoded document.
- encoded_state and --state: pending and ready paths, exit codes, the not-ready sentence.
- read_question: slugged id, bare unique id, bare ambiguous id (returns candidates, no guess).
- read_page with and without slug; ambiguity refused when several documents exist.
- [p] on a card with sourced slugs opens the right file (fake opener records the path); the old-card fallback.
- The brief lists both documents.
- The simulator run (its own test already runs it) still passes with the two-questionnaire demo.
- The full existing suite passes. The known failure test_runs_with_no_question_and_caps_at_zero is tolerated if it appears.
`

phase('Build')
let feedback = ''
let build = null
for (let round = 1; round <= 3; round++) {
  build = await agent(`You are the builder for the multi-questionnaire change in the GLD harmonization block.
${RULES}
${DESIGN}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Read question_index.py, variable_agent.py, review.py, brief.py, simulate.py and every reader of question_index.json first. Match their idiom. Build, then run the new tests and the full suite.
Return: what you built, the test command with its tail output, every declared test-assertion change with its reason, the exact loader-switch edits per file, and open questions.`, {
    label: `build:round${round}`, phase: 'Build',
    schema: { type: 'object', properties: {
      summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
      test_output_tail: { type: 'string' }, declared_test_changes: { type: 'string' },
      loader_switch_edits: { type: 'string' }, open_questions: { type: 'string' } },
      required: ['summary', 'files_changed', 'test_output_tail'] } })
  if (!build) throw new Error('builder died')

  const check = await agent(`You are the checker for the multi-questionnaire build in /Users/angelosantos/Downloads/gld-harmonization-fixes (branch fix/harmonization-integration, base d85be14). Distrust the builder claim below. Verify by running, not by reading.
${RULES}
${DESIGN}
BUILDER CLAIM:\n${JSON.stringify(build)}
Your duties, each proven by execution:
1. Run the full suite yourself. Only test_runs_with_no_question_and_caps_at_zero may fail.
2. Red-proof the second-encode isolation: make the encoder write into the wrong slug (temporary sabotage) and confirm a test goes red, then restore and rerun green.
3. Red-proof the ambiguity rule: make read_question guess on an ambiguous bare id and confirm a test catches it, then restore.
4. Prove the migration by hand: build a legacy layout in the scratchpad with a real-shaped index, run the migration path in a python3 one-liner, list the resulting files, and diff the entry count.
5. Prove no reader of the old single path remains: grep the whole of Codes/harmonization for question_index.json and show that every hit goes through the loader, the migration, or a test fixture.
6. Run the simulator end to end (its scripted path) and confirm the two-questionnaire demo, a cross-document card, and the [p] key resolution appear in the transcript.
7. Check prose: no added em-dash in any changed line (git diff), STE in CHANGELOG and GLOSSARY, the design note edits are declared and do not weaken 7.1 (read every changed note line).
8. Check git: no .pyc, no __pycache__, nothing committed, HEAD still d85be14.
Verdict fail on ANY unproven duty. List findings precisely.`, {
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