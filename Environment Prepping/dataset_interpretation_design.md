# Proposal F8: interpret first, measure always, prove by running

Repo: gld-labelfill, branch harmonization-prep. Angelo's ask, in his
words: "there should be an interpretation first on the relationship,
then implement the merge or append or whatever". Today the
relationships check is pure value-shape code with zero model
involvement, and on IND_2023_PLFS it declared four singletons where a
three-column composite key with per-file names (fsu_h/seg_h/hhno_h vs
fsu_p/seg_p/hhno_p) merges fine. The design closes the triangle:
interpret (new, billable, consented) -> measure (existing static
machinery, extended to test hypotheses) -> prove by running (the F7
verification pass, already landed).

HARD CONSTRAINT FROM ANGELO: he is short on API tokens. No test, no
fixture, no acceptance run may make a real model call. Every test uses
an injected fake adapter. No run against IND, THA, PHL or any real
survey. The live path exists but only a person's typed yes (or a
recorded remote consent) ever reaches it.

## Part 1: the interpretation step (new module)

`Codes/relationships/interpret_datasets.py`, riding the doc-review
adapter stack the same way the label step does.

- INPUT per dataset (metadata only, NEVER raw data values): file name,
  row count, every column with its dtype, its variable label, whether
  it has value labels, its distinct count and uniqueness ratio (from
  the existing profiling machinery). Plus document excerpts gathered
  under the label step's budgets (12 documents, 25,000 chars each,
  80,000 total), reusing its ranking so sampling/design documents
  enter.
- OUTPUT, schema-validated JSON: (a) a role per dataset (household
  file, person roster, lookup table, wave file, unknown) with evidence;
  (b) relationship proposals, each:
    {"kind": "merge"|"append", "left": file, "right": file,
     "left_key": [cols...], "right_key": [cols...],
     "expected": "m:1"|"1:1"|null, "certainty": "sure"|"unsure",
     "evidence": "<document line or label text, cited>"}
- PROMPT rules mirror the label step: only these documents and this
  metadata; no outside knowledge of other surveys; "sure" only when
  the source states it plainly; omit when nothing supports; JSON only.
- CACHE: `interpretation_answers.json` beside the label cache; key =
  sha256(payload) + model id + question fingerprint (prompt + schema
  hashed). Same doctrine, same reasons.
- SIDECARS: `dataset_interpretation.json` and `.md` in the survey
  metadata folder: the roles, every proposal verbatim, and (after
  measurement) what happened to each. The md names the documents shown
  and skipped, like the label report.
- LOG: one new runlog kind `interpretation` (datasets, proposals,
  sure/unsure counts, cache hits). runlog.sentence renders it.

## Part 2: hypotheses measured by the static check

`Codes/relationships/dataset_relationships.py` gains a hypothesis
path. `analyze(stata_dir, hypotheses=None)`; each hypothesis carries
the shape above.

- MEASUREMENT, never trust: align left_key[i] with right_key[i]
  positionally, build composite values through the EXISTING
  canonicalization, and require the same thresholds the native
  composite detection requires (overlap, injectivity, measured
  cardinality). A hypothesis that fails creates NO edge and one honest
  report line: "the interpretation proposed X; measured overlap 0.02;
  not used".
