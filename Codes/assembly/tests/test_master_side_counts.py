"""The master side of a join is counted, and the session and the plan agree.

The checker found two defects in the placement of a join that takes its
master columns from another U dataset:

- a false m:m. The master lfs.dta keys a person on ea hhno mem_no, and
  educ.dta keys the same person on hhid line. The job file jobs.dta
  joins from educ.dta on hhid line, and submit_join measures it 1:m.
  The placement then asked whether the master's key, ea hhno mem_no,
  lies inside hhno mem_no. It does not, so the placement called the
  join m:m and wrote "the running master repeats hhid line". That was
  false: the master holds each hhno mem_no once, and the same plan
  merges educ.dta 1:1 on it. The lookup that joins from jobs.dta was
  left without a join too.
- two starts. The session's trial placement started from the master's
  key record, and build_plan started from the key after the appends.
  With the master in two quarter slices, the session accepted the job
  join and the plan refused it, so the model never got its extra turn.

Now, before any 1:m step, the placement counts the stack of the master
and its slices on the join's columns, in the running master's names.
After a 1:m step only the key rule decides, and the reason then says
that the plan cannot show that the running master is unique. The session
and the plan start from the same running master (assembly.appended_start).
The extra prompt names the accepted join that does not fit, and the
code never suggests a join that was refused or does not fit.

The prep chat's count walk (assembly.measure_plan) had the same kind of
defect after a 1:m step from a renamed dataset: it kept the running key
in that dataset's own names and called the next valid 1:m step m:m, so
the chat refused every change. It reads the key in the master's names
now.

No model and no network: a scripted agent (agent_fakes.GreedySearch)
and a scripted adapter stand in. Real Stata runs two tests, only when
it is installed. Every number in the fixtures is invented.
"""
from __future__ import annotations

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
import join_fixtures as jf  # noqa: E402
import key_agent  # noqa: E402
import key_columns as kc  # noqa: E402
import key_tools  # noqa: E402
import test_every_u_joins as every  # noqa: E402

needs_stata = every.needs_stata


def _variable(name: str, role: str, reason: str) -> dict:
    return {"variable": name, "role": role, "reason": reason}


def _join(left, right, reason, source=""):
    return {"master_columns": list(left), "columns": list(right),
            "reason": reason, **({"from_dataset": source} if source else {})}


_PERSON = [_variable("hhid", kc.HOUSEHOLD, "the label says household "
                     "identifier"),
           _variable("line", kc.PERSON_LINE, "the label says line number of "
                     "the person")]
_SLICE = [_variable("hhno", kc.HOUSEHOLD, "the label says household number"),
          _variable("mem_no", kc.PERSON_LINE, "the label says member number"),
          _variable("quarter", kc.PERIOD, "the label says quarter of the "
                    "interview")]
UNIVERSE = {
    "lfs.dta": [_variable("ea", kc.SAMPLING_UNIT, "the label says "
                          "enumeration area")] + _SLICE[:2],
    "lfs_q1.dta": list(_SLICE),
    "lfs_q2.dta": list(_SLICE),
    "educ.dta": list(_PERSON),
    "jobs.dta": _PERSON + [
        _variable("jobno", kc.INTERVIEW, "the label says job number"),
        _variable("occ", kc.OCCUPATION_CODE, "the label says occupation "
                  "code")],
    "train.dta": _PERSON + [
        _variable("trainno", kc.INTERVIEW, "the label says training "
                  "number")],
    "acts.dta": _PERSON + [
        _variable("jobno", kc.INTERVIEW, "the label says job number"),
        _variable("actno", kc.INTERVIEW, "the label says activity number")],
    "occ_codes.dta": [_variable("occ", kc.OCCUPATION_CODE, "the label says "
                                "occupation code")],
}
# The master's key is ea hhno mem_no, as in the checker's case.
ORDER = {"lfs.dta": ["ea", "hhno", "mem_no"],
         "lfs_q1.dta": ["hhno", "mem_no"], "lfs_q2.dta": ["hhno", "mem_no"],
         "educ.dta": ["hhid", "line"], "jobs.dta": ["hhid", "line", "jobno"],
         "train.dta": ["hhid", "line", "trainno"],
         "acts.dta": ["hhid", "line", "jobno", "actno"],
         "occ_codes.dta": ["occ"]}
