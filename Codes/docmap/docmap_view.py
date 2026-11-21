"""Short console views shared by readiness and the free map command."""
from __future__ import annotations

import docmap_blocks as blocks
import docmap_store as store
import docmap_topics as topics
from docmap_use import _ranges, _pages_of


def _codebook_decision(plan, document) -> str:
    """The DOC MAP line of a codebook (Added 2026-10-17, codebook map)."""
    held = store.load(plan.folder, document.sha256) or {}
    if (held.get("document") or {}).get("problem"):
        return f"⚑ {document.file}   could not be read"
    if document.kind != "pdf":
        # CHANGED (2026-10-20, codebook tabs): a codebook mapped by tab.
        if blocks.tab_count(held):
            return f"{document.file}   {blocks.tab_count(held)} tabs   read by tab, free"
        if blocks.has_blocks(held):
            return (f"{document.file}   {blocks.question_count(held)} variables   "
                    "read by variable, free")
        return f"{document.file}   no variable list found: read whole"
    count = (held.get("document") or {}).get("pages", 0)
    return (f"{document.file}   {count} {'page' if count == 1 else 'pages'}   "
            "codebook   read by variable")


def decision_lines(plan) -> list[str]:
    lines = []
    for document in plan.documents:
        if getattr(document, "codebook", False):
            lines.append(_codebook_decision(plan, document))
            continue
        if not document.model:
            continue
        reading = document.reading
        measures = reading.get("measures", {})
        count = measures.get("pages", len(document.pages.texts) if document.pages else 0)
        mode = reading.get("mode", "pages")
        if mode == "blocks":
            saved = max(0, measures.get("attach_estimate", 0) - measures.get("blocks_estimate", 0))
            detail = f"dense   read by question   about {saved:,} fewer tokens"
        elif mode == "attach":
            detail = "light   read whole"
        else:
            detail = "read by pages"
        lines.append(f"{document.file}   {count} {'page' if count == 1 else 'pages'}   {detail}")
    return lines


def consent_title(plan) -> str:
    names = [doc.file for doc in plan.to_map]
    return "map " + (names[0] if len(names) == 1 else "the documents")


# ---------------------------------------------------------------------------
# the numbered list of the paid map
# ---------------------------------------------------------------------------
# Added (2026-11-16, the numbered list of the doc map). Owner, 2026-11-16:
# "i want to select from the list of proposed codebooks and questionnaire
# what to create a doc map out of, so like i say 1 2... etc". The DOC MAP
# block of harmonization-prep and the doc map step of harmonization show the
# same table and read the answer with the same rule.

# The prompt and the flag of the label list of harmonization-prep
# (prep_screen.CHOICE_PROMPT), so the person reads one rule in both lists.
CHOICE_PROMPT = "Type all, numbers like 1-3,7, or press Enter to skip:"
WRONG_LINE = ("The answer is all, numbers from 1 to {last} like 1-3,7, or "
              "Enter. Type it again.")
CHOSEN_LINE = ("You chose {documents}: {calls} at most, about {tokens_in:,} "
               "input tokens and {tokens_out:,} output tokens (an estimate, "
               "not a measurement).")
COLUMNS = ["#", "document", "pages", "calls at most", "tokens, about"]
RIGHT = ("pages", "calls at most", "tokens, about")


def _count(number: int, word: str) -> str:
    return f"{number:,} {word}" + ("" if number == 1 else "s")


def offer_rows(offers) -> list[list[str]]:
    """The rows of the table: the number, the file, the pages, the most
    calls, and the input and output tokens together."""
    return [[str(offer.number), offer.file, f"{offer.pages:,}",
             f"{offer.calls:,}", f"{offer.tokens:,}"] for offer in offers]


def offer_table(offers) -> list[str]:
    """The table as plain lines: the header first, then one row for each
    offer. The number columns are right-aligned, and the columns are two
    spaces apart, as in the tables of the vertical screen."""
    rows = offer_rows(offers)
    if not rows:
        return []
    widths = [max([len(column)] + [len(row[index]) for row in rows])
              for index, column in enumerate(COLUMNS)]

    def shown(cells: list[str]) -> str:
        parts = []
        for index, cell in enumerate(cells):
            if COLUMNS[index] in RIGHT:
                parts.append(cell.rjust(widths[index]))
            else:
                parts.append(cell.ljust(widths[index]))
        return "  ".join(parts).rstrip()

    return [shown(COLUMNS), *(shown(row) for row in rows)]


def read_choice(answer, count: int) -> tuple[str, list[int]]:
    """What one answer to CHOICE_PROMPT means, for a list of ``count``
    documents.

    It returns ("all", every number), ("skip", []), ("some", the chosen
    numbers in order) or ("invalid", []). A space and a comma both separate
    the numbers, so "1 2", "1,2" and "1-2" give the same choice. A number
    outside 1 to ``count`` makes the whole answer invalid, because a map of
    other documents than the person named is worse than a second question.
    Enter means skip, because silence is no."""
    import re  # noqa: PLC0415

    text = str(answer or "").strip().lower()
    if not text:
        return "skip", []
    if text == "all":
        return "all", list(range(1, count + 1))
    text = re.sub(r"\s*-\s*", "-", text)
    numbers: set[int] = set()
    for token in re.split(r"[\s,]+", text):
        if not token:
            continue
        first, dash, last = token.partition("-")
        if not dash:
            last = first
        # CHANGED (2026-11-21, check of release 26): isdecimal replaces
        # isdigit. "²" passes isdigit, but int("²") raises ValueError. The
        # key "²" is on the French AZERTY keyboard. int also raises
        # ValueError on a number of more than 4300 digits, so the except
        # catches that case too.
        if not (first.isdecimal() and last.isdecimal()):
            return "invalid", []
        try:
            low, high = int(first), int(last)
        except ValueError:
            return "invalid", []
        # A range past the list is invalid here, before the set holds it,
        # so "1-999999999" does not fill the memory.
        if low > high or low < 1 or high > count:
            return "invalid", []
        numbers.update(range(low, high + 1))
    if not numbers or min(numbers) < 1 or max(numbers) > count:
        return "invalid", []
    return "some", sorted(numbers)


