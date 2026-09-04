#!/usr/bin/env python3
"""The answer cache on the label-proposal step.

This step used to call the model on every run with no cache at all, so a
survey re-run last week's documents and paid for the same answers again.

The key is a sha256 of the exact text sent (the variables with their codes
AND the document excerpts), plus the model id, plus a fingerprint of the
prompt, the system sentence and the output schema. So every input that can
change the answer changes the key, and nothing else does.

Every test here is written in BOTH directions. A cache that never serves
is not a saving, and a cache that always serves is a wrong answer.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import completeness
import propose_from_documents as pfd
from test_propose_from_documents import FakeAdapter, FakeOutcome, build_survey


def an_answer() -> FakeOutcome:
    return FakeOutcome({"proposals": [
        {"variable": "sex", "proposed_variable_label": "Sex of the person",
         "certainty": "sure", "evidence": "codebook page 3"}]})


class LabelCacheCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.survey = build_survey(self.tmp)
        summary = completeness.check(
            self.survey, self.survey / "Data" / "Stata" / "hh.dta")
        self.json_path = self.tmp / "vc.json"
        self.json_path.write_text(json.dumps(summary, default=str))
        self.out = self.tmp / "reports"

    def run_step(self, outcomes=()):
        """Run the step. An EMPTY outcome list means any model call raises,
        which is how a test proves no call was made."""
        adapter = FakeAdapter(list(outcomes))
        result = pfd.run(self.survey, self.json_path, self.out, adapter)
        return result, adapter

    def codebook(self) -> Path:
        return next(p for p in (self.survey / "Doc").rglob("*") if p.is_file())


class TestTheSaving(LabelCacheCase):
    def test_the_first_run_pays(self) -> None:
        result, adapter = self.run_step([an_answer()])
        self.assertEqual(1, len(adapter.packets))
        self.assertEqual(0, result["cache_hits"])

    def test_the_second_run_pays_for_nothing(self) -> None:
        self.run_step([an_answer()])
        result, adapter = self.run_step()          # any call would raise
        self.assertEqual([], adapter.packets)
        self.assertEqual(1, result["cache_hits"])

    def test_the_second_run_still_writes_the_same_dofile(self) -> None:
        """Paying nothing is only good if the output is still there."""
        self.run_step([an_answer()])
        first = (self.out / "apply_labels_FROM_DOCS_PROPOSED.do").read_text()
        self.run_step()
        second = (self.out / "apply_labels_FROM_DOCS_PROPOSED.do").read_text()
        self.assertIn("Sex of the person", second)
        self.assertEqual(first.count("label variable"),
                         second.count("label variable"))

    def test_the_cache_lands_beside_the_reports(self) -> None:
        self.run_step([an_answer()])
        self.assertTrue((self.out / pfd.CACHE_NAME).is_file())

    def test_the_stale_cleanup_does_not_take_the_cache(self) -> None:
        """remove_stale_outputs clears this step's REPORTS. The cache is not
        a report about today's run, and deleting it would re-pay."""
        self.run_step([an_answer()])
        pfd.remove_stale_outputs(self.out)
        self.assertTrue((self.out / pfd.CACHE_NAME).is_file())


class TestTheSafety(LabelCacheCase):
    """Everything that changes the answer must change the key."""

    def test_an_edited_document_is_asked_again(self) -> None:
        self.run_step([an_answer()])
        doc = self.codebook()
        doc.write_text(doc.read_text(errors="replace")
                       + "\n\nsex: 1 male, 2 female, 9 not stated.")
        _, adapter = self.run_step([an_answer()])
        self.assertEqual(1, len(adapter.packets))

    def test_an_edited_prompt_is_asked_again(self) -> None:
        self.run_step([an_answer()])
        real = pfd.PROMPT_TEXT
        self.addCleanup(setattr, pfd, "PROMPT_TEXT", real)
        pfd.PROMPT_TEXT = real + "\n8. Prefer the shortest label that fits."
        _, adapter = self.run_step([an_answer()])
        self.assertEqual(1, len(adapter.packets))

    def test_a_different_model_is_asked_again(self) -> None:
        import types  # noqa: PLC0415

        packet = {"file_hash": "a" * 64}
        one = types.SimpleNamespace(config=types.SimpleNamespace(
            model=types.SimpleNamespace(id="gpt-5.6-sol")))
        two = types.SimpleNamespace(config=types.SimpleNamespace(
            model=types.SimpleNamespace(id="claude-opus-5")))
        self.assertNotEqual(pfd.cache_key(packet, one),
                            pfd.cache_key(packet, two))

    def test_the_same_model_keeps_the_key(self) -> None:
        """The direction that matters for the money."""
        import types  # noqa: PLC0415

        packet = {"file_hash": "a" * 64}
        same = types.SimpleNamespace(config=types.SimpleNamespace(
            model=types.SimpleNamespace(id="gpt-5.6-sol")))
        self.assertEqual(pfd.cache_key(packet, same),
                         pfd.cache_key(packet, same))

    def test_a_packet_with_no_hash_is_never_cached(self) -> None:
        self.assertIsNone(pfd.cache_key({}, FakeAdapter([])))

    def test_an_answer_that_no_longer_fits_the_schema_is_asked_again(self) -> None:
        """Self-healing. A cached object stored under an older schema is a
        miss, not a crash and not a wrong answer."""
        self.run_step([an_answer()])
        path = self.out / pfd.CACHE_NAME
        entries = json.loads(path.read_text())
        for entry in entries.values():
            entry["obj"] = {"proposals": [{"variable": "sex"}]}   # invalid now
        path.write_text(json.dumps(entries))
        result, adapter = self.run_step([an_answer()])
        self.assertEqual(1, len(adapter.packets))
        self.assertEqual(0, result["cache_hits"])
        self.assertEqual("proposals_written", result["status"])


class TestTheCacheNeverStopsTheRun(LabelCacheCase):
    def test_a_corrupt_cache_is_ignored(self) -> None:
        self.run_step([an_answer()])
        (self.out / pfd.CACHE_NAME).write_text("{not json at all")
        result, adapter = self.run_step([an_answer()])
        self.assertEqual("proposals_written", result["status"])
        self.assertEqual(1, len(adapter.packets))

    def test_an_unwritable_cache_is_ignored(self) -> None:
        cache = pfd.AnswerCache(Path("/no/such/place/label_answers.json"))
        cache.put("k", {"proposals": []}, "packet")      # must not raise
        self.assertIsNone(cache.get("k2"))

    def test_no_path_at_all_is_ignored(self) -> None:
        cache = pfd.AnswerCache(None)
        cache.put("k", {"proposals": []}, "packet")
        self.assertIsNone(cache.get("k"))

    def test_an_answer_is_on_disk_before_the_next_call_starts(self) -> None:
        """Written per answer, never flushed at the end. doc-review lost a
        whole paid batch to a Ctrl-C that walked past its final flush."""
        seen: list[int] = []
        cache_path = self.out / pfd.CACHE_NAME

        class Watching(FakeAdapter):
            def classify(self, packet):
                seen.append(len(json.loads(cache_path.read_text()))
                            if cache_path.is_file() else 0)
                return super().classify(packet)

        adapter = Watching([an_answer()])
        pfd.run(self.survey, self.json_path, self.out, adapter)
        self.assertEqual([0], seen)
        self.assertEqual(1, len(json.loads(cache_path.read_text())))


if __name__ == "__main__":
    unittest.main()
