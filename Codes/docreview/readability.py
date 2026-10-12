"""Step 2.2 - Readability.

Coarse rating of how far a file can be read, returning one of the fixed
readability_statuses codes. No OCR. Read-only.

The rating answers "can we open this far enough to rate it and hand it over",
NOT "can we extract its text": the classifier is a multimodal model that reads
the DOCUMENT itself (native PDF, or converted text for the office formats), so
a scan is not a dead end here.

rate(path) gives the status. explain(path) gives the same status and a reason
in plain words, such as "the PDF does not open: EOF marker not found". The
doc check shows that reason wherever it reports a file it cannot read.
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
# The five families above keep their own raters here and their own
# converters in handover.py. Their statuses and the text that handover sends
# to the model stay exactly as earlier runs recorded them.
# tests/test_payload_pin.py compares the packet digests with the values that
# commit 6b92710 computed, so a change to either one fails there.
#
# The formats below are read by doc_readers.py, which gives each piece of
# text its location in the file. A DDI codebook (.xml) is the reason for this
# set: the doc check reported it as unsupported, and it is a codebook.
READER_EXTENSIONS = {
    ".xml", ".tsv", ".md", ".html", ".htm", ".asc", ".rtf", ".odt", ".pptx",
    ".json", ".yaml", ".yml", ".do", ".ado", ".dct", ".sps", ".sas",
}
# .doc and .ppt, the pre-2007 Word and PowerPoint formats, are NOT supported.
# Reading them needs a converter this repo does not ship and cannot assume on
# a bank laptop (antiword, textract, LibreOffice or Office itself). They stay
# unsupported, so the doc check keeps offering to convert them
# (doc_check.CONVERTIBLE), and explain() gives them their own reason.
LEGACY_OFFICE_EXTENSIONS = {".doc", ".ppt"}
SUPPORTED_EXTENSIONS = (PDF_EXTENSIONS | TEXT_EXTENSIONS | SHEET_EXTENSIONS
                        | LEGACY_SHEET_EXTENSIONS | WORD_EXTENSIONS
                        | READER_EXTENSIONS)

# `.dcf` is in the set because document_taxonomy.yaml declares
# match_extensions: [".dcf"] on the `codebook` type - the extension is itself
# strong evidence, and while the set was {".pdf"} that evidence could never
# reach the model.

# The rating runs on every file on every run, and it needs to know only
# whether text comes out. These bounds stop the reader early on a large file.
# handover.py reads the file again with the converter limits from
# classifier_config.yaml when the file goes to the model.
RATE_MAX_UNITS = 200
RATE_MAX_CHARS = 20_000
# The work budget of one doc_readers call, in bytes of the file or of the
# decompressed parts of a package. A file without early text would otherwise
# cost a walk of the whole file, up to 50 MB, and a zip package can expand
# far beyond its size. The rating, the packet in handover.py and the chat's
# read_document all pass this value, so the three read the same bytes of a
# file and agree on it. A YAML file gets one eighth of it
# (doc_readers.YAML_SCAN_DIVISOR). A file with no text in these bytes rates
# partial, which is not an unreadable status.
SCAN_MAX_BYTES = 2_000_000

# Images need OCR, and the doc check does not run OCR. They get their own
# reason, so that a person knows why the file was not read.
OCR_IMAGE_EXTENSIONS = {".tif", ".tiff", ".jpg", ".jpeg", ".png"}

EMPTY_REASON = "the file is empty (0 bytes)"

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
         _rate_sheet / _rate_word / _rate_with_reader)

    Per family:
      - PDF   : encrypted / machine_readable / image_scan / corrupted
      - text  : machine_readable / empty / corrupted
      - sheet : encrypted / machine_readable / empty / corrupted / unsupported
      - word  : encrypted / machine_readable / image_scan / corrupted / unsupported
      - the doc_readers formats: the status doc_readers.extract gives, which
        can also be partial

    A parse failure is always a recorded status, never an exception. Only a
    vanished file (path.stat() failing) propagates: the tree changed under the
    run and the caller must abort loudly.
    """
    return _assess(Path(path))[0]


def explain(path: Path | str) -> tuple[str, str]:
    """(status, reason) for one file. The status is always what rate gives.

    The reason says which check decided the status: the parser error of a
    damaged file, the lock on an encrypted one, the limit or the missing
    package behind an unsupported one, or what an empty file holds. Every
    status gets a reason, and a readable status gets a short one too. Like
    rate, it raises only when the file vanished.
    """
    return _assess(Path(path))


def _assess(path: Path) -> tuple[str, str]:
    if path.stat().st_size == 0:
        return "empty", EMPTY_REASON

    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return "unsupported", unsupported_reason(ext)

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
    if ext in READER_EXTENSIONS:
        return _rate_with_reader(path)

    # Unreachable while the families cover SUPPORTED_EXTENSIONS; kept so a
    # future extension added to the set without a branch fails safe, not loudly.
    return "unsupported", unsupported_reason(ext)


