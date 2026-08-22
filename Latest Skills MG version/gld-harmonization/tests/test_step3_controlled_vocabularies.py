"""The Step 3 semantic gate must enforce the controlled vocabularies (T4).

Before this, ``validate()`` enforced ``allowed_string_lengths`` for string
variables and ``allowed_values`` for numeric ones, and NOTHING for string
``allowed_values``. Two consequences, both of which shipped silently:

  * ``isic_version``/``isco_version``/``isced_version`` carry ``allowed_values``
    in the seed that were read for numerics only, so a garbage token was never
    caught at the gate;
  * ``icls_v`` carries no ``allowed_values`` in the seed AT ALL, so even turning
    the generic branch on would leave it unconstrained. The registry
    ``gld-schema/vocabularies.json`` is an OVERLAY that supplies the set the seed
    lacks.

The headline case is ``icls_v = "mixed"``. ``mixed`` and ``unclear`` are legal in
a Step 2 identification decision -- they record that a human did not resolve the
question -- and are a silent falsehood in a shipped dataset. A consumer that
imports gld-identification's four-value ``VALID_ICLS`` wholesale lets ``mixed``
ship. The gate reads the registry's ``shippable`` layer ONLY.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
GATE_SCRIPT = ROOT / "gld-harmonization/scripts/validate_step3_dataset.py"
SEED_PATH = ROOT / "gld-schema/gld_schema_seed.yaml"
REGISTRY_PATH = ROOT / "gld-schema/vocabularies.json"


def module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(value)
    return value


gate = module(GATE_SCRIPT, "validate_step3_dataset")
SEED = json.loads(SEED_PATH.read_text(encoding="utf-8-sig"))
REGISTRY = json.loads(REGISTRY_PATH.read_text(encoding="utf-8-sig"))


def run(frame: pd.DataFrame, **kwargs) -> list[str]:
    return gate.validate(frame, SEED, **kwargs)


def violation_for(violations: list[str], name: str) -> str | None:
    prefix = f"{name}: values outside allowed set"
    return next((item for item in violations if item.startswith(prefix)), None)


class RegistryLayeringTests(unittest.TestCase):
    """The registry's own shape is load-bearing: the gate reads `shippable` only.

    NOT duplicated here, and deliberately so -- the pipeline's own consumer of the
    same registry is covered by Agent C in
    gld-harmonization-pipeline/tests/test_outcomes.py:
      * test_no_decision_only_value_is_reachable_from_the_binding_vocabulary
      * test_editing_the_registry_moves_the_pipeline
      * test_longest_token_first_survives_the_rebuild
    Those pin stages.py BINDING_VOCABULARY to the registry. What is pinned HERE is
    the registry's content and this gate's use of it; the equivalent anti-drift
    proof for this consumer is
    FailClosedTests.test_an_edited_registry_is_re_read_not_served_from_cache,
    which shows the gate's verdict follows the registry file rather than a literal.
    """

    def test_decision_only_values_are_not_shippable_for_icls_v(self):
        entry = REGISTRY["vocabularies"]["icls_v"]
        self.assertEqual(["ICLS-13", "ICLS-19"], entry["shippable"])
        self.assertEqual(["mixed", "unclear"], entry["decision_only"])
        for value in entry["decision_only"]:
            self.assertNotIn(value, entry["shippable"])

    def test_no_decision_only_value_is_reachable_from_any_shippable_layer(self):
        for name, entry in REGISTRY["vocabularies"].items():
            with self.subTest(vocabulary=name):
                self.assertFalse(set(entry["shippable"]) & set(entry.get("decision_only", [])))

    def test_the_seed_still_declares_no_allowed_values_for_icls_v(self):
        """If this ever fails the overlay stopped being necessary -- but the gate
        must keep reading the registry, because the registry is the source."""
        self.assertNotIn("allowed_values", SEED["variables"]["icls_v"])

    def test_the_three_seed_backed_vocabularies_agree_with_the_registry(self):
        """isced_version is included deliberately: it is the unbriefed free rider
        (CC4), and it is only safe to gate because its vocabulary is confirmable
        against the seed. This test IS that confirmation."""
        for name in ("isic_version", "isco_version", "isced_version"):
            with self.subTest(variable=name):
                self.assertEqual(
                    SEED["variables"][name]["allowed_values"],
                    REGISTRY["vocabularies"][name]["shippable"],
                )

    def test_the_step2_sidecar_boundary_is_unchanged(self):
        """The paired false-block test for V5. A Step 2 identification decision may
        still legally say 'mixed'; only the DATASET boundary rejects it. Read-only:
        gld-identification is not this agent's to edit."""
        schema = json.loads(
            (ROOT / "gld-identification/references/identification_decisions.schema.json")
            .read_text(encoding="utf-8-sig")
        )
        enum = (schema["$defs"]["lstatus_decision"]["properties"]["icls_decision"]
                ["properties"]["version"]["enum"])
        self.assertEqual({"ICLS-13", "ICLS-19", "mixed", "unclear"}, set(enum))

    def test_the_step2_copies_cannot_drift_from_the_registry_unnoticed(self):
        """Wave 1 single-sourced HARM and PIPE on the registry. gld-identification still
        holds two private copies of the ICLS vocabulary, and nobody in Wave 1 owns those
        files (build plan §7, item 7 -- deferred to Wave 2). Until they are consolidated,
        this is the tripwire: the Step 2 boundary must be exactly the registry's two
        layers combined. Edit the registry without editing gld-identification and this
        test fails, which is the point -- silent divergence is the failure mode, and a
        human then chooses which side to move.

        Read-only. It asserts a RELATIONSHIP, so unlike a hardcoded literal it fires on a
        change to either side.
        """
        icls = REGISTRY["vocabularies"]["icls_v"]
        expected = set(icls["shippable"]) | set(icls["decision_only"])

        schema = json.loads(
            (ROOT / "gld-identification/references/identification_decisions.schema.json")
            .read_text(encoding="utf-8-sig")
        )
        enum = (schema["$defs"]["lstatus_decision"]["properties"]["icls_decision"]
                ["properties"]["version"]["enum"])
        self.assertEqual(
            expected, set(enum),
            "the Step 2 sidecar schema's ICLS enum no longer matches "
            "gld-schema/vocabularies.json (shippable + decision_only)",
        )

        checker = (ROOT / "gld-identification/subskills/lstatus/scripts"
                   / "lstatus_decision_check.py").read_text(encoding="utf-8-sig")
        literal = re.search(r"VALID_ICLS\s*=\s*\{([^}]*)\}", checker)
        self.assertIsNotNone(literal, "VALID_ICLS is no longer a set literal; re-anchor this test")
        values = {item.strip().strip("\"'") for item in literal.group(1).split(",") if item.strip()}
        self.assertEqual(
            expected, values,
            "lstatus_decision_check.VALID_ICLS no longer matches "
            "gld-schema/vocabularies.json (shippable + decision_only)",
        )


