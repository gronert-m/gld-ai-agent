"""Free reading choices and line pointers. Failure keeps whole-page access."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import docmap_outline as outline
import docmap_store as store
import docmap_topics as topics

MARGIN = 3
IMAGE_TOKENS = 3000
REQUEST_TOKENS = 1000
MAPPING_OUTPUT_TOKENS = 3000
_MEASURES: dict[tuple, dict] = {}


def usable_text(text: str | None) -> bool:
    return len((text or "").strip()) >= outline.document_text.IMAGE_TEXT_CHARS and "\x00" not in (text or "")


def decide(pages: outline.Pages, *, agents: int = 9, limit: int | None = None) -> dict:
    """Estimate before a paid read. Costs are assumptions, not billed tokens.

    Each agent is estimated to read one equal share, with 25% overlap for
    filters and margins. Each share adds one request. The map adds one read
    and 3,000 output tokens. Images use the existing map estimate.
    """
    import gld_settings
    import session_limits

    threshold = gld_settings.heavy_page_tokens()
    tokens = [int((len(text or "") + 3) // 4) for text in pages.texts]
    scans = [i for i, text in enumerate(pages.texts, 1) if not usable_text(text)]
    image_count = len(set(pages.image_pages) | set(scans))
    total = sum(tokens) + IMAGE_TOKENS * image_count
    attach = max(1, agents) * total
    blocks = int(total * 2.25) + (max(1, agents) + 1) * REQUEST_TOKENS + MAPPING_OUTPUT_TOKENS
    measures = {"pages": len(tokens), "text_tokens": tokens, "scan_pages": scans,
                "heavy_page_tokens": threshold, "attach_estimate": attach,
                "blocks_estimate": blocks}
    try:
        limit = session_limits.attach_max_pages() if limit is None else limit
    except ValueError:
        limit = 0
    if pages.problem or not tokens or not any(tokens):
        mode, reason = "pages", "text_unknown"
    elif len(tokens) > limit:
        mode, reason = "pages", "above_attach_limit"
    elif max(tokens) >= threshold and blocks < attach:
        mode, reason = "blocks", "dense_text"
    elif max(tokens) < threshold and not scans:
        mode, reason = "attach", "light"
    else:
        mode, reason = "pages", "text_unknown" if scans else "fallback"
    return {"mode": mode, "reason": reason, "decided_by": "code", "measures": measures}


def measure(path: Path, sha: str = "") -> dict:
    """Read once per unchanged PDF and threshold in this process. No write."""
    import gld_settings
    import session_limits

    try:
        stat = path.stat()
        key = (str(path), sha, stat.st_size, stat.st_mtime_ns,
               gld_settings.heavy_page_tokens(), session_limits.attach_max_pages())
        if key not in _MEASURES:
            _MEASURES[key] = decide(outline.read_pages(path))
        return copy.deepcopy(_MEASURES[key])
    except Exception:
        return decide(outline.Pages(problem="Text measure unavailable"), limit=0)


def select(blocks: list[dict], ids: list[str]) -> list[dict]:
    """Resolve ids and ranges in the model's order. Never infer boundaries."""
    names = [block["block_id"] for block in blocks]
    chosen = []
    for name in ids:
        if name in names:
            selected = [blocks[names.index(name)]]
        else:
            selected = []
            for first, start in enumerate(names):
                for last in range(first, len(names)):
                    if name == f"{start}-{names[last]}":
                        selected = blocks[first:last + 1]
                        break
                if selected:
                    break
        for block in selected:
            if block not in chosen:
                chosen.append(block)
    return chosen


