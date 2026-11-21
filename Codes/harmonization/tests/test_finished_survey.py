"""The card list of a finished survey.

A survey is harmonized when Programs holds its do-file with the standard
GLD name. Then ``harmonization "<folder>"`` opens the list of all cards at
once, with no plan page and no model request. Owner, 2026-11-16: the command
on a finished survey opens the variable card list at once. Owner,
2026-11-19: "when a do file has been created is the only requirement, not
every variable card decided", and "dont use again use fresh".

The survey, each dataset, each name, each decision and the text of each
do-file in this file are INVENTED. The survey is the whole-run fixture of
run_fixtures.py. A scripted runner answers each session of the first run,
so no model call and no network call happen. Each test of the card list
refuses a model runner, so a request fails the test. No test runs Stata.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import fresh_run  # noqa: E402
import harmonize  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import resume_scan  # noqa: E402
import run_common  # noqa: E402
import run_fixtures as rf  # noqa: E402
import run_start  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import survey_run  # noqa: E402

SURVEY = "TST_2024_LFS"
DO_FILE = "TST_2024_LFS_V01_M_V01_A_GLD_ALL.do"
# The INVENTED text of the do-file in Programs.
PROGRAM_TEXT = b"* An invented do-file of the invented survey.\n"


def tree(root: Path) -> dict[str, str]:
    """Each file below ``root``: its POSIX path and its SHA-256."""
    return {path.relative_to(root).as_posix():
            hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob("*")) if path.is_file()}


def trap(*_args, **_kwargs):
    raise AssertionError("this step must not run")


def rows(lines) -> list[str]:
    """The screen lines with their spaces folded, for the list rows."""
    return [" ".join(line.split()) for line in lines]


class FinishedCase(rf.RunCase):
    """The invented survey after a whole run that decided each card."""

    def first_run(self, *answers) -> None:
        answers = answers or tuple(rf.card_answers())
        ask, lines, _held = self.answers(*answers)
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=rf.RunScript().factory)
        self.assertIn(code, (0, 2), "\n".join(lines))

    def program(self) -> Path:
        return self.survey / "TST_2024_LFS_V01_M_V01_A_GLD" / "Programs" / DO_FILE

    def plant_program(self, name: str = DO_FILE) -> Path:
        path = self.program().with_name(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(PROGRAM_TEXT)
        return path

    def command(self, *answers, export=None):
        """harmonize.run as main() calls it with no flag. A model runner, the
        start check and the export fail the test, unless ``export`` gives a
        stand-in for the export."""
        ask, lines, held = self.answers(*answers)
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=rf.refuse), \
                mock.patch.object(run_start, "check", side_effect=trap), \
                mock.patch.object(harmonize, "open_agent", side_effect=trap), \
                mock.patch.object(harmonize, "export_command",
                                  side_effect=export or trap):
            code = harmonize.run(
                self.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append, after_confirmation=harmonize.continue_with_run,
                proposal_only=True, whole_run=True, card_list=True)
        return code, lines, held


class TheCheckTests(FinishedCase):
    """The free check: the do-file of the survey in Programs."""

    def test_the_path_is_the_path_of_the_export(self) -> None:
        self.assertEqual(self.program(), harmonize.programs_do_file(self.survey))

    def test_a_survey_with_the_do_file_opens_the_list_with_no_request(self) -> None:
        self.first_run()
        self.plant_program()
        code, lines, held = self.command("")
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        self.assertEqual("GLD HARMONIZATION - TST_2024_LFS - cards",
                         next(line for line in lines if line.strip()))
        self.assertIn(f"ok    {SURVEY} is harmonized. Programs holds {DO_FILE}.", lines)
        names = [name for name in rf.card_names() if name != rf.CONSTANTS_CARD]
        self.assertIn(section_run.REVIEW_LIST.format(
            count=len(names) + len(rf.FIXTURE_CONSTANTS)), lines)
        self.assertIn(section_run.REVIEW_HEAD, lines)
        self.assertIn(" ".join(section_run.FRESH_LINE.split()),
                      " ".join(text.split()))
        self.assertIn(section_run.REVIEW_SECTION, lines)
        self.assertEqual(section_run.NO_CHANGE, lines[-1].strip())
        # No plan page, no card and no word of an earlier run.
        self.assertNotIn("- plan", text)
        self.assertNotIn("Type yes", text)
        self.assertEqual([], rf.shown_cards(lines))
        self.assertNotIn(section_run.REVIEW_EARLIER, text)
        self.assertEqual(PROGRAM_TEXT, self.program().read_bytes())

    def test_no_do_file_opens_the_plan_page_also_when_each_card_has_a_decision(self) -> None:
        self.first_run()
        self.assertTrue(resume_scan.scan(self.survey).all_decided)
        code, lines, held = self.command()
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        self.assertIn("GLD HARMONIZATION - TST_2024_LFS - plan", text)
        self.assertIn("Every variable has a decision.", text)
        self.assertNotIn("- cards", text)
        self.assertNotIn(section_run.REVIEW_LIST.split(" (")[0], text)
        self.assertIn(harmonize.NOTHING_RAN, text)

    def test_a_do_file_of_another_name_opens_the_plan_page(self) -> None:
        self.first_run()
        # An INVENTED do-file with a name that is not the standard GLD name.
        self.plant_program("TST_2024_LFS_draft.do")
        code, lines, _held = self.command()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("GLD HARMONIZATION - TST_2024_LFS - plan", text)
        self.assertNotIn("- cards", text)

    def test_a_saved_payload_that_does_not_load_opens_the_plan_page(self) -> None:
        self.first_run()
        self.plant_program()
        import payload_builder  # noqa: PLC0415

        pointer = self.work / payload_builder.PAYLOAD_FOLDER \
            / payload_builder.current_name("GEO")
        # An INVENTED broken pointer of the GEO payload.
        pointer.write_text("{}", encoding="utf-8")
        code, lines, _held = self.command()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        flag = survey_run.NOT_LOADED_LINE.format(codes="GEO")
        self.assertIn("flag  " + flag, lines)
        self.assertLess(text.index(flag),
                        text.index("GLD HARMONIZATION - TST_2024_LFS - plan"))
        self.assertNotIn(section_run.REVIEW_HEAD, text)

    def test_a_folder_with_no_standard_name_has_no_path(self) -> None:
        # An INVENTED folder with no Data/Stata folder.
        folder = self.survey.parent / "NOT_A_SURVEY"
        folder.mkdir()
        self.assertIsNone(harmonize.programs_do_file(folder))


class TheListTests(FinishedCase):
    """The rows of the list and a card that opens from it."""

    def test_a_card_with_no_decision_shows_undecided(self) -> None:
        # The first run stops at the subnatid1 card, so the cards after it
        # have a fill and no decision.
        answers = rf.card_answers()
        self.first_run(*answers[:rf.card_names().index("subnatid1")])
        self.plant_program()
        code, lines, _held = self.command("")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        listed = rows(lines)
        self.assertTrue(any(row.endswith("subnatid1 undecided") for row in listed), text)
        self.assertTrue(any(row.endswith("age approved") for row in listed), text)
        self.assertNotIn("no decision", text)

    def test_a_number_opens_a_card_and_a_keeps_its_decision_file(self) -> None:
        self.first_run()
        self.plant_program()
        root = run_common._harmonization_root(self.survey)
        pointer = root / "variables" / "age" / "current.json"
        before = run_common._read_json(pointer, "pointer")["attempt_ref"]
        old = root / before
        decision = proposal_review.inspect_attempt(old).decision_path
        held = Path(decision).read_bytes()
        # The list holds each card in run order. The number of age opens it.
        code, lines, left = self.command(str(self._number("age")), "a", "")
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, left), text)
        self.assertIn("age", rf.shown_cards(lines))
        self.assertIn("age approved", text)
        self.assertEqual(section_run.NO_CHANGE, lines[-1].strip())
        self.assertEqual(held, Path(decision).read_bytes())
        self.assertEqual("approved", proposal_review.outcome(
            root / run_common._read_json(pointer, "pointer")["attempt_ref"]))
        self.assertEqual(PROGRAM_TEXT, self.program().read_bytes())

    def _number(self, name: str) -> int:
        """The number of ``name`` on the list, from a first look at it."""
        _code, lines, _held = self.command("")
        for row in rows(lines):
            parts = row.split(" ")
            if len(parts) >= 3 and parts[0].isdigit() and parts[1] == name:
                return int(parts[0])
        raise AssertionError(f"{name} is not on the list")

    def test_a_name_that_is_not_on_the_list_asks_again(self) -> None:
        self.first_run()
        self.plant_program()
        code, lines, held = self.command("not_a_card", "")
        self.assertEqual((0, []), (code, held))
        self.assertIn(section_run.REVIEW_NAMES.strip(), "\n".join(lines))
        self.assertEqual(section_run.NO_CHANGE, lines[-1].strip())


class TheEndTests(FinishedCase):
    """Enter with no change, and Enter after a change."""

    def test_enter_with_no_change_keeps_the_do_file_and_starts_no_stata(self) -> None:
        self.first_run()
        program = self.plant_program()
        with mock.patch("export_run.run", side_effect=trap), \
                mock.patch("export_verify.make_harmonized", side_effect=trap):
            code, lines, held = self.command("")
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        self.assertEqual(PROGRAM_TEXT, program.read_bytes())
        self.assertEqual(section_run.NO_CHANGE, lines[-1].strip())

    def test_the_end_of_input_at_the_list_ends_as_enter_does(self) -> None:
        self.first_run()
        self.plant_program()
        code, lines, _held = self.command()
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(section_run.NO_CHANGE, lines[-1].strip())

    def test_a_change_and_then_enter_run_the_export(self) -> None:
        self.first_run()
        self.plant_program()
        exported = []

        def export(survey, screen, **options):
            exported.append((survey, options))
            screen.line("The invented export ran.")
            return 0

        # urban is approved. [k] skips it now, so its decision changes.
        code, lines, held = self.command("urban", "k", "", export=export)
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        self.assertEqual([(self.survey, {"ask_documents": True})], exported)
        self.assertNotIn(section_run.NO_CHANGE, text)
        # Before the change the prompt ends the run. After it, the prompt
        # of the end of a run of today makes the do-file.
        self.assertIn(section_run.REVIEW_SECTION + "urban", lines)
        self.assertIn(section_run.REVIEW_QUESTION, lines)
        self.assertIn(f"{SURVEY}: ", text)
        self.assertEqual("The invented export ran.", lines[-1].strip())

    def test_an_export_failure_gives_its_code(self) -> None:
        self.first_run()
        self.plant_program()
        code, _lines, _held = self.command(
            "urban", "k", "", export=lambda *_args, **_kwargs: 1)
        self.assertEqual(1, code)


class TheFreshTests(FinishedCase):
    """The answer fresh at the list."""

    def test_fresh_asks_the_typed_yes_of_today_and_opens_the_plan_page(self) -> None:
        self.first_run()
        program = self.plant_program()
        code, lines, held = self.command("fresh", "yes")
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        self.assertLess(text.index("- cards"), text.index(fresh_run.LEAD))
        self.assertIn(fresh_run.PROMPT + "yes", lines)
        moved = text.index(fresh_run.MOVED)
        # After the move the plan page of a first run shows, and the end of
        # input stops it.
        again = text[moved:]
        self.assertIn("GLD HARMONIZATION - TST_2024_LFS - plan", again)
        self.assertIn("Type yes to run the 10 agents in order", again)
        self.assertNotIn("the saved run", again)
        self.assertIn(harmonize.NOTHING_RAN, again)
        self.assertFalse((self.work / "variables").exists())
        self.assertTrue((self.work / fresh_run.ARCHIVE_FOLDER).is_dir())
        self.assertEqual(PROGRAM_TEXT, program.read_bytes())

    def test_start_fresh_is_the_same_answer(self) -> None:
        self.first_run()
        self.plant_program()
        code, lines, _held = self.command("Start  Fresh", "yes")
        self.assertEqual(0, code)
        self.assertIn(fresh_run.MOVED, "\n".join(lines))

    def test_a_no_at_fresh_returns_to_the_list_with_each_file_in_place(self) -> None:
        self.first_run()
        program = self.plant_program()
        # The list writes no file, so the whole survey folder stays.
        before = tree(self.survey)
        code, lines, held = self.command("fresh", "no", "")
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        self.assertIn(fresh_run.KEPT, text)
        self.assertEqual(2, text.count(section_run.REVIEW_HEAD))
        self.assertEqual(section_run.NO_CHANGE, lines[-1].strip())
        self.assertEqual(before, tree(self.survey))
        self.assertEqual(PROGRAM_TEXT, program.read_bytes())


class ThePageFlagTests(FinishedCase):
    """The flags of a page keep the pages of today."""

    def setUp(self) -> None:
        super().setUp()
        self.first_run()
        self.plant_program()

    def page(self, **options):
        ask, lines, _held = self.answers()
        with mock.patch.object(harmonize, "finished_survey", side_effect=trap), \
                mock.patch.object(section_session.readiness_chat, "build_runner",
                                  side_effect=rf.refuse):
            code = harmonize.run(self.survey, gld_schema=plan_page.DEFAULT_SCHEMA,
                                 ask=ask, say=lines.append, proposal_only=True,
                                 card_list=True, **options)
        return code, "\n".join(lines)

    def test_section_tier_and_plan_only_show_the_page_of_today(self) -> None:
        cases = {
            "section": {"section": "GEO", "whole_run": False,
                        "after_confirmation": harmonize.continue_with_run},
            "tier": {"section": "TIER1", "whole_run": False,
                     "after_confirmation": harmonize.continue_with_run},
            "plan-only": {"whole_run": True, "confirmation_only": True,
                          "after_confirmation": None},
        }
        for name, options in cases.items():
            with self.subTest(flag=name):
                code, text = self.page(**options)
                self.assertEqual(0, code, text)
                self.assertNotIn("- cards", text)
                self.assertIn(harmonize.NOTHING_RAN, text)

    def test_main_asks_for_the_list_with_no_flag_and_not_with_fresh(self) -> None:
        def launch(*flags):
            with mock.patch.object(harmonize, "run", return_value=0) as entry, \
                    mock.patch.object(harmonize, "settle_sign_in", return_value=None), \
                    mock.patch.object(harmonize, "fresh_start", return_value=None):
                with self.assertRaises(SystemExit):
                    harmonize.main([str(self.survey), *flags])
            return entry.call_args.kwargs

        self.assertTrue(launch()["card_list"])
        self.assertFalse(launch("--fresh")["card_list"])
        for flags in (("--section", "GEO"), ("--tier", "1"), ("--plan-only",)):
            with self.subTest(flags=flags):
                found = launch(*flags)
                self.assertTrue(found["section"] is not None
                                or found["confirmation_only"])

    def test_export_do_keeps_its_page(self) -> None:
        with mock.patch.object(harmonize, "export_command", return_value=0) as export, \
                mock.patch.object(harmonize, "run", side_effect=trap):
            with self.assertRaises(SystemExit) as stop:
                harmonize.main([str(self.survey), "--export-do"])
        self.assertEqual(0, stop.exception.code)
        export.assert_called_once()


if __name__ == "__main__":
    unittest.main()
