"""Tests for run_doc_check, the gated doc-check re-run in the chat.

Every rule is tested in both directions. The free path runs with no
question and caps the child at zero model calls. The billable path asks
one typed yes, and a decline runs nothing and lands in the DATA log, so
the doc screen never counts a spend refusal as a declined action. The
pre-count is proven against a real classifier_answers.json fixture,
written through the provider's own cache writer, so the cache key in the
test can never drift from the code.

The child process is faked: these tests prove the parent side (the
pre-count, the gate, the command line, and the answer), never a live
model call.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import survey_tools
from survey_tools import SurveyTools

DOCREVIEW = Path(__file__).resolve().parents[2] / "docreview"


def _docreview_modules():
    """The same modules the tool's loader imports, for fixtures."""
    if str(DOCREVIEW) not in sys.path:
        sys.path.insert(0, str(DOCREVIEW))
    import classifier_config  # noqa: PLC0415
    import contracts  # noqa: PLC0415
    import intake  # noqa: PLC0415
    import response_provider  # noqa: PLC0415

    return classifier_config, contracts, intake, response_provider


def boom(prompt: str) -> str:
    raise AssertionError(f"a question was asked and must not be: {prompt!r}")


class FakePopen:
    """A stand-in child. Class attributes configure the next run."""

    calls: list[list[str]] = []
    returncode_next = 0
    stdout_next = "screen printed"
    stderr_next = ""

    def __init__(self, command, **kwargs):
        FakePopen.calls.append(list(command))
        self.returncode = FakePopen.returncode_next

    def communicate(self, timeout=None):
        return FakePopen.stdout_next, FakePopen.stderr_next


class RunDocCheckBase(unittest.TestCase):
    """One survey with two model-bound documents, wired like the pipeline."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.survey = tmp / "SCN_2024_LFS_V01_M"
        self.doc = self.survey / "Doc"
        self.doc.mkdir(parents=True)
        (self.doc / "report.txt").write_text("annual report text")
        (self.doc / "quest.txt").write_text("questionnaire text")
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.docs = tmp / "docreview"
        self.docs.mkdir()
        self.cache_path = self.docs / "classifier_answers.json"
        self.live_config = self.docs / "live_config.yaml"
        self.write_live_config()
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta,
                                 docs_dir=self.docs, doc_dir=self.doc)
        FakePopen.calls = []
        FakePopen.returncode_next = 0
        FakePopen.stdout_next = "screen printed"
        FakePopen.stderr_next = ""

    def write_live_config(self, extra_lines: list[str] | None = None) -> None:
        prompt = (DOCREVIEW / "classifier_prompt.txt").resolve()
        lines = [
            "mode: live",
            "prompt:",
            f"  path: {json.dumps(str(prompt))}",
            "cache:",
            "  enabled: true",
            f"  responses_path: {json.dumps(str(self.cache_path))}",
        ]
        self.live_config.write_text("\n".join(lines + (extra_lines or []))
                                    + "\n")

    def seed_cache(self, names: set[str]) -> None:
        """Write real cache entries through the provider's own writer."""
        classifier_config, contracts_mod, intake, response_provider = \
            _docreview_modules()
        contracts = contracts_mod.load_contracts()
        config = classifier_config.load_classifier_config(self.live_config)
        manifest = intake.scan(self.doc, contracts.readme_filename())
        provider = response_provider.LiveModelProvider(config,
                                                       contracts=contracts)
        for record in manifest.files:
            if record.name in names:
                provider._write_disk_cache(record, {"type": "Report"})
        self.assertTrue(self.cache_path.exists(),
                        "the fixture cache file must be real")

    def run_tool(self, confirm=boom) -> str:
        with mock.patch("subprocess.Popen", FakePopen):
            return self.tools.run_doc_check(confirm=confirm)

    def flag_value(self, command: list[str], flag: str) -> str:
        self.assertIn(flag, command)
        return command[command.index(flag) + 1]

    def data_log_entries(self) -> list[dict]:
        path = self.meta / "data_log.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in
                path.read_text().splitlines() if line.strip()]


