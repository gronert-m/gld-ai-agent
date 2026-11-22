"""The document list of a harmonization session and the attach rule.

Added (2026-10-02, document access). Owner, 2026-10-01: "it shouldnt be
part of the payload, it should just have access to it, and make a decision
efficiently how it will send or pick up the information it needs", and "we
have to let the agent decide where to look not impose that it should look
for the questionnaire".

``document_set(survey, shared)`` gives the documents that the agents can
read (a DocumentSet):

* the files of Doc/Questionnaires, exactly as the payload manifest
  ``shared["questionnaires"]`` lists them (their ids, refs and hashes do
  not change);
* the files of Doc/Technical that label_fill_sources.fill_sources lists
  (the ids start with ``technical-``). A table that looks like a data
  export with respondent rows is left out unless the person answers yes to
  the one question of ``confirm_exports``;
* each DDI .xml codebook (root codeBook) of Doc/Questionnaires or
  Doc/Technical (owner addition, 2026-10-02: "If there are two codebooks, it
  should prioritize reading the xml over the pdf").

The list lives outside the payload revision: no payload file, no saved find
and no approval changes. The holder (``holder``) is the manifest that the
tools, the validators and the quote check read.

The attach rule. Every Doc/Questionnaires PDF is attached in full when the
survey has at least one such PDF and these PDFs total
session_limits.attach_max_pages() pages or fewer (25 by default). Otherwise
none is attached. A Doc/Technical file, a file that is not a PDF, and a PDF
made from a DDI codebook are never attached.

The facts of each document come from code and cost no request: the folder,
the kind, the pages, the doc-review type and readability, the bookmarks,
the first line of each page of a listed questionnaire PDF, the pages whose
text is missing or incomplete, and the sheets, rows and parts of a table.
No row text of a Doc/Technical file, and none of a flagged
Doc/Questionnaires table, goes into the facts.

The module writes no file. It makes no model call and no network call.
CHANGED (2026-10-08, doc hash once): progress.doc_folder_files, which
the module calls, saves the document hashes in
Work/harmonization/doc-hashes.json when that folder exists.
CHANGED (round 1): plan_view, technical_count and document_set with
save_hashes False (the resume scan) save no hashes, so the plan page and
--plan-only write no file before the yes.

CHANGED (2026-10-17, codebook map): when the payload lists no questionnaire
file, the variable blocks of the Doc/Technical codebooks go into
``block_maps`` (``codebook_maps``): the saved paid map of a PDF codebook,
and the free blocks of a Word codebook, which code builds in memory
(codebook_file_info). A survey with a questionnaire ignores codebook maps.
``codebook_rows`` gives the rows of the plan page and writes no file.

CHANGED (2026-11-16, PDF and Word only): an Excel, CSV or text codebook
gets no blocks. The agents read it with the file tools.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
from typing import Any, Callable, Iterable, Mapping

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness", HERE.parent / "varprofile"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import document_text  # noqa: E402
import questionnaire_log  # noqa: E402
import session_limits  # noqa: E402

QUESTIONNAIRES = "Questionnaires"
TECHNICAL = "Technical"
# The extensions of the Doc/Technical files that the list holds. They equal
# label_fill_sources.TECHNICAL_EXTENSIONS (a test keeps the two equal). The
# copy here keeps the plan page free of the payload modules.
TECHNICAL_EXTENSIONS = frozenset({
    ".pdf", ".xls", ".xlsx", ".xlsm", ".csv", ".txt", ".docx"})
WORKBOOK_EXTENSIONS = frozenset({".xls", ".xlsx", ".xlsm"})
DDI_EXTENSIONS = frozenset({".xml"})
# A PDF whose name starts with this, or whose text holds DDI_SHARE of the
# variable names of a DDI codebook, is made from that codebook.
DDI_PDF_PREFIX = "ddi-documentation"
DDI_SHARE = 0.8
SAME_AS = "{name} (read by code)"
# The facts of a table.
MAX_PART_ROWS = 50
FIRST_ROW_CHARS = 200
PART_LINE_CHARS = 80

# CHANGED (2026-10-02, document access): the words of prep's question
# (run_harmonization_prep.EXPORTS_QUESTION). Owner's label-fill decision 2:
# the data-export checks "do not hold a file silently. They become a flag
# and one question".
EXPORTS_QUESTION = ("These files look like data exports with respondent "
                    "rows: {names}. Include them? (y/n)")
EXPORT_NOTE = ("Doc/Technical/{name} looks like a data export ({detail}). "
               "The agents do not read it.")
UNREADABLE_NOTE = ("Doc/Technical/{name} cannot be read: {reason} The agents "
                   "do not read it.")
DDI_NOTE = ("Doc/{folder}/{name} cannot be read as a DDI codebook: {reason}. "
            "The agents do not read it.")
LISTING_NOTE = ("The files of Doc/Technical could not be listed ({reason}). "
                "The agents read the questionnaire files only.")
# The sentence that a saved find or extract adds when it cites a document
# that the list no longer holds.
TECHNICAL_GONE = ("It cites a file of Doc/Technical that changed, left the "
                  "folder, or was left out by your answer.")
DDI_GONE = "It cites a DDI codebook that changed or left the folder."


@dataclass(frozen=True)
class DocumentSet:
    """The documents of one survey for the harmonization agents.

    ``manifest`` is {"source", "documents", "files"}: shared["questionnaires"]
    plus the Doc/Technical and DDI entries. ``facts`` has one entry for each
    document. ``attached`` holds the ids of the Doc/Questionnaires PDFs that
    the attach rule attaches. ``notes`` are the flag lines of the run.
    ``flagged`` holds the refs of the Doc/Technical tables that look like
    data exports. ``questionnaire_ids`` are the ids of the payload manifest.
    ``ddi`` holds {"id", "path", "sha256", "ref"} of each DDI codebook.
    """

    manifest: dict
    facts: tuple[dict, ...]
    attached: frozenset[str]
    notes: tuple[str, ...] = ()
    flagged: tuple[str, ...] = ()
    questionnaire_ids: frozenset[str] = frozenset()
    ddi: tuple[dict, ...] = ()
    same_as: tuple[tuple[str, str], ...] = ()
    block_maps: dict[str, dict] = field(default_factory=dict)
    map_folder: Path | None = None

    @property
    def codebook_maps(self) -> dict[str, dict]:
        """The block maps of the codebooks (Added 2026-10-17, codebook map).
        Only a survey with no questionnaire file has them. The fill gets
        these maps; it gets no question map."""
        found = {}
        for identity, held in self.block_maps.items():
            reason = ((held or {}).get("reading") or {}).get("reason")
            if reason in ("codebook", "codebook_rows"):
                found[identity] = held
        return found

    @property
    def pdf_ids(self) -> tuple[str, ...]:
        return tuple(str(item["id"]) for item in self.manifest.get("documents") or [])

    @property
    def file_ids(self) -> tuple[str, ...]:
        return tuple(str(item["id"]) for item in self.manifest.get("files") or [])

    @property
    def listed_pdfs(self) -> tuple[str, ...]:
        """The PDFs that the session does not attach."""
        return tuple(item for item in self.pdf_ids if item not in self.attached)

    @property
    def new_document(self) -> bool:
        """True when the list holds a Doc/Questionnaires PDF that is not
        attached, or a document that the payload manifest does not list (a
        Doc/Technical file or a DDI codebook). A session with no new
        document keeps its opening and checks. Page tools remain available."""
        questionnaire_pdfs = [item for item in self.pdf_ids
                              if item in self.questionnaire_ids]
        return (any(item not in self.attached for item in questionnaire_pdfs)
                or any(item not in self.questionnaire_ids
                       for item in (*self.pdf_ids, *self.file_ids)))

    @property
    def attached_pages(self) -> int:
        return sum(int(item.get("pages") or 0)
                   for item in self.manifest.get("documents") or []
                   if item.get("id") in self.attached)

    def holder(self) -> dict:
        return {"questionnaires": self.manifest}

    def workbooks(self) -> tuple[str, ...]:
        return tuple(str(item["id"]) for item in self.manifest.get("files") or []
                     if PurePosixPath(str(item.get("ref"))).suffix.lower()
                     in WORKBOOK_EXTENSIONS)


# The process caches: the sets by their key, the facts of each document, the
# text of each PDF for the DDI check, the answer of the data-export question
# and the surveys whose notes were printed.
_SETS: dict[tuple[Any, ...], DocumentSet] = {}
_FACTS: dict[tuple[Any, ...], dict] = {}
_PDF_WORDS: dict[str, tuple[frozenset[str], str]] = {}
_INCLUDE: dict[str, tuple[str, ...]] = {}
_ASKED: set[str] = set()
_NOTED: set[str] = set()
# The doc-review entries of each survey, by sha256.
_REVIEWS: dict[str, dict[str, tuple[Any, Any]]] = {}


def clear_cache() -> None:
    """Forget every cached set, fact, text and answer (for the tests)."""
    for held in (_SETS, _FACTS, _PDF_WORDS, _INCLUDE, _REVIEWS):
        held.clear()
    _ASKED.clear()
    _NOTED.clear()


def _survey_key(survey: Path | str) -> str:
    return str(Path(survey).resolve())


def _session_error(text: str) -> Exception:
    from section_session import SectionSessionError  # noqa: PLC0415

    return SectionSessionError(text)


def _canonical_sha(value: Any) -> str:
    return hashlib.sha256(json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        default=str).encode("utf-8")).hexdigest()


def _folder_of(ref: str) -> str:
    """The Doc folder of a survey ref, such as Questionnaires."""
    parts = PurePosixPath(ref).parts
    for index, part in enumerate(parts[:-1]):
        if part.casefold() == "doc" and index + 1 < len(parts) - 1:
            return parts[index + 1]
    return ""


def _relative(path: Path, survey: Path) -> str:
    try:
        return path.resolve().relative_to(survey.resolve()).as_posix()
    except (OSError, ValueError):
        return path.name


def _digest(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for piece in iter(lambda: handle.read(1 << 20), b""):
            digest.update(piece)
            size += len(piece)
    return size, digest.hexdigest()


def _slug(text: str) -> str:
    held = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")
    return held or "document"


def _doc_files(survey: Path, folder: str, extensions: Iterable[str],
               save: bool = True) -> list[Path]:
    """The walk of progress.doc_folder_files. ``save`` False writes no
    saved document hashes (the plan page and the resume scan)."""
    import progress  # noqa: PLC0415

    try:
        return list(progress.doc_folder_files(survey, folder, extensions,
                                              save=save))
    except OSError:
        return []


# ---------------------------------------------------------------------------
# the DDI codebooks (section 17)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Codebooks:
    """The DDI codebooks of a survey and the notes of the XML files that do
    not parse."""

    found: tuple[dict, ...] = ()
    notes: tuple[str, ...] = ()


def _codebooks(survey: Path, save: bool = True) -> _Codebooks:
    """Each distinct DDI .xml of Doc/Questionnaires and Doc/Technical.
    ``save`` is the flag of _doc_files."""
    found: list[dict] = []
    notes: list[str] = []
    seen: set[str] = set()
    for folder in (QUESTIONNAIRES, TECHNICAL):
        for path in _doc_files(survey, folder, DDI_EXTENSIONS, save):
            try:
                size, sha = _digest(path)
            except OSError:
                continue
            if size < 1 or sha in seen:
                continue
            seen.add(sha)
            if questionnaire_log.is_ddi(path) is False:
                continue
            codebook, reason = questionnaire_log.read_codebook(path)
            if codebook is None:
                notes.append(DDI_NOTE.format(folder=folder, name=path.name,
                                             reason=reason))
                continue
            ref = _relative(path, survey)
            prefix = "technical" if folder == TECHNICAL else "ddi"
            found.append({
                "id": f"{prefix}-{_slug(path.name)}-{sha[:12]}", "ref": ref,
                "sha256": sha, "size": size, "path": path,
                "name": path.name,
                "names": frozenset(document_text.fold(name)
                                   for name in codebook.names()),
                "variables": len(codebook.variables),
            })
    return _Codebooks(tuple(found), tuple(notes))


def _pdf_words(path: Path, sha: str) -> frozenset[str]:
    """The folded words of the text of a PDF, cached by its sha256."""
    if sha not in _PDF_WORDS:
        try:
            from pypdf import PdfReader  # noqa: PLC0415

            text = " ".join((page.extract_text() or "")
                            for page in PdfReader(str(path)).pages)
        except Exception:  # noqa: BLE001 - no text means no copy by text
            text = ""
        folded = document_text.fold(text)
        _PDF_WORDS[sha] = (frozenset(re.findall(r"\w+", folded)), folded)
    return _PDF_WORDS[sha][0]


def _has_name(name: str, words: frozenset[str], sha: str) -> bool:
    if re.fullmatch(r"\w+", name):
        return name in words
    text = _PDF_WORDS.get(sha, (frozenset(), ""))[1]
    return re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text) is not None


def ddi_source(name: str, path: Path, sha: str,
               codebooks: Iterable[dict]) -> dict | None:
    """The DDI codebook that a PDF is made from, or None: its name starts
    with "ddi-documentation", or its text holds DDI_SHARE or more of the
    variable names of the codebook."""
    books = list(codebooks)
    if not books:
        return None
    if name.casefold().startswith(DDI_PDF_PREFIX):
        return books[0]
    words = _pdf_words(path, sha)
    for book in books:
        names = book["names"]
        if names and sum(_has_name(item, words, sha) for item in names) \
                >= DDI_SHARE * len(names):
            return book
    return None


# ---------------------------------------------------------------------------
# the plan page and the start question (no payload, no model module)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PlanView:
    """What the plan page and the start question say about the documents.

    ``attached`` holds the refs of the Doc/Questionnaires PDFs that each
    find attaches. ``listed`` is True when a questionnaire PDF is not
    attached. ``same_as`` maps the ref of a PDF made from a DDI codebook to
    its words. ``technical`` counts the distinct Doc/Technical files."""

    attached: frozenset[str] = frozenset()
    listed: bool = False
    same_as: Mapping[str, str] = field(default_factory=dict)
    technical: int = 0
    readings: Mapping[str, dict] = field(default_factory=dict)


# The sha256 of an empty file. technical_count leaves empty files out.
_EMPTY_SHA = hashlib.sha256(b"").hexdigest()


def technical_count(survey: Path | str) -> int:
    """The distinct files (by sha256) of Doc/Technical that the list can
    hold, empty files left out.

    CHANGED (2026-10-08, doc hash once, round 1): the sha256 of each file
    comes from the walk (progress.doc_folder_digests), which takes the
    saved document hashes of an unchanged file. Before, the count read each
    listed file in full again (_digest), and each command start counts
    three times: twice on the plan page and once after the yes
    (run_start.confirm_questionnaires). The walk writes no file here, so
    the plan page writes no file before the yes. A file that does not read
    and an empty file are left out, as before. Owner, 2026-10-08: "it
    should do this once per survey"."""
    import progress  # noqa: PLC0415

    try:
        pairs = progress.doc_folder_digests(Path(survey), TECHNICAL,
                                            TECHNICAL_EXTENSIONS, save=False)
    except OSError:
        return 0
    return len({sha for _path, sha in pairs
                if sha is not None and sha != _EMPTY_SHA})