def keep(entry: Any, texts: list[str]) -> dict | None:
    """Read pointers from a block answer. Unusable pointers mean pages.

    This is parsing only. No quote search, semantic boundary check, or retry.
    A line past the end stays: the read tool returns its whole page.
    """
    try:
        result = copy.deepcopy(entry)
        blocks = result["blocks"]
        if not isinstance(blocks, list) or not blocks:
            return None
        seen = set()
        for block in blocks:
            name = block["block_id"]
            if not isinstance(name, str) or not name.strip() or name in seen:
                return None
            seen.add(name)
            if block["kind"] not in {"question", "heading", "table", "note"}:
                return None
            if block["agent"] not in (*topics.AGENTS, None):
                return None
            for field in ("page", "first_line", "end_page", "last_line"):
                if type(block[field]) is not int or block[field] < 1:
                    return None
            if not block["page"] <= block["end_page"] <= len(texts):
                return None
            if block["page"] == block["end_page"] and block["first_line"] > block["last_line"]:
                return None
            block["lines_on_page"] = len((texts[block["page"] - 1] or "").splitlines())
        sections = result.get("sections", {})
        if not isinstance(sections, dict):
            return None
        for agent, section in sections.items():
            if agent not in topics.AGENTS or not isinstance(section, dict):
                return None
            ids = section.get("blocks", [])
            if not isinstance(ids, list) or any(not isinstance(value, str) for value in ids):
                return None
            if not ids:
                ids = [block["block_id"] for block in blocks if block["agent"] == agent]
            if any(not select(blocks, [name]) for name in ids):
                return None
            section["blocks"] = ids
            section["pages"] = [[b["page"], b["end_page"]] for b in select(blocks, ids)]
        # Preserve blocks even if the model omitted the section entry.
        for agent in topics.AGENTS:
            own = [b for b in blocks if b["agent"] == agent]
            if own and agent not in sections:
                sections[agent] = {"blocks": [b["block_id"] for b in own],
                                   "pages": [[b["page"], b["end_page"]] for b in own],
                                   "filter": [], "not_printed": []}
        result["sections"] = sections
        return result
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def excerpt(block: dict, page: int, text: str | None) -> dict:
    """Cut raw extracted lines, with three lines of context on both ends."""
    lines = (text or "").splitlines()
    count = len(lines)
    first = block["first_line"] if page == block["page"] else 1
    last = block["last_line"] if page == block["end_page"] else count
    whole = not count or first > count or last > count
    low, high = (1, count) if whole else (max(1, first - MARGIN), min(count, last + MARGIN))
    note = (f"whole page {page}: the question pointer has no usable lines"
            if whole else f"excerpt of page {page}, lines {low}-{high} of {count}: "
            "read the whole page if the question looks cut")
    return {"block_id": block["block_id"], "page": page,
            "lines": f"{low}-{high}", "lines_on_page": count,
            "note": note, "text": "\n".join(lines[low - 1:high])}


def flag(held: dict, code: str, *, agent: str | None = None,
         page: int | None = None) -> dict | None:
    """Add one code-written, value-free flag for this document and place."""
    name = held.get("document", {}).get("file", "document")
    said = {"fallback_pages": f"{name}   map failed: read by pages",
            "scan_page": f"{name}   page {page} is a scan: read whole",
            "read_past": f"{agent} also used page {page}, which its map did not cover: added to the next map"}[code]
    flags = held.setdefault("flags", [])
    if any((item.get("code"), item.get("agent"), item.get("page")) ==
           (code, agent, page) for item in flags):
        return None
    item = {"code": code, "agent": agent, "page": page, "said": said}
    flags.append(item)
    return item


def save_flag(folder: Path | None, held: dict, code: str, **kwargs: Any) -> dict | None:
    if code == "fallback_pages":
        held.setdefault("reading", {}).update(mode="pages", reason="fallback")
        held["status"] = store.OUTLINE_ONLY
    item = flag(held, code, **kwargs)
    if item and folder is not None:
        try:
            latest = store.load(folder, held["document"]["sha256"]) or held
            if latest is not held:
                if code == "fallback_pages":
                    latest.setdefault("reading", {}).update(mode="pages", reason="fallback")
                    latest["status"] = store.OUTLINE_ONLY
                flag(latest, code, **kwargs)
            store.save(folder, latest)
        except Exception:
            pass
    return item


def load_for(survey: Path, sha: str) -> dict | None:
    """A current map, or None. No new checks can stop a find."""
    try:
        import docmap_mapper as mapper
        held = store.load(store.folder_for(survey), sha)
        return held if store.is_valid(held, mapper.prompt_sha256()) else None
    except Exception:
        return None


def has_blocks(held: dict | None) -> bool:
    return bool(held and held.get("reading", {}).get("mode") == "blocks"
                and held.get("status") in store.MODEL_STATUSES and held.get("blocks"))


def question_count(held: dict) -> int:
    return sum(block.get("kind") == "question" for block in held.get("blocks", []))


def tool_schema() -> dict:
    return {"name": "read_blocks", "description":
            "Read mapped question ids or ranges with three context lines. "
            "Use read_questionnaire_pages whenever a question looks cut or a map does not answer.",
            "input_schema": {"type": "object", "properties": {
                "document_id": {"type": "string"},
                "block_ids": {"type": "array", "items": {"type": "string"}}},
                "required": ["document_id", "block_ids"], "additionalProperties": False}}
