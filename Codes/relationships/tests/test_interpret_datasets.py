#!/usr/bin/env python3
"""Tests for the interpretation step. No model, no network, no billable
call anywhere: every test injects a fake adapter that counts its calls,
and every survey is a small constructed fixture. The IND PLFS shape,
per-file suffixed key names, is the canonical case.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd
import pyreadstat

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import interpret_datasets as interp

SCRATCH = Path("/private/tmp/claude-501/-Users-angelosantos-Downloads/"
               "9c95aadc-feeb-4bc5-8c03-3b25a805b5ea/scratchpad/f8fixtures")

# Sentinel DATA VALUES. They exist only inside the fixture's data cells
# and completeness value lists, so one substring check proves no data
# value reaches the packet.
SECRET_TEXT = "ZQV9SECRET"
SECRET_NUMBER = 987654321


def fixture_dir() -> Path:
    """A fresh folder for one test's fixture survey.

    The build rule for this feature keeps fixtures under the scratchpad
    f8fixtures folder. On a machine without that folder the fixtures
    fall back to the system temp directory. No test touches a real
    survey either way.
    """
    try:
        SCRATCH.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(dir=SCRATCH))
    except OSError:
        return Path(tempfile.mkdtemp())


class FakeUsage:
    input_tokens = 111
    output_tokens = 22

    def as_dict(self):
        return {"input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens}


class FakeOutcome:
    def __init__(self, obj, valid=True, errors=()):
        self.obj = obj
        self.valid = valid
        self.errors = tuple(errors)
        self.usage = FakeUsage()


class FakeAdapter:
    """Counts every classify call, so a test can prove zero were made.
    An Exception in the outcome list is raised instead of returned."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0
        self.packets = []

    def classify(self, packet):
        self.calls += 1
        self.packets.append(packet)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def attribution(self):
        return {"provider": "fake"}


def good_answer() -> dict:
    """The alias hypothesis, in the shape the model returns (no source
    field; the module stamps that)."""
    return {
        "roles": [
            {"dataset": "household.dta", "role": "household file",
             "evidence": "sampling_design.txt lists the household file"},
            {"dataset": "person.dta", "role": "person roster",
             "evidence": "sampling_design.txt lists the person file"},
        ],
        "hypotheses": [
            {"kind": "merge", "left": "person.dta",
             "right": "household.dta",
             "left_key": ["fsu_p", "seg_p", "hhno_p"],
             "right_key": ["fsu_h", "seg_h", "hhno_h"],
             "expected": "m:1", "certainty": "sure",
             "evidence": "sampling_design.txt: the keys carry the "
                         "suffix _p in the person file and _h in the "
                         "household file"},
        ],
    }


def relationships_report() -> dict:
    """The static report, hand-built in the shape analyze() serializes.
    Two singletons, the per_file_suffixes candidates recorded."""
    return {
        "datasets": [
            {"name": "household.dta", "rows": 12, "variables": 5,
             "gld_shaped": 1,
             "signals": [{"variable": "region",
                          "gld_target": "strata/psu",
                          "why": "a small integer code on many rows"}],
             "verdict": "CONSIDER", "why": "1 GLD-shaped variable(s)"},
            {"name": "person.dta", "rows": 40, "variables": 6,
             "gld_shaped": 2,
             "signals": [{"variable": "age", "gld_target": "age",
                          "why": "integers 0-95"},
                         {"variable": "sex",
                          "gld_target": "a binary (sex/urban/employed)",
                          "why": "two codes"}],
             "verdict": "CONSIDER", "why": "2 GLD-shaped variable(s)"},
        ],
        "merge_sets": [
            {"set": "household.dta", "members": ["household.dta"],
             "links": []},
            {"set": "person.dta", "members": ["person.dta"], "links": []},
        ],
        "appends": [],
        "links": [],
        "searched_candidates": [
            {"a": "household.dta", "b": "person.dta",
             "reason": "per_file_suffixes",
             "candidates": [
                 {"in_a": "fsu_h", "in_b": "fsu_p", "stem": "fsu"},
                 {"in_a": "seg_h", "in_b": "seg_p", "stem": "seg"},
                 {"in_a": "hhno_h", "in_b": "hhno_p", "stem": "hhno"}]},
        ],
        "issues": [],
    }


