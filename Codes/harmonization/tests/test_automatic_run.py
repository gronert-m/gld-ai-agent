"""The automatic variables in the run (build B2, spec S4, B2 plan R8).

Added (2026-10-01, B2 new constructions). The owner approved the B2 spec on
2026-09-30: "Yes approve". Spec S4: "Code computes educat4 and educat5 from
the approved educat7 ... No model call. Each gets the normal card, marked
"computed by code", after the card of its parent. A parent that is skipped
or unresolved makes it unresolved ("waits for educat7")." Decision B2-D23:
the automatic cards follow their parent in template order (educat5 before
educat4).

The survey is the invented survey of the whole run (run_fixtures.py) with
an invented education column. The educat7 result is a code attempt of an
invented recode (code_built.write_code_attempt), so the test needs no
questionnaire evidence. One scripted runner answers every session, so no
model call and no network call happen. Each rule is tested in both
directions.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_built  # noqa: E402
import code_cards  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import survey_run  # noqa: E402

# Invented education codes 1 to 7 of four people.
EDUC = [1, 3, 5, 7]


def boxes(lines):
    """The card titles in the order the run shows them.

    CHANGED (2026-10-02, card titles): read with rf.shown_cards, because no
    card title holds "GLD HARMONIZATION - TST_2024_LFS - " now. Owner,
    2026-10-02: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every
    variable?"."""
    return rf.shown_cards(lines)


class AutomaticRunCase(rf.RunCase):
    """The invented survey with an invented education column."""

    def setUp(self):
        real = rf.payload_fixtures.PayloadBuilderTests.plant

        def plant(case, *, extra_columns=None, extra_labels=None, **options):
            return real(case, extra_columns={**(extra_columns or {}), "educ": EDUC},
                        extra_labels={**(extra_labels or {}),
                                      "educ": "Highest level completed"}, **options)

        with mock.patch.object(rf.payload_fixtures.PayloadBuilderTests, "plant", plant):
            super().setUp()
        self.script = rf.RunScript()

    def educat7(self, shift=0):
        """Write a code attempt of an invented educat7 recode. ``shift``
        moves the target of code 3, so the result changes."""
        payload = section_run._load_or_build_payload(self.survey, section="EDU")
        proposal = code_built.proposal_frame(payload, "educat7", section="EDU")
        proposal["sources"] = [{"id": "educ", "kind": "raw_answer", "missing_codes": []}]
        proposal["evidence"] = [code_built.code_evidence("metadata", "invented educ")]
        proposal["construction"] = {
            "strategy": "recode_or_standardize", "source_id": "educ",
            "mapping": [{"source_codes": [code], "target": code + (shift if code == 3 else 0),
                         "evidence_refs": ["e1"]} for code in range(1, 8)],
            "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
            "explanation": "Each invented code is its GLD level."}
        return code_built.write_code_attempt(self.survey, payload, "educat7", proposal,
                                             section="EDU", basis="the invented codes")

    def edu(self, *answers, script=None):
        ask, lines, held = self.answers(*answers)
        code = section_run.run(self.survey, section="EDU", say=lines.append, ask=ask,
                               runner_factory=(script or self.script).factory)
        self.assertEqual([], held, "\n".join(lines))
        return code, lines

    def folders(self, variable):
        root = self.work / "variables" / variable / code_cards.FOLDER
        return sorted(path.name for path in root.iterdir()) if root.is_dir() else []


