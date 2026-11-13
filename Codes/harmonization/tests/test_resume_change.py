"""The resume question: the exact change, yes, fresh and stop.

Added (2026-10-16, resume change). Owner, 2026-10-15: "when i stop the
harmoization run... small things would stop it from resuming... It should
not make that decision, instead, it should flag and say, something has
changed... mention what file changed exactly... Then, ask the human user...
should we still continue from where we left off?". He approved the screen:
"Yes that looks good, but its nice to have some white space though... Like
the action ones should have a yellow? like type to conitnue shouldnt be
white, but consistent non-white color across all". The action color is
theme.QUESTION_COLOR (cyan).

Each cause is tested on the words of before (run_start.rebuild_lines, the
general cause text of resume_scan.CAUSES, which the fresh notice still
shows) and on the words of the new screen (the exact file, date, row counts
and variables). A yes keeps every decided card with no model request (the
scripted runner counts the requests). A card whose numbers change shows
again. A card under changed rules keeps its approval with the note. fresh
runs the stale agents again and no other agent. Every other answer stops,
and every answer is recorded.

The fixtures are the whole-run fixture of run_fixtures and the payload
fixture of test_payload_builder. Every name, value, date, label and count
is invented. No model call and no network call happen.
"""
from __future__ import annotations

import contextlib
import functools
import io
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import openpyxl  # noqa: E402
import pandas as pd  # noqa: E402

import card_log  # noqa: E402
import payload_builder as builder  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import resume_change  # noqa: E402
import resume_scan  # noqa: E402
import run_fixtures as rf  # noqa: E402
import run_start  # noqa: E402
import runlog  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
import test_payload_rebuild as rebuild  # noqa: E402
import workbook_labels  # noqa: E402

FLAG = "flag  " + run_start.RESUME_FLAG
PROMPT_ALL = ("Type yes to continue, or fresh to run the finds and fills again "
              "(billable): ")
STOP_LINE = "flag  " + run_start.STOPPED_KEPT
YELLOW = "\x1b[33m"
CYAN = "\x1b[36m"
# The date of the invented second prep run.
PREP_AT = "2026-10-14T09:30:00+00:00"


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def styled_screen(*answers):
    """A styled plan_page.Screen on a fake terminal, with typed answers, as
    in tests/test_question_color.py (that file name is also a readiness test,
    so this file does not import it). It keeps each prompt as shown."""
    shown: list[str] = []
    queue = list(answers)

    def ask(prompt):
        shown.append(prompt)
        return queue.pop(0) if queue else None

    with mock.patch.dict(os.environ, {"GLD_PLAIN": "", "GLD_THEME": "",
                                      "GLD_GLYPHS": "unicode"}):
        screen = plan_page.Screen(stream=_Terminal(), ask=ask)
    assert screen.styled
    return screen, shown


def block(lines: list[str]) -> list[str]:
    """The lines of the resume question: from its flag line to its Type
    line with the answer."""
    start = lines.index(FLAG)
    end = next(number for number in range(start, len(lines))
               if lines[number].startswith("Type yes to continue"))
    return lines[start - 1:end + 1]


def carried(work: Path, variable: str) -> dict:
    """The task.json of the current attempt of one variable."""
    pointer = json.loads((work / "variables" / variable / "current.json")
                         .read_text(encoding="utf-8"))
    return json.loads((work / pointer["attempt_ref"] / "task.json")
                      .read_text(encoding="utf-8"))


def decision_of(work: Path, variable: str) -> str | None:
    pointer = json.loads((work / "variables" / variable / "current.json")
                         .read_text(encoding="utf-8"))
    return proposal_review.inspect_attempt(work / pointer["attempt_ref"]).decision


