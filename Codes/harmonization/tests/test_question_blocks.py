"""Question reads in real find sessions, with scripted model answers."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).parent
for folder in (HERE, HERE.parent, HERE.parents[1] / "docmap", HERE.parents[1] / "docmap/tests"):
    sys.path.insert(0, str(folder))

import docmap_blocks as blocks
import docmap_fakes as fakes
import docmap_mapper as mapper
import docmap_store as store
import document_access
import geo_fixtures as geo
import questionnaire_extract as qx
import section_session as session
import source_labels
import test_document_map_slice as maps
import test_section_session as sessions
import test_source_labels as labels


class QuestionSessionTests(unittest.TestCase):
    def setUp(self):
        sessions.SectionSessionCase.setUp(self)

    def make_session(self):
        held = {"status": "mapped", "reading": {"mode": "blocks"}, "blocks": [
            {"block_id": f"Q{page}", "kind": "question", "agent": "LS",
             "page": page, "end_page": page, "first_line": 1, "last_line": 1}
            for page in (1, 2)]}
        provider = session.QuestionnaireToolProvider(
            self.shared, {"labor-form": self.pdf}, page_form="once",
            attached=(), block_maps={"labor-form": held})
        with mock.patch.object(session, "QuestionnaireToolProvider", return_value=provider):
            built, _, _ = sessions.SectionSessionCase.make_session(self, lambda _: None)
        return built, provider

    def observe(self, built, request):
        built._observe_request({"request_no": request, "status": "completed",
                                "outcomes": ["dispatched"]})

    def test_session_dispatch_reads_blocks_and_repeats_make_no_progress(self):
        built, provider = self.make_session()
        arguments = {"document_id": "labor-form", "block_ids": ["Q2", "Q1"]}
        self.assertIn("read_blocks", {tool["name"] for tool in built.tools})
        reply = json.loads(str(built.dispatch("read_blocks", arguments)))
        self.observe(built, 1)
        self.assertEqual({"Q1", "Q2"}, {entry["block_id"] for entry in reply})
        self.assertTrue(all("text" in entry for entry in reply))
        self.assertEqual(0, built.consecutive_no_progress)
        repeat = dict(arguments, block_ids=["Q1", "Q2", "Q1"])
        self.assertEqual(built._evidence_read_key("read_blocks", arguments),
                         built._evidence_read_key("read_blocks", repeat))
        self.assertNotEqual(built._evidence_read_key("read_blocks", arguments),
                            built._evidence_read_key("read_blocks", dict(
                                arguments, document_id="another-form")))
        reply = json.loads(str(built.dispatch("read_blocks", repeat)))
        self.observe(built, 2)
        self.assertTrue(all("already read" in entry["note"] for entry in reply))
        self.assertEqual(1, built.consecutive_no_progress)
        self.assertEqual(1, len(built._evidence_reads))
        self.assertEqual(2, provider.pages_read)

    def test_missing_block_is_not_counted_as_evidence(self):
        built, _ = self.make_session()
        reply = json.loads(str(built.dispatch("read_blocks", {
            "document_id": "labor-form", "block_ids": ["Q99"]})))
        self.observe(built, 1)
        self.assertEqual("not in the map", reply[0]["note"])
        self.assertEqual(set(), built._evidence_reads)
        self.assertEqual(1, built.consecutive_no_progress)

    def test_recovered_session_can_read_the_same_block_again(self):
        built, provider = self.make_session()
        arguments = {"document_id": "labor-form", "block_ids": ["Q1"]}
        first = json.loads(str(built.dispatch("read_blocks", arguments)))
        self.observe(built, 1)
        provider.whole_read_chars = session.FILE_READ_BUDGET_CHARS
        built._rehydrate()
        self.assertEqual(set(), provider._block_reads)
        self.assertEqual(set(), built._evidence_reads)
        self.assertEqual(0, provider.whole_read_chars)
        again = json.loads(str(built.dispatch("read_blocks", arguments)))
        self.observe(built, 2)
        self.assertEqual(first, again)
        self.assertEqual(0, built.consecutive_no_progress)
        self.assertEqual(1, len(built._evidence_reads))


class QuestionFindTests(unittest.TestCase):
    def setUp(self):
        sessions.SectionSessionCase.setUp(self)
        document_access.clear_cache()
        self.addCleanup(document_access.clear_cache)

    def keep_map(self):
        held = maps.stored_map(self.digest, "GEO")
        held["reading"] = blocks.decide(mapper.outline_module.Pages(texts=["text " * 2000] * 2), limit=25)
        held["blocks"] = [{"block_id": "Q1", "kind": "question", "agent": "GEO",
                           "page": 1, "first_line": 1, "end_page": 1, "last_line": 1,
                           "lines_on_page": 1}]
        held["sections"]["GEO"].update(blocks=["Q1"], pages=[[1, 1]])
        held["receipt"]["prompt_sha256"] = mapper.block_prompt_sha256()
        held["flags"] = []
        store.save(store.folder_for(self.root), held)

    def test_find_reads_questions_then_page_and_saves_result(self):
        self.keep_map()
        runners = []
        build = geo.write_geo_payload(self)
        script = [[("read_blocks", {"document_id": "labor-form", "block_ids": ["Q1"]})],
                  [("read_questionnaire_pages", {"document_id": "labor-form", "pages": [2]})],
                  [(qx.FIND_TOOL, geo.good_find())]]
        lines = []
        result = qx.find_or_load(self.root, build, section="GEO",
                    runner_factory=geo.factory(runners, script), say=lines.append)
        runner = runners[0]
        self.assertEqual(geo.good_find(), result)
        self.assertEqual([], runner.documents)
        self.assertIn("read_blocks", [tool["name"] for tool in runner.tools])
        self.assertIn("read_questionnaire_pages", [tool["name"] for tool in runner.tools])
        self.assertTrue(any("reading Q1" in text for text in lines))
        self.assertTrue(any("also used page 2" in text for text in lines))
        documents = document_access.document_set(self.root, self.shared)
        self.assertEqual([2], qx.map_slice(self.root, documents, "GEO")["documents"][0]["extra_pages"])

    def test_attached_find_still_offers_whole_page_tools(self):
        runners = []
        result = qx.find_or_load(self.root, geo.write_geo_payload(self), section="GEO",
                    runner_factory=geo.factory(runners, [[(qx.FIND_TOOL, geo.good_find())]]))
        self.assertEqual(geo.good_find(), result)
        self.assertTrue(runners[0].documents)
        names = {tool["name"] for tool in runners[0].tools}
        self.assertTrue({"search_questionnaire", "read_questionnaire_pages"} <= names)

    def test_fallback_map_does_not_stop_find(self):
        self.keep_map()
        folder = store.folder_for(self.root)
        held = store.load(folder, self.digest)
        # Use the current outline version, as a real map build does.
        held["outline"]["outline_version"] = mapper.outline_module.OUTLINE_VERSION
        blocks.save_flag(folder, held, "fallback_pages")
        runners = []
        script = [[("read_questionnaire_pages", {"document_id": "labor-form", "pages": [1, 2]})],
                  [(qx.FIND_TOOL, geo.good_find())]]
        result = qx.find_or_load(self.root, geo.write_geo_payload(self), section="GEO",
                    runner_factory=geo.factory(runners, script))
        self.assertEqual(geo.good_find(), result)
        self.assertNotIn("read_blocks", [tool["name"] for tool in runners[0].tools])

    def test_block_quote_passes_existing_recode_label_check(self):
        # Put the printed option codes inside the excerpt, not in a side log.
        text = "\n".join(["context " * 40] * 12 + ["1 No schooling 2 Primary"] + ["context " * 40] * 20)
        pdf = fakes.write_pdf(self.root / "labels.pdf", [text])
        sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
        manifest = {"documents": [{"id": "labor-form", "ref": "labels.pdf", "sha256": sha,
                                    "size": pdf.stat().st_size, "pages": 1}]}
        held = {"status": "mapped", "reading": {"mode": "blocks"}, "blocks": [
            {"block_id": "Q7", "kind": "question", "agent": "EDU", "page": 1,
             "end_page": 1, "first_line": 13, "last_line": 13}]}
        provider = session.QuestionnaireToolProvider({"questionnaires": manifest},
                    {"labor-form": pdf}, page_form="once", attached=(), block_maps={"labor-form": held})
        row = json.loads(provider.read_blocks({"document_id": "labor-form", "block_ids": ["Q7"]}).reply)[0]
        proposal = labels.with_source(labels.recode(), page=1)
        profiles = {"re_ed": source_labels.observed_labels(labels.profile({1: "", 2: ""}))}
        texts = lambda document_id, page: [row["text"]]
        self.assertEqual([], source_labels.problems(proposal, profiles, texts))
        wrong = copy.deepcopy(proposal)
        wrong["evidence"][-1]["quote"] = "An invented option not on the page"
        self.assertTrue(source_labels.problems(wrong, profiles, texts))