def unsupported_reason(ext: str) -> str:
    """Why no reader opens a file with this extension."""
    ext = ext.lower()
    if ext == ".doc":
        return "a legacy Word file (.doc), and no reader on this machine opens it"
    if ext == ".ppt":
        return "a legacy PowerPoint file (.ppt), and no reader on this machine opens it"
    if ext in OCR_IMAGE_EXTENSIONS:
        return f"an image file ({ext}), and the doc check does not run OCR"
    if not ext:
        return "the file has no extension, so no reader applies"
    return f"no reader handles the {ext} extension"


# ---------------------------------------------------------------------------
# per-family raters
# ---------------------------------------------------------------------------


def _rate_pdf(path: Path) -> tuple[str, str]:
    """Rate a PDF. The statuses are unchanged from the PDF-only version."""
    # Open the PDF. pypdf is lenient, so wrap BOTH the open and the first-page
    # / text access; any exception, or zero pages, means corrupted.
    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        return "corrupted", f"the PDF does not open: {_error_text(exc, path)}"

    try:
        if reader.is_encrypted:
            return "encrypted", "the PDF is password protected"
    except Exception as exc:
        # A password prompt or decryption error surfaces as encrypted.
        return "encrypted", ("the PDF encryption data does not read, and the "
                             f"check counts that as a lock: {_error_text(exc, path)}")

    try:
        pages = reader.pages
        if len(pages) == 0:
            return "corrupted", "the PDF opened, but it has no pages"
        has_text = False
        for page in pages:
            text = page.extract_text() or ""
            if text.strip():
                has_text = True
                break
    except Exception as exc:
        return "corrupted", f"the PDF pages do not read: {_error_text(exc, path)}"

    if has_text:
        return "machine_readable", "the PDF opened, and a page has a text layer"
    return "image_scan", ("the PDF opened, and no page has a text layer, so it "
                          "is a scan or it holds only images")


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


def _candidate_encodings(raw: bytes):
    """UTF-8, then the detectors' answers, then the code pages, in that order.

    A generator, so the detectors run only when UTF-8 does not give a
    plausible text. They are slow: chardet takes about 2.5 seconds on
    1 MB. The order and the result are the same as with a list.
    """
    yield "utf-8"
    yield from _detected_encodings(raw)
    yield from _CODE_PAGES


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
    for encoding in _candidate_encodings(raw):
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


