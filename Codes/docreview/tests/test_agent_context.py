#!/usr/bin/env python3
"""Tests for the finding context of the doc-check agent.

On 2026-10-09 the owner opened the agent at the year question of the doc
check and typed "what is this document". The agent asked which document,
because run_full gave the chat no finding. These tests prove that each
place of run_full that opens the agent gives it the findings that the
screen showed before the question, as --context:

  * the year question: the one file, "document year mismatch" and the
    words of its screen line;
  * the first agent question: the rows that the screen holds;
  * the question after a failed action and after a failed filing: that
    file and the failure line.

A screen with no held row gives no --context, and the command is as
before. The last test runs the year command through the chat with a fake
client: the chat prints the next step of the finding, and the first
request goes before the person types and carries the file and the finding
(CHANGED 2026-10-29, next steps).

No model and no network: the agent command is captured, and a fake
client answers the chat. Every survey, file and finding in here is
invented.
"""
from __future__ import annotations

import copy
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import _support  # noqa: E402

_support.ensure_clean_fixtures()

import contracts as contracts_mod  # noqa: E402
import readiness_chat as rc  # noqa: E402
import run_full  # noqa: E402
import ui  # noqa: E402
import wb_auth  # noqa: E402

AR = "GEO_2024_LFS_annual_report.pdf"
Q = "GEO_2024_LFS_household_questionnaire.pdf"
Q_FILED = "GEO_2024_LFS_Q-Household.pdf"
REASON = "The cover states 2019."


def contexts(command: list[str]) -> list[dict]:
    """The findings of the --context arguments of one agent command."""
    values = [arg.split("=", 1)[1] for arg in command
              if arg.startswith("--context=")]
    return rc.parse_context(values)


