"""The codebook search before the fill gives up on the codes of a column.

Added (2026-11-20, codebook search). Owner, 2026-11-16: "Yes i want that".
The fill sends an unresolved proposal whose limitation starts with "The
codes cannot be read" when no document explains the codes of a column.
Before code takes that proposal, it reads the record of the fill. When the
survey has a codebook and no search or read of it names the column, code
refuses the proposal one time for that variable. The next submission goes
on as before. Code adds no stop, no card text and no flag.

The fixture is the GEO fixture of the document tests. Every survey, file,
column, code, page and text is INVENTED. The fills use a scripted runner, so
no model call and no network call happen. Both directions are tested: the
refusal comes when it must, and correct work of today passes with no
refusal (a search, no codebook, the last request and a resolved proposal).
"""
from __future__ import annotations

import copy
import hashlib
import itertools
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import proposal_review as review  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import test_document_access as access_tests  # noqa: E402

SEARCH_TOOL = "search_questionnaire"
PAGES_TOOL = "read_questionnaire_pages"
CODES = "The codes cannot be read: no document explains Urban_Rural."
FIND = {"questions": [], "shortlist": {
    "subnatid1": {"columns": ["Region"], "question_ids": []},
    "urban": {"columns": ["Urban_Rural"], "question_ids": []}}}
# The INVENTED codebook: page 2 names the column Urban_Rural.
CODEBOOK_PAGES = access_tests.text_pages(3, head="Codebook")
CODEBOOK_PAGES[1] = {"lines": [*CODEBOOK_PAGES[1]["lines"],
                               "Urban_Rural Type of settlement"]}


def unresolved(variable="urban", column="Urban_Rural", issue=CODES,
               sources=True):
    """An INVENTED unresolved proposal that gives up on the codes."""
    proposal = (geo.urban_recode() if variable == "urban"
                else geo.subnatid1_recode())
    proposal["sources"] = [geo.source(column)] if sources else []
    if not sources:
        proposal["evidence"] = []
    proposal.update(status="unresolved", construction=None, domain=None)
    proposal["limitations"] = [{"affected_refs": [], "issue": issue,
                                "needed_evidence": f"A codebook of {column}."}]
    return proposal


def reads(count):
    """``count`` requests that each read a new set of columns (progress)."""
    names = [column["variable"] for column in geo.geo_columns()]
    sets = itertools.chain.from_iterable(
        itertools.combinations(names, size) for size in range(1, len(names) + 1))
    return [[("read_column_profiles", {"columns": list(chosen)})]
            for chosen in itertools.islice(sets, count)]


def status_of(reply):
    """The status of one tool reply. A page read answers with a list."""
    return reply.get("status") if isinstance(reply, dict) else None


class CodebookSearchCase(access_tests.DocCase):
    def codebook(self, name="codebook.pdf", doc_type="codebook") -> Path:
        """An INVENTED Doc/Technical PDF. With ``doc_type`` the doc review
        audit gives it that type, as the doc check does."""
        pdf = access_tests.make_pdf(self.technical / name, CODEBOOK_PAGES)
        if doc_type is not None:
            folder = self.root / "Work" / "harmonization-readiness" / "docreview"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"doc_actions_{name}.log").write_text(json.dumps([
                {"file": name,
                 "file_hash": hashlib.sha256(pdf.read_bytes()).hexdigest(),
                 "document_type": doc_type,
                 "readability_status": "machine_readable"}]), encoding="utf-8")
        return pdf

    def book_id(self, build, name="codebook.pdf") -> str:
        return access_tests.technical_id(self.documents(build), name)

    def fill(self, build, requests, batch="b1"):
        runners: list = []
        result = section_session.run_section_fill(
            self.root, build, section="GEO", variables=list(geo.GEO),
            find=FIND, batch_id=batch,
            runner_factory=access_tests.factory(runners, requests))
        return result, runners[0]

    def saved(self, variable, batch="b1") -> dict:
        attempt = (self.work / "variables" / variable / "attempts"
                   / f"{batch}-{variable}")
        return json.loads((attempt / "proposal.json").read_text())

    def submit_twice(self, build, before=()):
        """The fill sends the same proposal two times, after ``before``."""
        proposal = unresolved()
        return self.fill(build, [*before,
                                 [geo.call("urban", copy.deepcopy(proposal))],
                                 [geo.call("urban", copy.deepcopy(proposal))]])


