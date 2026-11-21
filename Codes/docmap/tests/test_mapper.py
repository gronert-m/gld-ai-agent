"""Tests of the mapping agent (docmap_mapper) and the store (docmap_store).

Added (2026-10-06, document map). No model call and no network call: the
adapter is the real repair loop with a scripted client (docmap_fakes). Both
directions are tested: a correct answer is saved, and a wrong page or a
wrong quote is repaired, refuted or refused; the stuck stop and the request
limit stop the step, and each accepted group is saved at once. The texts
are invented.
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import docmap_fakes as fakes  # noqa: E402
import docmap_mapper as mapper  # noqa: E402
import docmap_store as store  # noqa: E402

page = fakes.page
MAIN = [
    page("Labour Force Survey", "For the members aged 15 years and above",
         "Date of the interview"),
    page("A. Activity in the reference week",
         "A1. During the last 7 days did you work for pay?", "1. Yes  A3",
         "2. No  continue", "A2. Did you have a job?", "1. Yes", "2. No"),
    page("A3. Did you look for work in the last 4 weeks?", "1. Yes  B1",
         "2. No  B1", "B1. What was your main job?", "B2. What is your status?",
         "1. Employee  B12", "2. Own business"),
]
ROSTER = [page("Household roster", "Relationship to the head of the household",
               "1. Head", "2. Spouse", "3. Child")]


def good_answer(main="main.pdf", roster="roster.pdf"):
    documents = [{"file": main, "summary": "The main labour form.",
                  "sections": {"LS": fakes.section(
                      [[2, 3]], (2, "A. Activity in the reference week"),
                      filters=[(1, "For the members aged 15 years and above")],
                      skip=(2, "1. Yes A3"),
                      min_age=(1, "aged 15 years and above", 15),
                      period=(2, "During the last 7 days", "last 7 days"),
                      universe=(1, "For the members aged 15 years and above"),
                      not_printed=["provided_status"])}}]
    if roster:
        documents.append({"file": roster, "summary": "The household roster.",
                          "sections": {"DEM": fakes.section(
                              [[1, 1]], (1, "Household roster"))}})
    return {"documents": documents}


def wrong_page_answer():
    answer = good_answer()
    answer["documents"][0]["sections"]["LS"]["pages"] = [[2, 30]]
    return answer


def wrong_quote_answer():
    answer = good_answer()
    answer["documents"][0]["sections"]["LS"]["anchor"]["quote"] = \
        "A. Activity in the last month"
    return answer


class MapperCase(unittest.TestCase):
    def setUp(self):
        # These tests exercise the existing page mapper, not the attach choice.
        patcher = mock.patch.dict("os.environ", {"GLD_ATTACH_MAX_PAGES": "0"})
        patcher.start()
        self.addCleanup(patcher.stop)
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)

    def survey(self, name="TST_2024_LFS", **files):
        files.setdefault("questionnaires", {"main.pdf": MAIN,
                                            "roster.pdf": ROSTER})
        return fakes.make_survey(self.root, name, **files)

    def run_map(self, survey, answers, **options):
        plan = mapper.prepare(survey, copy_from_siblings=False)
        adapter = fakes.scripted_adapter(answers, **options)
        return plan, adapter, mapper.run_map(plan, adapter)

    def held(self, survey, name):
        plan = mapper.prepare(survey, copy_from_siblings=False)
        document = next(item for item in plan.documents if item.file == name)
        return store.load(store.folder_for(survey), document.sha256)


class DocumentTests(MapperCase):
    def test_the_agents_equal_the_schema_catalog(self):
        import docmap_topics  # noqa: PLC0415
        import schema_catalog  # noqa: PLC0415

        # CHANGED (2026-11-12, section 10): the map has a section for each
        # agent of the catalog but the agent of the second job. The test
        # compared the map agents with every agent of the catalog. A tenth
        # section changes the map prompt, and a new prompt makes each stored
        # map stale, so a survey would pay for its map again. The agent
        # Secondary activity reads the map sections of the primary
        # counterparts of its variables (questionnaire_extract._map_sections).
        second = {agent.code for agent in schema_catalog.AGENTS
                  if any(name in schema_catalog.SECOND_JOB for name in agent.variables)}
        self.assertEqual({"SEC"}, second)
        self.assertEqual(tuple(agent[0] for agent in schema_catalog.AGENTS
                               if agent.code not in second),
                         docmap_topics.AGENTS)
        import questionnaire_extract  # noqa: PLC0415
        self.assertEqual(["JOB", "IND", "OCC", "WAGE"],
                         questionnaire_extract._map_sections("SEC", None))
        self.assertIsNone(questionnaire_extract._map_sections("JOB", None))
        self.assertIn("universe", docmap_topics.keys_of("LS"))
        self.assertIn("provided_status", docmap_topics.keys_of("LS"))

    def test_the_documents_and_their_tiers(self):
        survey = self.survey(technical={
            "layout.pdf": [page("Variable list", "AGE Age in years")],
            "codebook.pdf": [page("Codebook", "AGE Age in years")],
            "report.pdf": [page("Annual report", "Table 1 Employment")],
        })
        technical = survey / "TST_2024_LFS_V01_M" / "Doc" / "Technical"
        fakes.write_reviews(survey, {technical / "layout.pdf": "data_layout",
                                     technical / "codebook.pdf": "codebook",
                                     technical / "report.pdf": "annual_report"})
        found = {item.file: item.model for item in mapper.documents_to_map(survey)}
        # Questionnaires and a data layout PDF get the model map, a codebook
        # the free outline only, and a report no map.
        self.assertEqual({"main.pdf": True, "roster.pdf": True,
                          "layout.pdf": True, "codebook.pdf": False}, found)

    def test_a_pdf_made_from_a_ddi_codebook_is_left_out(self):
        survey = self.survey(questionnaires={
            "main.pdf": MAIN,
            "ddi-documentation-english.pdf": [page("Variable lfs_age",
                                                   "Age in years")]})
        xml = survey / "TST_2024_LFS_V01_M" / "Doc" / "Questionnaires" / "survey.xml"
        xml.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<codeBook xmlns="ddi:codebook:2_5"><fileDscr ID="F1"><fileTxt>'
            "<fileName>invented.dta</fileName></fileTxt></fileDscr><dataDscr>"
            '<var ID="V1" name="lfs_age" files="F1"><labl>Age</labl></var>'
            "</dataDscr></codeBook>\n", encoding="utf-8")
        names = [item.file for item in mapper.documents_to_map(survey)]
        self.assertEqual(["main.pdf"], names)
        # With no codebook, the same PDF is a questionnaire like any other.
        xml.unlink()
        names = [item.file for item in mapper.documents_to_map(survey)]
        self.assertEqual(["ddi-documentation-english.pdf", "main.pdf"], names)

    def test_the_same_file_twice_is_one_document(self):
        survey = self.survey(technical={"main copy.pdf": MAIN})
        technical = survey / "TST_2024_LFS_V01_M" / "Doc" / "Technical"
        fakes.write_reviews(survey, {technical / "main copy.pdf": "questionnaire"})
        names = [item.file for item in mapper.documents_to_map(survey)]
        self.assertEqual(["main.pdf", "roster.pdf"], names)


class PrepareTests(MapperCase):
    def test_the_outline_is_saved_before_any_call(self):
        survey = self.survey()
        plan = mapper.prepare(survey, copy_from_siblings=False)
        self.assertEqual(["main.pdf", "roster.pdf"], plan.outlined)
        for document in plan.documents:
            held = store.load(plan.folder, document.sha256)
            self.assertEqual("outline_only", held["status"])
            self.assertEqual(0, held["receipt"]["calls"])
        # The two small documents share one call.
        self.assertEqual(1, len(plan.groups))
        self.assertEqual(4, plan.pages)

    def test_a_long_document_is_cut_into_chunks(self):
        survey = self.survey()
        with mock.patch.object(mapper, "MAX_CALL_PAGES", 2):
            plan = mapper.prepare(survey, copy_from_siblings=False)
        self.assertEqual([[("main.pdf", [1, 2])], [("main.pdf", [3]),
                                                    ("roster.pdf", [1])]],
                         [[(chunk.document.file, chunk.pages) for chunk in group]
                          for group in plan.groups])

    def test_the_box_states_the_input_and_the_output_tokens(self):
        plan = mapper.prepare(self.survey(), copy_from_siblings=False)
        lines = mapper.consent_lines(plan)
        tokens_in, tokens_out = mapper.estimate(plan)
        self.assertEqual(3, len(lines))
        self.assertIn("2 documents (4 pages) have no map", lines[0])
        self.assertIn(f"about {tokens_in:,} input tokens and {tokens_out:,} "
                      "output tokens", lines[1])
        self.assertIn("for each of the 1 call group, 3 at most", lines[1])
        self.assertGreater(tokens_out, 0)

    def test_a_duplicate_page_is_sent_once(self):
        survey = self.survey(questionnaires={"main.pdf": MAIN,
                                             "main again.pdf": [MAIN[1]]})
        plan = mapper.prepare(survey, copy_from_siblings=False)
        packet, _ = mapper.build_packet("TST", plan.groups[0])
        # "main again.pdf" sorts first, so the page of main.pdf is the copy.
        self.assertIn("[page 2] same text as main again.pdf page 1",
                      packet["text"])
        self.assertEqual(1, packet["text"].count("A2. Did you have a job?"))

    def test_the_gateway_request_holds_the_pages_and_the_instructions(self):
        plan = mapper.prepare(self.survey(), copy_from_siblings=False)
        packet, _ = mapper.build_packet("TST", plan.groups[0])
        import classifier_config  # noqa: PLC0415

        cls = mapper.gateway_adapter_class()
        adapter = cls(classifier_config.default_config(), mapper.MapContracts(),
                      prompt_text=mapper.prompt_text())
        request = adapter.build_request(packet)
        self.assertEqual(mapper.SYSTEM_SENTENCE, request["instructions"])
        texts = [part["text"] for part in request["input"][0]["content"]
                 if part["type"] == "input_text"]
        self.assertIn("[file main.pdf | 3 pages | this message holds pages 1-3]",
                      texts[1])
        self.assertIn("## The agents and their topics", texts[0])
        self.assertNotIn("{{", "".join(texts))


class RunTests(MapperCase):
    def test_a_correct_answer_is_saved_with_one_call(self):
        survey = self.survey()
        plan, adapter, result = self.run_map(survey, [good_answer()])
        self.assertEqual(["main.pdf", "roster.pdf"], result.mapped)
        self.assertEqual((1, 0, []), (result.calls, result.refuted,
                                       result.stopped))
        self.assertEqual(1, len(adapter.scripted.requests))
        held = self.held(survey, "main.pdf")
        self.assertEqual("mapped", held["status"])
        self.assertEqual(mapper.prompt_sha256(), held["receipt"]["prompt_sha256"])
        self.assertEqual("checked", held["sections"]["LS"]["anchor"]["check"])
        self.assertEqual(1, len(store.read_lines(plan.folder, store.RECEIPTS)))
        # A second run finds every map and plans no call.
        again = mapper.prepare(survey, copy_from_siblings=False)
        self.assertEqual([], again.groups)
        self.assertEqual(["main.pdf", "roster.pdf"], again.ready)

    def test_a_wrong_page_is_repaired(self):
        survey = self.survey()
        _, adapter, result = self.run_map(survey, [wrong_page_answer(),
                                                   good_answer()])
        self.assertEqual(2, len(adapter.scripted.requests))
        repair = adapter.scripted.requests[1]["messages"][-1]["content"]
        self.assertIn("LS pages 2-30 are outside the file (pages 1-3)", repair)
        self.assertEqual(0, result.refuted)
        self.assertEqual([[2, 3]], self.held(survey, "main.pdf")["sections"]
                         ["LS"]["pages"])

    def test_a_wrong_quote_after_the_last_repair_is_kept_as_refuted(self):
        survey = self.survey()
        bad = wrong_quote_answer()
        _, adapter, result = self.run_map(survey, [bad, bad, bad])
        self.assertEqual(3, len(adapter.scripted.requests))
        self.assertIn('the quote "A. Activity in the last month" is not on '
                      "that page", adapter.scripted.requests[1]["messages"][-1]
                      ["content"])
        self.assertEqual(1, result.refuted)
        section = self.held(survey, "main.pdf")["sections"]["LS"]
        self.assertEqual("refuted", section["anchor"]["check"])
        self.assertEqual("checked", section["universe"]["check"])

    def test_an_answer_that_never_fits_the_schema_stops_the_group(self):
        survey = self.survey()
        _, adapter, result = self.run_map(survey, ["no json"] * 3)
        self.assertEqual(3, len(adapter.scripted.requests))
        self.assertEqual([], result.mapped)
        self.assertEqual({"main.pdf", "roster.pdf"},
                         {name for name, _ in result.stopped})
        self.assertIn("failed its checks 3 times", result.stopped[0][1])
        # The free outline stays.
        self.assertEqual("outline_only", self.held(survey, "main.pdf")["status"])

    def test_two_refused_groups_in_a_row_stop_the_step(self):
        survey = self.survey(questionnaires={"main.pdf": MAIN,
                                             "roster.pdf": ROSTER,
                                             "third.pdf": [page("Third form",
                                                                "Q1. Age?")]})
        with mock.patch.object(mapper, "MAX_CALL_PAGES", 3):
            _, adapter, result = self.run_map(survey, ["no json"] * 9)
        self.assertEqual(6, len(adapter.scripted.requests))
        self.assertIn("2 call groups in a row were refused", result.stop_reason)

    def test_an_accepted_group_is_saved_before_a_later_group_fails(self):
        survey = self.survey()
        with mock.patch.object(mapper, "MAX_CALL_PAGES", 3):
            _, adapter, result = self.run_map(
                survey, [good_answer(roster=None), "no json", "no json",
                         "no json"])
        self.assertEqual(["main.pdf"], result.mapped)
        self.assertEqual("mapped", self.held(survey, "main.pdf")["status"])
        self.assertEqual("outline_only", self.held(survey, "roster.pdf")["status"])

    def test_a_server_error_gets_one_retry(self):
        survey = self.survey()
        _, adapter, result = self.run_map(
            survey, [fakes.ServerError("busy"), good_answer()])
        self.assertEqual(2, len(adapter.scripted.requests))
        self.assertEqual(["main.pdf", "roster.pdf"], result.mapped)
        survey2 = self.survey("TWO_2024_LFS")
        _, adapter, result = self.run_map(
            survey2, [fakes.ServerError("busy"), fakes.ServerError("busy")])
        self.assertEqual(2, len(adapter.scripted.requests))
        self.assertIn("the model call failed", result.stopped[0][1])

    def test_the_step_limit_stops_the_calls(self):
        survey = self.survey()
        with mock.patch.object(mapper, "MAX_CALL_PAGES", 3), \
                mock.patch.object(mapper, "MAX_STEP_CALLS", 1):
            _, adapter, result = self.run_map(
                survey, [good_answer(roster=None), good_answer(main=None)])
        self.assertEqual(1, len(adapter.scripted.requests))
        self.assertIn("limit of 1 model calls", result.stop_reason)

    def test_a_rerun_maps_only_the_pages_left(self):
        survey = self.survey(questionnaires={"main.pdf": MAIN})
        first = good_answer(roster=None)
        first["documents"][0]["sections"]["LS"] = fakes.section(
            [[2, 2]], (2, "A. Activity in the reference week"))
        with mock.patch.object(mapper, "MAX_CALL_PAGES", 2):
            _, _, result = self.run_map(survey, [first] + ["no json"] * 3)
            self.assertEqual(["main.pdf"], result.partial)
            plan = mapper.prepare(survey, copy_from_siblings=False)
        self.assertEqual([[[3]]], [[chunk.pages for chunk in group]
                                   for group in plan.groups])

    def test_a_stale_model_map_stays_until_a_new_part_is_accepted(self):
        survey = self.survey()
        self.run_map(survey, [good_answer()])
        with mock.patch.object(mapper, "prompt_sha256", return_value="f" * 64):
            plan = mapper.prepare(survey, copy_from_siblings=False)
            self.assertEqual(1, len(plan.groups))
            held = self.held(survey, "main.pdf")
            # The person can still say no: the old paid map is not replaced.
            self.assertEqual("mapped", held["status"])


class StoreTests(MapperCase):
    def test_a_map_is_valid_only_with_its_schema_and_prompt(self):
        survey = self.survey()
        self.run_map(survey, [good_answer()])
        held = self.held(survey, "main.pdf")
        self.assertTrue(store.is_valid(held, mapper.prompt_sha256()))
        self.assertFalse(store.is_valid(held, "0" * 64))
        old = copy.deepcopy(held)
        old["schema_version"] = 0
        self.assertFalse(store.is_valid(old, mapper.prompt_sha256()))

    def test_a_map_of_another_survey_is_copied_for_free(self):
        first = self.survey("TST_2023_LFS")
        self.run_map(first, [good_answer()])
        second = self.survey("TST_2024_LFS")
        plan = mapper.prepare(second)
        self.assertEqual(["main.pdf", "roster.pdf"], plan.copied)
        self.assertEqual([], plan.groups)
        held = self.held(second, "main.pdf")
        self.assertIn("TST_2023_LFS", held["receipt"]["copied_from"])

    def test_a_map_of_another_survey_with_an_old_prompt_is_not_copied(self):
        first = self.survey("TST_2023_LFS")
        self.run_map(first, [good_answer()])
        second = self.survey("TST_2024_LFS")
        with mock.patch.object(mapper, "prompt_sha256", return_value="f" * 64):
            plan = mapper.prepare(second)
        self.assertEqual([], plan.copied)
        self.assertEqual(1, len(plan.groups))

    def test_the_stored_map_fits_its_schema(self):
        from jsonschema import Draft202012Validator  # noqa: PLC0415

        survey = self.survey()
        self.run_map(survey, [wrong_quote_answer()] * 3)
        schema = json.loads(mapper.MAP_SCHEMA_PATH.read_text(encoding="utf-8"))
        for name in ("main.pdf", "roster.pdf"):
            errors = list(Draft202012Validator(schema).iter_errors(
                self.held(survey, name)))
            self.assertEqual([], [error.message for error in errors], name)



class TheListTests(MapperCase):
    """Added (2026-11-16, the numbered list of the doc map). Owner,
    2026-11-16: "i want to select from the list of proposed codebooks and
    questionnaire what to create a doc map out of, so like i say 1 2...
    etc". The offers, the plan of a choice, the table and the reader of the
    answer. The two documents of MapperCase share one call group."""

    def test_each_offer_is_the_cost_of_its_document_alone(self):
        plan = mapper.prepare(self.survey(), copy_from_siblings=False)
        offers = mapper.offers(plan)
        self.assertEqual([(1, "main.pdf", 3), (2, "roster.pdf", 1)],
                         [(offer.number, offer.file, offer.pages) for offer in offers])
        for offer in offers:
            alone = mapper.select(plan, [offer.document])
            self.assertEqual((offer.tokens_in, offer.tokens_out),
                             mapper.estimate(alone))
            self.assertEqual(offer.calls, alone.max_calls)
            self.assertEqual(offer.tokens_in + offer.tokens_out, offer.tokens)

    def test_a_choice_sends_only_the_chosen_document(self):
        survey = self.survey()
        plan = mapper.prepare(survey, copy_from_siblings=False)
        roster = next(item for item in plan.to_map if item.file == "roster.pdf")
        chosen = mapper.select(plan, [roster])
        self.assertEqual(["roster.pdf"], [item.file for item in chosen.to_map])
        self.assertEqual([[("roster.pdf", [1])]],
                         [[(chunk.document.file, chunk.pages) for chunk in group]
                          for group in chosen.groups])
        # The choice keeps every document, so the summary counts them all.
        self.assertEqual(plan.documents, chosen.documents)
        # The other direction: the plan of every document is the plan of
        # before, and the plan of the choice did not change it.
        both = mapper.select(plan, list(plan.to_map))
        self.assertEqual(mapper.estimate(plan), mapper.estimate(both))
        self.assertEqual(plan.max_calls, both.max_calls)
        self.assertEqual(2, len(plan.to_map))
        # The answer holds the roster only, as the call sends only its page.
        adapter = fakes.scripted_adapter([{"documents": [good_answer()["documents"][1]]}])
        result = mapper.run_map(chosen, adapter)
        self.assertEqual(["roster.pdf"], result.mapped)
        sent = str(adapter.scripted.requests[0])
        self.assertIn("Household roster", sent)
        self.assertNotIn("A1. During the last 7 days", sent)
        self.assertEqual("1 of 2 documents mapped", mapper.summary_line(chosen, result))
        self.assertEqual(store.OUTLINE_ONLY, self.held(survey, "main.pdf")["status"])
        self.assertEqual(store.MAPPED, self.held(survey, "roster.pdf")["status"])
        # The next plan offers the document that was not chosen.
        again = mapper.prepare(survey, copy_from_siblings=False)
        self.assertEqual(["main.pdf"], [offer.file for offer in mapper.offers(again)])

    def test_no_choice_has_no_call(self):
        plan = mapper.prepare(self.survey(), copy_from_siblings=False)
        chosen = mapper.select(plan, [])
        self.assertEqual(([], [], 0), (chosen.to_map, chosen.groups, chosen.max_calls))

    def test_the_answer_of_the_list(self):
        import docmap_view  # noqa: PLC0415

        read = docmap_view.read_choice
        self.assertEqual(("some", [1, 2]), read("1 2", 3))
        self.assertEqual(("some", [1, 2]), read("1,2", 3))
        self.assertEqual(("some", [1, 2]), read("1-2", 3))
        self.assertEqual(("some", [1, 2]), read(" 2 , 1 ", 3))
        self.assertEqual(("some", [1, 3]), read("1 3", 3))
        self.assertEqual(("some", [1, 2, 3]), read("1 - 3", 3))
        self.assertEqual(("all", [1, 2, 3]), read("all", 3))
        self.assertEqual(("all", [1, 2, 3]), read(" ALL ", 3))
        self.assertEqual(("skip", []), read("", 3))
        self.assertEqual(("skip", []), read("   ", 3))
        for wrong in ("4", "0", "1 4", "yes", "y", "3-1", "1-", "two", "1.5", "-1"):
            with self.subTest(wrong=wrong):
                self.assertEqual(("invalid", []), read(wrong, 3))
        # Added (2026-11-21, check of release 26): "\u00b2" passes isdigit, but
        # int("\u00b2") raises ValueError. A number of more than 4300 digits
        # also raises ValueError in int. A long range past the list is invalid
        # before the set holds it.
        for wrong in ("\u00b2", "1-\u00b2", "\u00b2-3", "1 \u00b2", "\u00b9",
                      "9" * 5000, "1-999999999"):
            with self.subTest(wrong=wrong):
                self.assertEqual(("invalid", []), read(wrong, 3))
        # The other direction: a decimal digit of another script is a number.
        self.assertEqual(("some", [3]), read("\u0663", 3))
        # The prompt is the prompt of the label list of harmonization-prep.
        import prep_screen  # noqa: PLC0415

        self.assertEqual(prep_screen.CHOICE_PROMPT, docmap_view.CHOICE_PROMPT)
        self.assertEqual("The answer is all, numbers from 1 to 3 like 1-3,7, or "
                         "Enter. Type it again.", docmap_view.wrong_line(3))

    def test_the_table_and_the_line_of_the_choice(self):
        import docmap_view  # noqa: PLC0415

        plan = mapper.prepare(self.survey(), copy_from_siblings=False)
        offers = mapper.offers(plan)
        table = docmap_view.offer_table(offers)
        self.assertEqual(3, len(table))
        self.assertEqual(["#", "document", "pages", "calls", "at", "most",
                          "tokens,", "about"], table[0].split())
        self.assertEqual(["1", "main.pdf", "3", f"{offers[0].calls:,}",
                          f"{offers[0].tokens:,}"], table[1].split())
        # The number columns are right-aligned under their header.
        self.assertEqual(len(table[0]), len(table[1]))
        self.assertEqual([], docmap_view.offer_table([]))
        chosen = mapper.select(plan, [offers[1].document])
        tokens_in, tokens_out = mapper.estimate(chosen)
        self.assertEqual(f"You chose 1 document: {chosen.max_calls} call"
                         f"{'' if chosen.max_calls == 1 else 's'} at most, about "
                         f"{tokens_in:,} input tokens and {tokens_out:,} output "
                         "tokens (an estimate, not a measurement).",
                         docmap_view.chosen_line(chosen))

if __name__ == "__main__":
    unittest.main()