class FakeClient:
    """A Responses client that keeps a copy of each request and answers
    with one text."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.responses = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        block = SimpleNamespace(type="output_text", text="fake answer")
        message = SimpleNamespace(type="message", content=[block],
                                  status="completed", id="msg_1")
        return SimpleNamespace(
            id=f"resp_{len(self.requests)}", status="completed",
            incomplete_details=None, output=[message],
            output_text="fake answer",
            usage=SimpleNamespace(input_tokens=10, output_tokens=2))


def routed_year():
    """The contract action of the year mismatch before 2026-10-27.

    CHANGED (2026-10-27, check audit): the contract flags a year mismatch
    now, and the file is filed under the folder year, so the year
    conversation does not come in a run with the default contract. The
    conversation stays in the code for a contract that routes the year to
    a person. The tests of the conversation run with that action, so they
    still test it. The owner: "checks flag, never block"."""
    real = contracts_mod.Contracts.blocking_action

    def action(self, code):
        if code == "document_year_mismatch":
            return "route_to_human_review"
        return real(self, code)

    return mock.patch.object(contracts_mod.Contracts, "blocking_action",
                             action)


class AgentCase(unittest.TestCase):
    """Run the real CLI on a copy of the clean fixture survey, with the
    agent command captured in place of a chat."""

    # True for the tests of the year conversation (routed_year).
    YEAR_ROUTED = False

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.tmp = Path(tempfile.mkdtemp())
        ui.force_plain()
        if self.YEAR_ROUTED:
            patch = routed_year()
            patch.start()
            self.addCleanup(patch.stop)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def survey(self) -> Path:
        return _support.copy_clean_survey(self.tmp) / "Doc"

    def responses(self, year: int | None = None, copy_of_q: bool = False
                  ) -> Path:
        """The clean answers. ``year`` is the year that the questionnaire
        states, with REASON as its evidence. ``copy_of_q`` adds a byte
        copy of the questionnaire."""
        blob = json.loads(_support.CLEAN_RESPONSES.read_text())
        if year is not None:
            blob[Q]["document_year_stated"] = year
            blob[Q]["evidence"] = [{"decision": "other",
                                    "location": "cover",
                                    "finding": REASON}]
        if copy_of_q:
            twin = dict(blob[Q])
            twin["current_file_name"] = "q_copy.pdf"
            blob["q_copy.pdf"] = twin
        path = self.tmp / "responses.json"
        path.write_text(json.dumps(blob), encoding="utf-8")
        return path

    def run_cli(self, doc: Path, responses: Path, answers):
        """Scripted answers, one per prompt, in order. An answer may be a
        callable that runs when its prompt appears. A script shorter than
        the prompts fails the test. Returns the exit code, the printed
        text, the prompts and the agent commands."""
        argv = ["--doc-dir", str(doc), "--responses", str(responses),
                "--out", str(self.tmp / "out"), "--run-id", "CTX",
                "--timestamp", "1970-01-01T00:00:00Z"]
        asked: list[str] = []
        seq = list(answers)
        launched: list[list[str]] = []

        def fake_input(prompt=""):
            if not seq:
                raise AssertionError(f"asked one question too many: "
                                     f"{prompt!r}")
            asked.append(prompt)
            answer = seq.pop(0)
            return answer() if callable(answer) else answer

        # proposed_actions.json as the agent read it at each spawn. The
        # closing screen rewrites the file after the agent.
        self.spawned_plans = []

        def fake_spawn(command, *args, **kwargs):
            launched.append(list(command))
            self.spawned_plans.append(
                (self.tmp / "out" / "proposed_actions.json").read_text())
            # What the agent does in the chat, when a test gives it.
            if getattr(self, "agent_does", None) is not None:
                self.agent_does()
            return SimpleNamespace(returncode=0)

        buf = io.StringIO()
        with mock.patch("builtins.input", fake_input), \
                mock.patch.object(run_full.subprocess, "run", fake_spawn), \
                redirect_stdout(buf):
            code = run_full.main(argv)
        self.assertEqual([], seq, "a scripted answer was not used")
        return code, buf.getvalue(), asked, launched


class TestYearQuestion(AgentCase):

    YEAR_ROUTED = True

    def test_a_at_the_year_question_passes_that_file_and_its_finding(self):
        doc = self.survey()
        # Agent no, year question a, closing question Enter, rename no.
        code, text, asked, launched = self.run_cli(
            doc, self.responses(year=2019), ("no", "a", "", "no"))
        self.assertEqual(0, code)
        self.assertIn("Waive it, open the agent, or leave it?", asked[1])
        self.assertEqual(1, len(launched))
        self.assertEqual([{"file": Q, "finding": "document year mismatch",
                           "reason": REASON}], contexts(launched[0]))
        # The same words as the line on the screen.
        self.assertIn(f"{Q}: document year mismatch. {REASON}", text)

    def test_the_command_keeps_its_other_arguments(self):
        doc = self.survey()
        _, _, _, launched = self.run_cli(
            doc, self.responses(year=2019), ("no", "a", "", "no"))
        rest = [arg for arg in launched[0]
                if not arg.startswith("--context=")]
        self.assertEqual(run_full._agent_command(
            self.tmp / "out", doc, None), rest)


class TestYearConversationSpawn(unittest.TestCase):
    """ask_year_questions alone: the spawn callback gets the one finding
    of the file, and a file that is not asked gives no spawn."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.doc = Path(self._tmp.name) / "THA_2003_LFS" / "Doc"
        self.doc.mkdir(parents=True)
        self.waivers = Path(self._tmp.name) / "waivers.json"

    def row(self, name):
        (self.doc / name).write_bytes(b"survey bytes")
        return {"original_filename": name,
                "original_path": str(self.doc / name),
                "recommended_action": "needs_human",
                "blocking_conditions": ["document_year_mismatch"],
                "evidence_summary": "The title page says 2001."}

    def ask(self, rows, answers):
        seq = list(answers)
        spawned: list = []

        def confirm(prompt=""):
            if not seq:
                raise AssertionError(f"asked one question too many: "
                                     f"{prompt!r}")
            return seq.pop(0)

        with redirect_stdout(io.StringIO()):
            run_full.ask_year_questions(lambda: rows, self.doc,
                                        self.waivers, confirm, None,
                                        spawned.append)
        self.assertEqual([], seq)
        return spawned

    def test_a_gives_the_finding_of_that_file(self):
        rows = [self.row("one.pdf"), self.row("two.pdf")]
        # one.pdf: Enter. two.pdf: a, then Enter at the closing question.
        spawned = self.ask(rows, ("", "a", ""))
        self.assertEqual([[{"file": "two.pdf",
                            "finding": "document year mismatch",
                            "reason": "The title page says 2001."}]],
                         spawned)

    def test_no_a_gives_no_spawn(self):
        self.assertEqual([], self.ask([self.row("one.pdf")], ("",)))


