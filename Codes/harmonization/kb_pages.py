"""The page and statement part of a knowledge-base change. No git, no model.

Added (2026-10-09, kb-k1k2). Owner, 2026-10-09: "I want to create a way for
the agents, all of them, to refine the knowledge base, the VARs, make a pull
request, update contracts, and show it to me". The build spec is
~/Downloads/gld-designs/kb-refine-SPEC.md. This module does sections 4 and 5
of it. kb_change.py does the git steps and the free checks.

The knowledge base is the VAR pages and the policy statements of
`Environment Prepping/GLD Schema`. An agent sends one structured change
(spec 4.1). This module checks the change against the base (the refusals R1
to R8 and the flags F1, F2, F3 and F5 of spec section 5) and applies it to
the texts of the base. The result is a Plan: the new text of each changed
page, the new statements, each applied edit and the flags. Nothing here
writes a file.

The rules of the operations (spec 4.2):

- A block is a paragraph between blank lines, one list item with its
  indented lines, a table, a code block or a heading line. A paragraph text
  of an edit can hold two or more paragraphs, split by one blank line.
- An edit works only in the five contract sections.
- The edits apply in list order. An anchor resolves on the page after the
  earlier edits.
- An anchor matches after four steps: code removes a leading line number
  ("102| "), makes curly quotes straight, makes every run of spaces one
  space and ignores case. The anchor must then occur in exactly one block.
- `also_on` applies the same edit on other pages of the same family. Code
  first puts the variable name of the target page in place of the name of
  the source page, as a whole word, in the anchor and the text.

Code writes the history row of each changed page and the prefix of a "User
decision" statement. The agent never writes them.
"""
from __future__ import annotations

import copy
import difflib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parent / "readiness") not in sys.path:
    sys.path.insert(0, str(HERE.parent / "readiness"))

import pipeline_source  # noqa: E402

SCHEMA = "Environment Prepping/GLD Schema"
MODULES = ("SUR", "GEO", "DEM", "EDU", "LAB", "MIG", "TRN")
PAGE_PATH = re.compile(r"(SUR|GEO|DEM|EDU|LAB|MIG|TRN)/VAR-([A-Za-z0-9_]+)\.md")
# The sections that schema_catalog.load_guidance puts into a contract.
CONTRACT_SECTIONS = ("Definition", "Construction notes", "Consistency checks",
                     "Escalation triggers", "Common mistakes")
# The 11 source headings that schema-policies.json uses on 2026-10-09.
SOURCE_HEADINGS = (
    "Construction notes", "User decision", "Consistency checks", "Definition",
    "Official GLD Survey & ID manual", "Official GLD Demography manual",
    "Official GLD Labor manual", "Escalation triggers",
    "Official GLD Survey & ID manual and template",
    "Official GLD template and dictionary", "ISIC-to-industrycat10 crosswalk")
USER_DECISION = "User decision"
PAGE_OPS = ("replace_block", "insert_block_after", "add_bullet", "remove_block")
STATEMENT_OPS = ("add_statement", "replace_statement")
GAP_KINDS = ("missing", "wrong")

MAX_TITLE = 90
MAX_REASON = 1200
MAX_GAPS = 6
MAX_WORDS = 4
MIN_QUOTE_WORDS = 4
MIN_ANCHOR = 20
MAX_PAGE_EDITS = 40
MAX_PAGES = 8
MAX_STATEMENT_EDITS = 4
MAX_PARAGRAPH = 1500
MAX_BULLET = 400
MAX_STATEMENT = 1200
MAX_NOTE = 1200