class ResumeCase(rebuild.PausedRunCase):
    """The paused run of test_payload_rebuild (SUR and DEM decided, the GEO
    cards wait), and a run that decides GEO too and pauses at ed_mod_age."""

    def through_geo(self) -> None:
        """SUR, DEM and GEO decided: age, subnatid1 and urban approved."""
        answers = rf.card_answers()
        first = answers[:rf.card_names().index("ed_mod_age")]
        ask, lines, _held = self.answers(*first)
        code = rebuild.survey_run.run(self.survey, say=lines.append, ask=ask,
                                      runner_factory=rf.RunScript().factory)
        self.assertEqual(2, code, "\n".join(lines))

    def prep_again(self, *, rows: int = 4, urban=(1, 2, 1, 1)) -> None:
        """A second run of harmonization-prep with ``rows`` rows and other
        Urban_Rural values, at PREP_AT. The plan page yes confirms the new
        dataset."""
        base = payload_fixtures.PayloadBuilderTests.frame(self.case)
        extra = {"hhid": [3, 3, 4, 4][:rows - 4], "pid": [1, 2, 1, 2][:rows - 4],
                 "respondent_name": ["Cara"] * (rows - 4),
                 "digit_code": ["03"] * (rows - 4), "q_work": [1] * (rows - 4),
                 "age": [27] * (rows - 4), "weight": [1.0] * (rows - 4)}
        frame = pd.concat([base, pd.DataFrame(extra)], ignore_index=True)
        region = [1, 2, 3, 2, 1, 3, 2, 1][:rows]
        with mock.patch.object(self.case, "frame",
                               lambda duplicate_key=False: frame.copy()):
            self.case.plant(
                extra_columns={"Region": region, "Urban_Rural": list(urban)[:rows]},
                extra_labels={"Region": "Region of residence",
                              "Urban_Rural": "Type of settlement"},
                extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                    "Urban_Rural": {1: "Urban", 2: "Rural"}})
        plan_path = self.case.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["stata"]["final_run"]["at_utc"] = PREP_AT
        plan_path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")

    @contextlib.contextmanager
    def old_rules(self, variable: str):
        """Two patches that make the first run hold an old fingerprint of the
        contract of ``variable``: after the patches end, that contract has
        changed for the saved payload (a code update)."""
        real_packet = builder._schema_packet
        real_print = builder._fingerprint
        name = f"contract_{variable}.json"

        def packet(wanted):
            contract, output = real_packet(wanted)
            if wanted == variable:
                contract = {**contract, "sha256": "0" * 64}
            return contract, output

        def printed(path):
            size, digest = real_print(path)
            return (size, "0" * 64) if Path(path).name == name else (size, digest)

        with mock.patch.object(builder, "_schema_packet", side_effect=packet), \
                mock.patch.object(builder, "_fingerprint", side_effect=printed):
            yield

    def start_log(self) -> list[dict]:
        return list(runlog.read_entries(self.work / "start_log.jsonl"))

    def resume_events(self) -> list[dict]:
        return [event for event in card_log.read_events(card_log.log_path(self.survey))
                if event["event"] == "resume_answer"]


