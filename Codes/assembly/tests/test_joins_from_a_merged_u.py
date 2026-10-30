"""A join that takes its master columns from another U dataset.

The key agent can join a U dataset on the columns of another U dataset
that the plan merges first, in that dataset's own names. The merge of
that dataset renames its join columns to the running master's names. The
plan and the placement must read the later join in those names:

- the owner's names: the master keys a person on hhno mem_no, the person
  module educ.dta on hhid line, and two household modules on hhid. The
  code suggests "hhid, from educ.dta". The merge of educ.dta renames
  hhid to hhno, so the household modules join on hhno = hhid. Before the
  fix the do-file said "merge m:1 hhid", and real Stata stopped with
  r(111), "variable hhid not found".
- the roster chain: a household master on hhid, a person roster on
  hh_code pid that joins 1:m on hhid = hh_code, and a job file that
  joins from the roster on hh_code pid. The running master holds hhid
  pid, so the job join is 1:m. Before the fix the placement compared the
  running key hhid pid with hh_code pid, called the join m:m, and the
  plan was incomplete with no join the agent could submit.
- the other direction: a join that names a column the merge of its
  source dataset drops does not fit. The plan is incomplete, the reason
  names the column, and Stata does not start.

The model's own words in a do-file comment are also tested here: a
relevance reason that holds "/*" cannot end assembly.do before the save.

No model and no network: a scripted agent (agent_fakes) and a scripted
adapter stand in. Real Stata runs three tests, only when it is
installed. Every number in the fixtures is invented.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
import pandas as pd  # noqa: E402
import pyreadstat  # noqa: E402
import stata_run  # noqa: E402
import test_every_u_joins as every  # noqa: E402

needs_stata = every.needs_stata


def _variable(name: str, role: str, reason: str) -> dict:
    return {"variable": name, "role": role, "reason": reason}


def _join(left, right, reason, source=""):
    return {"master_columns": list(left), "columns": list(right),
            "reason": reason, **({"from_dataset": source} if source else {})}


# The roster and the job file name the household hh_code, a name the
# careful universe does not read. The scripted agent names it by its
# label, as the model reads it.
ROSTER_UNIVERSE = {
    "persons.dta": [
        _variable("hh_code", kc.HOUSEHOLD, "the label says household code"),
        _variable("pid", kc.PERSON_LINE, "the label says person line number")],
    "jobs.dta": [
        _variable("hh_code", kc.HOUSEHOLD, "the label says household code"),
        _variable("pid", kc.PERSON_LINE, "the label says person line number"),
        _variable("jobno", kc.INTERVIEW, "the label says job record number")],
}
ROSTER_JOINS = {
    "persons.dta": [_join(["hhid"], ["hh_code"],
                          "hhid and hh_code both hold the household code")],
    "jobs.dta": [_join(["hh_code", "pid"], ["hh_code", "pid"],
                       "the person of the roster, in the roster's names",
                       "persons.dta")],
}
DROPPED_JOINS = {
    "educ.dta": [_join(["hhno", "mem_no"], ["hhid", "line"],
                       "the same person under other names")],
    "hh1.dta": [_join(["hhno"], ["hhno"],
                      "the household number of the older frame",
                      "educ.dta")],
}


def owner_agent(session):
    return fakes.GreedySearch(session, focused=True)


def roster_agent(session):
    return fakes.GreedySearch(session, focused=True,
                              universe=ROSTER_UNIVERSE, joins=ROSTER_JOINS)


def dropped_agent(session):
    return fakes.GreedySearch(session, focused=True,
                              order={"educ.dta": ["hhid", "line"]},
                              joins=DROPPED_JOINS)


def roster_rows() -> int:
    """The rows after both 1:m merges, with the keep rule 1 3: one row per
    job, and one row for a person with no job."""
    return sum(max(1, jf.roster_jobs(hhid, pid))
               for hhid, pid in jf.roster_people())


# ---------------------------------------------------------------------------
# the owner's names: the household modules join on hhno = hhid
# ---------------------------------------------------------------------------


class TestTheOwnersNamesJoinThroughTheRename(unittest.TestCase):
    """The builder's own scripted agent, GreedySearch(focused=True),
    submits the code's suggestion "hhid, from educ.dta" for each
    household module. The plan joins them on hhno = hhid."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = every.run_prep(Path(cls._tmp.name), jf.build_owner_names,
                                   jf.OWNER_ANSWER, owner_agent, stata={},
                                   keeps=("1 3",) * 3)
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_plan_joins_the_household_modules_on_hhno(self):
        # The case: the join names hhid of educ.dta, and the master holds
        # no hhid.
        joins = {k["dataset"]: k.get("join") for k in self.result["keys"]}
        self.assertEqual(["hhno", "mem_no"],
                         [k["key"] for k in self.result["keys"]
                          if k["dataset"] == "lfs.dta"][0])
        for name in ("hh1.dta", "hh2.dta"):
            with self.subTest(dataset=name):
                self.assertEqual(("educ.dta", ["hhid"], ["hhid"]),
                                 (joins[name]["from_dataset"],
                                  joins[name]["master_columns"],
                                  joins[name]["columns"]))
        self.assertEqual([("educ.dta", ["hhno", "mem_no"], ["hhid", "line"],
                           "1:1"),
                          ("hh1.dta", ["hhno"], ["hhid"], "m:1"),
                          ("hh2.dta", ["hhno"], ["hhid"], "m:1")],
                         every.merges(self.result))
        self.assertEqual([], self.result["no_join"])
        self.assertNotEqual("incomplete", self.result["status"])
        for step in self.result["steps"][1:]:
            with self.subTest(dataset=step["input"]):
                # The key record keeps the submitted join; the step says
                # the names the running master holds.
                self.assertEqual(["hhid"], step["join"]["master_columns"])
                self.assertEqual(["hhno"], step["join"]["running_columns"])
                # The counts are measured against the master's own hhno.
                self.assertEqual({"measured_between": "lfs.dta",
                                  "merge1": 0, "merge2": 0, "merge3": 90,
                                  "cardinality": "m:1"},
                                 step["expected_counts"])
        # The session's trial placement gives the same order and words.
        placed, misfits = self.built["session"].placement()
        self.assertEqual({}, misfits)
        self.assertEqual({"educ.dta": "1:1", "hh1.dta": "m:1",
                          "hh2.dta": "m:1"}, dict(placed))

    def test_the_do_file_merges_on_hhno_and_says_why(self):
        text = Path(self.result["do_file"]).read_text()
        self.assertEqual(2, text.count("merge m:1 hhno using"))
        self.assertNotIn("merge m:1 hhid using", text)
        self.assertEqual(2, text.count("rename hhid hhno"))
        self.assertIn("*   The join, submitted by the key agent: hhid, from "
                      "educ.dta. The merge of educ.dta renamed its hhid to "
                      "hhno, so this step joins on hhno = hhid.", text)
        plan_md = (self.built["out"] / assembly.MD_NAME).read_text()
        self.assertIn("The key is hhno in the running master and hhid in "
                      "hh1.dta: the merge of educ.dta renamed its hhid to "
                      "hhno.", plan_md)
        self.assertNotIn("hhno in educ.dta", plan_md)
        self.assertIn("from educ.dta; the merge of educ.dta renamed its "
                      "hhid to hhno", plan_md)

    @needs_stata
    def test_real_stata_saves_every_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = every.run_prep(Path(tmp), jf.build_owner_names,
                                   jf.OWNER_ANSWER, owner_agent,
                                   stata="real", keeps=("1 3",) * 3)
            result = built["result"]
            self.assertEqual("assembled", result["status"],
                             result.get("errors"))
            saved = Path(result["saved"])
            self.assertEqual(("Work", "harmonization-prep", "assembly",
                              "assembled.dta"), saved.parts[-4:])
            frame, _ = key_tools._read_dta(saved)
        self.assertEqual(90, len(frame))
        for column in ("educy", "rooms", "water"):
            with self.subTest(column=column):
                self.assertIn(column, list(frame.columns))
                self.assertEqual(0, int(frame[column].isna().sum()))
        self.assertNotIn("hhid", list(frame.columns))


