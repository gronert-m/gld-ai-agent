"""Tests for the classifier config loader.

Everything here is offline: the loader parses YAML and validates values, it
never builds a client and never calls a model.
"""
from __future__ import annotations

import dataclasses
import hashlib
import tempfile
import textwrap
import unittest
from pathlib import Path

import yaml

import _support  # noqa: F401  (puts the module dir on sys.path)

import classifier_config
from classifier_config import (
    ClassifierConfig,
    ConfigError,
    default_config,
    load_classifier_config,
)

MODULE_DIR = Path(classifier_config.__file__).resolve().parent
COMMITTED_YAML = MODULE_DIR / "classifier_config.yaml"


def write_config(directory: Path, text: str, name: str = "cfg.yaml") -> Path:
    path = directory / name
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return path


def write_prompt(
    directory: Path,
    body: str = "classify the document",
    label: str = "p2",
    name: str = "classifier_prompt.txt",
    recorded_sha: str | None = None,
) -> Path:
    """Write a prompt file plus the PROMPT_VERSIONS.md row live mode checks."""
    prompt_path = directory / name
    prompt_path.write_text(body, encoding="utf-8")
    sha = recorded_sha if recorded_sha is not None else hashlib.sha256(
        prompt_path.read_bytes()
    ).hexdigest()
    (directory / "PROMPT_VERSIONS.md").write_text(
        "| Label | Date | sha256 | What changed |\n"
        "| --- | --- | --- | --- |\n"
        f"| {label} | 2026-08-21 | `{sha}` | test row |\n",
        encoding="utf-8",
    )
    return prompt_path


