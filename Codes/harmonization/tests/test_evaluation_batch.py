"""The evaluation batch: the list, the free check, the copy, the stages, the
request limit and the resume.

Added (2026-10-29, evaluation). Owner, 2026-10-28: "propose the do file then
compare the do file then evaluate… that should be simple".

Every stage is a fake that the batch starts through ``start``. The fakes
write the files that the real stages write: check.json, a finished prep in
the copy, eval.json, run-index.json, judge.json and the summary pages. The
surveys, the datasets and the do-files are invented. No test makes a model
call, a network call or a Stata run.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import evaluation_batch as batch_module  # noqa: E402
import harmonize  # noqa: E402
import progress  # noqa: E402  (Codes/readiness, through evaluation_batch)
import question_index  # noqa: E402  (Codes/questionnaire_index)

SURVEY_A = "GEO_2023_LFS"
SURVEY_B = "ARM_2019_LFS"
HELP_WITH_FLAG = "usage: prep ... --keep-suggested  answer each keep rule\n"
HELP_WITHOUT_FLAG = "usage: prep ... --no-chat  run the steps and stop\n"


def make_survey(root: Path, name: str, *, datasets: int = 2) -> Path:
    """An invented survey: a raw master, and a GLD folder with the team's
    do-file, the team's dataset, a team document, a doc map and a run."""
    container = root / name
    master = container / f"{name}_V01_M"
    stata = master / "Data" / "Stata"
    stata.mkdir(parents=True)
    for number in range(1, datasets + 1):
        (stata / f"part{number}.dta").write_bytes(f"dataset {number}".encode())
    questionnaires = master / "Doc" / "Questionnaires"
    questionnaires.mkdir(parents=True)
    (questionnaires / "questionnaire.pdf").write_bytes(b"questionnaire")
    gld = container / f"{name}_V01_M_V01_A_GLD"
    (gld / "Programs").mkdir(parents=True)
    (gld / "Programs" / f"{gld.name}_ALL.do").write_text(
        "* team code\n", encoding="utf-8")
    (gld / "Data" / "Harmonized").mkdir(parents=True)
    (gld / "Data" / "Harmonized" / f"{gld.name}_ALL.dta").write_bytes(
        b"team dataset")
    (gld / "Doc" / "Technical").mkdir(parents=True)
    (gld / "Doc" / "Technical" / "team-notes.txt").write_text(
        "team notes", encoding="utf-8")
    docmap = gld / "Work" / "harmonization-readiness" / "docmap"
    docmap.mkdir(parents=True)
    (docmap / f"{'a' * 64}.json").write_text("{}", encoding="utf-8")
    (gld / "Work" / "harmonization").mkdir(parents=True)
    (gld / "Work" / "harmonization" / "plan.json").write_text(
        "{}", encoding="utf-8")
    return container


def write_finished_prep(copy: Path) -> None:
    """The files of a prep that assembled the dataset."""
    prep = progress.prep_folder(question_index.harmonization_folder(copy))
    prep.mkdir(parents=True, exist_ok=True)
    (prep / progress.CLASSIFICATION_NAME).write_text(
        json.dumps({"status": "classified"}), encoding="utf-8")
    (prep / progress.ASSEMBLY_PLAN_NAME).write_text(
        json.dumps({"status": "assembled"}), encoding="utf-8")
    assembled = prep.joinpath(*progress.ASSEMBLED_PATH)
    assembled.parent.mkdir(parents=True, exist_ok=True)
    assembled.write_bytes(b"assembled")


def tree(folder: Path) -> list[str]:
    return sorted(path.relative_to(folder).as_posix()
                  for path in folder.rglob("*") if path.is_file())


def hashes(folder: Path) -> dict[str, str]:
    return {path.relative_to(folder).as_posix():
            hashlib.sha256(path.read_bytes()).hexdigest()
            for path in folder.rglob("*") if path.is_file()}


