"""Tests for the plan stage of the chat: the planning agent.

The owner ruled on 2026-09-26 that the agent of the harmonization plan
page is the prep agent with its own role. In his words: "It has the
same tools and all". The chat opens it with --stage plan. These tests prove four
things. The plan stage mounts exactly the tools and the schemas of the
prep stage, and each of them reaches the same dispatch. Its prompt is
the whole prep prompt, then PLAN_STAGE_NOTE. Its banner names the
planning agent. --ask sends its text as the first question, in every
stage. On 2026-09-28 the owner put the plan stage's tools in two tiers
(test_plan_tiers.py). So the first requests of a plan chat and of a
prep chat differ in the instructions, the tools and the first message.

No model and no network: a fake client or a fake runner answers. Every
survey and every question in here is invented.
"""
from __future__ import annotations

import copy
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
READINESS = HERE.parent
if str(READINESS) not in sys.path:
    sys.path.insert(0, str(READINESS))

import code_change  # noqa: E402
import readiness_chat as rc  # noqa: E402
import wb_auth  # noqa: E402


def bare_survey(root: Path) -> tuple[Path, Path]:
    """An invented survey folder with no data, and an empty prep
    folder."""
    survey = root / "GEO_2024_LFS"
    (survey / "GEO_2024_LFS_V01_M" / "Data" / "Stata").mkdir(parents=True)
    prep = root / "prep"
    prep.mkdir()
    return survey, prep


class FakeClient:
    """A Responses client that keeps a deep copy of the keyword
    arguments of each request and answers with one text."""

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


