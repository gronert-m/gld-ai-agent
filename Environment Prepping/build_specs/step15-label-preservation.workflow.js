export const meta = {
  name: 'label-preservation',
  description: 'Keep converted variable labels whole and valid: safe character-boundary truncation, the full label in a note, and loud repair of broken labels',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const RULES = `
STANDING RULES (do not relax):
- Worktree: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration (HEAD 1985ce9). Work ONLY there. Never commit, never push.
- The module is Codes/datacheck/ensure_stata_inputs.py; its tests are in Codes/datacheck/tests. Run them AND the harmonization suite:
  PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/datacheck/tests Codes/harmonization/tests -p no:cacheprovider -q. Never leave .pyc or __pycache__.
- NEVER a real model call or network call in tests. Real Stata only behind skip-if-absent guards (this machine has /Applications/Stata/StataMP.app/Contents/MacOS/stata-mp).
- Prose in Simplified Technical English, no em-dashes, never "not X, just Y".
- Declare any changed test assertion. One CHANGELOG.md entry with "(hash: pending)". GLOSSARY term: label note.
`

const DESIGN = `
THE OWNER'S RULING (2026-09-24): converted variable labels must never be cut inside a character, the full original label must be preserved, and a broken label must be repaired loudly.

THE MEASURED FAULT (GEO 2024): Stata's import spss wrote LFS_ECSTAT_ENG_2024.dta with one variable label (the B36 transport question, which holds a curly apostrophe) cut mid-character at the 80-byte field limit. The .dta then holds invalid UTF-8: strict readers crash with "UnicodeDecodeError: byte 0xe2 ... unexpected end of data" and the pipeline's readers fall back to WINDOWS-1252, which garbles every non-ASCII character. The conversion's own name-verifier printed one quiet line ("names unverified: ... cannot reopen DTA metadata") and everyone walked on.

WHAT TO BUILD, all inside the conversion step (Codes/datacheck/ensure_stata_inputs.py, you own it):
1. SAFE LABELS IN THE GENERATED DO. After import spss (the .sav branch of stata_import_lines, which already renames the label sets), add Stata code that walks every variable and re-sets its variable label to a SAFELY cut form: cut at a character boundary within Stata's limit. Stata is UTF-8 aware; measure first in real Stata whether "label variable X" with an over-long label truncates at characters or bytes, and whether import spss itself is the cutter, then place the fix where the measurement says it belongs. Use Stata's own string functions (usubstr and friends) so the do-file needs no Python.
2. THE FULL LABEL IN A NOTE. For every variable whose label had to be cut, the do adds: notes X: <the full original label>. Stata notes carry long text, so nothing is lost, and note 1 of the variable holds the whole sentence. When the label fits, no note is added.
3. LOUD REPAIR ON VERIFY. The post-conversion verifier (the code that today prints "names unverified ... cannot reopen DTA metadata") must, on a UnicodeDecodeError: (a) reopen with the fallback encoding, (b) find every variable label that is not valid UTF-8 when read as bytes, (c) REPAIR the .dta by rewriting only those labels to the safely cut form through a small guarded Stata run (label variable + save, inside the survey's own Data/Stata folder, which the conversion already owns and writes), and (d) report it as a numbered line in the conversion report: "repaired N broken variable label(s): <names>". The repair must not touch data values; only labels. After the repair, the strict re-read must succeed, and the verifier records "names verified" like any healthy file.
4. The conversion history entry records the repair (count and names) so the receipt trail shows it.

TESTS (Codes/datacheck/tests):
- The generated do contains the safe-label walk and the notes logic; two-file prefix behavior from the earlier label-set rename is untouched.
- A guarded real-Stata test converts a small fixture .sav (build it in the test with pyreadstat.write_sav) that carries a long label with a multi-byte character positioned to straddle the cut, then proves: the .dta reads back strictly (no UnicodeDecodeError), the label is cut at a character boundary, the note holds the full label.
- A guarded repair test: write a .dta whose label bytes are broken (write it via pyreadstat with a crafted label, or via a Stata run that reproduces the fault; if neither can produce broken bytes, construct the file bytes directly in the test and say so in a comment), run the verifier, prove the repaired file reads strictly and the report line appears.
- The quiet-walk-on is gone: a verifier that cannot repair must FAIL the conversion status loudly (a sentence naming the file and the label), proven by a test with an unrepairable input (for example a locked file).
- Both suites green.
`

phase('Build')
let feedback = ''
let build = null
for (let round = 1; round <= 3; round++) {
  build = await agent(`You are the builder for label preservation and repair in the SPSS conversion.
${RULES}
${DESIGN}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Read ensure_stata_inputs.py (stata_import_lines, the verifier that prints "names unverified", the conversion report and history writers). Measure the Stata label-cutting behavior in real Stata FIRST (a scratch do with an over-long multi-byte label) and state what you measured. Build, run both suites.
Return: what you built, the measured Stata behavior, the test tail, declared test changes, open questions.`, {
    label: `build:round${round}`, phase: 'Build',
    schema: { type: 'object', properties: {
      summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
      measured_behavior: { type: 'string' },
      test_output_tail: { type: 'string' }, declared_test_changes: { type: 'string' },
      open_questions: { type: 'string' } }, required: ['summary', 'files_changed', 'test_output_tail'] } })
  if (!build) throw new Error('builder died')

  const check = await agent(`You are the checker for the label preservation build in /Users/angelosantos/Downloads/gld-harmonization-fixes (branch fix/harmonization-integration, base 1985ce9). Distrust the claim; verify by running.
${RULES}
${DESIGN}
BUILDER CLAIM:\n${JSON.stringify(build)}
Duties, proven by execution:
1. Both suites green (datacheck + harmonization).
2. Reproduce the ORIGINAL fault end to end yourself: convert the REAL GEO file /private/tmp/claude-501/-Users-angelosantos-Downloads/9c95aadc-feeb-4bc5-8c03-3b25a805b5ea/scratchpad/GEO_2024_LFS (copy it to a fresh scratch folder first, remove its Data/Stata) with the new code, and prove the converted LFS_ECSTAT file reads back STRICTLY (pyreadstat with no encoding fallback), the B36 label is whole at a character boundary, and the full label sits in the note. Paste the label and the note.
3. Red-proof the loud failure: sabotage the repair to swallow the error quietly, confirm a test goes red, restore, green.
4. Red-proof the boundary cut: sabotage the cutter to cut at bytes mid-character, confirm the guarded test goes red, restore, green.
5. Prove no data value changed in a repair: checksum a fixture's data (values only) before and after the repair run and compare.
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