"""Tests for the ISIC and ISCO code-format sweep and its code lists.

The owner asked for this on 2026-09-30: "the github gld ai agent should
have the isic and isco tool along with the isic and isco txts there so it
can be used" and "Yes the flaw about first2 needs fixes." The flaw: the
old format first2 took the first two characters with no padding, so 111
(really 0111, division 01) became 1100 (division 11). 1100 is also a
valid code, so the match rate showed 100% and hid the error.

Each rule is tested in both directions: the sweep catches the wrong
format, and it keeps a correct code. No network and no model. Every code
list in a temporary workspace is invented, except the two lists in
resources/, which are the GLD lists.
"""
from __future__ import annotations

import hashlib
import json
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import classifications
from packs import gld_pack
from registry import ToolRegistry

RESOURCES = Path(__file__).resolve().parents[1] / "resources"
REPO = Path(__file__).resolve().parents[3]

# The SHA-256 of each list on the branch feat/variable-domain-tools
# (Codes/harmonization/variable_checks/resources/), the same bytes as the
# GLD lists at worldbank/gld main 43433bb.
LIST_SHA256 = {
    "isic_codes.txt": "53b20d0b36f4a142a44c76b1e09b8d6501c85ab937440242e84edd1d64193ebb",
    "isco_codes.txt": "d80ab84f59b7c2f06a925ec2515fb7fefb234eff6d5bb652f22cd179ec37bc8c",
}
SOURCE_REF = "origin/feat/variable-domain-tools"
SOURCE_DIR = "Codes/harmonization/variable_checks/resources"
OLD_FORMATS = {"first2", "first2p", "pad4", "pad3t0"}


def formats(width: int) -> dict:
    return dict(classifications.formats_for_width(width))


def row(result: dict, version: str, configuration: str) -> dict:
    return next(
        item
        for item in result["candidate_sweep"]
        if item["version"] == version and item["configuration"] == configuration
    )


class _Workspace(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary_directory.name)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def helper(self, codes: list[str], version: str = "isic_4",
               name: str = "isic_codes.txt") -> str:
        lines = ["Code,Label,Version"]
        lines += [f"{code},An invented label,{version}" for code in codes]
        (self.workspace / name).write_text("\n".join(lines) + "\n",
                                           encoding="utf-8")
        return name

    def sweep(self, **kwargs) -> dict:
        kwargs.setdefault("classification", "isic")
        return classifications.analyze_gld_classification(
            workspace=self.workspace, **kwargs)


