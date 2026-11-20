from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(value)
    return value


mapping_mod = module(ROOT / "gld-harmonization/scripts/validate_mapping.py", "validate_mapping")
dataset_mod = module(ROOT / "gld-harmonization/scripts/validate_step3_dataset.py", "validate_step3_dataset")


class SemanticGuardTests(unittest.TestCase):
    def base_mapping(self):
        return {
            "schema_version": "gld-harmonization-mapping-draft-1",
            "survey": {"countrycode": "TST", "year": 2025, "survey": "DEMO"},
            "variables": [], "user_review_items": [],
        }

    def test_template_label_mismatch_is_rejected(self):
        mapping = self.base_mapping()
        mapping["variables"] = [{
            "target": "marital", "block": "4. Demography", "sources": ["raw"],
            "value_map": [{"from": 2, "to": 5, "label": "Living together", "target_label": "Living together"}],
            "universe": "all", "confidence": "high",
        }]
        with self.assertRaisesRegex(ValueError, "current template defines 'Widowed'"):
            mapping_mod.validate_mapping(
                mapping,
                mapping_mod.load_object(ROOT / "gld-harmonization/references/mapping.schema.json"),
                mapping_mod.load_object(ROOT / "gld-schema/gld_schema_seed.yaml"),
                mapping_mod.load_object(ROOT / "gld-harmonization/references/derivation_contract.json"),
                False, {"marital": {"5": "Widowed"}},
            )

    def test_populated_child_must_use_canonical_parent(self):
        mapping = self.base_mapping()
        mapping["variables"] = [
            {"target": "industrycat_isic", "block": "8. Labour", "sources": ["raw_isic"], "universe": "workers", "confidence": "high"},
            {"target": "industrycat10", "block": "8. Labour", "sources": ["raw_group"], "universe": "workers", "confidence": "high"},
        ]
        with self.assertRaisesRegex(ValueError, "must derive from populated canonical parent"):
            mapping_mod.validate_mapping(
                mapping,
                mapping_mod.load_object(ROOT / "gld-harmonization/references/mapping.schema.json"),
                mapping_mod.load_object(ROOT / "gld-schema/gld_schema_seed.yaml"),
                mapping_mod.load_object(ROOT / "gld-harmonization/references/derivation_contract.json"),
                False,
            )

    def test_missing_strings_are_ignored_but_inconsistent_categories_fail(self):
        frame = pd.DataFrame({
            "occup_isco": ["", "1234"], "occup": [pd.NA, 2],
            "industrycat_isic": ["", "0100"], "industrycat10": [pd.NA, 1],
            "t_hours_others": [pd.NA, 2],
        })
        schema = mapping_mod.load_object(ROOT / "gld-schema/gld_schema_seed.yaml")
        violations = dataset_mod.validate(frame, schema)
        self.assertIn("occup is inconsistent with occup_isco", violations)
        self.assertFalse(any("occup_isco" in item and "length" in item for item in violations))


if __name__ == "__main__":
    unittest.main()