class TheExactWordsTests(ResumeCase):
    """Each cause: the general words of before and the exact words now."""

    def test_a_new_file_is_named_with_the_approved_layout(self):
        self.first_run()
        rebuild.add_extra(self.survey)
        scan = resume_scan.scan(self.survey)
        # Before: one general line per agent (the fresh notice keeps it).
        self.assertIn(f"SUR: {rebuild.NEW_EXTRA}; 14 decided cards are not reused",
                      run_start.rebuild_lines(scan))
        code, lines, held = self.front_door("yes", "yes", "no")
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        # Now: the exact file, with the blank lines of the approved screen.
        self.assertEqual([
            "",
            FLAG,
            "",
            "  Doc/Questionnaires/Extra.pdf was added.",
            "  Your 20 decided cards were made without this file.",
            "",
            "Continue from subnatid1 with your saved work?",
            "The run checks the decided cards again for free.",
            "",
            PROMPT_ALL + "no",
        ], block(lines))
        self.assertEqual(STOP_LINE, lines[-1])
        self.assertNotIn("no longer loads", "\n".join(lines))

    def test_a_removed_and_a_changed_file_are_named(self):
        self.first_run()
        folder = self.survey / payload_fixtures.MASTER / "Doc" / "Questionnaires"
        (folder / "ISIC Questionnaire.pdf").unlink()
        payload_fixtures._write_pdf(folder / "Labor Form.pdf", title="Changed")
        self.assertIn(
            "SUR: the files in Doc/Questionnaires changed (gone: ISIC "
            "Questionnaire.pdf; changed: Labor Form.pdf); 14 decided cards are "
            "not reused", run_start.rebuild_lines(resume_scan.scan(self.survey)))
        # One file is left, so no questionnaire question comes.
        code, lines, _held = self.front_door("yes", "no")
        self.assertEqual(0, code, "\n".join(lines))
        shown = block(lines)
        self.assertEqual([
            "  Doc/Questionnaires/ISIC Questionnaire.pdf was removed.",
            "  Doc/Questionnaires/Labor Form.pdf was changed.",
            "  Your 20 decided cards were made before these changes.",
        ], shown[3:6])

    def test_a_prep_run_names_its_date_and_its_rows(self):
        self.first_run()
        self.prep_again(rows=5, urban=(1, 2, 1, 1, 2))
        scan = resume_scan.scan(self.survey)
        self.assertIn("SUR: the assembled dataset changed (a new prep run or a "
                      "moved survey folder); 14 decided cards are not reused",
                      run_start.rebuild_lines(scan))
        code, lines, _held = self.front_door("yes", "yes", "no")
        self.assertEqual(0, code, "\n".join(lines))
        shown = block(lines)
        self.assertEqual([
            "  harmonization-prep ran again on 2026-10-14. The assembled "
            "dataset had 4 rows; it now has 5.",
            "  Your 20 decided cards were made on the old data.",
            "",
            "Continue from subnatid1 with your saved work?",
            # The line folds at the line limit of 99 columns.
            "The run checks them again on the new data for free, and shows "
            "again any card whose numbers",
            "change.",
        ], shown[3:9])

    def test_a_code_update_names_the_rules_and_the_old_cards(self):
        with self.old_rules("age"):
            self.first_run()
        scan = resume_scan.scan(self.survey)
        self.assertEqual(["DEM: a code update changed its GLD contracts or "
                          "variables; 6 decided cards are not reused"],
                         run_start.rebuild_lines(scan))
        code, lines, _held = self.front_door("yes", "yes", "no")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([
            "",
            FLAG,
            "",
            "  A code update changed the rules of age.",
            "  1 of your decided cards was made under the old rules.",
            "",
            "Continue from subnatid1 with your saved work?",
            "The run checks the decided cards again for free.",
            'That card keeps its approval, with the note "made under the old '
            'rules".',
            "",
            "Type yes to continue, or fresh to run the DEM agent again "
            "(billable): no",
        ], block(lines))

    def test_several_changes_make_one_flag_block(self):
        with self.old_rules("age"):
            self.first_run()
        rebuild.add_extra(self.survey)
        code, lines, _held = self.front_door("yes", "yes", "no")
        self.assertEqual(0, code, "\n".join(lines))
        shown = block(lines)
        self.assertEqual(1, shown.count(FLAG))
        self.assertEqual([
            "  Doc/Questionnaires/Extra.pdf was added.",
            "  A code update changed the rules of age.",
            "  Your 20 decided cards were made before these changes.",
            "  1 of your decided cards was made under the old rules.",
            "",
        ], shown[3:8])

    def test_no_change_asks_no_resume_question(self):
        # The other direction: a resume with no change.
        self.first_run()
        code, lines, _held = self.front_door("yes", "yes")
        self.assertEqual(2, code, "\n".join(lines))
        self.assertNotIn(FLAG, lines)
        self.assertEqual([], self.start_log())


class TheLabelWordsTests(unittest.TestCase):
    """A change of the reviewed labels names the source variables."""

    def setUp(self):
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant()
        self.case.strip_assembled_work_labels()
        self.workbook = self.case.write_reviewed_workbook()
        self.survey = self.case.survey.resolve()
        builder.build_and_persist_payload(self.survey, section="GEO",
                                          assigned_variables=rebuild.GEO)

    def test_the_label_change_names_its_variable(self):
        scan = resume_scan.scan(self.survey, codes=("GEO",))
        self.assertEqual((), scan.stale_agents())
        # The other direction first: no change gives no change.
        self.assertEqual((), resume_change.detect(self.survey, scan).changes)
        book = openpyxl.load_workbook(self.workbook)
        book[workbook_labels.PROFILE_SHEET].cell(2 + 4, 3).value = \
            "Worked during the reference week"
        book.save(self.workbook)
        book.close()
        scan = resume_scan.scan(self.survey, codes=("GEO",))
        self.assertEqual(["GEO: the reviewed labels changed"],
                         run_start.rebuild_lines(scan))
        changes = resume_change.detect(self.survey, scan)
        self.assertEqual(("labels",), changes.kinds)
        flags, _question, prompt = resume_change.screen_lines(changes)
        self.assertEqual(["The reviewed labels of q_work changed."], flags)
        self.assertEqual("Type yes to continue, or fresh to run the GEO agent "
                         "again (billable): ", prompt)


