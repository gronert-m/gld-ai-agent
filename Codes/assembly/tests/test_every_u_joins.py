"""Every U dataset joins the master, on a join the key agent decides.

The owner's words: "it doesnt do the merging for all the datasets. it
only did it for the master and one using. It has to do it for each....
against the master", and "the goal is to merge all the datasets that are
relevant. those tagged as U during the classification into Master
dataset (M), and there should be none of those U set that is left out".

The tests run the real session, the real measurements, the real plan
and the real reports, in both directions. No model and no network: a
scripted agent stands where the model stands (agent_fakes), and a
scripted adapter answers the classification. Real Stata runs one test,
and only when it is installed.

Every test here fails at the end of stage A (the work tree before this
change): the key agent had one budget for the whole survey, no
submit_join tool, and a plan that left a U dataset out.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import agent_fakes as fakes  # noqa: E402
import assembly  # noqa: E402
import dataset_classification as dc  # noqa: E402
import join_fixtures as jf  # noqa: E402
import key_agent  # noqa: E402
import key_columns as kc  # noqa: E402
import key_tools  # noqa: E402
import link_fixtures as lf  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402
import stata_run  # noqa: E402

STATA = stata_exec.find_stata_exe()
needs_stata = unittest.skipUnless(STATA, "Stata is not installed here")


class FakeOutcome:
    def __init__(self, obj):
        self.obj, self.valid, self.errors = obj, True, ()


class FakeAdapter:
    """Answers the classification from a script. No model."""

    def __init__(self, answer):
        self.answer = answer

    def classify(self, packet):
        return FakeOutcome(json.loads(json.dumps(self.answer)))

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


class Clock:
    """A clock a test moves by hand."""

    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class RecordingUI:
    """Stands in for Codes/readiness/ui.py and keeps what it was told."""

    def __init__(self):
        self.lines: list[str] = []

    def step(self, title):
        self.lines.append(f"step: {title}")

    def flat_table(self, columns, rows, justify=None, title=None):
        self.lines.append(" | ".join(str(c) for c in columns))
        for row in rows:
            self.lines.append(" | ".join(
                str(cell[0] if isinstance(cell, tuple) else cell)
                for cell in row))

    def footnotes(self, title, notes):
        self.lines.append(title)
        self.lines += list(notes)

    def styled(self, text, style="", wrap=True):
        self.lines.append(text)

    def text(self) -> str:
        return "\n".join(self.lines)


class Keyboard:
    """A fake person at the keyboard who types one answer."""

    def __init__(self, answer: str = "yes"):
        self.answer = answer
        self.prompts: list[str] = []

    def __call__(self, prompt: str = "") -> str:
        self.prompts.append(str(prompt))
        return self.answer


def run_prep(root: Path, builder, answer: dict, runner_for, *,
             clock=None, stata=None, keeps=(), all_names=False) -> dict:
    """Build, classify, find the keys and the joins, plan, and run Stata.

    ``runner_for(session)`` builds the scripted agent. The session holds
    the relevant datasets, as the prep run builds it, or every dataset
    when ``all_names``, as an older caller does. ``stata`` is None, a
    script for the in-process fake, or "real".
    """
    survey = builder(root)
    stata_dir = jf.stata_dir(survey)
    out = Path(root) / "out"
    out.mkdir(parents=True, exist_ok=True)
    records = dc.collect_facts(stata_dir)
    classification = dc.classify(survey.name, records, out,
                                 FakeAdapter(answer))
    dc.write_reports(classification, out)
    reader = key_tools.DatasetReader(stata_dir)
    names = (reader.names() if all_names else
             dc.relevant_datasets(classification, reader.names()))
    options = {"clock": clock} if clock is not None else {}
    session = key_agent.KeySession(reader, names, **options)
    runner = runner_for(session)
    if stata == "real":
        stata_runner = stata_run.GuardedStata(survey, STATA,
                                              stata_dir=stata_dir)
    elif isinstance(stata, dict):
        stata_runner = stata_fakes.InProcessStata(Path(root) / "fake-stata",
                                                  stata)
    else:
        stata_runner = None
    typed = list(keeps)
    ui = RecordingUI()
    screen = io.StringIO()
    with contextlib.redirect_stdout(screen):
        result = assembly.run(
            survey.name, stata_dir, out, classification, runner,
            records=records, confirm=lambda lines: True,
            ask=lambda prompt: typed.pop(0) if typed else "",
            stata=stata_runner, reader=reader, session=session, ui=ui)
    return {"survey": survey, "stata": stata_dir, "out": out,
            "result": result, "session": session, "runner": runner,
            "reader": reader, "ui": ui, "screen": screen.getvalue(),
            "stata_runner": stata_runner, "classification": classification}


def merges(result: dict) -> list[tuple]:
    return [(step["input"], step["left_key"], step["right_key"],
             step["expected"]) for step in result["steps"]
            if step["operation"] == "merge"]


# ---------------------------------------------------------------------------
# B1: a budget for each dataset
# ---------------------------------------------------------------------------


class TestEveryDatasetGetsItsShare(unittest.TestCase):
    """A master and eight U datasets, and a slow agent that takes 55
    seconds a turn and about seven requests for each dataset. The whole
    session takes 935 seconds and more than 40 requests, past the old
    survey caps of 600 seconds and 40 requests. Each dataset stays inside
    its own share, so the agent reaches every dataset and the plan merges
    all eight.

    CHANGED (2026-09-19, the duplicate step). The slow agent took 100
    seconds, and each dataset had one turn. The keys and the joins are
    now two phases around the uniqueness table and the duplicate step,
    so each U dataset has two turns, one in each phase, and the master
    one. The agent now takes 55 seconds a turn, so two turns stay inside
    the share of 120 seconds, and the session still passes the old caps.
    The assertions on the shares are unchanged."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        clock = Clock()
        cls.built = run_prep(
            Path(cls._tmp.name), jf.build_eight, jf.EIGHT_ANSWER,
            lambda session: fakes.GreedySearch(
                session, focused=True, explain=True, clock=clock,
                seconds_per_turn=55), clock=clock)
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_plan_merges_all_eight(self):
        self.assertEqual("persons.dta", self.result["master"])
        self.assertEqual(sorted(jf.EIGHT),
                         sorted(name for name, _, _, _
                                in merges(self.result)))
        self.assertEqual([], self.result["no_join"])
        self.assertEqual([], self.result["left_out"])
        self.assertNotEqual("incomplete", self.result["status"])
        expected = {name: ("1:1" if name in jf.PERSON_MODULES else "m:1")
                    for name in jf.EIGHT}
        self.assertEqual(expected, {name: word for name, _, _, word
                                    in merges(self.result)})

    def test_every_dataset_had_its_own_turn_inside_its_share(self):
        # CHANGED (2026-09-20, the joins phase has its own budget). The
        # shares reset when the joins phase opens, so the final shares
        # count the joins phase alone: the master keeps its one keys
        # turn, and each U dataset shows its joins turns, at least one.
        # Before the change the shares ran over both phases and each U
        # dataset showed exactly 2.
        agent = self.result["agent"]
        shares = agent["shares"]
        self.assertEqual(9, len(shares))
        for name, spent in shares.items():
            with self.subTest(dataset=name):
                if name == "persons.dta":
                    self.assertEqual(1, spent["turns"])
                else:
                    self.assertGreaterEqual(spent["turns"], 1)
                    self.assertLessEqual(spent["turns"],
                                         key_agent.TURNS_PER_DATASET)
                self.assertLessEqual(spent["requests"],
                                     key_agent.REQUESTS_PER_DATASET)
                self.assertLessEqual(spent["seconds"],
                                     key_agent.SECONDS_PER_DATASET)
        # The whole session went past the old survey caps. CHANGED
        # (2026-09-20): "seconds" covers the joins phase alone now, so
        # the two phases are added.
        self.assertGreater(agent["phases"]["keys"]["seconds"]
                           + agent["phases"]["joins"]["seconds"], 600)
        self.assertGreater(agent["requests"], 40)
        self.assertEqual("every dataset has a key and every U dataset a "
                         "join", agent["stop_reason"])

    def test_the_caps_are_the_shares_times_the_datasets(self):
        caps = self.result["agent"]["caps"]
        self.assertEqual(9, caps["datasets"])
        self.assertEqual(8, caps["joins"])
        self.assertEqual(9 * key_agent.REQUESTS_PER_DATASET,
                         caps["max_requests"])
        self.assertEqual(9 * key_agent.MEASUREMENTS_PER_DATASET,
                         caps["max_measurements"])
        self.assertEqual(9 * key_agent.SECONDS_PER_DATASET,
                         caps["deadline_seconds"])


