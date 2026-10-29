"""Tests of the find session of a section (B2).

Added (2026-09-30, GEO section run). No model call and no network call
happen: the runners are scripted. Each check is tested in both directions:
it accepts correct work and it refuses a fault.

CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey, so
GEO has two variables. The no_source cases use urban.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import payload_builder  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import section_session  # noqa: E402
import test_section_session as session_tests  # noqa: E402

VALUE_SENTINEL = "PRIVATE_FIND_VALUE_90417"


def submit(find):
    return [(qx.FIND_TOOL, find)]


class SectionFindTests(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.work = self.root / "Work" / "harmonization"

    def build(self, **options):
        return geo.write_geo_payload(self, **options)

    def records(self, build):
        shared, tasks = payload_builder.load_verified_payload_records(
            build, list(geo.GEO))
        return shared, tasks

    def schema(self, tasks):
        return qx.find_schema({name: tasks[name]["output"]["schema"]
                               for name in geo.GEO}, geo.GEO)

    def run_find(self, build, requests, **options):
        runners = []
        find = qx.find_or_load(self.root, build, section="GEO",
                               runner_factory=geo.factory(runners, requests),
                               **options)
        return find, runners

    def test_the_question_shape_is_the_extract_shape(self):
        _shared, tasks = self.records(self.build())
        schema = self.schema(tasks)
        extract = qx.extract_schema(tasks["urban"]["output"]["schema"])
        self.assertEqual(extract["properties"]["questions"]["items"],
                         schema["properties"]["questions"]["items"])
        self.assertEqual(sorted(geo.GEO),
                         sorted(schema["properties"]["shortlist"]["required"]))
        # A section whose output schemas differ in the question shape is
        # refused.
        other = copy.deepcopy(tasks["urban"]["output"]["schema"])
        other["$defs"]["question"]["properties"]["extra"] = {"type": "string"}
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "question shape"):
            qx.find_schema({"subnatid1": tasks["subnatid1"]["output"]["schema"],
                            "urban": other}, ["subnatid1", "urban"])

    def test_the_check_accepts_a_good_find(self):
        shared, tasks = self.records(self.build())
        pages = section_session.questionnaire_page_counts(shared)
        names = [column["variable"] for column in shared["columns"]]
        self.assertEqual([], qx.validate_find(
            geo.good_find(), self.schema(tasks), pages, names, geo.GEO))
        empty = geo.good_find()
        empty["questions"] = []
        for entry in empty["shortlist"].values():
            if "question_ids" in entry:
                entry["question_ids"] = []
        self.assertEqual([], qx.validate_find(
            empty, self.schema(tasks), pages, names, geo.GEO))

    def test_the_check_names_each_fault_without_a_value(self):
        shared, tasks = self.records(self.build())
        pages = section_session.questionnaire_page_counts(shared)
        names = [column["variable"] for column in shared["columns"]]
        schema = self.schema(tasks)

        def check(change):
            find = geo.good_find()
            change(find)
            return qx.validate_find(find, schema, pages, names, geo.GEO)

        cases = [
            (lambda f: f["shortlist"]["urban"]["columns"].append(VALUE_SENTINEL),
             "/shortlist/urban/columns/1 (unknown column)"),
            (lambda f: f["shortlist"]["urban"]["question_ids"].append(
                VALUE_SENTINEL),
             "/shortlist/urban/question_ids/1 (unknown question id)"),
            (lambda f: f["questions"][0].update(document_id=VALUE_SENTINEL),
             "/questions/0/document_id (unknown document id)"),
            (lambda f: f["questions"][1].update(page=3),
             "/questions/1/page (page outside 1-2)"),
            (lambda f: f["shortlist"].pop("subnatid1"),
             "/shortlist (required)"),
            # CHANGED (2026-10-20, find cap): the case lists 26 columns. It
            # listed the 6 GEO columns, one more than the cap of 5 of before.
            # The cap is 25 now (qx.MAX_FIND_COLUMNS), so 6 columns pass;
            # test_find_cap.py tests 6, 25 and 26. Owner, 2026-10-20: "we
            # should raise it to 25 columns for candidates for all".
            (lambda f: f["shortlist"]["urban"].update(
                columns=["Region", "Urban_Rural", "hhid", "pid", "income",
                         "district_name"]
                + [f"invented_{index:02d}" for index in range(1, 21)]),
             "/shortlist/urban/columns (maxItems)"),
            (lambda f: f["questions"][1].update(id="Q10"),
             "/questions/1/id (repeated id)"),
            (lambda f: geo.no_source(f, "urban", VALUE_SENTINEL * 20),
             "/shortlist/urban/reason (maxLength)"),
            (lambda f: f["shortlist"].update({VALUE_SENTINEL: {
                "no_source": True, "reason": "x"}}),
             "/shortlist (additionalProperties)"),
        ]
        for change, location in cases:
            with self.subTest(location=location):
                found = check(change)
                self.assertIn(location, found)
                self.assertNotIn(VALUE_SENTINEL, json.dumps(found))

    def test_a_bad_find_is_sent_again_whole_and_the_good_one_is_saved_once(self):
        build = self.build()
        bad = geo.good_find()
        bad["shortlist"]["urban"]["columns"] = [VALUE_SENTINEL]
        told = []
        find, runners = self.run_find(
            build, [submit(bad), submit(geo.good_find())],
            status=lambda **fields: told.append(fields))
        self.assertEqual(geo.good_find(), find)
        runner = runners[0]
        self.assertEqual(["repair_required", "accepted"],
                         [reply[0]["status"] for reply in runner.replies])
        self.assertEqual(["/shortlist/urban/columns/0 (unknown column)"],
                         runner.replies[0][0]["locations"])
        self.assertIn({"action": "checking the find result"}, told)
        saved = qx.find_path(self.work, "GEO", build.revision)
        record = json.loads(saved.read_text(encoding="utf-8"))
        # CHANGED (2026-10-02, document access): a new find record also
        # holds the value-free ``reads`` summary (spec section 3.8), so the
        # paid THA comparison can measure the reads. Owner, 2026-10-01:
        # "make a decision efficiently how it will send or pick up the
        # information it needs". The attached labor form has 2 pages, and
        # this find read no page.
        # CHANGED (2026-10-04, find variables): a new find record also lists
        # the variables that it covers (``variables``), so saved_find checks
        # it with the schema of these variables. The find of the call covers
        # both GEO variables, because no variable of GEO is built by code.
        # The test adds the key and checks its value; no key leaves.
        self.assertEqual({"schema_version", "section", "agent",
                          "payload_revision", "created_at_utc", "variables",
                          "find", "reads"}, set(record))
        self.assertEqual(list(geo.GEO), record["variables"])
        self.assertEqual({"attached_pages": 2, "pages_read": 0,
                          "pages_read_as_image": 0, "empty_searches": 0},
                         record["reads"])
        self.assertEqual(("GEO", "section-find", build.revision),
                         (record["section"], record["agent"],
                          record["payload_revision"]))
        self.assertNotIn(VALUE_SENTINEL, saved.read_text(encoding="utf-8"))
        # A second call reuses the saved find and builds no runner.
        again = qx.find_or_load(
            self.root, build,
            section="GEO",
            runner_factory=mock.Mock(side_effect=AssertionError("paid")))
        self.assertEqual(find, again)
        self.assertEqual(find, qx.load_saved_find(self.root, build,
                                                  section="GEO"))
        logs = list((self.work / "request-log").glob("*.jsonl"))
        lines = [json.loads(line) for line in
                 logs[0].read_text(encoding="utf-8").splitlines()]
        self.assertEqual(2, len(lines))
        self.assertEqual({("section-find", "GEO", "GEO")},
                         {(line["agent"], line["section"], line["variable"])
                          for line in lines})

    def test_the_find_stops_at_the_request_limit(self):
        # CHANGED (2026-10-01, B4b item 26): renamed from
        # test_the_find_stops_after_three_requests. One constant of 10 is now
        # the limit of every session. Owner, 2026-10-01: "I think request
        # calls limits are problematic, we should limit it all to 10." The
        # two repair cases stay: they stop by the repair rule, not by the
        # limit. The runner limit is MAX_READ_REQUESTS (it was the literal
        # 3), and a third case reaches the limit with progress requests.
        build = self.build()

        def bad(count):
            find = geo.good_find()
            find["shortlist"]["urban"]["columns"] = [
                f"missing_{index}" for index in range(count)]
            return find

        # CHANGED (2026-10-27, check audit): the budget of one submission and
        # two repairs is gone, and so is the cut of the error list to 40.
        # The case "fewer errors each time" asserted that the fourth request
        # never starts and the find gives no valid result. Now the fourth
        # submission is accepted. The same errors three times in a row are
        # no progress, and the find stops. Owner, 2026-10-26: "Stop being so
        # anal."
        runners = []
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "gave no valid result"):
            qx.find_or_load(self.root, build, section="GEO",
                            runner_factory=geo.factory(runners, [
                                submit(bad(2)), submit(bad(2)), submit(bad(2)),
                                submit(bad(2)), submit(geo.good_find())]))
        self.assertEqual(4, runners[0].requests)
        self.assertFalse(qx.find_path(self.work, "GEO",
                                      build.revision).exists())
        # Fewer errors each time, also above 40: every submission is
        # progress, and the fifth one is accepted. Each invented question id
        # of the shortlist is one error.
        # CHANGED (2026-10-27, check audit): the check drops an unknown
        # question id now and keeps the rest of the find (item FD-01, owner:
        # "checks flag, never block"). So each find here also gives subnatid1
        # one invented column, its only column, which the check cannot drop.
        # The find then still asks for the repair, and the counts grow by
        # one. The progress rule that the case tests does not change.
        def unknown_ids(count):
            find = geo.good_find()
            find["shortlist"]["urban"]["question_ids"] = [
                f"QX{index}" for index in range(count)]
            find["shortlist"]["subnatid1"]["columns"] = ["invented_missing"]
            return find

        runners = []
        qx.find_or_load(self.root, build, section="GEO",
                        runner_factory=geo.factory(runners, [
                            submit(unknown_ids(60)), submit(unknown_ids(45)),
                            submit(unknown_ids(41)), submit(unknown_ids(3)),
                            submit(geo.good_find())]))
        self.assertEqual(5, runners[0].requests)
        self.assertEqual(qx.MAX_READ_REQUESTS, runners[0].max_requests)
        self.assertTrue(qx.find_path(self.work, "GEO", build.revision).exists())
        replies = runners[0].replies
        self.assertEqual(61, replies[0][0]["error_count"])
        self.assertEqual(61, len(replies[0][0]["locations"]))
        self.assertEqual(46, replies[1][0]["error_count"])
        # The limit: each request searches a listed file for a new text, so
        # each one is progress, and the find stops at MAX_READ_REQUESTS.
        import openpyxl

        folder = self.root / "Doc" / "Questionnaires"
        book = openpyxl.Workbook()
        book.active["A1"] = "Q12 Is this dwelling in a town?"
        book.save(folder / "roster.xlsx")
        data = (folder / "roster.xlsx").read_bytes()
        shared = geo.geo_shared(self)
        shared["questionnaires"]["files"] = [{
            "id": "roster", "ref": "Doc/Questionnaires/roster.xlsx",
            "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}]
        limit = qx.MAX_READ_REQUESTS
        searches = [[(section_session.FILE_TOOL,
                      {"document_id": "roster", "search": f"Q{index}"})]
                    for index in range(limit + 1)]
        runners = []
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "gave no valid result"):
            qx.find_or_load(self.root, self.build(shared=shared), section="GEO",
                            runner_factory=geo.factory(runners, searches))
        self.assertEqual((limit, limit), (runners[0].requests,
                                          runners[0].max_requests))

    def test_three_requests_with_no_progress_stop_the_find(self):
        build = self.build()
        shared, tasks = self.records(build)
        categories = json.loads(build.categorical_profiles_path.read_text())
        runners = []

        def make(requests):
            return qx.SectionFindSession(
                shared_payload=shared, task_payloads=tasks,
                categorical_profiles=categories,
                questionnaire_paths={"labor-form": self.pdf},
                request_log_path=self.work / "r.jsonl",
                output_root=self.work, attempt_id="find-1",
                variables=geo.GEO,
                runner_factory=geo.factory(runners, requests))

        # An unknown tool fails the call, so the request makes no progress.
        stalled = [("no_such_tool", {})]
        found = make([stalled] * 4)
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "gave no valid result"):
            found.run()
        self.assertEqual(3, runners[-1].requests)
        self.assertEqual(3, found.consecutive_no_progress)
        self.assertTrue(found.should_stop())
        # A repair request is progress, so the count starts again.
        bad = geo.good_find()
        bad["shortlist"]["urban"]["columns"] = ["missing_0", "missing_1"]
        fewer = geo.good_find()
        fewer["shortlist"]["urban"]["columns"] = ["missing_0"]
        found = make([stalled, submit(bad), stalled])
        with self.assertRaises(section_session.SectionSessionError):
            found.run()
        self.assertEqual(1, found.consecutive_no_progress)
        found = make([stalled, stalled, submit(geo.good_find())])
        self.assertEqual(geo.good_find(), found.run())

    def test_the_opening_holds_the_brief_and_the_index_and_no_value(self):
        find, runners = self.run_find(self.build(), [submit(geo.good_find())])
        text = runners[0].texts[0]
        opening = json.loads(text)
        self.assertEqual("section_find_task", opening["message_type"])
        self.assertEqual("section-find", opening["agent"])
        self.assertEqual("GEO", opening["section"])
        brief = {entry["variable"]: entry for entry in opening["section_brief"]}
        self.assertEqual(list(geo.GEO), [entry["variable"]
                                         for entry in opening["section_brief"]])
        self.assertEqual([{"label": "Rural", "value": 0},
                          {"label": "Urban", "value": 1}],
                         brief["urban"]["value_labels"])
        self.assertEqual("string", brief["subnatid1"]["data_type"])
        self.assertIn("recode_or_standardize",
                      brief["urban"]["allowed_strategies"])
        index = opening["column_index"]
        self.assertEqual(6, index["columns_total"])
        rows = {row[0]: row for row in index["rows"]}
        self.assertEqual(["Region", "Region (reviewed)", "byte", 3, True],
                         rows["Region"])
        self.assertEqual(["income", "Monthly income", "double", 90, False],
                         rows["income"])
        self.assertTrue(rows["district_name"][4] is False)
        for word in (geo.CATEGORY_SENTINEL, '"mean"', '"min"', '"max"',
                     str(geo.MEAN_SENTINEL), "Alpha", "20000"):
            self.assertNotIn(word, json.dumps(index))
        self.assertNotIn(geo.CATEGORY_SENTINEL, text)
        self.assertNotIn(str(geo.MEAN_SENTINEL), text)
        self.assertIn('"file":"labor.pdf"', text)

    def test_the_pdfs_attach_once_and_a_file_gets_the_file_tool(self):
        find, runners = self.run_find(self.build(), [submit(geo.good_find())])
        runner = runners[0]
        self.assertEqual(1, len(runner.documents))
        self.assertEqual("labor-form.pdf", runner.documents[0]["filename"])
        # CHANGED (reading by blocks): attached PDFs also have a whole-page escape.
        page_tools = ["search_questionnaire", "read_questionnaire_pages"]
        self.assertEqual([*page_tools, qx.FIND_TOOL],
                         [tool["name"] for tool in runner.tools])
        # A listed file that is not a PDF gets the file tool.
        import openpyxl

        folder = self.root / "Doc" / "Questionnaires"
        book = openpyxl.Workbook()
        book.active["A1"] = "Q12 Is this dwelling in a town?"
        book.save(folder / "roster.xlsx")
        data = (folder / "roster.xlsx").read_bytes()
        shared = geo.geo_shared(self)
        shared["questionnaires"]["files"] = [{
            "id": "roster", "ref": "Doc/Questionnaires/roster.xlsx",
            "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}]
        runners = []
        file_find = geo.good_find()
        qx.find_or_load(self.root, self.build(shared=shared), section="GEO",
                        runner_factory=geo.factory(runners, [
                            [(section_session.FILE_TOOL,
                              {"document_id": "roster"}),
                             (qx.FIND_TOOL, file_find)]]))
        runner = runners[0]
        self.assertEqual([*page_tools, section_session.FILE_TOOL, qx.FIND_TOOL],
                         [tool["name"] for tool in runner.tools])
        self.assertIn("Q12", runner.replies[0][0]["text"])
        self.assertEqual("accepted", runner.replies[0][1]["status"])
        self.assertEqual(1, len(runner.documents))

    def test_a_changed_saved_find_is_refused_without_a_request(self):
        build = self.build()
        find, _runners = self.run_find(build, [submit(geo.good_find())])
        saved = qx.find_path(self.work, "GEO", build.revision)
        record = json.loads(saved.read_text(encoding="utf-8"))
        changes = [
            lambda r: r["find"]["shortlist"]["urban"].update(
                columns=["no_such_column"]),
            lambda r: r.update(payload_revision="b" * 64),
            lambda r: r.update(section="LAB"),
            lambda r: r["find"].pop("questions"),
        ]
        for change in changes:
            with self.subTest(change=change):
                bad = copy.deepcopy(record)
                change(bad)
                saved.write_text(json.dumps(bad), encoding="utf-8")
                paid = mock.Mock(side_effect=AssertionError("paid"))
                # CHANGED (2026-10-27, check audit): the text no longer says
                # "Delete it to run the find again", because the run moves
                # the file into the archive (section_run). Owner, 2026-10-26:
                # "Stop being so anal".
                with self.assertRaisesRegex(qx.SavedFindError,
                                            "The saved section find is not valid"):
                    qx.find_or_load(self.root, build, section="GEO",
                                    runner_factory=paid)
                paid.assert_not_called()
        saved.write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(find, qx.find_or_load(self.root, build, section="GEO"))

    def test_the_find_runs_without_a_questionnaire(self):
        build = self.build(questionnaires=False)
        find = {"questions": [], "shortlist": {
            "subnatid1": {"columns": ["Region"], "question_ids": []},
            "urban": {"no_source": True, "reason": "No column."}}}
        result, runners = self.run_find(build, [submit(find)])
        self.assertEqual(find, result)
        runner = runners[0]
        self.assertEqual([], runner.documents)
        self.assertEqual([qx.FIND_TOOL], [tool["name"] for tool in runner.tools])
        self.assertEqual([], json.loads(runner.texts[0])["questionnaires"])
        # A question that cites a document of no questionnaire is refused.
        cited = copy.deepcopy(find)
        cited["questions"] = [geo.question()]
        shared, tasks = self.records(build)
        self.assertIn("/questions/0/document_id (unknown document id)",
                      qx.validate_find(cited, self.schema(tasks), {},
                                       [c["variable"] for c in shared["columns"]],
                                       geo.GEO))

    def test_the_find_cache_key_names_the_survey_and_the_section(self):
        _find, runners = self.run_find(self.build(), [submit(geo.good_find())])
        self.assertEqual("gld-GEO_2024_LFS-GEO-find", runners[0].cache_key)
        self.assertEqual("gld-GEO_2024_LFS-lstatus",
                         section_session.prompt_cache_key("GEO_2024_LFS",
                                                          "lstatus"))

    def test_a_changed_payload_file_stops_the_find_before_a_request(self):
        for target in ("shared-section.json", "tasks/urban.json",
                       "categorical-profiles.json"):
            for saved in (False, True):
                with self.subTest(target=target, saved=saved):
                    build = self.build()
                    if saved:
                        self.run_find(build, [submit(geo.good_find())])
                    path = build.root / target
                    original = path.read_bytes()
                    path.write_bytes(original.replace(b'"GEO_2024_LFS"',
                                                      b'"GEO_2024_LFX"', 1))
                    self.assertNotEqual(original, path.read_bytes())
                    paid = mock.Mock(side_effect=AssertionError("paid"))
                    with self.assertRaises(section_session.SectionSessionError):
                        qx.find_or_load(self.root, build, section="GEO",
                                        runner_factory=paid)
                    with self.assertRaises(section_session.SectionSessionError):
                        qx.load_saved_find(self.root, build, section="GEO")
                    paid.assert_not_called()
                    path.write_bytes(original)
                    # The unchanged files run the find (or reuse it).
                    result, _runners = self.run_find(
                        build, [submit(geo.good_find())])
                    self.assertEqual(geo.good_find(), result)
                    qx.find_path(self.work, "GEO", build.revision).unlink()
        # A payload of another section is refused.
        build = self.build()
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "another section"):
            qx.find_or_load(self.root, build, section="LAB",
                            runner_factory=mock.Mock(
                                side_effect=AssertionError("paid")))

    def test_the_index_label_is_the_reviewed_label(self):
        shared = geo.geo_shared(self)
        categories = geo.geo_categories()
        index = qx.column_index(shared, categories)
        rows = {row[0]: row for row in index["rows"]}
        self.assertEqual("Region (reviewed)", rows["Region"][1])
        self.assertEqual("Type of settlement", rows["Urban_Rural"][1])
        # Without an effective label, the source label shows.
        del shared["columns"][3]["effective_variable_label"]
        rows = {row[0]: row for row in qx.column_index(shared, categories)["rows"]}
        self.assertEqual("Type of settlement", rows["Urban_Rural"][1])
        # A column with labels only in its categorical profile has labels.
        shared["columns"][3]["value_label_name"] = ""
        rows = {row[0]: row for row in qx.column_index(shared, categories)["rows"]}
        self.assertTrue(rows["Urban_Rural"][4])
        categories["columns"][2]["values"] = [
            dict(value, effective_value_label="")
            for value in categories["columns"][2]["values"]]
        rows = {row[0]: row for row in qx.column_index(shared, categories)["rows"]}
        self.assertFalse(rows["Urban_Rural"][4])



class FixedValueFindEntryTests(unittest.TestCase):
    """Added (2026-09-30, B1 run loop, R9): a variable whose output schema
    allows fixed_value_or_metadata may have a find entry with question ids
    and no column. Spec R9: "Then ed_mod_age, minlaborage, icls_v and the
    version constants do not get a false "no source" card."
    """

    PAGES = {"labor-form": 2}
    COLUMNS = ["Region", "Age"]

    @staticmethod
    def output(variable):
        root = payload_builder.schema_catalog.ROOT / "output schema"
        return json.loads((root / f"output_{variable}.json").read_text())

    def check(self, shortlist):
        variables = list(shortlist)
        schema = qx.find_schema({name: self.output(name) for name in variables},
                                variables)
        find = {"questions": [geo.question("Q10", 1), geo.question("Q11", 2)],
                "shortlist": shortlist}
        return qx.validate_find(find, schema, self.PAGES, self.COLUMNS, variables)

    def test_the_fixed_value_branch_is_only_for_variables_that_allow_it(self):
        for variable in ("minlaborage", "ed_mod_age", "icls_v", "isic_version",
                         "isco_version"):
            with self.subTest(variable=variable):
                self.assertTrue(qx.allows_fixed_value(self.output(variable)))
        for variable in ("subnatid1", "urban", "lstatus", "empstat"):
            with self.subTest(variable=variable):
                self.assertFalse(qx.allows_fixed_value(self.output(variable)))
        # The GEO find schema keeps its two branches, so a saved GEO find
        # stays valid.
        schema = qx.find_schema({name: self.output(name) for name in geo.GEO}, geo.GEO)
        for name in geo.GEO:
            self.assertEqual(2, len(schema["properties"]["shortlist"]["properties"]
                                    [name]["oneOf"]))

    def test_a_fixed_value_entry_passes_for_minlaborage_and_ed_mod_age(self):
        self.assertEqual([], self.check({
            "minlaborage": {"columns": [], "question_ids": ["Q10"]},
            "ed_mod_age": {"columns": [], "question_ids": ["Q11"]},
        }))
        # The column entry of before still passes for the same variables.
        self.assertEqual([], self.check({
            "minlaborage": {"columns": ["Age"], "question_ids": []},
            "ed_mod_age": {"no_source": True, "reason": "No column."},
        }))

    def test_the_same_entry_fails_for_subnatid1(self):
        found = self.check({"subnatid1": {"columns": [], "question_ids": ["Q10"]}})
        self.assertEqual(["/shortlist/subnatid1/columns (minItems)"], found)

    def test_an_entry_with_no_column_and_no_question_fails_for_minlaborage(self):
        found = self.check({"minlaborage": {"columns": [], "question_ids": []}})
        self.assertEqual(["/shortlist/minlaborage/question_ids (minItems)"], found)
        # An unknown question id is named, as for a column entry.
        found = self.check({"minlaborage": {"columns": [], "question_ids": ["Q99"]}})
        self.assertEqual(["/shortlist/minlaborage/question_ids/0 (unknown question id)"],
                         found)

    def test_the_trim_keeps_the_questions_of_a_fixed_value_entry(self):
        shared = {"columns": [{"variable": "Region"}, {"variable": "Age"}]}
        find = {"questions": [geo.question("Q10", 1), geo.question("Q11", 2)],
                "shortlist": {"minlaborage": {"columns": [], "question_ids": ["Q11"]}}}
        evidence = section_session.trim_evidence(shared, {"columns": []}, find,
                                                 ["minlaborage"])
        self.assertEqual("columns shown: 0 of 2", evidence["columns_shown"])
        self.assertEqual([], evidence["columns"])
        self.assertEqual(["Q11"], [question["id"] for question in evidence["questions"]])

    def test_the_find_prompt_explains_the_fixed_value_entry(self):
        prompt = qx.FIND_PROMPT.read_text(encoding="utf-8")
        self.assertIn("When the variable takes a fixed value", prompt)
        self.assertIn("send an empty `columns`", prompt)


if __name__ == "__main__":
    unittest.main()