def plan_view(survey: Path | str, held: Any) -> PlanView:
    """The attach rule on the questionnaire set ``held``
    (questionnaire_set.read_set). session_limits.attach_max_pages() raises
    ValueError for a bad GLD_ATTACH_MAX_PAGES."""
    survey = Path(survey)
    limit = session_limits.attach_max_pages()
    pdfs = [item for item in held.files if item.pdf and item.pages]
    # CHANGED (2026-10-08, doc hash once, round 1): the walk writes no
    # saved document hashes, so the plan page writes no file.
    books = _codebooks(survey, save=False).found
    same_as: dict[str, str] = {}
    for item in pdfs:
        book = ddi_source(item.name, item.path, item.sha256, books)
        if book is not None:
            same_as[item.ref] = SAME_AS.format(name=book["name"])
    counted = [item for item in pdfs if item.ref not in same_as]
    attached = frozenset(item.ref for item in counted) \
        if counted and sum(item.pages for item in counted) <= limit \
        else frozenset()
    readings = {item.ref: reading_info(survey, item.path, item.sha256) for item in counted}
    attached = frozenset(ref for ref in attached if not readings[ref].get("by_blocks")
                         and not readings[ref].get("force_pages"))
    return PlanView(attached=attached,
                    listed=any(item.ref not in attached for item in pdfs),
                    same_as=same_as, technical=technical_count(survey), readings=readings)