class IclsMembershipTests(unittest.TestCase):
    """icls_v: the column the seed constrains not at all."""

    def test_the_two_shippable_values_pass(self):
        for value in ("ICLS-13", "ICLS-19"):
            with self.subTest(icls_v=value):
                self.assertEqual([], run(pd.DataFrame({"icls_v": [value]})))

    def test_both_shippable_values_may_not_be_mixed_in_one_column(self):
        """Not a membership failure -- both are shippable -- so the gate must not
        invent one here. `invariant` is a different rule, enforced elsewhere."""
        self.assertEqual([], run(pd.DataFrame({"icls_v": ["ICLS-13", "ICLS-19"]})))

    def test_off_list_spellings_are_rejected(self):
        for value in ("13", "ICLS 19", "icls-19", "ICLS-2013", "ICLS-20", "ICLS13", "19"):
            with self.subTest(icls_v=value):
                violations = run(pd.DataFrame({"icls_v": [value]}))
                message = violation_for(violations, "icls_v")
                self.assertIsNotNone(message, f"{value!r} must not pass the gate")
                self.assertIn(repr(value), message)
                self.assertIn("ICLS-13, ICLS-19", message)

    def test_a_numeric_icls_v_column_is_rejected_not_coerced(self):
        violations = run(pd.DataFrame({"icls_v": [13, 13]}))
        self.assertIsNotNone(violation_for(violations, "icls_v"))

    def test_mixed_is_rejected(self):
        """THE headline case: a decision-only value must never ship."""
        violations = run(pd.DataFrame({"icls_v": ["mixed"]}))
        message = violation_for(violations, "icls_v")
        self.assertIsNotNone(message)
        self.assertIn("UNRESOLVED Step 2 question", message)

    def test_unclear_is_rejected(self):
        violations = run(pd.DataFrame({"icls_v": ["unclear"]}))
        message = violation_for(violations, "icls_v")
        self.assertIsNotNone(message)
        self.assertIn("UNRESOLVED Step 2 question", message)

    def test_one_bad_row_among_good_ones_is_caught(self):
        violations = run(pd.DataFrame({"icls_v": ["ICLS-19"] * 50 + ["mixed"]}))
        self.assertIsNotNone(violation_for(violations, "icls_v"))

    def test_surrounding_whitespace_is_stripped_not_rejected(self):
        self.assertEqual([], run(pd.DataFrame({"icls_v": ["  ICLS-19 "]})))

    def test_many_offenders_are_summarised_not_dumped(self):
        violations = run(pd.DataFrame({"icls_v": [f"ICLS-{n}" for n in range(20)]}))
        message = violation_for(violations, "icls_v")
        self.assertIn("distinct values", message)


