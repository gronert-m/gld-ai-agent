"""The rotation panel rule and its consumers (Added 2026-11-04).

Owner, 2026-11-03: "if the unique key includes month or wave or some time
component in its concatenation process, then its a rotation panel ... or
maybe its the case where there is only one pid but it is varying across
time ... if rotation panel, we need to code hhid and pid without the time
component." He ruled out a test of traits: "lets not complicate this".

The tests:

1. The 70 invented cases of the design and its check rounds
   (rotation_fixtures/rotation-panel-cases.json) give the expected verdict,
   parts, record key and flags, and each record passes the schema and the
   parts rule. The record key count equals an independent count.
2. One test for each verdict, and the open findings of check round 3 in
   both directions.
3. The record: the parts rule refuses a wrong record, and a wrong record is
   never written. The person's choice holds while the key stays.
4. The consumers: hsize, the head rule, the checker replay, the household
   checks, pid_unique with the record key, the two guards, the wave flag
   and the household tool group by the household of one period in a
   rotation panel, and by hhid otherwise.
5. Added (2026-11-04, check round 1 of the build): a rotation panel whose
   key has no household part groups hsize and the head by hhid and the
   time part too; the export restores the raw time part around the blocks
   that read it, and takes the time parts from the plan; pid_unique reads
   the time part as the rule does; the texts agree in number; a column
   that a caller changes in place gives a new assessment.
6. Added (2026-11-04, check round 2 of the build): a period with blank
   person lines only still counts, so the record passes its schema, also
   in a whole run; [t] keep on a key with no household part keeps the
   groups of each period; the texts name no internal verdict and no raw
   schema message; the wave card keeps a visit in the person key; the
   head label names the time part only in a rotation panel.
7. Added (2026-11-04, check round 4 of the build): a survey in progress
   through the front door. Every card of a kept hhid and pid shows the line
   of the earlier form: the keys card, and a reopen by number and by name.
   A skipped keys card and a keys card set to missing get the new form, and
   code writes the record. The hsize card names the time part in a
   rotation panel only.

Every column name and value is invented. No model call and no network call.
"""
from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer  # noqa: E402
import code_built  # noqa: E402
import code_cards  # noqa: E402
import constructions  # noqa: E402
import export_do  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import rotation_panel as rp  # noqa: E402
import template_adapter  # noqa: E402
from test_checker_layer import handler_result  # noqa: E402
from test_household_head import relationharm_recode  # noqa: E402
from test_hsize_count import context as hsize_context, count_proposal  # noqa: E402
import test_keys  # noqa: E402
from test_keys import master  # noqa: E402

CASES = json.loads((HERE / "rotation_fixtures" / "rotation-panel-cases.json")
                   .read_text(encoding="utf-8"))["cases"]
HQL = {"HH": "household", "QTR": "period", "LINE": "person line"}
PERSON_PERIOD = {"scope": {"row_unit": "person_period"}}


def frame(rows: list[tuple]) -> dict[str, list]:
    """Columns HH, QTR and LINE from rows (HH, QTR, LINE)."""
    return {"HH": [row[0] for row in rows], "QTR": [row[1] for row in rows],
            "LINE": [row[2] for row in rows]}


def record_of(key, roles, columns, listed=None, override=None):
    found = master(key, {**roles, **(listed or {})})
    for item in found["variables"]:
        item["in_selected_id"] = item["variable"] in key
    return rp.assess(found, columns, override=override, survey="INVENTED",
                     made_on="2026-11-04T00:00:00Z")


def independent_record_dups(columns, record):
    """The rows of the record key minus its distinct values, on every row
    with a complete key without its time parts (an independent count)."""
    parts = record["pid_parts"] or record["hhid_parts"]
    rows = len(next(iter(columns.values())))
    seen = []
    for row in range(rows):
        values = [columns[part][row] for part in parts]
        if any(value is None or value == "" for value in values):
            continue
        texts = []
        for part, value in zip(parts, values):
            width = max(len(constructions.key_part_text(v, part) or "")
                        for v in columns[part])
            text = constructions.key_part_text(value, part)
            texts.append(text.rjust(width, "0"))
        times = []
        for part in record["record_key"][1:]:
            value = columns[part][row]
            width = max(len(constructions.key_part_text(v, part) or "")
                        for v in columns[part])
            text = constructions.key_part_text(value, part)
            times.append(None if text is None else text.rjust(max(width, 1), "0"))
        seen.append((tuple(texts), tuple(times)))
    return len(seen) - len(set(seen))


class TheDesignCasesTests(unittest.TestCase):
    """The 70 invented cases of the design and its check rounds."""

    def test_every_case_gives_its_verdict_parts_and_record_key(self):
        self.assertEqual(70, len(CASES))
        for case in CASES:
            with self.subTest(case=case["name"]):
                if case["error"]:
                    with self.assertRaises(rp.KeyNotClear) as caught:
                        rp.assess(case["master"], case["columns"], override=case["override"])
                    self.assertEqual(case["error"], str(caught.exception))
                    continue
                record = rp.assess(case["master"], case["columns"],
                                   override=case["override"], survey="INVENTED")
                self.assertEqual([], rp.problems_of(record))
                self.assertEqual(case["verdict"], record["verdict"])
                self.assertEqual(case["record_key"], record["record_key"])
                for field, name in (("hhid", "hhid_parts"), ("pid", "pid_parts")):
                    if case[field] is not None:
                        self.assertEqual(case[field], record[name])
                codes = [flag["code"] for flag in record["flags"]]
                for code in case["flags"]:
                    self.assertIn(code, codes)
                for code in case["no_flags"]:
                    self.assertNotIn(code, codes)
                if record["pid_parts"] or record["hhid_parts"] and not record["person_lines"]:
                    self.assertEqual(independent_record_dups(case["columns"], record),
                                     record["measures"]["record_key_duplicate_rows"])

    def test_the_record_holds_no_text_value_of_the_data(self):
        for case in CASES:
            if case["error"]:
                continue
            record = rp.assess(case["master"], case["columns"], override=case["override"])
            text = json.dumps(record)
            names = set(case["columns"])
            for values in case["columns"].values():
                for value in values:
                    if isinstance(value, str) and len(value) > 2 and value not in names:
                        with self.subTest(case=case["name"], value=value):
                            self.assertNotIn(f'"{value}"', text)


class TheVerdictTests(unittest.TestCase):
    """One test for each verdict, in both directions."""

    def test_a_household_back_in_a_later_quarter_is_a_rotation_panel(self):
        record = record_of(["HH", "QTR", "LINE"], HQL,
                           frame([("H1", 1, 1), ("H1", 1, 2), ("H1", 2, 1), ("H2", 2, 1)]))
        self.assertEqual(("rotation_panel", ["HH"], ["HH", "LINE"], ["pid", "QTR"],
                          ["hhid", "QTR"]),
                         (record["verdict"], record["hhid_parts"], record["pid_parts"],
                          record["record_key"], record["household_grain"]))
        self.assertEqual((("QTR", 1),), rp.household_period(record))

    def test_each_household_in_one_quarter_does_not_need_the_quarter(self):
        record = record_of(["HH", "QTR", "LINE"], HQL,
                           frame([("H1", 1, 1), ("H1", 1, 2), ("H2", 2, 1)]))
        self.assertEqual(("time_part_not_needed", ["HH"], ["pid"], ["hhid"]),
                         (record["verdict"], record["hhid_parts"], record["record_key"],
                          record["household_grain"]))
        self.assertEqual((), rp.household_period(record))

    def test_one_quarter_is_a_single_period(self):
        record = record_of(["HH", "QTR", "LINE"], HQL,
                           frame([("H1", 3, 1), ("H2", 3, 1)]))
        self.assertEqual(("single_period", ["HH"]), (record["verdict"], record["hhid_parts"]))

    def test_no_time_role_keeps_the_key(self):
        record = record_of(["HH", "LINE"], {"HH": "household", "LINE": "person line"},
                           {"HH": ["H1", "H1"], "LINE": [1, 2]})
        self.assertEqual(("no_time_part", ["HH"], ["HH", "LINE"]),
                         (record["verdict"], record["hhid_parts"], record["pid_parts"]))

    def test_a_blank_person_line_does_not_hide_a_household_return(self):
        # Check round 3, blocking finding: H1 comes back in Q2 on a row with
        # a blank person line. The household return counts.
        columns = frame([("H1", 1, 1), ("H1", 1, 2), ("H1", 2, None), ("H2", 1, 1),
                         ("H2", 1, 2)])
        record = record_of(["HH", "QTR", "LINE"], HQL, columns)
        self.assertEqual(("rotation_panel", ["pid", "QTR"]),
                         (record["verdict"], record["record_key"]))
        self.assertEqual(1, record["measures"]["households_in_more_than_one_period"])
        # Added (2026-11-04, check round 2 of the build): Q2 has no row with
        # a person line, but the record counts two periods and passes its
        # schema, so code can write it.
        self.assertEqual(2, record["measures"]["periods"])
        self.assertEqual([], rp.problems_of(record))
        # The other direction: with no row of H1 in Q2, nothing comes back.
        record = record_of(["HH", "QTR", "LINE"], HQL,
                           {name: values[:2] + values[3:] for name, values in columns.items()})
        self.assertEqual("single_period", record["verdict"])

    def test_the_column_that_keeps_a_visit_whole_comes_first(self):
        # Check round 3, major finding: MONTH and VISIT both keep pid unique.
        # H1 answers visit 1 in the months 1 and 2, so MONTH splits the
        # visit. Code takes VISIT. The other direction: when MONTH keeps
        # every visit whole, code takes the role period (MONTH).
        listed = {"MONTH": "period", "VISIT": "visit"}
        roles = {"HH": "household", "LINE": "person line"}
        split = {"HH": ["H1", "H1", "H1", "H1"], "LINE": [1, 2, 1, 2],
                 "MONTH": [1, 2, 4, 4], "VISIT": [1, 1, 2, 2]}
        record = record_of(["HH", "LINE"], roles, split, listed)
        self.assertEqual(["pid", "VISIT"], record["record_key"])
        whole = {**split, "MONTH": [1, 1, 4, 4]}
        record = record_of(["HH", "LINE"], roles, whole, listed)
        self.assertEqual(["pid", "MONTH"], record["record_key"])

    def test_a_listed_time_column_gets_the_value_check_of_a_key_part(self):
        listed = {"HALFQ": "period"}
        roles = {"HH": "household", "LINE": "person line"}
        columns = {"HH": ["H1", "H1"], "LINE": [1, 1], "HALFQ": [1.5, 2.5]}
        record = record_of(["HH", "LINE"], roles, columns, listed)
        self.assertEqual("no_time_part", record["verdict"])
        self.assertIn("time_column_not_usable", [flag["code"] for flag in record["flags"]])
        # The other direction: whole numbers make it a time part.
        record = record_of(["HH", "LINE"], roles, {**columns, "HALFQ": [1, 2]}, listed)
        self.assertEqual(["pid", "HALFQ"], record["record_key"])

    def test_a_person_panel_on_a_file_with_no_time_column_is_a_flag(self):
        # Check round 3, minor finding: the record passes the schema, keeps
        # the verdict of code, and shows a flag.
        choice = rp.choice(rp.LEAVE_OUT, verdict=rp.ROTATION_PANEL)
        record = record_of(["HH", "LINE"], {"HH": "household", "LINE": "person line"},
                           {"HH": ["H1", "H2"], "LINE": [1, 1]}, override=choice)
        self.assertEqual([], rp.problems_of(record))
        self.assertEqual(("no_time_part", "person"), (record["verdict"], record["decider"]))
        self.assertIn("override_not_used", [flag["code"] for flag in record["flags"]])

    def test_the_person_keeps_the_time_part(self):
        columns = frame([("H1", 1, 1), ("H1", 2, 1)])
        record = record_of(["HH", "QTR", "LINE"], HQL, columns,
                           override=rp.choice(rp.KEEP))
        self.assertEqual((["HH", "QTR"], ["HH", "QTR", "LINE"], ["pid"], ["hhid"]),
                         (record["hhid_parts"], record["pid_parts"], record["record_key"],
                          record["household_grain"]))
        self.assertEqual([], rp.problems_of(record))
        plan = code_built.key_plan([master(["HH", "QTR", "LINE"], HQL)], columns,
                                   override=rp.choice(rp.KEEP))
        self.assertEqual((["HH", "QTR"], ()),
                         ([part.column for part in plan.hhid_parts], plan.household_period))


