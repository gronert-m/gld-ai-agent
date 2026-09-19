"""Tests for the crosswalk rule: a correspondence table is a classification.

The GFFS naming convention gives Occ-Class- to any occupation classification
not based on ISCO, and Ind-Class- to any industry classification not based on
ISIC. It has no Other- prefix. Prompt p2 told the model that a correspondence
table "is other", and a real conversion table from NCO 1968 to NCO 2004 was
renamed IND_1999_EUS_Other-01.pdf because of it. Prompt p4 files such a table
as occupation_classification_other or industry_classification_other, and it
still never gives the table a versioned ISIC or ISCO type.

Every group tests both directions. A check that passes on the correct text is
also shown to fail on the wrong text.

The survey IND_1999_EUS and the descriptor NCO1968-NCO2004-Conversion come from
the owner's real file. The industry descriptor NIC1998-NIC2004 is an invented
example.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import _support  # noqa: F401  (puts the module dir on sys.path)

import assemble
import classifier_config
import model_adapter
import unfile
from classifier_config import ConfigError, load_classifier_config
from contracts import ClassifierValidationError, load_contracts

MODULE_DIR = Path(classifier_config.__file__).resolve().parent
PROMPT_PATH = MODULE_DIR / "classifier_prompt.txt"
VERSIONS_PATH = MODULE_DIR / "PROMPT_VERSIONS.md"

CURRENT_LABEL = "p4"
SURVEY = "IND_1999_EUS"

# The p2 bullet, word for word. The tests put it back into a copy of the prompt
# to prove that the rule check catches it.
OLD_BULLET = (
    "  - A correspondence or concordance table between two classifications is not a\n"
    "    code list. Do not classify it as the ISIC or ISCO type. It is other.\n"
)

# The bullet in section 5.2 that holds the crosswalk rule: the first line and
# its indented continuation lines.
_BULLET_RE = re.compile(r"^  - A correspondence[^\n]*\n(?:    [^\n]*\n)*", re.MULTILINE)


def flat(text: str) -> str:
    return " ".join(text.split())


def crosswalk_bullet(prompt_text: str) -> str | None:
    match = _BULLET_RE.search(prompt_text)
    return flat(match.group(0)) if match else None


def crosswalk_rule_problems(prompt_text: str) -> list[str]:
    """Every way the prompt text breaks the p4 crosswalk rule. Empty means none."""
    problems = []
    if "Do not classify it as the ISIC or ISCO type. It is other." in flat(prompt_text):
        problems.append("the p2 sentence that sends the table to other is still there")
    bullet = crosswalk_bullet(prompt_text)
    if bullet is None:
        return problems + ["section 5.2 has no correspondence table bullet"]
    required = (
        "A correspondence, concordance or conversion table between classifications "
        "is classification material.",
        "It never takes a versioned type, industry_classification_isic or "
        "occupation_classification_isco, because it maps between versions or "
        "schemes and names no single version.",
        "A table that maps occupation codes is occupation_classification_other",
        "a table that maps industry codes is industry_classification_other, even "
        "when one side is ISCO or ISIC.",
        "classification_version stays null",
        "The descriptor names both sides",
        "never as a classification token",
    )
    for phrase in required:
        if phrase not in bullet:
            problems.append(f"missing: {phrase!r}")
    # Only a table between different kinds of classification may be other.
    for sentence in re.findall(r"[^.]*\bis other\.", bullet):
        if "different kinds of classification" not in sentence:
            problems.append(f"sends a crosswalk to other: {sentence.strip()!r}")
    return problems


def descriptor_rule_problems(descriptor: str, contracts) -> list[str]:
    """The prompt's descriptor rules 7.2 and 7.4, as far as code can judge them."""
    problems = []
    pattern = contracts.raw["ai_classifier_schema"]["properties"]["descriptor"]["pattern"]
    if not re.search(pattern, descriptor):
        problems.append("fails the schema pattern (7.2 characters)")
    if len(descriptor.split("-")) > 2:
        problems.append("more than two words (7.2)")
    for token in contracts.classification_tokens():
        if token in descriptor:
            problems.append(f"holds the classification token {token} (7.4)")
    taxonomy = contracts.raw["document_taxonomy"]
    for entry in list(taxonomy["types"]) + list(taxonomy["escape_hatches"]):
        prefix = entry.get("filename_prefix")
        if prefix and re.search(re.escape(prefix).replace(r"\#", r"\d"), descriptor):
            problems.append(f"holds the type prefix {prefix} (7.4)")
    return problems