class TheYesTests(ResumeCase):
    """yes: free rebuild, every decided card kept, no model request."""

    def test_yes_keeps_every_decided_card_with_no_request(self):
        self.first_run()
        before = resume_scan.scan(self.survey)
        decided = {code: before.agent(code).decided for code in ("SUR", "DEM")}
        rebuild.add_extra(self.survey)
        script = rf.RunScript()
        code, lines, held = self.front_door("yes", "yes", "yes", script=script)
        text = "\n".join(lines)
        self.assertEqual((2, []), (code, held), text)
        # No model request: the scripted runner saw no session.
        self.assertEqual([], script.sessions)
        self.assertIn("0 requests, 0 tokens", text)
        self.assertIn("SUR: 14 decided cards kept and checked again for free.", lines)
        self.assertIn("DEM: 6 decided cards kept and checked again for free.", lines)
        # The run goes on from where the person stopped.
        self.assertEqual(["subnatid1"], rf.shown_cards(lines))
        after = resume_scan.scan(self.survey)
        self.assertEqual((), after.stale_agents())
        for agent in ("SUR", "DEM"):
            self.assertEqual(decided[agent], after.agent(agent).decided)
        # A second resume asks no resume question and makes no request.
        script = rf.RunScript()
        code, lines, _held = self.front_door("yes", "yes", script=script)
        self.assertEqual(2, code, "\n".join(lines))
        self.assertNotIn(FLAG, lines)
        self.assertEqual([], script.sessions)

    def test_a_card_whose_numbers_change_shows_again(self):
        self.through_geo()
        self.assertEqual("approve", decision_of(self.work, "urban"))
        self.prep_again(urban=(2, 2, 1, 1))
        script = rf.RunScript()
        code, lines, _held = self.front_door("yes", "yes", "yes", script=script)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertEqual([], script.sessions)
        # subnatid1 keeps its approval; urban shows again with the flag.
        self.assertEqual(["urban"], rf.shown_cards(lines))
        self.assertIn("flag  GEO: 1 decided card shows again: the check on the "
                      "new inputs gave another result.", lines)
        self.assertIn("GEO: 1 decided card kept and checked again for free.", lines)
        # The NOTES of the urban card flag the other numbers.
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        # The note wraps under its first letter, so the words are read with
        # the line breaks joined.
        self.assertIn(f"NOTES * flag {proposal_review.CARRIED_CHANGED}",
                      " ".join(" ".join(lines).split()))
        self.assertEqual("approve", decision_of(self.work, "subnatid1"))
        self.assertIsNone(decision_of(self.work, "urban"))
        self.assertEqual("approve", decision_of(self.work, "age"))

    def test_a_card_under_changed_rules_keeps_its_approval_with_the_note(self):
        with self.old_rules("age"):
            self.first_run()
        script = rf.RunScript()
        code, lines, _held = self.front_door("yes", "yes", "yes", script=script)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertEqual([], script.sessions)
        self.assertIn("DEM: 6 decided cards kept and checked again for free, 1 "
                      "made under the old rules.", lines)
        task = carried(self.work, "age")
        self.assertIs(True, task.get(section_run.OLD_RULES))
        self.assertEqual("approve", decision_of(self.work, "age"))
        # The other direction: a card whose rules did not change has no mark.
        self.assertNotIn(section_run.OLD_RULES, carried(self.work, "male"))