def _docmap(name: str) -> Any:
    """One module of Codes/docmap (docmap_blocks or docmap_mapper)."""
    module = str(HERE.parent / "docmap")
    if module not in sys.path:
        sys.path.insert(0, module)
    import importlib  # noqa: PLC0415

    return importlib.import_module(name)


def reading_info(survey: Path, path: Path, sha: str, *,
                 codebooks: bool = False) -> dict:
    """Reading facts only. A map is optional and never stops document access.

    CHANGED (2026-10-17, codebook map): a codebook map counts only with
    ``codebooks`` True, the document set of a survey with no questionnaire
    file. Otherwise it is no map, as before the codebook map."""
    try:
        docmap_blocks = _docmap("docmap_blocks")
        held = docmap_blocks.load_for(survey, sha)
        if docmap_blocks.is_codebook(held) and not codebooks:
            held = None
        reading = (held or {}).get("reading") or docmap_blocks.measure(path, sha)
        return {"reading": reading, "by_blocks": docmap_blocks.has_blocks(held),
                "mapped": docmap_blocks.question_count(held or {}), "held": held,
                # No new map means today's attach behavior, including old
                # page maps. A saved fallback explicitly asks for pages.
                "force_pages": bool((held or {}).get("reading")) and reading.get("mode") == "pages"}
    except Exception:
        return {}


