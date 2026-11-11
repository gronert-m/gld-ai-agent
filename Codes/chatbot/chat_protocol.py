"""Map the Mac Responses-style tool loop to a configured chat endpoint."""
from types import SimpleNamespace


class Item(SimpleNamespace):
    def model_dump(self, **_):
        return vars(self).copy()


def content(value):
    if isinstance(value, str):
        return value
    blocks = []
    for block in value or []:
        kind = block.get("type")
        if kind in {"input_text", "output_text", "text"}:
            blocks.append({"type": "text", "text": block["text"]})
        elif kind == "input_image":
            blocks.append({"type": "image_url", "image_url": {"url": block["image_url"]}})
        else:
            raise ValueError(f"Input type {kind!r} is not supported by the configured chat transport.")
    return blocks


def messages(items):
    if isinstance(items, str):
        return [{"role": "user", "content": items}]
    result = []
    for item in items:
        kind = item.get("type", "message")
        if kind == "function_call":
            if not result or result[-1]["role"] != "assistant":
                result.append({"role": "assistant", "content": None})
            result[-1].setdefault("tool_calls", []).append({"id": item["call_id"], "type": "function",
                "function": {"name": item["name"], "arguments": item["arguments"]}})
        elif kind == "function_call_output":
            result.append({"role": "tool", "tool_call_id": item["call_id"], "content": item["output"]})
        elif kind == "message":
            result.append({"role": item["role"], "content": content(item.get("content", ""))})
        elif kind != "reasoning":
            raise ValueError(f"Unsupported Responses item: {kind}")
    return result


def chat_response(client, **request):
    payload = {"model": request["model"], "messages": messages(request["input"]), "store": False}
    if request.get("instructions"):
        payload["messages"].insert(0, {"role": "system", "content": request["instructions"]})
    if request.get("tools"):
        payload["tools"] = [{"type": "function", "function": {k: v for k, v in tool.items() if k != "type"}}
                            for tool in request["tools"]]
        payload["tool_choice"] = request.get("tool_choice", "auto")
    if "max_output_tokens" in request:
        payload["max_completion_tokens"] = request["max_output_tokens"]
    response = client.chat.completions.create(**payload)
    choice = response.choices[0]
    message = choice.message
    output = []
    if message.content:
        output.append(Item(type="message", role="assistant", content=[{"type": "output_text", "text": message.content}]))
    for call in message.tool_calls or []:
        output.append(Item(type="function_call", call_id=call.id, name=call.function.name, arguments=call.function.arguments))
    usage = response.usage
    details = getattr(usage, "prompt_tokens_details", None)
    return SimpleNamespace(id=response.id, output=output, output_text=message.content or "",
        status="completed" if choice.finish_reason in {"stop", "tool_calls"} else "incomplete",
        usage=SimpleNamespace(input_tokens=usage.prompt_tokens, output_tokens=usage.completion_tokens,
              total_tokens=usage.total_tokens, input_tokens_details=details) if usage else None)
