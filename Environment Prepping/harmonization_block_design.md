# The harmonization block: design note

Status: design and implementation record, updated 2026-09-24. Builds
1 to 6 exist: questionnaire encoding, schemas and briefs, the Python
execution engine, Stata fidelity, one-variable agent sessions, and the
section supervisor contract for candidate selection, the critical gate
and adversarial card audit. The integration corrections below bind them
to the same approved input and measured evidence. They also add the
compiled per-variable contract that makes the machine-readable part of
each GLD knowledge page binding. Interactive approvals, template assembly,
downstream change workflow, and the survey ground-truth run remain planned
builds 7 to 9. This is not a complete harmonization pipeline. Open
decisions are marked "ANGELO DECIDES". Every number in an illustrative
screen is invented; tests compute their own results.

## 1. What the block is

The harmonization block turns the assembled dataset that
harmonization-prep-2 approved into the GLD harmonized dataset, one
variable at a time, with a person approving every variable. It is built
on prep-2 and inherits its rules: the World Bank gateway is the only
model route, every billable step asks first, and every typed yes shows
what it approves.

Four principles:

1. The model reasons. Code computes. Every number a person sees is
   computed by code on the laptop, never by a model.
2. The deliverable is a Stata do-file in the GLD template. Python is
   the fast iteration engine, and Stata verifies fidelity before a
   person approves.
3. Only measured facts block. A model's opinion flags; a count decides.
4. The boundary rule (Angelo, 2026-09-23, confirmed with IT): the data
   environment is sandboxed, so a prompt or a tool answer may carry
   raw data rows and distinct values. Every PERSISTED output, the
   saved cards, the rendered screens, the reports, the logs and the
   do-files, carries no raw value. The writers make that true BY
   CONSTRUCTION through one enumeration allow-list (enumeration.py),
   never by after-the-fact scanning; the sentinel tests remain only as
   a backstop. The block's own tools still send aggregates: summary
   statistics, rates, category shares, and the provided-versus-rebuilt
   comparisons. The consent text says both, plainly.

## 2. The nine features

1. The screen and the review loop (PowerShell, approve / spawn agent /
   skip, typed consents).
2. Knowledge retrieval (question index, model-selected candidates,
   response cards, and original questionnaire pages).
3. Output structuring (the agent schemas, the compiled variable
   contract, the variable card, and the template builder).
4. Agent orchestration (variable agents in parallel, the section agent
   as checker, the change agent, budgets per agent).
5. The execution engine (the Python mirror, the statistics, the Stata
   fidelity run).
6. Validation and benchmarks (cross-variable checks, ILOSTAT and WDI
   with tolerance bands, the ground-truth evaluation).
7. The dependency graph (ordering, skip blocking, change propagation).
8. State, log and provenance (resume, the run log schema, the card as
   the audit record).
9. The model access layer (inherited from prep-2: gateway runner,
   token refresh, chain recovery, retries).

Features 5, 7 and 8 compute their results locally. Feature 2 uses a
model for every questionnaire page and, when build 6 exists, to choose
candidates from the whole inventory. Tests use fake model responses;
real questionnaire reading and variable reasoning remain billable.

## 3. The agents

* **Variable agent.** One per hard variable, fresh bounded session,
  parallel. Input: one brief. Output: one schema object that fills the
  variable card. It maps the variable, groups the responses, writes the
  Stata block, and states the source facts from which code derives its
  case (section 7). Code checks the answer and its executed output against
  the compiled contract for that variable.
  For ISIC and ISCO the local check builds the full revision-by-format match
  matrix from bundled official code lists. It separates lost-leading-zero and
  true grouped-code interpretations, counts both distinct source codes and
  affected observations, applies the one-percent review rule, and records the
  reference-file hash. A documented crosswalk is authoritative after code
  verifies its source coverage, revision targets and agreement with the final
  output. A broad source classification only triangulates the result.
* **Section agent.** The supervisor and the adversarial checker. It
  never writes a variable's code. Its candidate phase reads the full
  inventory, builds the question map leftovers and writes the candidates
  file that dispatches briefs. Its later audit phase checks every current
  card with counts-only tools (variable_stats, crosstab and
  universe_check), then flags and ranks cards for the planned review
  loop. External benchmarks remain deferred, so benchmark_compare is not
  a tool in this build. Code derives the checker verdict from validated
  flags and measured failures; the model never approves a card.
* **Change agent.** Code first: the dependency graph lists the
  downstream variables of a change; the engine recomputes their
  numbers; only re-coding uses a model. Changed variables come back to
  the person for re-approval.

Triage, per section: pure code for deterministic variables
(countrycode, year, IDs; the template locals fill them), one batched
call for the easy direct copies, a dedicated variable agent only for
the hard ones.

## 4. The question index (questionnaire extraction)

Built once per source version, then reused while its fingerprint matches.

THE MODEL READS EVERY QUESTIONNAIRE (Angelo's decisions, 2026-09-21:
most questionnaires are a mess, so code never parses one; and no
tiered input either, "just stick to llm"). Every page is sent AS THE
PAGE, a one-page PDF, never as code-extracted text: extracting the
text layer of a boxed form scrambles the reading order, and the forms
are boxes with weird, inconsistent layouts. One mode, 3 to 5 pages per
call, same prompt and entry schema for every page.
Code does the bookkeeping: splitting, batching, stitching entries
across page breaks, and saving the JSON index. There is no separate
human transcript; the questionnaire remains the human source. The encoding never reads the
data (Angelo, 2026-09-21): linking variables to questions happens
later, by the section agent's judgment over the inventory and the
list together. The doc check proves the gateway accepts document
bytes; the transcription QUALITY is not proved. Measure it with one
page before building on it.

Entry schema:

```json
{"id": "B4_q5", "block": "4", "number": "5", "page": 12,
 "text": "Age in completed years?",
 "options": [{"code": "1", "label": "...", "goto": "B4_q7"}],
 "universe": "all household members",
 "goto": null,
 "source": "page_model", "sure": true,
 "continues_from": null}
```

