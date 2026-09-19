"""Offline tests for the World Bank gateway adapter.

No network is touched: a fake OpenAI-Responses client is injected, and the
answers come from the committed fixture responses, so the frozen schema gate
is exercised for real. The live gateway needs a bank machine and a sign-in,
so the first live call is a manual step there.
"""
from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

import _support
_support.ensure_fixtures()

import classifier_config
import gateway_adapter
import model_adapter
import response_provider
from contracts import load_contracts

PROMPT = ("x {{TAXONOMY}} {{DESTINATIONS}} {{LANGUAGES}} "
          "{{CLASSIFICATION_VERSIONS}} {{READABILITY_STATUSES}} "
          "{{BLOCKING_FLAGS}} {{OUTPUT_SCHEMA}} {{FILE_CONTEXT}} y")


def valid_answer() -> dict:
    with open(_support.RESPONSES, encoding="utf-8") as handle:
        blob = json.load(handle)
    return blob["GEO_2024_LFS_annual_report_2024.pdf"]


def text_packet() -> dict:
    return {
        "current_file_name": "GEO_2024_LFS_annual_report_2024.pdf",
        "payload_kind": "text",
        "content": {"label": "converted text", "text": "annual report 2024"},
        "readability_status": "machine_readable",
        "survey_identifier": "GEO_2024_LFS",
        "survey_identifier_determined": True,
        "source_context": "master",
    }


def fake_client(replies):
    """A Responses client that pops canned outputs, recording each request."""
    requests = []

    class FakeResponses:
        def create(inner, **kwargs):
            requests.append(kwargs)
            reply = replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return SimpleNamespace(
                output_text=reply, output=[], status="completed",
                incomplete_details=None, error=None,
                usage=SimpleNamespace(input_tokens=10, output_tokens=5,
                                      input_tokens_details=None),
            )

    return SimpleNamespace(responses=FakeResponses()), requests


def make_adapter(replies):
    client, requests = fake_client(replies)
    adapter = gateway_adapter.GatewayAdapter(
        classifier_config.default_config(), load_contracts(),
        client=client, sleep=lambda _s: None, prompt_text=PROMPT,
    )
    return adapter, requests