class Refused(Exception):
    """A refusal of a change. The text goes back to the agent.

    CHANGED (2026-10-15, no plan labels): the text is the message only. It
    was "R2: <message>", and the agent can repeat the code to the person.
    Owner, 2026-10-15: "Please make sure that nothing says (build D) or
    somethign int he runs". ``code`` stays for the records and the tests.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# the match steps
# ---------------------------------------------------------------------------

_LINE_NUMBER = re.compile(r"(?m)^[ \t]*\d+\|[ \t]?")
_QUOTES = str.maketrans({"‘": "'", "’": "'", "‚": "'",
                         "‛": "'", "′": "'", "“": '"',
                         "”": '"', "„": '"', "‟": '"',
                         "″": '"'})


def squash(text) -> str:
    """Straight quotes, one space for each run of spaces, no case."""
    return " ".join(str(text or "").translate(_QUOTES).split()).casefold()


def match_text(text) -> str:
    """The match steps of an anchor or a quote: also the line numbers go."""
    return squash(_LINE_NUMBER.sub("", str(text or "")))


def one_line(text) -> str:
    return " ".join(str(text or "").split())


def word_pattern(word: str) -> re.Pattern:
    """``word`` as a whole word: no letter, digit or underscore around it."""
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(word)
                      + r"(?![A-Za-z0-9_])", re.IGNORECASE)


# ---------------------------------------------------------------------------
# the page model
# ---------------------------------------------------------------------------

_ITEM = re.compile(r"([-*+] |\d+\. )")


@dataclass
class Block:
    """One block of a page. ``first`` and ``last`` are 0-based line indexes."""
    kind: str  # front, heading, paragraph, item, table, code
    section: str | None
    first: int
    last: int
    marker: str = ""


@dataclass
class Page:
    rel: str
    lines: list
    blocks: list
    sections: dict  # name -> (index of the heading line, end index)

    def text_of(self, block: Block) -> str:
        return "\n".join(self.lines[block.first:block.last + 1])


def _starts_block(line: str) -> bool:
    return (line.startswith(("```", "~~~", "#", "|"))
            or _ITEM.match(line) is not None)


def parse_page(text: str, rel: str = "") -> Page:
    """The blocks and sections of one VAR page."""
    lines = text.split("\n")
    count = len(lines)
    blocks: list[Block] = []
    start = 0
    if lines and lines[0].strip() == "---":
        for index in range(1, count):
            if lines[index].strip() == "---":
                start = index + 1
                blocks.append(Block("front", None, 0, index))
                break
    section = None
    heads: list[tuple[str, int]] = []
    i = start
    while i < count:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith(("```", "~~~")):
            fence = line[:3]
            j = i + 1
            while j < count and not lines[j].startswith(fence):
                j += 1
            j = min(j, count - 1)
            blocks.append(Block("code", section, i, j))
            i = j + 1
            continue
        if line.startswith("## "):
            section = line[3:].strip()
            heads.append((section, i))
            blocks.append(Block("heading", section, i, i))
            i += 1
            continue
        if line.startswith("#"):
            blocks.append(Block("heading", section, i, i))
            i += 1
            continue
        found = _ITEM.match(line)
        if found:
            j = i
            while (j + 1 < count and lines[j + 1].strip()
                   and lines[j + 1][:1] in (" ", "\t")):
                j += 1
            blocks.append(Block("item", section, i, j, found.group(1)))
            i = j + 1
            continue
        if line.startswith("|"):
            j = i
            while j + 1 < count and lines[j + 1].startswith("|"):
                j += 1
            blocks.append(Block("table", section, i, j))
            i = j + 1
            continue
        j = i
        while (j + 1 < count and lines[j + 1].strip()
               and not _starts_block(lines[j + 1])):
            j += 1
        blocks.append(Block("paragraph", section, i, j))
        i = j + 1
    sections = {}
    for n, (name, at) in enumerate(heads):
        end = heads[n + 1][1] if n + 1 < len(heads) else count
        sections.setdefault(name, (at, end))
    return Page(rel, lines, blocks, sections)


def section_blocks(text: str) -> list[str]:
    """The block texts of one section text, as the contract guidance holds it."""
    page = parse_page(text)
    return [page.text_of(b) for b in page.blocks
            if b.kind in ("paragraph", "item", "table")]


def _not_editable(block: Block) -> str | None:
    if block.kind == "front":
        return "the front matter"
    if block.kind == "heading":
        return "a heading line"
    if block.kind == "code":
        return "a code block"
    if block.section is None:
        return "the text before the first section"
    if block.section == "Conceptual intent":
        return "Conceptual intent, which no contract reads"
    if block.section == "Change log":
        return "the Change log"
    if block.section not in CONTRACT_SECTIONS:
        return f"the section {block.section}, which no contract reads"
    return None


def _nearest(page: Page, wanted: str) -> str:
    """The file and line of the editable block most like ``wanted``."""
    best, best_score = None, -1.0
    for block in page.blocks:
        if _not_editable(block):
            continue
        text = squash(page.text_of(block))
        matcher = difflib.SequenceMatcher(None, wanted, text, autojunk=False)
        size = matcher.find_longest_match(0, len(wanted), 0, len(text)).size
        score = size / max(1, len(wanted))
        if score > best_score:
            best, best_score = block, score
    if best is None:
        return f"{page.rel} has no block in the five contract sections"
    return f"{page.rel}:{best.first + 1}"


def find_block(page: Page, anchor, label: str = "anchor") -> Block:
    """The one block that holds ``anchor`` after the match steps (R2)."""
    wanted = match_text(anchor)
    shown = one_line(anchor)
    if len(wanted) < MIN_ANCHOR:
        raise Refused("R2", (
            f'the {label} "{shown}" has {len(wanted)} characters, fewer than '
            f"{MIN_ANCHOR}. Send the whole sentence. Nearest block: "
            f"{_nearest(page, wanted)}."))
    hits = []
    for block in page.blocks:
        number = squash(page.text_of(block)).count(wanted)
        if number:
            hits.append((block, number))
    total = sum(number for _, number in hits)
    if total == 1:
        block = hits[0][0]
        where = _not_editable(block)
        if where:
            raise Refused("R2", (
                f'the {label} "{shown}" is in {where} of {page.rel} (line '
                f"{block.first + 1}). Edit only Definition, Construction "
                "notes, Consistency checks, Escalation triggers or Common "
                f"mistakes. Nearest block: {_nearest(page, wanted)}."))
        return block
    if total > 1:
        places = ", ".join(str(block.first + 1) for block, _ in hits)
        raise Refused("R2", (
            f'the {label} "{shown}" is found {total} times on {page.rel} '
            f"(lines {places}). Send a longer part of one block, so that it "
            "is found once."))
    whole = " ".join(squash(_ITEM.sub("", page.text_of(block), count=1))
                     for block in page.blocks)
    if wanted in whole:
        raise Refused("R2", (
            f'the {label} "{shown}" crosses two blocks of {page.rel}. Send '
            f"the text of one block. Nearest block: {_nearest(page, wanted)}."))
    raise Refused("R2", (
        f'the {label} "{shown}" is found 0 times on {page.rel}. Copy the text '
        f"of one block. Nearest block: {_nearest(page, wanted)}."))


# ---------------------------------------------------------------------------
# texts
# ---------------------------------------------------------------------------

_R3_PATTERNS = (
    (re.compile(r"```|~~~"), "a code fence"),
    (re.compile(r"<[A-Za-z!/?]"), "an HTML tag or comment"),
    (re.compile(r"(?m)^[ \t]*#"), "a heading line"),
    (re.compile(r"(?m)^[ \t]*\|"), "a table row"),
    (re.compile(r"[\x00-\x09\x0b-\x1f\x7f]"), "a control character"),
)


def secret_kind(text) -> str | None:
    found = pipeline_source._secret_kind(str(text or ""))
    return found[0] if found else None


def _refuse_secret(label: str, text) -> None:
    kind = secret_kind(text)
    if kind:
        raise Refused("R3", f"the {label} holds text shaped like {kind}. A "
                            "knowledge-base change never holds a secret.")


def check_text(text: str, label: str, *, single_line: bool) -> None:
    """R3 for a new text: no code, markup, table, control character or secret."""
    for pattern, name in _R3_PATTERNS:
        if pattern.search(text):
            raise Refused("R3", f"the {label} holds {name}. Send plain "
                                "sentences.")
    if single_line and "\n" in text:
        raise Refused("R3", f"the {label} holds a line break inside a bullet "
                            "or a statement. Send one line.")
    _refuse_secret(label, text)


def _item_line(text, marker: str, label: str) -> str:
    body = str(text or "").strip()
    if body.startswith(("- ", "* ", "+ ")):
        body = body[2:].strip()
    if not body:
        raise Refused("R8", f"the {label} is empty.")
    check_text(body, label, single_line=True)
    if len(body) > MAX_BULLET:
        raise Refused("R7", f"the {label} has {len(body)} characters, more "
                            f"than the {MAX_BULLET} of a bullet.")
    return f"{marker}{body}"


def _paragraphs(text, label: str) -> list[str]:
    """The paragraphs of a text: split by a blank line, each on one line."""
    body = str(text or "").strip()
    if not body:
        raise Refused("R8", f"the {label} is empty.")
    check_text(body, label, single_line=False)
    parts = []
    for part in re.split(r"\n[ \t]*\n", body):
        line = " ".join(piece.strip() for piece in part.split("\n")
                        if piece.strip())
        if not line:
            continue
        if len(line) > MAX_PARAGRAPH:
            raise Refused("R7", f"a paragraph of the {label} has {len(line)} "
                                f"characters, more than {MAX_PARAGRAPH}.")
        parts.append(line)
    return parts


def _with_blank_lines(paragraphs: list[str]) -> list[str]:
    lines: list[str] = []
    for part in paragraphs:
        if lines:
            lines.append("")
        lines.append(part)
    return lines


# ---------------------------------------------------------------------------
# the knowledge base
# ---------------------------------------------------------------------------


def page_variable(rel: str) -> str:
    return Path(rel).stem[len("VAR-"):]


def family_root(variable: str) -> str:
    found = re.fullmatch(r"(.+?)(?:_2)?(?:_year)?", variable)
    return found.group(1) if found else variable


def family(rel: str, rels) -> list[str]:
    """The pages of the family of ``rel``: base, _2, _year, _2_year."""
    folder = rel.split("/")[0]
    root = family_root(page_variable(rel))
    order = {"": 0, "_2": 1, "_year": 2, "_2_year": 3}
    found = []
    for other in rels:
        if not other.startswith(folder + "/"):
            continue
        variable = page_variable(other)
        for tail, rank in order.items():
            if variable == root + tail:
                found.append((rank, other))
    return [other for _, other in sorted(found)]


class Knowledge:
    """The base of a change: the VAR pages, the statements and the pins.

    A page is named by its path inside the GLD Schema folder, for example
    LAB/VAR-empstat.md.
    """

    def page_rels(self) -> list[str]:
        raise NotImplementedError

    def page_text(self, rel: str) -> str:
        raise NotImplementedError

    def policies(self) -> dict:
        raise NotImplementedError

    def sources(self) -> dict:
        raise NotImplementedError

    def word_used(self, word: str) -> bool:
        """Whether a VAR page of the base holds ``word`` as a whole word."""
        pattern = word_pattern(word)
        return any(pattern.search(self.page_text(rel))
                   for rel in self.page_rels())

    def active(self) -> dict:
        """variable -> page path inside the schema folder, for each contract."""
        prefix = SCHEMA + "/"
        return {variable: path[len(prefix):] if path.startswith(prefix) else path
                for variable, path in self.sources().get("files", {}).items()}


class MemoryKnowledge(Knowledge):
    """A base held in memory, or read from a GLD Schema folder."""

    def __init__(self, pages: dict, policies: dict, sources: dict) -> None:
        self._pages = dict(pages)
        self._policies = policies
        self._sources = sources

    @classmethod
    def from_folder(cls, folder: Path) -> "MemoryKnowledge":
        folder = Path(folder)
        pages = {}
        for path in sorted(folder.glob("*/VAR-*.md")):
            rel = path.relative_to(folder).as_posix()
            if PAGE_PATH.fullmatch(rel):
                pages[rel] = path.read_bytes().decode("utf-8")
        return cls(pages,
                   json.loads((folder / "schema-policies.json").read_text(encoding="utf-8")),
                   json.loads((folder / "schema-sources.json").read_text(encoding="utf-8")))

    def page_rels(self) -> list[str]:
        return sorted(self._pages)

    def page_text(self, rel: str) -> str:
        return self._pages[rel]

    def policies(self) -> dict:
        return self._policies

    def sources(self) -> dict:
        return self._sources


# ---------------------------------------------------------------------------
# the plan of one change
# ---------------------------------------------------------------------------


@dataclass
class AppliedEdit:
    """One edit as code applied it, for the panel and the page check."""
    index: int
    op: str
    rel: str
    section: str
    line: int  # 1-based line of the anchor block, or of the new block
    added: list = field(default_factory=list)  # raw texts of new blocks
    removed: str | None = None  # raw text of the replaced or removed block
    via: str | None = None  # the source page of an also_on edit


@dataclass
class Plan:
    change: dict
    author: str
    date: str
    prefix: str
    quotes: list
    gaps: list
    base_pages: dict
    pages: dict
    applied: list
    history: dict
    base_policies: dict
    policies: dict | None
    statements: list
    flags: list
    variables: list

    def changed_rels(self) -> list[str]:
        return list(self.pages)

    def first_variable(self) -> str:
        return self.variables[0]


def statement_prefix(author: str, date: str, quotes) -> str:
    """`<author>, <date>: "<quote 1>" and "<quote 2>".`"""
    shown = [f'"{one_line(q).replace(chr(34), chr(39))}"' for q in quotes]
    if len(shown) == 1:
        words = shown[0]
    else:
        words = ", ".join(shown[:-1]) + " and " + shown[-1]
    return f"{one_line(author)}, {date}: {words}."


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def quote_sentence(quote, messages) -> str | None:
    """The whole sentence of a person's message that holds ``quote``."""
    wanted = match_text(quote)
    for message in messages:
        text = str(message or "")
        if wanted not in squash(text):
            continue
        parts = [p for p in _SENTENCE_SPLIT.split(text) if p.strip()]
        best = None
        for i in range(len(parts)):
            for j in range(i, len(parts)):
                if wanted in squash(" ".join(parts[i:j + 1])):
                    if best is None or j - i < best[1] - best[0]:
                        best = (i, j)
                    break
        if best is None:
            return one_line(text)
        return one_line(" ".join(parts[best[0]:best[1] + 1]))
    return None