class TestPreconditions(RunDocCheckBase):
    """Every missing precondition is refused plainly, before any panel
    and before any child process."""

    # CHANGED (2026-10-27, check audit): the test was
    # test_refuses_without_a_metadata_folder, and the tool refused before
    # the count. With no metadata folder, the doc check now counts and asks
    # as before. A no runs nothing and spends nothing, and the child gets
    # no --metadata-dir (doc_check_command). The owner: "checks flag,
    # never block".
    def test_no_metadata_folder_still_counts_and_asks(self):
        tools = SurveyTools(self.survey, docs_dir=self.docs, doc_dir=self.doc)
        with mock.patch("subprocess.Popen", FakePopen):
            out = tools.run_doc_check(confirm=lambda _: "no")
        self.assertIn("did not confirm", out)
        self.assertEqual(FakePopen.calls, [])

    def test_the_child_command_has_no_metadata_dir_with_none(self):
        count = SimpleNamespace(config_path=Path("live_config.yaml"),
                                ceiling=0)
        command = survey_tools.doc_check_command(count, self.doc, self.docs,
                                                 None)
        self.assertNotIn("--metadata-dir", command)
        command = survey_tools.doc_check_command(count, self.doc, self.docs,
                                                 self.meta)
        self.assertEqual(str(self.meta),
                         command[command.index("--metadata-dir") + 1])

    def test_refuses_without_a_docs_folder(self):
        tools = SurveyTools(self.survey, metadata_dir=self.meta,
                            doc_dir=self.doc)
        with mock.patch("subprocess.Popen", FakePopen):
            out = tools.run_doc_check(confirm=boom)
        self.assertIn("no docs folder", out)
        self.assertEqual(FakePopen.calls, [])

    def test_refuses_without_a_doc_folder(self):
        tools = SurveyTools(self.survey, metadata_dir=self.meta,
                            docs_dir=self.docs)
        with mock.patch("subprocess.Popen", FakePopen):
            out = tools.run_doc_check(confirm=boom)
        self.assertIn("no Doc folder", out)
        self.assertEqual(FakePopen.calls, [])

    # CHANGED (2026-10-27, check audit): the test was
    # test_refuses_without_the_live_config. The tool refused, named the
    # file and ran no child. The pre-count now writes the config from the
    # classifier defaults (the owner: "checks flag, never block"). The two
    # documents have no cached answer, so the tool asks before any paid
    # call, and a no runs no child. The guard of the paid call stays.
    def test_builds_the_live_config_and_still_asks_before_a_paid_call(self):
        self.live_config.unlink()
        asked = []
        out = self.run_tool(confirm=lambda p: asked.append(p) or "no")
        self.assertTrue(self.live_config.is_file())
        self.assertEqual(["  Type yes to spend the model calls: "], asked)
        self.assertIn("did not confirm", out)
        self.assertEqual(FakePopen.calls, [])

    # Added 2026-10-27 (check audit): a docs folder that cannot hold the
    # config still refuses in one plain line, and nothing runs.
    def test_a_docs_folder_that_cannot_take_the_config_refuses(self):
        self.live_config.unlink()
        with mock.patch.object(Path, "write_text",
                               side_effect=PermissionError(13, "denied")):
            out = self.run_tool()
        self.assertIn("live_config.yaml could not be written in the docs "
                      "folder, so nothing ran", out)
        self.assertEqual(FakePopen.calls, [])


