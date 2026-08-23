"""W2-E: the per-variable missingness profile, proved by running it.

Every claim this module makes is proved against a REAL Stata file built by
``support_survey.dta_with_extended_missing`` and run through the real validator, because
the whole defect is a property of how pandas reads a ``.dta`` and cannot be reproduced with
a hand-made DataFrame.

The two proofs that matter most are the negative ones:

  * ``NoRegressionTests`` -- the scoped second read never reaches the frame the rest of the
    suite reads. The Findings CSV is byte-identical with and without this check, but that
    comparison is NOT sufficient on its own and this file says so: the missingness family
    runs last, so a leak would land after every other family had read the frame. Measured,
    not assumed -- a deliberately leaky build passes the CSV comparison. The real proof
    re-runs four other families on the shared frame and compares their findings, and
    ``test_the_leak_proof_is_not_vacuous`` shows that proof failing on a real leak.
  * ``NeverBlocksTests``  -- this finding cannot reach either blocking mechanism, asserted
    against the shipped registry rather than against intent.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import support_survey as S  # noqa: E402
from gld_validation import checks_missingness  # noqa: E402
from gld_validation.checks_contract import run_contract_checks  # noqa: E402
from gld_validation.checks_format import run_format_checks  # noqa: E402
from gld_validation.checks_logic import run_logic_checks  # noqa: E402
from gld_validation.checks_wage import run_wage_checks  # noqa: E402
from gld_validation.results import build_check_ledger  # noqa: E402
from gld_validation.schema import load_simple_yaml  # noqa: E402

RULES = json.loads((ROOT / "references" / "validation_rules.json").read_text(encoding="utf-8"))["rules"]

#: 14 values for ``educy`` (years of education), matching ``support_survey.PEOPLE``:
#: two ``.a`` ("refused"), one ``.b`` ("does not know"), four ordinary blanks, seven real
#: values. The shipped read turns all seven missings into one indistinguishable NaN.
EDUCY_WITH_CODES = [1, 2, None, ".a", ".b", ".a", 7, None, None, ".", 3, 4, 5, 6]

#: The same column with no extended codes at all: MERELY BLANK. Same number of missing
#: records as ``EDUCY_WITH_CODES``, which is what makes the comparison meaningful -- the
#: profile has to tell these two apart on something other than how much is missing.
WMONTHS_MERELY_BLANK = [12, 11, None, None, None, None, 12, None, None, None, 10, 12, 12, 11]

PROFILE_GLOB = "*_Missingness_Profile.csv"
WORK = Path("Work") / "5 - Single Year Validation"


def dta_root(base: Path, columns: dict[str, list[Any]], name: str = "TST_2025_DEMO",
             extra: pd.DataFrame | None = None) -> tuple[Path, dict[str, dict[str, int]]]:
    """A survey root whose one harmonized file is a ``.dta`` carrying real Stata markers.

    ``support_survey.survey_root_dta`` builds the same thing but discards the marker
    census; these tests assert against what the FILE holds, not against what the test meant
    to write, so they call ``dta_with_extended_missing`` directly as its docstring directs.
    """
    root = base / name
    harmonized = root / "Data" / "Harmonized"
    harmonized.mkdir(parents=True, exist_ok=True)
    census = S.dta_with_extended_missing(
        harmonized / f"{name}_harmonized.dta",
        columns,
        extra=S.frame(S.USABLE_WEIGHTS) if extra is None else extra,
    )
    return root, census


def profile(root: Path) -> pd.DataFrame:
    matches = sorted((root / WORK).glob(PROFILE_GLOB))
    assert len(matches) == 1, f"expected exactly one missingness profile, found {matches}"
    return pd.read_csv(matches[0], keep_default_na=False, dtype=str)


def profile_row(root: Path, variable: str) -> dict[str, Any]:
    table = profile(root)
    rows = table[table["variable"] == variable]
    assert len(rows) == 1, f"expected one profile row for {variable}, got {len(rows)}"
    return rows.iloc[0].to_dict()


def collapsed(summary: dict[str, Any]) -> pd.DataFrame:
    found = S.findings(summary)
    if found.empty:
        return found
    return found[found["check_id"] == "extended_missing_collapsed"]


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        checks_missingness.reset_check_events()


# ---------------------------------------------------------------------------
# Defect (i): a refusal is not a blank
# ---------------------------------------------------------------------------

class ExtendedMissingTests(TempCase):
    def test_a_variable_carrying_codes_is_distinguished_from_one_merely_blank(self) -> None:
        """The core proof. Same missing COUNT, different missing MEANING, reported apart."""
        root, census = dta_root(self.base, {
            "educy": EDUCY_WITH_CODES,
            "wmonths": WMONTHS_MERELY_BLANK,
        })
        # What the file really holds, per the fixture's own census.
        self.assertEqual(census["educy"], {".": 4, ".a": 2, ".b": 1})
        self.assertEqual(census["wmonths"], {".": 7})

        summary = S.run_validation(root)
        educy = profile_row(root, "educy")
        wmonths = profile_row(root, "wmonths")

        # Identical realized missingness ...
        self.assertEqual(educy["n_missing"], "7")
        self.assertEqual(wmonths["n_missing"], "7")
        # ... and the profile still tells them apart, which the shared frame cannot.
        self.assertEqual(educy["extended_missing_codes"], ".a=2; .b=1")
        self.assertEqual(educy["n_extended_missing"], "3")
        self.assertEqual(wmonths["extended_missing_codes"], "")
        self.assertEqual(wmonths["n_extended_missing"], "0")
        self.assertEqual(educy["extended_missing_scan"], "scanned")

        # The shipped read really cannot see the difference: this is the defect, measured.
        shipped = pd.read_stata(
            root / "Data" / "Harmonized" / "TST_2025_DEMO_harmonized.dta",
            convert_categoricals=False,
        )
        self.assertEqual(str(shipped["educy"].dtype), "float64")
        self.assertEqual(int(shipped["educy"].isna().sum()), 7)
        self.assertEqual(int(shipped["wmonths"].isna().sum()), 7)

        rows = collapsed(summary)
        self.assertEqual(len(rows), 1, "one finding per affected variable, and only for it")
        self.assertEqual(rows.iloc[0]["variable"], "educy")
        self.assertEqual(rows.iloc[0]["severity"], "review")
        self.assertEqual(rows.iloc[0]["observed"], ".a=2; .b=1")
        self.assertIn("collapses", rows.iloc[0]["message"])

    def test_the_finding_fires_once_per_variable_not_once_per_code(self) -> None:
        root, _ = dta_root(self.base, {"educy": EDUCY_WITH_CODES})
        summary = S.run_validation(root)
        rows = collapsed(summary)
        self.assertEqual(len(rows), 1)
        self.assertEqual(S.record(summary, "missingness_profile")["finding_count"], 1)
        self.assertEqual(S.record(summary, "missingness_profile")["status"], "flagged")

    def test_two_affected_variables_produce_two_findings(self) -> None:
        root, _ = dta_root(self.base, {
            "educy": EDUCY_WITH_CODES,
            "wmonths": [12, 11, ".c", None, 9, 8, 12, None, 4, 5, 10, 12, 12, 11],
        })
        summary = S.run_validation(root)
        self.assertEqual(sorted(collapsed(summary)["variable"]), ["educy", "wmonths"])
        self.assertEqual(profile_row(root, "wmonths")["extended_missing_codes"], ".c=1")

    def test_a_normal_variable_does_not_flag(self) -> None:
        """A .dta with no extended codes anywhere: scanned, described, nothing flagged."""
        root, _ = dta_root(self.base, {"educy": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 3, 4, 5, 6]})
        summary = S.run_validation(root)
        self.assertTrue(collapsed(summary).empty)
        row = S.record(summary, "missingness_profile")
        self.assertEqual(row["status"], "passed")
        educy = profile_row(root, "educy")
        self.assertEqual(educy["n_missing"], "0")
        self.assertEqual(educy["pct_missing"], "0.0")
        self.assertEqual(educy["extended_missing_scan"], "scanned")

    def test_plain_missing_alone_never_flags_even_when_the_variable_is_empty(self) -> None:
        root, census = dta_root(self.base, {"educy": [None] * 14})
        self.assertEqual(census["educy"], {".": 14})
        summary = S.run_validation(root)
        self.assertTrue(collapsed(summary).empty)
        self.assertEqual(profile_row(root, "educy")["n_non_missing"], "0")
        self.assertEqual(profile_row(root, "educy")["pct_missing"], "100.0")


# ---------------------------------------------------------------------------
# Degradation: say so, do not hide it and do not invent a finding
# ---------------------------------------------------------------------------

class DegradationTests(TempCase):
    def test_a_csv_input_records_why_the_extended_half_did_not_run(self) -> None:
        """The same data as CSV: profile built, extended half not applicable, no false finding."""
        data = S.frame_with(
            S.USABLE_WEIGHTS,
            educy=[np.nan if value is None or isinstance(value, str) else float(value)
                   for value in EDUCY_WITH_CODES],
        )
        root = S.survey_root_with(self.base, data)
        summary = S.run_validation(root)

        self.assertTrue(collapsed(summary).empty, "a CSV cannot carry codes, so nothing may flag")
        educy = profile_row(root, "educy")
        self.assertEqual(educy["n_missing"], "7", "the profile itself still ran")
        self.assertEqual(educy["extended_missing_codes"], "")
        self.assertTrue(educy["extended_missing_scan"].startswith("not_applicable: "))
        self.assertIn(".csv", educy["extended_missing_scan"])
        # 'passed' is the honest answer here and 'not_applicable' would not be: the profile
        # is the primary deliverable, it was built, and the format genuinely has nothing to
        # miss. The output states the degradation per variable instead of the ledger hiding
        # the profile behind a not_applicable row.
        self.assertEqual(S.record(summary, "missingness_profile")["status"], "passed")

    def test_an_unrecorded_data_file_reads_not_applicable_never_passed_never_failed(self) -> None:
        root = S.survey_root(self.base, S.USABLE_WEIGHTS)
        issues = checks_missingness.run_missingness_checks(
            S.frame(S.USABLE_WEIGHTS), root, {}, RULES,
        )
        self.assertEqual(issues, [])
        self.assertEqual(
            checks_missingness.get_check_events(),
            [{"check_id": "missingness_profile", "status": "not_applicable"}],
        )
        self.assertEqual(self.ledger_status(), "not_applicable")

    def test_a_vanished_data_file_reads_not_applicable_and_does_not_raise(self) -> None:
        root = S.survey_root(self.base, S.USABLE_WEIGHTS)
        metadata = {"data_file": str(self.base / "gone" / "nothing.dta")}
        issues = checks_missingness.run_missingness_checks(
            S.frame(S.USABLE_WEIGHTS), root, metadata, RULES,
        )
        self.assertEqual(issues, [])
        self.assertEqual(self.ledger_status(), "not_applicable")
        self.assertIn("no longer readable", profile_row(root, "age")["extended_missing_scan"])

    def test_an_unreadable_dta_reads_not_applicable_rather_than_crashing_the_family(self) -> None:
        """A corrupt .dta must not become an execution failure: that would BLOCK the run."""
        corrupt = self.base / "corrupt.dta"
        corrupt.write_bytes(b"this is not a Stata file")
        root = S.survey_root(self.base, S.USABLE_WEIGHTS)
        issues = checks_missingness.run_missingness_checks(
            S.frame(S.USABLE_WEIGHTS), root, {"data_file": str(corrupt)}, RULES,
        )
        self.assertEqual(issues, [])
        self.assertEqual(self.ledger_status(), "not_applicable")
        self.assertIn("could not be re-read", profile_row(root, "age")["extended_missing_scan"])

    def test_an_unregistered_rule_reads_not_applicable(self) -> None:
        root = S.survey_root(self.base, S.USABLE_WEIGHTS)
        issues = checks_missingness.run_missingness_checks(
            S.frame(S.USABLE_WEIGHTS), root, {"data_file": "x.csv"}, [],
        )
        self.assertEqual(issues, [])
        self.assertEqual(self.ledger_status(), "not_applicable")

    def test_an_empty_dataset_reads_not_applicable(self) -> None:
        root = S.survey_root(self.base, S.USABLE_WEIGHTS)
        issues = checks_missingness.run_missingness_checks(
            S.frame(S.USABLE_WEIGHTS).iloc[0:0], root, {"data_file": "x.csv"}, RULES,
        )
        self.assertEqual(issues, [])
        self.assertEqual(self.ledger_status(), "not_applicable")

    def ledger_status(self) -> str:
        """Put this module's declared event through the REAL ledger builder.

        The declaration channel is only honest if the ledger actually honours it, and the
        rule carries no ``requires_any``, so without the declaration the row would read
        ``passed`` -- the exact lie ``PENDING_MODULES`` used to prevent.
        """
        overrides = {event["check_id"]: event["status"] for event in checks_missingness.get_check_events()}
        records = build_check_ledger(RULES, [], set(), {}, set(), overrides)
        return next(r.status for r in records if r.check_id == "missingness_profile")

    def test_without_the_declaration_the_row_would_read_passed(self) -> None:
        """Proves the previous assertions are not vacuous: no declaration means 'passed'."""
        records = build_check_ledger(RULES, [], set(), {}, set(), {})
        self.assertEqual(
            next(r.status for r in records if r.check_id == "missingness_profile"),
            "passed",
        )


# ---------------------------------------------------------------------------
# Defect (ii): the declared universe, carried and NOT parsed
# ---------------------------------------------------------------------------

class UniverseTests(TempCase):
    UNIVERSE = "persons aged 15 and older who ever attended school"

    def test_the_declared_universe_is_carried_next_to_the_realized_missingness(self) -> None:
        root, _ = dta_root(self.base, {"educy": EDUCY_WITH_CODES})
        S.with_mapping(root, {
            "educy": {"sources": ["p_educ_years"], "universe": self.UNIVERSE},
            "age": {"sources": ["p_age"], "universe": "whole sample"},
        })
        summary = S.run_validation(root)
        educy = profile_row(root, "educy")
        self.assertEqual(educy["universe"], self.UNIVERSE)
        self.assertEqual(educy["universe_source"], "TST_2025_DEMO_mapping.json")
        self.assertEqual(profile_row(root, "age")["universe"], "whole sample")
        # A variable the mapping never declared carries no universe, and the source column
        # still says where the answer came from.
        self.assertEqual(profile_row(root, "weight")["universe"], "")
        self.assertIn(self.UNIVERSE, collapsed(summary).iloc[0]["context_notes"])

    def test_no_mapping_means_an_explained_blank_not_a_silent_one(self) -> None:
        root, _ = dta_root(self.base, {"educy": EDUCY_WITH_CODES})
        S.run_validation(root)
        educy = profile_row(root, "educy")
        self.assertEqual(educy["universe"], "")
        self.assertIn("Step 3 mapping", educy["universe_source"])
        self.assertIn("no 'Work/3 - Harmonization' folder", educy["universe_source"])

    def test_the_universe_prose_is_never_parsed(self) -> None:
        """De-scoped and staying de-scoped: no predicate is derived from the prose.

        The universe here says the question applies to a sub-population, and ``educy`` is
        90 percent missing. If this module drew a conclusion from that pairing it would be
        parsing the prose. It reports both numbers and says nothing.
        """
        root, _ = dta_root(self.base, {"educy": [1, None, None, None, None, None, None,
                                                 None, None, None, None, None, None, None]})
        S.with_mapping(root, {"educy": {"sources": ["p_educ_years"], "universe": "whole sample"}})
        summary = S.run_validation(root)
        educy = profile_row(root, "educy")
        self.assertEqual(educy["universe"], "whole sample")
        self.assertEqual(educy["pct_missing"], "92.86")
        self.assertTrue(collapsed(summary).empty)
        self.assertEqual(
            [item for item in S.findings(summary)["check_id"] if str(item).startswith("universe")],
            [],
            "no universe-derived finding exists, in this wave or by accident",
        )


# ---------------------------------------------------------------------------
# The no-regression proof: the scoped second read did not leak
# ---------------------------------------------------------------------------

def stubbed(root: Path) -> dict[str, Any]:
    """Run the validator with this module reduced to the Wave-2b stub it replaced."""
    def stub(df: pd.DataFrame, survey_root: Path, metadata: dict[str, Any],
             rules: list[dict[str, Any]]) -> list[Any]:
        checks_missingness.EVENTS.record(checks_missingness.CHECK_ID, "not_applicable")
        return []

    with patch.object(checks_missingness, "run_missingness_checks", stub):
        return S.run_validation(root)


def busy_frame() -> pd.DataFrame:
    """A frame that reaches the format, logic, contract and wage families at once."""
    return S.frame_with(
        S.USABLE_WEIGHTS,
        hhid=["H%02d" % (index // 2) for index in range(14)],
        pid=["P%02d" % index for index in range(14)],
        empstat=[1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1],
        wage_no_compen=[1000.0 * (index + 1) for index in range(14)],
        unitwage=5,
        whours=[40, 45, 200, 38, 42, 40, 39, 41, 44, 37, 40, 43, 40, 40],
        whours_2=[8, 6, 4, 5, 6, 7, 8, 5, 4, 6, 7, 8, 5, 6],
        njobs=2,
    )


def other_families(df: pd.DataFrame) -> list[Any]:
    """What four other families see in this frame. Their answers must not move."""
    schema = load_simple_yaml(S.SEED)
    return (
        run_format_checks(df, schema)
        + run_contract_checks(df, schema)
        + run_logic_checks(df)
        + run_wage_checks(df)
    )


class NoRegressionTests(TempCase):
    def test_the_findings_csv_is_byte_identical_with_and_without_this_check(self) -> None:
        """THE proof that the second read did not touch the frame every other family reads."""
        data = busy_frame()
        with_check = S.run_validation(S.survey_root_with(self.base / "a", data))
        without = stubbed(S.survey_root_with(self.base / "b", data))

        before = Path(without["outputs"]["findings_csv"]).read_bytes()
        after = Path(with_check["outputs"]["findings_csv"]).read_bytes()
        self.assertEqual(after, before)
        self.assertGreater(
            len(S.findings(with_check)), 3,
            "the comparison is only worth anything if the other families really produced findings",
        )

    def test_on_a_dta_input_every_other_familys_finding_is_unchanged(self) -> None:
        """Same comparison where the second read actually happens.

        MEASURED LIMIT, recorded rather than assumed: this family runs LAST in
        ``OUTPUT_SIDE_FAMILIES``, so a leak into ``df`` would land after every other family
        had already read the frame and this CSV would come out identical anyway. A
        deliberately leaky build of this module passes this test and fails
        ``test_no_other_family_sees_a_different_frame_after_this_check_runs`` -- which is
        therefore the real leak proof, and why it exists separately.
        """
        data = busy_frame()
        root_a, _ = dta_root(self.base / "a", {"educy": EDUCY_WITH_CODES}, extra=data)
        root_b, _ = dta_root(self.base / "b", {"educy": EDUCY_WITH_CODES}, extra=data)
        with_check = S.run_validation(root_a)
        without = stubbed(root_b)

        def other_rows(summary: dict[str, Any]) -> list[dict[str, Any]]:
            table = pd.read_csv(summary["outputs"]["findings_csv"], keep_default_na=False, dtype=str)
            return table[table["check_id"] != "extended_missing_collapsed"].to_dict("records")

        self.assertEqual(other_rows(with_check), other_rows(without))
        self.assertEqual(len(collapsed(with_check)), 1)
        self.assertTrue(collapsed(without).empty)

    def test_no_other_family_sees_a_different_frame_after_this_check_runs(self) -> None:
        """THE leak proof, and it does not depend on this family's position in the run order.

        V4 is a DTYPE flip: the second read returns ``object`` columns holding
        ``StataMissingValue`` where the shared read returns ``float64`` holding ``NaN``. If
        one of those columns ever reached ``df``, every numeric comparison, ``dropna`` and
        weighted sum in the suite would change answer. So the frame is compared cell by
        cell AND four other families are re-run on it and must produce exactly what they
        produced before this check touched it.
        """
        root, _ = dta_root(self.base, {"educy": EDUCY_WITH_CODES}, extra=busy_frame())
        data_file = root / "Data" / "Harmonized" / "TST_2025_DEMO_harmonized.dta"
        shared = pd.read_stata(data_file, convert_categoricals=False)
        before_frame = shared.copy(deep=True)
        before_issues = other_families(shared)
        self.assertGreater(len(before_issues), 3, "the re-run must actually produce findings")

        issues = checks_missingness.run_missingness_checks(
            shared, root, {"data_file": str(data_file)}, RULES,
        )
        self.assertEqual(len(issues), 1)
        pd.testing.assert_frame_equal(shared, before_frame)
        self.assertEqual(other_families(shared), before_issues)
        self.assertEqual(str(shared["educy"].dtype), "float64")
        self.assertEqual(int(shared["educy"].isna().sum()), 7)

    def test_the_leak_proof_is_not_vacuous(self) -> None:
        """A build that DOES leak the second read must fail the test above. Measured, not assumed.

        Without this, the leak proof is only as good as the assumption that a leak would
        show up -- and the CSV comparison above already demonstrates that assumption can be
        wrong.
        """
        root, _ = dta_root(self.base, {"educy": EDUCY_WITH_CODES}, extra=busy_frame())
        data_file = root / "Data" / "Harmonized" / "TST_2025_DEMO_harmonized.dta"
        shared = pd.read_stata(data_file, convert_categoricals=False)
        before_frame = shared.copy(deep=True)
        before_issues = other_families(shared)

        self.assertGreater(len(before_issues), 3)

        leaked = pd.read_stata(data_file, convert_categoricals=False, convert_missing=True)
        shared["educy"] = leaked["educy"].values          # the one line V4 forbids

        with self.assertRaises(AssertionError):
            pd.testing.assert_frame_equal(shared, before_frame)
        # And the blast radius is bigger than "a different number". Measured here: an
        # object column of StataMissingValue makes ``checks_contract`` raise
        # ``TypeError: unhashable type`` inside ``Series.nunique``, which the runner files
        # under the family name and ``build_check_ledger`` turns into ``failed`` -- an
        # execution failure that stops Step 6. That is what io.py is being protected from.
        with self.assertRaises(TypeError):
            other_families(shared)

    def test_the_scan_returns_counts_and_never_a_frame(self) -> None:
        """The object-dtype frame is local by construction; only counts escape."""
        root, _ = dta_root(self.base, {"educy": EDUCY_WITH_CODES})
        data_file = root / "Data" / "Harmonized" / "TST_2025_DEMO_harmonized.dta"
        scan = checks_missingness._scan_extended_missing({"data_file": str(data_file)})
        self.assertEqual(scan.codes, {"educy": {".": 4, ".a": 2, ".b": 1}})
        self.assertFalse(scan.inconclusive)
        self.assertNotIsInstance(scan.codes["educy"], pd.DataFrame)
        self.assertTrue(all(isinstance(count, int) for count in scan.codes["educy"].values()))


# ---------------------------------------------------------------------------
# Disposition: flag only, and it must stay that way
# ---------------------------------------------------------------------------

class NeverBlocksTests(TempCase):
    def test_a_flagged_run_still_advances_and_exits_zero(self) -> None:
        root, _ = dta_root(self.base, {"educy": EDUCY_WITH_CODES})
        summary = S.run_validation(root)
        self.assertEqual(len(collapsed(summary)), 1)
        self.assertTrue(summary["advance_to_step_6"])
        self.assertFalse(summary["content_block"])
        self.assertFalse(summary["execution_failed"])
        self.assertEqual(summary["content_blocking_checks"], [])
        self.assertEqual(S.run_cli(root).returncode, 0)

    def test_the_rule_carries_no_content_block_key_at_all(self) -> None:
        rule = next(item for item in RULES if item["check_id"] == "missingness_profile")
        self.assertNotIn("content_block", rule)
        self.assertEqual(rule["finding_ids"], ["extended_missing_collapsed"])
        self.assertEqual(tuple(rule["finding_ids"]), checks_missingness.FINDING_IDS)

    def test_the_finding_cannot_be_attributed_to_either_blocking_rule(self) -> None:
        """Not intent -- structure. A blocker could also catch a finding by prefix or block."""
        blockers = [item for item in RULES if item.get("content_block")]
        self.assertEqual(
            sorted(item["check_id"] for item in blockers),
            ["declared_targets_populated", "survey_weight_usable"],
            "M1's opted-in set is exactly two; this wave adds no blocker",
        )
        for rule in blockers:
            self.assertNotIn("extended_missing_collapsed", rule.get("finding_ids", []))
            self.assertNotIn("extended_missing_collapsed", [rule["check_id"]])
            for prefix in rule.get("finding_prefixes", []):
                self.assertFalse("extended_missing_collapsed".startswith(prefix))
            self.assertNotIn(checks_missingness.BLOCK, rule.get("finding_blocks", []))


if __name__ == "__main__":
    unittest.main()