FROM_EDUC = "the person, in the names of educ.dta"
JOINS = {
    "educ.dta": [_join(["hhno", "mem_no"], ["hhid", "line"],
                       "the same person under other names")],
    "jobs.dta": [_join(["hhid", "line"], ["hhid", "line"], FROM_EDUC,
                       "educ.dta")],
    "train.dta": [_join(["hhid", "line"], ["hhid", "line"], FROM_EDUC,
                        "educ.dta")],
    "acts.dta": [_join(["hhid", "line", "jobno"], ["hhid", "line", "jobno"],
                       "the job, in the names of jobs.dta", "jobs.dta")],
    "occ_codes.dta": [_join(["occ"], ["occ"], "the occupation code of each "
                            "job", "jobs.dta")],
}


def chain_agent(session, order=None):
    return fakes.GreedySearch(session, focused=True, universe=UNIVERSE,
                              order=order or ORDER, joins=JOINS)


def job_count() -> int:
    return sum(jf.chain_jobs(hhid, pid) for hhid, pid in jf._people())


def extra_prompt_of(built: dict, name: str) -> str:
    """The extra turn's prompt for one dataset."""
    found = [text for text in built["runner"].turns
             if text.startswith(f"One more turn for {name}.")]
    return found[-1] if found else ""


COUNTED = ("its join hhid line was measured 1:m against educ.dta, but the "
           "running master repeats hhid line (in the running master, hhno "
           "mem_no): a count of the rows of lfs_q1.dta and lfs_q2.dta "
           "together shows it, and jobs.dta repeats it too, so the join "
           "would be m:m and would invent rows")
BY_RULE = ("its join hhid line was measured 1:m against educ.dta, but the "
           "plan cannot show that the running master is unique on hhid line "
           "(in the running master, hhno mem_no) after jobs.dta joined 1:m: "
           "the running master then holds one row per row of jobs.dta, "
           "keyed on hhno mem_no jobno, which hhno mem_no does not cover. "
           "train.dta repeats hhid line, so the join could be m:m and would "
           "invent rows")
OLD_SUGGESTION = ("A suggestion from the code, not measured as a join yet: "
                  "hhid line, from educ.dta")


# ---------------------------------------------------------------------------
# (a) the checker's case: the job file joins 1:m from the person module
# ---------------------------------------------------------------------------