def codebook_file_info(survey: Path, path: Path, sha: str) -> dict:
    """The reading of a codebook file that is not a PDF (Added 2026-10-17,
    codebook map): its free variable blocks (docmap_blocks.row_map), built
    in memory once per file. A file whose doc-check type is not a codebook
    type gets {}. The stored map is not needed, so a survey that passed
    readiness before this build gets the blocks too. Never raises.

    CHANGED (2026-11-16, PDF and Word only): only a Word file gets blocks.
    An Excel, CSV or text file gets {}, and the agents read it with the
    file tools."""
    try:
        docmap_blocks = _docmap("docmap_blocks")
        mapper = _docmap("docmap_mapper")
        if Path(path).suffix.lower() not in mapper.ROW_EXTENSIONS:
            return {}
        review = _review_of(Path(survey), sha) or (None, None)
        if not mapper.is_codebook_file(path, review[0]) or review[0] in mapper.MODEL_TYPES:
            return {}
        held = docmap_blocks.cached_row_map(Path(path), sha, doc_type=review[0])
        return {"reading": held.get("reading", {}), "held": held,
                "by_blocks": docmap_blocks.has_blocks(held),
                "mapped": docmap_blocks.question_count(held),
                "problem": (held.get("document") or {}).get("problem")}
    except Exception:  # noqa: BLE001 - a codebook never stops a session
        return {}


# The attributes of a Windows file that OneDrive keeps online only:
# FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS (0x400000) and FILE_ATTRIBUTE_OFFLINE
# (0x1000). os.stat gives st_file_attributes on Windows only.
ONLINE_ONLY_ATTRIBUTES = 0x400000 | 0x1000
ONLINE_ONLY_LINE = ("OneDrive keeps this file online only. In File Explorer, "
                    "right-click its folder and choose Always keep on this "
                    "device.")
UNREAD_DETAIL = "could not be read"


def _opens(path: Path) -> bool:
    """True when the first byte of the file reads."""
    try:
        with open(path, "rb") as handle:
            handle.read(1)
        return True
    except OSError:
        return False


_file_stat = os.stat


def online_only(path: Path) -> bool:
    """True when the attributes of the file say that OneDrive keeps it
    online only (Windows). False on any other system and on an error."""
    try:
        attributes = getattr(_file_stat(path), "st_file_attributes", 0) or 0
    except OSError:
        return False
    return bool(int(attributes) & ONLINE_ONLY_ATTRIBUTES)


@dataclass(frozen=True)
class CodebookRow:
    """One row of the plan page about a codebook of a survey with no
    questionnaire file (Added 2026-10-17, codebook map). ``flag`` paints the
    row yellow; ``notes`` are the dim lines under it."""

    name: str
    detail: str
    flag: bool = False
    notes: tuple[str, ...] = ()