class TestDefaults(unittest.TestCase):
    def test_default_is_fixture_mode(self):
        config = default_config()
        self.assertEqual(config.mode, "fixture")
        self.assertFalse(config.is_live)
        self.assertIsNone(config.config_path)
        self.assertIsNone(config.config_sha256)

    def test_no_path_returns_defaults(self):
        self.assertEqual(load_classifier_config(None), default_config())

    def test_default_values(self):
        c = default_config()
        self.assertEqual(c.version, 1)
        # CHANGED (2026-09-18, gateway only): the default model id is the
        # bank gateway's default, not a Claude id. The gateway is the only
        # model route, and it does not serve claude-opus-5.
        self.assertEqual(c.model.id, "gpt-5.6-sol")
        self.assertEqual(c.model.model_id, "gpt-5.6-sol")
        self.assertEqual(c.model.max_tokens, 16000)
        self.assertEqual(c.model.thinking, "adaptive")
        self.assertTrue(c.model.thinking_enabled())
        self.assertEqual(c.model.effort, "medium")
        self.assertEqual(c.model.max_retries_sdk, 0)
        # ASSERTION CHANGED (2026-09-18, gateway only). It said the default
        # api_key_env was ANTHROPIC_API_KEY. The field is gone: the World
        # Bank gateway is the only route, and it is the default.
        self.assertEqual(c.model.provider, "wb_gateway")
        self.assertFalse(hasattr(c.model, "api_key_env"))
        # 600s, the SDK's own default: a client-side timeout does not stop the
        # server, so a short one buys a fully billed generation we throw away.
        self.assertEqual(c.model.timeout_seconds, 600.0)
        self.assertTrue(c.model.structured_outputs)
        self.assertEqual(c.prompt.version, "p2")
        self.assertEqual(c.prompt.path, MODULE_DIR / "classifier_prompt.txt")
        self.assertEqual(c.pages.max_pages, 12)
        self.assertEqual(c.pages.strategy, "first_and_last")
        self.assertEqual(c.retry.repair_attempts, 1)
        self.assertEqual(c.retry.transient_attempts, 2)
        self.assertEqual(c.retry.backoff_seconds, 2.0)
        self.assertEqual(c.concurrency.max_workers, 4)
        self.assertEqual(c.max_workers, 4)
        self.assertEqual(c.cost.max_files_per_run, 50)
        # The send ceiling is the honest worst case, not the file count:
        # 50 files x 2 repair rounds x 3 transient attempts.
        self.assertEqual(c.cost.max_total_model_calls, 300)
        self.assertTrue(c.cache.enabled)
        self.assertIsNone(c.cache.responses_path)
        self.assertEqual(c.fixture.responses_path, MODULE_DIR / "fixtures" / "responses.json")
        self.assertEqual(c.responses_path, MODULE_DIR / "fixtures" / "responses.json")

    def test_retry_totals(self):
        c = default_config()
        # transient_attempts / repair_attempts are EXTRA calls after the first.
        self.assertEqual(c.retry.transient_total_calls, 3)
        self.assertEqual(c.retry.repair_total_calls, 2)

    def test_page_policy_signature_stable(self):
        # A silent change to the page policy shows up here, not in the audit.
        self.assertEqual(default_config().pages.signature(), "first_and_last;max12;first5+last;whole12;bytes20000000")

    def test_attribution_block(self):
        attribution = default_config().attribution()
        self.assertEqual(
            attribution,
            {
                "mode": "fixture",
                "model_id": "gpt-5.6-sol",  # CHANGED (2026-09-18): the gateway default
                "thinking": "adaptive",
                "effort": "medium",
                "prompt_version": "p2",
                "page_policy": "first_and_last;max12;first5+last;whole12;bytes20000000",
                "config_sha256": None,
            },
        )

    def test_config_is_frozen(self):
        config = default_config()
        with self.assertRaises(dataclasses.FrozenInstanceError):
            config.mode = "live"  # type: ignore[misc]
        with self.assertRaises(dataclasses.FrozenInstanceError):
            config.model.effort = "max"  # type: ignore[misc]

    def test_no_temperature_anywhere(self):
        # Correction 3: temperature must not exist as a knob at all.
        def field_names(obj) -> set[str]:
            return {f.name for f in dataclasses.fields(obj)}

        config = default_config()
        banned = {"temperature", "top_p", "top_k", "budget_tokens"}
        for block in (
            config,
            config.model,
            config.prompt,
            config.pages,
            config.retry,
            config.concurrency,
            config.cost,
            config.cache,
            config.fixture,
        ):
            self.assertEqual(field_names(block) & banned, set(), repr(block))

        # ...and no banned key in the committed YAML, at any level (the words
        # do appear there, in the comment explaining why the keys do not).
        raw = yaml.safe_load(COMMITTED_YAML.read_text(encoding="utf-8"))
        self.assertEqual(set(raw) & banned, set())
        for key, value in raw.items():
            if isinstance(value, dict):
                self.assertEqual(set(value) & banned, set(), key)


class TestCommittedFile(unittest.TestCase):
    def test_committed_yaml_loads_and_is_fixture_mode(self):
        config = load_classifier_config(COMMITTED_YAML)
        self.assertEqual(config.mode, "fixture")
        self.assertEqual(config.config_path, COMMITTED_YAML)
        self.assertEqual(len(config.config_sha256 or ""), 64)

    def test_committed_yaml_matches_the_built_in_defaults(self):
        # The committed file documents the defaults; if it ever drifts from
        # them, one of the two is wrong.
        loaded = load_classifier_config(COMMITTED_YAML)
        defaults = default_config()
        replaced = dataclasses.replace(loaded, config_path=None, config_sha256=None)
        self.assertEqual(replaced, defaults)