class TestAJobJoinFromThePersonModule(unittest.TestCase):
    """The master keys a person on ea hhno mem_no. jobs.dta joins from
    educ.dta on hhid line, which the merge of educ.dta renames to hhno
    mem_no. A count of lfs.dta shows that the master holds each hhno
    mem_no once, so the job join is 1:m, and the lookup joins after it."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = every.run_prep(Path(cls._tmp.name), jf.build_person_chain,
                                   jf.CHAIN_ANSWER, chain_agent)
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_every_u_merges_and_the_job_join_is_1_to_m(self):
        self.assertEqual([("educ.dta", ["hhno", "mem_no"], ["hhid", "line"],
                           "1:1"),
                          ("jobs.dta", ["hhno", "mem_no"], ["hhid", "line"],
                           "1:m"),
                          ("occ_codes.dta", ["occ"], ["occ"], "m:1")],
                         every.merges(self.result))
        self.assertEqual([], self.result["no_join"])
        self.assertEqual("planned", self.result["status"])
        self.assertEqual(["ea", "hhno", "mem_no"], self.result["master_key"])
        jobs = next(step for step in self.result["steps"]
                    if step["input"] == "jobs.dta")
        self.assertEqual("educ.dta", jobs["join"]["from_dataset"])
        self.assertEqual(["hhno", "mem_no"], jobs["join"]["running_columns"])
        # The session saw the same plan, so no turn was spent on a false
        # refusal, and no answer told the model the join does not fit.
        self.assertEqual([], self.result["agent"]["extra_turns"])
        placed, misfits = self.built["session"].placement()
        self.assertEqual({}, misfits)
        self.assertEqual([(step["input"], step["expected"])
                          for step in self.result["steps"]], placed)
        said = "\n".join(self.built["runner"].answers)
        self.assertNotIn("does not fit", said)
        self.assertNotIn("repeats hhid line", said)

    @needs_stata
    def test_real_stata_saves_one_row_per_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = every.run_prep(Path(tmp), jf.build_person_chain,
                                   jf.CHAIN_ANSWER, chain_agent,
                                   stata="real", keeps=("1 3",) * 3)
            result = built["result"]
            self.assertEqual("assembled", result["status"],
                             result.get("errors"))
            saved = Path(result["saved"])
            self.assertEqual(("Work", "harmonization-prep", "assembly",
                              "assembled.dta"), saved.parts[-4:])
            frame, _ = key_tools._read_dta(saved)
        self.assertEqual(jf.chain_rows(), len(frame))
        for column in ("educy", "jobno", "hours", "occ", "skill"):
            self.assertIn(column, list(frame.columns))
        self.assertEqual(0, int(frame["educy"].isna().sum()))
        self.assertEqual(job_count(), int(frame["hours"].notna().sum()))
        self.assertEqual(job_count(), int(frame["skill"].notna().sum()))
        self.assertNotIn("hhid", list(frame.columns))


# ---------------------------------------------------------------------------
# (b) the master in two quarter slices: the session and the plan agree
# ---------------------------------------------------------------------------


class TestTheQuarterSlicesStartTheSameMaster(unittest.TestCase):
    """The two quarters hold different households. The plan's running
    master after the appends is keyed hhno mem_no quarter, and a count of
    the two slices shows that it holds each hhno mem_no once. The session
    starts from the same master, so both place the job join 1:m."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = every.run_prep(Path(cls._tmp.name),
                                   jf.build_quarter_chain, jf.QUARTER_ANSWER,
                                   chain_agent)
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_plan_merges_the_job_file_after_the_appends(self):
        self.assertEqual("lfs_q1.dta", self.result["master"])
        self.assertEqual(["hhno", "mem_no", "quarter"],
                         self.result["append_key"])
        self.assertEqual([("append", "lfs_q2.dta"), ("merge", "educ.dta"),
                          ("merge", "jobs.dta")],
                         [(step["operation"], step["input"])
                          for step in self.result["steps"]])
        self.assertEqual([("educ.dta", ["hhno", "mem_no"], ["hhid", "line"],
                           "1:1"),
                          ("jobs.dta", ["hhno", "mem_no"], ["hhid", "line"],
                           "1:m")],
                         every.merges(self.result))
        self.assertEqual([], self.result["no_join"])
        self.assertEqual("planned", self.result["status"])
        self.assertEqual([], self.result["agent"]["extra_turns"])

    def test_the_session_starts_from_the_plans_master(self):
        session = self.built["session"]
        self.assertEqual((["hhno", "mem_no", "quarter"], True),
                         session.running_start())
        self.assertEqual(([("educ.dta", "1:1"), ("jobs.dta", "1:m")], {}),
                         session.placement())

    @needs_stata
    def test_real_stata_saves_one_row_per_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = every.run_prep(Path(tmp), jf.build_quarter_chain,
                                   jf.QUARTER_ANSWER, chain_agent,
                                   stata="real", keeps=("1 3",) * 2)
            result = built["result"]
            self.assertEqual("assembled", result["status"],
                             result.get("errors"))
            frame, _ = key_tools._read_dta(Path(result["saved"]))
        self.assertEqual(jf.chain_rows(), len(frame))
        self.assertEqual({1, 2}, set(frame["quarter"].astype(int)))
        self.assertEqual(0, int(frame["educy"].isna().sum()))
        self.assertEqual(job_count(), int(frame["hours"].notna().sum()))