def history_row(lines: list, title: str, date: str) -> tuple[int, str] | None:
    """Where the new Change log row goes, and its text. None with no table."""
    page = parse_page("\n".join(lines))
    if "Change log" not in page.sections:
        return None
    start, end = page.sections["Change log"]
    rows = [i for i in range(start + 1, end) if lines[i].startswith("|")]
    if not rows:
        return None
    version = "0.1"
    data = [i for i in rows[1:]
            if not re.fullmatch(r"\|[\s:|-]*", lines[i].strip())]
    if data:
        cells = [c.strip() for c in lines[data[-1]].strip().strip("|").split("|")]
        if len(cells) > 1 and cells[1]:
            version = cells[1]
    change = one_line(title).replace("|", "/")
    return rows[-1] + 1, f"| {date} | {version.ljust(7)} | {change} | {USER_DECISION} |"


def _page_rel(raw, rels, label: str) -> str:
    rel = str(raw or "").strip().replace("\\", "/")
    if rel.startswith(SCHEMA + "/"):
        rel = rel[len(SCHEMA) + 1:]
    if not PAGE_PATH.fullmatch(rel) or rel not in rels:
        raise Refused("R1", (
            f"the {label} {one_line(raw)!r} is not a VAR page of the GLD "
            "Schema folder at harmonization-2. Name an existing page such as "
            "LAB/VAR-empstat.md."))
    return rel