class TestOverrides(unittest.TestCase):
    def test_override_every_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "prompts").mkdir()
            write_prompt(tmp_path / "prompts", label="p2", name="other_prompt.txt")
            path = write_config(tmp_path, """
                version: 1
                mode: live
                fixture:
                  responses_path: canned/answers.json
                model:
                  id: claude-sonnet-5
                  max_tokens: 8000
                  thinking: "off"
                  effort: low
                  max_retries_sdk: 0
                  provider: wb_gateway
                  timeout_seconds: 45
                  structured_outputs: false
                prompt:
                  version: p2
                  path: prompts/other_prompt.txt
                pages:
                  max_pages: 4
                  strategy: all
                retry:
                  repair_attempts: 0
                  transient_attempts: 3
                  backoff_seconds: 0.5
                concurrency:
                  max_workers: 1
                cost:
                  max_files_per_run: 5
                  max_total_model_calls: 20
                cache:
                  enabled: false
                  responses_path: answers_cache.json
            """)
            c = load_classifier_config(path)

        self.assertEqual(c.mode, "live")
        self.assertTrue(c.is_live)
        self.assertEqual(c.model.id, "claude-sonnet-5")
        self.assertEqual(c.model.max_tokens, 8000)
        self.assertEqual(c.model.thinking, "off")
        self.assertFalse(c.model.thinking_enabled())
        self.assertEqual(c.model.effort, "low")
        self.assertEqual(c.model.max_retries_sdk, 0)
        self.assertFalse(c.model.structured_outputs)
        # ASSERTION CHANGED (2026-09-18, gateway only). The override set
        # api_key_env and read it back. The loader refuses that key now, so
        # the override sets the one provider instead.
        self.assertEqual(c.model.provider, "wb_gateway")
        self.assertEqual(c.model.timeout_seconds, 45.0)
        self.assertIsInstance(c.model.timeout_seconds, float)
        self.assertEqual(c.prompt.version, "p2")
        self.assertEqual(c.pages.max_pages, 4)
        self.assertEqual(c.pages.strategy, "all")
        self.assertEqual(c.pages.signature(), "all;max4;first5+last;whole4;bytes20000000")
        self.assertEqual(c.retry.repair_attempts, 0)
        self.assertEqual(c.retry.transient_attempts, 3)
        self.assertEqual(c.retry.backoff_seconds, 0.5)
        self.assertEqual(c.concurrency.max_workers, 1)
        self.assertEqual(c.cost.max_files_per_run, 5)
        self.assertEqual(c.cost.max_total_model_calls, 20)
        self.assertFalse(c.cache.enabled)
        # The answer cache is configured independently of prompt caching, so
        # forcing fresh answers does not also drop the cached prefix.
        self.assertEqual(c.cache.responses_path.name, "answers_cache.json")

    def test_partial_config_keeps_the_other_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_prompt(Path(tmp))
            path = write_config(Path(tmp), """
                mode: live
                model:
                  effort: high
            """)
            c = load_classifier_config(path)
        self.assertEqual(c.mode, "live")
        self.assertEqual(c.model.effort, "high")
        # CHANGED (2026-09-18, gateway only): the default model id is the
        # bank gateway's default. See the test of the defaults above.
        self.assertEqual(c.model.id, "gpt-5.6-sol")
        self.assertEqual(c.model.max_tokens, 16000)
        self.assertEqual(c.pages.max_pages, 12)
        self.assertEqual(c.cost.max_files_per_run, 50)

    def test_relative_paths_resolve_against_config_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp).resolve()
            path = write_config(tmp_path, """
                fixture:
                  responses_path: canned/answers.json
                prompt:
                  path: prompts/p.txt
            """)
            c = load_classifier_config(path)
            self.assertEqual(c.fixture.responses_path, tmp_path / "canned" / "answers.json")
            self.assertEqual(c.prompt.path, tmp_path / "prompts" / "p.txt")

    def test_absolute_paths_are_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp).resolve()
            path = write_config(tmp_path, f"""
                fixture:
                  responses_path: {tmp_path / 'elsewhere.json'}
            """)
            c = load_classifier_config(path)
            self.assertEqual(c.fixture.responses_path, tmp_path / "elsewhere.json")

    def test_pinned_model_id_is_kept_verbatim(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_config(Path(tmp), """
                model:
                  id: claude-opus-4-8
            """)
            self.assertEqual(load_classifier_config(path).model.id, "claude-opus-4-8")


class TestRejections(unittest.TestCase):
    def assert_rejected(self, body: str, *needles: str) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            path = write_config(Path(tmp), body)
            with self.assertRaises(ConfigError) as ctx:
                load_classifier_config(path)
        message = str(ctx.exception)
        for needle in needles:
            self.assertIn(needle, message)
        return message

    # -- file-level ------------------------------------------------------
    def test_missing_file_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope.yaml"
            with self.assertRaises(ConfigError) as ctx:
                load_classifier_config(missing)
        self.assertIn("not found", str(ctx.exception))

    def test_directory_instead_of_file_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ConfigError) as ctx:
                load_classifier_config(Path(tmp))
        self.assertIn("not a file", str(ctx.exception))

    def test_empty_file_raises(self):
        self.assert_rejected("", "must be a YAML mapping")

    def test_non_mapping_top_level_raises(self):
        self.assert_rejected("- mode: fixture\n", "must be a YAML mapping")

    def test_broken_yaml_raises(self):
        self.assert_rejected("mode: [fixture\n", "not valid UTF-8 YAML")

    # -- unknown keys ----------------------------------------------------
    def test_unknown_top_level_key_raises(self):
        self.assert_rejected("mode: fixture\nmodle: live\n", "unknown key", "modle")

    def test_unknown_nested_key_raises(self):
        self.assert_rejected("model:\n  identifier: claude-opus-5\n",
                             "unknown key", "identifier", "model")

    def test_typo_block_name_does_not_silently_default(self):
        self.assert_rejected("page_policy:\n  max_pages: 3\n", "unknown key", "page_policy")

    # -- the banned sampling knobs ---------------------------------------
    def test_temperature_is_refused(self):
        message = self.assert_rejected("model:\n  temperature: 0.0\n",
                                       "model.temperature is not allowed")
        self.assertIn("400", message)

    def test_top_level_temperature_is_refused(self):
        self.assert_rejected("temperature: 0\n", "temperature is not allowed")

    def test_budget_tokens_is_refused(self):
        self.assert_rejected("model:\n  budget_tokens: 4000\n",
                             "model.budget_tokens is not allowed")

    # -- mode ------------------------------------------------------------
    def test_bad_mode_raises(self):
        self.assert_rejected("mode: dry_run\n", "mode must be one of", "'dry_run'")

    def test_mode_wrong_type_raises(self):
        self.assert_rejected("mode: 3\n", "mode must be a string")

    def test_mode_case_is_not_normalised(self):
        self.assert_rejected("mode: Live\n", "mode must be one of")

    # -- version ---------------------------------------------------------
    def test_bad_version_raises(self):
        self.assert_rejected("version: 2\n", "version must be 1")

    # -- model -----------------------------------------------------------
    def test_floating_model_alias_raises(self):
        self.assert_rejected("model:\n  id: claude-opus-latest\n",
                             "pinned model id", "floating alias")

    def test_empty_model_id_raises(self):
        self.assert_rejected('model:\n  id: ""\n', "model.id must not be empty")

    def test_model_id_with_whitespace_raises(self):
        self.assert_rejected('model:\n  id: " claude-opus-5"\n', "whitespace")

    def test_bad_thinking_raises(self):
        self.assert_rejected("model:\n  thinking: enabled\n",
                             "model.thinking must be one of", "'enabled'")

    def test_bad_effort_raises(self):
        self.assert_rejected("model:\n  effort: ultra\n",
                             "model.effort must be one of", "'ultra'")

    def test_thinking_off_with_max_effort_raises(self):
        self.assert_rejected('model:\n  thinking: "off"\n  effort: max\n',
                             "cannot be combined", "400")

    def test_thinking_off_with_xhigh_effort_raises(self):
        self.assert_rejected('model:\n  thinking: "off"\n  effort: xhigh\n',
                             "cannot be combined")

    def test_max_tokens_too_small_raises(self):
        self.assert_rejected("model:\n  max_tokens: 100\n",
                             "model.max_tokens must be between 2000 and 128000")

    def test_max_tokens_wrong_type_raises(self):
        self.assert_rejected("model:\n  max_tokens: plenty\n",
                             "model.max_tokens must be an integer")

    def test_max_retries_sdk_out_of_range_raises(self):
        # 0 is the ONLY accepted value: model_adapter refuses to build a client
        # with SDK retries on, because they multiply this module's own bounded
        # retry loops. The config layer says so instead of the first paid call.
        self.assert_rejected("model:\n  max_retries_sdk: 9\n",
                             "model.max_retries_sdk must be between 0 and 0")
        self.assert_rejected("model:\n  max_retries_sdk: 1\n",
                             "model.max_retries_sdk must be between 0 and 0")

    def test_timeout_zero_raises(self):
        self.assert_rejected("model:\n  timeout_seconds: 0\n",
                             "model.timeout_seconds must be > 0")

    def test_model_block_not_a_mapping_raises(self):
        self.assert_rejected("model: claude-opus-5\n", "model must be a mapping")

    # -- pages / retry / concurrency / cost / cache ------------------------
    def test_max_pages_zero_raises(self):
        self.assert_rejected("pages:\n  max_pages: 0\n",
                             "pages.max_pages must be between 1 and 100")

    def test_bad_page_strategy_raises(self):
        self.assert_rejected("pages:\n  strategy: first_only\n",
                             "pages.strategy must be one of")

    def test_repair_attempts_above_cap_raises(self):
        self.assert_rejected("retry:\n  repair_attempts: 4\n",
                             "retry.repair_attempts must be between 0 and 3")

    def test_transient_attempts_negative_raises(self):
        self.assert_rejected("retry:\n  transient_attempts: -1\n",
                             "retry.transient_attempts must be between 0 and 5")

    def test_backoff_seconds_wrong_type_raises(self):
        self.assert_rejected("retry:\n  backoff_seconds: soon\n",
                             "retry.backoff_seconds must be a number")

    def test_max_workers_zero_raises(self):
        self.assert_rejected("concurrency:\n  max_workers: 0\n",
                             "concurrency.max_workers must be between 1 and 16")

    def test_max_workers_bool_raises(self):
        # bool is a subclass of int in Python; "true" is a mistake, not a 1.
        self.assert_rejected("concurrency:\n  max_workers: true\n",
                             "concurrency.max_workers must be an integer")

    def test_max_files_per_run_zero_raises(self):
        self.assert_rejected("cost:\n  max_files_per_run: 0\n",
                             "cost.max_files_per_run must be between 1 and 10000")

    def test_cache_enabled_wrong_type_raises(self):
        self.assert_rejected("cache:\n  enabled: yes please\n",
                             "cache.enabled must be true or false")

    def test_empty_path_raises(self):
        self.assert_rejected('prompt:\n  path: ""\n', "prompt.path must not be empty")

    def test_prompt_version_wrong_type_raises(self):
        self.assert_rejected("prompt:\n  version: 2\n", "prompt.version must be a string")


