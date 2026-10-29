"""Tests for a waiver on a data file: the waiver moves the file to the archive.

Added 2026-10-15 (data waiver). The owner, 2026-10-15: "the waived data
file is only in Original... and the waived data file goes to Archive, that
should be ensured... so tahat it doesnt affect harmonization-prep". A
waiver applies only to a data file in Data/Original. After the person's
reason and one typed yes, the waiver moves the file into
Data/Original/Archive with the one rename of move_file. No check reads an
archive, so data-check, the converter of harmonization-readiness and
harmonization-prep do not see the file. The readiness verdict and the
data-check report name the file with the reason.

Each rule is tested in both directions. data-check and the converter run
for real. The doc check record is written by hand in the shape the doc
check writes. The survey ZZZ_2019_LFS, its files, its values and the
reasons are invented. No model call and no network call.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for folder in (HERE.parent, CODES / "varprofile"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import pandas as pd  # noqa: E402

import label_sources  # noqa: E402
import readiness_rule  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import run_readiness  # noqa: E402
import runlog  # noqa: E402
import survey_paths  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

SID = "ZZZ_2019_LFS"
MASTER = f"{SID}_V01_M"
README = "Where is this data from - ReadMe.txt"
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "NO_COLOR": "1",
       "HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9"}
ENV.pop("WB_TEAM_NAME", None)
REASON = "unreadable copy of the Stata file"
SAV = f"{MASTER}/Data/Original/LFS_2019.sav"
MOVED = f"{MASTER}/Data/Original/Archive/LFS_2019.sav"


def today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def caveat(name: str = "LFS_2019.sav", renamed: str = "") -> str:
    """The caveat line of the owner's case, as the brief gives it."""
    tail = f" as {renamed}" if renamed else ""
    return (f"{name}: waived by you on {today()} and moved to "
            f"Data/Original/Archive{tail}: {REASON}.")


# Added 2026-10-27 (check audit): the flag of the unreadable LFS_2019.sav
# beside the LFS_2019.dta that reads. The file gave REVIEW, and readiness
# stopped prep. It is a flag now, and the state stays OK. The owner: "checks
# flag, never block". The tests of this file keep the waiver behavior: the
# waiver moves the file to the archive, and the flag is gone after
# data-check runs again.
FLAG = ("data-check: LFS_2019.sav: no reader opens this format. "
        "LFS_2019.dta reads, and prep uses it.")


