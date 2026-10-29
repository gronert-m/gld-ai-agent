"""The one shared block of rules for the form of a reply to the person.

Added (2026-10-15, reply style, item 1). Owner, 2026-10-15: "I dont want
any prose limit.. They should share the same block I agree". The block is
the file reply-rules.md beside this module. It has no word limit.

Three places put a prompt together, and each adds the block at its end, so
that it is the last rule that the model reads:

* readiness_chat.system_text_for: the readiness, prep, plan and doc-check
  chats;
* wba.build_system_text: wba;
* card_conversation.CardConversation._prompt_text: [s] in question mode,
  in change mode and on the lstatus card.

CHANGED (2026-10-28, stale texts): the list named a fourth place,
benchmark_compare.CompareSession, the comparison reply. The check audit of
2026-10-27 removed that module and card-compare.md.

readiness_chat.build_runner never adds it, because build_runner also builds
the agents that answer in JSON (the key, duplicate, fill and label agents).

No model call, no network call and no file write happens here.
"""
from __future__ import annotations

from pathlib import Path

RULES_FILE = Path(__file__).resolve().parent / "reply-rules.md"


def reply_rules() -> str:
    """The text of the block, with no blank line at its ends."""
    return RULES_FILE.read_text(encoding="utf-8").strip("\n")


def with_reply_rules(text: str) -> str:
    """``text``, one blank line, then the block. The block is the end of
    the result. The end of ``text`` keeps its words; only its final line
    breaks are replaced by the one blank line."""
    return str(text).rstrip("\n") + "\n\n" + reply_rules() + "\n"
