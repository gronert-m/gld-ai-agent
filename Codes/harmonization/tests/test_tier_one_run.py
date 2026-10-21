"""Tier 1 in one run: four JOB and WAGE variables join tier 1 (issue 43).

Added (2026-10-21, tier 1 in one run). Owner, 2026-10-20: "for tier 1 can
we add whours empstat ocusec and wage_no_compen?", then "Yes also unit
wage". The scripted model uses the real payload builder, find, fill,
checks and cards of an invented four-person survey. No test makes a paid
call or a network call.
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
               HERE.parents[1] / "readiness" / "tests"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
from test_approved_columns import JobRunCase, job_copy  # noqa: E402
from test_schema_catalog import unresolved  # noqa: E402
import test_tier_workflow as workflow  # noqa: E402

NEW = ("ocusec", "whours", "wage_no_compen", "unitwage")


def briefed(script, kind="section_find_task"):
    """The variables of the brief of each find session, in session order."""
    return [[entry["variable"] for entry in item["opening"]["section_brief"]]
            for item in script.sessions if item.get("kind") == kind]


def tasks(script):
    """The variables of the tasks of each fill session, in session order."""
    return [[task["variable"] for task in item["opening"]["tasks"]["variables"]]
            for item in script.sessions if item.get("kind") == "section_fill_task"]


class TierRunCase(JobRunCase):
    """The fixture of test_tier_workflow, with a source column and a
    proposal for each of the four new tier 1 variables."""

    @staticmethod
    def with_new(script):
        script.find_columns["ocusec"] = ["q_work"]
        script.proposals["ocusec"] = lambda _opening: job_copy(
            "ocusec", "q_work", scope_lstatus=True)
        for name in ("wage_no_compen", "unitwage"):
            script.find_columns[name] = ["hours"]
            script.proposals[name] = lambda _opening, name=name: unresolved(name)
        return script

    def tier_script(self):
        return self.with_new(workflow.TierWorkflowTests.tier_script(self))

    def section_script(self):
        return self.with_new(self.script())

    def run_selected(self, script, section, decisions, *, prerequisites=True):
        return workflow.TierWorkflowTests.run_selected(
            self, script, section, decisions, prerequisites=prerequisites)


class TheFourVariablesTests(TierRunCase):
    def test_the_four_variables_are_tier_1_variables_with_their_parents(self):
        names = set(schema_catalog.TIER1_VARIABLES)
        self.assertTrue(set(NEW) <= names)
        for name in NEW:
            with self.subTest(variable=name):
                self.assertTrue(set(schema_catalog.NEEDS[name]) <= names)
        # The other direction: the JOB and WAGE agents keep their variables,
        # and a JOB variable that the owner did not name stays out.
        self.assertIn("whours", schema_catalog.agent_variables("JOB"))
        self.assertEqual(("wage_no_compen", "unitwage"),
                         schema_catalog.agent_variables("WAGE"))
        for name in ("contract", "firmsize_l", "firmsize_u", "nlfreason"):
            self.assertNotIn(name, names)

    def test_the_tier_1_find_and_fill_cover_the_four_variables(self):
        script = self.tier_script()
        code, lines = self.run_selected(script, "TIER1", {
            name: "a" for name in ("age", "minlaborage", "lstatus", "icls_v")})
        self.assertEqual(0, code, "\n".join(lines))
        finds = briefed(script)
        self.assertEqual(1, len(finds))
        for name in NEW:
            with self.subTest(variable=name):
                self.assertIn(name, finds[0])
                self.assertTrue(any(name in fill for fill in tasks(script)))
        self.assertNotIn("firmsize_l", finds[0])
        self.assertEqual(["TIER1"], sorted(set(script.sections("section_fill_task"))))
        cards = rf.shown_cards(lines)
        for name in NEW:
            with self.subTest(card=name):
                self.assertLess(cards.index("lstatus"), cards.index(name))
        self.assertLess(cards.index("wage_no_compen"), cards.index("unitwage"))

    def test_a_wage_run_keeps_its_own_find_and_fill(self):
        script = self.section_script()
        code, lines = self.run_selected(script, "WAGE", {
            name: "a" for name in ("age", "minlaborage", "lstatus", "icls_v")})
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["DEM", "LS", "WAGE"], script.sections("section_fill_task"))
        self.assertEqual(["wage_no_compen", "unitwage"], tasks(script)[-1])
        self.assertNotIn("TIER1", script.sections("section_find_task"))
        self.assertEqual(["wage_no_compen", "unitwage"], briefed(script)[-1])
        cards = rf.shown_cards(lines)
        self.assertLess(cards.index("lstatus"), cards.index("wage_no_compen"))
        self.assertNotIn("empstat", cards)
        replay = section_run.RunState()
        section_run.replay_saved(self.survey, state=replay)
        self.assertIn("lstatus", replay.approved)


class TheSavedPayloadTests(rf.RunCase):
    """A Tier 1 payload saved before the change holds 19 variables. The scan
    calls it stale, so the start check asks before a rebuild."""

    OLD = tuple(name for name in schema_catalog.TIER1_VARIABLES if name not in NEW)

    def test_a_saved_payload_of_19_variables_is_stale(self):
        import payload_builder  # noqa: PLC0415
        import resume_scan  # noqa: PLC0415

        self.assertEqual(19, len(self.OLD))
        payload_builder.build_and_persist_payload(
            self.survey, section="TIER1", assigned_variables=self.OLD)
        state = resume_scan.payload_status(
            self.survey, "TIER1", variables=section_run.payload_variables("TIER1"))
        self.assertEqual("stale", state.state)
        self.assertEqual(resume_scan.VARIABLES_CHANGED, state.detail)
        # The other direction: the same payload is current for its own list.
        same = resume_scan.payload_status(self.survey, "TIER1", variables=self.OLD)
        self.assertEqual("current", same.state)


if __name__ == "__main__":
    rf.unittest.main()
