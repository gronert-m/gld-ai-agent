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
