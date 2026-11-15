"""Card text is never cut: a question id, the later lines of a reused block
and the errors of a find from the extract show whole.

Added (2026-11-14, card text has no limit). Owner, 2026-11-14: "No text
cut please, no interruptions, none of these rules of this nature. Card text
should flow to no limit." A printed question id was cut at 40 characters,
a reused card kept the first 4 later lines, and the find from the extract
kept the first 5 errors. Each test also shows that a short text gives the
text of before.

Every question id, line number, error and survey here is INVENTED. No test
makes a model call or a network call.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_log  # noqa: E402
import compare_translate  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import reuse_cards  # noqa: E402
import route_chain  # noqa: E402
import section_session  # noqa: E402
import test_reuse_cards as reuse_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402

# INVENTED: a printed question id of 56 characters.
LONG_ID = "Q12a_main_job_hours_usual_week_reference_period_all_jobs"
SEVERAL = {"kind": route_chain.SEVERAL, "reason": "Invented reason."}


def schema_flags(survey: Path) -> list[str]:
    """The flags of a card log rebuild that say an event fails its schema."""
    _events, flags = card_log.rebuild(survey)
    return [flag for flag in flags if "card event schema" in flag]


def plain(lines: list[str]) -> str:
    """The screen text with each run of whitespace as one space."""
    return " ".join(" ".join(lines).split())


# ---------------------------------------------------------------------------
# The printed question id of the classification
# ---------------------------------------------------------------------------


def classification_card(printed: str, bare: str = "q12b") -> tuple[dict, list[str]]:
    find = {"questions": [{"id": "q12a", "printed_id": printed}],
            "shortlist": {"educat7": {"columns": [], "question_ids": ["q12a", bare],
                                      "classification": SEVERAL}}}
    proposal = {"status": "proposed", "construction": {"strategy": "direct_copy"}}
    record = route_chain.classification_record(find, "educat7", proposal, "attempt-1")
    screen = plan_page.Screen(say=lambda _line: None, plain=True)
    lines = proposal_review.classification_lines(
        screen, proposal, {"diagnostics": {proposal_review.CLASSIFICATION: record}})
    return record, lines


class QuestionIdTests(unittest.TestCase):
    def test_a_long_printed_id_and_a_long_bare_id_show_whole(self):
        bare = "q12b_" + "x" * 51  # INVENTED, 56 characters
        record, lines = classification_card(LONG_ID, bare)
        self.assertEqual([LONG_ID, bare], record["questions"])
        self.assertIn(f"built from 2 questions ({LONG_ID}, {bare})", plain(lines))
        self.assertIn(f"the find named 2 questions ({LONG_ID}, {bare}); "
                      "the proposal uses 0", plain(lines))

    def test_a_short_id_gives_the_text_of_before(self):
        record, lines = classification_card("Q12a\n main")
        self.assertEqual(["Q12a main", "q12b"], record["questions"])
        self.assertEqual(["built from 2 questions (Q12a main, q12b)",
                          "flag the find named 2 questions (Q12a main, q12b); the "
                          "proposal uses 0"], lines)


class QuestionIdRunTests(unittest.TestCase):
    """The whole GEO run: the find names a long printed id for urban. The id
    goes through result.json to the card, and the card log takes it."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.script = run_tests.Script()

        def find(opening):
            document = opening["questionnaires"][0]["document_id"]
            found = geo.good_find(document)
            found["questions"][1]["printed_id"] = LONG_ID
            found["shortlist"]["urban"]["question_ids"] = ["Q10", "Q11"]
            found["shortlist"]["urban"]["classification"] = SEVERAL
            return [("submit_section_find", found)]

        self.script.find_calls = find

    def test_the_card_and_the_record_keep_the_long_id(self):
        case = self.case
        code, lines = case.front_door(self.script, "yes", "a", None)
        text = plain(lines)
        self.assertEqual(2, code, text)
        self.assertIn(f"built from 2 questions (Q10, {LONG_ID})", text)
        self.assertIn(f"the find named 2 questions (Q10, {LONG_ID}); the "
                      "proposal uses 1", text)
        result = json.loads((case.current("urban") / "result.json").read_text())
        self.assertEqual(["Q10", LONG_ID],
                         result["diagnostics"]["classification"]["questions"])
        self.assertEqual([], schema_flags(case.survey))


# ---------------------------------------------------------------------------
# The later lines of a reused block
# ---------------------------------------------------------------------------


def reference(later):
    return compare_translate.reference_text("GEO 2023", "V03", [412, 418],
                                            later=later)


