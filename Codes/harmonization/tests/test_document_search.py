"""Tests of the document search build: the saved page texts, the ranked
hits, the pattern and the lines of a hit.

Added (2026-11-12, document search). Owner, 2026-11-12: "It look at every
page rather than using a search function. Maybe it should habe the better
search tool you said and a search result with line context".

Every PDF, page, question, code and word in here is invented, and each PDF
is made in the test. No model call and no network call happen. (C) marks a
test that a check stops a fault, (W) a test that correct work gets through.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import page_text_index  # noqa: E402
import section_session  # noqa: E402
from test_document_access import make_pdf  # noqa: E402

PROMPTS = HERE.parent / "prompts"
OLD_REPLY_KEYS = {"query", "pages_scanned", "truncated", "results",
                  "image_pages"}
OLD_HIT_KEYS = {"document_id", "page", "snippet"}


def question_page(number: int, *, per_page: int = 4) -> dict:
    """One invented page: a module heading, then questions with their code
    lists. Question Q<n> is on page (n - 1) // per_page + 1."""
    lines = [f"Invented labour survey, module {number}"]
    for item in range(1, per_page + 1):
        q = (number - 1) * per_page + item
        lines += [f"Q{q}. In the reference week, did the person do "
                  f"invented activity {q} for pay or profit?",
                  "1 = Yes", "2 = No", "98 = Refused", f"If 2, go to Q{q + 2}"]
    return {"lines": lines}


class SearchCase(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)
        self.folder = self.root / "Work" / "harmonization-readiness" / "page-text"

    def pdf(self, pages: list[dict], name: str = "form.pdf") -> Path:
        return make_pdf(self.root / name, pages)

    def provider(self, pdf: Path, *, indexed: bool = True, folder=None):
        entry = {"id": "form", "ref": pdf.name,
                 "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
                 "size": pdf.stat().st_size}
        provider = section_session.QuestionnaireToolProvider(
            {"questionnaires": {"source": "test", "documents": [entry]}},
            {"form": pdf}, page_form="once",
            text_folder=(folder or self.folder) if indexed else None)
        provider.lines = []
        provider.progress = provider.lines.append
        return provider

    def index_file(self, pdf: Path) -> Path:
        return self.folder / (hashlib.sha256(pdf.read_bytes()).hexdigest()
                              + ".json")


# ---------------------------------------------------------------------------
# 1. the saved page texts
# ---------------------------------------------------------------------------

