"""The document list of prep's label fill, and its data guard.

Added (2026-10-02, label fill build). Spec tests 1 to 17, with the owner's
decisions of 2026-10-02:

- Decision 1: no table needs a name column to be listed, in either folder.
  The spec's tests 10 and 11 therefore assert "listed" where the spec said
  "not listed" or "held".
- Decision 2: a table that looks like a data export is flagged, and it is
  listed only when the person includes it.

All files, names and values are invented. No test makes a model or a
network call.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import random
import re
import struct
import sys
import tempfile
import unittest

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import label_fill_sources as lfs  # noqa: E402

CODES = Path(__file__).resolve().parents[2]
if str(CODES / "readiness" / "tests") not in sys.path:
    sys.path.insert(0, str(CODES / "readiness" / "tests"))
from prep_fixtures import SENTINEL_NUMBER, SENTINEL_TEXT  # noqa: E402

NAMES = [f"v{i}" for i in range(1, 31)] + [
    "age", "sex", "inc", "hhid", "pid", "q12_work"]
HEADER = ["hhid", "pid", "age", "sex", "q12_work", "inc", "v1", "v2", "v3",
          "v4", "v5", "v6"]
LABELS = ["Household ID", "Person ID", "Age", "Sex", "Worked last week",
          "Income", "Hours", "Industry", "Occupation", "Sector", "Contract",
          "Union"]
# A note holds counts, file names and reasons. It never holds a cell.
COUNTS_ONLY = re.compile(
    r"^(?:(?:Sheet|Table) \d+|The file) has [a-z0-9' ,]*$"
    r"|^The file is saved as a workbook, but \d+ of its \d+ rows are not "
    r"sheet rows$"
    r"|^The reader stopped after \d+ (?:sheets|rows)\.$"
    r"|^The PDF (?:does not open \(\w+\)|is encrypted|has no pages)\.$")


# -- invented files --------------------------------------------------------

def write_csv(path: Path, rows) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)
    return path


def write_xlsx(path: Path, sheets: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    book = openpyxl.Workbook()
    first = True
    for name, rows in sheets.items():
        sheet = book.active if first else book.create_sheet(name)
        sheet.title = name
        first = False
        for row in rows:
            sheet.append([None if value == "" else value for value in row])
    book.save(path)
    return path


def write_docx(path: Path, table_rows, paragraphs=()) -> Path:
    import docx

    path.parent.mkdir(parents=True, exist_ok=True)
    document = docx.Document()
    for text in paragraphs:
        document.add_paragraph(text)
    table = document.add_table(rows=len(table_rows), cols=len(table_rows[0]))
    for row, values in enumerate(table_rows):
        for column, value in enumerate(values):
            table.cell(row, column).text = str(value)
    document.save(path)
    return path


def write_pdf(path: Path, pages) -> Path:
    """One page for each text; None gives a page with no text layer."""
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, StreamObject

    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    }))
    for text in pages:
        page = writer.add_blank_page(width=612, height=792)
        if text is None:
            continue
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = StreamObject()
        stream.set_data(f"BT /F1 11 Tf 72 720 Td ({text}) Tj ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def write_xls(path: Path, sheet_name: str, rows) -> Path:
    """A tiny BIFF8 .xls written by hand, because xlwt is not installed.

    A copy of scratchpad/labelfill/readers/make_xls.py (the label fill
    spec, test 1): one OLE2 container with one "Workbook" stream, padded to
    4,096 bytes so it needs no mini stream."""
    def rec(op, data=b""):
        return struct.pack("<HH", op, len(data)) + data

    def bof(kind):
        return rec(0x0809, struct.pack("<HHHHII", 0x0600, kind, 0x0DBB,
                                       0x07CC, 0, 0x06))

    def label(row, col, text):
        data = struct.pack("<HHH", row, col, 0)
        return rec(0x0204, data + struct.pack("<HB", len(text), 1)
                   + text.encode("utf-16-le"))

    def number(row, col, value):
        return rec(0x0203, struct.pack("<HHHd", row, col, 0, value))

    sheet = bof(0x0010) + rec(0x0200, struct.pack("<IIHHH", 0, len(rows), 0,
                                                  max(map(len, rows)), 0))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            if value is None:
                continue
            sheet += number(r, c, value) if isinstance(value, float) \
                else label(r, c, value)
    sheet += rec(0x000A)
    name = sheet_name.encode("utf-16-le")
    globals_part = bof(0x0005) + rec(0x0042, struct.pack("<H", 1200))
    offset = len(globals_part) + 4 + 6 + 2 + len(name) + 4
    globals_part += rec(0x0085, struct.pack("<IBB", offset, 0, 0)
                        + struct.pack("<BB", len(sheet_name), 1) + name)
    globals_part += rec(0x000A)
    stream = globals_part + sheet
    stream += b"\x00" * (4096 - len(stream))
    end, free, fat_sector = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD
    sectors = len(stream) // 512
    fat = [fat_sector, end] + [i + 1 for i in range(2, 2 + sectors - 1)] + [end]
    fat += [free] * (128 - len(fat))
    header = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 16
    header += struct.pack("<HHHHH", 0x003E, 0x0003, 0xFFFE, 9, 6) + b"\x00" * 6
    header += struct.pack("<IIIIIIII", 0, 1, 1, 0, 4096, end, 0, end)
    header += struct.pack("<I", 0) + struct.pack("<I", 0)
    header += struct.pack("<I", free) * 108

    def entry(text, kind, child, start, size):
        raw = (text + "\x00").encode("utf-16-le") if text else b""
        out = raw.ljust(64, b"\x00") + struct.pack("<HBB", len(raw), kind, 1)
        out += struct.pack("<III", free, free, child) + b"\x00" * 16
        return out + struct.pack("<I", 0) + b"\x00" * 16 + \
            struct.pack("<III", start, size, 0)

    directory = entry("Root Entry", 5, 1, end, 0)
    directory += entry("Workbook", 2, free, 2, len(stream))
    directory += entry("", 0, free, 0, 0) * 2
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + struct.pack("<128I", *fat) + directory + stream)
    return path


def sparse_row(index: int, rng: random.Random) -> list:
    """A row with a skip pattern: 4, 6 or 12 filled cells."""
    kind = index % 3
    base = [1000 + index // 4, index % 4 + 1, rng.randint(0, 90), rng.randint(1, 2)]
    if kind == 0:
        return base + [""] * 8
    if kind == 1:
        return base + [2, ""] + [""] * 6
    return base + [1, rng.randint(100, 9000)] + [rng.randint(1, 60) for _ in range(6)]


EXPORTS = {
    # name: (writer, file name), every one a shape the guard flags.
    "wide 25 rows": lambda folder, rng: write_csv(
        folder / "wide_export.csv",
        [NAMES[:10]] + [[rng.randint(1, 99) for _ in range(10)] for _ in range(25)]),
    "wide 2 rows": lambda folder, rng: write_csv(
        folder / "wide_tiny.csv",
        [NAMES[:6]] + [[rng.randint(1, 9) for _ in range(6)] for _ in range(2)]),
    "long": lambda folder, rng: write_csv(
        folder / "long_export.csv",
        [["pid", "variable", "value"]]
        + [[p, n, rng.randint(1, 9)] for p in range(30) for n in NAMES[:6]]),
    "label header, numbers": lambda folder, rng: write_csv(
        folder / "label_num_export.csv",
        [["Household ID", "Age", "Sex", "Region", "Status", "Hours"]]
        + [[1000 + i, rng.randint(15, 80), rng.randint(1, 2), rng.randint(1, 9),
            rng.randint(1, 3), rng.randint(0, 60)] for i in range(25)]),
    "label header, text": lambda folder, rng: write_csv(
        folder / "label_text_export.csv",
        [["Household ID", "Age", "Sex", "Main job", "District", "Status"]]
        + [[f"H{i}", f"{rng.randint(15, 80)} years",
            rng.choice(["Male", "Female"]), "Farmer", "North", "Employed"]
           for i in range(25)]),
    "sparse, names header": lambda folder, rng: write_csv(
        folder / "sparse_names.csv",
        [HEADER] + [sparse_row(i, rng) for i in range(60)]),
    "sparse, names header, xlsx": lambda folder, rng: write_xlsx(
        folder / "sparse_names.xlsx",
        {"Sheet1": [HEADER] + [sparse_row(i, rng) for i in range(60)]}),
    "sparse, labels header": lambda folder, rng: write_csv(
        folder / "sparse_labels.csv",
        [LABELS] + [sparse_row(i, rng) for i in range(60)]),
}


def write_dictionaries(folder: Path) -> dict:
    """The shapes that list: name and label, the name on each code row, and
    a layout with positions and widths."""
    return {
        "dictionary": write_csv(folder / "dictionary.csv", [["Name", "Label"]]
                                + [[n, f"Label of {n}"] for n in NAMES]),
        "codes": write_csv(folder / "dictionary_codes.csv",
                           [["Name", "Code", "Label"]]
                           + [[n, c, f"code {c}"] for n in NAMES[:12]
                              for c in range(1, 4)]),
        "layout": write_csv(folder / "layout.csv",
                            [["Name", "Start", "Width", "Type", "Decimals", "Label"]]
                            + [[n, i * 2 + 1, 2, 1, 0, f"Label of {n}"]
                               for i, n in enumerate(NAMES)]),
    }


class LabelFillSourcesTests(unittest.TestCase):

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.survey = Path(holder.name) / "ZZZ_2025_LFS"
        self.master = self.survey / "ZZZ_2025_LFS_V01_M"
        self.questionnaires = self.master / "Doc" / "Questionnaires"
        self.technical = self.master / "Doc" / "Technical"
        self.rng = random.Random(7)

    def sources(self, **kwargs) -> lfs.FillSources:
        return lfs.fill_sources(self.survey, NAMES, **kwargs)

    def refs(self, sources: lfs.FillSources) -> set[str]:
        manifest = sources.manifest
        return {Path(item["ref"]).name
                for item in [*manifest["documents"], *manifest.get("files", [])]}

    def entry(self, sources: lfs.FillSources, name: str) -> dict:
        by_id = {item["id"]: Path(item["ref"]).name for item in
                 [*sources.manifest["documents"],
                  *sources.manifest.get("files", [])]}
        return next(item for item in sources.document_list
                    if by_id.get(item.get("id")) == name
                    or Path(item.get("ref", "")).name == name)

    # -- what is listed ---------------------------------------------------

    def test_01_technical_dictionaries_are_listed(self) -> None:
        write_xlsx(self.technical / "dict.xlsx", {"Variables": [
            ["Name", "Label"], *[[n, f"Label of {n}"] for n in NAMES[:8]]]})
        write_xls(self.technical / "dict.xls", "Data Layout", [
            ["Variable", "Label", "Codes"],
            ["age", "Age in completed years", None],
            ["sex", "Sex of household member", "1 = Male; 2 = Female"],
            ["hhid", "Household id", 12.0]])
        sources = self.sources()
        files = {Path(item["ref"]).name: item for item in sources.manifest["files"]}
        self.assertEqual({"dict.xlsx", "dict.xls"}, set(files))
        for name, item in files.items():
            digest = hashlib.sha256(
                (self.technical / name).read_bytes()).hexdigest()
            self.assertTrue(item["id"].startswith("technical-"))
            self.assertTrue(item["id"].endswith(digest[:12]))
        self.assertEqual("sheet", self.entry(sources, "dict.xls")["kind"])
        self.assertEqual("Technical", self.entry(sources, "dict.xls")["folder"])

    def test_02_a_dictionary_with_the_name_on_each_code_row_is_listed(self):
        write_dictionaries(self.technical)
        self.assertIn("dictionary_codes.csv", self.refs(self.sources()))

    def test_03_a_technical_pdf_and_one_that_does_not_open(self) -> None:
        write_pdf(self.technical / "manual.pdf", ["Chapter 1", "Chapter 2"])
        (self.technical / "broken.pdf").write_bytes(b"%PDF-1.4 this is not a pdf")
        sources = self.sources()
        # (W) the PDF is listed with its pages.
        documents = {Path(item["ref"]).name: item
                     for item in sources.manifest["documents"]}
        self.assertEqual(2, documents["manual.pdf"]["pages"])
        self.assertTrue(documents["manual.pdf"]["id"].startswith("technical-manual-"))
        # (C) the broken PDF is not in the manifest, and its entry has no id.
        self.assertNotIn("broken.pdf", documents)
        broken = self.entry(sources, "broken.pdf")
        self.assertNotIn("id", broken)
        self.assertEqual("corrupted", broken["readability"])
        self.assertIn("does not open", broken["reason"])
        self.assertEqual(["broken.pdf"],
                         [Path(note.ref).name for note in sources.not_listed])
        # The session still starts on the list.
        import questionnaire_label_session as qls
        qls.QuestionnaireLabelBatchSession(
            survey_id=self.survey.name, manifest=sources.manifest,
            questionnaire_paths=qls.section_session.resolve_questionnaire_paths(
                self.survey, {"questionnaires": sources.manifest}),
            batch=[{"source_dataset": "p.dta", "source_variable": "age"}],
            profile_rows=[], category_rows=[], reviewed_document=None,
            request_log_path=self.survey / "r.jsonl",
            output_root=self.survey, attempt_id="b001",
            runner_factory=lambda *args, **kwargs: type(
                "Runner", (), {"queue_documents": lambda self, docs: 0})(),
            document_list=sources.document_list)

    # -- what is flagged --------------------------------------------------

    def test_04_exports_are_flagged_in_both_folders(self) -> None:
        # The random values differ between the folders, so no file is a
        # copy of another.
        for folder in (self.questionnaires, self.technical):
            for write in EXPORTS.values():
                write(folder, self.rng)
        sources = self.sources()
        flagged = {Path(note.ref).name for note in sources.flagged}
        expected = {"wide_export.csv", "wide_tiny.csv", "long_export.csv",
                    "label_num_export.csv", "label_text_export.csv",
                    "sparse_names.csv", "sparse_names.xlsx",
                    "sparse_labels.csv"}
        self.assertEqual(expected, flagged)
        self.assertEqual(2 * len(EXPORTS), len(sources.flagged))
        # (C) a flagged file is not listed.
        self.assertFalse(sources.listed)
        self.assertEqual(sources.flagged, sources.left_out)
        # A file that the person includes is listed.
        include = [note.ref for note in sources.flagged
                   if note.ref.endswith("wide_export.csv")]
        included = self.sources(include=include)
        self.assertEqual(2, len([item for item in included.manifest["files"]
                                 if item["ref"].endswith("wide_export.csv")]))
        self.assertEqual(tuple(include), included.included)
        self.assertEqual(2 * len(EXPORTS) - 2, len(included.left_out))

    def test_05_a_dictionary_sheet_beside_a_data_sheet_is_flagged(self) -> None:
        write_xlsx(self.technical / "dict_plus_data.xlsx", {
            "Dict": [["Name", "Label"], *[[n, f"Label of {n}"] for n in NAMES]],
            "Data": [NAMES[:8], *[[self.rng.randint(1, 9) for _ in range(8)]
                                  for _ in range(31)]]})
        sources = self.sources()
        self.assertEqual(["dict_plus_data.xlsx"],
                         [Path(note.ref).name for note in sources.flagged])
        self.assertTrue(sources.flagged[0].detail.startswith("Sheet 2 has"))

    def test_06_text_exports_are_flagged_in_both_folders(self) -> None:
        for folder in (self.questionnaires, self.technical):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "tab.txt").write_text(
                "\t".join(HEADER[:8]) + "\n" + "\n".join(
                    "\t".join(str(self.rng.randint(1, 90)) for _ in range(8))
                    for _ in range(30)) + "\n", encoding="utf-8")
            (folder / "fixed.txt").write_text("\n".join(
                "".join(f"{self.rng.randint(0, 99):02d}" for _ in range(30))
                + f"{1000 + i:06d}" for i in range(50)) + "\n", encoding="utf-8")
            (folder / "space.txt").write_text(
                " ".join(HEADER[:8]) + "\n" + "\n".join(
                    " ".join(str(self.rng.randint(1, 90)) for _ in range(8))
                    for _ in range(50)) + "\n", encoding="utf-8")
        sources = self.sources()
        self.assertEqual(6, len(sources.flagged))
        self.assertIn("R6", {rule for note in sources.flagged
                             for rule in lfs._shape(self.survey / note.ref,
                                                    set(NAMES)).rules})
        self.assertFalse(sources.listed)

    def test_07_text_and_html_saved_as_xls_are_flagged(self) -> None:
        rows = [HEADER[:8]] + [[str(1000 + i)] + [str(self.rng.randint(1, 9))
                                                   for _ in range(7)]
                               for i in range(40)]
        self.technical.mkdir(parents=True)
        (self.technical / "export_tab.xls").write_text(
            "\n".join("\t".join(row) for row in rows) + "\n", encoding="utf-8")
        (self.technical / "export_html.xls").write_text(
            "<html><body><table>" + "".join(
                "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
                for row in rows) + "</table></body></html>", encoding="utf-8")
        sources = self.sources()
        self.assertEqual({"export_tab.xls", "export_html.xls"},
                         {Path(note.ref).name for note in sources.flagged})
        for note in sources.flagged:
            self.assertEqual(("R7",), lfs._shape(self.survey / note.ref,
                                                 set(NAMES)).rules)

    def test_08_a_docx_of_records_is_flagged_and_a_codebook_is_listed(self):
        write_docx(self.technical / "annex_records.docx",
                   [HEADER[:7]] + [[1000 + i, 1, self.rng.randint(15, 80),
                                    self.rng.randint(1, 2), 1,
                                    self.rng.randint(100, 900),
                                    self.rng.randint(1, 9)] for i in range(30)],
                   ["Annex: records"])
        write_docx(self.technical / "codebook.docx",
                   [["Name", "Label"], ["age", "Age in completed years"],
                    ["sex", "Sex of member"], ["inc", "Monthly income"]],
                   ["Variable list"])
        sources = self.sources()
        # (C) the table of 30 records.
        self.assertEqual(["annex_records.docx"],
                         [Path(note.ref).name for note in sources.flagged])
        self.assertTrue(sources.flagged[0].detail.startswith("Table 1 has"))
        # (W) the codebook table.
        self.assertEqual({"codebook.docx"}, self.refs(sources))
        self.assertEqual("word", self.entry(sources, "codebook.docx")["kind"])

    def test_09_a_questionnaire_roster_row_stays_listed(self) -> None:
        # The COD shape: one roster row of 6 dataset names in a sheet of
        # mixed row widths.
        write_xlsx(self.questionnaires / "roster.xlsx", {"Section B": [
            ["Section B: household roster"],
            ["hhid", "pid", "age", "sex", "inc", "q12_work"],
            ["B1", "Line number"], ["B2", "Name of member", "(write)"],
            ["B3", "Age in completed years"],
            ["B4", "Sex", "1 Male", "2 Female"],
            ["B5", "Income last month", "(amount)", "currency", ""]]})
        sources = self.sources()
        self.assertEqual((), sources.flagged)
        self.assertEqual({"roster.xlsx"}, self.refs(sources))

    def test_10_a_layout_and_a_statistics_table_are_listed(self) -> None:
        # CHANGED from the spec (owner decision 1, 2026-10-02: "i dont want
        # that level of strictness"): the statistics table is listed in
        # Technical too. The spec's (C) "not listed in Technical" is gone.
        for folder in (self.questionnaires, self.technical):
            write_dictionaries(folder)
            write_xlsx(folder / "stat_table.xlsx", {"Table": [
                ["Indicator", "Total", "Urban", "Rural"],
                *[[f"Row {i}", 10.5, 4.2, 6.3] for i in range(30)]]})
            # A copy of a listed file is listed once, so the Technical files
            # must not be copies of the Questionnaires files.
            with (folder / "layout.csv").open("a", encoding="utf-8") as handle:
                handle.write(f"{folder.name},99,1,1,0,Folder marker\n")
            write_xlsx(folder / "stat_table.xlsx", {"Table": [
                ["Indicator", "Total", "Urban", folder.name],
                *[[f"Row {i}", 10.5, 4.2, 6.3] for i in range(30)]]})
        sources = self.sources()
        self.assertEqual((), sources.flagged)
        names = [Path(item["ref"]) for item in sources.manifest["files"]]
        for folder in ("Questionnaires", "Technical"):
            listed = {path.name for path in names if folder in path.parts}
            self.assertTrue({"layout.csv", "stat_table.xlsx"} <= listed, listed)

    def test_11_a_table_that_does_not_read_stays_listed(self) -> None:
        # CHANGED from the spec (owner decision 2, 2026-10-02: "A file that
        # does not read stays listed with the reader's reason, as today"):
        # in Technical too. The spec held it.
        self.technical.mkdir(parents=True)
        (self.technical / "locked.xlsx").write_bytes(b"PK\x03\x04 not a workbook")
        sources = self.sources()
        self.assertEqual((), sources.flagged)
        entry = self.entry(sources, "locked.xlsx")
        self.assertIn("id", entry)
        self.assertIn(entry["readability"], lfs.READABILITY_CODES)
        self.assertNotEqual("machine_readable", entry["readability"])
        self.assertIn("cannot be read", entry["reason"])

    def test_12_data_and_ddi_files_are_not_listed(self) -> None:
        write_dictionaries(self.master / "Data" / "Original")
        (self.technical).mkdir(parents=True)
        (self.technical / "codebook.xml").write_text(
            '<codeBook><dataDscr><var name="age"/></dataDscr></codeBook>',
            encoding="utf-8")
        sources = self.sources()
        self.assertFalse(sources.listed)
        self.assertEqual((), sources.document_list)

    def test_13_a_copy_is_listed_once(self) -> None:
        harmonized = self.survey / "ZZZ_2025_LFS_V01_M_V01_A_GLD"
        made = write_dictionaries(self.technical)
        copy = harmonized / "Doc" / "Technical" / "dictionary.csv"
        copy.parent.mkdir(parents=True)
        copy.write_bytes(made["dictionary"].read_bytes())
        # A Technical copy of a Questionnaires file under another name.
        self.questionnaires.mkdir(parents=True)
        (self.questionnaires / "layout_q.csv").write_bytes(
            made["layout"].read_bytes())
        (self.technical / "~$dictionary.csv").write_bytes(b"owner file")
        sources = self.sources()
        names = sorted(Path(item["ref"]).name for item in sources.manifest["files"])
        self.assertEqual(["dictionary.csv", "dictionary_codes.csv",
                          "layout_q.csv"], names)
        self.assertNotIn("~$dictionary.csv", json.dumps(sources.document_list))

    def test_14_two_calls_give_the_same_list(self) -> None:
        write_dictionaries(self.technical)
        write_pdf(self.questionnaires / "q.pdf", ["Q1. Age", None])
        EXPORTS["long"](self.technical, self.rng)
        first = self.sources(with_readability=True)
        second = self.sources(with_readability=True)
        self.assertEqual(first, second)
        self.assertEqual(first.manifest, self.sources().manifest)

    def test_15_readability(self) -> None:
        write_pdf(self.technical / "scan.pdf", ["One", "Two", None, "Four"])
        write_xlsx(self.technical / "book.xlsx", {
            "Persons": [["Name", "Label"], ["age", "Age"], ["sex", "Sex"]],
            "Houses": [["Name", "Label"], ["hhid", "Household id"]]})
        sources = self.sources(with_readability=True)
        scan = self.entry(sources, "scan.pdf")
        self.assertEqual((4, 3, "partial"),
                         (scan["pages"], scan["text_pages"], scan["readability"]))
        book = self.entry(sources, "book.xlsx")
        self.assertEqual([{"name": "Persons", "rows": 3},
                          {"name": "Houses", "rows": 2}], book["sheets"])
        self.assertEqual("machine_readable", book["readability"])
        # Without readability, the PDF entry has no text pages.
        self.assertNotIn("text_pages", self.entry(self.sources(), "scan.pdf"))
        # A file that the reader cuts is partial, and prep names it.
        survey_tools = lfs.survey_tools
        real = survey_tools.document_rows

        def cut(path):
            found = real(path)
            return survey_tools.DocumentRows(found.rows, found.problem, True)

        from unittest import mock
        with mock.patch.object(survey_tools, "document_rows", side_effect=cut):
            cut_sources = self.sources()
        self.assertEqual("partial", self.entry(cut_sources, "book.xlsx")["readability"])
        self.assertEqual(["book.xlsx"],
                         [Path(note.ref).name for note in cut_sources.partial])
        self.assertEqual("The reader stopped after 2 sheets.",
                         cut_sources.partial[0].detail)

    def test_16_no_note_holds_a_cell(self) -> None:
        for number, folder in enumerate((self.questionnaires, self.technical)):
            # The last row differs between the folders, so no file is a copy.
            rows = [NAMES[:10]] + [[SENTINEL_NUMBER] * 5 + [SENTINEL_TEXT] * 5
                                   for _ in range(24)] + [[number] * 10]
            write_csv(folder / "export.csv", rows)
            write_xlsx(folder / "export.xlsx", {"Data": rows})
            write_docx(folder / "export.docx", rows[:21] + rows[-1:])
            (folder / "export.txt").write_text("\n".join(
                "\t".join(str(cell) for cell in row) for row in rows),
                encoding="utf-8")
        write_pdf(self.technical / "broken_sentinel.pdf", ["x"])
        (self.technical / "broken_sentinel.pdf").write_bytes(
            f"%PDF {SENTINEL_TEXT} {SENTINEL_NUMBER}".encode())
        sources = self.sources(with_readability=True)
        self.assertEqual(8, len(sources.flagged))
        notes = [*sources.flagged, *sources.not_listed, *sources.partial]
        text = json.dumps([note.detail for note in notes]) \
            + json.dumps(sources.document_list)
        for sentinel in (SENTINEL_TEXT, str(SENTINEL_NUMBER)):
            self.assertNotIn(sentinel, text)
        for note in notes:
            self.assertRegex(note.detail, COUNTS_ONLY)

    def test_17_known_gaps_stay_listed(self) -> None:
        """Pins a declared gap (SECURITY.md, the label fill row): a sparse
        export with text values and a 15-row export with a label header
        pass the guard. With owner decision 1, they stay listed in both
        folders. The session reads such files today too."""
        rng = self.rng
        for folder in (self.questionnaires, self.technical):
            write_xlsx(folder / "sparse_text.xlsx", {"Sheet1": [LABELS] + [
                [f"H{i}", i % 4 + 1, rng.randint(0, 90),
                 rng.choice(["Male", "Female"])]
                + (["Yes", rng.randint(100, 900), "Agriculture", "Farmer",
                    "Private", "None", "No"] if i % 2 else [""] * 7) + [""]
                for i in range(60)]})
            write_csv(folder / "small_labels.csv", [LABELS] + [
                [1000 + i, 1, rng.randint(15, 80), rng.randint(1, 2), 1,
                 rng.randint(100, 900)] + [rng.randint(1, 9) for _ in range(6)]
                for i in range(15)])
        sources = self.sources()
        self.assertEqual((), sources.flagged)
        self.assertEqual(4, len(sources.manifest["files"]))


if __name__ == "__main__":
    unittest.main()