def held(*args, **kwargs):
    """What Windows raises for a file that another program holds."""
    raise PermissionError(32, "The process cannot access the file because "
                              "it is being used by another process")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Survey:
    """One invented survey: LFS_2019.dta in Data/Stata and an unreadable
    LFS_2019.sav in Data/Original."""

    def __init__(self, base: Path) -> None:
        self.survey = base / SID
        self.master = self.survey / MASTER
        self.stata = self.master / "Data" / "Stata"
        self.original = self.master / "Data" / "Original"
        self.archive = self.original / "Archive"
        self.stata.mkdir(parents=True)
        self.original.mkdir()
        pd.DataFrame({"hhid": [1, 2, 3], "age": [30, 41, 52]}).to_stata(
            self.stata / "LFS_2019.dta", write_index=False)
        self.sav = self.original / "LFS_2019.sav"
        self.sav.write_bytes(b"\x00\x01 invented bytes that no reader opens")
        doc = self.master / "Doc"
        (doc / "Technical").mkdir(parents=True)
        (doc / "Technical" / README).write_text("invented provenance note\n",
                                                encoding="utf-8")
        self.meta = (self.survey / f"{SID}_V01_A_GLD" / "Work"
                     / "harmonization-readiness" / "metadata")
        self.meta.mkdir(parents=True)
        runlog.RunLog(self.meta, "doc", SID).record(
            "run", check="Doc check", state="PROCEED", why=[], unfiled=0,
            waived_files=[])
        self.panels: list[list[str]] = []
        self.screen = ""

    def data_check(self) -> str:
        done = subprocess.run(
            [sys.executable, str(CODES / "datacheck" / "data_check.py"),
             str(self.survey), "--metadata-dir", str(self.meta)],
            capture_output=True, text=True, env=ENV, timeout=300)
        assert done.returncode in (0, 1), done.stderr[-2000:]
        self.screen = done.stdout
        return readiness_rule.last_check_state(self.meta, "data")

    def report(self) -> dict:
        return json.loads((self.meta / "data_check.json").read_text())

    def tools(self) -> SurveyTools:
        return SurveyTools(self.survey, metadata_dir=self.meta)

    def waive(self, target: str = SAV, reason: str = REASON,
              answer: str = "yes", confirm=None) -> str:
        with mock.patch.object(survey_tools.ui, "confirm_panel",
                               side_effect=lambda action, lines:
                               self.panels.append(list(lines))):
            return self.tools().waive(
                target, reason, confirm=confirm or (lambda _: answer))

    def store(self) -> list[dict]:
        path = self.meta / survey_tools.WAIVERS_FILENAME
        return json.loads(path.read_text())["waivers"] if path.exists() else []

    def changes(self) -> list[dict]:
        path = self.meta / survey_tools.CHANGES_FILENAME
        return json.loads(path.read_text())["changes"] if path.exists() else []

    def data_log(self) -> list[dict]:
        return list(runlog.History(self.meta, "data").entries)

    def decide(self) -> readiness_rule.Readiness:
        return readiness_rule.decide_readiness(self.meta, self.survey)

    def assess(self) -> dict:
        with contextlib.redirect_stdout(io.StringIO()):
            return json.loads(self.tools().assess_readiness())

    def prep(self) -> tuple[int, str]:
        """harmonization-prep in plain mode with no model backend.

        CHANGED (2026-10-16, the merge of harmonization-2 into
        fix/prep-required-assembly): prep now runs the dataset
        classification and the key step as required steps, so a run with no
        model backend reports them as failed and exits 1. These tests check
        the waiver, not the assembly, so they ask for the explicit partial
        run --no-classify --no-assemble, which skips the classification,
        the key search and the assembly. A test
        that expected exit 0 still expects it, and a test that expected
        exit 1 because readiness stops prep still expects that."""
        output = io.StringIO()
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value=None), \
                mock.patch.object(prep.ui, "ask",
                                  side_effect=lambda prompt: ""), \
                contextlib.redirect_stdout(output):
            code = prep.main([str(self.survey), "--no-profile", "--no-labels",
                              "--no-classify", "--no-assemble", "--no-chat",
                              "--no-install", "--no-short-paths"])
        return code, output.getvalue()