THE LANGUAGE RULE (Angelo, 2026-09-21): "text", every option "label"
and "universe" are always ENGLISH. When the printed language is not
English, the optional _orig fields (text_orig, label_orig,
universe_orig) keep the wording as printed, so a later step can match
the data's value labels against the form. On a bilingual page the
printed English is "text" and the other column is "text_orig". The
index header carries "language" ("multi" for bilingual), answered by
the model. Translation doubt is the entry's sure flag.

THE SKIPS are encoded as printed, never computed: a "goto" on an
option is the printed arrow ("if yes, go to 5"), a "goto" on the entry
is the unconditional jump after it, and "universe" is the printed
ask-condition. Implied universes are reasoning and happen later. Two
payoffs: the checker can walk the goto graph against the data's
missingness (the GLD schema pages demand that missingness follow the
skip pattern), and the variable agent gets the questionnaire flow, the
ICLS sequence for lstatus, as encoded fact. Skip arrows are what scans
mangle most, so goto fields carry the sure mechanism and doubtful
skips sort to the top of the skim.

Safeguards: every entry keeps its original page and all continuation
pages. The index records hashes of the PDF bytes, prompt and schema,
plus the encoder version. Both complete reuse and partial resume check
that identity. A mismatch refuses reuse; --replace-index archives the
old index and starts a separately consented encoding. Each successful
batch checkpoints atomically, so a stopped process does not lose all
completed batches. Angelo still checks sample entries against the PDF;
a stored human skim approval gate belongs to the planned review flow.

ONE INDEX PER DOCUMENT (Angelo's decision, 2026-09-23): a survey
often has several questionnaires, so the block keeps one index per
encoded document. Each index lives at
question_index/<document-slug>.json, and manifest.json beside them
lists every encoded document: slug, source path as given, page count,
encoded_utc, and entry count. The slug comes from the document file
name (lowercase, alnum and hyphen only), and a name collision gets
-2, -3. A legacy single question_index.json is read as one document,
and the first run in the new layout moves it in place and writes the
manifest; nothing is deleted. Consent, the token estimate, and the
resume state stay per document, and encoding a second document never
touches the first index. --replace-index acts per document: it
archives and re-encodes only the document named by --document, and it
refuses with a plain sentence when no --document is given and more
than one index exists. Every reader goes through one loader,
load_indexes, which returns {slug: index}. Lookups gain the document
dimension: a question id is unique across the survey as <slug>:<id>,
a bare id resolves when one document holds it, an ambiguous bare id
answers the candidate list, and a page read names its document when
several are encoded. The review loop's [p] key resolves the page
through the card's source row, whose question reference carries the
slug. The brief lists every encoded document. encoded_state and the
--state flag report, per doc-review-filed questionnaire, whether its
index exists, so readiness has a truthful answer to "is this survey
ready to harmonize".

## 5. Retrieval

Lookup-first. No vector database, no embeddings: one questionnaire of
about 200 questions with a built-in ID system does not need them.

Retrieval artifacts are the question index, the full variable inventory,
the candidates file with reasons and question citations, and response
cards with counts and labels. Adjacent-year exemplars and CSD slices are
deferred. Word overlap must not shortlist variables before the model
sees the inventory.

THE MODEL CHOOSES THE VARIABLE CANDIDATES, as in the key agent
(Angelo's rule: no word list selects). The section agent sees the full
inventory and proposes provided variables, components, or "nothing
here". Code verifies the exact section key set, names, citations,
quotes and approved source-column mappings; it does not make a semantic
selection. The saved file fits section_candidates.schema.json and
remains the candidates file that brief.py and the one-variable CLI
consume. The variable agent can overrule it through bounded searches of
the full inventory.

The candidate input is every source column in every survey file, its
dataset handle, original label, approved execution column or null,
storage metadata and safe aggregate profile. Approved crosswalk columns
are identified separately. Code may split this input only by a fixed
byte limit; it never uses names, labels, keywords or the target section
to shortlist rows. Until an explicit stored question-to-section map
exists, the first pass receives the complete question index. This is the
safe interpretation of "the section's question-index slice": the model
creates the links, and code does not guess them lexically.

The published candidate entry keeps the source keys brief.py already
reads: provided, components, dataset, variable and question. It also
records exact variable/question quotes, rejected alternatives, the
reason, certainty and flags. not_found is true exactly when provided is
null and components is empty. Code adds the input revision and derives
question_leftovers. A running or failed candidate retry retires its old
current result for consumers while keeping history.

Candidate output is one packet: every GLD target of the section, in
schema-file order, beside the same complete inventory. Code publishes
nothing until the validated answer covers the section's exact variable
set. The session has no request, turn or time budget (Angelo,
2026-09-23). It runs until the model submits or fails, and the consent
panel says so.

Building the brief is local lookup, with no model call. The brief holds
the GLD definition, its compiled binding contract, cited question
entries, references to all source pages for a split question, response
profiles, approved upstream variables, and the schemas. The compiler
reads only the page's YAML front matter. The Markdown body remains
explanatory guidance for the model and person; a prose sentence cannot
silently become an executable rule. Profiles are shared within the build
rather than rebuilt for every candidate from the same input. The variable
agent receives English question text and can call read_question(id) or
read_page(page), subject to the session's retrieval cap. read_page sends
the original one-page PDF bytes through the gateway document interface;
it does not substitute the extracted question entries for the page.
A missing or changed source PDF is an explicit retrieval failure. The
full questionnaire is not sent in the opening brief.

### 5.1 The prompt anatomy (what an agent is sent)

The variable agent's prompt, in order, stable blocks first for the
cache, the schema last:

1. SYSTEM (~600 tokens, identical for every variable agent): the role,
   the rules (metadata and aggregates only, ground every claim with a
   quote, classify first, code second), the tools and their caps.
2. GLD KNOWLEDGE (~400, same across surveys): first the binding contract
   deterministically compiled from this variable page's YAML, then the
   page's Markdown guidance. The contract carries the definition, output
   type, values or range, dependencies and any ordered source and
   imputation policy. The prose explains how to reason and cites manual
   rules, but code does not parse it into duties.
3. SURVEY CONTEXT (~200, same across the survey): country, year,
   currency, the dataset legend.
4. THE CANDIDATES (~300): the section agent's reading, marked as an
   opinion the variable agent may overrule.
5. THE EVIDENCE PACK (~1,000-2,500): the question entry; original
   PDF page references, including continuation pages; the response
   card; the allowed upstream variables. Angelo dropped adjacent-year
   exemplars and CSD slices on 2026-09-21. A later carry-forward feature
   may use our own approved cards from an earlier round.
6. THE TASK AND THE SCHEMAS (~400): the classification facts object,
   then the coding answer, plus the variable-contract schema that defines
   what code enforces; the actual tools are submit_classification,
   try_block, crosstab, read_question, read_page, search_variables,
   read_manual, and submit_coding. When the compiled variable contract
   enables a domain capability, the agent also receives one
   `run_variable_check` tool. Its `check` field lists only the checks that
   apply to the current GLD variable.

The section agent's candidate prompt swaps blocks 4 and 5 for the FULL
variable inventory plus the current question-index input, paid once and
cached across its turns. The later audit is a separate phase with its
own consent because cards and fidelity results changed in between. Its
opening is one packet that carries a compact projection of every
current card of the section, and the model reviews each card exactly
once in that one session. The spawned review agent's
prompt is blocks 1 to 3, then the whole card, the person's note verbatim,
and the round history.

The opening prompt excludes raw data rows, the full questionnaire,
unrelated cards, the whole manual, and section chat history. Capped
tools retrieve specific question entries, original pages, inventory
metadata and the target manual page. They do not provide raw data rows.
Approved upstream card summaries are part of the evidence pack.

Retrieval sources, where the blocks come from: (1) the question index
with its page images; (2) the variable inventory; (3) GLD knowledge:
the Environment Prepping/GLD Schema folder (176 pages, one per
template variable, verified complete on 2026-09-21; the reviewed GLADA
pass on 2026-09-24 enriched 149 of the 176 pages and reduced the exact
boilerplate construction notes from 114 to 22; a derivation pass
remains, with 146 empty `derived_from` and 146 empty `derives_to`
lists) plus the manual rule links; (4) the crosswalk
inventory exported from prep-2's classification. Dropped by Angelo,
2026-09-21: the adjacent-year exemplars, the CSD slice, and the
benchmark cache (ILOSTAT/WDI deferred; the card's benchmark and
prior_year fields stay nullable so a fetcher can switch them on
later). Validation is internal-only for now: the engine's statistics,
the schema pages' consistency checks, the cross-variable checks, and
the person at review.

For uncertain extraction, compare the encoded entry, the original PDF
page, and the data's own value labels. Agreement is supporting evidence,
not proof that transcription is correct. Disagreement remains visible
on the card. No prior-year do-file is included in this build.

## 6. The interface

This section separates the built section-agent phases from the planned
human review workflow. Current entry points run questionnaire encoding,
one variable, a fidelity check, section candidates, the critical gate,
or a section audit. They do not yet collect card approvals or build the
template. Every entry point validates the completed assembly and current
evidence before opening its model session.

Gate 1: prep complete (assembled.dta, plan complete). Gate 2: build
the question index (billable, one time, consent names the pages and
the tokens). Gate 3: Angelo reviews question_index.json before coding;
the encoder writes JSON only, so the JSON file is what he reviews,
sample entries against the PDF. Gate 4: "Begin
harmonization?" with the section table (variables per tier, estimated
requests, BILLABLE).

THE CRITICAL VARIABLES GATE runs right after the section agent's
first inventory pass, before any section is coded. The list is one
named constant, CRITICAL_VARIABLES = (weight, lstatus). For each one,
the model's inventory answer says whether a source exists (provided or
components), with the rejected candidates listed. When one is missing:

* a RED flag: "the variable weight is not available in the data",
  with the search evidence, and the person confirms it is truly
  missing (a weight under a nonsense name is what the person can
  catch here);
* then the choice: [d]raft the email, a spawned model session drafts
  the request from the survey's facts (the survey id, the round, the
  missing variable, and what GLD needs it for), one schema-forced
  answer behind its own BILLABLE consent, saved to
  Work/harmonization/emails/ for editing, never sent by the pipeline;
  or [w]aive, typed and logged like prep's waivers;
* either way the run continues: the variable is coded in its template
  place as missing, its card says "requested from the provider" or
  "waived", and every dependent card says "unweighted" until a weight
  arrives. A later delivery comes in through the change agent path.

The gate reports by exception: a critical variable with a source gets
NO line, and when every critical variable has one the gate is silent
and the run goes straight to the sections. They are coded in their
template places as ordinary variables (weight usually case E, lstatus
B or C). The section order forces weight and the IDs before any
variable whose card shows a rate.

The durable gate is Work/harmonization/critical-gate.json. Its state is
versioned against the assembly and candidate evidence. A found source
makes no finding, so a fully found gate is clear and silent. A missing
source records a finding and the state needs_confirmation. If the person
says the source was overlooked, the gate stays unresolved while a new
candidate pass starts; its new candidate receipt makes the old gate
stale. A confirmed missing source reaches resolved only after an
explicitly requested email draft exists or a nonempty typed waiver is
logged. Drafting is one BILLABLE model call behind its own consent; a
declined consent drafts nothing, and the gate still resolves by
waiver. The draft is editable and has no send tool. When a gate
resolution exists, brief.py adds the gate summary string to the
brief's survey-context block, so a confirmed missing weight stays
visible as unweighted until the change-agent path replaces it.

The audit reads only current succeeded cards whose candidate and input
receipts still match. The model submits grounded semantic or measured
flags under section_audit.schema.json. A measured flag cites a local
tool receipt. Code adds mandatory measured flags, derives each checker
verdict, saves that exact checker in the audit artifact, and records
updates through the card revision history without changing logic,
numbers or review state. The model answer omits the checker field. The
section audit pointer is published last. Missing, stale, retired or
partially updated cards make the audit incomplete, so the later review
loop cannot treat it as current. A Stata disagreement is a flag; a null
fidelity result remains visibly not run.

The audit session, like the candidate session, has no request, turn
or time budget (Angelo, 2026-09-23). Each phase has its own typed
consent, and the consent says the session runs until the model submits
or fails. The shared transport always disables hidden SDK retries.