class TestFirstOffer(AgentCase):

    YEAR_ROUTED = True

    def test_the_first_offer_passes_the_held_rows(self):
        doc = self.survey()
        # Agent yes, year question Enter, rename no.
        code, _, asked, launched = self.run_cli(
            doc, self.responses(year=2019), ("yes", "", "no"))
        self.assertEqual(0, code)
        self.assertIn("Spawn the doc-check agent?", asked[0])
        self.assertEqual(1, len(launched))
        # The two HR rows of the screen, in the order of the screen. The
        # clean fixture holds an empty file, which needs a person.
        self.assertEqual([{"file": Q, "finding": "document year mismatch",
                           "reason": REASON},
                          {"file": "empty.pdf", "finding": "file unreadable",
                           "reason": "Empty: the file is empty (0 bytes)."}],
                         contexts(launched[0]))

    def test_no_held_row_gives_no_context(self):
        """The other direction: every row files, so the screen holds no
        finding, and the command is the command of before."""
        doc = self.survey()
        (doc / "empty.pdf").unlink()
        code, _, _, launched = self.run_cli(
            doc, self.responses(), ("yes", "no", "no"))
        self.assertEqual(0, code)
        self.assertEqual(1, len(launched))
        self.assertEqual([], [arg for arg in launched[0]
                              if arg.startswith("--context")])
        self.assertEqual(run_full._agent_command(
            self.tmp / "out", doc, None), launched[0])


class TestFailureOffers(AgentCase):

    def test_a_failed_filing_passes_the_file_and_the_error(self):
        doc = self.survey()

        def plant_then_yes():
            # A file takes the questionnaire's target between the yes and
            # the filing, so its filing fails.
            (doc / "Questionnaires" / Q_FILED).write_bytes(b"another file")
            return "yes"

        code, text, _, launched = self.run_cli(
            doc, self.responses(), ("no", "yes", plant_then_yes, "yes"))
        self.assertEqual(1, code)
        self.assertEqual(1, len(launched))
        found = contexts(launched[0])
        self.assertEqual(1, len(found))
        self.assertEqual(Q, found[0]["file"])
        self.assertEqual("the filing failed", found[0]["finding"])
        self.assertTrue(found[0]["reason"])
        # The reason is the red line of the screen.
        self.assertIn(f"{Q}: {found[0]['reason']}", " ".join(text.split()))

    def test_a_failed_action_passes_the_file_and_the_failure(self):
        doc = self.survey()
        shutil.copyfile(doc / Q, doc / "q_copy.pdf")
        real = run_full.doc_check.execute_plan

        def locked(steps, *args, **kwargs):
            if steps and steps[0].get("kind") == "archive_duplicate":
                return {"failed": [(steps[0]["file"],
                                    "the archive folder is locked")]}
            return real(steps, *args, **kwargs)

        with mock.patch.object(run_full.doc_check, "execute_plan", locked):
            # Agent no, archive yes (it fails), agent yes. CHANGED
            # (2026-10-27, check audit): the duplicate name no longer stops
            # the batch, so the rename of the annual report comes after,
            # and it gets no.
            code, text, asked, launched = self.run_cli(
                doc, self.responses(copy_of_q=True),
                ("no", "yes", "yes", "no"))
        self.assertIn("the archive folder is locked", text)
        self.assertIn("Spawn the doc-check agent?", asked[2])
        self.assertEqual(1, len(launched))
        self.assertEqual([{"file": "q_copy.pdf",
                           "finding": "the archive failed",
                           "reason": "the archive folder is locked"}],
                         contexts(launched[0]))


