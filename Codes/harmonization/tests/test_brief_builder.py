"""Tests for the brief builder. No model, no network.

The fixture survey, its index, its candidates file, its GLD page and
its dataset are hand-written and invented; see brief_fixtures. The
sentinel tests prove the boundary the design note draws: metadata and
aggregates only, no raw data value in a brief.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import brief as brief_mod  # noqa: E402
import brief_fixtures as fx  # noqa: E402


class BriefCase(unittest.TestCase):
    """One temporary fixture survey per test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.paths = fx.write_survey(self.root)

    def tearDown(self):
        self._tmp.cleanup()


class TestBuildBrief(BriefCase):
    def test_the_brief_holds_the_six_blocks_in_order(self):
        brief = brief_mod.build_brief("wage", self.paths)
        names = [block["name"] for block in brief["blocks"]]
        self.assertEqual(names, list(brief_mod.BLOCK_NAMES))
        self.assertEqual(brief["variable"], "wage")
        self.assertEqual(brief["survey"], fx.SURVEY)

    def test_a_resolved_gate_summary_enters_the_survey_context_block(self):
        gate_path = Path(self.paths["cards_dir"]).parent / "critical-gate.json"
        gate_path.write_text(json.dumps({
            "state": "resolved",
            "findings": [{"variable": "weight",
                          "sentence": "the variable weight is not "
                                      "available in the data"}],
            "decisions": [
                {"variable": "weight", "action": "confirm_missing",
                 "actor": "Angelo"},
                {"variable": "weight", "action": "waive",
                 "actor": "Angelo", "note": "no usable weight"}],
        }), encoding="utf-8")
        brief = brief_mod.build_brief("wage", self.paths)
        blocks = {block["name"]: block for block in brief["blocks"]}
        summary = blocks["survey_context"]["content"]["critical_gate"]
        self.assertIn("weight is missing and waived", summary)
        self.assertIn("unweighted", summary)
        parts = brief_mod.prompt_parts(brief)
        context_part = next(part for part in parts
                            if part.get("block") == "survey_context")
        self.assertIn("weight is missing and waived", context_part["text"])

    def test_a_clear_gate_adds_no_summary_to_the_brief(self):
        gate_path = Path(self.paths["cards_dir"]).parent / "critical-gate.json"
        gate_path.write_text(json.dumps({
            "state": "clear", "findings": [], "decisions": []}),
            encoding="utf-8")
        brief = brief_mod.build_brief("wage", self.paths)
        blocks = {block["name"]: block for block in brief["blocks"]}
        self.assertNotIn("critical_gate",
                         blocks["survey_context"]["content"])

    def test_the_saved_file_equals_the_returned_brief(self):
        brief = brief_mod.build_brief("wage", self.paths)
        saved_path = brief_mod.brief_path(self.paths, "wage")
        self.assertTrue(saved_path.is_file())
        saved = json.loads(saved_path.read_text(encoding="utf-8"))
        self.assertEqual(saved, brief)

    def test_the_blocks_carry_their_content(self):
        brief = brief_mod.build_brief("wage", self.paths)
        blocks = {block["name"]: block for block in brief["blocks"]}
        self.assertEqual(blocks["system"]["text"], brief_mod.SYSTEM_TEXT)
        self.assertIn("VAR-wage", blocks["gld_knowledge"]["file"])
        self.assertIn("GLD variable for the wage",
                      blocks["gld_knowledge"]["guidance"])
        self.assertEqual(
            blocks["gld_knowledge"]["contract"]["identity"]
            ["variable_name"], "wage")
        self.assertEqual(len(blocks["gld_knowledge"]["contract_sha256"]),
                         64)
        self.assertEqual(blocks["survey_context"]["content"]["survey"],
                         fx.SURVEY)
        self.assertEqual(blocks["candidates"]["entry"]["provided"]
                         ["variable"], "wage_amt")
        self.assertEqual(blocks["task_and_schemas"]["task"],
                         brief_mod.TASK_TEXT)
        self.assertEqual(blocks["task_and_schemas"]
                         ["classification_schema"]["title"],
                         "classification_facts")
        self.assertEqual(blocks["task_and_schemas"]
                         ["coding_answer_schema"]["title"],
                         "coding_answer")
        self.assertEqual(blocks["task_and_schemas"]
                         ["variable_contract_schema"]["title"],
                         "variable_contract")

    def test_the_evidence_pack_cites_the_questions_and_pages(self):
        brief = brief_mod.build_brief("wage", self.paths)
        pack = brief["blocks"][4]
        cited = [entry["id"] for entry in pack["questions"]]
        self.assertEqual(cited, ["B5_q3", "B5_q4", "B5_q5"])
        self.assertEqual(pack["pages"],
                         [{"document": "QRV_2020_LFS_Q-Household.pdf",
                           "page": 31},
                          {"document": "QRV_2020_LFS_Q-Household.pdf",
                           "page": 32}])
        self.assertEqual(pack["upstream_cards"],
                         [{"variable": "age", "case": "A",
                           "display_case": "A", "state": "approved"}])

    def test_the_response_card_carries_counts_and_labels(self):
        brief = brief_mod.build_brief("wage", self.paths)
        pack = brief["blocks"][4]
        by_name = {entry["variable"]: entry
                   for entry in pack["response_card"]}
        self.assertEqual(set(by_name),
                         {"wage_amt", "pay_note", "b5_q5"})
        bracket = by_name["b5_q5"]
        self.assertEqual(bracket["total_obs"], 60)
        self.assertEqual(bracket["missing"], 0)
        self.assertEqual(bracket["variable_label"], "Weekly wage bracket")
        labels = {row["value_label"] for row in bracket["categories"]}
        self.assertIn("Bracket 20-100", labels)
        self.assertEqual(sum(row["n_obs"]
                             for row in bracket["categories"]), 60)

    def test_no_raw_data_value_enters_the_brief_or_the_parts(self):
        """The two sentinels sit in data cells. Neither may appear
        anywhere in the brief, the saved file or the prompt parts."""
        brief = brief_mod.build_brief("wage", self.paths)
        parts = brief_mod.prompt_parts(brief)
        for name, text in (
                ("the brief", json.dumps(brief)),
                ("the saved file",
                 brief_mod.brief_path(self.paths, "wage").read_text(
                     encoding="utf-8")),
                ("the prompt parts", json.dumps(parts))):
            self.assertNotIn("424242", text,
                             f"the number sentinel leaked into {name}")
            self.assertNotIn(fx.SENTINEL_TEXT, text,
                             f"the string sentinel leaked into {name}")

    def test_a_string_variable_lists_no_values(self):
        brief = brief_mod.build_brief("wage", self.paths)
        pack = brief["blocks"][4]
        note = next(entry for entry in pack["response_card"]
                    if entry["variable"] == "pay_note")
        self.assertEqual(note["categories"], [])
        self.assertEqual(note["string_values_not_listed"], 3)
        self.assertEqual(note["total_obs"], 60)

    def test_a_continuous_variable_carries_no_value_fields(self):
        brief = brief_mod.build_brief("wage", self.paths)
        pack = brief["blocks"][4]
        amount = next(entry for entry in pack["response_card"]
                      if entry["variable"] == "wage_amt")
        for field in ("mean", "min", "max"):
            self.assertNotIn(field, amount)
        self.assertEqual(amount["nonmissing"], 60)