def _swap_name(text, source: str, target: str):
    if text is None or source == target:
        return text
    return re.sub(r"(?<![A-Za-z0-9_])" + re.escape(source) + r"(?![A-Za-z0-9_])",
                  target, str(text))


def _need(edit: dict, name: str, index: int):
    value = edit.get(name)
    if not isinstance(value, str) or not value.strip():
        raise Refused("R8", f"page edit {index + 1} ({edit.get('op')}) has no "
                            f"{name}.")
    return value


def _apply_page_edit(lines: list, rel: str, edit: dict, index: int,
                     via: str | None) -> tuple[list, AppliedEdit]:
    """One page edit on the lines of one page. Returns the new lines."""
    op = edit["op"]
    label = f"text of page edit {index + 1}"
    page = parse_page("\n".join(lines), rel)
    if op == "add_bullet":
        section = one_line(edit.get("section"))
        names = {name.casefold(): name for name in page.sections}
        if section.casefold() not in {s.casefold() for s in CONTRACT_SECTIONS}:
            raise Refused("R2", (
                f'page edit {index + 1}: the section "{section}" is not one of '
                "Definition, Construction notes, Consistency checks, Escalation "
                "triggers and Common mistakes."))
        if section.casefold() not in names:
            raise Refused("R2", f'{rel} has no section "{section}".')
        section = names[section.casefold()]
        start, end = page.sections[section]
        if edit.get("after"):
            block = find_block(page, edit["after"], "after")
            if block.kind != "item" or block.section != section:
                raise Refused("R2", (
                    f'page edit {index + 1}: the "after" text is not a bullet '
                    f"of {section} on {rel} (it is at line {block.first + 1})."))
            at, marker = block.last + 1, block.marker
            new = [_item_line(edit.get("text"), marker if marker[:1] in "-*+" else "- ", label)]
        else:
            items = [b for b in page.blocks if b.kind == "item"
                     and b.section == section and b.marker[:1] in "-*+"]
            if items:
                at, marker = items[-1].last + 1, items[-1].marker
                new = [_item_line(edit.get("text"), marker, label)]
            else:
                body = [i for i in range(start + 1, end) if lines[i].strip()]
                at = (body[-1] if body else start) + 1
                new = ["", _item_line(edit.get("text"), "- ", label)]
        lines = lines[:at] + new + lines[at:]
        return lines, AppliedEdit(index, op, rel, section, at,
                                  added=[new[-1]], via=via)
    block = find_block(page, edit.get("anchor"))
    section = block.section
    old = page.text_of(block)
    if op == "remove_block":
        lines = lines[:block.first] + lines[block.last + 1:]
        at = block.first
        if (0 < at < len(lines) and not lines[at].strip()
                and not lines[at - 1].strip()):
            del lines[at]
        return lines, AppliedEdit(index, op, rel, section, block.first + 1,
                                  removed=old, via=via)
    if block.kind == "item" and block.marker[:1] in "-*+":
        new = [_item_line(edit.get("text"), block.marker, label)]
        blocks = list(new)
    elif block.kind == "item" and op == "replace_block":
        new = [_item_line(edit.get("text"), block.marker, label)]
        blocks = list(new)
    else:
        paragraphs = _paragraphs(edit.get("text"), label)
        new = _with_blank_lines(paragraphs)
        blocks = list(paragraphs)
    if op == "replace_block":
        lines = lines[:block.first] + new + lines[block.last + 1:]
        return lines, AppliedEdit(index, op, rel, section, block.first + 1,
                                  added=blocks, removed=old, via=via)
    at = block.last + 1
    if block.kind == "item" and block.marker[:1] in "-*+":
        insert = new
    else:
        insert = [""] + new
        if at < len(lines) and lines[at].strip():
            insert.append("")
    lines = lines[:at] + insert + lines[at:]
    return lines, AppliedEdit(index, op, rel, section, block.last + 1,
                              added=blocks, via=via)