class Case(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()
        # The waits of file_retry, so a held file does not sleep 5 s.
        patch = mock.patch.object(survey_tools._file_retry(), "sleep")
        patch.start()
        self.addCleanup(patch.stop)

    def make(self) -> Survey:
        return Survey(Path(tempfile.mkdtemp(dir=self.tmp)))


class TestTheWaiverMovesTheFile(Case):

    def test_the_waiver_moves_the_file_and_records_it(self):
        s = self.make()
        before = sha(s.sav)
        out = s.waive()
        self.assertEqual(
            f"waived and moved: {SAV} -> {MOVED}. The reason, the sha256 and "
            "both paths are recorded in waivers.json, chat_changes.json and "
            "the data log. No check reads a file in the archive. Run "
            "rerun_check, then assess_readiness.", out)
        # One move: the file is in the archive and gone from Data/Original.
        self.assertFalse(s.sav.exists())
        moved = s.archive / "LFS_2019.sav"
        self.assertEqual(before, sha(moved))
        self.assertEqual(["LFS_2019.sav"],
                         sorted(p.name for p in s.archive.iterdir()))
        # The person read the move, the reason and the note before the yes.
        panel = s.panels[0]
        self.assertEqual(f"The chat proposes to WAIVE {SAV} and MOVE it to "
                         "the archive:", panel[0])
        self.assertIn(f"  from  : {SAV}", panel)
        self.assertIn(f"  to    : {MOVED}", panel)
        self.assertIn(f"  reason: {REASON}", panel)
        self.assertIn(f"The folder {MASTER}/Data/Original/Archive is made "
                      "for this move.", panel)
        self.assertEqual(survey_tools.DATA_WAIVER_NOTE, panel[-1])
        # The record: the file name, its sha256, the reason, the date and
        # the old and the new path, in the waiver store.
        [entry] = s.store()
        self.assertEqual("Data/Original/Archive/LFS_2019.sav", entry["target"])
        self.assertEqual("LFS_2019.sav", entry["file"])
        self.assertEqual(before, entry["sha256"])
        self.assertEqual(REASON, entry["reason"])
        self.assertTrue(entry["recorded_on"].startswith(today()))
        self.assertEqual("Data/Original/LFS_2019.sav", entry["moved_from"])
        self.assertEqual("Data/Original/Archive/LFS_2019.sav",
                         entry["moved_to"])
        self.assertEqual("active", s.tools().waiver_status(entry))
        # The same change log as the other chat changes.
        self.assertEqual(
            [("create folder", "", f"{MASTER}/Data/Original/Archive"),
             ("waive and move", SAV, MOVED)],
            [(c["action"], c["from"], c["to"]) for c in s.changes()])
        waived = [e for e in s.data_log() if e.get("kind") == "waived"]
        self.assertEqual(1, len(waived))
        self.assertEqual(before, waived[0]["sha256"])
        self.assertEqual(f"Waived LFS_2019.sav and moved it to {MOVED}: "
                         f"{REASON}.", runlog.sentence(waived[0]))
        self.assertTrue(any(e.get("kind") == "folder_created"
                            for e in s.data_log()))

    # CHANGED (2026-10-27, check audit): the test was
    # test_readiness_stops_on_the_file_until_the_waiver_moves_it. The file
    # gave REVIEW and needs_human. It is a flag now (FLAG), and the verdict
    # is ready. The waiver still moves the file, and data-check again drops
    # the flag. The rest is as before.
    def test_the_file_is_a_flag_until_the_waiver_moves_it(self):
        s = self.make()
        self.assertEqual("OK", s.data_check())
        flagged = s.decide()
        self.assertEqual("ready", flagged.verdict)
        self.assertIn(FLAG, flagged.flags)
        self.assertEqual([], flagged.caveats)
        s.waive()
        # The last data-check run still holds the file, so its flag stays
        # until data-check runs again. The moved file is named already.
        waiting = s.decide()
        self.assertEqual("ready", waiting.verdict)
        self.assertIn(FLAG, waiting.flags)
        self.assertEqual([caveat()], waiting.caveats)
        # data-check again: the archive keeps the file out, and the report
        # names it with the reason.
        self.assertEqual("OK", s.data_check())
        self.assertNotIn(FLAG, s.decide().flags)
        self.assertIn(f"Waived: {caveat()}", s.screen)
        report = s.report()
        self.assertEqual([caveat()], report["waived_data_files"])
        markdown = (s.meta / "data_check.md").read_text()
        self.assertIn("## Waived data files", markdown)
        self.assertIn(f"- {caveat()}", markdown)
        result = s.decide()
        self.assertEqual("ready", result.verdict, result.reasons)
        self.assertEqual([caveat()], result.caveats)
        self.assertEqual(["Data/Original/Archive/LFS_2019.sav"],
                         result.waivers_used)
        self.assertIn(caveat(), result.waiver_line())
        assessment = s.assess()
        self.assertEqual("ready", assessment["verdict"])
        self.assertEqual([caveat()], assessment["caveats"])
        saved = json.loads((s.meta / "readiness_assessment.json").read_text())
        self.assertEqual([caveat()], saved["caveats"])
        closing = run_readiness.closing_lines([], [], s.survey, result)
        self.assertIn((f"  - {caveat()}", ""), closing)
        code, screen = s.prep()
        self.assertEqual(0, code, screen)
        self.assertNotIn("not run:", screen)
        self.assertIn(caveat(), screen)

    # CHANGED (2026-10-27, check audit): the test was
    # test_an_unwaived_unreadable_file_still_stops_readiness_and_prep. The
    # file stopped readiness and prep. It is a flag now, prep goes on, and
    # the file stays where it is.
    def test_an_unwaived_unreadable_file_is_a_flag_and_prep_goes_on(self):
        s = self.make()
        self.assertEqual("OK", s.data_check())
        self.assertNotIn("waived_data_files", s.report())
        self.assertNotIn("Waived:", s.screen)
        self.assertIn("Flags (1). They do not change the state.", s.screen)
        result = s.decide()
        self.assertEqual("ready", result.verdict)
        self.assertIn(FLAG, result.flags)
        self.assertEqual([], result.caveats)
        self.assertEqual("", result.waiver_line())
        code, screen = s.prep()
        self.assertEqual(0, code, screen)
        self.assertNotIn("not run:", screen)
        self.assertTrue(s.sav.is_file())

    def test_a_declined_waiver_moves_nothing_and_records_nothing(self):
        s = self.make()
        out = s.waive(answer="no")
        self.assertEqual("the person at the keyboard did not confirm; "
                         "nothing was waived and nothing moved.", out)
        self.assertTrue(s.sav.is_file())
        self.assertFalse(s.archive.exists())
        self.assertEqual([], s.store())
        self.assertEqual([], s.changes())
        # CHANGED (2026-10-27, check audit): REVIEW and needs_human. The
        # file is a flag now.
        self.assertEqual("OK", s.data_check())
        self.assertIn(FLAG, s.decide().flags)


class TestTheChecksDoNotSeeTheArchivedFile(Case):

    def test_data_check_and_prep_readers_skip_the_archived_file(self):
        s = self.make()
        s.data_check()
        [row] = s.report()["rows"]
        self.assertEqual(".dta, .sav", row["extensions"])
        walked = [p.name for p in label_sources.walk_unarchived(s.master)]
        self.assertIn("LFS_2019.sav", walked)
        s.waive()
        moved = s.archive / "LFS_2019.sav"
        self.assertTrue(survey_paths.is_archived(s.master, moved))
        # data-check counts the archive and reads no file in it.
        s.data_check()
        report = s.report()
        [row] = report["rows"]
        self.assertEqual(".dta", row["extensions"])
        self.assertEqual(0, report["counts"]["formats_not_read"])
        self.assertIn({"folder": "Data/Original/Archive", "files": 1},
                      report["folder_archives"])
        # harmonization-prep reads Data/Stata (survey_paths.find_stata_dir)
        # and the label sources of the master folder without the archives
        # (label_sources.walk_unarchived).
        self.assertEqual(s.stata, survey_paths.find_stata_dir(s.survey))
        self.assertEqual(["LFS_2019.dta"],
                         sorted(p.name for p in s.stata.iterdir()))
        walked = [p.name for p in label_sources.walk_unarchived(s.master)]
        self.assertNotIn("LFS_2019.sav", walked)
        self.assertIn("LFS_2019.dta", walked)

    def test_the_converter_does_not_offer_a_waived_source(self):
        s = self.make()
        s.sav.unlink()
        source = s.original / "income.csv"
        source.write_text("hhid,income\n1,10\n2,20\n", encoding="utf-8")
        plan = s.meta / "plan.json"

        def planned() -> list[str]:
            done = subprocess.run(
                [sys.executable,
                 str(CODES / "datacheck" / "ensure_stata_inputs.py"),
                 str(s.survey), "--dry-run", "--metadata-dir", str(s.meta),
                 "--plan-json", str(plan)],
                capture_output=True, text=True, env=ENV, timeout=300)
            assert done.returncode == 0, done.stderr[-2000:]
            return [Path(str(p)).name
                    for p in json.loads(plan.read_text())["to_convert"]]

        self.assertEqual(["income.csv"], planned())
        out = s.waive(f"{MASTER}/Data/Original/income.csv",
                      "a helper table the survey does not need")
        self.assertTrue(out.startswith("waived and moved:"), out)
        self.assertEqual([], planned())
        self.assertTrue((s.archive / "income.csv").is_file())


class TestAHeldFileIsNotWaived(Case):

    def test_a_held_file_waives_nothing_and_moves_nothing(self):
        s = self.make()
        with mock.patch("os.rename", side_effect=held), \
                mock.patch("os.unlink", side_effect=held):
            out = s.waive()
        self.assertEqual(
            "Nothing was waived: the system says another program is using "
            "LFS_2019.sav (for example OneDrive or an open program). Close "
            "it or wait for OneDrive to finish, then ask again.", out)
        self.assertTrue(s.sav.is_file())
        # No copy and no new folder: the folder made for the move is gone.
        self.assertFalse(s.archive.exists())
        self.assertEqual([], s.store())
        self.assertEqual([], s.changes())
        kinds = [e.get("kind") for e in s.data_log()]
        self.assertNotIn("waived", kinds)
        self.assertNotIn("folder_created", kinds)
        # The data log keeps the failed attempt, as for a held move.
        [failed] = [e for e in s.data_log() if e.get("kind") == "not_waived"]
        self.assertEqual("failed", failed["outcome"])
        self.assertEqual(REASON, failed["reason"])
        self.assertEqual("The waiver for LFS_2019.sav could not be recorded: "
                         "another program is using the file. The intended "
                         f"reason was: {REASON}.", runlog.sentence(failed))
        # CHANGED (2026-10-27, check audit): the file still stopped
        # readiness. It is still a flag now.
        self.assertEqual("OK", s.data_check())
        self.assertIn(FLAG, s.decide().flags)

    def test_a_held_file_leaves_an_existing_archive_as_it_was(self):
        s = self.make()
        s.archive.mkdir()
        (s.archive / "old.csv").write_text("a\n1\n", encoding="utf-8")
        with mock.patch("os.rename", side_effect=held):
            out = s.waive()
        self.assertTrue(out.startswith("Nothing was waived: "), out)
        self.assertEqual(["old.csv"],
                         sorted(p.name for p in s.archive.iterdir()))
        self.assertTrue(s.sav.is_file())
        self.assertEqual([], s.store())


# CHANGED (2026-10-27, check audit): the class was TestOnlyAFileInDataOriginal.
# A waiver on a file in Data/Stata gave "Nothing was waived" and asked
# nothing. The owner: "Override that! I'm already telling you what to do."
# The file now moves into Data/Stata/Archive, as a file in Data/Original
# moves into Data/Original/Archive. The other places keep one plain line,
# which now says first where waive works.
class TestOnlyAFileInDataOriginalOrDataStata(Case):

    def no_question(self, prompt: str) -> str:
        raise AssertionError("no question may be asked")

    # CHANGED (2026-10-27, check audit): the test was
    # test_a_file_in_data_stata_is_not_waived. It asserted the refusal, no
    # panel, no record and no move. The new behavior: one panel, one typed
    # yes, the move into Data/Stata/Archive and the record of the reason.
    def test_a_file_in_data_stata_moves_to_its_archive(self):
        s = self.make()
        source = s.stata / "LFS_2019.dta"
        before = sha(source)
        shown_from = f"{MASTER}/Data/Stata/LFS_2019.dta"
        shown_to = f"{MASTER}/Data/Stata/Archive/LFS_2019.dta"
        asked: list[str] = []
        out = s.waive(shown_from, "a second copy of the survey",
                      confirm=lambda prompt: asked.append(prompt) or "yes")
        self.assertEqual(["  Type yes to waive and move this file: "], asked)
        self.assertTrue(out.startswith(
            f"waived and moved: {shown_from} -> {shown_to}."), out)
        self.assertFalse(source.exists())
        self.assertEqual(before, sha(s.stata / "Archive" / "LFS_2019.dta"))
        panel = s.panels[0]
        self.assertIn(f"  to    : {shown_to}", panel)
        self.assertEqual(survey_tools.DATA_WAIVER_NOTE_OF.format(
            archive="Data/Stata/Archive"), panel[-1])
        [entry] = s.store()
        self.assertEqual("Data/Stata/Archive/LFS_2019.dta", entry["target"])
        self.assertEqual("Data/Stata/LFS_2019.dta", entry["moved_from"])
        self.assertEqual(before, entry["sha256"])
        self.assertEqual("a second copy of the survey", entry["reason"])
        self.assertEqual([("waive and move", shown_from, shown_to)],
                         [(c["action"], c["from"], c["to"])
                          for c in s.changes() if c["action"] != "create folder"])
        # The verdict names the moved file with the reason.
        self.assertIn(
            f"LFS_2019.dta: waived by you on {today()} and moved to "
            "Data/Stata/Archive: a second copy of the survey.",
            s.decide().caveats)

    def test_a_name_clash_in_the_stata_archive_takes_a_number(self):
        s = self.make()
        archive = s.stata / "Archive"
        archive.mkdir()
        (archive / "LFS_2019.dta").write_bytes(b"an older invented copy")
        out = s.waive(f"{MASTER}/Data/Stata/LFS_2019.dta", "a spare copy")
        self.assertTrue(out.startswith("waived and moved: "), out)
        self.assertEqual(b"an older invented copy",
                         (archive / "LFS_2019.dta").read_bytes())
        names = sorted(p.name for p in archive.iterdir())
        self.assertEqual(2, len(names), names)
        [entry] = s.store()
        self.assertNotEqual("Data/Stata/Archive/LFS_2019.dta", entry["target"])
        self.assertTrue(entry["target"].startswith("Data/Stata/Archive/"))
        self.assertTrue((s.master / entry["target"]).is_file())

    def test_a_no_moves_nothing_in_data_stata(self):
        s = self.make()
        out = s.waive(f"{MASTER}/Data/Stata/LFS_2019.dta", answer="no")
        self.assertIn("nothing was waived and nothing moved", out)
        self.assertTrue((s.stata / "LFS_2019.dta").is_file())
        self.assertFalse((s.stata / "Archive").exists())
        self.assertEqual([], s.store())

    def test_a_file_in_another_data_folder_is_not_waived(self):
        s = self.make()
        extra = s.master / "Data" / "Additional Data"
        extra.mkdir()
        (extra / "rates.csv").write_text("year,rate\n2019,5\n")
        out = s.waive(f"{MASTER}/Data/Additional Data/rates.csv",
                      confirm=self.no_question)
        self.assertEqual(survey_tools.WAIVER_DATA_ONLY.format(
            name="rates.csv", where="Data/Additional Data"), out)
        self.assertTrue(out.startswith("The waive tool works on a data file "
                                       "in Data/Original or Data/Stata"), out)
        self.assertEqual([], s.panels)
        self.assertTrue((extra / "rates.csv").is_file())
        self.assertEqual([], s.store())
        self.assertEqual([], s.changes())

    # CHANGED (2026-10-27, check audit): the answer was "Nothing was waived:
    # old.sav is already in an archive, and no check reads a file there. A
    # waiver applies to a data file in Data/Original only." The last
    # sentence named Data/Original only. Nothing else changed.
    def test_a_file_already_in_an_archive_is_not_waived(self):
        s = self.make()
        s.archive.mkdir()
        old = s.archive / "old.sav"
        old.write_bytes(b"invented")
        out = s.waive(f"{MASTER}/Data/Original/Archive/old.sav",
                      confirm=self.no_question)
        self.assertEqual("old.sav is already in an archive, and no check "
                         "reads a file there, so nothing was waived and "
                         "nothing moved. The waive tool works on a data file "
                         "in Data/Original or Data/Stata of the master "
                         "folder.", out)
        self.assertTrue(old.is_file())
        self.assertEqual([], s.store())

    # CHANGED (2026-10-27, check audit): the answer started with "Nothing
    # was waived" and named Data/Original only. It now says first where the
    # waive tool works and then where the file is. Nothing is asked, waived
    # or moved, as before.
    def test_a_data_file_in_the_harmonized_folder_is_not_waived(self):
        s = self.make()
        # The GLD name of a harmonized folder: <master>_V01_A_GLD.
        for folder in ("Original", "Harmonized"):
            with self.subTest(folder=folder):
                other = s.survey / f"{MASTER}_V01_A_GLD" / "Data" / folder
                other.mkdir(parents=True)
                (other / "x.sav").write_bytes(b"invented")
                out = s.waive(f"{MASTER}_V01_A_GLD/Data/{folder}/x.sav",
                              confirm=self.no_question)
                self.assertEqual(
                    "The waive tool works on a data file in Data/Original or "
                    "Data/Stata of the master folder, and on a document in "
                    f"Doc. x.sav is in Data/{folder} of the harmonized "
                    "folder, so nothing was waived and nothing moved. To set "
                    "x.sav aside, move it with move_file.", out)
                self.assertFalse(out.startswith("Nothing was waived"))
                self.assertTrue((other / "x.sav").is_file())
                self.assertEqual([], s.store())

    def test_a_document_keeps_its_waiver_and_does_not_move(self):
        s = self.make()
        notes = s.master / "Doc" / "notes.pdf"
        notes.write_bytes(b"%PDF-1.4 invented")
        out = s.waive(f"{MASTER}/Doc/notes.pdf", "looked")
        self.assertIn("waiver recorded", out)
        self.assertTrue(notes.is_file())
        [entry] = s.store()
        self.assertEqual("Doc/notes.pdf", entry["target"])
        self.assertNotIn("moved_to", entry)
        self.assertFalse(any("data-check" in line or "Archive" in line
                             for line in s.panels[0]))


class TestTheMoveRules(Case):

    def test_a_file_in_a_subfolder_moves_to_the_archive_of_data_original(self):
        s = self.make()
        sub = s.original / "2019"
        sub.mkdir()
        s.sav.rename(sub / "LFS_2019.sav")
        out = s.waive(f"{MASTER}/Data/Original/2019/LFS_2019.sav")
        self.assertTrue(out.startswith(
            f"waived and moved: {MASTER}/Data/Original/2019/LFS_2019.sav -> "
            f"{MOVED}."), out)
        self.assertFalse((sub / "LFS_2019.sav").exists())
        self.assertTrue((s.archive / "LFS_2019.sav").is_file())
        self.assertEqual("Data/Original/2019/LFS_2019.sav",
                         s.store()[0]["moved_from"])
        self.assertEqual([caveat()], s.decide().caveats)

    def test_a_name_clash_takes_the_numbered_name_and_names_a_copy(self):
        s = self.make()
        s.archive.mkdir()
        (s.archive / "LFS_2019.sav").write_bytes(s.sav.read_bytes())
        out = s.waive()
        self.assertTrue(out.endswith("Run rerun_check, then "
                                     "assess_readiness."), out)
        self.assertIn(f"{MASTER}/Data/Original/Archive/LFS_2019_1.sav", out)
        panel = s.panels[0]
        self.assertIn(survey_tools.IDENTICAL_COPY.format(
            name="LFS_2019.sav", archive=f"{MASTER}/Data/Original/Archive"),
            panel)
        self.assertIn(f"LFS_2019.sav already exists in {MASTER}/Data/Original/"
                      "Archive. Nothing is overwritten: the file takes the "
                      "name LFS_2019_1.sav.", panel)
        self.assertEqual(["LFS_2019.sav", "LFS_2019_1.sav"],
                         sorted(p.name for p in s.archive.iterdir()))
        self.assertEqual([caveat(renamed="LFS_2019_1.sav")],
                         s.decide().caveats)

    def test_an_archive_in_other_capitals_is_used(self):
        s = self.make()
        lower = s.original / "archive"
        lower.mkdir()
        out = s.waive()
        self.assertIn(f"{MASTER}/Data/Original/archive/LFS_2019.sav", out)
        self.assertTrue((lower / "LFS_2019.sav").is_file())
        self.assertEqual(["archive"],
                         [p.name for p in s.original.iterdir()])

    def test_a_waiver_recorded_while_the_prompt_waits_survives(self):
        s = self.make()
        path = s.meta / survey_tools.WAIVERS_FILENAME

        def other_writer_then_yes(prompt: str) -> str:
            path.write_text(json.dumps({"waivers": [{
                "target": "Doc/other.pdf", "sha256": "0" * 64,
                "reason": "recorded by the screen meanwhile",
                "recorded_via": "doc-check screen",
                "recorded_on": "2026-10-15 00:00 UTC"}]}))
            return "yes"

        s.waive(confirm=other_writer_then_yes)
        self.assertEqual(["Doc/other.pdf", "Data/Original/Archive/LFS_2019.sav"],
                         [e["target"] for e in s.store()])

    def test_a_corrupt_store_refuses_before_any_move(self):
        s = self.make()
        path = s.meta / survey_tools.WAIVERS_FILENAME
        path.write_text('{"waivers": [')
        out = s.waive(confirm=lambda _: "yes")
        self.assertIn("refusing to write", out)
        self.assertTrue(s.sav.is_file())
        self.assertEqual('{"waivers": [', path.read_text())

    def test_a_normal_move_still_works(self):
        s = self.make()
        s.archive.mkdir()
        with mock.patch.object(survey_tools.ui, "confirm_panel"):
            out = s.tools().move_file(SAV, f"{MASTER}/Data/Original/Archive",
                                      confirm=lambda _: "yes")
        self.assertEqual(f"moved: {SAV} -> {MOVED}. Recorded in "
                         "chat_changes.json.", out)
        self.assertTrue((s.archive / "LFS_2019.sav").is_file())
        self.assertEqual([], s.store())
        # A move with no waiver gives no caveat.
        self.assertEqual("OK", s.data_check())
        self.assertNotIn("waived_data_files", s.report())
        self.assertEqual([], s.decide().caveats)


class TestAfterTheWaiver(Case):

    def test_a_revoked_data_waiver_leaves_the_file_in_the_archive(self):
        s = self.make()
        s.waive()
        with mock.patch.object(survey_tools.ui, "confirm_panel",
                               side_effect=lambda action, lines:
                               s.panels.append(list(lines))):
            out = s.tools().revoke_waiver("LFS_2019.sav",
                                          confirm=lambda _: "yes")
        stays = ("Data/Original/Archive/LFS_2019.sav stays in "
                 "Data/Original/Archive, which no check reads. Ask to move it "
                 "back with move_file if the survey needs it.")
        self.assertIn(stays, out)
        self.assertNotIn("returns on the next run", out)
        self.assertIn(stays, s.panels[-1])
        self.assertEqual([], s.store())
        self.assertTrue((s.archive / "LFS_2019.sav").is_file())
        self.assertEqual([], s.decide().caveats)
        [revoked] = [e for e in s.data_log()
                     if e.get("kind") == "waiver_revoked"]
        self.assertTrue(runlog.sentence(revoked).endswith(
            "The file stays in Data/Original/Archive."))

    def test_a_moved_file_that_left_the_archive_is_no_caveat(self):
        s = self.make()
        s.waive()
        (s.archive / "LFS_2019.sav").rename(s.sav)
        result = s.decide()
        self.assertEqual([], result.caveats)
        self.assertIn({"target": "Data/Original/Archive/LFS_2019.sav",
                       "why": readiness_rule.WHY_DATA_GONE},
                      result.waivers_not_counted)
        # CHANGED (2026-10-27, check audit): REVIEW. The file back in
        # Data/Original is a flag now.
        self.assertEqual("OK", s.data_check())
        self.assertTrue(s.report()["flags"])
        self.assertNotIn("waived_data_files", s.report())

    def test_a_chat_rooted_at_the_master_folder_records_the_same_target(self):
        s = self.make()
        tools = SurveyTools(s.master, metadata_dir=s.meta)
        with mock.patch.object(survey_tools.ui, "confirm_panel"):
            out = tools.waive("Data/Original/LFS_2019.sav", REASON,
                              confirm=lambda _: "yes")
        self.assertTrue(out.startswith(
            "waived and moved: Data/Original/LFS_2019.sav -> "
            "Data/Original/Archive/LFS_2019.sav."), out)
        self.assertEqual("Data/Original/Archive/LFS_2019.sav",
                         s.store()[0]["target"])
        self.assertEqual([caveat()], s.decide().caveats)

    def test_control_characters_never_reach_the_panel_or_the_record(self):
        s = self.make()
        evil = "benign\x1b[1A\x1b[2K\x1b[Gforged line"
        s.waive(reason=evil)
        self.assertNotIn("\x1b", s.store()[0]["reason"])
        self.assertFalse(any("\x1b" in line for line in s.panels[0]))
        self.assertNotIn("\x1b", s.decide().caveats[0])

    def test_an_old_data_waiver_can_still_be_revoked(self):
        # A store from before 2026-10-15 can hold a waiver on a file in
        # Data/Stata. The revoke removes it as before.
        s = self.make()
        dta = s.stata / "LFS_2019.dta"
        (s.meta / survey_tools.WAIVERS_FILENAME).write_text(json.dumps(
            {"waivers": [{"target": "Data/Stata/LFS_2019.dta",
                          "sha256": sha(dta), "reason": "old record",
                          "recorded_via": "readiness chat",
                          "recorded_on": "2026-10-01 00:00 UTC"}]}))
        with mock.patch.object(survey_tools.ui, "confirm_panel"):
            out = s.tools().revoke_waiver("Data/Stata/LFS_2019.dta",
                                          confirm=lambda _: "yes")
        self.assertIn("is revoked", out)
        self.assertIn("returns on the next run", out)
        self.assertEqual([], s.store())
        self.assertTrue(dta.is_file())

    def test_an_old_data_waiver_that_moved_nothing_changes_nothing(self):
        s = self.make()
        (s.meta / survey_tools.WAIVERS_FILENAME).write_text(json.dumps(
            {"waivers": [{"target": "Data/Original/LFS_2019.sav",
                          "sha256": sha(s.sav), "reason": "old record",
                          "recorded_via": "readiness chat",
                          "recorded_on": "2026-10-01 00:00 UTC"}]}))
        # CHANGED (2026-10-27, check audit): REVIEW and needs_human. The
        # file is a flag now. The old waiver still changes nothing.
        self.assertEqual("OK", s.data_check())
        result = s.decide()
        self.assertEqual("ready", result.verdict)
        self.assertIn(FLAG, result.flags)
        self.assertEqual([], result.caveats)
        self.assertIn({"target": "Data/Original/LFS_2019.sav",
                       "why": readiness_rule.WHY_DATA},
                      result.waivers_not_counted)


if __name__ == "__main__":
    unittest.main()
