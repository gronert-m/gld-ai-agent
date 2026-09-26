"""A scripted gateway for the plan agent tests.

The fake speaks the Responses API in server state, like the bank
gateway, and it checks the tool protocol with the readiness test
fakes' own checker (protocol_fakes.check_responses). Each step is one
reply:

  ("calls", [(name, args), ...])  a completed reply with tool calls
  ("text", words)                 a completed text reply, no call
  ("cut", [(name, args), ...])    an incomplete reply (max_output_tokens)
                                  with tool calls
  ("cut_text", words)             an incomplete reply with part of a text
  ("empty",)                      a completed reply with no output
  ("error", exception)            the request raises the exception
  ("interrupt",)                  the request raises KeyboardInterrupt
  ("run", function, step)         the request calls the function, then
                                  answers with the step

``connected(gateway)`` wires the real readiness_chat.build_runner to
the fake: it patches wb_auth.team_name, wb_auth.company_client and
wb_auth.company_model, and gld_settings.get gives the defaults (the
Responses API, server state). So a test drives the real plan session,
the real dispatch and the real runner. No network call and no model
call happens.

No test module is collected from this file. The tests import it.
"""
from __future__ import annotations

import contextlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
READINESS_TESTS = HERE.parents[1] / "readiness" / "tests"
if str(READINESS_TESTS) not in sys.path:
    sys.path.insert(0, str(READINESS_TESTS))

import protocol_fakes  # noqa: E402

INPUT_TOKENS = 1000
OUTPUT_TOKENS = 50


class Gateway:
    """The scripted Responses gateway. ``requests`` keeps every request
    as plain data, so a test can read what the model was sent.
    ``usage=False`` gives replies with no usage block."""

    def __init__(self, steps, *, usage: bool = True) -> None:
        self.steps = list(steps)
        self.usage = usage
        self.requests: list[dict] = []
        self.store: dict[str, list] = {}
        self.rejections: list[str] = []
        self._counter = 0
        self.responses = SimpleNamespace(create=self._create)

    def _new_id(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}_{self._counter}"

    def _reject(self, message: str) -> None:
        self.rejections.append(message)
        raise protocol_fakes.BadRequestError(message)

    def _create(self, model, instructions, input, tools,
                previous_response_id=None, **kwargs):
        items = protocol_fakes.plain(input)
        self.requests.append({"instructions": instructions, "input": items,
                              "tools": protocol_fakes.plain(tools),
                              "previous_response_id": previous_response_id})
        history: list = []
        if previous_response_id is not None:
            if previous_response_id not in self.store:
                self._reject(f"Previous response with id "
                             f"'{previous_response_id}' not found.")
            history = self.store[previous_response_id]
        context = history + items
        protocol_fakes.check_responses(context, self._reject)
        step = self.steps.pop(0) if self.steps else ("text", "finished")
        if step[0] == "run":
            step[1]()
            step = step[2]
        kind = step[0]
        if kind == "error":
            raise step[1]
        if kind == "interrupt":
            raise KeyboardInterrupt
        response_id = self._new_id("resp")
        output: list = []
        stored: list = []
        status = "completed"
        details = None
        text = None
        if kind in ("calls", "cut"):
            for name, args in step[1]:
                call_id = self._new_id("call")
                arguments = (args if isinstance(args, str)
                             else json.dumps(args))
                output.append(SimpleNamespace(
                    type="function_call", call_id=call_id, name=name,
                    arguments=arguments, status="completed",
                    id=self._new_id("fc")))
                stored.append({"type": "function_call", "call_id": call_id,
                               "name": name, "arguments": arguments})
            if kind == "cut":
                status = "incomplete"
                details = SimpleNamespace(reason="max_output_tokens")
        elif kind in ("text", "cut_text"):
            text = step[1]
            block = SimpleNamespace(type="output_text", text=text)
            output.append(SimpleNamespace(type="message", content=[block],
                                          status="completed",
                                          id=self._new_id("msg")))
            stored.append({"role": "assistant",
                           "content": [{"type": "output_text",
                                        "text": text}]})
            if kind == "cut_text":
                status = "incomplete"
                details = SimpleNamespace(reason="max_output_tokens")
        elif kind != "empty":
            raise ValueError(f"unknown fake step {kind!r}")
        self.store[response_id] = context + stored
        usage = (SimpleNamespace(input_tokens=INPUT_TOKENS,
                                 output_tokens=OUTPUT_TOKENS)
                 if self.usage else None)
        return SimpleNamespace(id=response_id, status=status,
                               incomplete_details=details, output=output,
                               output_text=text, usage=usage)

    # -- what the model was sent ---------------------------------------

    def user_texts(self) -> list[str]:
        """Every user message the runner sent, in order."""
        texts = []
        for request in self.requests:
            for item in request["input"]:
                if isinstance(item, dict) and item.get("role") == "user":
                    content = item.get("content")
                    texts.append(content if isinstance(content, str)
                                 else json.dumps(content))
        return texts

    def outputs(self) -> list[str]:
        """Every tool answer the runner sent, in order."""
        return [str(item.get("output")) for request in self.requests
                for item in request["input"]
                if isinstance(item, dict)
                and item.get("type") == "function_call_output"]

    def sent(self) -> str:
        """Everything that the runner sent, as one text."""
        return json.dumps(self.requests, default=str)


@contextlib.contextmanager
def connected(gateway, *, team: str = "fixture-team"):
    """The real gateway runner, wired to the fake (server state)."""
    import readiness_chat as rc  # noqa: PLC0415
    import wb_auth  # noqa: PLC0415

    with mock.patch.object(wb_auth, "team_name", return_value=team), \
            mock.patch.object(wb_auth, "company_client",
                              return_value=gateway) as client, \
            mock.patch.object(wb_auth, "company_model",
                              return_value="gpt-fake"), \
            mock.patch.object(rc.gld_settings, "get",
                              side_effect=lambda name, default="": default):
        yield client