def wrong_line(count: int) -> str:
    return WRONG_LINE.format(last=count)


def chosen_line(plan) -> str:
    """The estimate of the chosen documents (a plan of docmap_mapper.select)."""
    import docmap_mapper  # noqa: PLC0415

    tokens_in, tokens_out = docmap_mapper.estimate(plan)
    return CHOSEN_LINE.format(documents=_count(len(plan.to_map), "document"),
                              calls=_count(plan.max_calls, "call"),
                              tokens_in=tokens_in, tokens_out=tokens_out)


def map_lines(held: dict) -> list[str]:
    try:
        return _map_lines(held)
    except Exception:
        name = str((held.get("document") or {}).get("file", "document"))
        return [f"⚑ {name}   map failed: read by pages"]


def _codebook_lines(held: dict, flags: list[str]) -> list[str]:
    """The map view of a codebook map (Added 2026-10-17, codebook map):
    the count of the variables, and for each agent its count and pages."""
    name = held["document"]["file"]
    if held["document"].get("problem"):
        return [f"⚑ {name}   could not be read", *flags]
    if not blocks.has_blocks(held):
        if any(flag.get("code") == "fallback_pages" for flag in held.get("flags", [])):
            return flags
        return [f"{name}   no map: read whole", *flags]
    free = held.get("reading", {}).get("reason") == blocks.CODEBOOK_ROWS
    # CHANGED (2026-10-20, codebook tabs): a codebook mapped by tab.
    head = (f"✓ {name}   {blocks.tab_count(held)} tabs mapped" if blocks.tab_count(held)
            else f"✓ {name}   {blocks.question_count(held)} variables mapped")
    if free:
        head += " for free"
    if held.get("status") == store.PARTIAL:
        head += "; some pages are not mapped"
    lines = [head]
    missing = []
    for agent in topics.AGENTS:
        section = held.get("sections", {}).get(agent)
        if not section:
            missing.append(agent)
            continue
        pages = _pages_of(section.get("pages", []))
        page_text = ("page " if len(set(pages)) == 1 else "pages ") + _ranges(pages)
        count = len(section.get("blocks", []))
        lines.append(f"  {agent:<5} {count} {'variable' if count == 1 else 'variables'}   {page_text}")
    if missing and not free:
        lines.append("  " + ", ".join(missing) + "   not in this file")
    return [*lines, *flags]


def _map_lines(held: dict) -> list[str]:
    name = held["document"]["file"]
    flags = ["⚑ " + flag["said"] for flag in held.get("flags", [])]
    if blocks.is_codebook(held):
        return _codebook_lines(held, flags)
    if not blocks.has_blocks(held):
        if any(flag.get("code") == "fallback_pages" for flag in held.get("flags", [])):
            return flags
        mode = held.get("reading", {}).get("mode", "pages")
        return [f"{name}   {'whole' if mode == 'attach' else 'by page'}", *flags]
    lines = [f"✓ {name}   {blocks.question_count(held)} questions mapped"]
    missing = []
    for agent in topics.AGENTS:
        section = held.get("sections", {}).get(agent)
        if not section:
            missing.append(agent)
            continue
        pages = _pages_of(section.get("pages", []))
        page_text = ("page " if len(set(pages)) == 1 else "pages ") + _ranges(pages)
        details = []
        age = section.get("min_age") or {}
        period = section.get("reference_period") or {}
        skip = section.get("skip_rules") or {}
        if age.get("value") is not None and age.get("check") != "refuted":
            details.append(f"age {age['value']}+")
        if period.get("value") and period.get("check") != "refuted":
            details.append(str(period["value"]))
        if skip.get("page") and skip.get("check") != "refuted":
            details.append(f"skips on page {skip['page']}")
        ids = ", ".join(section.get("blocks", []))
        lines.append(f"  {agent:<5} {ids}   {page_text}" + ("   " + " · ".join(details) if details else ""))
    if missing:
        lines.append("  " + ", ".join(missing) + "   not in this file")
    return [*lines, *flags]


def plan_lines(plan) -> list[str]:
    lines = []
    for document in plan.documents:
        held = store.load(plan.folder, document.sha256)
        if held:
            lines.extend(map_lines(held))
    return lines


def show_lines(lines, emit, color=None) -> None:
    for line in lines:
        mark = line.lstrip()
        tone = "y" if mark.startswith("⚑") else "g" if mark.startswith("✓") else None
        emit(color(tone, line) if tone and color else line)


def live_lines(slice_: dict | None) -> list[str]:
    if not slice_:
        return []
    # CHANGED (2026-10-17, codebook map): a codebook entry gives the count
    # of its variables, not each name.
    return [f"▶ {item.get('section', slice_['section'])} find   reading "
            + (f"{len(item['blocks'])} {'variable' if len(item['blocks']) == 1 else 'variables'} "
               f"of {item.get('file', 'the codebook')}" if item.get("codebook")
               else ", ".join(item["blocks"]))
            + f" (pages {item.get('pages', '?')})"
            for item in slice_.get("documents", []) if item.get("blocks")]
