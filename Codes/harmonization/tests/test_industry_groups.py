"""The maps of industrycat10 and occup from the detailed codes (B2, S7).

Added (2026-10-01, B2 new constructions). The owner approved the
derivation on 2026-09-30: "yes! industrycag10 can be derived
deterministically form _isic... it should also use the letters mapped to
cat10 correctly... Make sure that p and q letters are industrycat10 == 10".
The spec: "A test checks every letter of every version, and P and Q in
particular."

The maps of constructions.py are compared with two independent sources:
the contract table of contract_industrycat10.json (the GLD definition of
industrycat10 for each ISIC version) and the GLD code lists of
Codes/tools/resources. Test values that are not from those files are
invented. No model call and no network call happen.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import constructions  # noqa: E402  (it puts Codes/tools on the path)
import classifications  # noqa: E402
import schema_catalog as catalog  # noqa: E402

LETTERED = ("isic_3", "isic_3.1", "isic_4")
_CELL = re.compile(r"[Ss]ection (?P<section>[A-Z0-9]+); divisions? "
                   r"(?P<ranges>\d+(?:-\d+)?(?:, \d+(?:-\d+)?)*)")


def contract_table() -> dict[str, dict[int, dict[str, set[int]]]]:
    """The contract table: for each version column, each GLD group, the
    divisions of each section."""
    contract = json.loads((catalog.ROOT / "contract schema"
                           / "contract_industrycat10.json").read_text())
    notes = contract["x-gld"]["guidance"]["Construction notes"]
    columns = ("isic_2", "isic_3", "isic_4")
    table: dict[str, dict[int, dict[str, set[int]]]] = {name: {} for name in columns}
    for line in notes.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 4 or not re.match(r"\d+ ", cells[0]):
            continue
        group = int(cells[0].split()[0])
        for name, cell in zip(columns, cells[1:]):
            sections: dict[str, set[int]] = {}
            for found in _CELL.finditer(cell):
                divisions: set[int] = set()
                for part in found["ranges"].split(", "):
                    low, _, high = part.partition("-")
                    divisions |= set(range(int(low), int(high or low) + 1))
                sections[found["section"]] = divisions
            table[name][group] = sections
    return table


def bundled(classification: str) -> dict[str, set[str]]:
    universes, _labels = classifications._read_helper(
        classifications.RESOURCES / f"{classification}_codes.txt")
    return universes


class IsicGroupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = contract_table()
        cls.lists = bundled("isic")

    def test_the_contract_table_was_read(self):
        for name in ("isic_2", "isic_3", "isic_4"):
            self.assertEqual(set(range(1, 11)), set(self.table[name]), name)

    def test_every_letter_of_every_version_gives_its_group(self):
        for version in LETTERED:
            column = "isic_3" if version == "isic_3.1" else version
            for group, sections in self.table[column].items():
                for letter in sections:
                    with self.subTest(version=version, letter=letter):
                        self.assertEqual((group, False),
                                         constructions.isic_broad_group(letter, version))
            # Each letter of the map is a section of its group in the table,
            # and each letter of the bundled list has a group.
            letters = {code for code in self.lists[version] if code.isalpha()}
            self.assertEqual(letters, set(constructions.INDUSTRYCAT10[version]))
            for letter, group in constructions.INDUSTRYCAT10[version].items():
                with self.subTest(version=version, letter=letter):
                    self.assertIn(letter, self.table[column][group])

    def test_p_and_q_give_10_in_every_version_with_letters(self):
        # Owner, 2026-09-30: "Make sure that p and q letters are
        # industrycat10 == 10" and "Then yes it should be 10".
        for version in LETTERED:
            for letter in ("P", "Q"):
                with self.subTest(version=version, letter=letter):
                    self.assertEqual((10, False),
                                     constructions.isic_broad_group(letter, version))
        divisions = {"isic_3": ("9500", "9900"),
                     "isic_3.1": ("9500", "9600", "9700", "9900"),
                     "isic_4": ("8510", "8600", "8700", "8800")}
        for version, codes in divisions.items():
            for code in codes:
                with self.subTest(version=version, code=code):
                    self.assertEqual((10, False),
                                     constructions.isic_broad_group(code, version))

    def test_the_division_ranges_equal_the_contract_table(self):
        for version in LETTERED:
            column = "isic_3" if version == "isic_3.1" else version
            for group, sections in self.table[column].items():
                for letter, divisions in sections.items():
                    low, high = constructions.ISIC_SECTIONS[version][letter]
                    mapped = set(range(low, high + 1))
                    with self.subTest(version=version, letter=letter):
                        if version == "isic_3.1" and letter == "P":
                            # The documented difference: ISIC Rev. 3.1 adds
                            # the divisions 96 and 97 to P. P maps uniquely.
                            self.assertEqual({95}, divisions)
                            self.assertEqual({95, 96, 97}, mapped)
                        else:
                            self.assertEqual(divisions, mapped)

    def test_isic_2_follows_the_division_ranges_of_the_table(self):
        for group, sections in self.table["isic_2"].items():
            for section, divisions in sections.items():
                for division in divisions:
                    code = f"{division:02d}00" if division < 100 else "0000"
                    with self.subTest(section=section, division=division):
                        self.assertEqual((group, False),
                                         constructions.isic_broad_group(code, "isic_2"))

    def test_every_bundled_code_gives_a_group(self):
        for version in catalog.ISIC_VERSIONS:
            for code in sorted(self.lists[version]):
                result = constructions.isic_broad_group(code, version)
                with self.subTest(version=version, code=code):
                    if version == "isic_2" and code == "9000":
                        # The whole major division 9 is ambiguous.
                        self.assertEqual((None, True), result)
                    else:
                        self.assertFalse(result[1])
                        self.assertIn(result[0], range(1, 11))

    def test_a_code_that_the_version_does_not_have_gives_no_group(self):
        cases = (("0400", "isic_4"), ("9600", "isic_3"), ("9700", "isic_3"),
                 ("R", "isic_3"), ("V", "isic_4"), ("0500", "isic_2"),
                 ("9000", "isic_2"), ("9700", "isic_2"), ("A", "isic_2"),
                 ("011", "isic_4"), ("01111", "isic_4"), ("a", "isic_4"),
                 ("AB", "isic_4"))
        for code, version in cases:
            with self.subTest(code=code, version=version):
                self.assertEqual((None, True),
                                 constructions.isic_broad_group(code, version))
        self.assertEqual((None, False), constructions.isic_broad_group("", "isic_4"))
        self.assertEqual((None, False), constructions.isic_broad_group(None, "isic_4"))
        with self.assertRaises(constructions.OperationError):
            constructions.isic_broad_group("0111", "isic_5")

    def test_the_versions_differ_for_one_division(self):
        # Invented checks of the ISIC structure: 4510 is construction in
        # Rev. 3 and 3.1 and the sale of motor vehicles in Rev. 4.
        self.assertEqual((5, False), constructions.isic_broad_group("4510", "isic_3"))
        self.assertEqual((6, False), constructions.isic_broad_group("4510", "isic_4"))
        self.assertEqual((2, False), constructions.isic_broad_group("C", "isic_3"))
        self.assertEqual((3, False), constructions.isic_broad_group("C", "isic_4"))


class IscoGroupTests(unittest.TestCase):
    def test_every_bundled_code_of_isco_88_and_08_gives_a_group(self):
        lists = bundled("isco")
        for version in catalog.ISCO_DERIVED_VERSIONS:
            for code in sorted(lists[version]):
                with self.subTest(version=version, code=code):
                    group, counted = constructions.isco_major_group(code, version)
                    self.assertFalse(counted)
                    self.assertEqual(int(code[0]) or 10, group)

    def test_the_armed_forces_give_10_and_never_99(self):
        for version in catalog.ISCO_DERIVED_VERSIONS:
            self.assertEqual((10, False), constructions.isco_major_group("0110", version))
            self.assertEqual((5, False), constructions.isco_major_group("5112", version))
        for code in ("51", "511", "X100", "51120", ""):
            with self.subTest(code=code):
                self.assertNotEqual(99, constructions.isco_major_group(code, "isco_2008")[0])
        self.assertEqual((None, True), constructions.isco_major_group("X100", "isco_2008"))
        self.assertEqual((None, True), constructions.isco_major_group("511", "isco_2008"))

    def test_isco_68_is_refused(self):
        with self.assertRaisesRegex(constructions.OperationError, "ISCO-88 and ISCO-08"):
            constructions.isco_major_group("0110", "isco_1968")
        self.assertNotIn("isco_1968", catalog.ISCO_DERIVED_VERSIONS)


if __name__ == "__main__":
    unittest.main()