class TheRefusalTests(CodebookSearchCase):
    def test_no_search_gives_one_refusal_and_then_the_same_proposal_passes(self):
        self.codebook()
        build = self.build()
        book = self.book_id(build)
        result, runner = self.submit_twice(build)
        refused, accepted = runner.replies[0][0], runner.replies[1][0]
        self.assertEqual("refused", refused["status"])
        self.assertEqual(
            f"Search the codebook {book} (codebook.pdf) for Urban_Rural first. "
            "No search or read of a codebook in this fill names Urban_Rural. "
            "If the codebook does not explain the codes, send the same "
            "proposal again.", refused["reason"])
        self.assertEqual("accepted", accepted["status"])
        self.assertIn("urban", result.accepted)
        saved = self.saved("urban")
        self.assertEqual(("unresolved", unresolved()["limitations"],
                          unresolved()["sources"]),
                         (saved["status"], saved["limitations"], saved["sources"]))

    def test_each_variable_gets_its_own_one_refusal(self):
        self.codebook()
        build = self.build()
        both = [geo.call("urban", unresolved()),
                geo.call("subnatid1", unresolved("subnatid1", "Region"))]
        result, runner = self.fill(build, [both, both])
        self.assertEqual(["refused", "refused"],
                         [reply["status"] for reply in runner.replies[0]])
        self.assertIn("for Region first.", runner.replies[0][1]["reason"])
        self.assertEqual(["accepted", "accepted"],
                         [reply["status"] for reply in runner.replies[1]])
        self.assertEqual({"subnatid1", "urban"}, set(result.accepted))

    def test_a_search_of_another_word_or_of_the_questionnaire_still_refuses(self):
        # The other direction of the search tests: the search must reach a
        # codebook and name the column.
        self.codebook()
        build = self.build()
        book = self.book_id(build)
        for before in (
                [(SEARCH_TOOL, {"query": "Region", "document_ids": [book]})],
                [(SEARCH_TOOL, {"query": "Urban_Rural",
                                "document_ids": ["labor-form"]})],
                [(PAGES_TOOL, {"document_id": book, "pages": [3]})]):
            with self.subTest(before=before):
                _result, runner = self.fill(
                    build, [before, [geo.call("urban", unresolved())],
                            [geo.call("urban", unresolved())]],
                    batch=f"other-{before[0][0]}-{before[0][1].get('query', 'page')}")
                self.assertNotEqual("refused", status_of(runner.replies[0][0]))
                self.assertEqual("refused", runner.replies[1][0]["status"])
                self.assertEqual("accepted", runner.replies[2][0]["status"])

    def test_the_refusal_adds_no_stop(self):
        # The same read three times gives two requests with no progress.
        # Three requests with no progress stop the fill, so a refusal that
        # counted as no progress would stop it before the last request.
        self.codebook()
        build = self.build()
        repeat = [("read_column_profiles", {"columns": ["Region"]})]
        _result, runner = self.fill(build, [
            repeat, repeat, repeat, [geo.call("urban", unresolved())],
            [geo.call("urban", unresolved())]])
        self.assertEqual(5, len(runner.replies))
        self.assertEqual("refused", runner.replies[3][0]["status"])
        self.assertEqual("accepted", runner.replies[4][0]["status"])