class AbsenceIsNotAViolationTests(unittest.TestCase):
    """The false-block set for the membership check itself."""

    def test_an_absent_column_is_not_a_violation(self):
        self.assertEqual([], run(pd.DataFrame({"age": [15, 40]})))

    def test_an_all_missing_column_is_not_a_violation(self):
        self.assertEqual([], run(pd.DataFrame({"icls_v": [pd.NA, pd.NA]})))
        self.assertEqual([], run(pd.DataFrame({"icls_v": [float("nan")]})))

    def test_empty_and_blank_strings_are_absence_not_violations(self):
        self.assertEqual([], run(pd.DataFrame({"icls_v": ["", "   ", pd.NA]})))

    def test_a_blank_row_beside_a_good_row_is_not_a_violation(self):
        self.assertEqual([], run(pd.DataFrame({"icls_v": ["ICLS-19", "", pd.NA]})))


class ClassificationVersionMembershipTests(unittest.TestCase):
    """The free riders. A frame carrying only the version column resolves no
    crosswalk (the industry/occupation checks are not_applicable), so what is
    proven here is the membership check alone."""

    def test_bad_isic_version_is_rejected(self):
        self.assertIsNotNone(violation_for(run(pd.DataFrame({"isic_version": ["isic_5"]})), "isic_version"))

    def test_bad_isco_version_is_rejected(self):
        self.assertIsNotNone(violation_for(run(pd.DataFrame({"isco_version": ["isco_1999"]})), "isco_version"))

    def test_bad_isced_version_is_rejected(self):
        self.assertIsNotNone(violation_for(run(pd.DataFrame({"isced_version": ["isced_2020"]})), "isced_version"))

    def test_every_shippable_classification_token_passes(self):
        for name in ("isic_version", "isco_version", "isced_version"):
            for value in REGISTRY["vocabularies"][name]["shippable"]:
                with self.subTest(variable=name, value=value):
                    self.assertEqual([], run(pd.DataFrame({name: [value]})))

    def test_isic_3_1_passes_and_is_not_truncated_to_isic_3(self):
        self.assertEqual([], run(pd.DataFrame({"isic_version": ["isic_3.1"]})))
        # the truncation an unsorted token matcher would produce is a DIFFERENT
        # value, and both are shippable, so the proof is that the exact token survives
        violations = run(pd.DataFrame({"isic_version": ["isic_3.11"]}))
        self.assertIsNotNone(violation_for(violations, "isic_version"))

    def test_membership_and_crosswalk_selection_coexist(self):
        """A good version token still selects its crosswalk and still catches an
        inconsistent category -- the new branch did not displace the old checks."""
        frame = pd.DataFrame({"isic_version": ["isic_4"], "industrycat_isic": ["1010"],
                              "industrycat10": [3], "industrycat4": [2]})
        self.assertEqual([], run(frame))
        frame.loc[0, "industrycat10"] = 2
        self.assertIn("industrycat10 is inconsistent with industrycat_isic", run(frame))


