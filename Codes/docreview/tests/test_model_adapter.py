"""Tests for the model adapter.

NO NETWORK. Every test drives a FakeClient and an injected sleep, so the whole
file runs offline and instantly. If a test in here ever needs a real key, that
is a bug in the test, not a missing credential.
"""
from __future__ import annotations

import copy
import json
import unittest

import _support  # noqa: F401 - path setup

import model_adapter
from contracts import load_contracts


# --------------------------------------------------------------------------
# stand-ins for the files other agents own (handover.ContentPacket,
# classifier_config.ClassifierConfig). The adapter reads both by attribute
# only, so these small objects exercise the real code paths.
# --------------------------------------------------------------------------
class FakePart:
    def __init__(self, kind, media_type="application/pdf", label="whole document",
                 data=None, text=None, page_number=None):
        self.kind = kind
        self.media_type = media_type
        self.label = label
        self.data = data
        self.text = text
        self.page_number = page_number


class FakePacket:
    def __init__(self, name="GEO_2024_LFS_household_questionnaire.pdf", parts=None,
                 handover_mode="pdf_attachment", readability_status="machine_readable"):
        self.current_file_name = name
        self.extension = ".pdf"
        self.readability_status = readability_status
        self.survey_identifier = "GEO_2024_LFS"
        self.survey_identifier_determined = True
        self.source_context = "master"
        self.handover_mode = handover_mode
        self.total_pages = 12
        self.page_selection = (1, 2, 3, 4, 5, 12)
        self.parts = tuple(parts if parts is not None else [
            FakePart("pdf", data=b"%PDF-1.4 fake bytes " + b"x" * 200)
        ])
        self.notes = ("pages 1-5 and 12 of 12",)
        self.file_hash = "a" * 64
        self.file_path = "/tmp/fake.pdf"


class FakeModelSettings:
    def __init__(self, **kwargs):
        self.model_id = kwargs.get("model_id", "claude-opus-5")
        self.max_output_tokens = kwargs.get("max_output_tokens", 16000)
        self.effort = kwargs.get("effort", "high")
        self.thinking = kwargs.get("thinking", True)
        self.structured_outputs = kwargs.get("structured_outputs", True)
        self.prompt_caching = kwargs.get("prompt_caching", True)
        self.timeout_seconds = kwargs.get("timeout_seconds", 120.0)
        self.api_key_env = kwargs.get("api_key_env", "ANTHROPIC_API_KEY")


class FakeRetrySettings:
    def __init__(self, repair_attempts=1, transient_attempts=3):
        self.repair_attempts = repair_attempts
        self.transient_attempts = transient_attempts
        self.backoff_initial_seconds = 1.0
        self.backoff_multiplier = 2.0
        self.backoff_max_seconds = 30.0
        self.backoff_jitter = 0.25


class FakeConfig:
    def __init__(self, mode="live", **kwargs):
        self.mode = mode
        self.model = FakeModelSettings(**kwargs.pop("model", {}))
        self.retry = FakeRetrySettings(**kwargs.pop("retry", {}))
        self.prompt_version = kwargs.pop("prompt_version", "p1")
        self.prompt_path = kwargs.pop("prompt_path", None)


# --- fake client ----------------------------------------------------------
class FakeBlock:
    def __init__(self, text):
        self.type = "text"
        self.text = text


class FakeUsage:
    def __init__(self, input_tokens=1000, output_tokens=200,
                 cache_read_input_tokens=0, cache_creation_input_tokens=0):
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cache_read_input_tokens = cache_read_input_tokens
        self.cache_creation_input_tokens = cache_creation_input_tokens


class FakeResponse:
    def __init__(self, text, stop_reason="end_turn", usage=None, stop_details=None):
        self.content = [FakeBlock(text)]
        self.stop_reason = stop_reason
        self.usage = usage or FakeUsage()
        self.stop_details = stop_details


class FakeStatusError(Exception):
    """Stands in for an SDK status error (e.g. a 400) without the SDK."""

    def __init__(self, status_code, message="boom"):
        super().__init__(message)
        self.status_code = status_code


class _FakeMessages:
    def __init__(self, owner):
        self._owner = owner

    def create(self, **kwargs):
        return self._owner._create(**kwargs)


class FakeClient:
    """Records every request and replays a scripted list of replies."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.messages = _FakeMessages(self)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if not self.replies:
            raise AssertionError("FakeClient ran out of scripted replies")
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply


PROMPT = """You are shown ONE document.
Never propose a filename.

Taxonomy:
{{TAXONOMY}}

Destinations:
{{DESTINATIONS}}

Languages:
{{LANGUAGES}}

Classification versions:
{{CLASSIFICATION_VERSIONS}}

Readability statuses:
{{READABILITY_STATUSES}}

Blocking flags you may raise:
{{BLOCKING_FLAGS}}

Output schema:
{{OUTPUT_SCHEMA}}

