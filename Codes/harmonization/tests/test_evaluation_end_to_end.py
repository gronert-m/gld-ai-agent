"""The evaluation from the list file to the summary, with every stage real.

Added (2026-10-29, evaluation landing). Owner, 2026-10-28: "propose the do
file then compare the do file then evaluate… that should be simple".

The batch (evaluation_batch.main) runs with a start_stage that calls the
main(argv) of each stage in this process:

* prep: run_harmonization_prep.main with the fakes of
  Codes/readiness/tests/test_prep_assembly.py (the classification adapter
  and the key agent) and the fake Stata of Codes/assembly/tests/stata_fakes.py.
  The keep answers come from the stdin text of the batch ("1 3").
* the propose step: eval_run.main with the scripted runner of
  tests/run_fixtures.py (through test_eval_run.EvalScript) and a scripted
  map adapter.
* the judge: eval_judge.main with the scripted model of test_eval_judge.

The survey is the four-dataset prep fixture (Codes/assembly/tests/
assembly_fixtures.py) with the codebook PDF of the doc map test, and a team
GLD folder with a do-file in Programs, a dataset in Data/Harmonized, a file
in Doc and a file in Work. Every name, label and token is invented. No test
makes a model call or a network call: the benchmark opener refuses. Prep
uses the fake Stata. The export checks its do-file with the Stata of this
machine when it has one.

Two tokens check what each model reads:

* COMMENT_TOKEN is in a comment of the team do-file, in a label of the team
  dataset and in the Doc file. It reaches no model and no file of the copy.
* CODE_TOKEN is in a code line of the team do-file. It reaches the judge
  only.

CHANGED (2026-10-29, token log): each scripted model counts each of its
requests with the hook of the real transport: readiness_chat._tally for the
key agent, the sessions of the run and the judge, and
gateway_adapter.count_tokens for the classification. The doc map uses the
gateway adapter of the map with a scripted Responses client, so its sends go
through GatewayAdapter.call_once. The token counts are invented.
"""
from __future__ import annotations

import builtins
import contextlib
import dataclasses
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness", CODES / "readiness" / "tests",
                CODES / "assembly", CODES / "assembly" / "tests", CODES / "benchmarks",
                CODES / "docmap", CODES / "docmap" / "tests", CODES / "docreview"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas as pd  # noqa: E402
import pyreadstat  # noqa: E402

import assembly_fixtures  # noqa: E402
import benchmark_tools  # noqa: E402
import classifier_config  # noqa: E402
import dataset_classification  # noqa: E402
import doc_map_step  # noqa: E402
import docmap_fakes  # noqa: E402
import docmap_mapper  # noqa: E402
import document_access  # noqa: E402
import duplicate_agent  # noqa: E402
import eval_judge  # noqa: E402
import eval_run  # noqa: E402
import evaluation_batch  # noqa: E402
import gateway_adapter  # noqa: E402
import key_agent  # noqa: E402
import model_adapter  # noqa: E402
import readiness_chat  # noqa: E402
import run_fixtures  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import section_session  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402
import test_doc_map_step as map_fixtures  # noqa: E402
import test_eval_judge as judge_fixtures  # noqa: E402
import test_eval_run as eval_fixtures  # noqa: E402
import test_prep_assembly as prep_fixtures  # noqa: E402

# The invented usage of one request of each scripted model.
CLASSIFY_USAGE = model_adapter.Usage(input_tokens=400, output_tokens=50,
                                     cache_read_input_tokens=100)
KEY_USAGE = SimpleNamespace(input_tokens=700, output_tokens=30,
                            input_tokens_details=SimpleNamespace(cached_tokens=500))
MAP_USAGE = SimpleNamespace(input_tokens=1000, output_tokens=200,
                            input_tokens_details=SimpleNamespace(cached_tokens=600))
RUN_USAGE = SimpleNamespace(input_tokens=2000, output_tokens=150,
                            input_tokens_details=SimpleNamespace(cached_tokens=1500))
JUDGE_USAGE = SimpleNamespace(input_tokens=900, output_tokens=60,
                              input_tokens_details=SimpleNamespace(cached_tokens=0))


def counted(observer, usage):
    """The observer of a scripted session that also counts each request with
    readiness_chat._tally, as the gateway runner does."""
    def tell(record):
        readiness_chat._tally(usage)
        observer(record)
    return tell

