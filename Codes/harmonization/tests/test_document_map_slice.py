"""The map slice in the section find and the LS read (document map, step 3).

Added (2026-10-06, document map). No model call and no network call: the
runners are scripted. Both directions are tested:

* a survey with no stored map: the opening has the keys of before and no
  ``document_map``, and the system prompt has no map passage and no marker;
* a survey with a stored map: the opening holds the slice of the section,
  the prompt holds the passage ("read first", never "read only"), and after
  the accepted find the free recall check writes recall.jsonl;
* the LS read gets the LS slice.

The map is written by the test with invented facts for the fixture PDF.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "docmap"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import docmap_mapper  # noqa: E402
import docmap_store  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import test_questionnaire_extract as read_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402

PASSAGE = "`document_map` in the first message maps the documents"
BEFORE_KEYS = {"message_type", "agent", "section", "survey_id",
               "section_brief", "column_index", "questionnaires"}


def stored_map(digest: str, agent: str) -> dict:
    return {
        "schema_version": docmap_store.SCHEMA_VERSION, "status": "mapped",
        "document": {"sha256": digest, "file": "labor.pdf",
                     "folder": "Questionnaires", "kind": "pdf", "pages": 2,
                     "doc_type": None},
        "outline": {"outline_version": 1, "image_pages": []},
        "features": {"skip_rules": {"state": "unknown", "source": "code"}},
        "summary": "The labor form of the fixture.",
        "sections": {agent: {
            "pages": [[1, 2]], "filter": [],
            "anchor": {"page": 1, "quote": "Q1 Did you work for pay",
                       "check": "checked"},
            "skip_rules": None, "min_age": None,
            "reference_period": {"page": 1, "quote": "last week",
                                 "value": "last week", "check": "checked"},
            "universe": None, "not_printed": ["urban_rural"]}},
        "receipt": {"prompt_sha256": docmap_mapper.prompt_sha256(),
                    "calls": 1},
    }


class FindSliceTests(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)

    def store_map(self, agent: str) -> Path:
        folder = docmap_store.folder_for(self.root)
        docmap_store.save(folder, stored_map(self.digest, agent))
        return folder

    def run_find(self):
        runners = []
        build = geo.write_geo_payload(self)
        find = qx.find_or_load(self.root, build, section="GEO",
                               runner_factory=geo.factory(
                                   runners, [[(qx.FIND_TOOL, geo.good_find())]]))
        return find, runners[0]

    def test_no_stored_map_keeps_the_opening_and_the_prompt(self):
        _, runner = self.run_find()
        opening = json.loads(runner.texts[0])
        self.assertEqual(BEFORE_KEYS, set(opening))
        self.assertNotIn("document_map", runner.texts[0])
        self.assertNotIn(PASSAGE, runner.system)
        self.assertNotIn("<!-- map", runner.system)
        self.assertNotIn("<!-- end map", runner.system)
        self.assertFalse((docmap_store.folder_for(self.root)
                          / docmap_store.RECALL).exists())

    def test_a_stored_map_adds_the_slice_and_the_passage(self):
        folder = self.store_map("GEO")
        _, runner = self.run_find()
        opening = json.loads(runner.texts[0])
        self.assertEqual(BEFORE_KEYS | {"document_map"}, set(opening))
        entry = opening["document_map"]["documents"][0]
        self.assertEqual("GEO", opening["document_map"]["section"])
        self.assertEqual(("labor-form", "1-2"), (entry["document_id"],
                                                 entry["pages"]))
        self.assertEqual(["urban_rural"], entry["not_printed"])
        self.assertIn(PASSAGE, runner.system)
        self.assertIn("Read that page before you use the fact", runner.system)
        self.assertNotIn("<!-- map", runner.system)
        # The free recall check ran after the accepted find.
        lines = docmap_store.read_lines(folder, docmap_store.RECALL)
        self.assertEqual(1, len(lines))
        self.assertEqual(("GEO", [1, 2], [], 1.0),
                         (lines[0]["agent"], lines[0]["cited"],
                          lines[0]["outside"], lines[0]["recall"]))

    def test_a_map_of_another_section_gives_a_hint_only(self):
        self.store_map("LS")
        _, runner = self.run_find()
        entry = json.loads(runner.texts[0])["document_map"]["documents"][0]
        self.assertEqual("none (hint)", entry["questions"])
        self.assertNotIn("pages", entry)

    def test_the_prompt_marker_rule(self):
        text = qx.FIND_PROMPT.read_text(encoding="utf-8")
        without = qx.prompt_for_map(text, False)
        within = qx.prompt_for_map(text, True)
        self.assertNotIn(PASSAGE, without)
        self.assertIn(PASSAGE, within)
        for held in (without, within):
            self.assertNotIn("<!-- map -->", held)
            self.assertNotIn("<!-- end map -->", held)
        # Only the passage differs.
        self.assertEqual(len(text) - len(without),
                         len("<!-- map -->\n") + len("<!-- end map -->\n")
                         + (len(within) - len(without)))

    def test_no_routing_asks_one_search_in_both_prompts(self):
        # Added (2026-10-07, check round 2). Code does not find routing in
        # words with no id, so `no_routing` never stops the search for a
        # skip rule.
        for path in (qx.FIND_PROMPT, qx.PROMPT):
            within = qx.prompt_for_map(path.read_text(encoding="utf-8"), True)
            self.assertIn("`no_routing` true means", within, path.name)
            self.assertIn("Search that document one time for a skip rule",
                          within, path.name)
            self.assertNotIn("Do not search that document for skip rules",
                             within, path.name)

    def test_every_absence_is_a_hint_in_both_prompts(self):
        # Added (2026-10-07, check round 3). Code proves no absence. Both
        # prompts call every absence a hint, a hint never lets the reader
        # skip a page or a document, and no prompt names the absence of
        # coded options.
        for path in (qx.FIND_PROMPT, qx.PROMPT):
            within = " ".join(qx.prompt_for_map(
                path.read_text(encoding="utf-8"), True).split())
            self.assertIn('Every absence in the map is a hint: `not_printed`, '
                          '`questions` "none (hint)" and `no_routing`.',
                          within, path.name)
            self.assertIn("A hint never lets you skip a page or a document",
                          within, path.name)
            self.assertIn("in a column of codes", within, path.name)
            self.assertNotIn("no_coded_options", within, path.name)

    def test_a_code_absence_reaches_the_find_only_as_a_hint(self):
        # Added (2026-10-07, check round 3). A stored map where code found
        # no routing line and no coded option line: the find still gets its
        # pages, `no_routing` (a hint in the prompt) and no
        # `no_coded_options`.
        held = stored_map(self.digest, "GEO")
        held["features"] = {
            "skip_rules": {"state": "absent", "check": "hint",
                           "source": "code"},
            "code_lists": {"state": "absent", "check": "hint",
                           "source": "code"}}
        docmap_store.save(docmap_store.folder_for(self.root), held)
        _, runner = self.run_find()
        entry = json.loads(runner.texts[0])["document_map"]["documents"][0]
        self.assertEqual("1-2", entry["pages"])
        self.assertIs(True, entry["no_routing"])
        self.assertNotIn("no_coded_options", entry)
        self.assertNotIn("no_coded_options", runner.system)
        self.assertIn("A hint never lets you skip a page",
                      " ".join(runner.system.split()))


class ReadSliceTests(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)

    def read(self):
        runners = []
        texts = []

        def factory(_provider, system, tools, dispatch, *, observer=None):
            runner = read_tests.ReadRunner(dispatch, observer,
                                           [read_tests.good_extract()])
            runner.system = system
            original = runner.run_turn

            def run_turn(text, *, retry_text=None):
                texts.append(text)
                return original(text, retry_text=retry_text)

            runner.run_turn = run_turn
            runners.append(runner)
            return runner

        work = self.root / "Work" / "harmonization"
        folder = self.root / "payload"
        folder.mkdir()
        (folder / "shared.json").write_text(json.dumps(self.shared))
        (folder / "task.json").write_text(json.dumps(self.task))
        payload = SimpleNamespace(revision="c" * 64,
                                  shared_path=folder / "shared.json",
                                  task_paths={"lstatus": folder / "task.json"})
        with mock.patch.object(qx, "_harmonization_root", return_value=work):
            qx.read_or_load(self.root, payload, runner_factory=factory)
        return runners[0], texts[0]

    def test_the_ls_read_gets_the_ls_slice(self):
        folder = docmap_store.folder_for(self.root)
        docmap_store.save(folder, stored_map(self.digest, "LS"))
        runner, opening = self.read()
        held = json.loads(opening)["document_map"]
        self.assertEqual("LS", held["section"])
        self.assertEqual('last week (p1: "last week")',
                         held["documents"][0]["facts"]["reference_period"])
        self.assertIn(PASSAGE, runner.system)
        lines = docmap_store.read_lines(folder, docmap_store.RECALL)
        self.assertEqual(["LS"], [line["agent"] for line in lines])

    def test_the_ls_read_with_no_map_keeps_its_opening(self):
        runner, opening = self.read()
        self.assertNotIn("document_map", opening)
        self.assertNotIn(PASSAGE, runner.system)


if __name__ == "__main__":
    unittest.main()
