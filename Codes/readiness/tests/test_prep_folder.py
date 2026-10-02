"""One folder for prep: every prep output goes to Work/harmonization-prep.

The owner, from the Windows laptop: "why is data being merged on X:
directory? Wth is that? it should just be in harmonization-prep in Work".

Five groups hold the rule, each in both directions:

- THE FOLDER. A prep run on the THA fixture writes every output under
  Work/harmonization-prep and nothing new under Work/harmonization-
  readiness. The readiness gate still reads the readiness logs there: a
  clean pair lets the run start, and a REVIEW state stops it before it
  writes anything.
- THE READERS. The prep chat, wba, the remote collector and the survey
  board find the outputs in the new folder.
- THE OLD PLACE. A survey whose prep outputs are only in
  Work/harmonization-readiness/metadata gets one plain sentence that asks
  for a new prep run, and the old files stay as they are. A survey with
  outputs in the new folder gets no such sentence.
- THE ALIAS. With a simulated drive alias (a symlink with a name no real
  folder has), no screen line, no panel before a typed yes, no chat
  answer and no file names the alias. The alias still serves the run's
  own reads and writes.
- THE PREP LOG. The prep agent writes its keep rules, Stata runs and
  label do-file writes into prep_log.jsonl in the prep folder, and
  read_run_log("prep") reads them back, through the prep chat and wba,
  with the alias live. The data log keeps only the readiness entries, and
  a survey with no prep log gets the plain answer.

No model and no network: fake adapters and the fake Stata of
stata_fakes, started by the real guard.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
REPO = CODES.parent
for _folder in (HERE, CODES / "readiness", CODES / "assembly",
                CODES / "assembly" / "tests", CODES / "remote",
                CODES / "varprofile", REPO / "wba"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import prep_run  # noqa: E402
import link_fixtures as lf  # noqa: E402
import prep_tools  # noqa: E402
import readiness_chat as rc  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import runlog  # noqa: E402
import short_paths  # noqa: E402
import survey_board  # noqa: E402
import survey_tools  # noqa: E402
import watch_and_run as watcher  # noqa: E402
import wba  # noqa: E402

PREP_OUTPUTS = ("dataset-classification.json", "dataset-classification.md",
                "classification_answers.json", "assembly-plan.json",
                "assembly-plan.md", "assembly.do", "label-summary.md")


class Keyboard:
    """A person who types the same answer every time."""

    def __init__(self, answer: str = "yes"):
        self.answer = answer
        self.prompts: list[str] = []

    def __call__(self, prompt: str = "") -> str:
        self.prompts.append(str(prompt))
        return self.answer


# ---------------------------------------------------------------------------
# the folder
# ---------------------------------------------------------------------------


class TestEveryOutputGoesToThePrepFolder(unittest.TestCase):
    """One prep run on the THA fixture, with the fake Stata."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name).resolve()
        cls.survey = prep_run.build_survey(cls.root / "surveys")
        cls.work = prep_run.work_folder(cls.survey)
        cls.prep_dir = prep_run.prep_folder(cls.survey)
        cls.readiness_before = prep_run.snapshot(
            prep_run.readiness_folder(cls.survey))
        cls.work_before = set(prep_run.snapshot(cls.work))
        exe = prep_run.fake_stata(cls.root / "fake")
        cls.outcome = prep_run.run_prep(cls.survey, exe=exe)
        cls.work_after = set(prep_run.snapshot(cls.work))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_run_finished_and_stata_saved(self):
        self.assertEqual(0, self.outcome["code"], self.outcome["screen"][-2000:])
        self.assertTrue((self.prep_dir / "assembly" / "assembled.dta")
                        .is_file())

    def test_every_new_file_is_under_work_harmonization_prep(self):
        new = self.work_after - self.work_before
        self.assertTrue(new)
        outside = sorted(name for name in new
                         if not name.startswith(prep_run.PREP + "/"))
        self.assertEqual([], outside)

    def test_nothing_new_and_nothing_changed_in_harmonization_readiness(self):
        self.assertEqual(self.readiness_before, prep_run.snapshot(
            prep_run.readiness_folder(self.survey)))

    def test_each_kind_of_output_is_in_the_prep_folder(self):
        for name in PREP_OUTPUTS:
            self.assertTrue((self.prep_dir / name).is_file(), name)
        self.assertTrue(list((self.prep_dir / "variable_completeness")
                             .rglob("variable_completeness.json")))
        logs = list((self.prep_dir / "stata_scratch").glob("guarded_*.log"))
        self.assertEqual(2, len(logs), "a check run and a final run")
        plan = json.loads((self.prep_dir / "assembly-plan.json").read_text())
        self.assertTrue(plan["keys"], "the key records are in the plan")
        self.assertEqual(str(self.prep_dir / "assembly.do"), plan["do_file"])
        self.assertEqual(str(self.prep_dir / "assembly"), plan["save_dir"])

    def test_the_screen_names_the_prep_folder(self):
        screen = self.outcome["screen"]
        self.assertIn(f"reports: {self.prep_dir}", screen)
        self.assertIn(f"Reports are under {self.prep_dir}", screen)
        panel = self.outcome["panels"][0]
        self.assertIn(f"  do-file: {self.prep_dir / 'assembly.do'}", panel)

    def test_the_prep_folder_is_the_one_find_work_folder_finds(self):
        from run_readiness import find_work_folder

        self.assertEqual(find_work_folder(self.survey) / prep.PREP_DIRNAME,
                         self.prep_dir)