class TestPromptParts(BriefCase):
    def test_the_parts_follow_the_block_order(self):
        brief = brief_mod.build_brief("wage", self.paths)
        parts = brief_mod.prompt_parts(brief)
        text_blocks = [part["block"] for part in parts
                       if part["type"] == "text"]
        self.assertEqual(text_blocks, list(brief_mod.BLOCK_NAMES))
        files = [part for part in parts if part["type"] == "input_file"]
        self.assertEqual([part["page"] for part in files], [31, 32])
        for part in files:
            self.assertEqual(set(part), {"type", "document", "page"})

    def test_nothing_is_sent_and_no_bytes_are_read(self):
        """An input_file part is a reference: document name and page
        number. No base64 and no path to a split page exists."""
        brief = brief_mod.build_brief("wage", self.paths)
        parts = brief_mod.prompt_parts(brief)
        self.assertNotIn("base64", json.dumps(parts))

    def test_the_prompt_marks_contract_and_guidance_roles(self):
        packet = brief_mod.build_brief("wage", self.paths)
        part = next(item for item in brief_mod.prompt_parts(packet)
                    if item.get("block") == "gld_knowledge")
        self.assertIn("BINDING CONTRACT (machine-enforced)", part["text"])
        self.assertIn("GUIDANCE (explanatory)", part["text"])

    def test_the_task_prompt_includes_all_three_output_schemas(self):
        packet = brief_mod.build_brief("wage", self.paths)
        part = next(item for item in brief_mod.prompt_parts(packet)
                    if item.get("block") == "task_and_schemas")
        self.assertIn('"title": "classification_facts"', part["text"])
        self.assertIn('"title": "coding_answer"', part["text"])
        self.assertIn('"title": "variable_contract"', part["text"])


class TestMissingArtifacts(BriefCase):
    def test_a_missing_candidates_file_names_the_file(self):
        paths = dict(self.paths)
        paths["candidates"] = self.root / "gone.json"
        with self.assertRaises(ValueError) as caught:
            brief_mod.build_brief("wage", paths)
        self.assertIn("the brief for wage needs the candidates file",
                      str(caught.exception))
        self.assertIn("gone.json", str(caught.exception))

    def test_a_missing_gld_page_names_the_page(self):
        with self.assertRaises(ValueError) as caught:
            brief_mod.build_brief("hours", self.paths)
        self.assertIn("VAR-hours.md", str(caught.exception))

    def test_a_variable_without_a_candidates_entry_refuses(self):
        (Path(self.paths["gld_schema"]) / "LAB"
         / "VAR-empstat.md").write_text(fx.gld_page("empstat"),
                                        encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            brief_mod.build_brief("empstat", self.paths)
        self.assertIn("the candidates entry for empstat",
                      str(caught.exception))

    def test_a_cited_question_missing_from_the_index_refuses(self):
        (Path(self.paths["gld_schema"]) / "LAB"
         / "VAR-orphan.md").write_text(fx.gld_page("orphan"),
                                       encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            brief_mod.build_brief("orphan", self.paths)
        self.assertIn("cite the question B9_q9", str(caught.exception))

    def test_a_missing_dataset_names_the_file(self):
        (Path(self.paths["data_dir"]) / "persons.dta").unlink()
        with self.assertRaises(ValueError) as caught:
            brief_mod.build_brief("wage", self.paths)
        self.assertIn("the dataset persons.dta", str(caught.exception))
        self.assertIn("does not exist", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