class SavedPageTextTests(SearchCase):
    def test_a_second_session_extracts_no_page_and_finds_the_same(self):
        # (W) The first search of a first session extracts each page one
        # time and saves the texts. A second session extracts none.
        pdf = self.pdf([question_page(n) for n in range(1, 13)])
        first = self.provider(pdf)
        replies = [first.search({"query": "invented activity 30"}),
                   first.search({"query": "module zebra 7"}),
                   first.search({"pattern": r"^Q12\b"})]
        self.assertEqual(12, first.library.extractions)
        self.assertTrue(self.index_file(pdf).is_file())
        second = self.provider(pdf)
        again = [second.search({"query": "invented activity 30"}),
                 second.search({"query": "module zebra 7"}),
                 second.search({"pattern": r"^Q12\b"})]
        self.assertEqual(0, second.library.extractions)
        self.assertEqual(replies, again)
        # A page read of the second session uses the saved text too.
        read = json.loads(second.read_pages(
            {"document_id": "form", "pages": [3]}).reply)
        self.assertIn("Q9.", read["text_pages"][0]["text"])
        self.assertEqual(0, second.library.extractions)
        # No live line of a page extraction, and no fallback line.
        self.assertEqual([], second.lines)

    def test_the_record_holds_page_text_only(self):
        pdf = self.pdf([question_page(1), {"lines": []}])
        self.provider(pdf).search({"query": "module"})
        held = json.loads(self.index_file(pdf).read_text(encoding="utf-8"))
        self.assertEqual({"schema_version", "extraction", "sha256", "pages",
                          "texts"}, set(held))
        self.assertEqual(2, held["pages"])
        self.assertIn("Q1.", held["texts"][0])
        # A page with no text is null.
        self.assertIsNone(held["texts"][1])
        self.assertEqual(page_text_index.extraction(), held["extraction"])

    def test_a_changed_document_builds_a_new_index(self):
        # (W) The key is the sha256 of the file, so new bytes give a new
        # record and the old record stays.
        pdf = self.pdf([question_page(n) for n in range(1, 4)])
        self.provider(pdf).search({"query": "module"})
        old = self.index_file(pdf)
        self.assertTrue(old.is_file())
        changed = self.pdf([question_page(n) for n in range(1, 4)]
                           + [{"lines": ["Q99. A new invented question"]}])
        new = self.index_file(changed)
        self.assertNotEqual(old, new)
        session = self.provider(changed)
        found = session.search({"pattern": "Q99"})
        self.assertEqual(4, session.library.extractions)
        self.assertEqual([4], [hit["page"] for hit in found["results"]])
        self.assertTrue(new.is_file() and old.is_file())
        self.assertEqual(0, self._extractions_of_a_new_session(changed))

    def _extractions_of_a_new_session(self, pdf: Path) -> int:
        session = self.provider(pdf)
        session.search({"query": "module"})
        return session.library.extractions

    def test_a_damaged_index_falls_back_with_one_line(self):
        # (C) A record that does not parse, a record of other pages and a
        # record with a wrong text type are not used.
        pdf = self.pdf([question_page(n) for n in range(1, 4)])
        good = self.provider(pdf).search({"query": "invented activity 5"})
        path = self.index_file(pdf)
        saved = json.loads(path.read_text(encoding="utf-8"))
        line = section_session.SEARCH_INDEX_FALLBACK.format(file="form.pdf")
        for name, damage in (
                ("cut", "{\"schema_version\": 1, \"texts\": [\"Q"),
                ("fewer pages", json.dumps({**saved, "texts": saved["texts"][:2]})),
                ("wrong type", json.dumps({**saved, "texts": [1, 2, 3]})),
                ("other file", json.dumps({**saved, "sha256": "0" * 64})),
                ("not a record", "[]")):
            with self.subTest(damage=name):
                path.write_text(damage, encoding="utf-8")
                session = self.provider(pdf)
                found = session.search({"query": "invented activity 5"})
                self.assertEqual(good, found)
                self.assertEqual(3, session.library.extractions)
                self.assertEqual(1, session.lines.count(line))
                session.search({"query": "invented activity 6"})
                self.assertEqual(1, session.lines.count(line))
                # The fallback wrote a good record again.
                self.assertEqual(0, self._extractions_of_a_new_session(pdf))

    def test_a_record_of_another_extraction_is_built_again_with_no_line(self):
        # (W) A new extraction rule is a normal event, not a fault.
        pdf = self.pdf([question_page(n) for n in range(1, 4)])
        with mock.patch.object(page_text_index, "EXTRACTION_RULE", 0):
            self.provider(pdf).search({"query": "module"})
        session = self.provider(pdf)
        session.search({"query": "module"})
        self.assertEqual(3, session.library.extractions)
        self.assertEqual([], [line for line in session.lines
                              if "not usable" in line])
        self.assertEqual(0, self._extractions_of_a_new_session(pdf))

    def test_a_write_that_fails_falls_back_with_one_line(self):
        # (C) The folder cannot exist: its parent is a file.
        pdf = self.pdf([question_page(n) for n in range(1, 4)])
        blocker = self.root / "blocker"
        blocker.write_text("a file, not a folder", encoding="utf-8")
        session = self.provider(pdf, folder=blocker / "page-text")
        found = session.search({"query": "activity Q5."})
        self.assertEqual([2], [hit["page"] for hit in found["results"]])
        session.search({"query": "activity Q6."})
        line = section_session.SEARCH_INDEX_FALLBACK.format(file="form.pdf")
        self.assertEqual(1, session.lines.count(line))
        self.assertEqual(3, session.library.extractions)

    def test_a_damaged_record_that_code_cannot_replace_gives_one_line(self):
        # (C) The load fails and the save fails. The screen gets one line.
        pdf = self.pdf([question_page(n) for n in range(1, 4)])
        self.provider(pdf).search({"query": "module"})
        self.index_file(pdf).write_text("{bad", encoding="utf-8")
        session = self.provider(pdf)
        with mock.patch.object(page_text_index, "save", return_value=False):
            found = session.search({"query": "activity Q5."})
            session.search({"query": "activity Q6."})
        self.assertEqual([2], [hit["page"] for hit in found["results"]])
        line = section_session.SEARCH_INDEX_FALLBACK.format(file="form.pdf")
        self.assertEqual(1, session.lines.count(line))

    def test_a_session_with_no_folder_saves_nothing(self):
        # (W) A caller that gives no folder works as before.
        pdf = self.pdf([question_page(n) for n in range(1, 4)])
        session = self.provider(pdf, indexed=False)
        found = session.search({"query": "activity Q5."})
        self.assertEqual([2], [hit["page"] for hit in found["results"]])
        self.assertEqual(3, session.library.extractions)
        self.assertFalse(self.folder.exists())
        self.assertEqual(["form.pdf"], sorted(
            path.name for path in self.root.iterdir()))

    def test_the_folder_is_beside_the_docmap_folder(self):
        maps = self.root / "Work" / "harmonization-readiness" / "docmap"
        self.assertEqual(self.folder, page_text_index.folder_beside(maps))
        self.assertIsNone(page_text_index.folder_beside(None))