class _Chat(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.survey, self.prep = bare_survey(self.root)
        environment = mock.patch.dict(os.environ, {
            "WB_TEAM_NAME": "gld-test",
            "GLD_READINESS_CONFIG": str(self.root / "no-settings.json"),
            "GLD_USAGE_LEDGER": str(self.root / "ledger.json")})
        environment.start()
        self.addCleanup(environment.stop)

    def tools(self, stage: str):
        return rc.build_tools(None, None, survey_root=self.survey,
                              stage=stage, code_changes=True,
                              prep_dir=self.prep)

    def argv(self, *extra: str) -> list[str]:
        return ["readiness_chat.py", "--survey", str(self.survey),
                "--prep", str(self.prep), "--provider", "company", *extra]


# ---------------------------------------------------------------------------
# the tools
# ---------------------------------------------------------------------------


class ToolTests(_Chat):

    def test_the_plan_tools_and_schemas_equal_the_prep_ones(self):
        prep, _ = self.tools("prep")
        plan, _ = self.tools("plan")
        self.assertEqual(json.dumps(prep, sort_keys=True),
                         json.dumps(plan, sort_keys=True))
        names = [tool["name"] for tool in plan]
        # The prep tools and the code-change tools are there.
        for name in (*rc.ASSEMBLY_TOOLS, *code_change.TOOL_NAMES):
            self.assertIn(name, names)

    def test_the_readiness_tools_differ(self):
        """The check has teeth: the readiness stage has other tools."""
        prep, _ = self.tools("prep")
        readiness, _ = self.tools("readiness")
        self.assertNotEqual(json.dumps(prep, sort_keys=True),
                            json.dumps(readiness, sort_keys=True))

    def test_each_tool_reaches_the_same_answer_as_in_prep(self):
        """A read of each prep table and the list of code changes give
        the answer of prep, and never the pointer to prep."""
        _, prep = self.tools("prep")
        _, plan = self.tools("plan")
        for name in ("read_classification", "read_assembly_plan",
                     "read_duplicate_rules", "list_code_changes"):
            with self.subTest(name=name):
                answer = plan(name, {})
                self.assertEqual(prep(name, {}), answer)
                self.assertNotEqual(rc.PREP_STAGE_REPLY, answer)
                self.assertNotEqual(code_change.STAGE_REPLY, answer)


# ---------------------------------------------------------------------------
# the prompt
# ---------------------------------------------------------------------------


class PromptTests(unittest.TestCase):

    def test_the_plan_prompt_is_the_prep_prompt_then_the_note(self):
        # CHANGED (2026-10-15, reply style): the test compares the bodies
        # (prompt_body_for), and it checks that both prompts end with the
        # shared block of reply rules. Before, it compared system_text_for
        # directly, but the block is now the last rule of each prompt, so
        # the note comes before the block. Owner, 2026-10-15: "They should
        # share the same block I agree".
        for has_survey in (True, False):
            for code_changes in (True, False):
                with self.subTest(survey=has_survey, code=code_changes):
                    self.assertEqual(
                        rc.prompt_body_for("prep", has_survey, code_changes)
                        + rc.PLAN_STAGE_NOTE,
                        rc.prompt_body_for("plan", has_survey,
                                           code_changes))
                    for stage in ("prep", "plan"):
                        self.assertEqual(
                            rc.reply_rules.with_reply_rules(rc.prompt_body_for(
                                stage, has_survey, code_changes)),
                            rc.system_text_for(stage, has_survey,
                                               code_changes))
        self.assertNotIn(rc.PLAN_STAGE_NOTE,
                         rc.system_text_for("prep", True, True))
        self.assertNotIn(rc.PLAN_STAGE_NOTE,
                         rc.system_text_for("readiness", True, True))

    def test_the_note_gives_the_role_in_short_plain_sentences(self):
        note = " ".join(rc.PLAN_STAGE_NOTE.split())
        self.assertLessEqual(len(note.split()), 150)
        self.assertNotIn("\u2014", note)
        for sentence in re.split(r"(?<=\.) ", note):
            self.assertLessEqual(len(sentence.split()), 25, sentence)
        for words in ("harmonization planning stage", "plan page",
                      "type yes", "confirm the plan and the assembled "
                      "dataset", "answer their questions",
                      "change to the assembly", "prep tools",
                      "uses only that assembled dataset"):
            self.assertIn(words, note)


# ---------------------------------------------------------------------------
# the command line: --stage plan and --ask
# ---------------------------------------------------------------------------


class CommandTests(_Chat):

    def run_main(self, argv: list[str], typed: list[str]):
        """rc.main with a fake runner. ``typed`` are the answers at the
        prompt of the chat; after them the input ends."""
        seen: dict = {"turns": []}

        def fake_build_tools(*args, **kwargs):
            seen.update(kwargs)
            return [], lambda name, a: ""

        def fake_runner(provider, system_text, tools, dispatch):
            seen["system_text"] = system_text

            def run_turn(text):
                seen["turns"].append(text)
                return f"reply {len(seen['turns'])}"
            return SimpleNamespace(model="fake-model", run_turn=run_turn)

        answers = list(typed)

        def ask(prompt: str) -> str:
            if not answers:
                raise EOFError
            return answers.pop(0)

        banners: list[str] = []
        replies: list[str] = []
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(rc, "build_tools", fake_build_tools), \
                mock.patch.object(rc, "build_runner", fake_runner), \
                mock.patch.object(rc.ui, "ask", ask), \
                mock.patch.object(rc.ui, "banner", banners.append), \
                mock.patch.object(rc.ui, "chat_reply", replies.append), \
                redirect_stdout(io.StringIO()):
            rc.main()
        seen["banners"] = banners
        seen["replies"] = replies
        return seen

    def test_the_plan_stage_mounts_the_prep_tools_and_the_code_tools(self):
        seen = self.run_main(self.argv("--stage", "plan"), [])
        self.assertEqual("plan", seen["stage"])
        self.assertTrue(seen["code_changes"])
        self.assertEqual(rc.system_text_for("plan", True, True),
                         seen["system_text"])
        self.assertTrue(seen["banners"][0].startswith(
            "Harmonization planning agent (World Bank gateway, "
            "fake-model)."), seen["banners"])

    def test_the_prep_banner_stays(self):
        seen = self.run_main(self.argv("--stage", "prep"), [])
        self.assertTrue(seen["banners"][0].startswith(
            "Harmonization-prep agent ("), seen["banners"])

    def test_ask_is_the_first_turn_then_the_chat_goes_on(self):
        for stage in ("plan", "prep", "readiness"):
            with self.subTest(stage=stage):
                seen = self.run_main(
                    self.argv("--stage", stage, "--ask", "first question"),
                    ["second question", "exit"])
                self.assertEqual(["first question", "second question"],
                                 seen["turns"])
                self.assertEqual(["reply 1", "reply 2"], seen["replies"])

    def test_without_ask_the_first_turn_is_the_typed_one(self):
        seen = self.run_main(self.argv("--stage", "plan"),
                             ["typed question"])
        self.assertEqual(["typed question"], seen["turns"])


# ---------------------------------------------------------------------------
# the first request, with a fake client
# ---------------------------------------------------------------------------


class RequestTests(_Chat):

    def first_request(self, argv: list[str], typed: list[str]) -> dict:
        """The keyword arguments of the first request of one chat, with
        the real runner and a fake client."""
        client = FakeClient()
        answers = list(typed)

        def ask(prompt: str) -> str:
            if not answers:
                raise EOFError
            return answers.pop(0)

        with mock.patch.object(sys, "argv", argv), \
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
                mock.patch.object(rc.ui, "banner"), \
                mock.patch.object(rc.ui, "chat_reply"), \
                redirect_stdout(io.StringIO()):
            rc.main()
        self.assertEqual(1, len(client.requests))
        return client.requests[0]

    def test_plan_and_prep_differ_in_instructions_tools_and_first_input(self):
        plan = self.first_request(
            self.argv("--stage", "plan", "--ask",
                      "The person sees this plan page:\n...\n\n"
                      "The person typed:\nis the dataset right?"), [])
        prep = self.first_request(self.argv("--stage", "prep"),
                                  ["Which dataset is the master?"])
        self.assertEqual(sorted(prep), sorted(plan))
        # CHANGED (2026-09-28, tool tiers): the tools and the
        # instructions of the two requests now differ, by the owner's
        # ruling of 2026-09-28. The plan request sends the 7 tier-1
        # tools of prep, each byte for byte as prep sends it, then
        # describe_tool and call_tool. Its instructions are the prep
        # instructions, then PLAN_STAGE_NOTE, then the menu of the other
        # prep tools. Before, the tools were equal and the instructions
        # ended in PLAN_STAGE_NOTE. The test was
        # test_plan_and_prep_differ_only_in_instructions_and_first_input.
        for key in prep:
            if key not in ("instructions", "input", "tools"):
                self.assertEqual(prep[key], plan[key], key)
        tier_one = [tool for tool in prep["tools"]
                    if tool["name"] in rc.PLAN_TIER_ONE]
        self.assertEqual(len(rc.PLAN_TIER_ONE), len(tier_one))
        self.assertEqual(tier_one, plan["tools"][:-2])
        self.assertEqual(["describe_tool", "call_tool"],
                         [tool["name"] for tool in plan["tools"][-2:]])
        # CHANGED (2026-10-02, the ready-items build): 9 became 16. Tier 1
        # gains the three file verbs and the four assembly tools. The
        # owner: "Can the harmonization agent (the one in the beginning) be
        # given authority to change the questionnaire or the assembled data
        # when i ask it to do it?"
        self.assertEqual(16, len(plan["tools"]))
        menu = rc.plan_menu([tool for tool in prep["tools"]
                             if tool["name"] not in rc.PLAN_TIER_ONE])
        self.assertTrue(menu)
        # CHANGED (2026-10-15, reply style): the shared block of reply
        # rules is the end of both instructions, so the note and the menu
        # come before it. The test compared prep + note + menu with plan.
        block = rc.reply_rules.with_reply_rules("")[2:]
        self.assertTrue(prep["instructions"].endswith(block))
        self.assertTrue(plan["instructions"].endswith(block))
        self.assertEqual(
            rc.reply_rules.with_reply_rules(
                prep["instructions"][:-len(block)].rstrip("\n")
                + rc.PLAN_STAGE_NOTE + menu),
            plan["instructions"])
        self.assertEqual(1, len(prep["input"]))
        self.assertEqual(1, len(plan["input"]))
        self.assertEqual({"role": "user",
                          "content": "Which dataset is the master?"},
                         prep["input"][0])
        self.assertEqual("user", plan["input"][0]["role"])
        self.assertTrue(plan["input"][0]["content"].endswith(
            "The person typed:\nis the dataset right?"))


if __name__ == "__main__":
    unittest.main()
