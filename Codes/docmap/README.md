# The document map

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
3. **The checks.** Code checks every page and every quote. A wrong one goes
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
   gets no slice, so its first message and its prompt stay as they were.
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

## The limits of the mapping step

| Limit | Value | Where |
|---|---|---|
| Pages of one call group | 40 | `MAX_CALL_PAGES` |
| Characters of one call group | 60,000 | `MAX_CALL_CHARS` |
| Image pages of one call group | 10 | `MAX_CALL_IMAGES` |
| Repairs of one call group | 2 | `REPAIRS` |
| Retries of a server error | 1 | `SERVER_RETRIES` |
| Model calls of the step | 60 | `MAX_STEP_CALLS` |
| Call groups in a row that fail before the step stops | 2 | `STOP_AFTER_GROUPS` |

The numbers of the estimate (4 characters a token, 40 tokens a page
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
the find and in the LS read.

## Not in this build

The fill, `route_chain.chain_check`, the [s] conversation, the attach rule
of `document_access` and the prep label fill do not read the map yet. A
survey that passed readiness before this build gets its map from the next
readiness run, or from `docmap.py --map`.