class TestTheFolderNamesAreOneName(unittest.TestCase):
    """Six modules spell the prep folder's name. They must agree, or one
    of them writes or reads a folder the others do not."""

    def test_every_module_names_the_same_prep_folder(self):
        import label_dofile  # noqa: PLC0415
        import prep_paths  # noqa: PLC0415
        import stata_exec  # noqa: PLC0415
        import stata_run  # noqa: PLC0415

        name = prep_paths.PREP_DIRNAME
        self.assertEqual("harmonization-prep", name)
        self.assertEqual(name, prep.PREP_DIRNAME)
        self.assertEqual(name, stata_run.SAVE_FOLDERS[0])
        self.assertEqual(name, stata_exec.SCRATCH_PARENT)
        self.assertEqual(name, survey_board.PREP_DIRNAME)
        self.assertEqual(name, label_dofile.DOFILE_FOLDERS[0])
        self.assertEqual(prep_paths.PREP_MARKERS, survey_board.PREP_MARKERS)
        self.assertEqual(prep_paths.ASSEMBLY_FOLDER, stata_run.SAVE_FOLDERS[1])

    def test_the_readiness_folder_keeps_its_name(self):
        import prep_paths  # noqa: PLC0415

        self.assertEqual(prep.OUT_DIRNAME, prep_paths.READINESS_DIRNAME)
        self.assertEqual(prep.OUT_DIRNAME, survey_board.OUT_DIRNAME)
        self.assertNotEqual(prep.OUT_DIRNAME, prep_paths.PREP_DIRNAME)