File context:
{{FILE_CONTEXT}}
Return one JSON object.
"""


VALID_OBJECT = {
    "current_file_name": "GEO_2024_LFS_household_questionnaire.pdf",
    "readability_status": "machine_readable",
    "survey_identifier_determined": True,
    "survey_identifier": "GEO_2024_LFS",
    "document_year_stated": 2024,
    "destination": "Questionnaires",
    "type_code": "questionnaire",
    "descriptor": "Household",
    "certainty": "sure",
    "evidence": [{"decision": "type_code", "location": "page 1",
                  "finding": "Numbered questions put to respondents."}],
}

# additionalProperties is false, so a smuggled filename fails the schema.
INVALID_OBJECT = dict(VALID_OBJECT, proposed_file_name="GEO_2024_LFS_Q-Household.pdf")


def valid_json() -> str:
    return json.dumps(VALID_OBJECT)


def invalid_json() -> str:
    return json.dumps(INVALID_OBJECT)


class AdapterTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()

    def make_adapter(self, replies=(), config=None, sleep=None, budget=None):
        self.sleeps = []
        recorder = sleep or (lambda seconds: self.sleeps.append(seconds))
        client = FakeClient(replies)
        adapter = model_adapter.ModelAdapter(
            config or FakeConfig(),
            self.contracts,
            client=client,
            sleep=recorder,
            budget=budget,
            prompt_text=PROMPT,
        )
        return adapter, client


# --------------------------------------------------------------------------
class TestRequestShape(AdapterTestBase):
    def test_no_sampling_parameters_are_ever_sent(self):
        """temperature / top_p / top_k are removed on current models (HTTP 400)."""
        adapter, client = self.make_adapter([FakeResponse(valid_json())])
        request = adapter.build_request(FakePacket())
        for key in ("temperature", "top_p", "top_k"):
            self.assertNotIn(key, request)

        adapter.classify(FakePacket())
        self.assertEqual(len(client.calls), 1)
        for key in ("temperature", "top_p", "top_k"):
            self.assertNotIn(key, client.calls[0])

    def test_sampling_guard_raises_if_one_ever_slips_in(self):
        request = {"model": "claude-opus-5", "temperature": 0.0}
        with self.assertRaises(model_adapter.ModelCallError):
            model_adapter.assert_no_sampling_params(request)

    def test_no_temperature_key_anywhere_in_the_serialized_request(self):
        adapter, _ = self.make_adapter()
        request = adapter.build_request(FakePacket())
        blob = json.dumps(request, default=str)
        self.assertNotIn('"temperature"', blob)
        self.assertNotIn('"top_p"', blob)
        self.assertNotIn('"top_k"', blob)

    def test_default_model_id_is_the_gateway_default(self):
        # CHANGED (2026-09-18, gateway only): the default model id is the
        # bank gateway's default. The gateway is the only model route. The
        # first assertion reads the fake config's own id and is unchanged.
        adapter, _ = self.make_adapter()
        self.assertEqual(adapter.build_request(FakePacket())["model"], "claude-opus-5")
        self.assertEqual(model_adapter.DEFAULT_MODEL_ID, "gpt-5.6-sol")

    def test_model_id_is_passed_through_verbatim(self):
        config = FakeConfig(model={"model_id": "claude-sonnet-5"})
        adapter, _ = self.make_adapter(config=config)
        self.assertEqual(adapter.build_request(FakePacket())["model"], "claude-sonnet-5")

    def test_thinking_is_adaptive_and_carries_no_budget_tokens(self):
        adapter, _ = self.make_adapter()
        request = adapter.build_request(FakePacket())
        self.assertEqual(request["thinking"], {"type": "adaptive"})
        self.assertNotIn("budget_tokens", request["thinking"])

    def test_thinking_off_is_sent_explicitly_not_omitted(self):
        # Omitting the key is NOT the same as off: on Opus 5 an absent thinking
        # key runs adaptive, so the run would think and bill while the audit
        # recorded "off". "off" has to be said out loud.
        adapter, _ = self.make_adapter(config=FakeConfig(model={"thinking": "off"}))
        request = adapter.build_request(FakePacket())
        self.assertEqual(request["thinking"], {"type": "disabled"})

    def test_output_config_carries_effort_and_a_sanitized_schema(self):
        adapter, _ = self.make_adapter()
        request = adapter.build_request(FakePacket())
        output_config = request["output_config"]
        self.assertEqual(output_config["effort"], "high")
        self.assertEqual(output_config["format"]["type"], "json_schema")

        sent = output_config["format"]["schema"]
        frozen = self.contracts.raw["ai_classifier_schema"]
        # A sanitized COPY is sent, and the frozen schema is left alone.
        self.assertIsNot(sent, frozen)
        self.assertEqual(sent, model_adapter.sanitize_schema_for_structured_output(frozen))
        # Same required fields, same shape guarantee.
        self.assertEqual(sent["required"], frozen["required"])
        self.assertIs(sent["additionalProperties"], False)
        # The deprecated parameter name must never appear.
        self.assertNotIn("output_format", request)

    def test_structured_outputs_can_be_disabled_by_config(self):
        adapter, _ = self.make_adapter(config=FakeConfig(model={"structured_outputs": False}))
        request = adapter.build_request(FakePacket())
        self.assertNotIn("format", request.get("output_config", {}))

    def test_pdf_part_becomes_a_base64_document_block_with_no_newlines(self):
        adapter, _ = self.make_adapter()
        blocks = adapter.build_document_blocks(FakePacket())
        self.assertEqual(blocks[0]["type"], "document")
        self.assertEqual(blocks[0]["source"]["media_type"], "application/pdf")
        data = blocks[0]["source"]["data"]
        self.assertNotIn("\n", data)
        self.assertTrue(data)

    def test_image_and_text_parts_become_their_own_block_types(self):
        packet = FakePacket(parts=[
            FakePart("image", media_type="image/png", label="page 1", data=b"\x89PNG"),
            FakePart("text", media_type="text/plain", label="sheet: Codes",
                     text="ISIC Rev.4"),
        ])
        adapter, _ = self.make_adapter()
        blocks = adapter.build_document_blocks(packet)
        self.assertEqual(blocks[0]["type"], "image")
        self.assertEqual(blocks[1]["type"], "text")
        self.assertIn("ISIC Rev.4", blocks[1]["text"])

    def test_unknown_part_kind_raises_before_any_call(self):
        adapter, client = self.make_adapter()
        packet = FakePacket(parts=[FakePart("hologram")])
        with self.assertRaises(model_adapter.ModelCallError):
            adapter.build_request(packet)
        self.assertEqual(client.calls, [])


class TestPromptCachingPrefix(AdapterTestBase):
    def test_stable_prefix_is_first_and_identical_across_documents(self):
        adapter, _ = self.make_adapter()
        one = adapter.build_messages(FakePacket(name="a.pdf"))
        two = adapter.build_messages(FakePacket(name="b.pdf"))
        first_a = one[0]["content"][0]
        first_b = two[0]["content"][0]
        self.assertEqual(first_a["text"], first_b["text"])
        self.assertEqual(first_a["cache_control"], {"type": "ephemeral"})
        # and the per-document content really does differ
        self.assertNotEqual(one[0]["content"][-1]["text"], two[0]["content"][-1]["text"])

    def test_document_content_comes_after_the_cached_prefix(self):
        adapter, _ = self.make_adapter()
        content = adapter.build_messages(FakePacket())[0]["content"]
        self.assertIn("cache_control", content[0])
        self.assertEqual(content[1]["type"], "document")
        for block in content[1:]:
            self.assertNotIn("cache_control", block)

    def test_caching_can_be_turned_off(self):
        adapter, _ = self.make_adapter(config=FakeConfig(model={"prompt_caching": False}))
        content = adapter.build_messages(FakePacket())[0]["content"]
        self.assertNotIn("cache_control", content[0])

    def test_message_order_is_deterministic(self):
        adapter, _ = self.make_adapter()
        packet = FakePacket()
        self.assertEqual(
            json.dumps(adapter.build_messages(packet), sort_keys=True, default=str),
            json.dumps(adapter.build_messages(packet), sort_keys=True, default=str),
        )


class TestReferenceBlocks(AdapterTestBase):
    def test_every_taxonomy_type_code_is_injected(self):
        adapter, _ = self.make_adapter()
        block = adapter.build_reference_blocks()["TAXONOMY"]
        taxonomy = self.contracts.raw["document_taxonomy"]
        entries = list(taxonomy["types"]) + list(taxonomy["escape_hatches"])
        for entry in entries:
            self.assertIn(entry["type_code"], block)

    def test_restored_and_new_type_codes_are_present(self):
        adapter, _ = self.make_adapter()
        block = adapter.build_reference_blocks()["TAXONOMY"]
        self.assertIn("data_layout", block)
        self.assertIn("questionnaire_support", block)

    def test_filename_prefixes_are_not_injected(self):
        """The model never composes a name; showing prefixes invites duplication."""
        adapter, _ = self.make_adapter()
        block = adapter.build_reference_blocks()["TAXONOMY"]
        for prefix in ("Q-", "Codebook-", "ISIC-R#-", "QSup-", "DataLayout-"):
            self.assertNotIn(prefix, block)

    def test_which_types_are_high_risk_is_not_injected(self):
        """The model must not learn WHICH types demand `sure` to be filed.

        Naming the tiers points it at exactly the three answers where a wrong
        `sure` costs the most, which is an incentive to claim `sure` there. The
        gate RULE does reach the model, through the schema's own description in
        {{OUTPUT_SCHEMA}}; the per-type tiers must not. If someone adds
        `auto_file_risk` to the taxonomy render whitelist, this fails.
        """
        adapter, _ = self.make_adapter()
        block = adapter.build_reference_blocks()["TAXONOMY"]
        self.assertNotIn("auto_file_risk", block)
        for type_code in ("questionnaire", "industry_classification_isic",
                          "occupation_classification_isco"):
            entry = block.split(f"- type_code: {type_code}", 1)[1].split(
                "\n- type_code:", 1)[0]
            self.assertNotIn("high", entry)
            self.assertNotIn("risk", entry)

    def test_no_numeric_confidence_reaches_the_model_in_any_block(self):
        """Nothing the model is shown may carry a score, a probability or a threshold."""
        adapter, _ = self.make_adapter()
        blocks = adapter.build_reference_blocks()
        for name, block in blocks.items():
            self.assertNotIn("unsure", block, f"{name} still names the retired value")
            self.assertNotRegex(block, r"\b0\.\d+\b", f"{name} shows a number as a score")
            if name != "OUTPUT_SCHEMA":
                # The schema's own text says "no confidence number ... ever",
                # which is a ban, not a score. Everywhere else the word is gone.
                self.assertNotIn("confidence", block.lower(), f"{name} names confidence")

    def test_other_destination_is_not_hard_coded_to_technical(self):
        adapter, _ = self.make_adapter()
        block = adapter.build_reference_blocks()["TAXONOMY"]
        other = block.split("- type_code: other", 1)[1].split("- type_code:", 1)[0]
        self.assertIn("Questionnaires", other)
        self.assertIn("Technical", other)
        self.assertIn("choose one of", other)

    def test_only_model_visible_blocking_codes_are_offered(self):
        adapter, _ = self.make_adapter()
        block = adapter.build_reference_blocks()["BLOCKING_FLAGS"]
        for allowed in ("file_unreadable", "classified_unknown", "file_unrelated_to_survey",
                        "file_bundles_multiple_documents", "descriptor_undeterminable"):
            self.assertIn(allowed, block)
        for withheld in ("duplicate_proposed_filename", "schema_validation_failed",
                         "target_filename_exists", "readme_missing",
                         "master_harmonized_conflict", "document_year_mismatch"):
            self.assertNotIn(withheld, block)

    def test_injected_schema_matches_the_contract_object(self):
        adapter, _ = self.make_adapter()
        block = adapter.build_reference_blocks()["OUTPUT_SCHEMA"]
        self.assertEqual(json.loads(block), self.contracts.raw["ai_classifier_schema"])
        self.assertIn("document_year_stated", block)

    def test_language_and_classification_blocks_come_from_the_contracts(self):
        # CHANGED (2026-11-20, naming convention of the Doc folder): this
        # asserted "ka: Georgian", a line of the old list of ten languages.
        # The list is the ISO 639-2 list of language_schema.xlsx now, and the
        # block asks for the code instead of listing the names. The examples
        # and the count still come from the contract, and the two new tests
        # below pin that the names stay out.
        adapter, _ = self.make_adapter()
        blocks = adapter.build_reference_blocks()
        self.assertIn("ISO 639-2", blocks["LANGUAGES"])
        self.assertIn("eng for English", blocks["LANGUAGES"])
        self.assertIn("mon for Mongolian", blocks["LANGUAGES"])
        self.assertIn(f"a list of {self.contracts.language_count()} codes",
                      blocks["LANGUAGES"])
        self.assertIn("ISIC-R4-", blocks["CLASSIFICATION_VERSIONS"])
        self.assertIn("ISCO-2008-", blocks["CLASSIFICATION_VERSIONS"])
        self.assertIn("Questionnaires", blocks["DESTINATIONS"])

    def test_language_suffixes_are_not_injected(self):
        adapter, _ = self.make_adapter()
        self.assertNotIn("-EN", adapter.build_reference_blocks()["LANGUAGES"])

    def test_the_language_names_stay_out_of_the_prompt(self):
        # The list holds hundreds of names. The block asks for the code, and
        # code checks it after the call, so the names cost no tokens.
        adapter, _ = self.make_adapter()
        block = adapter.build_reference_blocks()["LANGUAGES"]
        for name in ("Abkhazian", "Zulu", "Georgian", "Edo"):
            self.assertNotIn(name, block)
        self.assertLess(len(block.splitlines()), 10)

    def test_an_example_that_is_not_on_the_list_is_not_shown(self):
        adapter, _ = self.make_adapter()
        block = adapter._render_languages(
            {"languages": [{"code": "eng", "names": ["English"], "suffix": "-ENG"}]})
        self.assertIn("eng for English", block)
        self.assertNotIn("Mongolian", block)
        self.assertNotIn("fre for", block)
        self.assertIn("a list of 1 code.", block)

    def test_file_context_echoes_the_packet(self):
        adapter, _ = self.make_adapter()
        context = json.loads(adapter.build_file_context(FakePacket()))
        self.assertEqual(context["survey_identifier"], "GEO_2024_LFS")
        self.assertEqual(context["page_selection"], [1, 2, 3, 4, 5, 12])
        self.assertEqual(context["handover_mode"], "pdf_attachment")

    def test_unrendered_placeholder_raises_before_any_call(self):
        adapter, client = self.make_adapter()
        adapter._prompt_text = PROMPT + "\n{{NO_SUCH_BLOCK}}\n"
        with self.assertRaises(model_adapter.ModelCallError):
            adapter.build_request(FakePacket())
        self.assertEqual(client.calls, [])


class TestExtractJson(AdapterTestBase):
    def test_plain_object(self):
        self.assertEqual(
            model_adapter.ModelAdapter.extract_json('{"a": 1}'), {"a": 1}
        )

    def test_fenced_block(self):
        raw = "```json\n{\"a\": 1}\n```"
        self.assertEqual(model_adapter.ModelAdapter.extract_json(raw), {"a": 1})

    def test_prose_wrapper(self):
        raw = 'Here you go:\n{"a": {"b": "}"}}\nHope that helps.'
        self.assertEqual(
            model_adapter.ModelAdapter.extract_json(raw), {"a": {"b": "}"}}
        )

    def test_garbage_gives_up(self):
        with self.assertRaises(ValueError):
            model_adapter.ModelAdapter.extract_json("no json at all")

    def test_a_json_array_is_not_an_object(self):
        with self.assertRaises(ValueError):
            model_adapter.ModelAdapter.extract_json("[1, 2, 3]")


class TestClassifyLoops(AdapterTestBase):
    def test_happy_path_is_one_call(self):
        adapter, client = self.make_adapter([FakeResponse(valid_json())])
        result = adapter.classify(FakePacket())
        self.assertTrue(result.valid)
        self.assertEqual(result.obj["type_code"], "questionnaire")
        self.assertEqual(len(result.attempts), 1)
        self.assertEqual(len(client.calls), 1)

    def test_repair_is_a_followup_turn_carrying_the_validator_errors(self):
        adapter, client = self.make_adapter(
            [FakeResponse(invalid_json()), FakeResponse(valid_json())]
        )
        result = adapter.classify(FakePacket())
        self.assertTrue(result.valid)
        self.assertEqual(len(client.calls), 2)

        second = client.calls[1]["messages"]
        roles = [turn["role"] for turn in second]
        self.assertEqual(roles, ["user", "assistant", "user"])
        # The assistant turn is replayed as the response's OWN content blocks,
        # not rebuilt from the text - a rebuilt turn would drop the thinking
        # blocks this model family expects echoed back unchanged.
        replayed = second[1]["content"]
        self.assertIsInstance(replayed, list)
        self.assertIn("proposed_file_name", "".join(b.text for b in replayed))
        self.assertIn("did not validate", second[2]["content"])

    def test_repair_errors_accumulate_across_rounds(self):
        config = FakeConfig(retry={"repair_attempts": 2})
        adapter, client = self.make_adapter(
            [FakeResponse("not json at all"),
             FakeResponse(invalid_json()),
             FakeResponse(valid_json())],
            config=config,
        )
        result = adapter.classify(FakePacket())
        self.assertTrue(result.valid)
        third = client.calls[2]["messages"][-1]["content"]
        self.assertIn("not valid JSON", third)          # round 1's complaint
        self.assertIn("proposed_file_name", third)      # round 2's complaint

    def test_repair_cap_returns_the_last_invalid_object(self):
        """Never an exception, never a fabricated pass: the invalid object goes
        back so classify.py raises schema_validation_failed ->
        route_to_human_review (block_batch before 2026-10-27)."""
        adapter, client = self.make_adapter(
            [FakeResponse(invalid_json()), FakeResponse(invalid_json())]
        )
        result = adapter.classify(FakePacket())
        self.assertFalse(result.valid)
        self.assertEqual(result.obj, INVALID_OBJECT)
        self.assertEqual(len(client.calls), 2)
        with self.assertRaises(Exception):
            self.contracts.validate_classifier_output(result.obj)

    def test_never_parseable_returns_a_sentinel_that_fails_the_schema(self):
        adapter, _ = self.make_adapter(
            [FakeResponse("sorry, no"), FakeResponse("still no")]
        )
        result = adapter.classify(FakePacket())
        self.assertFalse(result.valid)
        self.assertIn(model_adapter.UNPARSEABLE_KEY, result.obj)
        with self.assertRaises(Exception):
            self.contracts.validate_classifier_output(result.obj)

    def test_truncated_reply_is_treated_as_non_json(self):
        adapter, client = self.make_adapter([
            FakeResponse('{"current_file_name": "x', stop_reason="max_tokens"),
            FakeResponse(valid_json()),
        ])
        result = adapter.classify(FakePacket())
        self.assertTrue(result.valid)
        self.assertEqual(result.attempts[0].error_kind, "non_json")
        self.assertIn("cut off", client.calls[1]["messages"][-1]["content"])

    def test_no_fabricated_pass_for_any_failure_mode(self):
        modes = {
            "always_invalid": [FakeResponse(invalid_json())] * 4,
            "never_json": [FakeResponse("nope")] * 4,
            "always_truncated": [FakeResponse("{", stop_reason="max_tokens")] * 4,
            "empty_reply": [FakeResponse("")] * 4,
        }
        for name, replies in modes.items():
            with self.subTest(mode=name):
                adapter, _ = self.make_adapter(copy.copy(replies))
                result = adapter.classify(FakePacket())
                self.assertFalse(result.valid)
                with self.assertRaises(Exception):
                    self.contracts.validate_classifier_output(result.obj)

    def test_zero_repair_attempts_means_a_single_call(self):
        config = FakeConfig(retry={"repair_attempts": 0})
        adapter, client = self.make_adapter([FakeResponse(invalid_json())], config=config)
        result = adapter.classify(FakePacket())
        self.assertFalse(result.valid)
        self.assertEqual(len(client.calls), 1)


class TestTransientRetry(AdapterTestBase):
    def test_transient_failures_are_retried_then_succeed(self):
        adapter, client = self.make_adapter([
            model_adapter.TransientModelError("429"),
            model_adapter.TransientModelError("503"),
            FakeResponse(valid_json()),
        ])
        result = adapter.classify(FakePacket())
        self.assertTrue(result.valid)
        self.assertEqual(len(client.calls), 3)
        self.assertEqual(len(self.sleeps), 2)
        # jittered around 1.0 then 2.0
        self.assertTrue(0.75 <= self.sleeps[0] <= 1.25, self.sleeps)
        self.assertTrue(1.5 <= self.sleeps[1] <= 2.5, self.sleeps)

    def test_transient_exhaustion_raises_model_call_error(self):
        adapter, client = self.make_adapter(
            [model_adapter.TransientModelError("boom")] * 3
        )
        with self.assertRaises(model_adapter.ModelCallError):
            adapter.classify(FakePacket())
        self.assertEqual(len(client.calls), 3)

    def test_a_400_is_not_retried(self):
        adapter, client = self.make_adapter([FakeStatusError(400)] * 3)
        with self.assertRaises(model_adapter.ModelCallError):
            adapter.classify(FakePacket())
        self.assertEqual(len(client.calls), 1)

    def test_a_schema_rejection_names_the_remedy(self):
        adapter, _ = self.make_adapter(
            [FakeStatusError(400, "output_config.format: unsupported schema keyword")]
        )
        with self.assertRaises(model_adapter.ModelCallError) as caught:
            adapter.classify(FakePacket())
        self.assertIn("structured_outputs", str(caught.exception))

    def test_sdk_level_retries_are_refused(self):
        config = FakeConfig()
        config.model.max_retries_sdk = 2
        adapter = model_adapter.ModelAdapter(
            config, self.contracts, sleep=lambda _: None, prompt_text=PROMPT
        )
        with self.assertRaises(model_adapter.ModelCallError) as caught:
            adapter._build_client()
        self.assertIn("max_retries_sdk", str(caught.exception))

    def test_a_500_is_retried(self):
        adapter, client = self.make_adapter([
            FakeStatusError(503), FakeResponse(valid_json()),
        ])
        self.assertTrue(adapter.classify(FakePacket()).valid)
        self.assertEqual(len(client.calls), 2)

    def test_a_refusal_is_not_a_verdict_about_the_document(self):
        class Details:
            category = "cyber"

        adapter, _ = self.make_adapter(
            [FakeResponse("", stop_reason="refusal", stop_details=Details())]
        )
        with self.assertRaises(model_adapter.ModelCallError):
            adapter.classify(FakePacket())

    def test_exception_classification(self):
        self.assertEqual(
            model_adapter.classify_api_exception(FakeStatusError(429)), "transient")
        self.assertEqual(
            model_adapter.classify_api_exception(FakeStatusError(500)), "transient")
        self.assertEqual(
            model_adapter.classify_api_exception(FakeStatusError(404)), "fatal")
        self.assertEqual(
            model_adapter.classify_api_exception(ValueError("?")), "fatal")


class TestCallBudget(AdapterTestBase):
    def test_budget_stops_further_calls(self):
        budget = model_adapter.CallBudget(1)
        adapter, client = self.make_adapter(
            [FakeResponse(invalid_json()), FakeResponse(valid_json())], budget=budget
        )
        with self.assertRaises(model_adapter.CallBudgetExceeded):
            adapter.classify(FakePacket())
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(budget.used, 1)

    def test_budget_exceeded_is_a_model_call_error(self):
        self.assertTrue(
            issubclass(model_adapter.CallBudgetExceeded, model_adapter.ModelCallError)
        )


class TestUsageAndAttribution(AdapterTestBase):
    def test_usage_is_reported_per_call_and_accumulated(self):
        usage = FakeUsage(input_tokens=1200, output_tokens=300,
                          cache_read_input_tokens=900)
        adapter, _ = self.make_adapter([FakeResponse(valid_json(), usage=usage)])
        result = adapter.classify(FakePacket())
        self.assertEqual(result.usage.input_tokens, 1200)
        self.assertEqual(result.usage.cache_read_input_tokens, 900)
        self.assertEqual(adapter.usage_total.output_tokens, 300)

    def test_usage_sums_across_repair_rounds(self):
        adapter, _ = self.make_adapter([
            FakeResponse(invalid_json(), usage=FakeUsage(input_tokens=100, output_tokens=10)),
            FakeResponse(valid_json(), usage=FakeUsage(input_tokens=150, output_tokens=20)),
        ])
        result = adapter.classify(FakePacket())
        self.assertEqual(result.usage.input_tokens, 250)
        self.assertEqual(result.usage.output_tokens, 30)

    def test_attribution_records_what_was_sent_and_no_secret(self):
        import os

        os.environ["GLD_FAKE_KEY_FOR_TEST"] = "sk-do-not-log-me"
        try:
            config = FakeConfig(model={"api_key_env": "GLD_FAKE_KEY_FOR_TEST"})
            adapter, _ = self.make_adapter([FakeResponse(valid_json())], config=config)
            result = adapter.classify(FakePacket())
            blob = json.dumps(
                {"attribution": adapter.attribution(),
                 "result": result.as_telemetry()},
                default=str,
            )
            self.assertNotIn("sk-do-not-log-me", blob)
            self.assertIn("claude-opus-5", blob)
            self.assertIn("none (removed on current models)", blob)
        finally:
            os.environ.pop("GLD_FAKE_KEY_FOR_TEST", None)


class TestAgainstTheRealConfigAndHandover(AdapterTestBase):
    """Integration with the frozen config loader and the real packet builder.

    The other two modules landed with shapes that differ from the spec draft
    (a dict packet, ``model.id``, ``retry.transient_attempts`` counted as EXTRA
    retries). These tests pin the adapter against what actually exists, not
    against what the spec described.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import classifier_config
        import handover

        cls.classifier_config = classifier_config
        cls.handover = handover
        cls.real_config = classifier_config.default_config()

    def real_packet(self, file_name="GEO_2024_LFS_household_questionnaire.pdf",
                    status="machine_readable"):
        return self.handover.build_packet(
            str(_support.DOC_DIR / file_name), status,
            "GEO_2024_LFS", "master", self.real_config,
        )

    def real_adapter(self, replies=()):
        client = FakeClient(replies)
        return model_adapter.ModelAdapter(
            self.real_config, self.contracts, client=client,
            sleep=lambda _: None, prompt_text=PROMPT,
        ), client

    def test_the_frozen_config_is_read_correctly(self):
        adapter, _ = self.real_adapter()
        # CHANGED (2026-09-18, gateway only): the frozen config names the
        # bank gateway's default model.
        self.assertEqual(adapter.model_id, "gpt-5.6-sol")     # model.id
        self.assertTrue(adapter.thinking_enabled)               # "adaptive"
        self.assertEqual(adapter.effort, self.real_config.model.effort)
        self.assertEqual(adapter.max_output_tokens, self.real_config.model.max_tokens)
        # transient_attempts counts EXTRA retries in the frozen config, so the
        # total must come from its own accessor.
        self.assertEqual(
            adapter.transient_total_calls, self.real_config.retry.transient_total_calls
        )
        self.assertEqual(adapter.prompt_caching, self.real_config.cache.enabled)

    def test_a_real_packet_becomes_a_native_pdf_document_block(self):
        packet = self.real_packet()
        self.assertTrue(packet["buildable"])
        adapter, _ = self.real_adapter()
        content = adapter.build_messages(packet)[0]["content"]
        document = [block for block in content if block["type"] == "document"]
        self.assertEqual(len(document), 1)
        self.assertEqual(document[0]["source"]["media_type"], "application/pdf")
        self.assertNotIn("\n", document[0]["source"]["data"])

    def test_the_folder_year_is_never_shown_to_the_model(self):
        """The year check only works if the model never sees the folder's year."""
        packet = self.real_packet()
        self.assertEqual(packet["folder_year"], 2024)
        adapter, _ = self.real_adapter()
        request = json.dumps(adapter.build_request(packet), default=str)
        self.assertNotIn("folder_year", request)
        self.assertNotIn("file_hash", request)
        self.assertNotIn("file_path", request)

    def test_the_real_prompt_file_renders_with_no_leftover_placeholders(self):
        client = FakeClient([FakeResponse(valid_json())])
        adapter = model_adapter.ModelAdapter(
            self.real_config, self.contracts, client=client, sleep=lambda _: None
        )
        # no prompt_text injected: it must load from config.prompt_path
        request = adapter.build_request(self.real_packet())
        blob = json.dumps(request, default=str)
        self.assertNotIn("{{", blob)
        for key in ("temperature", "top_p", "top_k"):
            self.assertNotIn(f'"{key}"', blob)

    def test_a_converted_text_packet_becomes_a_text_block(self):
        packet = {
            "current_file_name": "codes.dcf",
            "extension": ".dcf",
            "readability_status": "machine_readable",
            "survey_identifier": "GEO_2024_LFS",
            "survey_identifier_determined": True,
            "source_context": "master",
            "payload_kind": "text",
            "content": {"type": "text", "media_type": "text/plain",
                        "label": "converted text from .dcf",
                        "text": "[Dictionary]\nVariable: empstat", "chars": 30},
            "total_pages": None,
            "page_selection": [],
            "notes": [],
            "buildable": True,
            "folder_year": 2024,
        }
        adapter, _ = self.real_adapter()
        blocks = adapter.build_document_blocks(packet)
        self.assertEqual(blocks[0]["type"], "text")
        self.assertIn("empstat", blocks[0]["text"])

    def test_a_dict_packet_with_no_content_refuses_to_build_blocks(self):
        adapter, client = self.real_adapter()
        packet = self.handover.minimal_packet("x.pdf", "machine_readable")
        with self.assertRaises(model_adapter.ModelCallError):
            adapter.build_document_blocks(packet)
        self.assertEqual(client.calls, [])

    def test_file_context_reads_a_dict_packet(self):
        adapter, _ = self.real_adapter()
        context = json.loads(adapter.build_file_context(self.real_packet()))
        self.assertEqual(context["survey_identifier"], "GEO_2024_LFS")
        self.assertEqual(context["source_context"], "master")
        self.assertEqual(context["handover_mode"], "document")
        self.assertNotIn("folder_year", context)


