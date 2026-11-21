"""The stages of the one harmonization-prep (prep_stages.py).

The owner approved the order on 2026-11-16 (PHASE1-MOCKUP.md, parts 1, 2,
4 and 5): the stage line DOC PREP, DOCUMENTS, DOC MAP, the stage line
DATA PREP, FILES and FORMATS. His answers of 2026-11-19 add two things:
"there should eb more white spaces, between FILES REVIEW line and the
dataset table, and the footnotes... same thing with FORMATS", and the
names "data prep agent" and "doc prep agent".

Each test checks both directions where it can: the new screen does what
it must, and the screen of harmonization-readiness stays as it is today.

Each survey, file name, answer and number in these tests is INVENTED. The
surveys come from screen_fixtures.py and from the EPHPM case of
Codes/datacheck/tests/variant_fixtures.py, whose data are invented. No
test calls a model: the fixture classifier replays invented answers, and
the agents and the chat are refused. data-check runs as the real command.
"""
from __future__ import annotations

import argparse
import io
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE.parent, HERE, CODES / "datacheck" / "tests",
                CODES / "docmap" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import blocks  # noqa: E402
import prep_stages  # noqa: E402
import readiness_blocks as rb  # noqa: E402
import run_readiness  # noqa: E402
import runlog  # noqa: E402
import screen_fixtures as sf  # noqa: E402

FLAG_NAMES = {"--no-convert": ("convert", False),
              "--docs-live": ("docs_live", True),
              "--no-docs": ("docs_live", False),
              "--no-chat": ("no_chat", True),
              "--force": ("force", True)}


def build(root: Path, kind: str) -> Path:
    if kind == "clean":
        return sf.clean_survey(root)
    if kind == "alternates":
        import variant_fixtures as vf  # noqa: PLC0415

        return vf.build_ephpm_case(root)["survey"]
    return sf.messy_survey(root, readme=kind == "messy+readme")


def arguments(survey: Path, flags) -> argparse.Namespace:
    """The arguments of harmonization-readiness for ``flags``."""
    args = argparse.Namespace(survey_dir=survey, configure=False,
                              convert=None, docs_live=None, no_chat=False,
                              no_install=True, sign_in="desktop",
                              provider="company")
    for flag in flags:
        name, value = FLAG_NAMES[flag]
        setattr(args, name, value)
    return args


def places(survey: Path) -> tuple[Path, Path, Path]:
    out_root = (run_readiness.find_work_folder(survey)
                / run_readiness.OUT_DIRNAME)
    return out_root, out_root / "metadata", out_root / "docreview"


def stage_run(case, kind: str, answers, *flags, keyboard: bool = True,
              responses=None, extra=None, map_step: bool = False):
    """One run of the stages on their own screen. Returns (screen,
    script, root, survey)."""
    holder = tempfile.TemporaryDirectory()
    case.addCleanup(holder.cleanup)
    root = Path(holder.name).resolve()
    survey = build(root, kind)
    if extra is not None:
        extra(survey)
    out_root, metadata_dir, docreview_dir = places(survey)
    metadata_dir.mkdir(parents=True, exist_ok=True)
    with sf.readiness_run(answers, responses=(sf.MSY_RESPONSES
                                              if responses is None
                                              else responses),
                          root=root, map_step=map_step) as (out, script):
        code = prep_stages.run_alone(arguments(survey, flags), survey,
                                     out_root, metadata_dir, docreview_dir,
                                     keyboard=keyboard)
    case.assertEqual(0, code, out.getvalue())
    return out.getvalue(), script, root, survey


def old_run(case, kind: str, answers, *flags, responses=None):
    """One run of the screen of harmonization-readiness of today."""
    holder = tempfile.TemporaryDirectory()
    case.addCleanup(holder.cleanup)
    root = Path(holder.name).resolve()
    survey = build(root, kind)
    with sf.readiness_run(answers, responses=(sf.MSY_RESPONSES
                                              if responses is None
                                              else responses),
                          root=root) as (out, script):
        sys.argv = ["run_readiness.py", str(survey), *flags,
                    "--sign-in", "desktop"]
        try:
            run_readiness.main()
            code = 0
        except SystemExit as exc:
            code = exc.code
    case.assertIn(code, (0, None), out.getvalue())
    return out.getvalue(), script, root, survey