def completeness_summary(dataset: str, records: list[dict]) -> dict:
    return {"survey": "IND_2023_PLFS", "dataset": dataset,
            "counts": {"variables": len(records), "unresolved": 0},
            "variables": records}


def person_records(fsu_distinct: int = 12) -> list[dict]:
    """The sentinels ride on records of real columns, one that gets
    full detail (fsu_p) and one that does not (sex), so a serializer
    that copied whole records would leak in both tiers."""
    return [
        {"variable": "fsu_p", "variable_label": "First stage unit",
         "distinct_values": fsu_distinct,
         "observed_values": [SECRET_TEXT, SECRET_NUMBER],
         "unlabelled_values": [SECRET_TEXT]},
        {"variable": "sex", "variable_label": "Sex of the member",
         "distinct_values": 2,
         "observed_values": [SECRET_NUMBER],
         "unlabelled_values": []},
    ]


class InterpretCase(unittest.TestCase):
    def setUp(self) -> None:
        self.base = fixture_dir()
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.root = self.base / "IND_2023_PLFS_V01_M"
        self.stata = self.root / "Data" / "Stata"
        self.stata.mkdir(parents=True)
        self.metadata = self.base / "metadata"
        self.metadata.mkdir()
        self.build_datasets()
        self.build_documents()
        self.write_metadata()

    def build_datasets(self) -> None:
        person = pd.DataFrame({
            "fsu_p": [SECRET_NUMBER + i // 4 for i in range(40)],
            "seg_p": [1 + i % 2 for i in range(40)],
            "hhno_p": [1 + i // 4 for i in range(40)],
            "personno": [1 + i % 4 for i in range(40)],
            "age": [20 + i % 50 for i in range(40)],
            "sex": [1 + i % 2 for i in range(40)],
        })
        pyreadstat.write_dta(
            person, str(self.stata / "person.dta"),
            column_labels={"fsu_p": "First stage unit",
                           "seg_p": "Segment", "hhno_p": "Household no",
                           "personno": "Person number", "age": "Age",
                           "sex": "Sex"},
            variable_value_labels={"sex": {1: "Male", 2: "Female"}})
        household = pd.DataFrame({
            "fsu_h": [SECRET_NUMBER + i // 2 for i in range(12)],
            "seg_h": [1 + i % 2 for i in range(12)],
            "hhno_h": [1 + i // 2 for i in range(12)],
            "hhsize": [4] * 12,
            "region": [1 + i % 3 for i in range(12)],
        })
        pyreadstat.write_dta(
            household, str(self.stata / "household.dta"),
            column_labels={"fsu_h": "First stage unit",
                           "seg_h": "Segment", "hhno_h": "Household no",
                           "hhsize": "Household size", "region": "Region"},
            variable_value_labels={"region": {1: "North", 2: "South",
                                              3: "East"}})

    def build_documents(self) -> None:
        doc = self.root / "Doc"
        doc.mkdir()
        (doc / "sampling_design.txt").write_text(
            "Sampling design of the survey.\n"
            "Households are identified by fsu, seg and hhno.\n"
            "The person file names the keys fsu_p, seg_p and hhno_p.\n"
            "The household file names them fsu_h, seg_h and hhno_h.\n",
            encoding="utf-8")
        # A hinted document under Data/ must be refused.
        (self.root / "Data" / "codebook.txt").write_text(
            "a codebook that sits in the data tree", encoding="utf-8")
        # A hinted bare tabular file outside Doc/ must be refused.
        (self.root / "sampling_frame.csv").write_text(
            "fsu,seg\n1,1\n", encoding="utf-8")

    def write_metadata(self, flat: bool = False,
                       fsu_distinct: int = 12) -> None:
        (self.metadata / "dataset_relationships.json").write_text(
            json.dumps(relationships_report(), indent=2),
            encoding="utf-8")
        nested = self.metadata / "variable_completeness"
        if nested.is_dir():
            shutil.rmtree(nested)
        flat_path = self.metadata / "variable_completeness.json"
        flat_path.unlink(missing_ok=True)
        person = completeness_summary("Data/Stata/person.dta",
                                      person_records(fsu_distinct))
        household = completeness_summary(
            "Data/Stata/household.dta",
            [{"variable": "region", "variable_label": "Region",
              "distinct_values": 3,
              "observed_values": [1, 2, 3], "unlabelled_values": []}])
        if flat:
            flat_path.write_text(json.dumps(person, indent=2),
                                 encoding="utf-8")
            return
        for name, summary in (("person", person),
                              ("household", household)):
            target = nested / name
            target.mkdir(parents=True)
            (target / "variable_completeness.json").write_text(
                json.dumps(summary, indent=2), encoding="utf-8")

    def run_step(self, adapter):
        return interp.run_interpretation(self.stata, self.metadata,
                                         adapter, self.root)

    def sidecar(self) -> dict:
        return json.loads(
            (self.metadata / interp.SIDECAR_JSON).read_text(
                encoding="utf-8"))


class TestValidAnswer(InterpretCase):
    def test_a_valid_answer_yields_hypotheses_and_sidecars(self) -> None:
        adapter = FakeAdapter([FakeOutcome(good_answer())])
        result = self.run_step(adapter)
        self.assertEqual("proposals_ready", result["status"])
        self.assertEqual(1, result["calls_made"])
        self.assertEqual(1, adapter.calls)
        # The contract keys are all present.
        self.assertLessEqual({"status", "hypotheses", "calls_made",
                              "roles"}, set(result))
        hypothesis = result["hypotheses"][0]
        self.assertEqual("interpretation", hypothesis["source"])
        self.assertEqual(["fsu_p", "seg_p", "hhno_p"],
                         hypothesis["left_key"])
        self.assertEqual(2, len(result["roles"]))
        written = self.sidecar()
        self.assertEqual("proposals_ready", written["status"])
        self.assertEqual(hypothesis, written["hypotheses"][0])
        # Tokens in and out are recorded per call.
        self.assertEqual(111, written["calls"][0]["input_tokens"])
        self.assertEqual(22, written["calls"][0]["output_tokens"])
        md = (self.metadata / interp.SIDECAR_MD).read_text(
            encoding="utf-8")
        self.assertIn("sampling_design.txt", md)
        self.assertIn("fsu_p", md)
        self.assertIn("unmeasured proposals", md)
        # The runlog carries one entry of the interpretation kind.
        log = (self.metadata / "data_log.jsonl").read_text(
            encoding="utf-8")
        self.assertIn('"interpretation"', log)

    def test_refused_documents_carry_honest_notes(self) -> None:
        adapter = FakeAdapter([FakeOutcome(good_answer())])
        result = self.run_step(adapter)
        used = [doc["file"] for doc in result["documents_used"]]
        self.assertEqual([str(Path("Doc") / "sampling_design.txt")], used)
        notes = {doc["file"]: doc["note"]
                 for doc in result["documents_skipped"]}
        self.assertEqual("under a Data directory; refused",
                         notes[str(Path("Data") / "codebook.txt")])
        self.assertIn("did not classify as documentation",
                      notes["sampling_frame.csv"])

    def test_a_tabular_file_filed_under_doc_is_accepted(self) -> None:
        """The refusal must not block correct work: the doc check files
        documentation under Doc/, and a codebook.csv there qualifies."""
        (self.root / "Doc" / "codebook.csv").write_text(
            "variable,label\nfsu_p,First stage unit\n", encoding="utf-8")
        candidates, refused = interp.find_documents(self.root,
                                                    self.metadata)
        files = [entry["file"] for entry in candidates]
        self.assertIn(str(Path("Doc") / "codebook.csv"), files)
        refused_files = [entry["file"] for entry in refused]
        self.assertNotIn(str(Path("Doc") / "codebook.csv"),
                         refused_files)

    def test_an_archived_document_is_never_a_candidate(self) -> None:
        """An archived document is out of the run. The same file under
        Doc/Technical stays a candidate, so the rule blocks only the
        archive. The lowercase folder name counts too."""
        text = "fsu_p First stage unit\n"
        for folder in ("Archive", "archive"):
            archived = self.root / "Doc" / folder / "codebook_2022.txt"
            archived.parent.mkdir(parents=True, exist_ok=True)
            archived.write_text(text, encoding="utf-8")
        filed = self.root / "Doc" / "Technical" / "codebook_2022.txt"
        filed.parent.mkdir(parents=True, exist_ok=True)
        filed.write_text(text, encoding="utf-8")
        for root in (self.root, self.root / "Doc"):
            candidates, refused = interp.find_documents(root, self.metadata)
            listed = [entry["file"] for entry in candidates + refused]
            self.assertEqual([], [name for name in listed
                                  if "archive" in name.lower()])
            self.assertIn(str(filed.relative_to(root)),
                          [entry["file"] for entry in candidates])

    def test_no_data_value_enters_the_packet(self) -> None:
        adapter = FakeAdapter([FakeOutcome(good_answer())])
        self.run_step(adapter)
        text = adapter.packets[0]["content"]["text"]
        self.assertNotIn(SECRET_TEXT, text)
        self.assertNotIn(str(SECRET_NUMBER), text)
        self.assertNotIn("observed_values", text)
        self.assertNotIn("unlabelled_values", text)
        # The metadata itself did arrive: labels, signals, candidates.
        self.assertIn("First stage unit", text)
        self.assertIn("per_file_suffixes", text)
        self.assertIn('"distinct_values": 12', text)
        self.assertIn("gld_signal", text)

    def test_duplicate_and_self_proposals_are_dropped(self) -> None:
        answer = good_answer()
        answer["hypotheses"].append(
            dict(answer["hypotheses"][0]))  # an exact duplicate
        answer["hypotheses"].append(
            {"kind": "merge", "left": "person.dta", "right": "person.dta",
             "left_key": ["personno"], "right_key": ["personno"],
             "expected": None, "certainty": "unsure",
             "evidence": "invented by the fake"})
        adapter = FakeAdapter([FakeOutcome(answer)])
        result = self.run_step(adapter)
        self.assertEqual("proposals_ready", result["status"])
        self.assertEqual(1, len(result["hypotheses"]))
        notes = [item["note"] for item in result["dropped"]]
        self.assertEqual(2, len(notes))
        self.assertTrue(any("exact duplicate" in note for note in notes))
        self.assertTrue(any("one file on both sides" in note
                            for note in notes))
        md = (self.metadata / interp.SIDECAR_MD).read_text(
            encoding="utf-8")
        self.assertIn("Dropped from the model's answer", md)

    def test_the_flat_completeness_layout_is_read_too(self) -> None:
        self.write_metadata(flat=True, fsu_distinct=37)
        adapter = FakeAdapter([FakeOutcome(good_answer())])
        self.run_step(adapter)
        text = adapter.packets[0]["content"]["text"]
        self.assertIn('"distinct_values": 37', text)


class TestZeroCallPaths(InterpretCase):
    def test_a_cache_hit_makes_zero_calls_and_reproduces_the_sidecars(
            self) -> None:
        first = FakeAdapter([FakeOutcome(good_answer())])
        self.run_step(first)
        before = self.sidecar()["hypotheses"]
        # An empty outcome list: one call would raise IndexError.
        second = FakeAdapter([])
        result = self.run_step(second)
        self.assertEqual(0, second.calls)
        self.assertEqual(0, result["calls_made"])
        self.assertEqual(1, result["cache_hits"])
        self.assertEqual("proposals_ready", result["status"])
        self.assertEqual(before, self.sidecar()["hypotheses"])

    def test_no_readable_documents_makes_zero_adapter_calls(self) -> None:
        shutil.rmtree(self.root / "Doc")
        adapter = FakeAdapter([])
        result = self.run_step(adapter)
        self.assertEqual("no_readable_documents", result["status"])
        self.assertEqual(0, adapter.calls)
        self.assertEqual(0, result["calls_made"])
        self.assertEqual([], result["hypotheses"])
        md = (self.metadata / interp.SIDECAR_MD).read_text(
            encoding="utf-8")
        self.assertIn("Zero billable calls were made", md)


class TestFailurePaths(InterpretCase):
    def seed_stale_sidecars(self) -> None:
        (self.metadata / interp.SIDECAR_JSON).write_text(
            json.dumps({"hypotheses": [{"left": "YESTERDAY_HYP"}]}),
            encoding="utf-8")
        (self.metadata / interp.SIDECAR_MD).write_text(
            "YESTERDAY_HYP", encoding="utf-8")

    def assert_no_partial_sidecar(self, status: str) -> None:
        written = self.sidecar()
        self.assertEqual(status, written["status"])
        self.assertEqual([], written["hypotheses"])
        self.assertTrue(written.get("errors"))
        for name in interp.OUTPUT_NAMES:
            text = (self.metadata / name).read_text(encoding="utf-8")
            self.assertNotIn("YESTERDAY_HYP", text)

    def test_missing_relationship_report_clears_old_sidecars_before_failing(self):
        self.seed_stale_sidecars()
        (self.metadata / "dataset_relationships.json").unlink()
        adapter = FakeAdapter([])
        with self.assertRaises(FileNotFoundError):
            self.run_step(adapter)
        for name in interp.OUTPUT_NAMES:
            self.assertFalse((self.metadata / name).exists(), name)

    def test_model_call_failed_leaves_no_partial_sidecar(self) -> None:
        self.seed_stale_sidecars()
        adapter = FakeAdapter([RuntimeError("the gateway refused")])
        result = self.run_step(adapter)
        self.assertEqual("model_call_failed", result["status"])
        self.assertEqual([], result["hypotheses"])
        self.assert_no_partial_sidecar("model_call_failed")
        md = (self.metadata / interp.SIDECAR_MD).read_text(
            encoding="utf-8")
        self.assertIn("The model call failed", md)

    def test_model_output_invalid_leaves_no_partial_sidecar(self) -> None:
        self.seed_stale_sidecars()
        # The adapter says invalid: its repair budget is already spent.
        adapter = FakeAdapter([FakeOutcome({"nonsense": True},
                                           valid=False,
                                           errors=("bad shape",))])
        result = self.run_step(adapter)
        self.assertEqual("model_output_invalid", result["status"])
        self.assert_no_partial_sidecar("model_output_invalid")

    def test_a_structurally_bad_object_from_a_lax_adapter_is_refused(
            self) -> None:
        self.seed_stale_sidecars()
        # valid=True from an adapter that did not validate: the module's
        # own re-check must refuse the whole answer.
        bad = {"roles": [], "hypotheses": [
            {"kind": "join", "left": "a.dta", "right": "b.dta",
             "left_key": ["x"], "right_key": ["x"], "expected": None,
             "certainty": "unsure", "evidence": ""}]}
        adapter = FakeAdapter([FakeOutcome(bad, valid=True)])
        result = self.run_step(adapter)
        self.assertEqual("model_output_invalid", result["status"])
        self.assert_no_partial_sidecar("model_output_invalid")


class TestStructuralContract(unittest.TestCase):
    """The contract hook is what the adapter's repair path calls. A
    ValueError here refuses the whole answer and triggers a repair."""

    def check(self, obj) -> None:
        interp.InterpretationContracts.validate_classifier_output(obj)

    def test_the_good_answer_passes(self) -> None:
        self.check(good_answer())

    def test_an_append_may_carry_empty_keys(self) -> None:
        self.check({"roles": [], "hypotheses": [
            {"kind": "append", "left": "q1.dta", "right": "q2.dta",
             "left_key": [], "right_key": [], "expected": None,
             "certainty": "unsure", "evidence": "same layout"}]})

    def test_structural_violations_raise(self) -> None:
        cases = [
            {"roles": [], "hypotheses": [], "extra": 1},
            {"roles": [{"dataset": "a.dta", "role": "master file",
                        "evidence": ""}], "hypotheses": []},
            {"roles": [], "hypotheses": [
                {"kind": "join", "left": "a.dta", "right": "b.dta",
                 "left_key": ["x"], "right_key": ["x"],
                 "expected": None, "certainty": "unsure",
                 "evidence": ""}]},
            {"roles": [], "hypotheses": [
                {"kind": "merge", "left": "a.dta", "right": "b.dta",
                 "left_key": [], "right_key": ["x"], "expected": None,
                 "certainty": "unsure", "evidence": ""}]},
            {"roles": [], "hypotheses": [
                {"kind": "merge", "left": "a.dta", "right": "b.dta",
                 "left_key": ["x"], "right_key": ["x"],
                 "expected": "1:m", "certainty": "unsure",
                 "evidence": ""}]},
            {"roles": [], "hypotheses": [
                {"kind": "merge", "left": "a.dta", "right": "b.dta",
                 "left_key": ["x"], "right_key": ["x"], "expected": None,
                 "certainty": "sure", "evidence": "   "}]},
        ]
        for obj in cases:
            with self.assertRaises(ValueError):
                self.check(obj)


class TestMetadataBudget(unittest.TestCase):
    def setUp(self) -> None:
        self.base = fixture_dir()
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.root = self.base / "WID_2020_LFS_V01_M"
        self.stata = self.root / "Data" / "Stata"
        self.stata.mkdir(parents=True)
        self.metadata = self.base / "metadata"
        self.metadata.mkdir()
        columns = [f"c{i:03d}" for i in range(400)]
        frame = pd.DataFrame({name: [1, 2, 3] for name in columns})
        labels = {name: (f"Question {name} " + "x" * 60)[:80]
                  for name in columns}
        pyreadstat.write_dta(frame, str(self.stata / "wide.dta"),
                             column_labels=labels)
        (self.metadata / "dataset_relationships.json").write_text(
            json.dumps({
                "datasets": [{"name": "wide.dta", "rows": 3,
                              "variables": 400, "gld_shaped": 0,
                              "signals": [], "verdict": "CONSIDER",
                              "why": "built for the budget test"}],
                "merge_sets": [], "appends": [], "links": [],
                "searched_candidates": [], "issues": []}),
            encoding="utf-8")
        doc = self.root / "Doc"
        doc.mkdir()
        (doc / "design_note.txt").write_text("one wide file",
                                             encoding="utf-8")

    def test_the_budget_trims_and_names_what_it_trimmed(self) -> None:
        adapter = FakeAdapter([FakeOutcome({"roles": [],
                                            "hypotheses": []})])
        result = interp.run_interpretation(self.stata, self.metadata,
                                           adapter, self.root)
        self.assertEqual("nothing_proposed", result["status"])
        self.assertTrue(result["metadata_trimmed"])
        self.assertIn("labels_of_other_columns",
                      result["metadata_trimmed"])
        self.assertLessEqual(result["metadata_chars"],
                             interp.MAX_META_CHARS_TOTAL)
        written = json.loads(
            (self.metadata / interp.SIDECAR_JSON).read_text(
                encoding="utf-8"))
        self.assertEqual(result["metadata_trimmed"],
                         written["metadata_trimmed"])
        md = (self.metadata / interp.SIDECAR_MD).read_text(
            encoding="utf-8")
        self.assertIn("Metadata trimmed to fit the budget", md)


class TestSmallPieces(unittest.TestCase):
    def test_remove_stale_outputs_removes_both_sidecars(self) -> None:
        base = fixture_dir()
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        for name in interp.OUTPUT_NAMES:
            (base / name).write_text("old", encoding="utf-8")
        removed = interp.remove_stale_outputs(base)
        self.assertEqual(sorted(interp.OUTPUT_NAMES), sorted(removed))
        for name in interp.OUTPUT_NAMES:
            self.assertFalse((base / name).exists())

    def test_build_adapter_overrides_the_system_sentence(self) -> None:
        adapter = interp.build_adapter("anthropic")
        packet = interp.build_packet(
            "S", "{}", [{"file": "c.txt", "chars": 5, "note": "",
                         "text": "hello"}])
        request = adapter.build_request(packet)
        self.assertEqual(interp.SYSTEM_SENTENCE, request["system"])
        self.assertNotIn("temperature", request)

    def test_the_fingerprint_moves_when_the_question_changes(self) -> None:
        before = interp.question_fingerprint()
        original = interp.PROMPT_TEXT
        try:
            interp.PROMPT_TEXT = original + "\nOne more rule."
            self.assertNotEqual(before, interp.question_fingerprint())
        finally:
            interp.PROMPT_TEXT = original
        self.assertEqual(before, interp.question_fingerprint())


if __name__ == "__main__":
    unittest.main()
