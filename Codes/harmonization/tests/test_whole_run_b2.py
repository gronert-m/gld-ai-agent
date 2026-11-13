"""The scripted whole run of build B2.

Added (2026-10-01, B2 new constructions, stage 3). The owner approved the B2
spec on 2026-09-30: "Yes approve" and "Push B2 when it verifies, yes". The
proof of the spec asks for "A scripted whole run with a fake runner on
invented data: the constants card, the keys card, a date variable, a padded
classification, the automatic variables, the weight card and the numbers
card." (B2 plan, section 4.3.)

The survey is the invented survey of the B1 whole run (run_fixtures.py,
TST_2024_LFS) with invented B2 columns: a quarter, an interview date with a
Stata daily date format, industry codes with a lost leading zero, an NSO
section column, occupation codes, education codes, weekly hours with one
row at 168, and a column named year. An invented unique-id-findings.json
gives the key hhid, quarter and pid. Every column, code, date, label and
value in here is invented. One scripted runner answers every session, so no
model call and no network call happen. Payload construction, the finds, the
fills, the executor, the Stata render, the checks, the cards and the
decisions stay real.
"""
from __future__ import annotations

from datetime import date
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

import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import survey_run  # noqa: E402
from test_classification_run import broad_recode, industry_codes, occupation_codes  # noqa: E402
from test_constructions import date_proposal  # noqa: E402
from test_keys import KEY, ROLES, master  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402
from test_weight_card import weight_retained  # noqa: E402

ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
# CHANGED (2026-10-02, card titles): the members of the two group cards, by
# the name of their key prompt. A card title is "<template name> (<agent>)
# <places>/<n> - <members>" and holds no "GLD HARMONIZATION - TST_2024_LFS - "
# now. Owner, 2026-10-02: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in
# every variable?".
# CHANGED (2026-10-04, build D2b): the two version pairs are cards of two
# variables, with the key prompt of the detailed variable. Owner,
# 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
GROUPS = {"survey constants": rf.FIXTURE_CONSTANTS, "hhid and pid": ("hhid", "pid"),
          "industrycat_isic": ("industrycat_isic", "isic_version"),
          "occup_isco": ("occup_isco", "isco_version")}
# The invented B2 columns of the four invented rows. Rows 1 and 3 are
# employed (q_work 1), so the job, industry and occupation cards count them.
EXTRA = {
    "quarter": [1, 2, 1, 2],
    "IntDate": [date(2024, 3, 5), date(2024, 7, 1), date(2024, 3, 9),
                date(2024, 7, 2)],
    "IndCode": [114, 4510, 8530, 4510],
    "IndSection": ["A", "", "P", ""],
    "OccCode": [1111, 9999, 5120, 9999],
    "EduLevel": [1, 3, 5, 7],
    "Hours": [168, 10, 40, 20],
    "year": [2024, 2024, 2024, 2024],
}
EXTRA_VALUE_LABELS = {"EduLevel": {1: "None", 3: "Primary", 5: "Secondary",
                                   7: "University"}}
# The cards that the script approves; every other card gets [k]. whours
# fails (168 or more is impossible), so its "a" is refused and [k] follows.
# CHANGED (2026-10-04, build D2a): hsize is approved too, after the keys
# card: code counts it from the approved hhid. Owner, 2026-10-04: "1 2 6 7".
APPROVE = ("survey constants", "hhid and pid", "int_year", "int_month", "weight",
           "age", "hsize", "subnatid1", "urban", "educat7", "educat5", "educat4",
           "minlaborage", "lstatus", "icls_v", "whours", "industrycat_isic",
           "isic_version", "industrycat10", "industrycat4", "occup_isco",
           "isco_version", "occup", "occup_skill")


def text_of(lines):
    return "\n".join(ESCAPE.sub("", line) for line in lines)


