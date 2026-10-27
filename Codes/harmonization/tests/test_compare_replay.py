"""The free replay of a comparison on request: the educat7 card and the
lstatus card of a scripted whole run.

Added (2026-10-03, compare). Owner, 2026-10-03: "so i can ask it, can you
compare our estimates with the official report or ILOSTAT? If not vailable
taht year, it uses the nearest year by default but flags it". The brief: "A
free replay that shows a COMPARE block on the educat7 card and on the
lstatus card from an [s] request, with recorded replies (no model call)."

The survey is the invented survey of the B2 whole run (test_whole_run_b2.py)
with 40 invented people in place of 4, so a share has the 30 people that
the privacy guard needs. The lstatus routes are invented too: q_work 1 is
employed and q_work 2 is unemployed, only to give an unemployment rate; they
are not a real labour status. Every column, code, weight, age and published
value in here is invented; the ILOSTAT answers are fakes in the real
response shape (measured on 2026-10-03). One scripted runner gives every
reply, so no model call happens, and the module refuses a network socket.
Payload construction, the finds, the fills, the executor, the checks, the
cards, the conversation and the comparison stay real.

CHANGED (2026-10-04, lstatus fix A1): [s] on the lstatus card opens the card
conversation, as on the educat7 card. Owner, 2026-10-04: "the spawn agent
still ask what should the agent change, you need to do a deep review of
lstatus somethings wrong there". The lstatus request goes to the talk
question in place of the note prompt, and the conversation of the lstatus
card makes the comparison with its comparison tools (one request with the
lookup and the row). Before, the note ran one comparison session
(benchmark_compare). The asserts that changed: the talk question is asked 4
times (2 a card) and the note prompt 0 times (they were 2 and 1); the
lstatus decision line is "lstatus approved" (it was "Labor status
approved"); and no comparison session runs. Every assert of the COMPARE
block, the reply, the one attempt with no retry and the share of ours
stays.
"""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import socket
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas as pd  # noqa: E402

