"""hhid and pid by code after the duplicate step, and one period-key read.

Added (2026-10-07, the later list, results group, item d). The code review
found: "a master fixed by the duplicate step still reads as 'keys unclear',
so hhid/pid are not built by code. Period key read two ways." The duplicate
step of prep accepts its rules only when no duplicate of the resolved key
remains, and the assembly plan uses the resolved key. unique-id-findings.json
keeps the best key with its duplicates and the status "not unique", and
code_built.key_plan read only that file. The wave check took its period key
from the shared period column of the plan, and the payload from the prep
role period.

payload_builder.prep_master_records now gives the master record with the
resolved key of the plan (resolved_master), and section_run._key_context
reads the period key with payload_builder.period_key_columns, as the payload
and the key plan do.

Every column, key and value is invented. One scripted runner answers every
session, so no model call and no network call happen. Each rule is tested in
both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_built  # noqa: E402
import payload_builder  # noqa: E402
import proposal_review as review  # noqa: E402
import section_run  # noqa: E402
from test_keys import AFTER, KEYS_CARD, KeysRunCase, master  # noqa: E402

NOT_UNIQUE = "candidates_measured_not_unique"
BEST = ["hhid", "pid"]
BEST_ROLES = {"hhid": "household", "pid": "person line"}
RESOLVED = ["hhid", "pid", "quarter"]
ADD_QUARTER = [{"rule": "add_to_key", "columns": ["quarter"], "role": "period"}]
COLUMNS = {"hhid": [1, 1, 2, 2], "pid": [1, 1, 1, 2], "quarter": [1, 2, 1, 1]}


def best_master(**extra):
    """The master record of unique-id-findings.json after the duplicate step:
    the best key hhid pid, with duplicates, so "not unique"."""
    return master(BEST, BEST_ROLES, status=NOT_UNIQUE, extra=extra or None)


def plan(resolved=RESOLVED, rules=ADD_QUARTER, *, left=0, dataset="persons.dta",
         master_key=None):
    return {"master": "persons.dta",
            "master_key": list(resolved if master_key is None else master_key),
            "duplicate_rules": [{"dataset": dataset, "key": list(BEST),
                                 "resolved_key": list(resolved), "rules": rules,
                                 "duplicates_after": left, "n": 1}]}


class TheResolvedMasterTests(unittest.TestCase):

    def test_a_resolved_key_reads_as_the_confirmed_key(self):
        record = payload_builder.resolved_master(best_master(), plan())
        self.assertEqual(("unique_primary_key_found", RESOLVED),
                         (record["status"], record["candidate_key"]))
        self.assertTrue(record[payload_builder.RESOLVED_BY_DUPLICATE_STEP])
        found = code_built.key_plan([record], COLUMNS)
        self.assertIsInstance(found, code_built.KeyPlan, found)
        # CHANGED (2026-11-04, rotation panel): household_keys follow hhid,
        # which leaves out the quarter (the owner's rule of 2026-11-03). The
        # quarter stays a period key, so the payload and the checks read it.
        self.assertEqual(["hhid"], found.household_keys)
        self.assertEqual(["quarter"], found.period_keys)
        self.assertEqual(["hhid", "quarter", "pid"], found.person_keys)
        # The payload reads the same period key from the same record.
        self.assertEqual(["quarter"],
                         payload_builder.period_key_columns([record], RESOLVED))

    def test_a_dropped_copy_keeps_the_best_key(self):
        # drop_exact adds no column: the resolved key is the best key.
        record = payload_builder.resolved_master(
            best_master(), plan(BEST, [{"rule": "drop_exact"}]))
        found = code_built.key_plan([record], COLUMNS)
        self.assertEqual(["hhid"], found.household_keys)
        self.assertEqual([], found.period_keys)

    def test_a_sequence_column_has_no_role(self):
        # add_sequence numbers the rows in dup_seq. It has no prep role, so
        # the key plan says why the key is not clear.
        record = payload_builder.resolved_master(
            best_master(), plan(["hhid", "pid", "dup_seq"], [{"rule": "add_sequence"}]))
        self.assertEqual("prep gave the key part dup_seq no role",
                         code_built.key_plan([record], {**COLUMNS,
                                                        "dup_seq": [1, 2, 1, 1]}))

    def test_the_record_stays_in_the_other_cases(self):
        # The other direction: no rule entry for the master, another
        # dataset, a plan key that is not the resolved key, duplicates left,
        # or no plan. The key stays "not unique".
        record = best_master()
        cases = {
            "no entry": {"master": "persons.dta", "master_key": RESOLVED,
                         "duplicate_rules": []},
            "another dataset": plan(dataset="hh.dta"),
            "another plan key": plan(master_key=BEST),
            "duplicates left": plan(left=3),
            "no plan": None,
        }
        reason = "prep found no confirmed unique key for the master dataset"
        for name, held in cases.items():
            with self.subTest(case=name):
                found = payload_builder.resolved_master(record, held)
                self.assertIs(record, found)
                self.assertEqual(reason, code_built.key_plan([found], COLUMNS))
        # A confirmed key is never changed.
        confirmed = master(BEST, BEST_ROLES)
        self.assertIs(confirmed, payload_builder.resolved_master(confirmed, plan()))


class TheResolvedKeyRunTests(KeysRunCase):
    """The invented survey of test_keys.py, whose master key was fixed by the
    duplicate step: add_to_key added the period column quarter."""

    def resolve(self, entry_plan):
        """Write the rules of the duplicate step into the assembly plan, with
        the plan key and its fingerprint, as prep writes them."""
        import assembly  # noqa: PLC0415

        path = self.case.prep / "assembly-plan.json"
        held = json.loads(path.read_text(encoding="utf-8"))
        held["master_key"] = list(entry_plan["master_key"])
        held["append_key"] = list(entry_plan["master_key"])
        held["keys"][0]["key"] = list(entry_plan["master_key"])
        held["duplicate_rules"] = entry_plan["duplicate_rules"]
        held["stata"]["final_run"]["plan_fingerprint"] = assembly.plan_fingerprint(held)
        path.write_text(json.dumps(held, indent=2) + "\n", encoding="utf-8")

    def test_code_builds_hhid_and_pid_from_the_resolved_key(self):
        self.findings(best_master())
        self.resolve(plan())
        code, lines = self.sur("a", "k", "a", *AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        card = self.card(lines)
        # CHANGED (2026-11-04, rotation panel): hhid and pid leave out the
        # quarter that the duplicate step added (the owner's rule of
        # 2026-11-03). pid and the quarter identify a row. The card said
        # "hhid = hhid-quarter" and "pid  = hhid-quarter-pid".
        self.assertIn("hhid = hhid\n", card)
        self.assertIn("pid  = hhid-pid\n", card)
        self.assertIn("record key = pid, quarter", card)
        for variable in ("hhid", "pid"):
            with self.subTest(variable=variable):
                attempt = self.attempt(variable)
                self.assertEqual("approved", review.outcome(attempt))
                task = json.loads((attempt / "task.json").read_text())
                self.assertEqual("code_built", task["origin"])
                self.assertEqual({"hhid": "household", "pid": "person line",
                                  "quarter": "period"}, task["prep_roles"])
        # One period key for the payload and for the wave check.
        payload = section_run._load_or_build_payload(self.survey, section="SUR")
        shared, _tasks, _categorical, _assigned = section_run._verified_records(
            payload, "SUR")
        self.assertEqual(["quarter"], shared["scope"]["period_keys"])
        self.assertEqual({"person_keys": RESOLVED, "period_keys": ["quarter"]},
                         section_run._key_context(self.survey, payload))

    def test_without_the_resolved_key_the_keys_stay_unclear(self):
        # The other direction: the same findings with duplicates left after
        # the rules give the unresolved cards and no code attempt.
        self.findings(best_master())
        self.resolve(plan(left=2))
        code, lines = self.sur("a", "k", "k", "k", *AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertNotIn(KEYS_CARD, lines)
        for variable in ("hhid", "pid"):
            with self.subTest(variable=variable):
                task = json.loads((self.attempt(variable) / "task.json").read_text())
                self.assertEqual(("keys_unclear", "prep found no confirmed unique "
                                  "key for the master dataset"),
                                 (task["origin"], task["logic"]))
        payload = section_run._load_or_build_payload(self.survey, section="SUR")
        self.assertEqual({}, section_run._key_context(self.survey, payload))


if __name__ == "__main__":
    unittest.main()
