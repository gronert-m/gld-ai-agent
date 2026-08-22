"""W2-A. The weighted 15-64 population level, checked against something outside the model.

Two properties are load-bearing here and each has its own test:

1. It FLAGS. A harmonized dataset can be internally consistent, pass every rate band, and
   still be wrong by a factor -- a weight column on the wrong scale does exactly that. The
   only way to notice is to compare a LEVEL against an outside number.
2. It NEVER BLOCKS. A weighted level benchmark is 5-25 percent noisy on correct data, so a
   blocking version of this check would false-fail correct surveys. ``advance_to_step_6``
   staying ``True`` while the check is flagged is asserted at run level, not assumed, and
   the rule's lack of a ``content_block`` key is pinned against the registry.

No test here reaches the network. Every fixture that carries a ``countrycode`` and a
``year`` stubs the fetchers with ``offline_external``, except the one test whose whole
point is that ``no_network`` still bites -- which proves this module reaches the fetcher
through the patchable module binding rather than through its own import of ``requests``.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import support_survey as S

from gld_validation import checks_benchmark, external

#: 12 people aged 15-64 at weight 100 and 2 people aged 65+ at weight 50.
#: Weighted 15-64 = 1200. Weighted 15+ = 1300. The two differ on purpose: the finding has
#: to carry the 15+ denominator as well, and a fixture where both are equal would not
#: notice if it carried the wrong one. The weights vary, so the weight family's
#: ``weight_constant_nonunit`` review finding does not appear and muddy the run-level
#: assertions.
WEIGHTS = [100.0] * 12 + [50.0, 50.0]
WORKING_AGE_TOTAL = 1200.0
ADULTS_15_PLUS = 1300.0

RULES = json.loads((S.ROOT / "references" / "validation_rules.json").read_text(encoding="utf-8"))["rules"]

METADATA = {"countrycode": "TST", "year": 2025, "survname": "DEMO"}


def wdi(value: float | None, year: int = 2025) -> dict[str, pd.DataFrame | None]:
    """A ``{series: frame}`` map for ``offline_external`` carrying only this check's series."""
    frame = None if value is None else S.benchmark_frame(value, year)
    return {checks_benchmark.WDI_INDICATOR: frame}


def overrides_file(base: Path, rows: list[dict] | str) -> Path:
    path = base / "population_benchmark_overrides.json"
    if isinstance(rows, str):
        path.write_text(rows, encoding="utf-8")
    else:
        path.write_text(json.dumps({"overrides": rows}), encoding="utf-8")
    return path