class FormatTests(_Workspace):

    def test_width_4_pads_111_to_0111_and_the_two_digit_rule_gives_0100(self):
        width_4 = formats(4)
        self.assertEqual(width_4["padded"]("111"), "0111")
        self.assertEqual(width_4["two_digit"]("111"), "0100")
        self.assertEqual(width_4["two_digit"]("1234"), "1200")

    def test_width_4_sweep_maps_111_to_division_01_and_never_to_1100(self):
        # Division 01 is in the list: 111 and 1234 both match.
        self.helper(["0100", "1200"])
        result = self.sweep(counts={"111": 5, "1234": 3}, width=4)
        self.assertEqual(row(result, "isic_4", "two_digit")["match_rate"], 100.0)
        # Only 1100 is in the list. The old first2 turned 111 into 1100 and
        # showed a full match. The padded rule gives 0100, which misses.
        self.helper(["1100"])
        result = self.sweep(counts={"111": 5}, width=4)
        self.assertEqual(row(result, "isic_4", "two_digit")["match_rate"], 0.0)
        self.assertEqual(row(result, "isic_4", "two_digit")["unmatched_cases"], 5)
        for item in result["candidate_sweep"]:
            self.assertEqual(item["matched_codes"], 0, item["configuration"])

    def test_width_2_gives_0100_to_9800_for_codes_1_to_98(self):
        width_2 = formats(2)
        for number in range(1, 99):
            self.assertEqual(width_2["two_digit"](str(number)), f"{number:02d}00")
        self.helper([f"{number:02d}00" for number in range(1, 99)])
        result = self.sweep(codes=[str(number) for number in range(1, 99)],
                            width=2)
        self.assertEqual(result["width"], 2)
        self.assertEqual(result["width_source"], "documented")
        self.assertEqual(row(result, "isic_4", "two_digit")["match_rate"], 100.0)
        self.assertEqual(row(result, "isic_4", "raw")["match_rate"], 0.0)

    def test_width_3_gives_group_plus_0_0110_and_two_digit_0100_for_11(self):
        width_3 = formats(3)
        self.assertEqual(width_3["padded"]("11"), "011")
        self.assertEqual(width_3["group_plus_0"]("11"), "0110")
        self.assertEqual(width_3["two_digit"]("11"), "0100")
        self.assertEqual(width_3["group_plus_0"]("214"), "2140")

    def test_the_formats_of_each_width(self):
        expected = {
            2: ["raw", "padded", "two_digit"],
            3: ["raw", "padded", "two_digit", "group_plus_0"],
            4: ["raw", "padded", "two_digit"],
            5: ["raw", "padded", "two_digit", "first4"],
            6: ["raw", "padded", "two_digit", "first4"],
        }
        for width, names in expected.items():
            with self.subTest(width=width):
                self.assertEqual(
                    [name for name, _ in classifications.formats_for_width(width)],
                    names)
        self.assertEqual(formats(6)["first4"]("11101"), "0111")
        self.assertEqual(formats(5)["first4"]("01110"), "0111")

    def test_no_unpadded_first2_remains(self):
        """This fails if a format takes the first two digits with no pad.

        For every code shorter than the width that starts with a nonzero
        digit, the unpadded rule gives code[:2] + "00". No padded format
        can give that value, because padding puts a 0 in front."""
        for width in range(2, 7):
            with self.subTest(width=width):
                tested = classifications.formats_for_width(width)
                self.assertFalse({name for name, _ in tested} & OLD_FORMATS)
                self.assertFalse(hasattr(classifications, "CANDIDATES"))
                for number in range(1, 10 ** min(width - 1, 4)):
                    code = str(number)
                    unpadded = code[:2] + "00"
                    for name, transform in tested:
                        if name == "raw":
                            continue
                        self.assertNotEqual(transform(code), unpadded,
                                            (width, name, code))

    def test_correct_four_digit_codes_match_as_before(self):
        self.helper(["0111", "1234", "0100"])
        for width in (None, 4):
            with self.subTest(width=width):
                result = self.sweep(codes=["0111", "1234", "0100"], width=width)
                self.assertEqual(result["width"], 4)
                self.assertEqual(row(result, "isic_4", "raw")["match_rate"], 100.0)
                self.assertEqual(row(result, "isic_4", "padded")["match_rate"], 100.0)
                self.assertEqual(result["best_match_rate"], 100.0)
                self.assertIsNone(result["pad_direction_warning"])
                self.assertTrue(result["decision_required"])

    def test_one_percent_unmatched_still_asks_for_review(self):
        self.helper(["0100"])
        above = self.sweep(counts={"0100": 98, "0999": 2}, width=4)
        self.assertTrue(row(above, "isic_4", "padded")["human_review"])
        below = self.sweep(counts={"0100": 999, "0999": 1}, width=4)
        self.assertFalse(row(below, "isic_4", "padded")["human_review"])

    def test_a_width_outside_2_to_6_is_refused(self):
        self.helper(["0100"])
        for width in (1, 7, True, "4", 4.5):
            with self.subTest(width=width):
                with self.assertRaises(ValueError):
                    self.sweep(codes=["100"], width=width)
        # JSON Schema counts 4.0 as an integer, so the tool takes it as 4.
        result = self.sweep(codes=["100"], width=4.0)
        self.assertEqual(result["width"], 4)
        self.assertEqual(row(result, "isic_4", "padded")["match_rate"], 100.0)


