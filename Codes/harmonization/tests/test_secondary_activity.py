"""The scripted whole run of the agent Secondary activity (section 10).

Added (2026-11-12, section 10). Owner, 2026-11-12: "I want another find and
fill a section after wage for secondary activity" and "Yes, the pairs are
correct. And yes, section 10 should be one section because it's a simple
task."

The survey is the invented survey of the B2 whole run (test_whole_run_b2.py,
TST_2024_LFS) with three invented second-job columns: weekly hours, an
industry code and an occupation code. Rows 1 and 3 are employed, and they
hold a second job. Every column, code and value in here is invented. One
scripted runner answers every session, so no model call and no network call
happen. Payload construction, the finds, the fills, the executor, the Stata
render, the checks, the cards, the decisions and the export stay real.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests", HERE.parents[1] / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import export_do  # noqa: E402
import export_verify  # noqa: E402
import resume_scan  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import survey_run  # noqa: E402
import test_whole_run_b2 as b2  # noqa: E402
from test_classification_run import with_lstatus  # noqa: E402
from test_constructions import pad_proposal  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402

SECOND = schema_catalog.agent_variables("SEC")
# The invented second-job columns of the four invented rows. Rows 2 and 4
# are not employed, so they hold no second job.
EXTRA = {
    "Hours2": [10, None, 5, None],
    "IndCode2": [8530, None, 114, None],
    "OccCode2": [5120, None, 1111, None],
}
# The cards of section 10 that the script approves. Every other card of the
# section has no source on this fixture and gets [k].
APPROVE = ("whours_2", "industrycat_isic_2", "industrycat10_2", "industrycat4_2",
           "occup_isco_2", "occup_2", "occup_skill_2")


def second_hours(_opening):
    """The invented weekly hours of the second job, copied."""
    proposal = base("whours_2")
    proposal["sources"] = [source("Hours2")]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": "Hours2",
                             "page": None, "quote": None}]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "direct_copy", "source_id": "Hours2", "conversion": "identity",
        "evidence_refs": ["e1"], "explanation": "The invented second-job hours."}
    return proposal


def second_industry(opening):
    return with_lstatus(pad_proposal("industrycat_isic_2", column="IndCode2"), opening)


def second_occupation(opening):
    proposal = with_lstatus(pad_proposal("occup_isco_2", column="OccCode2"), opening)
    proposal["domain"]["target_revision"] = "isco_2008"
    proposal["domain"]["inspection_request"]["reference_revisions"] = ["isco_2008"]
    return proposal


def asker(questions):
    """The answers of the B2 whole run: [a] once on each card of
    b2.APPROVE, [k] on every other card, and Enter at the question of
    the review after the last card and at the list of the cards of an
    earlier run."""
    asked: list[str] = []

    def ask(prompt):
        questions.append(prompt)
        if len(questions) > 2000:
            raise AssertionError("The run asked too many questions.")
        if prompt.startswith((section_run.REVIEW_QUESTION,
                              section_run.EARLIER_QUESTION)):
            return ""
        name = prompt.rstrip().rsplit(" ", 1)[0]
        answer = "a" if name in b2.APPROVE and name not in asked else "k"
        asked.append(name)
        return answer

    return ask


class SecondaryActivityRunTests(b2.WholeRunB2Tests):
    # The tests of the B2 whole run stay in their own file.
    test_the_whole_run_shows_the_new_cards = None
    test_t_keeps_the_quarter_in_the_keys_of_the_whole_run = None
    test_the_weight_card_gives_the_ratio_with_a_population = None

    def setUp(self):
        with mock.patch.dict(b2.EXTRA, EXTRA):
            super().setUp()
        self.script.find_columns.update({
            "whours_2": ["Hours2"], "industrycat_isic_2": ["IndCode2"],
            "occup_isco_2": ["OccCode2"]})
        self.script.proposals.update({
            "whours_2": second_hours, "industrycat_isic_2": second_industry,
            "occup_isco_2": second_occupation})
        approve = mock.patch.object(b2, "APPROVE", (*b2.APPROVE, *APPROVE))
        approve.start()
        self.addCleanup(approve.stop)

    def test_the_table_puts_the_tenth_agent_after_wage(self):
        codes = list(schema_catalog.AGENT_CODES)
        self.assertEqual(10, len(codes))
        self.assertEqual(codes.index("WAGE") + 1, codes.index("SEC"))
        self.assertEqual(
            ("empstat_2", "ocusec_2", "whours_2", "industry_orig_2",
             "industrycat_isic_2", "industrycat10_2", "occup_orig_2", "occup_isco_2",
             "occup_2", "wage_no_compen_2", "unitwage_2"), SECOND)
        for name in SECOND:
            with self.subTest(variable=name):
                primary = schema_catalog.primary_of(name)
                self.assertEqual(name, primary + "_2")
                self.assertIsNotNone(schema_catalog.agent_of(primary))
        self.assertEqual({"active": 62, "automatic": 6, "deferred": 7},
                         {key: len(value) for key, value in
                          schema_catalog.catalog_scopes().items()})
        self.assertEqual(("SEC", 3, 11), schema_catalog.card_place("whours_2"))
        self.assertEqual(("SEC", None, 11), schema_catalog.card_place("occup_skill_2"))
        # The versions are those of the primary job.
        self.assertEqual("isic_version",
                         schema_catalog.version_variable("industrycat_isic_2"))
        self.assertEqual("isco_version", schema_catalog.version_variable("occup_isco_2"))
        self.assertNotIn("isic_version", SECOND)

    def test_section_10_runs_after_wage_and_gives_its_cards(self):
        code, text, asked = self.run_all()
        self.assertEqual(0, code, text)
        # One find and one fill of the section, each after the WAGE session.
        for kind in ("find", "fill"):
            sections = self.script.sections(f"section_{kind}_task")
            self.assertEqual(1, sections.count("SEC"), (kind, sections))
            self.assertEqual("SEC", sections[-1], (kind, sections))
        finds = self.script.sections("section_find_task")
        self.assertEqual(finds.index("WAGE") + 1, finds.index("SEC"), finds)
        # The cards of the section come after the last WAGE card, in card
        # order, and each automatic card follows its parent.
        cards = [name for name in SECOND for name in
                 (name, *schema_catalog.AUTOMATIC_AFTER.get(name, ()))]
        self.assertEqual(13, len(cards))
        shown = [name for name in dict.fromkeys(asked) if name in cards]
        self.assertEqual(cards, shown)
        self.assertLess(asked.index("unitwage"), asked.index("empstat_2"))
        # The title of a card names the section and the place.
        card = self.card(text, "whours_2")
        self.assertTrue(card.startswith("Labour (SEC) 3/11 - whours_2\n"), card[:80])
        self.assertIn("whours_2 approved", text)
        # Code derives the two broad variables from the approved detailed
        # codes, with the versions of the primary job.
        card = " ".join(self.card(text, "industrycat10_2").split())
        self.assertIn("industrycat10_2 from industrycat_isic_2 (isic_4)", card)
        self.assertEqual(
            ("calculation_or_derivation", "isic_broad_group", "industrycat_isic_2",
             "isic_4"),
            tuple(self.proposal("industrycat10_2")["construction"][name] for name in
                  ("strategy", "operation", "detail_variable", "version")))
        self.assertIn("occup_2 from the first digit of occup_isco_2 (isco_2008)",
                      self.card(text, "occup_2"))
        self.assertEqual(
            ("isco_major_group", "occup_isco_2", "isco_2008"),
            tuple(self.proposal("occup_2")["construction"][name] for name in
                  ("operation", "detail_variable", "version")))
        # The two automatic cards, after their parents, each approved.
        for child, parent in (("industrycat4_2", "industrycat10_2"),
                              ("occup_skill_2", "occup_2")):
            self.assertEqual(asked.index(parent) + 1, asked.index(child), child)
            self.assertIn(f"{child} approved", text)
            self.assertIn(f"computed by code from the approved {parent}",
                          " ".join(self.card(text, child).split()))
        for name in APPROVE:
            self.assertIn(f"{name} approved", text)
        # The section has no version card of its own.
        self.assertEqual(1, asked.count("industrycat_isic"))
        # The second run shows no card and asks no model.
        sessions = len(self.script.sessions)
        questions: list[str] = []
        lines: list[str] = []
        code = survey_run.run(self.survey, say=lines.append, ask=asker(questions),
                              runner_factory=self.script.factory)
        self.assertEqual(0, code, "\n".join(lines)[-3000:])
        self.assertEqual(sessions, len(self.script.sessions))
        self.assertEqual([], [prompt for prompt in questions
                              if prompt.rstrip().rsplit(" ", 1)[0] in APPROVE])

    @unittest.skipUnless(os.environ.get("GLD_STATA_EXE"),
                         "Set GLD_STATA_EXE for the Stata check of the export")
    def test_the_export_writes_the_blocks_and_passes_the_stata_check(self):
        import assembly  # noqa: PLC0415

        # The payload fixture has a fake merge that this survey does not use.
        plan_path = self.case.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text())
        plan["steps"] = []
        plan["stata"]["final_run"]["plan_fingerprint"] = assembly.plan_fingerprint(plan)
        plan_path.write_text(json.dumps(plan, indent=2) + "\n")
        code, text, _asked = self.run_all()
        self.assertEqual(0, code, text)
        result = export_do.export_survey(self.survey)
        self.assertTrue(set(APPROVE) <= set(result.included), result.pending)
        do_file = result.path.read_text(encoding="utf-8")
        for name in APPROVE:
            with self.subTest(block=name):
                start = do_file.index(f"*<_{name}_>")
                block = do_file[start:do_file.index(f"*</_{name}_>", start)]
                self.assertNotRegex(block, rf'gen \w* ?{name} = (\.|"")\n\s*label')
        self.assertIn("recode industrycat4_2 (1 = 1) (2 3 4 5 = 2) (6 7 8 9 = 3) (10 = 4)",
                      do_file)
        self.assertIn("replace occup_skill_2 = 3 if inrange(occup_2, 1, 3)", do_file)
        report = export_verify.verify_export(result,
                                             stata_exe=os.environ["GLD_STATA_EXE"])
        self.assertEqual("passed", report["status"], report)
        self.assertEqual(len(result.included), report["variables_compared"])


class NineAgentsKeepTheirWorkTests(b2.WholeRunB2Tests):
    """A survey with saved work of the nine agents gets no rebuild question
    for them. Only the new agent has no saved work."""

    test_the_whole_run_shows_the_new_cards = None
    test_t_keeps_the_quarter_in_the_keys_of_the_whole_run = None
    test_the_weight_card_gives_the_ratio_with_a_population = None

    def sections_of(self, sessions):
        return {item.get("section") or item["opening"].get("section")
                for item in sessions}

    def test_the_nine_payloads_stay_current_and_only_section_10_runs(self):
        nine = [code for code in schema_catalog.AGENT_CODES if code != "SEC"]
        self.assertEqual(9, len(nine))
        # The saved work of before: each of the nine agents runs alone, and
        # the section of the second job never runs.
        first: list[str] = []
        for code in nine:
            lines: list[str] = []
            status = section_run.run(self.survey, section=code, say=lines.append,
                                     ask=asker(first),
                                     runner_factory=self.script.factory)
            self.assertEqual(0, status, (code, "\n".join(lines)[-2000:]))
        before = len(self.script.sessions)
        self.assertNotIn("SEC", self.sections_of(self.script.sessions))
        scan = resume_scan.scan(self.survey)
        self.assertEqual((), tuple(scan.stale_agents()))
        states = {agent.code: [item.state for item in agent.payloads]
                  for agent in scan.agents}
        for code in nine:
            self.assertEqual(["current"], states[code], code)
        self.assertEqual(["none"], states["SEC"])
        # The whole run: no rebuild question, and only the new agent asks
        # the model.
        questions: list[str] = []
        lines = []
        status = survey_run.run(self.survey, say=lines.append, ask=asker(questions),
                                runner_factory=self.script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, status, (len(questions), questions[-3:], text[-3000:]))
        self.assertNotIn("rebuild", " ".join(questions).lower())
        self.assertNotIn("rebuild", text.lower())
        self.assertNotIn("payload changed", text.lower())
        new = self.script.sessions[before:]
        self.assertTrue(new)
        self.assertEqual({"SEC"}, self.sections_of(new))


if __name__ == "__main__":
    unittest.main()