# ---------------------------------------------------------------------------
# the roster chain: the job file joins 1:m on hhid pid = hh_code pid
# ---------------------------------------------------------------------------


class TestAJobJoinFromARenamedRoster(unittest.TestCase):
    """The job file joins from the person roster on hh_code pid. The merge
    of the roster renamed hh_code to hhid, and the running master holds
    one row per person on hhid pid, so the job join is 1:m."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = every.run_prep(Path(cls._tmp.name), jf.build_roster_chain,
                                   jf.ROSTER_ANSWER, roster_agent, stata={},
                                   keeps=("1 3",) * 2)
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_job_file_joins_1_to_m(self):
        self.assertEqual("hhm.dta", self.result["master"])
        self.assertEqual([("persons.dta", ["hhid"], ["hh_code"], "1:m"),
                          ("jobs.dta", ["hhid", "pid"], ["hh_code", "pid"],
                           "1:m")],
                         every.merges(self.result))
        self.assertEqual([], self.result["no_join"])
        self.assertNotEqual("incomplete", self.result["status"])
        jobs = self.result["steps"][-1]
        self.assertEqual("persons.dta", jobs["join"]["from_dataset"])
        self.assertEqual(["hhid", "pid"], jobs["join"]["running_columns"])

    def test_no_answer_told_the_model_the_join_does_not_fit(self):
        placed, misfits = self.built["session"].placement()
        self.assertEqual({}, misfits)
        self.assertEqual([("persons.dta", "1:m"), ("jobs.dta", "1:m")],
                         placed)
        said = "\n".join(self.built["runner"].answers)
        self.assertNotIn("jobs.dta does not fit", said)
        self.assertNotIn("m:m and would invent rows", said)

    def test_place_joins_reads_the_join_in_the_running_names(self):
        # The same placement, with the key records alone and no columns:
        # the join columns are translated all the same.
        keys = {k["dataset"]: k for k in self.result["keys"]}
        joins = {name: keys[name]["join"] for name in ("persons.dta",
                                                       "jobs.dta")}
        placed, misfits = key_agent.place_joins(
            joins, keys, ["hhm.dta"], ["hhid"], True)
        self.assertEqual({}, misfits)
        self.assertEqual([("persons.dta", "1:m"), ("jobs.dta", "1:m")],
                         placed)

    @needs_stata
    def test_real_stata_saves_one_row_per_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = every.run_prep(Path(tmp), jf.build_roster_chain,
                                   jf.ROSTER_ANSWER, roster_agent,
                                   stata="real", keeps=("1 3",) * 2)
            result = built["result"]
            self.assertEqual("assembled", result["status"],
                             result.get("errors"))
            frame, _ = key_tools._read_dta(Path(result["saved"]))
        self.assertEqual(roster_rows(), len(frame))
        for column in ("rooms", "age", "jobno", "hours"):
            self.assertIn(column, list(frame.columns))
        self.assertEqual(0, int(frame["age"].isna().sum()))
        self.assertNotIn("hh_code", list(frame.columns))


# ---------------------------------------------------------------------------
# the other direction: a column the running master does not hold
# ---------------------------------------------------------------------------


class TestAJoinOnADroppedColumnDoesNotFit(unittest.TestCase):
    """hh1.dta joins from educ.dta on hhno, educ.dta's household number
    of an older frame. The two files measure m:1. The merge of educ.dta
    renames hhid to hhno and drops its own hhno first, so the running
    master holds no hhno of educ.dta, and its hhno holds other codes.
    Before the fix the plan merged hh1.dta on the master's hhno, which
    shares no value with it."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = every.run_prep(Path(cls._tmp.name),
                                   jf.build_dropped_column,
                                   jf.DROPPED_ANSWER, dropped_agent,
                                   stata={})
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_plan_is_incomplete_and_names_the_column(self):
        # The case: submit_join accepts the join on the two files.
        join = {k["dataset"]: k.get("join")
                for k in self.result["keys"]}["hh1.dta"]
        self.assertEqual(("educ.dta", ["hhno"], "m:1"),
                         (join["from_dataset"], join["master_columns"],
                          join["cardinality"]))
        self.assertEqual([("educ.dta", ["hhno", "mem_no"],
                           ["hhid", "line"], "1:1")],
                         every.merges(self.result))
        # CHANGED (2026-10-29, a dataset with no join is left out). The
        # status was "incomplete", Stata did not start, and the do-file
        # saved nothing. hh1.dta is now left out with the same reason.
        # Stata runs the plan with educ.dta, and the keep question gets
        # no typed answer in this run, so nothing is saved.
        self.assertEqual("keep_not_chosen", self.result["status"])
        self.assertEqual([["hh1.dta", key_agent.JOIN_DOES_NOT_FIT]],
                         [[g["dataset"], g["status"]]
                          for g in self.result["no_join"]])
        reason = self.result["no_join"][0]["reason"]
        self.assertIn("the merge of educ.dta drops its column hhno, because "
                      "a join column of educ.dta takes the name hhno", reason)
        self.assertTrue(self.built["stata_runner"].codes)
        text = Path(self.result["do_file"]).read_text()
        self.assertNotIn("using hh1.dta", text)
        self.assertNotIn('"`path_in_stata\'/hh1.dta"', text)
        self.assertIn(stata_run.FINAL_SAVE, text)
        self.assertIn("* hh1.dta is left out: it has no join to the master",
                      text)

    def test_the_model_was_told_and_got_one_more_turn(self):
        self.assertEqual(["hh1.dta"], self.result["agent"]["extra_turns"])
        said = "\n".join(self.built["runner"].answers)
        self.assertIn("In the plan with the other joins, hh1.dta does not "
                      "fit: its join hhno takes hhno from educ.dta, but the "
                      "merge of educ.dta drops its column hhno", said)

    def test_the_plan_refuses_it_even_if_the_placement_lets_it_through(self):
        """The guard in build_plan: a placement without the columns does
        not see the drop, and build_plan still keeps the join out of the
        do-file."""
        real = key_agent.place_joins

        def without_columns(*args, **kwargs):
            kwargs.pop("columns", None)
            return real(*args, **kwargs)

        built = self.built
        records = dc.collect_facts(built["stata"])
        with mock.patch.object(key_agent, "place_joins", without_columns):
            plan = assembly.build_plan(built["classification"],
                                       self.result["keys"], records,
                                       built["reader"])
        self.assertEqual(["educ.dta"], [step["input"] for step
                                        in plan["steps"]])
        # CHANGED (2026-10-30, datasets left out with no join). The plan
        # said incomplete: true. hh1.dta is left out with no join, and the
        # plan no longer has the field incomplete.
        self.assertNotIn("incomplete", plan)
        gone = plan["no_join"][0]
        self.assertEqual(("hh1.dta", key_agent.JOIN_DOES_NOT_FIT),
                         (gone["dataset"], gone["status"]))
        self.assertIn("needs hhno, and the running master holds no such "
                      "column at this step", gone["reason"])


