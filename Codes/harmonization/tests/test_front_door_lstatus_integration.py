"""One offline, fixture-backed test of the complete lstatus front door.

The test deliberately crosses the public ``harmonize.run`` boundary.  It uses
the same synthetic approved assembly as the payload-builder tests and replaces
only the paid model transport with a one-request scripted runner.  Payload
construction, proposal validation and persistence, restricted execution,
checking, console review, and the human decision all remain real.

CHANGED (2026-10-05, option B): the front door of lstatus is the front door
of the labor-status agent (``--section LS``, harmonize.continue_with_section).
The test of the pilot front door (harmonize.continue_with_lstatus, its one
lstatus session, its automatic revision and its routing-only approval) is
gone with that front door and with lstatus_pilot.run. The lstatus review
(2026-10-04), finding F36: "The pilot front door and the routing-only texts
are dead in production, but the tests keep them." The new test crosses the
same boundary: the plan page, the yes, the start check, the questionnaire
read, the LS fill of minlaborage, lstatus and icls_v, the three cards and
the approvals, with the labor-age rule applied (the age of the invented
survey is approved first). ``_proposal`` stays: the run fixtures build the
invented lstatus proposal with it. Every name and value is invented.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest import mock


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import harmonize  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
from test_schema_catalog import lstatus_routing  # noqa: E402


def _proposal(opening: dict) -> dict:
    """Return one schema-valid partial lstatus proposal for the fixture."""
    shared = opening["shared_payload"]
    task = opening["variable_task"]
    document_id = shared["questionnaires"]["documents"][0]["id"]
    proposal = lstatus_routing()
    proposal.update({
        "survey_id": shared["survey"]["id"],
        "input_revision": shared["input_revision"],
        "shared_payload_sha256": task["shared_payload"]["sha256"],
        "status": "partial",
        "sources": [{
            "id": "q_work",
            "kind": "raw_answer",
            "missing_codes": [],
        }],
        "evidence": [
            {
                "id": "question-work",
                "kind": "questionnaire",
                "reference": f"{document_id}:Q1",
                "page": 1,
                "quote": None,
            },
            {
                "id": "profile-work",
                "kind": "profile",
                "reference": "q_work",
                "page": None,
                "quote": None,
            },
        ],
        "questions": [{
            "id": "Q1",
            "document_id": document_id,
            "printed_id": "Q1",
            "page": 1,
            "text_en": "Did you work for pay or profit last week?",
            "wording": "original_english",
            "response_type": "single_choice",
            "options": [
                {"code": 1, "text_en": "Yes"},
                {"code": 2, "text_en": "No"},
            ],
            "universe": "All people in the synthetic fixture",
            "routing": None,
            "applies_if": {"always": True},
            "reference_period": "Last seven days",
            "evidence_refs": ["question-work"],
        }],
        "bindings": [{
            "question_id": "Q1",
            "status": "matched",
            "source_ids": ["q_work"],
            "code_map": [
                {"question_code": 1, "source_id": "q_work",
                 "stored_codes": [1]},
                {"question_code": 2, "source_id": "q_work",
                 "stored_codes": [2]},
            ],
            "explanation": "The assembled q_work column stores the printed answers.",
        }],
        "construction": {
            "strategy": "multi_question_construction",
            # D1: every lstatus route carries its questionnaire logic.
            "routes": [
                {
                    "when": {
                        "input": {"question_id": "Q1"},
                        "operator": "eq",
                        "value": 1,
                    },
                    "questionnaire_when": {
                        "input": {"question_id": "Q1"},
                        "operator": "eq",
                        "value": 1,
                    },
                    "assign": {"variable": "lstatus", "value": 1},
                    "evidence_refs": ["question-work", "profile-work"],
                    "explanation": "A yes establishes the supported employment route.",
                },
                {
                    "when": {"always": True},
                    "questionnaire_when": {"always": True},
                    "assign": {"variable": "lstatus", "value": 3},
                    "evidence_refs": ["question-work", "profile-work"],
                    "explanation": (
                        "The fixture has no unemployment questions, so this is a "
                        "deliberately limited residual route for integration testing."
                    ),
                },
            ],
            "assignment_policy": "first_conclusive_route",
            "otherwise": "unresolved_missing",
            "unknown_conditions": "preserve_unknown",
            "evidence_refs": ["question-work", "profile-work"],
            "explanation": "Use the only labor question present in the fixture.",
        },
        "limitations": [{
            "affected_refs": ["Q1"],
            "issue": "The fixture has no job-search or availability questions.",
            "needed_evidence": "Unemployment questions would be needed in a real run.",
        }],
    })
    proposal["scope"]["row_unit"] = shared["scope"]["row_unit"]
    # F11: the domain keeps only the own-use treatment, so the fixture sets
    # no evidence references in it.
    return proposal


class FrontDoorLaborAgentTests(unittest.TestCase):
    """CHANGED (2026-10-05, option B): the test of the pilot front door
    (test_yes_to_approved_lstatus_crosses_the_whole_offline_flow) is gone
    with harmonize.continue_with_lstatus. This test crosses harmonize.run for
    the labor-status agent."""

    def test_yes_to_the_ls_agent_crosses_the_whole_offline_flow(self):
        import functools  # noqa: PLC0415

        import run_fixtures as rf  # noqa: PLC0415 - it imports this module
        import section_session  # noqa: PLC0415
        from test_section_run import benchmark_answers, retry_answers  # noqa: PLC0415

        case = rf.RunCase(methodName="setUp")
        case.setUp()
        self.addCleanup(case.doCleanups)
        # The labor-age rule needs the approved age (decision D1).
        rf.approve_age(case)
        script = rf.RunScript()
        answers = iter(["yes", "yes", *benchmark_answers(case.survey),
                        *retry_answers(case.survey, ("LS",)), "a", "a", "a"])
        prompts = []
        lines = []

        def ask(prompt):
            prompts.append(prompt)
            try:
                return next(answers)
            except StopIteration:
                self.fail(f"unexpected extra prompt: {prompt}")

        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=script.factory):
            code = harmonize.run(
                case.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append,
                after_confirmation=functools.partial(
                    harmonize.continue_with_section, section="LS"),
                section="LS")
        shown = "\n".join(lines)
        self.assertEqual(0, code, shown)
        # One questionnaire read and one fill of the three variables; no
        # lstatus session and no revision.
        self.assertEqual(["questionnaire_read_task", "section_fill_task"],
                         script.kinds())
        fill = script.sessions[1]["opening"]
        self.assertEqual(["minlaborage", "lstatus", "icls_v"],
                         [task["variable"] for task in fill["tasks"]["variables"]])
        self.assertIn("lstatus", fill["runtime"]["route_variables"])
        self.assertIn("column_index", fill["evidence"])
        self.assertEqual(["minlaborage", "lstatus", "icls_v"], rf.shown_cards(lines))
        self.assertIn("lstatus approved", shown)
        self.assertNotIn("Labor-status routing approved", shown)
        self.assertNotIn("labor-age rule pending", shown)
        # The LS page names the read in its find row.
        # CHANGED (2026-10-20, find limit): the read of LS has 20 requests
        # (session_limits.find_requests). The assertion formatted the line
        # with limit=10. Owner, 2026-10-20: "20* and tier 1 200".
        self.assertIn(plan_page.LS_FIND.format(limit=20), " ".join(shown.split()))

        harmonization = case.work
        current = json.loads(
            (harmonization / "variables" / "lstatus" / "current.json")
            .read_text(encoding="utf-8"))
        attempt = harmonization / current["attempt_ref"]
        task = json.loads((attempt / "task.json").read_text(encoding="utf-8"))
        self.assertEqual("section-fill", task["agent"])
        self.assertEqual("LS", task["section"])
        # The fill writes comparison.json for a variable of the comparison
        # tools (benchmark_tools.COMPARISONS), as for every fill slot.
        self.assertEqual(
            {
                "task.json", "proposal.json", "acceptance.json",
                "comparison.json",
                proposal_review.RENDERED_BLOCK, proposal_review.RESULT_RECORD,
                proposal_review.CHECKER_RECORD, proposal_review.APPROVAL_RECORD,
            },
            {path.name for path in attempt.iterdir()},
        )
        approval = json.loads((attempt / proposal_review.APPROVAL_RECORD)
                              .read_text(encoding="utf-8"))
        self.assertEqual(proposal_review.COMPLETE_LSTATUS_RESULT,
                         approval["approval_scope"])
        result = json.loads(
            (attempt / proposal_review.RESULT_RECORD).read_text(encoding="utf-8"))
        self.assertEqual("applied", result["diagnostics"]["labor_age_gate"]["status"])
        distribution = {item["label"]: item["rows"]
                        for item in result["summary"]["distribution"]}
        self.assertEqual(2, distribution["Employed"])
        self.assertEqual(2, distribution["Outside the labor force"])
        block = (attempt / proposal_review.RENDERED_BLOCK).read_text(encoding="utf-8")
        self.assertIn("replace lstatus = . if age < minlaborage", block)
        self.assertTrue(any(line.startswith("MAP") for line in lines))
        self.assertTrue(any(line.startswith("SOURCE") for line in lines))


if __name__ == "__main__":
    unittest.main()