class TestHelpers(unittest.TestCase):

    def row(self, name, action="needs_human", codes=(), evidence="",
            certainty="sure"):
        return {"original_filename": name, "recommended_action": action,
                "blocking_conditions": list(codes),
                "evidence_summary": evidence, "certainty": certainty}

    def test_the_held_rows_are_bl_then_hr_and_never_af_or_wa(self):
        # CHANGED (2026-10-27, check audit): the BL row had the code
        # duplicate_proposed_filename, which holds only its file now (HR).
        # readme_would_be_renamed still stops the batch (BL).
        contracts = contracts_mod.load_contracts()
        rows = [self.row("b.pdf", codes=["document_year_mismatch"],
                         evidence="It says 2001."),
                self.row("a.pdf", action="auto_file"),
                self.row("w.pdf", codes=["document_year_mismatch"]),
                self.row("c.pdf", codes=["readme_would_be_renamed"])]
        found = run_full.held_findings(SimpleNamespace(rows=rows),
                                       contracts, {"w.pdf": "accepted"})
        self.assertEqual(["c.pdf", "b.pdf"], [f["file"] for f in found])
        self.assertEqual({"file": "b.pdf",
                          "finding": "document year mismatch",
                          "reason": "It says 2001."}, found[1])

    def test_a_row_with_no_code_still_has_words(self):
        self.assertEqual("the classifier was not sure enough to file it",
                         run_full.row_finding(self.row(
                             "x.pdf", certainty="review"))["finding"])
        self.assertEqual("a person has to decide",
                         run_full.row_finding(self.row("x.pdf"))["finding"])

    def test_at_most_ten_findings_go_and_one_item_counts_the_rest(self):
        findings = [run_full.finding_of(f"f{n}.pdf", "a finding", "why")
                    for n in range(13)]
        args = run_full.context_args(findings)
        self.assertEqual(11, len(args))
        parsed = rc.parse_context([a.split("=", 1)[1] for a in args])
        self.assertEqual([f"f{n}.pdf" for n in range(10)],
                         [item["file"] for item in parsed[:10]])
        self.assertEqual({"more": 3}, parsed[10])

    def test_ten_findings_or_fewer_have_no_more_item(self):
        findings = [run_full.finding_of(f"f{n}.pdf", "a finding", "why")
                    for n in range(10)]
        args = run_full.context_args(findings)
        self.assertEqual(10, len(args))
        self.assertNotIn("more", " ".join(args))
        self.assertEqual([], run_full.context_args([]))

    def test_a_long_reason_is_cut_at_a_word_and_says_so(self):
        reason = " ".join(["word"] * 400)
        found = run_full.finding_of("x.pdf", "a finding", reason)
        self.assertLessEqual(len(found["reason"]),
                             run_full.CONTEXT_REASON_CHARS
                             + len(run_full.CONTEXT_CUT_NOTE) + 1)
        self.assertTrue(found["reason"].endswith(
            " word " + run_full.CONTEXT_CUT_NOTE))
        self.assertNotIn("...", found["reason"])
        short = run_full.finding_of("x.pdf", "a finding", "It says 2001.")
        self.assertEqual("It says 2001.", short["reason"])

    def test_the_largest_command_stays_far_below_the_windows_limit(self):
        long_name = "n" * 250 + ".pdf"
        findings = [run_full.finding_of(long_name, "x " * 100, "y " * 5000)
                    for _ in range(40)]
        command = run_full._agent_command(Path("/out"), Path("/doc"), None,
                                          findings)
        self.assertLess(len(" ".join(command)), 20_000)


