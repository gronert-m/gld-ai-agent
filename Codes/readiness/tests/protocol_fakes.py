"""Fake model clients that check the tool protocol like the real APIs.

Each fake plays a fixed script of model steps. It checks every request
before it answers, and it raises a 400-like BadRequestError when an
earlier tool call has no answer, exactly where the real API does:

  * Responses, server state and client state: every function_call needs
    a function_call_output before the next user message. The server
    history of previous_response_id counts, so a retry that continues
    from a response with an open call fails with "No tool output found
    for function call <id>." That is the live gateway failure.
  * Anthropic Messages: every tool_use needs a tool_result, first in the
    next user message, and the roles must alternate.
  * Chat completions: an assistant message with tool_calls needs one
    role "tool" message per tool_call_id right after it.

A step is a list of (tool name, arguments) pairs, which becomes one
reply with those tool calls, or a string, which becomes a text reply. A
rejected request uses no step. ``fault`` is an optional callable that
gets the 1-based request number after the checks pass and may return an
exception to raise, for a provider outage.

No test module is collected from this file. The tests import it.
"""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace
from unittest import mock

TRANSPORTS = ("responses_server", "responses_client", "chat", "anthropic")


class BadRequestError(Exception):
    """The fake 400. The SDKs use the same class name."""

    status_code = 400

    def __init__(self, message: str) -> None:
        super().__init__(
            "Error code: 400 - {'error': {'message': "
            f"{message!r}, 'type': 'invalid_request_error', "
            "'param': 'input', 'code': None}}")
        self.message = message


class InternalServerError(Exception):
    """The fake 500, for a provider outage."""

    status_code = 500


def plain(value):
    """A deep copy of a request as plain dicts and lists."""
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    if isinstance(value, SimpleNamespace):
        return {key: plain(item) for key, item in vars(value).items()
                if not callable(item)}
    return value


class _ScriptedModel:
    def __init__(self, steps, fault=None) -> None:
        self.steps = [json.loads(json.dumps(step)) for step in steps]
        self.fault = fault
        self.requests: list = []
        self.rejections: list[str] = []
        self.accepted = 0
        self._counter = 0

    def _new_id(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}_{self._counter}"

    def _reject(self, message: str) -> None:
        self.rejections.append(message)
        raise BadRequestError(message)

    def _after_checks(self) -> None:
        if self.fault is not None:
            error = self.fault(len(self.requests))
            if error is not None:
                raise error
        self.accepted += 1

    def _next_step(self):
        if not self.steps:
            return "the script is finished"
        return self.steps.pop(0)


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------


def check_responses(context: list, reject) -> None:
    """Every call has an output before the next user message, and every
    output answers an earlier call."""
    calls: dict[str, int] = {}
    for index, item in enumerate(context):
        if not isinstance(item, dict):
            continue
        if item.get("type") == "function_call":
            calls[item.get("call_id")] = index
        elif item.get("type") == "function_call_output":
            if item.get("call_id") not in calls:
                reject("No tool call found for function call output with "
                       f"call_id {item.get('call_id')}.")
    for call_id, index in calls.items():
        answered = False
        for item in context[index + 1:]:
            if not isinstance(item, dict):
                continue
            if item.get("role") == "user":
                break
            if (item.get("type") == "function_call_output"
                    and item.get("call_id") == call_id):
                answered = True
                break
        if not answered:
            reject(f"No tool output found for function call {call_id}.")


class FakeResponses(_ScriptedModel):
    def __init__(self, steps, fault=None) -> None:
        super().__init__(steps, fault)
        self.store: dict[str, list] = {}
        self.responses = SimpleNamespace(create=self._create)

    def _create(self, model, instructions, input, tools,
                previous_response_id=None, **kwargs):
        items = plain(input)
        self.requests.append({"input": items,
                              "previous_response_id": previous_response_id})
        for number, item in enumerate(items):
            if isinstance(item, dict):
                for field in ("status", "id"):
                    if field in item:
                        self._reject(f"Unknown parameter: "
                                     f"'input[{number}].{field}'.")
        history: list = []
        if previous_response_id is not None:
            if previous_response_id not in self.store:
                self._reject(f"Previous response with id "
                             f"'{previous_response_id}' not found.")
            history = self.store[previous_response_id]
        context = history + items
        check_responses(context, self._reject)
        self._after_checks()

        step = self._next_step()
        response_id = self._new_id("resp")
        usage = SimpleNamespace(input_tokens=10, output_tokens=2)
        if isinstance(step, str):
            block = SimpleNamespace(type="output_text", text=step)
            output = [SimpleNamespace(type="message", content=[block],
                                      status="completed",
                                      id=self._new_id("msg"))]
            stored = [{"role": "assistant",
                       "content": [{"type": "output_text", "text": step}]}]
            text = step
        else:
            output, stored = [], []
            for name, args in step:
                call_id = self._new_id("call")
                arguments = json.dumps(args)
                output.append(SimpleNamespace(
                    type="function_call", call_id=call_id, name=name,
                    arguments=arguments, status="completed",
                    id=self._new_id("fc")))
                stored.append({"type": "function_call", "call_id": call_id,
                               "name": name, "arguments": arguments})
            text = None
        self.store[response_id] = context + stored
        return SimpleNamespace(id=response_id, status="completed",
                               output=output, output_text=text, usage=usage)