def _check_edit_shape(edit, index: int, rels) -> tuple[str, list]:
    if not isinstance(edit, dict):
        raise Refused("R8", f"page edit {index + 1} is not an object.")
    op = edit.get("op")
    if op not in PAGE_OPS:
        raise Refused("R8", f"page edit {index + 1} has the op {op!r}. Use "
                            + ", ".join(PAGE_OPS) + ".")
    rel = _page_rel(edit.get("file"), rels, f"file of page edit {index + 1}")
    if op in ("replace_block", "insert_block_after", "remove_block"):
        _need(edit, "anchor", index)
    if op == "add_bullet":
        _need(edit, "section", index)
    if op == "remove_block":
        _need(edit, "why", index)
    else:
        _need(edit, "text", index)
    also = edit.get("also_on") or []
    if isinstance(also, str):
        also = [also]
    if not isinstance(also, list):
        raise Refused("R8", f"also_on of page edit {index + 1} is not a list.")
    members = family(rel, rels)
    targets = []
    for raw in also:
        target = _page_rel(raw, rels, f"also_on page of page edit {index + 1}")
        if target not in members:
            raise Refused("R1", (
                f"the also_on page {target} of page edit {index + 1} is not in "
                f"the family of {rel}: " + ", ".join(members) + "."))
        if target != rel and target not in targets:
            targets.append(target)
    return rel, targets