def codebook_rows(survey: Path | str, *,
                  named: frozenset[str] = frozenset()) -> list[CodebookRow]:
    """The codebooks that the agents read by variable, and why a file is
    not read that way, for the plan page of a survey with no questionnaire
    file. It reads the files and the saved maps and writes no file.

    A Doc/Technical file is a codebook when its doc-check type is a
    codebook type or it has no type, and it is not the ReadMe of the survey
    (docmap_mapper.is_codebook_file). A file
    that does not read is named whatever its type, with the OneDrive line
    when its attributes say so.

    CHANGED (2026-10-20, one doc map row): ``named`` holds the sha256 of
    each PDF whose paid map the doc map line of the page names. Such a file
    shows its page count, with no 'no map' row and no 'map it' line, because
    the doc map line says that the run maps it first."""
    survey = Path(survey)
    import progress  # noqa: PLC0415

    try:
        mapper = _docmap("docmap_mapper")
        pairs = progress.doc_folder_digests(survey, TECHNICAL,
                                            TECHNICAL_EXTENSIONS, save=False)
    except Exception:  # noqa: BLE001 - the page shows no codebook row
        return []
    reviews = _reviews(survey)
    books = _codebooks(survey, save=False).found
    rows: list[CodebookRow] = []

    def unread(name: str, path: Path) -> CodebookRow:
        return CodebookRow("⚑ " + name, UNREAD_DETAIL, True,
                           (ONLINE_ONLY_LINE,) if online_only(path) else ())

    for path, sha in pairs:
        if sha == _EMPTY_SHA:
            continue
        try:
            row = _codebook_row(survey, path, sha, reviews, books, mapper, unread,
                                named)
        except Exception:  # noqa: BLE001 - the file is named, the page goes on
            row = unread(path.name, path)
        if row is not None:
            rows.append(row)
    return rows


def _codebook_row(survey: Path, path: Path, sha: str | None, reviews: Mapping,
                  books: Any, mapper: Any, unread: Callable,
                  named: frozenset[str] = frozenset()) -> "CodebookRow | None":
    """The plan page row of one Doc/Technical file, or None for a file that
    is no codebook (codebook_rows)."""
    import progress  # noqa: PLC0415

    name = path.name
    if sha is None:
        return unread(name, path)
    doc_type = (reviews.get(sha) or (None, None))[0]
    if not mapper.is_codebook_file(path, doc_type):
        return None
    if not _opens(path):
        # The saved hash of an unchanged file hides a file that does not
        # read now, for example a file that OneDrive keeps online only.
        return unread(name, path)
    if path.suffix.lower() != ".pdf":
        info = codebook_file_info(survey, path, sha)
        if info.get("problem"):
            return unread(name, path)
        # CHANGED (2026-10-20, codebook tabs): a codebook with no variable
        # column is a flag row with the flag of its map record as a dim
        # line. CHANGED (2026-11-16, PDF and Word only): an Excel, CSV or
        # text file gets no map (codebook_file_info gives {}), so it gets no
        # row.
        docmap_blocks = _docmap("docmap_blocks")
        held = info.get("held") or {}
        flag = docmap_blocks.no_column_flag(held)
        if info.get("by_blocks"):
            return CodebookRow(name, f"by variable   {info['mapped']:,} mapped")
        if info and flag:
            return CodebookRow("⚑ " + name, "no variable list found", True, (flag,))
        if info:
            return CodebookRow(name, "no variable list found: the agents read "
                                     "the whole file")
        return None
    book = ddi_source(name, path, sha, books)
    if book is not None:
        return CodebookRow(name, "same as " + SAME_AS.format(name=book["name"]))
    info = reading_info(survey, path, sha, codebooks=True)
    pages = int(((info.get("reading") or {}).get("measures") or {}).get("pages") or 0)
    held = info.get("held") or {}
    if not info or not pages:
        return unread(name, path)
    if info.get("by_blocks"):
        detail = (f"{progress.count(pages, 'page')}   by variable   "
                  f"{info['mapped']:,} mapped")
        if held.get("status") == "partial":
            detail += "; some pages whole"
        return CodebookRow(name, detail)
    if sha in named:
        # CHANGED (2026-10-20, one doc map row): the doc map line of the
        # page says that the run maps this file first.
        return CodebookRow(name, progress.count(pages, "page"))
    if any(item.get("code") == "fallback_pages" for item in held.get("flags") or []):
        return CodebookRow("⚑ " + name, "map failed: the agents read whole pages", True)
    return CodebookRow("⚑ " + name, "no map: the agents read whole pages", True,
                       (f'map it: python Codes\\docmap\\docmap.py "{survey}" --map',))


# ---------------------------------------------------------------------------
# the set
# ---------------------------------------------------------------------------


def _column_names(shared: Mapping[str, Any]) -> list[str]:
    columns = shared.get("columns")
    if not isinstance(columns, list):
        return []
    return [str(row.get("variable") or row.get("name") or "")
            for row in columns if isinstance(row, Mapping)]


def _questionnaire_holder(shared: Mapping[str, Any]) -> dict:
    held = shared.get("questionnaires")
    if not isinstance(held, Mapping):
        return {"source": "none", "documents": []}
    result = {"source": held.get("source", "none"),
              "documents": [dict(item) for item in held.get("documents") or []
                            if isinstance(item, Mapping)]}
    if held.get("files"):
        result["files"] = [dict(item) for item in held.get("files") or []
                           if isinstance(item, Mapping)]
    return result


def _technical_key(survey: Path, save: bool = True) -> tuple[Any, ...]:
    found = []
    for folder, extensions in ((TECHNICAL, TECHNICAL_EXTENSIONS | DDI_EXTENSIONS),
                               (QUESTIONNAIRES, DDI_EXTENSIONS)):
        for path in _doc_files(survey, folder, extensions, save):
            try:
                stat = path.stat()
            except OSError:
                continue
            found.append((_relative(path, survey), stat.st_size,
                          stat.st_mtime_ns))
    return tuple(sorted(found))


@dataclass(frozen=True)
class _Technical:
    documents: tuple[dict, ...] = ()
    files: tuple[dict, ...] = ()
    notes: tuple[str, ...] = ()
    flagged: tuple[str, ...] = ()
    flagged_questionnaires: frozenset[str] = frozenset()