class TestTheJoinsPhaseHasItsOwnBudget(unittest.TestCase):
    """The keys phase, the uniqueness table and the duplicate step run
    before the joins phase, on the same session, the same runner and the
    same wall clock, and the wait for the person's typed yes counts on
    that clock. On IND_1999_EUS (16 datasets, 2026-09-20) the joins phase
    opened with the whole time budget spent and stopped before its first
    turn: every U dataset read "the key agent submitted no join for it",
    with no attempt and no share note. The joins phase now has its own
    clock, its own ceilings and fresh shares. The first test failed at
    e02fe3a with 8 datasets in no_join."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        clock = Clock()

        def runner_for(session):
            # The hard deadline assembly.run gives its own session, so
            # the old shared clock really stopped the joins phase here.
            caps = key_agent.survey_caps(9)
            session.deadline_seconds = float(caps["deadline_seconds"])
            session.hard_deadline = True
            apply = session.apply_resolutions

            def wait_then_apply(*args, **kwargs):
                # One hour passes between the phases: the uniqueness
                # table, the duplicate step, and the person away from
                # the keyboard before the typed yes.
                clock.now += 3600.0
                return apply(*args, **kwargs)

            session.apply_resolutions = wait_then_apply
            return fakes.GreedySearch(session, focused=True, explain=True,
                                      clock=clock, seconds_per_turn=55)

        cls.clock = clock
        cls.built = run_prep(Path(cls._tmp.name), jf.build_eight,
                             jf.EIGHT_ANSWER, runner_for, clock=clock)
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_every_u_dataset_still_gets_its_join(self):
        self.assertEqual([], self.result["no_join"])
        self.assertEqual(sorted(jf.EIGHT),
                         sorted(name for name, _, _, _
                                in merges(self.result)))
        self.assertNotEqual("incomplete", self.result["status"])

    def test_the_joins_phase_ran_after_the_hour(self):
        """The control: the hour really passed on the shared clock, far
        past the survey's whole time budget, and the phase worked."""
        caps = self.result["agent"]["caps"]
        self.assertGreater(self.clock.now, 3600)
        self.assertGreater(self.clock.now, caps["deadline_seconds"])
        self.assertEqual("every dataset has a key and every U dataset a "
                         "join", self.result["agent"]["stop_reason"])


