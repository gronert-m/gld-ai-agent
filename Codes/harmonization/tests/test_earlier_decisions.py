"""The list of the cards that an earlier run decided, and their reopen.

Added (2026-10-20, the earlier decisions). Owner, 2026-10-20, issue 3 of
the issue list: "Yes, but i want the option to revisit it rather than it
being no card", the choice of design B ("one list at the end of the run of
the cards kept from earlier runs, with a number to reopen each one"), and
on the mockups: "Yes they look good". At the end of a section run, a tier 1
run and the whole run, one list names each variable whose card did not show
because an earlier run decided it: the decision (approved, skipped, or
stopped with Esc), the run mode and the date. A skipped "waits for" card
whose parent is approved now says so. A number reopens that card with its
normal keys, and its new decision replaces the old one. The list is free.

Every column, code, label and value in here is invented. One scripted
runner answers every session (run_fixtures.py), and the runs after the first
build no model runner, so no model call and no network call happen. Each
rule is tested in both directions.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from unittest import mock
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import card_log  # noqa: E402
import payload_builder  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
from test_approved_columns import JobRunCase, run_answers  # noqa: E402
import test_classification_run as tc  # noqa: E402
import test_tier_workflow  # noqa: E402

TODAY = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
QUESTION = section_run.EARLIER_QUESTION


class Answers:
    """The answers of one run. A card prompt "<variable> > " takes the next
    answer of that variable ([k] when none is left). The question of the
    list takes the next answer of ``listed``: a variable name gives its
    number in the list that the screen shows, a text after "=" is typed as
    it is, and "" goes on. With no answer left, the input ends. The
    question of a card conversation takes the next answer of ``talk`` (""
    ends the talk when none is left)."""

    def __init__(self, cards=None, listed=(), talk=()):
        self.cards = {name: list(items) for name, items in (cards or {}).items()}
        self.listed = list(listed)
        self.talk = list(talk)
        self.lines: list[str] = []
        self.prompts: list[str] = []

    def number(self, name: str) -> str:
        start = max(index for index, line in enumerate(self.lines)
                    if line.endswith("kept from earlier runs:")
                    or line.endswith("kept from an earlier run:"))
        for line in self.lines[start:]:
            found = re.match(r"\s*(\d+) (\S+)\s", line)
            if found and found[2] == name:
                return found[1]
        raise AssertionError(f"{name} is not in the list")

    def ask(self, prompt):
        self.prompts.append(prompt)
        if prompt == QUESTION:
            answer = self.listed.pop(0) if self.listed else None
            if answer and answer.startswith("="):
                answer = answer[1:]
            elif answer:
                answer = self.number(answer)
        elif prompt == card_conversation.TALK_QUESTION:
            answer = self.talk.pop(0) if self.talk else ""
        else:
            name = prompt.split(" ")[0]
            queue = self.cards.get(name)
            answer = queue.pop(0) if queue else "k"
        if len(self.prompts) > 300:
            raise AssertionError("The run asked too many questions.")
        self.lines.append(prompt + (answer or ""))
        return answer

    def text(self) -> str:
        return "\n".join(self.lines)

    def entry(self, name: str) -> str:
        """The last line of the list that names the variable."""
        lines = [line for line in self.lines
                 if re.match(rf"\s*\d+ {re.escape(name)}\s", line)]
        if not lines:
            raise AssertionError(f"{name} is not in the list:\n{self.text()}")
        return " ".join(lines[-1].split())


class TheSectionRunTests(rf.RunCase):
    """The labor-status agent on the invented survey of the whole run."""

    def run_ls(self, answers: Answers, *, script=None):
        code = section_run.run(
            self.survey, section="LS", say=answers.lines.append, ask=answers.ask,
            runner_factory=(script or rf.RunScript()).factory if script is not False
            else rf.refuse, with_prerequisites=True)
        return code

    def current(self, variable: str) -> Path:
        pointer = json.loads((self.work / "variables" / variable
                              / "current.json").read_text())
        return self.work / pointer["attempt_ref"]

    def test_the_list_names_each_earlier_decision_and_a_reopen_decides_again(self):
        # Run 1 decides every card, so it shows no list.
        first = Answers({"age": ["a"], "minlaborage": ["a"], "lstatus": ["a"],
                         "icls_v": ["k"]})
        self.assertEqual(0, self.run_ls(first), first.text())
        self.assertNotIn(QUESTION, first.prompts)
        self.assertNotIn("kept from earlier", first.text())
        skipped = self.current("icls_v")
        self.assertTrue((skipped / proposal_review.SKIP_RECORD).is_file())
        # Run 2 shows no card and builds no model runner. The list names the
        # three cards of LS, with the decision, the run mode and the date.
        second = Answers({"icls_v": ["a"]}, listed=["icls_v", ""])
        code = self.run_ls(second, script=False)
        text = second.text()
        self.assertEqual(0, code, text)
        self.assertIn("3 cards were kept from earlier runs:", text)
        self.assertEqual(f"1 minlaborage approved, LS run, {TODAY}",
                         second.entry("minlaborage"))
        self.assertEqual(f"2 lstatus approved, LS run, {TODAY}", second.entry("lstatus"))
        self.assertEqual(f"3 icls_v skipped, LS run, {TODAY}", second.entry("icls_v"))
        # The reopen: the icls_v card shows with its keys, and [a] approves.
        self.assertEqual(1, rf.shown_cards(second.lines).count("icls_v"))
        self.assertIn("icls_v approved", text)
        reopened = self.current("icls_v")
        self.assertNotEqual(skipped, reopened)
        task = json.loads((reopened / "task.json").read_text())
        self.assertEqual(skipped.name, task[section_run.REOPENED_FROM])
        self.assertTrue((reopened / proposal_review.APPROVAL_RECORD).is_file())
        self.assertEqual("approved", proposal_review.outcome(reopened))
        # The old attempt keeps its record, and the card log gives the skip
        # and then the new approval.
        self.assertTrue((skipped / proposal_review.SKIP_RECORD).is_file())
        history, _flags = card_log.history_lines(self.survey, "icls_v")
        decisions = [line.split("  ", 1)[1] for line in history
                     if line.endswith(("You skipped it.", "You approved it."))]
        self.assertEqual(["You skipped it.", "You approved it."], decisions)
        # Then the list shows again with the two others, and Enter goes on.
        self.assertIn("2 cards were kept from earlier runs:", text)
        self.assertEqual(2, second.prompts.count(QUESTION))
        self.assertIn("LS: 3 approved, 0 skipped, 0 unresolved, 0 open", text)
        # The other direction: a card decided in this run is not listed,
        # so a third run lists icls_v as approved, once.
        third = Answers(listed=[""])
        self.assertEqual(0, self.run_ls(third, script=False), third.text())
        self.assertEqual(f"3 icls_v approved, LS run, {TODAY}", third.entry("icls_v"))
        self.assertEqual(1, third.prompts.count(QUESTION))

    def test_a_saved_card_that_fails_the_check_reopens_as_unresolved(self):
        # Added (2026-10-27, check audit): the reopen is never refused. A
        # saved card whose copy does not pass the check of this run opens as
        # an unresolved card result_changed with the reason and [s]. Before,
        # the run said "icls_v cannot be reopened". Owner, 2026-10-26: "Stop
        # being so anal".
        first = Answers({"age": ["a"], "minlaborage": ["a"], "lstatus": ["a"],
                         "icls_v": ["k"]})
        self.assertEqual(0, self.run_ls(first), first.text())
        skipped = self.current("icls_v")
        second = Answers({"icls_v": ["k"]}, listed=["icls_v", ""])
        with mock.patch.object(section_run, "_carried_attempt",
                               side_effect=ValueError("invented")):
            code = self.run_ls(second, script=False)
        text = second.text()
        self.assertEqual(0, code, text)
        self.assertIn(section_run.EARLIER_FAILED.format(variable="icls_v"),
                      " ".join(text.split()))
        reopened = self.current("icls_v")
        self.assertNotEqual(skipped, reopened)
        task = json.loads((reopened / "task.json").read_text())
        self.assertEqual("result_changed", task["origin"])
        self.assertIn("[s]", text)
        self.assertEqual(1, rf.shown_cards(second.lines).count("icls_v"))
        # The other direction: a copy that passes reopens the saved card
        # itself, with no unresolved card.
        third = Answers({"icls_v": ["k"]}, listed=["icls_v", ""])
        self.assertEqual(0, self.run_ls(third, script=False), third.text())
        self.assertNotIn(section_run.EARLIER_FAILED.format(variable="icls_v"),
                         " ".join(third.text().split()))

    def test_a_reopened_card_has_its_keys_and_s_opens_the_talk(self):
        first = Answers({"age": ["a"], "minlaborage": ["a"], "lstatus": ["a"],
                         "icls_v": ["a"]})
        self.assertEqual(0, self.run_ls(first), first.text())
        approved = self.current("icls_v")
        # Run 2 reopens the approved icls_v: [c] shows the code, [s] opens
        # the talk with one question, and [k] skips the card.
        script = rf.RunScript()
        script.talk_with = lambda opening, first: []
        script.talk_reply = "An invented answer of the agent."
        second = Answers({"icls_v": ["c", "s", "k"]}, listed=["icls_v", ""],
                         talk=["Why ICLS-13?", ""])
        code = self.run_ls(second, script=script)
        text = second.text()
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-26, set to missing): [m] follows [k], and the row
        # of five keys breaks before [c]. Owner, 2026-10-26: "a s k c and m
        # for missing".
        self.assertIn("[a] approve   [s] spawn agent (billable)   [k] skip   "
                      "[m] set to missing\n[c] show the harmonization code", text)
        self.assertIn("*<_icls_v_>", text)
        talks = [item for item in script.sessions
                 if item.get("kind") == "card_conversation_task"]
        # CHANGED (2026-10-27, the card agent): the talk has no mode. It
        # asserted the mode "question". Owner, 2026-10-26: "Yes please".
        self.assertEqual([(None, "icls_v")],
                         [(item["opening"].get("mode"), item["opening"]["card"]["variable"])
                          for item in talks])
        self.assertIn("An invented answer of the agent.", text)
        self.assertEqual(["card_conversation_task"], script.kinds())
        # The new decision is a skip in the copy, and the approval of the
        # old attempt keeps its record.
        reopened = self.current("icls_v")
        self.assertNotEqual(approved, reopened)
        self.assertTrue((reopened / proposal_review.SKIP_RECORD).is_file())
        self.assertTrue((approved / proposal_review.APPROVAL_RECORD).is_file())
        self.assertIn("LS: 2 approved, 1 skipped, 0 unresolved, 0 open, 1 request", text)
        # The other direction: with no number typed, no card shows and no
        # request starts.
        third = Answers(listed=[""])
        script = rf.RunScript()
        self.assertEqual(0, self.run_ls(third, script=script), third.text())
        self.assertEqual([], rf.shown_cards(third.lines))
        self.assertEqual([], script.sessions)
        self.assertEqual(f"3 icls_v skipped, LS run, {TODAY}", third.entry("icls_v"))

    def test_an_answer_that_is_no_number_asks_again_and_the_end_of_input_goes_on(self):
        first = Answers({"age": ["a"], "minlaborage": ["a"], "lstatus": ["a"],
                         "icls_v": ["k"]})
        self.assertEqual(0, self.run_ls(first), first.text())
        second = Answers(listed=["=7", "=two"])
        code = self.run_ls(second, script=False)
        text = second.text()
        self.assertEqual(0, code, text)
        self.assertEqual(2, text.count(section_run.EARLIER_NUMBER.format(count=3)))
        # The end of input after two answers goes on, and nothing changed.
        self.assertEqual(3, second.prompts.count(QUESTION))
        self.assertEqual([], rf.shown_cards(second.lines))
        self.assertTrue((self.current("icls_v") / proposal_review.SKIP_RECORD).is_file())

    def test_an_escape_stop_is_listed_and_its_reopen_shows_the_card(self):
        first = Answers({"age": ["a"], "minlaborage": ["a"], "lstatus": ["a"],
                         "icls_v": ["a"]})
        self.assertEqual(0, self.run_ls(first), first.text())
        # An invented Escape stop of icls_v in an earlier fill.
        payload = payload_builder.load_current_payload(self.survey, section="LS")
        stopped = section_run._unresolved_attempt(
            self.survey, payload, "icls_v", section="LS",
            origin=section_run.PERSON_STOPPED, reason=section_run.PERSON_STOP_ISSUE)
        second = Answers({"icls_v": ["k"]}, listed=["icls_v", ""])
        code = self.run_ls(second, script=False)
        text = second.text()
        self.assertEqual(0, code, text)
        self.assertIn(f"icls_v stopped with Esc (counts as skipped), LS run, {TODAY}",
                      " ".join(text.split()))
        # The reopen shows its card once, and [k] saves a skip in the copy.
        self.assertEqual(1, rf.shown_cards(second.lines).count("icls_v"))
        reopened = self.current("icls_v")
        self.assertNotEqual(stopped, reopened)
        self.assertTrue((reopened / proposal_review.SKIP_RECORD).is_file())
        self.assertEqual(stopped.name, json.loads(
            (reopened / "task.json").read_text())[section_run.REOPENED_FROM])


class TheTierRunTests(JobRunCase):
    """The tier 1 run of the tier workflow tests (test_tier_workflow.py)."""

    tier_script = test_tier_workflow.TierWorkflowTests.tier_script

    def run_tier(self, answers: Answers, script) -> int:
        return section_run.run(
            self.survey, section="TIER1", say=answers.lines.append, ask=answers.ask,
            runner_factory=script.factory if script else rf.refuse,
            with_prerequisites=True)

    def test_an_earlier_section_approval_and_a_waits_skip_are_listed(self):
        # Run 1: age is skipped, so lstatus waits for age, and [k] skips it.
        first = Answers({"age": ["k"], "minlaborage": ["a"]})
        self.assertEqual(0, self.run_tier(first, self.tier_script()), first.text())
        waits = self.attempt("lstatus")
        task = json.loads((waits / "task.json").read_text())
        self.assertEqual(("waits_for", "age"), (task["origin"], task["waits_for"]))
        # A DEM run approves age.
        rf.approve_age(self)
        # Run 2: no card shows. The list names the DEM approval of age and
        # marks the skipped lstatus card, whose parent is approved now.
        second = Answers({"lstatus": ["a"]}, listed=["lstatus", ""])
        code = self.run_tier(second, None)
        text = second.text()
        self.assertEqual(0, code, text)
        self.assertRegex(second.entry("age"), rf"^\d+ age approved, DEM run, {TODAY}$")
        self.assertRegex(second.entry("minlaborage"),
                         rf"^\d+ minlaborage approved, tier 1 run, {TODAY}$")
        lstatus = [line for line in second.lines if re.match(r"\s*\d+ lstatus\s", line)]
        self.assertEqual(" ".join(lstatus[0].split()).split(" ", 1)[1],
                         f"lstatus skipped while it waited for age, tier 1 run, "
                         f"{TODAY}; age is approved now")
        # The reopen shows the agent's lstatus proposal behind the waits
        # card, and [a] approves it.
        self.assertIn("lstatus approved", text)
        reopened = self.attempt("lstatus")
        self.assertEqual(task["model_attempt"], json.loads(
            (reopened / "task.json").read_text())[section_run.REOPENED_FROM])
        self.assertTrue((reopened / proposal_review.APPROVAL_RECORD).is_file())
        self.assertTrue((waits / proposal_review.SKIP_RECORD).is_file())
        # The list shows again, and a card that waited for lstatus says that
        # lstatus is approved now. The other direction: in the first list,
        # before the reopen of lstatus, the same card has no such words.
        self.assertIn("lstatus is approved now", second.entry("icls_v"))
        first_icls = [" ".join(line.split()) for line in second.lines
                      if re.match(r"\s*\d+ icls_v\s", line)][0]
        self.assertRegex(first_icls, r"^\d+ icls_v skipped while it waited for lstatus, "
                                     rf"tier 1 run, {TODAY}$")


class ThePairCardTests(tc.ClassificationRunCase):
    """The version pair of the industry agent (test_version_pair.py)."""

    ANSWERS = {"industrycat_isic": ["a"], "industrycat10": ["a"],
               "industrycat4": ["a"]}

    def test_a_decision_of_this_run_is_not_listed_and_a_rerun_lists_it(self):
        # Run 1 decides isic_version on the pair card of industrycat_isic, so
        # no card of this agent goes on the list.
        code, text, _asked = self.run_agent("IND", self.ANSWERS)
        self.assertEqual("done", code, text)
        self.assertIn("isic_version approved", text)
        self.assertEqual([], self.state.earlier)
        # Run 2 shows no card. Each card of run 1 goes on the list, the
        # version included.
        lstatus = self.state.approved.identity("lstatus")
        self.state = section_run.RunState()
        self.state.approved.add("lstatus", list(tc.LSTATUS), lstatus)
        code, text, asked = self.run_agent("IND", {})
        self.assertEqual("done", code, text)
        self.assertEqual([], asked)
        self.assertEqual([("industry_orig", "skipped"), ("industrycat_isic", "approved"),
                          ("isic_version", "approved"), ("industrycat10", "approved")],
                         [(item.variable, item.decision) for item in self.state.earlier])
        self.assertEqual({"IND run"}, {item.mode for item in self.state.earlier})
        # The list shows each line whole on the plain screen, and the end of
        # input goes on with no card.
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append, ask=lambda prompt: None)
        self.assertEqual("done", section_run.earlier_review(screen, self.state))
        self.assertIn("4 cards were kept from earlier runs:", lines)
        self.assertIn(f"  3 isic_version       approved, IND run, {TODAY}", lines)


class TheWholeRunTests(JobRunCase):

    def test_the_whole_run_lists_the_earlier_decisions_before_its_summary(self):
        code, lines, held = self.run_all(self.script(), *run_answers())
        self.assertEqual(0, code, "\n".join(lines))
        self.assertNotIn(QUESTION, lines[-1])
        self.assertFalse(any(line.startswith(QUESTION) for line in lines))
        # The second whole run shows no card and builds no model runner.
        code, lines, held = self.run_all(None)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], rf.shown_cards(lines))
        heading = next(index for index, line in enumerate(lines)
                       if line.endswith("cards were kept from earlier runs:"))
        summary = next(index for index, line in enumerate(lines)
                       if "TST_2024_LFS:" in line)
        self.assertLess(heading, summary)
        listed = " ".join(text.split())
        self.assertIn(f"age approved, DEM run, {TODAY}", listed)
        self.assertIn(f"whours approved, JOB run, {TODAY}", listed)
        self.assertTrue(any(line.startswith(QUESTION) for line in lines))


if __name__ == "__main__":
    unittest.main()
