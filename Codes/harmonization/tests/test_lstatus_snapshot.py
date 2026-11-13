"""The lstatus snapshot: the lstatus texts of commit 757909d, byte for byte.

Added (2026-09-30, GEO section run). The section run changes files that the
lstatus path also uses. The files tests/golden/lstatus-*.txt hold the
lstatus texts of commit 757909d. They were made once, before the first
change to a production file. This test builds each text again from the
same fixtures and compares it with its file.

The codebook matching change updates only lstatus-reader.txt: the reader
keeps entries whose printed identifiers differ from data names, and its
layout schema permits optional column matches for find. Card snapshots and
proposal outputs remain unchanged.

Never change a golden file to make a change pass. A difference means that
the change touched the lstatus path.

CHANGED (2026-09-30, universe rule): the owner approved the universe rule
for every card, lstatus included: "Yes thats good, that should apply for
all". The NUMBERS block of the lstatus cards and of the front-door run
changed. The golden files were made again from build_texts(); no other line
of a card changed. The front-door run is a new run, so its executor saves
the new count answered_anyway_rows (0): the saved result.json of
lstatus-front-door-say.txt has one more line, and the saved diagnostics in
the opening of its automatic revision session hold the same key.

CHANGED (2026-10-01, B2 new constructions, stage 3): late addition L4 of
the B1 free simulation (scratchpad/b2/SPEC.md, "L4 the prompts name
read_questionnaire_file only when a request offers it"). The lstatus
fixtures list PDFs only, so no request offers read_questionnaire_file, and
the system prompts of the reader and of the lstatus session lose its
passage. lstatus-reader.txt, lstatus-session.txt and
lstatus-front-door-say.txt were made again from build_texts(); the diff
holds only the sentences of that tool and their new line breaks.

CHANGED (2026-10-01, B4a items 6 and 7): lstatus-front-door-say.txt was made
again once from build_texts(). Item 7: the payload holds no crosswalk
candidate until build D (owner, 2026-10-01: "yes lets remove that"), so the
shared payload in the openings of sessions 1 and 2 has
"crosswalk_candidates":[] in place of the industry lookup record. Item 6: the
fixture writes "ISIC Questionnaire.pdf" with a title, because the two blank
PDFs were byte copies and a copy is attached once (owner: "PLease ensure no
duplicate questionnaire to avoid token waste"), so its size is 565 in place of
551. With every <sha-N> made <sha>, the diff of the old and the new file holds
only these two changes, on lines 289 and 419. No other golden changed.

CHANGED (2026-10-01, B4a items 8 and 12): lstatus-reader.txt,
lstatus-session.txt and lstatus-front-door-say.txt were made again once from
build_texts(). Owner, 2026-10-01: "shouldnt find agent, once seeing that,
just do an extract of that as well, i mean the excel file?" and "Yes!". The
reader prompt asks for `layout_variables` (one new paragraph), the extract
schema of submit_questionnaire_extract has the optional `layout_variables`
property and new description words, and the lstatus prompt says to open a
questionnaire file only for something that the extract does not hold (two
new sentences and their new line breaks). With every <sha-N> made <sha>, the
diff of the old and the new files holds only these lines. The lstatus
fixtures list PDFs only, so no file-tool passage shows.

CHANGED (2026-10-01, B4b items 15, 20, 21, 22 and 23): eight files were made
again once from build_texts(), after the items were built:
lstatus-card-pass, -card-review and -card-fail (plain and styled) and
lstatus-front-door-plain and -say. Item 15, owner: "Can we also remove the
checker in the output? we dont need that". The CHECKER lines are gone, a
review result reads "Ready for your decision", a failed check gives one
check line under the verdict, and the "Type reviewed" prompt is gone, so
card-review gets the answers ("a",) and approves (approval.json in place of
skip.json), and the front-door answers lose "reviewed". Item 22, owner:
"magenta!". In the styled files "\x1b[36m" becomes "\x1b[35m" in the label
column of each block line. Item 23, owner: "just line between WHAT SOURCE,
etc... UNIVERSE LOGIC just to separate them? I think white space is enough
to separate the rows". The blank line before each block but WHAT becomes the
block rule. Item 20, owner: "maybe here we could put the label in
parentheses like wklw (label)". q_work becomes "q_work (Worked for pay or
profit last week)" in the front-door files. Item 21, owner: "maybe we can
just lengthen that?". The interpretation that ended "this is a deliberately
..." shows whole. The diff of the old and the new files holds only these
lines. lstatus-card-failure has no block and did not change.

CHANGED (2026-10-01, B4b item 27): lstatus-session.txt was made again in the
same run. Owner, 2026-10-01: "why dont we specify which variable was
proposed? rather than variable: IND". Each request log line of the lstatus
session now has the field "variables". The scripted runner of this snapshot
reports its one request before it sends the submit call, so the line has
"variables":[]. The diff holds only these two log lines.

CHANGED (2026-10-01, B4b item 26): eight files were made again once with
build_texts(). Owner, 2026-10-01: "I think request calls limits are
problematic, we should limit it all to 10." One constant of 10 is now the
limit of every model session. lstatus-reader.txt: the request limit of the
read, 3, becomes 10 (one line). lstatus-session.txt: the request limit of
the session, 8, becomes 10 (two lines). lstatus-pilot-fresh and
lstatus-pilot-plan-only (plain and styled) and lstatus-front-door-plain and
-say: "at most 8 requests" becomes "at most 10 requests" (one line each).
The diff of the old and the new files holds only these lines.

CHANGED (2026-10-01, column index): lstatus-session.txt and
lstatus-front-door-say.txt were made again once from build_texts(). Owner,
2026-10-01: "ahh so i mean by columns, i was referring to the fields.. yes,
i think we should do that". The opening of the lstatus session and of its
automatic revision sends the column index ("column_index": name, label,
storage, distinct, value_labels and columns_total) in place of the full
"columns" list of the shared payload. The system prompt replaces two lines
with seven lines that name the index and read_column_profiles. In each file
the diff holds only two prompt passages and two opening lines: in
lstatus-session.txt the full-PDF variant and the extract variant, in
lstatus-front-door-say.txt sessions 2 and 3 (the session and its automatic
revision). A check of each opening line found every other part and every
other shared key equal, and the part order equal. No other golden changed.

CHANGED (2026-10-02, document access): lstatus-reader.txt,
lstatus-session.txt and lstatus-front-door-say.txt were made again once from
build_texts() (FINAL-SPEC section 8.2 declares this change). Owner,
2026-10-01: "we have to let the agent decide where to look not impose that
it should look for the questionnaire". Section 3.9: the
reader prompt says which PDFs are attached ("When the first message has
`questionnaires` ..."), and "a listed file or an attached PDF" became "a
listed document". Owner addition, section 16: the lstatus prompt names the
PDF tools only inside their tool blocks, and a page with no usable text is
read with `image` true. Section 3.3: the page tool of the lstatus session
has the optional `image` boolean and new description words. Section 3.8:
the saved extract of the reader holds the value-free ``reads`` summary. The
fixtures attach their one 2-page PDF, so the ladder, the log and the image
blocks do not show, and the reader opening keeps ``questionnaires``. The
diff of the old and the new files holds only these lines. No other golden
changed, and lstatus-front-door-say.txt shows no read-failure line.

CHANGED (2026-10-02, document access, finish item 1): lstatus-reader.txt and
lstatus-front-door-say.txt were made again once from build_texts(). Owner,
2026-10-02: "really there is a survey with no questionnaire but only
codebook". The reader sentence "Read a file of Doc/Technical when a variable
needs a codebook, a data layout or a classification that the questionnaires
do not give." moved out of the read_questionnaire_pages tool block, so a
reader with a codebook and no PDF sees it too. It names no tool. The
fixtures attach their PDF and offer no page tool, so the sentence now shows
in the reader system prompt: one line becomes three lines in each file
(lstatus-reader.txt line 13, lstatus-front-door-say.txt line 109). The diff
of the old and the new files holds only these lines. No other golden
changed.

CHANGED (2026-10-02, lighter checks): lstatus-front-door-say.txt was made
again once from build_texts(). The owner approved the plan of the lighter
checks with "Ok" ("Are these useful bec some of them could be excessive and
not really value adding..."). Only the saved checker.json section of the
file changed: the report lists "checks_ran"; one proposal line ("The
proposal is well formed", basis submission, covers proposal, sources and
row_stability) takes the place of the lines proposal, sources and
row_stability; the universe and mapping lines have their new messages; the
route_states line is gone (the counts stay in result.json); and the summary
holds 16 passes in place of 19. The screen, the sessions, result.json and
the rendered block did not change, and no other golden changed.

CHANGED (2026-10-02, the group rule text): lstatus-session.txt and
lstatus-front-door-say.txt were made again once from build_texts(). Owner,
2026-10-02: "yes, do the fix for 2...". The lighter checks made more than
10 disagreements in one lstatus group a review flag, but the prompt and the
contract still said that this case fails the check. The sentence now says
that the case gives a review flag with the counts per group and that the
person decides on the card. These lines changed. lstatus-session.txt: line
99 becomes lines 99 and 100, and line 442 becomes lines 443 and 444 (the
system prompt). lstatus-front-door-say.txt: line 163 (the reader opening),
line 261 becomes lines 261 and 262 (the system prompt of session 2), line
301 becomes line 302 (the opening of session 2), line 399 becomes lines 400
and 401 (the system prompt of session 3), and line 439 becomes line 441
(the opening of session 3). In each opening only the contract sentence
changed. No other golden changed.

CHANGED (2026-10-02, blue labels and card titles): ten files were made again
once from build_texts(). Owner, 2026-10-02, on the labels: "no i like the
blue"; on the titles: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every
variable? Because we just want that at the very first... then in the
succedding ones, it should jsut be Survey (SUR -- whatever SUR (say 1/10)
whatever space dot space WAVE is in the do file template", and "Ys the so
file trmplate names". The changed lines:
- The title. In lstatus-card-pass, -card-review, -card-fail and
  -card-failure (plain), line 3 "GLD HARMONIZATION - <survey> - labor
  status" becomes three lines: the survey box "GLD HARMONIZATION -
  <survey>", a blank line and the title "Labour (LS) 2/3 - lstatus". The
  same holds for lstatus-front-door-plain (line 43) and lstatus-front-door-say
  (line 29). In the four styled card files, the three lines of the title box
  (lines 3 to 5) become seven lines: the survey box, a blank line and the box
  "Labour (LS) 2/3 · lstatus".
- The labels. In lstatus-card-pass, -card-review and -card-fail (styled), the
  43 label lines have "\x1b[36m" in place of "\x1b[35m". lstatus-card-failure
  has no block, so only its box changed.
A check rebuilt each new file from its file at 17d0743 with these two changes
only, and the result was equal to the new file. No other golden changed.

CHANGED (2026-10-02, one fact a line and card cuts): eight files were made
again once from build_texts(). Owner, 2026-10-02: "Card universe line two
lines yes" and "Yes to the four options in screen report". The changed
lines:
- The universe line. In lstatus-card-pass, -card-review and -card-fail
  (plain and styled), line 40 (styled: line 44) "universe: everyone, 5
  people asked" (styled: with a dim " · ") becomes two lines, "universe
  everyone" and "people asked   5". In lstatus-front-door-plain (line 86)
  and lstatus-front-door-say (line 72), "universe: everyone, 4 people
  asked" becomes the same two lines with 4.
- The questionnaire rows. In lstatus-front-door-plain (lines 52 and 53)
  and lstatus-front-door-say (lines 38 and 39), the SOURCE rows
  "questionnaire  ISIC Questionnaire.pdf" and "questionnaire  Labor
  Form.pdf" are gone.
- The zero lines. In lstatus-front-door-plain (lines 91 to 93) and
  lstatus-front-door-say (lines 77 to 79), the line of dashes, "not asked
  (outside the universe) 0" and "of which answered anyway 0" are gone,
  because the universe is everyone and both counts are zero. The three card
  files keep these lines, because their answered-anyway count is "not
  counted".
A check rebuilt each new file from its file before this change with these
three changes only, and the result was equal to the new file.
lstatus-card-failure has no NUMBERS block and did not change. No other
golden changed.

CHANGED (2026-10-04, summarize_by): lstatus-front-door-say.txt was made
again once from build_texts(). Owner, 2026-10-04: "so when i asked what is
the age of the people with blank response to the marital source variable,
it says it would not tabulate this continuous field because it has 114
distinct ages, but it couldnt collect that information at all? just
summarize? its so simple". The lstatus session with a column loader gets
summarize_by next to cross_tabulate_columns, and lstatus-specialist.md
names it in a tool-marked passage. These lines are new, and no line is
gone: in the system prompts of sessions 2 and 3, the four lines of the
summarize_by passage after the cross-tab sentence (new lines 212 to 215
and 356 to 359), and in the tool names of sessions 2 and 3 the line
"summarize_by" after "cross_tabulate_columns" (new lines 301 and 445).
lstatus-session.txt did not change: its session has no column loader, so
it gets no summarize_by and its prompt loses the passage. No other golden
changed.

CHANGED (2026-10-04, temporary variables): lstatus-front-door-say.txt was
made again once from build_texts(). Owner, 2026-10-04: "also, it should be
able to create a temporary variable, say i asked the agent to crate an age
variable by 0 - 14, 15 - 19 and 20 and above, but it cannot do that". The
lstatus session with a column loader gets make_variable after
summarize_by, and lstatus-specialist.md names it in a tool-marked passage.
These lines are new, and no line is gone: in the system prompts of
sessions 2 and 3, the four lines of the make_variable passage after the
summarize_by passage (new lines 216 to 219 and 365 to 368), and in the tool
names of sessions 2 and 3 the line "make_variable" after "summarize_by"
(new lines 306 and 455). lstatus-session.txt did not change: its session
has no column loader. No other golden changed.

CHANGED (2026-10-04, checks): lstatus-front-door-say.txt was made again
once from build_texts(). The owner asked "what other tools do you expect
the agent to need but not there? think like a harmonizer", and he answered
"ok do 1 and 2". The lstatus session with a column loader gets
count_where and household_check after make_variable, and
lstatus-specialist.md names each in a tool-marked passage. These lines are
new, and no line is gone: in the system prompts of sessions 2 and 3, the
twelve lines of the two passages after the make_variable passage (new
lines 220 to 231 and 383 to 394), and in the tool names of sessions 2 and
3 the lines "count_where" and "household_check" after "make_variable" (new
lines 319 and 320, and 482 and 483). lstatus-session.txt did not change:
its session has no column loader. No other golden changed.

CHANGED (2026-10-04, lstatus fix A3): eight files were made again once
from build_texts(), after the card fixes. Owner, 2026-10-04: "yes" to
"card fixes now" and to "remove the UNIVERSE block". The changed lines:
- WHAT. In lstatus-card-pass, -card-review and -card-fail (plain and
  styled), lstatus-front-door-plain and lstatus-front-door-say, the line
  "Labor status (GLD: 1 employed, 2 unemployed, 3 outside the labor
  force)" becomes the line of the contract, "Labor status (7-day ref
  period) (GLD: 1 Employed, 2 Unemployed, 3 Not-in-labor force)" (F26).
- UNIVERSE. The block rule, "UNIVERSE   always" and the flag line of the
  pending labor-age rule are gone from the same eight files (F25). The
  flag line of the pending rule comes back as the line after "people
  asked" in NUMBERS. The universe of these fixtures is everyone, so the
  universe fact does not change.
- The front-door run (plain and say). "Labor-status proposal received"
  and "Revised labor-status proposal received" become "lstatus proposal
  received" and "Revised lstatus proposal received" (F26). NUMBERS gets
  the flag "no route gives unemployed (2)" under the route table, because
  the checker gives labor_route_coverage as a review (F19). The saved
  result.json of lstatus-front-door-say holds one more line,
  "route_counts_after_rule": true (F20). The openings of the sessions do
  not change, because the model gets the diagnostics without that key.
A diff of the old and the new files holds only these lines. The partial
lines ("Partial result: ...") did not change, because the owner set
partial proposals aside on 2026-09-29. No other golden changed.

CHANGED (2026-10-05, option B): nine golden files are gone with the code
that made them. The owner asked to "move lstatus onto the normal LS fill
with the coming routes" (option B, go-ahead of 2026-10-05). The lstatus
specialist session, its prompt, the labor-status plan page and
continue_with_lstatus are gone, so lstatus-session.txt, the six files
lstatus-pilot-fresh, -resumed and -plan-only (plain and styled), and
lstatus-front-door-plain and -say have no text to compare. The reader text
and the eight card texts did not change: a check built them with the new
code, and each one was equal to its file. The parity test
(test_ls_normal_path.py) now holds a complete LS run with a questionnaire.
It compares the card, the rendered block and the counts with the files
lstatus-parity-card.txt, lstatus-parity-block.do and
lstatus-parity-counts.json, which code of 7a906b8 made. This test leaves
the parity files out of its list.

CHANGED (2026-10-08, card no cuts): six files were made again once from
build_texts(). Owner, 2026-10-08, on the mockup of the SOURCE block: "Yes
tahts perfect!", and on the cards: "we don't like trunctation.... dont put
...". In lstatus-card-pass, -card-review and -card-fail (plain and styled),
the two SOURCE rows (lines 11 and 12; styled: lines 15 and 16) cut the
question with "...", for example 'Q1 "Did you work on your farm fo...'.
Now each question wraps at its words inside the question column, so each
row takes two lines, and the page stays on the first line. A diff of the
old and the new files holds only these lines. The LOGIC lines keep their
cut, because the change is about SOURCE and "codes used" only.
lstatus-parity-card.txt changed in the same way (test_ls_normal_path.py).
No other golden changed.

CHANGED (2026-10-08, the GLD column of the route table): six files were
made again once from build_texts(): lstatus-card-pass, -card-review and
-card-fail (plain and styled). Owner, 2026-10-08: "tehre is the route in
numbers, but we need to also show how this maps to the GLD variable", and
"Yes" to the mockup. In each file two lines of the route table changed:
the header gets "GLD lstatus" between "result" and "people", and the row
"no route fits" gets ". missing" before its count 0. A diff of the old and
the new files holds only these two lines. lstatus-card-failure and
lstatus-reader did not change.

CHANGED (2026-10-08, s-start-speed): lstatus-reader.txt was made again once
from build_texts(). Owner report, 2026-10-08: "5 minutes later, it just
showed EDU educat 7 talk wwaiting for the gateway, request 1". The reader
session now tells the live line its three start steps while it is built
(section_session.build_signed_in). The "status" part of the text holds
three new entries before the first action: "preparing the session",
"signing in" and "preparing the request" (new lines 337 to 345). A diff of
the old and the new file holds only these lines. No other golden changed.

CHANGED (2026-10-15, reply style): the four styled card files changed in
the prompts only. The key prompt "lstatus ▶ " and the note prompt "What
should the agent change? " start with "\x1b[36m" (cyan) in place of
"\x1b[1m" (bold), the question color of theme.py. Owner, 2026-10-15: "they
should be all consistent". A diff of the old and the new files holds only
that code: 2 lines in -card-fail, 5 in -card-failure, 2 in -card-pass and 1
in -card-review. The plain files and lstatus-reader.txt did not change.
(lstatus-reader.txt already differed from its golden on
origin/harmonization-2 at c869e21, after the doc map merge.)

CHANGED (2026-10-27, the card screen): the eight card files were made
again once from build_texts(): lstatus-card-pass, -card-review, -card-fail
and -card-failure (plain and styled). Owner, 2026-10-26: "a s k c and m for
missing" and "I want the outputs in the screen to have some white space
... use bullet points or whatever", and he approved the NOTES and LOGIC
mockups. The changed lines:
- The keys. Each key row has "[m] set to missing" after "[k] skip". In
  -card-pass and -card-review the row with [a] is then wider than the
  screen, so "[c] show the harmonization code" goes on the next line.
  In -card-failure only the three key rows changed.
- The blank lines. One blank line comes before the thin rule of each
  block but WHAT.
- LOGIC. The routes have the layout of the mockup: the number and the
  result first (bold in the styled files), one bullet for the condition,
  "then" for the follow-up question, and the whole question in place of
  'Q1 "Did you work on your farm for at..."'. The column heads
  "conclusion", "interpretation" and "GLD map" are gone. The data part
  has the GLD value first ("lstatus = 1" in place of "lstatus == 1"), the
  interpretation under it and one bullet for the condition. One blank
  line separates two routes.
- NOTES. One bullet for each note, with its tag word (blue in the styled
  files) and one blank line between two notes.
A diff of the old and the new files holds only these lines. The counts,
the decisions, the saved records and the order of the cards did not
change.
lstatus-reader.txt did not change, and it still differs from its golden,
as on the base line.

CHANGED (2026-11-04, card spacing): six card files were made again once
from build_texts(): lstatus-card-pass, -card-review and -card-fail (plain
and styled). Owner, 2026-11-04: "Need more white space in that card. Its
all packed text." The changed lines:
- One blank line comes after the thin rule of each block.
- A blank line comes before "proposal: ..." in WHAT.
- Prose wraps at 72 columns: the WHAT line, the questionnaire routes, the
  flag lines and the notes. The data conditions keep their width.
A comparison of the words of the old and the new files, with no blank
line, no wrap point and no time stamp "11:23:45", gives the same words.
The -card-failure files did not change. lstatus-reader.txt did not change,
and it still differs from its golden, as on the base line.

CHANGED (2026-11-04, benchmark weights): six card files were made again
once from build_texts() of the merged code: lstatus-card-pass, -card-review
and -card-fail (plain and styled). Owner, 2026-11-04: "Yes please do the
weights fix adn the spacing". Each file has one more line under the rows of
NUMBERS: "These shares count rows. Code has no weighted share for this
card." The fixtures compute no weighted share, so the card says that its
shares count rows (CARD-RULES.md section 2). A diff of the old and the new
files holds only this line, after the row "No status (no route fits)". The
card spacing layout did not change. The -card-failure files have no
NUMBERS block and did not change. lstatus-reader.txt did not change, and it
still differs from its golden, as on the base line. Under pytest the first
test stops at the first text that differs, so that difference hid the six
card files. The new test test_each_card_text_is_its_golden_file compares
the card texts only.

The texts are the reader session and the cards with their keys. Each
temporary path, time stamp and hash becomes a fixed word before the save and
before the comparison. The fixtures give no model call and no network call.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import test_proposal_review as review_tests  # noqa: E402
import test_questionnaire_extract as reader_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402

GOLDEN = HERE / "golden"
PREFIX = "lstatus-"
PARITY = "lstatus-parity-"

_ISO_TIME = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:\+00:00|Z)?")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_ATTEMPT = re.compile(r"\d{8}-\d{6}-\d{6}-[A-Za-z0-9_]+-[0-9a-f]{8}")
_SHA = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
# A short hash after a hyphen, as in questionnaire-read-<12 hex> and in a
# crosswalk id. The fixture dataset holds its write time, so these vary.
_SHORT = re.compile(r"(?<=-)[0-9a-f]{12}(?![0-9a-f])")


def normalize(text: str, roots: list[Path]) -> str:
    """Replace each temporary path, time stamp, attempt id and hash with a
    fixed word. Equal hashes keep equal words, in the order of their first
    appearance, so the text still shows which files agree."""
    forms: list[str] = []
    for root in roots:
        for form in (str(Path(root).resolve()), str(Path(root))):
            if form not in forms:
                forms.append(form)
    for form in sorted(forms, key=len, reverse=True):
        text = text.replace(form, "<root>")
    text = _ISO_TIME.sub("<time>", text)
    text = _SHORT.sub("<short>", text)
    seen: dict[str, str] = {}
    counts: dict[str, int] = {}

    def number(prefix: str):
        def replace(match: re.Match) -> str:
            key = match.group(0)
            if key not in seen:
                counts[prefix] = counts.get(prefix, 0) + 1
                seen[key] = f"<{prefix}-{counts[prefix]}>"
            return seen[key]
        return replace

    text = _ATTEMPT.sub(number("attempt"), text)
    text = _SHA.sub(number("sha"), text)
    text = _DATE.sub("<date>", text)
    return text


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)


def _section(title: str, body: str) -> str:
    return f"== {title} ==\n{body.rstrip()}\n"


def _theme_env() -> dict[str, str]:
    held = {key: value for key, value in os.environ.items()
            if key not in ("GLD_PLAIN", "GLD_THEME",
                           "GLD_SKIPPED_QUESTIONNAIRES")}
    held["GLD_GLYPHS"] = "unicode"
    return held


def _documents(documents) -> str:
    return _json([{"filename": item.get("filename"),
                   "sha256": hashlib.sha256(
                       str(item.get("file_data")).encode()).hexdigest()}
                  for item in documents])


class _Recorder:
    """A runner stand-in that records what a session sends before a request."""

    def __init__(self, system, tools, dispatch, observer):
        self.system = system
        self.tools = tools
        self.dispatch = dispatch
        self.observer = observer
        self.cache_key = None
        self.max_requests = None
        self.should_stop = None
        self.documents = []

    def set_prompt_cache_key(self, key):
        self.cache_key = key

    def configure_limits(self, *, max_requests, should_stop):
        self.max_requests = max_requests
        self.should_stop = should_stop

    def queue_documents(self, documents):
        self.documents.extend(dict(item) for item in documents)
        return len(documents)

    def header(self) -> str:
        return "".join([
            _section("system prompt", self.system),
            _section("tools", _json(self.tools)),
            _section("cache key", str(self.cache_key)),
            _section("request limit", str(self.max_requests)),
            _section("documents", _documents(self.documents)),
        ])


def _fixture_case(cls, method: str):
    case = cls(methodName=method)
    case.setUp()
    return case


def reader_text() -> str:
    """The reader session: its opening, tools, cache key, log and file."""
    case = _fixture_case(session_tests.SectionSessionCase,
                         "test_questionnaire_search_and_exact_page_attachment")
    try:
        held: dict[str, _Recorder] = {}
        texts: list[str] = []
        told: list[dict] = []
        submissions = [reader_tests.good_extract("other-form"),
                       reader_tests.good_extract()]

        class Runner(_Recorder):
            def run_turn(self, text, *, retry_text=None):
                texts.append(text)
                replies = []
                for number, extract in enumerate(submissions, start=1):
                    if self.should_stop():
                        break
                    replies.append(self.dispatch(qx.TOOL_NAME, extract))
                    self.observer({
                        "request_no": number, "status": "completed",
                        "input_tokens": 10, "output_tokens": 5,
                        "cached_tokens": 4, "tool_calls": [qx.TOOL_NAME],
                        "outcomes": ["dispatched"], "empty_reply": False,
                        "elapsed_seconds": 0.1})
                texts.append(retry_text())
                self.replies = replies
                return "done"

            def usage(self):
                return {"requests": len(self.replies)}

        def factory(_provider, system, tools, dispatch, *, observer=None):
            held["runner"] = Runner(system, tools, dispatch, observer)
            return held["runner"]

        work = case.root / "Work" / "harmonization"
        folder = case.root / "payload"
        folder.mkdir()
        (folder / "shared.json").write_text(json.dumps(case.shared))
        (folder / "task.json").write_text(json.dumps(case.task))
        payload = SimpleNamespace(revision="a" * 64,
                                  shared_path=folder / "shared.json",
                                  task_paths={"lstatus": folder / "task.json"})
        with mock.patch.object(qx, "_harmonization_root", return_value=work):
            extract = qx.read_or_load(
                case.root, payload, runner_factory=factory,
                status=lambda **fields: told.append(fields))
        runner = held["runner"]
        saved = qx.extract_path(work, payload.revision)
        logs = sorted((work / "request-log").glob("*.jsonl"))
        body = "".join([
            runner.header(),
            _section("first message", texts[0]),
            _section("rehydrate message", texts[1]),
            _section("replies", "\n".join(runner.replies)),
            _section("status", _json(told)),
            _section("extract", _json(extract)),
            _section("saved path", saved.relative_to(work).as_posix()),
            _section("saved file", saved.read_text(encoding="utf-8")),
            _section("request log", "".join(
                path.read_text(encoding="utf-8") for path in logs)),
        ])
        return normalize(body, [case.root])
    finally:
        case.doCleanups()


def _screen(form: str, *answers):
    stream = fx.Capture(tty=form == "styled")
    screen = plan_page.Screen(stream=stream, ask=fx.answering(stream, *answers),
                              plain=form == "plain", clock=lambda: fx.CLOCK)
    return screen, stream


def _card_run(form: str, status: str, answers, *, failure: bool = False) -> str:
    case = _fixture_case(review_tests.ProposalReviewTests,
                         "test_end_of_input_leaves_the_review_resumable")
    try:
        with mock.patch.dict(os.environ, _theme_env(), clear=True):
            if failure:
                proposal_review.persist_failed_attempt(
                    case.root, stage="execution",
                    error=RuntimeError("SECRET respondent=42"),
                    failed_at_utc="2026-09-29T12:04:00+00:00")
                screen, stream = _screen(form, *answers)
                decision = proposal_review.review_failed_attempt(
                    case.root, screen=screen)
            else:
                proposal_review.persist_checked_attempt(
                    case.root, case.checked(status))
                screen, stream = _screen(form, *answers)
                decision = proposal_review.review_attempt(
                    case.root, screen=screen)
        files = sorted(path.name for path in case.root.iterdir())
        body = "".join([
            _section("screen", stream.getvalue()),
            _section("decision", _json({
                "decision": decision.decision,
                "instructions": decision.instructions,
                "approval_scope": getattr(decision, "approval_scope", None),
            })),
            _section("files", "\n".join(files)),
            *[_section(name, (case.root / name).read_text(encoding="utf-8"))
              for name in files if name.endswith((".json", ".do"))],
        ])
        return normalize(body, [Path(case.temporary.name)])
    finally:
        case.tearDown()


def card_texts() -> dict[str, str]:
    """The lstatus cards, their keys, [c] and the failure card."""
    texts: dict[str, str] = {}
    runs = {
        "card-pass": ("pass", ("c", "a"), False),
        # CHANGED (2026-10-01, B4b item 15): the answers were ("a", "no",
        # "k"): the "Type reviewed" prompt refused "no" and the card was
        # skipped. [a] approves a review result at once now.
        "card-review": ("review", ("a",), False),
        "card-fail": ("fail", ("a", None), False),
        "card-failure": (None, ("a", "s", "", "s", "revise the routing"), True),
    }
    for name, (status, answers, failure) in runs.items():
        for form in ("plain", "styled"):
            texts[f"{name}-{form}"] = _card_run(form, status, answers,
                                                failure=failure)
    return texts


def build_texts() -> dict[str, str]:
    """Every lstatus snapshot text, by its golden file name."""
    texts = {"reader": reader_text()}
    texts.update(card_texts())
    return {f"{PREFIX}{name}.txt": text for name, text in texts.items()}


class LstatusSnapshotTests(unittest.TestCase):
    def test_every_lstatus_text_is_the_text_of_757909d(self):
        texts = build_texts()
        # CHANGED (2026-10-05, option B): the list leaves out the parity
        # files of test_ls_normal_path.py (see the module text).
        saved = sorted(path.name for path in GOLDEN.glob(f"{PREFIX}*.txt")
                       if not path.name.startswith(PARITY))
        self.assertEqual(sorted(texts), saved)
        for name, text in texts.items():
            with self.subTest(name=name):
                golden = (GOLDEN / name).read_text(encoding="utf-8")
                self.assertEqual(golden, text,
                                 f"{name} differs from its golden file")

    def test_each_card_text_is_its_golden_file(self):
        # Added (2026-11-04, benchmark weights): owner, 2026-11-04: "Yes
        # please do the weights fix adn the spacing". Under pytest the test
        # above stops at the first text that differs. lstatus-reader.txt
        # differs on the base line, so a card that differs did not show.
        # This test compares the card texts only and names each card file
        # that differs.
        differ = [f"{PREFIX}{name}.txt"
                  for name, text in sorted(card_texts().items())
                  if (GOLDEN / f"{PREFIX}{name}.txt").read_text(
                      encoding="utf-8") != text]
        self.assertEqual([], differ,
                         "these card files differ from their golden files")


if __name__ == "__main__":
    unittest.main()
