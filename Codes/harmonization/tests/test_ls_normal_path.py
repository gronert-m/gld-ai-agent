"""The labor-status agent on the normal path (option B, 2026-10-05).

Added (2026-10-05, option B). The owner asked to "move lstatus onto the
normal LS fill with the coming routes", with the go-ahead of 2026-10-05:
"yes, we have to make that fix, add that". The owner's rules for a survey
with no document: "if no questionnaire, then it should imply the route
based on the missing, or near missing responses (bec some people might be
responding by mistake that can be judged by reason) in the variables", and
for the minimum age: "it should still show unresolved, BUT somewhere it
should show the minimum age with non-missing values".

The tests:
- Parity. A run with a questionnaire gives the lstatus card, the rendered
  Stata block and the counts that the code of 7a906b8 gave for the same
  survey and proposal (the golden files lstatus-parity-*). The labor-age
  rule and the provided comparison work as before.
- No document. The LS find is a model find from the column index, the
  minlaborage card takes its value from the data, and the lstatus routes
  come from the data chain with counted steps.
- Saved work of 7a906b8. The rebuild question names LS and counts the
  lstatus approval of the LAB payload, no answer keeps every file, and a
  yes replays the saved extract (no read) and fills the three cards. A
  proposal with no decision or a failed attempt of the LAB payload gets the
  question too (check round 1).
- Stata. Python and Stata give the same lstatus rows for both proposals.

CHANGED (2026-10-05, the minimum ages from the data): with no document, the
minlaborage card is a card from code with the value from the data, and [a]
approves it. It was an unresolved card. Owner, 2026-10-05: "how about the
PART WITH THE minimum age values? like if its not in the quesitonnaire in
one go, we just look at the minimum value where the education or labor
questona are non missing", and the choice "Use the data minimum".

CHANGED (2026-10-08, card no cuts): lstatus-parity-card.txt was made again
once from the parity run. Owner, 2026-10-08, on the mockup of the SOURCE
block: "Yes tahts perfect!", and on the cards: "we don't like
trunctation.... dont put ...". In SOURCE, the three questions (lines 6 to
8) and the kind "provided classification" (line 10) were cut with "...".
Now each question wraps at its words inside the question column and the
kind wraps inside the kind column, so each of these rows takes two lines,
and the page stays on the first line. A diff of the old and the new file
holds only these lines. The card is still the card of 7a906b8 in every
other line, and the rendered block and the counts did not change.

CHANGED (2026-10-08, the GLD column of the route table): the golden file
lstatus-parity-card.txt was made again once from the card of this run. The
route table got the column "GLD lstatus" between the result and the count:
"1 Employed", "2 Unemployed", "3 Not-in-labor force" (on two lines, at the
space) and ". missing" for the rows whose people get no value. A diff of
the old and the new file holds only the seven lines of the route table and
the new continuation line "force". The words and the counts of the rows,
the rendered block and the counts file did not change. Owner, 2026-10-08:
"tehre is the route in numbers, but we need to also show how this maps to
the GLD variable", and "Yes".

CHANGED (2026-11-04, benchmark weights): lstatus-parity-card.txt has one
more line under the rows of NUMBERS: "These shares count rows. Code has no
weighted share for this card." The parity run computes no weighted share
(it has no run context of the benchmarks), so the card says that its shares
count rows (CARD-RULES.md section 2). A diff of the old and the new file
holds only this line. Owner, 2026-11-04: "Yes please do the weights fix adn
the spacing".

CHANGED (2026-11-04, card spacing): lstatus-parity-card.txt was made again
once from the card of the parity run. One blank line comes after the thin
rule of each block, and prose wraps at 72 columns: the WHAT line and the
route 2 of the questionnaire part. A comparison of the words of the old and
the new file, with no blank line and no wrap point, gives the same words.
The rendered block and the counts file did not change. Owner, 2026-11-04:
"Need more white space in that card. Its all packed text."

Every column, code, label and value is invented (ls_fixtures.py). A
scripted runner answers every session. No model call and no network call
happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import ls_fixtures as lf  # noqa: E402
import payload_builder  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import resume_scan  # noqa: E402
import run_fixtures as rf  # noqa: E402
import run_start  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_run  # noqa: E402
import session_limits  # noqa: E402

GOLDEN = HERE / "golden"
LS = ["minlaborage", "lstatus", "icls_v"]


def golden_counts() -> dict:
    # CHANGED (2026-10-27, check audit): the golden file lost the finding
    # ["evidence", "review"], and its checker_status is "pass" (it was
    # "review"), because the checker has no evidence finding now. The card,
    # the block, the diagnostics and the result revision did not change.
    return json.loads((GOLDEN / "lstatus-parity-counts.json").read_text(
        encoding="utf-8"))


class ParityTests(lf.ParityCase):
    """A run with a questionnaire gives the lstatus of 7a906b8."""

    def run_ls(self, script, *answers):
        ask, lines, held = self.answers(*answers)
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        return code, lines, held

    def test_the_card_the_block_and_the_counts_are_those_of_7a906b8(self):
        rf.approve_age(self)
        script = lf.parity_script()
        code, lines, held = self.run_ls(script, "a", "a", "a")
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        # One read and one fill of the three LS variables. The lstatus
        # session of 7a906b8 is gone.
        self.assertEqual(["questionnaire_read_task", "section_fill_task"],
                         script.kinds())
        fill = script.sessions[1]["opening"]
        self.assertEqual(LS, [task["variable"] for task in fill["tasks"]["variables"]])
        self.assertIn("column_index", fill["evidence"])
        attempt = lf.current_attempt(self, "lstatus")
        self.assertEqual(
            (GOLDEN / "lstatus-parity-card.txt").read_text(encoding="utf-8")
            .splitlines(), lf.card_of(lines))
        self.assertEqual(
            (GOLDEN / "lstatus-parity-block.do").read_text(encoding="utf-8"),
            (attempt / review.RENDERED_BLOCK).read_text(encoding="utf-8"))
        counts = lf.counts_of(attempt)
        self.assertEqual(golden_counts(), counts)
        # The labor-age rule and the provided comparison as before.
        self.assertEqual({"rows_set_missing": 1, "status": "applied"},
                         counts["diagnostics"]["labor_age_gate"])
        self.assertIn(["provided_comparison", "pass"], counts["findings"])
        self.assertIn("compared with  nso_status", "\n".join(lines))
        self.assertEqual("approved", review.outcome(attempt))

    def test_another_proposal_gives_another_card_and_block(self):
        # The other direction: the golden comparison sees a change of one
        # route. Route 3 gives 2 here.
        rf.approve_age(self)
        script = lf.parity_script()

        def changed(opening):
            proposal = lf.lstatus_proposal(lf.document_of(opening))
            proposal["construction"]["routes"][2]["assign"]["value"] = 2
            return proposal

        script.proposals["lstatus"] = changed
        code, lines, _held = self.run_ls(script, "a", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        attempt = lf.current_attempt(self, "lstatus")
        self.assertNotEqual(
            (GOLDEN / "lstatus-parity-card.txt").read_text(encoding="utf-8")
            .splitlines(), lf.card_of(lines))
        self.assertNotEqual(
            (GOLDEN / "lstatus-parity-block.do").read_text(encoding="utf-8"),
            (attempt / review.RENDERED_BLOCK).read_text(encoding="utf-8"))
        self.assertNotEqual(golden_counts()["diagnostics"]["route_counts"],
                            lf.counts_of(attempt)["diagnostics"]["route_counts"])


class NoDocumentTests(lf.ParityCase):
    """A survey with no document: the find, the data minimum and the data
    chain."""

    def setUp(self):
        super().setUp()
        for pdf in (self.case.master / "Doc" / "Questionnaires").glob("*.pdf"):
            pdf.unlink()
        script = rf.RunScript()
        script.find = lf.no_document_find
        ask, lines, held = self.answers("a", "k", "k", "k", "k", "k")
        code = section_run.run(self.survey, section="DEM", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        self.assertEqual((0, []), (code, held), "\n".join(lines))

    def run_ls(self, *answers):
        script = lf.no_document_script()
        ask, lines, held = self.answers(*answers)
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        return script, code, lines, held

    def test_the_find_comes_from_the_column_index(self):
        script, code, lines, _held = self.run_ls()
        self.assertEqual(section_run.REVIEW_PENDING, code, "\n".join(lines))
        self.assertEqual(["section_find_task", "section_fill_task"], script.kinds())
        find = script.sessions[0]["opening"]
        self.assertEqual("LS", find["section"])
        self.assertIn("column_index", find)
        self.assertEqual(LS, [entry["variable"] for entry in find["section_brief"]])
        fill = script.sessions[1]["opening"]
        self.assertEqual("data", fill["runtime"]["route_chain"]["source"])
        self.assertIn("column_index", fill["evidence"])

    def test_the_minlaborage_card_takes_the_data_minimum(self):
        # CHANGED (2026-10-05, the minimum ages from the data): this test was
        # test_the_minlaborage_card_is_unresolved_with_the_data_minimum. It
        # asserted "proposal: unresolved", "Unresolved: approval is
        # unavailable", the LOGIC line "no document states a minimum age" and
        # a current proposal with no construction ("Never the value"). Owner,
        # 2026-10-05: "Use the data minimum". Now code writes an attempt with
        # the operation data_minimum from the unresolved proposal of the
        # model, and the card says "from the data". The data minimum lines
        # do not change.
        _script, code, lines, _held = self.run_ls()
        text = "\n".join(lines)
        self.assertEqual(section_run.REVIEW_PENDING, code, text)
        card = text[text.index("Labour (LS) 1/3 - minlaborage"):
                    text.index("minlaborage >")]
        self.assertNotIn("proposal: unresolved", card)
        self.assertNotIn("Unresolved: approval is unavailable", card)
        self.assertIn("from the data: every row gets the youngest approved age with "
                      "an answer to q_work", " ".join(card.split()))
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("* limit   no document states a minimum age", card)
        self.assertIn("youngest age with an answer to q_work: 8", card)
        self.assertIn("three youngest ages: 8 (1 person), 12 (1 person), "
                      "35 (1 person)", card)
        self.assertIn("Ready for your decision", card)
        # The value comes from code: the model proposal stays unresolved,
        # and the code attempt names it.
        attempt = lf.current_attempt(self, "minlaborage")
        proposal = json.loads((attempt / "proposal.json").read_text(encoding="utf-8"))
        self.assertEqual(("proposed", "data_minimum"),
                         (proposal["status"], proposal["construction"]["operation"]))
        task = json.loads((attempt / "task.json").read_text(encoding="utf-8"))
        model = json.loads((attempt.parent / task["model_attempt"] / "proposal.json")
                           .read_text(encoding="utf-8"))
        self.assertEqual(("unresolved", None), (model["status"], model["construction"]))

    def test_the_approved_data_minimum_goes_to_the_labor_age_rule(self):
        # Added (2026-10-05, the minimum ages from the data): [a] approves
        # the data minimum 8, and the labor-age rule reads it. Nobody is
        # younger than 8 here. With the stated 15 of the conversation, 2
        # people are (test_the_lstatus_routes_come_from_the_data_chain).
        _script, code, lines, held = self.run_ls("a", "a", "k")
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        self.assertIn("minlaborage approved", text)
        card = "\n".join(lf.card_of(lines))
        self.assertIn("labor-age rule missing when approved age < minlaborage or "
                      "blank: 0 people", card)
        self.assertEqual("approved", review.outcome(lf.current_attempt(self,
                                                                       "minlaborage")))

    def test_the_lstatus_routes_come_from_the_data_chain(self):
        # [s] on the minlaborage card: the person states 15, then approves
        # it. The lstatus card then runs with the labor-age rule.
        # CHANGED (2026-10-05, the minimum ages from the data): the [s] is
        # now on the card from the data. A stated age wins, as before. The
        # answers and the assertions do not change.
        _script, code, lines, held = self.run_ls(
            "s", "Use 15: the survey design says 15.", "", "a", "a", "k")
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        card = "\n".join(lf.card_of(lines))
        self.assertIn("chain inferred from the data (no questionnaire)", card)
        self.assertIn("Q2 is asked if q_work = 2 (from the data; routes 2, 3)", card)
        self.assertIn("q_work = 1: 0 of 2 answered (0.0%); q_work = 2: 2 of 2 "
                      "answered (100.0%)", card)
        self.assertIn("Q3 is asked if q_search = 1 (from the data; route 2)", card)
        # CHANGED (2026-11-04, card spacing): the flag wraps at 72 columns,
        # so the test reads the words of the card with one space between two
        # words. It read the card text, where "not from a" ended a line.
        # Owner, 2026-11-04: "Need more white space in that card. Its all
        # packed text."
        self.assertIn("Check the chain before you approve: 2 steps come from the "
                      "data, not from a", " ".join(card.split()))
        # CHANGED (2026-10-08, the GLD column of the route table): the row of
        # the labor-age rule shows ". missing" in the GLD column before its
        # count 2. It was "labor-age rule: age < minlaborage or blank       2".
        # Owner, 2026-10-08: "tehre is the route in numbers, but we need to
        # also show how this maps to the GLD variable", and "Yes".
        self.assertRegex(card, r"labor-age rule: age < minlaborage or blank +"
                               r"\. missing +2\n")
        attempt = lf.current_attempt(self, "lstatus")
        result = json.loads((attempt / review.RESULT_RECORD).read_text(
            encoding="utf-8"))
        steps = result["diagnostics"]["chain_steps"]
        self.assertEqual([(2, 1, "Q2", "skip"), (2, 2, "Q3", "skip"),
                          (3, 1, "Q2", "skip")],
                         [(item["route"], item["step"], item["question"],
                           item["status"]) for item in steps])
        self.assertEqual("approved", review.outcome(attempt))

    def test_a_printed_chain_has_no_data_steps(self):
        # The other direction: the parity proposal (a printed chain) on the
        # survey with a questionnaire gives no chain_steps and no chain
        # lines.
        counts = golden_counts()
        self.assertNotIn("chain_steps", counts["diagnostics"])
        card = (GOLDEN / "lstatus-parity-card.txt").read_text(encoding="utf-8")
        self.assertNotIn("steps of the chain", card)
        self.assertNotIn("from the data", card)


class CodebookOnlyTests(lf.ParityCase):
    """A survey whose only document is a codebook (Added 2026-10-07, cost).

    Owner, 2026-10-04: "then if no quesitonnaire, it should just quickly
    inspect the codebook to see if skip patterns are shown and if not, it
    should start looking into the data". The LS run makes no questionnaire
    read: the find works from the column index, and the fill gets the free
    codebook check. The invented codebook PDF prints no skip word."""

    BOOK = "TST_2024_LFS codebook.pdf"

    def setUp(self):
        super().setUp()
        from test_document_access import make_pdf  # noqa: PLC0415

        for pdf in (self.case.master / "Doc" / "Questionnaires").glob("*.pdf"):
            pdf.unlink()
        technical = self.case.master / "Doc" / "Technical"
        technical.mkdir(parents=True, exist_ok=True)
        self.book = make_pdf(technical / self.BOOK, [
            {"lines": ["q_work Worked last week"]},
            {"lines": ["q_search Looked for work"]}])
        script = rf.RunScript()
        script.find = lf.no_document_find
        ask, lines, held = self.answers("a", "k", "k", "k", "k", "k")
        code = section_run.run(self.survey, section="DEM", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        self.assertEqual((0, []), (code, held), "\n".join(lines))

    def run_ls(self):
        script = lf.no_document_script()
        ask, lines, _held = self.answers()
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        return script, code, lines

    def test_a_codebook_gets_no_read_and_the_fill_gets_the_free_check(self):
        script, code, lines = self.run_ls()
        self.assertEqual(section_run.REVIEW_PENDING, code, "\n".join(lines))
        # (C) No questionnaire read: one find from the column index and one
        # fill. Before, the kinds were questionnaire_read_task and
        # section_fill_task.
        self.assertEqual(["section_find_task", "section_fill_task"], script.kinds())
        find = script.sessions[0]["opening"]
        self.assertIn("column_index", find)
        self.assertEqual(LS, [entry["variable"] for entry in find["section_brief"]])
        # The find can still read the codebook when it asks.
        self.assertEqual([self.BOOK], [fact["file"] for fact in find["documents"]])
        payload = payload_builder.load_current_payload(self.survey, section="LS")
        self.assertFalse(qx.extract_path(self.work, payload.revision).exists())
        # The retry question names a find, not a read, for this survey.
        self.assertFalse(resume_scan._route_documents(self.survey, payload))
        # (W) The fill gets the codebook check of code: one search of the
        # PDF, no skip word, so every step comes from the data.
        chain = script.sessions[1]["opening"]["runtime"]["route_chain"]
        self.assertEqual("data", chain["source"])
        self.assertEqual(self.BOOK, chain["codebook"])
        self.assertEqual("the PDF codebook prints no skip word", chain["reason"])

    def test_a_file_that_is_no_codebook_still_gets_the_read(self):
        # The other direction: a Doc/Technical file whose name holds no
        # codebook word may be a questionnaire, so the read runs (lstatus
        # fix A2, F12).
        self.book.rename(self.book.with_name("TST_2024_LFS form.pdf"))
        script = lf.no_document_script()

        def read(opening):
            document = opening["documents"][0]["document_id"]
            return [("read_questionnaire_pages", {"document_id": document,
                                                  "pages": [1]}),
                    ("submit_questionnaire_extract", rf.extract(document))]

        script.read = read
        ask, lines, _held = self.answers()
        section_run.run(self.survey, section="LS", say=lines.append, ask=ask,
                        runner_factory=script.factory)
        self.assertEqual("questionnaire_read_task", script.kinds()[0],
                         "\n".join(lines))
        self.assertNotIn("section_find_task", script.kinds())
        payload = payload_builder.load_current_payload(self.survey, section="LS")
        self.assertTrue(resume_scan._route_documents(self.survey, payload))

    def test_the_resume_scan_saves_no_document_hashes(self):
        # Added (2026-10-08, doc hash once, round 1). The plan page runs the
        # resume scan before the yes, and the scan writes no file. Its
        # document set uses the saved document hashes and saves none.
        import document_access  # noqa: PLC0415
        import progress  # noqa: PLC0415

        self.run_ls()
        payload = payload_builder.load_current_payload(self.survey, section="LS")
        index = self.work / progress.HASHES_NAME
        # The fill saved the hashes.
        self.assertTrue(index.is_file())
        # A new modification time makes the saved row of the codebook old.
        stat = self.book.stat()
        os.utime(self.book, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10 ** 9))
        saved = index.read_bytes()
        document_access.clear_cache()
        self.addCleanup(document_access.clear_cache)
        self.assertFalse(resume_scan._route_documents(self.survey, payload))
        self.assertEqual(saved, index.read_bytes())
        # The other direction: the document set of a fill saves the new
        # time.
        document_access.clear_cache()
        shared, _tasks = payload_builder.load_verified_payload_records(
            payload, ("lstatus",))
        document_access.document_set(self.survey, shared)
        self.assertNotEqual(saved, index.read_bytes())


class ReadWithNoQuestionTests(lf.ParityCase):
    """A read whose extract holds no question (Added 2026-10-07, cost).

    The LS run then makes a read, a model find from the column index and a
    fill (section_run.the_find). The maximum of the run counts all three
    sessions for LS (session_limits.max_requests)."""

    def run_ls(self, extract):
        rf.approve_age(self)
        script = lf.no_document_script()
        script.read = lambda _opening: [("submit_questionnaire_extract", extract)]
        ask, lines, _held = self.answers()
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        return script, code, lines

    def test_the_maximum_counts_the_read_the_find_and_the_fill(self):
        script, code, lines = self.run_ls({"questions": [], "labor_universe": None})
        self.assertEqual(section_run.REVIEW_PENDING, code, "\n".join(lines))
        self.assertEqual(["questionnaire_read_task", "section_find_task",
                          "section_fill_task"], script.kinds())
        ls = next(agent for agent in catalog.AGENTS if agent.code == "LS")
        # CHANGED (2026-10-28, second look): the fill also counts the user
        # lens and one second look with the fill limit (after_fill_requests).
        # The ceilings were the read, the find and the fill only. The
        # sessions of this run do not change, because its scripted runner
        # does not answer the second look (second_look.offered).
        ceilings = (session_limits.MAX_READ_REQUESTS
                    + session_limits.MAX_READ_REQUESTS
                    + session_limits.MAX_FILL_REQUESTS
                    + session_limits.after_fill_requests("LS"))
        self.assertEqual(ceilings, session_limits.max_requests([ls]))
        self.assertEqual(ceilings, session_limits.requests_left([ls], {}, ()))

    def test_an_agent_with_no_extract_find_counts_one_find(self):
        # The other direction: every other agent makes one find and one fill.
        # CHANGED (2026-10-28, second look): and the user lens and the second
        # look after its fill. The sum was the find and the fill only.
        geo = next(agent for agent in catalog.AGENTS if agent.code == "GEO")
        self.assertEqual(session_limits.MAX_READ_REQUESTS
                         + session_limits.MAX_FILL_REQUESTS
                         + session_limits.LENS_REQUESTS
                         + session_limits.MAX_FILL_REQUESTS,
                         session_limits.max_requests([geo]))


class SavedWorkTests(lf.ParityCase):
    """The saved LS work of 7a906b8 (the LAB payload of lstatus)."""

    def setUp(self):
        super().setUp()
        rf.approve_age(self)
        self.old = lf.old_layout(self)

    def scan(self):
        return resume_scan.scan(self.survey, codes=("LS",))

    def run_ls(self, script, rebuild, *answers):
        ask, lines, held = self.answers(*answers)
        code = section_run.run(
            self.survey, section="LS", say=lines.append, ask=ask,
            runner_factory=script.factory if script is not None else rf.refuse,
            start=run_start.StartCheck(rebuild=frozenset(rebuild), scan=self.scan()))
        return code, lines, held

    def test_the_rebuild_question_names_ls_and_its_three_decided_cards(self):
        scan = self.scan()
        agent = scan.agent("LS")
        self.assertEqual([("stale", "code", resume_scan.VARIABLES_CHANGED)],
                         [(item.state, item.cause, item.detail)
                          for item in agent.payloads])
        # minlaborage and icls_v of the old LS payload, and lstatus of the
        # LAB payload.
        self.assertEqual(3, agent.stale_decided)
        self.assertEqual(["LS: a code update changed its GLD contracts or variables "
                          "(the variable list of the agent changed); 3 decided "
                          "cards are not reused"], run_start.rebuild_lines(scan))

    def test_no_yes_keeps_every_file_and_sends_no_request(self):
        # CHANGED (2026-10-27, check audit): the run asks the resume question
        # for LS in place of the stop, and the end of input is the answer
        # stop, so the exit code is 0. It was 1. The property of the test
        # stays: with no yes, every file is kept and no request runs. Owner,
        # 2026-10-26: "Stop being so anal".
        # The question records its answer in the card log and the start log,
        # as at the start of a run, so the comparison leaves those two logs
        # out.
        logs = ("card-log.jsonl", "start_log.jsonl", "start_log.md")

        def saved(files):
            return {name: data for name, data in files.items()
                    if Path(name).name not in logs}

        before = lf.files_of(self.work)
        code, lines, _held = self.run_ls(None, ())
        self.assertEqual(0, code, "\n".join(lines))
        self.assertIn("flag  " + run_start.STOPPED_KEPT, lines)
        self.assertEqual(saved(before), saved(lf.files_of(self.work)))
        self.assertEqual(set(saved(before)), set(saved(lf.files_of(self.work))))

    def test_a_yes_replays_the_saved_extract_and_fills_the_three_cards(self):
        lab_files = {name: data for name, data in lf.files_of(self.work).items()
                     if name.startswith("variables/lstatus/")}
        script = lf.parity_script()
        code, lines, held = self.run_ls(script, ("LS",), "a", "a", "a")
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        # No read: the saved extract of the LAB payload replays for free.
        self.assertEqual(["section_fill_task"], script.kinds())
        fill = script.sessions[0]["opening"]
        self.assertEqual(LS, [task["variable"] for task in fill["tasks"]["variables"]])
        payload = payload_builder.load_current_payload(self.survey, section="LS")
        copied = json.loads(qx.extract_path(self.work, payload.revision)
                            .read_text(encoding="utf-8"))
        self.assertEqual(self.old["lab"].revision, copied[qx.COPIED_FROM])
        saved = json.loads(self.old["extract"].read_text(encoding="utf-8"))
        self.assertEqual(saved["extract"], copied["extract"])
        for variable in LS:
            with self.subTest(variable=variable):
                self.assertEqual("approved", review.outcome(
                    lf.current_attempt(self, variable)))
        # The files of the LAB payload stay as they were.
        after = lf.files_of(self.work)
        for name, data in lab_files.items():
            if "/current.json" in name or "/questionnaire-extracts/" in name \
                    and not name.endswith(f"{payload.revision}.json"):
                continue
            with self.subTest(file=name):
                self.assertEqual(data, after[name])
        self.assertTrue((self.old["lstatus"] / review.APPROVAL_RECORD).is_file())
        # After the rebuild the LS payload is current, so the question does
        # not come again, and the lstatus approval of the LAB payload no
        # longer counts.
        self.assertEqual([], run_start.rebuild_lines(self.scan()))
        self.assertEqual(lab_files[self.old["extract"].relative_to(self.work)
                                   .as_posix()], self.old["extract"].read_bytes())

    def test_changed_questionnaires_run_the_read_again(self):
        # The other direction: the questionnaires of the LAB extract differ,
        # so the extract does not replay and the read runs.
        path = (self.case.master / "Doc" / "Questionnaires" / "Extra.pdf")
        rf.payload_fixtures._write_pdf(path, title="Extra")
        # The new file makes the DEM payload stale too, so age is approved
        # again on the rebuilt DEM payload.
        ask, lines, held = self.answers("a", "k", "k", "k", "k", "k")
        code = section_run.run(
            self.survey, section="DEM", say=lines.append, ask=ask,
            runner_factory=rf.RunScript().factory,
            start=run_start.StartCheck(rebuild=frozenset({"DEM"}), scan=None))
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        script = lf.parity_script()
        code, lines, _held = self.run_ls(script, ("LS",), "a", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["questionnaire_read_task", "section_fill_task"],
                         script.kinds())
        payload = payload_builder.load_current_payload(self.survey, section="LS")
        fresh = json.loads(qx.extract_path(self.work, payload.revision)
                           .read_text(encoding="utf-8"))
        self.assertNotIn(qx.COPIED_FROM, fresh)


class LabOnlyTests(lf.ParityCase):
    """The saved work of the labor-status command of before: the LAB
    payload with its extract and an approved lstatus, and no LS payload."""

    def setUp(self):
        super().setUp()
        rf.approve_age(self)
        self.old = lf.old_layout(self, ls=False)

    def test_the_rebuild_question_names_the_lstatus_approval(self):
        scan = resume_scan.scan(self.survey, codes=("LS",))
        self.assertEqual(["LS: a code update changed its GLD contracts or variables "
                          "(the variable list of the agent changed); 1 decided "
                          "card is not reused"], run_start.rebuild_lines(scan))
        # No yes: the run stops before any request and keeps every file.
        before = lf.files_of(self.work)
        lines: list[str] = []
        screen = section_run.plan_page.Screen(say=lines.append,
                                              ask=lambda _prompt: None)
        self.assertFalse(run_start.confirm_rebuild(scan, screen))
        self.assertIn(run_start.STOPPED_KEPT, "\n".join(lines))
        self.assertEqual(before, lf.files_of(self.work))
        # A yes builds the LS payload; the saved extract replays (no read),
        # and the fill gives the three cards.
        script = lf.parity_script()
        ask, lines, held = self.answers("a", "a", "a")
        code = section_run.run(
            self.survey, section="LS", say=lines.append, ask=ask,
            runner_factory=script.factory,
            start=run_start.StartCheck(rebuild=frozenset({"LS"}), scan=scan))
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        self.assertEqual(["section_fill_task"], script.kinds())
        self.assertEqual([], run_start.rebuild_lines(
            resume_scan.scan(self.survey, codes=("LS",))))

    STALE_LINE = ("LS: a code update changed its GLD contracts or variables "
                  "(the variable list of the agent changed)")

    def test_a_proposal_with_no_decision_gets_the_question(self):
        # Added (2026-10-05, check round 1). A saved lstatus proposal that
        # waits for a decision is saved work too. The brief: "A saved
        # lstatus approval, attempt, extract or find from before this build
        # must replay, or get the rebuild question". It is not a decided
        # card, so the line has no count.
        (self.old["lstatus"] / review.APPROVAL_RECORD).unlink()
        scan = resume_scan.scan(self.survey, codes=("LS",))
        agent = scan.agent("LS")
        self.assertEqual("stale", agent.payloads[0].state)
        self.assertEqual(0, agent.stale_decided)
        self.assertEqual([self.STALE_LINE], run_start.rebuild_lines(scan))
        # No yes: the run stops before any request and keeps every file.
        before = lf.files_of(self.work)
        lines: list[str] = []
        screen = section_run.plan_page.Screen(say=lines.append,
                                              ask=lambda _prompt: None)
        self.assertFalse(run_start.confirm_rebuild(scan, screen))
        self.assertIn(run_start.STOPPED_KEPT, "\n".join(lines))
        self.assertEqual(before, lf.files_of(self.work))
        # A yes builds the LS payload. The saved extract replays (no read),
        # one fill gives the three cards, and the old attempt stays.
        script = lf.parity_script()
        ask, lines, held = self.answers("a", "a", "a")
        code = section_run.run(
            self.survey, section="LS", say=lines.append, ask=ask,
            runner_factory=script.factory,
            start=run_start.StartCheck(rebuild=frozenset({"LS"}), scan=scan))
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        self.assertEqual(["section_fill_task"], script.kinds())
        self.assertTrue((self.old["lstatus"] / "proposal.json").is_file())
        self.assertEqual([], run_start.rebuild_lines(
            resume_scan.scan(self.survey, codes=("LS",))))

    def test_a_failed_attempt_gets_the_question(self):
        # Added (2026-10-05, check round 1). A failed lstatus attempt of the
        # LAB payload (a task record and a failure record, no proposal) is
        # saved work too, so the question comes, with no decided card.
        attempt = self.old["lstatus"]
        for path in attempt.iterdir():
            if path.name != "task.json":
                path.unlink()
        (attempt / "failure.json").write_text(json.dumps({
            "schema_version": "1.0", "status": "failed", "variable": "lstatus",
            "attempt_id": attempt.name, "proposal_saved": False,
            "reason": "The invented agent sent no valid proposal."}),
            encoding="utf-8")
        scan = resume_scan.scan(self.survey, codes=("LS",))
        self.assertEqual("stale", scan.agent("LS").payloads[0].state)
        self.assertEqual(0, scan.agent("LS").stale_decided)
        self.assertEqual([self.STALE_LINE], run_start.rebuild_lines(scan))

    def test_a_survey_with_no_saved_ls_work_gets_no_question(self):
        # The other direction: with no lstatus attempt under the LAB
        # payload, an LS with no payload is a first run, with no question.
        # CHANGED (2026-10-05, check round 1): the test removes the lstatus
        # pointer. It removed the approval only, but a proposal that waits
        # for a decision now gets the question (the test above). The brief:
        # "A saved lstatus approval, attempt, extract or find from before
        # this build must replay, or get the rebuild question". The saved
        # extract of the LAB payload stays: it replays for free, so it needs
        # no question.
        (self.work / "variables" / "lstatus" / "current.json").unlink()
        scan = resume_scan.scan(self.survey, codes=("LS",))
        self.assertEqual("none", scan.agent("LS").payloads[0].state)
        self.assertEqual([], run_start.rebuild_lines(scan))
        script = lf.parity_script()
        ask, lines, held = self.answers("a", "a", "a")
        code = section_run.run(
            self.survey, section="LS", say=lines.append, ask=ask,
            runner_factory=script.factory,
            start=run_start.StartCheck(rebuild=frozenset(), scan=scan))
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        self.assertEqual(["section_fill_task"], script.kinds())

    def test_a_pointer_of_another_revision_gets_no_question(self):
        # Added (2026-10-05, check round 1). The other direction of the
        # attempt check: a pointer that names another revision is not an
        # attempt of the LAB payload, so it gives no question.
        pointer = self.work / "variables" / "lstatus" / "current.json"
        data = json.loads(pointer.read_text(encoding="utf-8"))
        data["payload_revision"] = "0" * 64
        pointer.write_text(json.dumps(data), encoding="utf-8")
        scan = resume_scan.scan(self.survey, codes=("LS",))
        self.assertEqual("none", scan.agent("LS").payloads[0].state)
        self.assertEqual([], run_start.rebuild_lines(scan))


# ---------------------------------------------------------------------------
# Python equals Stata for the lstatus routes
# ---------------------------------------------------------------------------

NAN = float("nan")
COLUMNS = {
    "q_work": [1.0, 2.0, 1.0, 2.0, 2.0, 1.0, NAN, 2.0],
    "q_search": [NAN, 1.0, NAN, 1.0, 2.0, NAN, NAN, 1.0],
    "q_avail": [NAN, 1.0, NAN, 1.0, NAN, NAN, NAN, 2.0],
    "nso_status": [1.0, 2.0, 1.0, 3.0, 3.0, 1.0, NAN, 2.0],
    "age": [12.0, 35.0, 48.0, 8.0, 40.0, 70.0, 30.0, 25.0],
}
APPROVED = {"age": list(COLUMNS["age"]), "minlaborage": [15.0] * 8}


def stata_text(*, wrong: bool = False) -> tuple[list[str], dict, dict]:
    """The do-file of the two lstatus proposals (a printed chain and a data
    chain), the Python rows of each, and the Python rows of each without
    the labor-age rule. ``wrong`` asserts the rows without the rule, so
    Stata must refuse them."""
    from test_geo_stata_parity import assertion_lines, setup_lines  # noqa: PLC0415
    from test_template_adapter import render  # noqa: PLC0415

    types = {name: "numeric" for name in COLUMNS}
    text = ["clear all", "set more off"]
    rows, without = {}, {}
    for name, proposal in (("printed chain", lf.lstatus_proposal("labor-form")),
                           ("data chain", lf.data_chain_proposal())):
        values = executor.execute_lstatus(
            proposal, executor.columns_for_block(COLUMNS, APPROVED),
            approved_columns=APPROVED).result.after["lstatus"]
        pending = executor.execute_lstatus(
            proposal, dict(COLUMNS)).result.after["lstatus"]
        rows[name], without[name] = values, pending
        block = render(proposal, column_types=types,
                       available_columns=set(COLUMNS), labor_age_rule=True)
        text += [f"* case: {name}",
                 *setup_lines({**COLUMNS, "minlaborage": APPROVED["minlaborage"]},
                              {**types, "minlaborage": "numeric"}),
                 block.rstrip("\n"),
                 *assertion_lines("lstatus", pending if wrong else values)]
    return text, rows, without


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class StataTests(unittest.TestCase):
    def test_python_and_stata_give_the_same_lstatus_rows(self):
        from test_run_stata_parity import PASSED, run_stata  # noqa: PLC0415

        text, rows, _without = stata_text()
        # Each proposal gives each code, and the labor-age rule clears the
        # person aged 12 and the person aged 8.
        for name, values in rows.items():
            with self.subTest(case=name):
                self.assertEqual({1, 2, 3}, {value for value in values
                                             if value is not None})
                self.assertEqual([None, None], [values[0], values[3]])
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_python_rows_without_the_labor_age_rule_fail_in_stata(self):
        from test_run_stata_parity import PASSED, run_stata  # noqa: PLC0415

        text, _rows, _without = stata_text(wrong=True)
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertNotIn(f"\n{PASSED}\n", output)
        self.assertIn("assertion is false", output)


class StataTextTests(unittest.TestCase):
    """The do-file of the Stata test, with no Stata: both proposals render,
    and the labor-age rule changes the Python rows."""

    def test_the_rows_differ_without_the_labor_age_rule(self):
        _text, rows, without = stata_text()
        # With the rule both proposals give the same rows: the rule clears
        # the person aged 12 and the person aged 8.
        # CHANGED (2026-11-14, lstatus residual): the last two people have
        # no 1 or 2 and a known age of minlaborage or more, so the residual
        # gives them 3. They were blank.
        expected = [None, 2, 1, None, 3, 1, 3, 3]
        self.assertEqual(expected, rows["printed chain"])
        self.assertEqual(expected, rows["data chain"])
        # Without the rule the person aged 12 keeps 1. The printed scope
        # (age 10 and over) leaves the person aged 8 out, but the data chain
        # has no printed universe, so that person keeps 2.
        self.assertEqual([1, 2, 1, None, 3, 1, None, None], without["printed chain"])
        self.assertEqual([1, 2, 1, 2, 3, 1, None, None], without["data chain"])


if __name__ == "__main__":
    unittest.main()