class TestLivePromptAttribution(unittest.TestCase):
    """Live mode must prove the prompt label names the file that will be sent."""

    LIVE = "mode: live\n"

    def load_live(self, tmp: Path):
        return load_classifier_config(write_config(tmp, self.LIVE))

    def assert_live_rejected(self, tmp: Path, *needles: str) -> None:
        with self.assertRaises(ConfigError) as ctx:
            self.load_live(tmp)
        for needle in needles:
            self.assertIn(needle, str(ctx.exception))

    def test_live_with_matching_sha_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            prompt = write_prompt(tmp_path)
            config = self.load_live(tmp_path)
        self.assertTrue(config.is_live)
        self.assertEqual(config.prompt_path, prompt.resolve())
        self.assertEqual(config.prompt_version, "p2")

    def test_live_without_prompt_file_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_live_rejected(Path(tmp), "prompt.path does not exist")

    def test_live_without_versions_table_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            write_prompt(tmp_path)
            (tmp_path / "PROMPT_VERSIONS.md").unlink()
            self.assert_live_rejected(tmp_path, "PROMPT_VERSIONS.md")

    def test_live_with_unlisted_label_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            write_prompt(tmp_path, label="p7")  # config still asks for p2
            self.assert_live_rejected(tmp_path, "has no row in")

    def test_live_with_sha_mismatch_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            write_prompt(tmp_path, recorded_sha="0" * 64)
            self.assert_live_rejected(tmp_path, "records sha256", "new label")

    def test_live_detects_an_edited_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            prompt = write_prompt(tmp_path)
            self.load_live(tmp_path)  # clean before the edit
            prompt.write_text("classify the document, but differently", encoding="utf-8")
            self.assert_live_rejected(tmp_path, "records sha256")

    def test_fixture_mode_needs_no_prompt_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_config(Path(tmp), "mode: fixture\n")
            config = load_classifier_config(path)
        self.assertEqual(config.mode, "fixture")
        self.assertFalse(config.prompt.path.exists())

    def test_committed_defaults_satisfy_the_live_check(self):
        # The committed prompt + PROMPT_VERSIONS.md must agree, so a live run
        # is one config file away rather than a hash hunt.
        with tempfile.TemporaryDirectory() as tmp:
            path = write_config(Path(tmp), f"""
                mode: live
                prompt:
                  version: p2
                  path: {MODULE_DIR / 'classifier_prompt.txt'}
            """)
            config = load_classifier_config(path)
        self.assertTrue(config.is_live)


