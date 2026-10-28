"""Tests of the layout part of the find and the extract, and of the prompts.

Added (2026-10-01, B4a items 8 and 12). Owner, 2026-10-01: "shouldnt find
agent, once seeing that, just do an extract of that as well, i mean the excel
file?" and "Yes!". SPEC.md item 8: "When the find or the questionnaire read
meets a sheet or a document that lists variables (a data layout or a
codebook), it also records the relevant variables: the name, the label, the
codes and their labels, the file and the sheet or page. This part sits next
to the questions in its result. The trim passes these variables to the
fill, as it passes the questions." Item 12: "The prompts tell the agent to
work from the extract first, and to open a file only for something that the
extract does not hold."

Every survey, workbook, variable name, label and code in here is invented.
No model call and no network call happen. Each rule is tested in both
directions.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import run_common  # noqa: E402
import payload_builder  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_file_reads as files  # noqa: E402
import test_questionnaire_extract as extract_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402
from test_checker_layer import proposal, result  # noqa: E402

PROMPTS = HERE.parent / "prompts"
# Invented words that must never reach an error location.
NAME_SENTINEL = "PRIVATE_LAYOUT_NAME_6612"
LABEL_SENTINEL = "PRIVATE_LAYOUT_LABEL_6613"
SHEETS = {"layout": ("Record1", "Data Layout", "Rec'3")}


def workbook_item(name="vRec007", sheet="Record1") -> dict:
    return {"name": name, "label": "Made-up label number 7 of Record1",
            "codes": [{"code": 1, "label": "made-up answer 1"},
                      {"code": 2, "label": "made-up answer 2"}],
            "document_id": "layout", "page": 1, "sheet": sheet}


def pdf_item(name="region") -> dict:
    return {"name": name, "label": "Region of residence (layout)",
            "codes": [{"code": 1, "label": "Alpha region"},
                      {"code": "2", "label": "Beta region"}],
            "document_id": "labor-form", "page": 2, "sheet": None}


class LayoutCase(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        files.add_files(self)
        self.work = self.root / "Work" / "harmonization"
        self.pages = section_session.questionnaire_page_counts(self.shared)

    def geo_build(self):
        return geo.write_geo_payload(self, shared=geo.geo_shared(self))

    def find_schema(self, build):
        _shared, tasks = payload_builder.load_verified_payload_records(
            build, list(geo.GEO))
        return qx.find_schema({name: tasks[name]["output"]["schema"]
                               for name in geo.GEO}, geo.GEO)

    def check_find(self, find, *, sheets=SHEETS, schema=None):
        build = self.geo_build()
        names = [column["variable"] for column in geo.geo_columns()]
        return qx.validate_find(find, schema or self.find_schema(build),
                                self.pages, names, geo.GEO, sheets=sheets)


class SchemaTests(LayoutCase):
    def test_both_schemas_hold_the_optional_layout_part(self):
        schemas = [self.find_schema(self.geo_build()),
                   qx.extract_schema(self.task["output"]["schema"])]
        for schema in schemas:
            with self.subTest(keys=sorted(schema["properties"])):
                self.assertEqual({"type": "array", "items": qx.layout_schema()},
                                 schema["properties"]["layout_variables"])
                self.assertNotIn("layout_variables", schema["required"])
        item = qx.layout_schema()
        self.assertEqual(["name", "label", "codes", "document_id", "page",
                          "sheet"], item["required"])
        self.assertNotIn("column_matches", item["required"])
        self.assertFalse(item["additionalProperties"])

    def test_a_printed_name_can_match_a_different_assembled_column(self):
        find = geo.good_find()
        find["layout_variables"] = [
            {**pdf_item("AREA_CODE"), "column_matches": [{
                "column": "Region",
                "reason": "The residence label and all three region codes agree."}]},
            {**workbook_item("SETTLEMENT_CLASS"), "column_matches": [{
                "column": "Urban_Rural",
                "reason": "The urban and rural response meanings agree."}]},
        ]
        self.assertEqual([], self.check_find(find))
        self.assertEqual(["AREA_CODE", "SETTLEMENT_CLASS"],
                         [item["name"] for item in find["layout_variables"]])

    def test_column_matches_require_known_distinct_columns_and_a_reason(self):
        cases = [
            ([{"column": NAME_SENTINEL, "reason": "The meanings agree."}],
             "/column_matches/0/column"),
            ([{"column": "region", "reason": "The meanings agree."}],
             "/column_matches/0/column"),
            ([{"column": "Region", "reason": "The meanings agree."},
              {"column": "Region", "reason": "The code sets also agree."}],
             "/column_matches/1/column"),
            ([{"column": "Region", "reason": " \t\n "}],
             "/column_matches/0/reason"),
        ]
        for matches, pointer in cases:
            with self.subTest(matches=matches):
                find = geo.good_find()
                find["layout_variables"] = [
                    {**pdf_item("AREA_CODE"), "column_matches": matches}]
                errors = self.check_find(find)
                self.assertTrue(any(error.startswith(
                    "/layout_variables/0" + pointer + " (") for error in errors),
                    errors)
                self.assertNotIn(NAME_SENTINEL, json.dumps(errors))

    def test_a_reader_extract_needs_no_raw_column_match(self):
        schema = qx.extract_schema(self.task["output"]["schema"])
        extract = extract_tests.good_extract()
        extract["layout_variables"] = [pdf_item("CODEBOOK_AREA_IDENTIFIER")]
        self.assertEqual([], qx.validate_extract(extract, schema, self.pages,
                                                 sheets=SHEETS))

    def test_a_good_layout_part_passes_and_each_fault_has_its_location(self):
        good = geo.good_find()
        good["layout_variables"] = [workbook_item(), pdf_item()]
        self.assertEqual([], self.check_find(good))

        def faults(change):
            find = copy.deepcopy(good)
            for item in find["layout_variables"]:
                item["name"] = NAME_SENTINEL if item["name"] == "vRec007" \
                    else item["name"]
                item["label"] = LABEL_SENTINEL
            change(find["layout_variables"])
            return self.check_find(find)

        cases = [
            (lambda items: items[0].update(document_id="other-form"),
             "/layout_variables/0/document_id (unknown document id)"),
            (lambda items: items[0].update(page=2),
             "/layout_variables/0/page (page outside 1-1)"),
            (lambda items: items[0].update(sheet="Record 9"),
             "/layout_variables/0/sheet (unknown sheet)"),
            (lambda items: items[0].update(sheet=None),
             "/layout_variables/0/sheet (missing sheet)"),
            (lambda items: items[1].update(sheet="Record1"),
             "/layout_variables/1/sheet (not a workbook)"),
            (lambda items: items.append(dict(items[0], name=NAME_SENTINEL.lower())),
             "/layout_variables/2/name (repeated variable)"),
            (lambda items: items[0]["codes"].append(
                {"code": 1, "label": LABEL_SENTINEL}),
             "/layout_variables/0/codes/2/code (repeated code)"),
            (lambda items: items[0].update(label=""),
             "/layout_variables/0/label (minLength)"),
        ]
        for change, location in cases:
            with self.subTest(location=location):
                found = faults(change)
                self.assertIn(location, found)
                self.assertNotIn(NAME_SENTINEL, json.dumps(found))
                self.assertNotIn(LABEL_SENTINEL, json.dumps(found))
        # The other direction of the sheet rule: the same variable name in
        # two sheets, the same code text as a number and as a string, and a
        # saved file checked with no sheets.
        other = copy.deepcopy(good)
        other["layout_variables"].append(workbook_item(sheet="Data Layout"))
        self.assertEqual([], self.check_find(other))
        self.assertEqual([], self.check_find(
            {**good, "layout_variables": [dict(workbook_item(), sheet="Record 9")]},
            sheets=None))

    def test_the_extract_check_gives_the_same_locations(self):
        schema = qx.extract_schema(self.task["output"]["schema"])
        extract = extract_tests.good_extract()
        extract["layout_variables"] = [workbook_item(), pdf_item()]
        self.assertEqual([], qx.validate_extract(extract, schema, self.pages,
                                                 sheets=SHEETS))
        extract["layout_variables"][0]["sheet"] = "Record 9"
        extract["layout_variables"][1]["page"] = 3
        found = qx.validate_extract(extract, schema, self.pages, sheets=SHEETS)
        self.assertEqual(["/layout_variables/0/sheet (unknown sheet)",
                          "/layout_variables/1/page (page outside 1-2)"], found)

    def test_a_find_and_an_extract_with_no_layout_part_still_pass(self):
        self.assertEqual([], self.check_find(geo.good_find()))
        schema = qx.extract_schema(self.task["output"]["schema"])
        self.assertEqual([], qx.validate_extract(
            extract_tests.good_extract(), schema, self.pages, sheets=SHEETS))
        self.assertEqual([], qx.validate_extract(
            extract_tests.good_extract(), schema, self.pages))


class SavedPartTests(LayoutCase):
    def test_the_find_saves_the_layout_part_and_loads_it_for_free(self):
        build = self.geo_build()
        found = geo.good_find()
        found["layout_variables"] = [workbook_item(), {
            **pdf_item("AREA_CODE"),
            "column_matches": [{
                "column": "Region",
                "reason": "The region description and observed code set agree."}],
        }]
        bad = copy.deepcopy(found)
        bad["layout_variables"][0]["sheet"] = "Record 9"
        runners: list = []
        dims: list[str] = []
        saved = qx.find_or_load(
            self.root, build, section="GEO",
            runner_factory=geo.factory(runners, [[(qx.FIND_TOOL, bad)],
                                                 [(qx.FIND_TOOL, found)]]),
            dim=dims.append)
        # CHANGED (2026-10-27, check audit): the test asserted that the
        # unknown sheet asks for a repair of the whole find, and that the
        # second submission is saved. One bad item no longer refuses the
        # whole find (item FD-01, owner: "checks flag, never block"): the
        # live check still reads the sheets of the listed workbook, finds
        # the unknown sheet and drops that layout entry, and the rest is
        # accepted at once with one dim line.
        kept = copy.deepcopy(found)
        kept["layout_variables"] = kept["layout_variables"][1:]
        self.assertEqual(kept, saved)
        self.assertEqual([[{"status": "accepted"}]], runners[0].replies)
        self.assertEqual(["The GEO find gave 1 item that the check cannot use, so the "
                          "check drops it: 1 layout entry."], dims)
        self.assertEqual(kept, qx.load_saved_find(self.root, build,
                                                  section="GEO"))
        # The other direction: a saved layout item with an unknown document.
        path = qx.find_path(self.work, "GEO", build.revision)
        record = json.loads(path.read_text(encoding="utf-8"))
        record["find"]["layout_variables"][0]["document_id"] = "other-form"
        path.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaises(qx.SavedFindError):
            qx.load_saved_find(self.root, build, section="GEO")

    def test_the_read_saves_the_layout_part_and_an_old_extract_loads(self):
        folder = self.root / "payload"
        folder.mkdir()
        (folder / "shared.json").write_text(json.dumps(self.shared))
        (folder / "task.json").write_text(json.dumps(self.task))
        payload = SimpleNamespace(revision="c" * 64,
                                  shared_path=folder / "shared.json",
                                  task_paths={"lstatus": folder / "task.json"})
        extract = extract_tests.good_extract()
        extract["layout_variables"] = [workbook_item()]
        runners: list = []

        def factory(_provider, _system, _tools, dispatch, *, observer=None):
            runners.append(extract_tests.ReadRunner(dispatch, observer,
                                                    [extract]))
            return runners[-1]

        with mock.patch.object(qx, "_harmonization_root",
                               return_value=self.work):
            self.assertEqual(extract, qx.read_or_load(
                self.root, payload, runner_factory=factory))
            self.assertEqual(extract, qx.read_or_load(
                self.root, payload,
                runner_factory=mock.Mock(side_effect=AssertionError("paid"))))
            # The other direction: a saved extract of before, with no layout
            # key, loads unchanged.
            path = qx.extract_path(self.work, payload.revision)
            record = json.loads(path.read_text(encoding="utf-8"))
            record["extract"] = extract_tests.good_extract()
            path.write_text(json.dumps(record), encoding="utf-8")
            self.assertEqual(extract_tests.good_extract(), qx.read_or_load(
                self.root, payload,
                runner_factory=mock.Mock(side_effect=AssertionError("paid"))))


class ExtractFindTests(rf.RunCase):
    def test_ls_empty_shortlists_keep_mapped_and_unmapped_layout_evidence(self):
        build = section_run._load_or_build_payload(self.survey, section="LS")
        shared = json.loads(Path(build.shared_path).read_text(encoding="utf-8"))
        document = shared["questionnaires"]["documents"][0]["id"]
        extract = rf.extract(document)
        extract["layout_variables"] = [{
            "name": "WORK_LAST_WEEK", "label": "Worked last week",
            "codes": [{"code": 1, "label": "Yes"}],
            "document_id": document, "page": 1, "sheet": None,
            "column_matches": [{
                "column": "q_work",
                "reason": "The question wording and yes code agree."}],
        }, {
            "name": "UNBOUND_JOB_STATUS", "label": "Status in the job",
            "codes": [{"code": 1, "label": "Employee"}],
            "document_id": document, "page": 1, "sheet": None,
        }]
        found = qx.find_from_extract(self.survey, build, extract, section="LS",
                                     extract_revision="4" * 64)
        self.assertTrue(all(not entry["columns"]
                            for entry in found["shortlist"].values()))
        index = qx.column_index(shared, None)
        evidence = section_session.trim_evidence(
            shared, None, found, list(found["shortlist"]), column_index=index)
        self.assertEqual(extract["layout_variables"], evidence["layout_variables"])
        self.assertEqual(index, evidence["column_index"])

    def test_the_ls_find_copies_a_nonempty_layout_part(self):
        build = section_run._load_or_build_payload(self.survey, section="LS")
        shared = json.loads(Path(build.shared_path).read_text(encoding="utf-8"))
        document = shared["questionnaires"]["documents"][0]["id"]
        extract = rf.extract(document)
        extract["layout_variables"] = [{
            "name": "wklw", "label": "Worked last week",
            "codes": [{"code": 1, "label": "Yes"}],
            "document_id": document, "page": 1, "sheet": None}]
        found = qx.find_from_extract(self.survey, build, extract, section="LS",
                                     extract_revision="1" * 64)
        self.assertEqual(extract["layout_variables"], found["layout_variables"])
        self.assertEqual(found, qx.load_saved_find(self.survey, build,
                                                   section="LS"))
        # The other direction: an extract with no layout part (or an empty
        # one) gives an LS find with no such key.
        # A new extract revision builds the LS find again.
        for layout, revision in ((None, "2" * 64), ([], "3" * 64)):
            plain = rf.extract(document)
            if layout is not None:
                plain["layout_variables"] = layout
            again = qx.find_from_extract(self.survey, build, plain,
                                         section="LS",
                                         extract_revision=revision)
            self.assertNotIn("layout_variables", again)
            self.assertEqual({"questions", "shortlist"}, set(again))


class TrimTests(LayoutCase):
    def evidence(self, find):
        build = self.geo_build()
        shared, _tasks = payload_builder.load_verified_payload_records(
            build, list(geo.GEO))
        return section_session.trim_evidence(shared, geo.geo_categories(),
                                             find, list(geo.GEO))

    def test_unmapped_layout_names_do_not_filter_the_evidence(self):
        plain = self.evidence(geo.good_find())
        self.assertEqual({"columns_shown", "columns", "categories", "questions",
                          "shortlist"}, set(plain))
        district = dict(pdf_item("District"), document_id="labor-form")
        find = geo.good_find()
        find["layout_variables"] = [district, pdf_item("region")]
        trimmed = self.evidence(find)
        # Old cached extracts have no matches. Keep their printed entries
        # available for the fill to reason about, including different names.
        self.assertEqual([district, pdf_item("region")],
                         trimmed["layout_variables"])
        self.assertEqual(plain, {key: value for key, value in trimmed.items()
                                 if key != "layout_variables"})
        find["layout_variables"] = [district]
        self.assertEqual([district], self.evidence(find)["layout_variables"])

    def test_suggested_matches_never_filter_out_other_batch_evidence(self):
        build = self.geo_build()
        shared, _tasks = payload_builder.load_verified_payload_records(
            build, list(geo.GEO))
        matched = {**pdf_item("AREA_CODE"), "column_matches": [{
            "column": "Region", "reason": "The region codes agree."}]}
        other_batch = {**pdf_item("Region"), "column_matches": [{
            "column": "Urban_Rural", "reason": "The urban/rural meanings agree."}]}
        find = geo.good_find()
        find["layout_variables"] = [matched, other_batch]
        evidence = section_session.trim_evidence(
            shared, geo.geo_categories(), find, ["subnatid1"])
        # Matches are suggestions for the fill to assess. Neither a printed
        # name nor a suggestion outside this batch may hide source evidence.
        self.assertEqual([matched, other_batch], evidence["layout_variables"])

    def test_an_empty_column_shortlist_keeps_suggested_layout_matches(self):
        find = geo.good_find()
        for entry in find["shortlist"].values():
            entry["columns"] = []
        item = {**pdf_item("AREA_CODE"), "column_matches": [{
            "column": "Region", "reason": "The region meanings agree."}]}
        find["layout_variables"] = [item]
        evidence = self.evidence(find)
        self.assertEqual([], evidence["columns"])
        self.assertNotIn("column_index", evidence)
        self.assertEqual([item], evidence["layout_variables"])

    def test_one_printed_entry_can_support_more_than_one_raw_column(self):
        find = geo.good_find()
        item = {**pdf_item("RESIDENCE_CLASS"), "column_matches": [
            {"column": "Region", "reason": "The region part of the entry agrees."},
            {"column": "Urban_Rural", "reason": "The settlement part agrees."},
        ]}
        find["layout_variables"] = [item]
        self.assertEqual([], self.check_find(find))
        self.assertEqual([item], self.evidence(find)["layout_variables"])

    def test_the_fill_opening_holds_the_passed_item(self):
        build = self.geo_build()
        find = geo.good_find()
        item = {**pdf_item("SETTLEMENT_CLASS"), "column_matches": [{
            "column": "Urban_Rural",
            "reason": "The response meanings and two observed codes agree."}]}
        find["layout_variables"] = [item]
        runners: list = []
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=list(geo.GEO),
            find=find, batch_id="b1",
            runner_factory=geo.factory(runners, [[
                geo.call("subnatid1", geo.subnatid1_recode()),
                geo.call("urban", geo.urban_recode())]]))
        opening = json.loads(runners[0].texts[0])
        self.assertEqual([item], opening["evidence"]["layout_variables"])


class QuoteTests(LayoutCase):
    def test_a_column_match_reason_is_not_presented_as_printed_source_text(self):
        item = {**pdf_item("AREA_CODE"), "column_matches": [{
            "column": "Region",
            "reason": "INFERRED_MATCH_ONLY: meanings and codes agree."}]}
        texts = qx.page_texts({"layout_variables": [item]}, "labor-form", 2)
        self.assertEqual(["AREA_CODE", "Region of residence (layout)",
                          "Alpha region", "Beta region"], texts)
        self.assertNotIn("INFERRED_MATCH_ONLY", " ".join(texts))

    def test_a_layout_label_is_an_extract_text_of_its_page(self):
        find = geo.good_find()
        find["layout_variables"] = [pdf_item(), workbook_item()]
        self.assertEqual(
            ["region", "Region of residence (layout)", "Alpha region",
             "Beta region"], qx.page_texts(find, "labor-form", 2)[-4:])
        self.assertNotIn("Alpha region", qx.page_texts(find, "labor-form", 1))
        self.assertEqual(["vRec007", "Made-up label number 7 of Record1",
                          "made-up answer 1", "made-up answer 2"],
                         qx.page_texts(find, "layout", 1))
        shared = geo.geo_shared(self)
        cited = {"evidence": [
            {"kind": "questionnaire", "reference": "labor-form", "page": 2},
            {"kind": "questionnaire", "reference": "layout:Record1", "page": 1}]}
        texts = run_common._questionnaire_text(self.root, shared, cited, find)
        pdf = texts[("labor-form", 2)]
        self.assertIn("looked for work", pdf[0])
        self.assertEqual(qx.page_texts(find, "labor-form", 2), pdf[1:])
        sheet = texts[("layout:Record1", 1)]
        self.assertIn("[Record1 row 37] A: vRec007", sheet[0])
        self.assertEqual(["vRec007", "Made-up label number 7 of Record1",
                          "made-up answer 1", "made-up answer 2"], sheet[1:])

    def test_the_checker_counts_a_quote_of_a_code_label(self):
        find = geo.good_find()
        find["layout_variables"] = [pdf_item()]
        texts = qx.page_texts(find, "labor-form", 2)
        p = proposal()
        p["evidence"][0]["kind"] = "questionnaire"
        reference = p["evidence"][0]["reference"]
        # CHANGED (2026-10-27, check audit): the finding evidence of the
        # checker is gone, with its counts checked_quotes and
        # extract_matched_quotes. The test keeps the page texts of the code
        # labels and checks that no quote gives a finding. Owner,
        # 2026-10-26: "Stop being so anal."
        self.assertTrue(any("Beta region" in text for text in texts), texts)
        for quote in ("Beta region", "Words found nowhere"):
            with self.subTest(quote=quote):
                p["evidence"][0]["quote"] = quote
                r = result("age", [20], p=p, ctx={"evidence_documents": {
                    reference: ["Page words here.", *texts]}})
                self.assertNotIn("evidence", {item["check"] for item in r["findings"]})


class PromptTests(unittest.TestCase):
    LAYOUT = ("also put in `layout_variables` each listed variable that {who} "
              "needs: its name and its label as printed, every code with its "
              "label, the document id, the page (1 for a file that is not a "
              "PDF) and the sheet name (null when the document is not a "
              "workbook). Copy the text exactly. Leave `layout_variables` out "
              "when no document lists variables.")

    @staticmethod
    def flat(name, tools=()):
        text = (PROMPTS / name).read_text(encoding="utf-8")
        text = section_session.prompt_for_tools(
            text, [{"name": tool} for tool in tools])
        return " ".join(text.split())

    def test_the_find_and_reader_prompts_ask_for_the_layout_part(self):
        for name, who in (("section-find.md", "a section variable"),
                          ("lstatus-questionnaire-reader.md",
                           "the labor-status agent")):
            with self.subTest(prompt=name):
                text = self.flat(name)
                # CHANGED (2026-10-02, document access): "a listed file or an
                # attached PDF" became "a listed document" (spec section
                # 3.9), because a document can be listed and not attached.
                # Owner, 2026-10-01: "it shouldnt be part of the payload, it
                # should just have access to it".
                self.assertIn("When a listed document lists the variables of "
                              "the data (a data layout or a codebook), "
                              + self.LAYOUT.format(who=who), text)

    def test_the_fill_and_lstatus_prompts_work_from_the_extract_first(self):
        self.assertIn("Work from the evidence first. Open a questionnaire file "
                      "only for something that the evidence does not hold.",
                      self.flat("section-fill.md"))
        self.assertIn("the evidence also holds `layout_variables`",
                      self.flat("section-fill.md"))
        # CHANGED (2026-10-05, option B): lstatus-specialist.md is gone with
        # the lstatus session, so its assertion is gone. lstatus is in the LS
        # fill, and the two assertions above hold for its prompt. The owner
        # asked to "move lstatus onto the normal LS fill with the coming
        # routes".

    def test_the_search_sentences_follow_the_offered_file_tool(self):
        tool = section_session.FILE_TOOL
        cases = {
            "section-find.md": "Search a file for a variable name or a topic "
                               "word first. Read a whole part or one sheet "
                               "only when you need the full list.",
            "lstatus-questionnaire-reader.md": "Search a file for a variable "
                                               "name or a topic word first.",
            "section-fill.md": "Search the file for the variable name or the "
                               "question id before you read a whole part.",
            # CHANGED (2026-10-05, option B): the entry of
            # lstatus-specialist.md is gone with that prompt (see above).
            "variable-specialist.md": "Search the file for the variable name "
                                      "or the question id before you read a "
                                      "whole part.",
        }
        for name, sentence in cases.items():
            with self.subTest(prompt=name):
                self.assertIn(sentence, self.flat(name, [tool]))
                self.assertNotIn(sentence, self.flat(name))
                raw = (PROMPTS / name).read_text(encoding="utf-8")
                self.assertNotIn("—", raw)
                for number in ("20,000", "60,000", "12 matches"):
                    self.assertNotIn(number, raw)


if __name__ == "__main__":
    unittest.main()
