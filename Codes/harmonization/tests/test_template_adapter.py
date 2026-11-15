"""Official-template fidelity and structured-construction regression checks.

CHANGED (2026-10-28, readable code): the render gives the plain form of a
block of the fixed value, the copy, the recode, the code maps and the
expression. render_compiled gives the compiled form with _plain_lines
patched to None, and the tests of the compiled text use it. The Stata
parity tests run both forms (FORMS, block_form and both_forms).
"""
import contextlib
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

from jsonschema import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import schema_catalog as catalog
import template_adapter as adapter
try:
    from .test_schema_catalog import (
        age_bands, age_dates, age_exact, base, classification,
        industry_original, lstatus_routing, questionnaire_logic, source,
        unresolved, wage_brackets,
    )
except ImportError:
    from test_schema_catalog import (
        age_bands, age_dates, age_exact, base, classification,
        industry_original, lstatus_routing, questionnaire_logic, source,
        unresolved, wage_brackets,
    )


def recode():
    p = base('male')
    p['construction'] = {
        'strategy': 'recode_or_standardize', 'source_id': 'raw_value',
        'mapping': [
            {'source_codes': [1], 'target': 1, 'evidence_refs': ['e1']},
            {'source_codes': [2], 'target': 0, 'evidence_refs': ['e1']},
        ], 'unmapped': 'missing_and_flag', 'evidence_refs': ['e1'],
        'explanation': 'Map survey sex codes to the GLD indicator.',
    }
    return p


def alternate_forms_proposal():
    p = lstatus_routing()
    p['sources'].append(source('form'))
    p['questions'][0]['applies_if'] = {
        'input': {'source_id': 'form'}, 'operator': 'eq', 'value': 1,
    }
    p['questions'][1]['applies_if'] = {
        'input': {'source_id': 'form'}, 'operator': 'eq', 'value': 2,
    }
    evidence = p['construction']['routes'][0]['evidence_refs']
    q1_yes = {'input': {'question_id': 'Q1'}, 'operator': 'eq', 'value': 1}
    p['construction']['routes'] = [
        {'when': q1_yes, 'assign': {'variable': 'lstatus', 'value': 1},
         'evidence_refs': evidence, 'explanation': 'Form one records employment.'},
        {'when': {'not': copy.deepcopy(q1_yes)},
         'assign': {'variable': 'lstatus', 'value': 1},
         'evidence_refs': evidence,
         'explanation': 'A negative form-one response is a synthetic route.'},
        {'when': {'input': {'question_id': 'Q1'}, 'operator': 'eq', 'value': None},
         'assign': {'variable': 'lstatus', 'value': 1},
         'evidence_refs': evidence,
         'explanation': 'An applicable missing form-one response is explicit.'},
        {'when': {'input': {'question_id': 'Q2'}, 'operator': 'eq', 'value': 1},
         'assign': {'variable': 'lstatus', 'value': 2},
         'evidence_refs': evidence, 'explanation': 'Form two records unemployment.'},
        {'when': {'always': True},
         'assign': {'variable': 'lstatus', 'value': 3},
         'evidence_refs': evidence,
         'explanation': 'All applicable questions were conclusively negative.'},
    ]
    # D1: every lstatus route carries its questionnaire logic.
    for item in p['construction']['routes']:
        item['questionnaire_when'] = questionnaire_logic(item['when'])
    return p


def todays_form(p):
    """Added (2026-09-29, card): an undecided last route keeps the Stata
    form of today."""
    p['construction']['routes'].append({
        'when': {'unresolved': True, 'reason': 'Synthetic undecided route.'},
        'questionnaire_when': {'always': True},
        'assign': {'variable': 'lstatus', 'value': 3}, 'evidence_refs': ['e1'],
        'explanation': 'Keeps the Stata form of today in this test.'})
    return p


def constant():
    p = base('year')
    p['sources'] = []
    p['construction'] = {
        'strategy': 'fixed_value_or_metadata', 'value': 2024,
        'context_basis': 'The documented survey year.', 'evidence_refs': ['e1'],
        'explanation': 'Use the documented year.',
    }
    return p


def calculation(operator='divide'):
    """The synthetic source stores interview years multiplied by 100."""
    p = base('int_year')
    p['construction'] = {
        'strategy': 'calculation_or_derivation', 'operation': 'arithmetic',
        'formula': {operator: [
            {'source_id': 'raw_value', 'unit': 'interview year x 100',
             'if_blank': 'blank'}, {'number': 100}]},
        'evidence_refs': ['e1'], 'explanation': 'Restore the documented interview year.',
    }
    return p


def output_schema(variable):
    path = catalog.ROOT / 'output schema' / f'output_{variable}.json'
    if not path.is_file():
        raise ValueError(f'No active output schema for {variable}')
    return json.loads(path.read_text())