class BenchmarkUnitTests(unittest.TestCase):
    """The check called directly, so the comparison itself is pinned without a full run."""

    def setUp(self) -> None:
        checks_benchmark.reset_check_events()
        external.reset_access_events()
        self.addCleanup(checks_benchmark.reset_check_events)
        self.addCleanup(external.reset_access_events)
        self.base = Path(tempfile.mkdtemp())

    def check(self, df: pd.DataFrame | None = None, metadata: dict | None = None) -> list:
        return checks_benchmark.run_benchmark_checks(
            S.frame_with(WEIGHTS) if df is None else df,
            self.base,
            METADATA if metadata is None else metadata,
            RULES,
        )

    def statuses(self) -> list[str]:
        return [event["status"] for event in checks_benchmark.get_check_events()]

    # -- the comparison ----------------------------------------------------

    def test_a_total_close_to_the_benchmark_produces_no_finding(self) -> None:
        """1200 against 1150 is +4.3%, inside the tolerance. No finding AND no declared
        status, so the ledger records ``passed`` -- the check really ran."""
        S.offline_external(self, wdi=wdi(1150.0))
        self.assertEqual(self.check(), [])
        self.assertEqual(self.statuses(), [])

    def test_a_total_far_from_the_benchmark_is_flagged_with_both_denominators(self) -> None:
        """1200 against 1000 is +20%, past the 15% tolerance."""
        S.offline_external(self, wdi=wdi(1000.0))
        issues = self.check()
        self.assertEqual(len(issues), 1)
        finding = issues[0]
        self.assertEqual(finding.check_id, "working_age_population_divergent")
        self.assertEqual(finding.severity, "review")
        self.assertEqual(finding.observed, WORKING_AGE_TOTAL)
        self.assertEqual(finding.expected["divergence_pct"], 20.0)
        self.assertEqual(finding.expected["benchmark_working_age_15_64"], 1000.0)
        self.assertEqual(finding.expected["flag_tolerance_pct"], 15.0)
        self.assertFalse(finding.expected["escalated"])
        # The 15+ denominator the pipeline's own rates divide by, carried for the reviewer.
        self.assertEqual(finding.expected["gld_population_15_plus"], ADULTS_15_PLUS)
        self.assertEqual(finding.denominator, ADULTS_15_PLUS)
        self.assertIn("1,300", finding.context_notes)
        self.assertIn("FLAG ONLY", finding.context_notes)
        self.assertEqual(self.statuses(), [])

    def test_a_divergence_past_the_escalation_point_says_so(self) -> None:
        """1200 against 600 is +100%: at that distance the cause is a scale error, and the
        finding should stop sounding like benchmark noise."""
        S.offline_external(self, wdi=wdi(600.0))
        finding = self.check()[0]
        self.assertTrue(finding.expected["escalated"])
        self.assertIn("weight scale or universe error", finding.message)

    def test_a_benchmark_more_than_five_years_off_is_annotated_as_stale(self) -> None:
        S.offline_external(self, wdi=wdi(1000.0, year=2010))
        finding = self.check()[0]
        self.assertEqual(finding.expected["benchmark_year"], 2010)
        self.assertEqual(finding.expected["benchmark_year_gap"], 15)
        self.assertTrue(finding.expected["benchmark_stale"])
        self.assertIn("STALE BENCHMARK", finding.context_notes)

    def test_a_benchmark_within_five_years_is_not_annotated_as_stale(self) -> None:
        S.offline_external(self, wdi=wdi(1000.0, year=2022))
        finding = self.check()[0]
        self.assertFalse(finding.expected["benchmark_stale"])
        self.assertNotIn("STALE BENCHMARK", finding.context_notes)

    # -- declining to answer -----------------------------------------------

    def test_a_missing_country_is_not_applicable_and_attempts_nothing(self) -> None:
        S.no_network(self)
        self.assertEqual(self.check(metadata={"year": 2025}), [])
        self.assertEqual(self.statuses(), ["not_applicable"])

    def test_a_missing_year_is_not_applicable_and_attempts_nothing(self) -> None:
        S.no_network(self)
        self.assertEqual(self.check(metadata={"countrycode": "TST"}), [])
        self.assertEqual(self.statuses(), ["not_applicable"])

    def test_a_missing_age_column_is_not_applicable_and_attempts_nothing(self) -> None:
        S.no_network(self)
        self.assertEqual(self.check(df=S.frame_with(WEIGHTS).drop(columns=["age"])), [])
        self.assertEqual(self.statuses(), ["not_applicable"])

    def test_unusable_weights_are_not_applicable_rather_than_a_minus_100_percent_finding(self) -> None:
        """With no usable weight every weighted total is 0, and 0 against any benchmark is
        -100%. Filing that as a benchmark divergence would blame the mapping for a fault
        the weight family already owns and already blocks on."""
        S.no_network(self)
        self.assertEqual(self.check(df=S.frame_with(["", "", *([""] * 12)])), [])
        self.assertEqual(self.statuses(), ["not_applicable"])

    def test_an_unreachable_benchmark_is_not_accessible_with_no_finding_and_no_crash(self) -> None:
        S.offline_external(self, wdi=wdi(None))
        self.assertEqual(self.check(), [])
        self.assertEqual(self.statuses(), ["not_accessible"])

    def test_a_benchmark_frame_with_no_usable_observation_is_not_accessible(self) -> None:
        """A frame that arrives non-empty but unparseable must decline, not raise."""
        junk = pd.DataFrame([{"year": "not a year", "value": "not a number"}])
        S.offline_external(self, wdi={checks_benchmark.WDI_INDICATOR: junk})
        self.assertEqual(self.check(), [])
        self.assertEqual(self.statuses(), ["not_accessible"])

    def test_the_fetcher_is_reached_through_the_patchable_module_binding(self) -> None:
        """``no_network`` raises. If this module imported ``fetch_wdi`` by name at import
        time, or called ``requests`` itself, the guard would not bite and a test suite
        would quietly make live HTTP calls. The raise IS the proof."""
        S.no_network(self)
        with self.assertRaises(AssertionError):
            self.check()

    # -- the NSO override ---------------------------------------------------

    def test_an_override_for_the_exact_country_year_wins_over_wdi(self) -> None:
        S.offline_external(self, wdi=wdi(1200.0))  # WDI would say "no divergence"
        path = overrides_file(self.base, [{
            "countrycode": "TST", "year": 2025,
            "working_age_population_15_64": 1000, "source": "TST Statistics Office 2025",
        }])
        with patch.object(checks_benchmark, "OVERRIDES_PATH", path):
            finding = self.check()[0]
        self.assertEqual(finding.expected["benchmark_source"], "TST Statistics Office 2025")
        self.assertEqual(finding.expected["benchmark_working_age_15_64"], 1000.0)
        events = [event for event in external.get_access_events() if event["source"] == "NSO"]
        self.assertEqual([event["status"] for event in events], ["accessible"])

    def test_an_override_for_another_year_is_ignored_and_wdi_is_used(self) -> None:
        """Exact-year only. An NSO figure for 2019 must not be quietly reused for 2025,
        because the finding's stated benchmark year would then be a fiction."""
        S.offline_external(self, wdi=wdi(1000.0))
        path = overrides_file(self.base, [{
            "countrycode": "TST", "year": 2019,
            "working_age_population_15_64": 1200, "source": "TST Statistics Office 2019",
        }])
        with patch.object(checks_benchmark, "OVERRIDES_PATH", path):
            finding = self.check()[0]
        self.assertEqual(finding.expected["benchmark_source"], f"WDI {checks_benchmark.WDI_INDICATOR}")
        self.assertEqual(finding.expected["benchmark_working_age_15_64"], 1000.0)

    def test_an_override_for_another_country_is_ignored(self) -> None:
        S.offline_external(self, wdi=wdi(1000.0))
        path = overrides_file(self.base, [{
            "countrycode": "ZZZ", "year": 2025, "working_age_population_15_64": 1200,
        }])
        with patch.object(checks_benchmark, "OVERRIDES_PATH", path):
            finding = self.check()[0]
        self.assertEqual(finding.expected["benchmark_source"], f"WDI {checks_benchmark.WDI_INDICATOR}")

    def test_a_malformed_override_file_degrades_to_wdi_and_records_the_reason(self) -> None:
        S.offline_external(self, wdi=wdi(1000.0))
        path = overrides_file(self.base, "{not json at all")
        with patch.object(checks_benchmark, "OVERRIDES_PATH", path):
            finding = self.check()[0]
        self.assertEqual(finding.expected["benchmark_source"], f"WDI {checks_benchmark.WDI_INDICATOR}")
        events = [event for event in external.get_access_events() if event["source"] == "NSO"]
        self.assertEqual([event["status"] for event in events], ["not_accessible"])

    def test_a_missing_override_file_is_silent(self) -> None:
        """Absent is the normal case and must not add a row to the access ledger."""
        S.offline_external(self, wdi=wdi(1000.0))
        with patch.object(checks_benchmark, "OVERRIDES_PATH", self.base / "nope.json"):
            self.check()
        self.assertEqual([e for e in external.get_access_events() if e["source"] == "NSO"], [])