def squash(text: str) -> str:
    """The text with each run of spaces and line ends as one space, so a
    sentence that wraps on the screen still matches."""
    return " ".join(sf.visible(text).split())


def lines_of(screen: str) -> list[str]:
    return [line.rstrip() for line in sf.visible(screen).splitlines()]


def block(lines: list[str], label: str) -> list[str]:
    """The lines of one block, from its label to the next rule."""
    start = next(index for index, line in enumerate(lines)
                 if line.startswith(f"{label:<{blocks.LABEL}}"))
    end = next((index for index in range(start + 1, len(lines))
                if lines[index].startswith(("---", "===", "───", "═══"))),
               len(lines))
    return lines[start:end]


def files_under(folder: Path) -> list[str]:
    """The files below ``folder``. A time stamp in a name, such as
    doc_actions_20261120-134826.log, reads <stamp>."""
    return sorted(re.sub(r"\d{8}-\d{6}", "<stamp>",
                         path.relative_to(folder).as_posix())
                  for path in folder.rglob("*") if path.is_file())


def stata(survey: Path) -> Path:
    return next(survey.glob("*_V01_M")) / "Data" / "Stata"


# The answers of the messy survey with --docs-live and --no-convert. The
# doc check asks first now: no to the doc agent, then yes to each filing.
# Then FORMATS asks the data prep agent question.
MESSY_NEW = ["no", "y", "y", "no"]
# The same survey on the screen of today: the data prep agent comes first.
MESSY_OLD = ["no", "no", "y", "y"]