- A hypothesis that passes becomes a real edge with provenance:
  `found_by: "interpretation"` vs `"shapes"` in the JSON, the report,
  and a do-file comment ("* key proposed by the interpretation step,
  confirmed by measurement").
- EMISSION: an alias-keyed merge needs renames. The PROPOSED and
  VERIFY emitters rename the using side inside its tempfile block
  (rename fsu_p fsu ...), so the F7 verification pass proves the merge
  with no new machinery.
- The verdict words, the issue kinds, and every existing behavior with
  hypotheses=None are byte-for-byte unchanged.

## Part 3: wiring into harmonization prep

`Codes/readiness/run_harmonization_prep.py`:

- TRIGGER: after the free static relationships step, when two or more
  CONSIDER datasets remain unconnected (singleton sets), offer once:
  "The shape check left N dataset(s) unconnected. Ask the model to
  read the documents and propose keys? This is a billable call.
  (yes/no)". Typed yes only; EOF/silence is no; a decline logs consent.
- On yes: run the interpretation, measure the hypotheses, and when at
  least one confirms, REGENERATE the relationships report, the
  PROPOSED do, and the VERIFY twin through the existing emission path.
  The F7 verification pass (if consented) then runs the proven twin.
- CLI: `--interpret-live` mirrors `--labels-live` exactly.
- REMOTE: the flag joins ALLOWED_REQUEST_FLAGS for harmonization-prep,
  admitted only when the request records billable_ok including
  "interpretation" (BILLABLE_FLAGS pattern). Keyboardless without that
  consent: the honest skip sentence, no call.
- CHAT: a gated verb `interpret_datasets` on SurveyTools behind its
  own typed yes, writing the same sidecars and log entries.

## Part 4: registrations

`dataset_interpretation.json`/`.md` join ARTIFACT_NAMES
(watch_and_run.py) and DATA_REPORTS (readiness_chat.py); the brief
(digest.py) gains one line: "Interpretation: N proposal(s), K
confirmed by measurement, M rejected." runlog.py carries the
`interpretation` sentence branch.

## Acceptance, all offline, fake adapter only

- IND-shaped fixture (pyreadstat, scratchpad): person and household
  files, three-column composite key, per-file suffixed names. The fake
  adapter returns the alias hypothesis; measurement confirms; the
  assembly do carries the renames and the m:1; provenance says
  interpretation.
- The liar: the fake proposes a key whose values do not overlap;
  measurement rejects; NO edge, the honest line appears, the verdict
  is what shapes alone said.
- The keyboardless run without consent skips with the sentence and
  makes zero adapter calls (the fake counts calls).
- The cache: a second run with the same inputs makes zero adapter
  calls and reproduces the sidecars.
- A decline logs consent and changes nothing.
- Schema violations from the model are refused and reported, never
  half-applied.

## Boundaries

- The interpretation NEVER creates an edge without measurement.
- Raw data values never enter a packet: metadata, shapes, and
  document text only.
- No billable call without a typed yes or a recorded remote consent.
- Verdict words and gate states untouched.
- One agent owns one file during the build.

# AMENDMENTS AFTER JUDGMENT (binding for the build)

Three judges reviewed against the real code. Three factual errors in
the proposal above are CORRECTED here; where the text above disagrees
with an amendment, the amendment wins.

1. THE FREE PASS COMES FIRST. The static check already names the
   suffix-hidden stem pairs it could not link (searched_candidates,
   reason per_file_suffixes, built near dataset_relationships.py:822-871).
   Extend the native composite search to MEASURE those candidates
   locally, at zero cost, as part of the ordinary static run: align the
   stems, canonicalize, apply the native bars. On the IND shape
   (fsu_/seg_/hhno_) this alone can close the case. The billable
   interpretation is offered only for what remains unconnected after
   the free pass.
2. REMOTE CONSENT, CORRECTED: --interpret-live goes ONLY into
   BILLABLE_FLAGS in watch_and_run.py as {"--interpret-live":
   "interpretation"}; it NEVER joins ALLOWED_REQUEST_FLAGS (the
   comment at watch_and_run.py:100-110 states this design). Add
   "interpretation" to the --allow-billable choices in
   request_run.py:54, or no request can ever record the consent. Free
   tests prove both directions: recorded consent admits the flag, no
   consent refuses with the honest sentence.
3. ONE RECORD, NOT TWO. The interpretation writes every measured
   proposal into merge_investigations.json through the existing
   survey_tools machinery, tagged source="interpretation" (rendered in
   the .md). A rejected proposal closes as dead_end with the static
   measurement text. A confirmed proposal stays "not yet run" with the
   measurement noted; only the F7 verify pass or a chat run closes it
   verified. The 3-per-pair bound counts only person-recorded entries
   (filter by source in the bound check), so the interpretation never
   drains the human budget. survey_tools exposes a module-level
   function record_interpretation_results(metadata_dir, results) that
   the pipeline calls without a chat session.
4. MEASUREMENT IS TOTAL OVER THE MODEL-LIES MATRIX. Validation before
   any read: named files exist and are CONSIDER, named columns exist
   in the profiled column lists, left != right, equal arity, arity 1-5,
   no duplicate of another proposal or of an edge shapes already
   found. A violation drops THAT proposal with one honest line naming
   the reason; a structural schema violation refuses the WHOLE answer
   through the adapter repair path. Then: read ONLY the named key
   columns (read_frame(columns=...)), canonicalize per component with
   _canon_series, and require every native bar: LINK_VALUE_OVERLAP,
   UNIQUE_SIDE_RATIO, at least one side exactly unique on the tuple,
   the canonical-collision rule. Column-restricted reads replace the
   whole-frame size guard; a file above HYPOTHESIS_READ_MAX_BYTES
   (2 GB) skips with an honest line, so a model proposal can never
   force an unbounded read. Measured cardinality ALWAYS wins over the
   model's "expected"; a mismatch is one report line, never a gate.
   An append hypothesis is measured by the EXISTING append gate
   (containment and jaccard over columns); failing it is an honest
   rejection line.
5. VERDICTS FROZEN, CONFLICTS SETTLED. Hypotheses never enter
   decide_verdicts (which can flip DISMISS to CONSIDER,
   dataset_relationships.py:608-631). Hypothesis edges join only
   between CONSIDER datasets and only for pairs with no existing
   edge; when a confirmed hypothesis contradicts a shapes-found edge,
   the shapes edge stands and the conflict is one report line. With
   hypotheses supplied, the dataset verdicts are byte-identical to
   the hypotheses=None run, and there is a test for that.
6. CERTAINTY NEVER GATES. Measure every structurally and
   membership-valid proposal, unsure included; sure/unsure and
   expected cardinality are report-only annotations. Documents rarely
   state a merge key plainly, so most honest proposals will be unsure;
   measurement is free and is the gate.
7. THE EMITTER WORK, NAMED. The fix-up block holds ONE rename per
   member today (dataset_relationships.py:1782, 1807) and composite
   links carry no rename at all. Extend: rename becomes a LIST of
   per-member {from, to} pairs; hypothesis links carry per-member
   rename maps; the using side renames to the in-memory side's names
   inside its tempfile block; link["on"] carries the post-rename
   names; one_side is filled correctly for the chain cardinality
   logic. Both PROPOSED and VERIFY emit the renames. A free offline
   test proves the emitted VERIFY text passes stata_exec.lint().
8. THE PACKET, PRECISE. ONE call per survey (a per-dataset chunk
   cannot see a pair; dataset chunking is forbidden). Sources:
   dataset_relationships.json (rows, verdicts, searched_candidates
   including the per_file_suffixes pairs that survived as unlinked and
   the pairs_searched_empty candidates), variable_completeness.json,
   one pyreadstat metadataonly read per dataset for variable labels
   and formats (the relationships profiler holds neither). Per column:
   name, dtype, Stata format or string width, variable label, the
   gld_signals claim where one exists (so the model never proposes
   sex or weight as a key part), key_meta stats where they exist,
   value-label TEXT capped at 10 code:label pairs plus the total
   count. NEVER observed_values, NEVER unlabelled_values, and a test
   asserts no data value string enters the packet. Metadata budget:
   MAX_META_CHARS_TOTAL = 40_000, full detail for candidate key
   columns (link_vars, group_vars, small_vars, suffix stems),
   name+dtype+label only for the rest, and the sidecar names what was
   trimmed. Documents: this step gets ITS OWN hint table adding
   sampling, design, report, instruction, concepts; the label step's
   DOC_HINTS is untouched. Refuse any document under a Data/
   directory and any bare tabular file doc-check did not classify as
   documentation.
9. FAILURE STATUSES MIRROR THE LABEL STEP: no_readable_documents
   (zero adapter calls, even with recorded remote consent, the skip
   sentence everywhere), model_call_failed (no partial application;
   the pipeline continues on the shapes verdict), and
   model_output_invalid, exactly as propose_from_documents.py:564-605
   does.
10. COST HONESTY. The consent question names the ceiling: one packet
    per survey plus the adapter's own repair budget, enforced through
    the existing CallBudget. The sidecar records tokens in and out
    per call. The cache is pinned at
    metadata_dir/interpretation_answers.json (survey level); the
    fingerprint hashes the prompt, the system sentence, AND the
    schema (all three, per the label doctrine at
    propose_from_documents.py:376-387). The remove_stale_outputs
    doctrine applies to dataset_interpretation.json/.md so a declined
    or empty run never leaves yesterday's proposals standing.
11. THE TRIGGER, WIDENED: offer the interpretation when the CONSIDER
    graph has two or more connected components (a one-member set
    counts as a component). One singleton beside one merged set is
    exactly the alias-key shape and must fire. Ask once; EOF is no;
    the consent entry logs the question's exact words
    (record_consent pattern, run_harmonization_prep.py:316-323). The
    chat verb interpret_datasets is the person-triggered second
    opinion and may run on a connected survey; the pipeline never
    second-guesses a fully connected one on its own.
12. REGENERATION, MECHANISM STATED: run_harmonization_prep writes the
    confirmed-and-validated hypotheses to a JSON file and re-invokes
    the dataset_relationships.py subprocess once with
    --hypotheses <file>. The second invocation re-reads the .dta
    files; that cost is stated in the report line. No patching of the
    report JSON without records.
13. REGISTRATIONS, COMPLETE: dataset_interpretation.json/.md join
    ARTIFACT_NAMES and DATA_REPORTS; dataset_interpretation.json
    joins HEADLINE_JSON_NAMES in digest.py with the phrase
    "Interpretation: N proposal(s), K confirmed by measurement, M
    rejected."; runlog gains the "interpretation" sentence branch;
    CHANGELOG.md and GLOSSARY.md land in the same push.

## Interface contract (all builders build to this, verbatim)

- Hypothesis object: {"kind": "merge"|"append", "left": "<file.dta>",
  "right": "<file.dta>", "left_key": [...], "right_key": [...],
  "expected": "m:1"|"1:1"|null, "certainty": "sure"|"unsure",
  "evidence": "<cited text>", "source": "interpretation"}.
- interpret_datasets.run_interpretation(stata_dir, metadata_dir,
  adapter, doc_root) -> {"status": one of proposals_ready /
  nothing_proposed / no_readable_documents / model_call_failed /
  model_output_invalid, "hypotheses": [...], "calls_made": int,
  "roles": [...]}; writes the two sidecars itself.
- dataset_relationships.analyze(stata_dir, hypotheses=None); CLI
  --hypotheses <json file>; report JSON gains "hypotheses":
  {"proposed": n, "measured": n, "confirmed": n, "rejected": n,
  "lines": [...]}; every edge carries "found_by": "shapes" |
  "suffix_stems" | "interpretation".
- survey_tools.record_interpretation_results(metadata_dir, results)
  writes merge_investigations.json entries tagged
  source="interpretation".
- Names: flag --interpret-live; billable kind "interpretation";
  sidecars dataset_interpretation.json / dataset_interpretation.md;
  cache interpretation_answers.json; runlog kind "interpretation".
