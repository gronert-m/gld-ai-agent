"""The evaluation run: the answer screen, eval_run.py, the end review switch
of survey_run and the repair switch of export_run.

Added (2026-10-29, evaluation). Owner, 2026-10-28: "propose the do file then
compare the do file then evaluate… that should be simple" and "I don't want
it to have so much blockers. I want to test how capable it is currently".

Every survey, column, code, label, value, check and answer here is invented.
One scripted model answers every session of the run (the finds, the fills,
the user lens and the second look), and one scripted adapter answers the
doc map, so no model call and no network call happen. The fetch of the
benchmarks gets an opener that refuses. Stata checks the exported do-file
only when GLD_STATA_EXE is set. (C) marks an assertion that a check catches
the fault, (W) an assertion that correct work gets through.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks", HERE.parents[1] / "docmap",
                HERE.parents[1] / "docmap" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools  # noqa: E402
import checker_layer  # noqa: E402
import code_cards  # noqa: E402
import doc_map_step  # noqa: E402
import docmap_fakes as fakes  # noqa: E402
import document_access  # noqa: E402
import eval_run  # noqa: E402
import eval_screen  # noqa: E402
import export_do  # noqa: E402
import export_repair  # noqa: E402
import export_run  # noqa: E402
import export_verify  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import resume_change  # noqa: E402
import run_fixtures as rf  # noqa: E402
import run_start  # noqa: E402
import second_look as sl  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import survey_run  # noqa: E402
import test_approved_columns as job_fixtures  # noqa: E402
import test_export_repair as repair_fixtures  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
import test_second_look as look_fixtures  # noqa: E402

SURVEY = payload_fixtures.SURVEY_ID
# The invented check of the fail result of urban.
FAIL_CHECK = "invented_fault"
URBAN_FLAG = "Code 2 of Urban_Rural may hold a third invented settlement type."
PAGES_TOOL = "read_questionnaire_pages"


def refuse_web(*_args, **_kwargs):
    raise OSError("a test sends no web request")


def no_input(*_args, **_kwargs):
    raise AssertionError("the evaluation called input()")


def copied_case(*, jobs: bool = False) -> payload_fixtures.PayloadBuilderTests:
    """The invented survey of the run tests, planted in <tmp>/copies/<survey>
    with the finished prep of the fixture. ``jobs`` adds the invented job
    columns of test_approved_columns."""
    case = payload_fixtures.PayloadBuilderTests(
        methodName="test_builds_stable_complete_relative_payload")
    case.setUp()
    case.survey = case.root / eval_run.COPIES / SURVEY
    case.master = case.survey / payload_fixtures.MASTER
    case.work = case.survey / payload_fixtures.HARMONIZED / "Work"
    case.prep = case.work / "harmonization-prep"
    case.stata = case.master / "Data" / "Stata"
    case.dataset = case.prep / "assembly" / "assembled.dta"
    labels = {"Region": "Region of residence", "Urban_Rural": "Type of settlement"}
    if jobs:
        labels.update({"hours": "Hours worked last week",
                       "firm_lo": "Firm size, lower bound",
                       "firm_hi": "Firm size, upper bound"})
    case.plant(
        extra_columns=(job_fixtures.COLUMNS if jobs else
                       {"Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1]}),
        extra_labels=labels,
        extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                            "Urban_Rural": {1: "Urban", 2: "Rural"}})
    # As in test_readable_export.ReadableCase: the export needs a keep rule
    # for each merge, and persons.dta already holds the assembled rows, so
    # the plan keeps no merge.
    import assembly  # noqa: PLC0415

    path = case.prep / "assembly-plan.json"
    plan = json.loads(path.read_text(encoding="utf-8"))
    plan["steps"] = []
    plan["stata"]["final_run"]["plan_fingerprint"] = assembly.plan_fingerprint(plan)
    path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    return case


def document_of(opening: dict) -> str:
    """The questionnaire of a find or a read. After the doc map, the opening
    lists the documents in place of attaching them."""
    attached = opening.get("questionnaires") or []
    if attached:
        return attached[0]["document_id"]
    listed = opening.get("documents") or []
    return next((item["document_id"] for item in listed
                 if item.get("file") == "Labor Form.pdf"), listed[0]["document_id"])


class EvalScript(rf.RunScript):
    """The whole-run script of run_fixtures, with the user lens and the second
    look of test_second_look. The lens flags urban, and the second look keeps
    each flagged variable."""

    def __init__(self) -> None:
        super().__init__()
        self.flags = {"GEO": [{"variable": "urban", "reason": URBAN_FLAG}]}
        self.lens_requests: dict = {}
        self.look_with = None
        self.lens_fault = False
        self.look_fault = False

    def find(self, opening):
        return self.paged(opening, super().find)

    def read(self, opening):
        return self.paged(opening, super().read)

    def paged(self, opening, answer):
        """The calls of ``answer``, after a read of the page that a listed
        document needs before an agent can cite it."""
        document = document_of(opening)
        calls = answer({**opening, "questionnaires": [{"document_id": document}]})
        if opening.get("questionnaires"):
            return calls
        return [(PAGES_TOOL, {"document_id": document, "pages": [1]}), *calls]

    def lens(self, opening):
        return [[(sl.LENS_TOOL, {"flags": list(self.flags.get(opening["section"], []))})]]

    def look(self, opening):
        return [[look_fixtures.keep(entry["variable"], sl.NO_FIX)
                 for entry in opening["second_look"]["variables"]]]

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        return look_fixtures.LookRunner(self, dispatch, observer, tools)

    factory.second_look = True

    def kinds_of(self, kind: str) -> list[dict]:
        return [item for item in self.sessions if item.get("kind") == kind]


class MapAdapters:
    """The scripted adapters of the doc map. Each one first gets a server
    error, which the adapter sends again, then answers that are no JSON."""

    def __init__(self) -> None:
        self.built: list = []

    def __call__(self, limit: int):
        answers = [fakes.ServerError("invented")] + ["not JSON"] * 30
        adapter = fakes.scripted_adapter(answers, limit=limit)
        self.built.append(adapter)
        return adapter

    def sends(self) -> int:
        return sum(len(adapter.scripted.requests) for adapter in self.built)


def failing(real, names):
    """check_result with one invented fail finding for each variable of
    ``names``."""
    def check(variable, before, after, **options):
        report = real(variable, before, after, **options)
        if variable not in names:
            return report
        findings = [*report["findings"], {
            "check": FAIL_CHECK, "status": "fail", "metrics": {},
            "message": "An invented fault of the test."}]
        summary = dict(report.get("summary") or {})
        summary["fail"] = summary.get("fail", 0) + 1
        return {**report, "status": "fail", "findings": findings,
                "summary": summary,
                "checks_ran": [*report.get("checks_ran", []), FAIL_CHECK]}
    return check


def tree_hashes(root: Path, skip: tuple[Path, ...]) -> dict[str, str]:
    """The sha256 of each file under ``root``, outside the folders of
    ``skip``."""
    found = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or any(path.is_relative_to(folder) for folder in skip):
            continue
        found[path.relative_to(root).as_posix()] = hashlib.sha256(
            path.read_bytes()).hexdigest()
    return found


# ---------------------------------------------------------------------------
# the answer screen
# ---------------------------------------------------------------------------


class TheAnswerScreenTests(unittest.TestCase):

    def setUp(self):
        self.lines: list[str] = []
        self.screen = eval_screen.AnswerScreen(say=self.lines.append)
        patch = mock.patch("builtins.input", side_effect=no_input)
        patch.start()
        self.addCleanup(patch.stop)

    def ask(self, prompt: str) -> str | None:
        return self.screen.ask(prompt)

    def test_a_card_gets_a_and_a_refusal_gets_k(self):
        prompt = proposal_review._key_prompt(self.screen, "urban")
        self.assertEqual("urban > ", prompt)
        self.assertEqual("a", self.ask(prompt))
        self.screen.mark("fail", "A fail result cannot be approved.", whole=True)
        # (C) The card refused the approval, so the same card gets k.
        self.assertEqual("k", self.ask(prompt))
        # (C) A card that asks again with no decision line refused it too.
        self.assertEqual("a", self.ask("age > "))
        self.assertEqual("k", self.ask("age > "))
        # (W) After an approval line, a new card of the same variable gets a.
        self.assertEqual("a", self.ask("lstatus > "))
        self.screen.mark("done", "lstatus approved", whole=True)
        self.screen.mark("fail", "A fail line of the next card.", whole=True)
        self.assertEqual("a", self.ask("lstatus > "))
        # (W) A fail line before the first ask of a card is no refusal.
        self.screen.mark("fail", "FAIL eligible coverage: one invented route.")
        self.assertEqual("a", self.ask("male > "))
        # The card of several variables gets its answer too.
        for title in (code_cards.KEYS_TITLE, code_cards.CONSTANTS_TITLE):
            self.assertEqual("a", self.ask(proposal_review._key_prompt(self.screen, title)))
        self.assertEqual([], self.screen.unknown)
        self.assertIn("urban > a", self.lines)
        self.assertIn("urban > k", self.lines)

    def test_each_known_question_gets_its_answer(self):
        known = {
            run_start.QUESTIONNAIRE_PROMPT.format(count=2): "yes",
            resume_change.PROMPT.format(what="the DEM agent"): "yes",
            benchmark_tools.FETCH_PROMPT: "yes",
            section_run.FIND_AGAIN_PROMPT.format(agent="GEO"): "yes",
            document_access.EXPORTS_QUESTION.format(names="table.xlsx") + " ": "no",
            section_run.STOP_ONE.format(variable="age"): "",
            section_run.STOP_CHOICE.format(choices="1 age  2 male"): "",
            section_run.EARLIER_QUESTION: "",
            section_run.REVIEW_QUESTION: "",
            section_run.REVIEW_SECTION: "",
        }
        for prompt, answer in known.items():
            with self.subTest(prompt=prompt):
                # (W) A known question never gets None.
                self.assertEqual(answer, self.ask(prompt))
        self.assertEqual([], self.screen.unknown)
        self.assertIn(benchmark_tools.FETCH_PROMPT + "yes", self.lines)

    def test_an_unknown_question_gets_none_and_one_log_line(self):
        prompt = "What should the agent change? "
        # (C) No rule: None, the text in unknown and one flag line.
        self.assertIsNone(self.ask(prompt))
        self.assertEqual([prompt], self.screen.unknown)
        self.assertIn("flag  " + eval_screen.UNKNOWN_LINE.format(
            prompt="What should the agent change?"), self.lines)
        # (C) A changed text of a known question is unknown too.
        self.assertIsNone(self.ask("Type yes to fetch them now: "))
        self.assertEqual(2, len(self.screen.unknown))

    def test_a_card_that_asks_again_and_again_gets_none(self):
        answers = [self.ask("age > ") for _ in range(eval_screen.MOST_ASKS + 1)]
        # (C) The guard ends a loop of one card with None.
        self.assertIsNone(answers[-1])
        self.assertEqual(["age > "], self.screen.unknown)
        # (W) The asks before the guard get a and k.
        self.assertEqual(["a", "k"], answers[:2])

    def test_the_stop_lines_are_kept(self):
        stop = section_run.GATEWAY_STOP.format(agent="GEO", step="fill",
                                               fault="HTTP 500")
        self.screen.mark("flag", stop, whole=True)
        # (C) The gateway stop line is kept as such.
        self.assertEqual(stop, self.screen.gateway)
        # (W) Another flag line is the last stop line, and no gateway line.
        other = eval_screen.AnswerScreen(say=[].append)
        other.mark("flag", "The run stopped at an invented point.", whole=True)
        self.assertIsNone(other.gateway)
        self.assertEqual("The run stopped at an invented point.", other.last_stop)

    def test_the_screen_is_plain_and_reads_no_terminal(self):
        self.assertFalse(self.screen.styled)
        self.assertFalse(self.screen.reads_terminal)

    def test_the_count_line_is_never_the_stop_line(self):
        """Added (2026-10-29, evaluation landing)."""
        cause = ("The run stopped at an invented point, and this line is long "
                 "enough to fold on the plain screen of the evaluation run.")
        self.screen.mark_wrapped("flag", cause)
        # (W) A folded flag line is the stop line as a whole.
        # CHANGED (2026-11-12, section 10): 7 deferred. It was 18. The owner
        # restored the 11 second-job variables.
        self.assertEqual(cause, self.screen.last_stop)
        count = ("TST_2024_LFS: 4 approved, 1 skipped, 0 unresolved, 2 open, "
                 "7 deferred by the plan")
        self.screen.mark("flag", count, whole=True)
        # (C) The count line of the run does not replace the cause.
        self.assertEqual(cause, self.screen.last_stop)
        self.screen.mark("fail", "An invented fault.", whole=True)
        self.assertEqual("An invented fault.", self.screen.last_stop)


# ---------------------------------------------------------------------------
# the end review switch of survey_run
# ---------------------------------------------------------------------------


class TheEndReviewSwitchTests(unittest.TestCase):
    """survey_run.run with the agents replaced by a step that decides
    nothing, so only the end of the run counts."""

    def run_once(self, review: str, **options) -> tuple[int, list]:
        calls = []

        def end_review(screen, state):
            calls.append(state)
            return review

        lines: list[str] = []
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(section_run, "run_agent", return_value="done"), \
                mock.patch.object(section_run, "replay_saved"), \
                mock.patch.object(section_run, "end_review", side_effect=end_review):
            code = survey_run.run(Path(folder), say=lines.append, ask=no_input,
                                  **options)
        return code, calls

    def test_the_default_shows_the_end_review(self):
        code, calls = self.run_once("done")
        self.assertEqual((0, 1), (code, len(calls)))
        # (W) A pause at the end review still pauses the default run.
        code, calls = self.run_once("paused")
        self.assertEqual((survey_run.REVIEW_PENDING, 1), (code, len(calls)))

    def test_with_no_end_review_the_run_never_pauses_there(self):
        # (C) No end review, so no pause.
        code, calls = self.run_once("paused", end_review=False)
        self.assertEqual((0, 0), (code, len(calls)))


# ---------------------------------------------------------------------------
# the repair switch of export_run
# ---------------------------------------------------------------------------


class Built(Exception):
    """A repair session was built."""


class TheRepairSwitchTests(repair_fixtures.Fixture):

    def run_export(self, *, session, ask=no_input, **options) -> int:
        # CHANGED (2026-11-14, repair question): the default now asks before
        # the repair. The test of the default answers yes. Each other test
        # keeps no_input.
        screen = plan_page.Screen(say=self.lines.append, plain=True, ask=ask)
        with mock.patch.object(export_do, "export_survey", return_value=self.result), \
                mock.patch.object(export_verify, "verify_export",
                                  side_effect=[self.failure] * 3), \
                mock.patch.object(export_verify, "publish_export",
                                  side_effect=AssertionError("no publication")), \
                mock.patch.object(export_repair, "RepairSession", session):
            return export_run.run(self.survey, screen, **options)

    def test_no_repair_builds_no_session_and_says_so(self):
        def refuse(*_args, **_kwargs):
            raise Built()

        # (C) The fake session raises when it is built, and nothing builds it.
        code = self.run_export(session=refuse, repair=False)
        self.assertEqual(2, code, "\n".join(self.lines))
        self.assertIn(export_run.NO_REPAIR_LINE, self.lines)
        self.assertFalse([line for line in self.lines if "billable" in line])
        events = [json.loads(line)["event"] for line in
                  (self.folder.parent / "run.jsonl").read_text().splitlines()]
        self.assertIn("repair_not_started", events)
        self.assertNotIn("repair_started", events)

    def test_the_default_still_builds_the_repair_session(self):
        built = []
        failure = self.failure

        class Session:
            def __init__(self, result, report, **_options):
                built.append(result)
                self.result, self.report = result, report
                self.audit_complete, self.log_flags = True, []
                self.repairs, self.stop_reason = 0, "invented stop"

            def run(self):
                return self.result, failure

        # (W) With the default, a failed Stata check builds the session.
        code = self.run_export(session=Session, ask=lambda _prompt: "yes")
        self.assertEqual(2, code, "\n".join(self.lines))
        self.assertEqual(1, len(built))
        self.assertNotIn(export_run.NO_REPAIR_LINE, self.lines)


# ---------------------------------------------------------------------------
# eval_run before the run: the guard, the prep check and the fit check
# ---------------------------------------------------------------------------


class TheStepsBeforeTheRunTests(unittest.TestCase):

    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.root = Path(held.name)
        self.calls: list[str] = []
        for name, target in (("check", run_start), ("run", survey_run),
                             ("before_finds", doc_map_step)):
            patch = mock.patch.object(target, name,
                                      side_effect=self.called(name))
            patch.start()
            self.addCleanup(patch.stop)
        for patch in (mock.patch("builtins.input", side_effect=no_input),
                      mock.patch.object(benchmark_tools, "OPENER", refuse_web)):
            patch.start()
            self.addCleanup(patch.stop)

    def called(self, name):
        def call(*_args, **_kwargs):
            self.calls.append(name)
            raise AssertionError(f"{name} was called")
        return call

    def main(self, copy: Path, left: int = 5000) -> tuple[int, dict]:
        results = self.root / "results" / copy.name
        code = eval_run.main([str(copy), "--results", str(results),
                              "--requests-left", str(left)])
        return code, json.loads((results / eval_run.EVAL_FILE).read_text(encoding="utf-8"))

    def test_the_guard_refuses_a_survey_outside_a_copies_folder(self):
        survey = self.root / "surveys" / SURVEY
        survey.mkdir(parents=True)
        code, record = self.main(survey)
        # (C) Exit 4, the reason, and no call.
        self.assertEqual(eval_run.REFUSED, code)
        self.assertEqual("refused", record["stop"]["kind"])
        self.assertEqual(eval_run.GUARD_LINE.format(folder=survey.absolute()),
                         record["stop"]["line"])
        self.assertEqual([], self.calls)

    def test_the_guard_accepts_a_copy_and_a_copy_with_no_prep_gets_exit_4(self):
        copy = self.root / eval_run.COPIES / SURVEY
        (copy / payload_fixtures.HARMONIZED / "Work").mkdir(parents=True)
        code, record = self.main(copy)
        # (W) The guard lets the copy pass: the stop is the prep line.
        # (C) The prep check refuses the copy with no assembled dataset.
        self.assertEqual(eval_run.REFUSED, code)
        self.assertEqual(eval_run.PREP_LINE.format(survey=SURVEY), record["stop"]["line"])
        self.assertEqual([], self.calls)
        self.assertEqual({"doc_map": {"reserved": 0, "used": 0},
                          "run": {"reserved": 0, "used": 0}}, record["requests"])


class TheFitCheckTests(unittest.TestCase):
    """The fit check on the invented survey with a finished prep. The doc map
    and the run are recorders, so no paid step runs."""

    def setUp(self):
        document_access.clear_cache()
        self.case = copied_case()
        self.addCleanup(self.case.doCleanups)
        self.calls: list[str] = []
        self.status = survey_run.REVIEW_PENDING
        self.adapters = MapAdapters()
        self.step = doc_map_step.Step(backend=lambda: "wb_gateway",
                                      adapter=self.adapters)
        # What the recorder of the run shows on its screen, if anything.
        self.during_run = None

    def evaluate(self, left: int) -> tuple[int, dict]:
        def before_finds(*_args, **_kwargs):
            self.calls.append("map")

        def run(*_args, **options):
            self.calls.append("run")
            self.options = options
            if self.during_run is not None:
                self.during_run(options["screen"])
            return self.status

        results = self.case.root / "results" / SURVEY
        # main() of the batch, with the scripted doc map and a runner that
        # refuses to be built.
        with mock.patch("builtins.input", side_effect=no_input), \
                mock.patch.object(benchmark_tools, "OPENER", refuse_web), \
                mock.patch.object(doc_map_step, "before_finds", side_effect=before_finds), \
                mock.patch.object(survey_run, "run", side_effect=run), \
                mock.patch.object(eval_run, "new_map_step", return_value=self.step), \
                mock.patch.object(eval_run, "RUNNER_FACTORY", rf.refuse):
            code = eval_run.main([str(self.case.survey), "--results", str(results),
                                  "--requests-left", str(left)])
        return code, json.loads((results / eval_run.EVAL_FILE).read_text(encoding="utf-8"))

    def need(self) -> int:
        paid = eval_run.map_reservation(doc_map_step.preview(self.case.survey), self.step)
        self.assertGreater(paid, 0)
        return paid + eval_run.run_reservation()

    def test_a_reservation_above_the_requests_left_gives_exit_3_with_no_call(self):
        need = self.need()
        code, record = self.evaluate(need - 1)
        # (C) One request short: exit 3, the limit line, no map adapter and
        # no run.
        self.assertEqual(eval_run.LIMIT, code)
        self.assertEqual("limit", record["stop"]["kind"])
        self.assertEqual(eval_run.LIMIT_LINE.format(need=need, left=need - 1),
                         record["stop"]["line"])
        self.assertEqual(([], []), (self.calls, self.adapters.built))
        self.assertEqual(need, record["requests"]["doc_map"]["reserved"]
                         + record["requests"]["run"]["reserved"])

    def test_exactly_the_reservation_passes_the_fit_check(self):
        # (W) The doc map and the run start. The recorder of the run pauses,
        # so the exit is 1 with the stop kind pause.
        code, record = self.evaluate(self.need())
        self.assertEqual(["map", "run"], self.calls)
        self.assertEqual((eval_run.STOPPED, "pause"), (code, record["stop"]["kind"]))
        self.assertEqual(eval_run.NOT_EXPORTED, record["export"])
        # The run gets the runner of main(), the answer screen and no end
        # review.
        self.assertIs(rf.refuse, self.options["runner_factory"])
        self.assertIs(False, self.options["end_review"])
        self.assertIsInstance(self.options["screen"], eval_screen.AnswerScreen)
        self.assertEqual(self.options["screen"].answer, self.options["ask"])

    def test_a_ctrl_c_in_the_run_or_the_export_gives_exit_130(self):
        self.status = survey_run.INTERRUPTED
        code, record = self.evaluate(self.need())
        self.assertEqual((eval_run.INTERRUPTED, "interrupted"),
                         (code, record["stop"]["kind"]))
        self.assertEqual(eval_run.NOT_EXPORTED, record["export"])
        # The export gives 130 after a Ctrl-C, and the evaluation stops too.
        self.status = 0
        with mock.patch.object(export_run, "run", return_value=eval_run.INTERRUPTED):
            code, record = self.evaluate(self.need())
        self.assertEqual((eval_run.INTERRUPTED, "interrupted"),
                         (code, record["stop"]["kind"]))
        self.assertIsNone(record["proposed_do"])

    def test_the_stop_line_names_the_cause_and_not_the_count_line(self):
        """Added (2026-10-29, evaluation landing). The check of the propose
        step found the count line of the run in the stop line of a pause."""
        question = "What should the invented agent change? "

        def pause(screen):
            screen.answer(question)
            survey_run.summary_line(screen, self.case.survey, section_run.RunState())

        self.during_run = pause
        code, record = self.evaluate(self.need())
        # (C) The stop line is the flag line of the cause.
        self.assertEqual((eval_run.STOPPED, "pause"), (code, record["stop"]["kind"]))
        self.assertEqual(eval_screen.UNKNOWN_LINE.format(prompt=question.strip()),
                         record["stop"]["line"])
        self.assertEqual([question], record["unknown_prompts"])
        # (W) With only the count line, the stop line is still no count line.
        self.during_run = lambda screen: survey_run.summary_line(
            screen, self.case.survey, section_run.RunState())
        code, record = self.evaluate(self.need())
        self.assertNotIn(" approved, ", record["stop"]["line"])

    def test_a_fault_of_the_export_keeps_the_exit_of_the_run(self):
        self.status = 0
        with mock.patch.object(export_run, "run", side_effect=RuntimeError("invented")):
            code, record = self.evaluate(self.need())
        # (C) No do-file, and the reason in words.
        self.assertEqual(eval_run.DONE, code)
        self.assertIsNone(record["proposed_do"])
        self.assertEqual(eval_run.EXPORT_STOPPED.format(
            line=eval_run.ERROR_LINE.format(name="RuntimeError")), record["export"])
        # (W) run-index.json is still written, one entry for each variable.
        index = json.loads((self.case.root / "results" / SURVEY / eval_run.INDEX_FILE)
                           .read_text(encoding="utf-8"))
        self.assertEqual("no_card", index["age"]["reason"])
        self.assertIn("educat5", index)


# ---------------------------------------------------------------------------
# eval_run on a scripted run
# ---------------------------------------------------------------------------


class ScriptedRun(unittest.TestCase):
    """One scripted evaluation run of the invented survey in a copies folder,
    shared by the tests of a class. ``FAIL`` names the variables whose
    checker gives an invented fail, and ``JOBS`` adds the job columns."""

    FAIL: tuple[str, ...] = ()
    JOBS = False

    @classmethod
    def script(cls) -> EvalScript:
        return EvalScript()

    @classmethod
    def setUpClass(cls):
        document_access.clear_cache()
        benchmark_tools.clear()
        cls.case = copied_case(jobs=cls.JOBS)
        cls.root = cls.case.root
        cls.copy = cls.case.survey
        cls.results = cls.root / "results" / SURVEY
        # A sibling survey of the copies folder and a folder beside it.
        (cls.root / eval_run.COPIES / "ZZZ_2020_LFS" / "note.txt").parent.mkdir(parents=True)
        (cls.root / eval_run.COPIES / "ZZZ_2020_LFS" / "note.txt").write_text(
            "An invented sibling.", encoding="utf-8")
        (cls.root / "real" / SURVEY).mkdir(parents=True)
        (cls.root / "real" / SURVEY / "team.do").write_text(
            "* An invented team file.\n", encoding="utf-8")
        cls.before = tree_hashes(cls.root, (cls.copy, cls.results))
        cls.script = cls.script()
        cls.adapters = MapAdapters()
        cls.lines: list[str] = []
        screen = eval_screen.AnswerScreen(say=cls.lines.append)
        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=cls.adapters)
        real_check = checker_layer.check_result
        with mock.patch("builtins.input", side_effect=no_input), \
                mock.patch.object(benchmark_tools, "OPENER", refuse_web), \
                mock.patch.object(section_session.readiness_chat, "build_runner",
                                  side_effect=cls.script.factory), \
                mock.patch.object(checker_layer, "check_result",
                                  side_effect=failing(real_check, cls.FAIL)):
            cls.code = eval_run.run(cls.copy, cls.results, 5000, screen=screen,
                                    runner_factory=cls.script.factory, map_step=step)
        cls.after = tree_hashes(cls.root, (cls.copy, cls.results))
        cls.record = json.loads((cls.results / eval_run.EVAL_FILE).read_text(encoding="utf-8"))
        index = cls.results / eval_run.INDEX_FILE
        cls.index = json.loads(index.read_text(encoding="utf-8")) if index.is_file() else {}

    @classmethod
    def tearDownClass(cls):
        benchmark_tools.clear()
        document_access.clear_cache()
        cls.case.doCleanups()

    def text(self) -> str:
        return "\n".join(self.lines)

    def draft(self, variable: str) -> str:
        return (self.results / eval_run.DRAFTS / f"{variable}.do").read_text(encoding="utf-8")


class TheScriptedRunTests(ScriptedRun):
    """The run of the fixture, with an invented fail result of urban."""

    FAIL = ("urban",)

    def test_the_run_ends_with_no_unknown_question_and_no_end_review(self):
        self.assertEqual(eval_run.DONE, self.code, self.text())
        self.assertIsNone(self.record["stop"], self.record)
        self.assertEqual([], self.record["unknown_prompts"])
        # The questions of the start check got their answers.
        self.assertIn(run_start.QUESTIONNAIRE_PROMPT.format(count=2) + "yes", self.lines)
        self.assertIn(benchmark_tools.FETCH_PROMPT + "yes", self.lines)
        # (C) The run shows no end review.
        self.assertNotIn(section_run.REVIEW_QUESTION, self.text())

    def test_a_pass_result_gets_an_approval_and_no_draft(self):
        for variable in ("age", "subnatid1", "minlaborage", "lstatus"):
            with self.subTest(variable=variable):
                entry = self.index[variable]
                self.assertEqual("approved", entry["decision"], self.text())
                self.assertIn(entry["reason"], ("pass", "review"))
                # (C) An approved variable gets no draft.
                self.assertIsNone(entry["draft"])
                self.assertFalse((self.results / eval_run.DRAFTS
                                  / f"{variable}.do").exists())
        self.assertGreaterEqual(self.record["decisions"]["approved"], 4)

    def test_a_fail_result_stays_unapproved_and_gets_a_draft_with_its_tags(self):
        entry = self.index["urban"]
        # (C) The fail result got "a", then "k" after the refusal.
        self.assertIn("urban > a", self.lines)
        self.assertIn("urban > k", self.lines)
        self.assertEqual(("skipped", "fail"), (entry["decision"], entry["reason"]))
        self.assertEqual([FAIL_CHECK], entry["checks"])
        # (W) The draft holds the block of the proposal between its tags.
        self.assertEqual("urban.do", entry["draft"])
        self.assertIsNone(entry["draft_reason"])
        text = self.draft("urban")
        rows = [row.strip() for row in text.strip().splitlines()]
        self.assertEqual(("*<_urban_>", "*</_urban_>"), (rows[0], rows[-1]))
        self.assertIn("Urban_Rural", text)
        # A variable with no source has no proposal, so no draft.
        self.assertEqual(eval_run.NO_PROPOSAL, self.index["countrycode"]["draft_reason"])
        self.assertIsNone(self.index["countrycode"]["draft"])

    def test_a_draft_that_cannot_be_rendered_gets_its_reason_and_no_file(self):
        again = self.root / "results-again"
        with mock.patch.object(export_do, "_render_again",
                               side_effect=ValueError("an invented fault")):
            index = eval_run.build_index(self.copy, None, again)
        # (C) No file, and the reason in the index.
        self.assertIsNone(index["urban"]["draft"])
        self.assertEqual(eval_run.RENDER_FAILED.format(name="ValueError"),
                         index["urban"]["draft_reason"])
        self.assertFalse((again / eval_run.DRAFTS).exists())
        # (W) The same index with the real render has the draft.
        index = eval_run.build_index(self.copy, None, again)
        self.assertEqual("urban.do", index["urban"]["draft"])
        self.assertEqual(self.draft("urban"), (again / eval_run.DRAFTS / "urban.do")
                         .read_text(encoding="utf-8"))

    def test_a_draft_of_an_earlier_start_does_not_stay(self):
        """Added (2026-10-29, evaluation landing)."""
        again = self.root / "results-stale"
        drafts = again / eval_run.DRAFTS
        drafts.mkdir(parents=True)
        for name in ("age.do", "zz_old.do"):
            (drafts / name).write_text("*<_age_>\n\tgen age = 1\n*</_age_>\n",
                                       encoding="utf-8")
        (drafts / "notes.txt").write_text("An invented note.", encoding="utf-8")
        index = eval_run.build_index(self.copy, None, again)
        # (C) The approved age keeps no old draft, and the other old draft goes.
        self.assertEqual(("approved", None), (index["age"]["decision"],
                                              index["age"]["draft"]))
        self.assertFalse((drafts / "age.do").exists())
        self.assertFalse((drafts / "zz_old.do").exists())
        # (W) The draft of this start is there, and a file that is no draft stays.
        self.assertEqual("urban.do", index["urban"]["draft"])
        self.assertEqual(self.draft("urban"), (drafts / "urban.do").read_text(encoding="utf-8"))
        self.assertTrue((drafts / "notes.txt").is_file())

    def second_export(self, results: Path) -> tuple:
        screen = eval_screen.AnswerScreen(say=[].append)
        with mock.patch("builtins.input", side_effect=no_input):
            found = eval_run.export(self.copy, screen, results)
        newest = sorted(eval_run._export_runs(self.copy))[-1]
        events = eval_run._events(eval_run.question_index.harmonization_folder(self.copy)
                                  / "full-test-run" / newest)
        candidate = next(Path(item["candidate"]) for item in events
                         if item.get("event") == "draft_created")
        return found, candidate

    def programs(self) -> list[Path]:
        return [path for path in self.copy.rglob("*.do") if path.parent.name == "Programs"]

    def test_a_second_export_of_the_copy_gives_proposed_do(self):
        """Added (2026-10-29, evaluation landing). The first export of the run
        published the do-file into Programs of the copy.

        CHANGED (2026-11-20, piece X1 of release 26): a second export now
        replaces the do-file in Programs and publishes again. Before, the
        publication stopped, the export gave EXPORT_HELD_SAME or
        EXPORT_HELD_OTHER, and Programs kept the old do-file. The owner,
        2026-11-16: "If it already holds a file, then just overwrite." The
        test now asserts the replace in both cases."""
        if self.record["export"] != eval_run.EXPORT_WORDS["published"]:
            self.skipTest("Stata did not run here, so the export published nothing.")
        held = self.programs()
        self.assertEqual(1, len(held), held)
        held = held[0]
        results = self.root / "results-second"
        results.mkdir()
        (results / eval_run.PROPOSED_FILE).write_text("* An old proposal.\n", encoding="utf-8")
        found, candidate = self.second_export(results)
        # (W) The same do-file: the export publishes again, Programs holds one
        # do-file of the same name, and proposed.do is that do-file.
        self.assertEqual((eval_run.PROPOSED_FILE, eval_run.EXPORT_WORDS["published"]), found)
        self.assertEqual([held], self.programs())
        self.assertEqual(candidate.read_bytes(), held.read_bytes())
        self.assertEqual(held.read_bytes(), (results / eval_run.PROPOSED_FILE).read_bytes())
        # (C) Programs holds another do-file of that name: the new do-file
        # replaces it, and proposed.do is the new do-file.
        held.write_bytes(held.read_bytes() + b"* An invented line of an earlier start.\n")
        found, candidate = self.second_export(results)
        self.assertEqual((eval_run.PROPOSED_FILE, eval_run.EXPORT_WORDS["published"]), found)
        self.assertEqual([held], self.programs())
        self.assertNotIn(b"An invented line", held.read_bytes())
        self.assertEqual(candidate.read_bytes(), held.read_bytes())
        self.assertEqual(candidate.read_bytes(),
                         (results / eval_run.PROPOSED_FILE).read_bytes())
        self.assertNotIn(b"An invented line", (results / eval_run.PROPOSED_FILE).read_bytes())

    def test_a_stopped_export_leaves_no_old_proposed_do(self):
        """Added (2026-10-29, evaluation landing)."""
        results = self.root / "results-stopped"
        results.mkdir()
        (results / eval_run.PROPOSED_FILE).write_text("* An old proposal.\n", encoding="utf-8")
        screen = eval_screen.AnswerScreen(say=[].append)
        with mock.patch.object(export_do, "export_survey",
                               side_effect=export_do.ExportError("An invented stop.")):
            found = eval_run.export(self.copy, screen, results)
        # (C) No do-file, and the old proposed.do is gone.
        self.assertIsNone(found[0])
        self.assertFalse((results / eval_run.PROPOSED_FILE).exists())

    def test_the_second_look_still_runs(self):
        self.assertTrue(self.script.kinds_of(sl.LENS_TASK))
        looks = [item["section"] for item in self.script.kinds_of(sl.LOOK_TASK)]
        self.assertIn("GEO", looks)
        self.assertEqual("kept", self.index["urban"]["second_look"])
        # (W) A variable that no second look took has no outcome.
        self.assertIsNone(self.index["age"]["second_look"])

    def test_eval_json_counts_the_map_calls_and_the_run_requests(self):
        requests = self.record["requests"]
        # The map sends: the server error, its retry and the repairs.
        self.assertGreater(self.adapters.sends(), 1)
        self.assertEqual(self.adapters.sends(), requests["doc_map"]["used"])
        self.assertLessEqual(requests["doc_map"]["used"], requests["doc_map"]["reserved"])
        made = sum(item["requests"] for item in self.script.sessions)
        self.assertGreater(made, 0)
        self.assertEqual(made, requests["run"]["used"])
        self.assertEqual(eval_run.run_reservation(), requests["run"]["reserved"])
        self.assertEqual({"input": 1000 * made, "output": 200 * made}, self.record["tokens"])

    def test_run_index_has_kind_and_draft_for_each_entry(self):
        names = [*survey_run.agent_variables(),
                 *section_run.automatic_names(survey_run.agent_variables())]
        self.assertEqual(names, list(self.index))
        for variable, entry in self.index.items():
            with self.subTest(variable=variable):
                self.assertIn(entry["kind"], ("agent", "code"))
                self.assertIn("draft", entry)
                self.assertIn(entry["decision"], ("approved", "skipped", "none"))
                if entry["draft"] is not None:
                    self.assertTrue((self.results / eval_run.DRAFTS / entry["draft"]).is_file())
        self.assertEqual("code", self.index["educat5"]["kind"])
        self.assertEqual("code", self.index["year"]["kind"])
        self.assertEqual("agent", self.index["urban"]["kind"])

    def test_proposed_do_holds_the_export_result(self):
        self.assertEqual(eval_run.PROPOSED_FILE, self.record["proposed_do"], self.record)
        self.assertIn(self.record["export"], eval_run.EXPORT_WORDS.values())
        proposed = (self.results / eval_run.PROPOSED_FILE).read_bytes()
        made = [path for path in self.copy.rglob("*.do")
                if path.read_bytes() == proposed]
        self.assertTrue(made, "proposed.do is no do-file of the export")
        text = proposed.decode("utf-8")
        self.assertIn("*<_age_>", text)
        self.assertIn("*</_age_>", text)

    def test_nothing_outside_the_copy_and_the_results_changes(self):
        self.assertEqual(self.before, self.after)
        self.assertIn(f"{eval_run.COPIES}/ZZZ_2020_LFS/note.txt", self.before)

    def test_no_output_holds_a_respondent_value(self):
        # The invented names of the people in the data.
        for path in self.results.rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                for name in ("Alice", "Bob"):
                    self.assertNotIn(name, text, path.name)


class TheSkippedParentTests(ScriptedRun):
    """The run of the fixture with the invented job columns of
    test_approved_columns. whours reads lstatus, and lstatus gets an invented
    fail result, so whours gets a "waits for" card."""

    FAIL = ("lstatus",)
    JOBS = True

    @classmethod
    def script(cls) -> EvalScript:
        script = EvalScript()
        for variable, column in job_fixtures.COPIES.items():
            script.find_columns[variable] = [column]
            script.proposals[variable] = (
                lambda _opening, variable=variable, column=column: job_fixtures.job_copy(
                    variable, column, scope_lstatus=variable == "whours"))
        return script

    def test_a_child_of_a_skipped_parent_gets_its_draft(self):
        self.assertEqual(eval_run.DONE, self.code, self.text())
        self.assertEqual(("skipped", "fail"), (self.index["lstatus"]["decision"],
                                               self.index["lstatus"]["reason"]))
        entry = self.index["whours"]
        self.assertEqual(("skipped", "waits_for", ["lstatus"]),
                         (entry["decision"], entry["reason"], entry["waits_for"]))
        # The card of code waits, and the fill of the agent is its own
        # attempt.
        self.assertNotEqual(entry["fill_attempt"], entry["current_attempt"])
        # (W) The draft renders the proposal of the fill, with the parent
        # that has no approval.
        self.assertEqual("whours.do", entry["draft"], entry)
        text = self.draft("whours")
        rows = [row.strip() for row in text.strip().splitlines()]
        self.assertEqual(("*<_whours_>", "*</_whours_>"), (rows[0], rows[-1]))
        self.assertIn("hours", text)
        self.assertIn("lstatus", text)
        self.assertNotIn(eval_run.DRAFT_PARENT, text)
        # (C) An approved variable gets no draft.
        self.assertEqual(("approved", None), (self.index["age"]["decision"],
                                              self.index["age"]["draft"]))
        # The fail result of lstatus gets its own draft.
        self.assertEqual("lstatus.do", self.index["lstatus"]["draft"])


if __name__ == "__main__":
    unittest.main()
