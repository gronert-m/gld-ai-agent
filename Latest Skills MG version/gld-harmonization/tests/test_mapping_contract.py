"""W2-F and W2-G: what a mapping has to account for before Step 3 accepts it.

Two holes, both of them silent, both closed here through the same mechanism -- Step 3
semantic rejection (``mapping_rejected``). Neither touches the Step 5 content-block
channel, and the exact-set assertion in
``gld-single-year-validation/tests/test_content_block_channel.py`` is untouched and still
holds: this file adds nothing to it.

**W2-G, the derivation hole.** ``validate_mapping`` skipped the consistency check whenever
either the child or the canonical parent declared ``sources: []``. Two different claims
were hiding behind that one skip. "The parent is unbuilt too" is legitimate -- a survey
with no industry module maps neither ``industrycat_isic`` nor ``industrycat10`` -- and the
repo's own correct fixture relies on it six times, so rejecting it rejects real work. "The
parent is populated and the child is not" is self-contradictory, and it is now rejected.
Neither of those distinguishes the empty mapping, where every pair takes the first exit
and the whole derivation contract quietly evaporates. What distinguishes it is not visible
in any single pair: no row anywhere names a source. That is the third guard.

**W2-F, the value hole.** ``value_map.from`` was read by nothing and ``unmapped_raw_values``
had zero readers, so a raw code the mapping forgot became missing data with no trace. The
check is narrow on purpose and every target it declines is written down with the reason,
because a check that declines silently is indistinguishable from one that passed.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
VALIDATOR = ROOT / "gld-harmonization/scripts/validate_mapping.py"


def module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(value)
    return value


mapping_mod = module(VALIDATOR, "validate_mapping")

SCHEMA = mapping_mod.load_object(ROOT / "gld-harmonization/references/mapping.schema.json")
SEED = mapping_mod.load_object(ROOT / "gld-schema/gld_schema_seed.yaml")
CONTRACT = mapping_mod.load_object(ROOT / "gld-harmonization/references/derivation_contract.json")

#: The one dependency every test here uses, read from the contract rather than retyped.
CHILD = "industrycat10"
PARENT = CONTRACT["dependencies"][CHILD]["preferred_parent"]


def row(target: str, **patch: Any) -> dict[str, Any]:
    return {
        "target": target, "block": "8. Labour", "sources": [],
        "universe": "lstatus == 1", "confidence": "high", **patch,
    }


def source_schema(**variables: dict[str, str]) -> dict[str, Any]:
    """A Step 1 source-data schema in the shape the contract publishes."""
    return {
        "schema_version": "source-data-schema-draft-1",
        "survey": {"countrycode": "TST", "year": "2025", "survey": "DEMO"},
        "units": [{
            "unit_id": "person",
            "source": {"n_obs": 14},
            "variables": [
                {"name": name, "label": f"raw {name}", "value_labels": labels}
                for name, labels in variables.items()
            ],
        }],
    }


class MappingContractTestCase(unittest.TestCase):
    def validate(self, variables: list[dict[str, Any]], *, source: dict[str, Any] | None = None,
                 require_complete: bool = False) -> dict[str, Any]:
        """Run the shipped validator and return its report. Raises exactly as Step 3 sees it."""
        report: dict[str, Any] = {"derivations": [], "value_coverage": []}
        mapping = {
            "schema_version": "gld-harmonization-mapping-draft-1",
            "survey": {"countrycode": "TST", "year": 2025, "survey": "DEMO"},
            "variables": variables, "user_review_items": [],
        }
        mapping_mod.validate_mapping(
            mapping, SCHEMA, SEED, CONTRACT, require_complete, None,
            source_schema=source, report=report,
        )
        return report

    def entry(self, report: dict[str, Any], section: str, target: str) -> dict[str, Any]:
        matches = [item for item in report[section] if item["target"] == target]
        self.assertEqual(len(matches), 1, f"{target} must be recorded exactly once in {section}")
        return matches[0]


class DerivationConsistencyTests(MappingContractTestCase):
    def test_a_child_built_from_nothing_beside_a_populated_parent_is_rejected(self) -> None:
        """The mapping says the survey codes four-digit ISIC and, in the next row, that
        nothing at all builds the one-digit grouping derived from it. This is the shape the
        skip used to hide, and no fixture in the repo has it, which is why it is built here."""
        with self.assertRaisesRegex(ValueError, "declares no sources while its canonical parent"):
            self.validate([row(PARENT, sources=["p_ind"]), row(CHILD)])

    def test_the_rejection_names_the_target_and_the_parent_and_the_way_out(self) -> None:
        with self.assertRaises(ValueError) as caught:
            self.validate([row(PARENT, sources=["p_ind"]), row(CHILD)])
        message = str(caught.exception)
        self.assertIn(CHILD, message)
        self.assertIn(PARENT, message)
        self.assertIn("p_ind", message, "the message must say what the parent IS built from")
        self.assertIn("derivation_override", message)

    def test_a_child_built_from_nothing_beside_an_unbuilt_parent_is_accepted(self) -> None:
        """THE FALSE-BLOCK GUARD. A survey with no industry module maps neither target.
        Measured against the repo's own correct fixture, rejecting this shape rejects six
        real pairs, so it stays a skip -- but a recorded one. The mapping carries a real
        row as well, so this is the pair-level verdict and not the wholesale guard below."""
        report = self.validate([row(PARENT), row(CHILD), row("age", sources=["age"], universe="all")])
        recorded = self.entry(report, "derivations", CHILD)
        self.assertEqual(recorded["status"], "not_applicable")
        self.assertIn("neither", recorded["reason"])

    def test_a_parent_the_mapping_never_claims_still_skips(self) -> None:
        """A mapping that does not carry the parent row at all -- the survey has no
        industry module and the mapping is a fragment -- must not be rejected."""
        report = self.validate([row(CHILD, sources=["p_ind_group"])])
        self.assertEqual(self.entry(report, "derivations", CHILD)["status"], "not_applicable")

    def test_a_populated_child_must_still_use_the_canonical_parent(self) -> None:
        """The guard that already shipped. Its message is unchanged, and the existing
        assertion in test_semantic_guards.py pins it."""
        with self.assertRaisesRegex(ValueError, "must derive from populated canonical parent"):
            self.validate([row(PARENT, sources=["p_ind"]), row(CHILD, sources=["p_ind_group"])])


class WholesaleSkipTests(MappingContractTestCase):
    def test_a_mapping_in_which_no_row_names_a_source_is_rejected(self) -> None:
        """The empty-mapping hole. Every pair skips for a reason that is individually
        plausible and collectively impossible: a harmonization that builds nothing from
        anything is not a harmonization."""
        with self.assertRaisesRegex(ValueError, "no variable in this mapping is built from any source"):
            self.validate([row(PARENT), row(CHILD), row("occup_isco"), row("occup")])

    def test_the_rejection_names_every_check_that_skipped(self) -> None:
        with self.assertRaises(ValueError) as caught:
            self.validate([row(PARENT), row(CHILD), row("occup_isco"), row("occup")])
        message = str(caught.exception)
        self.assertIn(CHILD, message)
        self.assertIn("occup", message)

    def test_one_named_source_anywhere_keeps_the_guard_quiet(self) -> None:
        """The guard is about the mapping as a whole, not about any one row. A survey that
        maps a single variable from a single raw column is a real, if thin, harmonization."""
        self.validate([row(PARENT), row(CHILD), row("age", sources=["age_raw"], universe="all")])

    def test_a_fragment_with_no_derived_targets_is_left_alone(self) -> None:
        """Scoped to the derivation contract on purpose: the guard fires because derivation
        checks skipped, so a fragment carrying none of them has nothing to be silent about.
        Under --require-complete the derived targets are always present, so the pipeline
        path is unaffected by this narrowing."""
        self.validate([row("age", universe="all"), row("male", universe="all")])


class DerivationOverrideTests(MappingContractTestCase):
    OVERRIDE = {
        "parent_target": PARENT, "reviewer": "A. Reviewer",
        "reason": "the NSO delivered the one-digit grouping pre-coded and the detailed code separately",
    }

    def test_an_attributed_override_lets_an_unbuilt_child_through(self) -> None:
        report = self.validate([row(PARENT, sources=["p_ind"]), row(CHILD, derivation_override=self.OVERRIDE)])
        recorded = self.entry(report, "derivations", CHILD)
        self.assertEqual(recorded["status"], "overridden")
        self.assertIn("A. Reviewer", recorded["reason"], "an exemption must name who approved it")

    def test_an_override_naming_the_wrong_parent_is_rejected(self) -> None:
        """D4's point. One truthy string used to excuse every dependency on the row; an
        override now has to say which derivation it departs from."""
        wrong = {**self.OVERRIDE, "parent_target": "occup_isco"}
        with self.assertRaisesRegex(ValueError, "must name the derivation it departs from"):
            self.validate([row(PARENT, sources=["p_ind"]), row(CHILD, derivation_override=wrong)])

    def test_the_old_free_string_override_no_longer_validates(self) -> None:
        """DECLARED BREAKING CHANGE (D4). Zero producers and zero fixtures carried one, so
        nothing in the repo breaks -- but the schema break is real and this is the proof."""
        with self.assertRaisesRegex(ValueError, "mapping schema validation failed"):
            self.validate([row(PARENT, sources=["p_ind"]),
                           row(CHILD, derivation_override="approved by the reviewer")])

    def test_an_unattributed_override_no_longer_validates(self) -> None:
        with self.assertRaisesRegex(ValueError, "mapping schema validation failed"):
            self.validate([
                row(PARENT, sources=["p_ind"]),
                row(CHILD, derivation_override={"parent_target": PARENT, "reason": "because"}),
            ])


class ValueMapCoverageTests(MappingContractTestCase):
    ACT = {"1": "Worked last week", "2": "Looked for work", "3": "Neither"}

    def lstatus(self, value_map: list[dict[str, Any]], **patch: Any) -> dict[str, Any]:
        return row("lstatus", sources=["p_act"], value_map=value_map, **patch)

    FULL = [
        {"from": 1, "to": 1, "label": "Worked last week", "target_label": "Employed"},
        {"from": 2, "to": 2, "label": "Looked for work", "target_label": "Unemployed"},
        {"from": 3, "to": 3, "label": "Neither", "target_label": "Non-LF"},
    ]

    def test_a_forgotten_raw_code_is_rejected_and_named(self) -> None:
        with self.assertRaises(ValueError) as caught:
            self.validate([self.lstatus(self.FULL[:2])], source=source_schema(p_act=self.ACT))
        message = str(caught.exception)
        self.assertIn("lstatus", message)
        self.assertIn("p_act", message)
        self.assertIn("3", message)
        self.assertIn("Neither", message, "a bare code number does not tell a reviewer what was lost")
        self.assertIn("unmapped_raw_values", message, "the message must name the way out")

    def test_unmapped_raw_values_is_the_escape_hatch(self) -> None:
        """The entire justification for rejecting here rather than flagging: a truthful
        author can always satisfy this check without inventing a recode."""
        report = self.validate(
            [self.lstatus(self.FULL[:2], unmapped_raw_values=[3])],
            source=source_schema(p_act=self.ACT),
        )
        self.assertEqual(self.entry(report, "value_coverage", "lstatus")["status"], "passed")

    def test_a_complete_recode_passes(self) -> None:
        report = self.validate([self.lstatus(self.FULL)], source=source_schema(p_act=self.ACT))
        self.assertEqual(self.entry(report, "value_coverage", "lstatus")["status"], "passed")

    def test_a_written_condition_is_recorded_not_applicable_not_failed(self) -> None:
        """THE FALSE-BLOCK GUARD, at the mechanism rather than by accident. ``from`` is
        allowed to carry prose ("ISIC Rev.4 divisions 10-33"), and a coverage check that did
        not know the difference would reject the repo's own correct mapping. Proven here on
        a source that DOES record value labels, so the prose is the only thing declining."""
        prose = [{"from": "codes 1 and 2", "to": 1, "label": "In work", "target_label": "Employed"}]
        report = self.validate([self.lstatus(prose)], source=source_schema(p_act=self.ACT))
        recorded = self.entry(report, "value_coverage", "lstatus")
        self.assertEqual(recorded["status"], "not_applicable")
        self.assertIn("written condition", recorded["reason"])

    def test_string_and_numeric_codes_are_the_same_raw_code(self) -> None:
        """Value labels arrive from JSON with string keys; ``from`` is typed string OR
        number. Comparing them raw would report every numeric recode as incomplete."""
        as_text = [dict(entry, **{"from": str(entry["from"])}) for entry in self.FULL]
        report = self.validate([self.lstatus(as_text)], source=source_schema(p_act=self.ACT))
        self.assertEqual(self.entry(report, "value_coverage", "lstatus")["status"], "passed")

    def test_a_float_code_matches_its_integer_label(self) -> None:
        floats = [dict(entry, **{"from": float(entry["from"])}) for entry in self.FULL]
        report = self.validate([self.lstatus(floats)], source=source_schema(p_act=self.ACT))
        self.assertEqual(self.entry(report, "value_coverage", "lstatus")["status"], "passed")

    def test_two_sources_are_not_applicable(self) -> None:
        report = self.validate(
            [row("lstatus", sources=["p_act", "p_act2"], value_map=self.FULL[:1])],
            source=source_schema(p_act=self.ACT),
        )
        recorded = self.entry(report, "value_coverage", "lstatus")
        self.assertEqual(recorded["status"], "not_applicable")
        self.assertIn("2 sources", recorded["reason"])

    def test_a_target_without_a_recode_table_is_not_applicable(self) -> None:
        """The stated residual. Coverage asks whether a recode table accounted for its
        source's codes; there is no recode table to ask about, and demanding one would newly
        reject every verbatim copy of a labelled raw variable."""
        report = self.validate([row("lstatus", sources=["p_act"])], source=source_schema(p_act=self.ACT))
        recorded = self.entry(report, "value_coverage", "lstatus")
        self.assertEqual(recorded["status"], "not_applicable")
        self.assertIn("no value_map", recorded["reason"])

    def test_a_source_with_no_recorded_labels_is_not_applicable(self) -> None:
        report = self.validate([self.lstatus(self.FULL[:1])], source=source_schema(p_act={}))
        recorded = self.entry(report, "value_coverage", "lstatus")
        self.assertEqual(recorded["status"], "not_applicable")
        self.assertIn("no value labels", recorded["reason"])

    def test_a_source_absent_from_the_schema_is_not_applicable(self) -> None:
        """``industrycat10``'s source is ``industrycat_isic``, a harmonized target rather
        than a raw variable. The schema knows nothing about it, and inventing a verdict from
        that would be a guess."""
        report = self.validate([self.lstatus(self.FULL[:1])], source=source_schema(urb={"1": "Urban"}))
        recorded = self.entry(report, "value_coverage", "lstatus")
        self.assertEqual(recorded["status"], "not_applicable")
        self.assertIn("not a raw variable", recorded["reason"])

    def test_units_that_disagree_about_a_variable_are_not_applicable(self) -> None:
        schema = source_schema(p_act=self.ACT)
        schema["units"].append({
            "unit_id": "household", "source": {"n_obs": 7},
            "variables": [{"name": "p_act", "label": "raw p_act", "value_labels": {"1": "Yes"}}],
        })
        report = self.validate([self.lstatus(self.FULL[:1])], source=schema)
        recorded = self.entry(report, "value_coverage", "lstatus")
        self.assertEqual(recorded["status"], "not_applicable")
        self.assertIn("different value labels", recorded["reason"])

    def test_without_a_source_schema_the_check_is_inactive_and_says_so(self) -> None:
        """The kill switch. Dropping ``--source-schema`` from the Step 3 command turns the
        check off without editing the validator -- and the report says the check did not run
        rather than leaving a reader to assume it passed."""
        report = self.validate([self.lstatus(self.FULL[:2])], source=None)
        self.assertEqual(report["value_coverage"], [
            {"target": "*", "status": "not_evaluated",
             "reason": "no --source-schema was supplied, so raw value coverage was not evaluated"},
        ])

    def test_every_target_is_recorded_one_way_or_the_other(self) -> None:
        """No silence. Every row gets a line, which is the difference between this check and
        the three years ``unmapped_raw_values`` spent with zero readers."""
        variables = [
            self.lstatus(self.FULL), row("age", sources=["age"], universe="all"),
            row(PARENT, sources=["p_ind"]), row(CHILD, sources=[PARENT]),
        ]
        report = self.validate(variables, source=source_schema(p_act=self.ACT, age={}, p_ind={}))
        self.assertEqual(
            [item["target"] for item in report["value_coverage"]],
            ["lstatus", "age", PARENT, CHILD],
        )
        self.assertTrue(all(item["reason"] for item in report["value_coverage"]))


class CommandLineTests(unittest.TestCase):
    """The seam Step 3 actually uses: exit code, and the report artifact on both paths."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)

    def run_validator(self, variables: list[dict[str, Any]], *, source: bool = True):
        mapping_path = self.base / "mapping.json"
        mapping_path.write_text(json.dumps({
            "schema_version": "gld-harmonization-mapping-draft-1",
            "survey": {"countrycode": "TST", "year": 2025, "survey": "DEMO"},
            "variables": variables, "user_review_items": [],
        }), encoding="utf-8")
        schema_path = self.base / "source_data_schema.json"
        schema_path.write_text(json.dumps(source_schema(
            p_act={"1": "Worked last week", "2": "Looked for work", "3": "Neither"},
        )), encoding="utf-8")
        report_path = self.base / "report.json"
        command = [sys.executable, str(VALIDATOR), str(mapping_path), "--report", str(report_path)]
        if source:
            command.extend(["--source-schema", str(schema_path)])
        result = subprocess.run(command, capture_output=True, text=True)
        return result, report_path

    def test_a_forgotten_code_exits_2_and_still_writes_the_report(self) -> None:
        """Step 3 turns a non-zero exit into ``semantic`` / ``mapping_rejected``. The report
        has to survive the rejection: the run that was stopped is the one a reviewer needs to
        read."""
        result, report_path = self.run_validator([row(
            "lstatus", sources=["p_act"],
            value_map=[{"from": 1, "to": 1, "label": "Worked", "target_label": "Employed"}],
        )])
        self.assertEqual(result.returncode, 2)
        self.assertIn("does not account for every raw value", result.stderr)
        self.assertTrue(report_path.is_file(), "the report must be written on the rejection path too")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["schema_version"], "gld-mapping-validation-report-1")

    def test_an_accounted_for_mapping_exits_0_and_reports_what_it_checked(self) -> None:
        result, report_path = self.run_validator([row(
            "lstatus", sources=["p_act"],
            value_map=[{"from": 1, "to": 1, "label": "Worked", "target_label": "Employed"}],
            unmapped_raw_values=[2, 3],
        )])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Value-map coverage: 1 target(s) checked", result.stdout)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual([item["status"] for item in report["value_coverage"]], ["passed"])


if __name__ == "__main__":
    unittest.main()
