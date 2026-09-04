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
# The pre-2007 Excel format, read with xlrd rather than openpyxl. A national
# statistics office that published in 2003 published .xls, and every data
# dictionary and layout in the Thai LFS folders is one. Rating them
# unsupported meant 12 of 17 documents in a real survey were reported as
# unreadable when they read perfectly well.
LEGACY_SHEET_EXTENSIONS = {".xls"}
WORD_EXTENSIONS = {".docx"}
# .doc, the pre-2007 Word format, is deliberately NOT here. Reading it needs
# a converter this repo does not ship and cannot assume on a bank laptop
# (antiword, textract or LibreOffice). It stays unsupported, and the reason
# says to save it as .docx, which is one step a person can take.
SUPPORTED_EXTENSIONS = (PDF_EXTENSIONS | TEXT_EXTENSIONS | SHEET_EXTENSIONS
                        | LEGACY_SHEET_EXTENSIONS | WORD_EXTENSIONS)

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
    if ext in LEGACY_SHEET_EXTENSIONS:
        return _rate_legacy_sheet(path)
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


# Byte-order marks, which name the encoding outright. Checked before any
# guessing, longest first so UTF-32 is not mistaken for UTF-16.
# The BOM-aware codec names on purpose: "utf-16" and "utf-32" read the mark
# and consume it, while "utf-16-le" and the other explicit forms leave it in
# the text as a stray U+FEFF at the front of the first line.
_BOMS = (
    (b"\x00\x00\xfe\xff", "utf-32"),
    (b"\xff\xfe\x00\x00", "utf-32"),
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xfe\xff", "utf-16"),
    (b"\xff\xfe", "utf-16"),
)

# Tried after UTF-8 and after the detectors, in this order. Every survey in
# this collection comes from a national statistics office, and these are the
# code pages those offices' tools write: Thai, Central European, Cyrillic,
# Greek, Turkish, Hebrew, Arabic, Baltic, then Western European last because
# it accepts every byte and would otherwise hide the rest.
_CODE_PAGES = ("cp874", "cp1250", "cp1251", "cp1253", "cp1254", "cp1255",
               "cp1256", "cp1257", "cp1252", "latin-1")


def _detected_encodings(raw: bytes) -> list[str]:
    """What the installed detectors think this is, best first.

    Two detectors, because neither is reliable alone: on a Windows-1252
    Spanish file charset_normalizer answers utf_16_be, and on a TIS-620 Thai
    file chardet answers TIS-620 while charset_normalizer answers cp874.
    Both are consulted and every answer is verified by decoding, so a wrong
    guess costs nothing.
    """
    found: list[str] = []
    try:
        import chardet  # noqa: PLC0415 - optional

        guess = chardet.detect(raw)
        if guess.get("encoding") and guess.get("confidence", 0) >= 0.6:
            found.append(str(guess["encoding"]))
    except Exception:
        pass
    try:
        from charset_normalizer import from_bytes  # noqa: PLC0415 - optional

        best = from_bytes(raw).best()
        if best is not None and best.encoding:
            found.append(str(best.encoding))
    except Exception:
        pass
    return found


def _is_plausible(text: str) -> bool:
    """Whether a decode looks like prose rather than mojibake.

    A wrong code page decodes without raising and returns letters, so
    "it did not throw" proves nothing. Control characters are what a wrong
    guess produces in quantity, and real documents have almost none.
    """
    if not text:
        return True
    control = sum(1 for ch in text if ord(ch) < 32 and ch not in "\t\r\n")
    return control / len(text) < 0.01


def decode_text(raw: bytes) -> tuple[str | None, str]:
    """(text, the encoding that produced it), or (None, "") when none did.

    The order is deliberate. A byte-order mark names the encoding outright,
    so it wins. UTF-8 comes next because it validates itself: bytes that
    decode as UTF-8 almost never mean anything else. Only then are the
    detectors asked, and only then the common code pages.

    latin-1 is LAST and is the reason this function exists. It accepts every
    possible byte, so it can never fail, and putting it third (as this did)
    meant a Thai file in TIS-620 was silently turned into Latin gibberish
    and rated machine_readable. The classifier was then paid to read
    nonsense. Nothing here is forced and nothing is ignored: every candidate
    is decoded strictly and checked before it is accepted.
    """
    for bom, encoding in _BOMS:
        if raw.startswith(bom):
            try:
                return raw.decode(encoding), encoding
            except (UnicodeDecodeError, LookupError):
                break

    tried: list[str] = []
    for encoding in ("utf-8", *_detected_encodings(raw), *_CODE_PAGES):
        key = encoding.lower().replace("_", "-")
        if key in tried:
            continue
        tried.append(key)
        try:
            text = raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
        if _is_plausible(text):
            return text, encoding
    return None, ""


def read_text_bytes(raw: bytes) -> str | None:
    """Decode file bytes as text. None when nothing plausible decodes it.

    Shared with handover.py's text converter so a file that rated
    machine_readable here decodes the same way when it is handed over.
    See decode_text for the order and why latin-1 is last.
    """
    return decode_text(raw)[0]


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


def _rate_legacy_sheet(path: Path) -> str:
    """Rate a pre-2007 .xls workbook, which openpyxl cannot open.

    The OLE2 check that spots an encrypted .xlsx is NOT applied here: an
    .xls is an OLE2 container by design, so that test would call every one
    of them encrypted. xlrd says so itself when a workbook is protected.
    """
    try:
        xlrd = _import_optional("xlrd")
    except ImportError:
        logger.warning("xlrd is not installed; rating %s as unsupported", path.name)
        return "unsupported"

    try:
        book = xlrd.open_workbook(str(path), on_demand=True)
    except Exception as exc:
        if "encrypt" in str(exc).lower() or "password" in str(exc).lower():
            return "encrypted"
        return "corrupted"
    try:
        for index in range(min(book.nsheets, _SHEET_PROBE_ROWS)):
            sheet = book.sheet_by_index(index)
            for row in range(min(sheet.nrows, _SHEET_PROBE_ROWS)):
                for col in range(min(sheet.ncols, _SHEET_PROBE_COLS)):
                    if str(sheet.cell_value(row, col)).strip():
                        return "machine_readable"
        return "empty"
    except Exception:
        return "corrupted"
    finally:
        try:
            book.release_resources()
        except Exception:
            pass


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