# ---------------------------------------------------------------------------
# 2. the ranked hits and the pattern
# ---------------------------------------------------------------------------

class RankedSearchTests(SearchCase):
    def pages(self) -> list[dict]:
        return [
            {"lines": ["Section A: dwelling", "A1. Type of roof",
                       "1 = Tiles", "2 = Metal sheet"]},
            {"lines": ["Section B: employment", "B1. Did you work last week?",
                       "1 = Yes", "2 = No"]},
            {"lines": ["Section C: earnings", "C1. Wage of the main job",
                       "C2. Employment contract of the main job"]},
            {"lines": ["Section D: employment of children",
                       "D1. Did the child work last week for a wage?"]},
        ]

    def test_words_on_no_single_page_give_ranked_partial_matches(self):
        # (W) No page holds "employment", "wage" and "roof" together.
        session = self.provider(self.pdf(self.pages()))
        found = session.search({"query": "employment wage roof"})
        hits = found["results"]
        # Pages 3 and 4 hold two words, pages 1 and 2 one word: the most
        # words first, then the page order.
        self.assertEqual([3, 4, 1, 2], [hit["page"] for hit in hits])
        self.assertEqual({"partial"}, {hit["match"] for hit in hits})
        self.assertEqual([["employment", "wage"], ["employment", "wage"],
                          ["roof"], ["employment"]],
                         [hit["words"] for hit in hits])
        self.assertEqual(0, session.empty_searches)
        # max_results cuts the weaker hits, and the reply says so.
        short = session.search({"query": "employment wage roof",
                                "max_results": 2})
        self.assertEqual([3, 4], [hit["page"] for hit in short["results"]])
        self.assertTrue(short["truncated"])

    def test_a_page_with_every_word_comes_alone_and_in_page_order(self):
        # (C) A partial match never joins a full match.
        session = self.provider(self.pdf(self.pages()))
        found = session.search({"query": "employment wage"})
        self.assertEqual([3, 4], [hit["page"] for hit in found["results"]])
        for hit in found["results"]:
            self.assertNotIn("match", hit)
            self.assertNotIn("words", hit)
        self.assertFalse(found["truncated"])

    def test_one_word_that_is_on_no_page_gives_no_hit(self):
        # (C) A partial match needs one word of the query on the page.
        session = self.provider(self.pdf(self.pages()))
        found = session.search({"query": "zzqx"})
        self.assertEqual([], found["results"])
        self.assertEqual(1, session.empty_searches)

    def test_the_pass_without_spaces_stays(self):
        pages = self.pages() + [{"lines": ["L I N E N U M B E R", "E1. x"]}]
        session = self.provider(self.pdf(pages))
        found = session.search({"query": "line number"})
        self.assertEqual([5], [hit["page"] for hit in found["results"]])
        self.assertEqual("without spaces", found["results"][0]["match"])
        self.assertEqual([1], found["results"][0]["matched_lines"])

    def test_a_pattern_finds_a_question_number_and_a_code_list(self):
        # (W) "Q12" at a line start, and the code lines "98 = ...".
        session = self.provider(self.pdf(
            [question_page(n) for n in range(1, 7)]))
        found = session.search({"pattern": r"^q12\b"})
        self.assertEqual([3], [hit["page"] for hit in found["results"]])
        hit = found["results"][0]
        # Page 3 holds Q9 to Q12: the heading, then 5 lines for each.
        self.assertEqual([17], hit["matched_lines"])
        self.assertIn("17> Q12. In the reference week", hit["lines"])
        # Q120 and Q121 are not Q12.
        self.assertNotIn("more_matches", hit)
        codes = session.search({"pattern": r"^\d+\s*=\s*refused",
                                "max_results": 2})
        self.assertEqual([1, 2], [hit["page"] for hit in codes["results"]])
        self.assertTrue(codes["truncated"])
        self.assertEqual([5, 10, 15, 20], codes["results"][0]["matched_lines"])
        self.assertIn("5> 98 = Refused", codes["results"][0]["lines"])
        self.assertEqual(r"^\d+\s*=\s*refused", codes["pattern"])

    def test_a_pattern_with_a_query_keeps_only_the_pattern_pages(self):
        session = self.provider(self.pdf(self.pages()))
        found = session.search({"query": "employment", "pattern": r"^C\d"})
        self.assertEqual([3], [hit["page"] for hit in found["results"]])
        self.assertEqual([2, 3], found["results"][0]["matched_lines"])
        # The pattern page holds no word of the query: a partial match.
        other = session.search({"query": "roof", "pattern": r"^C\d"})
        self.assertEqual([3], [hit["page"] for hit in other["results"]])
        self.assertEqual("partial", other["results"][0]["match"])
        self.assertEqual([], other["results"][0]["words"])

    def test_a_bad_pattern_gives_the_refusal_text_and_no_crash(self):
        # (C) Each refusal is a reply with its text, no hit and no count.
        session = self.provider(self.pdf(self.pages()))
        cases = (
            ("Q1[", "not a valid regular expression"),
            ("(a+)+", section_session.PATTERN_RISKY),
            (r"(\w+|\d)+x", section_session.PATTERN_RISKY),
            ("(ab|a)*x", section_session.PATTERN_RISKY),
            (".*.*.*x", "more than 2 open repeats"),
            (r"\d+\d+\d+x", "more than 2 open repeats"),
            # An optional part inside a repeat, and many choices in a row.
            # The checker measured 20 s for (.?){19}Z on one line of 500
            # characters, and the time doubled with each step.
            ("(.?){30}Z", section_session.PATTERN_RISKY),
            (r"(\d?){25}x", section_session.PATTERN_RISKY),
            (r"(?:Q\d?\.){2}", section_session.PATTERN_RISKY),
            (".?" * 40 + "Z", section_session.PATTERN_MANY),
            (".?" * 16 + "Z", section_session.PATTERN_MANY),
            (".{0,20}" * 5 + "Z", section_session.PATTERN_MANY),
            ("(.|..)" * 30 + "Z", section_session.PATTERN_MANY),
            (".*.*.?.?.?Z", section_session.PATTERN_MANY),
            ("(?=" + ".?" * 16 + ")Z", section_session.PATTERN_MANY),
            ("x" * (section_session.MAX_PATTERN_CHARS + 1),
             section_session.PATTERN_LONG.format(
                 limit=section_session.MAX_PATTERN_CHARS)),
            ("   ", section_session.PATTERN_EMPTY),
            (12, section_session.PATTERN_EMPTY),
        )
        for pattern, text in cases:
            with self.subTest(pattern=pattern):
                found = session.search({"query": "employment",
                                        "pattern": pattern})
                self.assertEqual("refused", found["status"])
                self.assertIn(text, found["reason"])
                self.assertEqual([], found["results"])
                reply = json.loads(session.dispatch(
                    "search_questionnaire", {"pattern": pattern}))
                self.assertEqual("refused", reply["status"])
                with self.assertRaises(section_session.SearchRefused):
                    session.library.search("employment", pattern=pattern)
        self.assertEqual(0, session.empty_searches)
        self.assertEqual(set(), session.pages_seen)

    def test_ordinary_patterns_are_not_refused(self):
        # (W) The guard must not stop the patterns that an agent needs.
        session = self.provider(self.pdf(
            [question_page(n) for n in range(1, 4)]))
        for pattern in (r"^Q12\b", r"\bQ1[0-9]\b", r"\d+\s*=\s*\w+",
                        r"(yes|no)$", r"[A-Z]{1,3}\d{1,2}\.", r"go to Q\d+",
                        r"(?:98|99)\s*=", r"^\d{1,2} = .*", "refused?",
                        r"^Q\d+\.\s+In\s+the.*pay", r"Q\d{1,4}\..*week.*pay",
                        # Optional parts and short repeats in one pattern.
                        r"Q\.?\s?1[0-9]?[a-z]?\.?\s", r"\d+\.?\d*\s?=",
                        r"^(?:Q|question)?\s*\d{1,3}[a-z]?\s*[.:)]\s+\w+",
                        r"\b9[89]\s*[-=.]?\s*(?:refused|don'?t know)?"):
            with self.subTest(pattern=pattern):
                found = session.search({"pattern": pattern})
                self.assertNotIn("status", found)
                self.assertTrue(found["results"])

    def test_two_open_repeats_end_soon_on_a_bad_line(self):
        # (C) Two open repeats on the longest line that a pattern reads, of
        # one kind of character. Each ends in less than the time limit.
        import time

        for line in ("_" * 2000, "7" * 2000, "." * 2000, "ab " * 700):
            for pattern in (r".*.*zzz", r"\w+\w+x", r"\d+\d+x", r"[^x]+.+zzz",
                            r"\d+\s+\d+\s+\s+x"):
                with self.subTest(line=line[:3], pattern=pattern):
                    regex = section_session.search_pattern(pattern)
                    start = time.monotonic()
                    found = section_session._pattern_lines(
                        [(1, line)], regex, start + 60)
                    self.assertEqual([], found)
                    self.assertLess(time.monotonic() - start,
                                    section_session.SEARCH_PATTERN_SECONDS)

    def test_the_patterns_at_the_limit_end_in_seconds(self):
        # (C) The slowest forms that the guard takes, each on its worst
        # line of the lines that were tried. Each took less than 4 s on
        # 2026-11-12. The limit of this test is wide for a slow computer.
        import time

        for pattern, line in ((".*.*.?.?Z", "7" * 500),
                              ("[a-z]*[a-z]*[a-z]?[a-z]?Z", "a" * 500),
                              (".?" * 15 + "Z", "." * 500)):
            with self.subTest(pattern=pattern):
                regex = section_session.search_pattern(pattern)
                start = time.monotonic()
                found = section_session._pattern_lines(
                    [(1, line)], regex, start + 600)
                self.assertEqual([], found)
                self.assertLess(time.monotonic() - start, 30)

    def test_a_slow_extraction_takes_no_time_from_the_pattern(self):
        # (C) The first search of a document has a pattern, and the
        # extraction of its pages takes more than the time limit of a
        # pattern. The invented delay stands for a heavy page.
        import time

        import pypdf

        pdf = self.pdf([question_page(n) for n in range(1, 13)])
        real = pypdf.PageObject.extract_text

        def heavy(page, *args, **kwargs):
            time.sleep(0.05)
            return real(page, *args, **kwargs)

        session = self.provider(pdf)
        start = time.monotonic()
        with mock.patch.object(section_session, "SEARCH_PATTERN_SECONDS", 0.3), \
                mock.patch.object(pypdf.PageObject, "extract_text", heavy):
            found = session.search({"pattern": r"^Q12\b"})
        self.assertGreater(time.monotonic() - start, 0.3)
        self.assertNotIn("status", found)
        self.assertEqual([3], [hit["page"] for hit in found["results"]])
        self.assertEqual(12, session.library.extractions)
        self.assertTrue(self.index_file(pdf).is_file())
        again = self.provider(pdf)
        self.assertEqual(found, again.search({"pattern": r"^Q12\b"}))
        self.assertEqual(0, again.library.extractions)

    def test_a_pattern_past_its_time_limit_gives_the_refusal_text(self):
        # (C) The clock is read between two lines.
        pdf = self.pdf(self.pages())
        session = self.provider(pdf)
        with mock.patch.object(section_session, "SEARCH_PATTERN_SECONDS", -1.0):
            found = session.search({"pattern": "employment"})
        self.assertEqual("refused", found["status"])
        self.assertIn("ran for more than", found["reason"])
        # The page texts were there before the clock started, so the
        # refused call saved the record.
        self.assertTrue(self.index_file(pdf).is_file())
        # (W) With the real limit, the same pattern answers.
        self.assertTrue(session.search({"pattern": "employment"})["results"])

    def test_a_call_needs_a_query_or_a_pattern(self):
        session = self.provider(self.pdf(self.pages()))
        for arguments in ({}, {"query": "  "}, {"query": None}, {"query": 3}):
            with self.subTest(arguments=arguments):
                with self.assertRaises(section_session.SectionSessionError):
                    session.search(arguments)