def _technical(survey: Path, shared: Mapping[str, Any],
               include: tuple[str, ...], save: bool = True) -> _Technical:
    """The Doc/Technical part of fill_sources: the technical- records, the
    notes, the refs of the flagged Technical tables and of the flagged
    Doc/Questionnaires tables."""
    try:
        import label_fill_sources  # noqa: PLC0415

        sources = label_fill_sources.fill_sources(
            survey, _column_names(shared), with_readability=False,
            include=include, save_hashes=save)
    except Exception as error:  # noqa: BLE001 - one line, the run goes on
        return _Technical(notes=(LISTING_NOTE.format(
            reason=type(error).__name__),))
    documents = tuple(dict(item) for item in sources.manifest.get("documents") or []
                      if str(item.get("id", "")).startswith("technical-"))
    files = tuple(dict(item) for item in sources.manifest.get("files") or []
                  if str(item.get("id", "")).startswith("technical-"))
    notes: list[str] = []
    flagged: list[str] = []
    flagged_questionnaires: set[str] = set()
    for note in sources.flagged:
        if note.folder == label_fill_sources.TECHNICAL:
            flagged.append(note.ref)
            if note.ref not in sources.included:
                notes.append(EXPORT_NOTE.format(
                    name=PurePosixPath(note.ref).name, detail=note.detail))
        else:
            flagged_questionnaires.add(note.ref)
    for note in sources.not_listed:
        reason = note.detail if note.detail.endswith(".") else note.detail + "."
        notes.append(UNREADABLE_NOTE.format(name=PurePosixPath(note.ref).name,
                                            reason=reason))
    return _Technical(documents, files, tuple(notes), tuple(flagged),
                      frozenset(flagged_questionnaires))


def document_set(survey: Path | str, shared: Mapping[str, Any], *,
                 include: Iterable[str] | None = None,
                 save_hashes: bool = True) -> DocumentSet:
    """The documents of the survey for one payload (cached for the process).

    ``include`` holds the refs of the flagged Doc/Technical tables that the
    person included. None takes the answer of confirm_exports in this
    process (none when no question was asked). A bad GLD_ATTACH_MAX_PAGES
    raises SectionSessionError before any request.

    CHANGED (2026-10-08, doc hash once, round 1): ``save_hashes`` False
    (the resume scan of the plan page) uses the saved document hashes and
    writes no file. The set is the same."""
    try:
        limit = session_limits.attach_max_pages()
    except ValueError:
        raise _session_error(session_limits.ATTACH_ERROR) from None
    root = Path(survey).resolve()
    chosen = tuple(sorted(str(item) for item in (
        _INCLUDE.get(str(root), ()) if include is None else include)))
    base = _questionnaire_holder(shared)
    key = (str(root), _canonical_sha(base), _technical_key(root, save_hashes),
           limit, chosen, _canonical_sha(_column_names(shared)))
    # Maps can gain flags or be rebuilt during this process. Include their
    # small saved records in the set key; never retain an old attach choice.
    readings = {str(item["id"]): reading_info(root, root / item["ref"], item.get("sha256", ""))
                for item in base["documents"]}
    map_folder = _map_folder(root)
    try:
        map_stamp = map_folder.stat().st_mtime_ns if map_folder else 0
    except OSError:
        map_stamp = 0
    key = (*key, _canonical_sha(readings), map_stamp)
    if key in _SETS:
        return _SETS[key]
    technical = _technical(root, shared, chosen, save_hashes)
    books = _codebooks(root, save_hashes)
    questionnaire_ids = frozenset(
        str(item.get("id")) for item in [*base["documents"], *base.get("files", [])])
    known = {str(item.get("sha256")) for item in
             [*base["documents"], *base.get("files", []),
              *technical.documents, *technical.files]}
    ddi = []
    for book in books.found:
        if book["sha256"] in known:
            continue
        ddi.append(book)
    documents = [*base["documents"], *sorted(
        technical.documents, key=lambda item: str(item["ref"]).casefold())]
    # CHANGED (2026-10-17, codebook map): with no questionnaire file, the
    # codebook maps of Doc/Technical count, and a row codebook gets its
    # free variable blocks (codebook_file_info). A survey with a
    # questionnaire keeps the readings of before.
    bare = not base["documents"] and not base.get("files")
    for item in technical.documents:
        readings[str(item["id"])] = reading_info(root, root / item["ref"], item.get("sha256", ""),
                                                 codebooks=bare)
    for item in technical.files if bare else ():
        info = codebook_file_info(root, root / item["ref"], str(item.get("sha256", "")))
        if info.get("by_blocks"):
            readings[str(item["id"])] = info
    files = [*base.get("files", []), *sorted(
        [*technical.files,
         *({"id": book["id"], "ref": book["ref"], "sha256": book["sha256"],
            "size": book["size"]} for book in ddi)],
        key=lambda item: str(item["ref"]).casefold())]
    manifest: dict[str, Any] = {"source": base["source"], "documents": documents}
    if files:
        manifest["files"] = files
    # Which PDF is made from a DDI codebook.
    same_as: dict[str, str] = {}
    for item in documents if books.found else []:
        path = root / str(item.get("ref"))
        book = ddi_source(PurePosixPath(str(item.get("ref"))).name, path,
                          str(item.get("sha256")), books.found)
        if book is not None:
            same_as[str(item["id"])] = SAME_AS.format(name=book["name"])
    # The attach rule.
    counted = [item for item in base["documents"]
               if str(item.get("id")) not in same_as]
    attached = frozenset(str(item["id"]) for item in counted) \
        if counted and sum(int(item.get("pages") or 0) for item in counted) <= limit \
        else frozenset()
    attached = frozenset(identity for identity in attached
                         if not readings.get(identity, {}).get("by_blocks")
                         and not readings.get(identity, {}).get("force_pages"))
    facts = tuple(_facts(root, item, attached=str(item["id"]) in attached,
                         pdf=True, questionnaire=str(item["id"]) in questionnaire_ids,
                         same=same_as.get(str(item["id"])),
                         flagged=False)
                  for item in documents)
    ddi_ids = {book["id"]: book for book in ddi}
    facts += tuple(_facts(root, item, attached=False, pdf=False,
                          questionnaire=str(item["id"]) in questionnaire_ids,
                          same=None,
                          flagged=str(item["ref"]) in technical.flagged_questionnaires,
                          book=ddi_ids.get(str(item["id"])))
                   for item in files)
    result = DocumentSet(
        manifest=manifest, facts=facts, attached=attached,
        notes=(*technical.notes, *books.notes), flagged=technical.flagged,
        questionnaire_ids=questionnaire_ids,
        ddi=tuple({"id": book["id"], "path": book["path"],
                   "sha256": book["sha256"], "ref": book["ref"]} for book in ddi),
        same_as=tuple(sorted(same_as.items())),
        block_maps={identity: info["held"] for identity, info in readings.items()
                    if info.get("by_blocks")},
        map_folder=_map_folder(root))
    _SETS[key] = result
    return result


