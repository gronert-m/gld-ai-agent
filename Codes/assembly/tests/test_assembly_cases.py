"""The six assembly cases of the inspection of 2026-10-29, one small test
each. Every number is invented. The tests use no model and no network.

1. Exact copies go for free: the code drops them with drop_exact.
2. Rows that share a key and differ are left out of the merge, and the
   guard accepts the Stata lines that do it.
3. A dataset with no join no longer stops Stata.
4. The joins section shows the merge type that runs.
5. The rows check flags more rows than the master after the appends.
6. The uniqueness row says ok when the rules resolve every duplicate.

Tests 7 to 9 come from the checks of that fix. A job file stays at the
level of its jobs after one exact copy (7) and after add_sequence (8).
The plan counts a join again after it leaves repeated keys out (9). Tests
7 and 8 run real Stata when it is installed.

Tests 10 and 11 come from the checks of 2026-10-30. The board asks for a
review when the plan leaves keys out after add_sequence (10). The
do-file comments say what the agent found and what the code does (11).
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import assembly  # noqa: E402
import duplicate_agent as dup  # noqa: E402
import stata_run  # noqa: E402


class FrameReader:
    """A reader of frames in memory, with numeric storage types."""

    def __init__(self, frames: dict[str, pd.DataFrame]) -> None:
        self.frames = frames

    def frame(self, name: str) -> pd.DataFrame:
        return self.frames[name]

    def storage_type(self, name: str, column: str) -> str:
        return "long"


def step_result(name: str, key: list[str], frame: pd.DataFrame) -> dict:
    """The result of a duplicate step a person declined, for one dataset."""
    measured = dup.measure(frame, key)
    return dup.skipped_result(
        [{"dataset": name, "key": key, "rows": measured["rows"],
          "duplicates": measured["duplicates"],
          "duplicate_groups": measured["groups"]}],
        dup.DECLINED, "the duplicate step did not run (not confirmed)")


class TestTheSixCases(unittest.TestCase):

    def test_1_the_code_drops_exact_copies_with_no_model_call(self):
        frame = pd.DataFrame({"hhid": [1, 1, 2, 3, 3], "pid": [1, 1, 1, 1, 1],
                              "wage": [10.5, 10.5, 20.0, 30.0, 30.0]})
        found = step_result("p_labor.dta", ["hhid", "pid"], frame)
        dup.code_rules(found, FrameReader({"p_labor.dta": frame}))
        record = found["datasets"][0]
        self.assertEqual((dup.RESOLVED, True, dup.DECLINED),
                         (record["status"], record["by_code"],
                          record["step_status"]))
        self.assertEqual([{"rule": dup.DROP_EXACT}], record["rules"])
        self.assertEqual((2, 3, 0), (record["copies_dropped"],
                                     record["rows_after"],
                                     record["duplicates_after"]))
        self.assertIn("The code dropped 2 exact copies with no model call",
                      record["reason"])
        lines = dup.do_lines(dict(dup.plan_entry(record), n=1))
        self.assertIn("duplicates drop", lines)

    def test_2_rows_that_share_a_key_and_differ_are_left_out(self):
        frame = pd.DataFrame({"hhid": [1, 1, 2, 3, 3, 4],
                              "pid": [1, 1, 1, 1, 1, 1],
                              "wage": [10.5, 10.5, 20.0, 30.0, 31.0, 40.0]})
        found = step_result("p_labor.dta", ["hhid", "pid"], frame)
        dup.code_rules(found, FrameReader({"p_labor.dta": frame}),
                       leave_out=["p_labor.dta"])
        record = found["datasets"][0]
        self.assertEqual([{"rule": dup.DROP_EXACT},
                          {"rule": dup.LEAVE_OUT,
                           "columns": ["hhid", "pid"]}], record["rules"])
        self.assertEqual({"columns": ["hhid", "pid"], "keys": 1, "rows": 2},
                         dup.left_out_of(record))
        self.assertEqual((3, 0), (record["rows_after"],
                                  record["duplicates_after"]))
        lines = dup.do_lines(dict(dup.plan_entry(record), n=1))
        self.assertIn("duplicates tag hhid pid, generate(_dup_rep)", lines)
        self.assertIn("drop if _dup_rep > 0", lines)
        self.assertEqual([], dup.block_problems("\n".join(lines)))
        # Both directions: the same lines outside a block are refused, and
        # a frame whose every row repeats the key leaves nothing out.
        self.assertTrue(dup.block_problems(
            "duplicates tag hhid pid, generate(_dup_rep)"))
        self.assertFalse(dup.leaves_rows(frame.iloc[[0, 1, 3, 4]],
                                         ["hhid", "pid"]))

    def test_3_a_dataset_with_no_join_no_longer_stops_stata(self):
        plan = {"master": "persons.dta", "master_key": ["hhid", "pid"],
                "append_key": ["hhid", "pid"], "steps": [], "left_out": [],
                "no_join": [{"dataset": "p_labor.dta", "status": "no_join",
                             "reason": "no join the measurement accepts"}],
                "reason": "", "not_relevant": [],
                "shared_period_column": "", "period_order_read": True}
        self.assertTrue(assembly.saves_a_dataset(plan))
        self.assertFalse(assembly.one_dataset(plan))
        text = assembly.do_file_text(plan, Path("/srv/ZZZ/Data/Stata"),
                                     Path("/srv/ZZZ/Work/harmonization-prep"
                                          "/assembly"), "ZZZ_2026_LFS")
        self.assertIn("* This file leaves 1 dataset(s) out, because each has "
                      "no join to the master.", text)
        self.assertIn("* p_labor.dta is left out: it has no join to the "
                      "master", text)
        self.assertIn(stata_run.FINAL_SAVE, text)
        self.assertEqual("1 dataset(s) left out with no join: p_labor.dta",
                         assembly.needs_review(dict(plan, keys=[])))
        # The direction that must still stop: a master with no key.
        self.assertFalse(assembly.saves_a_dataset(
            dict(plan, master_key=[], reason="no key was found")))

    def test_4_the_joins_section_shows_the_merge_type_that_runs(self):
        plan = {"steps": [
            {"n": 1, "operation": "merge", "input": "jobs.dta",
             "expected": "1:m"},
            {"n": 2, "operation": "merge", "input": "educ.dta",
             "expected": "m:1"}], "no_join": []}
        record = {"dataset": "educ.dta", "position": "U",
                  "join": {"master_columns": ["hhid", "pid"],
                           "columns": ["hhid", "pid"], "cardinality": "1:1"}}
        self.assertEqual("hhid pid (m:1, measured 1:1, because step 1 "
                         "repeats rows of the master)",
                         assembly.join_cell(record, plan))
        # Without a plan, and for a join that runs as measured, the cell
        # is the measured join.
        self.assertEqual("hhid pid (1:1)", assembly.join_cell(record))
        jobs = {"dataset": "jobs.dta", "position": "U",
                "join": {"master_columns": ["hhid", "pid"],
                         "columns": ["hhid", "pid"], "cardinality": "1:m"}}
        self.assertEqual("hhid pid (1:m)", assembly.join_cell(jobs, plan))

    def test_5_more_rows_than_the_master_after_the_appends_is_flagged(self):
        plan = {"steps": [
            {"n": 1, "operation": "append", "input": "persons_q2.dta"},
            {"n": 2, "operation": "merge", "input": "p_educ.dta"},
            {"n": 3, "operation": "merge", "input": "p_labor.dta"}]}
        outcome = {"ok": True, "saves": True, "master_rows": 180,
                   "final": {"rows": 372, "columns": 20},
                   "keeps": {"2": [1, 3], "3": [1, 3]},
                   "steps": [{"n": 1, "added": 180, "rows": 360},
                             {"n": 2, "merge1": 0, "merge2": 0,
                              "merge3": 360, "rows": 360, "kept": 360},
                             {"n": 3, "merge1": 0, "merge2": 0,
                              "merge3": 372, "rows": 372, "kept": 372}]}
        self.assertEqual("assembled.dta has 372 rows, 12 more than the "
                         "master after the appends. Step 3 (p_labor.dta) "
                         "repeats rows of the master.",
                         assembly.extra_rows_sentence(plan, outcome))
        # Both directions: the same rows as the master is no flag, and a
        # check run that saves nothing is no flag either.
        same = dict(outcome, final={"rows": 360, "columns": 20})
        self.assertEqual("", assembly.extra_rows_sentence(plan, same))
        self.assertEqual("", assembly.extra_rows_sentence(
            plan, dict(outcome, saves=False)))

    def test_6_the_uniqueness_row_is_ok_when_the_rules_resolve_all(self):
        import run_harmonization_prep as prep  # noqa: PLC0415

        resolved = {"status": "resolved", "rules": [{"rule": "drop_exact"}],
                    "duplicates_after": 0}
        keys = [{"dataset": "persons.dta", "unique": True, "duplicates": 0},
                {"dataset": "p_labor.dta", "unique": False,
                 "duplicates": 10, "duplicate_resolution": resolved}]
        self.assertEqual(("ok", "2 dataset(s); 1 unique ID(s) confirmed; "
                                "10 duplicate case(s), all resolved by the "
                                "duplicate rules"),
                         prep.uniqueness_row({"keys": keys}))
        # Both directions: no rule, or keys left out of the merge, is
        # still a review.
        keys[1].pop("duplicate_resolution")
        self.assertEqual("review", prep.uniqueness_row({"keys": keys})[0])
        keys[1]["duplicate_resolution"] = dict(
            resolved, rules=[{"rule": "leave_out_repeated",
                              "columns": ["hhid", "pid"]}])
        self.assertEqual("review", prep.uniqueness_row({"keys": keys})[0])

    def test_7_a_job_file_with_one_exact_copy_keeps_every_job(self):
        """The finer level is read after the drop of the exact copies. The
        job file of the three-level survey keeps the second job of the
        first person of each household only: 40 jobs on hhid pid recordno,
        and one exact copy of a job. The copy goes, and every job stays:
        the merge is 1:m and nothing is left out. With the level read
        before the drop, the plan left the 10 persons with two jobs out."""
        import pyreadstat  # noqa: PLC0415
        import tempfile  # noqa: PLC0415

        import assembly_fixtures as fixtures  # noqa: PLC0415
        import key_tools  # noqa: PLC0415
        import test_assembly as ta  # noqa: PLC0415

        def with_a_copy(root: Path) -> Path:
            survey = fixtures.build_household_person_job(root)
            path = (survey / "HPJ_2026_LFS_V01_M" / "Data" / "Stata"
                    / "jobs.dta")
            jobs, meta = pyreadstat.read_dta(str(path))
            jobs = jobs[(jobs["recordno"] == 1) | (jobs["pid"] == 1)]
            jobs = pd.concat([jobs, jobs.iloc[[7]]], ignore_index=True)
            pyreadstat.write_dta(jobs, str(path), column_labels=dict(
                zip(meta.column_names, meta.column_labels)))
            return survey

        with tempfile.TemporaryDirectory() as tmp:
            result, _, _ = ta.assemble(
                Path(tmp), with_a_copy, "HPJ_2026_LFS_V01_M",
                fixtures.HOUSEHOLD_PERSON_JOB_ANSWER,
                stata="real" if ta.STATA else None,
                keeps=("1 2 3", "1 2 3"))
            jobs = next(s for s in result["steps"]
                        if s["input"] == "jobs.dta")
            entry = dup.entry_of(result, "jobs.dta")
            saved = (len(key_tools._read_dta(Path(result["saved"]))[0])
                     if ta.STATA else None)
        self.assertEqual(("1:m", ["hhid", "pid"]),
                         (jobs["expected"], jobs["key"]))
        self.assertEqual([{"rule": dup.DROP_EXACT}], entry["rules"])
        self.assertIsNone(dup.left_out_of(entry))
        self.assertNotIn("left out of the merge",
                         assembly.needs_review(result))
        if ta.STATA:
            self.assertEqual(40, saved)
        # Both directions on the rule itself: the job key after the drop
        # is a finer level, and a key that is not unique, a key that
        # holds dup_seq, or a key no longer than the join is not.
        join = ["hhid", "pid"]
        self.assertTrue(assembly.finer_level(
            {"unique": True, "key": ["hhid", "pid", "recordno"]}, join))
        self.assertFalse(assembly.finer_level(
            {"unique": False, "key": ["hhid", "pid", "recordno"]}, join))
        self.assertFalse(assembly.finer_level(
            {"unique": True, "key": ["hhid", "pid", dup.DUP_SEQ]}, join))
        self.assertFalse(assembly.finer_level(
            {"unique": True, "key": ["hhid", "pid"]}, join))
        # Two rules that leave rows out of one dataset: the counts are the
        # sums, and the sentence names both.
        two = {"rules": [{"rule": dup.LEAVE_OUT,
                          "columns": ["hhid", "pid", "recordno"]},
                         {"rule": dup.LEAVE_OUT, "columns": join}],
               "steps": [{"keys_dropped": 1, "rows_dropped": 2},
                         {"keys_dropped": 4, "rows_dropped": 8}]}
        left = dup.left_out_of(two)
        self.assertEqual((5, 10), (left["keys"], left["rows"]))
        self.assertIn("holds 1 value(s) of hhid pid recordno and 4 value(s) "
                      "of hhid pid with two or more different rows, 10 "
                      "row(s) in all", dup.repeated_keys_sentence(
                          "jobs.dta", left))

    def test_8_a_job_file_that_add_sequence_numbered_keeps_every_job(self):
        """The finer level is read on the key without dup_seq. The job file
        of test 7 holds a second, different row for one job of a person
        with one job, and the duplicate agent numbers the two rows with
        add_sequence. The key hhid pid recordno dup_seq is unique, and
        without dup_seq it is still longer than the join hhid pid. So the
        job file merges 1:m, nothing is left out, and Stata saves the 40
        jobs and the numbered row. With dup_seq read as the end of the
        level, the plan left every person with two rows out of the merge."""
        import contextlib  # noqa: PLC0415
        import io  # noqa: PLC0415
        import tempfile  # noqa: PLC0415

        import pyreadstat  # noqa: PLC0415

        import agent_fakes as fakes  # noqa: PLC0415
        import assembly_fixtures as fixtures  # noqa: PLC0415
        import dataset_classification as dc  # noqa: PLC0415
        import key_agent  # noqa: PLC0415
        import key_tools  # noqa: PLC0415
        import test_assembly as ta  # noqa: PLC0415

        script = {"jobs.dta": [("submit_rules", {
            "rules": [{"rule": dup.ADD_SEQUENCE}],
            "nature": "different people share the key",
            "reason": "the two rows of one job key give other wages"})]}
        with tempfile.TemporaryDirectory() as tmp:
            survey = fixtures.build_household_person_job(Path(tmp))
            stata_dir = survey / "HPJ_2026_LFS_V01_M" / "Data" / "Stata"
            path = stata_dir / "jobs.dta"
            jobs, meta = pyreadstat.read_dta(str(path))
            jobs = jobs[(jobs["recordno"] == 1) | (jobs["pid"] == 1)]
            other = jobs.iloc[[7]].copy()
            other["wage"] = other["wage"] + 500.0
            jobs = pd.concat([jobs, other], ignore_index=True)
            pyreadstat.write_dta(jobs, str(path), column_labels=dict(
                zip(meta.column_names, meta.column_labels)))
            out = Path(tmp) / "out"
            out.mkdir()
            records = dc.collect_facts(stata_dir)
            classification = dc.classify(
                survey.name, records, out,
                ta.FakeAdapter(fixtures.HOUSEHOLD_PERSON_JOB_ANSWER))
            reader = key_tools.DatasetReader(stata_dir)
            session = key_agent.KeySession(reader, reader.names())
            with contextlib.redirect_stdout(io.StringIO()):
                result = assembly.run(
                    survey.name, stata_dir, out, classification,
                    fakes.GreedySearch(session), records=records,
                    confirm=ta.Yes(), ask=ta.Typist("1 2 3", "1 2 3"),
                    stata=(stata_run.GuardedStata(survey, ta.STATA,
                                                  stata_dir=stata_dir)
                           if ta.STATA else None),
                    reader=reader, session=session, ui=ta.RecordingUI(),
                    duplicates=lambda s: fakes.ReadsTheDuplicates(
                        s, {}, script=script))
            step = next(s for s in result["steps"]
                        if s["input"] == "jobs.dta")
            entry = dup.entry_of(result, "jobs.dta")
            saved = (key_tools._read_dta(Path(result["saved"]))[0]
                     if ta.STATA else None)
        self.assertEqual(("1:m", ["hhid", "pid"]),
                         (step["expected"], step["key"]))
        self.assertEqual([{"rule": dup.ADD_SEQUENCE}], entry["rules"])
        self.assertIsNone(dup.left_out_of(entry))
        self.assertNotIn("left out of the merge",
                         assembly.needs_review(result))
        if ta.STATA:
            self.assertEqual(41, len(saved))
            self.assertFalse(saved.duplicated(
                ["hhid", "pid", "recordno", dup.DUP_SEQ]).any())
        # Both directions on the rule: a job key with dup_seq is a finer
        # level, and a person key with dup_seq is not.
        join = ["hhid", "pid"]
        self.assertTrue(assembly.finer_level(
            {"unique": True, "key": ["hhid", "pid", "recordno",
                                     dup.DUP_SEQ]}, join))
        self.assertFalse(assembly.finer_level(
            {"unique": True, "key": ["hhid", "pid", dup.DUP_SEQ]}, join))

    def test_9_the_plan_counts_a_join_again_after_it_leaves_keys_out(self):
        """The four-natures survey: different people share hhid pid round
        in people.dta, and the duplicate agent numbers them with
        add_sequence. The key agent measures the join 1:m, and the plan
        leaves the 3 repeated keys, 7 rows, out of the merge. The step's
        counts, the do-file comment and the joins table of the plan give
        the counts after that rule. Before, they gave the counts measured
        before the rule, with the dataset called unique."""
        import tempfile  # noqa: PLC0415

        import key_tools  # noqa: PLC0415
        import test_duplicate_step as tds  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            built = tds.run_four(Path(tmp))
            result = built["result"]
            reader = built["reader"]
            people = next(s for s in result["steps"]
                          if s["input"] == "people.dta")
            exact = next(s for s in result["steps"]
                         if s["input"] == "exact.dta")
            after = dup.ResolvedReader(reader, {
                entry["dataset"]: entry
                for entry in result["duplicate_rules"]})
            join = people["join"]
            again = key_tools.measure_link(
                after, join["master_side"], join["master_columns"],
                "people.dta", join["columns"])
            plan_text = (built["out"] / assembly.MD_NAME).read_text()
        now = join["measured"]
        self.assertEqual(("1:m", "1:1"), (join["cardinality"],
                                          people["expected"]))
        for field in ("rows_a", "rows_b", "distinct_b", "matched_rows_a",
                      "matched_rows_b", "unique_b"):
            self.assertEqual(again[field], now[field], field)
        before = join.get("measured_before") or {}
        self.assertEqual((before.get("rows_b", 0) - 7, ["people.dta"], True),
                         (now["rows_b"], join.get("left_out_first"),
                          join.get("recounted")))
        said = assembly.join_step_sentence(people)
        self.assertIn("It is 1:1 at this step, and it was measured 1:m "
                      "before the code left out the repeated keys of "
                      "people.dta. After that, the master side", said)
        self.assertIn(f"people.dta holds {now['rows_b']} row(s) with "
                      f"{now['distinct_b']}, unique", said)
        self.assertIn(f"{now['matched_rows_a']} of {now['rows_a']}; "
                      f"{now['matched_rows_b']} of {now['rows_b']}",
                      plan_text)
        # The other direction: a join with no key left out keeps its
        # measured counts and its words.
        self.assertNotIn("measured_before", exact["join"])
        self.assertNotIn("left out", assembly.join_step_sentence(exact))


def numbered_people() -> tuple[dict, pd.DataFrame]:
    """A module whose two rows of one key are two people. The agent's
    rule add_sequence numbers them, and the plan leaves that key out of
    the merge on hhid pid. Invented numbers."""
    frame = pd.DataFrame({"hhid": [1, 1, 2, 3], "pid": [1, 1, 1, 1],
                          "age": [30, 40, 20, 50]})
    found = dup.apply_rules(frame, ["hhid", "pid"],
                            [{"rule": dup.ADD_SEQUENCE}])
    entry = {"dataset": "p_labor.dta", "key": ["hhid", "pid"],
             "resolved_key": found["key"],
             "rules": [{"rule": dup.ADD_SEQUENCE}],
             "nature": "different people share the key",
             "reason": "two people", "steps": found["steps"], "rows": 4,
             "duplicates": 2, "duplicate_groups": 1, "rows_after": 4,
             "duplicates_after": 0,
             "columns": [{"name": c, "text": False} for c in frame]}
    return dup.with_leave_out(entry, "p_labor.dta", found["frame"],
                              ["hhid", "pid"]), entry


class TestTheFollowUps(unittest.TestCase):
    """The follow-ups of 2026-10-30 to the six cases. Invented numbers."""

    def test_10_the_board_names_the_keys_the_plan_leaves_out(self):
        import run_harmonization_prep as prep  # noqa: PLC0415

        planned, record = numbered_people()
        keys = [{"dataset": "persons.dta", "unique": True, "duplicates": 0},
                {"dataset": "p_labor.dta", "unique": False, "duplicates": 2,
                 "duplicate_resolution": dict(record, status="resolved")}]
        result = {"keys": keys,
                  "duplicates": {"datasets": [dict(record,
                                                   status="resolved")]},
                  "duplicate_rules": [dict(planned, n=1)]}
        self.assertEqual("review", prep.uniqueness_row(result)[0])
        self.assertEqual(("review", "1 dataset(s) with duplicates; 1 "
                                    "resolved by rules: p_labor.dta "
                                    "add_sequence; the code left out of the "
                                    "merge 1 key(s), 2 row(s), of "
                                    "p_labor.dta"),
                         prep.duplicates_row(result))
        # The other direction: when the plan leaves no key out, both rows
        # stay as they were.
        result["duplicate_rules"] = [dict(record, n=1)]
        self.assertEqual(("ok", "2 dataset(s); 1 unique ID(s) confirmed; 2 "
                                "duplicate case(s), all resolved by the "
                                "duplicate rules"),
                         prep.uniqueness_row(result))
        self.assertEqual(("ok", "1 dataset(s) with duplicates; 1 resolved by "
                                "rules: p_labor.dta add_sequence"),
                         prep.duplicates_row(result))

    def test_11_the_comments_say_what_was_found_and_what_the_code_does(self):
        planned, _ = numbered_people()
        self.assertEqual("different people share the key", planned["nature"])
        said = [line for line in dup.do_lines(dict(planned, n=1))
                if line.startswith("*")]
        self.assertIn("* In p_labor.dta the agent found: different people "
                      "share the key. Its rules keep the 2 rows of 1 value "
                      "of hhid pid, and a merge on hhid pid would repeat "
                      "rows of the master. We leave these 2 rows out of "
                      "this merge.", said)
        self.assertFalse(any("cannot tell" in line for line in said), said)
        # The code's own rules read as a harmonizer writes them.
        frame = pd.DataFrame({"hhid": [1, 1, 2, 3, 3], "pid": [1] * 5,
                              "wage": [10.5, 10.5, 20.0, 30.0, 31.0]})
        found = step_result("p_labor.dta", ["hhid", "pid"], frame)
        dup.code_rules(found, FrameReader({"p_labor.dta": frame}),
                       leave_out=["p_labor.dta"])
        said = [line for line in dup.do_lines(dict(
            dup.plan_entry(found["datasets"][0]), n=1)) if line.startswith("*")]
        self.assertEqual(["* p_labor.dta: drop the rows that are exact "
                          "copies.",
                          "* p_labor.dta has 1 value of hhid pid with two or "
                          "more different rows, 2 rows in all. We cannot "
                          "tell which row is right, so we leave them out of "
                          "this merge."], said)
        # A merge after a 1:m merge gives the reason for its type.
        plan = {"steps": [
            {"n": 1, "operation": "merge", "input": "jobs.dta",
             "expected": "1:m"},
            {"n": 2, "operation": "merge", "input": "educ.dta",
             "expected": "m:1", "key": ["hhid", "pid"],
             "join": {"master_columns": ["hhid", "pid"],
                      "columns": ["hhid", "pid"], "cardinality": "1:1"}}]}
        self.assertIn("It is m:1 at this step, and it was measured 1:1, "
                      "because step 1 repeats rows of the master.",
                      assembly.join_step_sentence(plan["steps"][1], plan))
        self.assertIn("It is m:1 at this step, and it was measured 1:1. ",
                      assembly.join_step_sentence(plan["steps"][1]))


if __name__ == "__main__":
    unittest.main()