class VariablesWithNoVocabularyTests(unittest.TestCase):
    """A variable the registry does not name and the seed gives no allowed_values
    must be completely unaffected."""

    def test_free_string_variables_accept_anything(self):
        frame = pd.DataFrame({
            "survey": ["Whatever The Country Called It"],
            "harmonization": ["arbitrary text"],
            "countrycode": ["TST"],
            "vermast": ["v01"],
        })
        self.assertEqual([], run(frame))

    def test_the_length_rule_still_fires_on_its_own(self):
        schema = {"variables": {"vermast": {"type": "string", "allowed_string_lengths": [3]}}}
        violations = gate.validate(pd.DataFrame({"vermast": ["v001"]}), schema)
        self.assertIn("vermast: nonmissing strings have disallowed lengths", violations)
        self.assertIsNone(violation_for(violations, "vermast"))

    def test_numeric_variables_are_untouched(self):
        self.assertEqual([], run(pd.DataFrame({"age": [0, 15, 99], "year": [2025, 2025, 2025]})))


class PrecedenceAndOverlayTests(unittest.TestCase):
    def test_the_registry_beats_a_disagreeing_seed(self):
        schema = {"variables": {"isic_version": {"type": "string", "allowed_values": ["only_this"]}}}
        # registry wins: a real token passes even though the seed forbids it ...
        self.assertEqual([], gate.validate(pd.DataFrame({"isic_version": ["isic_4"]}), schema))
        # ... and the seed's own invention is rejected.
        violations = gate.validate(pd.DataFrame({"isic_version": ["only_this"]}), schema)
        self.assertIsNotNone(violation_for(violations, "isic_version"))

    def test_a_seed_only_string_vocabulary_is_now_enforced(self):
        """The generic half of the change: string allowed_values that no registry
        entry covers are enforced too, where before they were read for numerics only."""
        schema = {"variables": {"unitwage": {"type": "string", "allowed_values": ["hour", "day"]}}}
        self.assertEqual([], gate.validate(pd.DataFrame({"unitwage": ["hour"]}), schema))
        violations = gate.validate(pd.DataFrame({"unitwage": ["fortnight"]}), schema)
        self.assertIsNotNone(violation_for(violations, "unitwage"))

    def test_a_registry_variable_missing_from_the_schema_is_still_enforced(self):
        """A dropped seed entry must not quietly unenforce a controlled vocabulary."""
        violations = gate.validate(pd.DataFrame({"icls_v": ["mixed"]}), {"variables": {}})
        self.assertIsNotNone(violation_for(violations, "icls_v"))

    def test_registry_and_seed_disagreeing_about_storage_is_a_hard_error(self):
        schema = {"variables": {"icls_v": {"type": "numeric"}}}
        with self.assertRaisesRegex(gate.VocabularyError, "disagree about the storage"):
            gate.validate(pd.DataFrame({"icls_v": ["ICLS-13"]}), schema)


class FailClosedTests(unittest.TestCase):
    """Losing the registry must stop the gate, not silently unenforce everything."""

    def test_an_absent_registry_is_a_hard_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope.json"
            with self.assertRaisesRegex(gate.VocabularyError, "absent or unreadable"):
                gate.validate(pd.DataFrame({"icls_v": ["ICLS-13"]}), SEED, vocabulary_file=missing)

    def test_an_empty_registry_is_a_hard_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vocabularies.json"
            path.write_text(json.dumps({"vocabularies": {}}), encoding="utf-8")
            with self.assertRaisesRegex(gate.VocabularyError, "declares no vocabularies"):
                gate.validate(pd.DataFrame({"icls_v": ["ICLS-13"]}), SEED, vocabulary_file=path)

    def test_a_value_in_both_layers_is_a_hard_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vocabularies.json"
            path.write_text(json.dumps({"vocabularies": {
                "icls_v": {"shippable": ["ICLS-13", "mixed"], "decision_only": ["mixed"]}}}), encoding="utf-8")
            with self.assertRaisesRegex(gate.VocabularyError, "BOTH 'shippable' and"):
                gate.validate(pd.DataFrame({"icls_v": ["ICLS-13"]}), SEED, vocabulary_file=path)

    def test_an_empty_shippable_layer_is_a_hard_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vocabularies.json"
            path.write_text(json.dumps({"vocabularies": {
                "icls_v": {"shippable": [], "decision_only": ["mixed"]}}}), encoding="utf-8")
            with self.assertRaisesRegex(gate.VocabularyError, "empty 'shippable' layer"):
                gate.validate(pd.DataFrame({"icls_v": ["ICLS-13"]}), SEED, vocabulary_file=path)

    def test_a_malformed_registry_is_a_hard_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vocabularies.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaisesRegex(gate.VocabularyError, "could not be parsed"):
                gate.validate(pd.DataFrame({"icls_v": ["ICLS-13"]}), SEED, vocabulary_file=path)

    def test_an_edited_registry_is_re_read_not_served_from_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vocabularies.json"
            path.write_text(json.dumps({"vocabularies": {
                "icls_v": {"shippable": ["ICLS-13"], "decision_only": []}}}), encoding="utf-8")
            self.assertEqual([], gate.validate(pd.DataFrame({"icls_v": ["ICLS-13"]}), SEED, vocabulary_file=path))
            path.write_text(json.dumps({"vocabularies": {
                "icls_v": {"shippable": ["ICLS-19"], "decision_only": []}}}), encoding="utf-8")
            violations = gate.validate(pd.DataFrame({"icls_v": ["ICLS-13"]}), SEED, vocabulary_file=path)
            self.assertIsNotNone(violation_for(violations, "icls_v"))