# ---------------------------------------------------------------------------
# Anthropic Messages
# ---------------------------------------------------------------------------


def check_anthropic(messages: list, reject) -> None:
    if not messages or messages[0].get("role") != "user":
        reject("messages: the first message must use the user role")
    if messages[-1].get("role") != "user":
        reject("messages: the final message must use the user role")
    for index, message in enumerate(messages):
        role = message.get("role")
        if index and role == messages[index - 1].get("role"):
            reject(f"messages: roles must alternate between \"user\" and "
                   f"\"assistant\", but found multiple \"{role}\" roles "
                   "in a row")
        blocks = message.get("content")
        blocks = blocks if isinstance(blocks, list) else []
        if role == "assistant":
            ids = [b.get("id") for b in blocks if b.get("type") == "tool_use"]
            if not ids:
                continue
            following = (messages[index + 1]
                         if index + 1 < len(messages) else {})
            answers = following.get("content")
            answers = answers if isinstance(answers, list) else []
            lead = []
            for block in answers:
                if block.get("type") != "tool_result":
                    break
                lead.append(block.get("tool_use_id"))
            missing = [i for i in ids if i not in lead]
            if missing:
                reject(f"messages.{index + 1}: `tool_use` ids were found "
                       "without `tool_result` blocks immediately after: "
                       + ", ".join(missing) + ". Each `tool_use` block "
                       "must have a corresponding `tool_result` block in "
                       "the next message.")
        else:
            results = [b.get("tool_use_id") for b in blocks
                       if b.get("type") == "tool_result"]
            if not results:
                continue
            previous = messages[index - 1] if index else {}
            owner = previous.get("content")
            owner = owner if isinstance(owner, list) else []
            known = {b.get("id") for b in owner if b.get("type") == "tool_use"}
            for tool_use_id in results:
                if tool_use_id not in known:
                    reject(f"messages.{index}.content: unexpected "
                           f"`tool_use_id` found in `tool_result` blocks: "
                           f"{tool_use_id}. Each `tool_result` block must "
                           "have a corresponding `tool_use` block in the "
                           "previous message.")
            other_seen = False
            for block in blocks:
                if block.get("type") != "tool_result":
                    other_seen = True
                elif other_seen:
                    reject(f"messages.{index}: `tool_result` blocks must "
                           "come before any other content")


class FakeAnthropic(_ScriptedModel):
    def __init__(self, steps, fault=None) -> None:
        super().__init__(steps, fault)
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        messages = plain(kwargs["messages"])
        self.requests.append(messages)
        check_anthropic(messages, self._reject)
        self._after_checks()
        step = self._next_step()
        usage = SimpleNamespace(input_tokens=10, output_tokens=2)
        if isinstance(step, str):
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text=step)],
                stop_reason="end_turn", usage=usage)
        content = [SimpleNamespace(type="tool_use", id=self._new_id("toolu"),
                                   name=name, input=args)
                   for name, args in step]
        return SimpleNamespace(content=content, stop_reason="tool_use",
                               usage=usage)


# ---------------------------------------------------------------------------
# chat completions
# ---------------------------------------------------------------------------


def check_chat(messages: list, reject) -> None:
    for index, message in enumerate(messages):
        role = message.get("role")
        if role == "assistant" and message.get("tool_calls"):
            ids = [call.get("id") for call in message["tool_calls"]]
            end = index + 1
            answered = []
            while end < len(messages) and messages[end].get("role") == "tool":
                answered.append(messages[end].get("tool_call_id"))
                end += 1
            missing = [i for i in ids if i not in answered]
            if missing:
                reject("An assistant message with 'tool_calls' must be "
                       "followed by tool messages responding to each "
                       "'tool_call_id'. The following tool_call_ids did "
                       "not have response messages: " + ", ".join(missing))
        if role == "assistant" and message.get("content") is None \
                and not message.get("tool_calls"):
            reject(f"Invalid value for 'messages[{index}].content': "
                   "expected a string, got null.")
        if role == "tool":
            owner = index - 1
            while owner >= 0 and messages[owner].get("role") == "tool":
                owner -= 1
            source = messages[owner] if owner >= 0 else {}
            known = {call.get("id")
                     for call in source.get("tool_calls") or []} \
                if source.get("role") == "assistant" else set()
            if message.get("tool_call_id") not in known:
                reject("Invalid parameter: messages with role 'tool' must "
                       "be a response to a preceeding message with "
                       "'tool_calls'.")