class TestTheGateStillReadsTheReadinessLogs(unittest.TestCase):
    """The gate reads Work/harmonization-readiness/metadata, both ways."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_a_clean_pair_lets_the_run_start_without_force(self):
        survey = prep_run.build_survey(self.root)
        run = prep_run.run_prep(survey, exe="", answers=())
        self.assertEqual(0, run["code"])
        self.assertNotIn("not run:", run["screen"])
        self.assertTrue((prep_run.prep_folder(survey)
                         / "dataset-classification.json").is_file())

    # CHANGED (2026-10-02, the courtesy check): the REVIEW is now real, a
    # second copy of the master dataset in Data/Stata, and the snapshot
    # leaves out the readiness folder. Before, the REVIEW was a log entry
    # only, and the whole Work folder had to stay the same. The owner:
    # "whne harmonization-prep runs, it should do a courtesy data and doc
    # check, only if BLOCKED/Review". So prep runs data-check again on a
    # REVIEW record, data-check writes its fresh record in the readiness
    # folder, and a REVIEW record with no cause on the disk clears
    # (test_fresh_checks.TestThePrepGate). The stop and "no prep output"
    # are still asserted: the prep folder gets no file.
    def test_a_review_state_stops_the_run_and_writes_no_prep_output(self):
        survey = prep_run.build_survey(self.root, data_state="REVIEW")
        stata = lf.tha_stata_dir(survey)
        (stata / "second copy.dta").write_bytes(
            (stata / lf.THA_MASTER_FILE).read_bytes())
        readiness = prep_run.readiness_folder(survey).name

        def outside_readiness() -> dict[str, str]:
            return {path: digest for path, digest in prep_run.snapshot(
                prep_run.work_folder(survey)).items()
                if not path.startswith(readiness)}

        before = outside_readiness()
        run = prep_run.run_prep(survey, exe="", answers=())
        self.assertEqual(1, run["code"])
        self.assertIn("Courtesy check", run["screen"])
        self.assertIn("data-check's last recorded run was REVIEW", run["screen"])
        self.assertEqual(before, outside_readiness())
        self.assertEqual({}, prep_run.snapshot(prep_run.prep_folder(survey)))


# ---------------------------------------------------------------------------
# the readers
# ---------------------------------------------------------------------------


class TestTheReadersFindTheNewFolder(unittest.TestCase):
    """The prep chat, wba, the remote collector and the board."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name).resolve()
        cls.survey = prep_run.build_survey(cls.root / "surveys")
        cls.prep_dir = prep_run.prep_folder(cls.survey)
        cls.metadata = prep_run.readiness_folder(cls.survey) / "metadata"
        cls.exe = prep_run.fake_stata(cls.root / "fake")
        cls.outcome = prep_run.run_prep(cls.survey, exe=cls.exe)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def plant_decoys(self) -> None:
        """Old-place copies that name a dataset the survey does not hold.
        A reader that reads the old place reads these."""
        decoys = {
            "assembly-plan.json": json.dumps({"survey": "DECOY",
                                              "master": "DECOY.dta",
                                              "steps": []}),
            "dataset-classification.json": json.dumps(
                {"survey": "DECOY", "status": "classified",
                 "master": "DECOY.dta", "rows": []}),
            "label-summary.md": "# DECOY summary\n",
            "variable_completeness.json": json.dumps(
                {"counts": {"unresolved": 999}}),
        }
        for name, text in decoys.items():
            path = self.metadata / name
            path.write_text(text)
            self.addCleanup(path.unlink)

    def test_the_prep_chat_reads_the_plan_and_the_label_summary(self):
        self.plant_decoys()
        _, dispatch = rc.build_tools(self.metadata, None,
                                     survey_root=self.survey, stage="prep")
        plan = dispatch("read_assembly_plan", {})
        self.assertIn('"master": "lfs461.dta"', plan)
        self.assertNotIn("DECOY", plan)
        classification = dispatch("read_classification", {})
        self.assertIn(lf.THA_CROSSWALK, classification)
        self.assertNotIn("DECOY", classification)
        summary = dispatch("read_report", {"name": "label-summary.md"})
        self.assertIn("# Label summary", summary)
        self.assertNotIn("DECOY", summary)

    def test_the_prep_chat_writes_its_log_in_the_prep_folder(self):
        chat = prep_tools.PrepTools(self.survey, prep_dir=self.prep_dir)
        before = prep_run.snapshot(self.metadata)
        with contextlib.redirect_stdout(io.StringIO()):
            answer = chat.write_assembly_do(confirm=Keyboard("yes"))
        self.assertIn(f"written: {self.prep_dir / 'assembly.do'}", answer)
        log = (self.prep_dir / "prep_log.jsonl").read_text()
        self.assertIn("assembly_do_written", log)
        self.assertEqual(before, prep_run.snapshot(self.metadata))

    def test_the_prep_command_hands_the_chat_the_prep_folder(self):
        command = prep.build_chat_command(
            self.metadata, self.metadata.parent / "docreview", self.survey,
            prep_dir=self.prep_dir)
        self.assertEqual(str(self.prep_dir),
                         command[command.index("--prep") + 1])
        self.assertEqual(str(self.metadata),
                         command[command.index("--data") + 1])

    def test_wba_finds_the_prep_folder(self):
        tools = wba.WorkspaceTools(self.survey)
        self.assertEqual(self.prep_dir, tools.prep_dir)
        dispatch = wba.build_dispatch(tools)
        self.assertIn('"master": "lfs461.dta"',
                      dispatch("read_assembly_plan", {}))

    def test_the_remote_collector_returns_the_prep_results(self):
        out = self.root / "result"
        watcher._copy_artifacts_from(self.survey, out)
        copied = out / "artifacts" / "Work" / prep_run.PREP
        for name in ("assembly-plan.md", "dataset-classification.md",
                     "assembly.do"):
            self.assertEqual((self.prep_dir / name).read_text(),
                             (copied / name).read_text(), name)
        # The collector points the summary's links at the copied reports,
        # so the copy is compared by its head.
        self.assertIn("# Label summary",
                      (copied / "label-summary.md").read_text())
        names = {path.name for path in (out / "artifacts").rglob("*")}
        # The other direction: the dataset, the kept answers and the Stata
        # logs stay on the laptop.
        for name in ("assembled.dta", "classification_answers.json"):
            self.assertNotIn(name, names)
        self.assertFalse(any(name.startswith("guarded_") for name in names))

    def test_the_board_reads_the_label_counts_in_the_prep_folder(self):
        self.plant_decoys()
        reports = sorted((self.prep_dir / "variable_completeness")
                         .rglob("variable_completeness.json"))
        self.assertEqual(2, len(reports))
        total = sum(json.loads(path.read_text())["counts"]["unresolved"]
                    for path in reports)
        row = survey_board.read_survey(self.survey)
        self.assertEqual(f"{total} unresolved across 2 datasets",
                         row["unresolved"])
        self.assertEqual("OK", row["data"])
        self.assertNotIn("old place", row["note"])