def write_live_config(directory: Path, prompt_path: Path, version: str | None = None) -> Path:
    """Write a live config in the shape run_readiness writes it.

    run_readiness sets mode, prompt.path and the answer cache, and it sets no
    prompt.version, so a live run takes the loader's default label. A version
    is added only for the test that pins an old label on purpose.
    """
    lines = [
        "mode: live",
        "prompt:",
        f"  path: {json.dumps(str(prompt_path))}",
    ]
    if version is not None:
        lines.append(f"  version: {version}")
    lines += [
        "cache:",
        "  enabled: true",
        f"  responses_path: {json.dumps(str(directory / 'classifier_answers.json'))}",
    ]
    path = directory / "live_config.yaml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------
class TestPromptCrosswalkRule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = PROMPT_PATH.read_text(encoding="utf-8")
        cls.contracts = load_contracts()

    def test_the_prompt_carries_the_p4_rule(self):
        self.assertEqual(crosswalk_rule_problems(self.text), [])

    def test_the_check_catches_the_p2_rule(self):
        bullet = _BULLET_RE.search(self.text).group(0)
        old_text = self.text.replace(bullet, OLD_BULLET)
        self.assertNotEqual(old_text, self.text)
        problems = crosswalk_rule_problems(old_text)
        self.assertTrue(any("p2 sentence" in p for p in problems), problems)
        self.assertTrue(any("sends a crosswalk to other" in p for p in problems), problems)
        self.assertTrue(any("never takes a versioned type" in p for p in problems), problems)

    def test_the_check_catches_a_rule_that_drops_the_versioned_ban(self):
        weakened = self.text.replace(
            "It never takes a versioned type,\n"
            "    industry_classification_isic or occupation_classification_isco, because\n"
            "    it maps between versions or schemes and names no single version.",
            "It may take any classification type.",
        )
        self.assertNotEqual(weakened, self.text)
        problems = crosswalk_rule_problems(weakened)
        self.assertTrue(any("never takes a versioned type" in p for p in problems), problems)

    def test_the_header_names_the_current_label(self):
        self.assertEqual(self.text.splitlines()[1], f"Prompt version: {CURRENT_LABEL}")

    def test_section_9_still_keeps_the_version_null_for_other_types(self):
        self.assertIn(
            "classification_version is filled only for the two standard "
            "classification types, and it is null for every other type.",
            flat(self.text),
        )

    def test_the_descriptor_example_follows_the_descriptor_rules(self):
        # The rules this check enforces must still be in the prompt.
        self.assertIn("Keep it to one or two words.", flat(self.text))
        self.assertIn("no classification token", flat(self.text))
        example = re.search(r"for example ([A-Za-z0-9-]+)\.", crosswalk_bullet(self.text))
        self.assertIsNotNone(example)
        self.assertEqual(example.group(1), "NCO1968-NCO2004")
        self.assertEqual(descriptor_rule_problems(example.group(1), self.contracts), [])

    def test_the_descriptor_check_catches_a_bad_descriptor(self):
        self.assertIn(
            "holds the classification token ISCO-2008- (7.4)",
            descriptor_rule_problems("NCO2004-ISCO-2008-", self.contracts),
        )
        self.assertIn(
            "more than two words (7.2)",
            descriptor_rule_problems("NCO1968-NCO2004-Conversion", self.contracts),
        )
        self.assertIn(
            "holds the type prefix Occ-Class- (7.4)",
            descriptor_rule_problems("Occ-Class-NCO2004", self.contracts),
        )
        self.assertIn(
            "fails the schema pattern (7.2 characters)",
            descriptor_rule_problems("NCO 1968_2004", self.contracts),
        )