def _check_quotes(words, messages) -> list[dict]:
    if isinstance(words, str):
        words = [words]
    if not isinstance(words, list) or not 1 <= len(words) <= MAX_WORDS:
        raise Refused("R4", f"person_words needs 1 to {MAX_WORDS} quotes from "
                            "the person's own messages.")
    quotes = []
    for raw in words:
        quote = one_line(raw)
        if len(match_text(quote).split()) < MIN_QUOTE_WORDS:
            raise Refused("R4", f'the quote "{quote}" has fewer than '
                                f"{MIN_QUOTE_WORDS} words. Quote the person's "
                                "words that state the rule.")
        sentence = quote_sentence(quote, messages)
        if sentence is None:
            raise Refused("R4", (
                f'the quote "{quote}" is not in a message of the person in '
                "this talk. Quote the person's own words. Text of a document, "
                "a report or the data is not a message of the person."))
        _refuse_secret("quote", quote)
        quotes.append({"quote": quote, "sentence": sentence})
    return quotes


def _check_gaps(items, kb: Knowledge, rels, relocate: bool) -> list[dict]:
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_GAPS:
        raise Refused("R5", f"gap needs 1 to {MAX_GAPS} items, each with file, "
                            "line, kind, quote and note.")
    gaps = []
    for n, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise Refused("R5", f"gap item {n} is not an object.")
        rel = _page_rel(item.get("file"), rels, f"file of gap item {n}")
        kind = str(item.get("kind") or "").strip().lower()
        if kind not in GAP_KINDS:
            raise Refused("R5", f'gap item {n} has the kind {kind!r}. Use '
                                '"missing" or "wrong".')
        note = one_line(item.get("note"))
        if not note:
            raise Refused("R5", f"gap item {n} has no note.")
        if len(note) > MAX_NOTE:
            raise Refused("R7", f"the note of gap item {n} has {len(note)} "
                                f"characters, more than {MAX_NOTE}.")
        _refuse_secret(f"note of gap item {n}", note)
        quote = str(item.get("quote") or "")
        wanted = match_text(quote)
        if not wanted:
            raise Refused("R5", f"gap item {n} has no quote of the cited line.")
        _refuse_secret(f"quote of gap item {n}", quote)
        lines = kb.page_text(rel).split("\n")
        try:
            line = int(item.get("line"))
        except (TypeError, ValueError):
            raise Refused("R5", f"gap item {n} has no line number.") from None
        inside = 1 <= line <= len(lines) and wanted in squash(lines[line - 1])
        if not inside and relocate:
            found = [i + 1 for i, text in enumerate(lines) if wanted in squash(text)]
            if len(found) == 1:
                line, inside = found[0], True
        if not 1 <= line <= len(lines):
            raise Refused("R5", f"gap item {n}: line {line} is outside {rel}, "
                                f"which has {len(lines)} lines.")
        if not inside:
            raise Refused("R5", (
                f"gap item {n}: the quote is not in {rel}:{line} at "
                f"harmonization-2. That line says: "
                f'"{one_line(lines[line - 1])}"'))
        gaps.append({"file": rel, "line": line, "kind": kind,
                     "quote": one_line(quote), "note": note})
    return gaps