class TheCarryTests(ResumeCase):
    """yes after a whole run and after a switch of run modes (Added
    2026-10-16, check round 1). The "waits for" skip of an automatic card
    names the attempt of its parent, and the carry gives the parent a new
    attempt. An approval of the tier run belongs to the TIER1 agent, and an
    approval of an agent run belongs to the agent."""

    def save_age(self, section: str) -> None:
        """Approve age in a run of ``section`` (as test_tier_rebuild does)."""
        ask, lines, held = self.answers("a")
        result = section_run.run_agent(
            self.survey, section, screen=plan_page.Screen(say=lines.append, ask=ask),
            state=section_run.RunState(), active_variables=("age",),
            runner_factory=rf.RunScript().factory)
        self.assertEqual(("done", []), (result, held), "\n".join(lines))

    def section_door(self, section: str, *answers, script=None):
        """The command with --section ``section`` and typed answers."""
        ask, lines, held = self.answers(*answers)
        factory = rf.refuse if script is None else script.factory
        with mock.patch.object(rebuild.section_session.readiness_chat,
                               "build_runner", side_effect=factory):
            code = rebuild.harmonize.run(
                self.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append,
                after_confirmation=functools.partial(
                    rebuild.harmonize.continue_with_section, section=section),
                section=section)
        return code, lines, held

    def through_unitwage(self) -> dict:
        """A whole run that decides every card before unitwage. The parents
        of the four automatic cards get [k], so each automatic card waits
        for its parent and gets [k]. Returns decisions()."""
        answers = rf.card_answers()
        first = answers[:rf.card_names().index("unitwage")]
        ask, lines, _held = self.answers(*first)
        code = rebuild.survey_run.run(self.survey, say=lines.append, ask=ask,
                                      runner_factory=rf.RunScript().factory)
        self.assertEqual(2, code, "\n".join(lines))
        return self.decisions()

    def decisions(self) -> dict:
        """The decision of the current attempt of each variable, and the
        class of each automatic card whose parent is skipped or unresolved
        (code_cards.automatic_outcome on the current parent attempt)."""
        held = {}
        for folder in sorted((self.work / "variables").iterdir()):
            if (folder / "current.json").is_file():
                held[folder.name] = decision_of(self.work, folder.name)
        # CHANGED (2026-11-12, section 10): the loop reads the parents whose
        # cards come before unitwage. The runs of these tests stop at
        # unitwage, and the cards of the agent Secondary activity come after
        # it, so industrycat10_2 and occup_2 have no decision yet.
        names = rf.card_names()
        for parent, children in rf.schema_catalog.AUTOMATIC_AFTER.items():
            if names.index(parent) > names.index("unitwage"):
                continue
            pointer = json.loads((self.work / "variables" / parent / "current.json")
                                 .read_text(encoding="utf-8"))
            attempt = self.work / pointer["attempt_ref"]
            kind = proposal_review.outcome(attempt)
            self.assertIn(kind, ("skipped", "unresolved"), parent)
            found = section_run.code_cards.ParentState(parent, kind, attempt.name)
            for child in children:
                held[child] = section_run.code_cards.automatic_outcome(
                    self.survey, child, found)
        return held

    def test_with_no_change_the_resume_goes_on_after_the_waits_cards(self):
        before = self.through_unitwage()
        for child in ("educat5", "educat4", "industrycat4", "occup_skill"):
            self.assertEqual("unresolved", before[child], child)
        script = rf.RunScript()
        code, lines, _held = self.front_door("yes", "yes", script=script)
        self.assertEqual((2, []), (code, script.sessions), "\n".join(lines))
        self.assertNotIn(FLAG, lines)
        self.assertEqual(["unitwage"], rf.shown_cards(lines))

    def test_yes_keeps_the_waits_cards_of_a_skipped_parent(self):
        before = self.through_unitwage()
        rebuild.add_extra(self.survey)
        script = rf.RunScript()
        code, lines, held = self.front_door("yes", "yes", "yes", script=script)
        text = "\n".join(lines)
        self.assertEqual((2, []), (code, held), text)
        self.assertIn("Continue from unitwage with your saved work?", lines)
        self.assertEqual([], script.sessions)
        # The run goes on from where the person stopped: no "waits for" card
        # asks again, and every decision stays.
        self.assertEqual(["unitwage"], rf.shown_cards(lines))
        self.assertEqual(before, self.decisions())
        # The copy of the skip names the carried attempt of the parent.
        task = carried(self.work, "educat7")
        self.assertIn(section_run.CARRIED_FROM, task)
        skips = [json.loads(path.read_text(encoding="utf-8")) for path in
                 (self.work / "variables" / "educat5" / "automatic").glob("waits-*/skip.json")]
        self.assertEqual(sorted([task[section_run.CARRIED_FROM], task["attempt_id"]]),
                         sorted(skip["parent_attempt"] for skip in skips))

    def tier_switch(self, change: bool) -> tuple[rf.RunScript, list[str]]:
        """A whole run, an age approval of the tier run, then the whole run
        again with yes (with ``change``, after a new questionnaire file)."""
        self.first_run()
        self.save_age("TIER1")
        self.assertEqual("TIER1", carried(self.work, "age")["section"])
        if change:
            rebuild.add_extra(self.survey)
        script = rf.RunScript()
        answers = ("yes", "yes", "yes") if change else ("yes", "yes")
        code, lines, held = self.front_door(*answers, script=script)
        self.assertEqual((2, []), (code, held), "\n".join(lines))
        return script, lines

    def test_with_no_change_an_approval_of_the_tier_run_stays(self):
        script, lines = self.tier_switch(change=False)
        self.assertEqual(([], ["subnatid1"]), (script.sessions, rf.shown_cards(lines)))
        self.assertEqual("approve", decision_of(self.work, "age"))

    def test_yes_keeps_an_approval_of_the_tier_run(self):
        script, lines = self.tier_switch(change=True)
        self.assertIn(FLAG, lines)
        self.assertEqual([], script.sessions, "\n".join(lines))
        self.assertEqual(["subnatid1"], rf.shown_cards(lines))
        self.assertEqual("approve", decision_of(self.work, "age"))
        task = carried(self.work, "age")
        saved = json.loads((self.work / "variables" / "age" / "attempts"
                            / task[section_run.CARRIED_FROM] / "task.json")
                           .read_text(encoding="utf-8"))
        self.assertEqual(("DEM", "TIER1"), (task["section"], saved["section"]))

    def agent_switch(self, change: bool) -> tuple[rf.RunScript, list[str]]:
        """An age approval of the DEM run, then the tier run with yes (with
        ``change``, after a new questionnaire file)."""
        self.save_age("DEM")
        if change:
            rebuild.add_extra(self.survey)
        script = rf.RunScript()
        answers = ("yes", "yes", "yes") if change else ("yes", "yes")
        _code, lines, _held = self.section_door("TIER1", *answers, script=script)
        return script, lines

    def test_with_no_change_the_tier_run_keeps_an_agent_approval(self):
        script, lines = self.agent_switch(change=False)
        # The first find of the tier run, and no fill.
        self.assertEqual(["section_find_task"], script.kinds(), "\n".join(lines))
        self.assertEqual("approve", decision_of(self.work, "age"))

    def test_yes_keeps_an_approval_of_an_agent_run_in_the_tier_run(self):
        script, lines = self.agent_switch(change=True)
        text = "\n".join(lines)
        self.assertIn(FLAG, lines)
        # The requests of the run with no change: the first find of the tier
        # run, and no fill for age.
        self.assertEqual(["section_find_task"], script.kinds(), text)
        self.assertEqual("approve", decision_of(self.work, "age"))
        task = carried(self.work, "age")
        saved = json.loads((self.work / "variables" / "age" / "attempts"
                            / task[section_run.CARRIED_FROM] / "task.json")
                           .read_text(encoding="utf-8"))
        self.assertEqual(("TIER1", "DEM"), (task["section"], saved["section"]))