def trusted(proposals, *, available_columns=None, column_types=None,
            approved_dependencies=None):
    """Trusted runtime context used by the adapter's production entry points."""
    proposals = list(proposals)
    identity = proposals[0] if proposals else base()
    if available_columns is None:
        available_columns = {
            source['id'] for proposal in proposals for source in proposal['sources']
            if source['kind'] != 'derived_source'
        }
    return {
        'available_columns': available_columns,
        'expected_survey_id': identity['survey_id'],
        'expected_input_revision': identity['input_revision'],
        'expected_shared_payload_sha256': identity['shared_payload_sha256'],
        'approved_dependencies': ({} if approved_dependencies is None
                                  else approved_dependencies),
        'column_types': column_types,
    }


def render(proposal, *, available_columns=None, column_types=None,
           approved_dependencies=None, **kwargs):
    context = trusted([proposal], available_columns=available_columns,
                      column_types=column_types,
                      approved_dependencies=approved_dependencies)
    kwargs.setdefault('proposal_schema', output_schema(proposal['variable']))
    return adapter.render_proposal(proposal, **context, **kwargs)


# CHANGED (2026-10-28, readable code): the two forms of a block. The plain
# form is the form of the render. The compiled form is the form of the
# render with _plain_lines patched to None: the tempvar form of before.
FORMS = ("plain", "compiled")


def block_form(form):
    """The context in which a render gives the block of ``form``."""
    if form == "compiled":
        return mock.patch.object(adapter, "_plain_lines", return_value=None)
    return contextlib.nullcontext()


def render_compiled(proposal, **kwargs):
    """The compiled form of the block (_plain_lines patched to None)."""
    with block_form("compiled"):
        return render(proposal, **kwargs)


def form_texts(build):
    """[(form, build())] for each form whose text differs: the plain form,
    then the compiled form when its text is not the text of the plain form.
    ``build`` makes the lines of one do-file part with render."""
    texts = []
    for form in FORMS:
        with block_form(form):
            text = build()
        if all(text != other for _form, other in texts):
            texts.append((form, text))
    return texts


def both_forms(build):
    """The lines of ``build()`` in the plain form and then in the compiled
    form, so one Stata run asserts the rows of both forms. A compiled text
    that equals the plain text is not repeated."""
    return [line for _form, text in form_texts(build) for line in text]


def render_batch(proposals, *, available_columns=None, column_types=None,
                 approved_dependencies=None, **kwargs):
    proposals = list(proposals)
    context = trusted(proposals, available_columns=available_columns,
                      column_types=column_types,
                      approved_dependencies=approved_dependencies)
    kwargs.setdefault(
        'proposal_schemas',
        {proposal['variable']: output_schema(proposal['variable'])
         for proposal in proposals},
    )
    return adapter.render_template(proposals, **context, **kwargs)


class TemplateAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = adapter.Template.from_path()

    def test_pinned_official_template_hash_and_identity(self):
        manifest = json.loads((adapter.TEMPLATES / 'template-source.json').read_text())
        self.assertEqual(manifest['repository'], 'https://github.com/worldbank/gld')
        self.assertEqual(manifest['commit'], '29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca')
        self.assertEqual(manifest['sha256'], hashlib.sha256(adapter.DEFAULT_TEMPLATE.read_bytes()).hexdigest())
        self.assertEqual(render_batch([]), self.template.text)

    def test_all_active_variables_map_and_keep_every_nonconstruction_byte(self):
        policies = json.loads((catalog.ROOT / 'schema-policies.json').read_text())
        # CHANGED (2026-09-30, B1 run loop): the owner deferred 15 variables:
        # "lets ignore panel for now", "Lets not code secondary employment for
        # now" and "can we remove t_hours_total and t_hours-others here and
        # njobs?" The catalog has 51 active policies now, so the old bound
        # "more than 60" fails. The test now asserts the exact count.
        # CHANGED (2026-11-12, section 10): 62 active policies. It was 51. The
        # loop below renders the block of each second-job variable too.
        self.assertEqual(62, len(policies))
        self.template.check_catalog()
        for variable in policies:
            with self.subTest(variable=variable):
                block = self.template.blocks[variable]
                rendered = render_batch([unresolved(variable)])
                self.assertEqual(rendered[:block.slot_start], self.template.text[:block.slot_start])
                tail = self.template.text[block.slot_end:]
                self.assertTrue(rendered.endswith(tail))
                original_labels = re.findall(r'^\s*(?:label|la)\s.*$', self.template.text, re.M)
                self.assertEqual(re.findall(r'^\s*(?:label|la)\s.*$', rendered, re.M), original_labels)
                self.assertEqual(rendered.count(f'*<_{variable}_>'), 1)
                self.assertEqual(rendered.count(f'*</_{variable}_>'), 1)

    def test_labels_come_from_template_not_canonical_label(self):
        age = render(age_exact())
        male = render(recode(), column_types={'raw_value': 'numeric'})
        self.assertIn('label var age "Individual age"', age)
        self.assertNotIn('label var age "Age in years"', age)
        self.assertIn('label var male "Sex - Ind is male"', male)
        self.assertIn('la de lblmale 1 "Male" 0 "Female"', male)

    def test_notes_cleanup_and_deferred_blocks_are_exact(self):
        rendered = render_batch(
            [unresolved('hhid'), lstatus_routing(), recode()],
            column_types={'q1': 'numeric', 'q2': 'numeric', 'raw_value': 'numeric'})
        # No education-isced proposal can accidentally populate the deferred block.
        for variable in ['educat_isced', 'educat4', 'educat5', 'industrycat4']:
            self.assertIn(self.template.block(variable), rendered)
        self.assertIn('replace lstatus = . if age < minlaborage', rendered)
        self.assertIn(self.template.block('hhid').split('egen hhid')[0], rendered)
        with self.assertRaises(ValueError):
            render_batch([unresolved('educat_isced')])

    def test_inline_tag_comments_and_crlf_are_preserved(self):
        text = self.template.text.replace('*<_age_>\n', '*<_age_> // official comment\n')
        text = text.replace('*</_age_>\n', '*</_age_> // closing comment\n').replace('\n', '\r\n')
        rendered = render_batch([age_exact()], template=adapter.Template.parse(text))
        self.assertIn('*<_age_> // official comment\r\n', rendered)
        self.assertIn('*</_age_> // closing comment\r\n', rendered)
        self.assertNotIn('\n', rendered.replace('\r\n', ''))

    def test_malformed_tags_and_ambiguous_slots_fail(self):
        for text in [
            '*<_age_>\ngen age=.\n',
            '*<_age_>\ngen age=.\n*</_male_>\n',
            '*<_age_>\ngen age=.\ngen age=.\n*</_age_>\n',
            '*<_age_>\nlabel var age "Age"\n*</_age_>\n',
            '*<_age_>\ngen age=.\n*</_age_>\n' * 2,
        ]:
            with self.subTest(text=text), self.assertRaises(adapter.TemplateError):
                adapter.Template.parse(text)

    def test_validation_happens_before_rendering(self):
        bad = age_exact(); bad['construction']['conversion'] = 'guess'
        with self.assertRaises(ValidationError):
            render_batch([bad])
        with self.assertRaises(ValidationError):
            render(age_exact(), proposal_schema=output_schema('male'))
        with self.assertRaisesRegex(ValueError, 'exactly the proposal variables'):
            render_batch([age_exact()], proposal_schemas={})
        with self.assertRaisesRegex(ValueError, 'absent from the approved assembly'):
            render(age_exact(), available_columns=['another_column'])
        with self.assertRaisesRegex(adapter.TemplateError, 'Duplicate proposal'):
            render_batch([age_exact(), age_exact()])

    # CHANGED (2026-10-28, readable code): the five tests below asserted the
    # compiled text of the render. The render gives the plain form now, so
    # each one asserts the compiled text of render_compiled, as before, and
    # the plain line of the render.

    def test_direct_copy_honors_missing_codes(self):
        p = age_exact(); p['sources'][0]['missing_codes'] = [999]
        result = render_compiled(p, available_columns=['raw_value'],
                                 column_types={'raw_value': 'numeric'})
        self.assertIn('confirm numeric variable raw_value', result)
        self.assertIn('raw_value != 999', result)
        self.assertIn('!missing(raw_value)', result)
        self.assertIn("rename `gld_result2' age", result)
        plain = render(p, available_columns=['raw_value'],
                       column_types={'raw_value': 'numeric'})
        self.assertIn('gen double age = raw_value if !missing(raw_value) '
                      '& raw_value != 999\n', plain)

    def test_recode_initializes_missing_without_implicit_carrythrough(self):
        result = render_compiled(recode(), column_types={'raw_value': 'numeric'})
        self.assertIn("generate double `gld_result2' = .", result)
        self.assertIn('raw_value == 1', result)
        self.assertIn('raw_value == 2', result)
        self.assertNotIn('recode raw_value', result)
        self.assertNotIn("replace `gld_result2' = raw_value", result)
        plain = render(recode(), column_types={'raw_value': 'numeric'})
        self.assertIn('gen double male = .\n', plain)
        self.assertIn('replace male = 1 if raw_value == 1\n', plain)
        self.assertNotIn('= raw_value if', plain)

    def test_constant_and_shared_numeric_arithmetic(self):
        self.assertIn("replace `gld_result2' = 2024", render_compiled(constant()))
        self.assertIn('gen double year = 2024\n', render(constant()))
        rendered = render(calculation(), column_types={'raw_value': 'numeric'})
        self.assertIn('(raw_value / 100.0)', rendered)
        self.assertIn('!missing(raw_value)', rendered)

    def test_numeric_outputs_reject_legacy_expression_constructions(self):
        for variable in ('int_year', 'male', 'weight', 'weight_q'):
            with self.subTest(variable=variable):
                proposal = base(variable)
                proposal['construction'] = {
                    'strategy': 'calculation_or_derivation',
                    'expression': {'operator': 'divide', 'arguments': [
                        {'input': {'source_id': 'raw_value'}}, {'literal': 100}],
                        'parameters': []},
                    'input_units': [{'input': {'source_id': 'raw_value'},
                                    'unit_or_format': 'units'}],
                    'evidence_refs': ['e1'], 'explanation': 'Obsolete expression shape.',
                }
                with self.assertRaises(ValidationError):
                    render(proposal, column_types={'raw_value': 'numeric'})

    def test_interval_imputation_and_original_zero(self):
        result = render_compiled(age_bands(), column_types={'raw_value': 'string'})
        self.assertIn("replace `gld_result2' = 2", result)
        self.assertIn("replace `gld_result2' = 85", result)
        self.assertIn('raw_value == "85+"', result)
        plain = render(age_bands(), column_types={'raw_value': 'string'})
        self.assertIn('replace age = 2 if raw_value == "0-4"\n', plain)
        self.assertIn('replace age = 85 if raw_value == "85+"\n', plain)
        self.assertIn('150.0', render(wage_brackets(), column_types={'raw_value': 'numeric'}))
        original = render(industry_original())
        self.assertNotIn('raw_value != 0', original)
        self.assertIn('assert real(', original)

    def test_question_binding_routes_keep_unknowns_and_universe(self):
        # CHANGED (2026-09-29, card): the owner asked, "I want to see that
        # route result and people table in the powershell console, along
        # with the exact do file code that you had there".
        # C3: the unknown-route guard belongs to the form of today. A
        # decidable proposal gets the readable form.
        p = lstatus_routing()
        p['questions'][0]['applies_if'] = {'input': {'source_id': 'q2'}, 'operator': 'eq', 'value': 1}
        types = {'q1': 'numeric', 'q2': 'numeric'}
        result = render(todays_form(copy.deepcopy(p)), column_types=types)
        self.assertIn('!missing(q1)', result)
        self.assertIn('!missing(q2)', result)
        self.assertIn('cond(', result)
        self.assertIn('replace lstatus = . if age < minlaborage', result)
        # Unknown earlier routes cannot silently fall through to an OLF default.
        self.assertIn("(`gld_route3' == 0 | `gld_route3' == -1)", result)
        readable = render(p, column_types=types)
        self.assertIn('replace lstatus = 1 if lstatus == . & q2 == 1 & q1 == 1\n', readable)
        self.assertIn('replace lstatus = . if age < minlaborage', readable)

    def test_alternate_forms_render_not_applicable_fallthrough(self):
        # CHANGED (2026-09-29, card): the owner asked, "I want to see that
        # route result and people table in the powershell console, along
        # with the exact do file code that you had there".
        # C3: in the readable form a test of a question needs the form that
        # asks it, also under not. The form of today keeps its four states.
        types = {'form': 'numeric', 'q1': 'numeric', 'q2': 'numeric'}
        rendered = render(todays_form(alternate_forms_proposal()), column_types=types)

        # -1 is the generated-code state for a question on another form. It
        # can reach the later form route, but negation and null tests preserve
        # -1 instead of converting it to true.
        self.assertIn('inlist((', rendered)
        self.assertIn('), 0, -1), -1, .)', rendered)
        self.assertIn('== 0 | `gld_route', rendered)
        self.assertIn('== -1', rendered)
        readable = render(alternate_forms_proposal(), column_types=types)
        self.assertIn('replace lstatus = 1 if lstatus == . & form == 1 & q1 != 1\n', readable)
        self.assertIn('replace lstatus = 1 if lstatus == . & form == 1 & !inlist(q1, 1, 2)\n',
                      readable)
        self.assertIn('replace lstatus = 2 if lstatus == . & form == 2 & q2 == 1\n', readable)

    def test_unmapped_questionnaire_codes_read_as_blank_and_maps_cannot_overlap(self):
        # CHANGED (2026-09-29, card): the owner asked, "I want to see that
        # route result and people table in the powershell console, along
        # with the exact do file code that you had there".
        # C3: the readable form tests the stored codes of the map. The guard
        # of the represented codes belongs to the form of today.
        types = {'q1': 'numeric', 'q2': 'numeric'}
        readable = render(lstatus_routing(), column_types=types)
        self.assertIn('replace lstatus = 1 if lstatus == . & q1 == 1 & q2 == 1\n', readable)
        p = todays_form(lstatus_routing())
        result = render(p, column_types=types)
        # The route tests only code 1. Code 2 appears because the generated
        # guard first proves that the stored value is represented at all.
        self.assertIn('(q1 == 2)', result)
        self.assertIn('(q2 == 2)', result)
        self.assertRegex(result, r"cond\(\(cond\(.+q1 == 2.+\)\) == 1, cond\(")
        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), and a stored
        # code outside the code map reads as blank. After the represented
        # guard, the fallback of "eq 1" is 0 (false), not . (unknown).
        self.assertIn('cond((!missing(q1)), ((q1 == 1)), 0), 0)', result)

        overlap = lstatus_routing()
        overlap['bindings'][0]['code_map'][1]['stored_codes'] = [1.0]
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'Overlapping single-choice'):
            render(overlap, column_types={'q1': 'numeric', 'q2': 'numeric'})

        boolean = lstatus_routing()
        boolean['bindings'][0]['code_map'][0]['stored_codes'] = [True]
        with self.assertRaisesRegex(adapter.UnsupportedConstruction, 'Boolean'):
            render(boolean, column_types={'q1': 'numeric', 'q2': 'numeric'})

    def test_source_code_equality_uses_stata_numeric_semantics(self):
        p = recode()
        p['construction']['mapping'].append(
            {'source_codes': [1.0], 'target': 0, 'evidence_refs': ['e1']})
        with self.assertRaisesRegex(adapter.UnsupportedConstruction, 'Stata equality'):
            render(p, column_types={'raw_value': 'numeric'})

        p = recode()
        p['construction']['mapping'][0]['source_codes'] = [0]
        p['construction']['mapping'][1]['source_codes'] = [-0.0]
        with self.assertRaisesRegex(adapter.UnsupportedConstruction, 'Stata equality'):
            render(p, column_types={'raw_value': 'numeric'})

        p = recode()
        p['construction']['mapping'][0]['source_codes'] = [True]
        with self.assertRaisesRegex(adapter.UnsupportedConstruction, 'Boolean'):
            render(p, column_types={'raw_value': 'numeric'})

    def test_source_literals_must_match_trusted_column_types(self):
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'trusted column_types'):
            render(recode())
        # CHANGED (2026-11-15, the column types): a code that can take the
        # type of its column gets it (schema_catalog.match_column_types), so
        # the number codes of recode() on a text column and the text '18' on
        # a number column render now. The test asserted a refusal for both.
        # A code that cannot take the type still refuses: a number in a test
        # of order on a text column, and the text 'eighteen' on a number
        # column. Owner, 2026-11-15: "yes lets do the fix as well".
        render(recode(), column_types={'raw_value': 'string'})
        p = age_exact()
        p['scope']['applies_if'] = {
            'input': {'source_id': 'raw_value'}, 'operator': 'ge', 'value': 18}
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'raw_value is string'):
            render(p, column_types={'raw_value': 'string'})

        p = age_exact()
        p['scope']['applies_if'] = {
            'input': {'source_id': 'raw_value'}, 'operator': 'eq', 'value': '18'}
        render(p, column_types={'raw_value': 'numeric'})
        p['scope']['applies_if']['value'] = 'eighteen'
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'raw_value is numeric'):
            render(p, column_types={'raw_value': 'numeric'})

        p = constant()
        p['sources'] = [source('unused')]
        p['sources'][0]['missing_codes'] = [999]
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'trusted column_types'):
            render(p)

    def test_existing_target_requires_retention_or_preservation(self):
        p = age_exact(); p['sources'][0]['id'] = 'age'; p['construction']['source_id'] = 'age'
        with self.assertRaisesRegex(adapter.UnsupportedConstruction, 'explicit preservation'):
            render(p)
        p['preserve_and_compare'] = {
            'provided_source_ids': ['age'], 'preserved_names': [{'source_id': 'age', 'name': 'age_provided'}],
            'comparison': 'requested', 'reason': 'Retain original source for comparison.',
        }
        result = render(p)
        self.assertLess(result.index('clonevar age_provided = age'), result.index('drop age'))

    def test_target_existence_comes_only_from_trusted_assembly_columns(self):
        p = age_exact()
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'Existing target needs'):
            render(p, available_columns={'raw_value', 'age'})

        p = unresolved('age')
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'Unresolved proposal cannot replace'):
            render(p, available_columns={'age'})

        # A proposal-authored retention claim cannot make the target
        # "existing" when the trusted inventory says otherwise.
        p = age_exact()
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'Verified retained target|new variable|absent'):
            p['construction'] = {
                'strategy': 'verified_gld_variable_retained', 'source_id': 'raw_value',
                'alignment': {key: {'evidence_refs': ['e1'], 'finding': 'Checked.'}
                              for key in ['definition', 'universe', 'reference_period',
                                          'codes_and_units']},
                'evidence_refs': ['e1'], 'explanation': 'Claimed retained output.',
            }
            render(p, available_columns={'raw_value'})

    def test_verified_retention_does_not_drop_source(self):
        p = age_exact(); p['sources'][0]['id'] = 'age'; p['construction'] = {
            'strategy': 'verified_gld_variable_retained', 'source_id': 'age',
            'alignment': {k: {'evidence_refs': ['e1'], 'finding': 'Checked.'}
                          for k in ['definition', 'universe', 'reference_period', 'codes_and_units']},
            'evidence_refs': ['e1'], 'explanation': 'Verified age in years.',
        }
        result = render_compiled(p)
        self.assertIn("replace age = `gld_result2'", result)
        self.assertNotIn('drop age', result)
        plain = render(p)
        self.assertIn('replace age = . if missing(age)\n', plain)
        self.assertNotIn('drop age', plain)

    def test_batch_identity_and_trusted_expected_revision_are_enforced(self):
        first, second = age_exact(), recode()
        second['survey_id'] = 'OTHER_SURVEY'
        with self.assertRaisesRegex(ValueError, 'share one survey_id'):
            render_batch([first, second], column_types={'raw_value': 'numeric'})

        second = recode()
        second['input_revision'] = copy.deepcopy(second['input_revision'])
        second['input_revision']['assembled_dataset']['sha256'] = 'c' * 64
        with self.assertRaisesRegex(ValueError, 'share one input_revision'):
            render_batch([first, second], column_types={'raw_value': 'numeric'})

        context = trusted([first])
        context['proposal_schemas'] = {'age': output_schema('age')}
        context['expected_survey_id'] = 'WRONG_SURVEY'
        with self.assertRaisesRegex(ValueError, 'trusted expected survey'):
            adapter.render_template([first], **context)
        context = trusted([first])
        context['proposal_schemas'] = {'age': output_schema('age')}
        context['expected_input_revision'] = copy.deepcopy(first['input_revision'])
        context['expected_input_revision']['assembly_manifest']['sha256'] = 'd' * 64
        with self.assertRaisesRegex(ValueError, 'trusted expected revision'):
            adapter.render_template([first], **context)

        with self.assertRaises(TypeError):
            adapter.render_template([first])

    def test_expression_type_arity_and_target_compatibility(self):
        p = calculation('minimum')
        p['construction']['formula']['minimum'].pop()
        with self.assertRaises(ValidationError):
            render(p, column_types={'raw_value': 'numeric'})

        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'not a number column'):
            render(calculation('add'), column_types={'raw_value': 'string'})

        p = base('hhid')
        p['sources'] = [source('left'), source('right')]
        p['construction'] = {
            'strategy': 'calculation_or_derivation',
            'expression': {
                'operator': 'concatenate',
                'arguments': [
                    {'input': {'source_id': 'left'}},
                    {'input': {'source_id': 'right'}},
                ],
                'parameters': [{'name': 'separator', 'value': '-'}],
            },
            'input_units': [
                {'input': {'source_id': 'left'}, 'unit_or_format': 'text'},
                {'input': {'source_id': 'right'}, 'unit_or_format': 'text'},
            ],
            'evidence_refs': ['e1'], 'explanation': 'Join documented text identifiers.',
        }
        result = render(p, column_types={'left': 'string', 'right': 'string'})
        self.assertIn('left + "-" + right', result)

        p['variable'] = 'int_year'
        with self.assertRaises(ValidationError):
            render(p, column_types={'left': 'string', 'right': 'string'})

    def test_forward_gld_dependencies_are_rejected_by_template_order(self):
        p = age_exact()
        p['dependencies'] = ['whours']
        p['dependency_revisions'] = {'whours': 'd' * 64}
        p['scope']['applies_if'] = {
            'input': {'gld_variable': 'whours'}, 'operator': 'ge', 'value': 0,
        }
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'Forward GLD dependency whours'):
            render(p)

        # year precedes int_year in the template, so it is a valid dependency
        # once its result has been approved.
        p = calculation('add')
        p['dependencies'] = ['year']
        p['dependency_revisions'] = {'year': 'c' * 64}
        p['scope']['applies_if'] = {
            'input': {'gld_variable': 'year'}, 'operator': 'ge', 'value': 2024}
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'no trusted approved result'):
            render(p, column_types={'raw_value': 'numeric'})

        # A same-batch proposal is still only a proposal. The downstream card
        # must be regenerated after year has an approved result revision.
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'no trusted approved result'):
            render_batch([constant(), p], column_types={'raw_value': 'numeric'})

        approved = {
            'year': {
                'survey_id': p['survey_id'],
                'input_revision': copy.deepcopy(p['input_revision']),
                'shared_payload_sha256': p['shared_payload_sha256'],
                'result_revision': 'c' * 64,
                'approval_scope': 'complete',
            },
        }
        # CHANGED (2026-10-28, readable code): the arithmetic operation gets
        # the plain form now, so the compiled text '(year >= 2024)' is read
        # on render_compiled. The plain form tests the universe on its last
        # line. Before, this assertion read the render.
        self.assertIn('(year >= 2024)', render_compiled(
            p, approved_dependencies=approved, column_types={'raw_value': 'numeric'}))
        self.assertIn('replace int_year = . if !(!missing(year) & year >= 2024)\n', render(
            p, approved_dependencies=approved, column_types={'raw_value': 'numeric'}))

        approved['year']['result_revision'] = 'e' * 64
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'does not match'):
            render(p, approved_dependencies=approved)
        approved['year']['result_revision'] = 'C' * 64
        with self.assertRaisesRegex(ValueError, 'lowercase SHA-256'):
            render(p, approved_dependencies=approved)
        approved['year'].pop('result_revision')
        with self.assertRaisesRegex(ValueError, 'must contain only'):
            render(p, approved_dependencies=approved)
        approved['year']['result_revision'] = 'c' * 64
        approved['year']['shared_payload_sha256'] = 'e' * 64
        # CHANGED (2026-10-28, readable code): render_compiled, as above.
        self.assertIn('(year >= 2024)', render_compiled(
            p, approved_dependencies=approved, column_types={'raw_value': 'numeric'}))
        self.assertIn('!(!missing(year) & year >= 2024)', render(
            p, approved_dependencies=approved, column_types={'raw_value': 'numeric'}))
        approved['year']['input_revision']['assembled_dataset']['sha256'] = 'e' * 64
        with self.assertRaisesRegex(ValueError, 'trusted revision'):
            render(p, approved_dependencies=approved)

        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'no trusted approved result'):
            render_batch([unresolved('year'), p])

    def test_derived_source_requires_declared_revision_pinned_approval(self):
        p = base('male')
        p['sources'] = [source('age', 'derived_source')]
        p['construction']['source_id'] = 'age'
        p['dependencies'] = ['age']
        p['dependency_revisions'] = {'age': 'c' * 64}
        approved = {
            'age': {
                'survey_id': p['survey_id'],
                'input_revision': copy.deepcopy(p['input_revision']),
                'shared_payload_sha256': p['shared_payload_sha256'],
                'result_revision': 'c' * 64,
                'approval_scope': 'complete',
            },
        }
        self.assertIn('confirm numeric variable age',
                      render(p, approved_dependencies=approved))

        q = copy.deepcopy(p)
        q['dependencies'] = []
        q['dependency_revisions'] = {}
        with self.assertRaisesRegex(ValueError, 'exactly the referenced'):
            render(q, approved_dependencies=approved)

        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'no trusted approved result'):
            render(p)

        approved['age']['result_revision'] = 'e' * 64
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'does not match'):
            render(p, approved_dependencies=approved)

    def test_preservation_aliases_are_globally_collision_free(self):
        p = age_exact()
        p['sources'][0]['id'] = 'age'
        p['construction']['source_id'] = 'age'
        p['preserve_and_compare'] = {
            'provided_source_ids': ['age'],
            'preserved_names': [{'source_id': 'age', 'name': 'male'}],
            'comparison': 'requested', 'reason': 'Retain for comparison.',
        }
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    'GLD template variable'):
            render(p)

        first = age_exact()
        first['sources'][0]['id'] = 'age'
        first['construction']['source_id'] = 'age'
        first['preserve_and_compare'] = {
            'provided_source_ids': ['age'],
            'preserved_names': [{'source_id': 'age', 'name': 'original_value'}],
            'comparison': 'requested', 'reason': 'Retain for comparison.',
        }
        second = recode()
        second['sources'][0]['id'] = 'male'
        second['construction']['source_id'] = 'male'
        second['preserve_and_compare'] = {
            'provided_source_ids': ['male'],
            'preserved_names': [{'source_id': 'male', 'name': 'original_value'}],
            'comparison': 'requested', 'reason': 'Retain for comparison.',
        }
        with self.assertRaisesRegex(adapter.UnsupportedConstruction, 'reused'):
            render_batch([first, second], available_columns={'age', 'male'},
                         column_types={'male': 'numeric'})

    def test_crosswalk_requires_rows_and_validates_target_values(self):
        p = classification('industrycat_isic')
        p['construction'] = {
            'strategy': 'classification_crosswalk', 'source_id': 'raw_value',
            'crosswalk_reference': 'approved:crosswalk', 'source_classification': 'national',
            'target_classification': 'isic_4', 'mapping_direction': 'source_to_target',
            'ambiguous_matches': 'flag_for_review', 'unmatched': 'missing_and_flag',
            'evidence_refs': ['e1'], 'explanation': 'Approved one-to-one crosswalk.',
        }
        p['domain']['crosswalk'] = {'availability': 'available', 'reference': 'approved:crosswalk', 'reason': 'Official.'}
        p['domain']['source_selection']['candidates'][0]['transformation'] = 'documented_crosswalk'
        with self.assertRaisesRegex(adapter.UnsupportedConstruction, 'mapping rows'):
            render(p, column_types={'raw_value': 'string'})
        rows = [{'source_codes': ['health'], 'target': '8610'}]
        self.assertIn('"8610"', render(
            p, column_types={'raw_value': 'string'},
            crosswalks={'approved:crosswalk': rows}))
        rows.append({'source_codes': ['health'], 'target': '8620'})
        with self.assertRaisesRegex(adapter.UnsupportedConstruction, 'Overlapping'):
            render(p, column_types={'raw_value': 'string'},
                   crosswalks={'approved:crosswalk': rows})
        numeric_rows = [
            {'source_codes': [1], 'target': '8610'},
            {'source_codes': [1.0], 'target': '8620'},
        ]
        with self.assertRaisesRegex(adapter.UnsupportedConstruction, 'Stata equality'):
            render(p, column_types={'raw_value': 'numeric'},
                   crosswalks={'approved:crosswalk': numeric_rows})

    def test_unsupported_operations_and_literal_injection_fail(self):
        with self.assertRaisesRegex(adapter.UnsupportedConstruction, 'completed_years|age_at_interview'):
            render(age_dates())
        p = calculation('normalize_weights')
        with self.assertRaises(ValidationError):
            render(p)
        p = age_exact()
        p['scope']['applies_if'] = {'input': {'source_id': 'raw_value'},
                                   'operator': 'eq', 'value': 'LFS "$SECRET"'}
        with self.assertRaisesRegex(adapter.UnsupportedConstruction, 'escaping'):
            render(p, column_types={'raw_value': 'string'})

    def test_automatic_metadata_distinguishes_formulas_from_placeholders(self):
        records = adapter.automatic_derivatives()
        # CHANGED (2026-09-30, B1 run loop): the owner deferred every
        # second-job variable: "Lets not code secondary employment for now".
        # industrycat4_2 and occup_skill_2 leave the automatic registry. Their
        # template formulas stay in the diagnostics, so their parents are
        # checked there.
        # CHANGED (2026-11-12, section 10): industrycat4_2 and occup_skill_2
        # are in the automatic registry again, with their parents. The set
        # held the four automatic variables of the primary job only. Owner,
        # 2026-11-12: "whatever I said about second job variables, forget
        # about that."
        self.assertEqual(set(records), {
            'educat4', 'educat5', 'industrycat4', 'occup_skill',
            'industrycat4_2', 'occup_skill_2',
        })
        self.assertEqual(records['industrycat4_2']['parents'], ['industrycat10_2'])
        self.assertEqual(records['occup_skill_2']['parents'], ['occup_2'])
        self.assertEqual(records['educat4']['parents'], ['educat7'])
        diagnostics = adapter.derivative_diagnostics()
        self.assertEqual(diagnostics['occup_skill_2']['parents'], ['occup_2'])
        self.assertEqual(diagnostics['industrycat4_2']['parents'], ['industrycat10_2'])
        self.assertTrue(diagnostics['occup_skill_2']['has_formula'])
        self.assertTrue(diagnostics['industrycat4_2']['has_formula'])
        self.assertEqual(len(diagnostics), 10)
        for variable in ['njobs', 'subnatidsurvey', 't_hours_others', 't_hours_total']:
            self.assertFalse(diagnostics[variable]['has_formula'])
            self.assertEqual(diagnostics[variable]['parents'], [])
        for variable, record in records.items():
            self.assertEqual(set(record), {
                'formula', 'formula_sha256', 'parents', 'has_formula', 'provenance',
            })
            self.assertEqual(
                record['formula_sha256'],
                hashlib.sha256(record['formula'].encode('utf-8')).hexdigest())
            manifest = json.loads((adapter.TEMPLATES / 'template-source.json').read_text())
            self.assertEqual(record['provenance'], {
                key: manifest[key]
                for key in ('repository', 'commit', 'path', 'sha256')
            })
            for line in record['formula'].splitlines():
                self.assertIn(line, diagnostics[variable]['block'])


if __name__ == '__main__':
    unittest.main()
