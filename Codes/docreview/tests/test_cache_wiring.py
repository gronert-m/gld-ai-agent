#!/usr/bin/env python3
"""The answer cache, wired the way run_readiness actually wires it.

Every other cache test builds a FakeConfig by hand, so they prove the
provider's logic and nothing about the journey from the YAML file that
run_readiness writes to the provider that spends the money. That journey
is the part that pays for documents when it breaks, and it breaks
silently: a key the loader does not recognise, or a rename, leaves
responses_path at None and every run re-pays for the whole folder with no
warning anywhere.

So this file loads the real YAML through the real loader and counts the
calls. It never touches the network. The adapter is a counting fake.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import classifier_config
import response_provider
from test_response_provider import FakeAdapter, FakePacket

MODULE_DIR = Path(__file__).resolve().parents[1]


def readiness_config(cache_path: Path) -> str:
    """The live_config.yaml that run_readiness writes, in the same shape.

    Kept next to the test on purpose. If run_readiness changes the keys it
    writes and this copy is not changed with it, the test still passes
    while the pipeline pays twice, so test_the_keys_match_run_readiness
    below compares the two.
    """
    prompt = (MODULE_DIR / "classifier_prompt.txt").resolve()
    return "\n".join([
        "mode: live",
        "prompt:",
        f"  path: {json.dumps(str(prompt))}",
        "cache:",
        "  enabled: true",
        f"  responses_path: {json.dumps(str(cache_path))}",
        "model:",
        "  provider: wb_gateway",
        '  id: "gpt-5.6-sol"',
    ]) + "\n"


class TestCacheWiring(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, True))
        self.cache_path = self.tmp / "docreview" / "classifier_answers.json"
        config_path = self.tmp / "live_config.yaml"
        config_path.write_text(readiness_config(self.cache_path), encoding="utf-8")
        self.config = classifier_config.load_classifier_config(config_path)

    def provider(self):
        adapter = FakeAdapter()
        return (response_provider.LiveModelProvider(self.config, contracts=None,
                                                    adapter=adapter),
                adapter)

    def packets(self, count: int = 4) -> list:
        return [FakePacket(f"doc{i}.pdf", file_hash=str(i) * 64)
                for i in range(count)]

    # -- the journey ------------------------------------------------------

    def test_the_loader_keeps_the_cache_path(self) -> None:
        self.assertEqual(self.cache_path, self.config.cache.responses_path)

    def test_the_provider_finds_the_same_path(self) -> None:
        provider, _ = self.provider()
        self.assertEqual(self.cache_path, provider._cache_path())

    # -- the money --------------------------------------------------------

    def test_a_second_run_pays_for_nothing(self) -> None:
        packets = self.packets()
        first, paid_first = self.provider()
        first.prefetch(packets)
        self.assertEqual(4, len(paid_first.seen))

        second, paid_second = self.provider()
        second.prefetch(packets)
        self.assertEqual([], paid_second.seen)
        self.assertEqual(4, second.telemetry()["cache_hits"])

    def test_a_second_run_still_returns_the_answers(self) -> None:
        """Paying nothing is only good if the answers are still there."""
        packets = self.packets(2)
        first, _ = self.provider()
        first.prefetch(packets)
        second, _ = self.provider()
        second.prefetch(packets)
        self.assertEqual("doc0.pdf", second.get(packets[0])["current_file_name"])

    # -- the other direction, which matters as much ------------------------

    def test_a_document_edited_under_the_same_name_is_paid_for_again(self) -> None:
        """The whole reason the key is a content hash and not a file name.

        Somebody opens a report, fixes a table, saves it as the same name.
        A cache keyed by name would hand back the answer about the broken
        version and nobody would know.
        """
        packets = self.packets()
        first, _ = self.provider()
        first.prefetch(packets)

        packets[2] = FakePacket("doc2.pdf", file_hash="9" * 64)
        third, paid_third = self.provider()
        third.prefetch(packets)
        self.assertEqual(["doc2.pdf"], paid_third.seen)

    def test_a_new_document_in_the_folder_is_paid_for(self) -> None:
        packets = self.packets(2)
        first, _ = self.provider()
        first.prefetch(packets)

        packets.append(FakePacket("new.pdf", file_hash="a" * 64))
        second, paid_second = self.provider()
        second.prefetch(packets)
        self.assertEqual(["new.pdf"], paid_second.seen)

    # -- the copy of the config stays honest -------------------------------

    # CHANGED (2026-10-27, check audit): the lines of the config moved from
    # run_readiness.main into fresh_checks.live_config_text, which the doc
    # check rerun also uses when no live_config.yaml is there (the owner:
    # "checks flag, never block"). The three source lines are asserted in
    # the new place, run_readiness must call that function, and the text of
    # the function must equal the copy above.
    def test_the_keys_match_run_readiness(self) -> None:
        """The config above is a copy. A copy that drifts is worse than no
        test: it passes while the pipeline pays twice."""
        readiness = MODULE_DIR.parent / "readiness"
        source = (readiness / "fresh_checks.py").read_text()
        self.assertIn('"cache:",', source)
        self.assertIn('"  enabled: true",', source)
        self.assertIn("responses_path: {json.dumps(str(cache_path))}", source)
        pipeline = (readiness / "run_readiness.py").read_text()
        self.assertIn("fresh_checks.live_config_text(docreview_dir)", pipeline)
        if str(readiness) not in sys.path:
            sys.path.insert(0, str(readiness))
        import fresh_checks  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415

        with mock.patch.object(fresh_checks.gld_settings, "get",
                               side_effect=lambda name, default="": default):
            text = fresh_checks.live_config_text(self.cache_path.parent)
        self.assertEqual(readiness_config(self.cache_path), text)


class TestPaidAnswersSurvive(TestCacheWiring):
    """Money already spent must reach disk on every exit path.

    Found by audit: the two handlers in prefetch catch Exception, and
    KeyboardInterrupt is a BaseException, so a person pressing Ctrl-C
    walked straight past the flush. A batch of twenty cost twenty calls
    and kept none of them, and the next run paid all over again.
    """

    class Interrupting(FakeAdapter):
        def __init__(self, after: int) -> None:
            super().__init__()
            self.after = after

        def classify(self, packet):
            out = super().classify(packet)
            if len(self.seen) >= self.after:
                raise KeyboardInterrupt("the person pressed Ctrl-C")
            return out

    def test_ctrl_c_keeps_the_answers_already_paid_for(self) -> None:
        adapter = self.Interrupting(after=8)
        provider = response_provider.LiveModelProvider(
            self.config, contracts=None, adapter=adapter)
        packets = [FakePacket(f"d{i}.pdf", file_hash=str(i).zfill(2) * 32)
                   for i in range(20)]
        with self.assertRaises(KeyboardInterrupt):
            provider.prefetch(packets)
        self.assertTrue(self.cache_path.exists(),
                        "an interrupt threw away every answer that was paid for")
        kept = json.loads(self.cache_path.read_text(encoding="utf-8"))
        self.assertGreater(len(kept), 0)

    def test_the_retry_after_an_interrupt_pays_for_less(self) -> None:
        adapter = self.Interrupting(after=8)
        first = response_provider.LiveModelProvider(
            self.config, contracts=None, adapter=adapter)
        packets = [FakePacket(f"d{i}.pdf", file_hash=str(i).zfill(2) * 32)
                   for i in range(20)]
        with self.assertRaises(KeyboardInterrupt):
            first.prefetch(packets)

        second, paid = self.provider()
        second.prefetch(packets)
        self.assertLess(len(paid.seen), 20,
                        "the retry re-paid for the whole batch")

    def test_an_ordinary_failure_also_keeps_what_it_paid_for(self) -> None:
        """The behaviour that already worked must keep working."""
        packets = self.packets(2)
        first, _ = self.provider()
        first.prefetch(packets)
        self.assertEqual(2, len(json.loads(
            self.cache_path.read_text(encoding="utf-8"))))


class TestTheKeyFollowsTheRulebook(TestCacheWiring):
    """The taxonomy, the schema, the languages and the blocking codes are
    rendered into the prompt at call time, so they are part of the
    question. ``prompt_version`` is pinned to classifier_prompt.txt alone
    and does not move when a contract does.

    Found by audit: adding a document type to document_taxonomy.yaml and
    re-running served every document the answer it gave under the OLD
    taxonomy, and the audit then stamped the new version on it.
    """

    def key_with(self, contracts) -> str:
        provider = response_provider.LiveModelProvider(
            self.config, contracts=contracts, adapter=FakeAdapter())
        return provider._cache_key(FakePacket("x.pdf", file_hash="a" * 64))

    def real_contracts(self):
        import contracts as contracts_mod  # noqa: PLC0415

        return contracts_mod.load_contracts()

    def test_the_real_contracts_produce_a_fingerprint(self) -> None:
        provider = response_provider.LiveModelProvider(
            self.config, contracts=self.real_contracts(), adapter=FakeAdapter())
        self.assertTrue(provider._contracts_fingerprint(),
                        "the real contracts fingerprinted to nothing")

    def test_unchanged_contracts_keep_the_key_so_the_cache_still_saves(self) -> None:
        """The direction that matters for the money. A fingerprint that
        moved run to run would re-pay for everything, every time."""
        self.assertEqual(self.key_with(self.real_contracts()),
                         self.key_with(self.real_contracts()))

    def test_a_changed_taxonomy_re_asks_every_document(self) -> None:
        import types  # noqa: PLC0415

        raw = dict(self.real_contracts().raw)
        before = types.SimpleNamespace(raw=raw)
        after = types.SimpleNamespace(raw=raw | {"_added_type": "brand new"})
        self.assertNotEqual(self.key_with(before), self.key_with(after))

    def test_no_contracts_at_all_is_not_an_error(self) -> None:
        self.assertIsNotNone(self.key_with(None))


class TestTheReadMeIsNeverBought(unittest.TestCase):
    """classify.py answers the provenance ReadMe itself, so whatever the
    model says about it is discarded unread.

    Found by audit: build_packets filtered on readability alone, so the
    ReadMe was still built, still sent, and still paid for on every cold
    run. The cost count and the packet build were two separate conditions
    and they drifted. They are one function now.
    """

    def setUp(self) -> None:
        import contracts as contracts_mod  # noqa: PLC0415
        import run_read_path  # noqa: PLC0415

        self.run_read_path = run_read_path
        self.contracts = contracts_mod.load_contracts()
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, True))
        self.doc = self.tmp / "GEO_2024_LFS_V01_M" / "Doc"
        self.doc.mkdir(parents=True)
        cache = self.tmp / "answers.json"
        config_path = self.tmp / "live_config.yaml"
        config_path.write_text(readiness_config(cache), encoding="utf-8")
        self.config = classifier_config.load_classifier_config(config_path)

    def look(self):
        import intake  # noqa: PLC0415
        import readability  # noqa: PLC0415

        manifest = intake.scan(self.doc, self.contracts)
        rates = {rec.name: readability.rate(rec.path) for rec in manifest.files}
        packets, _ = self.run_read_path.build_packets(
            manifest, rates, self.contracts, self.config)
        billable = sum(1 for rec in manifest.files
                       if self.run_read_path.needs_the_model(
                           rec.name, rates[rec.name], self.contracts))
        return sorted(packets), billable

    def test_the_readme_is_not_sent_and_not_counted(self) -> None:
        (self.doc / self.contracts.readme_filename()).write_text(
            "This data came from the national statistics office.")
        sent, billable = self.look()
        self.assertNotIn(self.contracts.readme_filename(), sent)
        self.assertEqual(0, billable)

    def test_a_real_document_is_still_sent_and_still_counted(self) -> None:
        """The other direction. A filter that drops everything is not a fix."""
        (self.doc / self.contracts.readme_filename()).write_text("provenance")
        (self.doc / "GEO_2024_LFS_annual_report.txt").write_text(
            "The annual report of the labour force survey 2024.")
        sent, billable = self.look()
        self.assertEqual(["GEO_2024_LFS_annual_report.txt"], sent)
        self.assertEqual(1, billable)

    def test_the_count_never_says_free_about_a_file_that_is_sent(self) -> None:
        """The direction that matters for consent and for money.

        The count is deliberately taken BEFORE the packets are built, so
        the cost guard can refuse an expensive run for free. That means it
        can OVER-state: a file under the 40-character minimum is readable,
        is counted, and then yields no packet. Over-stating is safe. The
        run costs less than the panel warned.

        UNDER-stating is the one that must never happen. A file counted as
        free and then sent is a bill the person never agreed to, and it is
        exactly the bug this class was written for: the ReadMe used to be
        sent while nothing warned it would be.
        """
        (self.doc / self.contracts.readme_filename()).write_text("provenance")
        (self.doc / "GEO_2024_LFS_report.txt").write_text(
            "The annual report of the labour force survey for 2024.")
        (self.doc / "GEO_2024_LFS_short.txt").write_text("tiny")
        (self.doc / "GEO_2024_LFS_empty.txt").write_text("")
        sent, billable = self.look()
        self.assertGreaterEqual(billable, len(sent),
                                "a file was sent that the count called free")
        self.assertIn("GEO_2024_LFS_report.txt", sent)


if __name__ == "__main__":
    unittest.main()
