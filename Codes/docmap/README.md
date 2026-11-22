# The document map

## The map before the first find

The harmonization run makes a missing map before its first find or fill,
once for each command (`Codes/harmonization/doc_map_step.py`). It calls
`docmap_mapper.prepare(survey)`, which saves the free outlines and the free
blocks of a row codebook at once. A paid map runs for the call groups of the
plan with the adapter, the limits, the stuck stop and the receipts of the
readiness step. The plan page names the paid map with its most calls, and
the yes of the page covers it; the start log records the consent. The page
reads the plan with `prepare(save=False)`, which writes no file. A valid map
is not made again. With no model connection the paid map is skipped with one
line. A failed map gives one flag line, and the agents read whole pages.

## Reading a codebook by variable

This part applies only when Doc/Questionnaires holds no file. A survey with a
questionnaire keeps every rule below with no change.

A Doc/Technical file whose doc-check type is `codebook`, or that has no
doc-check type, is a codebook. The ReadMe of the survey is never a codebook,
and a PDF made from a DDI codebook stays out, as before. Each codebook gets
**variable blocks**: one block for each variable entry, with the variable
name, its label and its value codes, and the line numbers. The block id is
the variable name.

- **A PDF codebook** gets the paid map. Readiness shows the DOC MAP box with
  the estimate and asks the usual typed yes. The model reads the numbered
  lines with the prompt `prompts/codebook-blocks.md`. A long codebook is cut
  by the limits of a call group (40 pages, 60,000 characters, 10 image
  pages), and each chunk is one call with one answer attempt. Each accepted
  chunk is saved at once. A chunk that fails keeps the chunks saved before
  it, and the map is "partial" until the next run maps the pages that are
  left. Two failed chunks in a row stop the step, and the step limit of 60
  calls stays. A codebook map is valid only for the codebook prompt
  (`codebook_prompt_sha256`). The output estimate assumes 150 tokens a page,
  3,000 at least for each call (A).
- **A Word (`.docx`) codebook** gets its blocks from code for free
  (`docmap_blocks.row_map`), with no call and no question. Code decides the
  names by structure (`docmap_blocks.row_blocks`): at least 3 distinct names
  that do not repeat. A block runs from a line with a name to the line before
  the next name. The harmonization run
  builds the same blocks in memory, so a survey that passed readiness before
  this build gets them too.
- **A Word codebook with no name column** (for example a long layout, where
  the name repeats on each value line) gets the flag `no_variable_column` in
  its record and no block. The agents read the whole file. The plan page
  shows the flag. Added on 2026-10-20.
- **An Excel, CSV or text file** gets no map. The doc map runs only for PDF
  and Word files (owner rule of 2026-11-16). Such a file gets no free
  outline, no free blocks and no line in the DOC MAP box. The agents read it
  with the file tools. A Doc/Questionnaires file of these types still counts
  as a questionnaire. The tab blocks of a workbook are gone with this rule. A
  tab map that code saved before the rule still shows in the map views.

The find and the fill both get `read_blocks` for the codebooks, with the
codebook words and the codebook ids. A name is found in any case. A file
block counts its rows toward the read budget of the file tool. The whole
pages and the file tool stay available. The find's slice says
"read_blocks with variable names as block ids" and lists the blocks of its
agent when the model gave them. The plan page names each codebook, a
codebook with no map, a failed map, and each file that does not read (with
the OneDrive line on Windows when the attributes of the file say so).

## Reading by question

Before a paid map, code measures each PDF page at four characters per text
token. A dense page has at least `GLD_HEAVY_PAGE_TOKENS` (default 1500).
The setting uses the normal user settings file, with the environment first.
An invalid threshold keeps 1500 and does not stop a run.

The free estimate assumes nine readers, one equal share each, 25% overlap
for context, 1000 tokens per extra request, and 3000 tokens per image page.
The mapping answer is estimated at 3000 output tokens. These are starting
assumptions to measure, not a bill or a promised saving.

Light PDFs need no paid map. A dense PDF within the attach limit uses
questions when that estimate is lower. Above the limit, or with an unknown
text measure, it keeps page reading. Until a dense PDF has a question map,
the existing attach rule still applies. A saved question map changes the
find's attachments, not the payload identity or its citations.

The block prompt receives raw extracted text with numbered lines. The
model chooses the question boundaries. `read_blocks(document_id, block_ids)`
returns those lines with three lines on each side. A line past the page end
returns the whole page. A scan returns the page image. Bad or empty maps
fall back to pages with one flag. Block answers get no boundary repair.

The tool shares the existing page read budget. It records a page read for
citation checks, but leaves a later whole-page read available. The recode
label quote check is unchanged. Unknown question ids return `not in the map`.
The page tools remain available to finds and questionnaire reads, including
when a PDF is attached in full.

Each map stores its reading decision and value-free flags. A find that
cites another page adds it to the next slice. Flags do not enter variable
cards. Old page maps, including the prior page prompt, still count.

```text
python Codes/docmap/docmap.py "<survey>" --show
python Codes/docmap/docmap.py "<survey>" --recall
```

The first command shows saved maps without a model call. The second lists
reading modes and flags. `--map` still asks for the normal billable yes.
The older page mapping path and its fact checks below stay in place.