class TestGatewayAdapter(unittest.TestCase):
    def test_valid_answer_passes_the_frozen_gate(self):
        adapter, requests = make_adapter([json.dumps(valid_answer())])
        result = adapter.classify(text_packet())
        self.assertTrue(result.valid)
        self.assertEqual(result.obj["type_code"], valid_answer()["type_code"])
        self.assertEqual(len(result.attempts), 1)
        # the request is Responses-shaped
        self.assertIn("input", requests[0])
        self.assertIn("instructions", requests[0])
        self.assertNotIn("messages", requests[0])

    def test_bad_json_gets_a_repair_round(self):
        adapter, requests = make_adapter(["not json at all",
                                          json.dumps(valid_answer())])
        result = adapter.classify(text_packet())
        self.assertTrue(result.valid)
        self.assertEqual(len(result.attempts), 2)
        # the repair request replays the bad reply and the validator's message
        history_roles = [item.get("role") for item in requests[1]["input"][1:]]
        self.assertEqual(history_roles, ["assistant", "user"])

    def test_the_repair_turn_replays_the_reply_as_plain_text(self):
        """A plain string is the assistant input form the Responses API
        documents. An output_text part without annotations, id and status
        matches no input type in the SDK, and a gateway can refuse it."""
        adapter, requests = make_adapter(["not json at all",
                                          json.dumps(valid_answer())])
        adapter.classify(text_packet())
        self.assertEqual({"role": "assistant", "content": "not json at all"},
                         requests[1]["input"][1])

    def test_every_request_matches_the_sdk_input_type(self):
        try:
            import pydantic
            from openai.types.responses import ResponseInputParam
        except ImportError:
            self.skipTest("openai or pydantic unavailable")
        adapter, requests = make_adapter(["not json at all",
                                          json.dumps(valid_answer())])
        adapter.classify(text_packet())
        checker = pydantic.TypeAdapter(ResponseInputParam)
        for index, request in enumerate(requests):
            with self.subTest(request=index):
                checker.validate_python(request["input"])

    def test_exhausted_repairs_return_the_last_invalid_object(self):
        adapter, _ = make_adapter(['{"wrong": "shape"}', '{"wrong": "shape"}'])
        result = adapter.classify(text_packet())
        self.assertFalse(result.valid)
        self.assertEqual(result.obj, {"wrong": "shape"})

    def test_transient_errors_are_retried(self):
        class RateLimitError(Exception):
            pass

        adapter, _ = make_adapter([RateLimitError("429"),
                                   json.dumps(valid_answer())])
        result = adapter.classify(text_packet())
        self.assertTrue(result.valid)

    def test_fatal_errors_are_not_retried(self):
        class AuthenticationError(Exception):
            status_code = 401

        adapter, requests = make_adapter([AuthenticationError("bad token")])
        with self.assertRaises(model_adapter.ModelCallError):
            adapter.classify(text_packet())
        self.assertEqual(len(requests), 1)

    def test_pdf_packet_becomes_an_input_file_part(self):
        adapter, _ = make_adapter([])
        request = adapter.build_request({
            "current_file_name": "q.pdf",
            "payload_kind": "document",
            "content": {"base64": "QUJD", "media_type": "application/pdf"},
        })
        parts = request["input"][0]["content"]
        kinds = [part["type"] for part in parts]
        self.assertEqual(kinds, ["input_text", "input_file", "input_text"])
        self.assertTrue(parts[1]["file_data"].startswith(
            "data:application/pdf;base64,QUJD"))

    def test_attribution_names_the_gateway(self):
        adapter, _ = make_adapter([])
        att = adapter.attribution()
        self.assertEqual(att["provider"], "wb_gateway")
        self.assertFalse(att["structured_outputs"])
        # These knobs are never sent on this transport, and the audit must
        # not record a request shape that never went over the wire.
        self.assertEqual(att["effort"], "not sent (gateway-managed)")
        self.assertFalse(att["prompt_caching"])

    def test_a_refusal_is_an_error_not_a_verdict(self):
        refusal_block = SimpleNamespace(type="refusal", refusal="declined")
        message = SimpleNamespace(type="message", content=[refusal_block])
        response = SimpleNamespace(
            output_text="", output=[message], status="completed",
            incomplete_details=None, error=None,
            usage=SimpleNamespace(input_tokens=1, output_tokens=0,
                                  input_tokens_details=None),
        )
        requests = []

        class FakeResponses:
            def create(inner, **kwargs):
                requests.append(kwargs)
                return response

        adapter = gateway_adapter.GatewayAdapter(
            classifier_config.default_config(), load_contracts(),
            client=SimpleNamespace(responses=FakeResponses()),
            sleep=lambda _s: None, prompt_text=PROMPT,
        )
        with self.assertRaises(model_adapter.ModelCallError) as caught:
            adapter.classify(text_packet())
        self.assertIn("refused", str(caught.exception))
        self.assertEqual(len(requests), 1)  # no repair round was billed

    def test_a_content_filtered_response_is_an_error(self):
        response = SimpleNamespace(
            output_text="", output=[], status="incomplete",
            incomplete_details=SimpleNamespace(reason="content_filter"),
            error=None,
            usage=SimpleNamespace(input_tokens=1, output_tokens=0,
                                  input_tokens_details=None),
        )

        class FakeResponses:
            def create(inner, **kwargs):
                return response

        adapter = gateway_adapter.GatewayAdapter(
            classifier_config.default_config(), load_contracts(),
            client=SimpleNamespace(responses=FakeResponses()),
            sleep=lambda _s: None, prompt_text=PROMPT,
        )
        with self.assertRaises(model_adapter.ModelCallError) as caught:
            adapter.classify(text_packet())
        self.assertIn("content filter", str(caught.exception))

    def test_a_failed_status_is_classified_not_reparsed(self):
        response = SimpleNamespace(
            output_text="", output=[], status="failed",
            incomplete_details=None,
            error=SimpleNamespace(code="server_error", message="boom"),
            usage=None,
        )

        class FakeResponses:
            def create(inner, **kwargs):
                return response

        adapter = gateway_adapter.GatewayAdapter(
            classifier_config.default_config(), load_contracts(),
            client=SimpleNamespace(responses=FakeResponses()),
            sleep=lambda _s: None, prompt_text=PROMPT,
        )
        # server_error is transient, so the retry loop runs and then reports
        # the transport failure honestly.
        with self.assertRaises(model_adapter.ModelCallError) as caught:
            adapter.classify(text_packet())
        self.assertIn("server_error", str(caught.exception))

    def test_cached_tokens_reach_the_usage_record(self):
        usage = SimpleNamespace(
            input_tokens=100, output_tokens=5,
            input_tokens_details=SimpleNamespace(cached_tokens=64),
        )
        response = SimpleNamespace(usage=usage)
        record = gateway_adapter.GatewayAdapter._usage_from(response)
        self.assertEqual(record.cache_read_input_tokens, 64)


