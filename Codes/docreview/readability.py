"""Return a readability status for each file found during intake.

``rate()`` checks supported document formats and returns a fixed status such as
``machine_readable``, ``image_scan`` (opens, but has no extractable text layer),
``encrypted``, or ``corrupted``. It validates whether the file can be opened far
enough for the next stage; it does not run optical character recognition (OCR),
classify the document, or prepare content for the model.

In ``docreview``, readability follows intake and precedes handover. An
unreadable status skips packet building and the provider call; ``classify.py``
records that status directly so later blocking and review stages retain it.
Files that can continue pass to ``handover.py`` as a native PDF or converted
text.
"""
from __future__ import annotations

import logging
import zipfile
from pathlib import Path

from pypdf import PdfReader


logger = logging.getLogger(__name__)

# Damaged PDFs are reported through the ``corrupted`` status. Limit pypdf to
# errors so its own recovery warnings do not duplicate that result in the log.
logging.getLogger("pypdf").setLevel(logging.ERROR)

# Group supported extensions by the parser that can inspect them. The same
# families define the handover path: PDFs can be sent as documents, while text,
# spreadsheet, and Word files are converted to small text payloads.
PDF_EXTENSIONS = {".pdf"}
TEXT_EXTENSIONS = {".txt", ".csv", ".dcf"}
SHEET_EXTENSIONS = {".xlsx", ".xlsm"}
WORD_EXTENSIONS = {".docx"}
SUPPORTED_EXTENSIONS = PDF_EXTENSIONS | TEXT_EXTENSIONS | SHEET_EXTENSIONS | WORD_EXTENSIONS

# DCF files (machine-readable data dictionaries) are treated as text because
# the document taxonomy classifies them as codebooks and handover can pass their
# decoded contents to the model.

# ``image_scan`` does not automatically stop the pipeline. Handover can send an
# image-only PDF natively to the multimodal model, but it cannot build text
# content from an image-only Word file.

# Modern Office files normally use a ZIP container. Password-protected Office
# files may instead start with this OLE2 (Object Linking and Embedding) header,
# which marks them as encrypted before a document parser tries to open them.
_OLE2_MAGIC = b"\xd0\xcf\x11\xe0"

# Probe a bounded area of each worksheet for content. Workbook dimensions are
# not a reliable emptiness check because a saved blank sheet may report one row.
_SHEET_PROBE_ROWS = 20
_SHEET_PROBE_COLS = 20


def rate(path: Path | str) -> str:
    """Return the readability status for one file.

    Supported formats are PDF, TXT, CSV, DCF, XLSX, XLSM, and DOCX. Parsing
    problems become statuses instead of stopping the folder run. A filesystem
    error from the initial size check still propagates because the intake
    inventory no longer matches the files on disk.
    """
    path = Path(path)

    # Check size before format so every zero-byte file has the same result,
    # including files with an otherwise unsupported extension.
    if path.stat().st_size == 0:
        return "empty"

    # Only formats with a matching inspection and handover path can continue.
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return "unsupported"

    # Use the family-specific probe that can distinguish usable, empty,
    # encrypted, image-only, and damaged content for this format.
    if ext in PDF_EXTENSIONS:
        return _rate_pdf(path)
    if ext in TEXT_EXTENSIONS:
        return _rate_text(path)
    if ext in SHEET_EXTENSIONS:
        return _rate_sheet(path)
    if ext in WORD_EXTENSIONS:
        return _rate_word(path)

    # If a future extension is declared supported without a parser, keep it off
    # the model path until its readability can be established.
    return "unsupported"


# Each format gets a small probe that returns the shared readability statuses
# without performing the fuller content conversion done in handover.


def _rate_pdf(path: Path) -> str:
    """Report whether a PDF opens and contains an extractable text layer."""
    # Opening and reading pages are separate failure points in pypdf, so both
    # are checked before the PDF is allowed to continue.
    try:
        reader = PdfReader(str(path))
    except Exception:
        return "corrupted"

    try:
        if reader.is_encrypted:
            return "encrypted"
    except Exception:
        # Failure while checking the lock state means content is not available
        # without decryption, so treat it as encrypted rather than damaged.
        return "encrypted"

    # Probe pages until text is found. A valid PDF without extractable text is
    # an image scan and can still be sent natively during handover.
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
    """Decode bytes using the same fallback order used during handover.

    UTF-8 with an optional byte-order mark (a leading marker that identifies
    text encoding) is preferred, followed by Latin-1. Sharing this function
    prevents a file from passing readability and then decoding differently when
    handover prepares its text.
    """
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return None


def _rate_text(path: Path) -> str:
    """Report whether a TXT, CSV, or DCF file contains decodable text."""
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
    """Report whether an XLSX or XLSM workbook opens and contains values."""
    # Spreadsheet support is optional. If its parser is unavailable, the file
    # cannot be inspected or converted reliably in this environment.
    try:
        openpyxl = _import_optional("openpyxl")
    except ImportError:
        logger.warning(
            "openpyxl is not installed; rating %s as unsupported", path.name
        )
        return "unsupported"

    if _has_ole2_magic(path):
        # The OLE2 wrapper marks a password-protected modern Office file.
        return "encrypted"

    # Open in read-only mode and inspect only the bounded probe area. This is
    # enough to distinguish a blank workbook without loading all of its data.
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
    """Report whether a DOCX file opens and contains paragraph or table text."""
    # Word support is optional for the same reason as spreadsheet support: the
    # file cannot proceed to text handover when its parser is unavailable.
    try:
        docx = _import_optional("docx")
    except ImportError:
        logger.warning(
            "python-docx is not installed; rating %s as unsupported", path.name
        )
        return "unsupported"

    if _has_ole2_magic(path):
        return "encrypted"

    # Confirm that the ZIP container has the core Word document before using
    # python-docx; a ZIP with the wrong contents is still a corrupted DOCX.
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

    # An image-only DOCX has no text to convert. Preserve that distinction as
    # ``image_scan`` so handover can record why no model packet was built.
    return "machine_readable" if has_text else "image_scan"


def _import_optional(module_name: str):
    """Load a format-specific parser only when that format is encountered.

    This keeps readability available for other formats when ``openpyxl`` or
    ``python-docx`` is not installed. The caller records that family as
    ``unsupported`` instead of failing the entire run at import time.
    """
    import importlib

    return importlib.import_module(module_name)


def _has_ole2_magic(path: Path) -> bool:
    """Return whether a file begins with the encrypted Office container header."""
    try:
        with path.open("rb") as handle:
            return handle.read(4) == _OLE2_MAGIC
    except OSError:
        return False
