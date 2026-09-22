# The harmonization block: design note

Status: draft for Angelo, 2026-09-21. Nothing here is built. The open
decisions are marked "ANGELO DECIDES". Every number in an example is
invented.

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
4. This block sends AGGREGATES to the model: summary statistics, rates,
   category shares, and the provided-versus-rebuilt comparisons. The
   consent text says so once, plainly.

## 2. The nine features

1. The screen and the review loop (PowerShell, approve / spawn agent /
   skip, typed consents).
2. Knowledge retrieval (question index, link table, exemplars,
   response cards).
3. Output structuring (the agent schemas, the variable card, the
   template builder).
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

Features 5, 7 and 8 need no model. Feature 2 needs one only for
scanned pages and unlinked leftovers. Build the free parts first: they
are also the riskiest.

## 3. The agents

* **Variable agent.** One per hard variable, fresh bounded session,
  parallel. Input: one brief. Output: one schema object that fills the
  variable card. It maps the variable, groups the responses, writes the
  Stata block, and names its case (section 7).
* **Section agent.** The supervisor and the adversarial checker. It
  never writes a variable's code. Jobs: build the question map
  leftovers, dispatch briefs, then check what comes back with
  counts-only tools (variable_stats, crosstab, universe_check,
  benchmark_compare), flag, rank, and run the review loop.
* **Change agent.** Code first: the dependency graph lists the
  downstream variables of a change; the engine recomputes their
  numbers; only re-coding uses a model. Changed variables come back to
  the person for re-approval.

Triage, per section: pure code for deterministic variables
(countrycode, year, IDs; the template locals fill them), one batched
call for the easy direct copies, a dedicated variable agent only for
the hard ones.

## 4. The question index (questionnaire extraction)

Built once per survey, then frozen and reused.

THE MODEL READS EVERY QUESTIONNAIRE (Angelo's decisions, 2026-09-21:
most questionnaires are a mess, so code never parses one; and no
tiered input either, "just stick to llm"). Every page is sent AS THE
PAGE, a one-page PDF, never as code-extracted text: extracting the
text layer of a boxed form scrambles the reading order, and the forms
are boxes with weird, inconsistent layouts. One mode, 3 to 5 pages per
call, same prompt and entry schema for every page.
Code does the bookkeeping: splitting, batching, stitching entries
across page breaks, and the skim render. The encoding never reads the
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
 "source": "scanned_page_model", "sure": true,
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

Safeguards: every entry keeps its page number (the receipt), and
Angelo skims the rendered index for ten minutes before any coding
starts.

## 5. Retrieval

Lookup-first. No vector database, no embeddings: one questionnaire of
about 200 questions with a built-in ID system does not need them.

