"""The mapping agent: the free outline, then one paid map of each document.

Added (2026-10-06, document map). Owner, 2026-10-06: "maybe we should have
a step where we instead of reading and reading the document, we have a
schema that it populates and a description of what it is, what it contains
so the agent knows if it needs to go in there rather than waste time".
The design is document-map-DESIGN.md, with the changes of
document-map-CHALLENGE.md (the skeptic's minimum).

The documents (``documents_to_map``):

* every PDF of Doc/Questionnaires, and each PDF of Doc/Technical whose
  doc-check type is in MODEL_TYPES, get the free outline and the model map;
* a codebook, and a file of these folders that is not a PDF, get the free
  outline only (challenge point 12);
* a PDF made from a DDI codebook is left out (document_access.ddi_source).

The step (``prepare`` and ``run_map``):

1. Code builds the free outline of each document and saves it at once with
   status "outline_only". A valid map of the same file in another survey of
   the country folder is copied for free.
2. The small documents of one survey share one call, and each file gets its
   own map (challenge point 13). A call holds MAX_CALL_PAGES pages,
   MAX_CALL_CHARS characters and MAX_CALL_IMAGES image pages at most; a long
   document is cut into chunks (challenge point 8).
3. Each call group gets 1 call and up to REPAIRS repairs. The claim checks
   run inside the contract check of the adapter, so a repair message names
   each failed page and quote. A server error gets SERVER_RETRIES retry.
4. The stuck stop: a group stops after its 3 refused answers. The step stops
   after STOP_AFTER_GROUPS groups in a row stop, and at MAX_STEP_CALLS sends.
   Each accepted group is saved at once, and the reason of a stop is shown.
5. After the last repair, an answer that fits the schema is kept, and each
   claim that still fails its check is marked "refuted".

The consent box states the estimate of the input tokens and of the output
tokens (challenge point 3). All the numbers of the estimate are assumptions
(A): a run records the real numbers in receipts.jsonl.

No test makes a model call: the tests inject a scripted adapter.

CHANGED (2026-10-17, codebook map). Owner, 2026-10-17: "Can you also add a
doc map? So if there's no questionnaire, you can use create a doc map out of
the codebook." Only when Doc/Questionnaires holds no file
(``has_questionnaire``), a Doc/Technical file whose doc-check type is
"codebook", or that has no doc-check type, is a codebook
(``Document.codebook``):

* a PDF codebook gets variable blocks from the paid map, with the codebook
  prompt (prompts/codebook-blocks.md). The document is cut into chunks by
  the page limits of a call group, each chunk is one call with one answer
  attempt, and each accepted chunk is saved at once. The stuck stop counts a
  chunk whose answer cannot be read;
* a Word (.docx) codebook gets its variable blocks from code for free
  (docmap_blocks.row_map), with no call and no question.

A survey with a questionnaire keeps the rules above with no change.

CHANGED (2026-11-16, PDF and Word only). Owner rule: the doc map runs only
for PDF and Word files. An Excel, CSV or text file gets no outline and no
blocks. The agents read such a file with the file tools.

CHANGED (2026-11-16, the numbered list of the doc map). The person
chooses the documents of the paid map by number. ``offers`` gives one
numbered offer for each document of the paid map, with the calls and the
tokens of its map alone. ``select`` gives the plan of the chosen documents,
and run_map sends only their pages. The free outlines do not change.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "harmonization", CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import docmap_claims as claims  # noqa: E402
import docmap_outline as outline_module  # noqa: E402
import docmap_store as store  # noqa: E402
import docmap_topics as topics  # noqa: E402
import docmap_blocks as blocks  # noqa: E402

PROMPT_PATH = HERE / "prompts" / "document-map.md"
BLOCK_PROMPT_PATH = HERE / "prompts" / "document-blocks.md"
CODEBOOK_PROMPT_PATH = HERE / "prompts" / "codebook-blocks.md"
ANSWER_SCHEMA_PATH = HERE / "schemas" / "document_map_answer.schema.json"
MAP_SCHEMA_PATH = HERE / "schemas" / "document_map.schema.json"
SYSTEM_SENTENCE = (
    "You map the pages of survey documents and return exactly one JSON "
    "object that matches the given schema. Return ONLY the JSON object, no "
    "prose.")
KIND_MAP = "document_map"

QUESTIONNAIRES = "Questionnaires"
TECHNICAL = "Technical"
# The doc-check types of a Doc/Technical PDF that gets the model map.
MODEL_TYPES = frozenset({"questionnaire", "questionnaire_support",
                         "data_layout"})
# The doc-check types that get the free outline only.
OUTLINE_TYPES = frozenset({"codebook", "data_layout", "questionnaire",
                           "questionnaire_support"})
# The files other than a PDF that get the free outline and, as a codebook,
# the free blocks. CHANGED (2026-11-16, PDF and Word only): only a Word file.
ROW_EXTENSIONS = frozenset({".docx"})
# The files that make Doc/Questionnaires count as a questionnaire. This is
# the rule of the plan page (progress.QUESTIONNAIRE_EXTENSIONS), and it does
# not follow the map rule: an Excel questionnaire is still a questionnaire.
QUESTIONNAIRE_FILES = frozenset({".pdf", ".xls", ".xlsx", ".xlsm", ".csv",
                                 ".txt", ".docx"})
# CHANGED (2026-10-17, codebook map): the doc-check types of a Doc/Technical
# file that is a codebook when the survey has no questionnaire file. A file
# with no doc-check type is a codebook too.
CODEBOOK_TYPES = frozenset({"codebook"})

# The size of one call (A, design section 2.4 and challenge point 8).
MAX_CALL_PAGES = 40
MAX_CALL_CHARS = 60_000
MAX_CALL_IMAGES = 10
# The limits of the step (design section 2.5).
REPAIRS = 2
SERVER_RETRIES = 1
ANSWERS_PER_GROUP = 1 + REPAIRS
SENDS_PER_GROUP = ANSWERS_PER_GROUP * (1 + SERVER_RETRIES)
MAX_STEP_CALLS = 60
STOP_AFTER_GROUPS = 2
# The estimate (A). Each number is an assumption, and the box says so.
CHARS_PER_TOKEN = 4
PAGE_HEADER_TOKENS = 40
IMAGE_PAGE_TOKENS = 3_000
REPAIR_FACTOR = 1.5
OUTPUT_TOKENS_PER_CALL = 3_000
OUTPUT_TOKENS_PER_FILE = 1_000
# The output of a codebook chunk (A): about 5 variable entries a page and
# 30 output tokens a block. A chunk counts OUTPUT_TOKENS_PER_CALL at least.
CODEBOOK_OUTPUT_TOKENS_PER_PAGE = 150

CONSENT_TITLE = "map the documents"


# ---------------------------------------------------------------------------
# the prompt, the schema and the contract
# ---------------------------------------------------------------------------


def answer_schema() -> dict[str, Any]:
    return json.loads(ANSWER_SCHEMA_PATH.read_text(encoding="utf-8"))


def prompt_text(mode: str = "pages") -> str:
    """The prompt with the topic list. ``{{OUTPUT_SCHEMA}}`` and
    ``{{FILE_CONTEXT}}`` stay: the adapter fills them. ``mode`` is "pages",
    "blocks" or "codebook" (CHANGED 2026-10-17, codebook map)."""
    path = (BLOCK_PROMPT_PATH if mode == "blocks"
            else CODEBOOK_PROMPT_PATH if mode == "codebook" else PROMPT_PATH)
    return path.read_text(encoding="utf-8").replace(
        "{{TOPICS}}", topics.prompt_lines())


def prompt_sha256() -> str:
    """The hash of what decides a map: the system sentence, the prompt, the
    topic list and the answer schema."""
    digest = hashlib.sha256()
    for piece in (SYSTEM_SENTENCE, prompt_text(),
                  ANSWER_SCHEMA_PATH.read_text(encoding="utf-8")):
        digest.update(piece.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def schema_errors(obj: Any) -> list[str]:
    """The schema errors of one answer, or []."""
    from jsonschema import Draft202012Validator  # noqa: PLC0415

    found = []
    for error in Draft202012Validator(answer_schema()).iter_errors(obj):
        where = "/".join(str(part) for part in error.absolute_path) or "the answer"
        found.append(f"{where}: {error.message[:160]}")
    return found[:claims.MAX_ERRORS]


def block_prompt_sha256() -> str:
    return hashlib.sha256((prompt_sha256() + prompt_text("blocks")).encode("utf-8")).hexdigest()


def codebook_prompt_sha256() -> str:
    """The hash that makes a codebook map valid (Added 2026-10-17). The
    page and question hashes do not change with it."""
    return hashlib.sha256((prompt_sha256() + prompt_text("codebook")).encode("utf-8")).hexdigest()


def _prompt_mode(document: "Document") -> str:
    """The prompt of a document: "codebook", or its reading mode."""
    return "codebook" if document.codebook else document.reading.get("mode", "pages")


class ClaimError(ValueError):
    """The answer fits the schema, but a page or a quote failed its check."""


class MapContracts:
    """The two contract hooks that the adapter reads. ``parts`` are the
    parts of the call in flight, so the check knows its pages and texts."""

    def __init__(self) -> None:
        self.raw = {"ai_classifier_schema": answer_schema()}
        self.parts: list[claims.Part] = []
        self.mode = "pages"

    def validate_classifier_output(self, obj: Any) -> None:
        if self.mode == "blocks":
            # A block is a pointer. Parse it once after the call, then use
            # pages if it cannot be read. Never spend a repair on boundaries.
            return
        problems = schema_errors(obj)
        if problems:
            raise ValueError("The answer does not fit the schema:\n- "
                             + "\n- ".join(problems))
        errors, _ = claims.check_answer(obj, self.parts)
        if errors:
            raise ClaimError("Code checked each page and each quote. Fix "
                             "each of these faults:\n- " + "\n- ".join(errors))


# ---------------------------------------------------------------------------
# the documents
# ---------------------------------------------------------------------------


@dataclass
class Document:
    """One document of the survey for the map."""

    path: Path
    sha256: str
    folder: str
    doc_type: str | None
    model: bool
    kind: str = "pdf"
    pages: outline_module.Pages | None = None
    reading: dict[str, Any] = field(default_factory=dict)
    # CHANGED (2026-10-17, codebook map): a codebook of a survey with no
    # questionnaire file. It is read by variable blocks.
    codebook: bool = False

    @property
    def file(self) -> str:
        return self.path.name


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for piece in iter(lambda: handle.read(1 << 20), b""):
            digest.update(piece)
    return digest.hexdigest()


def _doc_files(survey: Path, folder: str, extensions: frozenset[str],
               save: bool = True) -> list[Path]:
    """The files of one Doc folder. ``save`` False writes no saved
    document hashes (CHANGED 2026-10-17, doc map before the find: the
    preview of the plan page writes no file)."""
    import progress  # noqa: PLC0415

    try:
        return list(progress.doc_folder_files(survey, folder, extensions,
                                              save=save))
    except OSError:
        return []


def _reviews(survey: Path) -> dict[str, tuple[Any, Any]]:
    """{sha256: (doc-check type, readability)} of the doc-check logs."""
    try:
        import document_access  # noqa: PLC0415

        return document_access._reviews(survey)
    except Exception:  # noqa: BLE001 - no record gives no type
        return {}


def _codebooks(survey: Path, save: bool = True) -> tuple[Any, ...]:
    """The DDI codebooks of the survey (document_access), or ()."""
    try:
        import document_access  # noqa: PLC0415

        return tuple(document_access._codebooks(survey, save).found)
    except Exception:  # noqa: BLE001 - no codebook
        return ()


def _ddi_made(books: tuple[Any, ...], path: Path, sha: str) -> bool:
    """True when the PDF is made from one of the DDI codebooks ``books``."""
    if not books:
        return False
    try:
        import document_access  # noqa: PLC0415

        return document_access.ddi_source(path.name, path, sha,
                                          books) is not None
    except Exception:  # noqa: BLE001 - no codebook, no copy
        return False


def has_questionnaire(survey: Path | str, *, save: bool = True) -> bool:
    """True when Doc/Questionnaires holds a file: a PDF, or another file of
    QUESTIONNAIRE_EXTENSIONS that is not empty. The rule is the one of the
    plan page (questionnaire_set.read_set). A file that cannot be measured
    counts, so a doubt keeps the rules of a survey with a questionnaire
    (Added 2026-10-17, codebook map)."""
    for path in _doc_files(Path(survey), QUESTIONNAIRES, QUESTIONNAIRE_FILES,
                           save):
        if path.suffix.lower() == ".pdf":
            return True
        try:
            if path.stat().st_size > 0:
                return True
        except OSError:
            return True
    return False


def is_codebook_type(doc_type: Any) -> bool:
    """True for the doc-check type of a codebook, or for no type."""
    return doc_type is None or doc_type in CODEBOOK_TYPES


def is_codebook_file(path: Path | str, doc_type: Any) -> bool:
    """True for a Doc/Technical file that can be a codebook: a codebook
    type or no type, and not the ReadMe of the survey
    (survey_tools.PROTECTED_FILENAME), which says where the data is from."""
    try:
        import survey_tools  # noqa: PLC0415

        readme = str(survey_tools.PROTECTED_FILENAME).casefold()
    except Exception:  # noqa: BLE001 - the name of the convention
        readme = "where is this data from - readme.txt"
    return is_codebook_type(doc_type) and Path(path).name.casefold() != readme


def documents_to_map(survey: Path | str, *, save: bool = True) -> list[Document]:
    """The documents of the map, in the order Questionnaires then Technical,
    each file once (by sha256). See the module note for the tiers. ``save``
    False writes no saved document hashes (CHANGED 2026-10-17, doc map
    before the find).

    CHANGED (2026-10-17, codebook map): with no questionnaire file, a
    Doc/Technical codebook, or a file with no doc-check type, is a codebook
    (a PDF for the paid map, another file for the free blocks). The other
    types keep their rule.

    CHANGED (2026-11-16, PDF and Word only): the list holds PDF and Word
    files only (ROW_EXTENSIONS)."""
    survey = Path(survey)
    reviews = _reviews(survey)
    books = _codebooks(survey, save)
    held_bare: list[bool] = []

    def bare() -> bool:
        # Measured once, and only when a Doc/Technical file could be a
        # codebook, so a survey with a questionnaire walks no folder more.
        if not held_bare:
            held_bare.append(not has_questionnaire(survey, save=save))
        return held_bare[0]

    found: list[Document] = []
    seen: set[str] = set()
    for folder in (QUESTIONNAIRES, TECHNICAL):
        for path in _doc_files(survey, folder, frozenset({".pdf"}) | ROW_EXTENSIONS,
                               save):
            try:
                if path.stat().st_size < 1:
                    continue
                sha = _digest(path)
            except OSError:
                continue
            if sha in seen:
                continue
            doc_type = (reviews.get(sha) or (None, None))[0]
            pdf = path.suffix.lower() == ".pdf"
            codebook = False
            if folder == QUESTIONNAIRES:
                model = pdf
            elif doc_type not in MODEL_TYPES and is_codebook_file(path, doc_type) and bare():
                codebook = True
                model = pdf
            else:
                if doc_type not in OUTLINE_TYPES:
                    continue
                model = pdf and doc_type in MODEL_TYPES
            if pdf and _ddi_made(books, path, sha):
                continue
            seen.add(sha)
            kind = "pdf" if pdf else "text"
            found.append(Document(path=path, sha256=sha, folder=folder,
                                  doc_type=doc_type, model=model, kind=kind,
                                  codebook=codebook))
    return found


def outline_record(document: Document) -> dict[str, Any]:
    """The outline-only map of one document (free)."""
    problem = ""
    if document.kind == "pdf":
        if document.pages is None:
            document.pages = outline_module.read_pages(document.path)
        pages = document.pages
        problem = pages.problem
        held_outline = outline_module.pdf_outline(pages)
        total = len(pages.texts)
    else:
        held_outline, problem = outline_module.rows_outline(document.path)
        total = 0
    record: dict[str, Any] = {
        "schema_version": store.SCHEMA_VERSION,
        "status": store.OUTLINE_ONLY,
        "document": {"sha256": document.sha256, "file": document.file,
                     "folder": document.folder, "kind": document.kind,
                     "pages": total, "doc_type": document.doc_type},
        "outline": held_outline,
        "features": (claims.features(held_outline, total)
                     if document.kind == "pdf" and total else {}),
        "receipt": {"mapped_at": store.now(), "calls": 0},
    }
    if problem:
        record["document"]["problem"] = problem
    if document.kind == "pdf":
        document.reading = blocks.decide(document.pages)
        if document.codebook:
            # CHANGED (2026-10-17, codebook map): a codebook that reads is
            # always read by variable blocks, whatever its density. One
            # that does not read keeps pages, with the codebook reason.
            mode = "blocks" if not problem and total else document.reading["mode"]
            document.reading = {**document.reading, "mode": mode,
                                "reason": blocks.CODEBOOK}
        record["reading"] = document.reading
        record["flags"] = []
        for page in document.reading["measures"]["scan_pages"]:
            blocks.flag(record, "scan_page", page=page)
    return record


# ---------------------------------------------------------------------------
# the plan: outlines, copies, and the call groups
# ---------------------------------------------------------------------------


@dataclass
class Chunk:
    """The pages of one document that one call sends."""

    document: Document
    pages: list[int]
    chars: int
    images: int


@dataclass
class Plan:
    """What the step knows before it asks."""

    survey: Path
    folder: Path
    documents: list[Document] = field(default_factory=list)
    ready: list[str] = field(default_factory=list)
    copied: list[str] = field(default_factory=list)
    outlined: list[str] = field(default_factory=list)
    to_map: list[Document] = field(default_factory=list)
    groups: list[list[Chunk]] = field(default_factory=list)
    # CHANGED (2026-10-17, codebook map): the row codebooks that got their
    # variable blocks from code for free.
    coded: list[str] = field(default_factory=list)

    @property
    def pages(self) -> int:
        return sum(len(chunk.pages) for group in self.groups for chunk in group)

    @property
    def max_calls(self) -> int:
        return min(MAX_STEP_CALLS, sum(1 if group[0].document.reading.get("mode") == "blocks"
                                      else ANSWERS_PER_GROUP for group in self.groups))


def _clean(text: str) -> str:
    """The page text with each run of spaces as one space and no blank
    line. The quote check folds spaces, so this changes no check."""
    return "\n".join(" ".join(line.split()) for line in str(text or "").splitlines()
                     if line.strip())


def _left_pages(held: dict[str, Any] | None, total: int) -> list[int]:
    """The pages that no accepted part of a stored map covers."""
    done: set[int] = set()
    for part in (held or {}).get("parts") or []:
        done.update(int(page) for page in part.get("pages") or [])
    return [page for page in range(1, total + 1) if page not in done]


def _chunks(document: Document, pages: list[int]) -> list[Chunk]:
    texts = document.pages.texts if document.pages else []
    images = set(document.pages.image_pages if document.pages else [])
    if document.reading.get("mode") == "blocks" and not document.codebook:
        return [Chunk(document, pages, sum(len(texts[p - 1]) for p in pages),
                      len(images & set(pages)))]
    found: list[Chunk] = []
    current: list[int] = []
    chars = count = 0
    for page in pages:
        text = texts[page - 1] if page - 1 < len(texts) else ""
        # CHANGED (2026-10-17, codebook map): a codebook is cut by the
        # same limits, and its pages go with numbered lines ("12: "), so
        # its size counts the raw text and the numbers.
        size = (len(text) + 6 * len(text.splitlines()) if document.codebook
                else len(_clean(text)))
        image = 1 if page in images else 0
        if current and (len(current) + 1 > MAX_CALL_PAGES
                        or chars + size > MAX_CALL_CHARS
                        or count + image > MAX_CALL_IMAGES):
            found.append(Chunk(document, current, chars, count))
            current, chars, count = [], 0, 0
        current.append(page)
        chars += size
        count += image
    if current:
        found.append(Chunk(document, current, chars, count))
    return found


def _groups(chunks: list[Chunk]) -> list[list[Chunk]]:
    """Pack the chunks into calls, in order, under the call limits."""
    groups: list[list[Chunk]] = []
    current: list[Chunk] = []
    pages = chars = images = 0
    for chunk in chunks:
        if chunk.document.reading.get("mode") == "blocks":
            if current:
                groups.append(current)
                current, pages, chars, images = [], 0, 0, 0
            groups.append([chunk])
            continue
        if current and (pages + len(chunk.pages) > MAX_CALL_PAGES
                        or chars + chunk.chars > MAX_CALL_CHARS
                        or images + chunk.images > MAX_CALL_IMAGES):
            groups.append(current)
            current, pages, chars, images = [], 0, 0, 0
        current.append(chunk)
        pages += len(chunk.pages)
        chars += chunk.chars
        images += chunk.images
    if current:
        groups.append(current)
    return groups


def prepare(survey: Path | str, *, folder: Path | str | None = None,
            documents: list[Document] | None = None,
            copy_from_siblings: bool = True, save: bool = True) -> Plan:
    """Build and save the free outlines, copy the maps of the same files
    from the other surveys, and plan the call groups. No model call.

    CHANGED (2026-10-17, doc map before the find): ``save`` False gives the
    same plan and writes no file: no outline, no copy, no free block map
    and no saved document hash. The plan page of the harmonization run
    reads the plan this way before its yes (harmonization/doc_map_step)."""
    survey = Path(survey)
    folder = Path(folder) if folder is not None else store.folder_for(survey)
    plan = Plan(survey=survey, folder=folder,
                documents=list(documents if documents is not None
                               else documents_to_map(survey, save=save)))
    current = prompt_sha256()
    chunks: list[Chunk] = []
    for document in plan.documents:
        held = store.load(folder, document.sha256)
        if document.codebook and document.kind != "pdf":
            # CHANGED (2026-10-17, codebook map): the free variable blocks
            # of a row codebook. Code builds them with no call; an unchanged
            # map is not written again.
            record = blocks.row_map(document.path, document.sha256,
                                    folder=document.folder, doc_type=document.doc_type)
            document.reading = record["reading"]
            # CHANGED (2026-10-20, codebook tabs): the flags count too, so
            # the saved record gets the flag of a file with no variable
            # column.
            same = held is not None and store.is_valid(held, current) and all(
                held.get(key) == record.get(key)
                for key in ("status", "blocks", "reading", "flags"))
            if not same:
                if save:
                    store.save(folder, record)
                plan.outlined.append(document.file)
            if record["status"] == store.MAPPED:
                plan.coded.append(document.file)
            continue
        if held:
            document.reading = held.get("reading", {"mode": "pages", "measures": {
                "pages": held.get("document", {}).get("pages", 0)}})
        if document.model and held is not None \
                and held.get("status") == store.MAPPED \
                and store.is_valid(held, current):
            plan.ready.append(document.file)
            continue
        if document.model and copy_from_siblings and not (
                held is not None and held.get("status") == store.PARTIAL
                and store.is_valid(held, current)):
            found = store.find_elsewhere(survey, document.sha256, current)
            if found is not None:
                copy, source = found
                copy = json.loads(json.dumps(copy))
                copy["document"]["file"] = document.file
                copy["document"]["folder"] = document.folder
                copy.setdefault("receipt", {})["copied_from"] = str(source)
                if save:
                    store.save(folder, copy)
                document.reading = copy.get("reading", {"mode": "pages", "measures": {
                    "pages": copy.get("document", {}).get("pages", 0)}})
                if copy.get("status") == store.MAPPED:
                    plan.copied.append(document.file)
                    continue
                held = copy
        record = outline_record(document)
        stale_model = (held is not None and not store.is_valid(held, current)
                       and held.get("status") in store.MODEL_STATUSES)
        if held is None or (not store.is_valid(held, current)
                            and not stale_model):
            # No map, or a stale outline: the free outline is saved at once.
            # A stale model map stays until a new part is accepted
            # (_save_part), so a "no" loses nothing that was paid for.
            if save:
                store.save(folder, record)
            plan.outlined.append(document.file)
            held = None
        elif stale_model or held.get("status") == store.OUTLINE_ONLY:
            if not stale_model and held.get("reading", {}).get("reason") != "fallback":
                # A free setting change can change how an outline is read.
                # Keep a failed paid map in pages mode until a new map works.
                if save:
                    store.save(folder, record)
            held = None
        if document.reading.get("mode") == "attach":
            continue
        if not document.model or record["document"].get("problem") \
                or not record["document"]["pages"]:
            continue
        left = _left_pages(held, record["document"]["pages"])
        if not left:
            plan.ready.append(document.file)
            continue
        plan.to_map.append(document)
        chunks.extend(_chunks(document, left))
    plan.groups = _groups(chunks)
    return plan


# ---------------------------------------------------------------------------
# the estimate and the box
# ---------------------------------------------------------------------------


def _prompt_tokens(mode: str = "pages") -> int:
    schema = json.dumps(answer_schema(), sort_keys=True, indent=2)
    text = prompt_text(mode).replace("{{OUTPUT_SCHEMA}}", schema)
    return len(SYSTEM_SENTENCE + text) // CHARS_PER_TOKEN


def estimate(plan: Plan) -> tuple[int, int]:
    """(input tokens, output tokens) of the plan, repairs included (A)."""
    tokens_in = tokens_out = 0
    for group in plan.groups:
        prompt = _prompt_tokens(_prompt_mode(group[0].document))
        sent = prompt + sum(chunk.chars // CHARS_PER_TOKEN
                            + PAGE_HEADER_TOKENS * len(chunk.pages)
                            + IMAGE_PAGE_TOKENS * chunk.images
                            for chunk in group)
        by_blocks = group[0].document.reading.get("mode") == "blocks"
        factor = 1 if by_blocks else REPAIR_FACTOR
        tokens_in += int(sent * factor)
        if group[0].document.codebook:
            # CHANGED (2026-10-17, codebook map): one block a variable entry.
            pages = sum(len(chunk.pages) for chunk in group)
            tokens_out += max(OUTPUT_TOKENS_PER_CALL,
                              CODEBOOK_OUTPUT_TOKENS_PER_PAGE * pages)
            continue
        tokens_out += int((OUTPUT_TOKENS_PER_CALL + (0 if by_blocks else OUTPUT_TOKENS_PER_FILE * len(group))) * factor)
    return tokens_in, tokens_out


def _count(number: int, word: str) -> str:
    return f"{number:,} {word}" + ("" if number == 1 else "s")


# ---------------------------------------------------------------------------
# the list of the paid map: one numbered offer for each document
# ---------------------------------------------------------------------------


@dataclass
class Offer:
    """One document of the paid map, with the cost of its map alone."""

    number: int
    document: Document
    pages: int
    calls: int
    tokens_in: int
    tokens_out: int

    @property
    def file(self) -> str:
        return self.document.file

    @property
    def tokens(self) -> int:
        return self.tokens_in + self.tokens_out


def select(plan: Plan, documents: list[Document]) -> Plan:
    """The plan of the paid map for ``documents`` only.

    Added (2026-11-16, the numbered list of the doc map). Owner, 2026-11-16:
    "i want to select from the list of proposed codebooks and questionnaire
    what to create a doc map out of, so like i say 1 2... etc". The new plan
    keeps the documents, the ready maps, the copies and the outlines of
    ``plan``, so summary_line still counts every document. Only the
    documents to map and the call groups change: the chunks of the chosen
    documents are packed into calls again, so a document that the person
    did not choose is never sent."""
    keep = {document.sha256 for document in documents}
    chunks = [chunk for group in plan.groups for chunk in group
              if chunk.document.sha256 in keep]
    return Plan(survey=plan.survey, folder=plan.folder,
                documents=list(plan.documents), ready=list(plan.ready),
                copied=list(plan.copied), outlined=list(plan.outlined),
                to_map=[document for document in plan.to_map
                        if document.sha256 in keep],
                groups=_groups(chunks), coded=list(plan.coded))


def offers(plan: Plan) -> list[Offer]:
    """One numbered offer for each document of the paid map, in the order
    of the plan. The calls and the tokens of an offer are those of the map
    of that document alone (select and estimate). Only a PDF gets a paid
    map, so each offer is a PDF."""
    found: list[Offer] = []
    for number, document in enumerate(plan.to_map, 1):
        alone = select(plan, [document])
        tokens_in, tokens_out = estimate(alone)
        found.append(Offer(number=number, document=document, pages=alone.pages,
                           calls=alone.max_calls, tokens_in=tokens_in,
                           tokens_out=tokens_out))
    return found


def consent_lines(plan: Plan) -> list[str]:
    """The lines of the billable box (design section 2.6, with the output
    cost of challenge point 3)."""
    tokens_in, tokens_out = estimate(plan)
    groups = len(plan.groups)
    # The box of the vertical screen shows three lines (blocks.Blocks.box).
    documents = len(plan.to_map)
    if plan.groups and all(group[0].document.codebook for group in plan.groups):
        # CHANGED (2026-10-17, codebook map): the box of a codebook map.
        calls = " once and" if groups == 1 else f" once, in {groups:,} calls, and"
        return [f"The model reads {_count(plan.pages, 'page')}{calls} marks "
                "each variable.",
                f"About {tokens_in:,} input and {tokens_out:,} output tokens (estimated).",
                "If the map cannot be read, the agents read whole pages."]
    if plan.groups and all(group[0].document.reading.get("mode") == "blocks" for group in plan.groups):
        return [f"The model reads {_count(plan.pages, 'page')} once and marks each question.",
                f"About {tokens_in:,} input and {tokens_out:,} output tokens (estimated).",
                "If the map cannot be read, the agents read whole pages."]
    return [
        f"{_count(documents, 'document')} ({_count(plan.pages, 'page')}) "
        f"{'has' if documents == 1 else 'have'} no map. The model reads each "
        "page one time and writes where the questions of each section are.",
        f"It makes 1 to {ANSWERS_PER_GROUP} model calls for each of the "
        f"{_count(groups, 'call group')}, {plan.max_calls:,} at most: about "
        f"{tokens_in:,} input tokens and {tokens_out:,} output tokens (an "
        "estimate, not a measurement).",
        "A map is kept by file hash, so the same file in another survey "
        "costs nothing.",
    ]


# ---------------------------------------------------------------------------
# the call
# ---------------------------------------------------------------------------


def _labels(group: list[Chunk]) -> list[str]:
    """The file name that the model sees for each chunk. Two files with one
    name in one call get a number."""
    labels: list[str] = []
    used: dict[str, int] = {}
    for chunk in group:
        name = chunk.document.file
        used[name] = used.get(name, 0) + 1
        clash = sum(1 for other in group if other.document.file == name
                    and other.document.sha256 != chunk.document.sha256)
        labels.append(name if not clash or used[name] == 1
                      else f"{name} ({used[name]})")
    return labels


def _page_pdf(path: Path, page: int) -> str:
    from pypdf import PdfReader, PdfWriter  # noqa: PLC0415

    writer = PdfWriter()
    writer.add_page(PdfReader(str(path)).pages[page - 1])
    buffer = io.BytesIO()
    writer.write(buffer)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def build_packet(survey_id: str, group: list[Chunk], *,
                 with_images: bool = True) -> tuple[dict[str, Any], list[claims.Part]]:
    """The packet of one call and the parts that its check uses."""
    labels = _labels(group)
    lines: list[str] = []
    images: list[dict[str, Any]] = []
    parts: list[claims.Part] = []
    seen: dict[str, str] = {}
    notes: list[str] = []
    for number, (chunk, label) in enumerate(zip(group, labels), 1):
        document = chunk.document
        texts = document.pages.texts if document.pages else []
        image_pages = set(document.pages.image_pages if document.pages else [])
        total = len(texts)
        first, last = chunk.pages[0], chunk.pages[-1]
        notes.append(f"{label}: pages {first}-{last} of its {total} pages")
        lines.append(f"[file {label} | {total} pages | this message holds "
                     f"pages {first}-{last}]")
        for page in chunk.pages:
            text = texts[page - 1] if page - 1 < total else ""
            if page in image_pages:
                name = f"f{number}-page-{page:03d}.pdf"
                numbered = document.reading.get("mode") == "blocks" and blocks.usable_text(text)
                lines.append(f"[page {page}] " + ("numbered text below; " if numbered else "no text layer: ")
                             + f"attached as {name}")
                if numbered:
                    lines.extend(f"{i}: {line}" for i, line in enumerate(text.splitlines(), 1))
                if with_images:
                    images.append({"name": name,
                                   "base64": _page_pdf(document.path, page)})
                continue
            if document.reading.get("mode") == "blocks":
                lines.append(f"[page {page} | {len(text.splitlines())} lines]")
                lines.extend(f"{i}: {line}" for i, line in enumerate(text.splitlines(), 1))
                continue
            held = outline_module.text_hash(text)
            if held is not None and held in seen:
                lines.append(f"[page {page}] same text as {seen[held]}")
                continue
            if held is not None:
                seen[held] = f"{label} page {page}"
            lines.append(f"[page {page}]")
            lines.append(_clean(text))
        parts.append(claims.Part(label=label, sha256=document.sha256,
                                 total=total, pages=list(chunk.pages),
                                 texts=list(texts),
                                 image_pages=sorted(image_pages)))
    packet = {
        "current_file_name": ", ".join(labels),
        "extension": ".pdf",
        "payload_kind": KIND_MAP,
        "survey_identifier": survey_id,
        "survey_identifier_determined": True,
        "total_pages": sum(len(chunk.pages) for chunk in group),
        "page_selection": [],
        "notes": notes,
        "text": "\n".join(lines),
        "images": images,
        "buildable": True,
    }
    return packet, parts


_ADAPTER_CLASS = None


def gateway_adapter_class():
    """The gateway adapter subclass that sends a map packet: the page texts
    as one text part, and each image page as a one-page PDF. Built on first
    use, so the tests, which inject a fake, never import the SDK."""
    global _ADAPTER_CLASS
    if _ADAPTER_CLASS is not None:
        return _ADAPTER_CLASS
    docreview = str(CODES / "docreview")
    if docreview not in sys.path:
        sys.path.insert(0, docreview)
    import gateway_adapter  # noqa: PLC0415
    from model_adapter import ModelCallError  # noqa: PLC0415

    class GatewayMapAdapter(gateway_adapter.GatewayAdapter):
        def build_document_input(self, packet: Any) -> list[dict[str, Any]]:
            if not (isinstance(packet, dict)
                    and packet.get("payload_kind") == KIND_MAP):
                return super().build_document_input(packet)
            text = str(packet.get("text") or "")
            if not text.strip():
                raise ModelCallError("the map packet carries no page; "
                                     "refusing to call the gateway")
            parts: list[dict[str, Any]] = [{"type": "input_text", "text": text}]
            for image in packet.get("images") or []:
                parts.append({
                    "type": "input_file", "filename": image["name"],
                    "file_data": f"data:application/pdf;base64,{image['base64']}"})
            return parts

        def build_request(self, packet, history=()):
            request = super().build_request(packet, history)
            request["instructions"] = SYSTEM_SENTENCE
            return request

    _ADAPTER_CLASS = GatewayMapAdapter
    return _ADAPTER_CLASS


def model_id() -> str:
    try:
        import gld_settings  # noqa: PLC0415

        return str(gld_settings.get("MAIFACTORY_MODEL", "gpt-5.6-sol"))
    except Exception:  # noqa: BLE001 - the default model
        return "gpt-5.6-sol"


def build_adapter(limit: int):
    """A live adapter on the World Bank gateway, with REPAIRS repairs, one
    retry of a server error and a budget of ``limit`` sends."""
    import dataclasses  # noqa: PLC0415

    docreview = str(CODES / "docreview")
    if docreview not in sys.path:
        sys.path.insert(0, docreview)
    import classifier_config  # noqa: PLC0415
    import model_adapter  # noqa: PLC0415

    config = dataclasses.replace(classifier_config.default_config(), mode="live")
    config = dataclasses.replace(
        config,
        model=dataclasses.replace(config.model, provider="wb_gateway",
                                  id=model_id()),
        retry=dataclasses.replace(config.retry, repair_attempts=REPAIRS,
                                  transient_attempts=SERVER_RETRIES))
    budget = model_adapter.CallBudget(int(limit))
    cls = gateway_adapter_class()
    return cls(config, MapContracts(), prompt_text=prompt_text(), budget=budget)


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------


@dataclass
class MapResult:
    """What one run of the step did."""

    mapped: list[str] = field(default_factory=list)
    partial: list[str] = field(default_factory=list)
    stopped: list[tuple[str, str]] = field(default_factory=list)
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    refuted: int = 0
    stop_reason: str = ""


def _usage(outcome: Any) -> tuple[int, int]:
    usage = getattr(outcome, "usage", None)
    if usage is None:
        return 0, 0
    if isinstance(usage, dict):
        return int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
    return (int(getattr(usage, "input_tokens", 0) or 0),
            int(getattr(usage, "output_tokens", 0) or 0))


def _calls(outcome: Any) -> int:
    attempts = getattr(outcome, "attempts", None)
    if attempts:
        return len(attempts)
    return 1 + int(getattr(outcome, "repair_rounds", 0) or 0)


def _save_part(folder: Path, document: Document, pages: list[int],
               entry: dict[str, Any], refuted: int, receipt: dict[str, Any]) -> str:
    """Add one accepted part to the map of its document, merge the parts,
    and save. Returns the new status."""
    held = store.load(folder, document.sha256)
    current = prompt_sha256()
    if held is None or not store.is_valid(held, current):
        held = outline_record(document)
    held = json.loads(json.dumps(held))
    parts = [part for part in held.get("parts") or []
             if not set(part.get("pages") or []) & set(pages)]
    parts.append({"pages": list(pages), "entry": entry, "refuted": refuted})
    parts.sort(key=lambda part: min(part["pages"]))
    held["parts"] = parts
    merged = claims.merge_parts([part["entry"] for part in parts])
    held["summary"] = merged["summary"][:300]
    held["sections"] = merged["sections"]
    total = int(held["document"]["pages"])
    held["status"] = store.MAPPED if not _left_pages(held, total) else store.PARTIAL
    old = held.get("receipt") or {}
    held["receipt"] = {
        "mapped_at": store.now(), "model_id": receipt.get("model_id"),
        "prompt_sha256": current,
        "schema_sha256": hashlib.sha256(ANSWER_SCHEMA_PATH.read_bytes()).hexdigest(),
        "calls": int(old.get("calls") or 0) + int(receipt.get("calls") or 0),
        "input_tokens": int(old.get("input_tokens") or 0)
        + int(receipt.get("input_tokens") or 0),
        "output_tokens": int(old.get("output_tokens") or 0)
        + int(receipt.get("output_tokens") or 0),
        "refuted": sum(int(part.get("refuted") or 0) for part in parts),
    }
    store.save(folder, held)
    return held["status"]


def run_map(plan: Plan, adapter: Any, *, survey_id: str = "",
            on_group: Callable[..., None] | None = None) -> MapResult:
    """Send the call groups of the plan and save each accepted group at
    once. ``on_group(event, number=, total=, files=, said=)`` hears "start",
    "done" and "failed"; it never changes what is sent or saved."""
    result = MapResult()
    folder = plan.folder
    contracts = getattr(adapter, "contracts", None)
    failed_in_row = 0
    total = len(plan.groups)
    model = model_id()
    survey_id = survey_id or plan.survey.name

    def hear(event: str, number: int, group: list[Chunk], said: str = "") -> None:
        if on_group is None:
            return
        try:
            on_group(event, number=number, total=total,
                     files=[chunk.document.file for chunk in group], said=said)
        except Exception:  # noqa: BLE001 - a screen never stops a paid call
            pass

    for number, group in enumerate(plan.groups, 1):
        if result.calls >= MAX_STEP_CALLS:
            result.stop_reason = (f"the step reached its limit of "
                                  f"{MAX_STEP_CALLS} model calls")
            break
        hear("start", number, group)
        # CHANGED (2026-10-17, codebook map): a codebook chunk has its own
        # prompt, and a failed chunk keeps the chunks saved before it. Its
        # mode stays "blocks": the failure of an earlier chunk sets the
        # reading of the document to pages (_fallback).
        codebook = group[0].document.codebook
        mode = "blocks" if codebook else group[0].document.reading.get("mode", "pages")
        try:
            packet, parts = build_packet(survey_id, group)
        except Exception:
            for chunk in group:
                (_codebook_failed if codebook else _fallback)(plan.folder, chunk.document)
            hear("failed", number, group, "map failed: read by pages")
            continue
        if contracts is not None and hasattr(contracts, "parts"):
            contracts.parts = parts
            contracts.mode = mode
        # The existing adapter owns transport retries. Block answers get
        # one attempt, with no schema or boundary repair.
        if hasattr(adapter, "config"):
            import dataclasses
            adapter.config = dataclasses.replace(adapter.config, retry=dataclasses.replace(
                adapter.config.retry, repair_attempts=0 if mode == "blocks" else REPAIRS))
            adapter._prompt_text = prompt_text("codebook" if codebook else mode)
        files = [chunk.document.file for chunk in group]
        record: dict[str, Any] = {"when": store.now(), "group": number,
                                  "files": files,
                                  "pages": {chunk.document.file: chunk.pages
                                            for chunk in group},
                                  "prompt_sha256": prompt_sha256(),
                                  "model_id": model}
        try:
            outcome = adapter.classify(packet)
        except Exception as error:  # noqa: BLE001 - transport, refusal, budget
            if mode == "blocks":
                for chunk in group:
                    (_codebook_failed if codebook else _fallback)(folder, chunk.document)
            record["error"] = f"{type(error).__name__}: {error}"[:300]
            store.append_line(folder, store.RECEIPTS, record)
            reason = f"the model call failed: {type(error).__name__}"
            for name in files:
                result.stopped.append((name, reason))
            hear("failed", number, group, reason)
            failed_in_row += 1
            if type(error).__name__ == "CallBudgetExceeded":
                result.stop_reason = "the step reached its model call limit"
                break
            if failed_in_row >= STOP_AFTER_GROUPS:
                result.stop_reason = (f"{STOP_AFTER_GROUPS} call groups in a row "
                                      "failed, so the gateway is probably the "
                                      "fault")
                break
            continue
        calls = _calls(outcome)
        tokens_in, tokens_out = _usage(outcome)
        result.calls += calls
        result.input_tokens += tokens_in
        result.output_tokens += tokens_out
        record.update({"calls": calls, "input_tokens": tokens_in,
                       "output_tokens": tokens_out,
                       "valid": bool(getattr(outcome, "valid", False)),
                       "errors": [str(error)[:600] for error in
                                  getattr(outcome, "errors", ())][:6]})
        obj = getattr(outcome, "obj", None)
        if codebook:
            # CHANGED (2026-10-17, codebook map): one chunk of a codebook.
            # An answer that cannot be read keeps the chunks saved before,
            # and it counts for the stuck stop like a failed call.
            entries = obj.get("documents", []) if isinstance(obj, dict) else []
            failed = False
            for chunk, part in zip(group, parts):
                entry = next((item for item in entries if isinstance(item, dict)
                              and item.get("file") == part.label), None) \
                    if isinstance(entries, list) else None
                kept = blocks.keep(entry, part.texts)
                name = chunk.document.file
                try:
                    status = None if kept is None else _save_codebook_part(
                        folder, chunk.document, chunk.pages, kept,
                        {"model_id": model, "calls": calls,
                         "input_tokens": tokens_in, "output_tokens": tokens_out})
                except Exception:  # noqa: BLE001 - a failed save keeps pages
                    status = None
                if status is None:
                    failed = True
                    _codebook_failed(folder, chunk.document)
                    result.stopped.append((name, "map failed: read by pages"))
                    continue
                target = result.mapped if status == store.MAPPED else result.partial
                for other in (result.mapped, result.partial):
                    if name in other and other is not target:
                        other.remove(name)
                if name not in target:
                    target.append(name)
            record["prompt_sha256"] = codebook_prompt_sha256()
            store.append_line(folder, store.RECEIPTS, record)
            if not failed:
                failed_in_row = 0
                hear("done", number, group)
                continue
            hear("failed", number, group, "map failed: read by pages")
            failed_in_row += 1
            if failed_in_row >= STOP_AFTER_GROUPS:
                result.stop_reason = (f"{STOP_AFTER_GROUPS} call groups in a row "
                                      "gave no usable map")
                break
            continue
        if mode == "blocks":
            entries = obj.get("documents", []) if isinstance(obj, dict) else []
            for chunk, part in zip(group, parts):
                entry = next((item for item in entries if isinstance(item, dict)
                              and item.get("file") == part.label), None) if isinstance(entries, list) else None
                kept = blocks.keep(entry, part.texts)
                if kept is None:
                    _fallback(folder, chunk.document)
                    result.stopped.append((chunk.document.file, "map failed: read by pages"))
                else:
                    try:
                        _save_blocks(folder, chunk.document, kept, calls, tokens_in, tokens_out)
                        result.mapped.append(chunk.document.file)
                    except Exception:
                        _fallback(folder, chunk.document)
                        result.stopped.append((chunk.document.file, "map failed: read by pages"))
            record["prompt_sha256"] = block_prompt_sha256()
            store.append_line(folder, store.RECEIPTS, record)
            hear("done", number, group)
            continue
        if not getattr(outcome, "valid", False) and schema_errors(obj):
            store.append_line(folder, store.RECEIPTS, record)
            reason = (f"the model answer failed its checks {calls} times")
            for name in files:
                result.stopped.append((name, reason))
            hear("failed", number, group, reason)
            failed_in_row += 1
            if failed_in_row >= STOP_AFTER_GROUPS:
                result.stop_reason = (f"{STOP_AFTER_GROUPS} call groups in a row "
                                      "were refused")
                break
            continue
        failed_in_row = 0
        errors, kept = claims.check_answer(obj, parts)
        refuted_total = 0
        receipt = {"model_id": model, "calls": calls,
                   "input_tokens": tokens_in, "output_tokens": tokens_out}
        for chunk, part in zip(group, parts):
            entry = kept.get(part.label) or {"summary": "", "sections": {}}
            refuted = _refuted(entry)
            refuted_total += refuted
            status = _save_part(folder, chunk.document, chunk.pages, entry,
                                refuted, receipt)
            name = chunk.document.file
            target = result.mapped if status == store.MAPPED else result.partial
            for other in (result.mapped, result.partial):
                if name in other and other is not target:
                    other.remove(name)
            if name not in target:
                target.append(name)
        result.refuted += refuted_total
        record["refuted"] = refuted_total
        record["kept_with_faults"] = bool(errors)
        store.append_line(folder, store.RECEIPTS, record)
        hear("done", number, group,
             f"{refuted_total} claim(s) refuted" if refuted_total else "")
    return result


def _fallback(folder: Path, document: Document) -> None:
    """Keep the free facts and one flag. A failed map cannot stop readiness."""
    try:
        held = outline_record(document)
        held["reading"].update(mode="pages", reason="fallback")
        blocks.flag(held, "fallback_pages")
        store.save(folder, held)
    except Exception:
        pass


def _save_blocks(folder: Path, document: Document, entry: dict,
                 calls: int, tokens_in: int, tokens_out: int) -> None:
    held = outline_record(document)
    # Existing fact checks stay, but never change a block or request a repair.
    part = claims.Part(document.file, document.sha256, len(document.pages.texts),
                       list(range(1, len(document.pages.texts) + 1)),
                       document.pages.texts, document.pages.image_pages)
    _, checked = claims.check_answer({"documents": [entry]}, [part])
    sections = checked.get(document.file, {}).get("sections", {})
    for agent, section in entry["sections"].items():
        sections.setdefault(agent, {"filter": [], "not_printed": []})
        sections[agent].update(pages=section["pages"], blocks=section["blocks"])
    held.update(status=store.MAPPED, summary=str(entry.get("summary", ""))[:300],
                blocks=entry["blocks"], sections=sections)
    held["receipt"] = {"mapped_at": store.now(), "model_id": model_id(),
                       "prompt_sha256": block_prompt_sha256(), "calls": calls,
                       "input_tokens": tokens_in, "output_tokens": tokens_out}
    store.save(folder, held)


def _codebook_held(folder: Path, document: Document) -> dict[str, Any] | None:
    """The saved codebook map of the document with model parts, or None."""
    held = store.load(folder, document.sha256)
    if held is None or not blocks.is_codebook(held) \
            or held.get("status") not in store.MODEL_STATUSES \
            or not store.is_valid(held, prompt_sha256()):
        return None
    return held


def _codebook_failed(folder: Path, document: Document) -> None:
    """A codebook chunk failed. The chunks saved before stay, so the map is
    partial and the readers read the other pages whole. With no saved
    chunk, the free facts and one flag stay (_fallback)."""
    if _codebook_held(folder, document) is None:
        _fallback(folder, document)


def _save_codebook_part(folder: Path, document: Document, pages: list[int],
                        kept: dict[str, Any], receipt: dict[str, Any]) -> str:
    """Add the blocks of one codebook chunk to its map and save at once
    (Added 2026-10-17, codebook map). A block that the model placed outside
    the chunk is left out. A variable that two chunks cut in two is one
    block from its first line to its last line. Returns the new status."""
    held = _codebook_held(folder, document)
    if held is None:
        held = outline_record(document)
    held = json.loads(json.dumps(held))
    inside = set(pages)
    parts = [part for part in held.get("parts") or []
             if not set(part.get("pages") or []) & inside]
    parts.append({"pages": list(pages),
                  "blocks": [block for block in kept.get("blocks") or []
                             if block["page"] in inside],
                  "sections": {agent: list(section.get("blocks") or [])
                               for agent, section in (kept.get("sections") or {}).items()},
                  "summary": str(kept.get("summary") or "")[:300]})
    parts.sort(key=lambda part: min(part["pages"]))
    merged: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    for part in parts:
        for block in part["blocks"]:
            known = by_id.get(block["block_id"])
            if known is None:
                by_id[block["block_id"]] = dict(block)
                merged.append(by_id[block["block_id"]])
            elif (block["end_page"], block["last_line"]) > (known["end_page"], known["last_line"]):
                known["end_page"], known["last_line"] = block["end_page"], block["last_line"]
    names = [block["block_id"] for block in merged]
    sections: dict[str, Any] = {}
    for agent in topics.AGENTS:
        ids = list(dict.fromkeys(
            name for part in parts for name in part["sections"].get(agent, [])
            if name in names))
        ids += [block["block_id"] for block in merged
                if block.get("agent") == agent and block["block_id"] not in ids]
        if ids:
            sections[agent] = {"blocks": ids, "filter": [], "not_printed": [],
                               "pages": [[block["page"], block["end_page"]]
                                         for block in blocks.select(merged, ids)]}
    total = int(held["document"]["pages"])
    held["parts"] = parts
    held["blocks"] = merged
    held["sections"] = sections
    held["summary"] = next((part["summary"] for part in parts if part["summary"]), "")
    held["status"] = store.MAPPED if not _left_pages(held, total) else store.PARTIAL
    held.setdefault("reading", {}).update(mode="blocks", reason=blocks.CODEBOOK)
    old = held.get("receipt") or {}
    held["receipt"] = {
        "mapped_at": store.now(), "model_id": receipt.get("model_id"),
        "prompt_sha256": codebook_prompt_sha256(),
        "calls": int(old.get("calls") or 0) + int(receipt.get("calls") or 0),
        "input_tokens": int(old.get("input_tokens") or 0)
        + int(receipt.get("input_tokens") or 0),
        "output_tokens": int(old.get("output_tokens") or 0)
        + int(receipt.get("output_tokens") or 0)}
    store.save(folder, held)
    return held["status"]


def _refuted(entry: dict[str, Any]) -> int:
    count = 0
    for section in (entry.get("sections") or {}).values():
        points = [section.get("anchor"), *(section.get("filter") or []),
                  *(section.get(name) for name in topics.FACTS)]
        count += sum(1 for point in points if isinstance(point, dict)
                     and point.get("check") == claims.REFUTED)
    return count


def summary_line(plan: Plan, result: MapResult | None) -> str:
    """The one line of the DOCUMENT MAP block after the step."""
    total = len([document for document in plan.documents if document.model
                 and document.reading.get("mode") != "attach"])
    # CHANGED (2026-10-17, codebook map): the row codebooks, which code
    # maps for free. Only a survey with no questionnaire file has them.
    coded = (f"{_count(len(plan.coded), 'codebook')} read by variable for free"
             if plan.coded else "")
    if total == 0 and coded:
        return coded + "; no paid map is needed"
    if total == 0:
        return "light documents are read whole; no paid map is needed"
    mapped = len(plan.ready) + len(plan.copied) + (
        len(result.mapped) if result else 0)
    said = f"{mapped} of {total} documents mapped"
    if result and result.partial:
        said += f"; {len(result.partial)} partly mapped"
    if result and result.stopped:
        names = sorted({name for name, _ in result.stopped})
        reason = result.stopped[0][1]
        said += f"; {', '.join(names)} stopped ({reason})"
    if coded:
        said += "; " + coded
    return said


__all__ = ["CONSENT_TITLE", "ClaimError", "Document", "MapContracts",
           "MapResult", "Offer", "Plan", "build_adapter", "build_packet",
           "codebook_prompt_sha256", "consent_lines", "documents_to_map",
           "estimate", "has_questionnaire", "offers", "outline_record",
           "prepare", "prompt_sha256", "prompt_text", "run_map",
           "schema_errors", "select", "summary_line"]
