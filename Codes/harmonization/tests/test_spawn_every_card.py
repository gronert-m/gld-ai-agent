"""[s] opens the card agent on every card of a run (Added 2026-11-14).

The run is the INVENTED whole run of test_secondary_activity.py. Every
column, code and value is invented. One scripted runner answers every
session, so no model call and no network call happen.

The first tests skip the primary detailed codes. Then isic_version and
isco_version have no approval, and the derived cards of the second job
wait for them. [s] on such a card opens the talk with the wait.

The later tests give [s] on a failed code attempt, on the automatic card
industrycat4_2 and on the card of the survey constants. The maps and the
changed values are INVENTED.
"""
from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests", HERE.parents[1] / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import code_cards  # noqa: E402
import export_do  # noqa: E402
import export_verify  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import run_common  # noqa: E402
import section_run  # noqa: E402
import survey_run  # noqa: E402
import test_flag_not_block as flag  # noqa: E402
import test_secondary_activity as sa  # noqa: E402
import test_whole_run_b2 as b2  # noqa: E402
from unittest import mock  # noqa: E402

BILLABLE = "[s] spawn agent (billable)"


class SpawnEveryCardTests(sa.SecondaryActivityRunTests):
    # The tests of the secondary activity run stay in their own file.
    test_the_table_puts_the_tenth_agent_after_wage = None
    test_section_10_runs_after_wage_and_gives_its_cards = None
    test_the_export_writes_the_blocks_and_passes_the_stata_check = None

    def run_policy(self, override):
        """Run the survey. A card in ``override`` takes its listed answers
        in order, then [k]. The key "Ask" holds the answers of the talk.
        Each other card takes [a] once if it is in b2.APPROVE, else [k]."""
        approve = set(b2.APPROVE)
        held = {name: list(answers) for name, answers in override.items()}
        lines: list[str] = []
        asked: list[str] = []

        def ask(prompt):
            if prompt.startswith((section_run.REVIEW_QUESTION,
                                  section_run.EARLIER_QUESTION)):
                answer = held["REVIEW"].pop(0) if held.get("REVIEW") else ""
            else:
                name = prompt.rstrip().rsplit(" ", 1)[0]
                if not prompt.rstrip().endswith(">"):
                    name = "Ask"
                if held.get(name):
                    answer = held[name].pop(0)
                elif name in held:
                    answer = "k"
                else:
                    answer = "a" if name in approve and name not in asked else "k"
                asked.append(name)
            lines.append(prompt + (answer or ""))
            if len(lines) > 6000:
                raise AssertionError("The run asked too many questions.")
            return answer

        screen = plan_page.Screen(say=lines.append, ask=ask)
        code = survey_run.run(self.survey, screen=screen,
                              runner_factory=self.script.factory)
        return code, b2.text_of(lines)

    def key_row_before(self, text, prompt):
        lines = text.split("\n")
        back = lines.index(prompt) - 1
        while "[k] skip" not in lines[back]:
            back -= 1
        return lines[back]

    def current(self, variable):
        pointer = json.loads((self.work / "variables" / variable / "current.json")
                             .read_text())
        return self.work / pointer["attempt_ref"]

    def test_s_on_the_waiting_derived_card_of_the_second_job_opens_the_talk(self):
        _code, text = self.run_policy(
            {"industrycat_isic": ["k"], "occup_isco": ["k"],
             "industrycat10_2": ["s", "k"], "Ask": [""]})
        self.assertIn(BILLABLE, self.key_row_before(text, "industrycat10_2 > s"))
        after = text[text.index("industrycat10_2 > s"):]
        after = after[:after.index("industrycat10_2 > k")]
        self.assertIn(card_conversation.TALK_QUESTION.strip(), after)
        self.assertNotIn("so no agent runs", after)
        # The other direction: the card still waits after a talk with no
        # change.
        self.assertEqual("waits_for",
                         section_run._origin(self.current("industrycat10_2")))

    def test_s_on_the_waiting_version_card_opens_the_talk(self):
        _code, text = self.run_policy(
            {"industrycat_isic": ["k"], "isic_version": ["s", "k"], "Ask": [""]})
        self.assertIn(BILLABLE, self.key_row_before(text, "isic_version > s"))
        after = text[text.index("isic_version > s"):]
        self.assertIn(card_conversation.TALK_QUESTION.strip(), after[:2000])
        self.assertNotIn("so no agent runs", after[:2000])

    def test_s_on_a_failed_code_attempt_opens_the_talk(self):
        # The first code attempt that reaches the free local stages (hsize)
        # gets an INVENTED execution failure, so its failure card shows.
        real = run_common._execute_then_review
        failed: list[str] = []

        def fail_once(survey, payload, attempt, **options):
            if proposal_review._task_record(attempt).get("origin") \
                    == proposal_review.CODE_BUILT and not failed:
                failed.append(attempt.parents[1].name)
                options["persist_failed_attempt"](
                    attempt, stage="execution", error=RuntimeError("an invented failure"))
                return options["review_failed_attempt"](attempt, screen=options["screen"])
            return real(survey, payload, attempt, **options)

        with mock.patch.object(run_common, "_execute_then_review", fail_once):
            _code, text = self.run_policy({"hsize": ["s", "k"], "Ask": [""]})
        self.assertEqual(["hsize"], failed)
        self.assertIn(BILLABLE, self.key_row_before(text, "hsize > s"))
        after = text[text.index("hsize > s"):text.index("hsize > k")]
        self.assertIn("press Enter and the agent tries to resolve it", after)
        self.assertNotIn("What should the agent change?", after)

    def automatic_talk(self, opening, first):
        card = first["card"]
        if card.get("variable") == "industrycat4_2" and "parent" in card:
            self.talks.append(("industrycat4_2", card["parent"]))
            return [("set_code_map", {
                "map": [{"parent_code": str(code), "code": "4"} for code in range(1, 11)],
                "reason": "The person asks for code 4 (INVENTED)."})]
        return self.default_talk(opening, first)

    def test_s_on_the_automatic_card_changes_its_map_and_the_export_agrees(self):
        import assembly  # noqa: PLC0415

        # The payload fixture has a fake merge that this survey does not use.
        plan_path = self.case.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text())
        plan["steps"] = []
        plan["stata"]["final_run"]["plan_fingerprint"] = assembly.plan_fingerprint(plan)
        plan_path.write_text(json.dumps(plan, indent=2) + "\n")
        self.talks: list[tuple[str, str]] = []
        self.default_talk = self.script.talk
        self.script.talk_with = self.automatic_talk
        code, text = self.run_policy({"industrycat4_2": ["s", "a"], "Ask": ["Use 4.", ""]})
        self.assertEqual(0, code, text)
        self.assertIn(BILLABLE, self.key_row_before(text, "industrycat4_2 > s"))
        self.assertIn(card_conversation.TOKENS_LINE.split("{")[0],
                      text[text.index("industrycat4_2 > s"):])
        # The talk is the talk of industrycat4_2, never of industrycat10_2.
        self.assertEqual([("industrycat4_2", "industrycat10_2")], self.talks)
        self.assertIn("the template with your change", text)
        self.assertIn("industrycat4_2 approved", text)
        result = export_do.export_survey(self.survey)
        self.assertIn("industrycat4_2", result.included)
        do_file = result.path.read_text(encoding="utf-8")
        self.assertIn("replace industrycat4_2 = 4 if industrycat10_2 == 1", do_file)
        report = export_verify.verify_export(result, stata_exe=os.environ["GLD_STATA_EXE"])
        self.assertEqual("passed", report["status"], report)
        # With no saved values, the replay applies the map and gets the
        # approved result.
        with mock.patch.object(export_do.approved_values, "load", return_value=None):
            again = export_do.export_survey(self.survey)
        self.assertIn("industrycat4_2", again.included)
        # The other direction: after a new parent result (the marker names
        # an INVENTED earlier result), the template card shows the flag.
        marker_path = (self.work / "variables" / "industrycat4_2" / code_cards.FOLDER
                       / code_cards.MAP_MARKER)
        marker = json.loads(marker_path.read_text())
        marker["parent_result_revision"] = "0" * 64
        marker_path.write_text(json.dumps(marker))
        self.script.talk_with = None
        _code, text = self.run_policy({"industrycat4_2": ["k"]})
        self.assertIn(code_cards.MAP_AGAIN_FLAG.format(
            variable="industrycat4_2", parent="industrycat10_2").split(". ")[0],
            " ".join(text.split()))

    def constants_talk(self, opening, first):
        members = first["card"].get("members")
        if not members:
            return self.default_talk(opening, first)
        self.talks.append(tuple(sorted(members)))
        if "veralt" not in str(opening.get("person_message")):
            return []
        proposal = copy.deepcopy(members["veralt"]["proposal"])
        proposal["construction"]["value"] = "07"
        return [("submit_variable_proposal", {"variable": "veralt", "proposal": proposal})]

    def test_s_on_the_constants_card_changes_one_member(self):
        self.talks = []
        self.default_talk = self.script.talk
        self.script.talk_with = self.constants_talk
        _code, text = self.run_policy({"survey constants": ["s", "s", "a"],
                                       "Ask": ["Which one?", "", "Set veralt to 07.", ""]})
        self.assertIn(BILLABLE, self.key_row_before(text, "survey constants > s"))
        self.assertIn("veralt", self.talks[0])
        self.assertIn("harmonization", self.talks[0])
        # The talk with no accepted change leaves each member on the group.
        first = text.index("survey constants > s")
        second = text.index("survey constants > s", first + 1)
        self.assertNotIn(card_conversation.REVISED, text[first:second])
        # The change of veralt takes it out of the group, and [a] approves
        # the other members. veralt then shows its own card.
        after = text[second:]
        self.assertIn(card_conversation.REVISED, after)
        self.assertIn("harmonization approved", after)
        self.assertNotIn("veralt approved", after)
        self.assertIn("veralt > k", after)