class TestNamesAfterAJoin(unittest.TestCase):
    """The one rename rule the placement, the plan and the do-file share."""

    def test_a_join_column_takes_the_masters_name(self):
        self.assertEqual({"hhid": "hhno", "line": "mem_no", "educy": "educy"},
                         key_agent.names_after_join(
                             ["hhid", "line", "educy"], ["hhno", "mem_no"],
                             ["hhid", "line"]))

    def test_a_column_that_has_the_masters_name_already_is_dropped(self):
        self.assertEqual({"hhid": "hhno", "line": "mem_no", "hhno": ""},
                         key_agent.names_after_join(
                             ["hhid", "line", "hhno"], ["hhno", "mem_no"],
                             ["hhid", "line"]))

        # merge_details writes the do-file's drop with the same rule.
        class Reader:
            def columns(self, name):
                return [("hhid", "int"), ("line", "int"), ("hhno", "int"),
                        ("educy", "int")]

        details = assembly.merge_details(Reader(), "educ.dta",
                                         ["hhno", "mem_no"],
                                         ["hhid", "line"], {})
        self.assertEqual(["hhno"], details["using_columns_dropped"])

    def test_the_same_names_change_nothing(self):
        # The common case must stay as it was: a join from another U
        # dataset on shared names reads the same names.
        held = {"educ.dta": key_agent.names_after_join(
            ["hhid", "pid", "educy"], ["hhid", "pid"], ["hhid", "pid"])}
        self.assertEqual(["hhid"], key_agent.running_names(
            {"from_dataset": "educ.dta", "master_columns": ["hhid"]}, held))
        self.assertEqual(["hhid"], key_agent.running_names(
            {"from_dataset": "persons.dta", "master_columns": ["hhid"]},
            held))


