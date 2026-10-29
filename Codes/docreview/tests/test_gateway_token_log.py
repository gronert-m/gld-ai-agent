"""The token log of the gateway adapter: one line for each send.

Added (2026-10-29, token log). Owner, 2026-10-29: "Can we also calculate the
tokens for each request religiously so we have the total tokens".

GatewayAdapter.call_once gives each reply its line in the token log of
GLD_TOKEN_LOG, with the cached input tokens (count_tokens). A reply with no
usage block and a send that gets no reply get a line with the usage
"missing". A refused reply also used tokens, so it counts before the check
refuses it. A fake Responses client answers. The token counts are invented.
No test makes a model call or a network call.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

import _support
_support.ensure_fixtures()

import classifier_config  # noqa: E402
import gateway_adapter  # noqa: E402
import model_adapter  # noqa: E402
from contracts import load_contracts  # noqa: E402

PROMPT = ("x {{TAXONOMY}} {{DESTINATIONS}} {{LANGUAGES}} "
          "{{CLASSIFICATION_VERSIONS}} {{READABILITY_STATUSES}} "
          "{{BLOCKING_FLAGS}} {{OUTPUT_SCHEMA}} {{FILE_CONTEXT}} y")
USAGE = NS(input_tokens=1200, output_tokens=80,
           input_tokens_details=NS(cached_tokens=900))


def valid_answer() -> str:
    with open(_support.RESPONSES, encoding="utf-8") as handle:
        return json.dumps(json.load(handle)["GEO_2024_LFS_annual_report_2024.pdf"])


def packet() -> dict:
    return {"current_file_name": "GEO_2024_LFS_annual_report_2024.pdf",
            "payload_kind": "text",
            "content": {"label": "converted text", "text": "annual report 2024"},
            "readability_status": "machine_readable",
            "survey_identifier": "GEO_2024_LFS",
            "survey_identifier_determined": True, "source_context": "master"}


def reply(text: str, usage=USAGE, **fields) -> NS:
    return NS(**{"output_text": text, "output": [], "status": "completed",
                 "incomplete_details": None, "error": None, "usage": usage, **fields})


def adapter_for(replies: list) -> gateway_adapter.GatewayAdapter:
    def create(**_request):
        answer = replies.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    return gateway_adapter.GatewayAdapter(
        classifier_config.default_config(), load_contracts(),
        client=NS(responses=NS(create=create)), sleep=lambda _s: None,
        prompt_text=PROMPT)


class ServerError(Exception):
    status_code = 503


class TheGatewayTokenLogTests(unittest.TestCase):

    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.root = Path(held.name)
        self.log = self.root / "judge-1.jsonl"
        self.meter = self.root / "meter.json"
        patcher = mock.patch.dict(os.environ, {"GLD_USAGE_LEDGER": str(self.meter),
                                               "GLD_TOKEN_LOG": str(self.log)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def lines(self) -> list[tuple]:
        if not self.log.exists():
            return []
        found = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        return [(item["usage"], item["input_tokens"], item["output_tokens"],
                 item["cached_input_tokens"]) for item in found]

    def meter_requests(self) -> int:
        if not self.meter.exists():
            return 0
        return sum(day["requests"] for day in json.loads(self.meter.read_text()).values())

    def test_a_reply_gives_its_counts_and_its_cached_tokens(self):
        result = adapter_for([reply(valid_answer())]).classify(packet())
        self.assertTrue(result.valid)
        self.assertEqual([("reported", 1200, 80, 900)], self.lines())
        self.assertEqual(1, self.meter_requests())

    def test_a_reply_with_no_usage_gets_a_missing_line(self):
        adapter_for([reply(valid_answer(), usage=None)]).classify(packet())
        self.assertEqual([("missing", 0, 0, 0)], self.lines())
        # The daily meter counts only a reply with a usage block.
        self.assertEqual(0, self.meter_requests())

    def test_a_send_with_no_reply_gets_a_missing_line(self):
        adapter = adapter_for([ServerError("busy"), reply(valid_answer())])
        self.assertTrue(adapter.classify(packet()).valid)
        # (C) Two sends: the failed one and the answer, one line each.
        self.assertEqual([("missing", 0, 0, 0), ("reported", 1200, 80, 900)], self.lines())

    def test_a_refused_reply_counts_before_the_refusal(self):
        refusal = reply("", output=[NS(type="message", content=[
            NS(type="refusal", refusal="no")])])
        adapter = adapter_for([refusal])
        with self.assertRaises(model_adapter.ModelCallError):
            adapter.call_once(adapter.build_request(packet()))
        self.assertEqual([("reported", 1200, 80, 900)], self.lines())

    def test_no_line_without_the_token_log(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("GLD_TOKEN_LOG")
            adapter_for([ServerError("busy"), reply(valid_answer())]).classify(packet())
        self.assertFalse(self.log.exists())
        # (W) The daily meter still counts the answer.
        self.assertEqual(1, self.meter_requests())


if __name__ == "__main__":
    unittest.main()