class TheFreshTests(ResumeCase):
    """fresh: the rebuild of before, for the stale agents only."""

    def test_fresh_runs_the_stale_agent_only(self):
        with self.old_rules("subnatid1"):
            self.through_geo()
        scan = resume_scan.scan(self.survey)
        self.assertEqual(("GEO",), tuple(item.code for item in scan.stale_agents()))
        script = rf.RunScript()
        code, lines, _held = self.front_door("yes", "yes", "fresh", script=script)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertEqual(["GEO"], script.sections("section_find_task"))
        self.assertEqual(["GEO"], script.sections("section_fill_task"))
        # The billable notice of before.
        self.assertIn("flag  The saved work of 1 agent no longer loads, so its "
                      "find and fill run again (billable):", lines)
        self.assertIn("GEO: a code update changed its GLD contracts or variables; "
                      "2 decided cards are not reused",
                      [line.strip() for line in lines])
        self.assertEqual(["subnatid1"], rf.shown_cards(lines))
        self.assertEqual("approve", decision_of(self.work, "age"))
        # The fresh card is a new model card, not a copy of the saved one.
        self.assertNotIn(section_run.CARRIED_FROM, carried(self.work, "subnatid1"))


class TheStopTests(ResumeCase):
    """Any other answer, an empty line and the end of input stop."""

    def test_every_other_answer_stops_and_keeps_the_saved_work(self):
        self.first_run()
        rebuild.add_extra(self.survey)
        before = rebuild.payload_folders(self.work)
        for answer in ("no", "", "maybe", "yes no", None):
            with self.subTest(answer=answer):
                # CHANGED (2026-10-27, check audit): the questionnaire
                # question keeps its yes for the same files, so each answer
                # starts with no saved yes, and the second "yes" stays the
                # answer of that question. Owner, 2026-10-26: "Stop being so
                # anal".
                run_start.confirmed_path(self.survey).unlink(missing_ok=True)
                answers = ("yes", "yes") if answer is None else ("yes", "yes", answer)
                code, lines, held = self.front_door(*answers)
                self.assertEqual((0, []), (code, held), "\n".join(lines))
                self.assertEqual(STOP_LINE, lines[-1])
                self.assertEqual(before, rebuild.payload_folders(self.work))
        self.assertEqual(["stop"] * 5, [entry["answer"] for entry in self.start_log()])

    def test_the_answers_of_the_parser(self):
        for answer in ("yes", "y", "Yeah", "ok", "yes please"):
            self.assertEqual(run_start.YES, run_start.choice_of(answer))
        for answer in ("fresh", "Fresh", " fresh. "):
            self.assertEqual(run_start.FRESH, run_start.choice_of(answer))
        for answer in ("no", "", "   ", "maybe", "fresh start", None):
            self.assertEqual(run_start.STOP, run_start.choice_of(answer))