def _map_folder(survey: Path) -> Path | None:
    try:
        import docmap_store
        return docmap_store.folder_for(survey)
    except Exception:
        return None


def holder(survey: Path | str, shared: Mapping[str, Any]) -> dict:
    """{"questionnaires": the manifest of document_set}."""
    return document_set(survey, shared).holder()


# ---------------------------------------------------------------------------
# the facts (section 2.4)
# ---------------------------------------------------------------------------


def _reviews(survey: Path) -> dict[str, tuple[Any, Any]]:
    """{sha256: (document_type, readability_status)} from the doc-review
    audits of the survey, the newest audit first. The first entry of a hash
    wins; an entry with no hash is skipped."""
    try:
        import prep_paths  # noqa: PLC0415

        folder = prep_paths.work_folder(survey) / "harmonization-readiness" \
            / "docreview"
        logs = sorted(folder.glob("doc_actions_*.log"),
                      key=lambda path: path.stat().st_mtime, reverse=True)
    except Exception:  # noqa: BLE001 - no audit gives no type
        return {}
    found: dict[str, tuple[Any, Any]] = {}
    for log in logs:
        try:
            text = log.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        try:
            records = json.loads(text)
            records = records if isinstance(records, list) else [records]
        except ValueError:
            records = []
            for line in text.splitlines():
                try:
                    records.append(json.loads(line))
                except ValueError:
                    continue
        for record in records:
            if not isinstance(record, Mapping):
                continue
            sha = record.get("file_hash")
            if isinstance(sha, str) and sha and sha not in found:
                found[sha] = (record.get("document_type"),
                              record.get("readability_status"))
    return found


def _review_of(survey: Path, sha: str) -> tuple[Any, Any] | None:
    key = str(survey)
    if key not in _REVIEWS:
        _REVIEWS[key] = _reviews(survey)
    return _REVIEWS[key].get(sha)


def _pdf_facts(path: Path, *, attached: bool, questionnaire: bool,
               same: str | None, pages: int) -> dict:
    """bookmarks, page_map and image_pages of one PDF."""
    found: dict[str, Any] = {}
    if attached:
        return found
    try:
        from pypdf import PdfReader  # noqa: PLC0415

        reader = PdfReader(str(path))
    except Exception as error:  # noqa: BLE001 - the reason is the fact
        return {"reason": f"The PDF does not open ({type(error).__name__})."}
    found["bookmarks"] = document_text.bookmarks(reader)
    if questionnaire and same is None and pages <= session_limits.PAGE_MAP_MAX_PAGES:
        texts: list[str | None] = []
        image_pages: list[int] = []
        for number, page in enumerate(reader.pages, 1):
            try:
                text = page.extract_text() or ""
            except Exception:  # noqa: BLE001 - a page that fails has no text
                text = ""
            texts.append(text)
            if document_text.needs_image(page, text):
                image_pages.append(number)
        found["page_map"] = document_text.page_rows(texts)
        found["image_pages"] = image_pages
    return found


def _rows_facts(path: Path, *, show_rows: bool, book: dict | None) -> dict:
    """sheets, or rows and parts, of a file that is not a PDF."""
    import section_session  # noqa: PLC0415

    if book is not None:
        found = questionnaire_log.ddi_rows(path)
    else:
        import survey_tools  # noqa: PLC0415

        found = survey_tools.document_rows(path)
    if found.problem is not None:
        return {"reason": found.problem}
    rows = list(found.rows)
    if path.suffix.lower() in WORKBOOK_EXTENSIONS:
        sheets = []
        for name in dict.fromkeys(row.sheet for row in rows if row.sheet is not None):
            inside = [row for row in rows if row.sheet == name]
            parts, _where = section_session.split_parts(rows, name)
            entry: dict[str, Any] = {"name": name, "rows": len(inside),
                                     "parts": len(parts)}
            if show_rows and inside:
                entry["first_row"] = inside[0].line()[:FIRST_ROW_CHARS]
            sheets.append(entry)
        return {"sheets": sheets}
    parts, where = section_session.split_parts(rows, None)
    result: dict[str, Any] = {"rows": len(rows), "parts": len(parts)}
    if show_rows and rows:
        spans: dict[int, list[int]] = {}
        for index, number in where.items():
            spans.setdefault(number, []).append(index)
        part_rows = []
        for number in sorted(spans)[:MAX_PART_ROWS]:
            low, high = min(spans[number]), max(spans[number])
            part_rows.append({
                "part": number, "rows": f"{low + 1}-{high + 1}",
                "first": rows[low].line()[:PART_LINE_CHARS],
                "last": rows[high].line()[:PART_LINE_CHARS]})
        result["part_rows"] = part_rows
    return result


