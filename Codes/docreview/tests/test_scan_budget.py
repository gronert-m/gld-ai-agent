"""The work budget of the doc check's reading, and the reader fixes that bound its cost.

readability.rate runs on every file on every run. Before this change, a file
in a new format without early text, a zip bomb or a deep nest cost up to a
minute and up to 3 GB of memory in one rate() call. These tests prove the
bounds in both directions:

  * max_scan_bytes stops every reader, and a cut is never corrupted;
  * a file with text within the budget still rates machine_readable, and a
    good large file of every new type still reads;
  * each reader fix bounds its own worst case, also without a budget;
  * rate() on the hostile files that the verifier measured stays under 5
    seconds and 300 MB, in a child process;
  * the rating, the packet and the chat read the same bytes.

Every file is made up and built in a temporary folder. No network and no
model call.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

import _support  # noqa: F401  (puts the module dir on sys.path)

sys.path.insert(0, str(_support.MODULE_DIR.parent / "readiness"))

import classifier_config  # noqa: E402
import doc_readers  # noqa: E402
import handover  # noqa: E402
import readability  # noqa: E402
from contracts import load_contracts  # noqa: E402
from test_doc_readers import (  # noqa: E402
    STRUCTURED,
    build_odt,
    build_pptx,
    build_raw_docx,
    build_raw_xlsx,
    extract_in_child,
    inline_cell,
    odt_content,
    para,
    pptx_notes,
    pptx_slide,
    record_member_opens,
    run,
)
from test_readable_formats import DDI_CODEBOOK, good_files  # noqa: E402

MB = 1_000_000
SCAN_NOTE = "max_scan_bytes="
ODF = ('<?xml version="1.0" encoding="UTF-8"?>'
       '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
       'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:text>')
ODF_END = "</office:text></office:body></office:document-content>"

needs_resource = unittest.skipIf(sys.platform == "win32",
                                 "resource.getrusage is not on Windows")


def write(folder: Path, name: str, data: bytes | str) -> Path:
    path = folder / name
    path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    return path


def write_repeated(path: Path, head: bytes, unit: bytes, tail: bytes, size: int) -> Path:
    """Write head, then unit repeated to about size bytes, then tail."""
    count = max(1, size // len(unit))
    chunk_count = max(1, (1 << 20) // len(unit))
    chunk = unit * chunk_count
    with path.open("wb") as handle:
        handle.write(head)
        written = 0
        while written + chunk_count <= count:
            handle.write(chunk)
            written += chunk_count
        handle.write(unit * (count - written))
        handle.write(tail)
    return path


class FolderCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def assertCut(self, result: doc_readers.Extraction, status: str):
        self.assertEqual(result.status, status, f"{result.reason} / {result.notes}")
        self.assertTrue(result.truncated, result.notes)
        self.assertTrue(any(SCAN_NOTE in note for note in result.notes), result.notes)


# ---------------------------------------------------------------------------
# the budget itself
# ---------------------------------------------------------------------------


class TestScanBudget(FolderCase):
    def test_a_bad_budget_raises_value_error_and_none_reads_the_whole_file(self):
        path = write(self.dir, "ok.md", "text")
        for value in (-1, 1.5, True, "10"):
            with self.assertRaises(ValueError, msg=repr(value)):
                doc_readers.extract(path, max_scan_bytes=value)
        self.assertEqual(doc_readers.extract(path, max_scan_bytes=None).status,
                         "machine_readable")

    def late_text_files(self) -> dict[str, Path]:
        """One file per plain family whose only text starts after 60 KB."""
        folder = self.dir
        count = 12_000
        return {
            ".xml": write(folder, "late.xml", "<r>" + "<pad/>" * count + "<t>late text</t></r>"),
            ".json": write(folder, "late.json", "[" + "null," * count + '"late text"]'),
            ".yaml": write(folder, "late.yaml", "- ~\n" * (count * 2) + "- late text\n"),
            ".md": write(folder, "late.md", "\n" * (count * 6) + "late text\n"),
            ".sps": write(folder, "late.sps", " \n" * (count * 3) + "late text\n"),
            ".tsv": write(folder, "late.tsv", "\t\n" * (count * 3) + "late\ttext\n"),
            ".html": write(folder, "late.html", "<p></p>" * count + "<p>late text</p>"),
            ".rtf": write(folder, "late.rtf", r"{\rtf1 " + "{}" * (count * 3) + r"late text\par}"),
            ".odt": build_odt(folder / "late.odt",
                              ODF + "<text:p/>" * (count * 2) + "<text:p>late text</text:p>" + ODF_END),
            ".pptx": build_pptx(folder / "late.pptx",
                                {**{n: pptx_slide([]) for n in range(1, 101)},
                                 101: pptx_slide(["late text"])}),
        }

    def test_no_text_within_the_budget_is_partial_and_the_whole_file_reads(self):
        contracts = load_contracts()
        for ext, path in sorted(self.late_text_files().items()):
            with self.subTest(ext=ext):
                budget = 20_000 * (doc_readers.YAML_SCAN_DIVISOR if ext == ".yaml" else 1)
                cut = doc_readers.extract(path, max_scan_bytes=budget)
                self.assertCut(cut, "partial")
                self.assertEqual(cut.units, [])
                self.assertFalse(contracts.is_unreadable_status(cut.status))
                whole = doc_readers.extract(path)
                self.assertEqual(whole.status, "machine_readable", whole.reason)
                self.assertIn("late", " ".join(unit.text for unit in whole.units))

    def test_text_within_the_budget_is_machine_readable_and_truncated(self):
        more = 10_000
        files = {
            ".xml": write(self.dir, "early.xml",
                          "<r><t>early text</t>" + "<v>x</v>" * more + "</r>"),
            ".json": write(self.dir, "early.json",
                           '{"title": "early text", "rest": [' + "12345," * more + "1]}"),
            ".yaml": write(self.dir, "early.yaml", "title: early text\nrest:\n" + "- 1\n" * more),
            ".md": write(self.dir, "early.md", "early text\n" + "more text\n" * more),
            ".tsv": write(self.dir, "early.tsv", "early\ttext\n" + "a\tb\n" * more),
            ".html": write(self.dir, "early.html", "<p>early text</p>" + "<p>x</p>" * more),
            ".rtf": write(self.dir, "early.rtf", r"{\rtf1 early text\par " + r"x\par " * more + "}"),
            ".odt": build_odt(self.dir / "early.odt",
                              odt_content(["early text"] + ["x"] * more)),
            ".pptx": build_pptx(self.dir / "early.pptx",
                                {n: pptx_slide(["early text" if n == 1 else "x"])
                                 for n in range(1, 101)}),
        }
        for ext, path in sorted(files.items()):
            with self.subTest(ext=ext):
                budget = 30_000 * (doc_readers.YAML_SCAN_DIVISOR if ext == ".yaml" else 1)
                result = doc_readers.extract(path, max_scan_bytes=budget)
                self.assertCut(result, "machine_readable")
                self.assertEqual(result.units[0].text.split()[0], "early")
                self.assertLess(len(result.units),
                                len(doc_readers.extract(path).units), ext)

    def test_a_cut_inside_a_value_or_a_tag_is_never_corrupted(self):
        long = "y" * 30_000
        cases = {
            "string.json": '{"title": "LFS", "note": "' + long + '"}',
            "number.json": '{"title": "LFS", "n": 1' + "2" * 30_000 + "}",
            "key.json": '{"title": "LFS", "' + long + '": 1}',
            "word.json": '{"title": "LFS", "flags": [' + "true, " * 5_000 + "false]}",
            "flow.yaml": "title: LFS\nlist: [" + "a, " * 10_000 + "b]\n",
            "quoted.yaml": 'title: LFS\nnote: "' + long + '"\n',
            "tag.xml": "<r><t>LFS</t><v " + " ".join(f'a{n}="1"' for n in range(4_000)) + "/></r>",
            "attribute.xml": '<r><t>LFS</t><v name="' + long + '"/></r>',
            "groups.rtf": r"{\rtf1 LFS\par " + "{" * 500 + long + "}" * 500 + "}",
            "quote.tsv": 'LFS\tsurvey\nnote\t"' + long.replace("y", "y\n") + '"\n',
            "unclosed.html": "<p>LFS</p><p " + long + ">x</p>",
        }
        for name, text in cases.items():
            with self.subTest(file=name):
                path = write(self.dir, name, text)
                budget = 10_000 * (doc_readers.YAML_SCAN_DIVISOR if name.endswith(".yaml") else 1)
                result = doc_readers.extract(path, max_scan_bytes=budget)
                self.assertCut(result, "machine_readable")
                self.assertEqual(result.units[0].text, "LFS")

    def test_a_real_error_within_the_budget_is_still_corrupted(self):
        tail = "1," * 50_000
        cases = {
            "bad.json": ('{"a": [1, 2}' + tail, "the JSON does not parse"),
            "bad.yaml": ("a: [1, 2\nb: {\n" + "- x\n" * 20_000, "the YAML does not parse"),
            "bad.xml": ("<r><a></b>" + "<v>x</v>" * 20_000 + "</r>", "the XML does not parse"),
            "bad.rtf": ("no header " + "x" * 50_000, "not a valid RTF file"),
        }
        for name, (text, phrase) in cases.items():
            with self.subTest(file=name):
                result = doc_readers.extract(write(self.dir, name, text), max_scan_bytes=20_000)
                self.assertEqual(result.status, "corrupted", result.reason)
                self.assertIn(phrase, result.reason)

    def test_a_character_cut_in_two_at_the_budget_is_left_out(self):
        # An odd budget cuts a two-byte UTF-8 character or a UTF-16 code
        # unit, and a budget can end between the two halves of a UTF-16
        # surrogate pair. A decode that failed on the cut character would
        # fall back to a code page and give mojibake.
        head = "Año de la encuesta\n"
        utf8 = write(self.dir, "accents.md", head + "é" * 30_000)
        utf16 = write(self.dir, "utf16.md", (head + "é" * 30_000).encode("utf-16"))
        emoji = write(self.dir, "emoji.md", (head + "\U0001F600" * 30_000).encode("utf-16"))
        pair_cut = len((head).encode("utf-16")) + 4 * 1_000 + 2
        for path, budget, body, note in ((utf8, 20_001, "é", []),
                                         (utf16, 20_001, "é", ["decoded as utf-16"]),
                                         (utf16, 20_002, "é", ["decoded as utf-16"]),
                                         (emoji, pair_cut, "\U0001F600", ["decoded as utf-16"])):
            with self.subTest(file=path.name, budget=budget):
                result = doc_readers.extract(path, max_scan_bytes=budget)
                self.assertCut(result, "machine_readable")
                text = result.units[0].text
                self.assertTrue(text.startswith(head + body), text[:40])
                self.assertEqual(set(text.split("\n", 1)[1]), {body})
                self.assertEqual([n for n in result.notes if "decoded as" in n], note)

    def test_an_xml_text_longer_than_the_budget_still_gives_its_text(self):
        path = write(self.dir, "long_text.xml", "<r><notes>" + "abc " * 50_000 + "</notes></r>")
        result = doc_readers.extract(path, max_scan_bytes=10_000)
        self.assertCut(result, "machine_readable")
        self.assertEqual(result.units[0].location, "/r/notes")
        self.assertTrue(result.units[0].text.startswith("abc abc"))
        # The element that flushes the text adds no unit of its own.
        self.assertEqual(len(result.units), 1)

    def test_a_cut_before_the_root_element_is_partial(self):
        path = write(self.dir, "prolog.xml", "<!--" + "c" * 50_000 + "--><r><t>text</t></r>")
        self.assertCut(doc_readers.extract(path, max_scan_bytes=10_000), "partial")

    def test_zip_parts_count_their_decompressed_bytes(self):
        docx = build_raw_docx(self.dir / "long.docx",
                              body="".join(para(run(f"Paragraph {n} of the manual"))
                                           for n in range(3_000)))
        xlsx = build_raw_xlsx(self.dir / "long.xlsx",
                              [("S", "".join(f'<row r="{n}">{inline_cell(f"A{n}", f"cell {n}")}</row>'
                                             for n in range(1, 3_001)))])
        odt = build_odt(self.dir / "long.odt", odt_content([f"line {n}" for n in range(3_000)]))
        pptx = build_pptx(self.dir / "long.pptx",
                          {n: pptx_slide([f"slide text {n}"]) for n in range(1, 200)},
                          notes={1: (1, pptx_notes("notes of the first slide", 1))})
        # The relationships and the slide list of the deck take 36 KB before
        # the first slide, so the deck gets a larger budget.
        for path, budget in ((docx, 40_000), (xlsx, 40_000), (odt, 40_000), (pptx, 60_000)):
            with self.subTest(file=path.name):
                whole = doc_readers.extract(path)
                cut = doc_readers.extract(path, max_scan_bytes=budget)
                self.assertEqual(whole.status, "machine_readable")
                self.assertCut(cut, "machine_readable")
                self.assertLess(len(cut.units), len(whole.units))
                self.assertEqual(cut.units, whole.units[:len(cut.units)])

    def test_a_yaml_file_gets_one_eighth_of_the_budget(self):
        self.assertEqual(doc_readers.YAML_SCAN_DIVISOR, 8)
        path = write(self.dir, "late.yaml", "- ~\n" * 1_000 + "- late text\n" + "- ~\n" * 5_000)
        self.assertCut(doc_readers.extract(path, max_scan_bytes=3_000 * 8), "partial")
        found = doc_readers.extract(path, max_scan_bytes=5_000 * 8)
        self.assertCut(found, "machine_readable")
        self.assertEqual(found.units[0].text, "late text")


# ---------------------------------------------------------------------------
# the reader fixes, each without a budget
# ---------------------------------------------------------------------------


class TestReaderFixes(FolderCase):
    # -- RTF: the depth beyond _RTF_MAX_DEPTH is a counter, not a stack

    @needs_resource
    def test_deep_rtf_groups_keep_memory_flat(self):
        path = write_repeated(self.dir / "deep.rtf", rb"{\rtf1 ", b"{", b"", 3 * MB)
        report = extract_in_child(path, timeout=60)
        self.assertEqual(report["status"], "corrupted", report)
        self.assertIn("3000001 open groups", report["reason"])
        self.assertLess(report["peak_rss"], 120 * MB, report)

    def test_text_inside_groups_deeper_than_the_limit_is_skipped_and_the_rest_reads(self):
        depth = doc_readers._RTF_MAX_DEPTH + 100
        rtf = r"{\rtf1 Before\par " + "{" * depth + "hidden" + "}" * depth + r" After\par}"
        result = doc_readers.extract(write(self.dir, "nest.rtf", rtf))
        self.assertEqual(result.status, "machine_readable", result.reason)
        self.assertEqual([unit.text for unit in result.units], ["Before", "After"])

    # -- ODT: text:s spaces count toward the cap, and pending units have a cap

    @needs_resource
    def test_an_odt_space_bomb_keeps_memory_flat(self):
        content = (ODF + "<text:p>x" + '<text:s text:c="1000"/>' * 200_000
                   + "</text:p>" + ODF_END)
        path = build_odt(self.dir / "space_bomb.odt", content)
        report = extract_in_child(path, timeout=60)
        self.assertEqual(report["status"], "machine_readable", report)
        self.assertEqual(report["first"], [["paragraph 1", "x"]])
        self.assertLess(report["peak_rss"], 150 * MB, report)

    def test_spaces_before_the_text_use_none_of_the_room(self):
        content = (ODF + "<text:p>" + '<text:s text:c="1000"/>' * 30 + "Hello</text:p>" + ODF_END)
        result = doc_readers.extract(build_odt(self.dir / "lead.odt", content), max_chars=20_000)
        self.assertEqual(result.status, "machine_readable")
        self.assertFalse(result.truncated, result.notes)
        self.assertEqual([unit.text for unit in result.units], ["Hello"])

    def test_text_past_the_room_of_a_paragraph_is_noted_as_cut(self):
        content = (ODF + "<text:p>Hello" + '<text:s text:c="1000"/>' * 30 + "World</text:p>"
                   + ODF_END)
        result = doc_readers.extract(build_odt(self.dir / "gap.odt", content), max_chars=20_000)
        self.assertEqual(result.status, "machine_readable")
        self.assertTrue(result.truncated)
        self.assertTrue(result.units[0].text.startswith("Hello"))

    def test_nested_paragraphs_past_max_units_are_noted_as_cut(self):
        nested = "".join(f"<text:p>nested {n}</text:p>" for n in range(50))
        content = ODF + f"<text:p>outer{nested}</text:p>" + ODF_END
        result = doc_readers.extract(build_odt(self.dir / "nested.odt", content), max_units=5)
        self.assertTrue(result.truncated)
        self.assertEqual(len(result.units), 5)
        self.assertIn(doc_readers._ODT_CUT_NOTE, result.notes)

    # -- PPTX: relationships once, each slide part once, lazy slide reading

    def test_a_repeated_slide_list_entry_reads_the_part_once(self):
        slide = pptx_slide(["Only slide"])
        path = build_pptx(self.dir / "repeat.pptx", {1: slide}, order=[1] * 50_000)
        started = time.monotonic()
        result = doc_readers.extract(path)
        self.assertLess(time.monotonic() - started, 5.0)
        self.assertEqual([(unit.location, unit.text) for unit in result.units],
                         [("slide 1", "Only slide")])
        self.assertTrue(any("49999 entries" in note and "read each part once" in note
                            for note in result.notes), result.notes)

    def test_slide_relationships_are_read_only_for_the_slides_that_are_read(self):
        path = build_pptx(self.dir / "notes.pptx",
                          {n: pptx_slide([f"slide {n}"]) for n in range(1, 11)},
                          notes={n: (n, pptx_notes(f"notes {n}", n)) for n in range(1, 11)})
        with record_member_opens() as opened:
            result = doc_readers.extract(path, max_units=3)
        self.assertEqual(len(result.units), 3)
        # Each part opens twice: once for the entity check and once to parse.
        rels = sorted({name for name in opened if name.startswith("ppt/slides/_rels/")})
        self.assertEqual(rels, ["ppt/slides/_rels/slide1.xml.rels",
                                "ppt/slides/_rels/slide2.xml.rels"])

    def test_the_package_keeps_a_running_total(self):
        path = build_pptx(self.dir / "deck.pptx", {1: pptx_slide(["x"])})
        with zipfile.ZipFile(path) as archive:
            package = doc_readers._Package(archive, 10 * MB)
            package.read("ppt/slides/slide1.xml")
            package.read("ppt/slides/slide1.xml")
            self.assertIsInstance(package.used, int)
            self.assertEqual(package.used, archive.getinfo("ppt/slides/slide1.xml").file_size)

    # -- JSON and YAML: lazy walks

    @needs_resource
    def test_a_json_file_of_empty_lists_keeps_memory_flat(self):
        path = write_repeated(self.dir / "lists.json", b"[", b"[],", b"[]]", 10 * MB)
        report = extract_in_child(path, timeout=60)
        self.assertEqual(report["status"], "empty", report)
        self.assertLess(report["peak_rss"], 150 * MB, report)

    @needs_resource
    def test_a_yaml_file_stops_parsing_at_max_units(self):
        path = write_repeated(self.dir / "zeros.yaml", b"[", b"0,", b"0]", 4_900_000)
        report = extract_in_child(path, timeout=60, max_units=200)
        self.assertEqual(report["status"], "machine_readable", report)
        self.assertEqual(report["units"], 200)
        self.assertLess(report["seconds"], 5, report)

    def test_the_json_walk_gives_the_error_that_json_loads_gives(self):
        # A trailing comma is left out, because Python 3.13 changed the
        # json.loads message for it.
        for text in ('{"a": [1, 2', '{"a" 1}', '"abc', "[1] x", "{'a': 1}",
                     "[1, 2", "[tru]", '{"a": 1 2}', '{"a": "b\nc"}', "[1, 2]]"):
            with self.subTest(text=text):
                try:
                    json.loads(text)
                except json.JSONDecodeError as exc:
                    expected = f"the JSON does not parse: {exc}"
                result = doc_readers.extract(write(self.dir, "bad.json", text))
                self.assertEqual(result.status, "corrupted")
                self.assertEqual(result.reason, expected)

    def test_the_json_walk_reads_like_json_loads(self):
        text = json.dumps(STRUCTURED) + "\n"
        pairs = [(unit.location, unit.text)
                 for unit in doc_readers.extract(write(self.dir, "meta.json", text)).units]
        self.assertEqual(pairs[:2], [("$.survey.name", "LFS"), ("$.survey.year", "2024")])
        nested = {"a": [[], {}, [1, {"b": [None, True, "deep"]}], " "], "c": {"d": {}}, "e": 1.5}
        pairs = [(unit.location, unit.text)
                 for unit in doc_readers.extract(write(self.dir, "nested.json",
                                                       json.dumps(nested))).units]
        self.assertEqual(pairs, [("$.a[2][0]", "1"), ("$.a[2][1].b[2]", "deep"), ("$.e", "1.5")])

    def test_a_yaml_reason_names_the_place_and_not_the_text(self):
        path = write(self.dir, "bad.yaml", "title: ok\nname: SECRET01X : SECRET02X\n")
        result = doc_readers.extract(path)
        self.assertEqual(result.status, "corrupted")
        self.assertIn("mapping values are not allowed here", result.reason)
        self.assertIn("line 2, column", result.reason)
        self.assertNotIn("SECRET0", result.reason)

    # -- delimited text: a row cell cap and StringIO in pieces

    def test_a_row_with_too_many_cells_is_cut_with_a_note(self):
        row = "\t".join(f"c{n}" for n in range(5_000))
        path = write(self.dir, "wide.tsv", row + "\nnext\trow\n")
        with mock.patch.object(doc_readers, "MAX_ROW_CELLS_SCANNED", 100):
            result = doc_readers.extract(path)
        self.assertTrue(result.truncated)
        self.assertEqual(len(result.units), 102)
        self.assertEqual(result.units[99].text, "c99")
        self.assertEqual(result.units[100].text, "next")
        self.assertTrue(any("more than 100 cells" in note for note in result.notes))

    def test_the_lines_in_pieces_are_the_lines_of_stringio(self):
        text = "a,b\r\nc,\"d\re\"\rf\n\ng\r\r\nlast"
        for size in range(1, len(text) + 2):
            with self.subTest(piece=size):
                self.assertEqual(list(doc_readers._lines_with_ends(text, size)),
                                 list(io.StringIO(text, newline="")))

    @needs_resource
    def test_a_45mb_tsv_keeps_memory_low(self):
        path = write_repeated(self.dir / "data.tsv", b"", b"1\t2\t3\t4\n", b"", 45 * MB)
        report = extract_in_child(path, timeout=60)
        self.assertEqual(report["status"], "machine_readable", report)
        self.assertLess(report["peak_rss"], 250 * MB, report)

    # -- HTML: a long block stops at max_chars

    @needs_resource
    def test_a_long_html_block_stops_at_max_chars(self):
        path = write_repeated(self.dir / "text.html", b"<body><p>", b"words and more ",
                              b"</p>", 20 * MB)
        report = extract_in_child(path, timeout=60, max_chars=20_000)
        self.assertEqual(report["status"], "machine_readable", report)
        self.assertTrue(report["truncated"])
        self.assertLess(report["peak_rss"], 200 * MB, report)

    def test_a_compacted_block_gives_the_same_unit(self):
        words = [f"word{n}" for n in range(5_000)]
        html = "<p>" + "".join(f"<b>{word}</b>  \n\t " for word in words) + "</p><p>after</p>"
        path = write(self.dir, "spaced.html", html)
        joined = " ".join(words)
        cut = doc_readers.extract(path, max_chars=1_000)
        self.assertEqual(cut.units[0].text, joined[:1_000])
        self.assertEqual(len(cut.units), 1)
        whole = doc_readers.extract(path)
        self.assertEqual([unit.text for unit in whole.units], [joined, "after"])

    # -- text decoding: the detectors run only when UTF-8 fails, on a small sample

    def test_utf8_text_never_runs_the_detectors(self):
        with mock.patch.object(readability, "_detected_encodings",
                               side_effect=AssertionError("a detector ran")):
            text, encoding = readability.decode_text("Año, Привет, 😀".encode("utf-8"))
        self.assertEqual((text, encoding), ("Año, Привет, 😀", "utf-8"))

    def test_a_legacy_code_page_file_detects_on_a_small_sample(self):
        line = "VALUE LABELS q2 1 'Café' 2 'Other'.\n".encode("cp1252")
        path = write(self.dir, "labels.sps", line * (1_500_000 // len(line)))
        sizes: list[int] = []
        real = doc_readers._readability.decode_text

        def spy(data):
            sizes.append(len(data))
            return real(data)

        with mock.patch.object(doc_readers._readability, "decode_text", side_effect=spy):
            status, _ = readability.explain(path)
        self.assertEqual(status, "machine_readable")
        self.assertTrue(sizes)
        self.assertLessEqual(max(sizes), 100_000)


# ---------------------------------------------------------------------------
# rate() in a child process on the files the verifier measured
# ---------------------------------------------------------------------------


RATE_CHILD = r"""
import json, resource, sys, time
sys.path.insert(0, sys.argv[1])
import readability
started = time.perf_counter()
status, reason = readability.explain(sys.argv[2])
seconds = time.perf_counter() - started
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
if sys.platform != "darwin":
    peak *= 1024