SURVEY = assembly_fixtures.SURVEY_NAME
GLD = f"{assembly_fixtures.MASTER_FOLDER}_V01_A_GLD"
COMMENT_TOKEN = "Brastimo4Note"
CODE_TOKEN = "Quorvalen5Code"

TEAM_DO = f"""* The team do-file of an invented survey. {COMMENT_TOKEN} in a header.
*<_countrycode_>
\tgen str3 countrycode = "ASM"
*</_countrycode_>

*<_age_>
* {COMMENT_TOKEN}: a note of the team
\tgen byte age_team = age   // {COMMENT_TOKEN} inline
\tlabel var age "Age in years, {CODE_TOKEN}"
*</_age_>

*<_minlaborage_>
\tgen byte minlaborage = 10
\tlabel var minlaborage "Labor age, {CODE_TOKEN}"
*</_minlaborage_>
"""


def team_folder(survey: Path) -> Path:
    """The team GLD folder: the do-file, the dataset, a Doc file and Work."""
    gld = survey / GLD
    (gld / "Programs").mkdir(parents=True)
    (gld / "Programs" / f"{GLD}_ALL.do").write_text(TEAM_DO, encoding="utf-8")
    harmonized = gld / "Data" / "Harmonized"
    harmonized.mkdir(parents=True)
    pyreadstat.write_dta(
        pd.DataFrame({"age": [30.0, 41.0], "minlaborage": [10.0, 10.0]}),
        str(harmonized / f"{GLD}_ALL.dta"),
        column_labels=[f"Age {COMMENT_TOKEN}", "Labor age"],
        file_label=f"Team data {COMMENT_TOKEN}")
    (gld / "Doc" / "Technical").mkdir(parents=True)
    (gld / "Doc" / "Technical" / "team notes.txt").write_text(
        f"Notes of the team. {COMMENT_TOKEN}", encoding="utf-8")
    (gld / "Work" / "notes").mkdir(parents=True)
    (gld / "Work" / "notes" / "work note.txt").write_text("A note in Work.",
                                                          encoding="utf-8")
    return gld


def assembled_dataset(path: Path) -> Path:
    """The dataset that the assembly of the fixture gives: the two person
    files appended, the education file merged 1:1 and the household file
    merged m:1 with the keep rule 1 3. 300 rows and 17 columns, as the
    counts of the fake Stata say. The fake save copies it."""
    fixtures = assembly_fixtures
    frame = pd.concat([fixtures.persons(1), fixtures.persons(2)], ignore_index=True)
    frame = frame.merge(fixtures.education(), on=["hhid", "pid", "month"], how="left")
    frame = frame.merge(fixtures.households(), on="hhid", how="left")
    labels = {**fixtures.PERSON_LABELS, **fixtures.EDU_LABELS, **fixtures.HH_LABELS}
    pyreadstat.write_dta(
        frame, str(path), column_labels=[labels[name] for name in frame.columns],
        variable_value_labels={**fixtures.PERSON_VALUE_LABELS, **fixtures.EDU_VALUE_LABELS,
                               **fixtures.HH_VALUE_LABELS})
    return path


def hashes(folder: Path) -> dict[str, str]:
    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()}


# input() of Python, kept before any test puts its own in its place.
REAL_INPUT = builtins.input


def no_input(*_args, **_kwargs):
    raise AssertionError("the evaluation called input()")


# ---------------------------------------------------------------------------
# the fakes, each with the record of what it got
# ---------------------------------------------------------------------------


class ClassifyAdapter(prep_fixtures.FakeAdapter):
    """The classification fake of prep. ``packets`` keeps each packet. Each
    call counts its usage with the hook of the gateway adapter."""

    def __init__(self) -> None:
        super().__init__()
        self.packets: list[str] = []

    def classify(self, packet):
        self.packets.append(json.dumps(packet, default=str, ensure_ascii=False))
        gateway_adapter.count_tokens(CLASSIFY_USAGE)
        return super().classify(packet)


class KeyRunners:
    """The greedy key agent of prep. ``built`` keeps each runner, and
    ``texts`` the tools that each one got. Each call of a runner is one
    request, and readiness_chat._tally counts it. ``requests`` counts them."""

    def __init__(self) -> None:
        self.built: list = []
        self.texts: list[str] = []
        self.requests = 0

    def __call__(self, provider, tools, dispatch):
        self.texts.append(json.dumps(tools, default=str))
        runner = prep_fixtures.greedy_runner(provider, tools, dispatch)
        call = runner._call

        def counted_call(name, arguments):
            self.requests += 1
            readiness_chat._tally(KEY_USAGE)
            return call(name, arguments)

        runner._call = counted_call
        self.built.append(runner)
        return runner

    def sent(self) -> list[str]:
        """Every text of the key sessions: the tools, the turns and the tool
        replies."""
        return [*self.texts, *(str(text) for runner in self.built
                               for text in [*runner.turns, *runner.answers])]


