"""hhid and pid by code from the confirmed key of prep (build B2, spec S2).

Added (2026-10-01, B2 new constructions). The owner approved the B2 spec on
2026-09-30: "Yes approve". Spec S2: "Code reads
Work/harmonization-prep/unique-id-findings.json: the confirmed key and the
role of each part (household, person line, period). hhid is the household
parts, then the period part, each padded to the widest value in the data,
joined with "-". pid is hhid, "-", and the person-line part padded to its
widest value." "The checks: pid is unique; hhid is never blank; the members
of one household share one hhid". "When prep's findings are not clear (no
household role, no confirmed key, or several candidates), code builds
nothing. hhid and pid then get an unresolved card that names the problem."

Every column, code, key and value in here is invented. The run tests use the
invented survey of the whole run (run_fixtures.py) with an invented quarter
column and an invented unique-id-findings.json, as
tests/test_approved_columns.py writes its file. One scripted runner answers
every session, so no model call and no network call happen. Each rule is
tested in both directions.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_built  # noqa: E402
import code_cards  # noqa: E402
import constructions  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
from test_checker_layer import handler_result  # noqa: E402

GEO_KEY = ["DiaryID", "MemberNo", "QuarterNo"]
GEO_ROLES = {"DiaryID": "household", "MemberNo": "person line", "QuarterNo": "period"}
# Invented columns in the shape of the test survey: a 5-digit diary, a
# member line up to 10 and a quarter.
GEO_COLUMNS = {"DiaryID": [10001.0, 10001.0, 20002.0, 3.0],
               "MemberNo": [1.0, 2.0, 1.0, 10.0],
               "QuarterNo": [1.0, 1.0, 2.0, 4.0]}
NUMERIC = {name: "numeric" for name in GEO_COLUMNS}


def master(key=None, roles=None, *, status="unique_primary_key_found",
           selected=1, extra=None):
    """One invented master record of unique-id-findings.json."""
    key = list(GEO_KEY if key is None else key)
    roles = dict(GEO_ROLES if roles is None else roles)
    record = {
        "dataset": "persons.dta", "candidate_key": key, "position": "M",
        "status": status,
        "candidate_combinations": [{"key": key[:1], "selected": False}]
        + [{"key": key, "selected": True}] * selected,
        "variables": [{"variable": name, "role": role, "in_selected_id": True}
                      for name, role in roles.items()],
    }
    record.update(extra or {})
    return record


def run_operation(proposal, before):
    function = constructions.row_function(proposal, before)
    return [function(row)[0] for row in range(len(next(iter(before.values()))))]


class TheKeyPlanTests(unittest.TestCase):

    # CHANGED (2026-11-04, rotation panel): the test was
    # test_the_geo_key_gives_diary_quarter_and_hhid_member, and it asserted
    # hhid = DiaryID-QuarterNo with the values "10001-1". The owner's rule of
    # 2026-11-03 leaves the time part out of hhid and pid ("if rotation
    # panel, we need to code hhid and pid without the time component"), and
    # the lead's decision 1 gives the same form to a file that is not a
    # panel. This invented fixture is not a panel (each diary sits in one
    # quarter). The period keys, the person keys and the fault direction of
    # a wrong row do not change.
    def test_the_geo_key_gives_diary_and_diary_member(self):
        plan = code_built.key_plan([master()], GEO_COLUMNS, NUMERIC)
        self.assertIsInstance(plan, code_built.KeyPlan)
        self.assertEqual([("DiaryID", "household", 5)],
                         [(p.column, p.role, p.width) for p in plan.hhid_parts])
        self.assertEqual([("DiaryID", 5), ("MemberNo", 2)],
                         [(p.column, p.width) for p in plan.pid_parts])
        self.assertEqual(["DiaryID"], plan.household_keys)
        self.assertEqual(["QuarterNo"], plan.period_keys)
        self.assertEqual(["QuarterNo"], plan.time_keys)
        self.assertEqual(["DiaryID", "QuarterNo", "MemberNo"], plan.person_keys)
        self.assertEqual("time_part_not_needed", plan.verdict)
        self.assertEqual(("pid",), plan.record_key)
        self.assertEqual((), plan.household_period)
        self.assertEqual("hhid = DiaryID, from the confirmed key in "
                         "unique-id-findings.json", code_built.key_basis(plan, "hhid"))
        frame = {"schema_version": "3.4", "variable": None,
                 "preserve_and_compare": {"provided_source_ids": [],
                                          "preserved_names": []}}
        with mock.patch.object(code_built, "proposal_frame",
                               side_effect=lambda _p, variable, section: {
                                   **copy.deepcopy(frame), "variable": variable}):
            proposals = code_built.key_proposals(plan, None, section="SUR",
                                                 columns=set(GEO_COLUMNS))
        self.assertEqual(["10001", "10001", "20002", "00003"],
                         run_operation(proposals["hhid"], GEO_COLUMNS))
        self.assertEqual(["10001-01", "10001-02", "20002-01", "00003-10"],
                         run_operation(proposals["pid"], GEO_COLUMNS))
        self.assertEqual("-", proposals["pid"]["construction"]["separator"])

    def test_every_household_role_is_a_part_in_key_order(self):
        # B2 plan, C5: a sampling-unit part, a household part, a period part
        # and a person-line part give hhid PSU-HH-QTR.
        # CHANGED (2026-11-04, rotation panel): hhid is PSU-HH, and QTR is a
        # time part of the plan (the owner's rule of 2026-11-03). The key
        # order of the household parts stays.
        key = ["PSU", "HH", "QTR", "LINE"]
        roles = {"PSU": "sampling unit", "HH": "household", "QTR": "period",
                 "LINE": "person line"}
        before = {"PSU": [7, 12], "HH": [3, 4], "QTR": [1, 1], "LINE": [1, 1]}
        plan = code_built.key_plan([master(key, roles)], before)
        self.assertEqual(["PSU", "HH"], plan.household_keys)
        self.assertEqual([("PSU", "household", "sampling unit"),
                          ("HH", "household", "household")],
                         [(p.column, p.role, p.prep_role) for p in plan.hhid_parts])
        self.assertEqual(["QTR"], plan.time_keys)
        self.assertEqual(["PSU", "HH", "QTR", "LINE"], plan.person_keys)
        # A key with no period part gives hhid of the household parts only.
        plan = code_built.key_plan([master(["HH", "LINE"], {"HH": "household",
                                                            "LINE": "person line"})],
                                   before)
        self.assertEqual(["HH"], plan.household_keys)
        self.assertEqual([], plan.period_keys)

    def test_each_unclear_key_gives_its_reason(self):
        cases = {
            "no file": (None, "prep wrote no readable unique-id-findings.json"),
            "no master": ([], "prep found no master dataset"),
            "two masters": ([master(), master()],
                            "prep found more than one master dataset"),
            "not unique": ([master(status="candidates_measured_not_unique")],
                           "prep found no confirmed unique key for the master dataset"),
            "two selected": ([master(selected=2)],
                             "prep selected more than one candidate key"),
            "none selected": ([master(selected=0)], "prep selected no candidate key"),
            "no household role": ([master(roles={**GEO_ROLES, "DiaryID": "interview"})],
                                  "prep found no household part in the confirmed key"),
            "two person lines": ([master(roles={**GEO_ROLES, "QuarterNo": "person line"})],
                                 "prep found more than one person-line part in the "
                                 "confirmed key"),
            "no person line": ([master(roles={**GEO_ROLES, "MemberNo": "household"})],
                               "prep found no person-line part in the confirmed key"),
            # CHANGED (2026-11-04, rotation panel): the row "a visit" moved
            # to test_a_visit_is_a_time_part, because a visit is a time part
            # now (owner, 2026-11-03: "month or wave or some time component").
            "another role": ([master(roles={**GEO_ROLES, "QuarterNo": "industry code"})],
                             "prep gave the key part QuarterNo the role industry code"),
            "no role": ([master(roles={"DiaryID": "household", "MemberNo": "person line"})],
                        "prep gave the key part QuarterNo no role"),
        }
        for name, (masters, reason) in cases.items():
            with self.subTest(case=name):
                self.assertEqual(reason, code_built.key_plan(masters, GEO_COLUMNS,
                                                             NUMERIC))

    def test_a_visit_is_a_time_part(self):
        # Added (2026-11-04, rotation panel): a time part with the prep role
        # visit is clear now. It is a time key of the checks, and it never
        # enters the period keys of the weight rule.
        plan = code_built.key_plan([master(roles={**GEO_ROLES, "QuarterNo": "visit"})],
                                   GEO_COLUMNS, NUMERIC)
        self.assertIsInstance(plan, code_built.KeyPlan)
        self.assertEqual(["QuarterNo"], plan.time_keys)
        self.assertEqual([], plan.period_keys)
        self.assertEqual(["DiaryID"], plan.household_keys)
        # A person id with time parts and no household part builds pid, and
        # hhid gets its own card (the lead's decision 10).
        plan = code_built.key_plan(
            [master(["MemberNo", "QuarterNo"], {"MemberNo": "person line",
                                                "QuarterNo": "period"})],
            GEO_COLUMNS, NUMERIC)
        self.assertEqual(((), ["MemberNo"]),
                         (plan.hhid_parts, [p.column for p in plan.pid_parts]))
        self.assertFalse(plan.has_household)

    def test_the_household_plan_when_only_the_person_part_is_not_clear(self):
        # Added (2026-10-27, check audit): the plan of hhid alone. The full
        # plan keeps its reason, so pid still gets the card keys_unclear.
        # Owner, 2026-10-26: "Stop being so anal".
        for roles in ({**GEO_ROLES, "MemberNo": "household"},
                      {**GEO_ROLES, "QuarterNo": "person line"}):
            with self.subTest(roles=roles):
                masters = [master(roles=roles)]
                self.assertIsInstance(code_built.key_plan(masters, GEO_COLUMNS, NUMERIC),
                                      str)
                house = code_built.household_plan(masters, GEO_COLUMNS, NUMERIC)
                self.assertIsInstance(house, code_built.KeyPlan)
                self.assertFalse(any(part.role == code_built.PERSON_ROLE
                                     for part in house.parts))
        house = code_built.household_plan(
            [master(roles={**GEO_ROLES, "MemberNo": "household"})], GEO_COLUMNS, NUMERIC)
        # CHANGED (2026-11-04, rotation panel): hhid leaves out QuarterNo,
        # which stays in the plan as a time part (the period keys).
        self.assertEqual(["DiaryID", "MemberNo"], house.household_keys)
        self.assertEqual(["QuarterNo"], house.period_keys)
        # The other direction: a clear key and a key with another problem
        # give no plan of hhid alone.
        self.assertIsNone(code_built.household_plan([master()], GEO_COLUMNS, NUMERIC))
        for masters in (None, [master(roles={**GEO_ROLES, "DiaryID": "interview"})],
                        [master(status="candidates_measured_not_unique")]):
            with self.subTest(masters=masters):
                self.assertIsNone(code_built.household_plan(masters, GEO_COLUMNS,
                                                            NUMERIC))

    def test_each_unclear_column_gives_its_reason(self):
        absent = {name: values for name, values in GEO_COLUMNS.items()
                  if name != "QuarterNo"}
        self.assertEqual("the key part QuarterNo is not an assembled column",
                         code_built.key_plan([master()], absent, NUMERIC))
        bad = ("the key part DiaryID holds a number that is not a whole number "
               "from 0 to 2^53 - 1")
        for values in ([10001.5, 2.0, 3.0, 4.0], [-1.0, 2.0, 3.0, 4.0],
                       [2.0 ** 53, 2.0, 3.0, 4.0]):
            with self.subTest(values=values):
                before = {**GEO_COLUMNS, "DiaryID": values}
                self.assertEqual(bad, code_built.key_plan([master()], before, NUMERIC))
        # CHANGED (2026-11-04, rotation panel): a household part with no
        # value keeps its reason. A time part with no value is allowed now,
        # because prep counts a blank as one value: the file holds one
        # period (invented case N7 of the design).
        empty = {**GEO_COLUMNS, "DiaryID": [None] * 4}
        self.assertEqual("the key part DiaryID holds no value",
                         code_built.key_plan([master()], empty, NUMERIC))
        blank = code_built.key_plan([master()], {**GEO_COLUMNS, "QuarterNo": [None] * 4},
                                    NUMERIC)
        self.assertEqual("single_period", blank.verdict)
        wide = {**GEO_COLUMNS, "DiaryID": ["x" * 33] * 4}
        self.assertEqual("the key part DiaryID is wider than 32 characters",
                         code_built.key_plan([master()], wide,
                                             {**NUMERIC, "DiaryID": "string"}))
        # The other direction: a text part of letters and a blank part are
        # allowed; the blank gives a blank key, which identifier_blank fails.
        text = {**GEO_COLUMNS, "DiaryID": ["A1", "A1", "B22", ""]}
        plan = code_built.key_plan([master()], text, {**NUMERIC, "DiaryID": "string"})
        self.assertEqual(3, plan.hhid_parts[0].width)


class TheKeyCheckTests(unittest.TestCase):
    """The checks of hhid and pid that code builds (spec S2)."""

    def context(self, variable):
        found = {"household_keys": ["DiaryID", "QuarterNo"],
                 "person_keys": ["DiaryID", "QuarterNo", "MemberNo"],
                 "period_keys": ["QuarterNo"]}
        if variable == "pid":
            found["unique_pid"] = True
        return found

    def find(self, variable, values, columns=None, ctx=None):
        after = {**(columns or GEO_COLUMNS), variable: values}
        result = handler_result(variable, "ids_panel", after,
                                ctx=self.context(variable) if ctx is None else ctx)
        return {item["check"]: item for item in result["findings"]}

    # CHANGED (2026-10-27, check audit): the key checks give review with
    # their counts, and the test asserted "fail" (item CF-10, owner: "checks
    # flag, never block"). The counts, the pass of good keys and the
    # other direction do not change.
    def test_a_blank_key_gives_the_review_of_identifier_blank(self):
        good = self.find("hhid", ["10001-1", "10001-1", "20002-2", "00003-4"])
        self.assertEqual("pass", good["identifier_blank"]["status"])
        bad = self.find("hhid", ["10001-1", "10001-1", "", "00003-4"])
        self.assertEqual(("review", 1), (bad["identifier_blank"]["status"],
                                       bad["identifier_blank"]["metrics"]["affected_rows"]))

    # CHANGED (2026-10-27, check audit): the key checks give review with
    # their counts, and the test asserted "fail" (item CF-10, owner: "checks
    # flag, never block"). The counts, the pass of good keys and the
    # other direction do not change.
    def test_a_repeated_pid_gives_the_review_of_pid_unique(self):
        good = self.find("pid", ["a", "b", "c", "d"])
        self.assertEqual("pass", good["pid_unique"]["status"])
        bad = self.find("pid", ["a", "a", "c", "d"])
        self.assertEqual(("review", 1), (bad["pid_unique"]["status"],
                                       bad["pid_unique"]["metrics"]["affected_rows"]))
        # The other direction: without unique_pid the check does not run
        # (wave and the B1 context).
        self.assertNotIn("pid_unique", self.find("pid", ["a", "a", "c", "d"],
                                                 ctx={"person_keys": ["DiaryID"]}))

    # CHANGED (2026-10-27, check audit): the key checks give review with
    # their counts, and the test asserted "fail" (item CF-10, owner: "checks
    # flag, never block"). The counts, the pass of good keys and the
    # other direction do not change.
    def test_one_household_shares_one_hhid(self):
        good = self.find("hhid", ["10001-1", "10001-1", "20002-2", "00003-4"])
        self.assertEqual("pass", good["hhid_household"]["status"])
        self.assertEqual(3, good["hhid_household"]["metrics"]["households"])
        # Two members of one household with two hhid values.
        split = self.find("hhid", ["10001-1", "10001-9", "20002-2", "00003-4"])
        self.assertEqual(("review", 2), (split["hhid_household"]["status"],
                                       split["hhid_household"]["metrics"]["affected_rows"]))
        # Two households that share one hhid (a collision).
        shared = self.find("hhid", ["10001-1", "10001-1", "10001-1", "00003-4"])
        self.assertEqual(("review", 3), (shared["hhid_household"]["status"],
                                       shared["hhid_household"]["metrics"]["affected_rows"]))

    # CHANGED (2026-11-04, rotation panel): household_keys follow the hhid
    # parts, which leave out the time part now (the owner's rule of
    # 2026-11-03). So one diary in two quarters has one hhid, and it passes.
    # The test gave the diary two hhid values with the period in
    # household_keys. The fault direction stays: two diaries with one hhid
    # give the review with its count.
    def test_a_household_in_two_quarters_passes(self):
        columns = {"DiaryID": [5.0, 5.0, 5.0, 6.0], "MemberNo": [1.0, 1.0, 2.0, 1.0],
                   "QuarterNo": [1.0, 2.0, 2.0, 1.0]}
        ctx = {**self.context("hhid"), "household_keys": ["DiaryID"]}
        found = self.find("hhid", ["00005", "00005", "00005", "00006"],
                          columns=columns, ctx=ctx)
        self.assertEqual("pass", found["hhid_household"]["status"])
        found = self.find("hhid", ["00005", "00005", "00005", "00005"],
                          columns=columns, ctx=ctx)
        self.assertEqual("review", found["hhid_household"]["status"])
        self.assertEqual(4, found["hhid_household"]["metrics"]["affected_rows"])

    def test_without_the_key_plan_the_new_checks_do_not_run(self):
        found = self.find("hhid", ["a", "", "c", "d"], ctx={})
        self.assertNotIn("identifier_blank", found)
        self.assertNotIn("hhid_household", found)
        self.assertEqual("review", found["identifier_missing"]["status"])


class KeysRunCase(rf.RunCase):
    """The invented survey of the whole run with an invented quarter column.

    The household 1 is in the quarters 1 and 2, so it has two hhid values
    (B2 plan, C6)."""

    quarter = [1, 2, 1, 2]
    # More invented columns of a subclass; a name of the fixture is replaced.
    extra: dict = {}

    def setUp(self):
        real = rf.payload_fixtures.PayloadBuilderTests.plant
        columns = {"quarter": list(self.quarter), **self.extra}

        def plant(case, *, extra_columns=None, **options):
            return real(case, extra_columns={**(extra_columns or {}), **columns},
                        **options)

        with mock.patch.object(rf.payload_fixtures.PayloadBuilderTests, "plant", plant):
            super().setUp()

    def findings(self, record):
        (self.case.prep / "unique-id-findings.json").write_text(
            json.dumps({"survey": "TST", "datasets": [record]}), encoding="utf-8")

    def sur(self, *answers):
        ask, lines, held = self.answers(*answers)
        code = section_run.run(self.survey, section="SUR", say=lines.append,
                               ask=ask, runner_factory=rf.RunScript().factory)
        self.assertEqual([], held, "\n".join(lines))
        return code, lines

    def attempt(self, variable):
        pointer = json.loads((self.work / "variables" / variable
                              / "current.json").read_text())
        return self.work / pointer["attempt_ref"]

    def card(self, lines):
        # CHANGED (2026-10-02, card titles): the keys card title is
        # "Survey & ID (SUR) 7-8/14 - hhid, pid" and ended " - hhid and pid".
        # Owner, 2026-10-02: "it should jsut be Survey (SUR -- whatever SUR
        # (say 1/10) whatever space dot space WAVE is in the do file
        # template".
        start = lines.index(KEYS_CARD)
        end = next(index for index, line in enumerate(lines)
                   if line.startswith("hhid and pid >"))
        return "\n".join(lines[start:end])


KEY = ["hhid", "quarter", "pid"]
KEYS_CARD = "Survey & ID (SUR) 7-8/14 - hhid, pid"
ROLES = {"hhid": "household", "quarter": "period", "pid": "person line"}
# The constants card (5 members), countrycode, then the keys card, then the
# six SUR model variables.
AFTER = ("k",) * 6


class TheKeysCardTests(KeysRunCase):

    def test_the_keys_card_and_one_approval_for_both(self):
        self.findings(master(KEY, ROLES))
        # CHANGED (2026-10-01, B4b item 15): no "reviewed" answer, because
        # [a] approves a review result at once. Owner, 2026-10-01: "Can we
        # also remove the checker in the output? we dont need that". The
        # spec: "The "Type reviewed" prompt goes away."
        code, lines = self.sur("a", "k", "a", *AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        card = self.card(lines)
        # CHANGED (2026-11-04, rotation panel): the household 1 is in the
        # quarters 1 and 2, so the file is a rotation panel. hhid and pid
        # leave out the quarter (the owner's rule of 2026-11-03), pid and
        # the quarter identify a row, and the card shows the PANEL block,
        # the record key, the household key and [t]. The card said
        # "hhid = hhid-quarter", "pid  = hhid-quarter-pid", 4 households and
        # "pid is unique".
        self.assertRegex(card, r"hhid +household +1  hhid, pid, household key")
        self.assertRegex(card, r"quarter +period +1  record key, household key")
        self.assertRegex(card, r"pid +person line +1  pid")
        self.assertIn("hhid = hhid\n", card)
        self.assertIn("pid  = hhid-pid\n", card)
        self.assertIn("record key = pid, quarter", card)
        self.assertIn("household key = hhid-quarter (for hsize and the head)", card)
        self.assertIn("PANEL      The file is a rotation panel.", card)
        # CHANGED (2026-11-04, card spacing): the share stands in its own
        # column, and the two sentences about the keys are two lines. The
        # card said "2 of 2 (100.0%)" and "hhid and pid leave out quarter.
        # pid and quarter identify one row." on one line. The words are the
        # same. Owner, 2026-11-04: "Need more white space in that card. Its
        # all packed text."
        self.assertRegex(card, r"households in more than one period +2 of 2 +100\.0%\n")
        self.assertRegex(card, r"\n +hhid and pid leave out quarter\.\n"
                               r" +pid and quarter identify one row\.\n")
        self.assertIn('joined with "-"', card)
        self.assertRegex(card, r"households \(distinct hhid\) +2")
        self.assertRegex(card, r"people \(distinct pid\) +4  of 4 rows")
        self.assertRegex(card, r"blank hhid +0")
        self.assertIn("pid and quarter are unique", card)
        # CHANGED (2026-10-26, set to missing): [m] follows [k]. Owner,
        # 2026-10-26: "a s k c and m for missing".
        # CHANGED (2026-11-14, [s] on every card): the keys card of a run has
        # [s] with "(billable)" after [a] (the approved mockup). The test
        # asserted the row with no [s] and no "spawn" on the card.
        self.assertIn("[a] approve all   [s] spawn agent (billable)   [k] skip   "
                      "[m] set to missing", text)
        self.assertIn("[t] keep quarter in hhid and pid", text)
        self.assertIn("[c] show the harmonization code", text)
        # Added (2026-10-02, card cuts): "computed by code" on a line of its
        # own, with no "proposal: proposed". Owner, 2026-10-02: "Yes to the
        # four options in screen report".
        self.assertRegex(card, r"\n {11}computed by code\n")
        self.assertNotIn("proposal: proposed", card)
        for variable in ("hhid", "pid"):
            with self.subTest(variable=variable):
                attempt = self.attempt(variable)
                self.assertEqual("approved", review.outcome(attempt))
                task = json.loads((attempt / "task.json").read_text())
                self.assertEqual(("code_built", ROLES), (task["origin"],
                                                         task["prep_roles"]))
                self.assertEqual(("rotation_panel", ["pid", "quarter"]),
                                 (task["rotation_panel"]["verdict"],
                                  task["rotation_panel"]["record_key"]))
                proposal = json.loads((attempt / "proposal.json").read_text())
                # Decision B2-D24: the assembled column stays as <name>_src.
                self.assertEqual([{"source_id": variable, "name": f"{variable}_src"}],
                                 proposal["preserve_and_compare"]["preserved_names"])
                checker = json.loads((attempt / review.CHECKER_RECORD).read_text())
                found = {item["check"]: item["status"]
                         for item in checker["report"]["findings"]}
                self.assertEqual("pass", found["identifier_blank"])
                self.assertEqual("pass", found["row_stability"])
                self.assertEqual("pass", found["person_key"])
                self.assertEqual("pass", found["hhid_household" if variable == "hhid"
                                               else "pid_unique"])

    def test_the_time_key_keeps_the_quarter_for_this_survey(self):
        """Added (2026-11-04, rotation panel). The lead's decision 3: [t] of
        the keys card keeps or leaves out the time part for this survey,
        and the person's word is final. Code saves the choice in the record
        and writes new attempts of hhid and pid. The other direction: [t]
        again leaves the quarter out."""
        self.findings(master(KEY, ROLES))
        code, lines = self.sur("a", "k", "t", "a", *AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("hhid and pid keep quarter.", text)
        self.assertIn("[t] leave out quarter from hhid and pid", text)
        self.assertIn("hhid = hhid-quarter\n", text)
        for variable in ("hhid", "pid"):
            with self.subTest(variable=variable):
                attempt = self.attempt(variable)
                self.assertEqual("approved", review.outcome(attempt))
                proposal = json.loads((attempt / "proposal.json").read_text())
                self.assertIn("quarter", [part["source_id"] for part in
                                          proposal["construction"]["parts"]])
        record = json.loads((self.work / "rotation-panel.json").read_text())
        self.assertEqual(("keep", "person", ["pid"]),
                         (record["time_part_in_ids"], record["decider"],
                          record["record_key"]))

    def test_the_record_of_the_assessment_is_written_once(self):
        # Added (2026-11-04, rotation panel): the record follows its schema,
        # and it holds names and counts only.
        self.findings(master(KEY, ROLES))
        code, lines = self.sur("a", "k", "a", *AFTER)
        self.assertEqual(0, code, "\n".join(lines))
        record = json.loads((self.work / "rotation-panel.json").read_text())
        import rotation_panel  # noqa: PLC0415
        self.assertEqual([], rotation_panel.problems_of(record))
        self.assertEqual(("rotation_panel", "code", ["hhid"], ["pid", "quarter"]),
                         (record["verdict"], record["decider"], record["hhid_parts"],
                          record["record_key"]))

    def test_an_attempt_of_an_earlier_run_keeps_its_form_with_a_note(self):
        """Added (2026-11-04, rotation panel). The lead's decision 4: a
        survey in progress keeps the form of its hhid, and the keys card
        shows one note. The attempt of an earlier run has no rotation_panel
        field in task.json, so the card reads the record. It shows no [t].
        The other direction: an attempt of this rule shows no note."""
        self.findings(master(KEY, ROLES))
        code, lines = self.sur("a", "k", "k", *AFTER)
        self.assertEqual(0, code, "\n".join(lines))
        records = code_cards._group_records([self.attempt("hhid"), self.attempt("pid")])
        # CHANGED (2026-11-04, check round 3 of the build): both keys get the
        # form of an earlier run (the quarter after the household part), and
        # the card gives one line for both. It gave one line for each key.
        old = []
        for name, root, proposal, result, checker in records:
            proposal = copy.deepcopy(proposal)
            proposal["construction"]["parts"].insert(
                1, {"source_id": "quarter", "role": "period", "width": 1})
            old.append((name, root, proposal, result, checker))
        real = review._task_record
        # CHANGED (2026-11-04, check round 4 of the build): the card reads
        # the line from the field flag of task.json, which the carry writes
        # (section_run, earlier_keys_line). Before, the card made the line
        # from the record, and a reopen never showed it. The text of the line
        # comes from the same function as before (earlier_form_text).
        line = code_cards.earlier_form_text([
            (name, [part["source_id"] for part in proposal["construction"]["parts"]],
             [part["source_id"] for part in original["construction"]["parts"]])
            for (name, _root, proposal, *_rest), (_n, _r, original, *_more)
            in zip(old, records)])

        def earlier(root):
            return {**{key: value for key, value in real(root).items()
                       if key != "rotation_panel"}, "flag": line}

        shown: list[str] = []
        with mock.patch.object(review, "_task_record", side_effect=earlier):
            code_cards.render_keys_card(plan_page.Screen(say=shown.append), old)
            # The card reads the record, so review_group shows no [t].
            self.assertTrue(code_cards.panel_info(old)[1])
        text = " ".join(" ".join(shown).split())
        self.assertIn("flag hhid and pid keep the form of an earlier run, with quarter. "
                      "The rotation panel rule now leaves out quarter. Code keeps this "
                      "form.", text)
        self.assertEqual(1, text.count("form of an earlier run"))
        # The PANEL block leaves out the line of the new form.
        self.assertNotIn("hhid and pid leave out quarter", text)
        # Added (2026-11-04, check round 4 of the build): pid holds the
        # quarter, so NOTES leave out the line about the links of pid.
        self.assertNotIn(code_cards.PANEL_NOTES[0], text)
        self.assertFalse(code_cards.panel_info(records)[1])
        shown = []
        code_cards.render_keys_card(plan_page.Screen(say=shown.append), records)
        self.assertNotIn("form of an earlier run", " ".join(shown))
        self.assertIn("hhid and pid leave out quarter", " ".join(" ".join(shown).split()))
        self.assertIn(code_cards.PANEL_NOTES[0], " ".join(" ".join(shown).split()))

    def test_a_blank_key_count_shows_in_one_place(self):
        """Added (2026-10-28, one place for each count). The keys card
        showed the row "blank hhid" and the flag "hhid: a blank identifier"
        with the same count. The flag stays, because it carries the count,
        the unit and the mark. Every count here is invented."""
        self.findings(master(KEY, ROLES))
        code, lines = self.sur("a", "k", "a", *AFTER)
        self.assertEqual(0, code, "\n".join(lines))
        records = code_cards._group_records([self.attempt("hhid"), self.attempt("pid")])

        def blank(record, count):
            name, root, proposal, result, checker = copy.deepcopy(record)
            result["summary"]["missing_rows"] = count
            for item in checker["report"]["findings"]:
                if item["check"] == "identifier_blank":
                    item["status"] = "review" if count else "pass"
                    item["metrics"]["affected_rows"] = count
            return name, root, proposal, result, checker

        def card(found):
            shown: list[str] = []
            code_cards.render_keys_card(plan_page.Screen(say=shown.append), found)
            return "\n".join(shown)

        # (C) A blank hhid: the count shows once, in the flag line.
        text = card([blank(records[0], 2), records[1]])
        self.assertIn("hhid: a blank identifier: 2 people", " ".join(text.split()))
        self.assertNotRegex(text, r"blank hhid +\d")
        self.assertRegex(text, r"blank pid +0")
        # (W) With no blank hhid, the row of 0 stays and no flag shows.
        text = card([blank(records[0], 0), records[1]])
        self.assertRegex(text, r"blank hhid +0")
        self.assertNotIn("a blank identifier", text)
        # (C) The same rule for pid.
        text = card([records[0], blank(records[1], 3)])
        self.assertIn("pid: a blank identifier: 3 people", " ".join(text.split()))
        self.assertNotRegex(text, r"blank pid +\d")

    def test_an_unclear_key_gives_two_unresolved_cards_and_no_code_attempt(self):
        self.findings(master(KEY, {**ROLES, "hhid": "interview"}))
        code, lines = self.sur("a", "k", "k", "k", *AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertNotIn("hhid and pid", text)
        # Added (2026-10-02, card titles): the title of the keys card does
        # not hold "hhid and pid" now, so check the title too.
        self.assertNotIn(KEYS_CARD, lines)
        for variable in ("hhid", "pid"):
            with self.subTest(variable=variable):
                attempt = self.attempt(variable)
                task = json.loads((attempt / "task.json").read_text())
                self.assertEqual(("keys_unclear",
                                  "prep found no household part in the confirmed key"),
                                 (task["origin"], task["logic"]))
                self.assertEqual("unresolved", review.outcome(attempt))
                attempts = (attempt.parent).iterdir()
                self.assertFalse(any(json.loads((path / "task.json").read_text())
                                     .get("origin") == "code_built" for path in attempts))
        self.assertIn("LOGIC      prep found no household part in the confirmed key",
                      text)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and the
        # tag word stands in its column with no colon (the approved NOTES
        # mockup). It was "limit: Prep found ...".
        self.assertIn("* limit   Prep found no household part in the confirmed key.", text)

    def test_an_unclear_person_part_builds_hhid_and_gives_pid_its_card(self):
        # Added (2026-10-27, check audit): prep found no person-line part, so
        # code builds hhid from the household parts and only pid gets the
        # card keys_unclear. Before, both got that card. Owner, 2026-10-26:
        # "Stop being so anal".
        self.findings(master(KEY, {**ROLES, "pid": "household"}))
        code, lines = self.sur("a", "k", "k", "k", *AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        hhid = json.loads((self.attempt("hhid") / "task.json").read_text())
        self.assertEqual("code_built", hhid["origin"])
        proposal = json.loads((self.attempt("hhid") / "proposal.json").read_text())
        # CHANGED (2026-11-04, rotation panel): hhid leaves out the quarter
        # (the owner's rule of 2026-11-03). It was hhid-pid-quarter.
        self.assertEqual(["hhid", "pid"],
                         [part["source_id"] for part in proposal["construction"]["parts"]])
        pid = json.loads((self.attempt("pid") / "task.json").read_text())
        self.assertEqual(("keys_unclear",
                          "prep found no person-line part in the confirmed key"),
                         (pid["origin"], pid["logic"]))
        self.assertEqual("unresolved", review.outcome(self.attempt("pid")))

    def test_the_keys_of_the_context(self):
        # B2 plan, R5 and B2-D32: hhid, pid, weight and weight_q take the
        # period part of the key plan, also when the assembly plan has the
        # shared_period_column "" (as this fixture and the test survey have).
        # wave keeps the B1 keys.
        self.findings(master(KEY, ROLES))
        payload = section_run._load_or_build_payload(self.survey, section="SUR")
        shared, tasks, _categorical, _assigned = section_run._verified_records(
            payload, "SUR")

        def context(variable):
            proposal = {"variable": variable, "evidence": [], "sources": []}
            return section_run._runtime_inputs(
                self.survey, payload, proposal, shared, tasks[variable],
                section="SUR", variable=variable)["checker_context"]

        for variable in ("hhid", "pid", "weight", "weight_q"):
            with self.subTest(variable=variable):
                self.assertEqual(["quarter"], context(variable)["period_keys"])
        self.assertEqual(["hhid", "quarter", "pid"], context("pid")["person_keys"])
        # CHANGED (2026-11-04, rotation panel): household_keys follow hhid,
        # which leaves out the quarter. pid gets the record key, and hsize
        # and relationharm get the household of one period. The fixture is
        # a rotation panel (household 1 is in two quarters).
        self.assertEqual(["hhid"], context("hhid")["household_keys"])
        self.assertEqual(["pid", "quarter"], context("pid")["record_key"])
        before = section_run.run_common._load_columns(payload)
        for variable in ("hsize", "relationharm"):
            with self.subTest(household_period=variable):
                self.assertEqual([{"column": "quarter", "width": 1}],
                                 section_run._b2_context(self.survey, variable, before,
                                                         shared)["household_period"])
        self.assertNotIn("household_period", context("hhid"))
        self.assertTrue(context("pid")["unique_pid"])
        self.assertNotIn("unique_pid", context("hhid"))
        self.assertNotIn("household_keys", context("weight"))
        # CHANGED (2026-10-07, the later list, item d): wave gets the period
        # part of the key too. This assertion said [] for wave, because the
        # B1 keys of wave took the shared_period_column "" of the assembly
        # plan, while the payload scope and the key plan read the prep role
        # period. The period key was read two ways; now every reader uses
        # payload_builder.period_key_columns. wave still gets no
        # household_keys.
        self.assertEqual(["quarter"], context("wave")["period_keys"])
        self.assertNotIn("household_keys", context("wave"))
        # CHANGED (2026-11-04, rotation panel): a quarter with the prep role
        # visit is a time key of the key checks now, and the weight rule
        # never reads it. It was the example of an unclear key.
        self.findings(master(KEY, {**ROLES, "quarter": "visit"}))
        self.assertEqual(["quarter"], context("hhid")["period_keys"])
        self.assertEqual([], context("weight")["period_keys"])
        # With no clear key every variable keeps the B1 keys. CHANGED
        # (2026-11-04): the unclear key is a part with no role.
        self.findings(master(KEY, {"hhid": "household", "pid": "person line"}))
        for variable in ("hhid", "pid", "weight", "wave"):
            with self.subTest(unclear=variable):
                found = context(variable)
                self.assertEqual([], found["period_keys"])
                self.assertNotIn("household_keys", found)
                self.assertNotIn("unique_pid", found)
        # The six constants get the folder values in metadata_expected.
        self.assertEqual({"harmonization": "GLD", "year": 2024, "survname": "LFS",
                          "vermast": "V01", "veralt": "V01"},
                         context("year")["metadata_expected"])
        self.assertNotIn("metadata_expected", context("wave"))


if __name__ == "__main__":
    unittest.main()