# ---------------------------------------------------------------------------
# 3. the lines of a hit, the size of a reply and the old reply
# ---------------------------------------------------------------------------

class LineContextTests(SearchCase):
    def test_each_hit_has_line_numbers_and_context_lines(self):
        # (W) Three lines before and after each matched line, as the file
        # search gives rows, and several matches of one page.
        lines = [f"line {number} of the invented page" for number in range(1, 31)]
        lines[9] = "Q7. Marital status of the person"
        lines[21] = "Q8. Marital status at the first marriage"
        session = self.provider(self.pdf([{"lines": lines},
                                          {"lines": ["another page"]}]))
        found = session.search({"query": "marital status"})
        hit = found["results"][0]
        self.assertEqual(1, hit["page"])
        self.assertEqual([10, 22], hit["matched_lines"])
        shown = hit["lines"].split("\n")
        self.assertEqual(
            ["7  line 7 of the invented page",
             "8  line 8 of the invented page",
             "9  line 9 of the invented page",
             "10> Q7. Marital status of the person",
             "11  line 11 of the invented page",
             "12  line 12 of the invented page",
             "13  line 13 of the invented page",
             "...",
             "19  line 19 of the invented page",
             "20  line 20 of the invented page",
             "21  line 21 of the invented page",
             "22> Q8. Marital status at the first marriage",
             "23  line 23 of the invented page",
             "24  line 24 of the invented page",
             "25  line 25 of the invented page"], shown)
        self.assertEqual(section_session.FILE_SEARCH_AROUND, 3)
        # The number of a line is its place in the text of the page.
        text = session.library.page_text("form", 1).splitlines()
        self.assertEqual("Q7. Marital status of the person", text[10 - 1].strip())
        # The page counts as seen, so a find can cite it with no page read.
        self.assertEqual({("form", 1)}, session.pages_seen)

    def test_the_rare_word_gets_its_line(self):
        # (W) "status" is on many lines and "Q8" on one: the hit shows the
        # line with both, not the first lines with "status".
        lines = [f"{number}. Status of invented item {number}"
                 for number in range(1, 21)]
        lines.append("Q8. Activity status in the reference week")
        session = self.provider(self.pdf([{"lines": lines}]))
        hit = session.search({"query": "status Q8"})["results"][0]
        self.assertEqual([21], hit["matched_lines"])
        self.assertEqual(20, hit["more_matches"])

    def test_a_page_shows_a_limited_number_of_matches(self):
        lines = [f"Q{number}. Invented question {number}"
                 for number in range(1, 41)]
        session = self.provider(self.pdf([{"lines": lines}]))
        hit = session.search({"pattern": r"^Q\d+"})["results"][0]
        self.assertEqual(list(range(1, section_session.SEARCH_PAGE_MATCHES + 1)),
                         hit["matched_lines"])
        self.assertEqual(40 - section_session.SEARCH_PAGE_MATCHES,
                         hit["more_matches"])

    def test_the_reply_stays_inside_the_size_limits(self):
        # (C) 30 pages, each with five long matched lines far from each
        # other: the snippets and the lines of all 30 hits pass the limit.
        long = "invented wording " * 30
        pages = []
        for page in range(1, 31):
            lines = []
            for block in range(5):
                lines += [f"Q{page}_{block}. target {long}"]
                lines += [f"filler {index} {long}" for index in range(8)]
            pages.append({"lines": lines})
        session = self.provider(self.pdf(pages))
        found = session.search({"query": "target", "max_results": 30})
        hits = found["results"]
        self.assertTrue(found["truncated"])
        self.assertTrue(0 < len(hits) < 30)
        size = sum(len(hit["snippet"]) + len(hit["lines"]) for hit in hits)
        self.assertLessEqual(size, section_session.FILE_PART_CHARS)
        # The whole JSON text adds the keys and the numbers of the hits.
        self.assertLessEqual(
            len(section_session._canonical_json(found)),
            section_session.FILE_PART_CHARS + 300 * len(hits))
        for hit in hits:
            self.assertLessEqual(len(hit["matched_lines"]),
                                 section_session.SEARCH_PAGE_MATCHES)
            for line in hit["lines"].split("\n"):
                self.assertLessEqual(
                    len(line), section_session.SEARCH_LINE_CHARS + 16)
        # (W) A small search of the same document is not cut.
        small = session.search({"query": "Q7_3."})
        self.assertFalse(small["truncated"])
        self.assertEqual([7], [hit["page"] for hit in small["results"]])

    def test_a_long_line_shows_the_part_around_the_match(self):
        line = ("filler " * 60) + "Q44 target " + ("filler " * 60)
        text = section_session._cut_line(" ".join(line.split()),
                                         line.index("Q44"))
        self.assertIn("Q44 target", text)
        self.assertTrue(text.startswith("... ") and text.endswith(" ..."))
        self.assertLessEqual(len(text), section_session.SEARCH_LINE_CHARS + 8)

    def test_an_old_call_with_only_query_still_works(self):
        # (W) The call and the reply keys of before the build.
        session = self.provider(self.pdf(
            [question_page(n) for n in range(1, 7)]))
        reply = json.loads(session.dispatch(
            "search_questionnaire", {"query": "invented activity Q14."}))
        self.assertLessEqual(OLD_REPLY_KEYS, set(reply))
        self.assertNotIn("status", reply)
        self.assertNotIn("pattern", reply)
        self.assertEqual("invented activity Q14.", reply["query"])
        self.assertEqual(6, reply["pages_scanned"])
        self.assertFalse(reply["truncated"])
        self.assertEqual(0, reply["image_pages"])
        self.assertEqual([4], [hit["page"] for hit in reply["results"]])
        hit = reply["results"][0]
        self.assertLessEqual(OLD_HIT_KEYS, set(hit))
        self.assertIn("Q14. In the reference week", hit["snippet"])
        self.assertNotIn("match", hit)
        # The old arguments stay valid together.
        both = session.search({"query": "module", "document_ids": ["form"],
                               "max_results": 2})
        self.assertEqual([1, 2], [hit["page"] for hit in both["results"]])
        self.assertTrue(both["truncated"])

    def test_the_tool_schema_keeps_its_arguments_and_adds_pattern(self):
        session = self.provider(self.pdf([question_page(1)]))
        schema = next(item for item in session.tool_schemas()
                      if item["name"] == "search_questionnaire")
        properties = schema["input_schema"]["properties"]
        self.assertEqual({"query", "pattern", "document_ids", "max_results"},
                         set(properties))
        self.assertEqual(section_session.MAX_PATTERN_CHARS,
                         properties["pattern"]["maxLength"])
        self.assertFalse(schema["input_schema"]["additionalProperties"])
        self.assertIn("pattern", schema["description"])

    def test_the_progress_key_of_an_old_call_is_the_key_of_before(self):
        # (W) A call with no pattern keeps its key, and a pattern makes a
        # new read of the same query.
        class Stub:
            questionnaire_tools = mock.Mock(document_ids=("form",))

        key = section_session.VariableAgentSession._evidence_read_key
        old = key(Stub(), "search_questionnaire", {"query": "Roof  type"})
        self.assertEqual(("search_questionnaire", "roof type", ("form",), 12),
                         old)
        new = key(Stub(), "search_questionnaire",
                  {"query": "Roof  type", "pattern": "^A1"})
        self.assertEqual((*old, "^A1"), new)


# ---------------------------------------------------------------------------
# 4. the prompts
# ---------------------------------------------------------------------------

class PromptTests(unittest.TestCase):
    NAMES = ("section-find.md", "section-fill.md", "card-conversation.md")

    def test_each_prompt_has_the_search_passage_only_with_the_tool(self):
        for name in self.NAMES:
            with self.subTest(prompt=name):
                text = (PROMPTS / name).read_text(encoding="utf-8")
                with_tool = " ".join(section_session.prompt_for_tools(
                    text, [{"name": "search_questionnaire"}]).split())
                self.assertIn("Use `pattern` for a question number or a "
                              "code.", with_tool)
                self.assertIn("Read a page only when the lines of the "
                              "search do not answer.", with_tool)
                self.assertNotIn("<!-- tool: search_questionnaire -->",
                                 with_tool)
                without = section_session.prompt_for_tools(text, [])
                self.assertNotIn("`pattern`", without)


if __name__ == "__main__":
    unittest.main()
