"""The primary card as the first payload of the Fill of section 10.

Added (2026-11-12, section 10). Owner, 2026-11-12: "the fill session would
use the information from find, those variables, and apply the same logic
that is used by the fill agent in the primary. So I think we need to give
it the variable cards from the primary as a first step".

Every survey, folder, column, label, code and value in these tests is
invented. The Find and the Fill are scripted runners, so no model call and
no network call happen.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests", HERE.parents[1] / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas  # noqa: E402

import proposal_review  # noqa: E402
import proposal_transport  # noqa: E402
import reference_payload as rp  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_secondary_activity as sec  # noqa: E402
import test_whole_run_b2 as b2  # noqa: E402
from test_reference_payload import FIVE, plant_survey, profile, record_of  # noqa: E402

# ---------------------------------------------------------------------------
# the primary entry, read from invented attempt folders
# ---------------------------------------------------------------------------


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def plant_card(root: Path, variable: str, *, attempt="a1", proposal=None,
               decision=None) -> Path:
    """One invented card of this run: current.json, the attempt and its
    decision file."""
    folder = root / "variables" / variable
    write(folder / "current.json", {"attempt_id": attempt,
                                    "attempt_ref": f"variables/{variable}/attempts/{attempt}"})
    found = folder / "attempts" / attempt
    found.mkdir(parents=True, exist_ok=True)
    if proposal is not None:
        write(found / "proposal.json", proposal)
    if decision is not None:
        write(found / decision, {"decision": decision})
    return found


def hours_proposal(column="Hours", explanation="The invented weekly hours."):
    return {"variable": "whours", "status": "proposed", "input_revision": {"x": 1},
            "sources": [{"id": column, "kind": "raw_answer", "missing_codes": []}],
            "construction": {"strategy": "direct_copy", "source_id": column,
                             "conversion": "identity", "explanation": explanation},
            "scope": {"row_unit": "person", "applies_if": {"always": True}},
            "domain": {}, "dependencies": [], "limitations": []}


class PrimaryEntryTests(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.root = Path(held.name)

    def test_a_draft_and_an_approved_primary_card_both_give_the_logic(self):
        plant_card(self.root, "whours", proposal=hours_proposal())
        draft = rp.primary_entry(self.root, "whours_2")
        self.assertEqual(("whours", "draft", "a1"),
                         (draft["primary_variable"], draft["state"], draft["attempt"]))
        self.assertEqual("direct_copy", draft["proposal"]["construction"]["strategy"])
        self.assertEqual([{"name": "Hours", "role": "value", "profile": None}],
                         draft["inputs"])
        plant_card(self.root, "whours", proposal=hours_proposal(),
                   decision="approval.json")
        approved = rp.primary_entry(self.root, "whours_2")
        self.assertEqual("approved", approved["state"])
        # An approval does not change the logic.
        self.assertEqual(draft["fingerprint"], approved["fingerprint"])
        self.assertEqual(draft["proposal"], approved["proposal"])

    def test_a_primary_card_with_no_proposal_gives_no_logic_and_a_line(self):
        for name, kwargs, state in (
                ("no card", None, "no card"),
                ("unresolved", {"proposal": {**hours_proposal(), "status": "unresolved",
                                             "construction": None}}, "unresolved"),
                ("missing", {"proposal": hours_proposal(), "decision": "missing.json"},
                 "set to missing")):
            with self.subTest(case=name):
                shutil.rmtree(self.root / "variables", ignore_errors=True)
                if kwargs is not None:
                    plant_card(self.root, "whours", **kwargs)
                entry = rp.primary_entry(self.root, "whours_2")
                self.assertEqual((state, None, [], None), (
                    entry["state"], entry["proposal"], entry["inputs"],
                    entry["fingerprint"]))
                found, lines = rp.with_primary({"shortlist": {}}, self.root, ["whours_2"])
                self.assertEqual([rp.PRIMARY_NONE.format(
                    variable="whours_2", primary="whours", state=state)], lines)
                self.assertIn(rp.PRIMARY_FIND_KEY, found)

    def test_a_batch_with_no_second_job_variable_keeps_its_find(self):
        plant_card(self.root, "whours", proposal=hours_proposal())
        find = {"shortlist": {}}
        found, lines = rp.with_primary(find, self.root, ["whours", "age"])
        self.assertIs(find, found)
        self.assertEqual([], lines)
        self.assertIsNone(rp.primary_entry(self.root, "whours"))

    def test_a_primary_card_that_changes_after_gives_the_flag(self):
        plant_card(self.root, "whours", proposal=hours_proposal())
        entry = rp.primary_entry(self.root, "whours_2")
        second = plant_card(self.root, "whours_2", proposal=hours_proposal("Hours2"))
        write(second / rp.PRIMARY_NAME, rp.primary_record("whours_2", entry))
        self.assertFalse(rp.primary_changed(second))
        self.assertEqual([("note", "Built from the draft card of whours.")],
                         rp.primary_lines(second))
        # A copy of the same logic with new stamps and an approval is the
        # same card.
        same = hours_proposal()
        same["input_revision"] = {"x": 2}
        plant_card(self.root, "whours", attempt="a2", proposal=same,
                   decision="approval.json")
        self.assertFalse(rp.primary_changed(second))
        # A revision at the primary card changes the logic.
        plant_card(self.root, "whours", attempt="a3",
                   proposal=hours_proposal(explanation="Hours of the main job, capped."))
        self.assertTrue(rp.primary_changed(second))
        self.assertEqual(("flag", rp.PRIMARY_CHANGED.format(primary="whours")),
                         rp.primary_lines(second)[-1])
        self.assertIn(rp.PRIMARY_CHANGED.format(primary="whours"),
                      proposal_review.reference_note_lines(second))
        # A primary card that the person sets to missing after is a change
        # too.
        plant_card(self.root, "whours", attempt="a4", proposal=hours_proposal(),
                   decision="missing.json")
        self.assertTrue(rp.primary_changed(second))

    def test_an_attempt_with_no_record_has_no_line(self):
        other = plant_card(self.root, "age", proposal=hours_proposal())
        self.assertFalse(rp.primary_changed(other))
        self.assertEqual([], rp.primary_lines(other))
        self.assertEqual([], proposal_review.reference_note_lines(other))


class ForcedResultTests(unittest.TestCase):
    """Point 6: a "kept" of the agent with a difference that code found."""

    def test_a_kept_with_a_new_code_becomes_kept_with_changes(self):
        record = record_of(profile("q1", FIVE), profile("q1", {**FIVE, 99: "Not stated"}),
                           result="kept")
        self.assertEqual([], rp.schema_errors(record))
        self.assertEqual("same_with_differences", record["inputs"][0]["match"])
        self.assertEqual("kept_with_changes", record["result"])
        flag = rp.FORCED_CHANGES.format(names="q1", verb="has")
        self.assertEqual([flag], record["flags"])
        self.assertIn(("flag", flag), rp.card_lines(record))

    def test_a_kept_with_the_same_codes_stays_kept(self):
        record = record_of(profile("q1", FIVE), profile("q1", FIVE), result="kept")
        self.assertEqual(("same", "kept"), (record["inputs"][0]["match"], record["result"]))
        self.assertNotIn("flags", record)

    def test_a_difference_that_the_agent_already_named_keeps_its_result(self):
        record = record_of(profile("q1", FIVE), profile("q1", {**FIVE, 99: "Not stated"}),
                           match="same_with_differences", result="kept")
        self.assertEqual("kept", record["result"])
        self.assertNotIn("flags", record)

    def test_a_string_against_a_number_forces_the_change(self):
        text = profile("q1", None, kind="string", categorical=False, distinct=4)
        record = record_of(profile("q1", FIVE), text, result="kept")
        self.assertEqual("kept_with_changes", record["result"])

    def test_no_note_against_a_primary_card_gives_the_primary_lead(self):
        record = rp.match_record(
            {"inputs": [{"name": "q45", "role": "value", "profile": profile("q45", FIVE)}]},
            {"inputs": [{"reference": "q45", "target": "q45b", "match": "same"}],
             "result": "kept", "note": ""},
            {"q45b": profile("q45b", FIVE)}.get, variable="empstat_2",
            reference_survey="empstat", reference_year="empstat", lead=rp.PRIMARY_LEAD)
        self.assertEqual(("Same logic as empstat.", "changed"),
                         (record["note"], record["inputs"][0]["name"]))


# ---------------------------------------------------------------------------
# the whole run
# ---------------------------------------------------------------------------

# The reference_match of the scripted Fill of section 10.
SAME_HOURS = {"inputs": [{"reference": "Hours", "target": "Hours2", "match": "same",
                          "label": "semantic"}],
              "result": "kept", "note": "Same logic as whours. Source: Hours2 in place "
                                        "of Hours."}
SAME_INDUSTRY = {"inputs": [{"reference": "IndCode", "target": "IndCode2",
                             "match": "same", "label": "semantic"}],
                 "result": "kept", "note": "Same logic as industrycat_isic. Source: "
                                           "IndCode2 in place of IndCode."}
# An invented second-job status column, so empstat_2 has a Find entry and
# goes to the Fill. Its primary empstat has no source on this fixture.
STATUS = {"Status2": [1, None, 1, None]}


class PrimaryRunTests(b2.WholeRunB2Tests):
    """The whole run of the invented survey with section 10."""

    test_the_whole_run_shows_the_new_cards = None
    test_t_keeps_the_quarter_in_the_keys_of_the_whole_run = None
    test_the_weight_card_gives_the_ratio_with_a_population = None

    def setUp(self):
        with mock.patch.dict(b2.EXTRA, {**sec.EXTRA, **STATUS}):
            super().setUp()
        self.script.find_columns.update({
            "whours_2": ["Hours2"], "industrycat_isic_2": ["IndCode2"],
            "occup_isco_2": ["OccCode2"], "empstat_2": ["Status2"]})
        self.script.proposals.update({
            "whours_2": sec.second_hours, "industrycat_isic_2": sec.second_industry,
            "occup_isco_2": sec.second_occupation})
        approve = mock.patch.object(b2, "APPROVE", (*b2.APPROVE, *sec.APPROVE))
        approve.start()
        self.addCleanup(approve.stop)
        self.systems: list[tuple[str, list]] = []
        real_factory = self.script.factory
        real_fill = self.script.fill
        matches = {"whours_2": SAME_HOURS, "industrycat_isic_2": SAME_INDUSTRY}

        def factory(provider, system, tools, dispatch, *, observer=None):
            self.systems.append((system, tools))
            return real_factory(provider, system, tools, dispatch, observer=observer)

        def fill(opening):
            return [(name, {**arguments, **(
                {"reference_match": matches[arguments["variable"]]}
                if arguments["variable"] in matches else {})})
                for name, arguments in real_fill(opening)]

        self.script.factory = factory
        self.script.fill = fill

    def fill_of(self, section):
        found = [item for item in self.script.sessions
                 if item.get("kind") == "section_fill_task"
                 and item["opening"].get("section") == section]
        self.assertEqual(1, len(found), section)
        return found[0]["opening"]

    def fill_systems(self):
        """(section, variables, system, tools) of each fill session. The
        factory makes one runner, and so one session record, per call."""
        self.assertEqual(len(self.systems), len(self.script.sessions))
        rows = []
        for item, (system, tools) in zip(self.script.sessions, self.systems):
            opening = item["opening"]
            if item.get("kind") != "section_fill_task" or opening is None:
                continue
            rows.append((opening["section"],
                         [task["variable"] for task in opening["tasks"]["variables"]],
                         system, tools))
        return rows

    def current(self, variable):
        pointer = json.loads((self.work / "variables" / variable / "current.json")
                             .read_text())
        return self.work / pointer["attempt_ref"]

    def test_the_fill_of_section_10_gets_the_primary_cards_and_the_cards_show_them(self):
        # The person asks for a change at the card of industrycat_isic, after
        # the Fill of section 10, and the agent of the card gives another
        # explanation. The card of industrycat_isic_2 then gives the flag.
        talks: list[str] = []

        def talk(opening, first):
            variable = first["card"]["variable"]
            talks.append(variable)
            proposal = self.script.proposals[variable](first)
            proposal["construction"]["explanation"] = "An invented revision."
            return [("submit_variable_proposal",
                     {"variable": variable, "proposal": proposal})]

        self.script.talk_with = talk
        code, text, _asked = self.run_all(press={"industrycat_isic": "s"})
        self.assertEqual(0, code, text)
        self.assertEqual(["industrycat_isic"], talks)

        # 1. The Fill of section 10 gets the card of each primary
        # counterpart, a draft at the time of the Fill, with its profile.
        opening = self.fill_of("SEC")
        cards = opening["evidence"][rp.PRIMARY_EVIDENCE_KEY]["variables"]
        hours = cards["whours_2"]
        self.assertEqual(("whours", "draft"), (hours["primary_variable"], hours["state"]))
        self.assertEqual("direct_copy", hours["proposal"]["construction"]["strategy"])
        self.assertEqual(["Hours"], [item["name"] for item in hours["inputs"]])
        self.assertEqual("numeric", hours["inputs"][0]["profile"]["type"])
        self.assertEqual("Hours", hours["inputs"][0]["profile"]["name"])
        industry = cards["industrycat_isic_2"]
        self.assertEqual(["IndCode"], [item["name"] for item in industry["inputs"]])
        self.assertIsNotNone(industry["inputs"][0]["profile"])
        # A primary card with no proposal: the variable still goes to the
        # normal Fill, and one line says so.
        self.assertIn("empstat_2", [task["variable"]
                                    for task in opening["tasks"]["variables"]])
        self.assertEqual((None, []), (cards["empstat_2"]["proposal"],
                                      cards["empstat_2"]["inputs"]))
        line = rp.PRIMARY_NONE.format(variable="empstat_2", primary="empstat",
                                      state=cards["empstat_2"]["state"])
        self.assertIn(" ".join(line.split()), " ".join(text.split()))
        self.assertFalse((self.current("empstat_2") / rp.PRIMARY_NAME).exists())

        # 2. The passage is in the prompt of section 10 only. The prompt of
        # each of the nine other agents is the prompt of before this build.
        rows = self.fill_systems()
        # WAGE has no source on this fixture, so it has no fill.
        self.assertEqual([code for code in schema_catalog.AGENT_CODES if code != "WAGE"],
                         [row[0] for row in rows])
        passage = section_session.PRIMARY_PROMPT.read_text(encoding="utf-8")
        for section, variables, system, tools in rows:
            with self.subTest(section=section):
                if section == "SEC":
                    self.assertIn(passage, system)
                    self.assertIn("reference_match",
                                  next(tool for tool in tools if tool["name"]
                                       == proposal_transport.TOOL_NAME)
                                  ["input_schema"]["properties"])
                    continue
                self.assertNotIn("primary_card", system)
                # CHANGED (2026-11-14, Fill procedure): the Fill prompt gets the
                # ordered steps of a batch after its first paragraph
                # (prompt_with_procedure). It was section-fill.md alone.
                self.assertEqual(section_session.prompt_for_tools(
                    section_session.prompt_for_section(
                        section_session.prompt_with_procedure(
                            section_session.FILL_PROMPT.read_text(
                                encoding="utf-8")),
                        section, variables), tools), system)
                self.assertEqual(proposal_transport.section_tool_schema(variables),
                                 next(tool for tool in tools if tool["name"]
                                      == proposal_transport.TOOL_NAME))

        # 3. The match record has the primary variable as its reference, and
        # the card NOTES show its lines.
        attempt = self.current("whours_2")
        record = json.loads((attempt / rp.MATCH_NAME).read_text())
        self.assertEqual([], rp.schema_errors(record))
        self.assertEqual(("whours_2", "whours", "Hours", "Hours2"), (
            record["gld_variable"], record["reference_survey"],
            record["inputs"][0]["reference"], record["inputs"][0]["target"]))
        # The invented hours of the two jobs hold other values, which the
        # profiles list as codes. The agent said "same" and "kept", so code
        # gives same_with_differences and kept_with_changes (point 6).
        self.assertEqual(("same_with_differences", "kept_with_changes"),
                         (record["inputs"][0]["match"], record["result"]))
        card = " ".join(self.card(text, "whours_2").split())
        self.assertIn(rp.FORCED_CHANGES.format(names="Hours", verb="has"), card)
        self.assertIn("Same logic as whours. Source: Hours2 in place of Hours.", card)
        self.assertIn("Extent of the match with whours:", card)
        self.assertIn("Built from the draft card of whours.", card)
        self.assertNotIn(rp.PRIMARY_CHANGED.format(primary="whours"), card)
        held = json.loads((attempt / rp.PRIMARY_NAME).read_text())
        self.assertEqual(("whours_2", "whours", "draft"),
                         (held["gld_variable"], held["primary_variable"], held["state"]))

        # 4. The primary card of industrycat_isic changed after the Fill of
        # section 10, so the card of industrycat_isic_2 gives the flag.
        card = " ".join(self.card(text, "industrycat_isic_2").split())
        self.assertIn(rp.PRIMARY_CHANGED.format(primary="industrycat_isic"), card)
        self.assertIn("Same logic as industrycat_isic.", card)

    def test_a_reference_of_an_earlier_year_gives_both_payloads(self):
        do_text = "\n".join([
            'use "$path_in_stata/lfs_2023.dta", clear',
            "*<_whours_2_>",
            "gen whours_2 = Hours2",
            "*</_whours_2_>",
            ""])
        raw = (pandas.DataFrame({"Hours2": [10, 5, 7, 3]}), {"Hours2": "Hours, second job"},
               {})
        plant_survey(self.survey.parent, "TST", 2023, "LFS", do_text=do_text, raw=raw)
        code, text, _asked = self.run_all()
        self.assertEqual(0, code, text)
        self.assertIn("The reference is TST_2023_LFS, 1 year before the target.", text)
        opening = self.fill_of("SEC")
        evidence = opening["evidence"]
        self.assertIn("whours_2", evidence[rp.EVIDENCE_KEY]["variables"])
        self.assertIn("whours_2", evidence[rp.PRIMARY_EVIDENCE_KEY]["variables"])
        system = next(system for section, _names, system, _tools in self.fill_systems()
                      if section == "SEC")
        primary = section_session.PRIMARY_PROMPT.read_text(encoding="utf-8")
        reference = section_session.REFERENCE_PROMPT.read_text(encoding="utf-8")
        self.assertIn(primary, system)
        self.assertIn(reference, system)
        self.assertLess(system.index(primary), system.index(reference))
        # The match record has the primary card as its reference.
        record = json.loads((self.current("whours_2") / rp.MATCH_NAME).read_text())
        self.assertEqual("whours", record["reference_survey"])


class ApprovedPrimaryRunTests(PrimaryRunTests):
    """The nine agents run first, each alone, so the primary cards are
    decided before the Fill of section 10."""

    test_the_fill_of_section_10_gets_the_primary_cards_and_the_cards_show_them = None
    test_a_reference_of_an_earlier_year_gives_both_payloads = None

    def test_an_approved_primary_card_goes_to_the_fill_of_section_10(self):
        nine = [code for code in schema_catalog.AGENT_CODES if code != "SEC"]
        asked: list[str] = []
        for code in nine:
            lines: list[str] = []
            status = section_run.run(self.survey, section=code, say=lines.append,
                                     ask=sec.asker(asked),
                                     runner_factory=self.script.factory)
            self.assertEqual(0, status, (code, "\n".join(lines)[-2000:]))
        lines = []
        status = section_run.run(self.survey, section="SEC", say=lines.append,
                                 ask=sec.asker(asked), runner_factory=self.script.factory)
        self.assertEqual(0, status, "\n".join(lines)[-3000:])
        opening = next(item["opening"] for item in self.script.sessions
                       if item.get("kind") == "section_fill_task"
                       and item["opening"].get("section") == "SEC")
        cards = opening["evidence"][rp.PRIMARY_EVIDENCE_KEY]["variables"]
        self.assertEqual("approved", cards["industrycat_isic_2"]["state"])
        self.assertEqual(["IndCode"],
                         [item["name"] for item in cards["industrycat_isic_2"]["inputs"]])


if __name__ == "__main__":
    unittest.main()