# ---------------------------------------------------------------------------
# the old place
# ---------------------------------------------------------------------------


def old_place_survey(root: Path) -> tuple[Path, Path, dict]:
    """A survey whose prep outputs sit only in the readiness metadata.

    Returns the survey, the old folder and the checksums of its files.
    """
    survey = prep_run.build_survey(root)
    old = prep_run.readiness_folder(survey) / "metadata"
    (old / "assembly-plan.json").write_text(json.dumps(
        {"survey": lf.THA_SURVEY, "status": "planned",
         "master": lf.THA_MASTER_FILE, "steps": []}))
    (old / "dataset-classification.json").write_text("{}")
    (old / "label-summary.md").write_text("# Label summary\n")
    target = old / "variable_completeness" / "lfs461"
    target.mkdir(parents=True)
    (target / "document_label_proposals.json").write_text(json.dumps({
        "dataset": "Data/Stata/lfs461.dta", "proposals_sure": [
            {"variable": "age", "proposed_variable_label": "Age"}]}))
    return survey, old, prep_run.snapshot(old)


class TestTheOldPlace(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.survey, self.old, self.old_files = old_place_survey(self.root)
        self.prep_dir = prep_run.prep_folder(self.survey)

    def sentence_in(self, text: str) -> None:
        flat = " ".join(text.split())
        self.assertIn(f"The prep outputs of this survey are in the old place, "
                      f"{self.old}.", flat)
        self.assertIn(f"Prep now keeps its outputs in {self.prep_dir}.", flat)
        self.assertIn("Run harmonization-prep on this survey again", flat)

    def chat_only(self, backend=None) -> tuple[int, str]:
        screen = io.StringIO()
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value=backend), \
                mock.patch.object(prep.subprocess, "run",
                                  return_value=mock.Mock(returncode=0)), \
                contextlib.redirect_stdout(screen):
            code = prep.main([str(self.survey), "--chat-only",
                              "--no-install", "--no-short-paths"])
        return code, screen.getvalue()

    def test_chat_only_says_so_plainly(self):
        _, screen = self.chat_only()
        self.sentence_in(screen)

    def test_chat_only_still_opens_the_agent_after_the_sentence(self):
        code, screen = self.chat_only(backend="company")
        self.assertEqual(0, code)
        self.sentence_in(screen)
        self.assertLess(screen.index("old place"),
                        screen.index("OPEN the harmonization-prep agent"))

    def test_the_prep_tools_say_so(self):
        chat = prep_tools.PrepTools(self.survey, prep_dir=self.prep_dir)
        self.sentence_in(chat.read_assembly_plan())
        self.sentence_in(chat.read_classification())

    def test_the_label_tool_says_so(self):
        tools = survey_tools.SurveyTools(self.survey)
        self.sentence_in(tools.apply_label_proposals())

    def test_wba_says_so(self):
        dispatch = wba.build_dispatch(wba.WorkspaceTools(self.survey))
        self.sentence_in(dispatch("read_assembly_plan", {}))

    def test_the_board_says_so(self):
        row = survey_board.read_survey(self.survey)
        self.assertIn("prep outputs only in the old place", row["note"])

    def test_nothing_moves_or_deletes_the_old_files(self):
        self.chat_only(backend="company")
        prep_tools.PrepTools(self.survey,
                             prep_dir=self.prep_dir).read_assembly_plan()
        survey_tools.SurveyTools(self.survey).apply_label_proposals()
        self.assertEqual(self.old_files, prep_run.snapshot(self.old))

    def test_no_sentence_when_the_new_folder_has_outputs(self):
        """The other direction: once prep ran again, the old place is
        history and nobody is told to run prep."""
        self.prep_dir.mkdir(parents=True)
        (self.prep_dir / "assembly-plan.json").write_text(json.dumps(
            {"survey": lf.THA_SURVEY, "status": "planned", "steps": []}))
        chat = prep_tools.PrepTools(self.survey, prep_dir=self.prep_dir)
        self.assertNotIn("old place", chat.read_assembly_plan())
        _, screen = self.chat_only()
        self.assertNotIn("old place", screen)
        self.assertNotIn("old place", survey_board.read_survey(
            self.survey)["note"])


