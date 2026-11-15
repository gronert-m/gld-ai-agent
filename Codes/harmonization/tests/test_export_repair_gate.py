"""The repair question of a failed export check. No model call, no network.

Added (2026-11-14, repair question). A failed Stata check asks one question
before the billable repair. Only a typed yes builds a runner. Each other
answer, and the end of input, ends the export with exit 2 and keeps the
draft in Work.

The cases with the real runner run real Stata on the INVENTED survey of
test_export_do. They use the real readiness_chat.build_runner with a fake
gateway client, as tests/test_session_record.py does, so they read no
setting of the machine.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import export_do  # noqa: E402
import export_repair  # noqa: E402
import export_run  # noqa: E402
import export_verify  # noqa: E402
import plan_page  # noqa: E402
import readiness_chat  # noqa: E402
import stata_exec  # noqa: E402
import test_export_repair as repair_fixtures  # noqa: E402


class Built(Exception):
    """A runner was built."""


def end_of_input(_prompt):
    raise EOFError


class TheGateTests(repair_fixtures.Fixture):
    def run_export(self, ask, factory) -> tuple[int, list]:
        asked = []

        def answer(prompt):
            asked.append(prompt)
            return ask(prompt)
        screen = plan_page.Screen(say=self.lines.append, plain=True, ask=answer)
        with mock.patch.object(export_do, "export_survey", return_value=self.result), \
                mock.patch.object(export_verify, "verify_export",
                                  side_effect=[self.failure] * 3), \
                mock.patch.object(export_verify, "publish_export",
                                  side_effect=AssertionError("no publication")):
            return export_run.run(self.survey, screen, runner_factory=factory), asked

    def test_each_answer_other_than_yes_builds_no_runner(self):
        for ask in (lambda _: "no", lambda _: "", end_of_input):
            self.lines = []
            factory = mock.Mock(side_effect=AssertionError("no runner"))
            code, asked = self.run_export(ask, factory)
            self.assertEqual(2, code, "\n".join(self.lines))
            self.assertEqual([export_run.REPAIR_ASK], asked)
            factory.assert_not_called()
            self.assertIn(export_run.NO_REPAIR_STARTED, self.lines)
            self.assertIn(export_run.REPAIR_INTRO, self.lines)
            limits = export_run.REPAIR_LIMITS.format(requests=export_repair.MAX_REQUESTS,
                                                     drafts=export_repair.MAX_REPAIRS)
            self.assertIn(limits, self.lines)
            self.assertTrue(any(line.startswith("Request 1 has about ") for line in self.lines))
        events = [json.loads(line) for line in
                  (self.folder.parent / "run.jsonl").read_text().splitlines()]
        self.assertNotIn("repair_started", [event["event"] for event in events])

    def test_a_yes_builds_the_runner(self):
        factory = mock.Mock(side_effect=Built())
        code, asked = self.run_export(lambda _: " Yes ", factory)
        self.assertEqual(2, code, "\n".join(self.lines))
        self.assertEqual(1, factory.call_count)
        self.assertNotIn(export_run.NO_REPAIR_STARTED, self.lines)
        self.assertTrue(any("Repair stopped (Built)" in line for line in self.lines))

    def test_a_runner_that_raises_ends_as_a_no_does(self):
        runner = mock.Mock()
        runner.configure_limits.side_effect = RuntimeError("invented failure")
        runner.usage.return_value = {}
        factory = mock.Mock(return_value=runner)
        code, _asked = self.run_export(lambda _: "yes", factory)
        self.assertEqual(2, code, "\n".join(self.lines))
        self.assertTrue(any("Repair stopped (RuntimeError)" in line for line in self.lines))
        self.assertIn("All drafts and logs are kept in Work. Nothing was copied to Programs.",
                      self.lines)

    def test_the_question_shows_the_table_and_the_agent_gets_no_value(self):
        # Added (2026-11-14, table of differences). The value 999 is
        # INVENTED. The question shows the pair, and the agent gets only the
        # name, the row count and saved_file.
        table = ["- age: 1 rows differ (replay value -> final value).", "  - 20 -> 999: 1 rows"]
        failure = dict(self.failure, mismatches=[{
            "variable": "age", "rows": 1, "saved_file": False,
            "final_path": str(self.folder / "final.dta"),
            "saved_path": str(self.survey / "approved-values" / "age.jsonl")}])

        def verify(_result, **options):
            options["show_table"](table)
            return failure
        openings = []
        runner = mock.Mock()
        runner.usage.return_value = {}
        runner.run_turn.side_effect = lambda opening, **_options: openings.append(opening)
        screen = plan_page.Screen(say=self.lines.append, plain=True, ask=lambda _: "yes")
        with mock.patch.object(export_do, "export_survey", return_value=self.result), \
                mock.patch.object(export_verify, "verify_export", side_effect=verify), \
                mock.patch.object(export_verify, "publish_export",
                                  side_effect=AssertionError("no publication")):
            code = export_run.run(self.survey, screen, runner_factory=mock.Mock(return_value=runner))
        self.assertEqual(2, code, "\n".join(self.lines))
        start = self.lines.index(export_run.REPAIR_TABLE)
        self.assertEqual(table, self.lines[start + 1:start + 3])
        self.assertEqual(1, len(openings))
        sent = json.loads(openings[0])["failure"]
        self.assertEqual([{"variable": "age", "rows": 1, "saved_file": False}], sent["mismatches"])
        self.assertNotIn("999", openings[0])
        self.assertNotIn("final.dta", openings[0])


class Gateway:
    """A fake client of the gateway. It gives scripted replies and sends
    nothing."""

    def __init__(self, steps):
        self.steps, self.kwargs = list(steps), []
        self.responses = SimpleNamespace(create=self._create)

    def with_options(self, **_options):
        return self

    def _create(self, **kwargs):
        self.kwargs.append(kwargs)
        step = self.steps.pop(0) if self.steps else {"text": "Done."}
        out = []
        if step.get("text"):
            out.append(SimpleNamespace(type="message", content=[
                SimpleNamespace(type="output_text", text=step["text"])]))
        for index, (name, arguments) in enumerate(step.get("calls", [])):
            out.append(SimpleNamespace(type="function_call", call_id=f"c{len(self.kwargs)}_{index}",
                                       name=name, arguments=json.dumps(arguments)))
        return SimpleNamespace(id=f"r{len(self.kwargs)}", status="completed", output=out,
                               output_text=step.get("text"),
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=100))


STATA = stata_exec.find_stata_exe()


@unittest.skipUnless(STATA and Path(STATA).is_file(), "needs Stata")
class TheRealRunnerTests(unittest.TestCase):
    """S1: a wrong source name, r(111), that the repair restores. S6: the
    agent cannot repair the fault and explains it."""

    def damaged(self):
        from test_export_do import ExportTests
        ExportTests.setUpClass()
        self.addCleanup(ExportTests.tearDownClass)
        result = ExportTests.result
        original = result.path.read_text(encoding="utf-8")
        age = re.search(r"(?ms)^\s*\*<_age_>\n(.*?)^\s*\*</_age_>", original)
        # CHANGED (2026-11-14, plain do-file): the block reads the raw age by
        # its new name __age_raw_0. It read age.
        correct = [line for line in age[1].splitlines()
                   if line.lstrip().startswith(("replace ", "gen ")) and " = __age_raw_0 if " in line][0]
        broken = correct.replace(" = __age_raw_0 if ", " = gld_missing_age_source if ", 1)
        result.path.write_text(original.replace(correct, broken, 1), encoding="utf-8")
        manifest = json.loads(result.manifest_path.read_text())
        manifest["candidate_sha256"] = hashlib.sha256(result.path.read_bytes()).hexdigest()
        result.manifest_path.write_text(json.dumps(manifest))
        return result, correct, broken

    def go(self, result, gateway):
        lines = []
        screen = plan_page.Screen(say=lines.append, plain=True, ask=lambda _prompt: "yes")
        with mock.patch.object(export_do, "export_survey", return_value=result), \
                mock.patch.object(readiness_chat.wb_auth, "shared_client", lambda **_: gateway), \
                mock.patch.object(readiness_chat.wb_auth, "company_model", lambda: "invented-model"), \
                mock.patch.object(readiness_chat.gld_settings, "get", lambda key, default=None: default):
            return export_run.run(result.survey, screen, stata_exe=STATA), lines

    def test_s1_the_real_runner_restores_the_source_and_publishes_with_a_flag(self):
        result, correct, broken = self.damaged()
        patch = {"explanation": "Restore the approved age source.",
                 "edits": [{"block": "age", "before": broken, "after": correct}]}
        gateway = Gateway([{"calls": [("read_export_block", {"block": "age"})]},
                           {"calls": [("submit_export_repair", patch)]}, {"text": "Done."}])
        code, lines = self.go(result, gateway)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertTrue(gateway.kwargs)
        self.assertEqual([tool["name"] for tool in export_repair.TOOLS],
                         [tool["name"] for tool in gateway.kwargs[0]["tools"]])
        said = " ".join(" ".join(lines).split())
        self.assertIn(" ".join(export_run.REPAIRED_FLAG.split()), said)
        self.assertTrue(result.programs_path.is_file())

    def test_s6_the_agent_explains_a_fault_and_nothing_is_published(self):
        result, _correct, _broken = self.damaged()
        gateway = Gateway([{"calls": [("explain_export_failure",
                                       {"reason": "The INVENTED fault needs a person."})]},
                           {"text": "Done."}])
        code, lines = self.go(result, gateway)
        self.assertEqual(2, code, "\n".join(lines))
        self.assertTrue(gateway.kwargs)
        self.assertFalse(result.programs_path.exists())
        self.assertIn("All drafts and logs are kept in Work. Nothing was copied to Programs.", lines)


if __name__ == "__main__":
    unittest.main()