class TestYearCommandThroughTheChat(AgentCase):
    """The year command, run by the chat with a fake client."""

    YEAR_ROUTED = True

    def chat(self, command: list[str], typed: list[str]):
        client = FakeClient()
        answers = list(typed)

        def ask(prompt: str) -> str:
            if not answers:
                raise EOFError
            return answers.pop(0)

        out = io.StringIO()
        environment = {
            "WB_TEAM_NAME": "gld-test",
            "GLD_READINESS_CONFIG": str(self.tmp / "no-settings.json"),
            "GLD_USAGE_LEDGER": str(self.tmp / "ledger.json")}
        with mock.patch.dict(os.environ, environment), \
                mock.patch.object(sys, "argv",
                                  ["readiness_chat.py", *command[2:]]), \
                mock.patch.object(wb_auth, "team_name",
                                  return_value="gld-test"), \
                mock.patch.object(wb_auth, "company_client",
                                  return_value=client), \
                mock.patch.object(wb_auth, "company_model",
                                  return_value="gpt-fake"), \
                mock.patch.object(rc.gld_settings, "get",
                                  side_effect=lambda name, default="":
                                  default), \
                mock.patch.object(rc.ui, "ask", ask), \
                mock.patch.object(rc.ui, "banner",
                                  lambda text: print("BANNER")), \
                mock.patch.object(rc.ui, "chat_reply"), \
                redirect_stdout(out):
            rc.main()
        return client, out.getvalue()

    def year_command(self) -> list[str]:
        """The year command, and proposed_actions.json as the agent read
        it when it opened. The closing screen of the run rewrote the file
        after the agent, so the file goes back to its state at the open."""
        doc = self.survey()
        _, _, _, launched = self.run_cli(
            doc, self.responses(year=2019), ("no", "a", "", "no"))
        self.assertEqual(1, len(launched))
        self.assertTrue(launched[0][1].endswith("readiness_chat.py"))
        (self.tmp / "out" / "proposed_actions.json").write_text(
            self.spawned_plans[0])
        self.step = json.loads(self.spawned_plans[0])["next_steps"][0]["step"]
        return launched[0]

    # CHANGED (2026-10-29, next steps): the year command gives
    # --next-steps. The chat prints the one step of the finding in place of
    # the line "The agent knows the finding", and it sends the first message
    # with no typing. The owner said yes to this start of the agent: "The
    # cost is one model request when the agent opens." Before, these two
    # tests said that the first request carried the finding with the first
    # typed message, and that no request went before the person typed.
    def test_the_chat_prints_the_step_and_sends_the_finding_first(self):
        client, text = self.chat(self.year_command(),
                                 ["what is this document", "and its year?"])
        lines = text.splitlines()
        start = lines.index("BANNER")
        self.assertEqual("Next steps for GEO_2024_LFS (1 open):",
                         lines[start + 1])
        end = next(n for n, line in enumerate(lines)
                   if line.startswith("Answering sends report text"))
        self.assertEqual(
            f"{self.step}. Decide on {Q}: document year mismatch. {REASON} "
            "Waive it, archive it, or ask me to read it.",
            " ".join(" ".join(lines[start + 2:end]).split()))
        self.assertNotIn("The agent knows the finding", text)
        self.assertEqual(3, len(client.requests))
        first = client.requests[0]["input"][0]["content"]
        self.assertIn(f"- {Q}: document year mismatch. {REASON}", first)
        self.assertIn(f"starting with step {self.step}.", first)
        self.assertEqual([{"role": "user", "content": "what is this "
                                                      "document"}],
                         client.requests[1]["input"])
        self.assertEqual([{"role": "user", "content": "and its year?"}],
                         client.requests[2]["input"])

    def test_one_request_goes_before_the_person_types(self):
        client, _ = self.chat(self.year_command(), [])
        self.assertEqual(1, len(client.requests))
        self.assertIn(f"- {Q}: document year mismatch. {REASON}",
                      client.requests[0]["input"][0]["content"])


if __name__ == "__main__":
    unittest.main()
