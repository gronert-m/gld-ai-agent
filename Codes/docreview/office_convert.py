#!/usr/bin/env python3
"""Convert one legacy Office file to its modern format, driving Office
from Python.

    python office_convert.py <source> <target>

The simplest possible sequence, generalized over the Office family: open
the file in the application that owns it, save it as the modern copy,
close the document, quit the application. Which application is decided
by the SOURCE extension:

    .doc .rtf .odt  ->  Word        -> .docx  (SaveAs2, format 12)
    .xls            ->  Excel       -> .xlsx  (SaveAs,  format 51)
    .ppt            ->  PowerPoint  -> .pdf   (SaveAs,  format 32)

Slides go to PDF, not .pptx, because the pipeline reads PDFs: the point
of every upgrade here is a file the next check can read. Word saves with
format 12 (wdFormatXMLDocument), which is ALWAYS .docx; 16 follows
whatever default save format the machine is configured with.

The caller owns everything around it (the typed yes, moving the original
to the Archive of its Doc subfolder, the log entry), the same way it owns
those steps for textutil and LibreOffice.

This is the FIRST choice on Windows because it needs no shell at all.
The PowerShell route dies on bank laptops (Constrained Language Mode
blocks New-Object -ComObject), and the cscript route depends on the
Windows Script Host being enabled. Python COM through pywin32 answers to
neither policy. It does need the pywin32 package; converter_for offers
this route only when the package is importable, and falls back to
cscript without it.

The contract matches the other drivers exactly:

  * the document opens READ-ONLY, so the original cannot be touched;
  * AutomationSecurity is 3 first, so a document's macros never run;
  * the application stays invisible with alerts off where the API allows
    it (PowerPoint refuses Visible=False, so its window is suppressed on
    Open instead);
  * every failure prints its reason and exits nonzero.
"""
from __future__ import annotations

import sys
from pathlib import Path

FAMILIES = {".doc": "word", ".rtf": "word", ".odt": "word",
            ".xls": "excel", ".ppt": "powerpoint"}
WD_FORMAT_DOCX = 12
XL_FORMAT_XLSX = 51
PP_FORMAT_PDF = 32
MSO_AUTOMATION_SECURITY_FORCE_DISABLE = 3


def _convert_word(client: object, source: Path, target: Path) -> None:
    word = None
    document = None
    try:
        word = client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        word.AutomationSecurity = MSO_AUTOMATION_SECURITY_FORCE_DISABLE
        document = word.Documents.Open(str(source), False, True)
        document.SaveAs2(str(target), WD_FORMAT_DOCX)
    finally:
        if document is not None:
            try:
                document.Close(False)
            except Exception:
                pass
        if word is not None:
            try:
                word.Quit()
            except Exception:
                pass


def _convert_excel(client: object, source: Path, target: Path) -> None:
    excel = None
    workbook = None
    try:
        excel = client.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        excel.AutomationSecurity = MSO_AUTOMATION_SECURITY_FORCE_DISABLE
        # UpdateLinks 0: a workbook's external links must neither prompt
        # nor fetch. ReadOnly True: the original cannot be touched.
        workbook = excel.Workbooks.Open(str(source), 0, True)
        workbook.SaveAs(str(target), XL_FORMAT_XLSX)
    finally:
        if workbook is not None:
            try:
                workbook.Close(False)
            except Exception:
                pass
        if excel is not None:
            try:
                excel.Quit()
            except Exception:
                pass


def _convert_powerpoint(client: object, source: Path, target: Path) -> None:
    app = None
    presentation = None
    try:
        app = client.DispatchEx("PowerPoint.Application")
        # PowerPoint raises on Visible=False; WithWindow=0 on Open keeps
        # the presentation itself windowless instead.
        app.AutomationSecurity = MSO_AUTOMATION_SECURITY_FORCE_DISABLE
        presentation = app.Presentations.Open(str(source), -1, 0, 0)
        presentation.SaveAs(str(target), PP_FORMAT_PDF)
    finally:
        if presentation is not None:
            try:
                presentation.Close()
            except Exception:
                pass
        if app is not None:
            try:
                app.Quit()
            except Exception:
                pass


def convert(source: Path, target: Path) -> str:
    """Open ``source`` in its Office app, save ``target``. "" or why not."""
    family = FAMILIES.get(source.suffix.lower())
    if family is None:
        return (f"{source.suffix or 'that'} is not a format this converts; "
                f"it converts {', '.join(sorted(FAMILIES))}")
    try:
        import win32com.client  # noqa: PLC0415 - Windows only, by design
    except ImportError:
        return "pywin32 is not installed; run: pip install pywin32"
    worker = {"word": _convert_word, "excel": _convert_excel,
              "powerpoint": _convert_powerpoint}[family]
    try:
        worker(win32com.client, source, target)
        return ""
    except Exception as exc:  # COM raises whatever Office feels like
        return f"{type(exc).__name__}: {exc}"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: office_convert.py <source> <target>", file=sys.stderr)
        return 2
    source, target = Path(argv[0]), Path(argv[1])
    if not source.is_file():
        print(f"{source} is not a file", file=sys.stderr)
        return 1
    if target.exists():
        print(f"{target} already exists, and nothing is overwritten",
              file=sys.stderr)
        return 1
    problem = convert(source, target)
    if problem:
        print(problem, file=sys.stderr)
        return 1
    if not target.is_file():
        print("Office reported success and wrote nothing", file=sys.stderr)
        return 1
    print(f"Created: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