print(json.dumps({"status": status, "reason": reason, "seconds": seconds, "peak_rss": peak}))
"""

# The limits from the verifier's finding: rate() must stay under both on
# every file, on the hostile files too.
RATE_SECONDS = 5
RATE_PEAK_RSS = 300 * MB
FULL = 49 * MB


def rate_in_child(path: Path, timeout: float = 60) -> dict:
    completed = subprocess.run(
        [sys.executable, "-B", "-c", RATE_CHILD, str(_support.MODULE_DIR), str(path)],
        capture_output=True, text=True, timeout=timeout,
    )
    if completed.returncode != 0:
        raise AssertionError(f"the child failed: {completed.stderr[-2000:]}")
    return json.loads(completed.stdout.strip().splitlines()[-1])


@needs_resource
class TestRateCostInAChild(FolderCase):
    """Each file is at full size, just under the 50 MB reader limit."""

    def assertCheap(self, path: Path, statuses: tuple[str, ...]) -> dict:
        report = rate_in_child(path)
        self.assertIn(report["status"], statuses, report)
        self.assertLess(report["seconds"], RATE_SECONDS, report)
        self.assertLess(report["peak_rss"], RATE_PEAK_RSS, report)
        return report

    def test_odt_space_bomb(self):
        content = (ODF.encode() + b"<text:p>" + b'<text:s text:c="1000"/>' * (FULL // 23)
                   + b"</text:p>" + ODF_END.encode())
        path = build_odt(self.dir / "odt_space_bomb.odt", content)
        self.assertLess(path.stat().st_size, 1 * MB)
        self.assertCheap(path, ("partial",))

    def test_pptx_with_a_repeated_slide_list(self):
        slide = pptx_slide([])
        path = build_pptx(self.dir / "pptx_big_sldidlst.pptx", {1: slide},
                          order=[1] * (FULL // 42))
        self.assertCheap(path, ("partial", "empty"))

    def test_deep_rtf(self):
        self.assertCheap(write_repeated(self.dir / "deep.rtf", rb"{\rtf1 ", b"{", b"", FULL),
                         ("partial",))

    def test_json_empty_lists(self):
        path = write_repeated(self.dir / "json_empty_lists.json", b"[", b"[],", b"[]]", FULL)
        self.assertCheap(path, ("partial",))

    def test_yaml_flow_zeros(self):
        path = write_repeated(self.dir / "yaml_flow_zeros.yaml", b"[", b"0,", b"0]", 4_990_000)
        self.assertCheap(path, ("machine_readable",))

    def test_empty_xml_elements(self):
        path = write_repeated(self.dir / "empty_elems.xml", b"<r>", b"<a/>", b"</r>", FULL)
        self.assertCheap(path, ("partial",))

    def test_empty_html_paragraphs(self):
        path = write_repeated(self.dir / "empty_p.html", b"<html><body>", b"<p></p>",
                              b"</body></html>", FULL)
        self.assertCheap(path, ("partial",))

    def test_a_syntax_file_of_line_ends(self):
        path = write_repeated(self.dir / "newlines.sps", b"", b"\n", b"x", FULL)
        self.assertCheap(path, ("partial",))

    def test_a_45mb_data_tsv(self):
        path = write_repeated(self.dir / "data.tsv", b"", b"1\t2\t3\t4\n", b"", 45 * MB)
        self.assertCheap(path, ("machine_readable",))

    # -- the budget does not block correct work: good large files still read

    def test_a_45mb_ddi_codebook_is_machine_readable(self):
        head, body = DDI_CODEBOOK.split("<dataDscr>", 1)
        variable = ('<var ID="V{n}" name="Q{n}" files="F1"><labl>Question {n} of the '
                    'survey</labl><catgry><catValu>1</catValu><labl>Yes</labl></catgry></var>')
        path = self.dir / "big_codebook.xml"
        with path.open("w", encoding="utf-8") as handle:
            handle.write(head + "<dataDscr>")
            for block in range(45 * MB // (len(variable) * 1_000)):
                handle.write("".join(variable.format(n=block * 1_000 + n) for n in range(1_000)))
            handle.write("</dataDscr></codeBook>")
        report = self.assertCheap(path, ("machine_readable",))
        self.assertIn("the rating read the first 200 units", report["reason"])

    def test_a_legacy_code_page_syntax_file_is_machine_readable(self):
        line = "VARIABLE LABELS edad 'Edad en años cumplidos del informante'.\n".encode("cp1252")
        path = write(self.dir, "labels.sps", line * (5 * MB // len(line)))
        self.assertCheap(path, ("machine_readable",))


class TestGoodFilesStillRate(FolderCase):
    def test_a_good_file_of_every_new_type_is_machine_readable(self):
        for ext, path in sorted(good_files(self.dir).items()):
            with self.subTest(ext=ext):
                self.assertEqual(readability.explain(path)[0], "machine_readable")

    def test_large_good_files_of_every_new_type_are_machine_readable(self):
        rows = "".join(f"v{n}\tLabel of variable {n}\t{n}\n" for n in range(120_000))
        records = json.dumps([{"name": f"v{n}", "label": f"Label {n}"} for n in range(80_000)])
        files = [
            write(self.dir, "big.tsv", "name\tlabel\tvalue\n" + rows),
            write(self.dir, "big.json", records),
            write(self.dir, "big.yaml", "".join(f"- name: v{n}\n  label: Label {n}\n"
                                                for n in range(120_000))),
            write(self.dir, "big.md", "".join(f"Line {n} of the notes.\n" for n in range(150_000))),
            write(self.dir, "big.html", "".join(f"<p>Paragraph {n}</p>" for n in range(150_000))),
            write(self.dir, "big.rtf", r"{\rtf1 " + "".join(f"Paragraph {n}\\par " for n in range(150_000)) + "}"),
            build_odt(self.dir / "big.odt", odt_content([f"line {n}" for n in range(150_000)])),
            build_pptx(self.dir / "big.pptx", {n: pptx_slide([f"slide {n}"]) for n in range(1, 2_001)}),
        ]
        for path in files:
            with self.subTest(file=path.name):
                if path.suffix not in (".odt", ".pptx"):
                    self.assertGreater(path.stat().st_size, readability.SCAN_MAX_BYTES)
                status, reason = readability.explain(path)
                self.assertEqual(status, "machine_readable", reason)


# ---------------------------------------------------------------------------
# the rating, the packet and the chat read the same bytes
# ---------------------------------------------------------------------------


class TestSameBudgetEverywhere(FolderCase):
    def test_the_packet_passes_the_rating_budget(self):
        path = write(self.dir, "codebook.xml", DDI_CODEBOOK)
        real = doc_readers.extract
        seen: list[dict] = []

        def spy(target, **kwargs):
            seen.append(kwargs)
            return real(target, **kwargs)

        with mock.patch.object(doc_readers, "extract", side_effect=spy):
            status = readability.rate(path)
            handover.build_packet(path, status, config=classifier_config.default_config())
        self.assertEqual([kwargs.get("max_scan_bytes") for kwargs in seen],
                         [readability.SCAN_MAX_BYTES] * 2)

    def test_text_past_the_budget_rates_partial_and_builds_no_packet(self):
        padding = "<pad/>" * (readability.SCAN_MAX_BYTES // 6 + 1_000)
        path = write(self.dir, "late.xml",
                     f"<codeBook>{padding}<titl>Labour Force Survey 2024 annual codebook "
                     "with every variable</titl></codeBook>")
        status, reason = readability.explain(path)
        self.assertEqual(status, "partial")
        self.assertIn("max_scan_bytes=2000000", reason)
        packet = handover.build_packet(path, status, config=classifier_config.default_config())
        self.assertFalse(packet["buildable"])
        self.assertIn("no substantive text", packet["unbuildable_reason"])
        # The screen shows this reason, so it says that the reading stopped.
        self.assertIn("the reader stopped after scanning 2,000,000 bytes",
                      packet["unbuildable_reason"])


# ---------------------------------------------------------------------------
# a bounded location, a refused dense zip, and reasons without file text
# ---------------------------------------------------------------------------

# The values that the round-2 safety findings asked for. A test checks that
# doc_readers uses them, so the other tests measure against these numbers.
LOCATION_CAP = 512
SEGMENT_CAP = 80
CUT_MARK = "..."
ZIP_MEMBER_LIMIT = 120_000
ZIP_DIRECTORY_LIMIT = 16_000_000
# The round-4 limit on the extra field of one central directory entry.
ZIP_EXTRA_LIMIT = 4_096
# An extra field of this many bytes, as empty records of four bytes each.
# zipfile decodes it, so it has to be well formed at the limit.
EXTRA_AT_LIMIT = b"\0\0\0\0" * (ZIP_EXTRA_LIMIT // 4)
# One record more. 4,097 bytes would also pass the limit, but a package that
# ends an extra field inside a record is malformed for a second reason, and
# then the test would not say which limit refused it.
EXTRA_OVER_LIMIT = EXTRA_AT_LIMIT + b"\0\0\0\0"
# The extra field of finding z11: 16,383 empty records, 65,532 bytes.
EXTRA_QUADRATIC = b"\0\0\0\0" * 16_383
# A child whose peak memory passes this value stops at once. A regression
# then fails in seconds and does not take gigabytes of memory.
CHILD_KILL_RSS = 800 * MB

THREE_WAY_CHILD = r"""
import json, os, resource, sys, threading, time
from pathlib import Path

