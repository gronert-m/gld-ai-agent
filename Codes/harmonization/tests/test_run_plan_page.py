"""The plan page of the whole harmonization run (build B1, spec R8).

Added (2026-09-30, B1 run loop). The owner approved the layout of the page
in the B1 spec: R8 "sure". The golden files tests/golden/run-plan-plain.txt
and run-plan-styled.txt were made once from the page and checked by eye
against the R8 layout. Never change a golden file to make a change pass.

The page imports no model module, opens no network socket and writes no
file. The fixture survey is the plan-page fixture (plan_fixtures.py).

CHANGED (2026-10-01, B2 new constructions): the two goldens changed once, by
the B2 plan (section 3.5, decision B2-D20 and the owner's approval of S1, S2
and S4: "Yes approve"). The counts line names "SUR 6 by model and 8 by
code" and folds between agents, and one dim line for the 4 automatic
variables replaces the words of the B2 waiting list. The new goldens were
made from the page and checked by eye: only these lines differ.

CHANGED (2026-10-01, B2 new constructions, stage 3): the two goldens changed
once more, by the B2 plan (section 4.4, C22). Code sets isic_version and
isco_version, so the counts line names "industry 3 by model and 1 by code"
and "occupation 3 by model and 1 by code". Owner, 2026-09-30: "Yes, a full
match of the codes set isic_version". The model still proposes industrycat10
and occup (the broad map, B2-D10), so they count as model variables. The new
goldens were made from the page and checked by eye: only the lines 9 to 11
(plain) and 11 to 13 (styled) differ.

CHANGED (2026-10-01, B4a item 6): the two goldens changed once more. The
page lists the questionnaires that each find attaches, above the assembled
dataset: one row per file with its pages, and the flag line "3 files and 23
pages go to every find. After yes, a separate question asks you to confirm
them." Owner, 2026-10-01: "if there is multiple questionnaires, we should
flag that in the beginning of harmonization", and "separate prompt". The new
goldens were made with write_golden_files() and checked by eye and by diff:
only the 6 lines of the new block differ (lines 19 to 24 of the plain file
and 21 to 26 of the styled file).

CHANGED (2026-10-01, B4b item 26): the two goldens changed once more. Owner,
2026-10-01: "I think request calls limits are problematic, we should limit
it all to 10." One constant of 10 is now the limit of every model session,
so the maximum of the run is 9 x (10 + 10) + 2 x 10 = 200. The new goldens
were made with write_golden_files() and checked by diff: only "at most 79"
becomes "at most 200" (line 12 of the plain file and line 14 of the styled
file), and the fold does not change.

CHANGED (2026-10-04, build D2a): the two goldens changed once more. Owner,
2026-10-04: "1 2 6 7... I think pretty much they are all important". hsize
is in DEM, and code counts it, so the counts line names "DEM 5 by model and
1 by code"; JOB holds nlfreason, potential_lf and underemployment, so it
names "main job 11"; and the waiting list is empty, so the line "waiting
for build D: 4 variables" is gone. The new goldens were made with
write_golden_files() and checked by diff: only lines 8 and 9 (plain) and 10
and 11 (styled) change, with the new fold, and the waiting line goes.

CHANGED (2026-10-05, option B): the two goldens changed once more. The LS
agent has no lstatus session now: lstatus is in the normal LS fill, and
the LS find comes from the questionnaire read. Owner: "move lstatus onto
the normal LS fill with the coming routes". The maximum of the run is
9 x (10 + 10) = 180. The new goldens were made with write_golden_files()
and checked by diff: only "at most 200" becomes "at most 180" (line 12 of
the plain file and line 14 of the styled file), and the fold does not
change.

CHANGED (2026-10-07, cost): the two goldens changed once more. A
questionnaire read of LS whose extract holds no question is followed by a
model find, so LS counts one more find: 9 x (10 + 10) + 10 = 190. The new
goldens were made with write_golden_files() and checked by diff: only "at
most 180" becomes "at most 190" (line 12 of the plain file and line 14 of
the styled file), and the fold does not change.

CHANGED (2026-10-08, JOB fill of 20): the two goldens changed once more.
Owner, 2026-10-08: "how many variables do we have for JOB? I think we
should also incrase the request there", and the answer "20 for JOB only".
The JOB fill counts 20 requests, so the maximum of the run is 190 + 10 =
200. The new goldens were made with write_golden_files() and checked by
diff: only "at most 190" becomes "at most 200" (line 12 of the plain file
and line 14 of the styled file), and the fold does not change.

The automatic-finalization change adds its repair budget to both goldens
and identifies the existing maximum as harmonization sessions. The diff
was reviewed to keep all other plan rows unchanged.

CHANGED (2026-10-15, reply style): run-plan-styled.txt changed in one
place. The prompt "Type yes to run the 9 agents ..." starts with
"\x1b[36m" (cyan) in place of "\x1b[1m" (bold), the question color of
theme.py. Owner, 2026-10-15: "they should be all consistent". A diff of
the old and the new file holds only that code. run-plan-plain.txt did not
change.

CHANGED (2026-10-20, find limit): the two goldens changed once more. Owner,
2026-10-20: "Set find limit to 200, then tier 1 find should be way more like
200", then "20* and tier 1 200". Each find of an agent and the LS read count
20 requests (session_limits.find_requests), so the maximum of the run is
9 x (20 + 10) + 20 + 10 = 300. The new goldens were made with
write_golden_files() and checked by diff: only "at most 200" becomes "at
most 300" (line 12 of the plain file and line 14 of the styled file), and
the fold does not change.

CHANGED (2026-10-26, cards at the end): the two goldens changed once more.
Owner, 2026-10-26: "So like all section agents would just run all at once
rather than stopping" and "all the variable cards would just happen in the
end". Row 3 has two more dim lines, "the agents run one after the other,
with no stop; all cards" and "come after the last agent", and row 5 says
"show all cards at the end" (it said "show one card per variable"). The new
goldens were made with write_golden_files() and checked by diff: only these
three lines change (lines 14 to 16 of the plain file and lines 16 to 18 of
the styled file). The prompt keeps its words.

CHANGED (2026-10-28, second look): the two goldens changed once more. Owner,
2026-10-28: "Yes, good Lets try to do everything". Row 3 names the draft
results, the user lens and the second look after each fill, and the maximum
is 300 + 9 x 2 + (8 x 10 + 20) = 418 (session_limits.max_requests). The new
goldens were made with write_golden_files() and checked by diff: only the
two lines "each agent: one questionnaire read and one fill; at most 300" and
"requests in all for harmonization sessions" become ten lines (lines 12 to
21 of the plain file and lines 14 to 23 of the styled file). The prompt
keeps its words.

CHANGED (2026-11-12, preamble): the two goldens changed once more. Owner,
2026-11-12: "a stage where it autofills the preamble". The finalization
text of the page (plan_page.EXPORT_PLAN) has one more paragraph, which
names the documents step of the preamble and its 10 requests. The new
goldens were made with write_golden_files() and checked by diff: only the
two lines "Before the draft, one agent fills the preamble of the do-file
from the documents: at most 10" and "billable requests. The run shows the
preamble, and you accept it or change a field." are new (lines 34 and 35 of
the plain file and lines 36 and 37 of the styled file).

CHANGED (2026-11-12, section 10): the two goldens changed once more. Owner,
2026-11-12: "I want another find and fill a section after wage for
secondary activity". The run has 10 agents, so row 3 and the prompt say "10
agents", the counts end with "wage 2," and a new line "secondary activity 11
variables", the maximum is 330 + 10 x 2 + (9 x 10 + 20) = 460, and the page
names 6 automatic variables. The new goldens were made with
write_golden_files() and checked by diff: only these five places change
(lines 7, 11, 21, 26 and 48 of the plain file of before).

CHANGED (2026-11-14, repair question): the two goldens changed once more.
A failed Stata check now asks one question before the billable repair, so
the run page says "Failed checks ask one question before billable code
repair". The words "may start" and "automatically" are gone. The new
goldens were made with write_golden_files() and checked by diff: only the
three wrapped lines of that sentence change (lines 31 to 33 of the plain
file and lines 33 to 35 of the styled file).
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import harmonize  # noqa: E402
import plan_choices  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import schema_catalog  # noqa: E402
import session_limits  # noqa: E402
from test_plan_page import _theme_env, rooted  # noqa: E402

GOLDEN = HERE / "golden"
YELLOW_BILLABLE = "\x1b[33mbillable\x1b[0m"


def page_text(root: Path, survey: Path, schema: Path, form: str, *,
              confirmation_only: bool = False, section: str | None = None,
              whole_run: bool = True) -> tuple[int, str]:
    """The screen of the page and its prompt, answered by the end of input."""
    stream = fx.Capture(tty=form == "styled")
    with mock.patch.dict(os.environ, _theme_env(), clear=True), \
            fx.no_process():
        code = harmonize.run(survey, gld_schema=schema,
                             ask=fx.answering(stream, None), stream=stream,
                             plain=form == "plain", clock=lambda: fx.CLOCK,
                             proposal_only=True,
                             confirmation_only=confirmation_only,
                             section=section, whole_run=whole_run)
    return code, rooted(stream.getvalue(), root)


class RunPlanPageTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.schema = fx.build_schema(self.root)
        self.survey = fx.build_survey(self.root, "prepped")

    def text(self, form="plain", **options) -> str:
        code, text = page_text(self.root, self.survey, self.schema, form,
                               **options)
        self.assertEqual(0, code, text)
        return text

    def plant(self, variable: str) -> None:
        work = Path(plan_choices.plan_file(self.survey)).parent
        pointer = work / "variables" / variable / "current.json"
        pointer.parent.mkdir(parents=True, exist_ok=True)
        pointer.write_text("{}\n", encoding="utf-8")

    def test_the_page_is_the_golden_page_in_both_forms(self):
        for form in ("plain", "styled"):
            with self.subTest(form=form):
                golden = (GOLDEN / f"run-plan-{form}.txt").read_text(encoding="utf-8")
                self.assertEqual(golden, self.text(form))

    def test_the_page_has_the_approved_rows(self):
        lines = self.text().splitlines()
        body = [line.split(" ", 1)[1] if line[:2].isdigit() else line
                for line in lines]
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("3  run 10 agents in order           billable", body)
        # CHANGED (2026-10-01, B2 new constructions): SUR holds 6 model and 8
        # code variables, and the B2 waiting line is gone (B2 plan, section
        # 3.5). B1 had "SUR 6, DEM 5, ..., main job 8," and "waiting for
        # build B2: 12 variables; waiting for build D: 4 variables".
        # CHANGED (2026-10-04, build D2a): "DEM 5 by model and 1 by code" (code
        # counts hsize) and "main job 11", with the new fold. The lines were
        # "     SUR 6 by model and 8 by code, DEM 5, GEO 2, EDU 5," and
        # "     labor status 3, main job 8,". Owner, 2026-10-04: "1 2 6 7".
        self.assertIn("     SUR 6 by model and 8 by code, DEM 5 by model and 1 by code,",
                      body)
        self.assertIn("     GEO 2, EDU 5, labor status 3, main job 11,", body)
        # CHANGED (2026-10-01, B2 new constructions, stage 3): the versions are
        # built by code (B2 plan, section 4.4, C22). Owner: "Yes, a full match
        # of the codes set isic_version". It was "     labor status 3, main job
        # 8, industry 4, occupation 4," and "     wage 2 variables".
        self.assertIn("     industry 3 by model and 1 by code,", body)
        # CHANGED (2026-11-12, section 10): the counts end with the tenth
        # agent on its own line. The line of occupation ended with "wage 2
        # variables".
        self.assertIn("     occupation 3 by model and 1 by code, wage 2,", body)
        self.assertIn("     secondary activity 11 variables", body)
        # CHANGED (2026-10-01, B4b item 26): the maximum was "at most 79". It
        # now comes from max_requests() (200), because one constant of 10 is
        # the limit of every session. Owner, 2026-10-01: "I think request
        # calls limits are problematic, we should limit it all to 10."
        # CHANGED (2026-10-28, second look): row 3 names the draft results,
        # the user lens and the second look after each fill, and the maximum
        # has its own line. The assertion was "     each agent: one
        # questionnaire read and one fill; at most <maximum>". Owner,
        # 2026-10-28: "Yes, good Lets try to do everything".
        self.assertIn("     each agent: one questionnaire read and one fill; after each",
                      body)
        self.assertIn(f"     at most {session_limits.max_requests()} requests in all for "
                      "harmonization sessions", body)
        self.assertIn("     then one second look works again on the variables of that",
                      body)
        # CHANGED (2026-11-12, section 10): 6 automatic variables. It was 4.
        # industrycat4_2 and occup_skill_2 follow their parents.
        self.assertIn("6 automatic variables, by code after their parent", body)
        # CHANGED (2026-10-04, build D2a): the waiting list is empty, so no
        # waiting line shows. It asserted "waiting for build D: 4 variables".
        # Owner, 2026-10-04: "1 2 6 7".
        self.assertNotIn("waiting for build", "\n".join(body))
        self.assertNotIn("build B2", "\n".join(body))
        self.assertIn(YELLOW_BILLABLE, self.text("styled"))

    def test_the_prompt_names_the_run(self):
        text = self.text()
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("Type yes to run the 10 agents in order, start their billable "
                      "sessions when needed, and show one card per variable for "
                      f"{fx.SURVEY}; any other response spawns an agent. ", text)

    def test_the_plan_only_form(self):
        text = self.text(confirmation_only=True)
        self.assertIn("-- planned harmonization run", text)
        self.assertIn("Plan-only mode: yes confirms the assembled dataset and stops. "
                      "No payload or model session starts.", text)
        self.assertIn("Type yes to confirm the assembled dataset and stop before "
                      f"the harmonization run starts for {fx.SURVEY}", text)
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("run 10 agents in order", text)
        self.assertNotIn("automatically creates the draft", text)
        self.assertNotIn("10 extra requests", text)

    def test_new_and_resumed_whole_runs_disclose_finalization_and_repair(self):
        def check(text):
            words = " ".join(word for word in text.split() if word != fx.CLOCK)
            self.assertIn("for harmonization sessions", words)
            for paragraph in plan_page.EXPORT_PLAN:
                self.assertIn(paragraph, words)
            self.assertIn("at most 10 extra requests and 3 repair drafts", words)
            self.assertIn("3 consecutive requests without progress", words)

        check(self.text())
        self.plant("empstat")
        check(self.text())
        import resume_scan
        with mock.patch.object(resume_scan, "scan", side_effect=ValueError("unreadable")):
            check(self.text())

    def test_section_plans_do_not_promise_automatic_finalization(self):
        for resumed in (False, True):
            if resumed:
                self.plant("subnatid1")
            text = self.text(section="GEO", whole_run=False)
            self.assertNotIn("automatically creates the draft", text)
            self.assertNotIn("10 extra requests", text)

    def test_the_resumed_form_shows_the_saved_run(self):
        # CHANGED (2026-10-01, B4a item 1): this test was
        # test_the_resumed_form_is_one_line. It asserted the one line "A saved
        # run exists. yes resumes it. A model request starts only when a
        # variable needs one." Now the page shows the saved run: the planted
        # current.json of empstat makes a resumed run with no saved payload,
        # so every agent is named as having no saved work, and the prompt
        # names the first variable with no decision. Owner, 2026-10-01: "it
        # should ask: continue where you left off at [variable]".
        self.plant("empstat")
        text = self.text()
        self.assertIn("-- the saved run", text)
        # CHANGED (2026-11-12, section 10): the line names SEC too. It ended
        # with "OCC and WAGE."
        self.assertIn("No saved work for SUR, DEM, GEO, EDU, LS, JOB, IND, OCC, "
                      "WAGE and SEC.", text)
        self.assertIn("Continue where you left off at harmonization? Type yes to "
                      f"continue the run for {fx.SURVEY}; any other response "
                      "spawns an agent. ", text)
        self.assertNotIn("A saved run exists", text)
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertNotIn("run 10 agents in order", text)
        # The plan-only form shows the full page, also with a saved run.
        plan_only = self.text(confirmation_only=True)
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("run 10 agents in order", plan_only)
        self.assertNotIn("the saved run", plan_only)
        self.assertNotIn("Continue where you left off", plan_only)

    def test_a_waiting_variable_does_not_make_a_resumed_run(self):
        # The other direction: a saved attempt of a variable that waits for
        # build D is not a saved run of the 9 agents.
        # CHANGED (2026-10-04, build D2a): no variable waits now, so the test
        # plants panel, a deferred variable outside the 9 agents. It planted
        # hsize, which is in DEM now. The meaning stays: a variable outside
        # the agents makes no saved run. Owner, 2026-10-04: "1 2 6 7".
        # CHANGED (2026-10-01, B4a item 1): the assertion was
        # assertNotIn("A saved run exists", text). After item 1 that line
        # never shows, so the test now asserts that the saved-run block and
        # the resume prompt are absent. The meaning stays. Owner,
        # 2026-10-01: "If no previous run, no need to mention anything".
        self.plant("panel")
        text = self.text()
        self.assertNotIn("the saved run", text)
        self.assertNotIn("Continue where you left off", text)
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("run 10 agents in order", text)

    def test_the_counts_and_the_maximum_come_from_the_constants(self):
        # CHANGED (2026-10-01, B4b item 26): the two maxima were the literals
        # "at most 88" and "at most 72". One constant of 10 is now the limit
        # of every session, so the test computes them from max_requests():
        # one more fill request gives 9 more. Owner, 2026-10-01: "I think
        # request calls limits are problematic, we should limit it all to 10."
        # CHANGED (2026-10-08, JOB fill of 20): one more fill request gives 8
        # more, because the JOB fill reads JOB_FILL_REQUESTS (20), not
        # MAX_FILL_REQUESTS. The assertion was before + 9. One more JOB fill
        # request gives 1 more. Owner, 2026-10-08: "how many variables do we have for JOB? I think
        # we should also incrase the request there", and the answer "20 for
        # JOB only".
        # CHANGED (2026-10-28, second look): the second look after each fill
        # has the fill limit of its agent, so one more fill request gives 16
        # more (8 fills and 8 second looks), and one more JOB fill request
        # gives 2 more. The assertions were before + 8 and before + 1.
        before = session_limits.max_requests()
        with mock.patch.object(session_limits, "MAX_FILL_REQUESTS",
                               session_limits.MAX_FILL_REQUESTS + 1):
            text = self.text()
        # CHANGED (2026-11-12, section 10): 18 more. It was 16. The run has 9
        # fills and 9 second looks with the common fill limit now: the agent
        # Secondary activity adds one of each.
        self.assertIn(f"at most {before + 18}", text)
        with mock.patch.object(session_limits, "JOB_FILL_REQUESTS",
                               session_limits.JOB_FILL_REQUESTS + 1):
            text = self.text()
        self.assertIn(f"at most {before + 2}", text)
        # The user lens counts 2 requests after each of the 10 fills.
        # CHANGED (2026-11-12, section 10): 10 more. It was 9, for 9 fills.
        with mock.patch.object(session_limits, "LENS_REQUESTS",
                               session_limits.LENS_REQUESTS + 1):
            text = self.text()
        self.assertIn(f"at most {before + 10}", text)
        agents = tuple(agent for agent in schema_catalog.AGENTS
                       if agent.code != "WAGE")
        with mock.patch.object(schema_catalog, "AGENTS", agents):
            text = self.text()
        # CHANGED (2026-11-12, section 10): 9 agents with no WAGE. It was 8.
        self.assertIn("run 9 agents in order", text)
        self.assertNotIn("wage 2", text)
        self.assertIn(f"at most {session_limits.max_requests(agents)}", text)

    def test_the_code_and_automatic_counts_come_from_the_marks(self):
        # Added (2026-10-01, B2 new constructions): the words come from the
        # marks of the agent table, never from a literal (B2 plan, section
        # 3.4). The real marks give the golden words; other marks give other
        # words.
        self.assertIn("SUR 6 by model and 8 by code", self.text())
        with mock.patch.object(schema_catalog, "CODE_BUILT",
                               schema_catalog.CODE_BUILT[:6]):
            text = self.text()
        self.assertIn("SUR 8 by model and 6 by code", text)
        with mock.patch.object(schema_catalog, "CODE_BUILT", ()):
            text = self.text()
        # CHANGED (2026-10-04, build D2a): code counts hsize (CODE_COUNTED),
        # so DEM names "5 by model and 1 by code". It was "SUR 14, DEM 5".
        # Owner, 2026-10-04: "1 2 6 7".
        self.assertIn("SUR 14, DEM 5 by model and 1 by code", text)
        # Added (2026-10-04, build D2a): the other direction of CODE_COUNTED.
        with mock.patch.object(schema_catalog, "CODE_COUNTED", {}):
            text = self.text()
        self.assertIn("SUR 6 by model and 8 by code, DEM 6,", text)
        after = {"educat7": ("educat5", "educat4")}
        with mock.patch.object(schema_catalog, "AUTOMATIC_AFTER", after):
            text = self.text()
        self.assertIn("2 automatic variables, by code after their parent", text)

    def test_section_ls_adds_missing_age_and_keeps_its_find_and_fill(self):
        text = self.text(section="LS", whole_run=False)
        # CHANGED (2026-10-05, option B): the LS page has the rows of every
        # agent: the find row with the questionnaire read, and the fill row
        # of the three LS variables. The assertion was "fill minlaborage and
        # icls_v billable". The owner asked to "move lstatus onto the normal
        # LS fill with the coming routes".
        lines = [line.split(" ", 1)[1] if line[:2].isdigit() else line
                 for line in text.splitlines()]
        self.assertIn("3  find the LS sources         billable", lines)
        self.assertIn("4  fill the LS variables       billable", lines)
        self.assertIn(plan_page.LS_FIND.format(
            limit=session_limits.MAX_READ_REQUESTS), " ".join(lines))
        self.assertIn("LS variables: minlaborage, lstatus, icls_v.", text)
        # CHANGED (2026-10-01, B4b item 26): the number comes from
        # MAX_FILL_REQUESTS (it was the literal 4). Owner, 2026-10-01: "I
        # think request calls limits are problematic, we should limit it all
        # to 10."
        self.assertIn(f"One session, at most {session_limits.MAX_FILL_REQUESTS} "
                      "requests.", text)
        self.assertIn("First harmonize any missing prerequisites: age.", text)
        self.assertIn("Current approvals are reused.", text)
        self.assertIn("Review follows dependency order.", text)
        self.assertIn("skipped prerequisites leave dependent cards waiting.", text)
        # CHANGED (2026-10-05, option B): the prompt names one LS payload,
        # the read or the find, and the fill. It named "the labor-status
        # payloads" and the lstatus session, which is gone.
        self.assertIn("Type yes to harmonize missing prerequisites, build the LS "
                      "payload, start the billable "
                      "questionnaire read or find and the fill when needed, and "
                      "show the labor-status cards for GEO_2024_LFS", text)
        self.assertNotIn("lstatus session", text)
        # CHANGED (2026-10-05, option B): the other direction. The page of
        # another agent has no LS find row and no labor-age line. The
        # labor-status page of before (no section, not the whole run) is
        # gone: that request shows the run page. The assertions were that
        # the page of before had no fill row and had the line "The labor-age
        # rule waits for reviewed age and minimum labor age."
        geo = self.text(section="GEO", whole_run=False)
        self.assertNotIn(plan_page.LS_AGE_RULE, geo)
        self.assertNotIn("questionnaire read of at most", geo)
        self.assertEqual(self.text(), self.text(whole_run=False))

    def test_section_geo_keeps_its_page(self):
        text = self.text(section="GEO", whole_run=False)
        self.assertIn("find the GEO sources", text)
        self.assertIn("GEO variables: subnatid1, urban.", text)
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertNotIn("run 10 agents", text)

    def test_tier_one_names_its_batch_sessions_limits_and_review_rules(self):
        text = self.text(section="TIER1", whole_run=False)
        words = " ".join(word for word in text.split() if word != fx.CLOCK)
        # CHANGED (2026-10-21, tier 1 in one run): ocusec, whours and
        # wage_no_compen join the priorities and unitwage the supports. The
        # assertion said 13 and 6.
        self.assertIn("One agent for 16 priority variables and 7 supporting fields.", words)
        # CHANGED (2026-10-21, tier 1 in one run): one find, then two fills
        # in the same run. The assertion was "One shared find and one shared
        # fill; each session may use several requests."
        self.assertIn("One shared find, then two fills in one run with no stop; "
                      "each session may use several requests.", words)
        self.assertIn("Fill 1 ends with lstatus and icls_v. Fill 2 is a new "
                      "session for the variables that need lstatus, with the "
                      "drafts of fill 1.", words)
        # CHANGED (2026-10-20, find limit): the tier 1 find has 200 requests
        # (session_limits.TIER1_FIND_REQUESTS), so the two sessions have
        # 200 + 20 = 220. The assertions were "At most 30 requests ..." and
        # "One session, at most 10 requests" (the find line). Owner,
        # 2026-10-20: "20* and tier 1 200".
        # CHANGED (2026-10-21, tier 1 in one run): two fills of 20 give
        # 200 + 20 + 20 = 240 for three sessions, and the fill row names two
        # sessions. The assertions were "At most 220 requests for these two
        # harmonization sessions." and "One session, at most 20 requests.
        # [s] on a card".
        # CHANGED (2026-10-28, second look): and a user lens of 2 requests and
        # a second look of 20 after each fill, 200 + 2 x (20 + 2 + 20) = 284.
        # The assertion was "At most 240 requests for these three
        # harmonization sessions."
        self.assertIn("At most 284 requests for these harmonization sessions: one "
                      "find, two fills, and a user lens and a second look after each "
                      "fill.", words)
        self.assertIn("After each fill, a user lens of at most 2 requests, then one "
                      "second look of at most 20 requests on the variables that it or "
                      "code flags.", words)
        self.assertIn("One session, at most 200 requests, the PDFs attached once.", words)
        self.assertIn("Two sessions, one after the other, at most 20 requests "
                      "each. [s] on a card", words)
        self.assertIn("Priority variables: " + ", ".join(schema_catalog.TIER1_PRIORITY), words)
        self.assertIn("Supporting fields: " + ", ".join(schema_catalog.TIER1_SUPPORT), words)
        self.assertIn("Current approvals and a saved shared find are reused.", words)
        self.assertIn("A dependent result runs only after its prerequisites are approved.", words)
        self.assertIn("skipped prerequisites leave dependent cards waiting.", words)
        # CHANGED (2026-10-21, tier 1 in one run): "one shared find and two
        # fills". The assertion was "... one shared find and fill".
        self.assertIn("Type yes to run tier 1 with one shared find and two fills",
                      words)
        self.assertNotIn("questionnaire read of at most", words)
        self.assertNotIn("automatically creates the draft", words)
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertNotIn("run 10 agents", words)
        # CHANGED (2026-10-20, find limit): 200 + 21 = 221. The assertion
        # was "At most 31 requests". The find part reads its constant too.
        # CHANGED (2026-10-21, tier 1 in one run): two fills of 21 give
        # 200 + 21 + 21 = 242, and 150 + 20 + 20 = 190. The assertions were
        # "At most 221 requests" and "At most 170 requests".
        # CHANGED (2026-10-28, second look): each fill also counts a user lens
        # of 2 and a second look with the fill limit, so two fills of 21 give
        # 200 + 2 x (21 + 2 + 21) = 288, and a find of 150 gives 150 + 2 x
        # (20 + 2 + 20) = 234. The assertions were "At most 242 requests" and
        # "At most 190 requests".
        with mock.patch.object(session_limits, "TIER1_FILL_REQUESTS", 21):
            changed = self.text(section="TIER1", whole_run=False)
        self.assertIn("At most 288 requests", changed)
        with mock.patch.object(session_limits, "TIER1_FIND_REQUESTS", 150):
            changed = " ".join(self.text(section="TIER1", whole_run=False).split())
        self.assertIn("At most 234 requests", changed)
        self.assertIn("One session, at most 150 requests, the PDFs", changed)

    def test_job_plan_discloses_missing_prerequisites_and_normal_approvals(self):
        text = self.text(section="JOB", whole_run=False)
        words = " ".join(word for word in text.split() if word != fx.CLOCK)
        self.assertIn("First harmonize any missing prerequisites: age, minlaborage, "
                      "lstatus, icls_v.", words)
        self.assertIn("Current approvals are reused.", words)
        self.assertIn("Missing prerequisites use their agents' billable find/fill "
                      "sessions and normal review cards.", words)
        self.assertIn("skipped prerequisites leave dependent cards waiting.", words)
        self.assertNotIn("automatically creates the draft", words)

    def test_the_run_page_imports_no_model_module(self):
        names = ("model_adapter", "openai", "wb_auth", "readiness_chat",
                 "section_session", "survey_run")
        held = {name: sys.modules.pop(name) for name in names
                if name in sys.modules}
        try:
            self.text()
            for name in names:
                self.assertNotIn(name, sys.modules)
        finally:
            sys.modules.update(held)


def write_golden_files() -> None:
    """Make the two golden files once. Check each file by eye against the
    R8 layout before it is used."""
    for form in ("plain", "styled"):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            schema = fx.build_schema(root)
            survey = fx.build_survey(root, "prepped")
            _code, text = page_text(root, survey, schema, form)
        (GOLDEN / f"run-plan-{form}.txt").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
