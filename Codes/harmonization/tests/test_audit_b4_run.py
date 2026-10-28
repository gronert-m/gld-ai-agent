"""The stops of the harmonization run give flags (2026-10-27, check audit).

Added (2026-10-27, check audit, the build "blocks become flags" of the run).
Owner, 2026-10-26: "I really think we have a lot of checkers that don't make
sense ... Stop being so anal." His rules: "checks flag, never block" and
"Override that! I'm already telling you what to do." Each class tests one
group of the run items in both directions: the new flag, and the guard next
to it that still holds. The tests of the other run items live with the
tests of their modules (test_survey_run.py, test_payload_rebuild.py,
test_questionnaire_check.py, test_earlier_decisions.py, test_keys.py,
test_approved_columns.py and test_questionnaire_extract.py). Every row,
code, file name and survey value here is invented.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import document_access  # noqa: E402
import fresh_run  # noqa: E402
import harmonize  # noqa: E402
import payload_builder  # noqa: E402
import plan_choices  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import resume_scan  # noqa: E402
import run_fixtures as rf  # noqa: E402
import run_start  # noqa: E402
import section_run  # noqa: E402
import survey_run  # noqa: E402
from test_checker_layer import finding, proposal, result  # noqa: E402
from test_plan_page import _theme_env  # noqa: E402
from test_run_plan_page import page_text  # noqa: E402

ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
STAMP = re.compile(r"^\d\d:\d\d:\d\d ")


def styled_screen(lines: list[str]) -> plan_page.Screen:
    with mock.patch.dict(os.environ, _theme_env(), clear=True):
        screen = plan_page.Screen(stream=fx.Capture(tty=True), ask=lambda _p: None)
    screen._say = lines.append
    screen.styled = True
    return screen


# ---------------------------------------------------------------------------
# The folded flag line of the stops that became flags
# ---------------------------------------------------------------------------


class TheFoldedFlagTests(unittest.TestCase):
    TEXT = ("GLD_ATTACH_MAX_PAGES must be a whole number of 0 or more. The run "
            "uses the default of 25 pages.")

    def test_a_wrapped_line_starts_under_the_first_letter_in_both_forms(self):
        plain: list[str] = []
        plan_page.Screen(say=plain.append).mark_wrapped("flag", self.TEXT, width=60)
        self.assertTrue(plain[0].startswith("flag  GLD_ATTACH_MAX_PAGES"))
        self.assertTrue(all(line.startswith("      ") and line[6] != " "
                            for line in plain[1:]))
        self.assertEqual(self.TEXT, " ".join(line.strip() for line in plain)[6:].strip())
        styled: list[str] = []
        screen = styled_screen(styled)
        screen.mark_wrapped("flag", self.TEXT, width=60)
        shown = [ESCAPE.sub("", line) for line in styled]
        self.assertTrue(shown[0].startswith("  ⚑ GLD_ATTACH_MAX_PAGES"))
        self.assertTrue(all(line.startswith("    ") and line[4] != " "
                            for line in shown[1:]))
        self.assertTrue(all(len(line) <= 60 for line in shown))
        self.assertNotIn("...", "".join(shown))

    def test_a_short_text_is_one_line(self):
        lines: list[str] = []
        plan_page.Screen(say=lines.append).mark_wrapped("flag", "One short flag.")
        self.assertEqual(["flag  One short flag."], lines)


# ---------------------------------------------------------------------------
# The plan page shows each flag of the readiness record before the one yes
# ---------------------------------------------------------------------------


class TheReadinessFlagTests(unittest.TestCase):
    FLAGS = ["The doc check did not run. Run harmonization-readiness to file the "
             "documents and check them before the agents read them.",
             "The data check found a file that no reader opens as a table, so it "
             "is not converted: Data/Original/notes.csv."]

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.schema = fx.build_schema(self.root)
        self.survey = fx.build_survey(self.root, "prepped")
        self.folder = (fx.work_folder(self.survey) / "harmonization-readiness"
                       / "metadata")

    def write(self, **record) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / plan_page.READINESS_FILE).write_text(
            json.dumps({"survey": self.survey.name,
                        "assessed_on": "2026-10-27 13:02 UTC", "verdict": "ready",
                        "unresolved": [], "flags": [], **record}), encoding="utf-8")

    def lines(self, form: str = "plain") -> list[str]:
        code, text = page_text(self.root, self.survey, self.schema, form)
        self.assertEqual(0, code, text)
        return [STAMP.sub("", ESCAPE.sub("", line)) for line in text.splitlines()]

    def test_each_flag_shows_as_a_point_before_the_prompt(self):
        self.write(flags=self.FLAGS)
        lines = self.lines()
        rule = next(index for index, line in enumerate(lines)
                    if line.startswith("--") and plan_page.READINESS_RULE in line)
        prompt = next(index for index, line in enumerate(lines)
                      if line.startswith("Type yes to run"))
        self.assertLess(rule, prompt)
        block = lines[rule + 1:prompt]
        self.assertEqual(plan_page.READINESS_FROM.format(when="2026-10-27 13:02 UTC"),
                         block[0])
        self.assertEqual("", block[1])
        text = " ".join(" ".join(block[2:]).split())
        for flag in self.FLAGS:
            self.assertIn("* " + flag, text)
        # A wrapped line starts under the first letter of its text, and one
        # blank line goes between two points that take more than one line.
        points = [line for line in block[2:] if line.startswith("* ")]
        self.assertEqual(2, len(points))
        rest = [line for line in block[2:] if line and not line.startswith("* ")]
        self.assertTrue(all(line.startswith("  ") and line[2] != " " for line in rest))
        self.assertNotIn("", block[2:block.index(points[1]) - 1])
        # No two blank lines in a row on the page.
        self.assertNotIn(["", ""], [lines[i:i + 2] for i in range(len(lines) - 1)])

    def test_the_styled_form_has_the_blue_bullet_and_the_yellow_text(self):
        self.write(flags=self.FLAGS[:1])
        code, text = page_text(self.root, self.survey, self.schema, "styled")
        self.assertEqual(0, code, text)
        bullet = next(line for line in text.splitlines() if "•" in line
                      and "doc check" in line)
        self.assertIn("\x1b[36m•\x1b[0m", bullet)
        self.assertIn("\x1b[33mThe doc check did not run.", bullet)

    def test_a_stop_of_prep_shows_with_its_words(self):
        self.write(unresolved=["Data/Stata holds no .dta."], flags=self.FLAGS[:1])
        text = " ".join(" ".join(self.lines()).split())
        self.assertIn("* " + plan_page.STOP_WORDS + "Data/Stata holds no .dta.", text)

    def test_no_record_and_no_flag_show_nothing(self):
        self.assertNotIn(plan_page.READINESS_RULE, "\n".join(self.lines()))
        self.write()
        self.assertNotIn(plan_page.READINESS_RULE, "\n".join(self.lines()))

    def test_a_record_that_cannot_be_read_gives_one_flag(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / plan_page.READINESS_FILE).write_text("{not json", encoding="utf-8")
        text = " ".join(" ".join(self.lines()).split())
        self.assertIn("flag " + plan_page.READINESS_UNREAD, text)
        self.assertNotIn(plan_page.READINESS_RULE, text)

    def test_the_page_writes_no_file(self):
        self.write(flags=self.FLAGS)
        before = sorted(path for path in self.root.rglob("*"))
        self.lines()
        self.assertEqual(before, sorted(path for path in self.root.rglob("*")))


# ---------------------------------------------------------------------------
# A card says before [a] when the export keeps the do-file a draft
# ---------------------------------------------------------------------------


class TheDraftNoteTests(unittest.TestCase):
    def test_a_render_note_says_that_stata_cannot_write_the_routes(self):
        notes = review.draft_notes("lstatus", {"dependencies": ["age"]},
                                   {"render_note": "invented reason"})
        self.assertEqual([review.STATA_DRAFT_ROUTES], notes)
        self.assertIsInstance(notes[0], review.FlagNote)
        notes = review.draft_notes("empstat", {}, {"render_note": "invented reason"})
        self.assertEqual([review.STATA_DRAFT.format(variable="empstat")], notes)

    def test_a_later_input_gives_the_line_of_the_export(self):
        # icls_v comes before lstatus in the pinned template.
        notes = review.draft_notes("icls_v", {"dependencies": ["lstatus"]}, {})
        self.assertEqual([review.FORWARD_DRAFT.format(variable="icls_v",
                                                      later="lstatus")], notes)
        self.assertIn("approved input lstatus appears after icls_v in the pinned "
                      "template; revise the proposal or template before verification",
                      notes[0])

    def test_an_earlier_input_and_no_render_note_give_nothing(self):
        self.assertEqual([], review.draft_notes("lstatus", {"dependencies": ["age",
                                                                             "minlaborage"]},
                                                {"render_note": None}))
        self.assertEqual([], review.draft_notes("empstat", {"dependencies": []}, {}))


# ---------------------------------------------------------------------------
# The key check of wave uses the row key when prep gives no key
# ---------------------------------------------------------------------------


class TheRowKeyTests(unittest.TestCase):
    def wave(self, ctx):
        p = proposal()
        p["variable"] = "wave"
        p["domain"] = {}
        return result("wave", [1, 1, 1], columns={"id": [1, 2, 3]}, p=p, ctx=ctx)

    def test_the_row_key_gives_a_review_and_no_block(self):
        found = self.wave({"person_keys": ["id"], "period_keys": [],
                           "person_keys_basis": section_run.ROW_KEY_BASIS})
        self.assertEqual("pass", finding(found, "person_key")["status"])
        basis = finding(found, review.PERSON_KEY_BASIS)
        self.assertEqual("review", basis["status"])
        self.assertNotIn("blocked", [item["status"] for item in found["findings"]
                                     if item["check"] == "person_key"])
        self.assertEqual("prep gave no confirmed key, so the key check uses the row "
                         "key of the payload: id",
                         review.content_review_text(basis, {"scope": {"row_unit": "person"}}))
        self.assertIn(basis, review.card_findings({"report": found}))

    def test_a_prep_key_gives_no_review_and_no_key_stays_blocked(self):
        found = self.wave({"person_keys": ["id"], "period_keys": []})
        self.assertFalse(any(item["check"] == review.PERSON_KEY_BASIS
                             for item in found["findings"]))
        # The guard: with no key at all, the check stays blocked.
        found = self.wave({})
        self.assertEqual("blocked", finding(found, "person_key")["status"])

    def test_the_context_falls_back_to_the_row_key(self):
        payload = SimpleNamespace(available_columns=["hh", "line", "age"])
        with mock.patch.object(section_run.code_built, "findings_masters",
                               return_value=None):
            self.assertEqual({"person_keys": ["hh", "line"], "period_keys": [],
                              "person_keys_basis": section_run.ROW_KEY_BASIS},
                             section_run._key_context(Path("."), payload,
                                                      row_key=["hh", "line"]))
            # A row key column that is not assembled gives no keys.
            self.assertEqual({}, section_run._key_context(Path("."), payload,
                                                          row_key=["hh", "gone"]))
        record = {"status": "unique_primary_key_found", "candidate_key": ["hh", "line"],
                  "variables": []}
        with mock.patch.object(section_run.code_built, "findings_masters",
                               return_value=[record]):
            found = section_run._key_context(Path("."), payload, row_key=["hh", "line"])
        self.assertEqual(["hh", "line"], found["person_keys"])
        self.assertNotIn("person_keys_basis", found)


# ---------------------------------------------------------------------------
# A bad saved file goes to the archive, and nothing is deleted
# ---------------------------------------------------------------------------


class TheArchiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name) / "Work" / "harmonization"
        self.saved = self.work / "sections" / "GEO" / "find" / ("a" * 64 + ".json")
        self.saved.parent.mkdir(parents=True)
        self.saved.write_text("{}", encoding="utf-8")

    def test_the_file_keeps_its_place_below_a_new_archive_folder(self):
        folder = fresh_run.set_aside_file(self.work, self.saved)
        self.assertFalse(self.saved.exists())
        moved = folder / "sections" / "GEO" / "find" / self.saved.name
        self.assertEqual("{}", moved.read_text(encoding="utf-8"))
        self.assertEqual(self.work / fresh_run.ARCHIVE_FOLDER, folder.parent)
        # A second file in the same second gets its own folder.
        self.saved.write_text("[]", encoding="utf-8")
        second = fresh_run.set_aside_file(self.work, self.saved)
        self.assertNotEqual(folder, second)
        self.assertEqual("{}", moved.read_text(encoding="utf-8"))

    def test_a_file_outside_the_work_folder_is_refused(self):
        outside = Path(self._tmp.name) / "other.json"
        outside.write_text("{}", encoding="utf-8")
        with self.assertRaises(fresh_run.FreshRunError):
            fresh_run.set_aside_file(self.work, outside)
        self.assertTrue(outside.is_file())


# ---------------------------------------------------------------------------
# An unreadable questionnaire PDF gives one flag line before the first find
# ---------------------------------------------------------------------------


# The start of the flag line of document_access when the list of the files of
# Doc/Technical fails.
LISTING_LINE = document_access.LISTING_NOTE.split("(")[0].strip()


class TheUnreadablePdfRunTests(rf.RunCase):
    def broken(self) -> None:
        folder = self.case.master / "Doc" / "Questionnaires"
        (folder / "Broken.pdf").write_bytes(b"%PDF-1.4 this is not a pdf")

    def geo(self) -> tuple[int, str, rf.RunScript]:
        script = rf.RunScript()
        ask, lines, _held = self.answers()
        code = section_run.run(self.survey, section="GEO", say=lines.append, ask=ask,
                               runner_factory=script.factory)
        return code, " ".join("\n".join(lines).split()), script

    def test_the_run_goes_on_with_one_flag_line(self):
        self.broken()
        code, text, script = self.geo()
        self.assertNotIn("FAIL", text)
        self.assertIn(code, (0, 2))
        self.assertEqual(1, text.count(section_run.UNREADABLE_PDF.format(name="Broken.pdf")))
        self.assertIn("GEO", script.sections("section_find_task"))
        # CHANGED (2026-10-27, check audit, round 2): the run has the switch
        # of payload_builder, so the list of Doc/Technical does not fail.
        self.assertNotIn(LISTING_LINE, text)

    def test_prep_still_gets_the_error_for_the_same_pdf(self):
        """Added (2026-10-27, check audit, round 2). The guard next to the
        change: with no switch (prep's label fill), the public manifest
        still raises PayloadBuildError for the PDF, so the document list of
        prep fails and its legacy proposer does not run with no document.
        In the switch, the PDF stays out, and after the switch the error
        comes again."""
        self.broken()
        with self.assertRaisesRegex(payload_builder.PayloadBuildError,
                                    "Questionnaire PDF cannot be read: Broken.pdf"):
            payload_builder.questionnaire_manifest(self.survey)
        with payload_builder.leaving_out_unreadable():
            names = [Path(item["ref"]).name for item in
                     payload_builder.questionnaire_manifest(self.survey)["documents"]]
        self.assertNotIn("Broken.pdf", names)
        self.assertTrue(names)
        self.assertFalse(payload_builder.leaves_out_unreadable())
        with self.assertRaises(payload_builder.PayloadBuildError):
            payload_builder.questionnaire_manifest(self.survey)
        # The payload leaves the file out with no switch.
        names = [Path(item["ref"]).name for item in payload_builder.questionnaire_manifest(
            self.survey, leave_out=True)["documents"]]
        self.assertNotIn("Broken.pdf", names)

    def test_with_no_switch_the_run_loses_the_technical_list(self):
        """Added (2026-10-27, check audit, round 2). The other direction:
        with the switch forced off, the list of Doc/Technical fails, and the
        run shows the flag line of document_access. So the switch is what
        keeps the documents of the agents."""
        self.broken()
        with mock.patch.object(payload_builder, "leaves_out_unreadable",
                               return_value=False):
            _code, text, _script = self.geo()
        self.assertIn(LISTING_LINE, text)

    def test_a_readable_set_gives_no_line(self):
        script = rf.RunScript()
        ask, lines, _held = self.answers()
        section_run.run(self.survey, section="GEO", say=lines.append, ask=ask,
                        runner_factory=script.factory)
        self.assertNotIn("cannot be read as a PDF", "\n".join(lines))


class TheSwitchTests(unittest.TestCase):
    """Added (2026-10-27, check audit, round 2). Each entry point of the
    harmonization run has the switch of payload_builder on while it runs,
    and off after it. A callee near the start of each entry point records
    the switch and ends the call."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name)
        self.seen: list[bool] = []

    def record(self, value: object = None):
        def callee(*_args, **_kwargs):
            self.seen.append(payload_builder.leaves_out_unreadable())
            if isinstance(value, BaseException):
                raise value
            return value
        return callee

    def test_each_entry_point_turns_the_switch_on(self):
        import export_run  # noqa: PLC0415 - read only, for the patch

        screen = plan_page.Screen(say=lambda _line: None, ask=lambda _p: None)
        calls = (
            ("harmonize.run", mock.patch.object(
                harmonize.plan_page, "section_codes", side_effect=self.record([])),
             lambda: harmonize.run(self.survey, say=lambda _line: None)),
            ("harmonize.export_command", mock.patch.object(
                export_run, "run", side_effect=self.record(0)),
             lambda: harmonize.export_command(self.survey, screen)),
            ("survey_run.run", mock.patch.object(
                survey_run.schema_catalog, "check_agent_table",
                side_effect=self.record(ValueError("invented"))),
             lambda: survey_run.run(self.survey, say=lambda _line: None)),
            ("section_run.run", mock.patch.object(
                section_run, "replay_earlier",
                side_effect=self.record(RuntimeError("invented"))),
             lambda: section_run.run(self.survey, section="GEO",
                                     say=lambda _line: None,
                                     confirmation=object())),
            ("run_start.check", mock.patch.object(
                run_start.session_limits, "attach_flag", side_effect=self.record()),
             lambda: run_start.check(self.survey, screen, None, codes=())),
            ("resume_scan.scan", mock.patch.object(
                resume_scan.plan_choices, "confirmed_dataset_confirmation",
                side_effect=self.record(plan_choices.DatasetError("invented"))),
             lambda: resume_scan.scan(self.survey, codes=())),
        )
        for name, patch, call in calls:
            with self.subTest(entry=name):
                self.seen.clear()
                with patch, mock.patch.object(run_start, "confirm_questionnaires",
                                              return_value=False):
                    try:
                        call()
                    except Exception:  # noqa: BLE001 - the record is the test
                        pass
                self.assertEqual([True], self.seen[:1], name)
                self.assertFalse(payload_builder.leaves_out_unreadable())


if __name__ == "__main__":
    unittest.main()
