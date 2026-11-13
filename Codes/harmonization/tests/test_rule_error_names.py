"""A rule error names the rule, the item and the place to repair.

Added (2026-09-30, fix 4). The owner approved F1 of build 2 on 2026-09-29,
"the group 1 -- i think we need to fix them". A rule error must name the
rule, the item and the place to repair, so that a paid attempt does not end
on a fault that the model cannot find. The GEO simulation of 2026-09-30 ended
on the dependency rule: the column Age had the kind derived_source, and
dependencies was empty. The rows below are invented synthetic cases, not
survey data.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import proposal_transport as transport  # noqa: E402
import schema_catalog as catalog  # noqa: E402
from test_data_logic import envelope, repair, routes_proposal, with_flags  # noqa: E402
from test_schema_catalog import (  # noqa: E402
    age_bands, age_exact, classification, industry_original, lstatus_routing,
    source, wage_brackets,
)

RULE = 'Proposal dependencies must be exactly the referenced GLD outputs'
GEO_MESSAGE = (
    RULE + '. These derived_source ids are not in dependencies: Age. A '
    'derived_source is a GLD variable that an earlier approved harmonization '
    'step produced. For each, change its kind to raw_answer, or list it in '
    'dependencies')
UNUSED = ('No condition, expression or derived_source uses these '
          'dependencies: age. Remove each from dependencies and '
          'dependency_revisions')


def with_age_source(kind='derived_source', column='Age'):
    """Put an age column first and use it in the scope, as GEO did."""
    p = routes_proposal()
    p['sources'].insert(0, source(column, kind))
    p['scope']['applies_if'] = {'input': {'source_id': column},
                                'operator': 'ge', 'value': 15}
    return p


def pilot_session(p, columns=('Age', 'q1', 'q2'), approved=None):
    """A draft session as the labor-status run builds it."""
    return transport.ProposalDraftSession(
        expected_variable='lstatus',
        proposal_schema=transport.load_output_schema('lstatus'),
        available_columns=list(columns),
        expected_input_revision=p['input_revision'],
        expected_shared_payload_sha256=p['shared_payload_sha256'],
        expected_survey_id=p['survey_id'],
        expected_row_unit='person',
        questionnaire_documents={'synthetic-form': 1},
        require_questionnaire_evidence=True,
        expected_dependency_revisions={} if approved is None else approved,
    )


def resolve(document, pointer):
    """Return the node at one JSON pointer, or raise KeyError or IndexError."""
    node = document
    for token in pointer[1:].split('/'):
        token = token.replace('~1', '/').replace('~0', '~')
        node = node[int(token)] if isinstance(node, list) else node[token]
    return node


class DependencyErrorTests(unittest.TestCase):
    def refused(self, p, **options):
        with self.assertRaises(catalog.ProposalReferenceError) as caught:
            catalog.validate_proposal(p, **options)
        return caught.exception

    def test_the_geo_case_names_age_and_the_location_of_its_kind(self):
        p = with_age_source()
        error = self.refused(p)
        self.assertEqual(GEO_MESSAGE, str(error))
        self.assertEqual(('/sources/0/kind',), error.locations)

    def test_the_geo_case_is_repaired_at_the_reported_location(self):
        p = with_age_source()
        draft = pilot_session(p)
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            draft.submit(envelope(p))
        error = caught.exception
        self.assertEqual(('/sources/0/kind',), error.locations)
        self.assertEqual(
            'The submitted proposal failed its authoritative local schema or '
            'reference checks: ' + GEO_MESSAGE
            + ' (ProposalReferenceError at proposal:/sources/0/kind)', str(error))
        proposal, validation = draft.repair(repair(error.base_revision, [
            {'op': 'replace', 'path': '/sources/0/kind', 'value': 'raw_answer'}]))
        self.assertTrue(validation['schema_valid'])
        self.assertTrue(draft.is_valid)
        self.assertEqual(source('Age'), proposal['sources'][0])
        self.assertEqual([], proposal['dependencies'])

    def test_a_declared_derived_source_still_validates(self):
        p = with_age_source(column='age')
        p['dependencies'] = ['age']
        p['dependency_revisions'] = {'age': 'c' * 64}
        catalog.validate_proposal(p, available_columns={'q1', 'q2'})
        _proposal, validation = pilot_session(
            p, columns=('q1', 'q2'), approved={'age': 'c' * 64}).submit(envelope(p))
        self.assertTrue(validation['schema_valid'])

    def test_an_undeclared_derived_source_is_still_refused(self):
        p = with_age_source(column='age')
        error = self.refused(p, available_columns={'q1', 'q2'})
        self.assertEqual(GEO_MESSAGE.replace(': Age.', ': age.'), str(error))
        self.assertEqual(('/sources/0/kind',), error.locations)
        # CHANGED (2026-10-27, check audit): the transport adds the GLD
        # variable age to dependencies (PC-12). With no approved age the
        # submission is still refused, now as a dependency with no approved
        # result. The assertion was the one location /sources/0/kind.
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            pilot_session(p, columns=('q1', 'q2')).submit(envelope(p))
        self.assertEqual(('/dependency_revisions', '/dependencies'),
                         caught.exception.locations)
        self.assertIn(transport._UNAPPROVED_DEPENDENCY, str(caught.exception))

    def test_an_unused_dependency_names_its_place_in_the_list(self):
        p = routes_proposal()
        p['dependencies'] = ['age']
        p['dependency_revisions'] = {'age': 'c' * 64}
        error = self.refused(p)
        self.assertEqual(RULE + '. ' + UNUSED, str(error))
        self.assertEqual(('/dependencies/0', '/dependency_revisions'), error.locations)

    def test_both_sides_are_named_together(self):
        p = with_age_source()
        p['dependencies'] = ['age']
        p['dependency_revisions'] = {'age': 'c' * 64}
        error = self.refused(p)
        self.assertEqual(GEO_MESSAGE + '. ' + UNUSED, str(error))
        self.assertEqual(('/sources/0/kind', '/dependencies/0', '/dependency_revisions'),
                         error.locations)

    def test_an_undeclared_gld_variable_input_names_its_location(self):
        p = routes_proposal()
        p['scope']['applies_if'] = {'input': {'gld_variable': 'age'},
                                    'operator': 'ge', 'value': 15}
        error = self.refused(p)
        self.assertEqual('Undeclared GLD dependency: age', str(error))
        self.assertEqual(('/scope/applies_if/input/gld_variable', '/dependencies'),
                         error.locations)

    def test_each_output_schema_describes_each_source_kind(self):
        # CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey:
        # "leave subnatidsurvey missing for now". 64 active, 3 deferred.
        # CHANGED (2026-09-30, B1 run loop): the owner deferred 15 more
        # variables: "lets ignore panel for now", "Lets not code secondary employment for
        # now" and "can we remove t_hours_total and t_hours-others here and
        # njobs?" 51 active.
        # CHANGED (2026-11-12, section 10): 62 active. It was 51.
        paths = sorted((catalog.ROOT / 'output schema').glob('output_*.json'))
        self.assertEqual(62, len(paths))
        for path in paths:
            with self.subTest(schema=path.name):
                kind = json.loads(path.read_text())['$defs']['source']['properties']['kind']
                self.assertEqual(['raw_answer', 'provided_classification', 'derived_source'],
                                 kind['enum'])
                for text in (
                        'raw_answer: an assembled column as the survey file stores '
                        'it, including values that the NSO derived, such as age.',
                        'provided_classification: an NSO classification of the '
                        'target variable, such as an employed flag.',
                        'derived_source: a GLD variable that an earlier approved '
                        'harmonization step produced. List it in dependencies.'):
                    self.assertIn(text, kind['description'])


class OtherRuleErrorTests(unittest.TestCase):
    """Item 3: other rule errors name the item and the exact location."""

    @staticmethod
    def faults():
        cases = {}
        p = lstatus_routing()
        p['bindings'][0]['source_ids'] = ['q1', 'zz']
        cases['binding source'] = (p, {}, 'Unknown binding source: zz',
                                   ('/bindings/0/source_ids', '/sources'))
        p = lstatus_routing()
        p['bindings'][0]['code_map'][0]['question_code'] = 98765
        cases['binding code'] = (
            p, {}, 'Invalid response-code binding of question: Q1. The code map '
            'names a code that the question does not print',
            ('/bindings/0/code_map/0/question_code', '/questions/0/options'))
        cases['absent source'] = (
            age_exact(), {'available_columns': {'other'}},
            'Source is absent from the approved assembly: raw_value', ('/sources/0/id',))
        p = age_exact()
        p['dependency_revisions'] = {'lstatus': 'c' * 64}
        cases['extra revision'] = (
            p, {}, 'Dependency revisions must match dependencies exactly '
            '(extra revisions: lstatus)', ('/dependency_revisions',))
        p = age_bands()
        p['construction']['intervals'].insert(1, {
            'source_code': '3-9', 'lower': 3, 'upper': 9, 'evidence_refs': ['e1']})
        cases['age overlap'] = (p, {}, 'Age intervals overlap',
                                ('/construction/intervals/0', '/construction/intervals/1'))
        p = wage_brackets()
        p['construction']['intervals'].append(copy.deepcopy(p['construction']['intervals'][0]))
        cases['interval code'] = (p, {}, 'Duplicate interval code',
                                  ('/construction/intervals/1/source_code',))
        p = classification()
        p['domain']['source_selection']['selected_candidate_id'] = 'zz'
        cases['candidate'] = (p, {}, 'Unknown selected classification candidate: zz',
                              ('/domain/source_selection/selected_candidate_id',))
        # CHANGED (2026-10-27, check audit): the case 'industry zero' is
        # gone, because the refusal "Zero missing-code treatment and selected
        # source disagree" is gone (test_the_industry_zero_case_is_accepted).
        p = with_flags(routes_proposal())
        p['preserve_and_compare']['preserved_names'][0]['name'] = 'q1'
        cases['alias'] = (p, {}, 'Provided source alias collides with output or input: q1',
                          ('/preserve_and_compare/preserved_names/0/name',))
        return cases

    def test_each_error_names_the_item_and_its_exact_location(self):
        for label, (p, options, message, locations) in self.faults().items():
            with self.subTest(case=label):
                with self.assertRaises(catalog.ProposalReferenceError) as caught:
                    catalog.validate_proposal(p, **options)
                self.assertEqual(message, str(caught.exception))
                self.assertEqual(locations, caught.exception.locations)
                self.assertNotIn('98765', str(caught.exception))
                for location in locations:
                    resolve(p, location)

    def test_the_industry_zero_case_is_accepted(self):
        # Added (2026-10-27, check audit): the zero agreement refusal is
        # gone. The checker counts a lost zero instead.
        result = catalog.validate_proposal(industry_original(zero='documented_missing_code'))
        self.assertTrue(result['references_valid'])

    def test_the_correct_forms_still_validate(self):
        p = with_flags(routes_proposal())
        for correct, options in ((lstatus_routing(), {}), (age_exact(), {}),
                                 (age_bands(), {}), (wage_brackets(), {}),
                                 (classification(), {}), (industry_original(), {}),
                                 (p, {})):
            with self.subTest(variable=correct['variable']):
                catalog.validate_proposal(correct, **options)


if __name__ == '__main__':
    unittest.main()
