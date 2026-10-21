"""Per-session request limits and document-bearing tool replies.

Request accounting happens before the SDK call, including failed attempts.
The gateway's token ledger remains separate from these hard request limits.
"""
from __future__ import annotations

import time


class BudgetExceeded(RuntimeError):
    """A request was refused before it could reach the gateway."""


class ToolResult(str):
    """Text for the tool protocol, with PDF parts for the next model input."""

    def __new__(cls, text: str, documents=()):
        obj = super().__new__(cls, text)
        obj.documents = tuple(documents)
        return obj


class RequestControl:
    def __init__(self):
        self.usage = {"requests": 0, "input_tokens": 0, "output_tokens": 0}
        self.limit = None
        self.deadline = None
        self.clock = time.monotonic
        self.should_stop = lambda: False
        # Preserve attachments if a later tool in the same reply is interrupted.
        # Their tool outputs may already be in history when the caller resumes.
        self.pending_documents = []
        # CHANGED (2026-10-01, B4b item 28): text lines for the next model
        # request. The turn functions send them as one user message after
        # the tool replies of a reply with calls (the last-request notice
        # of the harmonization sessions).
        self.pending_notes = []
        # CHANGED (2026-10-03, hotfix): the hook that hears the start (the
        # request number) and the end (0) of each request. The turn
        # functions of readiness_chat call it; None calls nothing.
        self.wait_hook = None
        # CHANGED (2026-10-08, s-start-speed): the time of the send of
        # request 1 on readiness_chat.start_clock, or None before it. The
        # log row of request 1 reads it (prep_seconds).
        self.first_sent = None
        # CHANGED (2026-10-20, find limit): the request limit that the
        # session gave to configure, or None. The turn functions of
        # readiness_chat read it (_turn_rounds), so a session with a limit
        # above readiness_chat.MAX_TOOL_ROUNDS can use its whole limit in
        # one turn.
        self.turn_rounds = None

    def configure(self, *, max_requests: int | None = None, deadline=None,
                  clock=time.monotonic, should_stop=None):
        """Set the session hooks. ``max_requests`` None means no
        request limit; a session without budgets still stops cleanly
        through ``should_stop``."""
        if max_requests is None:
            self.limit = None
            self.turn_rounds = None
        else:
            if max_requests < 0:
                raise ValueError("max_requests must be nonnegative")
            self.limit = self.usage["requests"] + int(max_requests)
            self.turn_rounds = int(max_requests)
        self.deadline = deadline
        self.clock = clock
        self.should_stop = should_stop or (lambda: False)

    @property
    def bounded(self):
        return self.limit is not None or self.deadline is not None

    def begin_request(self):
        if self.should_stop():
            return False
        if self.deadline is not None and self.clock() >= self.deadline:
            raise BudgetExceeded("the time budget is spent; no further model request was sent")
        if self.limit is not None and self.usage["requests"] >= self.limit:
            raise BudgetExceeded("the model request budget is spent; no further model request was sent")
        self.usage["requests"] += 1
        return True

    def client_for_request(self, client):
        # SDK retries are HTTP requests too, always. Let the caller handle
        # an error rather than spending several invisible attempts inside
        # one create(), whether or not the session carries a budget.
        options = {"max_retries": 0}
        if self.deadline is not None:
            remaining = self.deadline - self.clock()
            if remaining <= 0:
                raise BudgetExceeded("the time budget is spent; no further model request was sent")
            options["timeout"] = remaining
        return client.with_options(**options) if hasattr(client, "with_options") else client

    def observe(self, usage):
        for ours, names in (("input_tokens", ("input_tokens", "prompt_tokens")),
                            ("output_tokens", ("output_tokens", "completion_tokens"))):
            for name in names:
                value = usage.get(name) if isinstance(usage, dict) else getattr(usage, name, None)
                if value is not None:
                    self.usage[ours] += int(value or 0)
                    break


def document_message(documents, *, transport):
    """Attach actual PDF bytes; paths and extracted text are not substitutes."""
    content = []
    for doc in documents:
        if doc.get("type") != "input_file" or not str(doc.get("file_data", "")).startswith(
                "data:application/pdf;base64,"):
            raise ValueError("questionnaire page retrieval requires an attached PDF")
        if transport == "responses":
            content.append(dict(doc))
        elif transport == "chat":
            content.append({"type": "file", "file": {
                "filename": doc["filename"], "file_data": doc["file_data"]}})
        else:
            raise ValueError(f"document inputs are unsupported by transport {transport!r}")
    return {"role": "user", "content": content}
