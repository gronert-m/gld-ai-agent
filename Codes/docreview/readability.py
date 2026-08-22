"""Step 2.2 - Readability.

Coarse rating of how far a file can be read, returning one of the fixed
readability_statuses codes. No OCR, no full extraction. Read-only.

The rating answers "can we open this far enough to rate it and hand it over",
NOT "can we extract its text": the classifier is a multimodal model that reads
the DOCUMENT itself (native PDF, or converted text for the office formats), so
a scan is not a dead end here.
"""
from __future__ import annotations

import logging
import zipfile
from pathlib import Path

from pypdf import PdfReader


logger = logging.getLogger(__name__)

# pypdf logs a WARNING (e.g. "EOF marker not found") while leniently opening a
# damaged file. We detect and report that as `corrupted` via return codes, so
# the log noise is expected and unhelpful; quiet it to errors only.
logging.getLogger("pypdf").setLevel(logging.ERROR)

# Extensions the reader can attempt to open at all. Anything else is unsupported.
# A multimodal model reads the DOCUMENT, so this set is about "can we open it far
# enough to rate it and hand it over", not "can we extract its text".
PDF_EXTENSIONS = {".pdf"}
TEXT_EXTENSIONS = {".txt", ".csv", ".dcf"}
SHEET_EXTENSIONS = {".xlsx", ".xlsm"}
WORD_EXTENSIONS = {".docx"}
SUPPORTED_EXTENSIONS = PDF_EXTENSIONS | TEXT_EXTENSIONS | SHEET_EXTENSIONS | WORD_EXTENSIONS

# `.dcf` is in the set because document_taxonomy.yaml declares
# match_extensions: [".dcf"] on the `codebook` type - the extension is itself
# strong evidence, and while the set was {".pdf"} that evidence could never
# reach the model.

# image_scan is NOT an unreadable status: contracts.py builds the unreadable set
# as {encrypted, corrupted, unsupported, empty}, so a scan already flows past the
# classify.py short-circuit. Nothing here needs to change to "let scans through"
# - they were never stopped here. What was missing is a way to put the document
# in front of a model; that is handover.py's job. Keep returning image_scan: it
# is the truthful record of "no text layer". handover.build_packet reads this
# status FIRST and refuses to build a text payload for a non-PDF that has no
# text layer, rather than paying for a call on an empty string.

# An OLE2 compound-file header. An encrypted OOXML file (.xlsx/.docx) is wrapped
# in an OLE2 container instead of being a plain zip, so this magic identifies it.
_OLE2_MAGIC = b"\xd0\xcf\x11\xe0"

# How far into a sheet we look for any non-empty cell before calling it empty.
# Do NOT test `max_row == 0`: a saved-but-blank workbook opened read-only
# reports max_row == 1, and a sheet with no dimension record can report None,
# so an `== 0` test never fires and a blank workbook would rate machine_readable.
_SHEET_PROBE_ROWS = 20
_SHEET_PROBE_COLS = 20


def rate(path: Path | str) -> str:
    """Return a readability_statuses code for one file.

    Order of checks:
      1. zero bytes                      -> empty
      2. extension outside the supported set -> unsupported
      3. dispatch on the extension family (see _rate_pdf / _rate_text /
         _rate_sheet / _rate_word)

    Per family:
      - PDF   : encrypted / machine_readable / image_scan / corrupted
      - text  : machine_readable / empty / corrupted
      - sheet : encrypted / machine_readable / empty / corrupted / unsupported
      - word  : encrypted / machine_readable / image_scan / corrupted / unsupported

    A parse failure is always a recorded status, never an exception. Only a
    vanished file (path.stat() failing) propagates: the tree changed under the
    run and the caller must abort loudly.
    """
    path = Path(path)

    if path.stat().st_size == 0:
        return "empty"

    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return "unsupported"

    if ext in PDF_EXTENSIONS:
        return _rate_pdf(path)
    if ext in TEXT_EXTENSIONS:
        return _rate_text(path)
    if ext in SHEET_EXTENSIONS:
        return _rate_sheet(path)
    if ext in WORD_EXTENSIONS:
        return _rate_word(path)

    # Unreachable while the four families cover SUPPORTED_EXTENSIONS; kept so a
    # future extension added to the set without a branch fails safe, not loudly.
    return "unsupported"


