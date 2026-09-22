"""The fidelity log parser: right numbers, named errors, and the
refusal on a missing marker. Every log here is written by hand."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness",
                CODES / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import fidelity  # noqa: E402
import fidelity_fixtures as fx  # noqa: E402

CLEAN_LOG = """\
. do fidelity.do

. display "GLD_FIDELITY age BEGIN"
GLD_FIDELITY age BEGIN

. quietly count

. display "GLD_FIDELITY age rows " r(N)
GLD_FIDELITY age rows 10

. display "GLD_FIDELITY age n " r(N)
GLD_FIDELITY age n 8

. display "GLD_FIDELITY age missing " r(N)
GLD_FIDELITY age missing 2

. display "GLD_FIDELITY age min " %20.0g r(min)
GLD_FIDELITY age min                    8

. display "GLD_FIDELITY wage wmean " %20.0g r(mean)
GLD_FIDELITY wage wmean               618.75

. display "GLD_FIDELITY wage min " %20.0g r(min)
GLD_FIDELITY wage min 1.0000000000000001e+02

. display "GLD_FIDELITY empty min " %20.0g r(min)
GLD_FIDELITY empty min .

end of do-file
"""

ERROR_LOG = """\
. display "GLD_FIDELITY age BEGIN"
GLD_FIDELITY age BEGIN

. gen age = age_raw

. display "GLD_FIDELITY child BEGIN"
GLD_FIDELITY child BEGIN

. gen child = agee < 15
agee not found
r(111);

end of do-file
r(680);
"""


class TestTheLogParser(unittest.TestCase):

    def test_a_hand_written_log_parses_to_the_right_numbers(self):
        parsed = fidelity.parse_fidelity_log(CLEAN_LOG)
        self.assertEqual([], parsed["r_codes"])
        self.assertIsNone(parsed["error_variable"])
        self.assertEqual({"rows": 10.0, "n": 8.0, "missing": 2.0,
                          "min": 8.0}, parsed["numbers"]["age"])
        self.assertEqual(618.75, parsed["numbers"]["wage"]["wmean"])
        self.assertEqual(100.00000000000001,
                         parsed["numbers"]["wage"]["min"])

    def test_a_dot_value_reads_as_none_and_never_as_a_number(self):
        parsed = fidelity.parse_fidelity_log(CLEAN_LOG)
        self.assertIsNone(parsed["numbers"]["empty"]["min"])

    def test_the_command_echo_is_not_read_as_a_marker(self):
        # Every echoed display line starts with ". ", so a clean log
        # holds each marker once, not twice.
        parsed = fidelity.parse_fidelity_log(CLEAN_LOG)
        self.assertEqual(4, len(parsed["numbers"]["age"]))

    def test_an_error_names_the_variable_whose_block_was_running(self):
        parsed = fidelity.parse_fidelity_log(ERROR_LOG)
        self.assertEqual([111, 680], parsed["r_codes"])
        self.assertEqual("child", parsed["error_variable"])
        self.assertIn("agee not found", parsed["error_lines"])

    def test_a_marker_missing_from_the_log_refuses(self):
        cards = fx.three_cards()
        parsed = fidelity.parse_fidelity_log(CLEAN_LOG)
        absent = fidelity.missing_markers(parsed, cards)
        self.assertIn("age miss_dot", absent)
        self.assertIn("child rows", absent)
        self.assertIn("wage wrows", absent)
        # And the comparison itself refuses rather than guesses.
        age = next(c for c in cards if c["variable"] == "age")
        with self.assertRaises(ValueError) as caught:
            fidelity.compare(age["numbers"]["engine"],
                             parsed["numbers"]["age"])
        self.assertIn("no miss_dot marker", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
