from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import xml.etree.ElementTree as ET

import pandas as pd

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import check_equivalence
import parse_ddi
import read_data
import run_review


class MetadataComparisonRegressionTests(unittest.TestCase):
    def test_blank_strings_are_missing_only_in_string_columns(self):
        frame = pd.DataFrame({"text": ["  ", " x "], "number": [1, 2]})
        result = read_data._normalize_string_missing(frame)
        self.assertTrue(pd.isna(result.loc[0, "text"]))
        self.assertEqual(result.loc[1, "text"], "x")
        self.assertEqual(result["number"].tolist(), [1, 2])

    def test_ddi_missing_attribute_is_not_a_substantive_code(self):
        namespace = parse_ddi.DDI_NS.strip("{}")
        xml = f'''<var xmlns="{namespace}">
          <catgry><catValu>1</catValu><labl>Yes</labl></catgry>
          <catgry missing="Y"><catValu>99</catValu><labl>Missing</labl></catgry>
        </var>'''
        variable = ET.fromstring(xml)
        self.assertEqual(parse_ddi._value_labels(variable), {"1": "Yes"})

    def test_household_detection_ignores_broad_labels(self):
        frame = pd.DataFrame({"flag": [1, 2], "hhid": [10, 10]})
        variables = [
            {"name": "flag", "label": "Household indicator"},
            {"name": "hhid", "label": "Identifier"},
        ]
        count, name, method = read_data._count_households(
            frame, variables, {"hh_id_keywords": ["hhid"]})
        self.assertEqual((count, name, method), (1, "hhid", "name_pattern"))

    def test_single_data_and_ddi_use_auditable_fallback(self):
        docs, method = run_review._pair_ddi_groups(
            {"survey-data": ["survey-data.dta"]}, ["provider-codebook.xml"])
        self.assertEqual(method, "singleton_fallback")
        self.assertEqual(list(docs), ["survey-data"])

    def test_equivalence_retries_formatted_labels(self):
        def fake_loader(path, *_args, apply_value_formats=False, **_kwargs):
            if str(path).endswith(".csv"):
                return pd.DataFrame({"x": ["Yes", "No"]}), None, "csv"
            values = ["Yes", "No"] if apply_value_formats else [1, 2]
            return pd.DataFrame({"x": values}), None, "dta"

        with patch.object(check_equivalence, "load_dataframe", side_effect=fake_loader):
            result = check_equivalence.check_equivalence(
                ["unit.csv", "unit.dta"], {"equivalence": {}})
        pair = result["unit"]["pairs"][0]
        self.assertEqual(result["unit"]["status"], "PASS")
        self.assertEqual(pair["representation"], "formatted_labels")

    def test_binary_encoding_fallback_order_is_configured(self):
        meta = type("Meta", (), {})()
        calls = []

        def fake_reader(_path, **kwargs):
            calls.append(kwargs.get("encoding", "default"))
            if "encoding" not in kwargs:
                raise UnicodeDecodeError("utf-8", b"x", 0, 1, "bad")
            return pd.DataFrame({"x": [1]}), meta

        with patch.object(read_data.pyreadstat, "read_dta", side_effect=fake_reader):
            _, returned_meta, encoding = read_data._read_binary(
                "unit.dta", ".dta", False,
                {"binary": {"encoding_fallbacks": ["cp1252", "latin-1"]}})
        self.assertIs(returned_meta, meta)
        self.assertEqual(encoding, "cp1252")
        self.assertEqual(calls, ["default", "cp1252"])


if __name__ == "__main__":
    unittest.main()
