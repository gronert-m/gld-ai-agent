"""Tests for the core seams under F1/F2/F3: cached-only reads, the miss
counting authority, per-write cache flushes, the call-budget override, and
the waiver coverage pass.

NO NETWORK. Every live-shaped provider is driven by a fake adapter, and the
adapters that must never be reached raise AssertionError on first touch.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import _support
_support.ensure_fixtures()

import assemble
import classifier_config
import classify
import decide
import model_adapter
import response_provider
import run_read_path
from contracts import load_contracts


TS = "1970-01-01T00:00:00Z"
MODULE_DIR = Path(__file__).resolve().parents[1]


def live_yaml(cache_path: Path, max_files_per_run: int | None = None) -> str:
    """A live config YAML in the shape run_readiness writes."""
    prompt = (MODULE_DIR / "classifier_prompt.txt").resolve()
    lines = [
        "mode: live",
        "prompt:",
        f"  path: {json.dumps(str(prompt))}",
        "cache:",
        "  enabled: true",
        f"  responses_path: {json.dumps(str(cache_path))}",
        "model:",
        '  id: "claude-test"',
    ]
    if max_files_per_run is not None:
        lines += ["cost:", f"  max_files_per_run: {max_files_per_run}"]
    return "\n".join(lines) + "\n"


def load_live_config(tmp: Path, cache_path: Path,
                     max_files_per_run: int | None = None):
    name = f"live_config_{max_files_per_run or 'open'}.yaml"
    config_path = Path(tmp) / name
    config_path.write_text(
        live_yaml(cache_path, max_files_per_run), encoding="utf-8"
    )
    return classifier_config.load_classifier_config(config_path)


# --------------------------------------------------------------------------
# stand-ins
# --------------------------------------------------------------------------
def make_config(cache_path=None, mode="live", max_files_per_run=None,
                max_total_model_calls=300):
    """A live-shaped config stub, duck-typed like the real one."""
    return SimpleNamespace(
        mode=mode,
        cache=SimpleNamespace(enabled=False, path=cache_path),
        # The provider was "anthropic" until 2026-09-18. The loader and the
        # provider seam accept the World Bank gateway only now.
        model=SimpleNamespace(model_id="claude-test", provider="wb_gateway"),
        prompt_version="p1",
        cost=SimpleNamespace(max_files_per_run=max_files_per_run),
        cost_guard=SimpleNamespace(max_total_model_calls=max_total_model_calls),
        max_workers=2,
        consecutive_failure_limit=3,
    )


def packet(name, file_hash):
    """A buildable dict packet, the shape handover.build_packet returns."""
    return {
        "current_file_name": name,
        "file_hash": file_hash,
        "buildable": True,
        "payload_kind": "text",
        "content": [{"kind": "text", "text": "document text"}],
        "readability_status": "machine_readable",
    }


class SpyAdapter:
    """Serves one valid object per packet and records every call."""

    def __init__(self, obj=None):
        self.seen = []
        self._obj = obj or {"type_code": "questionnaire"}

    def classify(self, pkt):
        name = response_provider.packet_file_name(pkt)
        self.seen.append(name)
        obj = dict(self._obj)
        obj["current_file_name"] = name
        return SimpleNamespace(obj=obj, valid=True)


class AnswerAdapter:
    """Serves the canned fixture answers by file name, and counts calls."""

    def __init__(self, answers):
        self.answers = answers
        self.seen = []

    def classify(self, pkt):
        name = response_provider.packet_file_name(pkt)
        self.seen.append(name)
        return SimpleNamespace(obj=dict(self.answers[name]), valid=True)


class BombAdapter:
    """Any call means money moved without a consent. Fail loud."""

    def classify(self, pkt):
        raise AssertionError(
            f"a cached-only read reached the model for {pkt!r}"
        )


# --------------------------------------------------------------------------
# seam 1 + 3: cached_only mode and the miss counting authority
# --------------------------------------------------------------------------
class TestCachedOnlyProvider(unittest.TestCase):
    def test_a_cached_only_miss_is_recorded_and_never_called(self):
        provider = response_provider.LiveModelProvider(
            make_config(), contracts=None, adapter=BombAdapter(), cached_only=True
        )
        p = packet("new_file.pdf", "a" * 64)
        provider.prefetch([p])  # must not raise: the bomb is never touched
        self.assertEqual(provider.misses([p]), ["new_file.pdf"])
        telemetry = provider.telemetry()
        self.assertTrue(telemetry["cached_only"])
        self.assertEqual(telemetry["cached_only_misses"], ["new_file.pdf"])

    def test_a_cached_only_miss_never_serves_none(self):
        # get() on a miss fails loud instead of handing None to validation.
        provider = response_provider.LiveModelProvider(
            make_config(), contracts=None, adapter=BombAdapter(), cached_only=True
        )
        p = packet("new_file.pdf", "a" * 64)
        provider.prefetch([p])
        with self.assertRaises(response_provider.ProviderError):
            provider.get(p)

    def test_cached_only_serves_the_disk_cache_without_a_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "answers.json"
            config = make_config(cache_path=cache_path)
            p = packet("paid_for.pdf", "b" * 64)

            first = response_provider.LiveModelProvider(
                config, contracts=None, adapter=SpyAdapter()
            )
            first.prefetch([p])
            self.assertTrue(cache_path.exists())

            second = response_provider.LiveModelProvider(
                config, contracts=None, adapter=BombAdapter(), cached_only=True
            )
            second.prefetch([p])
            self.assertEqual(second.misses([p]), [])
            self.assertEqual(
                second.get(p)["current_file_name"], "paid_for.pdf"
            )

    def test_misses_consults_memory_and_disk_and_accepts_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "answers.json"
            config = make_config(cache_path=cache_path)
            cached = packet("cached.pdf", "c" * 64)
            response_provider.LiveModelProvider(
                config, contracts=None, adapter=SpyAdapter()
            ).prefetch([cached])

            provider = response_provider.LiveModelProvider(
                config, contracts=None, adapter=BombAdapter(), cached_only=True
            )
            fresh = packet("fresh.pdf", "d" * 64)
            # Disk consulted for a packet-shaped item.
            self.assertEqual(provider.misses([cached, fresh]), ["fresh.pdf"])
            # An intake-record shape (name + sha256) reaches the same key.
            record = SimpleNamespace(name="cached.pdf", sha256="c" * 64)
            unknown = SimpleNamespace(name="fresh.pdf", sha256="d" * 64)
            self.assertEqual(provider.misses([record, unknown]), ["fresh.pdf"])
            # Memory consulted: a prefetched hit stops being a miss.
            provider.prefetch([cached])
            self.assertEqual(provider.misses([cached]), [])

    def test_fixture_provider_misses_are_always_empty(self):
        provider = response_provider.FixtureProvider({"a.pdf": {"x": 1}})
        self.assertEqual(provider.misses([packet("b.pdf", "e" * 64)]), [])


# --------------------------------------------------------------------------
# seam 2: the disk cache flushes on every valid write
# --------------------------------------------------------------------------
class TestFlushOnEveryWrite(unittest.TestCase):
    def test_one_resolved_answer_is_on_disk_before_any_batch_flush(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "answers.json"
            provider = response_provider.LiveModelProvider(
                make_config(cache_path=cache_path),
                contracts=None,
                adapter=SpyAdapter(),
            )
            # _resolve_one is the per-document write path; calling it directly
            # proves the answer reaches disk without prefetch's finally-flush.
            provider._resolve_one(packet("paid.pdf", "f" * 64))
            self.assertTrue(cache_path.exists())
            blob = json.loads(cache_path.read_text(encoding="utf-8"))
            self.assertEqual(len(blob), 1)
            entry = next(iter(blob.values()))
            self.assertEqual(entry["file_name"], "paid.pdf")
            self.assertEqual(entry["obj"]["current_file_name"], "paid.pdf")


# --------------------------------------------------------------------------
# seam 4: the max_model_calls override on the CallBudget
# --------------------------------------------------------------------------
class TestMaxModelCallsOverride(unittest.TestCase):
    def test_zero_is_legal_and_refuses_the_first_send(self):
        provider = response_provider.LiveModelProvider(
            make_config(), contracts=None
        )
        provider.max_model_calls = 0
        budget = provider.adapter.budget
        self.assertEqual(budget.limit, 0)
        with self.assertRaises(model_adapter.CallBudgetExceeded):
            budget.take()

    def test_the_override_wins_over_the_config_ceiling(self):
        provider = response_provider.LiveModelProvider(
            make_config(max_total_model_calls=300),
            contracts=None,
            max_model_calls=2,
        )
        self.assertEqual(provider.adapter.budget.limit, 2)

    def test_without_the_override_the_config_ceiling_stands(self):
        provider = response_provider.LiveModelProvider(
            make_config(max_total_model_calls=300), contracts=None
        )
        self.assertEqual(provider.adapter.budget.limit, 300)

    def test_run_read_path_threads_both_flags_onto_the_provider(self):
        contracts = load_contracts()
        provider = response_provider.FixtureProvider(
            classify.load_responses(_support.RESPONSES)
        )
        provider.cached_only = False
        provider.max_model_calls = None
        run_read_path.run_read_path(
            _support.DOC_DIR, None, contracts, "RUN_SEAM", TS,
            provider=provider, cached_only=True, max_model_calls=0,
        )
        self.assertTrue(provider.cached_only)
        self.assertEqual(provider.max_model_calls, 0)


# --------------------------------------------------------------------------
# seam 5: run_read_path cached-only reads, end to end
# --------------------------------------------------------------------------
class TestCachedOnlyReadPath(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()
        cls.answers = classify.load_responses(_support.RESPONSES)

    def _paid_run(self, tmp):
        """Copy the fixture survey and pay once to fill the disk cache."""
        survey = Path(tmp) / "GEO_2024_LFS_V01_M"
        shutil.copytree(_support.SURVEY_ROOT, survey)
        doc = survey / "Doc"
        cache_path = Path(tmp) / "answers.json"
        config = load_live_config(tmp, cache_path)
        paid = response_provider.LiveModelProvider(
            config, contracts=self.contracts, adapter=AnswerAdapter(self.answers)
        )
        first = run_read_path.run_read_path(
            doc, None, self.contracts, "RUN1", TS, config=config, provider=paid
        )
        return doc, cache_path, first

    def test_a_miss_becomes_a_skip_and_the_guard_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc, cache_path, first = self._paid_run(tmp)
            new_name = "session_notes_2024.txt"
            (doc / new_name).write_text(
                "Notes taken during the survey round.\n" * 40, encoding="utf-8"
            )
            # A guard of 1 refuses this many-file live read, so a pass
            # proves the cached-only skip of check_cost_guard.
            config = load_live_config(tmp, cache_path, max_files_per_run=1)

            provider = response_provider.LiveModelProvider(
                config, contracts=self.contracts, adapter=BombAdapter(),
                cached_only=True,
            )
            result = run_read_path.run_read_path(
                doc, None, self.contracts, "RUN2", TS,
                config=config, provider=provider,
            )

            self.assertTrue(result.summary["cached_only"])
            row = next(
                r for r in result.rows if r["original_filename"] == new_name
            )
            self.assertEqual(row["recommended_action"], "needs_human")
            self.assertEqual(row["blocking_conditions"], [])
            self.assertEqual(row["proposed_filename"], "")
            self.assertEqual(
                row["evidence_summary"], classify.NOT_YET_CLASSIFIED
            )
            self.assertEqual(
                result.summary["skipped_before_classifier"][new_name],
                classify.NOT_YET_CLASSIFIED,
            )
            telemetry = result.summary["provider_telemetry"]
            self.assertEqual(telemetry["cached_only_misses"], [new_name])
            # The miss adds no batch condition: no false BLOCKED.
            self.assertEqual(result.blocking.batch, first.blocking.batch)
            # No schema failure anywhere: the miss never reached validation.
            for r in result.rows:
                self.assertNotIn(
                    "schema_validation_failed", r["blocking_conditions"]
                )
            # The audit entry says the file waits, plainly.
            entry = next(
                e for e in result.render.audit_entries if e["file"] == new_name
            )
            self.assertEqual(entry["action"], "routed_to_human")
            self.assertIn("not yet classified", entry["review_reason"])

    def test_cached_files_are_served_and_rows_match_the_paid_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc, cache_path, first = self._paid_run(tmp)
            config = load_live_config(tmp, cache_path)
            provider = response_provider.LiveModelProvider(
                config, contracts=self.contracts, adapter=BombAdapter(),
                cached_only=True,
            )
            second = run_read_path.run_read_path(
                doc, None, self.contracts, "RUN2", TS,
                config=config, provider=provider,
            )
            by_name_first = {r["original_filename"]: r for r in first.rows}
            for row in second.rows:
                paid_row = by_name_first[row["original_filename"]]
                self.assertEqual(row["type"], paid_row["type"])
                self.assertEqual(
                    row["recommended_action"], paid_row["recommended_action"]
                )

    def test_the_guard_still_refuses_a_non_cached_read(self):
        # The other direction: with the same guard of 1, a read that MAY call
        # is refused before the first call, exactly as before.
        with tempfile.TemporaryDirectory() as tmp:
            doc, cache_path, _ = self._paid_run(tmp)
            config = load_live_config(tmp, cache_path, max_files_per_run=1)
            provider = response_provider.LiveModelProvider(
                config, contracts=self.contracts, adapter=BombAdapter(),
                cached_only=False,
            )
            with self.assertRaises(run_read_path.CostGuardExceeded):
                run_read_path.run_read_path(
                    doc, None, self.contracts, "RUN3", TS,
                    config=config, provider=provider,
                )


# --------------------------------------------------------------------------
# seam 6: apply_waiver_coverage
# --------------------------------------------------------------------------
def fake_result(rows, audit_entries):
    return SimpleNamespace(
        rows=rows,
        summary={
            "auto_file": sum(
                1 for r in rows if r["recommended_action"] == "auto_file"
            ),
            "needs_human": sum(
                1 for r in rows if r["recommended_action"] == "needs_human"
            ),
        },
        render=SimpleNamespace(audit_entries=audit_entries),
    )


def waived_row(name, codes, certainty="sure", type_code="annual_report"):
    return {
        "original_filename": name,
        "recommended_action": "needs_human",
        "blocking_conditions": list(codes),
        "certainty": certainty,
        "type": type_code,
        "check_result": assemble.CheckResult(
            well_formed=True, ext_preserved=True, destination_allowed=True
        ),
    }


def audit_for(name):
    return {"file": name, "action": "routed_to_human", "decided_by": "auto"}


class TestApplyWaiverCoverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()

    def test_a_fully_covered_row_flips_and_the_audit_is_patched(self):
        row = waived_row("report.pdf", ["document_year_mismatch"])
        result = fake_result([row], [audit_for("report.pdf")])
        decide.apply_waiver_coverage(
            result, {"report.pdf": "the questionnaire is reused"}, self.contracts
        )
        self.assertEqual(row["recommended_action"], "auto_file")
        self.assertTrue(row["waiver_cleared"])
        self.assertEqual(result.summary["auto_file"], 1)
        self.assertEqual(result.summary["needs_human"], 0)
        entry = result.render.audit_entries[0]
        self.assertEqual(entry["action"], "filed")
        self.assertEqual(entry["decided_by"], "waiver-cleared")

    def test_a_second_finding_keeps_the_row_with_a_person(self):
        row = waived_row(
            "report.pdf", ["document_year_mismatch", "target_filename_exists"]
        )
        result = fake_result([row], [audit_for("report.pdf")])
        decide.apply_waiver_coverage(
            result, {"report.pdf": "reason"}, self.contracts
        )
        self.assertEqual(row["recommended_action"], "needs_human")
        self.assertNotIn("waiver_cleared", row)
        self.assertEqual(result.render.audit_entries[0]["action"], "routed_to_human")
        self.assertEqual(result.summary["needs_human"], 1)

    def test_the_certainty_gate_survives_the_waiver(self):
        # A high-risk type on "review" certainty stays with a person even
        # when the waiver covers its only finding.
        row = waived_row(
            "quest.pdf", ["document_year_mismatch"],
            certainty="review", type_code="questionnaire",
        )
        result = fake_result([row], [audit_for("quest.pdf")])
        decide.apply_waiver_coverage(
            result, {"quest.pdf": "reason"}, self.contracts
        )
        self.assertEqual(row["recommended_action"], "needs_human")
        self.assertNotIn("waiver_cleared", row)

    def test_a_waiver_never_clears_a_code_outside_the_clearable_set(self):
        row = waived_row("odd.pdf", ["classified_unknown"])
        result = fake_result([row], [audit_for("odd.pdf")])
        decide.apply_waiver_coverage(
            result, {"odd.pdf": "reason"}, self.contracts
        )
        self.assertEqual(row["recommended_action"], "needs_human")
        self.assertNotIn("waiver_cleared", row)

    def test_rows_without_a_waiver_are_untouched(self):
        row = waived_row("plain.pdf", ["document_year_mismatch"])
        result = fake_result([row], [audit_for("plain.pdf")])
        decide.apply_waiver_coverage(result, {}, self.contracts)
        decide.apply_waiver_coverage(
            result, {"someone_else.pdf": "reason"}, self.contracts
        )
        self.assertEqual(row["recommended_action"], "needs_human")
        self.assertNotIn("waiver_cleared", row)


if __name__ == "__main__":
    unittest.main()