class FakeStages:
    """The stages of the batch. Each call is kept with its argv, its stdin
    and its log."""

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str | None, Path]] = []
        self.no_key: set[str] = set()
        self.help_text = HELP_WITHOUT_FLAG
        self.prep_fails: set[str] = set()
        self.run_code: dict[str, int] = {}
        self.eval_record: dict[str, dict] = {}
        self.run_index: dict[str, list] = {}
        self.judge_code: dict[str, int] = {}
        self.judge_used = 3
        self.seen_by_prep: dict[str, list[str]] = {}

    def names(self) -> list[str]:
        """Each call as "<script> <first argument>"."""
        return [f"{Path(argv[0]).name} {Path(argv[1]).name}"
                if not argv[1].startswith("--")
                else f"{Path(argv[0]).name} {argv[1]}"
                for argv, _, _ in self.calls]

    def __call__(self, argv: list[str], stdin_text: str | None,
                 log: Path) -> int:
        self.calls.append((list(argv), stdin_text, Path(log)))
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        script, args = Path(argv[0]).name, argv[1:]
        if script == "run_harmonization_prep.py":
            if args == ["--help"]:
                Path(log).write_text(self.help_text, encoding="utf-8")
                return 0
            copy = Path(args[0])
            self.seen_by_prep[copy.name] = tree(copy)
            if copy.name not in self.prep_fails:
                write_finished_prep(copy)
            return 0
        if script == "eval_run.py":
            copy, results = Path(args[0]), Path(args[2])
            if copy.name in self.eval_record:
                (results / "eval.json").write_text(
                    json.dumps(self.eval_record[copy.name]), encoding="utf-8")
            entries = self.run_index.get(copy.name, [
                {"variable": "age", "kind": "agent", "draft": None},
                {"variable": "lstatus", "kind": "agent", "draft": None},
                {"variable": "countrycode", "kind": "code", "draft": None}])
            (results / "run-index.json").write_text(
                json.dumps(entries), encoding="utf-8")
            return self.run_code.get(copy.name, 0)
        if script == "eval_judge.py" and args[0] == "--check":
            survey, results = Path(args[1]), Path(args[3])
            found = survey.name not in self.no_key
            team_do = next(survey.glob("*_A_GLD/Programs/*.do"), None)
            (results / "check.json").write_text(json.dumps({
                "status": "key found" if found else "no key",
                "team_do": str(team_do) if found else None,
                "doc_files": ["team-notes.txt"]}), encoding="utf-8")
            return 0 if found else 4
        if script == "eval_judge.py" and args[0] == "--summary":
            folder = Path(args[1])
            (folder / "summary.md").write_text("summary", encoding="utf-8")
            (folder / "lessons.md").write_text("lessons", encoding="utf-8")
            return 0
        if script == "eval_judge.py":
            # The judge writes the requests of this start in requests_used,
            # and the sum over all starts in requests_total.
            copy, results = Path(args[0]), Path(args[4])
            judge_file = results / "judge.json"
            before = (json.loads(judge_file.read_text(encoding="utf-8"))
                      .get("requests_total", 0)
                      if judge_file.is_file() else 0)
            judge_file.write_text(json.dumps(
                {"status": "done", "requests_used": self.judge_used,
                 "requests_total": before + self.judge_used}),
                encoding="utf-8")
            return self.judge_code.get(copy.name, 0)
        raise AssertionError(f"an unknown stage: {argv}")