class ShippedOverrideFileTests(unittest.TestCase):
    def test_the_shipped_override_file_parses_and_is_empty(self) -> None:
        """It ships as pure plumbing (OQ-2). Empty means every survey is benchmarked
        against WDI and this file cannot change any run until a human adds a row."""
        payload = json.loads(Path(checks_benchmark.OVERRIDES_PATH).read_text(encoding="utf-8"))
        self.assertEqual(payload["overrides"], [])
        self.assertIn("example_row_not_read", payload)  # inert: only 'overrides' is read


class FlagOnlyTests(unittest.TestCase):
    """The disposition, asserted rather than trusted."""

    def test_the_rule_carries_no_content_block_key(self) -> None:
        """FLAG ONLY by construction. If someone adds ``content_block`` to this rule, a
        weighted level benchmark that is 5-25% noisy on correct data starts stopping
        correct runs. That decision needs a measured noise floor first, so it fails here."""
        rule = next(r for r in RULES if r["check_id"] == checks_benchmark.CHECK_ID)
        self.assertNotIn("content_block", rule)
        self.assertEqual(rule["family"], "benchmark")
        self.assertEqual(rule["finding_ids"], list(checks_benchmark.FINDING_IDS))


class BenchmarkRunTests(unittest.TestCase):
    """Executed runs. The ledger row and ``advance_to_step_6`` are read off real output."""

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp())
        self.root = S.survey_root_with(
            self.base, S.frame_with(WEIGHTS, countrycode="TST", year=2025)
        )

    def test_a_close_total_passes_and_advances(self) -> None:
        S.offline_external(self, wdi=wdi(1150.0))
        summary = S.run_validation(self.root)
        row = S.record(summary, checks_benchmark.CHECK_ID)
        self.assertEqual(row["status"], "passed")
        self.assertTrue(summary["advance_to_step_6"])
        self.assertFalse(summary["execution_failed"])
        self.assertEqual(
            len(S.findings(summary).query("check_id == 'working_age_population_divergent'")), 0
        )

    def test_a_divergent_total_flags_and_still_advances(self) -> None:
        """THE FLAG PROOF. One flagged ledger row, one finding, and Step 6 still runs.
        A blocked run here would mean a 5-25% noisy comparison had been given a veto."""
        S.offline_external(self, wdi=wdi(1000.0))
        summary = S.run_validation(self.root)
        row = S.record(summary, checks_benchmark.CHECK_ID)
        self.assertEqual(row["status"], "flagged")
        self.assertFalse(row["content_block"])
        self.assertEqual(row["finding_count"], 1)
        self.assertTrue(summary["advance_to_step_6"])
        self.assertFalse(summary["execution_failed"])
        self.assertFalse(summary["content_block"])
        self.assertEqual(summary["content_blocking_checks"], [])
        self.assertEqual(summary["status"], "completed_with_findings")
        found = S.findings(summary).query("check_id == 'working_age_population_divergent'")
        self.assertEqual(len(found), 1)
        self.assertIn("+20.0%", found.iloc[0]["message"])

    def test_an_unreachable_benchmark_is_not_accessible_and_still_advances(self) -> None:
        S.offline_external(self, wdi=wdi(None))
        summary = S.run_validation(self.root)
        row = S.record(summary, checks_benchmark.CHECK_ID)
        self.assertEqual(row["status"], "not_accessible")
        self.assertEqual(row["finding_count"], 0)
        self.assertTrue(summary["advance_to_step_6"])
        self.assertFalse(summary["execution_failed"])
        # The attempt is on the External Access ledger, not only in the check status.
        attempts = S.access_events(summary).query(f"series == '{checks_benchmark.WDI_INDICATOR}'")
        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts.iloc[0]["status"], "not_accessible")

    def test_a_survey_without_country_or_year_is_not_applicable(self) -> None:
        """The default fixture: no country, no year, so nothing external is attempted."""
        S.no_network(self)
        summary = S.run_validation(S.survey_root_with(self.base, S.frame(WEIGHTS), "NOC_2025_DEMO"))
        self.assertEqual(S.record(summary, checks_benchmark.CHECK_ID)["status"], "not_applicable")
        self.assertTrue(summary["advance_to_step_6"])
        self.assertFalse(summary["execution_failed"])


if __name__ == "__main__":
    unittest.main()