The document map tells each harmonization agent where its questions are in
the survey documents, so the agent reads the right pages first. The design
is `document-map-DESIGN.md`, with the changes of the skeptic's review
`document-map-CHALLENGE.md`. This build holds steps 1 to 3: the free
outline, the store, the checks, the mapping agent in readiness, and the map
slice in each section find and in the LS read.

## What it does

1. **The free outline.** Code reads the text of each questionnaire PDF and
   saves its outline for free: the pages with text and the image pages, the
   first lines, the bookmarks, the printed question ids of each page, and
   the routing lines, the id mentions and the coded option lines of each
   page
   (`docmap_outline.py`).
2. **The map.** After the doc check, harmonization-readiness shows the DOC
   MAP block. One billable box gives the estimate of the input and output
   tokens and asks one typed yes. The model reads each page one time and
   writes, for each agent, the page ranges, one anchor, the filter pages,
   four facts with a page and a quote, and the topics that the document does
   not print (`docmap_mapper.py`, `prompts/document-map.md`,
   `schemas/document_map_answer.schema.json`).
3. **The page-map checks.** Code checks every page and every quote. A wrong one goes
   back to the model with its page named, up to 2 times. After that the
   claim is kept as "refuted", and no reader uses it. A section whose
   anchor is refuted keeps no page range (`docmap_claims.py`).
4. **The store.** One map for each file, by the sha256 of its bytes, in
   `<Work>/harmonization-readiness/docmap/` (`docmap_store.py`,
   `schemas/document_map.schema.json`). A map with model facts is valid only
   for the prompt that made it.
5. **The slice.** A section find and the LS read get `document_map` in their
   first message when the survey has a valid map (`docmap_use.py`,
   `Codes/harmonization/questionnaire_extract.py`). A survey with no map
   gets no slice and keeps its first message. Attached finds also have page
   tools and their instructions, so they can ask for a page again.
6. **The recall check.** After an accepted find or LS read, code compares
   the cited pages with the map, for free, and writes `recall.jsonl`.

## The trust rule

- A fact with a page and a quote is a pointer. The reader reads that page
  first, and it searches the whole document as before when the page does
  not answer. A map entry is never a page read.
- Every absence is a hint: a topic in `not_printed`, an agent with no
  questions in a document, and `no_routing`. A hint never lets the reader
  skip a page or a document. The reader searches one time before it
  accepts a hint.
- Code proves no absence. `no_routing` comes from code (an id shape, text
  on every page, no routing line, no line that names an id after its
  start, and no line that holds only an id). Code does not find routing
  in words with no id, such as "End the interview", or in a column of
  codes, so `no_routing` stays a hint. The slice leaves it out when a
  section of the map holds a skip rule quote that code did not refute.
- The stored map also records when code finds no coded option line
  (`code_lists` absent, check "hint"), but the slice does not show it.
  The outline knows only "1." and "1)", and a questionnaire can print
  "[1] Yes", "1 - Yes" or "Yes ..... 1".

## The limits of the page mapping step

| Limit | Value | Where |
|---|---|---|
| Pages of one call group | 40 | `MAX_CALL_PAGES` |
| Characters of one call group | 60,000 | `MAX_CALL_CHARS` |
| Image pages of one call group | 10 | `MAX_CALL_IMAGES` |
| Repairs of one call group | 2 | `REPAIRS` |
| Retries of a server error | 1 | `SERVER_RETRIES` |
| Model calls of the step | 60 | `MAX_STEP_CALLS` |
| Call groups in a row that fail before the step stops | 2 | `STOP_AFTER_GROUPS` |

Block mapping sends one document, within the attach limit, in one answer
attempt. It does not split or repair its pointers. The existing transport
retry and step budget still apply.

The numbers of the page-mode estimate (4 characters a token, 40 tokens a page
header, 3,000 tokens an image page, 3,000 output tokens a call and 1,000 a
file, a factor of 1.5 for the repairs) are assumptions. Each call writes
its real token numbers to `receipts.jsonl`.

## The command

```bash
python3 Codes/docmap/docmap.py <survey>            # the free outline, no call
python3 Codes/docmap/docmap.py <survey> --map      # the paid map, with a typed yes
python3 Codes/docmap/docmap.py <survey> --recall   # the recall of the finds
```

## The tests

Run them from the tree root. They make no model call and no network call:
the adapter is the real repair loop with a scripted client
(`tests/docmap_fakes.py`).

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider Codes/docmap/tests
```

`Codes/readiness/tests/test_readiness_map.py` tests the DOC MAP block, and
`Codes/harmonization/tests/test_document_map_slice.py` tests the slice in
the find and in the LS read. The codebook map has
`tests/test_codebook_blocks.py`,
`Codes/readiness/tests/test_readiness_codebook_map.py` and
`Codes/harmonization/tests/test_codebook_access.py`.

## Not in this build

The fill reads the codebook blocks of a survey with no questionnaire file
only. The fill of a survey with a questionnaire, `route_chain.chain_check`,
the [s] conversation and the prep label fill do not read the map yet. The find's attach rule uses saved block maps. A
survey that passed readiness before this build gets its map from the next
readiness run, or from `docmap.py --map`.