def _facts(survey: Path, item: Mapping[str, Any], *, attached: bool, pdf: bool,
           questionnaire: bool, same: str | None, flagged: bool,
           book: dict | None = None) -> dict:
    """The facts of one document, cached by its id and sha256."""
    document_id = str(item["id"])
    ref = str(item["ref"])
    sha = str(item.get("sha256"))
    key = (str(survey), document_id, sha, attached, pdf, questionnaire, same,
           flagged)
    if key in _FACTS:
        return dict(_FACTS[key])
    path = survey / ref
    suffix = PurePosixPath(ref).suffix.lower()
    kind = "pdf" if pdf else "ddi" if book is not None \
        else "workbook" if suffix in WORKBOOK_EXTENSIONS else "text"
    fact: dict[str, Any] = {
        "document_id": document_id, "file": PurePosixPath(ref).name,
        "folder": _folder_of(ref), "kind": kind, "attached": attached,
    }
    review = _review_of(survey, sha)
    if review is not None:
        if review[0] is not None:
            fact["type"] = review[0]
        if review[1] is not None:
            fact["readability"] = review[1]
    if pdf:
        fact["pages"] = int(item.get("pages") or 0)
        if same is not None:
            fact["same_as"] = same
        fact.update(_pdf_facts(path, attached=attached,
                               questionnaire=questionnaire, same=same,
                               pages=fact["pages"]))
    else:
        if book is not None:
            fact["variables"] = book["variables"]
            fact["read_by_code"] = ("Code read this codebook into the "
                                    "questionnaire log.")
        try:
            fact.update(_rows_facts(path, show_rows=questionnaire and not flagged,
                                    book=book))
        except Exception as error:  # noqa: BLE001 - the reason is the fact
            fact["reason"] = f"The file does not read ({type(error).__name__})."
    _FACTS[key] = fact
    return dict(fact)


# ---------------------------------------------------------------------------
# the question and the flag lines (sections 2.6 and 5.3)
# ---------------------------------------------------------------------------


def _yes_no(screen: Any, question: str) -> bool:
    """One y/n answer. An empty line asks again; the end of input, or any
    answer that is not a yes, is no.

    CHANGED (2026-10-17, later list): the question has the question color
    (theme.QUESTION_COLOR), and ui.is_yes reads the answer, as every yes
    question does (owner, 2026-10-15). It took only "y" and "yes", and it
    was bold."""
    import theme  # noqa: PLC0415 - Codes/readiness
    import ui  # noqa: PLC0415 - Codes/readiness

    while True:
        answer = screen.ask(question + " ", color=theme.QUESTION_COLOR)
        if answer is None:
            try:
                screen.end_prompt_line()
                screen.asking = False
            except Exception:  # noqa: BLE001 - a screen with no prompt line
                pass
            return False
        if answer.strip():
            return ui.is_yes(answer)


def confirm_exports(survey: Path | str, shared: Mapping[str, Any], screen: Any,
                    *, before_ask: Callable[[], None] | None = None
                    ) -> DocumentSet:
    """Ask once per process about the flagged Doc/Technical tables, then
    print the flag lines once. Returns the set with the answer.

    A yes lists the flagged tables for every agent. A no, or no person at
    the keyboard (the end of input), leaves them out. The answer is not
    saved, so a later run asks again."""
    key = _survey_key(survey)
    found = document_set(survey, shared, include=_INCLUDE.get(key, ()))
    if key not in _ASKED:
        _ASKED.add(key)
        if found.flagged:
            if before_ask is not None:
                before_ask()
            names = ", ".join(PurePosixPath(ref).name for ref in found.flagged)
            if _yes_no(screen, EXPORTS_QUESTION.format(names=names)):
                _INCLUDE[key] = tuple(found.flagged)
            found = document_set(survey, shared)
    if key not in _NOTED:
        _NOTED.add(key)
        for note in found.notes:
            screen.mark("flag", note, whole=True)
    return found


def gone_sentence(ids: Iterable[str]) -> str:
    """The sentence of a saved find or extract that cites a document that
    the list no longer holds: "" for a questionnaire id."""
    held = [str(item) for item in ids]
    if any(item.startswith("technical-") for item in held):
        return " " + TECHNICAL_GONE
    if any(item.startswith("ddi-") for item in held):
        return " " + DDI_GONE
    return ""


__all__ = [
    "CodebookRow", "DocumentSet", "EXPORTS_QUESTION", "PlanView",
    "TECHNICAL_EXTENSIONS", "clear_cache", "codebook_file_info",
    "codebook_rows", "confirm_exports", "ddi_source", "document_set",
    "gone_sentence", "holder", "online_only", "plan_view", "technical_count",
]