# ---------------------------------------------------------------------------
# the alias
# ---------------------------------------------------------------------------


def files_naming(folder: Path, text: str) -> list[str]:
    """Every file under ``folder`` whose bytes hold ``text``."""
    found = []
    needle = text.encode()
    for path in sorted(Path(folder).rglob("*")):
        if path.is_file() and not path.is_symlink() \
                and needle in path.read_bytes():
            found.append(str(path))
    return found


class TestTheAliasIsNeverShownOrWritten(unittest.TestCase):
    """A prep run and a prep chat with the simulated drive alias."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name).resolve()
        cls.survey = prep_run.build_survey(cls.root / "surveys")
        cls.prep_dir = prep_run.prep_folder(cls.survey)
        cls.exe = prep_run.fake_stata(cls.root / "fake")
        with prep_run.symlink_alias(cls.root) as (mapping, alias):
            cls.alias = alias
            cls.outcome = prep_run.run_prep(cls.survey, exe=cls.exe,
                                        alias_mapping=mapping)
            # The chat after the run reads and writes through the alias,
            # as the prep command hands it over with --prep.
            alias.symlink_to(cls.prep_dir, target_is_directory=True)
            try:
                cls.chat_screen, cls.chat_answers = cls.chat_through(alias)
            finally:
                alias.unlink()

    @classmethod
    def chat_through(cls, alias: Path):
        metadata = prep_run.readiness_folder(cls.survey) / "metadata"
        _, dispatch = rc.build_tools(metadata, None, survey_root=cls.survey,
                                     stage="prep", prep_dir=alias)
        answers = []
        screen = io.StringIO()
        with mock.patch.object(prep_tools.ui, "ask", Keyboard("yes")), \
                mock.patch.object(survey_tools.ui, "ask", Keyboard("yes")), \
                mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                                  return_value=cls.exe), \
                contextlib.redirect_stdout(screen):
            for name, args in (("read_assembly_plan", {}),
                               ("read_classification", {}),
                               ("read_report", {"name": "label-summary.md"}),
                               ("write_assembly_do", {}),
                               ("set_merge_keep", {"step": 1, "keep": "1 3"}),
                               ("run_assembly_do", {})):
                answers.append(dispatch(name, args))
        return screen.getvalue(), answers

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_run_used_the_alias_and_finished(self):
        self.assertEqual(0, self.outcome["code"], self.outcome["screen"][-2000:])
        self.assertTrue((self.prep_dir / "assembly-plan.json").is_file())
        self.assertFalse(self.alias.exists(), "the alias is released")

    def test_the_long_path_sentence_names_the_prep_folder_once(self):
        sentence = ("Windows long-path protection is on. Files stay in "
                    f"{self.prep_dir}.")
        self.assertEqual(1, self.outcome["screen"].count(sentence))

    def test_no_screen_line_of_the_run_names_the_alias(self):
        self.assertNotIn(prep_run.ALIAS_NAME, self.outcome["screen"])
        self.assertNotIn(prep_run.ALIAS_NAME, self.outcome["errors"])

    def test_no_panel_before_a_typed_yes_names_the_alias(self):
        self.assertEqual(2, len(self.outcome["panels"]))
        for panel in self.outcome["panels"]:
            self.assertNotIn(prep_run.ALIAS_NAME, "\n".join(panel))
            self.assertIn(f"  do-file: {self.prep_dir / 'assembly.do'}",
                          panel)

    def test_no_chat_answer_or_chat_panel_names_the_alias(self):
        self.assertIn("Stata ran assembly.do to the end",
                      "\n".join(self.chat_answers))
        for answer in self.chat_answers:
            self.assertNotIn(prep_run.ALIAS_NAME, answer)
        self.assertIn(f"written: {self.prep_dir / 'assembly.do'}",
                      self.chat_answers[3])
        self.assertIn("WRITE assembly.do for", self.chat_screen)
        self.assertIn(f"  to  : {self.prep_dir / 'assembly.do'}",
                      self.chat_screen)
        self.assertNotIn(prep_run.ALIAS_NAME, self.chat_screen)

    def test_no_file_prep_writes_names_the_alias(self):
        self.assertEqual([], files_naming(prep_run.work_folder(self.survey),
                                          prep_run.ALIAS_NAME))
        do_text = (self.prep_dir / "assembly.do").read_text()
        self.assertIn('local path_prep "`server\'/`country\'/`level_1\'/'
                      '`level_2_harm\'/Work/harmonization-prep"', do_text)

    def test_the_chat_process_shows_the_durable_folder(self):
        """readiness_chat's own main: the prep run hands over the alias
        with --prep, and every line the chat prints names the durable
        folder."""
        alias = self.alias
        alias.symlink_to(self.prep_dir, target_is_directory=True)
        self.addCleanup(alias.unlink)

        class Runner:
            model = "fake-model"

            def run_turn(self, text):
                return f"The plan is at {alias / 'assembly-plan.json'}."

        typed = iter(["where is the plan?"])

        def ask(prompt):
            try:
                return next(typed)
            except StopIteration:
                raise EOFError from None

        screen = io.StringIO()
        argv = ["readiness_chat.py", "--survey", str(self.survey),
                "--prep", str(alias), "--stage", "prep"]
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(rc.wb_auth, "team_name",
                                  return_value="team"), \
                mock.patch.object(rc, "build_runner",
                                  return_value=Runner()), \
                mock.patch.object(rc.ui, "ask", side_effect=ask), \
                contextlib.redirect_stdout(screen):
            rc.main()
        self.assertIn(str(self.prep_dir / "assembly-plan.json"),
                      " ".join(screen.getvalue().split()))
        self.assertNotIn(prep_run.ALIAS_NAME, screen.getvalue())


# ---------------------------------------------------------------------------
# the prep log
# ---------------------------------------------------------------------------

# A label the test proposes for the crosswalk's subnatid2. It is made up.
MADE_UP_LABEL = "Province code (made up for the test)"


class TestTheAgentReadsThePrepLog(unittest.TestCase):
    """read_run_log reads the prep log in Work/harmonization-prep.

    The prep agent records its keep rules, its Stata runs and its label
    do-file writes in prep_log.jsonl in the prep folder. The agent must
    read them back with read_run_log("prep"), through the prep chat and
    through wba, while the drive alias is live, and no answer names the
    alias. The data log still holds only the readiness entries.
    """

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name).resolve()
        cls.survey = prep_run.build_survey(cls.root / "surveys")
        cls.prep_dir = prep_run.prep_folder(cls.survey)
        cls.metadata = prep_run.readiness_folder(cls.survey) / "metadata"
        cls.exe = prep_run.fake_stata(cls.root / "fake")
        cls.outcome = prep_run.run_prep(cls.survey, exe=cls.exe)
        # One model proposal for a crosswalk variable the label check
        # found with no label, so apply_label_proposals has a number 1.
        (cls.prep_dir / "document_label_proposals.json").write_text(
            json.dumps({
                "dataset": (f"{lf.THA_MASTER}/Data/Stata/"
                            f"{lf.THA_CROSSWALK}"),
                "proposals_sure": [{"variable": "subnatid2",
                                    "proposed_variable_label":
                                        MADE_UP_LABEL}],
                "proposals_unsure": []}))
        alias = cls.root / prep_run.ALIAS_NAME
        alias.symlink_to(cls.prep_dir, target_is_directory=True)
        try:
            with short_paths.shown_as(alias, cls.prep_dir):
                cls.acted, cls.chat, cls.wba = cls.act_and_read(alias)
        finally:
            alias.unlink()

    @classmethod
    def act_and_read(cls, alias: Path):
        """Three prep actions through the alias, then the two readers."""
        _, dispatch = rc.build_tools(cls.metadata, None,
                                     survey_root=cls.survey, stage="prep",
                                     prep_dir=alias)
        acted = []
        with mock.patch.object(prep_tools.ui, "ask", Keyboard("yes")), \
                mock.patch.object(survey_tools.ui, "ask", Keyboard("yes")), \
                mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                                  return_value=cls.exe), \
                mock.patch.object(sys, "stdin", io.StringIO("yes\n")), \
                contextlib.redirect_stdout(io.StringIO()):
            acted.append(dispatch("set_merge_keep",
                                  {"step": 1, "keep": "1 3"}))
            acted.append(dispatch("run_assembly_do", {}))
            acted.append(dispatch("apply_label_proposals",
                                  {"numbers": "1"}))
        wba_dispatch = wba.build_dispatch(wba.WorkspaceTools(cls.survey))
        chat = {which: dispatch("read_run_log", {"which": which})
                for which in ("prep", "data")}
        from_wba = {which: wba_dispatch("read_run_log", {"which": which})
                    for which in ("prep", "data")}
        return acted, chat, from_wba

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def assert_the_three_entries(self, answer: str) -> None:
        flat = " ".join(answer.split())
        self.assertIn("prep log:", flat)
        self.assertIn(f"Step 1 ({lf.THA_CROSSWALK}) keeps 1 3", flat)
        self.assertIn("Ran assembly.do", flat)
        self.assertIn("Approved: write 1 chosen label(s) into "
                      "variable_labels.do", flat)

    def test_the_three_actions_ran_and_wrote_the_prep_log(self):
        self.assertEqual(0, self.outcome["code"])
        self.assertIn("keeps 1 3", self.acted[0])
        self.assertIn("Stata ran assembly.do", self.acted[1])
        self.assertIn("1 label(s)", self.acted[2])
        log = (self.prep_dir / "prep_log.jsonl").read_text()
        for kind in ("merge_keep_set", "assembly_do_ran", "consent"):
            self.assertIn(f'"kind": "{kind}"', log)

    def test_the_prep_chat_reads_the_prep_log(self):
        self.assert_the_three_entries(self.chat["prep"])

    def test_wba_reads_the_prep_log(self):
        self.assert_the_three_entries(self.wba["prep"])

    def test_no_answer_names_the_alias(self):
        for answer in (*self.acted, *self.chat.values(), *self.wba.values()):
            self.assertNotIn(prep_run.ALIAS_NAME, answer)

    def test_the_data_log_holds_only_the_readiness_entries(self):
        """The other direction: the prep entries are not in the data log."""
        for answer in (self.chat["data"], self.wba["data"]):
            flat = " ".join(answer.split())
            self.assertIn("Data check run.", flat)
            self.assertNotIn("keeps 1 3", flat)
            self.assertNotIn("Ran assembly.do", flat)
            self.assertNotIn("label(s)", flat)

    def test_the_schema_offers_the_prep_log(self):
        schema = next(s for s in survey_tools.tool_schemas()
                      if s["name"] == "read_run_log")
        which = schema["input_schema"]["properties"]["which"]
        self.assertEqual(["data", "doc", "prep"], which["enum"])
        text = " ".join(schema["description"].split()).lower()
        for words in ("the data log", "the doc log", "the prep log",
                      "keep rules", "stata runs", "label do-file"):
            self.assertIn(words, text)

    def test_the_chat_prompt_names_the_prep_log(self):
        text = " ".join(rc.SURVEY_ADDENDUM.split()).lower()
        self.assertIn("read_run_log reads the survey's three logs", text)
        self.assertIn("the prep log, in work/harmonization-prep, holds the "
                      "prep agent's records", text)


class TestThePrepLogWithNoEntries(unittest.TestCase):
    """The plain answer for a survey with no prep log, in both directions."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.survey = prep_run.build_survey(self.root / "surveys")
        self.prep_dir = prep_run.prep_folder(self.survey)
        self.metadata = prep_run.readiness_folder(self.survey) / "metadata"

    def test_a_survey_with_no_prep_log_gets_the_plain_answer(self):
        # A stray prep log in the readiness folder is not the prep log.
        stray = runlog.RunLog(self.metadata, "prep", lf.THA_SURVEY)
        stray.record("merge_keep_set", step=9, dataset="STRAY.dta",
                     keep="1")
        answer = survey_tools.SurveyTools(
            self.survey, metadata_dir=self.metadata).read_run_log("prep")
        self.assertEqual("the prep log has no entries yet. Nothing has "
                         "been recorded for this survey.", answer)

    def test_a_chat_with_no_metadata_folder_still_reads_the_prep_log(self):
        runlog.RunLog(self.prep_dir, "prep", lf.THA_SURVEY).record(
            "merge_keep_set", step=1, dataset=lf.THA_CROSSWALK, keep="3")
        bare = survey_tools.SurveyTools(self.survey)
        self.assertIn(f"Step 1 ({lf.THA_CROSSWALK}) keeps 3",
                      bare.read_run_log("prep"))
        self.assertIn("no metadata folder", bare.read_run_log("data"))

    def test_the_old_place_says_where_the_older_entries_are(self):
        survey, old, _ = old_place_survey(self.root / "old")
        answer = " ".join(survey_tools.SurveyTools(
            survey, metadata_dir=old).read_run_log("prep").split())
        self.assertIn("the prep log has no entries yet.", answer)
        self.assertIn(f"The prep outputs of this survey are in the old "
                      f"place, {old}.", answer)
        self.assertIn("Before prep moved to its own folder, it recorded "
                      "its entries in the data log, so read_run_log with "
                      "data shows them.", answer)


if __name__ == "__main__":
    unittest.main()