# ---------------------------------------------------------------------------
# per-family raters
# ---------------------------------------------------------------------------


def _rate_pdf(path: Path) -> str:
    """Rate a PDF. This logic is unchanged from the PDF-only version."""
    # Open the PDF. pypdf is lenient, so wrap BOTH the open and the first-page
    # / text access; any exception, or zero pages, means corrupted.
    try:
        reader = PdfReader(str(path))
    except Exception:
        return "corrupted"

    try:
        if reader.is_encrypted:
            return "encrypted"
    except Exception:
        # A password prompt or decryption error surfaces as encrypted.
        return "encrypted"

    try:
        pages = reader.pages
        if len(pages) == 0:
            return "corrupted"
        has_text = False
        for page in pages:
            text = page.extract_text() or ""
            if text.strip():
                has_text = True
                break
    except Exception:
        return "corrupted"

    return "machine_readable" if has_text else "image_scan"


def read_text_bytes(raw: bytes) -> str | None:
    """Decode file bytes as text, UTF-8 first then latin-1. None if both fail.

    Shared with handover.py's text converter so a file that rated
    machine_readable here decodes the same way when it is handed over.
    """
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return None


def _rate_text(path: Path) -> str:
    """Rate a plain-text family file (.txt / .csv / .dcf)."""
    try:
        raw = path.read_bytes()
    except OSError:
        return "corrupted"

    text = read_text_bytes(raw)
    if text is None:
        return "corrupted"
    if not text.strip():
        return "empty"
    return "machine_readable"


def _rate_sheet(path: Path) -> str:
    """Rate a spreadsheet (.xlsx / .xlsm) without reading the whole workbook."""
    try:
        openpyxl = _import_optional("openpyxl")
    except ImportError:
        logger.warning(
            "openpyxl is not installed; rating %s as unsupported", path.name
        )
        return "unsupported"

    if _has_ole2_magic(path):
        # An OOXML file that is really an OLE2 container is password protected.
        return "encrypted"

    workbook = None
    try:
        workbook = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        sheets = workbook.worksheets
        if not sheets:
            return "corrupted"
        has_value = False
        for sheet in sheets:
            for row in sheet.iter_rows(
                min_row=1,
                max_row=_SHEET_PROBE_ROWS,
                max_col=_SHEET_PROBE_COLS,
                values_only=True,
            ):
                if any(cell is not None and str(cell).strip() for cell in row):
                    has_value = True
                    break
            if has_value:
                break
    except Exception:
        return "corrupted"
    finally:
        if workbook is not None:
            try:
                workbook.close()
            except Exception:
                pass

    return "machine_readable" if has_value else "empty"


def _rate_word(path: Path) -> str:
    """Rate a Word document (.docx)."""
    try:
        docx = _import_optional("docx")
    except ImportError:
        logger.warning(
            "python-docx is not installed; rating %s as unsupported", path.name
        )
        return "unsupported"

    if _has_ole2_magic(path):
        return "encrypted"

    try:
        with zipfile.ZipFile(str(path)) as archive:
            if "word/document.xml" not in archive.namelist():
                return "corrupted"
    except Exception:
        return "corrupted"

    try:
        document = docx.Document(str(path))
        has_text = any(p.text and p.text.strip() for p in document.paragraphs)
        if not has_text:
            for table in document.tables:
                for row in table.rows:
                    if any(cell.text and cell.text.strip() for cell in row.cells):
                        has_text = True
                        break
                if has_text:
                    break
    except Exception:
        return "corrupted"

    # A .docx whose only content is images has no text layer, exactly like a
    # scanned PDF. image_scan is the truthful record; handover.py refuses to
    # build a text payload for it rather than send the model an empty string.
    return "machine_readable" if has_text else "image_scan"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _import_optional(module_name: str):
    """Import an optional dependency inside the branch that needs it.

    readability.py is imported by run_read_path.py on every run, fixture runs
    included, so it must never fail to import because an optional package is
    absent. A missing package degrades one extension family to `unsupported`.
    """
    import importlib

    return importlib.import_module(module_name)


def _has_ole2_magic(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(4) == _OLE2_MAGIC
    except OSError:
        return False