def _apply_statement(policies: dict, edit, index: int, prefix: str,
                     record: list, flags: list) -> None:
    if not isinstance(edit, dict):
        raise Refused("R8", f"statement edit {index + 1} is not an object.")
    op = edit.get("op")
    if op not in STATEMENT_OPS:
        raise Refused("R8", f"statement edit {index + 1} has the op {op!r}. "
                            "Use add_statement or replace_statement.")
    variable = one_line(edit.get("variable"))
    entry = policies.get(variable)
    if not isinstance(entry, dict):
        raise Refused("R6", f"{variable or 'the variable'} has no policy entry "
                            "(deferred or not in the catalog), so it has no "
                            "statement to change.")
    ident = one_line(edit.get("id"))
    if not re.fullmatch(r"[a-z][a-z0-9_]*", ident):
        raise Refused("R6", f"the id {ident!r} of statement edit {index + 1} is "
                            "not lower snake case, for example apprentice_stipend.")
    items = entry.setdefault("requirements", [])
    text = one_line(edit.get("statement"))
    if not text:
        raise Refused("R8", f"statement edit {index + 1} has no statement.")
    check_text(text, f"statement of statement edit {index + 1}", single_line=True)
    if len(text) > MAX_STATEMENT:
        raise Refused("R7", f"the statement {ident} has {len(text)} characters, "
                            f"more than {MAX_STATEMENT}.")
    heading = edit.get("source_heading")
    heading = one_line(heading) if heading else ""
    if heading and heading not in SOURCE_HEADINGS:
        raise Refused("R6", f"the source heading {heading!r} is not one of: "
                            + "; ".join(SOURCE_HEADINGS) + ".")
    found = [i for i, item in enumerate(items) if item.get("id") == ident]
    if op == "add_statement":
        if found:
            raise Refused("R6", f"the statement {variable}/{ident} exists. Use "
                                "another id, or replace_statement.")
        if not heading:
            raise Refused("R8", f"statement edit {index + 1} has no "
                                "source_heading.")
        at = len(items)
        after = one_line(edit.get("after_id"))
        if after:
            places = [i for i, item in enumerate(items) if item.get("id") == after]
            if not places:
                raise Refused("R6", f"after_id {after!r} is not a statement of "
                                    f"{variable}.")
            at = places[0] + 1
        statement = f"{prefix} {text}" if heading == USER_DECISION else text
        items.insert(at, {"id": ident, "statement": statement,
                          "source_heading": heading})
        record.append({"op": op, "variable": variable, "id": ident,
                       "old": None, "new": statement,
                       "source_heading": heading, "old_heading": None})
        return
    if len(found) != 1:
        raise Refused("R6", f"the statement {variable}/{ident} does not exist.")
    item = items[found[0]]
    old_text = edit.get("old_text")
    if not isinstance(old_text, str) or match_text(old_text) != squash(item.get("statement")):
        raise Refused("R6", (
            f"old_text of statement edit {index + 1} differs from the text of "
            f"{variable}/{ident} at harmonization-2. Read it with "
            "read_knowledge and copy it whole."))
    old_heading = item.get("source_heading", "")
    heading = heading or old_heading
    statement = f"{prefix} {text}" if heading == USER_DECISION else text
    items[found[0]] = {"id": ident, "statement": statement,
                       "source_heading": heading}
    if old_heading == USER_DECISION or old_heading.startswith("Official"):
        flags.append(("F2", f"the replaced statement {variable}/{ident} is a "
                            f'"{old_heading}" statement.'))
    record.append({"op": op, "variable": variable, "id": ident,
                   "old": item.get("statement"), "new": statement,
                   "source_heading": heading, "old_heading": old_heading})


