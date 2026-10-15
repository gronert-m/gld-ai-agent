"""Short console views shared by readiness and the free map command."""
from __future__ import annotations

import docmap_blocks as blocks
import docmap_store as store
import docmap_topics as topics
from docmap_use import _ranges, _pages_of


def decision_lines(plan) -> list[str]:
    lines = []
    for document in plan.documents:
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


def _map_lines(held: dict) -> list[str]:
    name = held["document"]["file"]
    flags = ["⚑ " + flag["said"] for flag in held.get("flags", [])]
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
    return [f"▶ {item.get('section', slice_['section'])} find   reading "
            f"{', '.join(item['blocks'])} (pages {item.get('pages', '?')})"
            for item in slice_.get("documents", []) if item.get("blocks")]