class TestAStoppedJoinsPhaseSaysSoOnEachDataset(unittest.TestCase):
    """When the joins phase stops for the whole session, a dataset the
    stop reached before its first turn says so in its share note, so the
    no-join line carries the reason instead of the bare "the key agent
    submitted no join for it". These tests failed at e02fe3a: the share
    note stayed empty."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        survey = jf.build_eight(root)
        cls.reader = key_tools.DatasetReader(jf.stata_dir(survey))
        records = dc.collect_facts(jf.stata_dir(survey))
        classification = dc.classify(survey.name, records,
                                     root / "out-says-so",
                                     FakeAdapter(jf.EIGHT_ANSWER))
        cls.session = key_agent.KeySession(cls.reader, cls.reader.names())
        cls.session.set_context(
            key_agent.dataset_roles(classification),
            master=classification["master"])
        runner = fakes.GreedySearch(cls.session, focused=True)
        keyed = key_agent.run_key_agent(cls.session, runner, "T",
                                        phase=key_agent.PHASE_KEYS)
        assert keyed["stop_reason"] == "every dataset has a key"
        cls.session.phase = key_agent.PHASE_JOINS
        cls.joined = key_agent.run_key_agent(cls.session, runner, "T",
                                             max_requests=0,
                                             phase=key_agent.PHASE_JOINS)
        cls.records = {record["dataset"]: record
                       for record in cls.joined["datasets"]}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_phase_stopped_at_the_request_cap(self):
        self.assertEqual("the model request cap of 0",
                         self.joined["stop_reason"])

    def test_each_untouched_dataset_names_the_phase_stop(self):
        for name in sorted(jf.EIGHT):
            with self.subTest(dataset=name):
                stop = str((self.records[name].get("share") or {})
                           .get("stop") or "")
                self.assertEqual("the joins phase stopped before its "
                                 "turn: the model request cap of 0", stop)

    def test_the_no_join_line_carries_the_reason(self):
        first = sorted(jf.EIGHT)[0]
        gone = assembly.no_join_entry(first, self.records[first])
        self.assertIn("the key agent submitted no join for it "
                      "(the joins phase stopped before its turn: "
                      "the model request cap of 0)", gone["reason"])


class FailsOnTurn:
    """The scripted agent, until turn ``number``: that model call raises."""

    def __init__(self, session, number: int):
        self.inner = fakes.GreedySearch(session, focused=True, explain=True)
        self.calls = 0
        self.number = number

    def run_turn(self, text):
        self.calls += 1
        if self.calls == self.number:
            raise RuntimeError("the gateway closed the connection")
        return self.inner.run_turn(text)

    def request_count(self):
        return self.inner.request_count()


class TestASkippedJoinsPhaseNamesTheKeysFailure(unittest.TestCase):
    """When the model fails in the phase of the keys, the joins phase is
    skipped, and every U dataset's no-join line says so, with the error.
    Before the fix the line was the bare "the key agent submitted no
    join for it". The bare line misled the IND_1999_EUS reading."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_prep(Path(cls._tmp.name), jf.build_eight,
                             jf.EIGHT_ANSWER,
                             lambda session: FailsOnTurn(session, 2))
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_no_join_lines_name_the_keys_failure(self):
        self.assertEqual("failed", self.result["agent"]["status"])
        self.assertTrue(self.result["no_join"])
        for gone in self.result["no_join"]:
            with self.subTest(dataset=gone["dataset"]):
                self.assertIn("the joins phase was not run: the model "
                              "failed in the phase of the keys "
                              "(RuntimeError: the gateway closed the "
                              "connection)", gone["reason"])

    def test_the_report_names_the_agent_stop_and_the_error(self):
        text = (self.built["out"] / "assembly-plan.md").read_text()
        self.assertIn("- Key agent:", text)
        self.assertIn("- Key agent error: RuntimeError: the gateway "
                      "closed the connection", text)


