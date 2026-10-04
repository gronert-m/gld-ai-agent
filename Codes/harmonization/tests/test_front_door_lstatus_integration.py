"""One offline, fixture-backed test of the complete lstatus front door.

The test deliberately crosses the public ``harmonize.run`` boundary.  It uses
the same synthetic approved assembly as the payload-builder tests and replaces
only the paid model transport with a one-request scripted runner.  Payload
construction, proposal validation and persistence, restricted execution,
checking, console review, and the human decision all remain real.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest import mock


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import harmonize  # noqa: E402
import lstatus_pilot  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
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


class _ScriptedRunner:
    """A one-request model stand-in that still uses the real dispatch path."""

    def __init__(self, dispatch, observer):
        self.dispatch = dispatch
        self.observer = observer
        self.requests = 0
        self.documents = []
        self.accepted = False
        self.should_stop = None

    def configure_limits(self, *, max_requests, should_stop):
        self.max_requests = max_requests
        self.should_stop = should_stop

    def queue_documents(self, documents):
        self.documents.extend(dict(item) for item in documents)
        return len(documents)

    def run_turn(self, text, *, retry_text=None):
        self.requests += 1
        opening = json.loads(text)
        # CHANGED (2026-09-29, questionnaire read): the first session reads
        # the questionnaire and submits one extract.
        if opening.get("message_type") == "questionnaire_read_task":
            document = opening["questionnaires"][0]["document_id"]
            reply = json.loads(self.dispatch("submit_questionnaire_extract", {
                "questions": [{
                    "id": "Q1", "document_id": document, "printed_id": "Q1",
                    "page": 1, "text_en": "Did you work last week?",
                    "text_original": None, "wording": "original_english",
                    "response_type": "single_choice",
                    "options": [
                        {"code": 1, "text_en": "Yes", "text_original": None},
                        {"code": 2, "text_en": "No", "text_original": None},
                    ],
                    "universe": "Everyone", "routing": None,
                    "reference_period": "last week",
                }],
                "labor_universe": None,
            }))
            self.accepted = reply.get("status") == "accepted"
            if self.observer is not None:
                self.observer({"request_no": self.requests,
                               "status": "completed", "input_tokens": 100,
                               "output_tokens": 25,
                               "tool_calls": ["submit_questionnaire_extract"],
                               "outcomes": ["dispatched"],
                               "empty_reply": False, "elapsed_seconds": 0.1})
            return "Extract submitted."
        reply = json.loads(self.dispatch("submit_variable_proposal", {
            "variable": "lstatus",
            "proposal": _proposal(opening),
        }))
        if reply.get("status") != "accepted":
            raise lstatus_pilot.LstatusPilotError(
                f"scripted proposal was not accepted: {reply}"
            )
        self.accepted = True
        if self.observer is not None:
            self.observer({
                "request_no": self.requests,
                "status": "completed",
                "input_tokens": 100,
                "output_tokens": 25,
                "reasoning_tokens": 5,
                "tool_calls": ["submit_variable_proposal"],
                "outcomes": ["dispatched"],
                "empty_reply": False,
                "elapsed_seconds": 0.1,
            })
        return "Proposal submitted."

    def usage(self):
        return {"requests": self.requests, "input_tokens": 100,
                "output_tokens": 25}


class FrontDoorLstatusIntegrationTests(unittest.TestCase):
    def test_yes_to_approved_lstatus_crosses_the_whole_offline_flow(self):
        fixture = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload"
        )
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.plant()

        # CHANGED (2026-10-01, B4b item 15): the answers were ("yes",
        # "approve", "reviewed") with 3 prompts. [a] approves a review result
        # at once now, so the answers are ("yes", "approve") with 2 prompts.
        # Owner, 2026-10-01: "Can we also remove the checker in the output?
        # we dont need that". The spec: "The "Type reviewed" prompt goes
        # away."
        answers = iter(["yes", "approve"])
        prompts = []
        lines = []
        runners = []

        def ask(prompt):
            prompts.append(prompt)
            try:
                return next(answers)
            except StopIteration:
                self.fail(f"unexpected extra prompt: {prompt}")

        def runner_factory(_provider, _system, _tools, dispatch, *, observer=None):
            runner = _ScriptedRunner(dispatch, observer)
            runners.append(runner)
            return runner

        with mock.patch.object(
            lstatus_pilot.section_session.readiness_chat,
            "build_runner",
            side_effect=runner_factory,
        ):
            code = harmonize.run(
                fixture.survey,
                gld_schema=plan_page.DEFAULT_SCHEMA,
                ask=ask,
                say=lines.append,
                after_confirmation=harmonize.continue_with_lstatus,
            )

        self.assertEqual(0, code, "\n".join(lines))
        # CHANGED (2026-09-29, lstatus MVP): the scripted proposal is partial,
        # so the agent revises it once. The second session is that revision,
        # and the approved attempt names the first one. A result that only
        # needs review gets no revision.
        # CHANGED (2026-09-29, questionnaire read): the first session reads
        # the questionnaire with the full PDFs. The labor-status session and
        # its revision get the extract as text and no full PDF.
        self.assertEqual(3, len(runners))
        self.assertEqual([1, 1, 1], [runner.requests for runner in runners])
        self.assertTrue(all(runner.accepted for runner in runners))
        self.assertTrue(runners[0].documents)
        self.assertEqual([], runners[1].documents)
        self.assertEqual([], runners[2].documents)
        self.assertEqual(2, len(prompts))
        # CHANGED (2026-09-29, card keys): the revision line says why, and
        # a line longer than the window continues on the next line.
        joined = " ".join(line.strip() for line in lines)
        self.assertIn("The proposal is partial (0 people have no labor status), "
                      + lstatus_pilot.REVISION_MESSAGE, joined)

        harmonization = fixture.work / "harmonization"
        current = json.loads(
            (harmonization / "variables" / "lstatus" / "current.json")
            .read_text(encoding="utf-8")
        )
        attempt = harmonization / current["attempt_ref"]
        task = json.loads((attempt / "task.json").read_text(encoding="utf-8"))
        self.assertTrue((attempt.parent / task["revision_of"]).is_dir())
        self.assertEqual(
            {
                "task.json", "proposal.json", "acceptance.json",
                proposal_review.RENDERED_BLOCK, proposal_review.RESULT_RECORD,
                proposal_review.CHECKER_RECORD, proposal_review.APPROVAL_RECORD,
            },
            {path.name for path in attempt.iterdir()},
        )
        result = json.loads(
            (attempt / proposal_review.RESULT_RECORD).read_text(encoding="utf-8")
        )
        distribution = {
            item["label"]: item["rows"]
            for item in result["summary"]["distribution"]
        }
        self.assertEqual(2, distribution["Employed"])
        self.assertEqual(2, distribution["Outside the labor force"])

        shown = "\n".join(lines)
        self.assertIn("calculate/check routing", shown)
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R10: the line about the
        # stored labels is gone.
        self.assertNotIn("No reviewed labels", shown)
        # CHANGED (2026-10-04, lstatus fix A3, F26): the assertion was
        # 'Labor-status proposal received'. The lstatus lines name the variable as the
        # lines of the other cards do. Owner, 2026-10-04: "yes" to "card
        # fixes now".
        self.assertIn("lstatus proposal received", shown)
        # CHANGED (2026-09-29, lstatus MVP): the review is the card. The
        # SOURCE block lists each questionnaire file the model received.
        # CHANGED (2026-10-02, card cuts): SOURCE has no questionnaire rows
        # now. The plan page and the questionnaire prompt name the same
        # files. Owner, 2026-10-02: "Yes to the four options in screen
        # report".
        self.assertTrue(any(line.startswith("MAP") for line in lines))
        self.assertTrue(any(line.startswith("SOURCE") for line in lines))
        self.assertFalse(any(line.strip().startswith("questionnaire  ")
                             and line.strip().endswith(".pdf") for line in lines))
        self.assertIn("approval applies to routing logic only", shown)
        self.assertIn(
            "Labor-status routing approved; the labor-age rule remains pending",
            shown,
        )
        self.assertIn(lstatus_pilot.ROUTING_FINISHED_MESSAGE, shown)


if __name__ == "__main__":
    unittest.main()