# ---------------------------------------------------------------------------
# (c) the other direction: a join that is m:m is still refused
# ---------------------------------------------------------------------------


class TestTheSameHouseholdsInBothQuarters(unittest.TestCase):
    """Both quarters hold every person, so the appended master repeats
    hhno mem_no, and a count of the two slices shows it. The job join
    from educ.dta would be m:m. The session refuses it as the plan does,
    and jobs.dta gets its extra turn with the reason."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = every.run_prep(
            Path(cls._tmp.name),
            lambda root: jf.build_quarter_chain(root, same_households=True),
            jf.QUARTER_ANSWER, chain_agent, stata={})
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_job_join_is_refused_on_a_count(self):
        self.assertEqual([("educ.dta", ["hhno", "mem_no"], ["hhid", "line"],
                           "m:1")], every.merges(self.result))
        self.assertEqual([["jobs.dta", key_agent.JOIN_DOES_NOT_FIT]],
                         [[gone["dataset"], gone["status"]]
                          for gone in self.result["no_join"]])
        reason = self.result["no_join"][0]["reason"]
        self.assertEqual(COUNTED, reason)
        misfits = self.built["session"].placement()[1]
        self.assertEqual(reason, misfits["jobs.dta"]["reason"])
        # CHANGED (2026-10-29, a dataset with no join is left out). The
        # status was "incomplete", and Stata did not start. jobs.dta is
        # now left out with the same reason, and Stata runs the check run
        # of the others. This run types no keep rule, so nothing is saved.
        self.assertEqual("keep_not_chosen", self.result["status"])
        self.assertEqual("keep_not_chosen", self.result["stata"]["status"])
        self.assertTrue(self.built["stata_runner"].codes)

    def test_the_refused_dataset_gets_the_extra_turn_with_its_join(self):
        self.assertEqual(["jobs.dta"], self.result["agent"]["extra_turns"])
        extra = extra_prompt_of(self.built, "jobs.dta")
        self.assertIn("its accepted join, hhid line, from educ.dta, does not "
                      "fit the plan: " + COUNTED + ".", extra)
        self.assertNotIn("No join of it was submitted yet", extra)
        self.assertNotIn(OLD_SUGGESTION, extra)
        self.assertIn("The code has no new suggestion: its suggestion, hhid "
                      "line, from educ.dta, is a join already tried, and it "
                      "is the accepted join that does not fit.", extra)


class TestASecondRosterAfterA1ToMStep(unittest.TestCase):
    """train.dta joins from educ.dta on hhid line after jobs.dta joined
    1:m. The running master then holds one row per job, and only the key
    rule decides: the plan cannot show that it is unique on hhno mem_no.
    The join is refused, the reason says so and not "repeats", and
    train.dta gets its extra turn."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = every.run_prep(
            Path(cls._tmp.name),
            lambda root: jf.build_person_chain(root, second_roster=True),
            jf.SECOND_ROSTER_ANSWER, chain_agent, stata={})
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_it_is_refused_by_the_rule_and_the_reason_says_so(self):
        self.assertEqual([("educ.dta", ["hhno", "mem_no"], ["hhid", "line"],
                           "1:1"),
                          ("jobs.dta", ["hhno", "mem_no"], ["hhid", "line"],
                           "1:m"),
                          ("occ_codes.dta", ["occ"], ["occ"], "m:1")],
                         every.merges(self.result))
        self.assertEqual([["train.dta", key_agent.JOIN_DOES_NOT_FIT]],
                         [[gone["dataset"], gone["status"]]
                          for gone in self.result["no_join"]])
        reason = self.result["no_join"][0]["reason"]
        self.assertEqual(BY_RULE, reason)
        self.assertNotIn("the running master repeats", reason)
        self.assertEqual(reason, self.built["session"].placement()[1]
                         ["train.dta"]["reason"])
        # CHANGED (2026-10-29, a dataset with no join is left out). The
        # status was "incomplete", and Stata did not start. train.dta is
        # now left out, and Stata runs the check run of the others. This
        # run types no keep rule, so nothing is saved.
        self.assertEqual("keep_not_chosen", self.result["status"])
        self.assertTrue(self.built["stata_runner"].codes)

    def test_it_gets_the_extra_turn_with_its_accepted_join(self):
        self.assertEqual(["train.dta"], self.result["agent"]["extra_turns"])
        extra = extra_prompt_of(self.built, "train.dta")
        self.assertIn("One more turn for train.dta. Its share is spent, and "
                      "its accepted join, hhid line, from educ.dta, does not "
                      "fit the plan: " + BY_RULE + ".", extra)
        self.assertIn("No join of it was refused. The accepted join above is "
                      "the only join submitted for it.", extra)
        self.assertNotIn("No join of it was submitted yet", extra)
        self.assertNotIn(OLD_SUGGESTION, extra)