Per section: "now running section 3: demography", the dataset legend
(D1, D2, ...), agent progress lines, the engine's statistics, one Stata
fidelity run behind a typed yes, the section checker's flags, then the
review loop.

Review keys (fixed, Angelo 2026-09-23): [a]pprove, [s]pawn agent
with a note, [k]skip, plus [u]ndo (the last approval or skip of the
session, one level) and [p] (open the cited questionnaire page of the
card's first SOURCE row with the platform opener; on a failure the
loop prints the path).

* Approve stamps the card file immediately (review.state,
  approved_by, approved_at, through the card revision machinery) and
  hands the block to the template builder. The confirmation carries
  both bearings: "approved -> template  (labor 1 of 31; survey 44 of
  176)". The prompt carries the variable name ("empstat > ").
* Spawn agent takes the rest of the line as the note and starts a
  fresh variable agent that receives the WHOLE card plus the note;
  its answer overwrites mapping, logic and numbers; review.history
  keeps every round with the note and the outcome. The answer comes
  back as a summary, not a reprinted card: the note, the changed
  logic lines, the refreshed NUMBERS line, and "flag cleared" or the
  remaining flags. The person approves from that summary (Angelo,
  2026-09-23).
* Skip stamps the card skipped and it returns at the end of its
  section, where the loop offers the skipped cards once: "N skipped
  (names): review them now? [y]es [n]o".

