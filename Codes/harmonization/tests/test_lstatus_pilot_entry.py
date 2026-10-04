"""Entry and orchestration tests for the connected lstatus review."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import sys
import tempfile
import unittest
from unittest import mock

from pypdf import PdfWriter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import harmonize  # noqa: E402
import lstatus_pilot  # noqa: E402
import payload_builder  # noqa: E402
import plan_fixtures as fixtures  # noqa: E402
import proposal_review  # noqa: E402
import plan_choices  # noqa: E402
import session_limits  # noqa: E402


class LstatusPilotEntryTests(unittest.TestCase):
    def test_product_paths_reject_intermediate_links(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            survey = base / "survey"
            survey.mkdir()
            outside = base / "outside"
            outside.mkdir()
            try:
                (survey / "Work").symlink_to(outside, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"symlinks unavailable: {error}")
            plan = survey / "Work" / "harmonization" / "plan.json"
            with mock.patch.object(
                lstatus_pilot.plan_choices, "plan_file", return_value=plan
            ):
                with self.assertRaisesRegex(
                    lstatus_pilot.LstatusPilotError, "cannot contain a link"
                ):
                    lstatus_pilot._harmonization_root(survey)

        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            survey = base / "survey"
            root = survey / "Work" / "harmonization"
            root.mkdir(parents=True)
            outside = base / "variables"
            outside.mkdir()
            (root / "variables").symlink_to(outside, target_is_directory=True)
            payload = SimpleNamespace(revision="e" * 64)
            with mock.patch.object(
                lstatus_pilot.plan_choices,
                "plan_file",
                return_value=root / "plan.json",
            ):
                with self.assertRaisesRegex(
                    lstatus_pilot.LstatusPilotError, "cannot contain a link"
                ):
                    lstatus_pilot._current_attempt(survey, payload)

    def test_saved_proposal_reaches_aggregate_console_artifacts(self):
        import pandas as pd
        import pyreadstat

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            survey = root / "survey"
            survey.mkdir()
            dataset = survey / "assembled.dta"
            pyreadstat.write_dta(
                pd.DataFrame({
                    "respondent_id": [1, 2, 3, 4],
                    "q1": [1, 1, 2, None],
                    "q2": [1, 2, 2, None],
                }),
                str(dataset),
            )
            fixture = HERE / "schema_fixtures" / "lstatus-routing.json"
            proposal = json.loads(fixture.read_text(encoding="utf-8"))
            attempt = survey / "Work" / "harmonization" / "variables" \
                / "lstatus" / "attempts" / "attempt-1"
            attempt.mkdir(parents=True)
            proposal_path = attempt / "proposal.json"
            proposal_path.write_text(
                json.dumps(proposal, sort_keys=True, indent=2) + "\n",
                encoding="utf-8",
            )
            proposal_sha = hashlib.sha256(proposal_path.read_bytes()).hexdigest()
            (attempt / "acceptance.json").write_text(json.dumps({
                "schema_version": "1.0",
                "status": "accepted",
                "variable": "lstatus",
                "proposal": {"ref": "proposal.json", "sha256": proposal_sha},
            }, sort_keys=True, indent=2) + "\n", encoding="utf-8")

            output_schema = json.loads((
                HERE.parents[2] / "Environment Prepping" / "GLD Schema"
                / "output schema" / "output_lstatus.json"
            ).read_text(encoding="utf-8"))
            shared = {
                "survey": {"id": proposal["survey_id"]},
                "input_revision": proposal["input_revision"],
                "scope": {
                    "row_unit": "person",
                    "row_key": ["respondent_id"],
                    "row_count": 4,
                },
                "columns": [
                    {"variable": "respondent_id", "storage_type": "long"},
                    {"variable": "q1", "storage_type": "double"},
                    {"variable": "q2", "storage_type": "double"},
                ],
                "questionnaires": {"documents": [{
                    "id": "synthetic-form", "ref": "questionnaire.pdf", "pages": 1,
                }]},
                "approved_dependencies": {},
            }
            payload_root = survey / "Work" / "harmonization" / "payload" \
                / ("e" * 64)
            (payload_root / "tasks").mkdir(parents=True)
            shared_path = payload_root / "shared-section.json"
            task_path = payload_root / "tasks" / "lstatus.json"
            shared_path.write_text(json.dumps(shared), encoding="utf-8")
            shared_sha = hashlib.sha256(shared_path.read_bytes()).hexdigest()
            proposal["shared_payload_sha256"] = shared_sha
            proposal_path.write_text(
                json.dumps(proposal, sort_keys=True, indent=2) + "\n",
                encoding="utf-8",
            )
            proposal_sha = hashlib.sha256(proposal_path.read_bytes()).hexdigest()
            (attempt / "acceptance.json").write_text(json.dumps({
                "schema_version": "1.0",
                "status": "accepted",
                "variable": "lstatus",
                "proposal": {"ref": "proposal.json", "sha256": proposal_sha},
            }, sort_keys=True, indent=2) + "\n", encoding="utf-8")
            task_path.write_text(json.dumps({
                "variable": "lstatus",
                "input_revision": proposal["input_revision"],
                "shared_payload": {
                    "ref": payload_builder.SHARED_NAME,
                    "sha256": shared_sha,
                },
                "output": {"schema": output_schema},
            }), encoding="utf-8")
            categories_path = payload_root / payload_builder.CATEGORIES_NAME
            categories_path.write_text("{}", encoding="utf-8")
            artifacts = {}
            for ref in (
                payload_builder.SHARED_NAME,
                payload_builder.CATEGORIES_NAME,
                "tasks/lstatus.json",
            ):
                data = (payload_root / ref).read_bytes()
                artifacts[ref] = {
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "size": len(data),
                }
            revision = hashlib.sha256(json.dumps(
                artifacts, ensure_ascii=False, allow_nan=False,
                sort_keys=True, separators=(",", ":"),
            ).encode("utf-8")).hexdigest()
            (payload_root / payload_builder.MANIFEST_NAME).write_text(
                json.dumps({
                    "schema_version": payload_builder.SCHEMA_VERSION,
                    "revision": revision,
                    "artifacts": artifacts,
                }),
                encoding="utf-8",
            )
            payload = payload_builder.PayloadBuild(
                revision=revision,
                root=payload_root,
                shared_path=shared_path,
                categorical_profiles_path=payload_root / "categorical-profiles.json",
                reviewed_labels_path=payload_root / "reviewed-labels.json",
                task_paths={"lstatus": task_path},
                input_revision=proposal["input_revision"],
                available_columns=("respondent_id", "q1", "q2"),
                dataset_path=dataset,
                dataset_stat=plan_choices.dataset_stat_signature(dataset),
            )

            state = lstatus_pilot._execute_and_persist(survey, payload, attempt)
            self.assertEqual("review", state.next_action)
            result = json.loads((attempt / "result.json").read_text())
            self.assertEqual(4, result["summary"]["total_rows"])
            self.assertNotIn("respondent_id", json.dumps(result))
            self.assertTrue((attempt / "checker.json").is_file())
            self.assertTrue((attempt / "rendered-block.do").is_file())

    def test_runtime_inputs_bind_the_payload_row_key_receipt(self):
        revision = {
            "assembly_manifest": {"ref": "assembly-plan.json", "sha256": "a" * 64},
            "assembled_dataset": {
                "ref": "assembled.dta", "sha256": "b" * 64, "size": 4096,
            },
        }
        keys = [1, 2]
        before = {"person_id": keys, "q_work": [1, 2]}
        payload = SimpleNamespace(
            input_revision=revision,
            available_columns=("person_id", "q_work"),
        )
        shared = {
            "survey": {"id": "SYNTHETIC_2024_LFS"},
            "scope": {
                "row_unit": "person",
                "row_key": ["person_id"],
                "row_count": 2,
            },
            "columns": [
                {"variable": "person_id", "storage_type": "long"},
                {"variable": "q_work", "storage_type": "byte"},
            ],
            "questionnaires": {"documents": []},
            "approved_dependencies": {},
        }
        task = {
            "output": {"schema": {}},
            "shared_payload": {"sha256": "c" * 64},
        }
        with mock.patch.object(
            lstatus_pilot, "_load_columns", return_value=before
        ), mock.patch.object(
            lstatus_pilot, "_questionnaire_text", return_value={}
        ):
            inputs = lstatus_pilot._runtime_inputs(
                Path("survey"), payload, {"dependencies": []}, shared, task
            )

        self.assertEqual(
            {
                "input_revision": revision,
                "row_keys": ["person_id"],
                "row_count": 2,
            },
            inputs["checker_context"]["row_key_receipt"],
        )

    def test_column_loader_uses_read_only_views_instead_of_python_lists(self):
        import pandas as pd
        import pyreadstat

        with tempfile.TemporaryDirectory() as temporary:
            dataset = Path(temporary) / "assembled.dta"
            pyreadstat.write_dta(
                pd.DataFrame({"person_id": [1, 2], "q_work": [1, 2]}),
                str(dataset),
            )
            data = dataset.read_bytes()
            payload = SimpleNamespace(
                dataset_path=dataset,
                dataset_stat=plan_choices.dataset_stat_signature(dataset),
                input_revision={"assembled_dataset": {
                    "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }},
                available_columns=("person_id", "q_work"),
            )

            with mock.patch.object(
                pd.Series, "tolist",
                side_effect=AssertionError("column list copy is forbidden"),
            ):
                columns = lstatus_pilot._load_columns(payload)

            self.assertEqual([1.0, 2.0], list(columns["person_id"]))
            self.assertFalse(columns["person_id"].flags.writeable)

    def test_column_loader_rejects_a_change_during_the_dataset_read(self):
        import pandas as pd
        import pyreadstat

        with tempfile.TemporaryDirectory() as temporary:
            dataset = Path(temporary) / "assembled.dta"
            pyreadstat.write_dta(
                pd.DataFrame({"person_id": [1, 2], "q_work": [1, 2]}),
                str(dataset),
            )
            data = dataset.read_bytes()
            payload = SimpleNamespace(
                dataset_path=dataset,
                dataset_stat=plan_choices.dataset_stat_signature(dataset),
                input_revision={"assembled_dataset": {
                    "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }},
                available_columns=("person_id", "q_work"),
            )
            varprofile = HERE.parents[1] / "varprofile"
            if str(varprofile) not in sys.path:
                sys.path.insert(0, str(varprofile))
            import python_profiles
            original = python_profiles.read_dta

            def change_after_read(path):
                result = original(path)
                with dataset.open("ab") as handle:
                    handle.write(b"changed-after-read")
                return result

            with mock.patch.object(
                python_profiles, "read_dta", side_effect=change_after_read
            ):
                with self.assertRaisesRegex(
                    lstatus_pilot.LstatusPilotError, "changed while"
                ):
                    lstatus_pilot._load_columns(payload)

    def test_column_loader_accepts_metadata_touch_with_identical_bytes(self):
        import os
        import pandas as pd
        import pyreadstat

        with tempfile.TemporaryDirectory() as temporary:
            dataset = Path(temporary) / "assembled.dta"
            pyreadstat.write_dta(
                pd.DataFrame({"person_id": [1, 2], "q_work": [1, 2]}),
                str(dataset),
            )
            data = dataset.read_bytes()
            payload = SimpleNamespace(
                dataset_path=dataset,
                dataset_stat=plan_choices.dataset_stat_signature(dataset),
                input_revision={"assembled_dataset": {
                    "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }},
                available_columns=("person_id", "q_work"),
            )
            varprofile = HERE.parents[1] / "varprofile"
            if str(varprofile) not in sys.path:
                sys.path.insert(0, str(varprofile))
            import python_profiles
            original = python_profiles.read_dta
            reads = 0

            def touch_after_read(path):
                nonlocal reads
                reads += 1
                result = original(path)
                if reads == 1:
                    stat = dataset.stat()
                    os.utime(
                        dataset,
                        ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000),
                    )
                return result

            with mock.patch.object(
                python_profiles, "read_dta", side_effect=touch_after_read
            ):
                columns = lstatus_pilot._load_columns(payload)

            self.assertEqual(2, reads)
            self.assertEqual([1.0, 2.0], list(columns["person_id"]))

    def test_quote_checker_refuses_questionnaire_changed_after_model_session(self):
        with tempfile.TemporaryDirectory() as temporary:
            survey = Path(temporary) / "survey"
            survey.mkdir()
            document = survey / "questionnaire.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=612, height=792)
            with document.open("wb") as handle:
                writer.write(handle)
            original = document.read_bytes()
            shared = {
                "questionnaires": {
                    "documents": [{
                        "id": "labor-form",
                        "ref": "questionnaire.pdf",
                        "sha256": hashlib.sha256(original).hexdigest(),
                        "size": len(original),
                        "pages": 1,
                    }],
                },
            }
            proposal = {
                "evidence": [{
                    "kind": "questionnaire",
                    "reference": "labor-form:q1",
                    "page": 1,
                }],
            }
            checked = lstatus_pilot._questionnaire_text(
                survey, shared, proposal
            )
            self.assertIn(("labor-form:q1", 1), checked)

            wrong_pages = {
                "questionnaires": {
                    "documents": [{
                        **shared["questionnaires"]["documents"][0],
                        "pages": 2,
                    }],
                },
            }
            with self.assertRaisesRegex(
                lstatus_pilot.LstatusPilotError, "manifest page count"
            ):
                lstatus_pilot._questionnaire_text(
                    survey, wrong_pages, proposal
                )

            document.write_bytes(original + b"changed-after-model")
            with self.assertRaisesRegex(
                lstatus_pilot.LstatusPilotError,
                "manifest (digest|size)",
            ):
                lstatus_pilot._questionnaire_text(survey, shared, proposal)

    def test_only_model_fixable_local_errors_offer_an_agent_retry(self):
        attempt = Path("/survey/Work/harmonization/attempt")
        screen = harmonize.plan_page.Screen(say=lambda _line: None)
        persist = mock.Mock()
        failure_decision = proposal_review.ReviewDecision(
            "skip", attempt / "skip.json", failed_attempt=True
        )
        review_failure = mock.Mock(return_value=failure_decision)

        def unsupported(*_args):
            raise lstatus_pilot.proposal_runtime.ProposalConstructionError(
                "unsupported route"
            )

        decision = lstatus_pilot._execute_then_review(
            Path("/survey"), object(), attempt,
            screen=screen,
            execute_and_persist=unsupported,
            review_attempt=mock.Mock(),
            persist_failed_attempt=persist,
            review_failed_attempt=review_failure,
        )
        self.assertIs(decision, failure_decision)
        persist.assert_called_once()
        review_failure.assert_called_once()

        persist.reset_mock()
        review_failure.reset_mock()

        def trusted_failure(*_args):
            raise lstatus_pilot.proposal_runtime.ProposalRuntimeError(
                "trusted context mismatch"
            )

        with self.assertRaises(lstatus_pilot.proposal_runtime.ProposalRuntimeError):
            lstatus_pilot._execute_then_review(
                Path("/survey"), object(), attempt,
                screen=screen,
                execute_and_persist=trusted_failure,
                review_attempt=mock.Mock(),
                persist_failed_attempt=persist,
                review_failed_attempt=review_failure,
            )
        persist.assert_not_called()
        review_failure.assert_not_called()

    def test_partial_acceptance_is_recovered_before_construction_failure_review(self):
        """A saved paid proposal cannot become an unrecoverable restart loop."""
        with tempfile.TemporaryDirectory() as temporary:
            attempt = Path(temporary) / "harmonization" / "attempt-1"
            attempt.mkdir(parents=True)
            proposal = {"variable": "lstatus"}
            (attempt / "proposal.json").write_text(
                json.dumps(proposal), encoding="utf-8"
            )
            inputs = {
                "expected_variable": "lstatus",
                "available_columns": {"q1"},
                "expected_survey_id": "SYN_2024_LFS",
                "expected_row_unit": "person",
                "expected_input_revision": {},
                "expected_shared_payload_sha256": "a" * 64,
                "proposal_schema": {},
                "approved_dependencies": {},
                "questionnaire_documents": {"form": 1},
                "before": {"q1": [1]},
            }
            validation_inputs = {
                key: value for key, value in inputs.items() if key != "before"
            }
            failure_decision = proposal_review.ReviewDecision(
                "skip", attempt / "skip.json", failed_attempt=True
            )

            def review_failure(received_attempt, *, screen):
                self.assertEqual(attempt, received_attempt)
                self.assertTrue((attempt / "acceptance.json").is_file())
                self.assertTrue((attempt / "local-failure.json").is_file())
                return failure_decision

            executor = SimpleNamespace(last_execution=None)
            with mock.patch.object(
                lstatus_pilot, "_payload_records", return_value=({}, {})
            ), mock.patch.object(
                lstatus_pilot,
                "_validation_inputs",
                return_value=validation_inputs,
            ), mock.patch.object(
                lstatus_pilot, "_runtime_inputs", return_value=inputs
            ), mock.patch.object(
                lstatus_pilot.proposal_runtime,
                "validate_submission",
                return_value=(proposal, {"schema_valid": True}),
            ) as validate, mock.patch.object(
                lstatus_pilot.proposal_executor,
                "LstatusRuntimeExecutor",
                return_value=executor,
            ), mock.patch.object(
                lstatus_pilot.proposal_runtime,
                "run_submission",
                side_effect=lstatus_pilot.proposal_runtime.ProposalConstructionError(
                    "unsupported construction"
                ),
            ):
                decision = lstatus_pilot._execute_then_review(
                    Path(temporary),
                    object(),
                    attempt,
                    screen=harmonize.plan_page.Screen(say=lambda _line: None),
                    execute_and_persist=lstatus_pilot._execute_and_persist,
                    review_attempt=mock.Mock(),
                    persist_failed_attempt=proposal_review.persist_failed_attempt,
                    review_failed_attempt=review_failure,
                )

            self.assertIs(decision, failure_decision)
            validate.assert_called_once()
            self.assertEqual(
                "accepted",
                json.loads((attempt / "acceptance.json").read_text())["status"],
            )
            self.assertEqual(
                "unsupported_proposal_construction",
                json.loads((attempt / "local-failure.json").read_text())[
                    "error_code"
                ],
            )

    def test_partial_acceptance_is_recovered_before_dataset_or_pdf_reads(self):
        with tempfile.TemporaryDirectory() as temporary:
            attempt = Path(temporary) / "harmonization" / "attempt-1"
            attempt.mkdir(parents=True)
            proposal = {"variable": "lstatus"}
            (attempt / "proposal.json").write_text(
                json.dumps(proposal), encoding="utf-8"
            )
            validation_inputs = {
                "expected_variable": "lstatus",
                "available_columns": {"q1"},
                "expected_survey_id": "SYN_2024_LFS",
                "expected_row_unit": "person",
                "expected_input_revision": {},
                "expected_shared_payload_sha256": "a" * 64,
                "proposal_schema": {},
                "approved_dependencies": {},
                "questionnaire_documents": {"form": 1},
            }
            with mock.patch.object(
                lstatus_pilot, "_payload_records", return_value=({}, {})
            ), mock.patch.object(
                lstatus_pilot,
                "_validation_inputs",
                return_value=validation_inputs,
            ), mock.patch.object(
                lstatus_pilot.proposal_runtime,
                "validate_submission",
                return_value=(proposal, {"schema_valid": True}),
            ), mock.patch.object(
                lstatus_pilot,
                "_runtime_inputs",
                side_effect=lstatus_pilot.LstatusPilotError("dataset read failed"),
            ):
                with self.assertRaisesRegex(
                    lstatus_pilot.LstatusPilotError, "dataset read failed"
                ):
                    lstatus_pilot._execute_and_persist(
                        Path(temporary), object(), attempt
                    )

            acceptance = json.loads(
                (attempt / "acceptance.json").read_text(encoding="utf-8")
            )
            self.assertEqual("accepted", acceptance["status"])
            self.assertEqual(
                hashlib.sha256((attempt / "proposal.json").read_bytes()).hexdigest(),
                acceptance["proposal"]["sha256"],
            )

    def test_acceptance_recovery_refuses_a_concurrently_replaced_proposal(self):
        with tempfile.TemporaryDirectory() as temporary:
            attempt = Path(temporary) / "harmonization" / "attempt-1"
            attempt.mkdir(parents=True)
            proposal_path = attempt / "proposal.json"
            proposal = {"variable": "lstatus", "status": "complete"}
            proposal_path.write_text(json.dumps(proposal), encoding="utf-8")
            validation_inputs = {
                "expected_variable": "lstatus",
                "available_columns": {"q1"},
                "expected_survey_id": "SYN_2024_LFS",
                "expected_row_unit": "person",
                "expected_input_revision": {},
                "expected_shared_payload_sha256": "a" * 64,
                "proposal_schema": {},
                "approved_dependencies": {},
                "questionnaire_documents": {"form": 1},
            }

            def validate_then_replace(*_args, **_kwargs):
                proposal_path.write_text(
                    json.dumps({"variable": "lstatus", "status": "partial"}),
                    encoding="utf-8",
                )
                return proposal, {"schema_valid": True}

            with mock.patch.object(
                lstatus_pilot, "_payload_records", return_value=({}, {})
            ), mock.patch.object(
                lstatus_pilot,
                "_validation_inputs",
                return_value=validation_inputs,
            ), mock.patch.object(
                lstatus_pilot.proposal_runtime,
                "validate_submission",
                side_effect=validate_then_replace,
            ), mock.patch.object(
                lstatus_pilot, "_runtime_inputs"
            ) as runtime_inputs:
                with self.assertRaisesRegex(
                    lstatus_pilot.LstatusPilotError, "changed while acceptance"
                ):
                    lstatus_pilot._execute_and_persist(
                        Path(temporary), object(), attempt
                    )

            runtime_inputs.assert_not_called()
            self.assertFalse((attempt / "acceptance.json").exists())

    def test_new_attempt_is_executed_printed_and_reviewed(self):
        with tempfile.TemporaryDirectory() as temporary:
            survey = Path(temporary) / "survey"
            survey.mkdir()
            attempt = Path(temporary) / "attempt-1"
            result = SimpleNamespace(proposal_path=attempt / "proposal.json")
            payload = object()
            calls = []

            def execute(received_survey, received_payload, received_attempt):
                calls.append((received_survey, received_payload, received_attempt))

            def review(received_attempt, *, screen):
                self.assertIsInstance(screen, harmonize.plan_page.Screen)
                self.assertEqual(attempt, received_attempt)
                return proposal_review.ReviewDecision("approve", attempt / "approval.json")

            lines = []
            with mock.patch.object(
                lstatus_pilot, "_current_attempt", side_effect=[None, attempt]
            ):
                code = lstatus_pilot.run(
                    survey,
                    say=lines.append,
                    build_payload=lambda _survey: payload,
                    run_session=lambda _survey, _payload: result,
                    execute_and_persist=execute,
                    review_attempt=review,
                )
            self.assertEqual(0, code)
            self.assertEqual([(survey.resolve(), payload, attempt)], calls)
            text = "\n".join(lines)
            # CHANGED (2026-10-04, lstatus fix A3, F26): the assertion was
            # 'Labor-status proposal received'. The lstatus lines name the variable as the
            # lines of the other cards do. Owner, 2026-10-04: "yes" to "card
            # fixes now".
            self.assertIn("lstatus proposal received", text)
            self.assertIn(lstatus_pilot.FINISHED_MESSAGE, text)

    def test_unfinished_review_resumes_without_model_or_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            survey = Path(temporary) / "survey"
            survey.mkdir()
            attempt = Path(temporary) / "attempt-1"
            attempt.mkdir()
            payload = object()
            state = proposal_review.ResumeState(attempt, "review")
            session = mock.Mock(side_effect=AssertionError("model should not run"))
            execute = mock.Mock(side_effect=AssertionError("executor should not run"))
            review = mock.Mock(return_value=proposal_review.ReviewDecision(
                "approve", attempt / "approval.json"
            ))
            with mock.patch.object(lstatus_pilot, "_current_attempt",
                                   return_value=attempt):
                code = lstatus_pilot.run(
                    survey,
                    say=lambda _line: None,
                    build_payload=lambda _survey: payload,
                    run_session=session,
                    execute_and_persist=execute,
                    inspect_attempt=lambda _attempt: state,
                    review_attempt=review,
                )
            self.assertEqual(0, code)
            session.assert_not_called()
            execute.assert_not_called()
            review.assert_called_once()

    def test_accepted_proposal_resumes_at_local_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            survey = Path(temporary) / "survey"
            survey.mkdir()
            attempt = Path(temporary) / "attempt-1"
            attempt.mkdir()
            payload = object()
            execute = mock.Mock()
            session = mock.Mock(side_effect=AssertionError("model should not run"))
            with mock.patch.object(lstatus_pilot, "_current_attempt",
                                   return_value=attempt):
                code = lstatus_pilot.run(
                    survey,
                    say=lambda _line: None,
                    build_payload=lambda _survey: payload,
                    run_session=session,
                    execute_and_persist=execute,
                    inspect_attempt=lambda _attempt: proposal_review.ResumeState(
                        attempt, "execution"
                    ),
                    review_attempt=lambda *_args, **_kwargs:
                        proposal_review.ReviewDecision("skip", attempt / "skip.json"),
                )
            self.assertEqual(0, code)
            execute.assert_called_once_with(survey.resolve(), payload, attempt)
            session.assert_not_called()

    def test_end_of_input_is_paused_and_nonzero(self):
        with tempfile.TemporaryDirectory() as temporary:
            survey = Path(temporary) / "survey"
            survey.mkdir()
            attempt = Path(temporary) / "attempt-1"
            attempt.mkdir()
            payload = object()
            lines: list[str] = []
            with mock.patch.object(lstatus_pilot, "_current_attempt",
                                   return_value=attempt):
                code = lstatus_pilot.run(
                    survey,
                    say=lines.append,
                    build_payload=lambda _survey: payload,
                    run_session=mock.Mock(
                        side_effect=AssertionError("model should not run")
                    ),
                    inspect_attempt=lambda _attempt: proposal_review.ResumeState(
                        attempt, "review"
                    ),
                    review_attempt=lambda *_args, **_kwargs:
                        proposal_review.ReviewDecision("none", None),
                )

            self.assertEqual(lstatus_pilot.REVIEW_PENDING, code)
            self.assertIn(lstatus_pilot.PAUSED_MESSAGE, lines)
            self.assertNotIn(lstatus_pilot.FINISHED_MESSAGE, lines)

    def test_resumed_skip_is_reported_as_unapproved(self):
        with tempfile.TemporaryDirectory() as temporary:
            survey = Path(temporary) / "survey"
            survey.mkdir()
            attempt = Path(temporary) / "attempt-1"
            attempt.mkdir()
            payload = object()
            lines: list[str] = []
            state = proposal_review.ResumeState(
                attempt, "complete", decision="skip",
                decision_path=attempt / "skip.json",
            )
            with mock.patch.object(lstatus_pilot, "_current_attempt",
                                   return_value=attempt), mock.patch.object(
                proposal_review, "render_review"
            ):
                code = lstatus_pilot.run(
                    survey,
                    say=lines.append,
                    build_payload=lambda _survey: payload,
                    run_session=mock.Mock(
                        side_effect=AssertionError("model should not run")
                    ),
                    inspect_attempt=lambda _attempt: state,
                )

            self.assertEqual(0, code)
            self.assertIn(lstatus_pilot.SKIPPED_MESSAGE, lines)
            self.assertNotIn(lstatus_pilot.FINISHED_MESSAGE, lines)

    def test_resumed_routing_approval_keeps_the_age_caveat(self):
        with tempfile.TemporaryDirectory() as temporary:
            attempt = Path(temporary) / "attempt-1"
            attempt.mkdir()
            approval = attempt / "approval.json"
            approval.write_text(json.dumps({
                "approval_scope": proposal_review.LSTATUS_ROUTING_PENDING_AGE,
            }), encoding="utf-8")
            state = proposal_review.ResumeState(
                attempt, "complete", decision="approve",
                decision_path=approval,
            )
            lines: list[str] = []
            screen = harmonize.plan_page.Screen(say=lines.append)
            with mock.patch.object(proposal_review, "render_review"):
                code = lstatus_pilot._show_completed(screen, attempt, state)
            self.assertEqual(0, code)
            self.assertTrue(any(
                "labor-age rule remains pending" in line for line in lines
            ))
            self.assertIn(lstatus_pilot.ROUTING_FINISHED_MESSAGE, lines)
            self.assertNotIn(lstatus_pilot.FINISHED_MESSAGE, lines)

    def test_saved_retry_note_is_sent_to_one_new_attempt(self):
        with tempfile.TemporaryDirectory() as temporary:
            survey = Path(temporary) / "survey"
            survey.mkdir()
            old_attempt = Path(temporary) / "old-attempt"
            new_attempt = Path(temporary) / "new-attempt"
            old_attempt.mkdir()
            payload = object()
            sessions = []

            def session(_survey, _payload, **options):
                sessions.append(options)
                return SimpleNamespace(proposal_path=new_attempt / "proposal.json")

            reviews = iter([
                proposal_review.ReviewDecision(
                    "retry", old_attempt / "retry.json", "check the search route"
                ),
                proposal_review.ReviewDecision(
                    "approve", new_attempt / "approval.json"
                ),
            ])
            with mock.patch.object(lstatus_pilot, "_current_attempt",
                                   side_effect=[old_attempt, new_attempt]):
                code = lstatus_pilot.run(
                    survey,
                    say=lambda _line: None,
                    build_payload=lambda _survey: payload,
                    run_session=session,
                    execute_and_persist=lambda *_args: None,
                    inspect_attempt=lambda _attempt: proposal_review.ResumeState(
                        old_attempt, "complete", decision="retry",
                        decision_path=old_attempt / "retry.json",
                    ),
                    review_attempt=lambda *_args, **_kwargs: next(reviews),
                )
            self.assertEqual(0, code)
            self.assertEqual(
                [{"review_feedback": "check the search route"}], sessions
            )

    def test_local_failure_skip_does_not_claim_a_result_exists(self):
        lines: list[str] = []
        screen = harmonize.plan_page.Screen(say=lines.append)
        feedback, code = lstatus_pilot._decision_outcome(
            screen,
            proposal_review.ReviewDecision(
                "skip", Path("skip.json"), failed_attempt=True
            ),
        )
        self.assertIsNone(feedback)
        self.assertEqual(0, code)
        self.assertIn(lstatus_pilot.FAILED_SKIPPED_MESSAGE, lines)
        self.assertNotIn(lstatus_pilot.SKIPPED_MESSAGE, lines)

    def test_known_failure_is_nonzero_and_never_claims_completion(self):
        def fail(_survey):
            raise payload_builder.PayloadBuildError(
                "The confirmed assembly is stale."
            )

        lines: list[str] = []
        code = lstatus_pilot.run(
            "/survey", say=lines.append, build_payload=fail,
        )
        self.assertEqual(1, code)
        self.assertIn("stale", lines[0])
        self.assertEqual(lstatus_pilot.FAILED_MESSAGE, lines[-1])
        self.assertNotIn("finished", " ".join(lines).casefold())

    def test_a_held_file_is_tried_again_then_named_in_the_error(self):
        """Added (2026-09-29): OneDrive or an antivirus can hold a file on
        Windows for a moment. The replace tries again, then names the file."""
        import file_retry  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / "current.json"
            real = file_retry.os.replace
            calls = []

            def held_twice(source, destination):
                calls.append(destination)
                if len(calls) <= 2:
                    raise PermissionError(13, "held")
                return real(source, destination)

            with mock.patch.object(file_retry, "sleep"), mock.patch.object(
                    file_retry.os, "replace", side_effect=held_twice):
                lstatus_pilot.section_session._atomic_json(
                    target, {"attempt": 1}, root=root)
            self.assertEqual(3, len(calls))
            self.assertEqual({"attempt": 1}, json.loads(target.read_text()))
            with mock.patch.object(file_retry, "sleep"), mock.patch.object(
                    file_retry.os, "replace",
                    side_effect=PermissionError(13, "held")):
                with self.assertRaises(file_retry.FileHeldError) as caught:
                    lstatus_pilot.section_session._atomic_json(
                        target, {"attempt": 2}, root=root)
            message = lstatus_pilot._safe_error(caught.exception)
            self.assertIn("would not let the run replace current.json.", message)
            self.assertIn("Run the same command again.", message)
            self.assertEqual(["current.json"], [p.name for p in root.iterdir()])

    def test_the_plain_live_line_prints_one_line_per_change(self):
        """Added (2026-09-29): the plain form of the one-line live status."""
        import io  # noqa: PLC0415

        stream = io.StringIO()
        screen = lstatus_pilot.plan_page.Screen(
            stream=stream, plain=True, clock=lambda: "12:00:00")
        live = lstatus_pilot._LiveLine(screen)
        live.step("model", "waiting for the model")
        live.tell(tokens=120)
        live.tell(action="searching the questionnaire")
        live.tell(action="searching the questionnaire")
        live.step("checking", "running checks")
        live.done()
        self.assertEqual([
            "12:00:00 labor status, model, waiting for the model, 0:00",
            "12:00:00 labor status, model, searching the questionnaire, 0:00, "
            "120 tokens",
            "12:00:00 labor status, checking, running checks, 0:00, 120 tokens",
            "12:00:00 ok    labor status, proposal checked, 1 request, 0:00, "
            "120 tokens",
        ], stream.getvalue().splitlines())

    def test_interrupt_is_exit_130(self):
        def interrupt(_survey):
            raise KeyboardInterrupt

        lines: list[str] = []
        self.assertEqual(
            130,
            lstatus_pilot.run(
                "/survey", say=lines.append, build_payload=interrupt,
            ),
        )
        self.assertIn(lstatus_pilot.STOPPED_MESSAGE, lines[-1])

    def test_plan_yes_starts_review_flow_without_a_second_intro_prompt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            schema = fixtures.build_schema(root)
            survey = fixtures.build_survey(root, "prepped")
            asked: list[str] = []
            started = []

            def ask(prompt):
                asked.append(prompt)
                return "yes"

            def after(confirmed_survey, _screen, confirmation):
                started.append((confirmed_survey, confirmation))
                return 7

            shown: list[str] = []
            code = harmonize.run(
                survey, gld_schema=schema, ask=ask,
                say=shown.append, after_confirmation=after,
            )
            self.assertEqual(7, code)
            self.assertEqual(survey.resolve(), started[0][0])
            self.assertIsInstance(
                started[0][1], plan_choices.DatasetConfirmation
            )
            self.assertEqual(1, len(asked))
            self.assertIn("one billable lstatus session when needed", asked[0])
            page = "\n".join(shown)
            self.assertIn("calculate/check routing", page)
            self.assertIn("show routing for review", page)
            # CHANGED (2026-09-29, lstatus MVP): the request limits are one
            # line, and the payload policy lines left the page.
            # CHANGED (2026-10-01, B4b item 26): the number comes from
            # MAX_MODEL_REQUESTS_PER_ATTEMPT (it was the literal 8), because
            # one constant of 10 is the limit of every session. Owner,
            # 2026-10-01: "I think request calls limits are problematic, we
            # should limit it all to 10."
            self.assertIn(
                f"at most {session_limits.MAX_MODEL_REQUESTS_PER_ATTEMPT} requests, "
                "up to two schema repairs", page)
            # Added (2026-09-29, data logic): the line names the
            # questionnaire read and when the revision runs.
            self.assertIn("questionnaire read", page)
            self.assertIn("the checker fails or the proposal is partial", page)
            self.assertIn("labor-age rule waits", page)
            self.assertIn("Approval, skip, or a paused review ends it", page)

    # CHANGED (2026-09-30, B1 run loop): the test was
    # test_no_flag_main_connects_labor_status_by_default, and it asserted
    # only that a continuation exists. Spec R3: "The lstatus-only default
    # goes." The test now asserts the whole run.
    def test_no_flag_main_connects_the_whole_run(self):
        with mock.patch.object(harmonize, "run", return_value=0) as entry:
            with self.assertRaises(SystemExit) as stopped:
                harmonize.main(["/survey"])
        self.assertEqual(0, stopped.exception.code)
        self.assertIs(harmonize.continue_with_run,
                      entry.call_args.kwargs["after_confirmation"])
        self.assertTrue(entry.call_args.kwargs["whole_run"])

    def test_plan_only_keeps_the_intro_only_mode(self):
        with mock.patch.object(harmonize, "run", return_value=0) as entry:
            with self.assertRaises(SystemExit) as stopped:
                harmonize.main(["/survey", "--plan-only"])
        self.assertEqual(0, stopped.exception.code)
        self.assertIsNone(entry.call_args.kwargs["after_confirmation"])
        self.assertTrue(entry.call_args.kwargs["proposal_only"])
        self.assertTrue(entry.call_args.kwargs["confirmation_only"])


if __name__ == "__main__":
    unittest.main()