class LaterLineTests(unittest.TestCase):
    def card_lines(self, text):
        task = {"origin": proposal_review.REUSED, "reference_lines": text,
                "reused_from": "GEO 2023 V03"}
        return (proposal_review.reused_line(task),
                reuse_cards.basis_text({"card": {"draft": {"reference": text}}}))

    def test_six_later_lines_show_whole(self):
        what, basis = self.card_lines(reference([501, 502, 503, 504, 505, 506]))
        self.assertEqual("reused from GEO 2023 V03, lines 412 to 418 and later "
                         "lines 501, 502, 503, 504, 505, 506", what)
        self.assertEqual("Reused from the GLD do-file of GEO 2023 V03, lines 412 "
                         "to 418 and later lines 501, 502, 503, 504, 505, 506.",
                         basis)

    def test_two_later_lines_and_one_give_the_text_of_before(self):
        what, basis = self.card_lines(reference([501, 502]))
        self.assertEqual("reused from GEO 2023 V03, lines 412 to 418 and later "
                         "lines 501, 502", what)
        self.assertEqual("Reused from the GLD do-file of GEO 2023 V03, lines 412 "
                         "to 418 and later lines 501, 502.", basis)
        self.assertEqual("the GLD do-file of GEO 2023 V03, lines 412 to 418 and "
                         "later line 501", reference([501]))


class LaterLineRunTests(reuse_tests.ReuseCase):
    def test_a_reused_card_keeps_every_later_line(self):
        later = list(range(501, 541))  # INVENTED: 40 later lines
        lines = compare_translate.reference_text("TST 2023", "V02", [10, 14],
                                                 later=later)
        entry = reuse_tests.chain_entry("urban", "Urban_Rural", [([1], 1), ([2], 0)])
        entry["card"]["draft"]["reference"] = lines
        self.write_plan(entry, reuse_tests.SUBNATID1)
        code, screen, _held = self.run_geo(None, "a", "a")
        text = plain(screen)
        self.assertEqual(0, code, text)
        task = self.task("urban")
        self.assertEqual(lines, task["reference_lines"])
        self.assertEqual(f"Reused from {lines}.", task["basis"])
        numbers = ", ".join(str(number) for number in later)
        self.assertIn(f"reused from TST 2023 V02, lines 10 to 14 and later lines "
                      f"{numbers}", text)
        self.assertIn(f"Reused from {lines}.", text)
        self.assertEqual([], schema_flags(self.survey))


# ---------------------------------------------------------------------------
# The errors of a find from the extract
# ---------------------------------------------------------------------------


def extract_error(errors: list[str]) -> qx.SectionSessionError:
    """The error of find_from_extract when the find has ``errors``."""
    with tempfile.TemporaryDirectory() as folder, \
            mock.patch.multiple(
                qx,
                _verified_find_inputs=lambda payload, section: ({}, {}, {}, ["lstatus"]),
                find_path=lambda root, section, revision: Path(folder) / "find.json",
                validate_find=lambda *args, **kwargs: list(errors),
                _find_schema_of=lambda *args, **kwargs: {},
                _column_names=lambda shared: [],
                _harmonization_root=lambda survey: Path(folder)), \
            mock.patch.object(section_session, "_assert_confined_output",
                              lambda path, root: None), \
            mock.patch.object(section_session, "questionnaire_page_counts",
                              lambda holder: {}), \
            mock.patch.object(qx.document_access, "holder",
                              lambda survey, shared: None):
        try:
            qx.find_from_extract(
                folder, types.SimpleNamespace(revision="a" * 64),
                {"questions": [{"id": "q1", "text": "invented"}]},
                section=qx.EXTRACT_FIND_SECTION, extract_revision="b" * 64)
        except qx.SectionSessionError as error:
            return error
    raise AssertionError("find_from_extract raised no error")


def find_errors(count: int) -> list[str]:
    return [f"/shortlist/var{n}/question_ids/0: unknown question (invented {n})"
            for n in range(1, count + 1)]


class FindErrorRunTests(unittest.TestCase):
    """The GEO run gets the error of the find from the extract. Each
    variable gets a find_failed card with the reason."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def failed_run(self, errors):
        error = extract_error(errors)

        def find(*_args, **_kwargs):
            raise error

        code, lines = self.case.run_section(None, "", "k", "k", find=find)
        return code, plain(lines), qx.failure_reason(error)

    def test_eight_errors_show_on_the_card(self):
        errors = find_errors(8)
        code, text, reason = self.failed_run(errors)
        self.assertEqual(0, code, text)
        self.assertEqual("The questionnaire extract does not give a valid "
                         "labor-status find: " + "; ".join(errors), reason)
        self.assertIn(f"Reason: {reason}.", text)
        proposal = json.loads((self.case.current("urban") / "proposal.json").read_text())
        self.assertEqual(f"The GEO find gave no valid result: {reason}.",
                         proposal["limitations"][0]["issue"])
        self.assertIn(errors[-1], text)
        self.assertEqual([], schema_flags(self.case.survey))

    def test_one_error_gives_the_text_of_before(self):
        errors = find_errors(1)
        _code, text, reason = self.failed_run(errors)
        self.assertEqual("The questionnaire extract does not give a valid "
                         "labor-status find: " + errors[0], reason)
        self.assertIn(f"Reason: {reason}.", text)


if __name__ == "__main__":
    unittest.main()
