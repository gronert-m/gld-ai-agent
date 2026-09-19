"""The payload pin: the formats read before 2026-09-17 send the same packet.

The doc check learned to read .xml, .pptx, .odt and more through
doc_readers.py. The formats it already read (.pdf, .txt, .csv, .dcf, .xlsx,
.xlsm, .xls and .docx) keep their own raters and converters. This test proves
it. For every fixture in _payload_pin_fixtures.py it rates the file, builds
the content packet, and compares the status and the packet_digest with the
values that the code at commit 6b92710 computed. The digest covers the file
name, the status, the notes and a sha256 of the text sent to the model, so
any change to what the model is shown for these formats fails here.

The expected values were computed once, with the same builder, from a scratch
copy of 6b92710 (git archive 6b92710). Do not update them to make a change
pass. A new value means the model sees something new for a file it already
answered about.

No network, no model call: handover.build_packet only reads files.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import _support  # noqa: F401  (puts the module dir on sys.path)

import _payload_pin_fixtures as pin
import classifier_config
import handover
import readability

# file name -> (rate status at 6b92710, buildable, packet_digest at 6b92710)
EXPECTED: dict[str, tuple[str, bool, str]] = {
    "questionnaire.pdf": (
        "machine_readable", True,
        "1b568cad6b98d35edebf8e45aa5e2533a7c9c20a3cf57b19abf23c488f2c60ff"),
    "two_pages.pdf": (
        "machine_readable", True,
        "d49f66fd6985c249ecdb9730a09cde63b2d8ba10635f46965406f8432e18d720"),
    "scanned_form.pdf": (
        "image_scan", True,
        "646c9978ab79c44167ef7dfa5c5d26bc0d08a9f8b49d50cf2ad14626d3272f99"),
    "notes.txt": (
        "machine_readable", True,
        "2bdf4c83901b7e06607ba3131b111999706b2f3c8071dd2d1ec7f6588ee04034"),
    "long.txt": (
        "machine_readable", True,
        "a7acbfaa7322030d6244001852d642455204d776e9da4d88437ae0e88d861455"),
    "short.txt": (
        "machine_readable", False,
        "49461e05be9ee21fb7f0ba02d8861605d4205a513736cb05c24b28dcc872c242"),
    "codes.csv": (
        "machine_readable", True,
        "5298640dcc6e821e430daf490f18cf4a9f5a4a970ed0e1348d9b2c0a1463af7c"),
    "layout.dcf": (
        "machine_readable", True,
        "35a88fa0e9078fad405cac572c28f95d2db0fade768f3697d3ffa691cf6b709f"),
    "codes.xlsx": (
        "machine_readable", True,
        "ec1354f52bf6876751aecc8068e539d9aee6d6204ea6568f95092f43dc83e2d0"),
    "wide.xlsx": (
        "machine_readable", True,
        "322da0d630645a03450c3d25152cceac2109e0fbd18c8165bc44490df9fcd641"),
    "layout.xlsm": (
        "machine_readable", True,
        "f9cbf942c8c68d1a9942f83e116af1e8fd47799f05ac9abb42d95a1e755e58f5"),
    "layout.xls": (
        "machine_readable", True,
        "1f4532b3b13bf32f088b2f72b58a3bd0052318c2a1560aad6aa2187bee25590b"),
    "manual.docx": (
        "machine_readable", True,
        "2bcdedc014933c90537024b7e2b26772ab0453545779d8e27ce0da910197b0bf"),
    "no_text.docx": (
        "image_scan", False,
        "55551d55a7e221958899c7069e25ce9382587cab33e5ec3d260b280adf2ca996"),
}

OLD_EXTENSIONS = {".pdf", ".txt", ".csv", ".dcf", ".xlsx", ".xlsm", ".xls", ".docx"}


class TestPayloadPin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.paths = pin.build(Path(cls._tmp.name))
        cls.config = classifier_config.default_config()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_fixtures_cover_every_old_extension(self):
        self.assertEqual({path.suffix for path in self.paths}, OLD_EXTENSIONS)
        self.assertEqual({path.name for path in self.paths}, set(EXPECTED))

    def test_the_old_extensions_are_not_read_by_doc_readers(self):
        self.assertFalse(OLD_EXTENSIONS & readability.READER_EXTENSIONS)

    def test_status_and_digest_match_commit_6b92710(self):
        for path in self.paths:
            status_then, buildable_then, digest_then = EXPECTED[path.name]
            with self.subTest(file=path.name):
                status = readability.rate(path)
                self.assertEqual(status, status_then)
                packet = handover.build_packet(
                    path, status, survey_id=pin.SURVEY_ID,
                    folder_context=pin.FOLDER_CONTEXT, config=self.config)
                self.assertEqual(packet["buildable"], buildable_then,
                                 packet.get("unbuildable_reason"))
                self.assertEqual(packet["digest"], digest_then)
                self.assertEqual(packet["digest"], handover.packet_digest(packet))

    def test_explain_gives_the_status_that_rate_gives(self):
        for path in self.paths:
            with self.subTest(file=path.name):
                status, reason = readability.explain(path)
                self.assertEqual(status, EXPECTED[path.name][0])
                self.assertTrue(reason.strip())


if __name__ == "__main__":
    unittest.main()