class TheRecordTests(ResumeCase):
    """Every answer goes in the start log and in the card log."""

    def test_each_answer_is_recorded_with_its_changes(self):
        self.first_run()
        rebuild.add_extra(self.survey)
        self.front_door("yes", "yes", "no")
        self.front_door("yes", "yes", "yes", script=rf.RunScript())
        entries = self.start_log()
        self.assertEqual(["stop", "yes"], [entry["answer"] for entry in entries])
        first = entries[0]
        self.assertEqual("start_answer", first["kind"])
        self.assertEqual("no", first["typed"])
        # CHANGED (2026-10-26, cards at the end): the first run saves the
        # payloads of all 9 agents before its first card, so the record
        # names all 9 agents. It named ["SUR", "DEM", "GEO"] (here and in
        # the change). The decided count does not change. Owner, 2026-10-26:
        # "all the variable cards would just happen in the end".
        agents = list(schema_catalog.AGENT_CODES)
        self.assertEqual(agents, first["agents"])
        self.assertEqual(20, first["decided"])
        self.assertEqual("subnatid1", first["left_off"])
        self.assertEqual([{"kind": "questionnaires", "agents": agents,
                           "files": [{"path": "Doc/Questionnaires/Extra.pdf",
                                      "change": "added"}]}], first["changes"])
        self.assertIn("Resume question (questionnaires): the answer was stop",
                      (self.work / "start_log.md").read_text(encoding="utf-8"))
        events = self.resume_events()
        self.assertEqual(["stop", "yes"], [event["payload"]["answer"] for event in events])
        for event in events:
            self.assertEqual([], card_log.validate(event))
            self.assertEqual(("person", "subnatid1", "GEO"),
                             (event["actor"], event["variable"], event["agent"]))
            self.assertNotIn("text", event["payload"])

    def test_the_end_of_input_is_recorded_as_a_stop(self):
        self.first_run()
        rebuild.add_extra(self.survey)
        self.front_door("yes", "yes")
        entry, = self.start_log()
        self.assertEqual(("stop", None, "declined"),
                         (entry["answer"], entry.get("typed"), entry["outcome"]))
        event, = self.resume_events()
        self.assertEqual("no answer", event["payload"]["how"])

    def test_the_event_type_is_in_the_writer_and_the_schema(self):
        schema = json.loads(card_log.SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(list(card_log.EVENT_TYPES),
                         schema["properties"]["event"]["enum"])
        self.assertIn("resume_answer", card_log.EVENT_TYPES)

    def test_a_bad_event_is_refused_by_the_schema(self):
        # The other direction: the schema refuses an answer outside the three.
        event = card_log.make_event(
            survey_id="TST", run_id="r", agent="DEM", variable="age",
            event="resume_answer", actor="person",
            payload={"answer": "maybe", "changes": []})
        self.assertTrue(card_log.validate(event))
        self.assertEqual([], card_log.validate({**event, "payload": {
            "answer": "fresh", "changes": []}}))


class TheHelperTests(unittest.TestCase):
    """The words of resume_change on invented records."""

    def test_the_file_words(self):
        def manifest(**files):
            return {"documents": [{"ref": f"S_M/Doc/Questionnaires/{name}",
                                   "sha256": sha * 64} for name, sha in files.items()]}

        before = manifest(**{"a.pdf": "0", "b.pdf": "0"})
        after = manifest(**{"a.pdf": "1", "c.pdf": "0"})
        self.assertEqual((("Doc/Questionnaires/a.pdf", "changed"),
                          ("Doc/Questionnaires/b.pdf", "removed"),
                          ("Doc/Questionnaires/c.pdf", "added")),
                         resume_change.file_changes(before, after))
        # The other direction: the same manifest gives no change.
        self.assertEqual((), resume_change.file_changes(before, before))
        self.assertEqual("other/x.pdf", resume_change.shown_path("other/x.pdf"))

    def test_the_label_names(self):
        def labels(**entries):
            return {"status": "ready", "variables": [
                {"source_dataset": "p.dta", "source_variable": name, "label": text}
                for name, text in entries.items()]}

        self.assertEqual(("q2", "q3"), resume_change.label_names(
            labels(q1="A", q2="B"), labels(q1="A", q2="C", q3="D")))
        self.assertEqual((), resume_change.label_names(labels(q1="A"), labels(q1="A")))

    def test_the_names_text(self):
        self.assertEqual("age", resume_change.names_text(["age"]))
        self.assertEqual("empstat and lstatus",
                         resume_change.names_text(["empstat", "lstatus"]))
        self.assertEqual("a, b and c", resume_change.names_text(["a", "b", "c"]))
        self.assertEqual("a, b and 2 more",
                         resume_change.names_text(["a", "b", "c", "d"], most=2))

    def test_the_count_lines_of_each_kind(self):
        def changes(*items, decided=34, rules=0, approved=0):
            return resume_change.ChangeSet(tuple(items), ("DEM",), decided,
                                           ("empstat", "lstatus") if rules else (),
                                           rules, approved, "int_year")

        added = resume_change.Change("questionnaires", ("DEM",),
                                     (("Doc/Questionnaires/LFS_2024_annex.pdf", "added"),))
        self.assertEqual(["Doc/Questionnaires/LFS_2024_annex.pdf was added.",
                          "Your 34 decided cards were made without this file."],
                         resume_change.screen_lines(changes(added))[0])
        rules = resume_change.Change("code", ("DEM",), ("empstat", "lstatus"))
        flags, question, prompt = resume_change.screen_lines(
            changes(rules, rules=2, approved=2))
        self.assertEqual(["A code update changed the rules of empstat and lstatus.",
                          "2 of your decided cards were made under the old rules."],
                         flags)
        self.assertEqual('Those 2 cards keep their approval, with the note "made '
                         'under the old rules".', question[-1])
        self.assertEqual("Type yes to continue, or fresh to run the DEM agent again "
                         "(billable): ", prompt)
        # The other direction: no decided card gives no count line.
        self.assertEqual(["Doc/Questionnaires/LFS_2024_annex.pdf was added."],
                         resume_change.screen_lines(changes(added, decided=0))[0])
        self.assertEqual(resume_change.FREE_NONE,
                         resume_change.screen_lines(changes(added, decided=0))[1][1])


class TheColorTests(unittest.TestCase):
    """The flag block is yellow; the question and the Type line are cyan."""

    def scan(self):
        stale = SimpleNamespace(text="the files in Doc/Questionnaires changed",
                                cause="questionnaires", detail=None)
        agent = SimpleNamespace(code="DEM", first_stale=lambda: stale,
                                stale_decided=3)
        return SimpleNamespace(stale_agents=lambda: [agent], left_off="male")

    def test_the_styled_screen_has_the_two_colors(self):
        lines: list[str] = []
        screen, shown = styled_screen("no")
        screen.emit = lines.append
        self.assertIsNone(run_start.confirm_rebuild(self.scan(), screen))
        flag = next(line for line in lines if run_start.RESUME_FLAG in line)
        self.assertIn(YELLOW, flag)
        cause = next(line for line in lines if "DEM:" in line)
        self.assertTrue(cause.lstrip().startswith(YELLOW), cause)
        question = next(line for line in lines if "Continue from male" in line)
        self.assertTrue(question.lstrip().startswith(CYAN), question)
        free = next(line for line in lines if "checks the decided cards" in line)
        self.assertNotIn("\x1b[", free)
        self.assertTrue(shown[-1].startswith(CYAN), shown[-1])
        self.assertIn("Type yes to continue, or fresh to run the DEM agent again",
                      shown[-1])
        # The blank lines of the approved screen.
        at = lines.index(flag)
        self.assertEqual("", lines[at - 1])
        self.assertEqual("", lines[at + 1])
        self.assertEqual("", lines[lines.index(question) - 1])

    def test_a_plain_screen_has_no_color(self):
        lines: list[str] = []
        prompts: list[str] = []
        screen = plan_page.Screen(say=lines.append,
                                  ask=lambda prompt: prompts.append(prompt) or "no")
        self.assertIsNone(run_start.confirm_rebuild(self.scan(), screen))
        self.assertFalse([line for line in lines + prompts if "\x1b" in line])
        self.assertEqual([
            "",
            FLAG,
            "",
            "  DEM: the files in Doc/Questionnaires changed.",
            "  Your 3 decided cards were made before these changes.",
            "",
            "Continue from male with your saved work?",
            "The run checks the decided cards again for free.",
            "",
            STOP_LINE,
        ], lines)
        self.assertEqual(["Type yes to continue, or fresh to run the DEM agent "
                          "again (billable): "], prompts)


if __name__ == "__main__":
    unittest.main()
