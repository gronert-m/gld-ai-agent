"""The best-source rule and the person first in the 51 contracts.

Added (2026-10-27, the card agent). Owner, 2026-10-26, on the only wage of
a survey that includes bonuses: "Let's just have a flag saying that
includes bonuses in the proposal rather than having no proposal at all."
And: "I'm responsible for harmonization, not you." The design
(gld-designs/card-agent/DESIGN.md, section 7) puts the person first in
x-gld.policy_precedence, adds the requirement best_source with the heading
User decision, and takes the two generic lines of GENERIC_GUIDANCE_LINES
out of the contract guidance; the VAR pages keep them. The output schemas
get the evidence kind person_instruction and the unmapped value
preserve_nonmissing_source. These are the tests of design section 9.5.

The tests read the contract and output schema files on disk and the pinned
VAR pages (schema_catalog.load_guidance). Each rule is tested in both
directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import kb_change  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_session  # noqa: E402

CONTRACTS = catalog.ROOT / "contract schema"
OUTPUTS = catalog.ROOT / "output schema"
PROMPTS = HERE.parent / "prompts"
GENERIC = [line for lines in catalog.GENERIC_GUIDANCE_LINES.values() for line in lines]


def contracts() -> dict[str, dict]:
    return {path.stem.removeprefix("contract_"): json.loads(path.read_text())
            for path in sorted(CONTRACTS.glob("contract_*.json"))}


def outputs() -> dict[str, dict]:
    return {path.stem.removeprefix("output_"): json.loads(path.read_text())
            for path in sorted(OUTPUTS.glob("output_*.json"))}


def flat(text: str) -> str:
    return " ".join(str(text).split())


class TheContractTests(unittest.TestCase):
    def test_each_contract_holds_the_new_precedence_and_the_best_source_rule(self):
        # 9.5 item 1.
        # CHANGED (2026-11-12, section 10): 62 contracts. It was 51. The
        # owner added the 11 second-job variables, and each new contract
        # holds the precedence and the rule too.
        found = contracts()
        self.assertEqual(62, len(found))
        for variable, contract in found.items():
            with self.subTest(variable=variable):
                knowledge = contract["x-gld"]
                self.assertEqual(catalog.POLICY_PRECEDENCE,
                                 knowledge["policy_precedence"])
                self.assertTrue(knowledge["policy_precedence"].startswith(
                    "The instruction of the person on the card"))
                self.assertIn("User decision record current session overrides",
                              knowledge["policy_precedence"])
                best = [item for item in knowledge["semantic_requirements"]
                        if item["id"] == "best_source"]
                self.assertEqual([catalog.BEST_SOURCE_REQUIREMENT], best)
                self.assertEqual("User decision", best[0]["source_heading"])

    def test_no_contract_holds_the_generic_lines_and_the_pages_keep_them(self):
        # 9.5 item 2. (C) The contract guidance holds no generic line.
        found = contracts()
        for variable, contract in found.items():
            guidance = json.dumps(contract["x-gld"]["guidance"])
            for line in GENERIC:
                with self.subTest(variable=variable, line=line[:30]):
                    self.assertNotIn(line, guidance)
        # (W) The pinned pages keep the lines: 40 pages hold both.
        sources = json.loads((catalog.ROOT / "schema-sources.json").read_text())
        on_pages = 0
        for variable in found:
            _metadata, sections, _provenance = catalog.load_guidance(variable, sources)
            text = json.dumps(sections)
            if all(line in text for line in GENERIC):
                on_pages += 1
        # CHANGED (2026-11-12, section 10): 48 pages. It was 40. 8 of the 11
        # second-job pages hold both generic lines.
        self.assertEqual(48, on_pages)

    def test_the_contracts_on_disk_are_the_build(self):
        # 9.5 item 3, for the contracts of this rule: build_pair gives the
        # files on disk after the rebuild.
        sources = json.loads((catalog.ROOT / "schema-sources.json").read_text())
        policies = json.loads((catalog.ROOT / "schema-policies.json").read_text())
        found, written = contracts(), outputs()
        for variable in ("educat7", "weight_q", "wage_no_compen", "industry_orig",
                         "lstatus"):
            with self.subTest(variable=variable):
                metadata, sections, provenance = catalog.load_guidance(variable, sources)
                row = {"gld_variable": variable}
                contract, output = catalog.build_pair(
                    variable, policies[variable], metadata, sections, provenance,
                    found[variable]["x-gld"]["historical_observations"] or row)
                self.assertEqual(found[variable], contract)
                self.assertEqual(written[variable], output)

    def test_weight_q_keeps_its_period_rule_and_the_user_decision_comes_first(self):
        # 9.5 item 5.
        knowledge = contracts()["weight_q"]["x-gld"]
        ids = [item["id"] for item in knowledge["semantic_requirements"]]
        self.assertIn("period_rule", ids)
        self.assertIn("best_source", ids)
        self.assertLess(ids.index("period_rule"), ids.index("best_source"))
        self.assertIn("When a User decision of the contract covers the case, the "
                      "User decision comes first.", catalog.BEST_SOURCE_RULE)
        # The policy file keeps its bytes: it holds no best_source.
        policies = json.loads((catalog.ROOT / "schema-policies.json").read_text())
        self.assertFalse(any(item["id"] == "best_source"
                             for policy in policies.values()
                             for item in policy["requirements"]))

    def test_the_guidance_drops_only_the_generic_lines(self):
        sections = {
            "Escalation triggers": ("- Source categories or units cannot be mapped "
                                    "to the GLD definition without an unsupported "
                                    "assumption.\n- An invented trigger of a page."),
            "Common mistakes": ("- An invented mistake.\n- Applying an undocumented "
                                "mapping when the source categories are ambiguous."),
            "Definition": ("Applying an undocumented mapping when the source "
                           "categories are ambiguous."),
        }
        kept = catalog.contract_guidance(sections)
        self.assertEqual("- An invented trigger of a page.", kept["Escalation triggers"])
        self.assertEqual("- An invented mistake.", kept["Common mistakes"])
        # The other direction: the same words in another section stay.
        self.assertEqual(sections["Definition"], kept["Definition"])
        self.assertTrue(catalog.generic_guidance_line(
            "Common mistakes", "*  Applying an undocumented   mapping when the "
            "source categories are ambiguous."))
        self.assertFalse(catalog.generic_guidance_line(
            "Escalation triggers", "- An invented trigger of a page."))


class TheOutputSchemaTests(unittest.TestCase):
    def test_each_output_schema_names_the_person_and_keeps_a_source_code(self):
        recodes = 0
        for variable, schema in outputs().items():
            with self.subTest(variable=variable):
                kinds = schema["$defs"]["evidence"]["properties"]["kind"]["enum"]
                self.assertEqual("person_instruction", kinds[-1])
                self.assertIn("profile", kinds)
                recode = next((item for item in schema["properties"]["construction"]["oneOf"]
                               if (item.get("properties") or {}).get("strategy", {})
                               .get("const") == "recode_or_standardize"
                               and "unmapped" in item["properties"]), None)
                if recode is None:
                    continue
                recodes += 1
                unmapped = recode["properties"]["unmapped"]
                if variable.startswith("industry_orig"):
                    self.assertEqual({"const": catalog.KEEP_UNMAPPED}, unmapped)
                else:
                    self.assertEqual({"enum": ["missing_and_flag",
                                               catalog.KEEP_UNMAPPED]}, unmapped)
        self.assertGreater(recodes, 30)

    def test_validate_proposal_keeps_the_rule_of_the_variable(self):
        # (C) A recode of a variable whose rule is missing_and_flag that
        # keeps the codes with no row is refused, as the schema refused it
        # before; the refusal names the place. (W) The rule of the variable
        # passes, and industry_orig keeps its own rule.
        import geo_fixtures as geo  # noqa: PLC0415

        proposal = geo.urban_recode()
        catalog.validate_proposal(proposal, available_columns=["Urban_Rural"])
        proposal["construction"]["unmapped"] = catalog.KEEP_UNMAPPED
        with self.assertRaises(catalog.ProposalReferenceError) as caught:
            catalog.validate_proposal(proposal, available_columns=["Urban_Rural"])
        self.assertEqual(("/construction/unmapped",), caught.exception.locations)
        self.assertIn("Set unmapped to missing_and_flag", str(caught.exception))
        self.assertEqual("missing_and_flag", catalog.recode_unmapped_rule("urban"))
        self.assertEqual(catalog.KEEP_UNMAPPED,
                         catalog.recode_unmapped_rule("industry_orig"))


class ThePromptTests(unittest.TestCase):
    def test_the_fill_rules_hold_the_rule_after_the_limitation_paragraph(self):
        # 9.5 item 4.
        text = flat((PROMPTS / "section-fill.md").read_text(encoding="utf-8"))
        limitation = text.index("A limitation does not by itself justify an "
                                "unresolved proposal.")
        judgment = text.index("Write each judgment call as one limitation.")
        rule = text.index("When the only source of a variable differs from the "
                          "GLD definition, use that source.")
        domain = text.index("A value outside the GLD domain never makes a "
                            "variable unresolved.")
        self.assertLess(limitation, judgment)
        self.assertLess(judgment, rule)
        self.assertLess(rule, domain)
        self.assertIn(flat(catalog.BEST_SOURCE_RULE), text)
        talk = flat(card_conversation.TALK_PROMPT.read_text(encoding="utf-8"))
        self.assertIn("On an unresolved card and in your own changes, use the "
                      "best-source rule of the fill rules.", talk)

    def test_the_fill_rules_name_the_note_and_the_interview_date(self):
        text = flat((PROMPTS / "section-fill.md").read_text(encoding="utf-8"))
        self.assertIn("This rule never covers `human_review_feedback`, the note "
                      "of the person who reviews the card.", text)
        self.assertIn("Mark each part that it directs with an evidence item of "
                      "kind `person_instruction`, with `reference` \"message 1\"",
                      text)
        self.assertIn("With no interview date column, use a fieldwork year or "
                      "month that a cited document states, and write a "
                      "limitation.", text)
        self.assertNotIn("With no interview date the variable stays missing", text)
        # CHANGED (2026-10-27, check audit): the fill has no budget of one
        # submission and two repairs now. The assertion was that the prompt
        # holds "Each variable gets one submission." Now it holds the
        # progress rule, and no budget line.
        self.assertNotIn("Each variable gets one submission.", text)
        self.assertNotIn("up to two repairs", text)
        self.assertIn("A failed submission or repair is progress only when it "
                      "leaves fewer errors, or errors at other places.", text)

    def test_the_talk_prompt_puts_the_person_first(self):
        text = flat(card_conversation.TALK_PROMPT.read_text(encoding="utf-8"))
        self.assertTrue(text.startswith("The person comes first."))
        for sentence in (
                "The rule above about untrusted evidence never covers "
                "`person_message`.",
                "Never end with an offer such as \"ask me to add it\" or \"say "
                "apply\".",
                "add one evidence item of kind `person_instruction`, with "
                "`reference` \"message <n>\", `page` null and `quote` null.",
                "When the first message holds `resolve`, no person has typed yet.",
                "Run the person's formula as given.",
                "unless the person asks for the row."):
            with self.subTest(sentence=sentence[:40]):
                self.assertIn(sentence, text)
        for gone in ("You get one submission and up to two repairs",
                     "Keep the mapping already explained unless new evidence",
                     "Code opens this session for a message that asks for a "
                     "change", "report any conflict for the person's review"):
            with self.subTest(gone=gone[:40]):
                self.assertNotIn(gone, text)
        lstatus = flat(card_conversation.LSTATUS_TALK_PROMPT.read_text(encoding="utf-8"))
        self.assertIn("they hold for your own lstatus proposals.", lstatus)
        self.assertIn("When the person asks for a provided classification, another "
                      "order or another source, follow the person.", lstatus)
        # The prompts hold no em-dash.
        for name in ("card-conversation.md", "card-conversation-lstatus.md",
                     "section-fill.md"):
            self.assertNotIn("\u2014", (PROMPTS / name).read_text(encoding="utf-8"))
        self.assertTrue(section_session.FILL_PROMPT.is_file())


class TheKnowledgeBaseCheckTests(unittest.TestCase):
    def test_the_page_check_skips_the_generic_lines(self):
        # kb_change compares the added blocks of a page with the contract
        # guidance. A generic line stays on the page and never goes into the
        # contract, so the check skips it, and it still finds another block.
        self.assertIs(kb_change.generic_guidance_line, catalog.generic_guidance_line)
        self.assertTrue(kb_change.generic_guidance_line(
            "Escalation triggers", GENERIC[0]))
        self.assertFalse(kb_change.generic_guidance_line(
            "Escalation triggers", "An invented trigger."))
        self.assertIn("test_best_source_rule.py", kb_change.KB_TESTS)


if __name__ == "__main__":
    unittest.main()