class NoRefusalTests(CodebookSearchCase):
    def assert_accepted_at_once(self, build, before=()):
        result, runner = self.fill(
            build, [*before, [geo.call("urban", unresolved())]])
        self.assertEqual("accepted", runner.replies[-1][0]["status"],
                         runner.replies)
        self.assertIn("urban", result.accepted)

    def test_a_search_or_a_read_of_the_codebook_gives_no_refusal(self):
        self.codebook()
        build = self.build()
        book = self.book_id(build)
        cases = {
            "query": [(SEARCH_TOOL, {"query": "urban_rural",
                                     "document_ids": [book]})],
            "all documents": [(SEARCH_TOOL, {"query": "Urban_Rural"})],
            "pattern": [(SEARCH_TOOL, {"pattern": r"^Urban_Rural\b"})],
            "page that names it": [(PAGES_TOOL, {"document_id": book,
                                                 "pages": [2]})],
        }
        for label, before in cases.items():
            with self.subTest(label=label):
                result, runner = self.fill(
                    build, [before, [geo.call("urban", unresolved())]],
                    batch="b-" + label.replace(" ", "-"))
                self.assertNotEqual("refused", status_of(runner.replies[0][0]))
                self.assertEqual("accepted", runner.replies[1][0]["status"])
                self.assertIn("urban", result.accepted)

    def test_no_codebook_gives_no_refusal(self):
        # No Doc/Technical file.
        self.assert_accepted_at_once(self.build())

    def test_a_file_with_no_codebook_type_gives_no_refusal(self):
        self.codebook("notes.pdf", doc_type=None)
        self.codebook("guide.pdf", doc_type="questionnaire_support")
        self.assert_accepted_at_once(self.build())

    def test_the_last_request_gives_no_refusal(self):
        self.codebook()
        build = self.build()
        limit = session_limits.fill_requests("GEO")
        result, runner = self.fill(
            build, reads(limit - 1) + [[geo.call("urban", unresolved())]])
        self.assertEqual(limit, len(runner.replies))
        self.assertEqual("accepted", runner.replies[-1][0]["status"])
        self.assertIn("urban", result.accepted)

    def test_the_request_before_the_last_still_refuses(self):
        # The other direction: one request is left, so the refusal comes,
        # and the last request takes the same proposal.
        self.codebook()
        build = self.build()
        limit = session_limits.fill_requests("GEO")
        result, runner = self.fill(
            build, reads(limit - 2) + [[geo.call("urban", unresolved())],
                                       [geo.call("urban", unresolved())]])
        self.assertEqual("refused", runner.replies[-2][0]["status"])
        self.assertEqual("accepted", runner.replies[-1][0]["status"])
        self.assertIn("urban", result.accepted)

    def test_a_resolved_proposal_gives_no_refusal(self):
        self.codebook()
        build = self.build()
        proposal = geo.urban_recode()
        proposal["limitations"] = [{"affected_refs": [], "issue": CODES,
                                    "needed_evidence": "A codebook."}]
        result, runner = self.fill(build, [[geo.call("urban", proposal)]])
        self.assertEqual("accepted", runner.replies[0][0]["status"])
        self.assertIn("urban", result.accepted)

    def test_another_unresolved_reason_or_no_source_gives_no_refusal(self):
        self.codebook()
        build = self.build()
        for label, proposal in (
                ("other reason", unresolved(issue="No document names the "
                                            "settlement of each household.")),
                ("words later", unresolved(issue="The column is clear. " + CODES)),
                ("no source", unresolved(sources=False))):
            with self.subTest(label=label):
                _result, runner = self.fill(
                    build, [[geo.call("urban", proposal)]],
                    batch="b-" + label.replace(" ", "-"))
                self.assertEqual("accepted", runner.replies[0][0]["status"])


class TheRuleTests(unittest.TestCase):
    def test_the_words_and_the_column_rule_equal_those_of_the_card(self):
        self.assertEqual(review.CODES_UNREADABLE, section_session.CODES_UNREADABLE)
        for proposal in (unresolved(), unresolved(issue="  the CODES cannot be read."),
                         unresolved(sources=False), unresolved(issue="Other."),
                         unresolved(issue="Other. " + CODES)):
            with self.subTest(issue=proposal["limitations"][0]["issue"],
                              sources=bool(proposal["sources"])):
                self.assertEqual(review._codes_column(proposal),
                                 section_session.codes_unreadable_column(proposal))

    def test_a_card_talk_and_a_second_look_get_no_refusal(self):
        # The card talk and the second look set FILL_PROCEDURE to False.
        talk = SimpleNamespace(FILL_PROCEDURE=False)
        self.assertIsNone(section_session.SectionFillSession._codebook_refusal(
            talk, section_session.proposal_transport.TOOL_NAME, "urban",
            {"variable": "urban", "proposal": unresolved()}))


if __name__ == "__main__":
    unittest.main()