# ---------------------------------------------------------------------------
# the model's words cannot end assembly.do
# ---------------------------------------------------------------------------

COMMENT_MARKS = ("/*", "*/", "//")
# The model's words open a block comment and never close it, as in the
# checker's run: Stata then reads the rest of assembly.do as a comment.
X_REASON = ("It holds the interviewer's free text /* and no GLD variable "
            "comes from it, so no merge needs it.")
MARKS_REASON = ("It holds free text /* and no GLD variable, see the notes "
                "// of the field team */ so no merge needs it.")
LEFT_OUT_REASON = "an older plan /* left it out"


def with_notes(root: Path) -> Path:
    """build_three, and an X dataset of interviewer notes."""
    survey = jf.build_three(root)
    pyreadstat.write_dta(
        pd.DataFrame([{"hhid": hhid, "remark": f"r{hhid}"}
                      for hhid in range(jf.FIRST, jf.FIRST + jf.HOUSEHOLDS)]),
        str(jf.stata_dir(survey) / "notes.dta"),
        column_labels={"hhid": "Household identifier",
                       "remark": "Interviewer remark"})
    return survey


def notes_answer() -> dict:
    answer = json.loads(json.dumps(jf.THREE_ANSWER))
    answer["datasets"].append({
        "relevant": False, "relevance_reason": X_REASON,
        "file": "notes.dta", "classification": "other",
        "concepts": ["interviewer remarks"],
        "note": "One row per household."})
    return answer