def _rate_text(path: Path) -> tuple[str, str]:
    """Rate a plain-text family file (.txt / .csv / .dcf)."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return "corrupted", f"the file cannot be read: {_error_text(exc, path)}"

    text, encoding = decode_text(raw)
    if text is None:
        return "corrupted", ("the bytes do not decode as text in any encoding "
                             "the doc check knows")
    if not text.strip():
        return "empty", "the file holds only white space, so it has no extractable text"
    return "machine_readable", f"the file opened, and its text decodes as {encoding}"


def _rate_legacy_sheet(path: Path) -> tuple[str, str]:
    """Rate a pre-2007 .xls workbook, which openpyxl cannot open.

    The OLE2 check that spots an encrypted .xlsx is NOT applied here: an
    .xls is an OLE2 container by design, so that test would call every one
    of them encrypted. xlrd says so itself when a workbook is protected.
    """
    try:
        xlrd = _import_optional("xlrd")
    except ImportError:
        logger.warning("xlrd is not installed; rating %s as unsupported", path.name)
        return "unsupported", _missing_package_reason("xlrd", ".xls")

    try:
        book = xlrd.open_workbook(str(path), on_demand=True)
    except Exception as exc:
        if "encrypt" in str(exc).lower() or "password" in str(exc).lower():
            return "encrypted", ("the workbook is password protected: "
                                 f"{_error_text(exc, path)}")
        return "corrupted", f"the workbook does not open: {_error_text(exc, path)}"
    try:
        for index in range(min(book.nsheets, _SHEET_PROBE_ROWS)):
            sheet = book.sheet_by_index(index)
            for row in range(min(sheet.nrows, _SHEET_PROBE_ROWS)):
                for col in range(min(sheet.ncols, _SHEET_PROBE_COLS)):
                    if str(sheet.cell_value(row, col)).strip():
                        return "machine_readable", ("the workbook opened, and a "
                                                    "sheet holds values")
        return "empty", (f"the workbook opened, and the first {_SHEET_PROBE_ROWS} "
                         f"rows and {_SHEET_PROBE_COLS} columns of its first "
                         f"{_SHEET_PROBE_ROWS} sheets hold no value")
    except Exception as exc:
        return "corrupted", f"a sheet of the workbook does not read: {_error_text(exc, path)}"
    finally:
        try:
            book.release_resources()
        except Exception:
            pass


def _rate_sheet(path: Path) -> tuple[str, str]:
    """Rate a spreadsheet (.xlsx / .xlsm) without reading the whole workbook."""
    try:
        openpyxl = _import_optional("openpyxl")
    except ImportError:
        logger.warning(
            "openpyxl is not installed; rating %s as unsupported", path.name
        )
        return "unsupported", _missing_package_reason("openpyxl", ".xlsx and .xlsm")

    if _has_ole2_magic(path):
        # An OOXML file that is really an OLE2 container is password protected.
        return "encrypted", _ole2_reason(path)

    workbook = None
    try:
        workbook = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        sheets = workbook.worksheets
        if not sheets:
            return "corrupted", "the workbook opened, but it has no worksheets"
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
    except Exception as exc:
        return "corrupted", f"the workbook does not open: {_error_text(exc, path)}"
    finally:
        if workbook is not None:
            try:
                workbook.close()
            except Exception:
                pass

    if has_value:
        return "machine_readable", "the workbook opened, and a sheet holds values"
    return "empty", (f"the workbook opened, and the first {_SHEET_PROBE_ROWS} rows "
                     f"and {_SHEET_PROBE_COLS} columns of every sheet hold no value")


def _rate_word(path: Path) -> tuple[str, str]:
    """Rate a Word document (.docx)."""
    try:
        docx = _import_optional("docx")
    except ImportError:
        logger.warning(
            "python-docx is not installed; rating %s as unsupported", path.name
        )
        return "unsupported", _missing_package_reason("python-docx", ".docx")

    if _has_ole2_magic(path):
        return "encrypted", _ole2_reason(path)

    try:
        with zipfile.ZipFile(str(path)) as archive:
            if "word/document.xml" not in archive.namelist():
                return "corrupted", ("the zip package has no word/document.xml, "
                                     "so it is not a Word document")
    except Exception as exc:
        return "corrupted", ("the file is not a readable zip package, so it is "
                             f"not a valid .docx: {_error_text(exc, path)}")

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
    except Exception as exc:
        return "corrupted", f"the document does not read: {_error_text(exc, path)}"

    # A .docx whose only content is images has no text layer, exactly like a
    # scanned PDF. image_scan is the truthful record; handover.py refuses to
    # build a text payload for it rather than send the model an empty string.
    if has_text:
        return "machine_readable", ("the document opened, and its paragraphs "
                                    "or tables hold text")
    return "image_scan", ("the document opened, and its body paragraphs and "
                          "tables hold no text, so it has no text layer to hand over")


def _rate_with_reader(path: Path) -> tuple[str, str]:
    """Rate a doc_readers format by reading the first units of its text.

    The status is the one doc_readers.extract gives. The small bounds keep
    the rating cheap: a large file stops after RATE_MAX_UNITS units,
    RATE_MAX_CHARS characters or SCAN_MAX_BYTES bytes, and it is still
    machine_readable when it gave text.
    """
    import doc_readers  # noqa: PLC0415 - doc_readers imports this module

    result = doc_readers.extract(path, max_units=RATE_MAX_UNITS,
                                 max_chars=RATE_MAX_CHARS,
                                 max_scan_bytes=SCAN_MAX_BYTES)
    if result.status == "machine_readable" and result.truncated:
        return result.status, ("the file opened, and it holds text; the rating "
                               f"read the first {len(result.units)} units and "
                               "stopped at its limit")
    return result.status, result.reason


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


def _missing_package_reason(package: str, formats: str) -> str:
    return (f"the {package} package is not installed, so this machine cannot "
            f"read {formats}")


def _ole2_reason(path: Path) -> str:
    """Why an .xlsx, .xlsm or .docx in an OLE2 container rates encrypted.

    Office wraps a password-protected package in an OLE2 container with an
    EncryptionInfo stream. A legacy binary file saved under a new extension
    also starts with the OLE2 magic, but it has no such stream. The status
    stays encrypted in both cases, and the reason says which one was found.
    """
    import doc_readers  # noqa: PLC0415 - doc_readers imports this module

    try:
        locked = doc_readers._file_contains(path, doc_readers._ENCRYPTION_INFO)
    except OSError:
        locked = False
    if locked:
        return ("the file is password protected: an encrypted Office package "
                "inside an OLE2 container")
    return ("the file is an OLE2 container and not a zip package. Office stores "
            "a password-protected file this way, but no encryption stream was "
            "found, so it can also be a legacy binary file saved under a new "
            "extension")


def _error_text(exc: BaseException, path: Path, limit: int = 200) -> str:
    """The exception type and message, short, with the folder path removed.

    A reason goes into the review table, so it names the file and never the
    folder it sits in. The same file then gives the same reason everywhere.
    """
    text = str(exc)
    # The longest form first, so a relative path does not cut the absolute one.
    for shown in sorted({str(path.absolute()), str(path)}, key=len, reverse=True):
        text = text.replace(shown, path.name)
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[: limit - 3] + "..."
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__