class TestTheFreePath(RunDocCheckBase):
    """Every model-bound file is cached, so the run asks nothing, caps
    the child at zero calls, and says the re-run was free."""

    def setUp(self):
        super().setUp()
        self.seed_cache({"report.txt", "quest.txt"})

    def test_runs_with_no_question_and_caps_at_zero(self):
        out = self.run_tool(confirm=boom)
        self.assertEqual(len(FakePopen.calls), 1)
        command = FakePopen.calls[0]
        self.assertEqual("0", self.flag_value(command, "--max-model-calls"))
        self.assertIn("--no-ask", command)
        # SurveyTools resolves the Doc folder. It keeps the caller's
        # spelling of the report folders, because a resolve would drop
        # prep's temporary Windows drive. The command carries each form.
        self.assertEqual(str(self.doc.resolve()),
                         self.flag_value(command, "--doc-dir"))
        self.assertEqual(str(self.docs.absolute()),
                         self.flag_value(command, "--out"))
        self.assertEqual(str(self.meta.absolute()),
                         self.flag_value(command, "--metadata-dir"))
        self.assertEqual(str(self.live_config.absolute()),
                         self.flag_value(command, "--model-config"))
        self.assertTrue(self.flag_value(command, "--run-id"))
        self.assertIn("free", out)

    def test_a_surprise_refusal_says_the_survey_changed(self):
        FakePopen.returncode_next = 2
        FakePopen.stderr_next = "REFUSED: call budget: 0 calls allowed"
        out = self.run_tool(confirm=boom)
        self.assertIn("the survey changed since the count; ask me again", out)

    def test_a_failed_child_is_honest(self):
        FakePopen.returncode_next = 3
        FakePopen.stderr_next = "ERROR: the classifier failed"
        out = self.run_tool(confirm=boom)
        self.assertIn("doc-check failed (exit 3)", out)
        self.assertIn("the classifier failed", out)

    def test_the_answer_summarizes_screen_actions_and_cost(self):
        (self.docs / "doc_check_screen.json").write_text(json.dumps({
            "state": "REVIEW",
            "reasons": ["2 file(s) need a person"],
            "tally": "4 files: 2 filed, 2 HR",
            "answers": [{"label": "classifier",
                         "text": "live: some-model, prompt p3"}],
        }))
        (self.docs / "proposed_actions.json").write_text(json.dumps({
            "actions": [
                {"n": 1, "kind": "convert",
                 "sentence": "Convert report.doc to report.docx."},
                {"n": 2, "kind": "rename",
                 "sentence": "File quest.txt into Doc/Questionnaires."},
            ],
        }))
        out = self.run_tool(confirm=boom)
        self.assertIn("State: REVIEW.", out)
        self.assertIn("2 file(s) need a person", out)
        self.assertIn("4 files: 2 filed, 2 HR", out)
        self.assertIn("live: some-model, prompt p3", out)
        self.assertIn("1. Convert report.doc to report.docx.", out)
        self.assertIn("2. File quest.txt into Doc/Questionnaires.", out)
        self.assertIn("apply_proposed_action", out)
        self.assertIn("free", out)