class TestTheOrderOfTheBlocks(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict("os.environ", {"GLD_ATTACH_MAX_PAGES": "0"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_doc_prep_comes_before_data_prep(self):
        # The clean survey with the DOC MAP block: "y" copies the Doc
        # folder, and Enter skips the billable map.
        screen, script, _, _ = stage_run(self, "clean", ["y", ""],
                                         "--no-chat", responses={},
                                         map_step=True)
        shown = sf.visible(screen)
        order = [shown.index(text) for text in (
            "GLD PREP - CLN_2024_LFS", "SIGN-IN",
            "DOC PREP    stage 1 of 2", "DOCUMENTS   ", "DOC MAP     ",
            "DATA PREP   stage 2 of 2", "FILES       OK", "FORMATS     OK",
            "READY for harmonization-prep")]
        self.assertEqual(sorted(order), order, shown)
        self.assertIn("Each dataset has one .dta in Data/Stata.", shown)
        self.assertNotIn("DATA        ", shown)
        # CHANGED (2026-11-16, the numbered list of the doc map): the prompt
        # was "Type yes to run it (Enter skips):". The owner asked on
        # 2026-11-16 for one numbered row for each PDF in place of the one yes.
        self.assertEqual("Type all, numbers like 1-3,7, or press Enter to skip:",
                         script.prompts[-1])

    def test_the_four_parts_of_formats_come_in_their_order(self):
        # Data/Stata gets a byte copy of one alternate (an INVENTED name).
        # FORMATS moves it, says no conversion runs, asks about the
        # alternates, then asks the data prep agent question. The copy has
        # the longer name, so the keep rule moves the copy.
        import variant_fixtures as vf  # noqa: PLC0415

        COPY = vf.TEXT_LABELLED.replace(".dta", " (1).dta")

        def copy(survey):
            folder = stata(survey)
            shutil.copy2(folder / vf.TEXT_LABELLED, folder / COPY)

        screen, script, _, survey = stage_run(
            self, "alternates", ["", "", "no"], "--no-convert", extra=copy)
        lines = lines_of(screen)
        formats = squash("\n".join(block(lines, "FORMATS")))
        moved = formats.index(f"{COPY} holds the same bytes as")
        converts = formats.index("You gave --no-convert, so the run "
                                 "converts nothing.")
        alternates = formats.index(f"Move {vf.VALUE_LABELLED} to "
                                   "Data/Stata/Archive?")
        agent = formats.index("data prep agent")
        self.assertLess(moved, converts, formats)
        self.assertLess(converts, alternates, formats)
        self.assertLess(alternates, agent, formats)
        self.assertTrue((stata(survey) / "Archive" / COPY).is_file())
        self.assertEqual(["Type yes to move it (Enter skips):",
                          "Type yes to move it (Enter skips):",
                          "Type yes to open it (Enter skips):"],
                         script.prompts)

    def test_the_check_of_formats_comes_after_the_identical_files(self):
        # An INVENTED pair whose formats disagree in one value joins the
        # messy survey. The box of the billable step comes after the move
        # of the identical file and before the data prep agent question.
        # Enter skips the box, so no adapter is built.
        import pandas as pd  # noqa: PLC0415

        def pair(survey):
            data = next(survey.glob("*_V01_M")) / "Data"
            pd.DataFrame({"wage": [1500.75, 2250.5, 3100.25],
                          "age": [47, 58, 69]}).to_stata(
                data / "Stata" / "wage.dta", write_index=False)
            (data / "Original" / "wage.csv").write_text(
                "wage,age\n1500.75,47\n9876.125,58\n3100.25,69\n",
                encoding="utf-8")

        import format_agent  # noqa: PLC0415

        with mock.patch.object(format_agent, "build_adapter",
                               side_effect=AssertionError("no adapter")):
            screen, script, _, _ = stage_run(
                self, "messy+readme", ["no", "y", "y", "", "no"],
                "--docs-live", "--no-convert", extra=pair)
        formats = squash("\n".join(block(lines_of(screen), "FORMATS")))
        self.assertTrue(formats.startswith(
            "FORMATS 1 identical file, 1 file to convert, 1 pair of formats "
            "that disagree"), formats)
        moved = formats.index("holds the same bytes as")
        box = formats.index("billable step: examine the formats that "
                            "disagree")
        line = formats.index("flag wage.dta and wage.csv differ in other "
                             "values in 1 column (1 row). Recommendation: "
                             "review them.")
        agent = formats.index("data prep agent about")
        self.assertLess(moved, box, formats)
        self.assertLess(box, line, formats)
        self.assertLess(line, agent, formats)
        self.assertIn("wage.dta, wage.csv", formats[agent:])
        self.assertEqual("Type yes to run it (Enter skips):",
                         script.prompts[-2])

    def test_no_docs_gives_no_documents_block(self):
        screen, _, _, _ = stage_run(self, "clean", [], "--no-docs",
                                    "--no-chat", responses={})
        lines = lines_of(screen)
        self.assertEqual(["DOC PREP    NOT RUN", " " * 12 + "You gave --no-docs."],
                         block(lines, "DOC PREP"))
        shown = "\n".join(lines)
        self.assertNotIn("DOCUMENTS", shown)
        self.assertIn("DATA PREP   stage 2 of 2", shown)
        # The data is ready, so the verdict says the state of the doc
        # record in place of the item of --no-docs, as the screen of today.
        self.assertIn("The documents were not classified this run.", shown)


class TestTheFilesInWork(unittest.TestCase):
    def test_the_stages_write_the_files_that_run_blocks_writes(self):
        _, _, _, old = old_run(self, "messy+readme", MESSY_OLD,
                               "--docs-live", "--no-convert")
        _, _, _, new = stage_run(self, "messy+readme", MESSY_NEW,
                                 "--docs-live", "--no-convert")
        old_files = files_under(places(old)[0])
        new_files = files_under(places(new)[0])
        self.assertEqual(old_files, new_files)
        # The readiness record is one of them.
        self.assertTrue(any("readiness" in name and name.endswith(".json")
                            for name in new_files), new_files)

    def test_the_clean_survey_writes_the_same_files(self):
        _, _, _, old = old_run(self, "clean", ["y"], "--no-chat",
                               responses={})
        _, _, _, new = stage_run(self, "clean", ["y"], "--no-chat",
                                 responses={})
        self.assertEqual(files_under(places(old)[0]),
                         files_under(places(new)[0]))


class TestTheWhiteSpace(unittest.TestCase):
    def test_files_has_a_blank_line_before_and_after_the_table(self):
        screen, _, _, _ = stage_run(self, "messy+readme", MESSY_NEW,
                                    "--docs-live", "--no-convert",
                                    keyboard=False)
        files = block(lines_of(screen), "FILES")
        self.assertEqual("FILES       REVIEW", files[0])
        self.assertEqual("", files[1])
        self.assertTrue(files[2].lstrip().startswith("dataset"), files)
        first_note = next(index for index, line in enumerate(files)
                          if line.lstrip().startswith("[1] "))
        self.assertEqual("", files[first_note - 1], files)
        self.assertNotEqual("", files[first_note - 2], files)
        # Only these two blank lines: the notes and the time stay
        # together.
        self.assertEqual(2, files.count(""), files)

    def test_formats_has_a_blank_line_after_its_state_line(self):
        screen, _, _, _ = stage_run(self, "messy+readme", MESSY_NEW,
                                    "--docs-live", "--no-convert")
        formats = block(lines_of(screen), "FORMATS")
        self.assertEqual("FORMATS     1 identical file, 1 file to convert",
                         formats[0])
        self.assertEqual("", formats[1])
        self.assertNotEqual("", formats[2])

    def test_each_question_of_formats_has_one_blank_line_before_it(self):
        import variant_fixtures as vf  # noqa: PLC0415

        screen, _, _, _ = stage_run(self, "alternates", ["", "", "no"],
                                    "--no-convert")
        formats = block(lines_of(screen), "FORMATS")
        questions = [index for index, line in enumerate(formats)
                     if line.strip().startswith("Move ")
                     or line.strip().startswith("data prep agent")]
        self.assertEqual(3, len(questions), formats)
        for index in questions:
            self.assertEqual("", formats[index - 1], formats)
            self.assertNotEqual("", formats[index - 2], formats)
        self.assertNotIn(["", ""], [formats[i:i + 2]
                                    for i in range(len(formats) - 1)])
        self.assertIn(f"Move {vf.TEXT_LABELLED} to Data/Stata/Archive?",
                      "\n".join(formats))

    def test_formats_of_a_clean_survey_has_its_blank_line_too(self):
        screen, _, _, _ = stage_run(self, "clean", ["y"], "--no-chat",
                                    responses={})
        formats = block(lines_of(screen), "FORMATS")
        self.assertEqual(["FORMATS     OK", "",
                          " " * 12 + "Each dataset has one .dta in "
                          "Data/Stata."], formats)


class TestTheOldScreenStays(unittest.TestCase):
    def test_the_messy_screen_is_the_golden_of_today(self):
        screen, _, root, _ = old_run(self, "messy+readme", MESSY_OLD,
                                     "--docs-live", "--no-convert")
        sf.golden(self, "R1_messy_M4", sf.normalize(screen, root))
        data = block(lines_of(screen), "DATA")
        self.assertEqual("DATA        REVIEW", data[0])
        # No blank line between the state line and the table, or between
        # the table and the notes.
        self.assertTrue(data[1].lstrip().startswith("dataset"), data)
        first_note = next(index for index, line in enumerate(data)
                          if line.lstrip().startswith("[1] "))
        self.assertNotIn("", data[:first_note + 1])
        for label in ("FILES", "FORMATS", "DOC PREP", "DATA PREP"):
            self.assertNotIn(f"\n{label:<12}", "\n" + sf.visible(screen))

    def test_the_clean_screen_is_the_golden_of_today(self):
        screen, _, root, _ = old_run(self, "clean", ["y"], "--no-chat",
                                     responses={})
        sf.golden(self, "R2_clean_C1", sf.normalize(screen, root))

    def test_the_data_block_keeps_its_name_and_lines_by_default(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        report = {"status": "completed_with_findings", "rows": True}
        for kind, spaced in (("DATA", False), ("FILES", True)):
            stream = io.StringIO()
            view = blocks.Blocks(rb.child_screen.Screen(stream))
            run = rb.Run(argparse.Namespace(), Path(holder.name),
                         Path(holder.name), Path(holder.name),
                         Path(holder.name), view, report=report)

            class Cells:
                REVIEW_COLUMNS = ["dataset", "issue"]

                @staticmethod
                def review_cells(_report):
                    return [["hh", "[1]"]], ["hh is INVENTED."]

            with mock.patch.object(rb, "_datacheck_module",
                                   return_value=Cells):
                if kind == "DATA":
                    rb.data_block(run)
                else:
                    rb.data_block(run, label="FILES", spaced=True)
            lines = stream.getvalue().splitlines()
            head = lines.index(next(line for line in lines
                                    if line.startswith(kind)))
            if spaced:
                self.assertEqual("", lines[head + 1])
                self.assertEqual("", lines[head + 4])
            else:
                self.assertTrue(lines[head + 1].strip().startswith("dataset"))
                self.assertTrue(lines[head + 3].strip().startswith("[1]"))


class TestTheIdenticalFile(unittest.TestCase):
    COPY = "hh_roster (1).dta"

    def test_the_copy_moves_at_a_keyboard(self):
        screen, _, _, survey = stage_run(self, "messy+readme", MESSY_NEW,
                                         "--docs-live", "--no-convert")
        shown = squash(screen)
        archive = stata(survey) / "Archive"
        self.assertTrue((archive / self.COPY).is_file())
        self.assertFalse((stata(survey) / self.COPY).exists())
        self.assertTrue((stata(survey) / "hh_roster.dta").is_file())
        self.assertTrue((archive / "readme.txt").is_file())
        self.assertIn(f"flag {self.COPY} holds the same bytes as "
                      "hh_roster.dta. It is now in Data/Stata/Archive.",
                      shown)
        self.assertIn("hh_roster.dta stays, because Data/Original holds a "
                      "file with the same name.", shown)
        self.assertIn("data-check ran again", shown)
        # The copy is gone, and the rule reads the rest as flags, so the
        # verdict is READY. The screen of today says NOT READY for the same
        # survey (the golden R1_messy_M4).
        self.assertNotIn("NOT READY", shown)
        closing = shown[shown.index("READY for harmonization-prep"):]
        self.assertIn(f"{self.COPY} is in Data/Stata/Archive, because",
                      closing)
        # The group is gone, so no item asks to keep one of the two.
        self.assertNotIn("Keep one of", closing)
        moves = [entry for entry in runlog.RunLog(
            places(survey)[1], "data", survey.name).entries()
            if entry.get("kind") == "moved"]
        self.assertEqual(1, len(moves), moves)
        self.assertEqual(f"Data/Stata/Archive/{self.COPY}",
                         moves[0]["to"].split("_V01_M/", 1)[-1])

    def test_the_copy_stays_with_no_keyboard(self):
        screen, script, _, survey = stage_run(
            self, "messy+readme", MESSY_NEW, "--docs-live", "--no-convert",
            keyboard=False)
        shown = squash(screen)
        self.assertTrue((stata(survey) / self.COPY).is_file())
        self.assertFalse((stata(survey) / "Archive").exists())
        self.assertIn(f"flag {self.COPY} holds the same bytes as "
                      "hh_roster.dta. No person is at the keyboard, so no "
                      "file moved.", shown)
        # No question of FORMATS comes, so no agent opens.
        self.assertNotIn("data prep agent", shown)
        self.assertEqual([], script.refused)
        self.assertNotIn("Type yes to open it (Enter skips):",
                         script.prompts[1:])
        # The rule gets copies_stop=False, so the copy that stays is a
        # flag, and the verdict is READY.
        self.assertNotIn("NOT READY", shown)
        closing = shown[shown.index("READY for harmonization-prep"):]
        self.assertIn("No file moved: no person was at the keyboard.",
                      closing)

    def test_force_keeps_the_copy(self):
        screen, _, _, survey = stage_run(self, "messy+readme", MESSY_NEW,
                                         "--docs-live", "--no-convert",
                                         "--force")
        self.assertTrue((stata(survey) / self.COPY).is_file())
        self.assertIn("You gave --force, so no file moved.",
                      squash(screen))


class TestTheAlternates(unittest.TestCase):
    def test_a_group_of_possible_alternates_gets_its_question(self):
        import variant_fixtures as vf  # noqa: PLC0415

        screen, script, _, survey = stage_run(self, "alternates",
                                              ["", "", "no"], "--no-convert")
        formats = squash("\n".join(block(lines_of(screen), "FORMATS")))
        # The CSV of Data/Original has no .dta of its own name, so
        # data-check also lists it as a file to convert.
        self.assertTrue(formats.startswith(
            "FORMATS 1 file to convert, 1 group of possible alternates"),
            formats)
        self.assertIn("may hold one dataset in two forms.", formats)
        self.assertIn("Their bytes differ, so no file moved.", formats)
        self.assertIn(f"Move {vf.VALUE_LABELLED} to Data/Stata/Archive?",
                      formats)
        self.assertIn(f"Move {vf.TEXT_LABELLED} to Data/Stata/Archive?",
                      formats)
        self.assertIn("The assembly can read one dataset two times.",
                      formats)
        self.assertTrue((stata(survey) / vf.VALUE_LABELLED).is_file())
        self.assertTrue((stata(survey) / vf.TEXT_LABELLED).is_file())
        closing = squash(screen)[squash(screen).index(
            "READY for harmonization-prep") - 4:]
        self.assertIn("may hold one dataset in two forms. Both files stay.",
                      closing)
        self.assertEqual(2, script.prompts.count(
            "Type yes to move it (Enter skips):"))

    def test_a_yes_moves_one_alternate(self):
        import variant_fixtures as vf  # noqa: PLC0415

        screen, script, _, survey = stage_run(self, "alternates",
                                              ["yes", "no"], "--no-convert")
        moved = [name for name in (vf.VALUE_LABELLED, vf.TEXT_LABELLED)
                 if (stata(survey) / "Archive" / name).is_file()]
        self.assertEqual(1, len(moved), sf.visible(screen))
        self.assertIn(f"ok moved to Data/Stata/Archive/{moved[0]}",
                      sf.visible(screen))
        self.assertIn("data-check ran again", sf.visible(screen))
        self.assertEqual(1, script.prompts.count(
            "Type yes to move it (Enter skips):"))

    def test_back_undoes_the_move_of_an_alternate(self):
        import variant_fixtures as vf  # noqa: PLC0415

        screen, _, _, survey = stage_run(self, "alternates",
                                         ["yes", "back", "", "", "no"],
                                         "--no-convert")
        shown = sf.visible(screen)
        self.assertIn("is back in Data/Stata", shown)
        for name in (vf.VALUE_LABELLED, vf.TEXT_LABELLED):
            self.assertTrue((stata(survey) / name).is_file(), shown)

    def test_no_question_comes_with_no_keyboard(self):
        screen, script, _, _ = stage_run(self, "alternates", [],
                                         "--no-convert", keyboard=False)
        shown = sf.visible(screen)
        self.assertIn("No person is at the keyboard, so no question came.",
                      shown)
        self.assertEqual([], script.prompts)


class TestTheNames(unittest.TestCase):
    def test_the_agent_of_formats_is_the_data_prep_agent(self):
        screen, script, _, _ = stage_run(self, "messy+readme",
                                         ["no", "y", "y", "yes"],
                                         "--docs-live", "--no-convert")
        shown = sf.visible(screen)
        self.assertIn("data prep agent", shown)
        self.assertNotIn("data agent", shown)
        self.assertEqual(1, len(script.refused), script.refused)
        self.assertEqual("readiness", script.refused[0][
            script.refused[0].index("--stage") + 1])
        self.assertEqual("data prep agent", prep_stages.DATA_AGENT)
        self.assertEqual("doc prep agent", prep_stages.DOC_AGENT)


class TestTheSpacedScreen(unittest.TestCase):
    def test_a_question_takes_the_place_of_the_gap(self):
        stream = io.StringIO()
        view = prep_stages.Spaced(blocks.Blocks(rb.child_screen.Screen(stream)))
        view.label("FORMATS", "OK")
        view.gap()
        view.question("Move hh.dta to Data/Stata/Archive?", ["INVENTED"])
        view.gap()
        view.line("one line")
        view.line("two lines")
        lines = stream.getvalue().splitlines()
        self.assertEqual(["", "FORMATS     OK", "",
                          " " * 12 + "Move hh.dta to Data/Stata/Archive?",
                          " " * 12 + "INVENTED", "", " " * 12 + "one line",
                          " " * 12 + "two lines"], lines)

    def test_an_attribute_goes_to_the_screen_under_it(self):
        base = blocks.Blocks(rb.child_screen.Screen(io.StringIO()))
        view = prep_stages.Spaced(base)
        view._last_question = "INVENTED question"
        self.assertEqual("INVENTED question", base._last_question)


if __name__ == "__main__":
    unittest.main()