# --------------------------------------------------------------------------
class TestVersionGuard(unittest.TestCase):
    def test_the_live_config_takes_p4_and_the_p4_hash_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = load_classifier_config(write_live_config(Path(tmp), PROMPT_PATH.resolve()))
        self.assertTrue(config.is_live)
        self.assertEqual(config.prompt_version, CURRENT_LABEL)
        self.assertEqual(config.prompt_path, PROMPT_PATH.resolve())
        recorded = classifier_config._recorded_prompt_sha(VERSIONS_PATH, CURRENT_LABEL)
        self.assertEqual(recorded, sha256_of(PROMPT_PATH))

    def test_the_p4_row_is_the_top_row_of_the_table(self):
        rows = [line for line in VERSIONS_PATH.read_text(encoding="utf-8").splitlines()
                if re.match(r"^\| p\d+ \|", line)]
        self.assertEqual([row.split("|")[1].strip() for row in rows], ["p4", "p2", "p1"])

    def test_the_old_label_cannot_name_the_new_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_live_config(Path(tmp), PROMPT_PATH.resolve(), version="p2")
            with self.assertRaises(ConfigError) as ctx:
                load_classifier_config(path)
        self.assertIn("records sha256", str(ctx.exception))

    def test_a_one_byte_change_to_the_prompt_is_refused(self):
        real_hash = sha256_of(PROMPT_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            prompt_copy = tmp_path / "classifier_prompt.txt"
            shutil.copyfile(PROMPT_PATH, prompt_copy)
            shutil.copyfile(VERSIONS_PATH, tmp_path / "PROMPT_VERSIONS.md")
            config_path = write_live_config(tmp_path, prompt_copy)

            # The unchanged copy loads, so the refusal below comes from the edit.
            self.assertEqual(load_classifier_config(config_path).prompt_version, CURRENT_LABEL)

            data = bytearray(prompt_copy.read_bytes())
            index = data.index(b"CLASSIFIER")
            data[index] = ord("c")
            prompt_copy.write_bytes(bytes(data))
            self.assertEqual(prompt_copy.stat().st_size, PROMPT_PATH.stat().st_size)

            with self.assertRaises(ConfigError) as ctx:
                load_classifier_config(config_path)
        self.assertIn("records sha256", str(ctx.exception))
        self.assertIn("new label", str(ctx.exception))
        # The real prompt was never touched.
        self.assertEqual(sha256_of(PROMPT_PATH), real_hash)


# --------------------------------------------------------------------------
class TestContractsWithTheEditedTaxonomy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()
        taxonomy = cls.contracts.raw["document_taxonomy"]
        cls.entries = {e["type_code"]: e for e in taxonomy["types"]}

    def definition(self, type_code: str) -> str:
        return flat(self.entries[type_code]["definition"])

    def test_the_other_types_name_the_conversion_table(self):
        self.assertEqual(
            self.definition("occupation_classification_other"),
            "An occupation classification not based on ISCO, including a conversion "
            "or correspondence table between classifications or their versions, even "
            "when one side is ISCO.",
        )
        self.assertEqual(
            self.definition("industry_classification_other"),
            "An industry classification not based on ISIC, including a conversion or "
            "correspondence table between classifications or their versions, even "
            "when one side is ISIC.",
        )

    def test_the_versioned_types_exclude_the_conversion_table(self):
        for type_code in ("industry_classification_isic", "occupation_classification_isco"):
            with self.subTest(type_code=type_code):
                self.assertIn(
                    "A conversion or correspondence table between versions or "
                    "classifications is not this type",
                    self.definition(type_code),
                )

    def test_risk_prefix_and_destination_are_unchanged(self):
        expected = {
            "industry_classification_isic": ("ISIC-R#-", "high"),
            "industry_classification_other": ("Ind-Class-", "low"),
            "occupation_classification_isco": ("ISCO-####-", "high"),
            "occupation_classification_other": ("Occ-Class-", "low"),
        }
        for type_code, (prefix, risk) in expected.items():
            with self.subTest(type_code=type_code):
                self.assertEqual(
                    self.contracts.type_prefix_and_destination(type_code), (prefix, "Technical")
                )
                self.assertEqual(self.contracts.auto_file_risk(type_code), risk)

    def answer(self, **overrides):
        obj = {
            "current_file_name": "ConcersionTable_national occupational classificaiton 1968_2004.pdf",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": SURVEY,
            "type_code": "occupation_classification_other",
            "destination": "Technical",
            "descriptor": "NCO1968-NCO2004",
            "classification_version": None,
            "certainty": "sure",
            "evidence": [{"decision": "type_code", "location": "page 1",
                          "finding": "Title reads 'Conversion table NCO 1968 to NCO 2004'"}],
        }
        obj.update(overrides)
        return obj

    def test_the_schema_accepts_a_crosswalk_with_a_null_version(self):
        self.contracts.validate_classifier_output(self.answer())
        self.contracts.validate_classifier_output(
            self.answer(type_code="industry_classification_other", descriptor="NIC1998-NIC2004")
        )

    def test_the_schema_refuses_a_version_token_on_the_other_types(self):
        with self.assertRaises(ClassifierValidationError):
            self.contracts.validate_classifier_output(
                self.answer(classification_version="ISCO-2008-")
            )
        with self.assertRaises(ClassifierValidationError):
            self.contracts.validate_classifier_output(
                self.answer(type_code="industry_classification_other",
                            classification_version="ISIC-R4-")
            )

    def test_the_model_sees_the_new_rule_and_the_new_definitions(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = load_classifier_config(write_live_config(Path(tmp), PROMPT_PATH.resolve()))
        adapter = model_adapter.ModelAdapter(config, self.contracts, client=None)
        packet = SimpleNamespace(
            current_file_name="ConcersionTable.pdf", extension=".pdf",
            readability_status="machine_readable", survey_identifier=SURVEY,
            survey_identifier_determined=True, source_context="master",
            handover_mode="pdf_attachment", total_pages=3, page_selection=(1, 2, 3),
            notes=(),
        )
        stable, _per_document = adapter.render_prompt(packet)
        sent = flat(stable)
        self.assertEqual(crosswalk_rule_problems(stable), [])
        self.assertIn(self.definition("occupation_classification_other"), sent)
        self.assertIn(self.definition("industry_classification_other"), sent)
        self.assertNotIn("{{", stable)


# --------------------------------------------------------------------------
class TestNamingForTheOwnersFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()

    def build(self, type_code: str, descriptor: str | None, classification_version=None) -> str:
        parts = {
            "type_code": type_code,
            "descriptor": descriptor,
            "language": None,
            "classification_version": classification_version,
            "ext": ".pdf",
        }
        return assemble.build_name(SURVEY, parts, self.contracts, ext=".pdf")

    def assert_filed_cleanly(self, name: str, type_code: str) -> None:
        _prefix, destination = self.contracts.type_prefix_and_destination(type_code)
        self.assertTrue(assemble.check_name(name, destination, ".pdf", self.contracts).all_pass)
        self.assertTrue(unfile.is_gffs_aligned(name, SURVEY, self.contracts))
        # A second run keeps the name instead of building a new one.
        self.assertTrue(assemble.name_already_aligned(
            name, SURVEY, type_code, None, ".pdf", self.contracts))
        batch = assemble.resolve_batch(
            [{"file_name": "table.pdf", "type_code": type_code, "name": name,
              "survey_id": SURVEY, "ext": ".pdf"}],
            self.contracts,
        )
        self.assertEqual(batch["final_names"], {"table.pdf": name})
        self.assertEqual(batch["other_numbering"], {})

    def test_the_owners_file_gets_an_occ_class_name(self):
        name = self.build("occupation_classification_other", "NCO1968-NCO2004-Conversion")
        self.assertEqual(name, "IND_1999_EUS_Occ-Class-NCO1968-NCO2004-Conversion.pdf")
        self.assert_filed_cleanly(name, "occupation_classification_other")

    def test_the_prompt_example_descriptor_gives_an_occ_class_name(self):
        name = self.build("occupation_classification_other", "NCO1968-NCO2004")
        self.assertEqual(name, "IND_1999_EUS_Occ-Class-NCO1968-NCO2004.pdf")
        self.assert_filed_cleanly(name, "occupation_classification_other")

    def test_an_industry_table_gets_an_ind_class_name(self):
        name = self.build("industry_classification_other", "NIC1998-NIC2004")
        self.assertEqual(name, "IND_1999_EUS_Ind-Class-NIC1998-NIC2004.pdf")
        self.assert_filed_cleanly(name, "industry_classification_other")

    def test_the_other_fallback_still_gives_an_other_name(self):
        placeholder = self.build("other", "NCO1968-NCO2004-Conversion")
        self.assertEqual(placeholder, "IND_1999_EUS_Other-PENDING.pdf")
        batch = assemble.resolve_batch(
            [{"file_name": "table.pdf", "type_code": "other", "name": placeholder,
              "survey_id": SURVEY, "ext": ".pdf"}],
            self.contracts,
        )
        final = batch["final_names"]["table.pdf"]
        self.assertEqual(final, "IND_1999_EUS_Other-01.pdf")
        self.assertTrue(unfile.is_gffs_aligned(final, SURVEY, self.contracts))

    def test_the_original_name_is_not_aligned(self):
        original = "ConcersionTable_national occupational classificaiton 1968_2004.pdf"
        self.assertFalse(unfile.is_gffs_aligned(original, SURVEY, self.contracts))

    def test_a_versioned_name_is_not_kept_for_a_crosswalk(self):
        # A table filed by hand under an ISCO name is rebuilt, not kept.
        self.assertFalse(assemble.name_already_aligned(
            "IND_1999_EUS_ISCO-1968-NCO1968-NCO2004.pdf", SURVEY,
            "occupation_classification_other", None, ".pdf", self.contracts))
        # The versioned type cannot be built without a version token.
        with self.assertRaises(ValueError):
            self.build("occupation_classification_isco", "NCO1968-NCO2004")


if __name__ == "__main__":
    unittest.main()
