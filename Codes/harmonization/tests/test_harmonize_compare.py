"""The command harmonize-compare (harmonize_compare.py): the page, the
refusals, the files and where they go, the answer key that it never reads,
the privacy gate, the command line of the child run of harmonization-prep,
and the launchers.

The whole module runs under a refusing socket. Every survey, name and
number here is invented (compare_fixtures.py).
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import compare_fixtures as fx  # noqa: E402
import compare_inventory  # noqa: E402
import compare_logic  # noqa: E402
import harmonize_compare  # noqa: E402

MODEL_MODULES = ("anthropic", "openai", "proposal_transport", "section_session",
                 "card_conversation")


def _refuse(*args, **kwargs):
    raise OSError("the network is closed in this test")


class CommandCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        patcher = mock.patch.object(socket, "socket", _refuse)
        patcher.start()
        self.addCleanup(patcher.stop)

    def command(self, *argv):
        lines: list[str] = []
        # CHANGED (2026-10-22, reuse review fix): the original commit of the
        # reuse assessment added "--local" here. The default command now asks
        # for a paid assessment, and these tests check the page of the free
        # comparison, which --local keeps. The assertions did not change.
        # Every test that calls command() runs --local for this reason.
        code = harmonize_compare.run(["--local", *[str(item) for item in argv]],
                                     say=lines.append)
        return code, lines

    def flat(self, lines: list[str]) -> str:
        """The page as one line of words with one space between them, so a
        sentence that wraps and a table row still match. Added (2026-10-09,
        compare groups)."""
        return " ".join(" ".join(lines).split())

    def files_under(self, folder: Path) -> set[str]:
        return {path.relative_to(folder).as_posix()
                for path in folder.rglob("*") if path.is_file()}


class PageTests(CommandCase):

    def test_the_page_and_the_three_files(self):
        def change(frame, labels, values):
            frame.loc[frame.index[:100], "Firm_size"] = 6.0
            return frame.drop(columns=["Wage"])
        pair = fx.make_pair(self.root, change)
        before = self.files_under(self.root)
        code, lines = self.command(pair.reference, pair.new)
        self.assertEqual(0, code, lines)
        # CHANGED (2026-10-09, compare groups): the page shows the agent
        # variables in five groups (owner, 2026-10-09: "Yes, as shown"). The
        # old lines are gone: "5 variables need a look: ...", the "Redo" and
        # "Review" flag lines, "Raw variables: ...", "Code builds 0 reused
        # cards. ..." and the run line. Each assertion below checks the same
        # fact in its new place. The plan counts at the end do not change.
        page = self.flat(lines)
        self.assertIn("XYZ 2031 can reuse 33 of the 38 agent variables of "
                      "XYZ 2030.", page)
        self.assertIn("Code builds 0 cards. The agents write 38: 4 to review, "
                      "1 from zero.", page)
        self.assertIn("-- 5. lost source", page)
        self.assertIn("wage_no_compen Wage redo", page)
        # CHANGED (2026-10-26, compare layout): the reason under a row is a
        # point with the dash, so "- check:" follows the row. Before, the
        # line read "check:" with no dash. The words do not change.
        self.assertIn("unitwage ✓ no source variable - review - check: its "
                      "partner wage_no_compen is redo.", page)
        self.assertIn("Reuse copies the 2030 choices, faults included.", page)
        # CHANGED (2026-10-07, part B): the run reads the plan now, so the
        # line "The harmonization run does not read the plan yet." is gone.
        # The page says how many cards code builds. This fixture has no
        # reference harmonized file, so the gate cannot run and code builds
        # no card. The counts below do not change.
        self.assertIn('Next: harmonization "<XYZ 2031 folder>" sends each '
                      "agent variable to its agent.", page)
        # CHANGED (2026-10-26, compare layout): the second sentence of a flag
        # is a point under the flag, with the dash. Before, the two
        # sentences were one paragraph. The words do not change.
        self.assertIn("The fidelity gate cannot run: XYZ 2030 has no harmonized "
                      "file named XYZ_2030_LFS_V01_M_V02_A_GLD_ALL.dta. - Each "
                      "reusable variable goes to its agent.", page)
        self.assertNotIn("does not read the plan yet", page)
        self.assertIn("Wrote plan.json, comparison.json and report.md in "
                      "XYZ_2031_LFS_V01_M_V01_A_GLD/Work/harmonization/reuse",
                      page)
        after = self.files_under(self.root)
        self.assertEqual({"XYZ_2031_LFS/XYZ_2031_LFS_V01_M_V01_A_GLD/Work/"
                          "harmonization/reuse/" + name
                          for name in ("plan.json", "comparison.json",
                                       "report.md")}, after - before)
        self.assertEqual(set(), before - after)
        plan = json.loads((pair.reuse / "plan.json").read_text())
        self.assertEqual("gld-reuse-plan/1", plan["schema"])
        self.assertEqual(51, len(plan["variables"]))
        self.assertEqual(
            {"reuse": 33, "reuse_renamed": 0, "review": 4, "redo": 1,
             "built_by_code": 13, "card_by_code": 0, "card_by_agent": 38},
            plan["counts"])
        comparison = json.loads((pair.reuse / "comparison.json").read_text())
        self.assertEqual("gld-reuse-comparison/1", comparison["schema"])
        self.assertEqual(28, len(comparison["records"]))
        self.assertEqual(comparison["thresholds"]["tvd"], 0.10)
        report = (pair.reuse / "report.md").read_text()
        self.assertTrue(report.startswith("# harmonize-compare: XYZ 2030 "
                                          "(V02 do-file) and XYZ 2031"))
        self.assertIn("A swap of two codes that keeps the labels passes every "
                      "test.", report)

    def test_a_rename_gets_a_flag_line_on_the_page(self):
        """Added (2026-10-07, check round 1). Owner, 2026-10-06: "If
        different name we have to flag it". Design 2.1: SR is a flag."""
        def change(frame, labels, values):
            labels["Edu_level"] = labels.pop("Education")
            values["Edu_level"] = values.pop("Education")
            return frame.rename(columns={"Education": "Edu_level"})
        pair = fx.make_pair(self.root, change)
        code, lines = self.command(pair.reference, pair.new)
        self.assertEqual(0, code, lines)
        # CHANGED (2026-10-09, compare groups): a renamed variable is a row of
        # group 3 with the two names, in place of a "Renamed" flag line. The
        # line "Raw variables: ..." is gone; the rule of group 3 counts the
        # three variables. The files do not change.
        for name in ("educat7", "educat_orig", "literacy"):
            self.assertIn(f"         {name:<18}Education              "
                          "Edu_level              agent", lines)
        self.assertIn("-- 3. changed source name ------------------------------ "
                      "3 variables", lines)
        comparison = json.loads((pair.reuse / "comparison.json").read_text())
        self.assertEqual(["flag"], [record["severity"] for record
                                    in comparison["records"]
                                    if record["match"] == "SR"])
        plan = json.loads((pair.reuse / "plan.json").read_text())
        entry = next(item for item in plan["variables"]
                     if item["variable"] == "educat7")
        self.assertEqual(["SR"], [item["code"] for item in entry["reasons"]])

    def test_a_stable_pair_has_no_rename_line_and_no_flag(self):
        """Added (2026-10-07, check round 1): the quiet direction."""
        pair = fx.make_pair(self.root)
        code, lines = self.command(pair.reference, pair.new)
        self.assertEqual(0, code, lines)
        # CHANGED (2026-10-09, compare groups): the page has no "Renamed"
        # line any more, so the check looks at group 3: it counts 0
        # variables and prints "none".
        at = lines.index("-- 3. changed source name ------------------------------"
                         " 0 variables")
        self.assertEqual("         none", lines[at + 2])
        comparison = json.loads((pair.reuse / "comparison.json").read_text())
        self.assertEqual([], [record["id"] for record in comparison["records"]
                              if record["severity"] == "flag"])

    def test_a_second_run_replaces_the_files(self):
        pair = fx.make_pair(self.root)
        self.assertEqual(0, self.command(pair.reference, pair.new)[0])
        self.assertEqual(0, self.command(pair.reference, pair.new)[0])
        self.assertEqual({"plan.json", "comparison.json", "report.md"},
                         self.files_under(pair.reuse))

    def test_each_folder_form_names_the_survey(self):
        pair = fx.make_pair(self.root)
        code, lines = self.command(pair.ref_master, pair.new_gld)
        self.assertEqual(0, code, lines)

    def test_a_later_reference_year_is_allowed_and_said(self):
        pair = fx.make_pair(self.root)
        # The new year as the reference needs a do-file: give it one.
        gld = pair.new / "XYZ_2031_LFS_V01_M_V02_A_GLD" / "Programs"
        gld.mkdir(parents=True)
        (gld / "XYZ_2031_LFS_V01_M_V02_A_GLD_ALL.do").write_text(
            fx.DO_FILE.replace("person_2030", "person_2031")
            .replace("{extra_merge}", "").replace("{assembly}", ""))
        code, lines = self.command(pair.new, pair.reference)
        self.assertEqual(0, code, lines)
        # CHANGED (2026-10-09, compare groups): the line is in the section
        # "the answer", indented like the other lines of a section.
        # CHANGED (2026-10-26, compare layout): each line of the answer is a
        # bullet ("* " in the plain form). Before, the line had no bullet.
        self.assertIn("         * The reference year 2031 is later than the new "
                      "year 2030.", lines)

    def test_no_model_module_is_imported(self):
        """A fresh Python process runs the command with the network closed
        and then lists the model modules that it imported. Other test files
        import those modules, so the check needs its own process.

        CHANGED (2026-10-22, reuse review fix): the original commit of the
        reuse assessment added "--local" to this run. The default command
        now asks for a paid assessment and imports the model modules after
        the local checks, so the rule of this test is the rule of --local.
        The assertion did not change."""
        import subprocess

        pair = fx.make_pair(self.root)
        script = "\n".join([
            "import socket, sys",
            "def refuse(*a, **k): raise OSError('closed')",
            "socket.socket = refuse",
            f"sys.path.insert(0, {str(HERE.parent)!r})",
            "import harmonize_compare",
            f"code = harmonize_compare.run(['--local', {str(pair.reference)!r}, "
            f"{str(pair.new)!r}], say=lambda line: None)",
            f"print(code, sorted(set({list(MODEL_MODULES)!r}) & set(sys.modules)))",
        ])
        done = subprocess.run([sys.executable, "-c", script],
                              capture_output=True, text=True, timeout=300,
                              env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual("0 []", done.stdout.strip(), done.stderr)


class RefusalTests(CommandCase):

    def assert_refused(self, argv, line, pair=None):
        code, lines = self.command(*argv)
        self.assertEqual(1, code)
        self.assertEqual(1, len(lines), lines)
        self.assertIn(line, lines[0])
        if pair is not None:
            self.assertFalse((pair.new_gld / "Work" / "harmonization").exists())

    def test_a_folder_that_is_not_a_survey(self):
        pair = fx.make_pair(self.root)
        other = self.root / "not a survey"
        other.mkdir()
        self.assert_refused((other, pair.new),
                            f"{other} is not a GLD survey folder.", pair)

    def test_two_different_surveys(self):
        pair = fx.make_pair(self.root)
        other = self.root / "XYZ_2031_HIES" / "XYZ_2031_HIES_V01_M"
        other.mkdir(parents=True)
        self.assert_refused((pair.reference, other.parent),
                            "XYZ LFS and XYZ HIES are not the same survey. "
                            "Compare two years of one survey.", pair)

    def test_the_same_year_twice(self):
        pair = fx.make_pair(self.root)
        self.assert_refused((pair.new, pair.new_master),
                            "Both folders are XYZ 2031. Give two different "
                            "years.", pair)

    def test_a_reference_with_no_do_file(self):
        pair = fx.make_pair(self.root)
        for path in (pair.new_gld / "Programs").iterdir():
            path.unlink()
        self.assert_refused((pair.new, pair.reference),
                            "XYZ 2031 has no GLD do-file. It cannot be a "
                            "reference.")
        self.assertFalse((pair.reference / "XYZ_2030_LFS_V01_M_V02_A_GLD"
                          / "Work").exists())

    def test_a_new_year_with_no_raw_data(self):
        pair = fx.make_pair(self.root)
        for path in (pair.new_master / "Data" / "Stata").iterdir():
            path.unlink()
        self.assert_refused((pair.reference, pair.new),
                            "XYZ 2031 has no raw data in Data/Original or "
                            "Data/Stata.", pair)

    def test_an_unreadable_raw_file(self):
        pair = fx.make_pair(self.root)
        (pair.new_master / "Data" / "Stata" / "broken.dta").write_bytes(
            b"not a dataset")
        self.assert_refused((pair.reference, pair.new),
                            "Code cannot read broken.dta", pair)

    def test_one_argument_is_refused(self):
        pair = fx.make_pair(self.root)
        self.assert_refused((pair.reference,), "Give two survey folders", pair)

    def test_help_is_free_and_needs_no_survey(self):
        with mock.patch.object(harmonize_compare, "check", side_effect=AssertionError("must not read data")):
            for flag in ("--help", "-h"):
                code, lines = self.command(flag)
                self.assertEqual(code, 0)
                self.assertIn("harmonize-compare", self.flat(lines))


class AnswerKeyTests(CommandCase):

    def test_the_command_never_reads_the_new_years_gld_folder(self):
        """The do-file and the harmonized file of the new year are the
        answer key. No file under the new GLD folder is opened, except the
        three files it writes. The older GLD version of the reference is
        not read either."""
        pair = fx.make_pair(self.root)
        (pair.new_gld / "Data" / "Harmonized" / "answer.dta").write_bytes(b"")
        opened: list[Path] = []
        real_text = compare_logic.read_do_text
        real_read = compare_inventory._read

        def text(path):
            opened.append(Path(path))
            return real_text(path)

        def read(path, **options):
            opened.append(Path(path))
            return real_read(path, **options)

        with mock.patch.object(compare_logic, "read_do_text", text), \
                mock.patch.object(compare_inventory, "_read", read):
            code, lines = self.command(pair.reference, pair.new)
        self.assertEqual(0, code, lines)
        self.assertIn(pair.do_file, opened)
        older = pair.reference / "XYZ_2030_LFS_V01_M_V01_A_GLD"
        for path in opened:
            for folder in (pair.new_gld, older):
                self.assertFalse(path.is_relative_to(folder), path)

    def test_an_archive_subfolder_is_not_read(self):
        pair = fx.make_pair(self.root)
        archive = pair.new_master / "Data" / "Stata" / "archive"
        archive.mkdir()
        (archive / "person_2031.dta").write_bytes(b"not a dataset")
        code, lines = self.command(pair.reference, pair.new)
        self.assertEqual(0, code, lines)


class PrivacyTests(CommandCase):

    def test_the_files_hold_no_data_row(self):
        pair = fx.make_pair(self.root)
        self.assertEqual(0, self.command(pair.reference, pair.new)[0])
        frame = fx.base_frame()
        texts = [(pair.reuse / name).read_text()
                 for name in ("plan.json", "comparison.json", "report.md")]
        joined = "\n".join(texts)
        # No identifier value and no free text value.
        for value in ("900123", "901999", "10333"):
            self.assertNotIn(value, joined)
        for value in frame["Name_text"].head(50):
            self.assertNotIn(value, joined)
        comparison = json.loads(texts[1])
        by_name = {item["reference"]["name"]: item for item in
                   comparison["records"] if item["reference"]}
        for name in ("Person_ID", "HH_ID", "Name_text"):
            stats = by_name[name]["reference"]["stats"]
            self.assertEqual({"kind", "rows", "answers", "missing_share",
                              "distinct"}, set(stats), name)
        self.assertEqual({"1", "2"},
                         set(by_name["Sex"]["reference"]["stats"]["shares"]))
        self.assertNotIn("shares", by_name["Hours"]["reference"]["stats"])


class PrepCommandTests(CommandCase):
    """The command line of the child run of harmonization-prep (2026-11-20).

    The child run shares the terminal with harmonize-compare, and the person
    gives one yes for the whole comparison. So the child run starts no doc
    prep, asks no conversion question and moves no file. These tests read
    the command line and start no prep. The survey path is INVENTED.
    """

    SURVEY = Path("INVENTED_2031_LFS")
    THE_THREE = ("--no-docs", "--no-convert", "--force")
    OF_TODAY = ("--profile", "--apply-proposed-labels", "--classify-live",
                "--assemble-live", "--duplicates-live", "--no-chat")
    # Each flag here turns on the step that one of THE_THREE turns off, or
    # runs the old order of prep. None of them belongs in the child run.
    CONTRADICTING = ("--docs-live", "--convert", "--no-stages")

    def test_the_command_holds_the_three_flags(self):
        command = harmonize_compare.prep_command(self.SURVEY)
        for flag in self.THE_THREE:
            with self.subTest(flag=flag):
                self.assertIn(flag, command)

    def test_the_command_starts_the_prep_script_on_the_survey(self):
        command = harmonize_compare.prep_command(self.SURVEY)
        self.assertEqual([sys.executable, str(harmonize_compare.PREP_SCRIPT),
                          str(self.SURVEY)], command[:3])
        self.assertEqual("run_harmonization_prep.py",
                         harmonize_compare.PREP_SCRIPT.name)
        flags = command[3:]
        self.assertTrue(all(flag.startswith("--") for flag in flags), flags)
        self.assertEqual(len(flags), len(set(flags)),
                         "each flag stands once")

    def test_each_flag_of_today_stays(self):
        # The change adds flags. The flags that the child run has today
        # stay in its command.
        command = harmonize_compare.prep_command(self.SURVEY)
        for flag in self.OF_TODAY:
            with self.subTest(flag=flag):
                self.assertIn(flag, command)

    def test_no_flag_contradicts_the_three(self):
        command = harmonize_compare.prep_command(self.SURVEY)
        for flag in self.CONTRADICTING:
            with self.subTest(flag=flag):
                self.assertNotIn(flag, command)

    def test_the_child_run_starts_with_that_command(self):
        # run_prep builds its command with prep_command, so the child
        # process gets the three flags. The mock replaces the process.
        seen: list[list[str]] = []

        def fake_run(command, *args, **kwargs):
            seen.append(list(command))
            return subprocess.CompletedProcess(command, 7)

        with mock.patch.object(subprocess, "run", side_effect=fake_run):
            code = harmonize_compare.run_prep(self.SURVEY)
        self.assertEqual(7, code)
        self.assertEqual([harmonize_compare.prep_command(self.SURVEY)], seen)
        for flag in self.THE_THREE:
            with self.subTest(flag=flag):
                self.assertIn(flag, seen[0])


class LauncherTests(unittest.TestCase):

    def test_the_sh_launcher_calls_this_command(self):
        path = REPO / "bin" / "harmonize-compare"
        text = path.read_text(encoding="utf-8")
        self.assertIn("/Codes/harmonization/harmonize_compare.py", text)
        self.assertIn('"$@"', text)
        if os.name == "posix":
            self.assertTrue(os.access(path, os.X_OK))

    def test_the_bat_launcher_keeps_crlf_and_the_fallback(self):
        data = (REPO / "bin" / "harmonize-compare.bat").read_bytes()
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""),
                         "every line ends in CRLF")
        text = data.decode("ascii")
        self.assertIn(r"..\Codes\harmonization\harmonize_compare.py", text)
        lines = [line.strip() for line in text.splitlines()]
        for call in ('start "" /wait /b py -3 "%DOOR%" %*',
                     'start "" /wait /b python3 "%DOOR%" %*',
                     'start "" /wait /b python "%DOOR%" %*'):
            self.assertIn(call, lines)
            self.assertEqual("exit /b %ERRORLEVEL%",
                             lines[lines.index(call) + 1], call)
        self.assertLess(text.index("py -3"), text.index("python3 \""))


if __name__ == "__main__":
    unittest.main()
