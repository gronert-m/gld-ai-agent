#!/usr/bin/env python3
"""Convert one .doc/.rtf/.odt to .docx by driving Word from Python.

    python word_convert.py <source> <target.docx>

The simplest possible sequence, and nothing else: open the file in Word,
save it as a .docx copy, close the document, quit Word. The caller owns
everything around it (the typed yes, moving the original to Doc/archive,
the log entry), the same way it owns those steps for textutil and
LibreOffice.

This is the FIRST choice on Windows because it needs no shell at all.
The PowerShell route dies on bank laptops (Constrained Language Mode
blocks New-Object -ComObject), and the cscript route depends on the
Windows Script Host being enabled. Python COM through pywin32 answers to
neither policy. It does need the pywin32 package; find_converter offers
this route only when the package is importable, and falls back to
cscript and then PowerShell without it.

The contract matches the other two drivers exactly:

  * the document opens READ-ONLY, so the original cannot be touched;
  * AutomationSecurity is 3 first, so a document's macros never run;
  * SaveAs2 with FileFormat 16 (wdFormatDocumentDefault) writes the
    modern .docx;
  * Word stays invisible with alerts off, because a hidden prompt in a
    headless Word is a hang, not a question;
  * every failure prints its reason and exits nonzero.
"""
from __future__ import annotations

import sys
from pathlib import Path

WD_FORMAT_DOCX = 16
MSO_AUTOMATION_SECURITY_FORCE_DISABLE = 3


def convert(source: Path, target: Path) -> str:
    """Open ``source`` in Word, save it as ``target``. "" or the reason not."""
    try:
        import win32com.client  # noqa: PLC0415 - Windows only, by design
    except ImportError:
        return "pywin32 is not installed; run: pip install pywin32"
    word = None
    document = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        word.AutomationSecurity = MSO_AUTOMATION_SECURITY_FORCE_DISABLE
        document = word.Documents.Open(str(source), False, True)
        document.SaveAs2(str(target), WD_FORMAT_DOCX)
        return ""
    except Exception as exc:  # COM raises whatever Word feels like
        return f"{type(exc).__name__}: {exc}"
    finally:
        # Close before Quit, and each guarded on its own: a document that
        # will not close must not leave a WINWORD.EXE behind.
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


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: word_convert.py <source> <target.docx>", file=sys.stderr)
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
        print("Word reported success and wrote nothing", file=sys.stderr)
        return 1
    print(f"Created: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