class TestTheModelsWordsCannotEndTheDoFile(unittest.TestCase):
    """A relevance reason is the model's own words. Stata reads "/*" as the
    start of a block comment even on a line that starts with "*". Before
    the fix the X line wrote the reason as it was, and real Stata skipped
    the rest of assembly.do, the save included."""

    def plan(self) -> dict:
        return {"master": "persons.dta", "master_key": ["hhid", "pid"],
                "steps": [], "no_join": [],
                "left_out": [{"dataset": "old.dta", "status": "left_out",
                              "reason": LEFT_OUT_REASON}],
                "not_relevant": [{"dataset": "notes.dta",
                                  "reason": MARKS_REASON}]}

    def test_each_line_is_one_comment_without_a_mark(self):
        with tempfile.TemporaryDirectory() as tmp:
            save = Path(tmp) / "Work" / "harmonization-prep" / "assembly"
            text = assembly.do_file_text(self.plan(), Path(tmp) / "raw",
                                         save, "NOT_2026_LFS", stamp="-")
        lines = [line for line in text.splitlines()
                 if "notes.dta" in line or "old.dta" in line]
        self.assertEqual(2, len(lines))
        for line in lines:
            with self.subTest(line=line):
                self.assertTrue(line.startswith("* "))
                for mark in COMMENT_MARKS:
                    self.assertNotIn(mark, line)
        self.assertIn("free text / * and no GLD variable, see the notes / / "
                      "of the field team * / so", text)
        # The plan holds no step, so it saves nothing. The real Stata test
        # below proves that the save runs after such a line.
        self.assertIn("The plan holds no step", text)

    def test_a_plan_with_no_master_is_one_comment_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            save = Path(tmp) / "Work" / "harmonization-prep" / "assembly"
            plan = {"master": "", "reason": "no master /* here",
                    "not_relevant": [{"dataset": "notes.dta",
                                      "reason": X_REASON}]}
            text = assembly.do_file_text(plan, Path(tmp) / "raw", save,
                                         "NOT_2026_LFS", stamp="-")
        for line in text.splitlines():
            if "no master" in line or "notes.dta" in line:
                for mark in COMMENT_MARKS:
                    self.assertNotIn(mark, line)

    @needs_stata
    def test_real_stata_reads_to_the_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = every.run_prep(Path(tmp), with_notes, notes_answer(),
                                   lambda session: fakes.GreedySearch(
                                       session),
                                   stata="real", keeps=("1 3",) * 3)
            result = built["result"]
            self.assertEqual(["notes.dta"], [g["dataset"] for g
                                             in result["not_relevant"]])
            self.assertIn("/*", result["not_relevant"][0]["reason"])
            self.assertEqual("assembled", result["status"],
                             result.get("errors"))
            self.assertTrue(Path(result["saved"]).is_file())


# ---------------------------------------------------------------------------
# the boundary: no data value in the new texts
# ---------------------------------------------------------------------------


class TestNoSentinelInTheNewTexts(unittest.TestCase):
    """The sentinel sits in a data cell of each master. The answers, the
    reports, assembly.do and the screens of the three cases hold none."""

    def test_no_sentinel(self):
        texts: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, builder, answer, agent in (
                    ("owner", jf.build_owner_names, jf.OWNER_ANSWER,
                     owner_agent),
                    ("roster", jf.build_roster_chain, jf.ROSTER_ANSWER,
                     roster_agent),
                    ("dropped", jf.build_dropped_column, jf.DROPPED_ANSWER,
                     dropped_agent)):
                built = every.run_prep(root / name, builder, answer, agent,
                                       stata={}, keeps=("1 3",) * 3)
                runner = built["runner"]
                texts += list(runner.turns) + list(runner.answers)
                texts += [path.read_text() for path in built["out"].iterdir()
                          if path.is_file()
                          and path.suffix in (".json", ".md", ".do")]
                texts += [built["ui"].text(), built["screen"]]
        text = "\n".join(texts)
        self.assertIn("renamed its hhid to hhno", text)
        self.assertIn("drops its column hhno", text)
        self.assertNotIn(jf.SENTINEL_TEXT, text)


if __name__ == "__main__":
    unittest.main()
