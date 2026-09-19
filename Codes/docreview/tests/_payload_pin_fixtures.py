"""Fixtures for the payload pin of the formats the doc check read before 2026-09-17.

The pin test builds a content packet for each file here and compares its
packet_digest with a value that the code at commit 6b92710 computed. The
builder uses only the standard library, openpyxl, python-docx and committed
fixture files, so the same builder runs against a scratch copy of 6b92710.

Every file is built from fixed content. The .xlsx and .docx files carry a
save time inside them, but the packet does not hash the file bytes of a
converted format. It hashes the converted text, and that text is fixed.
The PDFs are committed files, because the packet records the PDF byte count.
No file here goes through an encoding detector: every text file is UTF-8,
so the result does not depend on the detector version on a machine.
"""
from __future__ import annotations

import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
PDF_DIR = HERE.parent / "fixtures" / "GEO_2024_LFS_V01_M" / "Doc"
XLS_FIXTURE = HERE.parents[1] / "varprofile" / "tests" / "fixtures" / "layout_sample.xls"

SURVEY_ID = "GEO_2024_LFS"
FOLDER_CONTEXT = "master"

_LONG_LINE = "Q{n}. How many hours did you work last week in your main job? "


def _text(path: Path, text: str) -> Path:
    path.write_bytes(text.encode("utf-8"))
    return path


def build(folder: Path) -> list[Path]:
    """Write every pin fixture into folder and return the paths in a fixed order."""
    import docx
    import openpyxl

    folder.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []

    for name, target in (("GEO_2024_LFS_household_questionnaire.pdf", "questionnaire.pdf"),
                         ("report_with_questionnaire_inside.pdf", "two_pages.pdf"),
                         ("scanned_form.pdf", "scanned_form.pdf")):
        paths.append(Path(shutil.copyfile(PDF_DIR / name, folder / target)))

    paths.append(_text(folder / "notes.txt",
                       "Labour Force Survey 2024\nNotes for the field team.\n"
                       "Encuesta de población activa, año 2024.\n"))
    paths.append(_text(folder / "long.txt",
                       "\n".join(_LONG_LINE.format(n=n) for n in range(1, 900)) + "\n"))
    paths.append(_text(folder / "short.txt", "see page 4\n"))
    paths.append(_text(folder / "codes.csv",
                       "code,label,section\n1110,Growing of cereals,A\n"
                       "0510,\"Mining of coal, hard\",B\n4711,Retail sale,G\n"))
    paths.append(_text(folder / "layout.dcf",
                       "[Dictionary]\nName=LFS2024\nLabel=Labour Force Survey 2024\n"
                       "[Item]\nName=AGE\nLabel=Age in completed years\nStart=12\nLen=2\n"))

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "ISIC Rev.4"
    sheet.append(["code", "description", "section"])
    sheet.append([1110, "Growing of cereals", "A"])
    sheet.append([4711, "Retail sale in non-specialized stores", None])
    other = book.create_sheet("notes")
    other["B2"] = "Source: national statistics office"
    other["C3"] = 2024.5
    book.save(folder / "codes.xlsx")
    paths.append(folder / "codes.xlsx")

    wide = openpyxl.Workbook()
    wide.remove(wide.active)
    for index in range(1, 14):
        page = wide.create_sheet(f"S{index}")
        for row in range(1, 36):
            page.append([f"r{row}c{col}" for col in range(1, 25)])
    wide.save(folder / "wide.xlsx")
    paths.append(folder / "wide.xlsx")

    macro = openpyxl.Workbook()
    macro.active.title = "layout"
    macro.active.append(["variable", "start", "length"])
    macro.active.append(["AGE", 12, 2])
    macro.save(folder / "layout.xlsm")
    paths.append(folder / "layout.xlsm")

    paths.append(Path(shutil.copyfile(XLS_FIXTURE, folder / "layout.xls")))

    document = docx.Document()
    document.add_paragraph("Labour Force Survey 2024: Interviewer Manual")
    document.add_paragraph("Section 1. Who is a household member.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Code"
    table.cell(0, 1).text = "Meaning"
    table.cell(1, 0).text = "1"
    table.cell(1, 1).text = "Employed"
    document.save(folder / "manual.docx")
    paths.append(folder / "manual.docx")

    docx.Document().save(folder / "no_text.docx")
    paths.append(folder / "no_text.docx")
    return paths