class TestStructuredOutputSchema(AdapterTestBase):
    """The schema that goes on the wire is not the schema that validates.

    The structured-output decoder compiles what it is given and accepts only
    part of JSON Schema. The frozen contract uses pattern / minimum / maximum /
    minLength / minItems / maxItems / if / then / not, so sending it verbatim
    risks a 400 on EVERY file. A sanitized copy is sent instead; the frozen
    schema keeps validating the answer, which is the check that decides anything.
    """

    # Explicitly unsupported, or simply not on the supported list.
    UNSUPPORTED = {
        "$schema", "$id", "title", "default", "$comment",
        "if", "then", "else", "not", "dependentSchemas", "dependentRequired",
        "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
        "minLength", "maxLength", "pattern", "format",
        "minItems", "maxItems", "uniqueItems", "contains",
        "patternProperties", "propertyNames",
    }

    def walk(self, node, path="$", found=None):
        found = [] if found is None else found
        if isinstance(node, dict):
            for key, value in node.items():
                if key in self.UNSUPPORTED:
                    found.append((key, path))
                if isinstance(value, (dict, list)):
                    self.walk(value, f"{path}.{key}", found)
            if isinstance(node.get("type"), list):
                found.append(("type-union", path))
            if node.get("type") == "object" and "properties" in node:
                if node.get("additionalProperties") is not False:
                    found.append(("missing additionalProperties:false", path))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                self.walk(value, f"{path}[{index}]", found)
        return found

    def frozen(self):
        return self.contracts.raw["ai_classifier_schema"]

    def test_the_frozen_schema_really_does_carry_unsupported_keywords(self):
        # If this ever stops being true the sanitiser is dead weight - but until
        # then it is the reason a first live run would 400 on every file.
        self.assertTrue(self.walk(self.frozen()))

    def test_the_sanitized_schema_carries_none_of_them(self):
        sent = model_adapter.sanitize_schema_for_structured_output(self.frozen())
        self.assertEqual(self.walk(sent), [])

    def test_sanitising_does_not_mutate_the_frozen_schema(self):
        frozen = self.frozen()
        before = json.dumps(frozen, sort_keys=True)
        model_adapter.sanitize_schema_for_structured_output(frozen)
        self.assertEqual(json.dumps(frozen, sort_keys=True), before)

    def test_the_shape_guarantees_survive(self):
        frozen = self.frozen()
        sent = model_adapter.sanitize_schema_for_structured_output(frozen)
        self.assertEqual(sent["required"], frozen["required"])
        self.assertIs(sent["additionalProperties"], False)
        self.assertEqual(set(sent["properties"]), set(frozen["properties"]))
        # enums are the constraint that actually pins the taxonomy, and they stay
        self.assertEqual(
            sent["properties"]["certainty"]["enum"],
            frozen["properties"]["certainty"]["enum"],
        )
        self.assertIn("questionnaire_support", sent["properties"]["type_code"]["enum"])
        # ...and the AI still cannot name a file: no such field exists.
        self.assertNotIn("proposed_file_name", sent["properties"])

    def test_a_nullable_type_becomes_an_anyof(self):
        sent = model_adapter.sanitize_schema_for_structured_output({
            "type": "object",
            "additionalProperties": False,
            "properties": {"x": {"type": ["string", "null"], "pattern": "^a$"}},
        })
        self.assertEqual(
            sent["properties"]["x"], {"anyOf": [{"type": "string"}, {"type": "null"}]}
        )

    def test_a_nullable_enum_collapses_to_the_enum(self):
        sent = model_adapter.sanitize_schema_for_structured_output(
            {"type": ["string", "null"], "enum": ["a", "b", None]}
        )
        self.assertEqual(sent, {"enum": ["a", "b", None]})

    def test_dropping_a_rule_here_cannot_weaken_the_gate(self):
        # The conditional rules the sanitiser drops are still enforced after the
        # call: an unreadable file claiming certainty "sure" breaks allOf[0] and
        # the FROZEN validator still rejects it.
        bad = dict(VALID_OBJECT)
        bad.update({"type_code": "unreadable", "certainty": "sure",
                    "destination": None, "descriptor": None,
                    "classification_version": None})
        with self.assertRaises(Exception):
            self.contracts.validate_classifier_output(bad)


class TestNoNetwork(AdapterTestBase):
    def test_missing_prompt_text_refuses_to_call(self):
        adapter = model_adapter.ModelAdapter(FakeConfig(), self.contracts,
                                             client=FakeClient([]))
        with self.assertRaises(model_adapter.ModelCallError):
            adapter.build_request(FakePacket())

    def test_importing_the_module_needs_no_sdk_and_no_key(self):
        # If this module needed the SDK or a credential at import time, the whole
        # suite would fail on a machine without either.
        self.assertTrue(hasattr(model_adapter, "ModelAdapter"))


if __name__ == "__main__":
    unittest.main()
