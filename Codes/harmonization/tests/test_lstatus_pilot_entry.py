"""Entry-boundary tests for the proposal-only lstatus pilot."""
from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import harmonize  # noqa: E402
import lstatus_pilot  # noqa: E402
import payload_builder  # noqa: E402
import plan_fixtures as fixtures  # noqa: E402
import section_session  # noqa: E402


class LstatusPilotEntryTests(unittest.TestCase):
    def test_runner_stops_at_a_saved_unapproved_proposal(self):
        lines: list[str] = []
        payload = object()
        result = SimpleNamespace(proposal_path=Path("Work/proposal.json"))
        built: list[Path] = []
        sessions: list[tuple[Path, object]] = []

        def build(survey):
            built.append(Path(survey))
            return payload

        def session(survey, received):
            sessions.append((Path(survey), received))
            return result

        code = lstatus_pilot.run(
            "/survey", say=lines.append,
            build_payload=build, run_session=session,
        )
        self.assertEqual(0, code)
        self.assertEqual([Path("/survey")], built)
        self.assertEqual([(Path("/survey"), payload)], sessions)
        self.assertEqual(lstatus_pilot.SAVED_MESSAGE, lines[-1])
        self.assertNotIn("Done", "\n".join(lines))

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
        self.assertEqual(
            "No proposal was executed, checked, or approved.", lines[-1]
        )
        self.assertNotIn(lstatus_pilot.SAVED_MESSAGE, lines)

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
        self.assertEqual([lstatus_pilot.STOPPED_MESSAGE], lines)

    def test_later_failure_reports_that_proposal_survived(self):
        proposal_path = Path("Work/harmonization/variables/lstatus/proposal.json")

        def fail_after_save(_survey, _payload):
            error = section_session.SectionSessionError("later audit failed")
            error.proposal_path = proposal_path
            raise error

        lines: list[str] = []
        code = lstatus_pilot.run(
            "/survey", say=lines.append,
            build_payload=lambda _survey: object(),
            run_session=fail_after_save,
        )
        self.assertEqual(1, code)
        self.assertIn("Proposal:", lines[-2])
        self.assertEqual(lstatus_pilot.FAILED_AFTER_SAVE_MESSAGE, lines[-1])
        self.assertNotIn("no proposal was saved", " ".join(lines).lower())

    def test_later_interrupt_reports_that_proposal_survived(self):
        proposal_path = Path("Work/harmonization/variables/lstatus/proposal.json")

        def stop_after_save(_survey, _payload):
            error = KeyboardInterrupt()
            error.proposal_path = proposal_path
            raise error

        lines: list[str] = []
        code = lstatus_pilot.run(
            "/survey", say=lines.append,
            build_payload=lambda _survey: object(),
            run_session=stop_after_save,
        )
        self.assertEqual(130, code)
        self.assertIn("Proposal:", lines[-2])
        self.assertEqual(lstatus_pilot.STOPPED_AFTER_SAVE_MESSAGE, lines[-1])

    def test_plan_yes_can_start_the_pilot_without_a_second_prompt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            schema = fixtures.build_schema(root)
            survey = fixtures.build_survey(root, "prepped")
            asked: list[str] = []
            started: list[Path] = []

            def ask(prompt):
                asked.append(prompt)
                return "yes"

            def after(confirmed_survey, _screen):
                started.append(confirmed_survey)
                return 7

            with mock.patch.object(harmonize.plan_choices, "save_dataset"):
                shown: list[str] = []
                code = harmonize.run(
                    survey, gld_schema=schema, ask=ask,
                    say=shown.append, after_confirmation=after,
                )
            self.assertEqual(7, code)
            self.assertEqual([survey.resolve()], started)
            self.assertEqual(1, len(asked))
            self.assertIn("one billable lstatus proposal session", asked[0])
            page = "\n".join(shown)
            self.assertIn(
                "The pilot stops immediately after saving one schema-valid proposal.",
                page,
            )
            self.assertIn("stops after 3 consecutive no-progress responses", page)
            self.assertIn("It does not execute code, check a result, or approve", page)
            self.assertNotIn("codes each variable", page)
            self.assertNotIn("checks the numbers in Stata", page)


if __name__ == "__main__":
    unittest.main()