class TestProviderSeam(unittest.TestCase):
    def test_config_provider_selects_the_gateway_adapter(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.yaml"
            cfg.write_text(
                "mode: live\n"
                "model:\n"
                "  provider: wb_gateway\n"
                '  id: "gpt-5.6-sol"\n'
                "prompt:\n"
                f'  path: "{_support.MODULE_DIR / "classifier_prompt.txt"}"\n'
            )
            config = classifier_config.load_classifier_config(str(cfg))
        provider = response_provider.LiveModelProvider(
            config, prompt_text=PROMPT, contracts=load_contracts()
        )
        self.assertIsInstance(provider.adapter, gateway_adapter.GatewayAdapter)
        self.assertEqual(provider.adapter.model_id, "gpt-5.6-sol")

    # CHANGED (2026-09-18, gateway only). Was
    # test_default_config_keeps_the_anthropic_adapter, which asserted that
    # the default config built the base adapter on the Anthropic protocol.
    # The World Bank gateway is the only route now, and the default.
    def test_default_config_builds_the_gateway_adapter(self):
        provider = response_provider.LiveModelProvider(
            classifier_config.default_config(),
            prompt_text=PROMPT, contracts=load_contracts(),
        )
        self.assertIsInstance(provider.adapter, gateway_adapter.GatewayAdapter)

    def test_another_provider_name_is_refused_before_an_adapter(self):
        from types import SimpleNamespace

        for name in ("anthropic", "openai", None):
            with self.subTest(provider=name):
                config = SimpleNamespace(
                    mode="live", cache=SimpleNamespace(enabled=False, path=None),
                    model=SimpleNamespace(model_id="m", provider=name),
                    prompt_version="p1", cost=SimpleNamespace(max_files_per_run=None),
                    cost_guard=SimpleNamespace(max_total_model_calls=5),
                    max_workers=1, consecutive_failure_limit=3)
                provider = response_provider.LiveModelProvider(
                    config, prompt_text=PROMPT, contracts=load_contracts())
                with self.assertRaises(response_provider.ProviderError) as ctx:
                    provider.adapter
                self.assertIn("World Bank gateway", str(ctx.exception))

    def test_the_base_adapter_builds_no_client_of_its_own(self):
        adapter = model_adapter.ModelAdapter(
            classifier_config.default_config(), load_contracts(),
            sleep=lambda _s: None, prompt_text=PROMPT)
        with self.assertRaises(model_adapter.ModelCallError) as ctx:
            adapter.client
        self.assertIn("World Bank gateway", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