class RecordingScript(eval_fixtures.EvalScript):
    """The whole-run script of test_eval_run. The GEO find gives no source,
    because the invented GEO columns of run_fixtures are not in this survey.
    ``texts`` keeps the system text, the tools, each turn and each tool reply
    of every session."""

    def __init__(self) -> None:
        super().__init__()
        self.flags = {}
        self.texts: list[str] = []

    def find(self, opening):
        def answer(opened):
            if opened["section"] != "GEO":
                return run_fixtures.RunScript.find(self, opened)
            names = [entry["variable"] for entry in opened["section_brief"]]
            return [("submit_section_find", {
                "questions": [], "shortlist": {
                    name: {"no_source": True, "reason": run_fixtures.NO_SOURCE}
                    for name in names}})]
        return self.paged(opening, answer)

    def factory(self, provider, system, tools, dispatch, *, observer=None):
        self.texts += [str(system), json.dumps(tools, default=str)]

        def recorded(name, arguments):
            reply = dispatch(name, arguments)
            self.texts.append(str(reply))
            return reply

        runner = super().factory(provider, system, tools, recorded,
                                 observer=counted(observer, RUN_USAGE))
        turn = runner.run_turn

        def run_turn(text, **options):
            self.texts.append(str(text))
            return turn(text, **options)

        runner.run_turn = run_turn
        return runner

    factory.second_look = True


class CountedJudge(judge_fixtures.Model):
    """The scripted judge of test_eval_judge. readiness_chat._tally counts
    each of its requests."""

    def factory(self, provider, system, tools, dispatch, *, observer=None):
        return super().factory(provider, system, tools, dispatch,
                               observer=counted(observer, JUDGE_USAGE))


class ResponsesScript:
    """A scripted Responses client: each create takes the next answer. An
    exception is raised, as a transport failure is. ``requests`` keeps each
    request."""

    def __init__(self, answers) -> None:
        self.answers = list(answers)
        self.requests: list[dict] = []
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **request):
        self.requests.append(request)
        if not self.answers:
            raise AssertionError("the script has no answer left")
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return SimpleNamespace(output_text=answer, output=[], status="completed",
                               incomplete_details=None, error=None, usage=MAP_USAGE)


class GatewayMapAdapters:
    """The doc map adapters of the gateway (docmap_mapper.gateway_adapter_class)
    with a scripted Responses client, so each send goes through
    GatewayAdapter.call_once and its token count. As in
    test_eval_run.MapAdapters, each one first gets a server error, which the
    adapter sends again, then answers that are no JSON."""

    def __init__(self) -> None:
        self.built: list = []

    def __call__(self, limit: int):
        config = dataclasses.replace(classifier_config.default_config(), mode="live")
        config = dataclasses.replace(config, retry=dataclasses.replace(
            config.retry, repair_attempts=docmap_mapper.REPAIRS,
            transient_attempts=docmap_mapper.SERVER_RETRIES, backoff_seconds=0.0))
        client = ResponsesScript([docmap_fakes.ServerError("invented")] + ["not JSON"] * 30)
        adapter = docmap_mapper.gateway_adapter_class()(
            config, docmap_mapper.MapContracts(), client=client, sleep=lambda _s: None,
            budget=model_adapter.CallBudget(limit), prompt_text=docmap_mapper.prompt_text())
        adapter.scripted = client
        self.built.append(adapter)
        return adapter

    def sends(self) -> int:
        return sum(len(adapter.scripted.requests) for adapter in self.built)