# CHANGED (2026-10-27, check audit): benchmark_compare is gone, so the test
# names the message type of its session as text.
COMPARE_TASK = "card_compare_task"
import benchmark_tools as bt  # noqa: E402
import card_conversation  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import stored_compare  # noqa: E402
import survey_run  # noqa: E402
import test_compare_requests as compare_tests  # noqa: E402
import test_whole_run_b2 as b2  # noqa: E402
from test_keys import KEY, ROLES, master  # noqa: E402

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("the replay opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


PEOPLE = 40
# The B2 columns of the four invented rows, ten times.
EXTRA = {name: values * (PEOPLE // len(values)) for name, values in b2.EXTRA.items()}
EXTRA["quarter"] = [1 + (index // 2) % 2 for index in range(PEOPLE)]
EXTRA["IntDate"] = [date(2024, 3, 5) if quarter == 1 else date(2024, 7, 1)
                    for quarter in EXTRA["quarter"]]
# 30 people worked (q_work 1) and 10 did not (q_work 2).
Q_WORK = [1] * 30 + [2] * 10
WEIGHT = [1.0 + (index % 4) * 0.5 for index in range(PEOPLE)]
AGES = [20 + index for index in range(PEOPLE)]


def frame(_case, *, duplicate_key=False):
    """The invented survey of 40 people: 20 households of 2."""
    return pd.DataFrame({
        "hhid": [index // 2 + 1 for index in range(PEOPLE)],
        "pid": [index % 2 + 1 for index in range(PEOPLE)],
        "respondent_name": ["Alice", "Bob"] * (PEOPLE // 2),
        "digit_code": ["01", "02"] * (PEOPLE // 2),
        "q_work": list(Q_WORK),
        "age": list(AGES),
        "weight": list(WEIGHT),
    })


def lstatus_two_routes(opening):
    """The lstatus proposal of the whole run with one more invented route:
    q_work 2 gives lstatus 2."""
    proposal = rf.lstatus_proposal(opening)
    routes = proposal["construction"]["routes"]
    second = json.loads(json.dumps(routes[0]))
    for test in ("when", "questionnaire_when"):
        second[test]["value"] = 2
    second["assign"] = {"variable": "lstatus", "value": 2}
    second["explanation"] = "Invented: q_work 2 is unemployed in this fixture."
    proposal["construction"]["routes"] = [routes[0], second, *routes[1:]]
    return proposal


# The comparison request of each card and the replies of the agent.
EDU_MESSAGE = "Compare our educat7 with the ILOSTAT education series."
LS_NOTE = "Compare the unemployment rate with ILOSTAT."
EDU_SERIES = "POP_XWAP_SEX_AGE_EDU_NB_A"
EDU_FILTERS = {"sex": "SEX_T", "classif1": "AGE_YTHADULT_YGE25"}
UPPER = ["EDU_ISCED11_3", "EDU_ISCED11_6"]
EDU_REPLY = "ILOSTAT 2023 (1 year before the survey): 50.0. Ours: see the card."
LS_REPLY = "ILOSTAT 2024: 9.5. Ours: see the card."
OPENER_ROWS = {
    # Invented counts of 2023 only, so the nearest year is used and flagged.
    EDU_SERIES: [("SEX_T", "AGE_YTHADULT_YGE25", level, 2023, value, "LFS")
                 for level, value in (("EDU_ISCED11_TOTAL", 1000.0),
                                      ("EDU_ISCED11_2", 500.0),
                                      ("EDU_ISCED11_3", 300.0),
                                      ("EDU_ISCED11_6", 200.0))],
    # An invented rate of the survey year: no year flag.
    "UNE_DEAP_SEX_AGE_RT_A": [("SEX_T", "AGE_YTHADULT_YGE15", None, 2024, 9.5,
                               "LFS")],
}


class Runner(rf.ScriptedRunner):
    """The scripted runner of the whole run, with the comparison session of
    the lstatus card (message type card_compare_task)."""

    def run_turn(self, text, *, retry_text=None):
        opening = json.loads(text)
        if opening["message_type"] != COMPARE_TASK:
            return super().run_turn(text, retry_text=retry_text)
        self.record["openings"].append(opening)
        self.record.update(opening=opening, kind=opening["message_type"])
        reply = ""
        for calls, reply in self.script.compare(opening):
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
        return reply


class Script(rf.RunScript):
    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        return Runner(self, dispatch, observer)

    def compare(self, opening):
        """The two requests of the lstatus comparison."""
        return [
            ([(bt.LOOKUP_TOOL, {"variable": "lstatus",
                                "indicator": "UNE_DEAP_SEX_AGE_RT_A",
                                "filters": compare_tests.UNE_FILTERS})], ""),
            ([(bt.RECORD_TOOL, {"variable": "lstatus", "source": "ILOSTAT",
                                "indicator": "UNE_DEAP_SEX_AGE_RT_A",
                                "filters": compare_tests.UNE_FILTERS,
                                "ours": {"codes": [2], "among": [1, 2], "age_min": 15},
                                "pairing": "ILOSTAT unemployment rate 15+ vs ours "
                                           "lstatus 2 among 1, 2"})], LS_REPLY)]


class TheReplayTests(rf.RunCase):
    def setUp(self):
        real = rf.payload_fixtures.PayloadBuilderTests.plant

        def plant(case, *, extra_columns=None, extra_value_labels=None, **options):
            columns = {name: (list(values) * (PEOPLE // len(values))
                              if len(values) != PEOPLE else list(values))
                       for name, values in (extra_columns or {}).items()}
            return real(case, extra_columns={**columns, **EXTRA},
                        extra_value_labels={**(extra_value_labels or {}),
                                            **b2.EXTRA_VALUE_LABELS},
                        **options)

        with mock.patch.object(rf.payload_fixtures.PayloadBuilderTests, "plant", plant), \
                mock.patch.object(rf.payload_fixtures.PayloadBuilderTests, "frame", frame):
            super().setUp()
        (self.case.prep / "unique-id-findings.json").write_text(
            json.dumps({"survey": "TST", "datasets": [master(KEY, ROLES)]}),
            encoding="utf-8")
        self.script = Script()
        self.script.find_columns.update({
            "int_year": ["IntDate"], "int_month": ["IntDate"], "weight": ["weight"],
            "educat7": ["EduLevel"], "whours": ["Hours"],
            "industrycat_isic": ["IndCode"], "industrycat10": ["IndSection"],
            "occup_isco": ["OccCode"]})
        self.script.proposals.update({
            "int_year": lambda opening: b2.date_proposal("int_year", "date_year",
                                                         "IntDate"),
            "int_month": lambda opening: b2.date_proposal("int_month", "date_month",
                                                          "IntDate"),
            "weight": lambda opening: b2.weight_retained(),
            "educat7": b2.education,
            "whours": b2.hours,
            "industrycat_isic": b2.industry_codes,
            "industrycat10": lambda opening: b2.broad_recode(
                "industrycat10", "IndSection", [("A", 1), ("P", 10)]),
            "occup_isco": b2.occupation_codes,
        })
        # CHANGED (2026-10-05, option B): the LS fill submits the lstatus
        # proposal, so the script gives it with the other proposals. It was
        # the reply of the lstatus specialist session, which is gone. The
        # owner asked to "move lstatus onto the normal LS fill".
        self.script.proposals["lstatus"] = lstatus_two_routes
        self.script.talk_with = self.talk
        self.script.talk_reply = EDU_REPLY
        self.opener = compare_tests.Opener(ilostat=OPENER_ROWS)
        bt.clear()
        self.addCleanup(bt.clear)
        bt.register(bt.RunContext(survey=self.survey, folder=self.work, country="TST",
                                  year=2024, lookups=True, opener=self.opener))

    def talk(self, opening, first):
        """The educat7 conversation: one request with the search, the lookup
        and the row; a later message gets no call.

        CHANGED (2026-10-04, lstatus fix A1): the lstatus conversation makes
        its comparison in one request with the lookup and the row, and its
        reply is LS_REPLY."""
        if opening["message_type"] != "card_conversation_task":
            return []
        # CHANGED (2026-10-07, small [s] context): the variable comes from
        # the card facts, which both modes of the conversation hold. It came
        # from the tasks, which question mode does not hold. Owner,
        # 2026-10-06: "yes, we need to fix that [s] code".
        if first["card"]["variable"] == "lstatus":
            self.script.talk_reply = LS_REPLY
            return [(bt.LOOKUP_TOOL, {"variable": "lstatus",
                                      "indicator": "UNE_DEAP_SEX_AGE_RT_A",
                                      "filters": compare_tests.UNE_FILTERS}),
                    (bt.RECORD_TOOL, {"variable": "lstatus", "source": "ILOSTAT",
                                      "indicator": "UNE_DEAP_SEX_AGE_RT_A",
                                      "filters": compare_tests.UNE_FILTERS,
                                      "ours": {"codes": [2], "among": [1, 2],
                                               "age_min": 15},
                                      "pairing": "ILOSTAT unemployment rate 15+ vs "
                                                 "ours lstatus 2 among 1, 2"})]
        self.script.talk_reply = EDU_REPLY
        return [(bt.SEARCH_ILOSTAT_TOOL, {"words": "working-age population education"}),
                (bt.LOOKUP_TOOL, {"variable": "educat7", "indicator": EDU_SERIES,
                                  "filters": EDU_FILTERS}),
                (bt.RECORD_TOOL, {"variable": "educat7", "source": "ILOSTAT",
                                  "indicator": EDU_SERIES, "filters": EDU_FILTERS,
                                  "pick": UPPER, "among": ["EDU_ISCED11_TOTAL"],
                                  "ours": {"codes": [5, 6, 7], "age_min": 25},
                                  "pairing": "ILOSTAT ISCED 3 to 8 vs ours educat7 >= 5"})]

    def run_all(self):
        lines: list[str] = []
        asked: list[str] = []
        said = {"talk": 0, "note": 0}
        # CHANGED (2026-10-04, lstatus fix A1): the message of each card goes
        # to its first talk question; the next talk question ends the talk.
        messages = {"educat7": EDU_MESSAGE, "lstatus": LS_NOTE}
        pending: list[str] = []

        def ask(prompt):
            if prompt == card_conversation.TALK_QUESTION:
                said["talk"] += 1
                answer = pending.pop() if pending else ""
            elif prompt == review._NOTE_PROMPT:
                said["note"] += 1
                answer = LS_NOTE
            elif prompt == stored_compare.QUESTION:
                # CHANGED (2026-10-04, code compare): "yes" answers the token
                # question that each comparison request now gets first (the
                # run holds no stored series). This is an input change only.
                # Owner, 2026-10-04: "its just code you can run" and "we need
                # to ask that first, say, the information requested ins not
                # part of the stored series, do you want to use tokens to
                # read?".
                answer = "yes"
            # CHANGED (2026-10-26, the end of the run): Enter at the question
            # of a review after the last card, so the run goes on to its end.
            elif prompt.startswith(survey_run.section_run.REVIEW_QUESTION):
                answer = ""
            else:
                name = prompt.rstrip().rsplit(" ", 1)[0]
                if name in ("educat7", "lstatus") and name not in asked:
                    answer = "s"
                    pending[:] = [messages[name]]
                elif name in b2.APPROVE and asked.count(name) < 2:
                    answer = "a"
                else:
                    answer = "k"
                asked.append(name)
            lines.append(prompt + answer)
            if len(lines) > 3000:
                raise AssertionError("The run asked too many questions.")
            return answer

        screen = plan_page.Screen(say=lines.append, ask=ask)
        code = survey_run.run(self.survey, screen=screen,
                              runner_factory=self.script.factory)
        return code, b2.text_of(lines), asked, said

    @staticmethod
    def cards(text, variable):
        """Every card of the variable, from its title to its key row."""
        title = rf.plain_title((variable,))
        found, start = [], 0
        while True:
            start = text.find(f"\n{title}\n", start)
            if start < 0:
                return found
            end = text.index(f"\n{variable} > ", start)
            found.append(text[start + 1:end])
            start = end

    def attempts(self, variable):
        return sorted((self.work / "variables" / variable / "attempts").iterdir())

    def test_the_compare_blocks_of_the_educat7_and_the_lstatus_card(self):
        code, text, asked, said = self.run_all()
        self.assertEqual(0, code, text)
        self.assertEqual((4, 0), (said["talk"], said["note"]))
        # The other direction: the one-message comparison session of the
        # note is gone.
        self.assertNotIn(COMPARE_TASK, self.script.kinds())
        # The educat7 card: first with no COMPARE block, then again with it.
        # The fill keeps its automatic educat7 comparison (one line here).
        first, again = self.cards(text, "educat7")
        # CHANGED (2026-10-04, code compare): the COMPARE block of every card
        # of the shortlist starts with the stored series of code, so the label
        # COMPARE is on that line, and the line of the fill comes after it.
        # The assertion was the line "COMPARE    no official report in Doc: no
        # comparison with a report". Owner, 2026-10-04: "its just code you can run" and "we need to ask that
        # first, say, the information requested ins not part of the stored
        # series, do you want to use tokens to read?".
        self.assertIn("COMPARE    stored series, computed by code (no tokens)", first)
        self.assertIn("\n" + " " * 11 + "no official report in Doc: no comparison "
                      "with a report", first)
        self.assertNotIn("ILOSTAT", first)
        block = again[again.index("COMPARE"):]
        self.assertRegex(block, r"\n +ILOSTAT +2023 +50\.0 +[0-9.]+ +-?[0-9.]+\n"
                                r" +POP_XWAP_SEX_AGE_EDU_NB_A: ILOSTAT ISCED 3 to 8")
        self.assertIn("flag 2023, 1 year before the survey", block)
        joined = " ".join(block.split())
        self.assertIn("ILOSTAT ISCED 3 to 8 vs ours educat7 >= 5 (classif1 "
                      "AGE_YTHADULT_YGE25, sex SEX_T, pick EDU_ISCED11_3, "
                      "EDU_ISCED11_6, among EDU_ISCED11_TOTAL, LFS); ours educat7 5, 6, "
                      "7 among every code, aged 25+, both sexes", joined)
        self.assertIn(bt.OURS_LINE, block)
        self.assertIn("educat7 approved", text)
        # The lstatus card: the conversation ran the comparison, no retry.
        first, again = self.cards(text, "lstatus")
        # CHANGED (2026-10-04, code compare): the first lstatus card now has
        # the COMPARE block of the stored series (none in this run), so the
        # test asserts that it holds no comparison row. It asserted no COMPARE
        # block. Owner, 2026-10-04: "its just code you can run" and "we need to ask that
        # first, say, the information requested ins not part of the stored
        # series, do you want to use tokens to read?".
        self.assertIn("COMPARE    stored series, computed by code (no tokens)", first)
        self.assertIn(stored_compare.NOT_HELD, first)
        self.assertNotIn("UNE_DEAP_SEX_AGE_RT_A", first)
        block = again[again.index("COMPARE"):]
        self.assertRegex(block, r"ILOSTAT UNE_DEAP_SEX_AGE_RT_A +2024 +9\.5 +"
                                r"[0-9.]+ +-?[0-9.]+")
        self.assertNotIn("before the survey", block)
        self.assertIn("lstatus approved", text)
        # The reply of each request gives the numbers.
        self.assertIn(LS_REPLY, text)
        self.assertIn(EDU_REPLY, text)
        # Each card kept its one attempt: no revised proposal, no retry.
        for variable in ("educat7", "lstatus"):
            with self.subTest(variable=variable):
                attempts = [item for item in self.attempts(variable)
                            if (item / "proposal.json").is_file()]
                self.assertEqual(1, len(attempts))
                self.assertFalse((attempts[0] / review.RETRY_RECORD).exists())
                self.assertTrue((attempts[0] / review.APPROVAL_RECORD).is_file())
                rows = bt.read_record(attempts[0])["rows"]
                self.assertEqual(1, len(rows))
        # ours is the share of the card's result, computed by code.
        educat7 = bt.read_record(self.attempts("educat7")[0])["rows"][0]
        lstatus = bt.read_record(self.attempts("lstatus")[0])["rows"][0]
        self.assertEqual(round(100 * sum(WEIGHT[30:]) / sum(WEIGHT), 1),
                         lstatus["ours"])
        self.assertEqual(50.0, educat7["published"])
        # The catalogue came once; every URL holds no survey data.
        self.assertEqual(1, self.opener.urls.count(bt.benchmarks.ILOSTAT_TOC_URL))
        for url in self.opener.urls:
            self.assertNotIn("q_work", url)


if __name__ == "__main__":
    unittest.main()