def education(opening):
    """The invented education codes, recoded to educat7."""
    document = opening["shared_payload"]["questionnaires"]["documents"][0]["id"]
    proposal = base("educat7")
    proposal["sources"] = [source("EduLevel")]
    proposal["evidence"] = [
        {"id": "e1", "kind": "profile", "reference": "EduLevel", "page": None,
         "quote": None},
        {"id": "e2", "kind": "questionnaire", "reference": f"{document}:Q5",
         "page": 1, "quote": None}]
    proposal["questions"] = [{
        "id": "Q5", "document_id": document, "printed_id": "Q5", "page": 1,
        "text_en": "What is the highest level of education completed?",
        "wording": "original_english", "response_type": "single_choice",
        "options": [{"code": code, "text_en": label} for code, label in
                    EXTRA_VALUE_LABELS["EduLevel"].items()],
        "universe": "Everyone", "routing": None, "applies_if": {"always": True},
        "reference_period": None, "evidence_refs": ["e2"]}]
    proposal["bindings"] = [{
        "question_id": "Q5", "status": "matched", "source_ids": ["EduLevel"],
        "code_map": [{"question_code": code, "source_id": "EduLevel",
                      "stored_codes": [code]} for code in (1, 3, 5, 7)],
        "explanation": "The invented column stores the printed answers."}]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "EduLevel",
        "mapping": [{"source_codes": [code], "target": code, "evidence_refs": ["e1"]}
                    for code in (1, 3, 5, 7)],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1", "e2"],
        "explanation": "The invented levels are the GLD levels."}
    return proposal


def hours(_opening):
    """The invented weekly hours, copied."""
    proposal = base("whours")
    proposal["sources"] = [source("Hours")]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": "Hours",
                             "page": None, "quote": None}]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "direct_copy", "source_id": "Hours", "conversion": "identity",
        "evidence_refs": ["e1"], "explanation": "The invented weekly hours."}
    return proposal