def plan_change(change, kb: Knowledge, *, messages, author: str, date: str,
                survey_words=(), relocate: bool = False) -> Plan:
    """Check one change against the base and apply it. Raises Refused.

    ``messages`` are the person's own messages of the talk. ``survey_words``
    are the column names and the folder name of the current survey (F3).
    ``relocate`` lets a gap line move when the quote is on one other line
    of the page, for a redraft on a newer base.
    """
    if isinstance(change, str):
        try:
            change = json.loads(change)
        except ValueError:
            raise Refused("R8", "the change is not a JSON object.") from None
    if not isinstance(change, dict):
        raise Refused("R8", "the change is not a JSON object.")
    change = copy.deepcopy(change)
    title = one_line(change.get("title"))
    if not title:
        raise Refused("R8", "the change has no title.")
    if len(title) > MAX_TITLE:
        raise Refused("R7", f"the title has {len(title)} characters, more than "
                            f"{MAX_TITLE}.")
    _refuse_secret("title", title)
    reason = one_line(change.get("reason"))
    if not reason:
        raise Refused("R8", "the change has no reason.")
    if len(reason) > MAX_REASON:
        raise Refused("R7", f"the reason has {len(reason)} characters, more "
                            f"than {MAX_REASON}.")
    _refuse_secret("reason", reason)
    page_edits = change.get("page_edits") or []
    statement_edits = change.get("statement_edits") or []
    if not isinstance(page_edits, list) or not isinstance(statement_edits, list):
        raise Refused("R8", "page_edits and statement_edits must be lists.")
    if not page_edits and not statement_edits:
        raise Refused("R8", "the change has no page edit and no statement edit.")
    conflicts = change.get("conflicts")
    if conflicts is None:
        conflicts = []
    if not isinstance(conflicts, list):
        raise Refused("R8", "conflicts must be a list, which may be empty.")
    for item in conflicts:
        _refuse_secret("conflicts", json.dumps(item, ensure_ascii=False))
    rels = set(kb.page_rels())
    quotes = _check_quotes(change.get("person_words"), messages)
    gaps = _check_gaps(change.get("gap"), kb, rels, relocate)

    shapes = [_check_edit_shape(edit, n, rels) for n, edit in enumerate(page_edits)]
    count = sum(1 + len(targets) for _, targets in shapes)
    pages_named = {rel for rel, targets in shapes} | {
        t for _, targets in shapes for t in targets}
    if count > MAX_PAGE_EDITS:
        raise Refused("R7", f"the change has {count} page edits after also_on, "
                            f"more than {MAX_PAGE_EDITS}. Split it.")
    if len(pages_named) > MAX_PAGES:
        raise Refused("R7", f"the change edits {len(pages_named)} pages, more "
                            f"than {MAX_PAGES}. Split it.")
    if len(statement_edits) > MAX_STATEMENT_EDITS:
        raise Refused("R7", f"the change has {len(statement_edits)} statement "
                            f"edits, more than {MAX_STATEMENT_EDITS}. Split it.")

    texts: dict[str, list] = {}
    applied: list[AppliedEdit] = []
    for n, (edit, (rel, targets)) in enumerate(zip(page_edits, shapes)):
        for target in [rel, *targets]:
            source, wanted = page_variable(rel), page_variable(target)
            this = dict(edit, op=edit["op"])
            for key in ("anchor", "text", "after"):
                this[key] = _swap_name(edit.get(key), source, wanted)
            if target not in texts:
                texts[target] = kb.page_text(target).split("\n")
            texts[target], done = _apply_page_edit(
                texts[target], target, this, n,
                None if target == rel else rel)
            applied.append(done)

    base_pages, pages, history = {}, {}, {}
    for rel, lines in texts.items():
        base = kb.page_text(rel)
        if "\n".join(lines) == base:
            continue
        row = history_row(lines, title, date)
        if row is not None:
            at, text = row
            lines = lines[:at] + [text] + lines[at:]
        history[rel] = row[1] if row else None
        base_pages[rel] = base
        pages[rel] = "\n".join(lines)

    prefix = statement_prefix(author, date, [q["quote"] for q in quotes])
    base_policies = kb.policies()
    policies = copy.deepcopy(base_policies) if statement_edits else None
    statements: list[dict] = []
    flags: list[tuple[str, str]] = []
    for n, edit in enumerate(statement_edits):
        _apply_statement(policies, edit, n, prefix, statements, flags)

    variables: list[str] = []
    for rel in [*pages, *(s["variable"] for s in statements)]:
        variable = page_variable(rel) if rel.endswith(".md") else rel
        if variable not in variables:
            variables.append(variable)
    if not variables:
        raise Refused("R8", "the edits change no page and no statement.")

    flags = _family_flags(pages, rels, kb) + flags
    new_texts = [text for done in applied for text in done.added]
    new_texts += [s["new"][len(prefix):] if s["new"].startswith(prefix) else s["new"]
                  for s in statements]
    words = survey_word_flag(new_texts, survey_words, kb)
    if words:
        flags.append(("F3", "words of the survey in the new text, which no "
                            "page uses today: " + ", ".join(words) + ". A rule "
                            "for every survey names no survey."))
    if not conflicts:
        flags.append(("F5", "the agent names no conflict with the existing "
                            "statements."))
    change.update(title=title, reason=reason, conflicts=conflicts)
    return Plan(change=change, author=one_line(author), date=date, prefix=prefix,
                quotes=quotes, gaps=gaps, base_pages=base_pages, pages=pages,
                applied=applied, history=history, base_policies=base_policies,
                policies=policies, statements=statements, flags=flags,
                variables=variables)


def _family_flags(pages: dict, rels, kb: Knowledge) -> list:
    """F1: pages of a touched family that did not change, and touched pages
    that no contract reads."""
    flags = []
    active = set(kb.active())
    deferred = set(kb.sources().get("deferred_variables", {}))
    seen = set()
    for rel in pages:
        members = family(rel, rels)
        key = tuple(members)
        if key in seen:
            continue
        seen.add(key)
        root = family_root(page_variable(rel))
        parts = []
        same = [m for m in members if m not in pages]
        if same:
            parts.append(f"{len(same)} of {len(members)} {root} pages unchanged ("
                         + ", ".join(Path(m).name for m in same) + ")")
        unread = []
        for member in members:
            if member in pages and page_variable(member) not in active:
                state = ("deferred: no contract" if page_variable(member) in deferred
                         else "no contract")
                unread.append(f"{Path(member).name} ({state})")
        if unread:
            parts.append("changed pages that no contract reads: "
                         + ", ".join(unread))
        if parts:
            flags.append(("F1", "; ".join(parts) + "."))
    return flags


def survey_word_flag(texts, words, kb: Knowledge) -> list[str]:
    """F3: survey words in a new text, when no base page uses them."""
    found = []
    seen = set()
    for raw in words or ():
        word = str(raw or "").strip()
        if not word or word.casefold() in seen:
            continue
        seen.add(word.casefold())
        pattern = word_pattern(word)
        if any(pattern.search(text) for text in texts) and not kb.word_used(word):
            found.append(word)
    return found
