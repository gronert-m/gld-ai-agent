"""The scripted whole run of build D2a: hsize and the three labor cards.

Owner, 2026-10-04: "1 2 6 7. Potential_lf shoud just be seeking but not
available or those not seeking but available. Underemployment should
basically be a question among the employed, who still want to work more
work. Nlfreason i think we talked about that. I think pretty much they are
all important".

One scripted runner answers every session (d2a_run_fixtures), so no model
call and no network call happen. The payloads, the finds, the fills, the
executor, the Stata render, the checks, the cards and the decisions stay
real. Each result is compared with the codes written by hand. Every key,
column, code, label and value is invented.

The JOB find classifies the three labor variables first (routes build,
addition C). Owner, 2026-10-04: "The routes -- it should first classify if
this is a multi-varianle of multi-qeuestion resopnse rather than making all
responses assumed to be multi-variable because the currentset up might
work". With no questionnaire the chain comes from the data (addition D).
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import d2a_run_fixtures as d2a  # noqa: E402
import labor_fixtures as lf  # noqa: E402
import plan_page  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import survey_run  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402

ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
LABOR = ("nlfreason", "potential_lf", "underemployment")
# The questions that the JOB find names for each labor variable.
BUILT_FROM = {"potential_lf": "built from 2 questions (P1, P2)",
              "underemployment": "built from 2 questions (U1, U2)",
              "nlfreason": "built from 2 questions (R1, R2)"}


class WholeRunD2aTests(unittest.TestCase):
    def setUp(self):
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.survey = d2a.plant(self.case)
        self.work = self.survey / payload_fixtures.HARMONIZED / "Work" / "harmonization"
        self.script = d2a.D2aScript()

    def run_all(self, approve=d2a.APPROVE):
        lines: list[str] = []
        asked: list[str] = []
        screen = plan_page.Screen(say=lines.append,
                                  ask=d2a.answer(asked, lines, approve))
        code = survey_run.run(self.survey, screen=screen,
                              runner_factory=self.script.factory)
        return code, "\n".join(ESCAPE.sub("", line) for line in lines), asked

    def card(self, text, variable):
        heading = rf.plain_title([variable])
        start = text.index(f"\n{heading}\n") + 1
        end = text.index(f"\n{variable} > ", start)
        return text[start:end]

    def result(self, variable):
        pointer = json.loads((self.work / "variables" / variable / "current.json")
                             .read_text())
        return json.loads((self.work / pointer["attempt_ref"] / "result.json").read_text())

    def task(self, variable):
        pointer = json.loads((self.work / "variables" / variable / "current.json")
                             .read_text())
        return json.loads((self.work / pointer["attempt_ref"] / "task.json").read_text())

    def codes(self, variable):
        return {item["code"]: item["rows"]
                for item in self.result(variable)["summary"]["distribution"]}

    def job_fill_replies(self):
        """The replies of the JOB fill to the scripted submissions."""
        return [reply for record in self.script.sessions
                if record.get("kind") == "section_fill_task"
                and record["opening"].get("section") == "JOB"
                for reply in record["replies"]]

    @staticmethod
    def hand(values):
        counts: dict = {}
        for value in values:
            counts[value] = counts.get(value, 0) + 1
        return counts

    def test_the_run_shows_the_four_cards(self):
        code, text, asked = self.run_all()
        self.assertEqual(0, code, text)
        # hsize: code counts it after the keys card, with no model call.
        self.assertEqual("code_built", self.task("hsize")["origin"])
        card = self.card(text, "hsize")
        self.assertIn("Demography (DEM) 2/6 - hsize", card)
        self.assertIn("computed by code", card)
        self.assertIn("household_count: hsize = the people with the same approved "
                      "hhid", card)
        self.assertRegex(card, r"\n +1 +1 +8\.3%\n +2 +4 +33\.3%\n +3 +3 +25\.0%\n"
                               r" +4 +4 +33\.3%\n")
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the NOTES mockup).
        self.assertIn("* basis   counted by code from the approved hhid, with no model "
                      "call", card)
        self.assertRegex(card, r"\n +1 +1 +1\n +2 +2 +4\n +3 +1 +3\n +4 +1 +4\n")
        self.assertRegex(card, r"\n +households +5\n")
        self.assertIn("hsize approved", text)
        self.assertEqual(self.hand(d2a.HSIZE),
                         {item["value"]: item["rows"]
                          for item in self.result("hsize")["summary"]["values"]})
        # The three labor cards: routes, the rule line and the template line.
        # CHANGED (2026-10-04, the D2a check, round 1): the nlfreason words
        # include the owner's condition for the reason for no job search
        # ("if those people who are available to work are not looking for
        # work"). The old words matched the old line too, which gave that
        # reason to every person with a blank availability reason.
        for variable, words in (("nlfreason", "the reason for no availability first; "
                                 "the reason for no job search only for a person "
                                 "who gave no reason for no availability, could "
                                 "start work and did not look for work"),
                                ("potential_lf", "1 = searched but not available"),
                                ("underemployment", "availability is not needed")):
            with self.subTest(variable=variable):
                card = self.card(text, variable)
                self.assertIn("Labour (JOB) ", card)
                self.assertIn(words, " ".join(card.split()))
                self.assertIn(f"template line: {variable} is blank where lstatus "
                              "is not", card)
                self.assertIn("Ready for your decision", card)
                self.assertIn(f"{variable} approved", text)
        # Each result equals the codes written by hand.
        self.assertEqual(self.hand(d2a.POTENTIAL_LF), self.codes("potential_lf"))
        self.assertEqual(self.hand(d2a.UNDEREMPLOYMENT), self.codes("underemployment"))
        self.assertEqual(self.hand(d2a.NLFREASON), self.codes("nlfreason"))
        # The JOB fill sent the three variables, and no waiting line shows.
        self.assertIn("JOB", self.script.sections("section_fill_task"))
        self.assertNotIn("waiting for build", text)
        self.assertLess(asked.index("lstatus"), asked.index("nlfreason"))
        # Classify first (added when D2a moved onto acc6d2e): the find marks
        # the three "several questions", so the routes are accepted, and the
        # card names the questions in WHAT.
        for variable in LABOR:
            with self.subTest(variable=variable):
                card = self.card(text, variable)
                self.assertIn(BUILT_FROM[variable], card)
                self.assertNotIn("the proposal uses", card)
                # CHANGED (2026-10-26, screen layout): the note is a bullet, and its tag
                # stands in its column with no colon (the NOTES mockup), so both
                # directions look for "* routes  ". It was "routes: ".
                self.assertIn("* routes  ", card)
                self.assertEqual(
                    "several questions",
                    self.result(variable)["diagnostics"]["classification"]["kind"])
        self.assertEqual(["accepted"] * 3,
                         [reply["status"] for reply in self.job_fill_replies()])

    # CHANGED (2026-10-27, check audit): the test asserted that the routes of
    # a "one question" variable are refused with one line, that the card is
    # unresolved and that no reply is accepted. The rule gives a flag now
    # (item PC-10, owner: "checks flag, never block"): each fill is accepted,
    # the card shows the line as a flag in NOTES, and [a] approves it.
    def test_one_question_flags_the_routes_of_the_three(self):
        # Added when D2a moved onto acc6d2e. The find marks the three "one
        # question", and the fill sends routes.
        self.script = d2a.D2aScript(kinds={name: d2a.ONE for name in LABOR})
        code, text, _asked = self.run_all()
        self.assertEqual(0, code, text)
        replies = self.job_fill_replies()
        self.assertEqual({"accepted"}, {reply["status"] for reply in replies})
        for variable in LABOR:
            with self.subTest(variable=variable):
                line = (f"The find marked {variable} as one question, but the "
                        "proposal uses routes.")
                card = " ".join(self.card(text, variable).split())
                self.assertNotIn("proposal: unresolved", card)
                self.assertIn(line, card)
                self.assertNotIn("built from", card)
                self.assertIn(f"{variable} approved", text)

    def test_a_one_question_variable_gets_a_recode(self):
        # Added when D2a moved onto acc6d2e. underemployment is "one
        # question" (U1 alone) and the fill sends a recode: it is accepted.
        # potential_lf and nlfreason stay "several questions" with routes.
        self.script = d2a.D2aScript(
            kinds={"underemployment": d2a.ONE},
            builds={"underemployment": d2a.underemployment_recode})
        code, text, _asked = self.run_all()
        self.assertEqual(0, code, text)
        self.assertEqual(["accepted"] * 3,
                         [reply["status"] for reply in self.job_fill_replies()])
        card = self.card(text, "underemployment")
        self.assertIn("recode more_hours to underemployment", card)
        self.assertNotIn("built from", card)
        # CHANGED (2026-10-26, screen layout): the note is a bullet, and its tag
        # stands in its column with no colon (the NOTES mockup), so both
        # directions look for "* routes  ". It was "routes: ".
        self.assertNotIn("* routes  ", card)
        self.assertNotIn("routes: ", card)
        self.assertIn("availability is not needed", " ".join(card.split()))
        self.assertIn("template line: underemployment is blank where lstatus is "
                      "not 1", card)
        self.assertIn("Ready for your decision", card)
        self.assertIn("underemployment approved", text)
        self.assertEqual(
            "one question",
            self.result("underemployment")["diagnostics"]["classification"]["kind"])
        self.assertEqual(self.hand(d2a.UNDEREMPLOYMENT), self.codes("underemployment"))
        for variable in ("potential_lf", "nlfreason"):
            self.assertIn(BUILT_FROM[variable], self.card(text, variable))
            self.assertIn(f"{variable} approved", text)

    def run_with_no_rule(self):
        """The whole run with a decision order that finds no questionnaire
        and no skip rule. It checks that the JOB fill got the rule."""
        no_rule = {"source": "data", "codebook": None, "searches": 0,
                   "reason": "the survey has no questionnaire and no codebook"}
        with mock.patch.object(section_session.route_chain, "chain_check",
                               return_value=no_rule):
            code, text, _asked = self.run_all()
        openings = [record["opening"] for record in self.script.sessions
                    if record.get("kind") == "section_fill_task"
                    and record["opening"].get("section") == "JOB"]
        self.assertEqual(["data"], [opening["runtime"]["route_chain"]["source"]
                                    for opening in openings])
        return code, text

    # CHANGED (2026-10-27, check audit): the test asserted that the fill
    # refuses a printed chain when no document prints a skip rule, and that
    # the two cards are unresolved. The rule gives a flag now (item PC-03,
    # owner: "checks flag, never block"): the three fills are accepted, and
    # the two cards show the flag. underemployment has no step, so its card
    # has no such flag.
    def test_with_no_questionnaire_a_printed_chain_gets_a_flag(self):
        # Added when D2a moved onto acc6d2e. The other direction: the routes
        # of potential_lf and nlfreason have steps and a printed chain, but
        # no document prints a skip rule.
        code, text = self.run_with_no_rule()
        self.assertEqual(0, code, text)
        replies = self.job_fill_replies()
        self.assertEqual(["accepted"] * 3, sorted(reply["status"] for reply in replies))
        for variable in ("potential_lf", "nlfreason"):
            with self.subTest(variable=variable):
                card = " ".join(self.card(text, variable).split())
                self.assertNotIn("proposal: unresolved", card)
                self.assertIn("the documents print no skip rule", card)
                self.assertIn("but the chain of the route comes from the "
                              "questionnaire", card)
        self.assertNotIn("the documents print no skip rule",
                         " ".join(self.card(text, "underemployment").split()))
        self.assertIn("underemployment approved", text)

    def test_with_no_questionnaire_the_chain_comes_from_the_data(self):
        # Added when D2a moved onto acc6d2e. The decision order finds no
        # questionnaire and no skip rule, so every step of a route comes from
        # the data. potential_lf reads P2 after P1 (asked if P1 is 1 or 2);
        # nlfreason reads R2 after R1 (no_skip). underemployment reads U1
        # alone, so its routes have no step.
        self.script = d2a.D2aScript(builds={
            "potential_lf": lf.potential_lf_data_chain,
            "nlfreason": lf.nlfreason_data_chain})
        code, text = self.run_with_no_rule()
        self.assertEqual(0, code, text)
        self.assertEqual(["accepted"] * 3,
                         [reply["status"] for reply in self.job_fill_replies()])
        card = self.card(text, "potential_lf")
        words = " ".join(card.split())
        self.assertIn("chain inferred from the data (no questionnaire)", card)
        # The counts of code, by hand from d2a_run_fixtures.PEOPLE: look = 1
        # in 1 row (answered), look = 2 in 5 rows (4 answered), blank in 6
        # rows (0 answered).
        self.assertIn("look = 1: 1 of 1 answered (100.0%); look = 2: 4 of 5 "
                      "answered (80.0%); blank: 0 of 6 answered (0.0%)", words)
        self.assertIn("Check the chain before you approve", words)
        self.assertIn("rule: 1 = searched but not available", card)
        self.assertIn("potential_lf approved", text)
        self.assertEqual(self.hand(d2a.POTENTIAL_LF), self.codes("potential_lf"))
        steps = self.result("potential_lf")["diagnostics"]["chain_steps"]
        self.assertEqual({("P2", "P1", "skip", 6, 0)},
                         {(item["question"], item["given"], item["status"],
                           item["outside_rows"], item["answered_anyway"])
                          for item in steps})
        # nlfreason: the step of R2 is no_skip, and the codes stay the hand codes.
        self.assertEqual({"no_skip"}, {item["status"] for item in
                                       self.result("nlfreason")["diagnostics"]
                                       ["chain_steps"]})
        self.assertEqual(self.hand(d2a.NLFREASON), self.codes("nlfreason"))
        self.assertIn("nlfreason approved", text)

    def test_a_skipped_hhid_makes_hsize_wait(self):
        approve = tuple(name for name in d2a.APPROVE if name != "hhid and pid")
        code, text, _asked = self.run_all(approve)
        self.assertEqual(0, code, text)
        task = self.task("hsize")
        self.assertEqual(("waits_for", "hhid"), (task["origin"], task["waits_for"]))
        self.assertIn("waits for hhid", self.card(text, "hsize"))
        # No session ran for hsize: the DEM fill named age only.
        fills = [record["opening"] for record in self.script.sessions
                 if record.get("kind") == "section_fill_task"
                 and record["opening"].get("section") == "DEM"]
        self.assertEqual([["age"]], [[task["variable"] for task in opening["tasks"]
                                      ["variables"]] for opening in fills])

    def test_a_skipped_lstatus_makes_the_three_wait(self):
        approve = tuple(name for name in d2a.APPROVE if name != "lstatus")
        code, text, _asked = self.run_all(approve)
        self.assertEqual(0, code, text)
        for variable in ("nlfreason", "potential_lf", "underemployment"):
            task = self.task(variable)
            self.assertEqual("waits_for", task["origin"], variable)
            self.assertIn("lstatus", task["waits_for"], variable)
        # No JOB find and no JOB fill: every JOB variable waits for lstatus.
        # CHANGED (2026-10-26, cards at the end): the JOB find and the JOB
        # fill run once, before the lstatus card, because the lstatus
        # proposal is a draft then. The assertions were no JOB find and no
        # JOB fill. The three cards still wait for lstatus (above), and
        # each keeps the JOB proposal behind it (a new assertion), so the
        # card pass makes no JOB request. Owner, 2026-10-26: "all the
        # variable cards would just happen in the end".
        self.assertEqual(1, self.script.sections("section_find_task").count("JOB"))
        self.assertEqual(1, self.script.sections("section_fill_task").count("JOB"))
        for variable in ("nlfreason", "potential_lf", "underemployment"):
            self.assertIsInstance(self.task(variable).get("model_attempt"), str,
                                  variable)


class CountStepTests(unittest.TestCase):
    def test_hsize_is_in_the_dem_payload_and_leaves_the_fill(self):
        import schema_catalog  # noqa: PLC0415

        self.assertIn("hsize", schema_catalog.CODE_COUNTED)
        self.assertIn("hsize", section_run.payload_variables("DEM"))


if __name__ == "__main__":
    unittest.main()
