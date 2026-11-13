"""No silent rebuild: the causes, the scan and the rebuild question (B4a item 3).

Added (2026-10-01, B4a item 3). Owner (the investigation fix 3, approved
with "yes approve"): "when a saved payload no longer loads (a code update,
a new file in Doc/Questionnaires, a new prep run), the run names the agent
and the cause before any paid find", and "asks for a typed yes". The
approved default: "no carry-over of approvals after a code update".

The fixtures are the synthetic approved assembly of test_payload_builder
and the whole-run fixture of run_fixtures. Every name, value and label is
invented. No model call and no network call happen. Each rule is tested in
both directions.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import openpyxl  # noqa: E402

import harmonize  # noqa: E402
import payload_builder as builder  # noqa: E402
import plan_page  # noqa: E402
import questionnaire_extract  # noqa: E402
import resume_scan  # noqa: E402
import run_fixtures as rf  # noqa: E402
import run_start  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import survey_run  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
import test_period_key as period  # noqa: E402
import workbook_labels  # noqa: E402

EXTRA = "Extra.pdf"
NEW_EXTRA = "the files in Doc/Questionnaires changed (new: Extra.pdf)"
GEO = ("subnatid1", "urban")


def plant_run_survey(case: payload_fixtures.PayloadBuilderTests, **options) -> None:
    """The fixture of rf.RunCase: the invented Region and Urban_Rural."""
    case.plant(
        extra_columns={"Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1],
                       **options.pop("extra_columns", {})},
        extra_labels={"Region": "Region of residence",
                      "Urban_Rural": "Type of settlement"},
        extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                            "Urban_Rural": {1: "Urban", 2: "Rural"}},
        **options)


def add_extra(survey: Path, name: str = EXTRA) -> Path:
    """A new questionnaire PDF with its own bytes (a title), so it is no
    copy of the two fixture PDFs."""
    path = survey / payload_fixtures.MASTER / "Doc" / "Questionnaires" / name
    payload_fixtures._write_pdf(path, title=name)
    return path


def payload_folders(work: Path) -> int:
    folder = work / "payloads"
    return len([item for item in folder.iterdir() if item.is_dir()]) \
        if folder.is_dir() else 0


class TheCausesTests(unittest.TestCase):
    """5.1 test 1: each refusal of a saved payload names its cause."""

    def setUp(self) -> None:
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.survey = self.case.survey.resolve()
        self.folder = self.case.master / "Doc" / "Questionnaires"

    def geo(self) -> builder.PayloadBuild:
        return builder.build_and_persist_payload(
            self.survey, section="GEO", assigned_variables=GEO)

    def refusal(self, section: str = "GEO") -> builder.PayloadBuildError:
        with self.assertRaises(builder.PayloadBuildError) as caught:
            builder.load_current_payload(self.survey, section=section)
        return caught.exception

    def test_a_new_questionnaire_names_the_file(self) -> None:
        plant_run_survey(self.case)
        built = self.geo()
        # The other direction: before the change the payload loads.
        self.assertEqual(built.revision, builder.load_current_payload(
            self.survey, section="GEO").revision)
        add_extra(self.survey)
        error = self.refusal()
        self.assertEqual("questionnaires", error.cause)
        self.assertEqual("new: Extra.pdf", error.detail)
        self.assertTrue(str(error).startswith(
            "The questionnaire set changed after this payload."))
        self.assertEqual(NEW_EXTRA, resume_scan.cause_text(error.cause, error.detail))

    def test_a_gone_and_a_changed_questionnaire_are_named(self) -> None:
        plant_run_survey(self.case)
        self.geo()
        (self.folder / "ISIC Questionnaire.pdf").unlink()
        payload_fixtures._write_pdf(self.folder / "Labor Form.pdf", title="Changed")
        error = self.refusal()
        self.assertEqual("questionnaires", error.cause)
        self.assertEqual("gone: ISIC Questionnaire.pdf; changed: Labor Form.pdf",
                         error.detail)

    def test_the_detail_names_three_files_at_most_in_each_part(self) -> None:
        def manifest(*names, sha="0"):
            return {"documents": [{"ref": f"M/Doc/Questionnaires/{name}",
                                   "sha256": sha * 64} for name in names]}

        before = manifest("a.pdf")
        after = manifest("a.pdf", "b.pdf", "c.pdf", "d.pdf", "e.pdf", "f.pdf")
        self.assertEqual("new: b.pdf, c.pdf, d.pdf and 2 more",
                         builder.questionnaire_change(before, after))
        self.assertEqual("gone: b.pdf, c.pdf, d.pdf and 2 more",
                         builder.questionnaire_change(after, before))
        # The other direction: equal manifests give no detail.
        self.assertEqual("", builder.questionnaire_change(after, after))
        self.assertEqual("changed: a.pdf", builder.questionnaire_change(
            before, manifest("a.pdf", sha="1")))

    def test_a_changed_contract_is_a_code_update(self) -> None:
        plant_run_survey(self.case)
        self.geo()
        real = builder._fingerprint
        repo = builder.REPO.resolve()

        def changed(path):
            size, digest = real(path)
            try:
                Path(path).resolve().relative_to(repo)
            except ValueError:
                return size, digest
            return size, "f" * 64

        with mock.patch.object(builder, "_fingerprint", side_effect=changed):
            error = self.refusal()
        self.assertEqual("code", error.cause)
        self.assertEqual("a code update changed its GLD contracts or variables",
                         resume_scan.cause_text(error.cause, error.detail))

    def test_a_rewritten_assembly_plan_is_the_assembly(self) -> None:
        plant_run_survey(self.case)
        self.geo()
        plan = self.case.prep / "assembly-plan.json"
        held = json.loads(plan.read_text(encoding="utf-8"))
        # The same plan in other bytes: its sha256 is in the input revision.
        plan.write_text(json.dumps(held, indent=3) + "\n", encoding="utf-8")
        error = self.refusal()
        self.assertEqual("assembly", error.cause)

    def test_changed_reviewed_labels_are_the_labels(self) -> None:
        self.case.plant()
        self.case.strip_assembled_work_labels()
        workbook = self.case.write_reviewed_workbook()
        self.case.build()
        book = openpyxl.load_workbook(workbook)
        book[workbook_labels.PROFILE_SHEET].cell(2 + 4, 3).value = \
            "Worked during the reference week"
        book.save(workbook)
        book.close()
        error = self.refusal("LAB")
        self.assertEqual("labels", error.cause)

    def test_changed_period_keys_are_prep(self) -> None:
        self.case.plant(row_key=period.KEY, extra_columns={"quarter": period.QUARTERS})
        builder.build_and_persist_payload(
            self.survey, section="SUR", assigned_variables=("wave",))
        (self.case.prep / builder.PREP_FINDINGS).write_text(
            json.dumps({"survey": "TST", "datasets": [period.master()]}),
            encoding="utf-8")
        error = self.refusal("SUR")
        self.assertEqual("prep", error.cause)

    def test_a_crosswalk_candidate_is_the_payload_format(self) -> None:
        self.case.plant()
        real = builder._shared_payload

        def with_candidate(**kwargs):
            shared = real(**kwargs)
            shared["crosswalk_candidates"] = [{
                "id": "crosswalk-industry-codes-0123456789ab",
                "ref": f"{payload_fixtures.MASTER}/Data/Stata/industry_codes.dta",
                "sha256": "0" * 64, "size": 1, "semantic_role": "industry-lookup",
                "assembly_use": "merge", "status": "unapproved_candidate"}]
            return shared

        with mock.patch.object(builder, "_shared_payload", side_effect=with_candidate):
            self.case.build()
        error = self.refusal("LAB")
        self.assertEqual("format", error.cause)

    def test_a_saved_file_that_fails_its_schema_is_the_payload_format(self) -> None:
        plant_run_survey(self.case)
        built = self.geo()
        pointer = built.root.parent / builder.current_name("GEO")
        manifest_path = built.root / builder.MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["an_old_key"] = 1
        data = builder._json_bytes(manifest)
        manifest_path.write_bytes(data)
        current = json.loads(pointer.read_text(encoding="utf-8"))
        current["manifest_sha256"] = builder._sha256(data)
        pointer.write_text(json.dumps(current), encoding="utf-8")
        error = self.refusal()
        self.assertEqual("format", error.cause)

    def test_another_refusal_has_no_cause_and_reads_as_other(self) -> None:
        plant_run_survey(self.case)
        built = self.geo()
        with built.categorical_profiles_path.open("ab") as handle:
            handle.write(b" ")
        error = self.refusal()
        self.assertIsNone(error.cause)
        self.assertEqual(resume_scan.CAUSES["other"],
                         resume_scan.cause_text(error.cause, error.detail))
        self.assertEqual(resume_scan.CAUSES["other"],
                         resume_scan.cause_text("not-a-cause"))


class PayloadStatusTests(unittest.TestCase):
    """5.1 test 2: none, current and stale."""

    def setUp(self) -> None:
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        plant_run_survey(self.case)
        self.survey = self.case.survey.resolve()

    def test_none_current_and_stale(self) -> None:
        self.assertEqual("none", resume_scan.payload_status(
            self.survey, "GEO", variables=GEO).state)
        built = builder.build_and_persist_payload(
            self.survey, section="GEO", assigned_variables=GEO)
        found = resume_scan.payload_status(self.survey, "GEO", variables=GEO)
        self.assertEqual(("current", built.revision), (found.state, found.revision))
        add_extra(self.survey)
        found = resume_scan.payload_status(self.survey, "GEO", variables=GEO)
        self.assertEqual(("stale", "questionnaires", "new: Extra.pdf", built.revision),
                         (found.state, found.cause, found.detail, found.revision))

    def test_other_tasks_make_a_payload_stale(self) -> None:
        builder.build_and_persist_payload(
            self.survey, section="GEO", assigned_variables=("subnatid1",))
        found = resume_scan.payload_status(self.survey, "GEO", variables=GEO)
        self.assertEqual(("stale", "code", resume_scan.VARIABLES_CHANGED),
                         (found.state, found.cause, found.detail))
        # The order counts, as in section_run (CHECKER K3).
        builder.build_and_persist_payload(
            self.survey, section="GEO", assigned_variables=("urban", "subnatid1"))
        self.assertEqual("stale", resume_scan.payload_status(
            self.survey, "GEO", variables=GEO).state)
        builder.build_and_persist_payload(
            self.survey, section="GEO", assigned_variables=GEO)
        self.assertEqual("current", resume_scan.payload_status(
            self.survey, "GEO", variables=GEO).state)

    def test_a_lab_payload_without_lstatus_is_stale(self) -> None:
        builder.build_and_persist_payload(
            self.survey, section="LAB", assigned_variables=("age",))
        found = resume_scan.payload_status(self.survey, "LAB", needs="lstatus")
        self.assertEqual(("stale", "code"), (found.state, found.cause))
        self.case.build()
        self.assertEqual("current", resume_scan.payload_status(
            self.survey, "LAB", needs="lstatus").state)


class DriftTests(unittest.TestCase):
    """5.1 test 3: the scan copies two rules of model modules."""

    def test_the_payload_variables_are_those_of_the_run(self) -> None:
        for agent in schema_catalog.AGENTS:
            with self.subTest(agent=agent.code):
                self.assertEqual(section_run.payload_variables(agent.code),
                                 resume_scan.payload_variables(agent.code))

    def test_the_find_and_extract_paths_are_those_of_the_run(self) -> None:
        root = Path("/work")
        revision = "a" * 64
        for code in schema_catalog.AGENT_CODES:
            with self.subTest(code=code):
                self.assertEqual(questionnaire_extract.find_path(root, code, revision),
                                 resume_scan.find_path(root, code, revision))
        self.assertEqual(questionnaire_extract.extract_path(root, revision),
                         resume_scan.extract_path(root, revision))


class PausedRunCase(rf.RunCase):
    """A whole run that pauses at the subnatid1 card: SUR and DEM are
    decided, GEO has its find and its fill, and the later agents never
    ran."""

    def first_run(self) -> None:
        answers = rf.card_answers()
        first = answers[:rf.card_names().index("subnatid1")]
        ask, lines, _held = self.answers(*first)
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=rf.RunScript().factory)
        self.assertEqual(2, code, "\n".join(lines))

    def front_door(self, *answers, script=None):
        ask, lines, held = self.answers(*answers)
        factory = rf.refuse if script is None else script.factory
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=factory):
            code = harmonize.run(
                self.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append, after_confirmation=harmonize.continue_with_run,
                whole_run=True)
        return code, lines, held

    def owner_file(self) -> None:
        folder = self.survey / payload_fixtures.MASTER / "Doc" / "Questionnaires"
        (folder / "~$x.docx").write_bytes(b"lock")


class TheScanTests(PausedRunCase):
    """5.1 test 4: the scan decides as the run decides."""

    def test_the_scan_of_a_paused_run(self) -> None:
        self.first_run()
        scan = resume_scan.scan(self.survey)
        self.assertEqual("subnatid1", scan.left_off)
        self.assertFalse(scan.all_decided)
        self.assertEqual((), scan.stale_agents())
        sur, dem, geo = (scan.agent(code) for code in ("SUR", "DEM", "GEO"))
        self.assertEqual(schema_catalog.agent_variables("SUR"), sur.decided)
        self.assertEqual(schema_catalog.agent_variables("DEM"), dem.decided)
        self.assertEqual((), geo.decided)
        self.assertTrue(sur.saved_find and dem.saved_find and geo.saved_find)
        # CHANGED (2026-10-26, cards at the end): the first run made the
        # finds and the fills of all 9 agents before its first card, so the
        # six later agents have a saved payload and a saved find too, and
        # each open card holds its saved fill (filled). The assertions were
        # no saved payload and no saved find for the six. Owner, 2026-10-26:
        # "all the variable cards would just happen in the end".
        self.assertEqual(schema_catalog.agent_variables("GEO"), geo.filled)
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        for code in ("EDU", "LS", "JOB", "IND", "OCC", "WAGE", "SEC"):
            with self.subTest(code=code):
                self.assertTrue(scan.agent(code).saved)
                self.assertTrue(scan.agent(code).saved_find)
                self.assertEqual((), scan.agent(code).decided)
                self.assertEqual(schema_catalog.agent_variables(code),
                                 scan.agent(code).filled)
        # The section scan reads one agent only.
        self.assertEqual(("GEO",), tuple(
            item.code for item in resume_scan.scan(self.survey, codes=("GEO",)).agents))

    def test_a_stale_payload_reuses_no_decision(self) -> None:
        self.first_run()
        add_extra(self.survey)
        scan = resume_scan.scan(self.survey)
        # CHANGED (2026-10-26, cards at the end): all 9 agents have a saved
        # payload after the first run, so all 9 are stale. It was ("SUR",
        # "DEM", "GEO"). The decided counts below do not change.
        self.assertEqual(schema_catalog.AGENT_CODES,
                         tuple(item.code for item in scan.stale_agents()))
        sur = scan.agent("SUR")
        self.assertEqual((), sur.decided)
        self.assertEqual(len(schema_catalog.agent_variables("SUR")), sur.stale_decided)
        # CHANGED (2026-10-04, build D2a): DEM has 6 cards, with hsize after
        # age. It had 5. Owner, 2026-10-04: "1 2 6 7".
        self.assertEqual(6, scan.agent("DEM").stale_decided)
        self.assertEqual(0, scan.agent("GEO").stale_decided)
        self.assertFalse(sur.saved_find)
        self.assertEqual("harmonization", scan.left_off)

    def test_a_dataset_that_cannot_be_confirmed_makes_each_pointer_stale(self) -> None:
        self.first_run()
        # CHANGED (2026-10-26, cards at the end): the first run saves a
        # payload for all 9 agents, so all 9 are stale, and the other
        # direction uses the tier 1 run, which has no pointer. The
        # assertions were the stale agents ("SUR", "DEM", "GEO") and no
        # saved EDU.
        self.case.dataset.unlink()
        scan = resume_scan.scan(self.survey)
        self.assertEqual(schema_catalog.AGENT_CODES,
                         tuple(item.code for item in scan.stale_agents()))
        self.assertEqual("assembly", scan.agent("SUR").first_stale().cause)
        # The other direction: an agent with no pointer stays "none".
        self.assertFalse(resume_scan.scan(self.survey, codes=("TIER1",))
                         .agent("TIER1").saved)


class TheRebuildQuestionTests(PausedRunCase):
    """5.2 tests 1 to 5: the question, yes, no stale payload, an owner file
    and the safety net."""

    LEAD = ("The saved work of 3 agents no longer loads, so their find and "
            "fill run again (billable):")

    def test_the_question_names_each_stale_agent_and_no_stops(self) -> None:
        self.first_run()
        before = payload_folders(self.work)
        add_extra(self.survey)
        # CHECKER (K6): "yes" to the page, "yes" to the questionnaire
        # question (3 files with Extra.pdf), "no" to the rebuild question.
        code, lines, held = self.front_door("yes", "yes", "no")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # CHANGED (2026-10-27, check audit): the prompt names the answer
        # "leave out <file name>". It was "Type yes to use all 3 files; any
        # other answer stops the run. " Owner, 2026-10-26: "Stop being so
        # anal".
        self.assertIn(run_start.QUESTIONNAIRE_PROMPT.format(count=3) + "yes", lines)
        # CHANGED (2026-10-16, resume change): the resume question names the
        # new file and the 20 decided cards (SUR 14, DEM 6) in one flag block.
        # It named each stale agent with the general cause, "SUR: the files
        # in Doc/Questionnaires changed (new: Extra.pdf); 14 decided cards
        # are not reused", and asked "Type yes to rebuild and run them
        # again". Owner, 2026-10-15: "mention what file changed exactly...
        # should we still continue from where we left off?". Those general
        # lines are the billable notice of the answer fresh now
        # (rebuild_lines, checked below and in test_resume_change.py).
        self.assertNotIn("flag  " + self.LEAD, lines)
        self.assertIn("flag  " + run_start.RESUME_FLAG, lines)
        self.assertIn("  Doc/Questionnaires/Extra.pdf was added.", lines)
        self.assertIn("  Your 20 decided cards were made without this file.", lines)
        self.assertIn("Type yes to continue, or fresh to run the finds and fills "
                      "again (billable): no", lines)
        scan = resume_scan.scan(self.survey)
        # CHANGED (2026-10-04, build D2a): DEM has 6 cards, with hsize after
        # age. It had 5. Owner, 2026-10-04: "1 2 6 7".
        # CHANGED (2026-10-26, cards at the end): the six later agents have a
        # saved payload now, so they are named too, each with no decided
        # card. The list ended with "GEO: ...". Owner, 2026-10-26: "all the
        # variable cards would just happen in the end".
        self.assertEqual([f"SUR: {NEW_EXTRA}; 14 decided cards are not reused",
                          f"DEM: {NEW_EXTRA}; 6 decided cards are not reused",
                          f"GEO: {NEW_EXTRA}",
                          *(f"{code}: {NEW_EXTRA}"
                            # CHANGED (2026-11-12, section 10): the agent
                            # Secondary activity (SEC) comes last, after WAGE.
                            # The list ended with WAGE.
                            for code in ("EDU", "LS", "JOB", "IND", "OCC", "WAGE", "SEC"))],
                         run_start.rebuild_lines(scan))
        self.assertEqual("flag  " + run_start.STOPPED_KEPT, lines[-1])
        self.assertEqual(before, payload_folders(self.work))

    def test_the_end_of_input_stops_too(self) -> None:
        self.first_run()
        add_extra(self.survey)
        code, lines, _held = self.front_door("yes", "yes")
        self.assertEqual(0, code)
        self.assertEqual("flag  " + run_start.STOPPED_KEPT, lines[-1])

    def test_yes_rebuilds_and_runs_the_finds_again(self) -> None:
        # CHANGED (2026-10-16, resume change): the answer is "fresh". A yes
        # now keeps the saved work with no find and no fill
        # (test_resume_change.py, TheYesTests). The rebuild of before, with its
        # paid finds and fills, is the answer fresh. Owner, 2026-10-15: "should
        # we still continue from where we left off?".
        self.first_run()
        sur_before = json.loads((self.work / "payloads" / "current-SUR.json")
                                .read_text(encoding="utf-8"))["revision"]
        add_extra(self.survey)
        script = rf.RunScript()
        # The first SUR card gets the end of input, so the run pauses there.
        code, lines, _held = self.front_door("yes", "yes", "fresh", script=script)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        # CHANGED (2026-10-26, cards at the end): the finds of every agent
        # run again before the first SUR card, because fresh rebuilds the 9
        # stale agents and the fills come first. The assertion was ["SUR"].
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        self.assertEqual(["SUR", "DEM", "GEO", "EDU", "JOB", "IND", "OCC", "WAGE", "SEC"],
                         script.sections("section_find_task"))
        self.assertEqual(1, script.kinds().count("questionnaire_read_task"))
        sur_after = json.loads((self.work / "payloads" / "current-SUR.json")
                               .read_text(encoding="utf-8"))["revision"]
        self.assertNotEqual(sur_before, sur_after)
        self.assertNotIn("stopped loading", text)

    def test_no_stale_payload_asks_no_rebuild_question(self) -> None:
        self.first_run()
        code, lines, held = self.front_door("yes", "yes")
        text = "\n".join(lines)
        # The run goes on to the subnatid1 card, which gets the end of input.
        self.assertEqual(2, code, text)
        self.assertEqual([], held)
        self.assertNotIn(run_start.REBUILD_PROMPT, text)
        self.assertNotIn("no longer loads", text)

    def test_an_owner_file_gives_no_stale_payload(self) -> None:
        self.first_run()
        self.owner_file()
        code, lines, _held = self.front_door("yes", "yes")
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertNotIn(run_start.REBUILD_PROMPT, text)
        self.assertIn("Type yes to use all 2 files", text)

    def test_a_default_copy_name_gives_no_stale_payload(self) -> None:
        """Added (2026-10-01, B4a round 1). A Windows copy of a questionnaire
        ("X - Copy.pdf" sorts before "X.pdf") leaves every saved payload
        current: the run asks no rebuild question and names the copy as the
        copy."""
        self.first_run()
        folder = self.survey / payload_fixtures.MASTER / "Doc" / "Questionnaires"
        shutil.copyfile(folder / "Labor Form.pdf", folder / "Labor Form - Copy.pdf")
        self.assertEqual((), resume_scan.scan(self.survey).stale_agents())
        code, lines, _held = self.front_door("yes", "yes")
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertNotIn(run_start.REBUILD_PROMPT, text)
        self.assertNotIn("no longer loads", text)
        self.assertIn("Type yes to use all 2 files", text)
        self.assertIn("attached once: Labor Form - Copy.pdf is a copy of "
                      "Labor Form.pdf (same bytes)", text)

    def test_the_safety_net_stops_a_payload_that_stops_loading(self) -> None:
        # CHANGED (2026-10-27, check audit): the payload that stops loading
        # during the run gets the resume question, in place of the stop. The
        # end of input is the answer stop, so the run stops with the saved
        # work kept and the return value STOPPED (the command gives exit 0
        # and no do-file step). The test asserted exit 1 and the stop line
        # REBUILD_MIDRUN. The property stays: with no yes, nothing is
        # rebuilt and no paid step runs. Owner, 2026-10-26: "Stop being so
        # anal".
        self.first_run()
        before = payload_folders(self.work)
        add_extra(self.survey)
        ask, lines, _held = self.answers()
        code = survey_run.run(
            self.survey, say=lines.append, ask=ask, runner_factory=rf.refuse,
            start=run_start.StartCheck(rebuild=frozenset(), scan=None))
        text = "\n".join(lines)
        self.assertEqual(survey_run.STOPPED, code, text)
        self.assertIn(section_run.MIDRUN_FLAG.format(code="SUR", cause=NEW_EXTRA),
                      " ".join(text.split()))
        self.assertIn(run_start.REBUILD_PROMPT, text)
        self.assertIn("flag  " + run_start.STOPPED_KEPT, lines)
        self.assertNotIn("FAIL", text)
        self.assertEqual(before, payload_folders(self.work))
        # The other direction: a direct call (no start check) rebuilds with
        # no message, and the SUR find runs again.
        script = rf.RunScript()
        ask, lines, _held = self.answers()
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertNotIn("stopped loading", text)
        # CHANGED (2026-10-26, cards at the end): every agent is rebuilt and
        # runs its find before the first card. The assertion was ["SUR"].
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        self.assertEqual(["SUR", "DEM", "GEO", "EDU", "JOB", "IND", "OCC", "WAGE", "SEC"],
                         script.sections("section_find_task"))

    def test_an_agent_named_at_the_start_is_rebuilt(self) -> None:
        # The other direction of the safety net: the agent in the set of the
        # start check is rebuilt with no stop.
        self.first_run()
        add_extra(self.survey)
        script = rf.RunScript()
        ask, lines, _held = self.answers()
        code = survey_run.run(
            self.survey, say=lines.append, ask=ask, runner_factory=script.factory,
            start=run_start.StartCheck(rebuild=frozenset({"SUR"}), scan=None))
        # CHANGED (2026-10-26, cards at the end): the fills of the next agents
        # come before the first SUR card, so the stale DEM payload, which is
        # not in the set, stops the run (the safety net) after the SUR find.
        # The assertion was exit 2 at the first SUR card. The rule stays:
        # SUR, in the set, is rebuilt with no stop, and its find runs.
        text = "\n".join(lines)
        # CHANGED (2026-10-27, check audit): the stale DEM payload gets the
        # resume question, and the end of input stops the run with the
        # return value STOPPED. The test asserted exit 1 and the stop line
        # of DEM. Owner, 2026-10-26: "Stop being so anal".
        self.assertEqual(survey_run.STOPPED, code, text)
        flat = " ".join(text.split())
        self.assertNotIn(section_run.MIDRUN_FLAG.format(code="SUR", cause=NEW_EXTRA),
                         flat)
        self.assertIn(section_run.MIDRUN_FLAG.format(code="DEM", cause=NEW_EXTRA),
                      flat)
        self.assertEqual(["SUR"], script.sections("section_find_task"))

    def test_a_yes_during_the_run_keeps_the_saved_work(self) -> None:
        """Added (2026-10-27, check audit). A yes to the resume question
        during the run keeps the saved work of the stale agent for free (the
        carry), and the run goes on. Owner, 2026-10-26: "Stop being so
        anal"."""
        self.first_run()
        add_extra(self.survey)
        script = rf.RunScript()
        # CHANGED (2026-10-28, the resume question): one yes covers every
        # stale agent of the run, so the run asks once. The test gave one
        # yes for each agent ("yes" times 9), and the question came for each
        # stale agent.
        ask, lines, _held = self.answers("yes")
        code = survey_run.run(
            self.survey, say=lines.append, ask=ask, runner_factory=script.factory,
            start=run_start.StartCheck(rebuild=frozenset(), scan=resume_scan.scan(
                self.survey)))
        text = "\n".join(lines)
        flat = " ".join(text.split())
        self.assertIn(code, (0, 2), text)
        self.assertIn(section_run.MIDRUN_FLAG.format(code="SUR", cause=NEW_EXTRA), flat)
        self.assertNotIn("FAIL", text)
        # The saved SUR find and fills are kept, so no SUR find runs again.
        self.assertNotIn("SUR", script.sections("section_find_task"))
        self.assertIn("SUR: ", text)
        # (C) The question comes once. (W) DEM, the next stale agent, keeps
        # its saved work with the dim line of the yes and no find.
        self.assertEqual(1, text.count(run_start.REBUILD_PROMPT), text)
        self.assertIn(section_run.MIDRUN_FLAG.format(code="DEM", cause=NEW_EXTRA), flat)
        self.assertIn(section_run.MIDRUN_COVERED.format(code="DEM"), flat)
        self.assertNotIn("DEM", script.sections("section_find_task"))
        self.assertEqual([], script.sections("section_find_task"))

    def test_fresh_during_the_run_rebuilds_the_agent(self) -> None:
        """Added (2026-10-27, check audit). The answer fresh rebuilds the
        stale agent, and its find runs again (billable, after the answer)."""
        self.first_run()
        add_extra(self.survey)
        script = rf.RunScript()
        ask, lines, _held = self.answers("fresh")
        code = survey_run.run(
            self.survey, say=lines.append, ask=ask, runner_factory=script.factory,
            start=run_start.StartCheck(rebuild=frozenset(), scan=resume_scan.scan(
                self.survey)))
        text = "\n".join(lines)
        self.assertIn("SUR", script.sections("section_find_task"), text)
        # The next stale agent (DEM) gets its own question, and the end of
        # input stops the run there.
        self.assertIn(section_run.MIDRUN_FLAG.format(code="DEM", cause=NEW_EXTRA),
                      " ".join(text.split()))
        self.assertEqual(survey_run.STOPPED, code, text)

    def command(self, ask, lines, *, status=None):
        """The ordinary command after the yes (harmonize.continue_with_run),
        with a start check that names no agent, a runner that refuses every
        request, and a do-file step that only records its call. With
        ``status``, the whole run is not called and gives that value."""
        screen = plan_page.Screen(say=lines.append, ask=ask)
        exports: list[str] = []

        def export(_survey, _screen, **_options):
            exports.append("export")
            return 0

        start = run_start.StartCheck(rebuild=frozenset(), scan=None)
        whole = (mock.patch.object(survey_run, "run", return_value=status)
                 if status is not None
                 else mock.patch.object(section_session.readiness_chat,
                                        "build_runner", side_effect=rf.refuse))
        with mock.patch.object(run_start, "check", return_value=start), whole, \
                mock.patch.object(harmonize, "export_command", side_effect=export):
            code = harmonize.continue_with_run(self.survey, screen, None)
        return code, exports

    def test_a_stop_during_the_run_starts_no_do_file_step(self) -> None:
        """Added (2026-10-27, check audit). The answer stop to the resume
        question during the run stops the ordinary command: exit 0, the line
        of the kept work, and no do-file step. Before the question, this
        place stopped the run with exit 1 and no do-file step. Owner,
        2026-10-26: "Stop being so anal"."""
        self.first_run()
        before = payload_folders(self.work)
        add_extra(self.survey)
        ask, lines, _held = self.answers()
        code, exports = self.command(ask, lines)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], exports, text)
        self.assertIn("flag  " + run_start.STOPPED_KEPT, lines)
        self.assertNotIn("You have reached the last GLD variable.", text)
        self.assertNotIn("FAIL", text)
        self.assertEqual(before, payload_folders(self.work))

    def test_only_a_run_that_ends_starts_the_do_file_step(self) -> None:
        """Added (2026-10-27, check audit). The other direction: a whole
        run that ends (0) still starts the do-file step after the line of
        the last variable. A stop (STOPPED) gives exit 0 with no do-file
        step, and a safe failure (1) keeps its exit code with no do-file
        step."""
        for status, code_after, export_count in (
                (0, 0, 1), (survey_run.STOPPED, 0, 0), (1, 1, 0)):
            with self.subTest(status=status):
                ask, lines, _held = self.answers()
                code, exports = self.command(ask, lines, status=status)
                text = "\n".join(lines)
                self.assertEqual(code_after, code, text)
                self.assertEqual(export_count, len(exports), text)
                self.assertEqual(
                    bool(export_count),
                    "You have reached the last GLD variable." in text)


