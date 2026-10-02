"""The [s] conversation follow-ups of 2026-10-02 and the short text table.

Added (2026-10-02, items 5 to 9 of the agent follow-ups brief). The owner's
words:
- Item 5: "in the spawn agent, can you change the color of the 'Ask the
  agent a question ...' into someting else because i mix that up with the
  response".
- Item 6: "how do i escape when a run is onoing? lets say i have a question
  then i sent it to the agent, and i dont like it to check it".
- Item 7: "it should just do what i told it to do".
- Item 8: "I thought i have already fixed this with the previous chats where
  the responses are more formatted see readiness and prep chats".
- Item 9: "For wave it should tabulate it not do this".

The golden files golden/talk-screen-plain.txt, golden/talk-screen-styled.txt,
golden/text-table-plain.txt and golden/text-table-styled.txt are new. No
other golden file changed. Write them again with
``python test_card_talk_followups.py --write-golden`` only after a reviewed
change of the screen.

The GEO tests use the section fixture of test_section_run.py. A scripted
runner answers each turn, so no model call and no network call happen. The
stop tests send a real SIGINT to this process while the fake runner blocks.
Every message, reply and value is invented. Each rule is tested in both
directions.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import signal
import sys
import threading
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport  # noqa: E402
import readiness_chat  # noqa: E402
import section_session  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import theme  # noqa: E402
import geo_fixtures as geo  # noqa: E402
from test_schema_catalog import age_exact, base  # noqa: E402
import test_variable_card as card_tests  # noqa: E402
from test_variable_executor import copy_proposal  # noqa: E402

GOLDEN = HERE / "golden"
ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
TALK = "card_conversation_task"
RULES = "This session is a conversation with the person"
ASK = card_conversation.TALK_QUESTION
CUT = card_conversation.CUT_LINE
# A message with this word blocks in the fake runner until a Ctrl-C.
BLOCK = "WAIT"
# The answer that stands for a Ctrl-C at the question.
CTRL_C = object()
QUESTION = "Which column gives the region?"
SET = "Set subnatid1 to the region labels of the dataset."
LOOKUP = "Check the questionnaire for the region question."
# An invented reply with the markdown of the owner's photo: bold, code and
# bullets.
MARKDOWN = ("**Region** gives the region. It has `3` codes:\n"
            "- 1 Alpha\n- 2 Beta\n- 3 Gamma\n\n"
            "The labels come from the value labels of the column.")


def theme_env() -> dict[str, str]:
    """The environment of a styled golden screen, as test_lstatus_snapshot
    sets it."""
    held = {key: value for key, value in os.environ.items()
            if key not in ("GLD_PLAIN", "GLD_THEME",
                           "GLD_SKIPPED_QUESTIONNAIRES")}
    held["GLD_GLYPHS"] = "unicode"
    return held


def screen_for(form: str, *answers):
    """A styled or plain screen on a captured stream. The screen decides
    its style and glyphs in the environment of theme_env."""
    stream = fx.Capture(tty=form == "styled")
    with mock.patch.dict(os.environ, theme_env(), clear=True):
        screen = plan_page.Screen(stream=stream,
                                  ask=fx.answering(stream, *answers),
                                  plain=form == "plain", clock=lambda: fx.CLOCK)
    return screen, stream


# ---------------------------------------------------------------------------
# the fake conversation of the golden screen
# ---------------------------------------------------------------------------


class FakeSession:
    """The stand-in of a CardConversation for the screen of talk(): the
    first message gets the markdown reply, the second one is cut."""

    accepted = stalled = limit_reached = chain_lost = False

    def __init__(self):
        self.messages: list[str] = []

    def ask(self, message):
        self.messages.append(message)
        if len(self.messages) == 2:
            raise card_conversation.MessageCut()
        return MARKDOWN


def talk_screen(form: str) -> str:
    """The screen of one conversation: the help line, a question with its
    reply, a cut message, and the empty line that ends it."""
    screen, stream = screen_for(form, QUESTION, "Read the codebook too.", "")
    session = FakeSession()
    with mock.patch.dict(os.environ, theme_env(), clear=True), \
            mock.patch.object(card_conversation, "_start",
                              lambda *_args, **_kwargs: session):
        ended = card_conversation.talk(
            "invented-survey", None, variable="subnatid1",
            card_attempt="invented-attempt", section="GEO", find={},
            column_loader=None, runner_factory=None, screen=screen,
            status=None, clock=lambda: 100.0)
    assert ended is False
    return stream.getvalue()


def text_table_screen(form: str) -> str:
    """The NUMBERS block of an invented wave result: two quarters and one
    blank."""
    screen, stream = screen_for(form)
    values = ["2023Q4"] * 5 + ["2024Q1"] * 3 + [""]
    result = {"summary": executor.result_summary("wave", values),
              "diagnostics": {"out_of_scope_rows": 0, "scope_unknown_rows": 0,
                              "unmapped_rows": 0, "answered_anyway_rows": 0}}
    review._block(screen, "NUMBERS", review._variable_number_lines(
        screen, base("wave"), result))
    return stream.getvalue()


def golden_texts() -> dict[str, str]:
    texts = {}
    for form in ("plain", "styled"):
        texts[f"talk-screen-{form}.txt"] = talk_screen(form)
        texts[f"text-table-{form}.txt"] = text_table_screen(form)
    return texts


class TheGoldenScreensTests(unittest.TestCase):
    def test_the_screens_match_their_golden_files(self):
        for name, text in golden_texts().items():
            with self.subTest(name=name):
                self.assertEqual((GOLDEN / name).read_text(encoding="utf-8"),
                                 text, f"{name} differs from its golden file")


# ---------------------------------------------------------------------------
# item 5 and item 8: the question, the label and the reply
# ---------------------------------------------------------------------------


class TheQuestionAndReplyScreenTests(unittest.TestCase):
    def test_the_question_is_cyan_and_other_prompts_stay_bold(self):
        text = talk_screen("styled")
        self.assertIn(theme.paint("c", ASK), text)
        self.assertNotIn(theme.paint("b", ASK), text)
        # No card element is cyan: the block labels are magenta.
        self.assertEqual("c", card_conversation.QUESTION_COLOR)
        self.assertNotIn(theme.COLORS["c"], text_table_screen("styled"))
        # The other direction: another prompt of the screen stays bold.
        screen, stream = screen_for("styled", "k")
        with mock.patch.dict(os.environ, theme_env(), clear=True):
            screen.ask("subnatid1 > ")
        self.assertIn(theme.paint("b", "subnatid1 > "), stream.getvalue())
        # The plain screen has no color.
        self.assertNotIn("\x1b[", talk_screen("plain"))

    def test_the_plain_reply_has_the_label_and_the_bar_and_no_markers(self):
        lines = talk_screen("plain").splitlines()
        start = lines.index(fx.CLOCK + "   agent")
        self.assertEqual([
            fx.CLOCK + "   agent",
            fx.CLOCK + "   │ Region gives the region. It has 3 codes:",
            fx.CLOCK + "   │ - 1 Alpha",
            fx.CLOCK + "   │ - 2 Beta",
            fx.CLOCK + "   │ - 3 Gamma",
            fx.CLOCK + "   │",
            fx.CLOCK + "   │ The labels come from the value labels of the column.",
        ], lines[start:start + 7])
        text = "\n".join(lines)
        self.assertNotIn("**", text)
        self.assertNotIn("`", text)

    def test_reply_lines_remove_the_markers_and_keep_the_bullets(self):
        self.assertEqual(["Region has 3 codes.", "- 1 Alpha"],
                         card_conversation.reply_lines(
                             "**Region** has `3` codes.\n- 1 Alpha"))
        # A folded bullet line continues two spaces in.
        lines = card_conversation.reply_lines("- " + "word " * 40)
        self.assertTrue(lines[0].startswith("- "))
        self.assertTrue(all(line.startswith("  ") for line in lines[1:]))
        # The other direction: a text with no marker keeps every character,
        # and one star is not a marker.
        self.assertEqual(["2 * 3 = 6, and a_b stays."],
                         card_conversation.reply_lines("2 * 3 = 6, and a_b stays."))

    def test_the_styled_reply_is_the_markdown_panel_of_chat_reply(self):
        text = talk_screen("styled")
        lines = text.splitlines()
        label = next(index for index, line in enumerate(lines)
                     if ESCAPE.sub("", line) == "    agent")
        self.assertIn(theme.paint("dim", "agent"), lines[label])
        panel = [ESCAPE.sub("", line) for line in lines[label + 1:label + 10]]
        self.assertTrue(panel[0].startswith("    ╭"), panel[0])
        self.assertTrue(panel[-1].startswith("    ╰"), panel[-1])
        body = "\n".join(panel)
        # The markdown is rendered: no markers, the bold is a style, and the
        # bullets are rich bullets.
        self.assertNotIn("**", body)
        self.assertNotIn("`", body)
        self.assertIn("Region gives the region", body)
        self.assertIn("• 1 Alpha", body)
        self.assertIn("\x1b[1m", "\n".join(lines[label + 1:label + 10]))
        # The renderer is ui.reply_panel, the one of the readiness and prep
        # chats.
        with mock.patch("ui.reply_panel", side_effect=AssertionError("used")):
            with self.assertRaisesRegex(AssertionError, "used"):
                card_conversation.panel_lines(MARKDOWN, 60)

    def test_the_styled_reply_keeps_40_lines(self):
        many = "\n\n".join(f"Invented line {number}." for number in range(1, 46))
        screen, stream = screen_for("styled")
        with mock.patch.dict(os.environ, theme_env(), clear=True):
            card_conversation._show_reply(screen, many)
        lines = [ESCAPE.sub("", line) for line in stream.getvalue().splitlines()]
        # The label, the top border, 40 lines, the bottom border, the count.
        self.assertEqual(44, len(lines))
        self.assertTrue(lines[1].startswith("    ╭"))
        self.assertTrue(lines[42].startswith("    ╰"))
        hidden = len(card_conversation.panel_lines(
            many, review.LINE_LIMIT - 4)) - 2 - card_conversation.REPLY_LINES
        self.assertEqual(f"    ({hidden} more lines not shown)", lines[43])
        # The other direction: a short reply shows every line and no count.
        screen, stream = screen_for("styled")
        with mock.patch.dict(os.environ, theme_env(), clear=True):
            card_conversation._show_reply(screen, "One line.")
        self.assertNotIn("more lines not shown", stream.getvalue())

    def test_a_finished_session_shows_no_label(self):
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append)
        card_conversation._show_reply(screen, card_conversation.FINISHED)
        self.assertEqual([], lines)
        card_conversation._show_reply(screen, "Done.")
        self.assertEqual(["  agent", "  │ Done."], lines)


# ---------------------------------------------------------------------------
# the scripted GEO conversation: tools, chain and cut
# ---------------------------------------------------------------------------


class CutRunner(run_tests.ScriptedRunner):
    """The conversation runner of the GEO script, with a chain.

    It records the tools that each turn offers and the person messages of
    the chain at each turn. A turn whose message holds BLOCK makes the calls
    of ``script.cut_calls`` in one request, counts one more request (the
    one that a Ctrl-C cuts before its reply, so the observer never gets
    it), sends SIGINT to this process and blocks until the interrupt."""

    def __init__(self, script, dispatch, observer, tools):
        super().__init__(script, dispatch, observer)
        self.tools = tools
        self.chain: list[str] = []
        self.record["offered"] = []
        self.record["chains"] = []

    def chain_mark(self):
        return list(self.chain)

    def rewind(self, mark):
        self.chain[:] = mark
        return True

    def run_turn(self, text, *, retry_text=None):
        opening = json.loads(text)
        message = opening.get("person_message") or opening.get("text")
        self.chain.append(message)
        self.record["chains"].append(list(self.chain))
        self.record["offered"].append(sorted(tool["name"] for tool in self.tools))
        if BLOCK not in message:
            return super().run_turn(text, retry_text=retry_text)
        self.record["openings"].append(opening)
        if self.record["opening"] is None:
            self.record["opening"] = opening
            self.record["kind"] = opening["message_type"]
        calls = self.script.cut_calls(opening)
        if calls:
            self.record["requests"] += 1
            for name, arguments in calls:
                self.record["replies"].append(
                    json.loads(str(self.dispatch(name, arguments))))
            self.observer({"request_no": self.record["requests"],
                           "status": "completed", "input_tokens": 1000,
                           "output_tokens": 200,
                           "tool_calls": [name for name, _ in calls],
                           "outcomes": ["dispatched"] * len(calls),
                           "empty_reply": False, "elapsed_seconds": 0.1})
        self.record["requests"] += 1
        self.script.cuts += 1
        timer = threading.Timer(0.05, os.kill, (os.getpid(), signal.SIGINT))
        timer.start()
        threading.Event().wait(30)
        raise AssertionError("no Ctrl-C reached the blocked turn")


class CutScript(run_tests.Script):
    """The GEO script whose conversation runs on a CutRunner."""

    def __init__(self):
        super().__init__()
        self.cuts = 0
        self.cut_calls = lambda opening: []
        self.runners: list[CutRunner] = []

    def factory(self, provider, system, tools, dispatch, *, observer=None):
        if RULES not in system:
            return super().factory(provider, system, tools, dispatch,
                                   observer=observer)
        runner = CutRunner(self, dispatch, observer, tools)
        self.runners.append(runner)
        return runner


def submit_on_set(opening, first):
    """The talk turns of the cut tests: SET submits the proposal of the
    card, another message gets a reply in text."""
    message = opening.get("person_message") or opening.get("text")
    if message != SET:
        return []
    return [("submit_variable_proposal",
             {"variable": "subnatid1", "proposal": geo.subnatid1_recode()})]


def invalid_submission(opening):
    """One submission that the gate refuses (a repair is required)."""
    proposal = geo.subnatid1_recode()
    proposal["construction"]["strategy"] = "invented_strategy"
    return [("submit_variable_proposal",
             {"variable": "subnatid1", "proposal": proposal})]


class GeoTalkCase(unittest.TestCase):
    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.work = self.case.work
        held = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, signal.default_int_handler)
        self.addCleanup(signal.signal, signal.SIGINT, held)
        self.case.answers = self.answers

    def answers(self, *answers):
        """The answers of test_section_run, where CTRL_C raises
        KeyboardInterrupt at its question."""
        lines: list[str] = []
        held = list(answers)

        def ask(prompt):
            answer = held.pop(0) if held else None
            if answer is CTRL_C:
                lines.append(prompt)
                raise KeyboardInterrupt
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        return ask, lines

    def run_geo(self, script, *answers):
        code, lines = self.case.front_door(script, *answers)
        return code, lines, "\n".join(lines)

    def talks(self, script):
        return [item for item in script.sessions if item.get("kind") == TALK]

    def attempts(self, variable):
        return sorted((self.work / "variables" / variable / "attempts").iterdir())

    def log_rows(self):
        rows = []
        for path in sorted((self.work / "request-log").glob("*.jsonl")):
            rows += [json.loads(line) for line in path.read_text().splitlines()]
        return [row for row in rows if row["agent"] == "card-conversation"]


DOCUMENTS = sorted(card_conversation.DOCUMENT_TOOLS - {"read_questionnaire_file"})


class TheDirectInstructionTests(GeoTalkCase):
    """Item 7: a direct instruction is not searched."""

    def test_the_look_up_words_in_both_directions(self):
        for message in ("Check the questionnaire for wave.", "look it up",
                        "SEARCH for the region question", "Find the page.",
                        "what does the codebook say?", "read the Document",
                        "lookup page 3"):
            with self.subTest(message=message):
                self.assertTrue(card_conversation.asks_lookup(message))
        for message in ("Set wave to quarter.", "Use 2 for the second visit.",
                        "Make subnatid1 missing for code 9.",
                        "Which column gives the region?", "Copy Region.",
                        "", None):
            with self.subTest(message=message):
                self.assertFalse(card_conversation.asks_lookup(message))
        # The help line of the screen names the words.
        for word in card_conversation.LOOKUP_WORDS:
            self.assertIn(word, card_conversation.TALK_HELP)

    def test_set_gives_a_proposal_in_one_request_with_no_document_tool(self):
        script = CutScript()
        code, lines, text = self.run_geo(script, "yes", "s", SET, "a", "a")
        self.assertEqual(0, code, text)
        talk = self.talks(script)[0]
        self.assertEqual(1, talk["requests"])
        self.assertEqual(1, len(talk["offered"]))
        for name in DOCUMENTS:
            self.assertNotIn(name, talk["offered"][0])
        self.assertIn("submit_variable_proposal", talk["offered"][0])
        self.assertIn("Revised subnatid1 proposal received", text)
        self.assertIn(card_conversation.TALK_HELP, lines)
        # The NOTES of the new card names the message; the first card has
        # no such line.
        first, revised = self.attempts("subnatid1")
        self.assertEqual(1, text.count(review.SET_BY_YOU))
        self.assertIn(review.SET_BY_YOU + SET, text)
        self.assertLess(text.index("Revised subnatid1 proposal received"),
                        text.index(review.SET_BY_YOU))
        task = json.loads((revised / "task.json").read_text())
        self.assertEqual(SET, task["human_review_feedback"])

    def test_a_question_gets_an_answer_with_no_document_tool(self):
        script = CutScript()
        script.talk_with = lambda opening, first: []
        script.talk_reply = "The column Region gives the region."
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        talk = self.talks(script)[0]
        self.assertEqual(1, talk["requests"])
        for name in DOCUMENTS:
            self.assertNotIn(name, talk["offered"][0])
        self.assertIn("  │ The column Region gives the region.", lines)
        self.assertNotIn(review.SET_BY_YOU, text)

    def test_check_the_questionnaire_offers_the_tools(self):
        script = CutScript()
        script.talk_with = lambda opening, first: []
        code, lines, text = self.run_geo(script, "yes", "s", LOOKUP, QUESTION,
                                         "", "a", "a")
        self.assertEqual(0, code, text)
        offered = self.talks(script)[0]["offered"]
        self.assertEqual(2, len(offered))
        for name in DOCUMENTS:
            self.assertIn(name, offered[0])
            # The next message asks for no look-up: the tools go again.
            self.assertNotIn(name, offered[1])

    def test_a_document_call_with_no_look_up_is_refused(self):
        script = CutScript()
        script.talk_with = lambda opening, first: [
            ("search_questionnaire", {"query": "region"})]
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, LOOKUP,
                                         "", "a", "a")
        self.assertEqual(0, code, text)
        replies = self.talks(script)[0]["replies"]
        self.assertEqual({"status": "refused",
                          "reason": card_conversation.NOT_ASKED}, replies[0])
        # The other direction: the same call after a look-up message runs.
        self.assertNotEqual("refused", replies[1].get("status"))

    def test_the_message_counts_as_questionnaire_evidence(self):
        # B3 F4: a proposed result needs a question when the task requires
        # questionnaire evidence. The person's message counts as that
        # evidence; with no person, the rule refuses the proposal.
        def session(variable, columns, proposal, person):
            draft = proposal_transport.ProposalDraftSession(
                expected_variable=variable,
                proposal_schema=proposal_transport.load_output_schema(variable),
                available_columns=columns,
                expected_input_revision=proposal["input_revision"],
                expected_shared_payload_sha256=proposal["shared_payload_sha256"],
                expected_survey_id=proposal["survey_id"],
                expected_row_unit="person",
                questionnaire_documents={"synthetic-form": 1},
                require_questionnaire_evidence=True)
            draft.person_basis = person
            return draft

        proposal = age_exact()
        self.assertEqual([], proposal["questions"])
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            session("age", ["raw_value"], proposal, False).submit(
                {"variable": "age", "proposal": proposal})
        self.assertIn("/questions", caught.exception.locations)
        accepted, validation = session("age", ["raw_value"], proposal, True).submit(
            {"variable": "age", "proposal": proposal})
        self.assertTrue(validation["schema_valid"])
        self.assertEqual([], accepted["questions"])
        # The binding rule of a cited question does not change.
        routing = json.loads((HERE / "schema_fixtures" / "lstatus-routing.json")
                             .read_text(encoding="utf-8"))
        for binding in routing["bindings"]:
            binding.update(status="missing", source_ids=[], code_map=[])
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            session("lstatus", ["q1", "q2"], routing, True).submit(
                {"variable": "lstatus", "proposal": routing})
        self.assertIn("/bindings", caught.exception.locations)
        # The conversation slots take the message as the basis; a new draft
        # (a fill) does not.
        script = CutScript()
        seen = {}
        real = card_conversation.CardConversation.__init__

        def spy(conversation, *args, **kwargs):
            real(conversation, *args, **kwargs)
            seen["basis"] = [slot.draft.person_basis
                             for slot in conversation.slots.values()]

        with mock.patch.object(card_conversation.CardConversation, "__init__",
                               spy):
            self.run_geo(script, "yes", "s", SET, "a", "a")
        self.assertEqual([True], seen["basis"])
        self.assertFalse(session("age", ["raw_value"], proposal, False).person_basis)
        fresh = proposal_transport.ProposalDraftSession(
            expected_variable="age",
            proposal_schema=proposal_transport.load_output_schema("age"),
            available_columns=["raw_value"],
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"])
        self.assertFalse(fresh.person_basis)

    def test_the_prompt_never_searches_on_its_own(self):
        text = " ".join(card_conversation.TALK_PROMPT.read_text(
            encoding="utf-8").split())
        self.assertIn("Never search or read a document on your own.", text)
        self.assertIn("in your first request, with no search and no read", text)
        self.assertIn("say so in one line and stop", text)
        self.assertNotIn("When the change needs evidence that you cannot find",
                         text)


class TheStopOneMessageTests(GeoTalkCase):
    """Item 6: a Ctrl-C while the agent works stops one message."""

    def test_a_ctrl_c_cancels_one_message_and_the_talk_goes_on(self):
        script = CutScript()
        script.talk_with = lambda opening, first: []
        script.talk_reply = "The column Region gives the region."
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} on this one.", QUESTION, "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(1, script.cuts)
        self.assertIn("flag  " + CUT, lines)
        # The question comes again after the cut line, and the next message
        # gets its reply.
        after = lines[lines.index("flag  " + CUT) + 1]
        self.assertEqual(ASK + QUESTION, after)
        self.assertIn("  │ The column Region gives the region.", lines)
        # The card stays: one attempt, approved, and the run goes on.
        self.assertEqual(1, len(self.attempts("subnatid1")))
        self.assertIn("subnatid1 approved", text)
        self.assertIn("urban approved", text)
        self.assertNotIn("interrupted", text)
        # The cut turn is not in the chain: the next message is the opening
        # again, with the new message only.
        talk = self.talks(script)[0]
        self.assertEqual([[f"{BLOCK} on this one."], [QUESTION]], talk["chains"])
        self.assertEqual(TALK, talk["openings"][-1]["message_type"])
        self.assertEqual(QUESTION, talk["openings"][-1]["person_message"])
        # The cut request has a value-free log row, and the next message
        # passed the request audit.
        rows = self.log_rows()
        self.assertEqual(["interrupted", "completed"],
                         [row["status"] for row in rows])

    def test_the_submission_of_a_cut_message_comes_back(self):
        script = CutScript()
        script.talk_with = submit_on_set
        script.cut_calls = invalid_submission
        code, lines, text = self.run_geo(
            script, "yes", "s", QUESTION, f"{BLOCK} and submit.", SET, "a", "a")
        self.assertEqual(0, code, text)
        talk = self.talks(script)[0]
        # The cut message used the one submission (a repair was required).
        self.assertEqual("repair_required", talk["replies"][0]["status"])
        # The submission came back: the next message submitted again, and
        # the runtime accepted it.
        self.assertEqual("accepted", talk["replies"][-1]["status"])
        self.assertIn("Revised subnatid1 proposal received", text)
        self.assertEqual([[QUESTION], [QUESTION, f"{BLOCK} and submit."],
                          [QUESTION, SET]], talk["chains"])

    def test_without_the_restore_the_submission_stays_used(self):
        # The other direction of the test above: with no restore of the
        # slot, the next submission is refused. This proves that the test
        # above sees the restore.
        script = CutScript()
        script.talk_with = submit_on_set
        script.cut_calls = invalid_submission
        with mock.patch.object(card_conversation.CardConversation, "_restore",
                               lambda self, saved: None):
            code, lines, text = self.run_geo(
                script, "yes", "s", QUESTION, f"{BLOCK} and submit.", SET, "",
                "a", "a")
        self.assertEqual(0, code, text)
        talk = self.talks(script)[0]
        self.assertEqual("refused", talk["replies"][-1]["status"])
        self.assertNotIn("Revised subnatid1 proposal received", text)

    def test_a_second_ctrl_c_within_2_seconds_stops_the_run(self):
        script = CutScript()
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} one.", f"{BLOCK} two.", "a", "a")
        self.assertEqual(130, code, text)
        self.assertEqual(2, script.cuts)
        self.assertEqual(1, text.count(CUT))
        self.assertIn("The GEO run was interrupted. Its completed work was kept.",
                      text)
        self.assertEqual(1, len(self.attempts("subnatid1")))

    def test_a_second_ctrl_c_after_2_seconds_cancels_one_more_message(self):
        script = CutScript()
        script.talk_with = lambda opening, first: []
        times = iter([100.0, 102.5])
        with mock.patch.object(card_conversation, "CLOCK", lambda: next(times)):
            code, lines, text = self.run_geo(
                script, "yes", "s", f"{BLOCK} one.", f"{BLOCK} two.", "",
                "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(2, script.cuts)
        self.assertEqual(2, text.count(CUT))
        self.assertNotIn("interrupted", text)
        self.assertIn("subnatid1 approved", text)

    def test_a_ctrl_c_at_the_question_stops_the_run(self):
        script = CutScript()
        times = iter([100.0])
        with mock.patch.object(card_conversation, "CLOCK", lambda: next(times)):
            code, lines, text = self.run_geo(
                script, "yes", "s", f"{BLOCK} one.", CTRL_C)
        self.assertEqual(130, code, text)
        self.assertEqual(1, text.count(CUT))
        self.assertIn("The GEO run was interrupted. Its completed work was kept.",
                      text)


class TheChatRunnerChainTests(unittest.TestCase):
    """The chain of the real ChatRunner (Responses transport): after a
    rewind, the next request does not name the response of the cut turn."""

    def test_rewind_drops_the_cut_turn(self):
        sent: list[dict] = []

        class Response:
            def __init__(self, number):
                self.id = f"resp-{number}"
                self.output = []
                self.output_text = "An invented reply."
                self.status = "completed"
                self.usage = None
                self.incomplete_details = None

        class Responses:
            def create(self, **kwargs):
                sent.append(kwargs)
                return Response(len(sent))

        class Client:
            responses = Responses()

        with mock.patch.object(readiness_chat.wb_auth, "company_client",
                               return_value=Client()), \
                mock.patch.object(readiness_chat.wb_auth, "company_model",
                                  return_value="invented-model"), \
                mock.patch.object(readiness_chat.gld_settings, "get",
                                  side_effect=lambda key, default=None: default):
            runner = readiness_chat.build_runner(
                "company", "invented rules", [], lambda *_args: "")
        runner.run_turn("first")
        mark = runner.chain_mark()
        runner.run_turn("cut")
        self.assertEqual("resp-1", sent[1].get("previous_response_id"))
        self.assertTrue(runner.rewind(mark))
        runner.run_turn("next")
        # The next request chains from the turn before the cut one.
        self.assertEqual("resp-1", sent[2].get("previous_response_id"))
        # The other direction: with no rewind, it chains from the cut turn.
        runner.run_turn("after")
        self.assertEqual("resp-3", sent[3].get("previous_response_id"))
        # A custom runner cannot rewind.
        self.assertIsNone(card_conversation._chain_mark(object()))
        self.assertFalse(card_conversation._chain_rewind(object(), mark))


# ---------------------------------------------------------------------------
# item 9: the short text table
# ---------------------------------------------------------------------------


def number_lines(variable, values):
    summary = executor.result_summary(variable, values)
    result = {"summary": summary,
              "diagnostics": {"out_of_scope_rows": 0, "scope_unknown_rows": 0,
                              "unmapped_rows": 0, "answered_anyway_rows": 0}}
    screen = plan_page.Screen(say=lambda _line: None)
    return [ESCAPE.sub("", line) for line in review._variable_number_lines(
        screen, base(variable), result)]


class TheShortTextTableTests(unittest.TestCase):
    def test_wave_with_two_values_tabulates(self):
        lines = number_lines("wave", ["2023Q4"] * 5 + ["2024Q1"] * 3 + [""])
        self.assertEqual("universe: everyone, 9 people asked", lines[0])
        self.assertRegex(lines[1], r"^2023Q4 +5   55\.6%$")
        self.assertRegex(lines[2], r"^2024Q1 +3   33\.3%$")
        self.assertRegex(lines[3], r"^Blank +1   11\.1%$")
        self.assertFalse(any(line.startswith(("distinct values", "with a value"))
                             for line in lines))

    def test_a_longer_list_or_a_longer_value_keeps_the_counts(self):
        thirteen = [f"W{number:02d}" for number in range(13)]
        twelve = thirteen[:12]
        long = "x" * (executor.TEXT_TABLE_CHARS + 1)
        exact = "y" * executor.TEXT_TABLE_CHARS
        for values, table in ((thirteen, False), ([long, "Q1"], False),
                              (twelve, True), ([exact, "Q1"], True)):
            with self.subTest(values=values[:2], table=table):
                lines = number_lines("wave", values)
                self.assertEqual(not table, lines[1].startswith("distinct values"))
                self.assertEqual(not table, any(long in line for line in lines)
                                 or not table)
                summary = executor.result_summary("wave", values)
                self.assertEqual(table, "values" in summary)
        # The 31-character value never shows.
        self.assertFalse(any(long in line
                             for line in number_lines("wave", [long, "Q1"])))
        # A number in the counts form is not text: no table.
        self.assertNotIn("values", executor.result_summary("relationcs", [1, 2]))

    def test_the_card_shows_the_values_and_the_model_gets_none(self):
        # The card of a copy with 4 short texts tabulates them; the facts of
        # the [s] conversation and the summary of the automatic revision
        # keep the counts only, as before.
        case = card_tests.VariableCardTests(
            methodName="test_the_numbers_follow_the_summary_form")
        case.setUp()
        self.addCleanup(case.doCleanups)
        root = card_tests.VariableCardTests.attempt(case, copy_proposal())
        saved = json.loads((root / review.RESULT_RECORD).read_text())
        self.assertIn("values", saved["summary"])
        card = "\n".join(card_tests.VariableCardTests.card(case, root))
        self.assertRegex(card, r"\n +99\s+1\s+20.0%")
        facts = review.conversation_facts(root)["result_summary"]
        self.assertEqual({"form": "counts", "total_rows": 5,
                          "distinct_values": 4, "missing_rows": 1}, facts)
        self.assertEqual(facts, review.model_summary(saved["summary"]))
        # The other direction: another form keeps every key.
        numbers = executor.result_summary("int_month", [1.0, 2.0])
        self.assertEqual(numbers, review.model_summary(numbers))

    def test_the_saved_summary_is_checked(self):
        good = executor.result_summary("wave", ["Q1", "Q1", "Q2", ""])
        review._check_variable_summary(good, "wave", base("wave"))
        old = {key: value for key, value in good.items() if key != "values"}
        review._check_variable_summary(old, "wave", base("wave"))
        broken = [
            {**good, "values": good["values"][:1]},
            {**good, "values": [{"value": "Q1", "rows": 3},
                                {"value": "Q2", "rows": 1}]},
            {**good, "values": [{"value": "x" * 31, "rows": 2},
                                {"value": "Q2", "rows": 1}]},
            {**good, "values": [{"value": 1, "rows": 2},
                                {"value": "Q2", "rows": 1}]},
            {**good, "values": [{"value": "Q1", "rows": 2, "percent": 1.0},
                                {"value": "Q2", "rows": 1}]},
            {**good, "values": [{"value": "Q1", "rows": 2},
                                {"value": "Q1", "rows": 1}]},
            {**good, "values": "Q1"},
        ]
        for summary in broken:
            with self.subTest(summary=summary["values"]):
                with self.assertRaises(review.ProposalReviewError):
                    review._check_variable_summary(summary, "wave", base("wave"))


if __name__ == "__main__":
    if sys.argv[1:] == ["--write-golden"]:
        for name, text in golden_texts().items():
            (GOLDEN / name).write_text(text, encoding="utf-8")
        print("wrote", ", ".join(sorted(golden_texts())))
    else:
        unittest.main()