class GateExitCodeTests(unittest.TestCase):
    """The disposition, proven at the process boundary that stages.py:505 reads.

    stages.py runs this script through ``_stage_command(..., "semantic",
    "semantic_gate_rejected")``, so a nonzero exit IS the semantic hard fail.
    Asserting on ``validate()`` alone would prove a message, not a block.
    """

    def gate_run(self, tmp: Path, **columns) -> tuple[int, dict, str]:
        data = tmp / "harmonized.csv"
        pd.DataFrame(columns).to_csv(data, index=False)
        out = tmp / "gate.json"
        proc = subprocess.run(
            [sys.executable, str(GATE_SCRIPT), str(data),
             "--schema", str(SEED_PATH), "--out", str(out)],
            capture_output=True, text=True,
        )
        payload = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {}
        return proc.returncode, payload, proc.stderr

    def test_a_shippable_dataset_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload, _ = self.gate_run(Path(tmp), icls_v=["ICLS-19"], isic_version=["isic_3.1"],
                                             isco_version=["isco_2008"], isced_version=["isced_2011"])
            self.assertEqual(0, code)
            self.assertEqual("passed", payload["status"])
            self.assertEqual([], payload["violations"])

    def test_a_mixed_icls_v_dataset_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload, stderr = self.gate_run(Path(tmp), icls_v=["mixed"], isic_version=["isic_4"])
            self.assertNotEqual(0, code)
            self.assertEqual("failed", payload["status"])
            self.assertTrue(any("icls_v" in item for item in payload["violations"]))
            self.assertIn("STEP 3 SEMANTIC GATE FAILED", stderr)

    def test_an_unclear_icls_v_dataset_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload, _ = self.gate_run(Path(tmp), icls_v=["unclear"], isic_version=["isic_4"])
            self.assertNotEqual(0, code)
            self.assertTrue(any("icls_v" in item for item in payload["violations"]))

    def test_an_off_list_icls_v_dataset_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, _ = self.gate_run(Path(tmp), icls_v=["ICLS-2013"], isic_version=["isic_4"])
            self.assertNotEqual(0, code)

    def test_an_off_list_isced_version_dataset_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload, _ = self.gate_run(Path(tmp), icls_v=["ICLS-19"], isced_version=["isced_2020"])
            self.assertNotEqual(0, code)
            self.assertTrue(any("isced_version" in item for item in payload["violations"]))

    def test_an_off_list_isco_version_dataset_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload, _ = self.gate_run(Path(tmp), icls_v=["ICLS-19"], isco_version=["isco_1999"])
            self.assertNotEqual(0, code)
            self.assertTrue(any("isco_version" in item for item in payload["violations"]))

    def test_a_dataset_carrying_no_vocabulary_column_still_exits_zero(self):
        """The broadest false-block test: the change must not make an ordinary
        dataset that simply omits these columns start failing."""
        with tempfile.TemporaryDirectory() as tmp:
            code, payload, _ = self.gate_run(Path(tmp), age=[15, 40], male=[1, 0])
            self.assertEqual(0, code)
            self.assertEqual("passed", payload["status"])


if __name__ == "__main__":
    unittest.main()
