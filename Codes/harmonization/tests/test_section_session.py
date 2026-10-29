"""Offline tests for the lstatus specialist session. No model calls.

CHANGED (2026-10-05, option B): the lstatus specialist session
(section_session.LstatusSession and run_lstatus_pilot) is gone with the pilot
loop. Its machinery is VariableAgentSession and run_variable_agent, and the
fill slot of lstatus is a VariableAgentSession with the row-unit gate of
lstatus (LSTATUS_ROW_UNITS). The tests build that session in place of
LstatusSession; their assertions do not change, except the one test of the
wrapper (see its CHANGED note).
"""
from __future__ import annotations

import base64
import functools
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
HARMONIZATION = HERE.parent
READINESS = HERE.parents[1] / "readiness"
READINESS_TESTS = READINESS / "tests"
for folder in (HARMONIZATION, READINESS, READINESS_TESTS):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import proposal_transport  # noqa: E402
import readiness_chat  # noqa: E402
import request_log_fakes as gateway_fakes  # noqa: E402
import schema_catalog  # noqa: E402
import section_session as session  # noqa: E402

# CHANGED (2026-10-05, option B): run_lstatus_pilot is gone with the pilot
# loop. Its body was run_variable_agent for lstatus, so the tests run that.
run_lstatus = functools.partial(session.run_variable_agent, variable="lstatus")
from transport_control import RequestControl, ToolResult  # noqa: E402


SENTINEL = "PRIVATE_QUESTIONNAIRE_WORDS_73419"
REVISION = {
    "assembly_manifest": {"ref": "Work/harmonization-prep/assembly-plan.json",
                          "sha256": "a" * 64},
    "assembled_dataset": {"ref": "Work/harmonization-prep/assembly/assembled.dta",
                          "sha256": "b" * 64, "size": 100},
}


