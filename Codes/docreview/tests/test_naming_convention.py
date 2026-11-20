"""The naming convention and the taxonomy name the same prefixes.

Doc_Folder_Naming_Convention.md is the rule that people read. The taxonomy
document_taxonomy.yaml is the rule that code reads. Each prefix of the
prefix table of the convention, and the Q- prefix of the questionnaire rule,
must be a filename_prefix of the taxonomy. The taxonomy also has prefixes
that the convention does not name yet. TAXONOMY_ONLY lists them, so a new
difference in either direction fails here.

The invented texts in the last class are INVENTED, to show that the check
catches a difference.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

import _support  # noqa: F401  (puts the module dir on sys.path)

from contracts import DEFAULT_CONTRACTS_DIR, load_contracts

CONVENTION = DEFAULT_CONTRACTS_DIR / "Doc_Folder_Naming_Convention.md"

# The taxonomy writes the ISCO year as ####. The convention writes it as the
# pattern [0-9]{4}. Both mean the four digits of the version year.
SAME_PREFIX = {"ISCO-[0-9]{4}-": "ISCO-####-"}

# The prefixes that only the taxonomy has. Each one is a label the taxonomy
# added, and the comment of its type says "To be confirmed" or says why.
TAXONOMY_ONLY = frozenset({
    "DataLayout-", "QSup-", "Methodology-", "Sampling-", "Manual-",
    "Codebook-", "Other-",
})

_CELL_CODE = re.compile(r"`([^`]+)`")
_QUESTIONNAIRE_RULE = re.compile(r"\*\*must begin with\*\* `([^`]+)`")


def convention_prefixes(text: str) -> set[str]:
    """The prefixes of the prefix tables and of the questionnaire rule."""
    prefixes: set[str] = set()
    in_table = False
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not line.lstrip().startswith("|"):
            in_table = False
            continue
        if cells and cells[0].lower().startswith("short-code prefix"):
            in_table = True
            continue
        if not in_table or set(cells[0]) <= set("-: "):
            continue
        match = _CELL_CODE.fullmatch(cells[0])
        if match:
            prefixes.add(SAME_PREFIX.get(match.group(1), match.group(1)))
    prefixes.update(_QUESTIONNAIRE_RULE.findall(text))
    return prefixes


def taxonomy_prefixes(contracts) -> set[str]:
    taxonomy = contracts.raw["document_taxonomy"]
    return {
        entry["filename_prefix"]
        for entry in list(taxonomy.get("types", [])) + list(taxonomy.get("escape_hatches", []))
        if entry.get("filename_prefix")
    }


def prefix_problems(text: str, contracts) -> list[str]:
    """Each difference between the convention and the taxonomy. Empty means none."""
    convention = convention_prefixes(text)
    taxonomy = taxonomy_prefixes(contracts)
    problems = [f"the convention names {prefix}, and the taxonomy does not"
                for prefix in sorted(convention - taxonomy)]
    problems += [f"only the taxonomy names {prefix}, and TAXONOMY_ONLY does not list it"
                 for prefix in sorted(taxonomy - convention - TAXONOMY_ONLY)]
    problems += [f"TAXONOMY_ONLY lists {prefix}, and the convention names it now"
                 for prefix in sorted(TAXONOMY_ONLY & convention)]
    problems += [f"TAXONOMY_ONLY lists {prefix}, and the taxonomy does not have it"
                 for prefix in sorted(TAXONOMY_ONLY - taxonomy)]
    return problems


class TestTheConventionAndTheTaxonomyAgree(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = CONVENTION.read_text(encoding="utf-8")
        cls.contracts = load_contracts()

    def test_the_parser_finds_the_tables(self):
        found = convention_prefixes(self.text)
        for prefix in ("Q-", "AR-", "QR-", "MR-", "License-Agreement-", "ISIC-R#-",
                       "Ind-Class-", "ISCO-####-", "Occ-Class-", "Subnat-Class-"):
            self.assertIn(prefix, found)

    def test_every_prefix_of_the_convention_is_in_the_taxonomy(self):
        self.assertEqual(prefix_problems(self.text, self.contracts), [])

    def test_the_license_agreement_type_follows_the_convention(self):
        prefix, destination = self.contracts.type_prefix_and_destination("license_agreement")
        self.assertEqual(prefix, "License-Agreement-")
        self.assertEqual(destination, "Technical")
        self.assertEqual(self.contracts.auto_file_risk("license_agreement"), "low")

    def test_the_schema_lets_the_model_name_the_new_type(self):
        schema = self.contracts.raw["ai_classifier_schema"]
        self.assertIn("license_agreement", schema["properties"]["type_code"]["enum"])
        alternative = schema["properties"]["alternative_classification"]
        self.assertIn("license_agreement", alternative["properties"]["type_code"]["enum"])

    def test_every_taxonomy_type_is_in_the_schema(self):
        schema = self.contracts.raw["ai_classifier_schema"]
        self.assertEqual(set(self.contracts.type_codes()),
                         set(schema["properties"]["type_code"]["enum"]))


class TestTheCheckCatchesADifference(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = CONVENTION.read_text(encoding="utf-8")
        cls.contracts = load_contracts()

    def test_a_new_prefix_in_the_convention_fails(self):
        row = "| `MR-`             | Monthly report |"
        self.assertIn("| `MR-`", self.text)
        changed = self.text.replace(
            self.text[self.text.index("| `MR-`"):].splitlines()[0],
            row + "\n| `Invented-Prefix-` | An INVENTED prefix |", 1)
        problems = prefix_problems(changed, self.contracts)
        self.assertEqual(problems,
                         ["the convention names Invented-Prefix-, and the taxonomy does not"])

    def test_a_prefix_removed_from_the_convention_fails(self):
        line = self.text[self.text.index("| `License-Agreement-`"):].splitlines()[0]
        changed = self.text.replace(line + "\n", "", 1)
        problems = prefix_problems(changed, self.contracts)
        self.assertEqual(
            problems,
            ["only the taxonomy names License-Agreement-, and TAXONOMY_ONLY does not list it"])


if __name__ == "__main__":
    unittest.main()