Within a section the review order is: flagged cards first, then
cards with transforms, then clean, and the section banner names the
flagged variables ("section checker: 2 flags (empstat, wage)"). On a
restart the loop prints the resume banner ("demography 9 of 9
approved; labor at card 19 of 31 (18 approved, 1 skipped)") and opens
the first pending card. The loop is offline, makes no model call and
adds no billable step; its one model-shaped action, the spawn, goes
through an injected seam. Implemented in review.py.

Change agent on a later edit: it lists the approved dependents, the
engine recomputes them, and the changed ones come back for
re-approval. ANGELO DECIDES: one at a time, accept-all, or hold;
proposal: forbid accept-all for labor variables.

ANGELO DECIDES: the Stata fidelity run per section before review
(approve Stata-confirmed numbers, costs one run per section) versus
one run at the end (cheaper, approvals rest on mirror numbers).

## 7. The variable card

One card per variable. Code builds it from the agent's answer, the
engine's numbers and the checker's flags. The screen renders it, the
file keeps it, the approval is stamped into it. Files:
Work/harmonization/cards/<variable>.json is the saved machine record.
The renderer produces terminal text; automatic per-card Markdown export
is not implemented. The review loop is implemented in review.py, and a
free end-to-end walk of the block is implemented in simulate.py;
template generation remains build 7.

Rendering rules: WHAT, SOURCE (one data/question table), UNIVERSE,
LOGIC, MAP, NUMBERS, TRANSFORM when needed, AGENT NOTES when present,
CONTRACT when a semantic source judgment still needs review, CHECKER,
then the key row. Use a blank line between blocks. Tables
never wrap; a too-long table cell truncates, and the whole content
lives in the card file. The LOGIC block always prints every line
(Angelo, 2026-09-23: no line truncation in LOGIC). A MAP over the row
cap truncates, but the truncation protects the exceptions: every
"?? unmapped" row and every missing-code row always shows, the
remaining slots go to the biggest mapped rows, and the count line
says "all mapped" only when that is true of the hidden rows, as in
"(270 more rows in the card file, all mapped)". The NUMBERS block
shows the missing share next to the missing count, one decimal,
computed as missing over n plus missing. The UNIVERSE line names
logic.depends_on by exception: a non-empty list adds
"  (uses lstatus, card 33)", with the card number when the
dependency's card exists and the bare name otherwise. The MAP table
shows every observed raw code (an unmapped one renders as "??
unmapped" in yellow), the dataset legend is per section. Color is
print-time only, one function (colorize): red for a contradiction or
a stoppage, yellow for a judgment call, green for the
section-complete summary line alone; the renderer's text and the
goldens stay plain (Angelo, 2026-09-23).

Core schema (shared by every case):

```json
{
  "survey": "...", "section": "...", "variable": "...",
  "definition": "...",
  "case": "A",
  "transforms": [],
  "display_case": "A",
  "mapping": {
    "sources": [
      {"variable": "B4_q6", "dataset": "D1",
       "question": {"id": "B4_q6", "page": 12, "text": "..."},
       "note": ""}
    ],
    "evidence": "...",
    "alternatives_rejected": [{"id": "...", "why": "..."}]
  },
  "case_evidence": {},
  "logic": {
    "universe": "...", "stata_block": "*<_x_>...*</_x_>",
    "response_map": [{"raw": "1", "raw_label": "...", "gld": 1,
                      "gld_label": "..."}],
    "missing_tokens": [], "depends_on": [], "feeds": []
  },
  "numbers": {
    "engine": {"statistics_version": 2, "kind": "numeric",
               "scope": "all_assembled_rows", "rows": 0,
               "n": 0, "missing": 0, "by_category": {},
               "missing_codes": {}, "min": null, "max": null, "mean": null},
    "source_counts": null,
    "stata_agrees": null,
    "prior_year": null, "benchmark": null
  },
  "contract_validation": {
    "contract_version": 1, "variable": "...",
    "contract_sha256": "...", "source_name": "...",
    "source_sha256": "...", "status": "pass", "checks": []
  },
  "agent_flags": [],
  "checker": {"verdict": "not_run", "flags": []},
  "review": {"state": "pending_review", "history": [],
             "approved_by": null, "approved_at": null}
}
```

The MAP table joins response_map to numbers.source_counts, which counts
raw source responses. numbers.engine describes only the harmonized output:
its measured numeric/string type, counts, missing-code split and numeric
summaries. Optional weighted summaries identify the weight and positive,
nonmissing weighted rows; n and missing remain unweighted row counts.
The scope is all assembled rows, not an inferred filter from the textual
universe sentence. Old cards remain readable, but fidelity requires
recomputed version-2 statistics instead of guessing their meaning.

Agent doubts are retained in agent_flags and shown as AGENT NOTES.
checker.verdict defaults to not_run. A successful schema or statistics
check is not a section supervisor review. contract_validation is a
code-written receipt. It names the contract version and variable, hashes
both the canonical compiled contract and its source page, and records the
checks that ran. A `pass` receipt means those executable checks passed; it
is not human approval or a section-agent verdict. A `review_required`
receipt adds the CONTRACT block and changes the approve text so the person
confirms the remaining source judgment. provenance keeps the submitted
answer, measured evidence, final block hash and input revision.

The screens below illustrate cards whose checker has already returned
ok. Newly generated cards say "Review has not run". The example code is
abbreviated; executable crosswalk merges require keep(master match).

### 7.1 The approved renderings (the ground truth for the screen)

Angelo approved these three screens. The renderer must match their
shape exactly: the header line, the block order, the blank line
between blocks, the column layout of the tables, and the key row.
Every number in them is invented.

A plain variable, empty transform list, checker ok:

```
-- demography 2 of 9: age -------------------------[ A ]--[card 2]--

  WHAT       Individual age  (GLD: integer, years)

  SOURCE     variable   in    question                          page
             --------   --    ------------------------------   ----
             B4_q5      D1    B4 q5  "Age in completed years"     12

  UNIVERSE   all household members

  LOGIC      gen age = B4_q5
             replace age = 98 if age > 98 & age != .

  NUMBERS    n 596,686   missing 214 (0.0%)   min 0  max 98   Stata agrees

  CHECKER    ok

  [a]pprove     [s]pawn agent with a note     [k]skip
```

A lookup, the TRANSFORM block above the key row:

```
-- labor 12 of 31: occup_isco --------------[ A + lookup ]--[card 38]--

  WHAT       Occupation, ISCO-88  (GLD: 4-digit code)

  SOURCE     variable   in    question                          page
             --------   --    ------------------------------   ----
             B51_q6     D3    B5.1 q6 "Occupation (NCO-68)"       28
             nco_68     D14   (crosswalk: India_occup_corr...)     -

  LOGIC      merge m:1 nco_68 using "`path_in_stata'/India_occup..."
             gen occup_isco = isco_88

  MAP        (300 codes; the 15 biggest shown; 285 more in the card file)

  NUMBERS    n 227,802   missing 1,204 (0.5%)   Stata agrees

  TRANSFORM  lookup: NCO-68 -> ISCO-88 through India_occup_correspondences.dta
             unmatched: 3 codes, 412 rows -> missing   [listed in the card]

  CHECKER    ok

  [a]pprove     [s]pawn agent with a note     [k]skip
```

An imputation on a provided-only source, the changed approve key:

```
-- labor 19 of 31: wage --------------[ B2 + imputation ]--[card 45]--

  WHAT       Wage, main job  (GLD: continuous, local currency)

  SOURCE     variable   in    question                          page
             --------   --    ------------------------------   ----
             wage_band  D3    B5.3 q15 "Weekly wage bracket"      31
             (none)     -     components asked, not captured       -

  UNIVERSE   employed wage workers  (uses lstatus, card 33)

  LOGIC      gen wage = 60  if wage_band == 1    // bracket 20-100
             gen wage = ...

  MAP        12 brackets -> midpoints  [full table in the card file]

  NUMBERS    n 84,310   missing 2,101 (2.4%)   Stata agrees
             mean under lower bound 1,050 | midpoint 1,240 | upper 1,430

  TRANSFORM  imputation: bracket midpoint; top bracket = 1.5 x its
             lower bound (4.1% of earners sit there)
             note: NSO bands only; the exact wage was never captured (B2)

  CHECKER    ok

  [a]pprove (this accepts the stated assumption)   [s]pawn   [k]skip
```

The MAP table's full form, when it renders (raw label and gld label
paired, the rows column joined in from the engine's counts, a
"rejected:" line under SOURCE when alternatives were rejected):

```
  SOURCE     variable   in    question                             page
             --------   --    ---------------------------------   ----
             B4_q6      D1    B4 q6  "Current marital status?"      12

             rejected: B4_q9 (refers to the spouse)

  MAP        raw   raw label            ->   gld   gld label          rows
             ---   ------------------        ---   --------------  -------
             1     never married             1     Never married    301,422
             2     currently married         2     Married          260,050
             9     not recorded              .     (missing)            214
```

The SOURCE geometry for the empty-side cases: a data row with no
question reads "(not asked: NSO-derived)" in the question column; a
question with no variable reads "(none)" in the variable column. A
FLAG from the checker renders as the CHECKER block's content with the
suggestion on the next line, as in:

```
  CHECKER    FLAG (universe): 3,120 persons aged 0-9 are married
             suggestion: add the age >= 10 universe, as 1994 did
```

A checker verdict of flag changes the approve key to the third
variant. When the imputation wording also applies, the flag wording
wins, because an unresolved objection outranks a stated assumption
(Angelo, 2026-09-23):

```
  [a]pprove (this overrides the open flag)   [s]pawn   [k]skip
```

One SOURCE row is one pairing claim: "this variable answers this
question". Rows may have one side empty; the geometry carries the
case.

### 7.2 The BENCHMARK block

The owner approved this block on 2026-09-23 through the GEO 2024
mock. The block compares our weighted rates against three sources:
the WDI API, the ILOSTAT API, and the survey's own published report.
It renders directly after NUMBERS and before TRANSFORM. Every number
below is invented; the shape is the ground truth:

```
  BENCHMARK  weighted, age 15+            ours    WDI   ILOSTAT   report
             -------------------------   -----   ----   -------   ------
             ⚠ employment rate            47.1   56.9         -     47.1
             ⚠ unemployment rate          13.9   11.6       7.5     13.9
             ⚠ share agriculture          16.0   34.8      32.7        -
             (ILOSTAT shares computed from published counts)
```

The rules:

* **Applicability.** The block appears only on a variable whose GLD
  schema VAR page declares benchmark rows under a top-level
  `benchmarks:` key. A page without the key means no block. The row
  ids live in `ROW_DEFINITIONS` in benchmarks.py, and the pages
  declare them for lstatus (the six rates), empstat (the four
  status shares), ocusec (the public-sector share), and
  industrycat10 and industrycat4 (the three sector shares).
* **The dash.** A missing source renders a dash. It is an honest
  hole, never a zero, and it never flags.
* **The band.** A breach is |ours - source| over the band, on
  numeric pairs only. The band default is 1.5 percentage points and
  is PROVISIONAL (ANGELO DECIDES). It is stored in benchmarks.json
  and a person may hand-edit it there.
* **Breach to flag.** A breached row carries the leading "⚠ " mark
  and appends one checker flag whose text states the numbers only.
  The card then takes the existing FLAG key row, and approve
  overrides the open flag. The block never blocks approval. The
  flag renders as:

```
             FLAG (benchmark): share agriculture: ours 16.0 vs WDI 34.8 / ILOSTAT 32.7, band 1.5
```

* **The counts note.** An ILOSTAT share computed from published
  counts carries the note "computed from published counts" in the
  cache, and the block prints the note once as its trailing line.
* **The allow-list.** The block persists only numeric aggregates
  and the labels of `ROW_DEFINITIONS`. The gate `clean_benchmark`
  drops a foreign label and turns a non-number value into the dash,
  and both the attacher and the renderer pass through it.

## 8. The typology: the source case and the transforms

The board debate of 2026-09-21 settled the structure, on Angelo's own
challenge ("why is J not A?"): the old flat list fused two questions.
The card now answers them separately.

* **case** (one letter) answers WHERE the value comes from: the source
  geometry. Letters A to I below. The old J and G are DELETED as
  cases: a lookup and an imputation are transforms, not sources. The
  letter G is retired, not reused.
* **transforms** (a required list, possibly empty) answers WHAT was
  done to the value. Each entry is {"type", "component", "detail"},
  with type one of arithmetic, lookup, imputation. The empty list is
  the spelling of "no transform"; there is no "none" value.
* **display_case** is derived and render-only ("B2 +
  imputation(brackets)"), written by a fixed function, never by the
  agent.

Duties compose. SOURCE_REQUIREMENTS (nine rows, by letter) plus
TRANSFORM_REQUIREMENTS (three rows, by type); the checker enforces the
union over the card's case and every transform entry. Transform duties
are unconditional, whatever the source:

* arithmetic owes the formula, one line.
* lookup owes the crosswalk file name, a matching approved inventory
  entry and executed join, and the unmatched keys, counted and listed:
  the card carries the counts and the unmatched codes themselves,
  capped at the enumeration cap with a count of the rest. Its
  missing/nonmissing output disposition must also be measured.
* imputation owes the one-sentence assumption, the sensitivity (the
  statistic under lower bound, midpoint and upper bound), the explicit
  top-bracket rule with its share, and the approve prompt changes to
  "approve (this accepts the stated assumption)". Every imputation
  record stays on the card. When imputation creates an intermediate
  helper, its sensitivity names that helper and says it is measured
  before later transforms; final-target statistics remain separate.
  A survey-level assumptions register belongs to the planned
  section/review workflow.

Guard rails, because two fields can disagree where one could not:

* VALID_PAIRS rejects the impossible cards: case D, F or H with a
  non-empty transform list.
* A free code cross-check requires a lookup transform for an executed
  crosswalk merge. A response interval mapped to its known midpoint
  requires a disclosed imputation. Source bounds and measured output
  are checked independently of the model's stated transform type.
* The classifier prompt asks the two questions in order, and the agent
  must quote the raw variable or question that grounds the source
  answer.

Rendering: a card with an empty transform list looks exactly like a
plain card. A non-empty list prints one TRANSFORM block directly above
the approve prompt, so the assumption or the unmatched count is the
last thing read before the yes.

Kept dissent (the two-axis purist): B1/B2 also smuggle a transform
fact onto the source axis and should collapse into provided-only
versus provided-and-components. The tripwire: if audits show agents
confusing B1 with C, or B1 cards duplicating a rebuild in transforms,
the collapse lands.

### 8.1 The classification object and the decision tree

Classification comes first, as its own schema-forced answer, before
any coding. The agent asserts FACTS; code derives the LETTER through
one decision tree, written once. A wrong letter is then impossible,
only a wrong fact, and most facts are verified by code for free (a
named variable must exist; a named question must be in the index; a
quote must match the real text; a "false" must carry the searched
lists).

```json
{"variable": "wage",
 "facts": {
   "provided_in_data":       {"answer": true, "variable": "wage_band",
                              "quote": "Weekly wage bracket"},
   "components_in_data":     {"answer": false, "searched": ["D3", "D5"]},
   "asked_in_questionnaire": {"answer": true, "question": "B53_q15",
                              "quote": "Weekly wage..."},
   "captured_exactly":       {"answer": false, "why": "12 brackets"},
   "twins":                  {"answer": false},
   "constant_from_identity": {"answer": false}},
 "expected_transforms": [{"type": "imputation",
                          "why": "a point must be picked inside each bracket"}],
 "sure": true, "note": "..."}
```

The tree: constant_from_identity -> H; twins -> I; provided and
components -> B1; provided only: asked -> B2, not asked -> E;
components only -> C (one component -> A); nothing in data: asked ->
D, not asked -> F. The facts are stored, the letter re-derives, so a
later change to the tree (the kept dissent) re-classifies history for
free. VALID_PAIRS checks expected_transforms against the derived
case; the transforms found in the finished code are cross-checked
against expected_transforms at the end. A failed validation bounces
to the agent once with the named fault; a second failure flags the
variable for the person.

A knowledge page may also declare an ordered source_policy. In that case
classification owes a `contract_source` object in addition to the six
facts. It names the selected option and the same source names used by the
verified facts. With an approved assembly those are materialized execution
columns; the coding map separately keeps the original raw citation and maps
either spelling to that execution column. An ambiguous alias is refused. If it
selects a fallback, it must account for every higher-priority option as unavailable
or unusable, name where the agent searched, and explain why. Code verifies
that the option exists, the order is complete, the selected variables are
grounded in the facts and mapping, the final block actually depends on
them, and the eventual transform is allowed. A no-source option requires
an all-missing output. Code cannot prove a semantic evidence claim such as
whether an exact age is expressed in completed years, or whether a usable
preferred source does not exist. Those judgments are therefore carried to
the card as `review_required`; the status does not mean the contract
failed, and it does not approve the source.

The age contract is the first policy with a strict fallback. A usable
exact age in completed years comes first. Supported birth and interview
dates come second. An age band may be used only after both preferred
sources are accounted for. The interval bounds must come from a value
label or linked questionnaire option, and the coding answer must declare
the imputation. Every observed category whose value label or question
option is an interval must appear in the declared brackets, so an omitted
band cannot silently become missing. A closed integer band uses the lower integer median,
`floor((lower + upper) / 2)`, so 25 to 34 becomes 29. A final open upper
band uses its lower bound, so 85 and above becomes 85. An open lower band
is forbidden. Exact age may arrive as numeric text: `real()` is allowed only
as a lossless storage normalization, and undeclared nonnumeric values refuse.
Age-band codes may be numeric or text; text identities match exactly and
still require printed questionnaire or value-label evidence. If none of the
source forms is usable, age remains missing.
The reviewer confirms that an exact source is in completed years, or
confirms the absence or unusability of each preferred source when a
fallback was selected. For the date-component path, code proves only that
every selected component feeds the output and that the output satisfies the
age type and range. Its receipt remains `review_required`: the person must
confirm the birth and interview roles, date units and formats, interview
reference date, and completed-years calendar logic. The runtime does not
claim to verify those calendar semantics.

The source cases:

**A. Direct.** One raw variable, one question. Example: age.
* sources: exactly one row, both sides filled.
* case_evidence: none required.
* checker duty: label, question and value labels agree; the map covers
  every observed code.

**B. Provided AND askable.** An NSO-computed variable exists, and the
underlying questions exist too. Example: employed / lstatus. Two
sub-cases, split by whether the component VARIABLES are in the data:

*B1: the components are in the data.* The rebuild runs.
* sources: the provided variable's row, plus one row per component
  variable with its question.
* case_evidence.comparison: {"provided": "employed", "rebuilt_from":
  ["B51_q3", "..."], "agreement_share": 0.984, "who_differs": "unpaid
  family workers", "choice": "rebuilt", "why": "GLD follows ICLS; the
  NSO definition excludes unpaid family work"}.
* checker duty: the cross-tab of provided versus rebuilt was measured;
  the choice names who differs; the card shows the agreement share.
* The default choice is rebuilt per the GLD definition. The provided
  variable stays as a free validation benchmark, and the disagreement
  cell documents how the NSO's definition differs.
* Flag: a PERFECT match (100.0%) on a definitional variable is itself
  a flag. It can mean the agent copied the provided logic instead of
  applying the GLD definition. The checker reads it, never takes
  comfort from it.

*B2: the questions were asked, but only the provided variable is in
the data.* No rebuild is possible.
* sources: the provided variable's row, plus the question rows with
  the data side empty.
* case_evidence.comparison: {"provided": "employed", "rebuilt_from":
  [], "choice": "provided", "why": "components not captured; the GLD
  definition cannot be applied"}.
* checker duty: the card says plainly that the definition is the
  NSO's and a component rebuild was unavailable. External ILOSTAT/WDI
  comparisons are deferred and must not be claimed as completed.

**C. Components only.** No ready variable; built from several
questions. Example: lstatus from seven activity questions.
* sources: one row per component.
* case_evidence.construction: {"order": ["employment first",
  "then unemployment", "then OLF"], "rule": "ICLS-13 priority order",
  "components_missing_handling": "..."}.
* checker duty: the priority order is stated; every component is in
  depends_on; the categories are exhaustive and exclusive (measured:
  no person in two states, none in zero).

**D. Asked, not captured.** The question exists; no variable holds it.
* sources: one row, data side empty.
* case_evidence.not_captured: {"searched": ["D1", "D2", "..."],
  "note": "no variable in any dataset matches"}.
* logic: gen <var> = . with the template comment naming the question
  and the page.
* checker duty: the search covered every dataset of the survey.

**E. Provided, no question.** An NSO-derived variable with no question
behind it. Example: weights, strata, PSU.
* sources: one row, question side "not asked: NSO-derived".
* case_evidence.derived: {"accepted_because": "sampling design
  variable; the design documents describe it", "document": "...", or
  "none found"}.
* checker duty: for a weight, the weighted totals were computed and
  are plausible (population magnitude); the card says which document
  describes it, or that none does.

**F. Absent.** Not in the data, not in the questionnaire.
* sources: empty.
* case_evidence.absent: {"index_searched": true,
  "candidates_rejected": [{"id": "...", "why": "..."}]}.
* logic: gen <var> = . (GLD requires the variable to exist).
* checker duty: the index search really ran; the rejections read
  sensibly.

**G. Retired.** The old "needs a translator" is now the transform
lookup on whatever source case the variable has (usually A). Historic
cards migrate mechanically: case G becomes the source as found plus
transforms [lookup].

**H. Constant.** From the survey's identity, not from the data.
Example: countrycode, year, survname.
* sources: one row, "from the survey folder name / the template
  locals".
* case_evidence: none. Tier: pure code, no agent.
* checker duty: the constant agrees with the folder name and the
  template locals prep-2 wrote.

**I. Conflicting twins.** Two or more variables claim the same
concept. Example: marital in Block 3 and Block 4.
* sources: one row per twin, all data sides filled, the same question.
* case_evidence.twins: {"candidates": [{"variable": "...", "dataset":
  "...", "n": 0, "missing": 0}], "disagreement_share": 0.021,
  "winner": "...", "why": "asked of the person, not the head; fewer
  missing"}.
* checker duty: the disagreement was measured on the matched rows; the
  loser's counts are on the card; the reason names a fact, not a
  preference.

**J. Retired.** The old "coarser than GLD" is now the transform
imputation on whatever source case the variable has. The bracketed NSO
wage is case B2 plus transforms [imputation]; its card carries the B2
duty and the full imputation duty at once, which no flat letter could
express.

The line between the transform types: arithmetic loses nothing, a
lookup translates codes and invents nothing, an imputation invents a
value inside a known range. Choosing between two existing measurements
is not a transform; it is the source case B.

## 9. Token economy

* The question index is the one place that pays for the scan, once.
* Variable agents never carry the questionnaire; briefs are ~2,500
  tokens.
* Statistics are computed by code and refreshed free on every change;
  the model only reads finished numbers.
* Prompts put the stable content first (cache prefix); the per-variable
  content last. The approve-one-at-a-time pause busts provider caches,
  so the design runs the whole section first and reviews after.
* Confirm with the platform team whether maifactory passes the
  cached-token discount through.
* Section 1 and 2 boilerplate costs zero tokens (tier: code).

## 10. Validation and ground truth

* Internal: universe checks, exhaustive maps, cross-variable
  consistency (the employed have an industry; hsize matches the
  roster).
* External, deferred: ILOSTAT and WDI rates for labor and education,
  with a tolerance band. The fetcher exists in benchmarks.py and
  feeds the BENCHMARK block of section 7.2. It runs only after a
  plain yes, and only the country code and the year leave the
  machine. ANGELO DECIDES: the band (the provisional default is 1.5
  percentage points).
* Ground truth: run the block on a survey GLD already harmonized
  (IND_1999_EUS itself qualifies) and compare variable by variable
  against the published do-file and data. This is the regression
  benchmark for every prompt change.

## 11. Build order and current integration contract

The build plan beside this note is the status record:

1. Questionnaire encoder: every page goes to a model as a PDF.
2. Four core schemas, the per-variable contract compiler, card renderer,
   brief builder and free metadata passes.
3. Python interpreter of the Stata subset and local statistics.
4. Stata fidelity against the same input and code.
5. One-variable model session with scripted fake coverage.
6. Section supervisor: full-inventory candidates, the weight/lstatus
   critical gate, and revision-safe adversarial card audit.
7. Planned: interactive approval flow and GLD template builder.
8. Planned: dependency updates, downstream recomputation and re-approval.
9. Planned: whole-survey ground-truth evaluation.

The integration corrections to builds 1 to 5 enforce these contracts:

* Execution uses the completed, approved assembly and its final row key.
  The assembly receipt records its file hash, approved plan, source-column
  lineage, crosswalks and approved upstream cards. Raw respondent files
  provide attribution metadata; the first candidate cannot select a
  smaller execution dataset. Python materializes approved upstream blocks
  in dependency order. Fidelity verifies the same assembly and revisions.
* Coding preserves input and upstream columns and the row set. A supported
  crosswalk merge must spell keep(master match), so the unchanged block
  has the same behavior in Python and Stata.
* Final submission reruns the final block and recomputes B1/twins
  comparisons, lookup counts and imputation sensitivity locally. Earlier
  trial comparisons cannot certify changed code. Imputation bounds must
  match clear source value labels or linked questionnaire options; unclear
  wording needs clarified evidence. Numeric receipts identify the final
  code and input; model prose stays separate from measurements.
* `variable_contract.py` compiles the binding part of every GLD knowledge
  page from YAML alone and validates it against
  `variable-contract.schema.json`, the fourth core per-variable schema.
  It refuses malformed or unknown fields. The same contract is included
  in the brief and enforced at classification, coding, trial execution
  and final submission. Executed output must exist and match its declared
  physical storage kind when the page declares or implies one, integer
  duty, allowed codes, their canonical labels, and inclusive range;
  Boolean and non-finite populated values are refused. The card receipt records
  counts only and separately hashes the binding contract and its source
  page; explanatory Markdown changes only the page hash.
  Fidelity and section audit freshly compile that recorded page and refuse
  a stale source or contract hash. A legacy card without a contract receipt
  is explicitly flagged for recomputation.
  All 176 knowledge pages compile under this contract while retaining
  their Markdown as explanatory guidance.
* Every compiled variable contract also carries a versioned tool plan.
  One registry maps 134 of the 176 variable pages to fourteen domain
  capabilities: age, functional difficulty, household relationship,
  education attainment, labor-force state, employment arrangement, wage,
  work time, ISIC, ISCO, survey weights, identifiers and panels, geography,
  and migration. A page can narrow a check or make it required through
  `binding.checks`. The model names an enabled capability and supplies its
  declared arguments; it never selects a Python function. Each check runs
  locally against the scratch frame and returns only counts, flags and
  hashes. A called check runs again against the final coding block before
  its receipt enters the variable card.
* Each variable has an explicit current attempt under
  Work/harmonization/revisions/<variable>/current.json. Starting a retry
  retires its former current result. A failed retry cannot expose the old
  card as a successful current result. Prior cards and approvals remain
  in history; fidelity and review updates also preserve earlier revisions.
* PDF retrieval sends actual document bytes. Index reuse/resume checks
  document, schema and prompt hashes plus encoder version. Replacement
  archives the old index, and each successful batch writes a checkpoint.
  Each questionnaire document has its own index, archive and consent
  (see the one-index-per-document rule in section 4).
* The variable agent keeps its own approved budgets, checked before
  each model HTTP request, including failed attempts and transport
  recovery. The section candidate and audit sessions have no budgets
  (Angelo, 2026-09-23); they run until the model submits or fails.
  Every session disables hidden SDK retries and stops further requests
  when it ends. Accounting belongs to the session, so parallel agents
  do not share a process-global request allowance.

Tests use fake model adapters and, where installed, real Stata. Passing
synthetic tests does not establish questionnaire transcription quality
or prove a whole-survey harmonization. Those require the owner trial and
build 9. External benchmark fetchers remain deferred.

## 12. Open decisions (ANGELO DECIDES)

1. Review keys a / s / k.
2. Stata fidelity per section versus at the end.
3. Re-approval after a change: one at a time / accept-all / hold, and
   whether accept-all is forbidden for labor.
4. The ILOSTAT/WDI tolerance bands.
5. The name of the duplicate sequence variable in prep-2 (placeholder
   dup_seq).
6. Whether the provided-versus-rebuilt default (rebuilt wins) holds for
   every case B variable.
7. The default imputation transform rule for a variable whose binding
   contract and GLD precedent specify none (midpoint? lower bound?), and
   the default top-bracket rule. Age is already fixed: lower integer
   median for closed bands and the lower bound for the final open upper
   band.