module_dir, mode, target = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
kill_rss = int(sys.argv[4])
sys.path.insert(0, str(module_dir))
sys.path.insert(0, str(module_dir.parent / "readiness"))
scale = 1 if sys.platform == "darwin" else 1024


def peak():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * scale


def watch():
    while True:
        if peak() > kill_rss:
            print(json.dumps({"killed": f"the peak RSS passed {kill_rss:,} bytes"}), flush=True)
            os._exit(3)
        time.sleep(0.02)


import readability
if mode == "packet":
    import classifier_config
    import handover
    config = classifier_config.load_classifier_config(module_dir / "classifier_config.yaml")
elif mode == "chat":
    import survey_tools
threading.Thread(target=watch, daemon=True).start()
started = time.perf_counter()
out = {}
if mode == "explain":
    out["status"], out["reason"] = readability.explain(target)
elif mode == "packet":
    status = readability.rate(target)
    packet = handover.build_packet(target, status, survey_id="TST_2020_LFS",
                                   folder_context="master", config=config)
    out.update(status=status, buildable=packet["buildable"],
               text=(packet.get("content") or {}).get("text") or "",
               reason=packet.get("unbuildable_reason") or "")
else:
    out["reply"] = survey_tools.SurveyTools(target.parent).read_document(target.name)