class TestTheBillablePath(RunDocCheckBase):
    """One of two files needs a fresh billable call. The panel says the
    counts and the repair sentence; a decline runs nothing and lands in
    the DATA log; a yes passes the consented ceiling to the child."""

    def setUp(self):
        super().setUp()
        self.seed_cache({"report.txt"})
        self.panels: list[list[str]] = []
        patcher = mock.patch.object(
            survey_tools.ui, "confirm_panel",
            lambda action, lines: self.panels.append(list(lines)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def expected_ceiling(self) -> int:
        classifier_config, _, _, _ = _docreview_modules()
        config = classifier_config.load_classifier_config(self.live_config)
        return (1 * config.retry.repair_total_calls
                * config.retry.transient_total_calls)

    def test_the_panel_is_honest_about_the_cost(self):
        self.run_tool(confirm=lambda p: "yes")
        self.assertEqual(len(self.panels), 1)
        text = "\n".join(self.panels[0])
        self.assertIn("1 file(s) need billable model calls", text)
        self.assertIn("1 are read from the cache free", text)
        self.assertIn("cost more than one billed call when the answer "
                      "needs repair", text)

    def test_a_yes_passes_the_consented_ceiling(self):
        out = self.run_tool(confirm=lambda p: "yes")
        self.assertEqual(len(FakePopen.calls), 1)
        command = FakePopen.calls[0]
        self.assertEqual(str(self.expected_ceiling()),
                         self.flag_value(command, "--max-model-calls"))
        self.assertIn("1 file(s) were consented", out)
        self.assertIn(f"capped at {self.expected_ceiling()} billed", out)

    def test_a_decline_runs_nothing_and_logs_into_the_data_log(self):
        out = self.run_tool(confirm=lambda p: "no")
        self.assertIn("did not confirm", out)
        self.assertEqual(FakePopen.calls, [])
        entries = self.data_log_entries()
        declines = [e for e in entries if e.get("kind") == "consent"]
        self.assertEqual(len(declines), 1)
        self.assertEqual("billable model calls: doc-check re-run",
                         declines[0]["question"])
        self.assertEqual("no", declines[0]["answer"])
        self.assertEqual("declined", declines[0]["outcome"])
        self.assertFalse(
            (self.meta / "doc_log.jsonl").exists(),
            "a spend refusal must never land in the doc log, where the "
            "screen would count it as a declined action")

    def test_eof_at_the_prompt_is_a_no(self):
        def eof(prompt):
            raise EOFError

        out = self.run_tool(confirm=eof)
        self.assertIn("did not confirm", out)
        self.assertEqual(FakePopen.calls, [])
        self.assertEqual(len(self.data_log_entries()), 2,
                         "the header line plus one decline")

    def test_a_refusal_after_consent_is_reported_not_reworded(self):
        FakePopen.returncode_next = 2
        FakePopen.stderr_next = "REFUSED: cost guard: too many files"
        out = self.run_tool(confirm=lambda p: "yes")
        self.assertIn("doc-check refused the run (exit 2)", out)
        self.assertNotIn("the survey changed since the count", out)


class TestTheCostGuard(RunDocCheckBase):
    """More model-bound files than cost.max_files_per_run is refused
    plainly, before any panel and before any child process."""

    def test_refuses_before_any_panel(self):
        self.write_live_config(extra_lines=["cost:",
                                            "  max_files_per_run: 1"])
        out = self.run_tool(confirm=boom)
        self.assertIn("cost guard", out)
        self.assertEqual(FakePopen.calls, [])

    def test_a_run_within_the_guard_is_not_blocked(self):
        self.write_live_config(extra_lines=["cost:",
                                            "  max_files_per_run: 2"])
        self.seed_cache({"report.txt", "quest.txt"})
        out = self.run_tool(confirm=boom)
        self.assertEqual(len(FakePopen.calls), 1)
        self.assertIn("free", out)


class TestTheTimeout(RunDocCheckBase):
    """A child past the timeout gets SIGINT, then a grace period, then
    the kill. Paid answers are flushed to the cache as they arrive, so
    the message says nothing was lost."""

    def test_sigint_then_grace_then_kill(self):
        events: list[str] = []

        class HungPopen:
            def __init__(self, command, **kwargs):
                self.returncode = None
                self.communicates = 0

            def communicate(self, timeout=None):
                self.communicates += 1
                if self.communicates <= 2:
                    events.append(f"communicate(timeout={timeout})")
                    raise subprocess.TimeoutExpired(cmd="run_full",
                                                    timeout=timeout)
                events.append("communicate(final)")
                return "", ""

            def send_signal(self, sig):
                events.append(f"signal({sig})")

            def kill(self):
                events.append("kill")

        self.seed_cache({"report.txt", "quest.txt"})
        with mock.patch("subprocess.Popen", HungPopen):
            out = self.tools.run_doc_check(confirm=boom)
        self.assertEqual(events, [
            f"communicate(timeout={survey_tools.DOC_CHECK_TIMEOUT_SECONDS})",
            f"signal({int(__import__('signal').SIGINT)})",
            f"communicate(timeout={survey_tools.DOC_CHECK_GRACE_SECONDS})",
            "kill",
            "communicate(final)",
        ])
        self.assertIn("was stopped", out)
        self.assertIn("in the cache", out)


class TestRegistration(unittest.TestCase):
    """The tool is offered to the model and routed by the chat."""

    def test_the_tool_is_offered_to_the_model(self):
        schema = next(t for t in survey_tools.tool_schemas()
                      if t["name"] == "run_doc_check")
        self.assertIn("batch of changes", schema["description"])
        self.assertIn("read_proposals", schema["description"])
        self.assertIn("are we clear now", schema["description"])

    def test_the_chat_routes_the_tool(self):
        import readiness_chat as rc  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp) / "SCN_2024_LFS_V01_M"
            (survey / "Doc").mkdir(parents=True)
            meta = Path(tmp) / "metadata"
            meta.mkdir()
            # CHANGED (2026-10-15, reply style): the fake takes the confirm
            # that the chat now gives (ui.ask, so the typed yes is cyan),
            # and the test checks that it is ui.ask. The fake took no
            # confirm before. The routing assertion is the same.
            given = []
            with mock.patch.object(rc, "TOOLS_DIR",
                                   Path(tmp) / "no-such-packs"), \
                 mock.patch.object(SurveyTools, "run_doc_check",
                                   lambda self, confirm=None:
                                   given.append(confirm) or "the fresh state"):
                tools, dispatch = rc.build_tools(meta, None,
                                                 survey_root=survey)
                names = [t["name"] for t in tools]
                self.assertIn("run_doc_check", names)
                self.assertEqual("the fresh state",
                                 dispatch("run_doc_check", {}))
            self.assertEqual([rc.ui.ask], given)


if __name__ == "__main__":
    unittest.main()