def _chat_call(call_id: str, name: str, arguments: str):
    dumped = {"id": call_id, "type": "function",
              "function": {"name": name, "arguments": arguments}}
    return SimpleNamespace(
        id=call_id, type="function",
        function=SimpleNamespace(name=name, arguments=arguments),
        model_dump=lambda: json.loads(json.dumps(dumped)))


class FakeChatCompletions(_ScriptedModel):
    def __init__(self, steps, fault=None) -> None:
        super().__init__(steps, fault)
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create))

    def _create(self, model, messages, tools, **kwargs):
        snapshot = plain(messages)
        self.requests.append(snapshot)
        check_chat(snapshot, self._reject)
        self._after_checks()
        step = self._next_step()
        usage = SimpleNamespace(prompt_tokens=10, completion_tokens=2)
        if isinstance(step, str):
            message = SimpleNamespace(content=step, tool_calls=None)
        else:
            message = SimpleNamespace(
                content=None,
                tool_calls=[_chat_call(self._new_id("call"), name,
                                       json.dumps(args))
                            for name, args in step])
        return SimpleNamespace(choices=[SimpleNamespace(message=message)],
                               usage=usage)


# ---------------------------------------------------------------------------
# construction and reading
# ---------------------------------------------------------------------------


def make_client(transport: str, steps, fault=None):
    if transport in ("responses_server", "responses_client"):
        return FakeResponses(steps, fault)
    if transport == "chat":
        return FakeChatCompletions(steps, fault)
    if transport == "anthropic":
        return FakeAnthropic(steps, fault)
    raise ValueError(transport)


SETTINGS = {
    "responses_server": {},
    "responses_client": {"MAIFACTORY_STATE": "client"},
    "chat": {"MAIFACTORY_API": "chat"},
}


def build_runner(transport: str, client, system_text: str, tools, dispatch):
    """The real readiness_chat.build_runner, wired to the fake client."""
    import readiness_chat as rc  # noqa: PLC0415
    import wb_auth  # noqa: PLC0415

    if transport == "anthropic":
        module = SimpleNamespace(Anthropic=lambda: client)
        with mock.patch.dict(sys.modules, {"anthropic": module}):
            return rc.build_runner("anthropic", system_text, tools, dispatch)
    settings = SETTINGS[transport]
    with mock.patch.object(wb_auth, "company_client", return_value=client), \
            mock.patch.object(wb_auth, "company_model",
                              return_value="gpt-fake"), \
            mock.patch.object(rc.gld_settings, "get",
                              side_effect=lambda name, default=None:
                              settings.get(name, default)):
        return rc.build_runner("company", system_text, tools, dispatch)


def tail(transport: str, request) -> list[tuple[str, str]]:
    """The new items of one request, in order, as (kind, text) pairs.

    kind is "output" for a tool answer and "user" for user text. The new
    items are the ones after the model's last reply in the request.
    """
    out: list[tuple[str, str]] = []
    if transport == "responses_server":
        items = request["input"]
    elif transport == "responses_client":
        items = request["input"]
        last = -1
        for index, item in enumerate(items):
            if item.get("type") == "function_call" \
                    or item.get("role") == "assistant":
                last = index
        items = items[last + 1:]
    else:
        messages = request
        last = -1
        for index, message in enumerate(messages):
            if message.get("role") == "assistant":
                last = index
        items = messages[last + 1:]
    for item in items:
        if item.get("type") == "function_call_output":
            out.append(("output", str(item.get("output"))))
        elif item.get("role") == "tool":
            out.append(("output", str(item.get("content"))))
        elif item.get("role") == "user":
            content = item.get("content")
            if isinstance(content, str):
                out.append(("user", content))
                continue
            for block in content or []:
                if block.get("type") == "tool_result":
                    out.append(("output", str(block.get("content"))))
                elif block.get("type") == "text":
                    out.append(("user", str(block.get("text"))))
    return out


def outputs(transport: str, request) -> list[str]:
    return [text for kind, text in tail(transport, request)
            if kind == "output"]