class WholeRunB2Tests(rf.RunCase):
    def setUp(self):
        real = rf.payload_fixtures.PayloadBuilderTests.plant

        def plant(case, *, extra_columns=None, extra_value_labels=None, **options):
            return real(case, extra_columns={**(extra_columns or {}), **EXTRA},
                        extra_value_labels={**(extra_value_labels or {}),
                                            **EXTRA_VALUE_LABELS},
                        **options)

        with mock.patch.object(rf.payload_fixtures.PayloadBuilderTests, "plant", plant):
            super().setUp()
        (self.case.prep / "unique-id-findings.json").write_text(
            json.dumps({"survey": "TST", "datasets": [master(KEY, ROLES)]}),
            encoding="utf-8")
        self.script = rf.RunScript()
        self.script.find_columns.update({
            "int_year": ["IntDate"], "int_month": ["IntDate"], "weight": ["weight"],
            "educat7": ["EduLevel"], "whours": ["Hours"],
            "industrycat_isic": ["IndCode"], "industrycat10": ["IndSection"],
            "occup_isco": ["OccCode"]})
        self.script.proposals.update({
            "int_year": lambda opening: date_proposal("int_year", "date_year", "IntDate"),
            "int_month": lambda opening: date_proposal("int_month", "date_month",
                                                       "IntDate"),
            "weight": lambda opening: weight_retained(),
            "educat7": education,
            "whours": hours,
            "industrycat_isic": industry_codes,
            "industrycat10": lambda opening: broad_recode(
                "industrycat10", "IndSection", [("A", 1), ("P", 10)]),
            "occup_isco": occupation_codes,
        })

    def run_all(self, press=None):
        """CHANGED (2026-11-04, rotation panel, check round 3 of the build):
        ``press`` maps a card name to a key that the helper types once at
        that card, before its usual answer."""
        lines: list[str] = []
        asked: list[str] = []
        pressed = dict(press or {})

        def ask(prompt):
            # CHANGED (2026-10-01, B4b item 15): the helper answered
            # "reviewed" to the confirmation. The "Type reviewed" prompt is
            # gone, so the helper now fails when it comes back. Owner,
            # 2026-10-01: "Can we also remove the checker in the output?
            # we dont need that". The spec: "The "Type reviewed" prompt
            # goes away."
            if prompt.startswith("Type reviewed"):
                raise AssertionError("The Type reviewed prompt is gone (B4b item 15).")
            # CHANGED (2026-10-26, the end of the run): Enter at the question
            # of a review after the last card, so the run goes on to its end.
            # A skipped card that shows again gets [k] again.
            elif prompt.startswith(survey_run.section_run.REVIEW_QUESTION):
                answer = ""
            else:
                name = prompt.rstrip().rsplit(" ", 1)[0]
                if name in pressed:
                    answer = pressed.pop(name)
                else:
                    answer = "a" if name in APPROVE and name not in asked else "k"
                    asked.append(name)
            lines.append(prompt + answer)
            # CHANGED (2026-11-13, join of release 24): 4000 lines. The run
            # of 10 agents with the card spacing prints more than the 2000
            # lines of before: the check measured 2,037 and 2,049 lines at
            # the guard. The number of questions does not
            # change; the guard still stops a run that asks with no end.
            if len(lines) > 4000:
                raise AssertionError("The run asked too many questions.")
            return answer

        screen = plan_page.Screen(say=lines.append, ask=ask)
        code = survey_run.run(self.survey, screen=screen,
                              runner_factory=self.script.factory)
        return code, text_of(lines), asked

    def card(self, text, title):
        # CHANGED (2026-10-02, card titles): the card starts at its own title
        # line (rf.plain_title), in place of "<BOX><title>".
        heading = rf.plain_title(GROUPS.get(title, (title,)))
        start = text.index(f"\n{heading}\n") + 1
        end = text.index(f"\n{title} > ", start)
        return text[start:end]

    def proposal(self, variable):
        pointer = json.loads((self.work / "variables" / variable / "current.json")
                             .read_text())
        return json.loads((self.work / pointer["attempt_ref"] / "proposal.json")
                          .read_text())

    def test_the_whole_run_shows_the_new_cards(self):
        code, text, asked = self.run_all()
        self.assertEqual(0, code, text)
        # The constants card: five members on this fixture (TST is not in
        # the countrycode enum), and the invented year column kept as
        # year_src (B2-D24).
        card = self.card(text, "survey constants")
        for name in rf.FIXTURE_CONSTANTS:
            self.assertRegex(card, rf"\n +{name} +")
            self.assertIn(f"{name} approved", text)
        self.assertIn("Not on this card: countrycode.", " ".join(card.split()))
        self.assertEqual([{"source_id": "year", "name": "year_src"}],
                         self.proposal("year")["preserve_and_compare"]["preserved_names"])
        # The keys card: hhid is hhid-quarter, pid is hhid-quarter-pid, and
        # the raw hhid and pid stay as hhid_src and pid_src.
        card = self.card(text, "hhid and pid")
        # Added (2026-10-02, card titles): the keys card shows the places 7
        # and 8 of SUR and both names.
        self.assertTrue(card.startswith("Survey & ID (SUR) 7-8/14 - hhid, pid\n"), card)
        # CHANGED (2026-11-04, rotation panel): the household 1 is in two
        # quarters, so the file is a rotation panel. hhid and pid leave out
        # the quarter (the owner's rule of 2026-11-03), and pid and the
        # quarter identify a row. The card said "hhid = hhid-quarter" and
        # "pid  = hhid-quarter-pid".
        self.assertIn("hhid = hhid\n", card)
        self.assertIn("pid  = hhid-pid\n", card)
        self.assertIn("record key = pid, quarter", card)
        self.assertRegex(card, r"people \(distinct pid\) +4  of 4 rows")
        # Added (2026-10-04, build D2a): the hsize card. Each of the 4
        # people is a household of one in its quarter (the household-period
        # grain). CHANGED (2026-11-04, rotation panel): hhid has no quarter
        # now; hsize counts hhid and the quarter, and the sizes stay 1. Owner, 2026-10-04: "1 2 6 7... I think pretty much they are all
        # important".
        card = self.card(text, "hsize")
        self.assertIn("household_count: hsize = the people with the same approved "
                      "hhid", card)
        self.assertRegex(card, r"\n +1 +4 +100\.0%\n")
        self.assertRegex(card, r"\n +1 +4 +4\n +2 +0 +0\n")
        self.assertRegex(card, r"\n +households +4\n")
        self.assertIn("hsize approved", text)
        self.assertEqual("hhid_src", self.proposal("hhid")["preserve_and_compare"]
                         ["preserved_names"][0]["name"])
        self.assertEqual("pid_src", self.proposal("pid")["preserve_and_compare"]
                         ["preserved_names"][0]["name"])
        # The date variables: one value row each (decision E2).
        card = self.card(text, "int_year")
        self.assertIn("year of IntDate (Stata date)", card)
        self.assertRegex(card, r"\n +2024 +4  100\.0%")
        self.assertRegex(self.card(text, "int_month"), r"\n +3 +2   50\.0%\n +7 +2   50\.0%")
        # The weight card: the whole-file sum, the two period sums and the
        # flag of a missing population.
        card = self.card(text, "weight")
        self.assertRegex(card, r"sum of weights \(whole file\) +5\.50\n")
        self.assertRegex(card, r"quarter 1 +2\.00\n")
        self.assertRegex(card, r"quarter 2 +3\.50\n")
        self.assertIn(review.POPULATION_MISSING, card)
        # The automatic cards after their parents, each approved.
        for child, parent in (("educat5", "educat7"), ("educat4", "educat5"),
                              ("industrycat4", "industrycat10"),
                              ("occup_skill", "occup")):
            self.assertEqual(asked.index(parent) + 1, asked.index(child), child)
            self.assertIn(f"{child} approved", text)
        self.assertIn("computed by code from the approved educat7", " ".join(
            self.card(text, "educat5").split()))
        # The numbers card of whours: one row for each value of a short
        # column (E2), and the flag line of 168.
        # CHANGED (2026-10-02, lighter checks): 168 hours gave a FAIL check
        # line and no [a]. weekly_hours is a plausibility check now, a review
        # with its count, so the card shows a flag line with the count and
        # [a] approves it. Owner, 2026-10-02: "It should just show me the
        # numbers rather than deny the coding proposal."
        card = self.card(text, "whours")
        # CHANGED (2026-10-08, the lstatus universe, check round 1): the
        # test asserted the shares 25.0% of 4 people asked. whours has the
        # template line "lstatus != 1", and the run has the approved
        # lstatus, so the people asked are the 2 employed people, and the
        # same two values are 50.0% each. The other 2 people count with "not
        # asked". Owner, 2026-10-08: "the universe for potential_lf and
        # nlfreason should be the out of labor force".
        self.assertRegex(card, r"NUMBERS +universe +employed \(lstatus = 1\)\n"
                               r" +people asked +2\n")
        self.assertRegex(card, r"\n +40 +1   50\.0%\n +168 +1   50\.0%\n"
                               r" +Blank +0    0\.0%\n")
        self.assertRegex(card, r"not asked \(outside the universe\) +2\n")
        self.assertIn("flag below 0 or 168 hours or more: 1 person", card)
        self.assertNotIn("FAIL weekly hours", card)
        self.assertIn("whours approved", text)
        # The padded classification and its short card, the version by code,
        # and the derived broad group with the comparison line.
        card = self.card(text, "industrycat_isic")
        # CHANGED (2026-11-04, card spacing): the rule line wraps at 72
        # columns, so the test reads the words of the card with one space
        # between two words. It read the card text, where the rule was on
        # one line. Owner, 2026-11-04: "Need more white space in that card.
        # Its all packed text."
        self.assertIn("pad IndCode to 4 (documented: column label), first two "
                      "digits + 00", " ".join(card.split()))
        self.assertIn("version isic_4 (declared): 2 of 2 codes, 2 of 2 people", card)
        # CHANGED (2026-10-04, build D2b): the basis of the version is on the
        # pair card ("version basis: ..."); the test read the card of
        # isic_version. Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the NOTES mockup).
        self.assertIn("* version basis  the 2 distinct codes fully match isic_4",
                      card)
        self.assertIn("isic_version approved", text)
        card = " ".join(self.card(text, "industrycat10").split())
        self.assertIn("industrycat10 from industrycat_isic (isic_4)", card)
        self.assertIn("compared with IndSection (the model's map): 2 agree, 0 give "
                      "another group, 0 not in the map", card)
        # CHANGED (2026-10-04, build D2b): the basis of isco_version is on the
        # pair card of occup_isco. Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # tag stands in its column with no colon (the NOTES mockup).
        self.assertIn("* version basis  the 2 distinct codes fully match isco_2008",
                      self.card(text, "occup_isco"))
        self.assertIn("isco_version approved", text)
        self.assertIn("occup from the first digit of occup_isco (isco_2008)",
                      self.card(text, "occup"))
        # The summary line has no B2 waiting list.
        # CHANGED (2026-10-02, lighter checks): 28 approved and 0 skipped, it
        # was 27 and 1. The whours card with 168 hours is approved now (see
        # the whours note above), so the run skips no card.
        # CHANGED (2026-10-04, build D2a): 29 approved and 26 unresolved, it
        # was 28 and 23. hsize is approved (above), and the JOB find marks
        # nlfreason, potential_lf and underemployment no_source on this
        # fixture. The waiting line is gone; the test asserted "waiting for
        # build D: hsize, nlfreason, potential_lf, underemployment".
        # Owner, 2026-10-04: "1 2 6 7... I think pretty much they are all
        # important".
        # CHANGED (2026-11-12, section 10): 39 unresolved, it was 26. The 11
        # second-job variables have no source on this fixture, and their 2
        # automatic variables wait for their parents. Owner, 2026-11-12: "I
        # want another find and fill a section after wage for secondary
        # activity".
        self.assertIn("TST_2024_LFS: 29 approved, 0 skipped, 39 unresolved, 0 open",
                      text)
        self.assertNotIn("build B2", text)
        self.assertNotIn("waiting for build", text)

    def test_t_keeps_the_quarter_in_the_keys_of_the_whole_run(self):
        """Added (2026-11-04, rotation panel, check round 3 of the build). The
        person presses [t] once on the keys card of the whole run, then
        approves. hhid and pid keep the quarter, the household key is hhid,
        the blocks have no household key and no isid line, and hsize keeps
        the sizes of before: each person is a household of one in its
        quarter. The other direction is test_the_whole_run_shows_the_new_cards,
        where hhid and pid leave out the quarter."""
        code, text, _asked = self.run_all(press={"hhid and pid": "t"})
        self.assertEqual(0, code, text)
        self.assertIn("ok    hhid and pid keep quarter.", text)
        record = json.loads((self.work / "rotation-panel.json").read_text())
        self.assertEqual(("rotation_panel", "person", "keep", ["hhid", "quarter"],
                          ["hhid", "quarter", "pid"], ["pid"], ["hhid"]),
                         tuple(record[name] for name in (
                             "verdict", "decider", "time_part_in_ids", "hhid_parts",
                             "pid_parts", "record_key", "household_grain")))
        for variable, parts in (("hhid", ["hhid", "quarter"]),
                                ("pid", ["hhid", "quarter", "pid"])):
            with self.subTest(variable=variable):
                found = [part["source_id"] for part in
                         self.proposal(variable)["construction"]["parts"]]
                self.assertEqual(parts, found)
        for variable in ("hhid", "pid", "hsize"):
            with self.subTest(block=variable):
                pointer = json.loads((self.work / "variables" / variable
                                      / "current.json").read_text())
                block = (self.work / pointer["attempt_ref"] / "rendered-block.do")
                self.assertTrue(block.is_file(), variable)
                rendered = block.read_text()
                self.assertNotIn("_hh_period", rendered)
                self.assertNotIn("isid", rendered)
        card = self.card(text, "hsize")
        self.assertRegex(card, r"\n +1 +4 +4\n")
        self.assertRegex(card, r"\n +households +4\n")

    def test_the_weight_card_gives_the_ratio_with_a_population(self):
        (self.work / "benchmarks.json").parent.mkdir(parents=True, exist_ok=True)
        (self.work / "benchmarks.json").write_text(json.dumps({
            "survey": "TST_2024_LFS", "country": "TST", "year": 2024,
            "sources": {"wdi": {"url": "fixture", "values": {
                "SP.POP.TOTL": 2.75}}}}), encoding="utf-8")
        code, text, _asked = self.run_all()
        self.assertEqual(0, code, text)
        card = self.card(text, "weight")
        self.assertRegex(card, r"sum of weights \(whole file\) +5\.50   ratio 2\.00")
        self.assertRegex(card, r"WDI total population 2024 +2\.75\n")
        self.assertRegex(card, r"quarter 1 +2\.00   ratio 0\.73")
        self.assertNotIn(review.POPULATION_MISSING, card)
        # CHANGED (2026-10-01, B4b item 16): one more assertion; the lines of
        # before stay. Owner, 2026-10-01: "any other result shows the ratios,
        # and the agent reasons." On the invented sums (whole file 5.50,
        # quarters 2.00 and 3.50, total population 2.75) no sum is within 10%
        # of the population, so the verdict is "other" and the card ends on
        # its rule line.
        self.assertIn("rule: no sum is within 10% of a population. The agent "
                      "reasons; see the ratios.", " ".join(card.split()))


if __name__ == "__main__":
    unittest.main()