Build-time artifacts: the question index; the link table (question
codes in variable names, prep-2's label-proposal links, word overlap,
each link with its evidence and a sure mark); the exemplar table (the
same variable's block cut from an adjacent-year GLD do-file); the
response cards (categories, counts, value labels, from the profile).

THE MODEL CHOOSES THE VARIABLE CANDIDATES, as in the key agent
(Angelo's rule: no word list selects). The section agent's opening
view lists every variable of the section's datasets, metadata only,
and in one pass it names, per GLD variable, the provided candidate,
the component candidates, or "nothing here", each with a reason. Code
supplies EVIDENCE (the prior-year mapping, the question links) and
VERIFIES groundings (a quoted label must match the real label), and it
never filters what the model may consider. The variable agent inherits
the candidates and may overrule them through its pull tools, grounded
by quote.

Run time: a linked variable's brief is a dictionary lookup, zero
tokens. An unlinked variable gets one bounded model step over 5 to 10
shortlisted candidates. A variable agent can pull more through two
tools, read_question(number) and read_page(number), capped at 2 or 3
calls.

A brief holds: the GLD definition, the question entry, the ONE source
page image, the response card, the exemplar, the allowed upstream
variables, the output schema. Roughly 2,500 tokens. The full
questionnaire never enters a variable agent's context.

### 5.1 The prompt anatomy (what an agent is sent)

The variable agent's prompt, in order, stable blocks first for the
cache, the schema last:

1. SYSTEM (~600 tokens, identical for every variable agent): the role,
   the rules (metadata and aggregates only, ground every claim with a
   quote, classify first, code second), the tools and their caps.
2. GLD KNOWLEDGE (~400, same across surveys): this variable's
   definition, categories, universe convention, and the manual's rules
   cited by rule number (the codified manual keys this).
3. SURVEY CONTEXT (~200, same across the survey): country, year,
   currency, the dataset legend.
4. THE CANDIDATES (~300): the section agent's reading, marked as an
   opinion the variable agent may overrule.
5. THE EVIDENCE PACK (~1,000-2,500): the question entry; the page
   image when the questionnaire is scanned (per-survey policy from the
   index's source field); the response card; the allowed upstream
   variables. (Angelo dropped the adjacent-year exemplar and the CSD
   slice, 2026-09-21. Carry-forward later fills the exemplar slot with
   OUR OWN approved cards from the prior round.)
6. THE TASK AND THE SCHEMAS (~400): the classification facts object,
   then the coding answer; the tool list (read_question, read_page,
   search_variables, read_manual, read_csd, run_stats).

The section agent's prompt swaps blocks 4 and 5 for the FULL variable
inventory of the section's datasets plus the section's question-index
slice, paid once and cached across its turns. The spawned agent's
prompt is blocks 1 to 3, then the whole card, the person's note
verbatim, and the round history.

NOT in any prompt: the raw data, the full questionnaire, other
variables' cards, the whole manual, the section chat's history. Each
is reachable through a capped pull tool, and every pull lands in the
log, which teaches us what the briefs are missing.

Retrieval sources, where the blocks come from: (1) the question index
with its page images; (2) the variable inventory; (3) GLD knowledge:
the Environment Prepping/GLD Schema folder (176 pages, one per
template variable, verified complete on 2026-09-21; two filling passes
pending: the 149 empty derivation graphs and the 114 boilerplate
construction notes) plus the manual rule links; (4) the crosswalk
inventory exported from prep-2's classification. Dropped by Angelo,
2026-09-21: the adjacent-year exemplars, the CSD slice, and the
benchmark cache (ILOSTAT/WDI deferred; the card's benchmark and
prior_year fields stay nullable so a fetcher can switch them on
later). Validation is internal-only for now: the engine's statistics,
the schema pages' consistency checks, the cross-variable checks, and
the person at review.

Triangulation for bad scans: the questionnaire entry, the data's own
value labels, and the prior-year do-file. When the three agree, scan
quality barely matters; when they disagree, the disagreement is what
the agent must reason about and the card must show.

## 6. The interface

Gate 1: prep complete (assembled.dta, plan complete). Gate 2: build
the question index (billable, one time, consent names the pages and
the tokens). Gate 3: Angelo confirms the index skim. Gate 4: "Begin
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
* then the choice: [d]raft the email, a spawned agent writes the
  request to the data provider from the survey's facts, saved to
  Work/harmonization/emails/ and printed for editing, never sent by
  the pipeline; or [w]aive, typed and logged like prep's waivers;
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

Per section: "now running section 3: demography", the dataset legend
(D1, D2, ...), agent progress lines, the engine's statistics, one Stata
fidelity run behind a typed yes, the section checker's flags, then the
review loop.

Review keys: [a]pprove, [s]pawn agent with a note, [k]skip.
ANGELO DECIDES: the letters are fixed as a/s/k?

* Approve stamps the card and hands the block to the template builder.
* Spawn agent starts a fresh variable agent that receives the WHOLE
  card plus the note; its answer overwrites mapping, logic and numbers;
  review.history keeps every round.
* Skip marks the dependents blocked, and the screen says which.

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
Work/harmonization/cards/<variable>.json plus a rendered .md.

Rendering rules: eight fixed blocks (WHAT, DATA/QUESTION as one SOURCE
table, UNIVERSE, LOGIC, MAP, NUMBERS, CHECKER, and the key row), a
blank line between blocks, tables never wrap, long content truncates
with a count and lives whole in the card file, the MAP table always
shows every observed raw code (an unmapped one renders as "??
unmapped" in yellow), the dataset legend is per section.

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
    "engine": {"n": 0, "missing": 0, "by_category": {}},
    "stata_agrees": null,
    "prior_year": null, "benchmark": null
  },
  "checker": {"verdict": "ok", "flags": []},
  "review": {"state": "pending", "history": [],
             "approved_by": null, "approved_at": null}
}
```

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

  NUMBERS    n 596,686   missing 214   min 0  max 98   Stata agrees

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

  NUMBERS    n 227,802   missing 1,204   Stata agrees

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

  UNIVERSE   employed wage workers

  LOGIC      gen wage = 60  if wage_band == 1    // bracket 20-100
             gen wage = ...

  MAP        12 brackets -> midpoints  [full table in the card file]

  NUMBERS    n 84,310   missing 2,101   Stata agrees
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

One SOURCE row is one pairing claim: "this variable answers this
question". Rows may have one side empty; the geometry carries the
case.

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
* lookup owes the crosswalk file name (the checker verifies it exists)
  and the unmatched codes, counted and listed.
* imputation owes the one-sentence assumption, the sensitivity (the
  statistic under lower bound, midpoint and upper bound), the explicit
  top-bracket rule with its share, and the approve prompt changes to
  "approve (this accepts the stated assumption)". Every imputation
  record also lands in one survey-level assumptions register.

Guard rails, because two fields can disagree where one could not:

* VALID_PAIRS rejects the impossible cards: case D, F or H with a
  non-empty transform list.
* A free code cross-check: a Stata block that contains a crosswalk
  merge or a midpoint constant while transforms is empty fails the
  card before review.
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
  NSO's; the external benchmark (ILOSTAT) is the only check and was
  compared. This is a weaker harmonization, and the card looks weaker.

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
* External: ILOSTAT and WDI rates for labor and education, cached once
  per survey, with a tolerance band. ANGELO DECIDES: the band.
* Ground truth: run the block on a survey GLD already harmonized
  (IND_1999_EUS itself qualifies) and compare variable by variable
  against the published do-file and data. This is the regression
  benchmark for every prompt change.

## 11. Build order

1. gld_variables.yaml for Demography, the questionnaire parser, the
   question index and the cross-check. No model except tier 3 pages.
2. The brief builder and the schemas (card, agent output, index entry).
3. The Python mirror engine and the statistics.
4. The Stata fidelity run (reuse prep-2's guard and markers).
5. The variable agent session with a scripted fake.
6. The section agent session with a scripted fake.
7. The review loop and the template builder.
8. The change agent's graph.
9. The benchmark fetchers with cache and consent.
10. The ground-truth evaluation.

Steps 1 to 4 first, Demography only: they contain the two risky bets
(the questionnaire parse, the Python-Stata fidelity) and cost no
model calls to prove.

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
7. The default imputation rule for case J when no GLD precedent
   exists (midpoint? lower bound?), and the default top-bracket rule.