class EndToEnd:
    """One run of the batch on the invented survey, shared by the tests."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True)
        self.survey = assembly_fixtures.build(root / "team surveys")
        master = self.survey / assembly_fixtures.MASTER_FOLDER
        docmap_fakes.write_pdf(master / "Doc" / "Technical" / "codebook.pdf",
                               map_fixtures.CODEBOOK)
        self.gld = team_folder(self.survey)
        self.list_file = root / "my list" / "surveys.txt"
        self.list_file.parent.mkdir()
        self.list_file.write_text(f"{self.survey}\n", encoding="utf-8")
        self.folder = self.list_file.parent / "surveys-eval"
        (root / "fake stata").mkdir()
        save = assembled_dataset(root / "fake stata" / "assembled.dta")
        self.stata = str(stata_fakes.fake_exe(
            root / "fake stata", {**prep_fixtures.FOUR_COUNTS, "copy_from": str(save)}))
        self.classify = ClassifyAdapter()
        self.keys = KeyRunners()
        self.maps = GatewayMapAdapters()
        self.script = RecordingScript()
        self.judge = CountedJudge(
            lambda opening: [[judge_fixtures.verdict_call("both_wrong")]])
        self.keep_answers: list[str] = []
        self.stages: list[tuple[str, int]] = []

    # The stages, each in this process.

    def prep(self, args: list[str], stdin_text: str | None) -> int:
        """Prep with its input, as the child process of the batch gets it:
        the stdin text, read by input()."""

        def typed(prompt=""):
            answer = REAL_INPUT(prompt)
            self.keep_answers.append(answer)
            return answer

        def refuse(*_args, **_kwargs):
            raise AssertionError("prep built a runner of the duplicate step")

        with mock.patch.object(sys, "stdin", io.StringIO(stdin_text or "")), \
                mock.patch.object(builtins, "input", typed), \
                mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend", return_value="fake"), \
                mock.patch.object(dataset_classification, "build_adapter",
                                  side_effect=lambda which: self.classify), \
                mock.patch.object(key_agent, "build_runner", side_effect=self.keys), \
                mock.patch.object(duplicate_agent, "build_runner", side_effect=refuse), \
                mock.patch.object(stata_exec, "find_stata_exe", return_value=self.stata), \
                mock.patch.object(prep.ui, "ask", side_effect=typed):
            try:
                return prep.main(args)
            except SystemExit as stop:
                return stop.code if isinstance(stop.code, int) else 0

    def propose(self, args: list[str]) -> int:
        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=self.maps)
        with mock.patch.object(eval_run, "RUNNER_FACTORY", self.script.factory), \
                mock.patch.object(eval_run, "new_map_step", return_value=step), \
                mock.patch.object(section_session.readiness_chat, "build_runner",
                                  side_effect=self.script.factory):
            return eval_run.main(args)

    def judge_stage(self, args: list[str]) -> int:
        with mock.patch.object(eval_judge, "RUNNER_FACTORY", self.judge.factory):
            return eval_judge.main(args)

    def start(self, argv, stdin_text, log, token_log=None) -> int:
        """start_stage of the batch, in this process. As start_stage gives a
        child, the stage has GLD_TOKEN_LOG only when the batch gives it a
        token log."""
        script = Path(argv[0]).name
        args = [str(part) for part in argv[1:]]
        screen = io.StringIO()
        with contextlib.redirect_stdout(screen), contextlib.redirect_stderr(screen), \
                mock.patch.dict(os.environ):
            os.environ.pop("GLD_TOKEN_LOG", None)
            if token_log is not None:
                os.environ["GLD_TOKEN_LOG"] = str(token_log)
            if script == "run_harmonization_prep.py":
                code = self.prep(args, stdin_text)
            elif script == "eval_run.py":
                code = self.propose(args)
            elif script == "eval_judge.py" and args[0] in ("--check", "--summary"):
                code = eval_judge.main(args)
            elif script == "eval_judge.py":
                code = self.judge_stage(args)
            else:
                raise AssertionError(f"an unknown stage: {argv}")
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        with Path(log).open("a", encoding="utf-8") as handle:
            handle.write(screen.getvalue())
        name = f"{script} {args[0]}" if args[0].startswith("--") else script
        self.stages.append((name, code))
        return code

    def run(self) -> tuple[int, list[str]]:
        lines: list[str] = []
        document_access.clear_cache()
        benchmark_tools.clear()
        # The hooks also write the daily meter, so it goes to the folder of
        # the test and not to the home folder.
        with mock.patch.object(builtins, "input", side_effect=no_input), \
                mock.patch.object(benchmark_tools, "OPENER", eval_fixtures.refuse_web), \
                mock.patch.object(evaluation_batch, "settle_sign_in", return_value=None), \
                mock.patch.dict(os.environ, {"GLD_USAGE_LEDGER": str(self.root / "meter.json")}):
            code = evaluation_batch.main(
                ["--list", str(self.list_file), "--requests", "100000"],
                start=self.start, ask=lambda prompt: "yes", say=lines.append)
        return code, lines

    # What each model got.

    def prep_texts(self) -> str:
        return "\n".join([*self.classify.packets, *self.keys.sent()])

    def map_texts(self) -> str:
        return "\n".join(json.dumps(request, default=str, ensure_ascii=False)
                         for adapter in self.maps.built
                         for request in adapter.scripted.requests)

    def run_texts(self) -> str:
        return "\n".join(self.script.texts)

    def judge_texts(self) -> str:
        return "\n".join(self.judge.sent)


class TheEvaluationEndToEndTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._held = tempfile.TemporaryDirectory()
        cls.run_case = EndToEnd(Path(cls._held.name).resolve() / "with space")
        cls.before = hashes(cls.run_case.survey)
        cls.code, cls.lines = cls.run_case.run()
        cls.after = hashes(cls.run_case.survey)
        cls.record = json.loads((cls.run_case.folder / "batch.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        benchmark_tools.clear()
        document_access.clear_cache()
        cls._held.cleanup()

    def text(self) -> str:
        return "\n".join(self.lines)

    def entry(self) -> dict:
        return next(item for item in self.record["surveys"] if item["survey"] == SURVEY)

    def test_each_stage_ran_and_ended(self):
        self.assertEqual(0, self.code, self.text())
        entry = self.entry()
        self.assertEqual(("judged", None), (entry["state"], entry["stop"]), self.text())
        for stage in ("check", "copy", "prep", "propose", "judge"):
            with self.subTest(stage=stage):
                self.assertEqual((0, 1), (entry["stages"][stage]["exit"],
                                          entry["stages"][stage]["starts"]))
        self.assertIn("key found", entry["stages"]["check"]["status"])
        # Each fake and each scripted model got at least one call, so a stage
        # that never ran cannot pass.
        case = self.run_case
        self.assertGreater(case.classify.calls, 0)
        self.assertTrue(case.keys.built)
        self.assertGreater(case.maps.sends(), 0)
        self.assertTrue(case.script.sessions)
        self.assertTrue(case.judge.sessions)
        # Prep got the "1 3" of the batch on its input.
        self.assertIn("1 3", case.keep_answers)

    def test_the_comment_token_reaches_no_model_and_no_file_of_the_copy(self):
        case = self.run_case
        for name, texts in (("prep", case.prep_texts()), ("doc map", case.map_texts()),
                            ("run", case.run_texts()), ("judge", case.judge_texts())):
            with self.subTest(model=name):
                self.assertTrue(texts)
                self.assertNotIn(COMMENT_TOKEN, texts)
        copies = case.folder / "copies"
        for path in copies.rglob("*"):
            if path.is_file():
                with self.subTest(file=path.relative_to(copies).as_posix()):
                    self.assertNotIn(COMMENT_TOKEN.encode("utf-8"), path.read_bytes())

    def test_the_code_token_reaches_the_judge_only(self):
        case = self.run_case
        self.assertIn(CODE_TOKEN, case.judge_texts())
        for name, texts in (("prep", case.prep_texts()), ("doc map", case.map_texts()),
                            ("run", case.run_texts())):
            with self.subTest(model=name):
                self.assertNotIn(CODE_TOKEN, texts)

    def test_the_copy_holds_no_team_file(self):
        # The copy can hold the do-file that the export wrote into its
        # Programs folder, so the files are checked by their content.
        team = {hashlib.sha256(path.read_bytes()).hexdigest()
                for path in self.run_case.gld.rglob("*")
                if path.is_file() and "Work" not in path.relative_to(self.run_case.gld).parts}
        copies = self.run_case.folder / "copies"
        for path in copies.rglob("*"):
            if path.is_file():
                with self.subTest(file=path.relative_to(copies).as_posix()):
                    self.assertNotIn(hashlib.sha256(path.read_bytes()).hexdigest(), team)
                    self.assertNotIn(CODE_TOKEN.encode("utf-8"), path.read_bytes())

    def test_the_real_survey_keeps_its_hashes_with_its_work_folder(self):
        self.assertIn(f"{GLD}/Work/notes/work note.txt", self.before)
        self.assertEqual(self.before, self.after)

    def test_the_pages_exist_and_name_the_survey(self):
        folder = self.run_case.folder
        review = folder / "results" / SURVEY / "review.md"
        for path in (review, folder / "summary.md", folder / "lessons.md"):
            with self.subTest(page=path.name):
                self.assertTrue(path.is_file(), self.text())
                self.assertIn(SURVEY, path.read_text(encoding="utf-8"))
        self.assertIn(f"Summary: {folder / 'summary.md'}", self.lines)
        self.assertIn(f"Lessons: {folder / 'lessons.md'}", self.lines)

    def test_the_token_totals_equal_the_lines_of_the_token_logs(self):
        """Added (2026-10-29, token log). Owner, 2026-10-29: "Can we also
        calculate the tokens for each request religiously so we have the
        total tokens"."""
        case, entry = self.run_case, self.entry()
        results = case.folder / "results" / SURVEY
        total = evaluation_batch.no_tokens()
        lines_of = {}
        # CHANGED (2026-10-29, prep count): the token log of the run starts
        # with "run", the word of the pages, and no longer with "propose".
        for stage, word in (("prep", "prep"), ("propose", "run"), ("judge", "judge")):
            files = sorted((results / "tokens").glob(f"{word}-*.jsonl"))
            found = [json.loads(line) for path in files
                     for line in path.read_text(encoding="utf-8").splitlines()]
            lines_of[stage] = found
            reported = [item for item in found if item["usage"] == "reported"]
            sums = {"input": sum(item["input_tokens"] for item in reported),
                    "output": sum(item["output_tokens"] for item in reported),
                    "cached_input": sum(item["cached_input_tokens"] for item in reported),
                    "requests": len(found), "no_usage": len(found) - len(reported)}
            with self.subTest(stage=stage):
                # One token log for the one start of the stage, with lines.
                self.assertEqual(1, len(files))
                self.assertGreater(len(reported), 0)
                # (C) batch.json holds the sums of the lines, with no gap.
                self.assertEqual(sums, entry["stages"][stage]["tokens"])
                self.assertNotIn("token_gaps", entry["stages"][stage])
            evaluation_batch.add_tokens(total, sums)
        self.assertEqual(total, entry["tokens"])
        self.assertEqual(total, self.record["tokens"])
        self.assertFalse([line for line in self.lines
                          if "no token count" in line or "more than the requests" in line],
                         self.text())
        # Each request of each scripted model has one line. Prep: each
        # classification and each call of the key agent. The run: each send
        # of the doc map (the server error has a line with no usage) and
        # each request of the sessions, as eval.json counts them. The judge:
        # requests_used of judge.json.
        self.assertEqual(case.classify.calls + case.keys.requests, len(lines_of["prep"]))
        held = json.loads((results / "eval.json").read_text(encoding="utf-8"))["requests"]
        self.assertEqual(held["doc_map"]["used"] + held["run"]["used"],
                         len(lines_of["propose"]))
        self.assertEqual(case.maps.sends(), held["doc_map"]["used"])
        self.assertEqual(len(case.maps.built), entry["stages"]["propose"]["tokens"]["no_usage"])
        judge = json.loads((results / "judge.json").read_text(encoding="utf-8"))
        self.assertEqual(judge["requests_used"], len(lines_of["judge"]))
        # The screen and the pages show the same totals.
        words = evaluation_batch.token_words(total)
        self.assertIn(f"Tokens: {words['input']} input ({words['cached']} of them cached) "
                      f"and {words['output']} output.", self.lines)
        self.assertTrue(any(line.startswith(f"{SURVEY}: judged. The survey used ")
                            and line.endswith(f", {words['input']} input tokens and "
                                              f"{words['output']} output tokens.")
                            for line in self.lines), self.text())
        # Added (2026-10-29, prep count): prep counts the lines of its token
        # log, so the survey line, the used line, batch.json and summary.md
        # give the same count of requests.
        self.assertEqual(len(lines_of["prep"]), entry["stages"]["prep"]["used"])
        self.assertIn(f"{SURVEY}: judged. The survey used {total['requests']} requests, "
                      f"{words['input']} input tokens and {words['output']} output tokens.",
                      self.lines)
        self.assertIn(f"Used {total['requests']} of 100000 requests.", self.lines)
        page = (case.folder / "summary.md").read_text(encoding="utf-8")
        self.assertIn(f"| {total['requests']:,} | {words['input']} | {words['cached']} | "
                      f"{words['output']} | |", page)
        self.assertIn(f"{eval_judge._count(total['no_usage'], 'request')} got no usage "
                      "from the gateway", page)
        review = (results / "review.md").read_text(encoding="utf-8")
        self.assertIn(f"Tokens of the steps: Prep used {len(lines_of['prep'])} requests, ",
                      review)


if __name__ == "__main__":
    unittest.main()