class TheOldLayoutTests(unittest.TestCase):
    """The saved payloads of LS before option B: the LS payload with
    minlaborage and icls_v, and the LAB payload of lstatus.

    CHANGED (2026-10-05, option B): this class was TheRouteTests, "5.2 test 6:
    the LAB payload of the LS route". Its tests checked that a stale LAB
    payload stopped the run without a yes (lstatus_pilot._load_or_build_
    payload) and that the section run stopped at the route payload. lstatus
    is a task of the LS payload now, and the run no longer builds or loads
    the LAB payload. The new tests check the same rule for the saved work of
    before: the LS payload of before is stale ("the variable list of the
    agent changed"), the run stops without a yes and rebuilds nothing, and
    the LAB pointer stays as it was. The lstatus review (2026-10-04), option
    B: "with no migration, each survey with saved LS work pays one LS
    rebuild". The approved default of B4a: "no carry-over of approvals after
    a code update"."""

    def setUp(self) -> None:
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        plant_run_survey(self.case)
        self.survey = self.case.survey.resolve()
        # The layout of 7a906b8: LAB holds lstatus, LS holds the two others.
        self.lab = self.case.build()
        self.ls = builder.build_and_persist_payload(
            self.survey, section="LS", assigned_variables=("minlaborage", "icls_v"))

    def test_the_ls_payload_of_before_is_stale_with_its_cause(self) -> None:
        found = resume_scan.payload_status(
            self.survey, "LS", variables=resume_scan.payload_variables("LS"))
        self.assertEqual(("stale", "code", resume_scan.VARIABLES_CHANGED),
                         (found.state, found.cause, found.detail))
        # The other direction: an LS payload with the three variables is
        # current.
        builder.build_and_persist_payload(
            self.survey, section="LS",
            assigned_variables=("minlaborage", "lstatus", "icls_v"))
        self.assertEqual("current", resume_scan.payload_status(
            self.survey, "LS", variables=resume_scan.payload_variables("LS")).state)

    def test_the_section_run_stops_at_the_ls_payload_of_before(self) -> None:
        lines: list[str] = []
        code = section_run.run(
            self.survey, section="LS", say=lines.append, ask=lambda _prompt: None,
            runner_factory=rf.refuse,
            start=run_start.StartCheck(rebuild=frozenset(), scan=None))
        text = "\n".join(lines)
        # CHANGED (2026-10-27, check audit): the run asks the resume question
        # for LS in place of the stop, and the end of input is the answer
        # stop: exit 0 with the line of the kept work. The test asserted
        # exit 1 and the stop line REBUILD_MIDRUN. The property stays:
        # nothing is rebuilt with no yes. Owner, 2026-10-26: "Stop being so
        # anal".
        self.assertEqual(0, code, text)
        self.assertIn(section_run.MIDRUN_FLAG.format(
            code="LS", cause=resume_scan.cause_text(
                "code", resume_scan.VARIABLES_CHANGED)), " ".join(text.split()))
        self.assertIn("flag  " + run_start.STOPPED_KEPT, lines)
        # Nothing was rebuilt: both pointers name their old revisions.
        work = self.ls.root.parent
        self.assertEqual(self.lab.revision, json.loads(
            (work / "current.json").read_text(encoding="utf-8"))["revision"])
        self.assertEqual(self.ls.revision, json.loads(
            (work / "current-LS.json").read_text(encoding="utf-8"))["revision"])
        # The other direction: with the yes the LS payload is rebuilt with
        # the three variables, and the LAB pointer still does not change.
        rebuilt = section_run._load_or_build_payload(
            self.survey, section="LS", rebuild=frozenset({"LS"}))
        self.assertEqual(("minlaborage", "lstatus", "icls_v"),
                         tuple(rebuilt.task_paths))
        self.assertEqual(self.lab.revision, json.loads(
            (work / "current.json").read_text(encoding="utf-8"))["revision"])


if __name__ == "__main__":
    unittest.main()