class MapBlockTest(unittest.TestCase):
    def test_a_map_on_a_block_with_no_recode_line(self):
        block = code_cards.map_block("occup_skill", {"1": "2"}).split("\n")
        line = "\treplace occup_skill = 2 if occup == 1"
        self.assertIn(line, block)
        self.assertLess(block.index(line), next(
            index for index, text in enumerate(block) if text.strip().startswith("la de")))


class TheReadToolsOnEveryCardTests(flag.TheGroupCardCase):
    """The talk on an automatic card and on a group card reads the other
    cards of the run. The survey is the INVENTED survey of
    tests/test_automatic_run.py."""

    def test_the_talk_on_an_automatic_card_and_a_group_card_reads_other_cards(self):
        offered: list[list[str]] = []
        real = self.script.factory

        def factory(provider, system, tools, dispatch, *, observer=None):
            offered.append([tool.get("name") for tool in tools])
            return real(provider, system, tools, dispatch, observer=observer)

        def talk_with(_opening, first):
            if first["card"].get("members"):
                return [("list_variables", {})]
            return [("read_card", {"variable": "educat7"})]

        self.script.factory = factory
        self.script.talk_with = talk_with
        self.educat7()
        self.run_section("EDU", {"educat7": ["a"], "educat5": ["s", "a"], "educat4": ["a"]},
                         ["How did you code educat7?", ""])
        self.run_section("SUR", {"survey constants": ["s", "a"]},
                         ["Which cards does this run have?", ""])
        talks = [item for item in self.script.sessions
                 if item.get("kind") == "card_conversation_task"]
        self.assertEqual(2, len(talks))
        card, listed = talks[0]["replies"][0], talks[1]["replies"][0]
        self.assertEqual("educat7", card.get("variable"), card)
        self.assertTrue(card.get("facts"), card)
        self.assertIn("veralt", [row.get("name") for row in listed.get("rows") or []], listed)
        # The other direction: go_to_card stays on the card of the card pass.
        talk_tools = [names for names in offered if "read_card" in names]
        self.assertEqual(2, len(talk_tools), offered)
        for names in talk_tools:
            self.assertNotIn("go_to_card", names)


if __name__ == "__main__":
    unittest.main()