class TestRenamedKeyHints(unittest.TestCase):
    def test_old_key_names_get_a_hint(self):
        cases = {
            "cost_guard:\n  max_files_per_run: 5\n": "cost_guard -> cost",
            "model:\n  model_id: claude-opus-5\n": "model_id -> model.id",
            "prompt:\n  prompt_version: p1\n": "prompt_version -> prompt.version",
            "handover:\n  first_n_pages: 5\n": "handover -> pages",
        }
        for body, hint in cases.items():
            with self.subTest(body=body), tempfile.TemporaryDirectory() as tmp:
                path = write_config(Path(tmp), body)
                with self.assertRaises(ConfigError) as ctx:
                    load_classifier_config(path)
                self.assertIn("renamed:", str(ctx.exception))
                self.assertIn(hint, str(ctx.exception))


class TestNoNetworkOrCredentials(unittest.TestCase):
    def test_loader_never_reads_the_api_key(self):
        # ASSERTION CHANGED (2026-09-18, gateway only). It said the config
        # held the NAME of the key variable, ANTHROPIC_API_KEY. The config
        # holds no key name at all now, and a file that sets one is refused.
        config = default_config()
        self.assertFalse(hasattr(config.model, "api_key_env"))
        rendered = repr(config)
        self.assertNotIn("sk-", rendered)
        self.assertNotIn("ANTHROPIC", rendered)

    def test_an_api_key_setting_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_config(Path(tmp),
                                "model:\n  api_key_env: ANTHROPIC_API_KEY\n")
            with self.assertRaises(ConfigError) as ctx:
                load_classifier_config(path)
        self.assertIn("api_key_env is not allowed", str(ctx.exception))
        self.assertIn("World Bank gateway", str(ctx.exception))

    def test_only_the_gateway_is_a_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("anthropic", "openai"):
                with self.subTest(provider=name):
                    path = write_config(Path(tmp),
                                        f"model:\n  provider: {name}\n")
                    with self.assertRaises(ConfigError) as ctx:
                        load_classifier_config(path)
                    self.assertIn("['wb_gateway']", str(ctx.exception))
            path = write_config(Path(tmp), "model:\n  provider: wb_gateway\n")
            self.assertEqual("wb_gateway",
                             load_classifier_config(path).model.provider)

    def test_module_imports_no_client_sdk(self):
        source = (MODULE_DIR / "classifier_config.py").read_text(encoding="utf-8")
        for banned in ("import anthropic", "import requests", "import httpx", "urllib.request"):
            self.assertNotIn(banned, source)


class TestTypedShape(unittest.TestCase):
    def test_load_returns_the_dataclass(self):
        self.assertIsInstance(load_classifier_config(COMMITTED_YAML), ClassifierConfig)
        self.assertTrue(dataclasses.is_dataclass(ClassifierConfig))


if __name__ == "__main__":
    unittest.main()
