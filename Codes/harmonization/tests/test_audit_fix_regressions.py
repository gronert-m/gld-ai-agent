"""Focused regressions for the proposal-only lstatus audit fixes."""
from __future__ import annotations

import base64
import functools
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import openpyxl

HERE = Path(__file__).resolve().parent
HARMONIZATION = HERE.parent
READINESS = HERE.parents[1] / "readiness"
for folder in (HERE, HARMONIZATION, READINESS):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import proposal_transport  # noqa: E402
import schema_catalog  # noqa: E402
import section_session  # noqa: E402

# CHANGED (2026-10-05, option B): run_lstatus_pilot is gone with the pilot
# loop. Its body was run_variable_agent for lstatus, so the tests run that.
run_lstatus = functools.partial(section_session.run_variable_agent,
                                variable="lstatus")
from test_schema_catalog import age_exact, lstatus_routing  # noqa: E402
from test_section_session import _text_pdf  # noqa: E402


def _shared_sha(payload):
    encoded = (json.dumps(
        payload, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2,
    ) + "\n").encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _output_schema(variable: str) -> dict:
    path = schema_catalog.ROOT / "output schema" / f"output_{variable}.json"
    return json.loads(path.read_text(encoding="utf-8"))


class ProposalBindingRegressionTests(unittest.TestCase):
    def test_draft_fills_survey_and_row_unit_from_the_trusted_payload(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 1, "i
        # think we need to fix them". F2: code fills the task identity from
        # the trusted payload, so the model no longer copies it.
        trusted = age_exact()

        for field, value in (
            ("survey_id", "ANOTHER_SURVEY"),
            ("row_unit", "household"),
        ):
            with self.subTest(field=field):
                draft = proposal_transport.ProposalDraftSession(
                    expected_variable="age",
                    available_columns=["raw_value"],
                    proposal_schema=_output_schema("age"),
                    expected_input_revision=trusted["input_revision"],
                    expected_shared_payload_sha256=(
                        trusted["shared_payload_sha256"]
                    ),
                    expected_survey_id=trusted["survey_id"],
                    expected_row_unit="person",
                )
                candidate = json.loads(json.dumps(trusted))
                if field == "survey_id":
                    candidate[field] = value
                else:
                    candidate["scope"][field] = value

                proposal, validation = draft.submit(
                    {"variable": "age", "proposal": candidate})

                self.assertEqual(trusted["survey_id"], proposal["survey_id"])
                self.assertEqual("person", proposal["scope"]["row_unit"])
                self.assertEqual(trusted, proposal)
                self.assertTrue(validation["schema_valid"])
                self.assertEqual(1, draft.revision)
                self.assertTrue(draft.is_valid)

    def test_lstatus_question_references_are_not_checked_against_the_manifest(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled, "if they are
        # not important or add little value, then lets just remove". F10: a
        # citation changes no number. The page reader skips a bad citation
        # and the quote check shows it as missing evidence.
        trusted = lstatus_routing()

        for field, value in (
            ("document_id", "untrusted-form"),
            ("page", 2),
        ):
            with self.subTest(field=field):
                draft = proposal_transport.ProposalDraftSession(
                    expected_variable="lstatus",
                    available_columns=["q1", "q2"],
                    proposal_schema=_output_schema("lstatus"),
                    expected_input_revision=trusted["input_revision"],
                    expected_shared_payload_sha256=(
                        trusted["shared_payload_sha256"]
                    ),
                    expected_survey_id=trusted["survey_id"],
                    expected_row_unit="person",
                    questionnaire_documents={"synthetic-form": 1},
                )
                candidate = json.loads(json.dumps(trusted))
                candidate["questions"][0][field] = value

                proposal, validation = draft.submit(
                    {"variable": "lstatus", "proposal": candidate})

                self.assertEqual(value, proposal["questions"][0][field])
                self.assertTrue(validation["schema_valid"])
                self.assertTrue(draft.is_valid)


class _AlwaysInvalidDraft:
    def __init__(self, **_kwargs):
        self.revision = 0
        self.has_draft = False
        self.is_valid = False
        self.submit_calls = 0
        self.repair_calls = 0

    def submit(self, _arguments):
        self.submit_calls += 1
        self.revision += 1
        self.has_draft = True
        raise proposal_transport.ProposalRepairRequired(
            "The draft is invalid.",
            base_revision=self.revision,
            locations=("/status",),
        )

    def repair(self, _arguments):
        self.repair_calls += 1
        self.revision += 1
        raise proposal_transport.ProposalRepairRequired(
            "The repaired draft is still invalid.",
            base_revision=self.revision,
            locations=("/status",),
        )

    def accepted(self):
        raise proposal_transport.ProposalTransportError("not valid")


class _InertRunner:
    def __init__(self, dispatch, observer=None, action=None):
        self.dispatch = dispatch
        self.observer = observer
        self.action = action

    def configure_limits(self, *, max_requests, should_stop):
        self.max_requests = max_requests
        self.should_stop = should_stop

    def queue_documents(self, documents):
        return len(documents)

    def run_turn(self, _text, *, retry_text=None):
        if self.observer is not None:
            self.observer({
                "request_no": 1,
                "status": "completed",
                "input_tokens": 10,
                "output_tokens": 5,
                "tool_calls": [proposal_transport.TOOL_NAME],
                "outcomes": ["dispatched"],
                "empty_reply": False,
                "elapsed_seconds": 0.01,
            })
        if self.action is not None:
            self.action(self.dispatch)
        return "done"

    def usage(self):
        return {"requests": 1, "input_tokens": 10, "output_tokens": 5}


class LstatusAuditRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.survey = Path(self.temporary.name) / "GEO_2024_LFS"
        self.pdf = _text_pdf(
            self.survey / "Doc" / "Questionnaires" / "labor.pdf",
            ["ORIGINAL QUESTIONNAIRE TOKEN", "Second original page"],
        )
        self.revision = lstatus_routing()["input_revision"]
        self.manifest = [{
            "id": "labor-form",
            "ref": "Doc/Questionnaires/labor.pdf",
            "sha256": hashlib.sha256(self.pdf.read_bytes()).hexdigest(),
            "size": self.pdf.stat().st_size,
            "pages": 2,
        }]
        self.shared = {
            "schema_version": "1.4",
            "survey": {"id": "GEO_2024_LFS"},
            "section": "LAB",
            "assigned_variables": ["lstatus"],
            "input_revision": self.revision,
            "scope": {
                "row_unit": "person",
                "row_key": ["person_id"],
                "row_count": 10,
            },
            "columns": [
                {"variable": "q1", "variable_label": "Worked"},
                {"variable": "q2", "variable_label": "Market"},
            ],
            "questionnaires": {
                "source": "filed_documents",
                "documents": self.manifest,
            },
            "approved_dependencies": {},
        }
        self.categories = {
            "schema_version": "1.2",
            "survey_id": "GEO_2024_LFS",
            "input_revision": self.revision,
            "columns": [
                {
                    "variable": name,
                    "kind": "numeric",
                    "distinct_nonmissing": 2,
                    "status": "enumerated",
                    "withheld_reason": None,
                    "values": [
                        {"raw_value": "1", "value_label": "Yes", "n_obs": 5},
                        {"raw_value": "2", "value_label": "No", "n_obs": 5},
                    ],
                }
                for name in ("q1", "q2")
            ],
        }
        self.shared["categorical_profiles"] = {
            "ref": "categorical-profiles.json",
            "sha256": _shared_sha(self.categories),
        }
        self.task = {
            "schema_version": "1.4",
            "survey_id": "GEO_2024_LFS",
            "section": "LAB",
            "variable": "lstatus",
            "input_revision": self.revision,
            "shared_payload": {
                "ref": "shared-section.json",
                "sha256": _shared_sha(self.shared),
            },
            "output": {"schema": _output_schema("lstatus")},
            "approved_dependencies": {},
        }

    def _session(self, draft):
        def runner_factory(_provider, _system, _tools, dispatch, *, observer=None):
            return _InertRunner(dispatch, observer)

        return section_session.VariableAgentSession(allowed_row_units=section_session.LSTATUS_ROW_UNITS,
            shared_payload=self.shared,
            task_payload=self.task,
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=self.categories,
            proposal_path=self.survey / "Work" / "harmonization" / "proposal.json",
            request_log_path=self.survey / "Work" / "harmonization" / "requests.jsonl",
            attempt_id="attempt-1",
            runner_factory=runner_factory,
            proposal_session_factory=lambda **_kwargs: draft,
            output_root=self.survey / "Work" / "harmonization",
        )

    def _persisted_build(self):
        harmonization = self.survey / "Work" / "harmonization"
        revision = "f" * 64
        root = harmonization / "payloads" / revision
        tasks = root / "tasks"
        tasks.mkdir(parents=True)
        shared_path = root / "shared-section.json"
        task_path = tasks / "lstatus.json"
        categories_path = root / "categorical-profiles.json"
        shared_path.write_text(json.dumps(self.shared), encoding="utf-8")
        task_path.write_text(json.dumps(self.task), encoding="utf-8")
        categories_path.write_text(
            json.dumps(self.categories),
            encoding="utf-8",
        )
        return SimpleNamespace(
            revision=revision,
            root=root,
            shared_path=shared_path,
            categorical_profiles_path=categories_path,
            task_paths={"lstatus": task_path},
        )

    def _valid_proposal(self):
        proposal = lstatus_routing()
        proposal["survey_id"] = "GEO_2024_LFS"
        proposal["input_revision"] = self.revision
        proposal["shared_payload_sha256"] = \
            self.task["shared_payload"]["sha256"]
        for question in proposal["questions"]:
            question["document_id"] = "labor-form"
        return proposal

    def test_questionnaire_reads_verified_cached_bytes_after_source_changes(self):
        original = self.pdf.read_bytes()
        library = section_session.QuestionnaireLibrary(
            self.manifest, {"labor-form": self.pdf}
        )
        _text_pdf(self.pdf, ["CHANGED SOURCE TOKEN"])

        attachment = library.full_attachments()[0]["file_data"].split(",", 1)[1]
        self.assertEqual(original, base64.b64decode(attachment))
        self.assertEqual(1, library.search("ORIGINAL QUESTIONNAIRE TOKEN")["results"][0]["page"])
        # CHANGED (2026-11-12, document search): the assertion was that the
        # search for "CHANGED SOURCE TOKEN" gives no hit. A search whose
        # words are on no single page now gives the pages that hold some of
        # the words, so the original page comes back for "token". The test
        # still proves that no text of the changed file is found: the one
        # hit is partial, holds "token" only, and shows the original line.
        changed = library.search("CHANGED SOURCE TOKEN")["results"]
        self.assertEqual([("partial", ["token"], "1> ORIGINAL QUESTIONNAIRE TOKEN")],
                         [(hit["match"], hit["words"], hit["lines"])
                          for hit in changed])
        self.assertNotIn("CHANGED", json.dumps(changed))
        page = json.loads(str(library.read_pages("labor-form", [1])))
        self.assertIn("ORIGINAL QUESTIONNAIRE TOKEN", page["text_pages"][0]["text"])

    # CHANGED (2026-10-27, check audit): the budget of one submission and
    # two repairs is gone. The test was
    # test_session_allows_one_submit_and_one_invalid_draft_repair, and it
    # asserted the refusal of the second submission, the reply
    # "repair_failed" of the repair and the stop after it. Now a new
    # submission and more repairs are allowed, and the stop after three
    # requests with no progress ends the stuck loop. Owner, 2026-10-26: "Stop
    # being so anal."
    def test_a_stuck_draft_stops_after_three_requests_with_no_progress(self):
        draft = _AlwaysInvalidDraft()
        built = self._session(draft)
        submission = {"variable": "lstatus", "proposal": {"variable": "lstatus"}}
        replies = []

        def request(name, arguments):
            replies.append(json.loads(built.dispatch(name, arguments)))
            built._observe_request({"request_no": len(replies), "status": "completed"})

        request(proposal_transport.TOOL_NAME, submission)
        self.assertEqual(0, built.consecutive_no_progress)
        repair = {
            "variable": "lstatus",
            "base_revision": replies[0]["base_revision"],
            "patch": [{"op": "add", "path": "/status", "value": "partial"}],
        }
        # The same error count at the same place is no progress.
        request(proposal_transport.TOOL_NAME, submission)
        request(proposal_transport.REPAIR_TOOL_NAME, repair)
        self.assertFalse(built.should_stop())
        request(proposal_transport.REPAIR_TOOL_NAME, repair)
        stopped = json.loads(
            built.dispatch(proposal_transport.REPAIR_TOOL_NAME, repair)
        )

        self.assertEqual(["repair_required"] * 4, [reply["status"] for reply in replies])
        self.assertEqual(3, built.consecutive_no_progress)
        self.assertEqual("stopped", stopped["status"])
        self.assertTrue(built.should_stop())
        self.assertEqual(2, draft.submit_calls)
        self.assertEqual(2, draft.repair_calls)
        self.assertFalse(built.proposal_persisted)

    def test_request_log_records_section(self):
        root = self.survey / "Work" / "harmonization"
        path = root / "request-log.jsonl"
        logger = section_session.ValueFreeRequestLog(
            path,
            agent="lstatus-specialist",
            section="LAB",
            variable="lstatus",
            attempt_id="attempt-1",
            output_root=root,
        )
        logger({"request_no": 1, "status": "completed"})

        record = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual("LAB", record["section"])

    def test_pilot_refuses_reused_attempt_directory_without_changing_it(self):
        build = self._persisted_build()
        attempt = (
            self.survey / "Work" / "harmonization" / "variables" /
            "lstatus" / "attempts" / "reused"
        )
        attempt.mkdir(parents=True)
        marker = attempt / "keep.txt"
        marker.write_text("unchanged", encoding="utf-8")

        with self.assertRaisesRegex(section_session.SectionSessionError, "already exists"):
            run_lstatus(
                self.survey,
                build,
                attempt_id="reused",
            )

        self.assertEqual("unchanged", marker.read_text(encoding="utf-8"))
        self.assertEqual([marker], list(attempt.iterdir()))

    def test_pilot_refuses_symlinked_output_tree(self):
        build = self._persisted_build()
        harmonization = build.root.parent.parent
        outside = self.survey / "outside-output"
        outside.mkdir()
        (harmonization / "variables").symlink_to(
            outside, target_is_directory=True
        )

        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "symlink or junction"):
            run_lstatus(
                self.survey,
                build,
                attempt_id="escaped-attempt",
                runner_factory=lambda *_args, **_kwargs: None,
            )

        self.assertEqual([], list(outside.iterdir()))

    def test_workbook_resave_during_session_does_not_discard_acceptance(self):
        build = self._persisted_build()
        workbook = (
            self.survey / "Work" / "harmonization-readiness" /
            "raw_harmonizer_workbook.xlsx"
        )
        workbook.parent.mkdir(parents=True, exist_ok=True)
        book = openpyxl.Workbook()
        book.active["A1"] = "reviewed"
        book.save(workbook)
        book.close()

        proposal = self._valid_proposal()

        def runner_factory(_provider, _system, _tools, dispatch, *, observer=None):
            def submit(tool_dispatch):
                reply = json.loads(tool_dispatch(
                    proposal_transport.TOOL_NAME,
                    {"variable": "lstatus", "proposal": proposal},
                ))
                self.assertEqual("accepted", reply["status"])
                # Excel/openpyxl can rewrite workbook bytes even when the
                # reviewer made no cell edit. A paid proposal already accepted
                # by the local boundary must not be discarded for that reason.
                reopened = openpyxl.load_workbook(workbook)
                reopened.save(workbook)
                reopened.close()

            return _InertRunner(dispatch, observer, submit)

        result = run_lstatus(
            self.survey,
            build,
            attempt_id="changes-before-save",
            runner_factory=runner_factory,
        )

        attempt = (
            self.survey / "Work" / "harmonization" / "variables" /
            "lstatus" / "attempts" / "changes-before-save"
        )
        self.assertEqual((attempt / "proposal.json").resolve(),
                         result.proposal_path.resolve())
        self.assertTrue((attempt / "proposal.json").is_file())
        self.assertTrue((attempt / "acceptance.json").is_file())
        self.assertFalse((attempt / "failure.json").exists())

    def test_transport_failure_and_interrupt_preserve_accepted_artifacts(self):
        build = self._persisted_build()
        proposal = self._valid_proposal()

        # CHANGED (2026-10-01, B4a item 2): the timeout case asserted the
        # status "failed". A timeout is now a gateway error, so the receipt
        # says "interrupted" and the rerun repeats the session. The test still
        # asserts that every case keeps the accepted proposal and its
        # receipt. The RuntimeError case keeps "failed": it has no status code
        # and is not a gateway error. Owner (the investigation fixes 1 and 2,
        # approved with "yes approve"): "A 429, 500, 502, 503 or 504, a
        # connection error or a timeout is saved as an interruption, not as a
        # model failure".
        for attempt_id, raised, expected_status in (
            ("http-502-after-save", RuntimeError("HTTP 502 Bad Gateway"), "failed"),
            ("timeout-after-save", TimeoutError("gateway timed out"), "interrupted"),
            ("interrupt-after-save", KeyboardInterrupt(), "interrupted"),
        ):
            with self.subTest(attempt=attempt_id):
                def runner_factory(
                    _provider, _system, _tools, dispatch, *, observer=None,
                    raised=raised,
                ):
                    class FailingAfterAcceptance(_InertRunner):
                        def run_turn(self, text, *, retry_text=None):
                            super().run_turn(text, retry_text=retry_text)
                            raise raised

                    def submit(tool_dispatch):
                        reply = json.loads(tool_dispatch(
                            proposal_transport.TOOL_NAME,
                            {"variable": "lstatus", "proposal": proposal},
                        ))
                        self.assertEqual("accepted", reply["status"])

                    return FailingAfterAcceptance(dispatch, observer, submit)

                with self.assertRaises(type(raised)) as caught:
                    run_lstatus(
                        self.survey,
                        build,
                        attempt_id=attempt_id,
                        runner_factory=runner_factory,
                    )

                attempt = (
                    self.survey / "Work" / "harmonization" / "variables" /
                    "lstatus" / "attempts" / attempt_id
                )
                self.assertEqual(
                    (attempt / "proposal.json").resolve(),
                    Path(caught.exception.proposal_path).resolve(),
                )
                self.assertTrue((attempt / "proposal.json").is_file())
                self.assertTrue((attempt / "acceptance.json").is_file())
                failure = json.loads((attempt / "failure.json").read_text())
                self.assertEqual(expected_status, failure["status"])
                self.assertTrue(failure["proposal_saved"])
                self.assertEqual(
                    section_session._sha256(attempt / "proposal.json"),
                    failure["proposal"]["sha256"],
                )

    def test_acceptance_receipt_failure_is_not_reported_as_success(self):
        build = self._persisted_build()
        proposal = self._valid_proposal()

        def runner_factory(_provider, _system, _tools, dispatch, *, observer=None):
            class GuardedFailureRunner(_InertRunner):
                def run_turn(self, _text, *, retry_text=None):
                    try:
                        self.dispatch(
                            proposal_transport.TOOL_NAME,
                            {"variable": "lstatus", "proposal": proposal},
                        )
                    except Exception:
                        if self.observer is not None:
                            self.observer({
                                "request_no": 1,
                                "status": "completed",
                                "tool_calls": [proposal_transport.TOOL_NAME],
                                "outcomes": ["failed"],
                            })
                    return "done"

            return GuardedFailureRunner(dispatch, observer)

        original = section_session._atomic_json

        def write_except_acceptance(path, value, *, root):
            if Path(path).name == section_session.ACCEPTANCE_RECEIPT:
                raise OSError("receipt write failed")
            return original(path, value, root=root)

        with mock.patch.object(
            section_session, "_atomic_json", side_effect=write_except_acceptance
        ):
            with self.assertRaisesRegex(
                section_session.SectionSessionError,
                "proposal was saved, but its acceptance receipt"
            ) as caught:
                run_lstatus(
                    self.survey,
                    build,
                    attempt_id="receipt-failure",
                    runner_factory=runner_factory,
                )

        attempt = (
            self.survey / "Work" / "harmonization" / "variables" /
            "lstatus" / "attempts" / "receipt-failure"
        )
        self.assertEqual(
            (attempt / "proposal.json").resolve(),
            Path(caught.exception.proposal_path).resolve(),
        )
        self.assertTrue((attempt / "proposal.json").is_file())
        self.assertFalse((attempt / "acceptance.json").exists())
        failure = json.loads((attempt / "failure.json").read_text())
        self.assertTrue(failure["proposal_saved"])
        self.assertNotIn("acceptance", failure)


if __name__ == "__main__":
    unittest.main()