class TheAutomaticCardsInTheRunTests(AutomaticRunCase):

    def test_after_an_approved_educat7_come_educat5_then_educat4(self):
        self.educat7()
        # educat7 has two review lines (the education checks); the two
        # automatic cards pass.
        # CHANGED (2026-10-01, B4b item 15): one "reviewed" answer is gone,
        # because [a] approves a review result at once. Owner, 2026-10-01:
        # "Can we also remove the checker in the output? we dont need that".
        # The spec: "The "Type reviewed" prompt goes away."
        code, lines = self.edu("k", "a", "a", "a", "k", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["ed_mod_age", "educat7", "educat5", "educat4", "educat_orig",
                          "literacy", "school"], boxes(lines))
        # Added (2026-10-02, card titles): an automatic variable is not in
        # the agent, so its title has the agent of its parent and no k/n.
        self.assertIn("Education (EDU) 2/5 - educat7", lines)
        self.assertIn("Education (EDU) - educat5", lines)
        self.assertIn("Education (EDU) - educat4", lines)
        self.assertIn("computed by code from the approved educat7", text)
        self.assertIn("educat5 approved", text)
        self.assertIn("educat4 approved", text)
        for variable in ("educat5", "educat4"):
            with self.subTest(variable=variable):
                (folder,) = self.folders(variable)
                record = (self.work / "variables" / variable / code_cards.FOLDER / folder)
                self.assertTrue((record / code_cards.APPROVAL).is_file())
        # The EDU end line counts the two automatic outcomes.
        self.assertIn("EDU: 3 approved, 0 skipped, 4 unresolved, 0 open", text)
        # The automatic cards make no request: the one request is the find.
        self.assertEqual(["section_find_task"], self.script.kinds())

    def test_a_skipped_educat7_gives_two_waits_for_cards_and_no_request(self):
        self.educat7()
        code, lines = self.edu("k", "k", "a", "k", "k", "k", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["ed_mod_age", "educat7", "educat5", "educat4", "educat_orig",
                          "literacy", "school"], boxes(lines))
        self.assertEqual(2, text.count("LOGIC      waits for educat7"))
        self.assertIn("An unresolved card cannot be approved.", text)
        self.assertEqual(["section_find_task"], self.script.kinds())
        self.assertIn("EDU: 0 approved, 1 skipped, 6 unresolved, 0 open", text)
        for variable in ("educat5", "educat4"):
            self.assertTrue(all(name.startswith(code_cards.WAITS_PREFIX)
                                for name in self.folders(variable)))

    def test_a_rerun_shows_no_card_and_a_new_result_opens_the_cards_again(self):
        self.educat7()
        # CHANGED (2026-10-01, B4b item 15): one "reviewed" answer is gone,
        # because [a] approves a review result at once. Owner, 2026-10-01:
        # "Can we also remove the checker in the output? we dont need that".
        # The spec: "The "Type reviewed" prompt goes away."
        code, _lines = self.edu("k", "a", "a", "a", "k", "k", "k")
        self.assertEqual(0, code)
        script = rf.RunScript()
        code, lines = self.edu(script=script)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], boxes(lines))
        self.assertEqual([], script.sessions)
        self.assertIn("EDU: 3 approved, 0 skipped, 4 unresolved, 0 open", text)
        # A new educat7 result gives new automatic records, so their cards
        # show again after the new educat7 card.
        self.educat7(shift=1)
        code, lines = self.edu("a", "k", "k", script=script)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["educat7", "educat5", "educat4"], boxes(lines))
        self.assertEqual(2, len(self.folders("educat5")))
        self.assertEqual([], script.sessions)

    def test_the_summary_line_counts_the_four_automatic_variables(self):
        self.educat7()
        # CHANGED (2026-10-01, B4b item 15): one "reviewed" answer is gone,
        # because [a] approves a review result at once. Owner, 2026-10-01:
        # "Can we also remove the checker in the output? we dont need that".
        # The spec: "The "Type reviewed" prompt goes away."
        code, lines = self.edu("k", "a", "a", "k", "k", "k", "k")
        self.assertEqual(0, code, "\n".join(lines))
        state = section_run.RunState()
        section_run.replay_earlier(self.survey, "LS", state=state)
        payload = section_run._load_or_build_payload(self.survey, section="EDU")
        for name in section_run.payload_variables("EDU"):
            state.payloads[name] = payload
        counts = section_run.count_outcomes(
            self.survey, state, ["educat5", "educat4", "industrycat4", "occup_skill"])
        # educat5 approved, educat4 skipped; industrycat4 and occup_skill are
        # open, because the IND and OCC agents did not run.
        # CHANGED (2026-10-26, set to missing): the counts hold the class
        # "missing" too, the cards that the person set to missing (none
        # here). Owner, 2026-10-26: "a s k c and m for missing".
        self.assertEqual({"approved": 1, "missing": 0, "skipped": 1, "unresolved": 0,
                          "open": 2}, counts)
        # CHANGED (2026-11-12, section 10): the two automatic variables of the
        # second job follow, and the count below is 68 (62 and 6). It was 55.
        self.assertEqual(["educat5", "educat4", "industrycat4", "occup_skill",
                          "industrycat4_2", "occup_skill_2"],
                         section_run.automatic_names(survey_run.agent_variables()))
        # CHANGED (2026-10-04, build D2a): 55, the 51 agent variables and the
        # 4 automatic variables. It was 51 (47 and 4): hsize, nlfreason,
        # potential_lf and underemployment were on the waiting list. Owner,
        # 2026-10-04: "1 2 6 7... I think pretty much they are all important".
        self.assertEqual(68, len(survey_run.counted_variables()))


if __name__ == "__main__":
    unittest.main()