out["seconds"] = time.perf_counter() - started
out["peak_rss"] = peak()
print(json.dumps(out))
"""


def three_way_in_child(path: Path, mode: str, timeout: float = 120) -> dict:
    """Run explain, build_packet or read_document on one file in a child.

    mode is "explain", "packet" (rate, then build_packet with
    classifier_config.yaml) or "chat" (SurveyTools.read_document). The time
    and the peak RSS cover the call only, after the imports.
    """
    try:
        completed = subprocess.run(
            [sys.executable, "-B", "-c", THREE_WAY_CHILD, str(_support.MODULE_DIR),
             mode, str(path), str(CHILD_KILL_RSS)],
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise AssertionError(f"{mode} on {path.name} ran longer than {timeout} seconds")
    lines = completed.stdout.strip().splitlines()
    report = json.loads(lines[-1]) if lines else {}
    if "killed" in report:
        raise AssertionError(f"{mode} on {path.name}: {report['killed']}")
    if completed.returncode != 0 or not report:
        raise AssertionError(f"the child failed: {completed.stderr[-2000:]}")
    return report


def cost(report: dict) -> str:
    """The time and the memory of a child report, for a failure message."""
    return f"{report['seconds']:.2f} s, {report['peak_rss'] / MB:.0f} MB"


def location_shapes(folder: Path) -> dict[str, Path]:
    """The four file shapes of finding B1, built again byte for byte.

    j04 has one JSON key of 1,500,000 characters above 20,000 values. j05
    has 250 nested JSON keys of 6,000 characters. y09 has an explicit YAML
    key of 200,000 characters. x18 has 250 nested XML tags of about 3,500
    characters. Before the fix, every unit of these files held its own copy
    of a location that was megabytes long.
    """
    values = b",".join([b"1"] * 20_000)
    tags = [f"T{n}" + "x" * 3_500 for n in range(250)]
    return {
        "j04": write(folder, "j04_long_key_path.json",
                     b'{"' + b"k" * 1_500_000 + b'": [' + values + b"]}"),
        "j05": write(folder, "j05_deep_long_keys.json",
                     b"".join(b'{"%s":' % (b"k" * 6_000) for _ in range(250))
                     + b"[" + values + b"]" + b"}" * 250),
        "y09": write(folder, "y09_explicit_long_key.yaml",
                     "? " + "k" * 200_000 + "\n: [" + ", ".join(["1"] * 12_000) + "]\n"),
        "x18": write(folder, "x18_nested_long_tags.xml",
                     "".join(f"<{tag}>" for tag in tags) + "<v>1</v>" * 20_000
                     + "".join(f"</{tag}>" for tag in reversed(tags))),
    }


# One unit line of a packet for the shapes above: every unit text is "1".
_UNIT_LINE = re.compile(r"^\[(.*)\] 1$", re.MULTILINE)


def write_stored_zip(path: Path, members: dict[str, bytes | str], empty: int = 0,
                     empty_prefix: str = "", declared: int | None = None,
                     extra: bytes = b"") -> Path:
    """Write a stored zip of members, then of empty members named by number.

    The test packs the zip records itself, because zipfile needs many
    seconds for half a million members. A package with more than 65,535
    members gets the zip64 end record and its locator, as zipfile writes
    them. declared replaces the member count in the end records, so the
    directory can state a smaller count than it holds. extra is the extra
    field of each empty member, in the central directory only, which is
    where zipfile decodes it. A name outside ASCII sets the UTF-8 flag, so
    that zipfile reads the name back as it was written.
    """
    local: list[bytes] = []
    central: list[bytes] = []
    offset = 0
    items = [(name.encode("utf-8"), data.encode("utf-8") if isinstance(data, str) else data, b"")
             for name, data in members.items()]
    items += [(f"{empty_prefix}{number:04x}".encode("utf-8"), b"", extra)
              for number in range(empty)]
    flags = 0x800 if any(not name.isascii() for name, _, _ in items) else 0
    for name, data, field in items:
        crc = zlib.crc32(data)
        header = struct.pack("<4s5H3L2H", b"PK\x03\x04", 20, flags, 0, 0, 0x21, crc,
                             len(data), len(data), len(name), 0)
        local.append(header + name + data)
        central.append(struct.pack("<4s6H3L5H2L", b"PK\x01\x02", 20, 20, flags, 0, 0, 0x21,
                                   crc, len(data), len(data), len(name), len(field), 0, 0, 0,
                                   0, offset) + name + field)
        offset += len(header) + len(name) + len(data)
    directory = b"".join(central)
    count = len(items) if declared is None else declared
    with path.open("wb") as handle:
        handle.write(b"".join(local))
        handle.write(directory)
        small = count
        if count > 0xFFFF:
            small = 0xFFFF
            handle.write(struct.pack("<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0, count,
                                     count, len(directory), offset))
            handle.write(struct.pack("<4sLQL", b"PK\x06\x07", 0, offset + len(directory), 1))
        handle.write(struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, small, small,
                                 len(directory), offset, 0))
    return path


def write_zip64_decoy(path: Path, members: dict[str, bytes | str], empty: int,
                      empty_prefix: str, declared: int) -> Path:
    """Write the zip package of round 3's finding z24.

    The layout puts the truth where an old zipfile does not look. The 32-bit
    end record states declared members and a directory of 100 bytes. The
    zip64 end record holds the true directory size and the true directory
    offset, it states declared members too, and it sits at the offset the
    locator gives. Between that record and the locator lie 56 bytes of
    extensible data, so the bytes just before the locator, where an old
    zipfile reads the record, are not a record at all.
    """
    plain = path.with_suffix(path.suffix + ".plain")
    write_stored_zip(plain, members, empty=empty, empty_prefix=empty_prefix)
    data = bytearray(plain.read_bytes())
    plain.unlink()
    end_record = struct.unpack("<4s4H2LH", bytes(data[-_END_SIZE:]))
    directory_size, directory_offset = end_record[5], end_record[6]
    del data[-_END_SIZE:]
    data += struct.pack("<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0, declared, declared,
                        directory_size, directory_offset)
    data += b"\0" * 56
    data += struct.pack("<4sLQL", b"PK\x06\x07", 0, directory_offset + directory_size, 1)
    data += struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, declared, declared, 100,
                        0xFFFFFFFF, 0)
    path.write_bytes(bytes(data))
    return path


_END_SIZE = 22                              # the end of central directory record


def directory_bytes(members: dict[str, bytes | str], empty: int = 0,
                    empty_prefix: str = "", extra: bytes = b"") -> int:
    """The central directory bytes that write_stored_zip writes for these members."""
    names = [name.encode("utf-8") for name in members]
    names += [f"{empty_prefix}{number:04x}".encode("utf-8") for number in range(empty)]
    return sum(46 + len(name) for name in names) + empty * len(extra)


def pptx_members(slide_text: str = "Only slide") -> dict[str, str]:
    """The five parts of a one-slide deck, from build_pptx."""
    with tempfile.TemporaryDirectory() as folder:
        deck = build_pptx(Path(folder) / "deck.pptx", {1: pptx_slide([slide_text])})
        with zipfile.ZipFile(deck) as archive:
            return {name: archive.read(name).decode("utf-8") for name in archive.namelist()}


ODT_MEMBERS = {
    "mimetype": "application/vnd.oasis.opendocument.text",
    "content.xml": ODF + "<text:p>A paragraph long enough to count as substantive text</text:p>"
                   + ODF_END,
}


class TestLocationAndMemberCaps(FolderCase):
    def test_the_caps_are_the_values_the_findings_asked_for(self):
        self.assertEqual(doc_readers.MAX_LOCATION_CHARS, LOCATION_CAP)
        self.assertEqual(doc_readers.MAX_SEGMENT_CHARS, SEGMENT_CAP)
        self.assertEqual(doc_readers.LOCATION_CUT_MARK, CUT_MARK)
        self.assertEqual(doc_readers.MAX_ZIP_MEMBERS, ZIP_MEMBER_LIMIT)
        self.assertEqual(doc_readers.MAX_ZIP_DIRECTORY_BYTES, ZIP_DIRECTORY_LIMIT)
        self.assertEqual(doc_readers.MAX_ZIP_EXTRA_BYTES, ZIP_EXTRA_LIMIT)

    def locations(self, name: str, text: str) -> list[str]:
        result = doc_readers.extract(write(self.dir, name, text))
        self.assertEqual(result.status, "machine_readable", result.reason)
        return [unit.location for unit in result.units]

    def test_a_long_key_tag_or_name_is_cut_and_a_short_one_is_not(self):
        long_key = "k" * 1_000
        cut = "k" * (SEGMENT_CAP - len(CUT_MARK)) + CUT_MARK
        self.assertEqual(self.locations("keys.json", json.dumps({"short": "a", long_key: "b"})),
                         ["$.short", f"$['{cut}']"])
        self.assertEqual(self.locations("keys.yaml", f"short: a\n{'k' * 500}: b\n"),
                         ["$.short", f"$['{'k' * 77}...']"])
        tag = "t" * 500
        xml = (f"<r><short>a</short><{tag}>b</{tag}><var name='{'N' * 500}'>c</var>"
               f"<var {'a' * 300}='d'/></r>")
        self.assertEqual(self.locations("tags.xml", xml),
                         ["/r/short", f"/r/{'t' * 77}...",
                          f"/r/var[@name='{'N' * 77}...']/@name", f"/r/var[@name='{'N' * 77}...']",
                          f"/r/var[2]/@{'a' * 77}..."])

    def test_two_names_that_differ_only_after_the_cut_get_two_locations(self):
        """A bounded location has to stay a distinct location.

        Before this change, 4,111 units of one made-up JSON file, 1,178 of
        one YAML file and 300 of one XML file all carried the same location,
        and a reviewer could not tell two cited fields apart.
        """
        head = "P" * 150
        cut = "P" * (SEGMENT_CAP - len(CUT_MARK)) + CUT_MARK
        pair = json.dumps({f"{head}01": "a", f"{head}02": "b"})
        self.assertEqual(self.locations("pair.json", pair),
                         [f"$['{cut}']", f"$['{cut}' #2]"])
        self.assertEqual(self.locations("pair.yaml", f"{head}01: a\n{head}02: b\n"),
                         [f"$['{cut}']", f"$['{cut}' #2]"])
        attribute = "a" * 150
        xml = f"<r><var {attribute}01='x' {attribute}02='y'/></r>"
        name = "a" * (SEGMENT_CAP - len(CUT_MARK)) + CUT_MARK
        self.assertEqual(self.locations("pair.xml", xml),
                         [f"/r/var/@{name}", f"/r/var/@{name}[2]"])

    def test_a_key_index_is_not_read_as_a_list_index(self):
        """The index of a repeated cut key goes inside the brackets of the key.

        "[2]" after a key already means item 2 of the list under that key,
        so an index written there would make the same collision again.
        """
        head = "P" * 150
        cut = "P" * (SEGMENT_CAP - len(CUT_MARK)) + CUT_MARK
        text = json.dumps({f"{head}01": ["x", "y", "z"], f"{head}02": "q"})
        locations = self.locations("index.json", text)
        self.assertEqual(locations, [f"$['{cut}'][0]", f"$['{cut}'][1]", f"$['{cut}'][2]",
                                     f"$['{cut}' #2]"])
        self.assertEqual(len(set(locations)), len(locations))

    def test_a_key_that_holds_the_cut_mark_is_counted_too(self):
        """A key of 80 characters that ends in "..." reads like a cut key."""
        literal = "A" * (SEGMENT_CAP - len(CUT_MARK)) + CUT_MARK
        text = json.dumps({literal: "one", "A" * (SEGMENT_CAP + 1): "two"})
        locations = self.locations("mark.json", text)
        self.assertEqual(locations, [f"$['{literal}']", f"$['{literal}' #2]"])

    def test_a_deep_path_keeps_its_end_within_the_cap(self):
        key = "k" * 20
        deep_json = "".join('{"%s%02d":' % (key, n) for n in range(100)) + '"deep"' + "}" * 100
        [location] = self.locations("deep.json", deep_json)
        full = "$" + "".join(f".{key}{n:02d}" for n in range(100))
        self.assertEqual(len(location), LOCATION_CAP)
        self.assertEqual(location, "$" + CUT_MARK + full[-(LOCATION_CAP - 1 - len(CUT_MARK)):])

        deep_xml = ("".join(f"<{key}{n:02d}>" for n in range(100)) + "deep"
                    + "".join(f"</{key}{n:02d}>" for n in reversed(range(100))))
        [location] = self.locations("deep.xml", deep_xml)
        full = "".join(f"/{key}{n:02d}" for n in range(100))
        self.assertEqual(location, CUT_MARK + full[-(LOCATION_CAP - len(CUT_MARK)):])

        deep_yaml = "---\na: 1\n---\n" + "".join("  " * n + f"{key}{n:02d}:\n" for n in range(99)) \
            + "  " * 99 + f"{key}99: deep\n"
        first, location = self.locations("deep.yaml", deep_yaml)
        self.assertEqual(first, "document 1, $.a")
        head = "document 2, $"
        full = head + "".join(f".{key}{n:02d}" for n in range(100))
        self.assertEqual(location,
                         head + CUT_MARK + full[-(LOCATION_CAP - len(head) - len(CUT_MARK)):])

    def test_the_member_limit_refuses_one_member_more_and_reads_the_limit(self):
        deck = pptx_members()
        for count, status in ((50, "machine_readable"), (51, "unsupported")):
            with self.subTest(members=count):
                path = write_stored_zip(self.dir / f"deck{count}.pptx", deck,
                                        empty=count - len(deck), empty_prefix="ppt/media/e")
                with mock.patch.object(doc_readers, "MAX_ZIP_MEMBERS", 50):
                    result = doc_readers.extract(path)
                self.assertEqual(result.status, status, result.reason)
                if status == "unsupported":
                    self.assertEqual(result.reason,
                                     "the zip package lists 51 members, above this "
                                     "reader's limit of 50 members")

    def test_the_directory_size_limit_refuses_one_byte_more_and_reads_the_limit(self):
        path = write_stored_zip(self.dir / "names.pptx", pptx_members(), empty=20,
                                empty_prefix="ppt/media/" + "n" * 300 + "/")
        with zipfile.ZipFile(path) as archive:
            size = sum(46 + len(info.filename.encode("utf-8")) for info in archive.infolist())
        for limit, status in ((size, "machine_readable"), (size - 1, "unsupported")):
            with self.subTest(limit=limit):
                with mock.patch.object(doc_readers, "MAX_ZIP_DIRECTORY_BYTES", limit):
                    result = doc_readers.extract(path)
                self.assertEqual(result.status, status, result.reason)
                if status == "unsupported":
                    self.assertEqual(result.reason,
                                     f"the zip directory is {size:,} bytes, above this "
                                     f"reader's limit of {size - 1:,} bytes")

    def test_a_directory_that_states_a_smaller_count_is_still_refused(self):
        path = write_stored_zip(self.dir / "lying.odt", ODT_MEMBERS, empty=60,
                                empty_prefix="m/", declared=1)
        with zipfile.ZipFile(path) as archive:
            self.assertEqual(len(archive.infolist()), 62)
        with mock.patch.object(doc_readers, "MAX_ZIP_MEMBERS", 50):
            result = doc_readers.extract(path)
        self.assertEqual(result.status, "unsupported", result.reason)
        self.assertIn("more than 50 members", result.reason)
        self.assertIn("declares 1", result.reason)

    def test_a_directory_below_the_old_walk_threshold_is_walked(self):
        """Round 3 walked the entry headers only above MAX_ZIP_MEMBERS * 46 bytes.

        A directory that small cannot hold more than MAX_ZIP_MEMBERS
        entries, so the threshold was sound for the count. It is not sound
        for the extra field: 60 entries with the extra field of finding z11
        make a directory of 3.9 MB, well under the threshold, and one
        zipfile.ZipFile call on them takes about 0.7 seconds. The walk
        therefore runs for every package.
        """
        prefix = "ppt/media/e"
        path = write_stored_zip(self.dir / "small_extra.pptx", pptx_members(), empty=60,
                                empty_prefix=prefix, extra=EXTRA_QUADRATIC)
        size = directory_bytes(pptx_members(), 60, prefix, EXTRA_QUADRATIC)
        self.assertLess(size, ZIP_MEMBER_LIMIT * 46)
        started = time.perf_counter()
        result = doc_readers.extract(path)
        self.assertEqual(result.status, "unsupported", result.reason)
        self.assertIn(f"extra field of {len(EXTRA_QUADRATIC):,} bytes", result.reason)
        self.assertLess(time.perf_counter() - started, 0.5)

    def test_the_extra_field_limit_refuses_one_record_more_and_reads_the_limit(self):
        """zipfile copies the rest of an extra field once per record in it.

        The cost of one zipfile.ZipFile call therefore grows with the square
        of the extra field, and the member count and the directory size do
        not show it.
        """
        for field, status in ((EXTRA_AT_LIMIT, "machine_readable"),
                              (EXTRA_OVER_LIMIT, "unsupported")):
            with self.subTest(extra=len(field)):
                path = write_stored_zip(self.dir / f"extra{len(field)}.pptx", pptx_members(),
                                        empty=3, empty_prefix="ppt/media/e", extra=field)
                result = doc_readers.extract(path)
                self.assertEqual(result.status, status, result.reason)
                if status == "unsupported":
                    self.assertEqual(result.reason,
                                     f"a zip entry has an extra field of {len(field):,} "
                                     f"bytes, above this reader's limit of "
                                     f"{ZIP_EXTRA_LIMIT:,} bytes")

    def test_a_package_at_all_three_zip_limits_still_reads(self):
        """The three limits together do not block a package that sits on them.

        The names are the shapes of findings z19 and z21: long ASCII names,
        and names of CJK characters that take three bytes each in UTF-8.
        """
        for label, part in (("long", "n" * 60), ("cjk", "中" * 20)):
            with self.subTest(names=label):
                path = write_stored_zip(self.dir / f"limits_{label}.pptx", pptx_members(),
                                        empty=45, empty_prefix=f"ppt/media/{part}/",
                                        extra=EXTRA_AT_LIMIT)
                with zipfile.ZipFile(path) as archive:
                    infos = archive.infolist()
                    size = sum(46 + len(info.filename.encode("utf-8")) + len(info.extra)
                               for info in infos)
                self.assertEqual(len(infos), 50)
                with mock.patch.object(doc_readers, "MAX_ZIP_MEMBERS", 50), \
                        mock.patch.object(doc_readers, "MAX_ZIP_DIRECTORY_BYTES", size):
                    result = doc_readers.extract(path)
                self.assertEqual(result.status, "machine_readable", result.reason)
                self.assertEqual([unit.text for unit in result.units], ["Only slide"])

    def test_a_zip64_record_at_the_locator_offset_is_refused(self):
        """Finding z24: the truth sits where an old zipfile does not read it.

        An old zipfile takes the zip64 end record from the bytes just before
        the locator. A newer one reads the record at the offset the locator
        gives. The package states 5 members in every end record, and its
        real directory holds 60. The check now takes the largest count and
        the largest size of all three records, and it walks the entries from
        every start that one of them implies, so the verdict does not depend
        on which record the interpreter follows.
        """
        path = write_zip64_decoy(self.dir / "decoy.pptx", pptx_members(), empty=55,
                                 empty_prefix="ppt/media/e", declared=5)
        for reader in ("this interpreter", "an interpreter that reads at the locator"):
            with self.subTest(reader=reader), self.zip64_at_locator(reader != "this interpreter"):
                with mock.patch.object(doc_readers, "MAX_ZIP_MEMBERS", 50):
                    result = doc_readers.extract(path)
                self.assertEqual(result.status, "unsupported", result.reason)
                self.assertIn("more than 50 members", result.reason)

    def test_the_stand_in_interpreter_really_reads_the_decoy_directory(self):
        """The simulated interpreter is what makes finding z24 a danger.

        Without the stand-in, this Python raises BadZipFile on the package,
        so the file is harmless here. With the stand-in, zipfile builds one
        ZipInfo object for every one of the 60 members. The check has to
        refuse the package before zipfile reads it either way.
        """
        path = write_zip64_decoy(self.dir / "decoy.pptx", pptx_members(), empty=55,
                                 empty_prefix="ppt/media/e", declared=5)
        with self.assertRaises(zipfile.BadZipFile):
            zipfile.ZipFile(path)
        with self.zip64_at_locator(True):
            with zipfile.ZipFile(path) as archive:
                self.assertEqual(len(archive.infolist()), 60)
            with mock.patch.object(doc_readers, "_too_many_members", return_value=None):
                unchecked = doc_readers.extract(path)
        self.assertEqual(unchecked.status, "machine_readable", unchecked.reason)

    def zip64_at_locator(self, on: bool):
        """Replace zipfile._EndRecData64 with one that reads at the locator's offset.

        The stand-in is CPython 3.12.8's own function with two changes. It
        seeks to the offset in the locator instead of to the bytes just
        before the locator, and it reports the end of the archive as that
        offset plus the two zip64 records, so that zipfile starts the
        central directory where the zip64 record says. CPython is reported
        to have made the first change in October 2025 for CVE-2025-8291.
        That report is not verified here, and the Python of this worktree
        does not have the change: the check below states what this
        interpreter still does.
        """
        if not on:
            return contextlib.nullcontext()
        if not hasattr(zipfile, "_EndRecData64"):
            self.fail("zipfile has no _EndRecData64, so this stand-in needs a rewrite")

        def at_locator(fpin, offset, endrec):
            try:
                fpin.seek(offset - zipfile.sizeEndCentDir64Locator, 2)
            except OSError:
                return endrec
            data = fpin.read(zipfile.sizeEndCentDir64Locator)
            if len(data) != zipfile.sizeEndCentDir64Locator:
                return endrec
            sig, diskno, reloff, disks = struct.unpack(zipfile.structEndArchive64Locator, data)
            if sig != zipfile.stringEndArchive64Locator:
                return endrec
            if diskno != 0 or disks > 1:
                raise zipfile.BadZipFile("zipfiles that span multiple disks are not supported")
            fpin.seek(reloff, 0)
            data = fpin.read(zipfile.sizeEndCentDir64)
            if len(data) != zipfile.sizeEndCentDir64:
                return endrec
            values = struct.unpack(zipfile.structEndArchive64, data)
            if values[0] != zipfile.stringEndArchive64:
                return endrec
            (endrec[zipfile._ECD_SIGNATURE], endrec[zipfile._ECD_DISK_NUMBER],
             endrec[zipfile._ECD_DISK_START], endrec[zipfile._ECD_ENTRIES_THIS_DISK],
             endrec[zipfile._ECD_ENTRIES_TOTAL], endrec[zipfile._ECD_SIZE],
             endrec[zipfile._ECD_OFFSET]) = (values[0], values[4], values[5], values[6],
                                             values[7], values[8], values[9])
            endrec[zipfile._ECD_LOCATION] = (reloff + zipfile.sizeEndCentDir64
                                             + zipfile.sizeEndCentDir64Locator)
            return endrec

        return mock.patch.object(zipfile, "_EndRecData64", at_locator)


@needs_resource
class TestBoundedCostInAChild(FolderCase):
    """explain, build_packet and read_document on the round-2 hostile shapes."""

    def assertCheapReport(self, report: dict, what: str) -> None:
        self.assertLess(report["seconds"], RATE_SECONDS, f"{what}: {cost(report)}")
        self.assertLess(report["peak_rss"], RATE_PEAK_RSS, f"{what}: {cost(report)}")

    def test_long_keys_and_tags_stay_cheap_and_the_packet_locations_are_capped(self):
        for shape, path in location_shapes(self.dir).items():
            for mode in ("explain", "packet", "chat"):
                with self.subTest(shape=shape, mode=mode):
                    report = three_way_in_child(path, mode)
                    self.assertCheapReport(report, f"{shape} {mode}")
                    if mode == "explain":
                        self.assertEqual(report["status"], "machine_readable", report["reason"])
                    elif mode == "packet":
                        self.assertTrue(report["buildable"], report["reason"])
                        locations = _UNIT_LINE.findall(report["text"])
                        self.assertTrue(locations, report["text"][:300])
                        self.assertLessEqual(max(map(len, locations)), LOCATION_CAP)
                        self.assertTrue(all(CUT_MARK in location for location in locations),
                                        locations[0])
                    else:
                        self.assertIn(f'<document name="{path.name}">', report["reply"])

    def test_a_package_of_565000_members_is_refused_before_its_directory_is_read(self):
        members = 565_000
        pptx = write_stored_zip(self.dir / "dense_members.pptx", pptx_members(), empty=members)
        odt = write_stored_zip(self.dir / "dense_members.odt", ODT_MEMBERS, empty=members,
                               empty_prefix="m/")
        self.assertGreater(pptx.stat().st_size, 48 * MB)
        for path, total in ((pptx, members + 5), (odt, members + 2)):
            count, limit = f"{total:,}", f"{ZIP_MEMBER_LIMIT:,}"
            for mode in ("explain", "packet", "chat"):
                with self.subTest(file=path.name, mode=mode):
                    report = three_way_in_child(path, mode)
                    self.assertCheapReport(report, f"{path.name} {mode}")
                    shown = report.get("reason") or report.get("reply")
                    if mode == "chat":
                        self.assertIn("cannot be read: unsupported", shown)
                    else:
                        self.assertEqual(report["status"], "unsupported", shown)
                    if mode == "packet":
                        self.assertFalse(report["buildable"])
                    self.assertIn(count, shown)
                    self.assertIn(limit, shown)

    def test_a_package_of_long_member_names_is_refused_before_its_directory_is_read(self):
        path = write_stored_zip(self.dir / "long_names.pptx", pptx_members(), empty=1_700,
                                empty_prefix="ppt/media/" + "n" * 10_000 + "/")
        report = three_way_in_child(path, "explain")
        self.assertCheapReport(report, "long member names explain")
        self.assertEqual(report["status"], "unsupported", report["reason"])
        self.assertIn(f"above this reader's limit of {ZIP_DIRECTORY_LIMIT:,} bytes",
                      report["reason"])

    def test_a_package_of_quadratic_extra_fields_is_refused_in_all_three_paths(self):
        """Finding z11: 243 entries with an extra field of 65,532 bytes.

        The package stays under the member limit and under the directory
        limit, so round 3 read it. zipfile then spent 2.94 seconds in one
        ZipFile call, and build_packet, which opens the package twice, took
        5.71 seconds. The same bytes cost 0.14 seconds at 6b92710, where a
        .pptx and an .odt rated unsupported with no read at all.
        """
        prefix = "ppt/media/e"
        deck = write_stored_zip(self.dir / "quadratic.pptx", pptx_members(), empty=243,
                                empty_prefix=prefix, extra=EXTRA_QUADRATIC)
        text = write_stored_zip(self.dir / "quadratic.odt", ODT_MEMBERS, empty=243,
                                empty_prefix="m/", extra=EXTRA_QUADRATIC)
        for path, members, empty_prefix in ((deck, pptx_members(), prefix),
                                            (text, ODT_MEMBERS, "m/")):
            size = directory_bytes(members, 243, empty_prefix, EXTRA_QUADRATIC)
            self.assertLess(size, ZIP_DIRECTORY_LIMIT)
            self.assertLess(len(members) + 243, ZIP_MEMBER_LIMIT)
            for mode in ("explain", "packet", "chat"):
                with self.subTest(file=path.name, mode=mode):
                    report = three_way_in_child(path, mode)
                    self.assertLess(report["seconds"], 1, f"{path.name} {mode}: {cost(report)}")
                    self.assertLess(report["peak_rss"], RATE_PEAK_RSS, cost(report))
                    shown = report.get("reason") or report.get("reply")
                    if mode == "chat":
                        self.assertIn("cannot be read: unsupported", shown)
                    else:
                        self.assertEqual(report["status"], "unsupported", shown)
                    if mode == "packet":
                        self.assertFalse(report["buildable"])
                    self.assertIn(f"extra field of {len(EXTRA_QUADRATIC):,} bytes", shown)
                    self.assertIn(f"limit of {ZIP_EXTRA_LIMIT:,} bytes", shown)

    def test_a_deck_of_100004_members_still_reads(self):
        path = write_stored_zip(self.dir / "many_members.pptx", pptx_members(),
                                empty=100_004 - 5, empty_prefix="ppt/media/e")
        report = three_way_in_child(path, "explain")
        self.assertEqual(report["status"], "machine_readable", report["reason"])
        self.assertCheapReport(report, "100,004 members explain")


class TestReasonsQuoteNoFileText(FolderCase):
    """A reason reaches the evidence and the readiness summary, so it quotes no file text."""

    SENTINEL = "ZQXSECRET42"

    def test_the_five_files_of_finding_n1_keep_their_token_out_of_the_reason(self):
        import survey_tools  # noqa: PLC0415

        import classify  # noqa: PLC0415

        token = self.SENTINEL
        cases = {
            "c.yaml": (f"a: !!int {token}", ("ValueError", "(line 1, column 4)")),
            "f.yaml": (f"a: !!python/name:{token}",
                       ("could not determine a constructor for the tag", "(line 1, column 4)")),
            "g.yaml": (f"a: !!float {token}", ("ValueError", "(line 1, column 4)")),
            "f.xml": (f'<?xml version="1.0" encoding="{token}"?><r>x</r>',
                      ("the XML declaration names an encoding",)),
            "a.html": (f"<![{token}[ x ]]><p>{token}</p>",
                       ("unknown status keyword in marked section", "line 1, column 1")),
        }
        config = classifier_config.load_classifier_config(
            _support.MODULE_DIR / "classifier_config.yaml")
        tools = survey_tools.SurveyTools(self.dir)
        for name, (text, phrases) in cases.items():
            with self.subTest(file=name):
                path = write(self.dir, name, text)
                status, reason = readability.explain(path)
                packet = handover.build_packet(path, status, config=config)
                places = {
                    "explain": reason,
                    "extract": doc_readers.extract(path).reason,
                    "evidence": classify.unreadable_reason(name, status, reason),
                    "packet": packet.get("unbuildable_reason") or "",
                    "notes": " ".join(packet.get("notes") or []),
                }
                if status == "corrupted":
                    places["chat"] = tools.read_document(name)
                    for phrase in phrases:
                        self.assertIn(phrase, reason)
                elif name != "a.html":
                    # Only html.parser differs between Python versions: a
                    # newer one can read the marked section as a comment.
                    self.fail(f"{name} rated {status}: {reason}")
                for place, value in places.items():
                    self.assertNotIn(token.lower(), value.lower(), f"{place}: {value}")


if __name__ == "__main__":
    unittest.main()