class PadDirectionTests(_Workspace):

    def test_mixed_lengths_with_no_width_give_the_warning(self):
        self.helper(["0111", "0112", "1234"])
        result = self.sweep(counts={"111": 7, "112": 2, "1234": 5, "0111": 4})
        self.assertEqual(result["width"], 4)
        self.assertEqual(result["width_source"], "inferred")
        warning = result["pad_direction_warning"]
        self.assertEqual(warning["distinct_codes"], 2)
        self.assertEqual(warning["cases"], 9)
        self.assertEqual(warning["examples"], ["111", "112"])
        self.assertEqual(
            warning["message"],
            "the pad direction decides the division for 2 codes (9 cases): "
            "use the documented width")

    def test_a_documented_width_gives_no_warning(self):
        self.helper(["0111", "0112", "1234"])
        result = self.sweep(counts={"111": 7, "112": 2, "1234": 5, "0111": 4},
                            width=4)
        self.assertEqual(result["width_source"], "documented")
        self.assertIsNone(result["pad_direction_warning"])

    def test_one_length_gives_no_warning(self):
        self.helper(["0111"])
        result = self.sweep(counts={"0111": 3, "1234": 5})
        self.assertEqual(result["width_source"], "inferred")
        self.assertIsNone(result["pad_direction_warning"])

    def test_the_examples_are_at_most_20_codes(self):
        self.helper(["0100"])
        counts = {str(number): number for number in range(100, 125)}
        counts["1000"] = 1
        warning = self.sweep(counts=counts)["pad_direction_warning"]
        self.assertEqual(warning["distinct_codes"], 25)
        self.assertEqual(warning["cases"], sum(range(100, 125)))
        self.assertEqual(len(warning["examples"]), 20)
        self.assertTrue(all(isinstance(code, str) for code in warning["examples"]))
        self.assertEqual(warning["examples"][0], "124")


class PublicPadTests(unittest.TestCase):
    """The public pad helpers that the harmonization operation pad_two_digit
    uses (added 2026-10-01, build B2). Owner, 2026-09-30: "codes go from 1
    to 98 or 100 to 9800 or 0101 to 9811 whatever... because we can recode
    that to 0100 to 9800". The codes are invented."""

    def test_left_pad_and_the_two_digit_rule(self):
        self.assertEqual("0111", classifications.left_pad("111", 4))
        self.assertEqual("1110", classifications.left_pad("1110", 4))
        self.assertEqual("12345", classifications.left_pad("12345", 4))
        for code, width, expected in (("1", 2, "0100"), ("98", 2, "9800"),
                                      ("100", 4, "0100"), ("9800", 4, "9800"),
                                      ("0101", 4, "0100"), ("9811", 4, "9800"),
                                      ("111", 4, "0100"), ("111", 3, "1100")):
            with self.subTest(code=code, width=width):
                self.assertEqual(expected, classifications.two_digit_code(code, width))

    def test_the_sweep_keeps_its_output_with_the_public_helpers(self):
        formats = dict(classifications.formats_for_width(4))
        self.assertEqual("0111", formats["padded"]("111"))
        self.assertEqual("0100", formats["two_digit"]("111"))

    def test_the_pad_direction_shift_holds_only_shifted_codes(self):
        counts = {"111": 3, "1110": 2, "45": 1, "0111": 4}
        self.assertEqual({"111": 3, "45": 1},
                         classifications.pad_direction_shift(counts, 4))
        # The other direction: codes of the full width never shift.
        self.assertEqual({}, classifications.pad_direction_shift({"1110": 2, "0111": 4}, 4))


class CodeListsTests(unittest.TestCase):
    """The public reader of the bundled lists (added 2026-10-01, build B2).

    The harmonization run reads the lists with code_lists() for the check
    that every output code is in the list of the declared version, and for
    the full-match rule of the versions (B2 plan, C20). The counts are the
    counts of resources/README.md."""

    def test_the_version_counts_equal_the_readme(self):
        isic = classifications.code_lists("isic")
        isco = classifications.code_lists("ISCO")
        self.assertEqual({"isic_2": 216, "isic_3": 412, "isic_3.1": 421, "isic_4": 591},
                         {version: len(codes) for version, codes in isic.items()})
        self.assertEqual({"isco_1968": 348, "isco_1988": 517, "isco_2008": 590},
                         {version: len(codes) for version, codes in isco.items()})
        readme = (RESOURCES / "README.md").read_text(encoding="utf-8")
        for version, codes in [*isic.items(), *isco.items()]:
            with self.subTest(version=version):
                self.assertIn(f"| `{version}` | {len(codes)} |", readme)
        self.assertIsInstance(isic["isic_4"], frozenset)
        self.assertIn("0100", isic["isic_4"])
        self.assertIn("C", isic["isic_4"])
        self.assertNotIn("9999", isic["isic_4"])

    def test_another_classification_is_refused(self):
        with self.assertRaisesRegex(ValueError, "isic' or 'isco"):
            classifications.code_lists("nace")