class StuckOnOne:
    """Measures one key of one dataset again and again and never submits
    it. Every other dataset gets the honest scripted agent."""

    def __init__(self, session, stuck: str):
        self.session = session
        self.stuck = stuck
        self.inner = fakes.GreedySearch(session, focused=True)
        self.turns: list[str] = []

    def request_count(self) -> int:
        return self.inner.requests

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        if self.session.focus != self.stuck:
            return self.inner.run_turn(text)
        self.inner.requests += 1
        if not self.session.has_universe(self.stuck):
            self.inner.submit_universe(self.stuck)
        for _ in range(12):
            self.inner.requests += 1
            self.session.dispatch("measure_key", {
                "dataset": self.stuck, "columns": ["hhid"],
                "reason": "the scripted agent measures and never submits"})
        return "still looking"


class TestAHardDatasetCannotStarveTheOthers(unittest.TestCase):
    """The direction that must not block correct work: one dataset that
    the agent never finishes spends its own share and no more. Every
    other U dataset still gets its turns and its join. The stuck one gets
    its one extra turn, and the plan names it with no join."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_prep(
            Path(cls._tmp.name), jf.build_eight, jf.EIGHT_ANSWER,
            lambda session: StuckOnOne(session, "h_agri.dta"))
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_seven_others_are_merged(self):
        merged = sorted(name for name, _, _, _ in merges(self.result))
        self.assertEqual(sorted(set(jf.EIGHT) - {"h_agri.dta"}), merged)

    def test_the_stuck_dataset_spent_its_share_and_no_more(self):
        spent = self.result["agent"]["shares"]["h_agri.dta"]
        self.assertEqual(key_agent.MEASUREMENTS_PER_DATASET,
                         spent["measurements"])
        self.assertIn("share", spent["stop"])
        self.assertEqual(["h_agri.dta"], self.result["agent"]["extra_turns"])
        self.assertEqual([["h_agri.dta", "no_join"]],
                         [[g["dataset"], g["status"]]
                          for g in self.result["no_join"]])
        # CHANGED (2026-10-29, a dataset with no join is left out): the
        # status was "incomplete". h_agri.dta is left out, and the plan
        # of the seven others may run. This run has no Stata.
        self.assertEqual("planned", self.result["status"])


# ---------------------------------------------------------------------------
# B2 and B3: the key agent decides each merge, and every U is merged
# ---------------------------------------------------------------------------


class TestAJoinUnderOtherNames(unittest.TestCase):
    """The master keys a person on ea hhno mem_no, and the module keys
    the same person on hhid line. No name is shared, so the old rule left
    the module out. The key agent pairs the columns by meaning, the code
    measures the join 1:1, and the plan merges the module."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_prep(Path(cls._tmp.name), jf.build_names_differ,
                             jf.NAMES_ANSWER,
                             lambda session: fakes.GreedySearch(session))
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_module_joins_through_the_submitted_join(self):
        # The case: the two keys share no name.
        keys = {k["dataset"]: k["key"] for k in self.result["keys"]}
        self.assertEqual(["ea", "hhno", "mem_no"], keys["lfs.dta"])
        self.assertEqual(["hhid", "line"], keys["educ.dta"])
        self.assertEqual([("educ.dta", ["hhno", "mem_no"], ["hhid", "line"],
                           "1:1")], merges(self.result))
        step = self.result["steps"][0]
        self.assertEqual(key_agent.NAMES_DIFFER, step["link"]["status"])
        join = step["join"]
        self.assertEqual("1:1", join["cardinality"])
        self.assertEqual(90, join["measured"]["matched_rows_b"])
        self.assertIn("the roles match", join["reason"])
        text = Path(self.result["do_file"]).read_text()
        self.assertIn("rename (hhid line) (hhno mem_no)", text)
        self.assertIn("*   The join, submitted by the key agent: hhno "
                      "mem_no = hhid line", text)
        self.assertIn("*   The using file's key is renamed before the merge: "
                      "hhid becomes hhno, line becomes mem_no.", text)


