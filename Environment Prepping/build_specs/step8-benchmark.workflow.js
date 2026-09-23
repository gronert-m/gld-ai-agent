export const meta = {
  name: 'benchmark-build',
  description: 'Build the BENCHMARK card block: WDI and ILOSTAT fetchers, the benchmarks.json cache, report extraction, and the card renderer block',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const RULES = `
STANDING RULES (do not relax):
- Worktree: /Users/angelosantos/Downloads/gld-harmonization-fixes, branch fix/harmonization-integration. Work ONLY there. Never commit, never push; the session owner lands the work.
- Code lives in Codes/harmonization. Tests in Codes/harmonization/tests.
- Run tests with: PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests -p no:cacheprovider -q. Never leave .pyc or __pycache__.
- NEVER make a real model call or a real network call in tests. Tests use scripted fakes. Add a socket guard like tests/test_simulate.py where it proves no network.
- All prose (docstrings, comments, CHANGELOG, GLOSSARY) is Simplified Technical English: short sentences, active voice, no em-dashes (the long dash), complete sentences, never the "not X, just Y" shape.
- Persisted outputs (cards, screens, json under the survey folder, logs) stay free of raw data values BY CONSTRUCTION. Benchmark values are weighted aggregates and public API numbers, which are allowed and disclosed.
- If you change what an existing test asserts (including goldens), declare it in your final answer with the reason. Never weaken a test to pass.
- One CHANGELOG.md entry (repo root) in plain language. Leave the commit hash as "(hash: pending)"; the owner stamps it. Define new terms in GLOSSARY.md: benchmark row, band, breach.
`

const DESIGN = `
THE APPROVED DESIGN (owner approved this shape on 2026-09-23 through a GEO 2024 mock):
A new BENCHMARK block on the variable card, rendered directly after NUMBERS and before TRANSFORM.
Columns: a row label, then ours / WDI / ILOSTAT / report. A missing source renders a dash "-" (an honest hole, never a zero).
The block appears ONLY on variables whose GLD schema VAR page declares benchmarks. It never blocks approval.
A breach (|ours - source| > band, on numeric pairs only) marks the row with a leading "⚠ " and adds a checker flag {about: "benchmark", reason: ...} so the card takes the existing FLAG key row (approve overrides the open flag). Within band: no flag. Band default 1.5 percentage points, PROVISIONAL (an open owner decision), stored in benchmarks.json and hand-editable.

NEW MODULE Codes/harmonization/benchmarks.py (you own it), with:
1. fetch_wdi(country, year, indicators, opener): one GET to
   https://api.worldbank.org/v2/country/{country}/indicator/{ind1;ind2;...}?source=2&date={year}&format=json&per_page=60
   The response is JSON: a two-element list, [meta, rows]; each row has {"indicator": {"id": ...}, "date": "2024", "value": 11.557 or null}. opener is injectable (tests pass a fake).
2. fetch_ilostat(indicator_id, ref_area, year, opener, **filters): one GET to
   https://rplumber.ilo.org/data/indicator/?id={id}&ref_area={area}&timefrom={year}&timeto={year}&type=label&format=.csv plus optional sex=/classif1= filters.
   The response is CSV with a UTF-8 BOM and header:
   "ref_area.label","source.label","indicator.label","sex.label","classif1.label","time","obs_value","obs_status.label","note_classif.label","note_indicator.label","note_source.label"
   Example row: "Georgia","LFS - Labour Force Survey","Unemployment rate by sex and age (%)","Total","Age (Youth, adults): 15+","2024",7.467,,,,"Repository: ILO-STATISTICS - Micro data processing"
3. ROW_DEFINITIONS: a table in code keyed by row id. Each row: the label, the WDI indicator id or None, the ILOSTAT series (id, sex, classif1 filter, and whether the series is a rate or counts that become shares) or None, the report key or None, and the "ours" measure (see 5). Define these rows:
   - employment_rate, employment_rate_male, employment_rate_female: WDI SL.EMP.TOTL.SP.ZS / .MA.ZS / .FE.ZS; ILOSTAT None; report keys employment_rate etc.
   - unemployment_rate, unemployment_rate_male, unemployment_rate_female: WDI SL.UEM.TOTL.ZS / .MA.ZS / .FE.ZS; ILOSTAT UNE_DEAP_SEX_AGE_RT_A sex SEX_T/SEX_M/SEX_F classif1 AGE_YTHADULT_YGE15 (a rate); report keys.
   - share_agriculture / share_industry / share_services: WDI SL.AGR.EMPL.ZS / SL.IND.EMPL.ZS / SL.SRV.EMPL.ZS; ILOSTAT EMP_TEMP_SEX_ECO_NB_A sex SEX_T (counts in thousands by broad sector; the share is the sector count over the total row's count); report None.
   - share_paid_employee / share_employer / share_self_employed / share_non_paid: ILOSTAT EMP_TEMP_SEX_STE_NB_A sex SEX_T (counts; ICSE categories Employees / Employers / Own-account workers / Contributing family workers over the total); WDI None; report None.
   - share_public_sector: ILOSTAT EMP_TEMP_SEX_INS_NB_A sex SEX_T (counts; Public over total); WDI None; report None.
   When a share comes from counts, the stored value notes "computed from published counts" and the card block shows that note as a dim trailing line once per block when any such row is present.
4. The cache: build_cache(...) writes <survey_root>/Work/harmonization/benchmarks.json (create parents). Shape:
   {"survey": ..., "country": ..., "year": ..., "fetched_utc": ..., "band": 1.5, "band_note": "provisional, owner decision open",
    "sources": {"wdi": {"url": ..., "values": {indicator_id: value-or-null}}, "ilostat": {"urls": [...], "values": {row_id: value-or-null}, "notes": {row_id: "computed from published counts"}},
     "report": {"file": ..., "values": {report_key: value-or-null}, "receipts": {report_key: {"page": int, "quote": str, "sure": bool}}}}}
   The file is hand-correctable: read_cache validates the shape and tolerates edited values. Reading never touches the network.
5. ours_numbers(frame, weight_col, rows_needed): computes the weighted "ours" column from an assembled pandas frame using the harmonized columns (lstatus, male, empstat, ocusec, industrycat4 or industrycat10, age, minlaborage 15). Employment rate = weighted share of lstatus==1 over age>=15 population; unemployment = lstatus==2 over lstatus in (1,2); sector shares over employed with industrycat4 mapped (or industrycat10 grouped 1 / 2-5 / 6-10); empstat and ocusec shares over employed with nonmissing values. Percentages to one decimal. Reuse engine.py primitives where they fit but do NOT edit engine.py.
6. Report extraction: extract_report(pdf_path, keys, model, consent) renders each PDF page as a one-page PDF (reuse questionnaire_pages.py) and asks the injectable model adapter for each requested key: value, page, a short quote, and sure true/false. It stores only what the schema allows. It is BILLABLE: it asks a typed consent first, the same pattern as question_index.py, and the consent text says which file it reads and that page images go to the model. Refuse politely without consent and write nothing.
7. The HTTP fetch consent: one plain yes/no before the WDI and ILOSTAT calls. The text says exactly what leaves the machine: the country code and the year in a URL to api.worldbank.org and rplumber.ilo.org, and no survey data. This is free but it is still a network call.
8. attach_benchmark(card, cache, rows): pure; builds card["benchmark"] = {"rows": [{"id","label","ours","wdi","ilostat","report","breach": bool}], "band": ..., "note": ...} and, when any breach, appends to the card's checker flags one flag {about: "benchmark", reason: "<row label>: ours <v> vs <source> <v>, band <band>"}. It must not invent narration; the reason states the numbers only.

APPLICABILITY on the GLD schema pages (you own these edits): add a "benchmarks:" YAML list of row ids to Environment Prepping/GLD Schema/LAB/VAR-lstatus.md (the six rate rows), VAR-empstat.md (the four empstat shares), VAR-ocusec.md (share_public_sector), VAR-industrycat10.md and VAR-industrycat4.md (the three sector shares). Add it as a new top-level key in the existing YAML style with a one-line comment "# --- Benchmarks ---". A small parser in benchmarks.py reads the declaration from a page (page_rows(path)). A page without the key means no block.

CARD RENDERER (Codes/harmonization/card.py, you own it this build):
- _benchmark_lines(card): the block body. A header line "weighted, age 15+" plus the aligned table with columns ours / WDI / ILOSTAT / report, a dash for a missing value, "⚠ " prefix on a breached row, and the counts note as a trailing line when present. Insert ("BENCHMARK", ...) after NUMBERS and before TRANSFORM in render_card. No block when card has no "benchmark".
- colorize: add "⚠" to _YELLOW_MARKS so a breached row prints yellow. Keep every other rule identical.
- enumeration allow-list: the benchmark block persists only numeric aggregates and labels drawn from ROW_DEFINITIONS. Add a clean_benchmark(...) gate in enumeration.py style INSIDE benchmarks.py (do not edit enumeration.py): a value that is not a number or None is dropped, a label not in ROW_DEFINITIONS is dropped. render_card and attach_benchmark both pass through it, so the screen stays clean by construction.

DESIGN NOTE (Environment Prepping/harmonization_block_design.md, you own it this build): append a new subsection 7.2 "The BENCHMARK block" with the approved rendering (copy the block shape from the GEO mock below), the applicability rule, the band rule, and the breach-to-flag rule. Add a dated line that the owner approved this block on 2026-09-23 through the GEO 2024 mock. Do NOT alter the existing 7.1 screens; if a test binds render_card output to 7.1 verbatim, extend the test's golden with the new block and declare that change.

THE APPROVED GEO MOCK BLOCK (shape ground truth for the golden):
  BENCHMARK  weighted, age 15+           ours    WDI   ILOSTAT   report
             -------------------------   -----   ----   -------   ------
             employment rate              47.1   56.9      -       47.1
             unemployment rate            13.9   11.6      7.5     13.9
             ⚠ agriculture: 16.0 vs 34.8 / 32.7   (breach example, one line per breached row inside the table via the ⚠ prefix)

TESTS (tests/test_benchmarks.py plus golden updates), all with fakes:
- WDI parse from a fixture with the exact real JSON shape (use values 56.908, 11.557, 34.7666736005864 and one null).
- ILOSTAT parse from a fixture CSV with the BOM and the exact real header; a rate series and a counts series (agriculture 595.106, industry 304.635, services 872.776, not classified 48.79, total 1821.308 gives 32.7 / 16.7 / 47.9).
- Counts to shares math to one decimal, and the "computed from published counts" note.
- Cache write, hand-edit a value, re-read, re-render: the edited value shows.
- Band both directions: a diff just over 1.5 flags, a diff at or under 1.5 does not (prove both).
- A missing source renders "-" and never flags.
- attach_benchmark appends exactly one flag per breached row and the card takes the FLAG key row.
- The allow-list gate: inject a string value and a foreign label into a benchmark dict; the render refuses them (they vanish) and the test proves the screen holds no such text.
- Socket guard: the whole test module runs with a refusing socket, proving no network.
- Report extraction: a scripted model adapter; consent yes path stores value with page and quote receipt; consent no path writes nothing.
- Golden: the BENCHMARK block renders exactly the approved shape (spacing may be the renderer's own, but column order, dash rule, ⚠ prefix and the block position after NUMBERS are golden).
- The full existing suite still passes.
`

phase('Build')
let feedback = ''
let build = null
for (let round = 1; round <= 3; round++) {
  build = await agent(`You are the builder for the BENCHMARK block of the GLD harmonization tool.
${RULES}
${DESIGN}
${feedback ? 'CHECKER FINDINGS FROM THE LAST ROUND, fix every one:\n' + feedback : ''}
Read the existing modules first (card.py, enumeration.py, question_index.py for the consent pattern, questionnaire_pages.py, simulate.py tests for the socket guard). Match their idiom. Then build, then run the new tests and the full suite. The known pre-existing failure test_runs_with_no_question_and_caps_at_zero (a /private/var alias issue) is tolerated; everything else must pass.
Return: what you built (files and functions), the test command and its tail output, every declared test-assertion change with its reason, and open questions.`, {
    label: `build:round${round}`, phase: 'Build',
    schema: { type: 'object', properties: {
      summary: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } },
      test_output_tail: { type: 'string' }, declared_test_changes: { type: 'string' },
      open_questions: { type: 'string' } }, required: ['summary', 'files_changed', 'test_output_tail'] } })
  if (!build) throw new Error('builder died')

  const check = await agent(`You are the checker for the BENCHMARK block build in /Users/angelosantos/Downloads/gld-harmonization-fixes (branch fix/harmonization-integration). One earlier builder claims the work below is done. Distrust it. Verify by running, not by reading.
${RULES}
${DESIGN}
BUILDER CLAIM:\n${JSON.stringify(build)}
Your duties, each proven by execution:
1. Run the full suite yourself (PYTHONDONTWRITEBYTECODE=1 python3 -m pytest Codes/harmonization/tests -p no:cacheprovider -q). Only test_runs_with_no_question_and_caps_at_zero may fail.
2. Red-proof the band rule: temporarily break the comparison (flip the > to >=, or shift the band) and confirm a test goes red, then restore. A guard nobody can trip is no guard.
3. Red-proof the allow-list: make attach_benchmark pass a raw string through and confirm a test catches it, then restore.
4. Prove no network: run the benchmark tests with a refusing socket at the interpreter level (python3 -c with a socket monkeypatch importing and running pytest on the module) or confirm the module's own guard covers every test in it.
5. Probe the fetchers by hand against the REAL shapes (no live network needed): feed the exact WDI JSON list-of-two shape and the exact BOM CSV header from the spec through the parsers in a python3 one-liner and show the parsed values.
6. Check the persisted outputs: grep the written benchmarks.json fixture and a rendered card screen from the tests for anything that is not an aggregate, a label from ROW_DEFINITIONS, a url, a date, or a receipt quote from the report.
7. Check prose: no em-dash (the character) in any changed file; STE tone in CHANGELOG and GLOSSARY; the design note gained 7.2 and 7.1 was not weakened (git diff the note and read every changed line).
8. Check git status: no .pyc, no __pycache__, nothing committed.
9. Check the five VAR pages parse: run the page_rows parser on each edited page and show the row ids.
Verdict fail on ANY unproven duty. List findings precisely (file, line, what to change).`, {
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