class TestTheReasonSaysWhatDecided(unittest.TestCase):
    """place_joins alone, with invented measurements. A lookup joins from
    a U dataset on vcode, a column no file of the stack holds, so no
    count decides before any 1:m step and the key rule does. The reason
    says that the plan cannot show uniqueness, and never "repeats"."""

    HHCHAR = {"from_dataset": "lfs.dta", "master_columns": ["hhno"],
              "columns": ["hh_code"], "cardinality": "m:1",
              "measured": {"unique_a": False, "unique_b": True}}
    VILLAGE = {"from_dataset": "hhchar.dta", "master_columns": ["vcode"],
               "columns": ["vcode"], "cardinality": "m:1",
               "measured": {"unique_a": False, "unique_b": False}}

    def place(self, stack, counts):
        return key_agent.place_joins(
            {"hhchar.dta": self.HHCHAR, "village.dta": self.VILLAGE}, {},
            stack, ["hhno", "mem_no"], True,
            stack_unique=lambda names: counts.get(tuple(names)))

    def test_no_count_means_the_plan_cannot_show_it(self):
        placed, misfits = self.place(["lfs.dta"], {("hhno",): False})
        self.assertEqual([("hhchar.dta", "m:1")], placed)
        self.assertEqual(
            "its join vcode was measured m:1 against hhchar.dta, but the "
            "plan cannot show that the running master is unique on vcode: "
            "no count of the rows of the master covers vcode, and the "
            "running master is keyed on hhno mem_no, which vcode does not "
            "cover. village.dta repeats vcode, so the join could be m:m and "
            "would invent rows", misfits["village.dta"]["reason"])

    def test_a_count_that_shows_uniqueness_places_the_join(self):
        # The other direction: when a count of the stack shows that the
        # running master holds each vcode once, the join is 1:m.
        placed, misfits = self.place(["lfs.dta"], {("hhno",): False,
                                                   ("vcode",): True})
        self.assertEqual({}, misfits)
        self.assertEqual([("hhchar.dta", "m:1"), ("village.dta", "1:m")],
                         placed)


# ---------------------------------------------------------------------------
# the suggestion never repeats a refused join
# ---------------------------------------------------------------------------