def _shared_sha(payload):
    encoded = (json.dumps(
        payload, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2,
    ) + "\n").encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _output_schema(variable: str) -> dict:
    path = schema_catalog.ROOT / "output schema" / f"output_{variable}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _text_pdf(path: Path, lines: list[str]) -> Path:
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, StreamObject

    writer = PdfWriter()
    for line in lines:
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        font_ref = writer._add_object(font)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})
        })
        body = f"BT /F1 11 Tf 72 720 Td ({_escape(line)}) Tj ET"
        stream = StreamObject()
        stream.set_data(body.encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


class FakeDraft:
    def __init__(self, **_kwargs):
        self.revision = 0
        self.has_draft = False
        self.is_valid = False
        self.proposal = None
        self.validation = None

    def submit(self, arguments):
        self.revision += 1
        self.has_draft = True
        self.proposal = dict(arguments["proposal"])
        if arguments.get("force_invalid"):
            raise proposal_transport.ProposalRepairRequired(
                "The submitted proposal failed at schema path properties/status",
                base_revision=self.revision,
            )
        self.is_valid = True
        self.validation = {"schema_valid": True, "assembly_columns_checked": True}
        return dict(self.proposal), dict(self.validation)

    def repair(self, arguments):
        self.revision += 1
        self.is_valid = True
        self.proposal["repaired"] = arguments["patch"][0].get("value")
        self.validation = {"schema_valid": True, "assembly_columns_checked": True}
        return dict(self.proposal), dict(self.validation)

    def accepted(self):
        if not self.is_valid:
            raise proposal_transport.ProposalTransportError("not valid")
        return dict(self.proposal), dict(self.validation)


class ScriptedRunner:
    def __init__(self, dispatch, observer, action):
        self.dispatch = dispatch
        self.observer = observer
        self.action = action
        self.documents = []
        self.turns = []
        self.max_requests = None
        self.should_stop = None

    def configure_limits(self, *, max_requests, should_stop):
        self.max_requests = max_requests
        self.should_stop = should_stop

    def queue_documents(self, documents):
        copied = [dict(item) for item in documents]
        self.documents.append(copied)
        return len(copied)

    def run_turn(self, text, *, retry_text=None):
        self.turns.append((text, retry_text))
        if self.observer:
            self.observer({
                "request_no": 1, "status": "completed",
                "input_tokens": 200, "output_tokens": 50,
                "reasoning_tokens": 10,
                "tool_calls": ["submit_variable_proposal"],
                "outcomes": ["dispatched"], "empty_reply": False,
                "elapsed_seconds": 0.5,
            })
        self.action(self.dispatch)
        return "model text " + SENTINEL

    def usage(self):
        return {"requests": 1, "input_tokens": 200, "output_tokens": 50}


class SectionSessionCase(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "GEO_2024_LFS"
        self.pdf = _text_pdf(
            self.root / "Doc" / "Questionnaires" / "labor.pdf",
            ["Q1 Did you work for pay last week?", SENTINEL + " Q2 looked for work"],
        )
        self.digest = hashlib.sha256(self.pdf.read_bytes()).hexdigest()
        self.shared = {
            "schema_version": "1.4",
            "survey": {"id": "GEO_2024_LFS"},
            "section": "LAB",
            "assigned_variables": ["lstatus"],
            "input_revision": REVISION,
            "scope": {"row_unit": "person", "row_key": ["person_id"],
                      "row_count": 100},
            "approved_dependencies": {},
            "columns": [
                {"variable": "worked", "variable_label": "Worked last week",
                 "storage_type": "byte", "nonmissing": 90},
                {"variable": "searched", "variable_label": "Looked for work",
                 "storage_type": "byte", "nonmissing": 80},
            ],
            "questionnaires": {"source": "filed_documents", "documents": [{
                "id": "labor-form", "ref": "Doc/Questionnaires/labor.pdf",
                "sha256": self.digest, "size": self.pdf.stat().st_size,
                "pages": 2,
            }]},
        }
        self.categories = {
            "schema_version": "1.2",
            "survey_id": "GEO_2024_LFS",
            "input_revision": REVISION,
            "columns": [{
                "variable": "worked", "kind": "numeric",
                "distinct_nonmissing": 2,
                "status": "enumerated", "withheld_reason": None,
                "values": [{"raw_value": 1, "value_label": "Yes",
                            "n_obs": 70}],
            }],
        }
        self.shared["categorical_profiles"] = {
            "ref": "categorical-profiles.json",
            "sha256": _shared_sha(self.categories),
        }
        self.task = {"schema_version": "1.4", "survey_id": "GEO_2024_LFS",
                     "section": "LAB", "variable": "lstatus",
                     "input_revision": REVISION,
                     "shared_payload": {
                         "ref": "shared-section.json",
                         "sha256": _shared_sha(self.shared),
                     },
                     "output": {"schema": _output_schema("lstatus")},
                     "approved_dependencies": {}}

    def library(self):
        return session.QuestionnaireLibrary(
            self.shared["questionnaires"]["documents"],
            {"labor-form": self.pdf},
        )

    def test_questionnaire_search_and_exact_page_attachment(self):
        library = self.library()
        found = library.search("looked work")
        self.assertEqual(2, found["results"][0]["page"])
        result = library.read_pages("labor-form", [2])
        self.assertIsInstance(result, ToolResult)
        body = json.loads(str(result))
        self.assertEqual([2], body["pages"])
        self.assertIn(SENTINEL, body["text_pages"][0]["text"])
        encoded = result.documents[0]["file_data"].split(",", 1)[1]
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(base64.b64decode(encoded)))
        self.assertEqual(1, len(reader.pages))
        self.assertIn("looked for work", reader.pages[0].extract_text())

    def test_questionnaire_access_is_confined_to_manifest_ids_and_digest(self):
        with self.assertRaisesRegex(session.SectionSessionError, "Unknown"):
            self.library().read_pages("../../private", [1])
        bad = json.loads(json.dumps(self.shared))
        bad["questionnaires"]["documents"][0]["sha256"] = "0" * 64
        with self.assertRaisesRegex(session.SectionSessionError, "digest"):
            session.QuestionnaireLibrary(
                bad["questionnaires"]["documents"], {"labor-form": self.pdf}
            )
        bad["questionnaires"]["documents"][0]["ref"] = "../../outside.pdf"
        with self.assertRaisesRegex(session.SectionSessionError, "leaves"):
            session.resolve_questionnaire_paths(self.root, bad)

    def test_task_shared_payload_hash_must_match_shared_bytes(self):
        stale_task = json.loads(json.dumps(self.task))
        stale_task["shared_payload"]["sha256"] = "d" * 64
        with self.assertRaisesRegex(
                session.SectionSessionError, "identify this shared payload"):
            session.VariableAgentSession(allowed_row_units=session.LSTATUS_ROW_UNITS,
                shared_payload=self.shared,
                task_payload=stale_task,
                questionnaire_paths={"labor-form": self.pdf},
                categorical_profiles=self.categories,
                proposal_path=(self.root / "Work" / "harmonization"
                               / "proposal.json"),
                request_log_path=(self.root / "Work" / "harmonization"
                                  / "requests.jsonl"),
                attempt_id="stale-shared-pointer",
                output_root=self.root / "Work" / "harmonization",
            )

    def test_profile_reader_understands_builder_categorical_artifact(self):
        artifact = {
            "schema_version": "1.0", "survey_id": "GEO_2024_LFS",
            "input_revision": REVISION,
            "columns": [{
                "variable": "worked", "kind": "numeric",
                "distinct_nonmissing": 2,
                "status": "enumerated", "withheld_reason": None,
                "values": [{"raw_value": 1, "value_label": "Yes", "n_obs": 70},
                           {"raw_value": 2, "value_label": "No", "n_obs": 20}],
            }],
        }
        profiles = session.ColumnProfileStore(self.shared["columns"], artifact)
        result = profiles.read(["worked"])
        categorical = result["categories"]["worked"]
        self.assertEqual("numeric", categorical["kind"])
        self.assertEqual("Yes", categorical["values"][0]["value_label"])

    def make_session(self, action, *, draft=None, shared_payload=None,
                     task_payload=None, categorical_profiles=None,
                     review_feedback=None):
        holder = {}

        def factory(_provider, _system, tools, dispatch, *, observer=None):
            holder["tools"] = tools
            holder["runner"] = ScriptedRunner(dispatch, observer, action)
            return holder["runner"]

        draft = draft or FakeDraft()
        shared_payload = self.shared if shared_payload is None else shared_payload
        task_payload = self.task if task_payload is None else task_payload
        categorical_profiles = (self.categories if categorical_profiles is None
                                else categorical_profiles)
        built = session.VariableAgentSession(allowed_row_units=session.LSTATUS_ROW_UNITS,
            shared_payload=shared_payload,
            task_payload=task_payload,
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=categorical_profiles,
            proposal_path=self.root / "Work" / "harmonization" / "proposal.json",
            request_log_path=self.root / "Work" / "harmonization" / "requests.jsonl",
            attempt_id="attempt-1",
            runner_factory=factory,
            proposal_session_factory=lambda **_kwargs: draft,
            output_root=self.root / "Work" / "harmonization",
            review_feedback=review_feedback,
        )
        return built, holder, draft

    def test_review_feedback_is_visible_in_the_retry_opening(self):
        built, _holder, _draft = self.make_session(
            lambda _dispatch: None,
            review_feedback="Check the unemployment search route.",
        )
        opening = json.loads(built._initial_text)
        self.assertEqual(
            "Check the unemployment search route.",
            opening["human_review_feedback"],
        )

    def test_categorical_cache_is_bound_to_shared_survey_and_revision(self):
        changed = json.loads(json.dumps(self.categories))
        changed["columns"] = []
        with self.assertRaisesRegex(
                session.SectionSessionError, "does not match the shared payload"):
            self.make_session(lambda _dispatch: None,
                              categorical_profiles=changed)

        shared = json.loads(json.dumps(self.shared))
        shared["categorical_profiles"]["ref"] = "another-cache.json"
        task = json.loads(json.dumps(self.task))
        task["shared_payload"]["sha256"] = _shared_sha(shared)
        with self.assertRaisesRegex(
                session.SectionSessionError, "does not match the shared payload"):
            self.make_session(
                lambda _dispatch: None,
                shared_payload=shared,
                task_payload=task,
            )

        for field, value, message in (
            ("survey_id", "OTHER_2024_LFS", "different survey"),
            ("input_revision", {}, "different input revision"),
        ):
            with self.subTest(field=field):
                categorical = json.loads(json.dumps(self.categories))
                categorical[field] = value
                shared = json.loads(json.dumps(self.shared))
                shared["categorical_profiles"]["sha256"] = \
                    _shared_sha(categorical)
                task = json.loads(json.dumps(self.task))
                task["shared_payload"]["sha256"] = _shared_sha(shared)
                with self.assertRaisesRegex(
                        session.SectionSessionError, message):
                    self.make_session(
                        lambda _dispatch: None,
                        shared_payload=shared,
                        task_payload=task,
                        categorical_profiles=categorical,
                    )

    def test_valid_fake_run_sends_shared_payload_once_and_saves_acceptance(self):
        proposal = {"variable": "lstatus", "survey_id": "GEO_2024_LFS",
                    "note": SENTINEL}

        def action(dispatch):
            reply = json.loads(dispatch("submit_variable_proposal", {
                "variable": "lstatus", "proposal": proposal,
            }))
            self.assertEqual("accepted", reply["status"])

        built, holder, _draft = self.make_session(action)
        # Construction attaches documents but does not search or preselect pages.
        self.assertEqual(1, len(holder["runner"].documents))
        self.assertEqual(1, len(holder["runner"].documents[0]))
        with mock.patch.object(built.questionnaires, "search",
                               wraps=built.questionnaires.search) as searched:
            result = built.run()
        searched.assert_not_called()
        self.assertEqual(session.SAVED_MESSAGE, result.message)
        self.assertEqual(proposal, json.loads(result.proposal_path.read_text()))
        acceptance = json.loads(
            result.proposal_path.with_name("acceptance.json").read_text()
        )
        self.assertEqual("accepted", acceptance["status"])
        self.assertEqual(session._sha256(result.proposal_path),
                         acceptance["proposal"]["sha256"])
        self.assertEqual(result.validation, acceptance["validation"])
        sent = holder["runner"].turns[0][0]
        opening = json.loads(sent)
        # CHANGED (2026-10-01, column index): the old assertion was
        # assertEqual(self.shared, opening["shared_payload"]). Owner,
        # 2026-10-01: "ahh so i mean by columns, i was referring to the
        # fields.. yes, i think we should do that". The opening now holds
        # the column index in place of the full "columns" list. Every other
        # key must still be equal, so the check stays exact.
        expected = {key: value for key, value in self.shared.items()
                    if key != "columns"}
        expected["column_index"] = {
            "columns_total": 2,
            "fields": ["name", "label", "storage", "distinct", "value_labels"],
            "rows": [["worked", "Worked last week", "byte", None, False],
                     ["searched", "Looked for work", "byte", None, False]],
        }
        self.assertEqual(expected, opening["shared_payload"])
        self.assertNotIn('"nonmissing"', sent)
        self.assertEqual(self.task, opening["variable_task"])
        # Model text/proposal contents never enter the value-free request log.
        log = (self.root / "Work" / "harmonization" / "requests.jsonl").read_text()
        self.assertNotIn(SENTINEL, log)
        self.assertIn("submit_variable_proposal", log)
        self.assertEqual(
            {"read_column_profiles", "search_questionnaire",
             "read_questionnaire_pages", "submit_variable_proposal",
             "repair_variable_proposal"},
            {tool["name"] for tool in holder["tools"]},
        )

    def test_generic_variable_agent_gets_the_same_questionnaire_capability(self):
        shared = json.loads(json.dumps(self.shared))
        shared["section"] = "DEM"
        shared["assigned_variables"] = ["age"]
        task = json.loads(json.dumps(self.task))
        task["section"] = "DEM"
        task["variable"] = "age"
        task["shared_payload"]["sha256"] = _shared_sha(shared)
        holder = {}
        proposal = {"variable": "age", "survey_id": "GEO_2024_LFS"}

        def action(dispatch):
            search = json.loads(dispatch("search_questionnaire", {
                "query": "looked work",
            }))
            self.assertEqual(2, search["results"][0]["page"])
            reply = json.loads(dispatch("submit_variable_proposal", {
                "variable": "age", "proposal": proposal,
            }))
            self.assertEqual("accepted", reply["status"])

        def factory(_provider, system_prompt, tools, dispatch, *, observer=None):
            holder["system_prompt"] = system_prompt
            holder["tools"] = tools
            holder["runner"] = ScriptedRunner(dispatch, observer, action)
            return holder["runner"]

        built = session.VariableAgentSession(
            shared_payload=shared,
            task_payload=task,
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=self.categories,
            proposal_path=(self.root / "Work" / "harmonization"
                           / "age-proposal.json"),
            request_log_path=(self.root / "Work" / "harmonization"
                              / "age-requests.jsonl"),
            attempt_id="age-attempt",
            runner_factory=factory,
            proposal_session_factory=lambda **_kwargs: FakeDraft(),
            output_root=self.root / "Work" / "harmonization",
        )

        self.assertIn("one survey", holder["system_prompt"])
        self.assertEqual(1, len(holder["runner"].documents[0]))
        self.assertEqual(
            {"read_column_profiles", "search_questionnaire",
             "read_questionnaire_pages", "submit_variable_proposal",
             "repair_variable_proposal"},
            {tool["name"] for tool in holder["tools"]},
        )
        result = built.run()
        self.assertEqual(proposal, result.proposal)
        opening = json.loads(holder["runner"].turns[0][0])
        self.assertEqual("variable-specialist", opening["agent"])
        self.assertEqual("age", opening["variable_task"]["variable"])

    def test_lstatus_wrapper_still_rejects_another_variable(self):
        # CHANGED (2026-10-05, option B): the wrapper LstatusSession and its
        # check "received another variable" are gone. The gate that stays for
        # lstatus is its row unit (LSTATUS_ROW_UNITS): the lstatus slot
        # refuses a task of the row unit household. The other direction: the
        # row unit person passes.
        shared = json.loads(json.dumps(self.shared))
        shared["scope"]["row_unit"] = "household"
        task = json.loads(json.dumps(self.task))
        task["shared_payload"]["sha256"] = _shared_sha(shared)
        options = dict(
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=self.categories,
            proposal_path=(self.root / "Work" / "harmonization"
                           / "proposal.json"),
            request_log_path=(self.root / "Work" / "harmonization"
                              / "requests.jsonl"),
            attempt_id="wrong-unit",
            output_root=self.root / "Work" / "harmonization",
            runner_factory=lambda *_args, **_kwargs: ScriptedRunner(
                lambda *_a: None, None, lambda _dispatch: None),
        )
        with self.assertRaisesRegex(
                session.SectionSessionError, "supported row units"):
            session.VariableAgentSession(
                allowed_row_units=session.LSTATUS_ROW_UNITS,
                shared_payload=shared, task_payload=task, **options)
        built = session.VariableAgentSession(
            allowed_row_units=session.LSTATUS_ROW_UNITS,
            shared_payload=self.shared, task_payload=self.task, **options)
        self.assertEqual("lstatus", built.variable)

    def test_no_questionnaire_omits_document_tools_and_attachments(self):
        shared = json.loads(json.dumps(self.shared))
        shared["questionnaires"] = {"source": "none", "documents": []}
        task = json.loads(json.dumps(self.task))
        task["shared_payload"]["sha256"] = _shared_sha(shared)
        holder = {}

        def factory(_provider, _system, tools, dispatch, *, observer=None):
            holder["tools"] = tools
            holder["runner"] = ScriptedRunner(
                dispatch, observer, lambda _dispatch: None
            )
            return holder["runner"]

        built = session.VariableAgentSession(allowed_row_units=session.LSTATUS_ROW_UNITS,
            shared_payload=shared,
            task_payload=task,
            questionnaire_paths={},
            categorical_profiles=self.categories,
            proposal_path=self.root / "Work" / "harmonization" / "proposal.json",
            request_log_path=self.root / "Work" / "harmonization" / "requests.jsonl",
            attempt_id="no-questionnaire",
            runner_factory=factory,
            proposal_session_factory=lambda **_kwargs: FakeDraft(),
            output_root=self.root / "Work" / "harmonization",
        )
        names = {tool["name"] for tool in holder["tools"]}
        self.assertNotIn("search_questionnaire", names)
        self.assertNotIn("read_questionnaire_pages", names)
        self.assertEqual([], holder["runner"].documents)
        self.assertIn('\"source\":\"none\"', built._initial_text)

    def test_invalid_draft_blocks_lost_state_and_is_never_saved(self):
        draft = FakeDraft()

        def action(dispatch):
            reply = json.loads(dispatch("submit_variable_proposal", {
                "variable": "lstatus", "proposal": {"variable": "lstatus"},
                "force_invalid": True,
            }))
            self.assertEqual("repair_required", reply["status"])
            self.assertEqual(1, reply["base_revision"])

        built, _holder, _draft = self.make_session(action, draft=draft)
        action(built.dispatch)
        with self.assertRaisesRegex(session.StateRecoveryBlocked, "nothing was saved"):
            built._rehydrate()
        self.assertFalse(built.proposal_path.exists())

    def test_incomplete_request_audit_preserves_accepted_proposal(self):
        def action(dispatch):
            dispatch("submit_variable_proposal", {
                "variable": "lstatus",
                "proposal": {"variable": "lstatus", "survey_id": "GEO_2024_LFS"},
            })

        built, holder, _draft = self.make_session(action)
        holder["runner"].usage = lambda: {
            "requests": 2, "input_tokens": 400, "output_tokens": 100,
        }
        with self.assertRaisesRegex(session.SectionSessionError,
                                    "request audit is incomplete"):
            built.run()
        self.assertTrue(built.proposal_path.is_file())
        self.assertTrue(built.acceptance_path.is_file())

    def test_request_log_write_failure_stops_further_model_requests(self):
        built, _holder, _draft = self.make_session(lambda _dispatch: None)
        built.request_logger = mock.Mock(side_effect=OSError("disk full"))

        with self.assertRaises(OSError):
            built._observe_request({
                "request_no": 1,
                "status": "completed",
                "outcomes": ["dispatched"],
            })

        self.assertTrue(built.request_audit_failed)
        self.assertTrue(built.should_stop())

    def test_request_log_failure_after_acceptance_preserves_proposal(self):
        proposal = {"variable": "lstatus", "survey_id": "GEO_2024_LFS"}

        class SubmitThenObserve(ScriptedRunner):
            def run_turn(self, text, *, retry_text=None):
                self.turns.append((text, retry_text))
                self.action(self.dispatch)
                try:
                    self.observer({
                        "request_no": 1, "status": "completed",
                        "input_tokens": 200, "output_tokens": 50,
                        "tool_calls": ["submit_variable_proposal"],
                        "outcomes": ["dispatched"], "empty_reply": False,
                        "elapsed_seconds": 0.5,
                    })
                except OSError:
                    # The production transport isolates observer failures.
                    pass
                return "done"

        def action(dispatch):
            reply = json.loads(dispatch("submit_variable_proposal", {
                "variable": "lstatus", "proposal": proposal,
            }))
            self.assertEqual("accepted", reply["status"])

        def factory(_provider, _system, tools, dispatch, *, observer=None):
            return SubmitThenObserve(dispatch, observer, action)

        built = session.VariableAgentSession(allowed_row_units=session.LSTATUS_ROW_UNITS,
            shared_payload=self.shared,
            task_payload=self.task,
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=self.categories,
            proposal_path=self.root / "Work" / "harmonization" / "proposal.json",
            request_log_path=self.root / "Work" / "harmonization" / "requests.jsonl",
            attempt_id="log-failure-after-acceptance",
            runner_factory=factory,
            proposal_session_factory=lambda **_kwargs: FakeDraft(),
            output_root=self.root / "Work" / "harmonization",
        )
        built.request_logger = mock.Mock(side_effect=OSError("disk full"))

        with self.assertRaisesRegex(session.SectionSessionError,
                                    "request audit is incomplete"):
            built.run()
        self.assertTrue(built.proposal_path.is_file())
        self.assertTrue(built.acceptance_path.is_file())
        self.assertTrue(built.request_audit_failed)
        self.assertTrue(built.should_stop())

    def test_one_incremental_repair_is_allowed(self):
        draft = FakeDraft()
        built, _holder, _ = self.make_session(lambda _dispatch: None, draft=draft)
        first = json.loads(built.dispatch("submit_variable_proposal", {
            "variable": "lstatus", "proposal": {"variable": "lstatus"},
            "force_invalid": True,
        }))
        fixed = json.loads(built.dispatch("repair_variable_proposal", {
            "variable": "lstatus", "base_revision": first["base_revision"],
            "patch": [{"op": "add", "path": "/status", "value": "proposed"}],
        }))
        self.assertEqual("accepted", fixed["status"])
        refused = json.loads(built.dispatch("repair_variable_proposal", {
            "variable": "lstatus", "base_revision": 2,
            "patch": [{"op": "replace", "path": "/status", "value": "partial"}],
        }))
        self.assertEqual("stopped", refused["status"])
        self.assertTrue(built.proposal_path.is_file())
        self.assertTrue(built.acceptance_path.is_file())

    def test_no_progress_breaker_resets_on_evidence_and_repair_required(self):
        built, _holder, _draft = self.make_session(lambda _dispatch: None)
        malformed = {
            "request_no": 1, "status": "completed",
            "outcomes": ["malformed"],
        }
        built._observe_request(malformed)
        built._observe_request(malformed)
        self.assertEqual(2, built.consecutive_no_progress)

        profiles = json.loads(built.dispatch(
            "read_column_profiles", {"columns": ["worked"]}
        ))
        self.assertEqual("worked", profiles["columns"][0]["variable"])
        built._observe_request({
            "request_no": 3, "status": "completed", "outcomes": ["dispatched"],
        })
        self.assertEqual(0, built.consecutive_no_progress)

        built._observe_request({
            "request_no": 4, "status": "completed", "outcomes": ["cut_off"],
        })
        questionnaire = json.loads(str(built.dispatch(
            "read_questionnaire_pages",
            {"document_id": "labor-form", "pages": [1]},
        )))
        self.assertEqual([1], questionnaire["pages"])
        built._observe_request({
            "request_no": 5, "status": "completed", "outcomes": ["dispatched"],
        })
        self.assertEqual(0, built.consecutive_no_progress)

        built._observe_request(malformed)
        invalid = json.loads(built.dispatch("submit_variable_proposal", {
            "variable": "lstatus", "proposal": {"variable": "lstatus"},
            "force_invalid": True,
        }))
        self.assertEqual("repair_required", invalid["status"])
        built._observe_request({
            "request_no": 7, "status": "completed", "outcomes": ["dispatched"],
        })
        self.assertEqual(0, built.consecutive_no_progress)

    def test_repeated_identical_evidence_reads_stop_after_three_requests(self):
        calls = (
            ("read_column_profiles", {"columns": ["worked", "searched"]}),
            ("search_questionnaire", {
                "query": "looked work", "document_ids": ["labor-form"],
                "max_results": 12,
            }),
            ("read_questionnaire_pages", {
                "document_id": "labor-form", "pages": [1, 2],
            }),
        )
        for name, arguments in calls:
            with self.subTest(tool=name):
                built, _holder, _draft = self.make_session(
                    lambda _dispatch: None
                )
                built.dispatch(name, arguments)
                built._observe_request({
                    "request_no": 1, "status": "completed",
                    "outcomes": ["dispatched"],
                })
                self.assertEqual(0, built.consecutive_no_progress)

                for request_no in (2, 3, 4):
                    built.dispatch(name, arguments)
                    built._observe_request({
                        "request_no": request_no, "status": "completed",
                        "outcomes": ["dispatched"],
                    })
                    self.assertEqual(
                        request_no - 1, built.consecutive_no_progress
                    )
                self.assertTrue(built.should_stop())

    def test_distinct_evidence_read_resets_repeated_read_stalls(self):
        built, _holder, _draft = self.make_session(lambda _dispatch: None)
        first = {"columns": ["worked"]}
        second = {"columns": ["searched"]}
        built.dispatch("read_column_profiles", first)
        built._observe_request({
            "request_no": 1, "status": "completed",
            "outcomes": ["dispatched"],
        })
        built.dispatch("read_column_profiles", first)
        built._observe_request({
            "request_no": 2, "status": "completed",
            "outcomes": ["dispatched"],
        })
        self.assertEqual(1, built.consecutive_no_progress)

        built.dispatch("read_column_profiles", second)
        built._observe_request({
            "request_no": 3, "status": "completed",
            "outcomes": ["dispatched"],
        })
        self.assertEqual(0, built.consecutive_no_progress)

    def test_no_progress_limit_counts_requests_not_calls(self):
        built, _holder, _draft = self.make_session(lambda _dispatch: None)
        repair = {
            "variable": "lstatus", "base_revision": 1,
            "patch": [{"op": "add", "path": "/status", "value": "partial"}],
        }

        for _ in range(3):
            reply = json.loads(built.dispatch(
                proposal_transport.REPAIR_TOOL_NAME, repair
            ))
            self.assertEqual("refused", reply["status"])
        self.assertFalse(built.should_stop())

        built._observe_request({
            "request_no": 1,
            "status": "completed",
            "outcomes": ["dispatched", "dispatched", "dispatched"],
        })
        self.assertEqual(1, built.consecutive_no_progress)
        self.assertFalse(built.should_stop())

        for number in (2, 3):
            json.loads(built.dispatch(proposal_transport.REPAIR_TOOL_NAME, repair))
            built._observe_request({
                "request_no": number,
                "status": "completed",
                "outcomes": ["dispatched"],
            })
        self.assertEqual(3, built.consecutive_no_progress)
        self.assertTrue(built.should_stop())

    def test_three_consecutive_transport_failures_stop_custom_dispatch(self):
        built, _holder, _draft = self.make_session(lambda _dispatch: None)
        for number, record in enumerate((
            {"status": "completed", "outcomes": ["malformed"]},
            {"status": "completed", "outcomes": ["cut_off"]},
            {"status": "error", "error_type": "TransportError"},
        ), start=1):
            built._observe_request({"request_no": number, **record})
        self.assertTrue(built.should_stop())
        stopped = json.loads(built.dispatch(
            "read_column_profiles", {"columns": ["worked"]}
        ))
        self.assertEqual("stopped", stopped["status"])

    def test_real_runner_wrong_envelope_variable_stops_after_first_request(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 1, "i
        # think we need to fix them". F2: code fills the body identity from
        # the trusted payload. A wrong envelope variable still ends the
        # session after the first request.
        from test_schema_catalog import lstatus_routing

        proposal = lstatus_routing()
        proposal["survey_id"] = "GEO_2024_LFS"
        proposal["input_revision"] = REVISION
        proposal["shared_payload_sha256"] = "0" * 64
        for question in proposal["questions"]:
            question["document_id"] = "labor-form"
        arguments = {"variable": "age", "proposal": proposal}
        gateway = gateway_fakes.CutOffGateway([
            ("calls", [(proposal_transport.TOOL_NAME, arguments)])
            for _ in range(6)
        ])

        def factory(_provider, system, tools, dispatch, *, observer=None):
            return gateway_fakes.runner_for(
                gateway, system, tools, dispatch, observer=observer
            )

        built = session.VariableAgentSession(allowed_row_units=session.LSTATUS_ROW_UNITS,
            shared_payload=self.shared,
            task_payload=self.task,
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=self.categories,
            proposal_path=self.root / "Work" / "harmonization" / "proposal.json",
            request_log_path=self.root / "Work" / "harmonization" / "requests.jsonl",
            attempt_id="wrong-identity-real-runner",
            runner_factory=factory,
            output_root=self.root / "Work" / "harmonization",
        )

        with self.assertRaisesRegex(session.SectionSessionError,
                                    "without a valid proposal"):
            built.run()
        # CHANGED (2026-10-27, check audit): the budget of one submission is
        # gone, so a refused envelope no longer closes the slot after the
        # first request. The transport refuses each such submission, and the
        # stop after three requests with no progress ends the session. The
        # assertion was 1 request. Owner, 2026-10-26: "Stop being so anal."
        self.assertEqual(session.MAX_CONSECUTIVE_NO_PROGRESS, len(gateway.requests))
        self.assertTrue(built.should_stop())
        self.assertFalse(built.proposal_persisted)
        self.assertFalse(built.proposal_path.exists())

    def test_runner_limit_hook_receives_session_stop_predicate(self):
        holder = {}

        class LimitAwareRunner(ScriptedRunner):
            def configure_limits(self, **kwargs):
                holder.update(kwargs)

        def factory(_provider, _system, _tools, dispatch, *, observer=None):
            return LimitAwareRunner(dispatch, observer, lambda _dispatch: None)

        built = session.VariableAgentSession(allowed_row_units=session.LSTATUS_ROW_UNITS,
            shared_payload=self.shared,
            task_payload=self.task,
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=self.categories,
            proposal_path=self.root / "Work" / "harmonization" / "proposal.json",
            request_log_path=self.root / "Work" / "harmonization" / "requests.jsonl",
            attempt_id="limit-aware",
            runner_factory=factory,
            proposal_session_factory=lambda **_kwargs: FakeDraft(),
            output_root=self.root / "Work" / "harmonization",
        )
        self.assertIs(holder["should_stop"].__self__, built)
        self.assertEqual(
            session.MAX_MODEL_REQUESTS_PER_ATTEMPT,
            holder["max_requests"],
        )
        self.assertFalse(holder["should_stop"]())

    def test_runner_without_required_limit_hook_is_refused_before_a_request(self):
        class NoLimitRunner(ScriptedRunner):
            configure_limits = None

        def factory(_provider, _system, _tools, dispatch, *, observer=None):
            return NoLimitRunner(dispatch, observer, lambda _dispatch: None)

        with self.assertRaisesRegex(
            session.SectionSessionError, "required request limit"
        ):
            session.VariableAgentSession(allowed_row_units=session.LSTATUS_ROW_UNITS,
                shared_payload=self.shared,
                task_payload=self.task,
                questionnaire_paths={"labor-form": self.pdf},
                categorical_profiles=self.categories,
                proposal_path=self.root / "Work" / "harmonization" / "proposal.json",
                request_log_path=self.root / "Work" / "harmonization" / "requests.jsonl",
                attempt_id="no-limit-hook",
                runner_factory=factory,
                proposal_session_factory=lambda **_kwargs: FakeDraft(),
                output_root=self.root / "Work" / "harmonization",
            )

    def test_runner_cannot_report_more_than_the_absolute_request_cap(self):
        class OverBudgetRunner(ScriptedRunner):
            def usage(self):
                return {
                    "requests": session.MAX_MODEL_REQUESTS_PER_ATTEMPT + 1,
                    "input_tokens": 1,
                    "output_tokens": 1,
                }

        def factory(_provider, _system, _tools, dispatch, *, observer=None):
            return OverBudgetRunner(dispatch, observer, lambda _dispatch: None)

        built = session.VariableAgentSession(allowed_row_units=session.LSTATUS_ROW_UNITS,
            shared_payload=self.shared,
            task_payload=self.task,
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=self.categories,
            proposal_path=self.root / "Work" / "harmonization" / "proposal.json",
            request_log_path=self.root / "Work" / "harmonization" / "requests.jsonl",
            attempt_id="over-budget-runner",
            runner_factory=factory,
            proposal_session_factory=lambda **_kwargs: FakeDraft(),
            output_root=self.root / "Work" / "harmonization",
        )
        # CHANGED (2026-10-01, B4b item 26): the regex was "eight-request". The
        # text now reads the limit, one constant of 10. Owner, 2026-10-01: "I
        # think request calls limits are problematic, we should limit it all
        # to 10."
        with self.assertRaisesRegex(
                session.SectionSessionError,
                f"{session.MAX_MODEL_REQUESTS_PER_ATTEMPT}-request attempt limit"):
            built.run()

    def test_absolute_request_cap_stops_distinct_progressing_reads(self):
        built, _holder, _draft = self.make_session(lambda _dispatch: None)
        for request_no in range(1, session.MAX_MODEL_REQUESTS_PER_ATTEMPT + 1):
            built._made_progress()
            built._observe_request({
                "request_no": request_no,
                "status": "completed",
                "outcomes": ["dispatched"],
            })
            if request_no < session.MAX_MODEL_REQUESTS_PER_ATTEMPT:
                self.assertFalse(built.should_stop())
        self.assertTrue(built.should_stop())

    def test_rehydrate_without_invalid_draft_resends_payload_and_documents(self):
        built, holder, _draft = self.make_session(lambda _dispatch: None)
        opening = built._rehydrate()
        self.assertEqual(built._initial_text, opening)
        self.assertEqual(2, len(holder["runner"].documents))

    def test_rehydrate_after_valid_submission_only_tells_model_to_finish(self):
        built, holder, draft = self.make_session(lambda _dispatch: None)
        draft.has_draft = True
        draft.is_valid = True
        before = len(holder["runner"].documents)
        recovery = built._rehydrate()
        self.assertIn("already accepted locally", recovery)
        self.assertIn("Do not call any tool again", recovery)
        self.assertNotEqual(built._initial_text, recovery)
        self.assertEqual(before, len(holder["runner"].documents))

    def persisted_build(self):
        harmonization = self.root / "Work" / "harmonization"
        revision = "f" * 64
        revision_root = harmonization / "payloads" / revision
        task_root = revision_root / "tasks"
        task_root.mkdir(parents=True)
        shared = json.loads(json.dumps(self.shared))
        shared["columns"] = [
            {"variable": "q1", "variable_label": "Worked", "storage_type": "byte",
             "display_format": "%8.0g", "value_label_name": "yes_no",
             "total_obs": 100, "nonmissing": 100, "missing": 0,
             "distinct_nonmissing": 2, "mean": 1.3, "min": 1, "max": 2,
             "rule_based_type": "categorical", "classification_reason": "value labels",
             "review_flag": False, "has_categorical_profile": True},
            {"variable": "q2", "variable_label": "Market", "storage_type": "byte",
             "display_format": "%8.0g", "value_label_name": "yes_no",
             "total_obs": 100, "nonmissing": 100, "missing": 0,
             "distinct_nonmissing": 2, "mean": 1.4, "min": 1, "max": 2,
             "rule_based_type": "categorical", "classification_reason": "value labels",
             "review_flag": False, "has_categorical_profile": True},
        ]
        categorical = {
            "schema_version": "1.2", "survey_id": "GEO_2024_LFS",
            "input_revision": REVISION,
            "columns": [{"variable": "q1", "kind": "numeric",
                         "distinct_nonmissing": 2,
                         "status": "enumerated", "withheld_reason": None,
                         "values": [{"raw_value": 1, "value_label": "Yes",
                                     "n_obs": 70}]}],
        }
        shared["categorical_profiles"] = {
            "ref": "categorical-profiles.json",
            "sha256": _shared_sha(categorical),
        }
        shared_path = revision_root / "shared-section.json"
        shared_path.write_text(json.dumps(shared))
        task = json.loads(json.dumps(self.task))
        task["shared_payload"]["sha256"] = _shared_sha(shared)
        task_path = task_root / "lstatus.json"
        task_path.write_text(json.dumps(task))
        categorical_path = revision_root / "categorical-profiles.json"
        categorical_path.write_text(json.dumps(categorical))
        return SimpleNamespace(
            revision=revision, root=revision_root, shared_path=shared_path,
            categorical_profiles_path=categorical_path,
            task_paths={"lstatus": task_path},
        )

    def test_pilot_writes_safe_task_and_failure_receipts(self):
        build = self.persisted_build()

        def factory(_provider, _system, _tools, dispatch, *, observer=None):
            # The fake makes no submission, so accepted() fails after the turn.
            return ScriptedRunner(dispatch, observer, lambda _dispatch: None)

        with self.assertRaisesRegex(session.SectionSessionError, "nothing was saved"):
            run_lstatus(
                self.root, build, attempt_id="failed-attempt",
                runner_factory=factory,
            )
        attempt = (self.root / "Work" / "harmonization" / "variables" /
                   "lstatus" / "attempts" / "failed-attempt")
        task = json.loads((attempt / "task.json").read_text())
        failure = json.loads((attempt / "failure.json").read_text())
        current = json.loads((attempt.parent.parent / "current.json").read_text())
        self.assertEqual("f" * 64, task["payload_revision"])
        self.assertEqual("failed-attempt", current["attempt_id"])
        self.assertEqual(
            "variables/lstatus/attempts/failed-attempt",
            current["attempt_ref"],
        )
        self.assertFalse(Path(task["shared_payload"]["ref"]).is_absolute())
        self.assertEqual("failed", failure["status"])
        self.assertEqual("SectionSessionError", failure["error_type"])
        combined = (attempt / "task.json").read_text() + (attempt / "failure.json").read_text()
        self.assertNotIn(SENTINEL, combined)
        self.assertNotIn(str(self.root), combined)
        self.assertFalse((attempt / "proposal.json").exists())

    def test_failed_replacement_keeps_validated_review_feedback(self):
        build = self.persisted_build()

        def factory(_provider, _system, _tools, dispatch, *, observer=None):
            return ScriptedRunner(dispatch, observer, lambda _dispatch: None)

        with self.assertRaisesRegex(session.SectionSessionError, "nothing was saved"):
            run_lstatus(
                self.root, build, attempt_id="replacement-failed",
                runner_factory=factory,
                review_feedback="Check the unemployment search route.",
            )
        attempt = (self.root / "Work" / "harmonization" / "variables" /
                   "lstatus" / "attempts" / "replacement-failed")
        self.assertEqual(
            "Check the unemployment search route.",
            session.load_review_feedback(
                attempt,
                variable="lstatus",
                payload_revision="f" * 64,
            ),
        )
        with self.assertRaisesRegex(session.SectionSessionError, "current pointer"):
            session.load_review_feedback(
                attempt,
                variable="lstatus",
                payload_revision="e" * 64,
            )

    def test_pilot_rejects_attempt_id_path_escape(self):
        build = self.persisted_build()
        with self.assertRaisesRegex(session.SectionSessionError, "safe path segment"):
            run_lstatus(
                self.root, build, attempt_id="../../escaped",
                runner_factory=lambda *_args, **_kwargs: None,
            )
        self.assertFalse((self.root / "Work" / "escaped").exists())


class RunnerDocumentQueueCase(unittest.TestCase):
    def test_public_queue_copies_and_validates_documents(self):
        control = RequestControl()
        runner = readiness_chat.ChatRunner(
            "company", "fake", [], lambda _text: "ok", control=control
        )
        source = {"type": "input_file", "filename": "q.pdf",
                  "file_data": "data:application/pdf;base64,JVBERg=="}
        self.assertEqual(1, runner.queue_documents([source]))
        source["filename"] = "changed.pdf"
        self.assertEqual("q.pdf", control.pending_documents[0]["filename"])
        with self.assertRaises(ValueError):
            runner.queue_documents([{"type": "input_file", "filename": "x.pdf",
                                     "file_data": "not-a-pdf-data-url"}])
        custom = readiness_chat.ChatRunner("company", "fake", [],
                                           lambda _text: "ok")
        with self.assertRaisesRegex(ValueError, "cannot queue"):
            custom.queue_documents([source])


class QuestionnaireFilesAndCrossTabTests(unittest.TestCase):
    """New (2026-09-29, lstatus MVP): fixes Q (questionnaire files) and X."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "THA_2003_LFS"

    def test_every_filed_questionnaire_file_is_listed_and_readable(self):
        import openpyxl
        import payload_builder

        folder = self.root / "Doc" / "Questionnaires"
        pdf = _text_pdf(folder / "LFS-Q2.pdf", ["Q1 Did you work last week?"])
        book = openpyxl.Workbook()
        book.active.title = "Household"
        book.active["A1"] = "Q5 Did you look for work in the last 30 days?"
        book.save(folder / "THA_2003_LFS-Q1_Q-Household.xlsx")
        (folder / "empty.txt").write_text("", encoding="utf-8")

        manifest = payload_builder.questionnaire_manifest(self.root)
        self.assertEqual("questionnaire_folder", manifest["source"])
        self.assertEqual(["Doc/Questionnaires/LFS-Q2.pdf"],
                         [item["ref"] for item in manifest["documents"]])
        self.assertEqual(["Doc/Questionnaires/THA_2003_LFS-Q1_Q-Household.xlsx"],
                         [item["ref"] for item in manifest["files"]])
        shared = {"questionnaires": manifest}
        file_id = manifest["files"][0]["id"]
        self.assertEqual(1, session.questionnaire_page_counts(shared)[file_id])

        provider = session.QuestionnaireToolProvider(
            shared, session.resolve_questionnaire_paths(self.root, shared))
        tools = {tool["name"]: tool for tool in provider.tool_schemas()}
        self.assertEqual("object", tools[session.FILE_TOOL]["input_schema"]["type"])
        self.assertIn("search_questionnaire", tools)
        self.assertEqual(1, len(provider.full_attachments()))
        answer = json.loads(provider.dispatch(
            session.FILE_TOOL, {"document_id": file_id}))
        self.assertIn("Did you look for work", answer["text"])
        self.assertIn("page 1", answer["citation"])
        self.assertIn("Did you look for work", provider.page_text(file_id, 1))
        self.assertEqual(pdf.stat().st_size, manifest["documents"][0]["size"])

    def test_cross_tabulation_counts_labels_and_refusals(self):
        profiles = session.ColumnProfileStore(
            [{"variable": name} for name in
             ("worked", "searched", "note", "person_id", "wide", "wide2")],
            {"columns": [
                {"variable": "worked", "status": "enumerated", "values": [
                    {"raw_value": "1", "value_label": "Yes"},
                    {"raw_value": "2", "value_label": "No"}]},
                {"variable": "searched", "status": "enumerated", "values": [
                    {"raw_value": "1", "value_label": "",
                     "effective_value_label": "Looked"}]},
                {"variable": "note", "status": "withheld",
                 "withheld_reason": "free_text_values_not_enumerated",
                 "values": []},
                {"variable": "person_id", "status": "enumerated", "values": [
                    {"raw_value": "7", "value_label": ""}]},
                *({"variable": name, "status": "enumerated", "values": [
                    {"raw_value": str(code), "value_label": ""}
                    for code in range(20)]} for name in ("wide", "wide2")),
            ]},
        )
        loads = []

        def loader():
            loads.append(1)
            return {"worked": [1.0, 1.0, 2.0, float("nan")],
                    "searched": [1.0, None, 1.0, 1.0]}

        tab = session.CrossTabulator(profiles, loader, ["person_id"])
        table = tab.table(["worked", "searched"])
        self.assertEqual(4, table["total_rows"])
        cells = {tuple(cell["codes"]): cell for cell in table["cells"]}
        self.assertEqual(1, cells[(1, 1)]["rows"])
        self.assertEqual(["Yes", "Looked"], cells[(1, 1)]["labels"])
        self.assertEqual(["Yes", "missing"], cells[(1, None)]["labels"])
        self.assertEqual(25.0, cells[(None, 1)]["percent"])
        self.assertEqual("object", session._crosstab_schema(
            profiles.names)["input_schema"]["type"])
        for columns, reason in (
            (["worked", "note"], "free text"),
            (["worked", "person_id"], "row key"),
            (["worked"], "2 to 4"),
            (["wide", "wide", "worked"], "2 to 4"),
            (["wide", "wide2"], "The limit is 200"),
        ):
            with self.subTest(columns=columns):
                with self.assertRaisesRegex(session.CrossTabRefused, reason):
                    tab.table(columns)
        self.assertEqual(1, len(loads))


if __name__ == "__main__":
    unittest.main()
