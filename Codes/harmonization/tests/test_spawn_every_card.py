"""[s] opens the card agent on every card of a run (Added 2026-11-14).

The run is the INVENTED whole run of test_secondary_activity.py. Every
column, code and value is invented. One scripted runner answers every
session, so no model call and no network call happen.

The first tests skip the primary detailed codes. Then isic_version and
isco_version have no approval, and the derived cards of the second job
wait for them. [s] on such a card opens the talk with the wait.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests", HERE.parents[1] / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import plan_page  # noqa: E402
import section_run  # noqa: E402
import survey_run  # noqa: E402
import test_secondary_activity as sa  # noqa: E402
import test_whole_run_b2 as b2  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