class TestThePartialOverlap(unittest.TestCase):
    """The master keys a person on hhid pid, and the module on hhid line.
    They share hhid by name, and neither side is unique on hhid, so the
    old rule found an m:m join and left the module out. The code refuses
    hhid = hhid as m:m, and the key agent joins on hhid pid = hhid line."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_prep(Path(cls._tmp.name), jf.build_partial,
                             jf.PARTIAL_ANSWER,
                             lambda session: fakes.GreedySearch(session))
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_it_joins_on_hhid_pid_equals_hhid_line(self):
        self.assertEqual([("health.dta", ["hhid", "pid"], ["hhid", "line"],
                           "1:1")], merges(self.result))
        self.assertEqual([], self.result["no_join"])

    def test_the_path_keeps_the_refused_attempt_with_its_counts(self):
        record = next(k for k in self.result["keys"]
                      if k["dataset"] == "health.dta")
        joins = [step for step in record["path"]
                 if step["tool"] == "submit_join"]
        self.assertEqual(["hhid", "hhid pid"],
                         [" ".join(step["master_columns"])
                          for step in joins])
        self.assertIn("refused", joins[0]["outcome"])
        self.assertIn("m:m", joins[0]["outcome"])
        self.assertIn("accepted, 1:1", joins[1]["outcome"])
        lines = "\n".join(key_agent.path_lines(record))
        self.assertIn("submit_join hhid pid = hhid line, from persons.dta",
                      lines)

    def test_the_reports_show_the_join(self):
        """unique-id-findings, the uniqueness table, assembly-plan.md and
        .json, and assembly.do show the join: the master's columns = the
        dataset's columns, the cardinality, the counts and the reason."""
        out = self.built["out"]
        findings = json.loads((out / assembly.UNIQUE_ID_JSON_NAME)
                              .read_text())
        health = next(f for f in findings["datasets"]
                      if f["dataset"] == "health.dta")
        self.assertEqual("hhid pid = hhid line (1:1)",
                         health["join_to_the_master"])
        self.assertEqual(["hhid", "pid"], health["join"]["master_columns"])
        md = (out / assembly.UNIQUE_ID_MD_NAME).read_text()
        self.assertIn("| Dataset name | Duplicate cases | Unique ID | Join "
                      "to the master |", md)
        self.assertIn("hhid pid = hhid line (1:1)", md)
        self.assertIn("| Rows of health.dta with a partner | 90 of 90 |", md)
        self.assertIn("hhid pid = hhid line (1:1)", self.built["ui"].text())
        plan_md = (out / assembly.MD_NAME).read_text()
        self.assertIn("## Joins", plan_md)
        self.assertIn("| 1 | `health.dta` | hhid pid = hhid line |", plan_md)
        blob = json.loads((out / assembly.JSON_NAME).read_text())
        self.assertEqual("1:1", blob["steps"][0]["join"]["cardinality"])
        text = Path(self.result["do_file"]).read_text()
        self.assertIn("It is 1:1 at this step", text)
        self.assertIn("The model's reason:", text)


