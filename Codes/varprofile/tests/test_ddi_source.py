#!/usr/bin/env python3
"""The DDI codebook as an exact label source.

Both directions throughout, per the house rule: what a DDI closes, and
what a DDI must never be allowed to do (spill across datasets, smuggle
entities, outrank a do-file).
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import completeness
import label_sources

NS = 'xmlns="ddi:codebook:2_5"'


def ddi_text(namespaced: bool = True, files: str = "", second_file: bool = False) -> str:
    ns = NS if namespaced else ""
    file_block = '<fileDscr ID="F1"><fileTxt><fileName>person.dta</fileName></fileTxt></fileDscr>'
    if second_file:
        file_block += ('<fileDscr ID="F2"><fileTxt><fileName>household.dta'
                       '</fileName></fileTxt></fileDscr>')
    files_attr = f' files="{files}"' if files else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<codeBook {ns}>
  {file_block}
  <var name="sex"{files_attr}>
    <labl>Sex of the person</labl>
    <catgry><catValu>
       1
    </catValu><labl>Male</labl></catgry>
    <catgry><catValu>2</catValu><labl>Female</labl></catgry>
    <catgry missing="Y"><catValu>9</catValu><labl>Not stated</labl></catgry>
    <catgry><labl>a label-only category</labl></catgry>
  </var>
</codeBook>"""


class DDICase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "GEO_2024_LFS_V01_M"
        (self.root / "Data" / "Stata").mkdir(parents=True)
        self.dataset = self.root / "Data" / "Stata" / "person.dta"
        pd.DataFrame({"sex": [1, 2, 9] * 30}).to_stata(self.dataset,
                                                       write_index=False)

    def write_ddi(self, text: str, name: str = "codebook.xml") -> Path:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def check(self) -> dict:
        return completeness.check(self.root, self.dataset)

    def record(self, summary: dict) -> dict:
        return next(v for v in summary["variables"] if v["variable"] == "sex")


class TestDDIApplies(DDICase):
    def test_a_namespaced_codebook_closes_the_gaps(self) -> None:
        self.write_ddi(ddi_text(namespaced=True))
        summary = self.check()
        record = self.record(summary)
        self.assertEqual("Sex of the person",
                         record["proposed_variable_label"])
        self.assertEqual("Male", record["proposed_value_labels"]["1"])
        self.assertEqual("Not stated", record["proposed_value_labels"]["9"],
                         "a missing='Y' category labels a real code")
        self.assertIn("(DDI)", record["variable_label_source"])
        self.assertIn("codebook.xml", summary["ddi_files_read"][0])

    def test_an_unnamespaced_1x_codebook_works_too(self) -> None:
        self.write_ddi(ddi_text(namespaced=False))
        record = self.record(self.check())
        self.assertEqual("Sex of the person",
                         record["proposed_variable_label"])

    def test_a_do_file_statement_beats_the_ddi(self) -> None:
        (self.root / "prep.do").write_text(
            'label variable sex "From the do-file"\n', encoding="utf-8")
        self.write_ddi(ddi_text())
        record = self.record(self.check())
        self.assertEqual("From the do-file",
                         record["proposed_variable_label"])
        # The DDI still fills what the do-file left open.
        self.assertEqual("Male", record["proposed_value_labels"]["1"])

    def test_scoped_vars_stay_with_their_file(self) -> None:
        """A survey-wide DDI must not spill the person file's labels
        onto another dataset; the matching stem still applies."""
        self.write_ddi(ddi_text(files="F1", second_file=True))
        record = self.record(self.check())
        self.assertEqual("Sex of the person",
                         record["proposed_variable_label"])
        other = self.root / "Data" / "Stata" / "household.dta"
        pd.DataFrame({"sex": [1, 2] * 30}).to_stata(other, write_index=False)
        label_sources._DDI_CACHE.clear()
        summary = completeness.check(self.root, other)
        record = next(v for v in summary["variables"]
                      if v["variable"] == "sex")
        self.assertIsNone(record["proposed_variable_label"],
                          "the var is scoped to F1, the person file")


class TestDDIRefuses(DDICase):
    def test_entities_are_refused_and_reported(self) -> None:
        self.write_ddi('<?xml version="1.0"?><!DOCTYPE codeBook '
                       '[<!ENTITY a "b">]><codeBook><var name="sex">'
                       "<labl>&a;</labl></var></codeBook>")
        summary = self.check()
        record = self.record(summary)
        self.assertIsNone(record["proposed_variable_label"])
        self.assertEqual(1, len(summary["ddi_files_skipped"]))
        self.assertIn("entities", summary["ddi_files_skipped"][0]["why"])

    def test_a_lifecycle_instance_is_not_parsed(self) -> None:
        self.write_ddi('<?xml version="1.0"?><DDIInstance>'
                       '<var name="sex"><labl>X</labl></var></DDIInstance>')
        record = self.record(self.check())
        self.assertIsNone(record["proposed_variable_label"])

    def test_a_padded_code_never_becomes_an_integer_key(self) -> None:
        """"01" is not key 1: the Nesstar converter writes string codes
        on purpose, and int() would destroy the leading zero."""
        self.write_ddi("""<?xml version="1.0"?><codeBook>
          <var name="sex"><labl>Sex</labl>
            <catgry><catValu>01</catValu><labl>Male</labl></catgry>
          </var></codeBook>""")
        harvest, reason = label_sources.read_ddi(self.root / "codebook.xml")
        self.assertEqual("", reason)
        var = harvest.variables["sex"]
        self.assertEqual({}, var.values)
        self.assertEqual({"01": "Male"}, var.string_values)

    def test_an_oversize_file_is_skipped_with_the_reason(self) -> None:
        path = self.write_ddi(ddi_text())
        old = label_sources.DDI_MAX_BYTES
        label_sources.DDI_MAX_BYTES = 10
        label_sources._DDI_CACHE.clear()
        try:
            harvest, reason = label_sources.read_ddi(path)
        finally:
            label_sources.DDI_MAX_BYTES = old
            label_sources._DDI_CACHE.clear()
        self.assertIsNone(harvest)
        self.assertIn("cap", reason)


if __name__ == "__main__":
    unittest.main()