class ListTests(_Workspace):

    def test_the_lists_load_with_no_network(self):
        def refuse(*args, **kwargs):
            raise AssertionError("the classification tool opened a socket")

        with mock.patch.object(socket, "socket", refuse), \
                mock.patch.object(socket, "create_connection", refuse), \
                mock.patch.object(socket, "getaddrinfo", refuse):
            isic = self.sweep(classification="isic", codes=["111"], width=4)
            isco = self.sweep(classification="isco", codes=["2512"], width=4)
        self.assertEqual(isic["helper_source"], "bundled")
        self.assertEqual(isic["helper_path"], "Codes/tools/resources/isic_codes.txt")
        self.assertEqual({item["version"] for item in isic["candidate_sweep"]},
                         {"isic_2", "isic_3", "isic_3.1", "isic_4"})
        self.assertEqual(row(isic, "isic_4", "padded")["match_rate"], 100.0)
        self.assertEqual(isco["helper_source"], "bundled")
        self.assertEqual({item["version"] for item in isco["candidate_sweep"]},
                         {"isco_1968", "isco_1988", "isco_2008"})
        self.assertEqual(row(isco, "isco_2008", "raw")["match_rate"], 100.0)

    def test_a_list_in_the_workspace_wins_over_the_bundled_list(self):
        self.helper(["9999"], name="isic_codes.txt")
        result = self.sweep(codes=["9999"], width=4)
        self.assertEqual(result["helper_source"], "workspace")
        self.assertEqual(result["helper_path"], "isic_codes.txt")
        self.assertEqual(result["best_match_rate"], 100.0)

    def test_the_lists_are_byte_identical_to_the_gld_lists(self):
        for name, digest in LIST_SHA256.items():
            with self.subTest(name=name):
                data = (RESOURCES / name).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), digest)

    def test_the_lists_are_byte_identical_to_the_source_branch(self):
        """Compared with the git copies when the source branch is here."""
        for name in LIST_SHA256:
            with self.subTest(name=name):
                try:
                    source = subprocess.run(
                        ["git", "-C", str(REPO), "show",
                         f"{SOURCE_REF}:{SOURCE_DIR}/{name}"],
                        capture_output=True, check=True, timeout=30).stdout
                except (OSError, subprocess.SubprocessError):
                    self.skipTest(f"{SOURCE_REF} is not in this clone")
                self.assertEqual((RESOURCES / name).read_bytes(), source)


class PackTests(_Workspace):

    def test_the_pack_schema_takes_width_and_the_tool_runs(self):
        registry = ToolRegistry()
        gld_pack(registry, self.workspace)
        schema = next(item for item in registry.schemas()
                      if item["name"] == "analyze_gld_classification")
        text = json.dumps(schema)
        self.assertIn('"width"', text)
        self.assertIn("pad_direction_warning", text)
        self.assertNotIn("first2", text)
        result = json.loads(registry.execute(
            "analyze_gld_classification",
            {"classification": "isic", "codes": ["111", "1234"], "width": 4}))
        self.assertTrue(result["ok"])
        self.assertEqual(result["width_source"], "documented")
        self.assertEqual(result["helper_source"], "bundled")
        refused = json.loads(registry.execute(
            "analyze_gld_classification",
            {"classification": "isic", "codes": ["111"], "width": 9}))
        self.assertFalse(refused["ok"])


if __name__ == "__main__":
    unittest.main()
