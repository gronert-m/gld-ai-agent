"""A scripted gateway that can cut a reply off, for the request-log tests.

The fake speaks the Responses API in server state, like the bank
gateway, and it checks the tool protocol with the readiness test
fakes' own checker. Each step is one reply:

  ("calls", [(name, args), ...])  a completed reply with tool calls
  ("cut", [(name, text), ...])    an incomplete reply (max_output_tokens)
                                  whose call arguments stop part way
  ("cut_bare",)                   an incomplete reply with no call and
                                  no text: the reasoning used the limit
  ("malformed", [(name, text)])   a completed reply with arguments
                                  that are not JSON
  ("text", words)                 a completed text reply, no call
  ("empty",)                      a completed reply with no output

The runner is the real readiness_chat.build_runner, wired to the fake
(protocol_fakes.build_runner). No test module is collected from this
file. The tests import it. No network call and no model call happen.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace

READINESS_TESTS = Path(__file__).resolve().parents[2] / "readiness" / "tests"
if str(READINESS_TESTS) not in sys.path:
    sys.path.insert(0, str(READINESS_TESTS))

import protocol_fakes  # noqa: E402

# A string placed in the fake model's text and tool arguments. No
# persisted record may contain it.
SENTINEL = "SENTINEL_MODEL_WORDS_4711"

REASONING_TOKENS = 900


def usage(output_tokens: int = 1200) -> SimpleNamespace:
    return SimpleNamespace(
        input_tokens=5000, output_tokens=output_tokens,
        output_tokens_details=SimpleNamespace(
            reasoning_tokens=REASONING_TOKENS))


class CutOffGateway:
    """The scripted Responses gateway. ``requests`` keeps every request
    as plain data, so a test can read what the model was sent."""

    def __init__(self, steps) -> None:
        self.steps = list(steps)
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
        self.requests.append({"input": items,
                              "previous_response_id": previous_response_id})
        history = self.store.get(previous_response_id, []) \
            if previous_response_id else []
        context = history + items
        protocol_fakes.check_responses(context, self._reject)
        step = self.steps.pop(0) if self.steps else ("text", "finished")
        kind = step[0]
        response_id = self._new_id("resp")
        output: list = []
        stored: list = []
        status = "completed"
        details = None
        text = None
        if kind in ("calls", "cut", "malformed"):
            for name, args in step[1]:
                call_id = self._new_id("call")
                arguments = (json.dumps(args) if kind == "calls"
                             else str(args))
                output.append(SimpleNamespace(
                    type="function_call", call_id=call_id, name=name,
                    arguments=arguments, status="completed",
                    id=self._new_id("fc")))
                stored.append({"type": "function_call", "call_id": call_id,
                               "name": name, "arguments": arguments})
            if kind == "cut":
                status = "incomplete"
                details = SimpleNamespace(reason="max_output_tokens")
        elif kind == "cut_bare":
            status = "incomplete"
            details = SimpleNamespace(reason="max_output_tokens")
            output.append(SimpleNamespace(type="reasoning", id="rs_1",
                                          summary=[]))
        elif kind == "text":
            text = step[1]
            block = SimpleNamespace(type="output_text", text=text)
            output.append(SimpleNamespace(type="message", content=[block],
                                          status="completed",
                                          id=self._new_id("msg")))
            stored.append({"role": "assistant",
                           "content": [{"type": "output_text",
                                        "text": text}]})
        elif kind != "empty":
            raise ValueError(f"unknown fake step {kind!r}")
        self.store[response_id] = context + stored
        return SimpleNamespace(id=response_id, status=status,
                               incomplete_details=details, output=output,
                               output_text=text,
                               usage=usage(4096 if status == "incomplete"
                                           else 1200))


def runner_for(gateway: CutOffGateway, system: str, tools, dispatch,
               *, observer=None):
    """The real gateway runner, wired to the fake, server state."""
    import readiness_chat as rc  # noqa: PLC0415
    import wb_auth  # noqa: PLC0415
    from unittest import mock  # noqa: PLC0415

    with mock.patch.object(wb_auth, "company_client", return_value=gateway), \
            mock.patch.object(wb_auth, "company_model",
                              return_value="gpt-fake"), \
            mock.patch.object(rc.gld_settings, "get",
                              side_effect=lambda name, default=None: default):
        return rc.build_runner("company", system, tools, dispatch,
                               observer=observer)


def outputs_sent(gateway: CutOffGateway) -> list[str]:
    """Every function_call_output text the runner sent, in order."""
    return [str(item.get("output")) for request in gateway.requests
            for item in request["input"]
            if isinstance(item, dict)
            and item.get("type") == "function_call_output"]


def user_texts(gateway: CutOffGateway) -> list[str]:
    """Every user turn text the runner sent, in order."""
    texts = []
    for request in gateway.requests:
        for item in request["input"]:
            if isinstance(item, dict) and item.get("role") == "user":
                content = item.get("content")
                texts.append(content if isinstance(content, str)
                             else json.dumps(content))
    return texts