class TestTheSuggestionSkipsARefusedJoin(unittest.TestCase):
    """health.dta: the code suggests hhid from persons.dta, the scripted
    agent submits it, and submit_join refuses it as m:m. The extra turn
    does not suggest it again. Before the attempt, the suggestion is
    still offered: the filter removes only a join already tried. (The
    other text, "The code has no new suggestion", is tested with the
    quarter slices above.)"""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = every.run_prep(
            Path(cls._tmp.name), jf.build_partial, jf.PARTIAL_ANSWER,
            lambda session: fakes.GreedySearch(session,
                                               joins=every.WRONG_JOIN),
            stata={})
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_extra_turn_does_not_suggest_the_refused_join(self):
        """CHANGED (2026-09-19, the duplicate step). The suggestion reached
        the model in the answer to submit_key. The joins now come in their
        own phase after the duplicate step, so the answer to submit_key
        names no join, and the suggestion reaches the model in the prompt
        of the phase of the joins. The test reads the prompts and the
        answers before the extra turn."""
        suggested = ("A suggestion from the code, not measured as a join "
                     "yet: hhid, from persons.dta")
        answers = "\n".join(self.built["runner"].answers
                            + self.built["runner"].turns[:-1])
        self.assertIn(suggested, answers)
        extra = extra_prompt_of(self.built, "health.dta")
        self.assertIn("hhid from persons.dta was refused", extra)
        self.assertNotIn(suggested, extra)
        # The same-name suggestion was tried, so the code falls back to
        # its link finding, which here confirms nothing and says why.
        self.assertIn("The code suggests nothing: the code found no "
                      "confirmed link", extra)
        session = self.built["session"]
        self.assertNotIn("hhid, from persons.dta",
                         session.suggestion_text("health.dta"))


# ---------------------------------------------------------------------------
# the prep chat's count walk reads the key in the master's names
# ---------------------------------------------------------------------------


class TestTheChatWalkReadsTheRenamedKey(unittest.TestCase):
    """The master keys a person on hhno mem_no. jobs.dta joins 1:m from
    educ.dta, and acts.dta joins 1:m from jobs.dta on hhid line jobno,
    which the running master holds as hhno mem_no jobno. The count walk of
    the prep chat kept the running key in jobs.dta's names, hhid line
    jobno, called the acts.dta step m:m, and the chat refused every
    change."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        order = dict(ORDER, **{"lfs.dta": ["hhno", "mem_no"]})
        cls.built = every.run_prep(
            Path(cls._tmp.name),
            lambda root: jf.build_person_chain(root, activities=True),
            jf.ACTIVITY_ANSWER,
            lambda session: chain_agent(session, order))
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_count_walk_finds_no_m_to_m(self):
        self.assertEqual([("educ.dta", "1:1"), ("jobs.dta", "1:m"),
                          ("acts.dta", "1:m"), ("occ_codes.dta", "m:1")],
                         [(name, word) for name, _, _, word
                          in every.merges(self.result)])
        plan = json.loads(json.dumps(
            {name: self.result[name] for name in
             ("master", "master_key", "append_key", "steps")}))
        measured = assembly.measure_plan(plan, self.built["reader"],
                                         self.result["keys"])
        self.assertEqual({"m_to_m": [], "no_overlap": [], "broken": [],
                          "changed_expectations": []}, measured)


# ---------------------------------------------------------------------------
# the boundary: no data value in the new texts
# ---------------------------------------------------------------------------


class TestNoSentinelInTheNewTexts(unittest.TestCase):
    """The sentinels sit in data cells of the masters. The new reasons,
    the extra prompts and the suggestion text are names and counts only."""

    def test_no_sentinel_anywhere(self):
        texts: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, builder, answer in (
                    ("same", lambda r: jf.build_quarter_chain(
                        r, same_households=True), jf.QUARTER_ANSWER),
                    ("second", lambda r: jf.build_person_chain(
                        r, second_roster=True), jf.SECOND_ROSTER_ANSWER),
                    ("chain", jf.build_person_chain, jf.CHAIN_ANSWER)):
                built = every.run_prep(root / name, builder, answer,
                                       chain_agent)
                texts += list(built["runner"].turns)
                texts += list(built["runner"].answers)
                texts += [path.read_text() for path in built["out"].iterdir()
                          if path.is_file()
                          and path.suffix in (".json", ".md", ".do")]
                texts += [built["ui"].text(), built["screen"]]
        text = "\n".join(texts)
        for new in (COUNTED, BY_RULE, "The code has no new suggestion",
                    "its accepted join, hhid line, from educ.dta"):
            self.assertIn(new, text)
        self.assertNotIn(jf.SENTINEL_TEXT, text)
        self.assertNotIn(str(jf.SENTINEL_NUMBER), text)


if __name__ == "__main__":
    unittest.main()