class TheRecordTests(unittest.TestCase):

    def good(self):
        return record_of(["HH", "QTR", "LINE"], HQL,
                         frame([("H1", 1, 1), ("H1", 2, 1), ("H2", 1, 1)]))

    def test_the_parts_rule_refuses_a_wrong_record(self):
        record = self.good()
        self.assertEqual([], rp.problems_of(record))
        wrong = {"hhid_parts": ["HH", "QTR"], "record_key": ["pid"],
                 "household_grain": ["hhid"], "time_parts": []}
        for field, value in wrong.items():
            with self.subTest(field=field):
                changed = {**copy.deepcopy(record), field: value}
                self.assertTrue(rp.problems_of(changed))
        repeated = copy.deepcopy(record)
        repeated["measures"]["record_key_duplicate_rows"] = 2
        self.assertTrue(rp.problems_of(repeated))

    def test_a_wrong_record_is_never_written(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with mock.patch("run_common._harmonization_root", return_value=root):
                path = rp.write_record(root, self.good())
                self.assertTrue(path.is_file())
                path.unlink()
                bad = {**self.good(), "record_key": ["pid"]}
                with self.assertRaises(rp.RotationPanelError):
                    rp.write_record(root, bad)
                self.assertFalse(path.exists())

    def test_the_choice_holds_while_the_key_stays(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with mock.patch("run_common._harmonization_root", return_value=root):
                record = record_of(["HH", "QTR", "LINE"], HQL,
                                   frame([("H1", 1, 1), ("H1", 2, 1)]),
                                   override=rp.choice(rp.KEEP))
                rp.write_record(root, record)
                found, dropped = rp.read_choice(root, master(["HH", "QTR", "LINE"], HQL))
                self.assertEqual((rp.KEEP, None), (found["time_part_in_ids"], dropped))
                # The other direction: a new key drops the choice with a flag.
                found, dropped = rp.read_choice(root, master(["HH", "LINE"], HQL))
                self.assertIsNone(found)
                self.assertIn("dropped your earlier choice", dropped)


# Invented households of a rotation panel: H1 is in Q1 and Q2 with two
# people each time, H2 in Q1 with three people. hhid has no time part.
HHID = ["H1", "H1", "H1", "H1", "H2", "H2", "H2"]
QTR = [1, 1, 2, 2, 1, 1, 1]
PERIOD = (("QTR", 1),)


class TheConsumerTests(unittest.TestCase):

    def test_hsize_counts_the_household_of_one_period(self):
        before = {"QTR": QTR, "x": [1] * 7}
        run = executor.execute_variable(count_proposal(), before,
                                        approved_columns={"hhid": HHID},
                                        household_period=PERIOD)
        self.assertEqual([2, 2, 2, 2, 3, 3, 3], run.result.after["hsize"])
        # The other direction: without the time parts, hhid alone merges the
        # quarters of H1.
        run = executor.execute_variable(count_proposal(), before,
                                        approved_columns={"hhid": HHID})
        self.assertEqual([4, 4, 4, 4, 3, 3, 3], run.result.after["hsize"])

    def test_the_checker_replays_hsize_with_the_household_of_one_period(self):
        values = [2, 2, 2, 2, 3, 3, 3]
        after = {"hhid": HHID, "QTR": QTR, "hsize": values}
        # The replay runs for an outside executor (checker_layer._mapping).
        ctx = hsize_context(7, approved_columns=["hhid"],
                            household_period=[{"column": "QTR", "width": 1}],
                            period_keys=["QTR"], outside_executor=True)
        report = checker_layer.check_result("hsize", {"QTR": QTR}, after,
                                            proposal=count_proposal(), context=ctx)
        found = {item["check"]: item for item in report["findings"]}
        self.assertEqual("pass", found["mapping"]["status"])
        self.assertEqual(3, found["household_size_consistency"]["metrics"]["sizes"]["households"])
        # The other direction: the sizes of hhid alone differ from the replay.
        report = checker_layer.check_result("hsize", {"QTR": QTR},
                                            {**after, "hsize": [4, 4, 4, 4, 3, 3, 3]},
                                            proposal=count_proposal(), context=ctx)
        found = {item["check"]: item for item in report["findings"]}
        self.assertNotEqual("pass", found["mapping"]["status"])

    def test_the_head_rule_ranks_each_period_alone(self):
        source = {"rel": [1, 2, 1, 2, 3, 1, 2], "QTR": QTR}
        approved = {"hhid": HHID, "pid": ["H1-1", "H1-2", "H1-1", "H1-2", "H2-1", "H2-2",
                                          "H2-3"],
                    "male": [1, 0, 1, 0, 1, 1, 0], "age": [40, 38, 41, 39, 70, 45, 44]}
        run = executor.execute_variable(relationharm_recode(), source,
                                        approved_columns=approved,
                                        household_period=PERIOD)
        self.assertEqual([1, 2, 1, 2, 3, 1, 2], run.result.after["relationharm"])
        self.assertEqual(0, run.display["household_head"]["heads_to_other"])
        # household-heads.csv lists the key that the rule grouped by.
        # The other direction: by hhid alone H1 has two heads, so the younger
        # head of Q1 gets the code 5.
        run = executor.execute_variable(relationharm_recode(), source,
                                        approved_columns=approved)
        self.assertEqual(5, run.result.after["relationharm"][0])

    def test_the_household_list_agrees_with_the_head_counts(self):
        # Probe 2 of the design: one hhid with no relationharm value in two
        # quarters is two households of one period. The rows of
        # household-heads.csv hold the key that the rule grouped by, so
        # their counts equal the head counts of the result.
        source = {"rel": [None, None, None, None, 1, 2, 3], "QTR": QTR}
        approved = {"hhid": HHID, "pid": ["H1-1", "H1-2", "H1-1", "H1-2", "H2-1", "H2-2",
                                          "H2-3"],
                    "male": [1, 0, 1, 0, 1, 1, 0], "age": [40, 38, 41, 39, 70, 45, 44]}
        run = executor.execute_variable(relationharm_recode(), source,
                                        approved_columns=approved,
                                        household_period=PERIOD)
        heads = run.display["household_head"]
        listed = checker_layer.household_list_counts(run.display["household_list"])
        self.assertEqual(2, heads["no_relationship_households"])
        for name, count in listed.items():
            self.assertEqual(heads[name], count, name)

    def test_pid_unique_counts_pid_and_the_time_part(self):
        columns = {"QTR": QTR}
        pids = ["H1-1", "H1-2", "H1-1", "H1-2", "H2-1", "H2-2", "H2-3"]
        ctx = {"unique_pid": True, "record_key": ["pid", "QTR"], "person_keys": ["QTR"],
               "household_keys": ["QTR"]}
        found = {item["check"]: item for item in handler_result(
            "pid", "ids_panel", {**columns, "pid": pids}, ctx=ctx)["findings"]}
        self.assertEqual("pass", found["pid_unique"]["status"])
        self.assertEqual("pid and QTR identify one person record.",
                         found["pid_unique"]["message"])
        # The other direction: a pid that repeats inside one quarter.
        repeated = ["H1-1", "H1-1", "H1-1", "H1-2", "H2-1", "H2-2", "H2-3"]
        found = {item["check"]: item for item in handler_result(
            "pid", "ids_panel", {**columns, "pid": repeated}, ctx=ctx)["findings"]}
        self.assertEqual(("review", 1), (found["pid_unique"]["status"],
                                       found["pid_unique"]["metrics"]["affected_rows"]))

    def test_the_two_guards_give_review(self):
        # A person-period file with no time key: review, and [a] stays open.
        ctx = {"person_keys": ["HH"], "period_keys": []}
        result = handler_result("pid", "ids_panel", {"HH": ["a", "b"], "pid": ["1", "2"]},
                                ctx=ctx, p=PERSON_PERIOD)
        found = {item["check"]: item for item in result["findings"]}
        self.assertEqual("review", found["panel_time_key"]["status"])
        # The other direction: with a visit in the time keys, no guard line.
        ctx = {"person_keys": ["HH", "VISIT"], "period_keys": ["VISIT"]}
        result = handler_result("pid", "ids_panel",
                                {"HH": ["a", "a"], "VISIT": [1, 2], "pid": ["1", "1"]},
                                ctx=ctx, p=PERSON_PERIOD)
        self.assertNotIn("panel_time_key", {item["check"] for item in result["findings"]})

    def test_the_wave_card_flags_a_wave_that_repeats_with_pid(self):
        columns = {"HH": ["H1", "H1", "H2"], "QTR": [1, 2, 1], "LINE": [1, 1, 1]}
        ctx = {"person_keys": ["HH", "QTR", "LINE"], "period_keys": ["QTR"],
               "panel_time_parts": ["QTR"]}
        found = {item["check"]: item for item in handler_result(
            "wave", "ids_panel", {**columns, "wave": ["Q1", "Q1", "Q1"]}, ctx=ctx)["findings"]}
        self.assertEqual(("review", 1), (found["wave_panel_key"]["status"],
                                       found["wave_panel_key"]["metrics"]["affected_rows"]))
        self.assertIn("wave must come from QTR", found["wave_panel_key"]["message"])
        # The other direction: a wave from the quarter passes.
        found = {item["check"]: item for item in handler_result(
            "wave", "ids_panel", {**columns, "wave": ["Q1", "Q2", "Q1"]}, ctx=ctx)["findings"]}
        self.assertEqual("pass", found["wave_panel_key"]["status"])
        # A file that is not a panel gives no line.
        found = handler_result("wave", "ids_panel", {**columns, "wave": ["Q1", "Q1", "Q1"]},
                               ctx={**ctx, "panel_time_parts": []})["findings"]
        self.assertNotIn("wave_panel_key", {item["check"] for item in found})

    def test_the_household_period_key_never_merges_two_hhid_values(self):
        keys = constructions.household_period_key(
            ["1-1", "11", "", "2"], {"QTR": [1, 1, 1, None]}, [("QTR", 2)])
        self.assertEqual(["1-1-01", "11-01", None, None], keys)

    def test_the_plan_gives_the_household_period_to_hsize_and_relationharm(self):
        columns = frame([("H1", 1, 1), ("H1", 2, 1), ("H2", 1, 1)])
        with mock.patch.object(code_built, "findings_masters",
                               return_value=[master(["HH", "QTR", "LINE"], HQL)]), \
                mock.patch.object(rp, "read_record", return_value=None):
            for variable in ("hsize", "relationharm"):
                self.assertEqual((("QTR", 1),), code_built.household_period_for(
                    Path("INVENTED"), variable, columns))
            self.assertEqual((), code_built.household_period_for(Path("INVENTED"), "age",
                                                                  columns))
            # The other direction: a file that is not a panel gives ().
            plain = frame([("H1", 1, 1), ("H2", 2, 1)])
            self.assertEqual((), code_built.household_period_for(Path("INVENTED"), "hsize",
                                                                  plain))


# Added (2026-11-04, check round 1 of the build). The lead's decision 10: a
# key of a person id and a quarter, with no household part. Person 11 is in
# Q1 and Q2. The model hhid puts 11 and 12 in one household M1.
PID_QTR = {"PID": "person line", "QTR": "period"}
PID_COLUMNS = {"PID": [11, 12, 11, 13], "QTR": [1, 1, 2, 2]}


class TheKeyWithNoHouseholdPartTests(unittest.TestCase):

    def test_hsize_groups_a_model_hhid_by_the_quarter(self):
        record = record_of(["PID", "QTR"], PID_QTR, PID_COLUMNS)
        self.assertEqual(("rotation_panel", [], ["PID"], ["pid", "QTR"], ["hhid", "QTR"]),
                         (record["verdict"], record["hhid_parts"], record["pid_parts"],
                          record["record_key"], record["household_grain"]))
        self.assertEqual([], rp.problems_of(record))
        self.assertEqual((("QTR", 1),), rp.household_period(record))
        plan = code_built.key_plan([master(["PID", "QTR"], PID_QTR)], PID_COLUMNS)
        self.assertEqual((False, (("QTR", 1),)), (plan.has_household, plan.household_period))
        before = {"QTR": PID_COLUMNS["QTR"], "x": [1] * 4}
        for hhid in (["M1", "M1", "M1", "M2"], ["M1-1", "M1-1", "M1-2", "M2-2"]):
            with self.subTest(hhid=hhid):
                # A model hhid with or without the quarter gives the same groups.
                run = executor.execute_variable(count_proposal(), before,
                                                approved_columns={"hhid": hhid},
                                                household_period=plan.household_period)
                self.assertEqual([2, 2, 1, 1], run.result.after["hsize"])
        # The other direction: hhid alone merges the quarters of M1.
        run = executor.execute_variable(count_proposal(), before,
                                        approved_columns={"hhid": ["M1", "M1", "M1", "M2"]})
        self.assertEqual([3, 3, 3, 1], run.result.after["hsize"])

    def test_the_head_rule_ranks_each_quarter_of_a_model_hhid(self):
        plan = code_built.key_plan([master(["PID", "QTR"], PID_QTR)], PID_COLUMNS)
        source = {"rel": [1, 2, 1, 1], "QTR": PID_COLUMNS["QTR"]}
        approved = {"hhid": ["M1", "M1", "M1", "M2"], "pid": ["11", "12", "11", "13"],
                    "male": [1, 0, 1, 0], "age": [40, 38, 41, 30]}
        run = executor.execute_variable(relationharm_recode(), source,
                                        approved_columns=approved,
                                        household_period=plan.household_period)
        self.assertEqual([1, 2, 1, 1], run.result.after["relationharm"])
        # The other direction: by hhid alone M1 has two heads.
        run = executor.execute_variable(relationharm_recode(), source,
                                        approved_columns=approved)
        self.assertNotEqual([1, 2, 1, 1], run.result.after["relationharm"])

    def test_the_parts_rule_refuses_the_grain_of_hhid_alone(self):
        record = record_of(["PID", "QTR"], PID_QTR, PID_COLUMNS)
        for wrong in ([], ["hhid"]):
            with self.subTest(grain=wrong):
                self.assertTrue(rp.problems_of({**copy.deepcopy(record),
                                                "household_grain": wrong}))

    def test_a_key_with_no_household_part_that_is_no_panel_has_no_grain(self):
        columns = {"PID": [11, 12, 13], "QTR": [1, 1, 2]}
        record = record_of(["PID", "QTR"], PID_QTR, columns)
        self.assertEqual(("time_part_not_needed", [], ()),
                         (record["verdict"], record["household_grain"],
                          rp.household_period(record)))
        self.assertEqual([], rp.problems_of(record))

    def test_the_run_gives_hsize_the_quarter(self):
        with mock.patch.object(code_built, "findings_masters",
                               return_value=[master(["PID", "QTR"], PID_QTR)]), \
                mock.patch.object(rp, "read_record", return_value=None):
            for variable in ("hsize", "relationharm", "pid"):
                with self.subTest(variable=variable):
                    self.assertEqual((("QTR", 1),), code_built.render_period_for(
                        Path("INVENTED-NO-HOUSEHOLD"), variable, PID_COLUMNS))


class TheRunOfAKeyWithNoHouseholdPartTests(test_keys.KeysRunCase):
    """The whole run writes the record of a rotation panel whose key has no
    household part, and hsize gets the quarter (the lead's decision 10).
    Invented person 1 is in the quarters 1 and 2."""

    quarter = [1, 2, 1, 1]
    extra = {"PERS": [1, 1, 2, 3]}

    def test_the_record_and_hsize_get_the_quarter(self):
        import section_run  # noqa: PLC0415

        self.findings(master(["PERS", "quarter"], {"PERS": "person line",
                                                  "quarter": "period"}))
        code, lines = self.sur("k", "k", "k", "k", *test_keys.AFTER)
        self.assertEqual(0, code, "\n".join(lines))
        record = json.loads((self.work / rp.RECORD_FILE).read_text())
        self.assertEqual(("rotation_panel", [], ["PERS"], ["pid", "quarter"],
                          ["hhid", "quarter"]),
                         (record["verdict"], record["hhid_parts"], record["pid_parts"],
                          record["record_key"], record["household_grain"]))
        self.assertEqual([], rp.problems_of(record))
        before = section_run.run_common._load_columns(
            section_run._load_or_build_payload(self.survey, section="DEM"))
        self.assertEqual((("quarter", 1),),
                         code_built.household_period_for(self.survey, "hsize", before))
        self.assertIn("household key = hhid-quarter (for hsize and the head)",
                      "\n".join(lines))


def flag_texts(record, code):
    return [flag["text"] for flag in record["flags"] if flag["code"] == code]


class TheTextTests(unittest.TestCase):
    """Added (2026-11-04, check round 1 of the build): every sentence has a
    subject, and the verbs agree in number."""

    def test_a_flag_names_the_column_that_fails_the_value_check(self):
        roles = {"HH": "household", "LINE": "person line"}
        columns = {"HH": [1, 2], "LINE": [1, 1], "HALF": [1.5, 2.0],
                   "WIDE": ["x" * 40, "y"]}
        record = record_of(["HH", "LINE"], roles, columns,
                           {"HALF": "period", "WIDE": "visit"})
        texts = " ".join(flag_texts(record, "time_column_not_usable"))
        self.assertIn("Prep listed HALF with a time role, but HALF holds a number that "
                      "is not a whole number", texts)
        self.assertIn("Prep listed WIDE with a time role, but WIDE is wider than 32 "
                      "characters.", texts)
        self.assertIn("code cannot read HALF and WIDE as a time part", record["reason"])
        # The other direction: with no listed column, the reason says so.
        record = record_of(["HH", "LINE"], roles, {"HH": [1, 2], "LINE": [1, 1]})
        self.assertIn("listed no time column outside the key", record["reason"])

    def test_the_blank_rows_flag_agrees_with_its_count(self):
        one = record_of(["HH", "QTR", "LINE"], HQL,
                        frame([("H1", 1, 1), ("H1", 2, 1), ("H2", 1, 1), ("H2", 1, None)]))
        self.assertEqual(["1 row with a blank household part or person line has no pid. "
                          "Code leaves it out of the counts of the person keys."],
                         flag_texts(one, "blank_key_rows"))
        two = record_of(["HH", "QTR", "LINE"], HQL,
                        frame([("H1", 1, 1), ("H1", 2, 1), ("H2", 1, None),
                               ("H3", 1, None)]))
        self.assertEqual(["2 rows with a blank household part or person line have no "
                          "pid. Code leaves them out of the counts of the person keys."],
                         flag_texts(two, "blank_key_rows"))
        self.assertIn("1 of 2 person keys without QTR appears in more than one period",
                      one["reason"])

    def test_the_flag_of_two_time_parts_needs_them_in_the_record_key(self):
        key = ["HH", "QTR", "MONTH", "LINE"]
        roles = {**HQL, "MONTH": "period"}
        columns = {"HH": [1, 1], "QTR": [1, 2], "MONTH": [1, 4], "LINE": [1, 1]}
        record = record_of(key, roles, columns)
        self.assertIn("two_time_parts", [flag["code"] for flag in record["flags"]])
        # The other direction: after [t] keep, the record key is pid alone.
        record = record_of(key, roles, columns, override=rp.choice(rp.KEEP))
        self.assertEqual(["pid"], record["record_key"])
        self.assertNotIn("two_time_parts", [flag["code"] for flag in record["flags"]])

    def panel_text(self, key, roles, columns, listed=None):
        record = record_of(key, roles, columns, listed)
        lines = code_cards.panel_lines(plan_page.Screen(say=lambda _text: None),
                                       code_built.panel_fields(record))
        return " ".join(" ".join(lines).split())

    def test_the_panel_block_agrees_with_the_number_of_time_parts(self):
        key = ["HH", "QTR", "MONTH", "LINE"]
        roles = {**HQL, "MONTH": "period"}
        two = self.panel_text(key, roles, {"HH": [1, 2], "QTR": [1, 2], "MONTH": [1, 4],
                                           "LINE": [1, 1]})
        self.assertIn("QTR and MONTH are not needed", two)
        self.assertIn("hhid and pid leave them out.", two)
        one = self.panel_text(["HH", "QTR", "LINE"], HQL,
                              {"HH": [1, 2], "QTR": [1, 2], "LINE": [1, 1]})
        self.assertIn("QTR is not needed", one)
        self.assertIn("hhid and pid leave it out.", one)

    def test_a_listed_column_of_one_value_leaves_hhid_and_pid_as_before(self):
        roles = {"HH": "household", "LINE": "person line"}
        listed = self.panel_text(["HH", "LINE"], roles,
                                 {"HH": [1, 2], "QTR": [1, 1], "LINE": [1, 1]},
                                 {"QTR": "period"})
        self.assertIn("QTR has one value, so the file holds one period. hhid and pid are "
                      "as before.", listed)
        # The other direction: a time part of the key of one value leaves them.
        in_key = self.panel_text(["HH", "QTR", "LINE"], HQL,
                                 {"HH": [1, 2], "QTR": [1, 1], "LINE": [1, 1]})
        self.assertIn("hhid and pid leave it out.", in_key)


class TheCheckTests(unittest.TestCase):
    """Added (2026-11-04, check round 1 of the build)."""

    def test_pid_unique_reads_a_text_quarter_as_the_rule_does(self):
        # "1" and "01" are one quarter for the rule, so person 1-1 repeats.
        columns = {"HH": ["1", "1", "1"], "QTR": ["1", "01", "2"], "LINE": [1, 1, 1]}
        record = record_of(["HH", "QTR", "LINE"], HQL, columns)
        ctx = {"unique_pid": True, "record_key": ["pid", "QTR"],
               "person_keys": ["HH", "QTR", "LINE"], "household_keys": ["HH"]}
        found = {item["check"]: item for item in handler_result(
            "pid", "ids_panel", {**columns, "pid": ["1-1"] * 3}, ctx=ctx)["findings"]}
        self.assertEqual(1, record["measures"]["record_key_duplicate_rows"])
        self.assertEqual(("review", 1), (found["pid_unique"]["status"],
                                       found["pid_unique"]["metrics"]["affected_rows"]))
        # The other direction: three quarters give no repeat.
        columns = {**columns, "QTR": ["1", "2", "3"]}
        record = record_of(["HH", "QTR", "LINE"], HQL, columns)
        found = {item["check"]: item for item in handler_result(
            "pid", "ids_panel", {**columns, "pid": ["1-1"] * 3}, ctx=ctx)["findings"]}
        self.assertEqual((0, "pass"), (record["measures"]["record_key_duplicate_rows"],
                                       found["pid_unique"]["status"]))

    def test_the_checker_replays_the_head_rule_by_the_household_of_one_period(self):
        # Household P is in the quarters 1 and 2 with one head in each
        # quarter. By hhid alone P has two heads, and the rule gives the
        # second head the code 5.
        from test_household_head import context as head_context  # noqa: PLC0415
        source = {"rel": [1, 2, 1, 3, 1, 2], "QTR": [1, 1, 2, 2, 1, 1]}
        approved = {"hhid": ["P", "P", "P", "P", "Q", "Q"],
                    "pid": ["P-1", "P-2", "P-1", "P-3", "Q-1", "Q-2"],
                    "male": [1, 0, 1, 0, 1, 0], "age": [50, 48, 51, 20, 60, 59]}
        right = executor.execute_variable(
            relationharm_recode(), source, approved_columns=approved,
            household_period=[("QTR", 1)]).result.after["relationharm"]
        wrong = executor.execute_variable(relationharm_recode(), source,
                                          approved_columns=approved).result.after["relationharm"]
        self.assertEqual(([1, 2, 1, 3, 1, 2], 5), (right, wrong[0]))

        def statuses(values):
            ctx = head_context(len(values), approved_columns=sorted(approved),
                               outside_executor=True,
                               household_period=[{"column": "QTR", "width": 1}])
            report = checker_layer.check_result(
                "relationharm", dict(source), {**source, **approved, "relationharm": values},
                proposal=relationharm_recode(), context=ctx)
            return {item["check"]: item["status"] for item in report["findings"]
                    if item["check"] in ("mapping", "household_heads")}

        self.assertEqual({"mapping": "pass", "household_heads": "pass"}, statuses(right))
        # The other direction: the rows of hhid alone fail the replay.
        self.assertEqual({"mapping": "fail", "household_heads": "review"}, statuses(wrong))

    def test_a_wave_that_is_blank_on_every_row_gives_no_wave_line(self):
        columns = {"HH": ["H1", "H1", "H2"], "QTR": [1, 2, 1], "LINE": [1, 1, 1]}
        ctx = {"person_keys": ["HH", "QTR", "LINE"], "period_keys": ["QTR"],
               "panel_time_parts": ["QTR"]}
        found = handler_result("wave", "ids_panel", {**columns, "wave": ["", "", ""]},
                               ctx=ctx)["findings"]
        self.assertNotIn("wave_panel_key", {item["check"] for item in found})
        # The other direction: one wave value gives the line.
        found = handler_result("wave", "ids_panel", {**columns, "wave": ["Q1", "", ""]},
                               ctx=ctx)["findings"]
        self.assertIn("wave_panel_key", {item["check"] for item in found})

    def test_a_column_changed_in_place_gives_a_new_assessment(self):
        columns = frame([("H1", 1, 1), ("H2", 2, 1)])
        found = master(["HH", "QTR", "LINE"], HQL)
        self.assertEqual("time_part_not_needed",
                         rp.cached_assess(found, columns)["verdict"])
        columns["HH"][1] = "H1"
        self.assertEqual("rotation_panel", rp.cached_assess(found, columns)["verdict"])
        # The other direction: the same values come from the cache.
        with mock.patch.object(rp, "assess", wraps=rp.assess) as spy:
            self.assertEqual("rotation_panel", rp.cached_assess(found, columns)["verdict"])
        self.assertEqual(0, spy.call_count)

    def test_the_plan_of_the_run_follows_a_column_changed_in_place(self):
        columns = frame([("H1", 1, 1), ("H2", 2, 1)])
        with mock.patch.object(code_built, "findings_masters",
                               return_value=[master(["HH", "QTR", "LINE"], HQL)]), \
                mock.patch.object(rp, "read_record", return_value=None):
            survey = Path("INVENTED-IN-PLACE")
            self.assertEqual((), code_built.household_period_for(survey, "hsize", columns))
            columns["HH"][1] = "H1"
            self.assertEqual((("QTR", 1),),
                             code_built.household_period_for(survey, "hsize", columns))


# An invented GLD block of wave that keeps the raw column as wave_raw.
WAVE_BLOCK = "*<_wave_>\nclonevar wave_raw = wave\ndrop wave\ngen double wave = 7\n*</_wave_>"
WAVE_PROPOSAL = {"sources": [{"id": "wave", "kind": "raw_answer"}],
                 "preserve_and_compare": {"preserved_names": [{"source_id": "wave",
                                                               "name": "wave_raw"}]}}


class TheExportTests(unittest.TestCase):
    """Added (2026-11-04, check round 1 of the build). The blocks read a time
    part by its raw name, and the export restores the raw column around
    them when a GLD block of the same name ran first."""

    def compose(self, hsize, renames):
        template = template_adapter.Template.from_path()
        pending = dict.fromkeys(template.blocks, "skipped")
        wave = export_do.ExportRecord("wave", Path("/tmp/wave"), None, "SUR", WAVE_PROPOSAL,
                                      {}, WAVE_BLOCK, "r")
        return export_do._compose(template, (wave, hsize), pending, ("wave", "x"), [],
                                  "use raw, clear", {}, renames=renames)

    def test_the_export_renames_the_raw_time_part_for_hsize(self):
        # CHANGED (2026-11-14, plain do-file): the rename step gives the raw
        # wave the name __wave_raw_0, and hsize reads that name. The restore
        # around hsize (_raw_sources, _hold_wave, _raw_wave) is gone. The
        # test was test_the_export_restores_the_raw_time_part_around_hsize.
        hsize = export_do.ExportRecord(
            "hsize", Path("/tmp/hsize"), None, "DEM", count_proposal(), {},
            "*<_hsize_>\ngen hsize = 1\n*</_hsize_>", "r", inputs=("hhid",),
            render={"household_period": [["wave", 1]]})
        renames = export_do.raw_renames(("wave", "x"), template_adapter.Template.from_path())
        self.assertEqual({"wave": "__wave_raw_0"}, renames)
        self.assertEqual(renames, export_do._used_renames(hsize, renames))
        text = self.compose(hsize, renames)
        self.assertIn("rename wave __wave_raw_0\n", text)
        for mark in ("hsize uses the raw wave", "_hold_wave", "_raw_wave"):
            self.assertNotIn(mark, text)
        # The other direction: a file that is not a panel reads no time part.
        self.assertEqual({}, export_do._used_renames(
            replace(hsize, render={"household_period": []}), renames))
        self.assertEqual({}, export_do._used_renames(replace(hsize, render=None), renames))

    def test_the_blocks_read_the_raw_name_of_the_time_part(self):
        block = template_adapter.render_proposal(
            count_proposal(), household_period=[("year", 4)],
            **__import__("test_template_adapter").trusted(
                [count_proposal()], available_columns={"x"},
                column_types={"x": "numeric"}),
            proposal_schema=__import__("test_template_adapter").output_schema("hsize"))
        self.assertIn("gen strL _hh_part = year", block)
        self.assertNotIn("year_src", block)

    def test_the_export_takes_the_time_parts_of_the_plan(self):
        # Check round 1, minor finding: with no record on disk, the export
        # still gets the time parts that the run and the replay read.
        columns = frame([("H1", 1, 1), ("H1", 2, 1), ("H2", 1, 1)])
        record = export_do.ExportRecord("hsize", Path("/tmp/hsize"), None, "DEM",
                                        count_proposal(), {}, "", "r",
                                        render={"column_types": {}})
        with mock.patch.object(code_built, "findings_masters",
                               return_value=[master(["HH", "QTR", "LINE"], HQL)]), \
                mock.patch.object(rp, "read_record", return_value=None):
            survey = Path("INVENTED-EXPORT")
            found = export_do._with_period(survey, record, columns)
            self.assertEqual([("QTR", 1)], found.render["household_period"])
            # The other direction: age reads no time part, and a file that
            # is not a panel gives none.
            age = replace(record, variable="age")
            self.assertNotIn("household_period", export_do._with_period(
                survey, age, columns).render)
            plain = frame([("H1", 1, 1), ("H2", 2, 1)])
            self.assertEqual([], export_do._with_period(
                Path("INVENTED-EXPORT-PLAIN"), record, plain).render["household_period"])



# Added (2026-11-04, check round 2 of the build). The checker's probes of
# round 2, as tests. Every column name and value is invented.
class TheBlankPeriodTests(unittest.TestCase):
    """A period whose rows have blank person lines only."""

    def test_a_return_in_a_period_with_blank_person_lines_only_writes_a_record(self):
        # H1 comes back in Q2 only on a row with a blank person line, and Q2
        # has no row with a person line.
        columns = frame([(1, 1, 1), (1, 1, 2), (1, 2, None), (2, 1, 1)])
        record = record_of(["HH", "QTR", "LINE"], HQL, columns)
        self.assertEqual(("rotation_panel", "rotation_panel", 2, 1),
                         (record["code_verdict"], record["verdict"],
                          record["measures"]["periods"],
                          record["measures"]["households_in_more_than_one_period"]))
        self.assertEqual([], rp.problems_of(record))
        self.assertEqual([2], [entry["distinct"] for entry
                               in record["measures"]["time_columns"]])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with mock.patch("run_common._harmonization_root", return_value=root):
                self.assertTrue(rp.write_record(root, record).is_file())
        # The other direction: with every row in Q1, the file has one period.
        record = record_of(["HH", "QTR", "LINE"], HQL,
                           frame([(1, 1, 1), (1, 1, 2), (1, 1, None), (2, 1, 1)]))
        self.assertEqual(("single_period", 1),
                         (record["verdict"], record["measures"]["periods"]))
        self.assertEqual([], rp.problems_of(record))

    def test_two_quarters_with_no_return_are_not_one_period(self):
        # Q2 holds only a row with a blank person line, and no household
        # comes back. The data has two quarters.
        record = record_of(["HH", "QTR", "LINE"], HQL,
                           frame([(1, 1, 1), (1, 1, 2), (2, 2, None)]))
        self.assertEqual(("time_part_not_needed", 2),
                         (record["verdict"], record["measures"]["periods"]))
        self.assertNotIn("one value", record["reason"])
        self.assertEqual([], rp.problems_of(record))
        # The other direction: without the row of Q2, the file has one quarter.
        record = record_of(["HH", "QTR", "LINE"], HQL, frame([(1, 1, 1), (1, 1, 2)]))
        self.assertEqual("single_period", record["verdict"])
        self.assertIn("QTR has one value in the data", record["reason"])


class TheBlankPeriodRunTests(test_keys.KeysRunCase):
    """The whole run of the case above: code writes the record and builds
    hhid and pid. Before, both keys got the card of a schema message."""

    quarter = [1, 1, 2, 1]
    extra = {"HHX": [1, 1, 1, 2], "QQ": [1, 1, 2, 1], "LN": [1, 2, None, 1]}

    def test_the_run_writes_the_record_and_builds_the_keys(self):
        self.findings(master(["HHX", "QQ", "LN"], {"HHX": "household", "QQ": "period",
                                                   "LN": "person line"}))
        code, lines = self.sur("k", "k", "k", *test_keys.AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        record = json.loads((self.work / rp.RECORD_FILE).read_text())
        self.assertEqual(("rotation_panel", 2, ["pid", "QQ"]),
                         (record["verdict"], record["measures"]["periods"],
                          record["record_key"]))
        self.assertEqual([], rp.problems_of(record))
        for variable in ("hhid", "pid"):
            with self.subTest(variable=variable):
                task = json.loads((self.attempt(variable) / "task.json").read_text())
                self.assertEqual("code_built", task["origin"])
        self.assertNotIn("failed its check", text)
        self.assertNotIn("less than the minimum", text)


class TheKeepWithNoHouseholdPartTests(unittest.TestCase):
    """[t] keep on a key of a person id and a quarter, with no household
    part (the lead's decision 10). hhid comes from its own card, so [t]
    cannot put the quarter in hhid."""

    def keep(self):
        return record_of(["PID", "QTR"], PID_QTR, PID_COLUMNS, override=rp.choice(rp.KEEP))

    def test_hsize_and_the_head_still_count_each_quarter(self):
        record = self.keep()
        self.assertEqual(([], ["QTR", "PID"], ["pid"], ["hhid", "QTR"]),
                         (record["hhid_parts"], record["pid_parts"], record["record_key"],
                          record["household_grain"]))
        self.assertEqual([], rp.problems_of(record))
        self.assertEqual((("QTR", 1),), rp.household_period(record))
        plan = code_built.key_plan([master(["PID", "QTR"], PID_QTR)], PID_COLUMNS,
                                   override=rp.choice(rp.KEEP))
        self.assertEqual((("QTR", 1),), plan.household_period)
        run = executor.execute_variable(count_proposal(), {"QTR": PID_COLUMNS["QTR"],
                                                           "x": [1] * 4},
                                        approved_columns={"hhid": ["M1", "M1", "M1", "M2"]},
                                        household_period=plan.household_period)
        self.assertEqual([2, 2, 1, 1], run.result.after["hsize"])
        # The parts rule refuses the grain of hhid alone after this [t].
        self.assertTrue(rp.problems_of({**copy.deepcopy(record), "household_grain": []}))
        # The other direction: with a household part, [t] keep puts the
        # quarter in hhid, so hsize groups by hhid alone.
        record = record_of(["HH", "QTR", "LINE"], HQL,
                           frame([("H1", 1, 1), ("H1", 2, 1)]), override=rp.choice(rp.KEEP))
        self.assertEqual((["hhid"], ()), (record["household_grain"],
                                          rp.household_period(record)))

    def test_the_pid_block_gets_no_check_line_after_keep(self):
        with mock.patch.object(code_built, "findings_masters",
                               return_value=[master(["PID", "QTR"], PID_QTR)]), \
                mock.patch.object(rp, "read_record", return_value=self.keep()):
            survey = Path("INVENTED-KEEP-NO-HOUSEHOLD")
            self.assertEqual((("QTR", 1),),
                             code_built.render_period_for(survey, "hsize", PID_COLUMNS))
            self.assertEqual((), code_built.render_period_for(survey, "pid", PID_COLUMNS))
        # The other direction: with the quarter left out, the pid block
        # checks pid and the quarter (test_the_run_gives_hsize_the_quarter).

    def test_the_keys_card_names_pid_alone(self):
        before = code_built.panel_fields(record_of(["PID", "QTR"], PID_QTR, PID_COLUMNS))
        after = code_built.panel_fields(self.keep())
        self.assertEqual(("keep QTR in pid", "leave out QTR from pid"),
                         (code_cards.time_key_words(before),
                          code_cards.time_key_words(after)))
        screen = plan_page.Screen(say=lambda _text: None)
        text = " ".join(" ".join(code_cards.panel_lines(screen, after)).split())
        self.assertIn("You kept QTR in pid.", text)
        self.assertIn("So code counts hsize and the head of the household in each period.",
                      text)
        # The other direction: a key with a household part names hhid and
        # pid, and after [t] keep hsize groups by hhid alone.
        columns = frame([("H1", 1, 1), ("H1", 2, 1)])
        household = code_built.panel_fields(record_of(["HH", "QTR", "LINE"], HQL, columns,
                                                      override=rp.choice(rp.KEEP)))
        self.assertEqual("leave out QTR from hhid and pid",
                         code_cards.time_key_words(household))
        text = " ".join(" ".join(code_cards.panel_lines(screen, household)).split())
        self.assertIn("You kept QTR in hhid and pid.", text)
        self.assertNotIn("in each period", text)


class TheKeepWithNoHouseholdPartRunTests(test_keys.KeysRunCase):
    """[t] in a whole run of a key with no household part: the line names
    pid, and the record keeps the groups of each quarter."""

    quarter = [1, 2, 1, 1]
    extra = {"PERS": [1, 1, 2, 3]}

    def test_t_keeps_the_quarter_in_pid_and_hsize_by_the_quarter(self):
        self.findings(master(["PERS", "quarter"], {"PERS": "person line",
                                                  "quarter": "period"}))
        code, lines = self.sur("k", "k", "t", "k", "k", *test_keys.AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("[t] keep quarter in pid", text)
        self.assertIn("pid keeps quarter.", text)
        self.assertNotIn("hhid and pid keep quarter.", text)
        record = json.loads((self.work / rp.RECORD_FILE).read_text())
        self.assertEqual(("keep", ["quarter", "PERS"], ["pid"], ["hhid", "quarter"]),
                         (record["time_part_in_ids"], record["pid_parts"],
                          record["record_key"], record["household_grain"]))
        self.assertEqual([], rp.problems_of(record))


class TheRoundTwoTextTests(unittest.TestCase):
    """The flag texts name the right parts and no internal verdict."""

    YQ = {"HH": "household", "YEAR": "period", "QTR": "period", "LINE": "person line"}

    def test_the_blank_time_part_flag_names_only_the_blank_part(self):
        columns = {"HH": [1, 1, 2, 2], "YEAR": [2023, 2024, 2023, None],
                   "QTR": [4, 1, 4, 4], "LINE": [1, 1, 1, 1]}
        record = record_of(["HH", "YEAR", "QTR", "LINE"], self.YQ, columns)
        flags = [flag for flag in record["flags"] if flag["code"] == "blank_time_part"]
        self.assertEqual([(["YEAR"], "The time part YEAR is blank in 1 row. Code counts a "
                                     "blank as one value, as prep does when it confirms "
                                     "the key.")],
                         [(flag["columns"], flag["text"]) for flag in flags])
        # Two blank parts: the text names both with "or", and the verb
        # agrees with the count of rows.
        columns = {**columns, "QTR": [4, 1, None, 4]}
        record = record_of(["HH", "YEAR", "QTR", "LINE"], self.YQ, columns)
        self.assertEqual(["2 rows have a blank in the time part YEAR or QTR. Code counts a "
                          "blank as one value, as prep does when it confirms the key."],
                         flag_texts(record, "blank_time_part"))
        self.assertEqual([], rp.problems_of(record))
        # The other direction: no blank, no flag.
        record = record_of(["HH", "YEAR", "QTR", "LINE"], self.YQ,
                           {**columns, "YEAR": [2023, 2024, 2023, 2024],
                            "QTR": [4, 1, 4, 4]})
        self.assertEqual([], flag_texts(record, "blank_time_part"))

    def test_the_override_flag_names_no_internal_verdict(self):
        record = record_of(["HH", "LINE"], {"HH": "household", "LINE": "person line"},
                           {"HH": [1, 2], "LINE": [1, 1]},
                           override=rp.choice(rp.LEAVE_OUT, verdict=rp.ROTATION_PANEL))
        texts = flag_texts(record, "override_not_used")
        self.assertEqual(["You chose a rotation panel, but the key has no time part, and "
                          "prep listed no time column. So code keeps its own verdict, and "
                          "hhid and pid are as before."], texts)
        for verdict in rp.VERDICTS:
            self.assertNotIn(verdict, " ".join(texts))

    def test_a_record_that_fails_its_check_gives_a_plain_issue(self):
        good = record_of(["HH", "QTR", "LINE"], HQL,
                         frame([("H1", 1, 1), ("H1", 2, 1), ("H2", 1, 1)]))
        bad_count = copy.deepcopy(good)
        bad_count["measures"]["periods"] = 1
        bad_parts = {**copy.deepcopy(good), "hhid_parts": ["HH", "QTR"]}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with mock.patch("run_common._harmonization_root", return_value=root):
                # CHANGED (2026-11-04, check round 3 of the build): the place
                # is in plain words. It was "the field measures.periods" and
                # "the parts rule: hhid_parts must be". A person cannot act
                # on a field path.
                for bad, place in ((bad_count, "the count of periods"),
                                   (bad_parts, "the parts of hhid")):
                    with self.subTest(place=place):
                        with self.assertRaises(rp.RotationPanelError) as caught:
                            rp.write_record(root, bad)
                        message = str(caught.exception)
                        self.assertEqual(
                            "There is an issue: the rotation panel record failed its "
                            f"check. The problem is in {place}", message)
                        self.assertNotIn("less than the minimum", message)
                        self.assertNotIn("measures.", message)
                        self.assertNotIn("_parts", message)
                        self.assertFalse((root / rp.RECORD_FILE).exists())
                # The other direction: the good record is written.
                self.assertTrue(rp.write_record(root, good).is_file())


class TheWaveAndVisitTests(unittest.TestCase):
    """A visit goes to visit_no, not to wave (VAR-wave.md). The wave check
    keeps a visit in the person key."""

    ROLES = {"HH": "household", "YEAR": "period", "VISIT": "visit", "LINE": "person line"}
    # Person 1-1 answers visits 1 and 2 of 2023 and comes back in 2024.
    COLUMNS = {"HH": [1, 1, 1, 2], "YEAR": [2023, 2023, 2024, 2023],
               "VISIT": [1, 2, 1, 1], "LINE": [1, 1, 1, 1]}

    def context(self, key, roles, columns):
        payload = mock.Mock(available_columns=set(columns))
        with mock.patch.object(code_built, "findings_masters",
                               return_value=[master(key, roles)]), \
                mock.patch.object(rp, "read_record", return_value=None):
            import section_run  # noqa: PLC0415
            return section_run._key_context(Path("INVENTED-VISIT"), payload,
                                            before=columns)

    def test_the_context_puts_a_visit_apart(self):
        key = ["HH", "YEAR", "VISIT", "LINE"]
        found = self.context(key, self.ROLES, self.COLUMNS)
        self.assertEqual((["YEAR"], ["VISIT"]),
                         (found.get("panel_time_parts"), found.get("panel_visit_parts")))
        # A visit alone gives the wave card no time part.
        roles = {"HH": "household", "VISIT": "visit", "LINE": "person line"}
        columns = {"HH": [1, 1, 2], "VISIT": [1, 2, 1], "LINE": [1, 1, 1]}
        found = self.context(["HH", "VISIT", "LINE"], roles, columns)
        self.assertEqual((None, ["VISIT"]),
                         (found.get("panel_time_parts"), found.get("panel_visit_parts")))
        # The other direction: a quarter is a time part of the wave card.
        found = self.context(["HH", "QTR", "LINE"], HQL,
                             frame([(1, 1, 1), (1, 2, 1), (2, 1, 1)]))
        self.assertEqual((["QTR"], None),
                         (found.get("panel_time_parts"), found.get("panel_visit_parts")))

    def test_the_wave_check_keeps_the_visit_in_the_person_key(self):
        ctx = {"person_keys": ["HH", "YEAR", "VISIT", "LINE"],
               "period_keys": ["YEAR", "VISIT"], "panel_time_parts": ["YEAR"],
               "panel_visit_parts": ["VISIT"]}
        values = {**self.COLUMNS, "wave": [2023, 2023, 2024, 2023]}
        found = {item["check"]: item for item in handler_result(
            "wave", "ids_panel", values, ctx=ctx)["findings"]}
        self.assertEqual("pass", found["wave_panel_key"]["status"])
        # The other direction: without the visit in the person key, the two
        # visits of 2023 repeat pid and wave.
        ctx = {key: value for key, value in ctx.items() if key != "panel_visit_parts"}
        found = {item["check"]: item for item in handler_result(
            "wave", "ids_panel", values, ctx=ctx)["findings"]}
        self.assertEqual(("review", 1), (found["wave_panel_key"]["status"],
                                       found["wave_panel_key"]["metrics"]["affected_rows"]))


class TheHeadLabelTests(unittest.TestCase):
    """The first head count of the relationharm card names the time part
    only in a rotation panel."""

    def label(self, record):
        import proposal_review  # noqa: PLC0415
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            root = work / "variables" / "relationharm" / "attempts" / "a1"
            root.mkdir(parents=True)
            if record is not None:
                (work / rp.RECORD_FILE).write_text(json.dumps(record), encoding="utf-8")
            label = proposal_review._head_households_label(root)
            # The NUMBERS line of the card uses the same label.
            counts = dict.fromkeys(checker_layer.HOUSEHOLD_HEAD_COUNTS, 0)
            lines = proposal_review._head_number_lines(
                plan_page.Screen(say=lambda _text: None),
                {"household_head": {**counts, "households": 3}}, root=root)
            self.assertEqual(f"{label:<42}{3:>8,}", lines[0])
            return label

    def test_the_label_names_the_time_part_in_a_panel_only(self):
        panel = record_of(["HH", "QTR", "LINE"], HQL,
                          frame([("H1", 1, 1), ("H1", 2, 1), ("H2", 1, 1)]))
        self.assertEqual("households (hhid and QTR)", self.label(panel))
        # The other direction: a file that is not a panel, [t] keep and no
        # record give the label of before.
        plain = record_of(["HH", "QTR", "LINE"], HQL, frame([("H1", 1, 1), ("H2", 2, 1)]))
        kept = record_of(["HH", "QTR", "LINE"], HQL, frame([("H1", 1, 1), ("H1", 2, 1)]),
                         override=rp.choice(rp.KEEP))
        for record in (plain, kept, None):
            with self.subTest(record=None if record is None else record["verdict"]):
                self.assertEqual("households (distinct hhid)", self.label(record))



class TheSurveyInProgressTests(unittest.TestCase):
    """A survey in progress keeps its approved hhid (the lead's decision 4).
    An old hhid that holds the quarter gives the same hsize and head codes
    with the household of one period as without it."""

    OLD_HHID = ["1-1", "1-1", "1-2", "1-2", "2-1"]
    QTR = [1, 1, 2, 2, 1]

    def test_an_old_hhid_with_the_quarter_gives_the_values_of_before(self):
        before = {"QTR": self.QTR, "x": [1] * 5}
        sizes = [executor.execute_variable(count_proposal(), before,
                                           approved_columns={"hhid": self.OLD_HHID},
                                           household_period=period).result.after["hsize"]
                 for period in ((("QTR", 1),), ())]
        self.assertEqual(([2, 2, 2, 2, 1], [2, 2, 2, 2, 1]), tuple(sizes))
        source = {"rel": [1, 2, 1, 2, 1], "QTR": self.QTR}
        approved = {"hhid": self.OLD_HHID,
                    "pid": ["1-1-1", "1-1-2", "1-2-1", "1-2-2", "2-1-1"],
                    "male": [1, 0, 1, 0, 1], "age": [40, 38, 41, 39, 30]}
        heads = [executor.execute_variable(relationharm_recode(), source,
                                           approved_columns=approved,
                                           household_period=period)
                 .result.after["relationharm"] for period in ((("QTR", 1),), ())]
        self.assertEqual(heads[1], heads[0])
        # The other direction: a new hhid with no quarter needs the period.
        new_hhid = ["1", "1", "1", "1", "2"]
        sizes = [executor.execute_variable(count_proposal(), before,
                                           approved_columns={"hhid": new_hhid},
                                           household_period=period).result.after["hsize"]
                 for period in ((("QTR", 1),), ())]
        self.assertEqual(([2, 2, 2, 2, 1], [4, 4, 4, 4, 1]), tuple(sizes))

    def test_keep_with_a_household_part_gives_no_period_and_no_check_line(self):
        key = ["HH", "QTR", "LINE"]
        columns = {"HH": [1, 1, 2], "QTR": [1, 2, 1], "LINE": [1, 1, 1]}
        kept = record_of(key, HQL, columns, override=rp.choice(rp.KEEP))
        with mock.patch.object(code_built, "findings_masters",
                               return_value=[master(key, HQL)]), \
                mock.patch.object(rp, "read_record", return_value=kept):
            survey = Path("INVENTED-KEEP")
            plan = code_built.survey_key_plan(survey, columns)
            self.assertEqual((["HH", "QTR"], ("pid",), ()),
                             ([part.column for part in plan.hhid_parts], plan.record_key,
                              plan.household_period))
            for variable in ("pid", "hsize"):
                self.assertEqual((), code_built.render_period_for(survey, variable, columns))
        # The other direction: with the quarter left out, both get it.
        with mock.patch.object(code_built, "findings_masters",
                               return_value=[master(key, HQL)]), \
                mock.patch.object(rp, "read_record", return_value=None):
            survey = Path("INVENTED-LEAVE-OUT")
            for variable in ("pid", "hsize"):
                self.assertEqual((("QTR", 1),),
                                 code_built.render_period_for(survey, variable, columns))

    def test_a_file_with_no_time_part_shows_the_text_of_before(self):
        record = record_of(["HH", "LINE"], {"HH": "household", "LINE": "person line"},
                           {"HH": [1, 1, 2], "LINE": [1, 2, 1]})
        info = code_built.panel_fields(record)
        lines = code_cards.panel_lines(plan_page.Screen(say=lambda _text: None), info)
        self.assertEqual((None, ["pid"]), (code_cards.time_key_words(info),
                                           record["record_key"]))
        self.assertEqual("The key has no part with a time role, so hhid and pid are as "
                         "before. The SOURCE block shows the role of each part.",
                         " ".join(" ".join(lines).split()))


class TheEvaluationDraftTests(unittest.TestCase):
    """Added (2026-11-04, check round 2 of the build). The drafts of
    harmonization evaluate get the time parts of a rotation panel, as the
    export does (eval_run.draft_block)."""

    def drafted(self, variable, columns, load=None):
        import eval_run  # noqa: PLC0415

        seen = {}

        def render_again(record, _parents):
            seen["render"] = dict(record.render or {})
            return f"*<_{variable}_>\n*</_{variable}_>\n"

        validation = {"available_columns": sorted(columns), "expected_survey_id": "S",
                      "expected_input_revision": {}, "expected_shared_payload_sha256": "0" * 64,
                      "proposal_schema": {}}
        with tempfile.TemporaryDirectory() as folder:
            attempt = Path(folder)
            (attempt / "proposal.json").write_text(json.dumps(count_proposal()),
                                                   encoding="utf-8")
            with mock.patch.object(export_do, "_payload",
                                   return_value=(object(), {"section": "DEM"}, {})), \
                    mock.patch.object(eval_run.run_common, "_validation_inputs",
                                      return_value=validation), \
                    mock.patch.object(eval_run.run_common, "_batch_dependency_context",
                                      return_value={}), \
                    mock.patch.object(eval_run.run_common, "_column_types", return_value={}), \
                    mock.patch.object(eval_run.run_common, "_load_columns",
                                      side_effect=load or (lambda _payload: columns)), \
                    mock.patch.object(code_built, "findings_masters",
                                      return_value=[master(["HH", "QTR", "LINE"], HQL)]), \
                    mock.patch.object(rp, "read_record", return_value=None), \
                    mock.patch.object(export_do, "_render_again", side_effect=render_again):
                eval_run.draft_block(Path("INVENTED-EVAL"), variable, attempt, None, None)
        return seen["render"]

    def test_the_drafts_of_hsize_and_pid_get_the_time_part(self):
        panel = frame([("H1", 1, 1), ("H1", 2, 1), ("H2", 1, 1)])
        for variable in ("hsize", "relationharm", "pid"):
            with self.subTest(variable=variable):
                self.assertEqual([("QTR", 1)],
                                 self.drafted(variable, panel)["household_period"])
        # The other direction: age reads no time part, a file that is not a
        # panel gives none, and a draft with no readable columns renders as
        # before.
        self.assertNotIn("household_period", self.drafted("age", panel))
        plain = frame([("H1", 1, 1), ("H2", 2, 1)])
        self.assertEqual([], self.drafted("hsize", plain)["household_period"])

        def broken(_payload):
            raise OSError("invented")

        self.assertNotIn("household_period", self.drafted("hsize", panel, load=broken))


def listed_master(key, roles):
    """A master record whose roles list columns outside the key too."""
    found = master(key, roles)
    for item in found["variables"]:
        item["in_selected_id"] = item["variable"] in key
    return found


class TheWholeFlagTests(unittest.TestCase):
    """Added (2026-11-14). Owner, 2026-11-14: "No text cut please ... Card
    text should flow to no limit." The record keeps each flag whole, and
    the keys card shows it whole. All names are INVENTED."""

    def test_a_long_flag_shows_whole_on_the_keys_card(self):
        parts = [f"LINE_INVENTED_PART_NUMBER_{index}" for index in range(4)]
        roles = {"HH": "household", "QTR": "period",
                 **{name: "person line" for name in parts}}
        columns = {"HH": [1, 1, 2, 2], "QTR": [1, 2, 1, 2],
                   **{name: [1, 1, 1, 1] for name in parts}}
        record = record_of(["HH", "QTR", *parts], roles, columns)
        whole = (f"The key has 4 person-line parts: {rp.names_text(parts)}. Code "
                 "builds hhid, and pid gets its own card, as before. The counts read "
                 "all of these parts.")
        self.assertGreater(len(whole), 240)
        texts = [flag["text"] for flag in record["flags"]
                 if flag["code"] == "person_line_not_clear"]
        self.assertEqual([whole], texts)
        # The record with the long flag passes its schema, so code writes it.
        self.assertEqual([], rp.problems_of(record))
        lines = code_cards.panel_lines(plan_page.Screen(say=lambda _text: None),
                                       code_built.panel_fields(record))
        self.assertIn(whole, " ".join(" ".join(lines).split()))
        # The schema still refuses a flag text of fewer than 10 characters.
        wrong = copy.deepcopy(record)
        wrong["flags"][0]["text"] = "short"
        self.assertTrue(rp.problems_of(wrong))


class TheRoundThreeProbeTests(unittest.TestCase):
    """Added (2026-11-04, check round 3 of the build). The unit probes of the
    checker of round 3, in both directions. Every value is invented."""

    MONTH_QTR = {"HH": "household", "LINE": "person line", "MONTH": "period",
                 "QTR": "visit", "YEAR": "period"}
    # H1, visit 1: the two people answer in the months 1 and 2.
    VISITS = {"HH": [1, 1, 1, 1, 2, 2], "LINE": [1, 2, 1, 2, 1, 1],
              "MONTH": [1, 2, 4, 4, 1, 5], "QTR": [1, 1, 2, 2, 1, 2],
              "YEAR": [2024] * 6}

    def test_the_visit_column_wins_over_a_month_that_splits_a_visit(self):
        roles = self.MONTH_QTR
        record = record_of(["HH", "LINE"], {"HH": "household", "LINE": "person line"},
                           self.VISITS, {"MONTH": "period", "QTR": "visit",
                                         "YEAR": "period"})
        self.assertEqual(("rotation_panel", ["QTR"], ["pid", "QTR"], ["hhid", "QTR"]),
                         (record["verdict"], record["time_parts"], record["record_key"],
                          record["household_grain"]))
        self.assertEqual([], rp.problems_of(record))
        plan = code_built.key_plan([listed_master(["HH", "LINE"], roles)], self.VISITS)
        # hsize groups by the visit, and the weight rule reads no visit.
        self.assertEqual(((("QTR", 1),), [], ["QTR"]),
                         (plan.household_period, plan.period_keys, plan.time_keys))
        hhid = ["1", "1", "1", "1", "2", "2"]
        sizes = executor.execute_variable(
            count_proposal(), {**self.VISITS, "hhid": hhid},
            approved_columns={"hhid": hhid},
            household_period=plan.household_period).result.after["hsize"]
        self.assertEqual([2, 2, 2, 2, 1, 1], list(sizes))

    def test_the_time_part_of_the_key_wins_over_a_listed_column(self):
        record = record_of(["HH", "MONTH", "LINE"],
                           {"HH": "household", "MONTH": "period", "LINE": "person line"},
                           self.VISITS, {"QTR": "visit", "YEAR": "period"})
        self.assertEqual(["MONTH"], record["time_parts"])

    def test_with_the_same_split_the_role_period_comes_first(self):
        columns = {"HH": [1, 1, 1, 1], "LINE": [1, 2, 1, 2], "WAVE": [7, 7, 8, 8],
                   "QTR": [1, 1, 2, 2]}
        record = record_of(["HH", "LINE"], {"HH": "household", "LINE": "person line"},
                           columns, {"WAVE": "period", "QTR": "visit"})
        self.assertEqual(["WAVE"], record["time_parts"])

    def test_a_blank_line_return_counts_with_two_household_parts(self):
        roles = {"PSU": "sampling unit", "HH": "household", "QTR": "period",
                 "LINE": "person line"}
        key = ["PSU", "HH", "QTR", "LINE"]
        columns = {"PSU": [3, 3, 3, 4], "HH": [9, 9, 9, 9], "QTR": [1, 1, 2, 2],
                   "LINE": [1, 2, None, 1]}
        record = record_of(key, roles, columns)
        self.assertEqual(("rotation_panel", 1, 2),
                         (record["verdict"],
                          record["measures"]["households_in_more_than_one_period"],
                          record["measures"]["periods"]))
        self.assertEqual([], rp.problems_of(record))
        # The other direction: a blank PSU on the return row is not a
        # complete household, so nothing comes back.
        record = record_of(key, roles, {**columns, "PSU": [3, 3, None, 4]})
        self.assertEqual("time_part_not_needed", record["verdict"])
        self.assertEqual([], rp.problems_of(record))

    def test_every_person_verdict_with_no_time_column_passes_the_record_check(self):
        roles = {"HH": "household", "LINE": "person line"}
        for verdict in (rp.ROTATION_PANEL, rp.TIME_PART_NOT_NEEDED, rp.SINGLE_PERIOD):
            with self.subTest(verdict=verdict):
                record = record_of(["HH", "LINE"], roles, {"HH": [1, 1, 2], "LINE": [1, 2, 1]},
                                   override=rp.choice(rp.KEEP, verdict=verdict))
                self.assertEqual([], rp.problems_of(record))
        # A person who says single_period on a panel: the record passes and
        # flags the repeat of the record key.
        record = record_of(["HH", "QTR", "LINE"], HQL,
                           {"HH": [1, 1, 2, 2], "QTR": [1, 2, 1, 2], "LINE": [1, 1, 1, 1]},
                           override=rp.choice(rp.LEAVE_OUT, verdict=rp.SINGLE_PERIOD))
        self.assertEqual(([], True, ["hhid"]),
                         (rp.problems_of(record),
                          any(flag["code"] == "record_key_not_unique"
                              for flag in record["flags"]),
                          record["household_grain"]))

    def test_a_key_with_no_time_part_keeps_the_plan_of_before(self):
        roles = {"HH": "household", "LINE": "person line"}
        columns = {"HH": [1, 1, 2], "LINE": [1, 2, 1]}
        plan = code_built.key_plan([master(["HH", "LINE"], roles)], columns)
        self.assertEqual((["HH"], ["HH", "LINE"], (), ("pid",), "no_time_part"),
                         ([part.column for part in plan.hhid_parts],
                          [part.column for part in plan.pid_parts],
                          plan.household_period, plan.record_key, plan.verdict))
        self.assertIsNone(code_cards.time_key_words(code_built.panel_fields(plan.assessment)))
        # A listed month on a cross-section: no time part and no [t].
        roles = {**roles, "MONTH": "period"}
        plan = code_built.key_plan([listed_master(["HH", "LINE"], roles)],
                                   {**columns, "MONTH": [3, 4, 4]})
        self.assertEqual(((), (), ["HH"], None, "time_part_not_needed"),
                         (tuple(part.column for part in plan.time_parts),
                          plan.household_period, plan.household_keys,
                          code_cards.time_key_words(code_built.panel_fields(plan.assessment)),
                          plan.verdict))

    def test_pid_unique_counts_two_blank_quarters_as_one_value(self):
        def repeats(pids, quarters, record_key):
            ctx = {"unique_pid": True, "record_key": record_key, "person_keys": ["QTR"]}
            found = {item["check"]: item for item in handler_result(
                "pid", "ids_panel", {"QTR": quarters, "pid": pids}, ctx=ctx)["findings"]}
            return found["pid_unique"]["metrics"]["affected_rows"]

        blank = float("nan")
        self.assertEqual(1, repeats(["1-1"] * 3, [1.0, blank, blank], ["pid", "QTR"]))
        # The other direction: two quarters give no repeat, and with no time
        # part in the record key the check of before counts the repeat.
        self.assertEqual(0, repeats(["1-1"] * 2, [1.0, 2.0], ["pid", "QTR"]))
        self.assertEqual(1, repeats(["1-1"] * 2, [1.0, 2.0], ["pid"]))

    def test_the_household_key_pads_the_time_part_and_never_hhid(self):
        key = constructions.household_period_key(
            ["01", "1", "1", "1", ""], {"Q": ["3", "3", "03", "", "3"]}, [("Q", 2)])
        self.assertEqual(["01-03", "1-03", "1-03", None, None], key)

    def test_a_household_key_that_code_cannot_make_gives_a_plain_review(self):
        import specialized_checks  # noqa: PLC0415

        run = checker_layer.Run("relationharm", {"QTR": [1, 2]},
                                {"relationharm": [1, 1, 1]}, {},
                                {"household_period": [{"column": "QTR", "width": 1}]})
        self.assertIsNone(specialized_checks._household_keys(run, ["H1", "H1", "H2"]))
        found = [item for item in run.findings if item["check"] == "household_period"]
        self.assertEqual(["review"], [item["status"] for item in found])
        self.assertEqual("Code could not make the household key from hhid and the "
                         "time part.", found[0]["message"])
        # The other direction: a time part with the row count of hhid.
        run = checker_layer.Run("relationharm", {"QTR": [1, 2, 1]},
                                {"relationharm": [1, 1, 1]}, {},
                                {"household_period": [{"column": "QTR", "width": 1}]})
        self.assertEqual(["H1-1", "H1-2", "H2-1"],
                         specialized_checks._household_keys(run, ["H1", "H1", "H2"]))
        self.assertEqual([], run.findings)


class TheTimeKeyRunTests(test_keys.KeysRunCase):
    """Added (2026-11-04, check round 3 of the build). The run probes of the
    key [t] of the checker of round 3. Every value is invented."""

    def test_t_twice_gives_back_the_form_with_no_time_part(self):
        self.findings(master(test_keys.KEY, test_keys.ROLES))
        code, lines = self.sur("a", "k", "t", "t", "a", *test_keys.AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("hhid and pid keep quarter.", text)
        self.assertIn("hhid and pid leave out quarter.", text)
        record = json.loads((self.work / rp.RECORD_FILE).read_text(encoding="utf-8"))
        # The person's last word holds.
        self.assertEqual((rp.LEAVE_OUT, "person", ["hhid"], ["pid", "quarter"],
                          ["hhid", "quarter"]),
                         (record["time_part_in_ids"], record["decider"],
                          record["hhid_parts"], record["record_key"],
                          record["household_grain"]))
        for variable in ("hhid", "pid"):
            with self.subTest(variable=variable):
                self.assertNotIn("quarter", code_cards.built_parts(self.attempt(variable)))

    def test_t_is_no_key_on_a_survey_with_no_time_part(self):
        self.findings(master(["hhid", "pid"], {"hhid": "household", "pid": "person line"}))
        code, lines = self.sur("a", "k", "t", "a", *test_keys.AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertNotIn("[t]", text)
        record = json.loads((self.work / rp.RECORD_FILE).read_text(encoding="utf-8"))
        self.assertEqual((rp.NO_TIME_PART, "code", None),
                         (record["verdict"], record["decider"], record["override"]))
        # The typed "t" wrote no new attempt.
        attempts = list((self.work / "variables" / "hhid" / "attempts").iterdir())
        self.assertEqual(1, len(attempts))
        self.assertIn("hhid approved", text)


class TheTimeKeyOnAFileThatIsNoPanelTests(test_keys.KeysRunCase):
    """[t] keep on a file that is not a panel: hhid and pid keep the quarter,
    and the household key stays hhid (Added 2026-11-04, check round 3 of the
    build)."""

    quarter = [1, 1, 2, 2]

    def test_keep_puts_the_quarter_in_the_keys_and_not_in_the_household_key(self):
        self.findings(master(test_keys.KEY, test_keys.ROLES))
        code, lines = self.sur("a", "k", "t", "a", *test_keys.AFTER)
        self.assertEqual(0, code, "\n".join(lines))
        record = json.loads((self.work / rp.RECORD_FILE).read_text(encoding="utf-8"))
        self.assertEqual((rp.TIME_PART_NOT_NEEDED, rp.KEEP, ["hhid", "quarter"], ["hhid"],
                          ["pid"]),
                         (record["verdict"], record["time_part_in_ids"],
                          record["hhid_parts"], record["household_grain"],
                          record["record_key"]))
        self.assertEqual(["hhid", "quarter"], code_cards.built_parts(self.attempt("hhid")))


class TheSurveyInProgressRunTests(test_keys.KeysRunCase):
    """A survey in progress through the front door (Added 2026-11-04, check
    round 3 of the build). The lead's decision 4: an approved hhid and pid
    keep their form, and one flag line says so.

    The first run is a run before this build: hhid and pid hold the
    quarter, task.json has no rotation_panel field, code writes no record,
    and the payload holds other fingerprints of the rules of hhid and hsize.
    The second run goes through the front door (harmonize.run): the start
    check asks the resume question, and the answer is yes. Every value is
    invented. No model call and no network call."""

    LINE = ("hhid and pid keep the form of an earlier run, with quarter. The "
            "rotation panel rule now leaves out quarter. Code keeps this form.")

    @staticmethod
    def earlier_build():
        """The patches of a run before this build."""
        import contextlib  # noqa: PLC0415

        import payload_builder  # noqa: PLC0415

        real_proposals, real_basis = code_built.key_proposals, code_built.key_basis
        real_fields = code_built.key_fields
        real_packet, real_print = payload_builder._schema_packet, payload_builder._fingerprint
        old = {"hhid", "hsize"}

        def kept(plan):
            return replace(plan, keep_time=True) \
                if isinstance(plan, code_built.KeyPlan) else plan

        def fields(plan):
            return {key: value for key, value in real_fields(plan).items()
                    if key != "rotation_panel"}

        def packet(wanted):
            contract, output = real_packet(wanted)
            if wanted in old:
                contract = {**contract, "sha256": "0" * 64}
            return contract, output

        def printed(path):
            size, digest = real_print(path)
            return (size, "0" * 64) if Path(path).name in {
                f"contract_{name}.json" for name in old} else (size, digest)

        stack = contextlib.ExitStack()
        for name, value in (
                ("key_proposals", lambda plan, *a, **k: real_proposals(kept(plan), *a, **k)),
                ("key_basis", lambda plan, variable: real_basis(kept(plan), variable)),
                ("key_fields", fields),
                ("write_panel_record", lambda *_a, **_k: None)):
            stack.enter_context(mock.patch.object(code_built, name, value))
        stack.enter_context(mock.patch.object(payload_builder, "_schema_packet",
                                              side_effect=packet))
        stack.enter_context(mock.patch.object(payload_builder, "_fingerprint",
                                              side_effect=printed))
        return stack

    def ask_by_prompt(self, *, pause=False, keys="a", reopen=()):
        """Answers by the prompt: yes to the start questions, [a] to the
        constants, ``keys`` to the keys card, Enter to the fetch question
        (no network call), and [k] to every other card. With ``pause``, the
        first card gets no answer, so the run stops before the keys card.

        CHANGED (2026-11-04, check round 4 of the build): ``reopen`` holds
        the reopens of the end of the run, in order: ("number", name) types
        the number of the card in the list of kept cards, and ("name", name)
        types the name. A reopened card of hhid or pid gets [a]."""
        lines: list[str] = []
        asked: list[str] = []
        steps = list(reopen)

        def number_of(name):
            for line in reversed(lines):
                found = line.split()
                if len(found) > 1 and found[0].isdigit() and found[1] == name:
                    return found[0]
            raise AssertionError(f"The list of kept cards has no {name}.")

        def ask(prompt):
            asked.append(prompt)
            if len(asked) > 300:
                raise AssertionError("The run asked too many questions.")
            if pause and ">" in prompt:
                lines.append(prompt)
                return None
            if prompt.startswith(("Type yes to replay", "Type yes to use all",
                                  "Type yes to continue", "Continue where you left off")):
                answer = "yes"
            elif prompt.startswith("hhid and pid"):
                answer = keys
            elif prompt.startswith("survey constants"):
                answer = "a"
            elif prompt.startswith(("hhid >", "pid >")):
                answer = "a"
            elif prompt.startswith("Press Enter to accept the preamble"):
                # Added (2026-11-12, preamble): Enter accepts the preamble.
                answer = ""
            elif prompt.startswith("Type a number") and steps and steps[0][0] == "number":
                answer = number_of(steps.pop(0)[1])
            elif prompt.startswith("Type a name") and steps and steps[0][0] == "name":
                answer = steps.pop(0)[1]
            elif prompt.startswith(("Type yes", "Type a name", "Type a number")):
                answer = ""
            else:
                answer = "k"
            lines.append(prompt + answer)
            return answer

        return ask, lines

    def first_run(self, *, pause=False, keys="a"):
        import survey_run  # noqa: PLC0415

        self.findings(master(test_keys.KEY, test_keys.ROLES))
        ask, lines = self.ask_by_prompt(pause=pause, keys=keys)
        with self.earlier_build():
            code = survey_run.run(self.survey, say=lines.append, ask=ask,
                                  runner_factory=test_keys.rf.RunScript().factory)
        self.assertEqual(2 if pause else 0, code, "\n".join(lines))
        self.assertFalse((self.work / rp.RECORD_FILE).exists())

    def front_door(self, *, reopen=()):
        import harmonize  # noqa: PLC0415
        import section_session  # noqa: PLC0415

        ask, lines = self.ask_by_prompt(reopen=reopen)
        script = test_keys.rf.RunScript()
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=script.factory):
            code = harmonize.run(self.survey, gld_schema=plan_page.DEFAULT_SCHEMA,
                                 ask=ask, say=lines.append,
                                 after_confirmation=harmonize.continue_with_run,
                                 whole_run=True)
        return code, lines, script

    @staticmethod
    def single_cards(lines, variable):
        """The text of each single card of ``variable`` (a reopen), from its
        title to its prompt, with the spaces of each fold made one."""
        found, start = [], None
        for index, line in enumerate(lines):
            if line.startswith("Survey & ID (SUR)") and line.endswith(f" - {variable}"):
                start = index
            elif start is not None and line.startswith(f"{variable} >"):
                found.append(" ".join(" ".join(lines[start:index]).split()))
                start = None
        return found

    @staticmethod
    def keys_cards(lines):
        """The text of each keys card, from its title to its prompt."""
        found, start = [], None
        for index, line in enumerate(lines):
            if line == test_keys.KEYS_CARD:
                start = index
            elif start is not None and line.startswith("hhid and pid >"):
                found.append(" ".join(" ".join(lines[start:index]).split()))
                start = None
        return found

    def test_yes_keeps_the_approved_keys_with_one_flag_line(self):
        self.first_run()
        self.assertEqual(["hhid", "quarter"], code_cards.built_parts(self.attempt("hhid")))
        code, lines, script = self.front_door()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # The resume question named the rules, and yes made no request.
        self.assertIn("  A code update changed the rules of hhid and hsize.", lines)
        # CHANGED (2026-11-12, preamble): the export of the whole run starts
        # with the documents step of the preamble, so the run has that one
        # session. The line asserted that the run had no session.
        self.assertEqual(["preamble_task"], script.kinds())
        self.assertIn("0 requests, 0 tokens", text)
        # The keys keep the approved form, the card does not show, and one
        # flag line says so.
        self.assertEqual((["hhid", "quarter"], ["hhid", "quarter", "pid"]),
                         (code_cards.built_parts(self.attempt("hhid")),
                          code_cards.built_parts(self.attempt("pid"))))
        for variable in ("hhid", "pid"):
            self.assertEqual("approved", test_keys.review.outcome(self.attempt(variable)))
        self.assertNotIn(test_keys.KEYS_CARD, lines)
        self.assertEqual([f"flag  {self.LINE}"],
                         [line for line in lines if "form of an earlier run" in line])
        # Code wrote the record, so the reopened keys card shows the line.
        record = json.loads((self.work / rp.RECORD_FILE).read_text(encoding="utf-8"))
        self.assertEqual((rp.ROTATION_PANEL, ["hhid"]),
                         (record["verdict"], record["hhid_parts"]))
        shown: list[str] = []
        code_cards.render_keys_card(
            plan_page.Screen(say=shown.append),
            code_cards._group_records([self.attempt("hhid"), self.attempt("pid")]))
        card = " ".join(" ".join(shown).split())
        self.assertIn(f"flag {self.LINE}", card)
        self.assertIn("hhid = hhid-quarter", card)

    def test_yes_gives_a_key_card_with_no_decision_the_new_form(self):
        self.first_run(pause=True)
        code, lines, script = self.front_door()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-11-12, preamble): the export of the whole run starts
        # with the documents step of the preamble, so the run has that one
        # session. The line asserted that the run had no session.
        self.assertEqual(["preamble_task"], script.kinds())
        # The other direction: the keys card had no decision, so code built
        # it again with the rule of now, and the card shows the new form
        # with no line of an earlier form.
        self.assertIn(test_keys.KEYS_CARD, lines)
        self.assertNotIn("form of an earlier run", text)
        self.assertEqual((["hhid"], ["hhid", "pid"]),
                         (code_cards.built_parts(self.attempt("hhid")),
                          code_cards.built_parts(self.attempt("pid"))))
        # Added (2026-11-04, check round 4 of the build): code wrote the
        # record on this path too.
        record = json.loads((self.work / rp.RECORD_FILE).read_text(encoding="utf-8"))
        self.assertEqual((rp.ROTATION_PANEL, ["hhid"]),
                         (record["verdict"], record["hhid_parts"]))

    # Added (2026-11-04, check round 4 of the build): the round-4 check
    # reopened hhid in a run and found no line of the earlier form. These
    # tests reopen the cards through the front door.

    def test_every_reopen_of_a_kept_key_shows_the_line(self):
        """The lead's decision 4 on every card of hhid and pid: a reopen by
        number of hhid and of pid, and a reopen by name of hhid. Each
        reopen copies task.json, so a reopen of a reopen shows it too."""
        self.first_run()
        code, lines, script = self.front_door(reopen=(
            ("number", "hhid"), ("number", "pid"), ("name", "hhid")))
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-11-12, preamble): the export of the whole run starts
        # with the documents step of the preamble, so the run has that one
        # session. The line asserted that the run had no session.
        self.assertEqual(["preamble_task"], script.kinds())
        hhid, pid = self.single_cards(lines, "hhid"), self.single_cards(lines, "pid")
        self.assertEqual((2, 1), (len(hhid), len(pid)), text)
        for card in hhid + pid:
            self.assertEqual(1, card.count(f"flag {self.LINE}"), card)
        # Only the rules of hhid and hsize changed.
        self.assertIn("made under the old rules", hhid[0])
        self.assertNotIn("made under the old rules", pid[0])
        self.assertIn("basis hhid = hhid-quarter,", hhid[0])
        self.assertIn("basis pid = hhid-quarter-pid,", pid[0])
        # The person approved the earlier form again on each reopen, and the
        # do-file was made.
        self.assertEqual((["hhid", "quarter"], ["hhid", "quarter", "pid"]),
                         (code_cards.built_parts(self.attempt("hhid")),
                          code_cards.built_parts(self.attempt("pid"))))
        for variable in ("hhid", "pid"):
            self.assertEqual("approved", test_keys.review.outcome(self.attempt(variable)))
        self.assertIn("Draft: ", text)

    def test_a_kept_key_whose_card_shows_again_shows_the_line(self):
        """The keys card of a kept approval whose check gives another result
        shows again, with the line once. The PANEL block leaves out the line
        of the new form. The patch makes the saved approvals of the first
        run unreadable, so the carry cannot keep them."""
        import approved_columns  # noqa: PLC0415

        self.first_run()
        old = {self.attempt("hhid").name, self.attempt("pid").name}
        real = approved_columns.approval_identity

        def identity(attempt, *args, **kwargs):
            return None if Path(attempt).name in old else real(attempt, *args, **kwargs)

        with mock.patch.object(approved_columns, "approval_identity", side_effect=identity):
            code, lines, script = self.front_door()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-11-12, preamble): the export of the whole run starts
        # with the documents step of the preamble, so the run has that one
        # session. The line asserted that the run had no session.
        self.assertEqual(["preamble_task"], script.kinds())
        cards = self.keys_cards(lines)
        self.assertEqual(1, len(cards), text)
        self.assertEqual(1, cards[0].count(f"flag {self.LINE}"), cards[0])
        self.assertIn("hhid = hhid-quarter", cards[0])
        self.assertNotIn("hhid and pid leave out quarter", cards[0])
        self.assertNotIn(code_cards.PANEL_NOTES[0], cards[0])
        # The card showed, so the run gives no second line.
        self.assertEqual(1, text.count("form of an earlier run"))
        self.assertTrue((self.work / rp.RECORD_FILE).is_file())

    def skipped_keys(self, answer):
        """A keys card with the decision ``answer`` in the first run gets
        the new form, with no request and no line of an earlier form. The
        record is written. The reopen by name shows the new form. The list
        of kept cards holds only the cards of earlier runs, so the reopen by
        number comes in a third run. The second run saved the do-file in
        Programs, so the test takes it away first, as a person does."""
        self.first_run(keys=answer)
        self.assertEqual(["hhid", "quarter"], code_cards.built_parts(self.attempt("hhid")))
        code, lines, script = self.front_door(reopen=(("name", "hhid"),))
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-11-12, preamble): the export of the whole run starts
        # with the documents step of the preamble, so the run has that one
        # session. The line asserted that the run had no session.
        self.assertEqual(["preamble_task"], script.kinds())
        self.assertIn("0 requests, 0 tokens", text)
        self.assertNotIn("form of an earlier run", text)
        cards = self.keys_cards(lines)
        self.assertEqual(1, len(cards), text)
        self.assertIn("hhid = hhid ", cards[0])
        self.assertIn("pid = hhid-pid ", cards[0])
        self.assertIn("hhid and pid leave out quarter", cards[0])
        record = json.loads((self.work / rp.RECORD_FILE).read_text(encoding="utf-8"))
        self.assertEqual((rp.ROTATION_PANEL, ["hhid"], ["hhid", "pid"]),
                         (record["verdict"], record["hhid_parts"], record["pid_parts"]))
        hhid = self.single_cards(lines, "hhid")
        published = list(self.survey.rglob("Programs/*.do"))
        self.assertTrue(published)
        for path in published:
            path.unlink()
        code, lines, script = self.front_door(reopen=(("number", "hhid"),))
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # The second run saved the preamble, so this run has no session.
        self.assertEqual([], script.sessions)
        hhid += self.single_cards(lines, "hhid")
        self.assertEqual(2, len(hhid), text)
        for card in hhid:
            self.assertIn("basis hhid = hhid,", card)
            self.assertNotIn("made under the old rules", card)
            self.assertNotIn("form of an earlier run", card)
        self.assertEqual((["hhid"], ["hhid", "pid"]),
                         (code_cards.built_parts(self.attempt("hhid")),
                          code_cards.built_parts(self.attempt("pid"))))
        for variable in ("hhid", "pid"):
            self.assertEqual("approved", test_keys.review.outcome(self.attempt(variable)))

    def test_a_skipped_keys_card_gets_the_new_form(self):
        self.skipped_keys("k")

    def test_a_keys_card_set_to_missing_gets_the_new_form(self):
        self.skipped_keys("m")


class TheHsizeCardTests(test_keys.KeysRunCase):
    """The LOGIC line of the hsize card in a whole run (Added 2026-11-04,
    check round 4 of the build). A survey that is not a rotation panel keeps
    the line of rc22 byte for byte. A rotation panel names the time part.
    Every value is invented. No model call."""

    def hsize_logic(self, key, roles):
        import survey_run  # noqa: PLC0415

        self.findings(master(key, roles))
        lines: list[str] = []

        def ask(prompt):
            if prompt.startswith(("Type yes to replay", "Type yes to use all",
                                  "Type yes to continue")):
                answer = "yes"
            elif prompt.startswith(("hhid and pid", "survey constants")):
                answer = "a"
            elif prompt.startswith(("Type yes", "Type a name", "Type a number")):
                answer = ""
            else:
                answer = "k"
            lines.append(prompt + answer)
            return answer

        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=test_keys.rf.RunScript().factory)
        self.assertEqual(0, code, "\n".join(lines))
        # The card shows in the pass and again in the list at the end.
        # CHANGED (2026-11-04, card spacing): the LOGIC line and the line
        # after it, because prose wraps at 72 columns now
        # (proposal_review.PROSE_WIDTH). It was the LOGIC line alone.
        found = {tuple(lines[index:index + 2]) for index, line in enumerate(lines)
                 if "household_count: hsize" in line}
        self.assertEqual(1, len(found), "\n".join(lines))
        return found.pop()

    def test_a_rotation_panel_names_the_time_part(self):
        # CHANGED (2026-11-04, card spacing): the LOGIC text wraps at 72
        # columns, so "same quarter" is on the next line. The words are the
        # same. It was one line. Owner, 2026-11-04: "Need more white space
        # in that card. Its all packed text."
        self.assertEqual(("LOGIC      household_count: hsize = the people with the same "
                          "approved hhid and the", "           same quarter"),
                         self.hsize_logic(test_keys.KEY, test_keys.ROLES))

    def test_a_survey_with_no_time_part_keeps_the_text_of_before(self):
        self.assertEqual("LOGIC      household_count: hsize = the people with the same "
                         "approved hhid",
                         self.hsize_logic(["hhid", "pid"],
                                          {"hhid": "household", "pid": "person line"})[0])


if __name__ == "__main__":
    unittest.main()