class _Batch(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        # The batch resolves the path of the list file. Folder names with
        # spaces, as on the laptop.
        temporary = Path(self._tmp.name).resolve()
        self.root = temporary / "team surveys"
        self.root.mkdir()
        self.stages = FakeStages()
        self.prompts: list[str] = []
        self.list_file = temporary / "my list" / "surveys.txt"
        self.list_file.parent.mkdir()
        self.folder = self.list_file.parent / "surveys-eval"

    def write_list(self, *surveys: Path) -> None:
        self.list_file.write_text(
            "\n".join(str(survey) for survey in surveys) + "\n",
            encoding="utf-8")

    def run_batch(self, *, answers=("yes",), requests=100000):
        lines: list[str] = []
        replies = list(answers)

        def ask(prompt: str) -> str:
            self.prompts.append(prompt)
            if not replies:
                raise EOFError
            return replies.pop(0)

        with mock.patch.object(batch_module, "settle_sign_in",
                               return_value=None) as sign_in:
            code = batch_module.main(
                ["--list", str(self.list_file), "--requests", str(requests)],
                start=self.stages, ask=ask, say=lines.append)
        self.sign_in = sign_in
        return code, lines

    def record(self) -> dict:
        return json.loads((self.folder / "batch.json").read_text(
            encoding="utf-8"))

    def entry(self, name: str) -> dict:
        return next(entry for entry in self.record()["surveys"]
                    if entry["survey"] == name)


class TestTheList(_Batch):

    def test_blank_comment_and_repeated_lines(self):
        survey = make_survey(self.root, SURVEY_A)
        self.list_file.write_text(
            f"# the pilot\n\n{survey}\n  {survey}  \n\"{survey}\"\n",
            encoding="utf-8")
        self.assertEqual([survey], batch_module.read_list(self.list_file))

    def test_a_relative_line_reads_from_the_list_folder(self):
        survey = make_survey(self.list_file.parent, SURVEY_A)
        self.list_file.write_text(f"{SURVEY_A}\n", encoding="utf-8")
        self.assertEqual([survey], batch_module.read_list(self.list_file))


class TestTheCheck(_Batch):

    def test_a_survey_with_no_key_is_left_out_and_the_others_go_on(self):
        first = make_survey(self.root, SURVEY_A)
        second = make_survey(self.root, SURVEY_B)
        self.stages.no_key.add(SURVEY_B)
        self.write_list(second, first)
        code, lines = self.run_batch()
        self.assertEqual(0, code)
        self.assertIn(f"{SURVEY_B}: left out. The GLD folder has no team "
                      "do-file.", lines)
        self.assertIn(f"{SURVEY_A}: team do-file found "
                      f"({SURVEY_A}_V01_M_V01_A_GLD_ALL.do). 2 datasets in "
                      "Data/Stata. Team files in Doc stay out of the copy: 1.",
                      lines)
        self.assertIn("Type yes to start: up to 100000 requests on 1 survey "
                      "(Enter stops). ", self.prompts)
        calls_of_b = [f"{Path(argv[0]).name} {argv[1]}"
                      for argv, _, _ in self.stages.calls
                      if any(SURVEY_B in part for part in argv)]
        self.assertEqual(["eval_judge.py --check"], calls_of_b)
        self.assertFalse((self.folder / "copies" / SURVEY_B).exists())
        self.assertEqual("judged", self.entry(SURVEY_A)["state"])
        self.assertEqual(("new", "no key"),
                         (self.entry(SURVEY_B)["state"],
                          self.entry(SURVEY_B)["stop"]))
        self.assertEqual(1, self.sign_in.call_count)

    def test_enter_at_the_yes_gives_a_free_dry_run(self):
        survey = make_survey(self.root, SURVEY_A)
        self.write_list(survey)
        for answers in (("",), ()):
            with self.subTest(answers=answers):
                self.stages.calls.clear()
                code, lines = self.run_batch(answers=answers, requests=5000)
                self.assertEqual(0, code)
                self.assertEqual(["eval_judge.py --check"],
                                 self.stages.names())
                self.assertFalse((self.folder / "copies").exists())
                self.assertIn(batch_module.DRY_RUN, lines)
                self.assertEqual(0, self.sign_in.call_count)
                self.assertEqual("checked", self.entry(SURVEY_A)["state"])


class TestTheCopy(_Batch):

    def test_the_copy_holds_the_raw_master_and_only_work(self):
        survey = make_survey(self.root, SURVEY_A)
        master = survey / f"{SURVEY_A}_V01_M"
        # A do-file in the raw master with the name of the team's do-file
        # stays out. Another do-file of the raw master goes into the copy.
        (master / "Programs").mkdir()
        (master / "Programs" / f"{SURVEY_A}_V01_M_V01_A_GLD_ALL.do").write_text(
            "* team code\n", encoding="utf-8")
        (master / "Programs" / "convert_raw.do").write_text(
            "* conversion\n", encoding="utf-8")
        self.write_list(survey)
        self.run_batch()
        gld = f"{SURVEY_A}_V01_M_V01_A_GLD"
        raw = f"{SURVEY_A}_V01_M"
        # The files that prep, the first stage after the copy, can read.
        self.assertEqual([
            f"{raw}/Data/Stata/part1.dta",
            f"{raw}/Data/Stata/part2.dta",
            f"{raw}/Doc/Questionnaires/questionnaire.pdf",
            f"{raw}/Programs/convert_raw.do",
            f"{gld}/Work/harmonization-readiness/docmap/{'a' * 64}.json",
        ], self.stages.seen_by_prep[SURVEY_A])
        copy = self.folder / "copies" / SURVEY_A
        self.assertEqual(["Work"], sorted(child.name for child in
                                          (copy / gld).iterdir()))
        self.assertEqual((master / "Data/Stata/part1.dta").read_bytes(),
                         (copy / raw / "Data/Stata/part1.dta").read_bytes())
        for path in copy.rglob("*"):
            self.assertNotIn(path.name, ("Harmonized", "team-notes.txt",
                                         f"{gld}_ALL.do", f"{gld}_ALL.dta"))
            self.assertFalse(path.name == "Programs"
                             and path.parent.name == gld)


class TestThePrepCheck(_Batch):

    def test_a_finished_prep_passes_and_no_dataset_stops_the_survey(self):
        first = make_survey(self.root, SURVEY_A)
        second = make_survey(self.root, SURVEY_B)
        self.stages.prep_fails.add(SURVEY_A)
        self.write_list(first, second)
        code, lines = self.run_batch()
        self.assertEqual(0, code)
        log = self.folder / "results" / SURVEY_A / "prep-log.txt"
        self.assertIn(f"{SURVEY_A}: prep stopped. Prep saved no assembled "
                      f"dataset (exit 0). See {log}.", lines)
        self.assertNotIn(f"eval_run.py {SURVEY_A}", self.stages.names())
        self.assertIn(f"eval_run.py {SURVEY_B}", self.stages.names())
        self.assertEqual(("copied", "prep stopped"),
                         (self.entry(SURVEY_A)["state"],
                          self.entry(SURVEY_A)["stop"]))
        self.assertEqual("judged", self.entry(SURVEY_B)["state"])

    def test_prep_gets_the_flag_when_its_help_lists_it(self):
        survey = make_survey(self.root, SURVEY_A)
        self.write_list(survey)
        for help_text, flag in ((HELP_WITH_FLAG, True),
                                (HELP_WITHOUT_FLAG, False)):
            with self.subTest(flag=flag):
                self.stages.calls.clear()
                self.stages.help_text = help_text
                (self.folder / "batch.json").unlink(missing_ok=True)
                self.run_batch()
                prep = [(argv, stdin) for argv, stdin, _ in self.stages.calls
                        if Path(argv[0]).name == "run_harmonization_prep.py"
                        and argv[1] != "--help"]
                self.assertEqual(1, len(prep))
                argv, stdin = prep[0]
                self.assertEqual(list(batch_module.PREP_FLAGS),
                                 argv[2:6])
                if flag:
                    self.assertEqual("--keep-suggested", argv[-1])
                    self.assertIsNone(stdin)
                else:
                    self.assertNotIn("--keep-suggested", argv)
                    self.assertEqual(["1 3"] * 30, stdin.splitlines())


class TestTheRequestLimit(_Batch):

    def setUp(self) -> None:
        super().setUp()
        self.write_list(make_survey(self.root, SURVEY_A))
        # Prep reserves 90 x 2 - 18 = 162, the run 120 + 598 = 718, and the
        # judge 160 before the run lists its variables: 1,040 in all.
        self.whole = 162 + 718 + 160

    def test_a_survey_that_does_not_fit_does_not_start(self):
        code, lines = self.run_batch(requests=self.whole - 1)
        self.assertEqual(3, code)
        self.assertEqual(["eval_judge.py --check", "eval_judge.py --summary"],
                         self.stages.names())
        self.assertIn(f"Stopped at the request limit. {SURVEY_A} needs 1040 "
                      "requests for prep, the run and the judge, and 1039 of "
                      "1039 are left. To go on, run the same command again "
                      "with --requests 1040 or more.", lines)
        self.assertFalse((self.folder / "copies").exists())
        self.assertEqual("request limit", self.entry(SURVEY_A)["stop"])

    def test_a_survey_that_fits_starts_and_counts_the_whole_reservation(self):
        code, lines = self.run_batch(requests=self.whole)
        self.assertEqual(0, code)
        self.assertEqual([
            "eval_judge.py --check", "run_harmonization_prep.py --help",
            f"run_harmonization_prep.py {SURVEY_A}", f"eval_run.py {SURVEY_A}",
            f"eval_judge.py {SURVEY_A}", "eval_judge.py --summary"],
            self.stages.names())
        stages = self.entry(SURVEY_A)["stages"]
        # No eval.json: the run counts its whole reservation. The judge
        # reserves 2 for each of the 2 agent variables and counts the 3 of
        # judge.json.
        self.assertEqual((162, 718, 4, 3),
                         (stages["prep"]["used"], stages["propose"]["used"],
                          stages["judge"]["reserved"],
                          stages["judge"]["used"]))
        self.assertIn("Used 883 of 1040 requests.", lines)
        self.assertIn(f"Summary: {self.folder / 'summary.md'}", lines)
        self.assertIn(f"Lessons: {self.folder / 'lessons.md'}", lines)
        argv = self.stages.calls[3][0]
        self.assertEqual(["--requests-left", "878"], argv[-2:])

    def test_the_counts_of_eval_json_replace_the_reservation(self):
        self.stages.eval_record[SURVEY_A] = {
            "requests": {"doc_map": {"reserved": 120, "used": 7},
                         "run": {"reserved": 598, "used": 40}},
            "decisions": {"approved": 2, "skipped": 0}}
        code, lines = self.run_batch(requests=self.whole)
        self.assertEqual(0, code)
        self.assertEqual(47, self.entry(SURVEY_A)["stages"]["propose"]["used"])
        self.assertIn("Used 212 of 1040 requests.", lines)

    def test_a_limit_stop_of_the_judge_stops_the_batch(self):
        self.stages.judge_code[SURVEY_A] = 3
        code, lines = self.run_batch()
        self.assertEqual(3, code)
        self.assertEqual("proposed", self.entry(SURVEY_A)["state"])
        self.assertTrue(any(line.startswith("Stopped at the request limit. "
                                            "The judge of") for line in lines))
        self.assertEqual("eval_judge.py --summary", self.stages.names()[-1])

    def test_a_second_judge_start_counts_its_own_requests(self):
        # The first judge uses 50 requests and stops at the limit.
        self.stages.judge_code[SURVEY_A] = 3
        self.stages.judge_used = 50
        code, lines = self.run_batch()
        self.assertEqual(3, code)
        self.assertIn("Used 930 of 100000 requests.", lines)

        # The second start finishes the judge with 70 requests, and then
        # starts a new survey. Its run gets what is left after the 70.
        self.write_list(self.root / SURVEY_A,
                        make_survey(self.root, SURVEY_B))
        self.stages.calls.clear()
        self.stages.judge_code[SURVEY_A] = 0
        self.stages.judge_used = 70
        code, lines = self.run_batch(requests=1200)
        self.assertEqual(0, code)
        self.assertEqual(120, self.entry(SURVEY_A)["stages"]["judge"]["used"])
        run_of_b = next(argv for argv, _, _ in self.stages.calls
                        if Path(argv[0]).name == "eval_run.py")
        self.assertEqual(["--requests-left", str(1200 - 70 - 162)],
                         run_of_b[-2:])
        # 70 for the judge of A, then 162 + 718 + 70 for B.
        self.assertIn("Used 1020 of 1200 requests.", lines)


class TestTheExitCodes(_Batch):

    def test_a_stopped_run_gives_its_line_and_the_batch_goes_on(self):
        first = make_survey(self.root, SURVEY_A)
        second = make_survey(self.root, SURVEY_B)
        self.stages.run_code[SURVEY_A] = 1
        self.stages.eval_record[SURVEY_A] = {
            "stop": {"kind": "gateway", "line": "The gateway gave HTTP 503."}}
        self.write_list(first, second)
        code, lines = self.run_batch()
        self.assertEqual(0, code)
        self.assertIn(f"{SURVEY_A}: the run stopped. The gateway gave HTTP "
                      "503.", lines)
        self.assertEqual(("prep done", "run stopped"),
                         (self.entry(SURVEY_A)["state"],
                          self.entry(SURVEY_A)["stop"]))
        self.assertEqual("judged", self.entry(SURVEY_B)["state"])

    def test_a_run_with_no_approval_and_no_draft_failed(self):
        survey = make_survey(self.root, SURVEY_A)
        self.write_list(survey)
        self.stages.eval_record[SURVEY_A] = {"decisions": {"approved": 0,
                                                           "skipped": 9}}
        for draft, state in ((None, "prep done"), ("age.do", "judged")):
            with self.subTest(draft=draft):
                (self.folder / "batch.json").unlink(missing_ok=True)
                self.stages.run_index[SURVEY_A] = [
                    {"variable": "age", "kind": "agent", "draft": draft}]
                self.run_batch()
                self.assertEqual(state, self.entry(SURVEY_A)["state"])


class TestTheResume(_Batch):

    def test_the_resume_starts_at_the_first_open_stage(self):
        survey = make_survey(self.root, SURVEY_A)
        self.write_list(survey)
        self.stages.run_code[SURVEY_A] = 130
        code, lines = self.run_batch()
        self.assertEqual(130, code)
        self.assertIn(batch_module.INTERRUPTED_LINE, lines)
        self.assertEqual("prep done", self.entry(SURVEY_A)["state"])
        marker = self.folder / "copies" / SURVEY_A / "marker.txt"
        marker.write_text("kept", encoding="utf-8")

        self.stages.calls.clear()
        self.stages.run_code[SURVEY_A] = 0
        code, _ = self.run_batch()
        self.assertEqual(0, code)
        self.assertEqual([
            "eval_judge.py --check", f"eval_run.py {SURVEY_A}",
            f"eval_judge.py {SURVEY_A}", "eval_judge.py --summary"],
            self.stages.names())
        self.assertTrue(marker.is_file())
        stages = self.entry(SURVEY_A)["stages"]
        self.assertEqual((1, 1, 2), (stages["copy"]["starts"],
                                     stages["prep"]["starts"],
                                     stages["propose"]["starts"]))

        self.stages.calls.clear()
        code, lines = self.run_batch()
        self.assertEqual(0, code)
        self.assertEqual([], self.stages.names())
        self.assertIn(f"{SURVEY_A}: judged in an earlier start.", lines)


class TestTheRealFolder(_Batch):

    def test_the_real_survey_keeps_its_hashes(self):
        survey = make_survey(self.root, SURVEY_A)
        self.write_list(survey)
        before = hashes(survey)
        code, _ = self.run_batch()
        self.assertEqual(0, code)
        self.assertEqual("judged", self.entry(SURVEY_A)["state"])
        self.assertEqual(before, hashes(survey))


class TestTheStageStart(unittest.TestCase):

    def test_the_child_gets_its_input_and_writes_the_log(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            script = folder / "a stage.py"
            script.write_text(
                "import sys\n"
                "lines = sys.stdin.read().splitlines()\n"
                "print(f'got {len(lines)} lines')\n"
                "sys.exit(7)\n", encoding="utf-8")
            log = folder / "the logs" / "stage-log.txt"
            self.assertEqual(7, batch_module.start_stage(
                [str(script)], "1 3\n1 3\n", log))
            self.assertEqual(7, batch_module.start_stage([str(script)],
                                                         None, log))
            text = log.read_text(encoding="utf-8")
        self.assertIn("got 2 lines", text)
        self.assertIn("got 0 lines", text)
        self.assertLess(text.index("got 2 lines"), text.index("got 0 lines"))


class TestTheWord(unittest.TestCase):

    def test_evaluate_reaches_the_batch(self):
        with mock.patch.object(batch_module, "main",
                               return_value=0) as batch_main, \
                self.assertRaises(SystemExit) as stop:
            harmonize.main(["evaluate", "--list", "surveys.txt",
                            "--requests", "50"])
        self.assertEqual(0, stop.exception.code)
        batch_main.assert_called_once_with(
            ["--list", "surveys.txt", "--requests", "50"])

    def test_another_command_does_not_reach_the_batch(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(batch_module, "main") as batch_main, \
                mock.patch.object(harmonize, "run", return_value=0) as run, \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit) as stop:
            harmonize.main([folder, "--plan-only"])
        self.assertEqual(0, stop.exception.code)
        batch_main.assert_not_called()
        run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