class TestSubmitJoinRefusesTheBlocks(unittest.TestCase):
    """submit_join measures first and accepts only 1:1, m:1 or 1:m. It
    refuses an m:m join, a join whose sides share no value, and a join on
    a column with fractional values, and it asks a reason for each flag.
    A correct join on the same files is accepted."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        survey = jf.build_blocks(Path(cls._tmp.name))
        cls.reader = key_tools.DatasetReader(jf.stata_dir(survey))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def session(self):
        session = key_agent.KeySession(self.reader, self.reader.names())
        session.set_context(master="persons.dta", group=[])
        for name in session.datasets:
            variables = fakes.careful_universe(session, name)
            if name == "amounts.dta":
                variables.append({"variable": "amount",
                                  "role": kc.HOUSEHOLD,
                                  "reason": "a careless model's choice"})
            session.dispatch("submit_universe", {"dataset": name,
                                                 "variables": variables})
        return session

    def join(self, session, dataset, left, right):
        return session.dispatch("submit_join", {
            "dataset": dataset, "master_columns": left, "columns": right,
            "reason": "the test submits it"})

    def test_an_m_to_m_join_is_refused_with_its_counts(self):
        session = self.session()
        answer = self.join(session, "codes.dta", ["hhid"], ["hhid"])
        self.assertIn("submit_join refused the join of codes.dta", answer)
        self.assertIn("m:m", answer)
        self.assertIn("holds 90 row(s) with 30 distinct combination(s), "
                      "not unique", answer)
        self.assertNotIn("codes.dta", session.joins)
        self.assertEqual(key_agent.MANY_TO_MANY,
                         session.join_attempts["codes.dta"][0]["status"])

    def test_a_join_with_no_shared_value_is_refused(self):
        session = self.session()
        answer = self.join(session, "other.dta", ["hhid", "pid"],
                           ["hhid", "line"])
        self.assertIn("share no value", answer)
        self.assertIn("0 distinct combination(s) are on both sides", answer)
        self.assertNotIn("other.dta", session.joins)
        self.assertEqual(key_agent.NO_OVERLAP,
                         session.join_attempts["other.dta"][0]["status"])

    def test_a_column_with_fractional_values_is_refused_unmeasured(self):
        session = self.session()
        answer = self.join(session, "amounts.dta", ["hhid"], ["amount"])
        self.assertIn("amount is refused", answer)
        self.assertIn("fractional part", answer)
        self.assertNotIn("Measured", answer)
        self.assertNotIn("amounts.dta", session.joins)
        self.assertEqual(key_agent.JOIN_REFUSED,
                         session.join_attempts["amounts.dta"][0]["status"])

    def test_a_correct_join_is_accepted_with_its_cardinality(self):
        """The direction that must not block correct work."""
        session = self.session()
        answer = self.join(session, "codes.dta", ["hhid", "pid"],
                           ["hhid", "line"])
        self.assertTrue(answer.startswith("accepted the join of codes.dta"),
                        answer)
        self.assertIn("Measured 1:1", answer)
        self.assertEqual("1:1", session.joins["codes.dta"]["cardinality"])
        answer = self.join(session, "amounts.dta", ["hhid"], ["hhid"])
        self.assertIn("Measured m:1", answer)

    def test_the_master_and_a_slice_need_no_join(self):
        session = self.session()
        answer = self.join(session, "persons.dta", ["hhid"], ["hhid"])
        self.assertIn("is the master", answer)
        self.assertFalse(session.needs_join("persons.dta"))

    def test_a_flagged_join_column_needs_a_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = lf.build_link_blocks(Path(tmp), "match",
                                          "Value of the area")
            reader = key_tools.DatasetReader(
                lf.link_blocks_stata_dir(survey))
            session = key_agent.KeySession(reader, reader.names())
            session.set_context(master=lf.LNK_PERSONS, group=[])
            for name in session.datasets:
                session.dispatch("submit_universe", {
                    "dataset": name,
                    "variables": [{"variable": "code",
                                   "role": kc.GEOGRAPHY,
                                   "reason": "the label says area"}]})
            args = {"dataset": lf.LNK_CODES, "master_columns": ["code"],
                    "columns": ["code"], "reason": "the same area codes"}
            refused = session.dispatch("submit_join", dict(args))
            self.assertIn("flagged columns with no reason", refused)
            self.assertIn("amount of money", refused)
            self.assertNotIn(lf.LNK_CODES, session.joins)
            accepted = session.dispatch("submit_join", dict(
                args, flag_reasons={"code": "it is the area code, not "
                                            "money"}))
            self.assertIn("accepted", accepted)
            flags = session.joins[lf.LNK_CODES]["flags"]
            self.assertEqual([lf.LNK_PERSONS, lf.LNK_CODES],
                             [row["dataset"] for row in flags])
            self.assertEqual({"it is the area code, not money"},
                             {row["model_reason"] for row in flags})


# ---------------------------------------------------------------------------
# B4: no U dataset is left out quietly
# ---------------------------------------------------------------------------


class TestAUWithNoJoinMakesThePlanIncomplete(unittest.TestCase):
    """The scripted agent offers health.dta one join, hhid = hhid, which
    the code refuses as m:m every time. After its share it gets one more
    focused turn with the measured reason. It still has no join, so the
    plan is incomplete: Stata does not start, and every screen and file
    names it. The prep chat then sets the join and completes the plan.

    CHANGED (2026-10-29, a dataset with no join is left out). An
    incomplete plan stopped Stata. health.dta is now left out with its
    measured reason, every screen and file still names it, and Stata
    saves the master alone. The prep chat runs that plan, then sets the
    join, as before."""

    WRONG = None  # set below the class, as WRONG_JOIN

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_prep(
            Path(cls._tmp.name), jf.build_partial, jf.PARTIAL_ANSWER,
            lambda session: fakes.GreedySearch(session, joins=cls.WRONG),
            stata={})
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_it_gets_one_more_turn_with_the_measured_reason(self):
        self.assertEqual(["health.dta"], self.result["agent"]["extra_turns"])
        extra = self.built["runner"].turns[-1]
        self.assertIn("One more turn for health.dta", extra)
        self.assertIn("hhid from persons.dta was refused", extra)
        self.assertIn("m:m", extra)
        self.assertIn("90 row(s) with 30 distinct combination(s)", extra)

    def test_the_plan_is_incomplete_and_stata_does_not_start(self):
        """CHANGED (2026-10-29): Stata did not start and saved nothing.
        It now saves the master alone, with health.dta left out."""
        self.assertEqual("assembled", self.result["status"])
        self.assertEqual([["health.dta", "no_join"]],
                         [[g["dataset"], g["status"]]
                          for g in self.result["no_join"]])
        self.assertEqual("saved", self.result["stata"]["status"])
        self.assertTrue(self.built["stata_runner"].codes)
        self.assertEqual([], self.result["steps"])
        self.assertTrue(self.result["saved"])

    def test_every_screen_and_file_names_it_with_the_reason(self):
        """CHANGED (2026-09-19, the duplicate step). The uniqueness table
        showed NO JOIN in its row. The joins now come after the
        uniqueness table and the duplicate step, so its row says the join
        comes after the duplicate step, and the joins table under the
        step "joins" shows NO JOIN, with the same reason under it."""
        ui = self.built["ui"].text()
        self.assertIn("health.dta | 0 | hhid line | after the duplicate "
                      "step", ui)
        self.assertIn("step: joins\ndataset name | join to the master\n"
                      "health.dta | NO JOIN", ui)
        # CHANGED (2026-10-29, a dataset with no join is left out). The
        # texts said "no join" and "the plan is incomplete"; they say
        # "left out" now, and Stata ran and saved the master alone.
        # CHANGED (2026-10-30, one flag line on the pilot screen). The line
        # read "has no join to the master, so it is left out: <reason>". The
        # pilot screen skips the line by its start "has no join to the
        # master: ", so the reason comes first now and "It is left out."
        # last.
        self.assertIn("health.dta has no join to the master: no join the "
                      "measurement accepts: hhid from persons.dta was "
                      "refused", ui)
        self.assertRegex(ui, r"health\.dta has no join to the master: .*\. "
                             r"It is left out\.")
        row = next(r for r in self.result["rows"]
                   if r["input"] == "health.dta")
        self.assertEqual("left out", row["operation"])
        shown = RecordingUI()
        assembly.render(self.result, shown)
        self.assertIn("Stata ran assembly.do and saved the assembled "
                      "dataset", shown.text())
        self.assertIn("- | left out | health.dta", shown.text())
        out = self.built["out"]
        plan_md = (out / assembly.MD_NAME).read_text()
        self.assertIn("**1 dataset(s) left out with no join: health.dta.**",
                      plan_md)
        self.assertIn("| - | `health.dta` | **NO JOIN, left out** |",
                      plan_md)
        self.assertIn("**NO JOIN**", (out / assembly.UNIQUE_ID_MD_NAME)
                      .read_text())
        text = Path(self.result["do_file"]).read_text()
        self.assertIn("* health.dta is left out: it has no join to the "
                      "master", text)
        self.assertIn(stata_run.FINAL_SAVE, text)
        self.assertNotIn("incomplete", plan_md + text)

    def test_the_board_row_says_incomplete(self):
        import run_harmonization_prep as prep  # noqa: PLC0415

        mark, finding = prep.assembly_row(self.result)
        self.assertEqual("review", mark)
        # CHANGED (2026-10-29): the finding started with "incomplete: 1
        # relevant dataset(s) have no join". Stata now saves the master
        # alone, and the finding names the dataset left out.
        self.assertTrue(finding.startswith(
            "0 step(s), master persons.dta; Stata saved"), finding)
        self.assertIn("1 dataset(s) left out with no join: health.dta",
                      finding)

    def test_the_prep_chat_sets_the_join_and_completes_the_plan(self):
        import prep_tools  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            built = run_prep(
                Path(tmp), jf.build_partial, jf.PARTIAL_ANSWER,
                lambda session: fakes.GreedySearch(session,
                                                   joins=self.WRONG))
            chat = prep_tools.PrepTools(built["survey"],
                                        metadata_dir=built["out"])
            refused = chat.run_assembly_do(confirm=Keyboard("yes"))
            keyboard = Keyboard("yes")
            screen = io.StringIO()
            with contextlib.redirect_stdout(screen):
                answer = chat.set_assembly_step(
                    "restore", "health.dta", key=["hhid", "pid"],
                    using_key=["hhid", "line"], confirm=keyboard)
                wrote = chat.write_assembly_do(confirm=Keyboard("yes"))
            blob = json.loads((built["out"] / assembly.JSON_NAME)
                              .read_text())
            text = (built["out"] / assembly.DO_NAME).read_text()
        # CHANGED (2026-10-29): run_assembly_do refused an incomplete
        # plan. It now runs the plan with health.dta left out, or says
        # that Stata is not on this machine.
        self.assertNotIn("incomplete", refused)
        self.assertTrue("Stata ran assembly.do" in refused
                        or "Stata was not found" in refused, refused)
        self.assertIn("changed:", answer)
        self.assertIn("hhid pid = hhid line", answer)
        self.assertEqual(1, len(keyboard.prompts))
        self.assertIn("every relevant dataset has a join", screen.getvalue())
        self.assertEqual([], blob["no_join"])
        self.assertEqual("planned", blob["status"])
        step = blob["steps"][0]
        self.assertEqual((["hhid", "pid"], ["hhid", "line"], "1:1"),
                         (step["left_key"], step["right_key"],
                          step["expected"]))
        self.assertEqual("1:1", step["join"]["cardinality"])
        self.assertEqual(90, step["join"]["measured"]["matched_rows_b"])
        self.assertIn("written", wrote)
        self.assertIn(stata_run.FINAL_SAVE, text)


# The one join the scripted agent offers health.dta: the same name, which
# the code refuses as m:m.
WRONG_JOIN = {"health.dta": [{"master_columns": ["hhid"],
                              "columns": ["hhid"],
                              "reason": "the same name"}]}
TestAUWithNoJoinMakesThePlanIncomplete.WRONG = WRONG_JOIN


# ---------------------------------------------------------------------------
# X datasets never enter the plan
# ---------------------------------------------------------------------------


def with_x(answer: dict, names: set[str]) -> dict:
    """The classification answer with ``names`` found not relevant."""
    answer = json.loads(json.dumps(answer))
    for entry in answer["datasets"]:
        if entry["file"] in names:
            entry["relevant"] = False
            entry["relevance_reason"] = ("No GLD variable can come from it, "
                                         "and no merge needs it.")
    return answer


class TestXDatasetsNeverEnterThePlan(unittest.TestCase):
    X = {"h_agri.dta", "p_income.dta"}

    def check(self, built):
        result = built["result"]
        inside = {step["input"] for step in result["steps"]}
        inside |= {gone["dataset"] for gone in result["no_join"]}
        self.assertFalse(self.X & inside)
        self.assertEqual(self.X, {g["dataset"]
                                  for g in result["not_relevant"]})
        self.assertEqual(sorted(set(jf.EIGHT) - self.X),
                         sorted(name for name, _, _, _ in merges(result)))
        session = built["session"]
        for name in self.X & set(session.datasets):
            self.assertFalse(session.needs_join(name))
            answer = session.dispatch("submit_join", {
                "dataset": "p_educ.dta", "master_columns": ["hhid"],
                "columns": ["hhid"], "from_dataset": name,
                "reason": "an X dataset may not bring a column"})
            self.assertIn("not relevant to GLD (X)", answer)

    def test_the_key_agent_never_sees_an_x_dataset(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = run_prep(Path(tmp), jf.build_eight,
                             with_x(jf.EIGHT_ANSWER, self.X),
                             lambda session: fakes.GreedySearch(session))
            self.check(built)
            self.assertFalse(self.X & set(built["session"].datasets))
            self.assertFalse(self.X & {k["dataset"]
                                       for k in built["result"]["keys"]})

    def test_a_session_that_holds_them_never_joins_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = run_prep(Path(tmp), jf.build_eight,
                             with_x(jf.EIGHT_ANSWER, self.X),
                             lambda session: fakes.GreedySearch(session),
                             all_names=True)
            self.check(built)
            self.assertEqual(self.X, self.X & set(built["session"].datasets))


# ---------------------------------------------------------------------------
# the boundary: no data value in any new text
# ---------------------------------------------------------------------------


class TestNoSentinelInAnyNewText(unittest.TestCase):
    """The sentinels sit in data cells of the masters. Every prompt, every
    focus and extra prompt, every tool answer, every report, assembly.do,
    every screen line, the consent box and the prep chat's answers are
    grepped for both."""

    def texts(self, built) -> list[str]:
        out = built["out"]
        runner = built["runner"]
        inner = getattr(runner, "inner", runner)
        found = list(getattr(runner, "turns", [])) + list(inner.turns)
        found += list(inner.answers)
        found += [path.read_text() for path in out.iterdir()
                  if path.is_file() and path.suffix in (".json", ".md",
                                                        ".do")]
        found += [built["ui"].text(), built["screen"]]
        return found

    def test_no_sentinel_anywhere(self):
        import prep_tools  # noqa: PLC0415
        import run_harmonization_prep as prep  # noqa: PLC0415

        texts: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            built = run_prep(root / "eight", jf.build_eight, jf.EIGHT_ANSWER,
                             lambda session: StuckOnOne(session,
                                                        "h_agri.dta"))
            texts += self.texts(built)
            built = run_prep(root / "partial", jf.build_partial,
                             jf.PARTIAL_ANSWER,
                             lambda session: fakes.GreedySearch(
                                 session, joins=WRONG_JOIN))
            texts += self.texts(built)
            self.assertIn("One more turn for health.dta", "\n".join(texts))
            chat = prep_tools.PrepTools(built["survey"],
                                        metadata_dir=built["out"])
            keyboard = Keyboard("yes")
            screen = io.StringIO()
            with contextlib.redirect_stdout(screen):
                texts.append(chat.read_assembly_plan())
                texts.append(chat.run_assembly_do(confirm=Keyboard("yes")))
                texts.append(chat.set_assembly_step(
                    "restore", "health.dta", key=["hhid", "pid"],
                    using_key=["hhid", "line"], confirm=keyboard))
            texts += keyboard.prompts + [screen.getvalue()]
            built = run_prep(root / "names", jf.build_names_differ,
                             jf.NAMES_ANSWER,
                             lambda session: fakes.GreedySearch(session))
            texts += self.texts(built)
        texts += prep.assembly_plan(enabled=True, explicit=False,
                                    backend="company", datasets=9,
                                    classified=True)[1]
        text = "\n".join(texts)
        self.assertIn("submit_join", text)
        self.assertIn("accepted the join", text)
        self.assertNotIn(jf.SENTINEL_TEXT, text)
        self.assertNotIn(str(jf.SENTINEL_NUMBER), text)


# ---------------------------------------------------------------------------
# real Stata: a master and three U datasets, end to end
# ---------------------------------------------------------------------------


class TestStataMergesEveryU(unittest.TestCase):
    """With real Stata, a master and three U datasets run end to end, and
    Stata saves Work/harmonization-prep/assembly/assembled.dta with every
    U dataset merged."""

    @needs_stata
    def test_stata_saves_the_assembled_dataset_with_every_u(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = run_prep(Path(tmp), jf.build_three, jf.THREE_ANSWER,
                             lambda session: fakes.GreedySearch(session),
                             stata="real", keeps=("1 3", "1 3", "1 3"))
            result = built["result"]
            self.assertEqual("assembled", result["status"],
                             result.get("errors"))
            self.assertEqual({"educ.dta", "housing.dta", "health.dta"},
                             {name for name, _, _, _ in merges(result)})
            saved = Path(result["saved"])
            self.assertEqual(("Work", "harmonization-prep", "assembly",
                              "assembled.dta"), saved.parts[-4:])
            self.assertTrue(saved.is_file())
            frame, _ = key_tools._read_dta(saved)
        self.assertEqual(90, len(frame))
        for column in ("age", "educy", "rooms", "sick"):
            self.assertIn(column, list(frame.columns))
        self.assertEqual(0, int(frame["educy"].isna().sum()))
        self.assertEqual(0, int(frame["rooms"].isna().sum()))
        self.assertEqual(0, int(frame["sick"].isna().sum()))
        self.assertNotIn("_merge", list(frame.columns))


if __name__ == "__main__":
    unittest.main()
