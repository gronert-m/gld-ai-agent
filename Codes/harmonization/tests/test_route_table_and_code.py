"""Tests of card 3 (2026-09-29): the route label, the route table, the
readable Stata form, the colors under [c] and the unmapped stored codes.

The owner asked, "I want to see that route result and people table in the
powershell console, along with the exact do file code that you had there".
The rows are invented synthetic values.
"""
from __future__ import annotations

import copy
import dataclasses
import io
import json
import os
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

from jsonschema import ValidationError

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
# Added (2026-10-05, option B): section_session needs the readiness folder.
if str(HERE.parents[1] / "readiness") not in sys.path:
    sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport as transport  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_session  # noqa: E402
import template_adapter as adapter  # noqa: E402
import test_proposal_review as review_tests  # noqa: E402
from test_data_logic import checked, eq, routes_proposal  # noqa: E402
from test_schema_catalog import lstatus_routing, source  # noqa: E402
from test_skip_aware_routes import run_stata  # noqa: E402
from test_template_adapter import render, todays_form  # noqa: E402

TYPES = {'q1': 'numeric', 'q2': 'numeric'}
PROMPTS = HERE.parent / 'prompts'


def construction(block):
    """The lines between the tags, without the indent."""
    return [line.strip() for line in block.splitlines()
            if line.strip() and not line.startswith(('*<_', '*</_'))]


def flat(block):
    """The block as one text, with each /// continuation joined."""
    return ' '.join(block.split()).replace('/// ', '')


class CardFixture:
    """The attempt folder and the screens of test_proposal_review."""
    setUp = review_tests.ProposalReviewTests.setUp
    tearDown = review_tests.ProposalReviewTests.tearDown
    checked = review_tests.ProposalReviewTests.checked
    screen = staticmethod(review_tests.ProposalReviewTests.screen)

    def rewrite(self):
        review_tests.write_json(self.root / 'proposal.json', self.proposal)
        acceptance = json.loads((self.root / 'acceptance.json').read_text())
        acceptance['proposal'] = review_tests.pointer(self.root / 'proposal.json')
        review_tests.write_json(self.root / 'acceptance.json', acceptance)


class RouteLabelTests(unittest.TestCase):
    """C1: the optional route label."""

    def test_a_route_label_is_optional_short_and_on_one_line(self):
        catalog.validate_proposal(routes_proposal())
        for label in ('unemployed, searched', 'x' * 40):
            with self.subTest(label=label):
                p = routes_proposal()
                p['construction']['routes'][0]['label'] = label
                catalog.validate_proposal(p)
        for label in ('x' * 41, '', 'a\nb', 'abc\n', 'abc\r', 7):
            with self.subTest(label=label):
                p = routes_proposal()
                p['construction']['routes'][0]['label'] = label
                with self.assertRaises(ValidationError):
                    catalog.validate_proposal(p)

    def test_only_the_lstatus_route_has_a_label(self):
        route = transport.load_output_schema('lstatus')['$defs']['route']
        self.assertIn('label', route['properties'])
        self.assertNotIn('label', route['required'])
        # CHANGED (2026-10-04, routes for every category variable): this
        # test asserted that the route of school has no label. school is a
        # category variable now, so its route has the optional label of
        # lstatus. Owner, 2026-10-04: "ok so that should be possible with
        # any GLD variable.., to build with several questions", then "yes do
        # that". The old assertion now holds for wage_no_compen, which is not
        # a category variable.
        school = transport.load_output_schema('school')['$defs']['route']
        self.assertIn('label', school['properties'])
        self.assertNotIn('label', school['required'])
        # CHANGED (2026-10-05, the number routes): the last assertion reads
        # ed_mod_age. It read wage_no_compen, whose route has the label now
        # (NUMBER_ROUTE_VARIABLES). Owner, 2026-10-05: "we should dadd that
        # fo rall variables taht allow multi_question_construction", and the
        # choice "Two steps".
        wage = transport.load_output_schema('wage_no_compen')['$defs']['route']
        self.assertIn('label', wage['properties'])
        other = transport.load_output_schema('ed_mod_age')['$defs']['route']
        self.assertNotIn('label', other['properties'])

    def test_the_prompt_asks_for_the_route_label(self):
        # CHANGED (2026-10-05, option B): lstatus-specialist.md is gone with
        # the lstatus session. lstatus is in the LS fill, and the LS passage
        # of the fill prompt asks for the label. The text was the lstatus
        # specialist prompt. The fill of another section does not get the
        # 40-character rule. The owner asked to "move lstatus onto the normal
        # LS fill with the coming routes".
        fill = (PROMPTS / 'section-fill.md').read_text(encoding='utf-8')
        text = ' '.join(section_session.prompt_for_section(fill, 'LS').split())
        self.assertIn('Give each route a short `label`', text)
        self.assertIn('at most 40 characters on one line', text)
        geo = ' '.join(section_session.prompt_for_section(fill, 'GEO').split())
        self.assertNotIn('40 characters', geo)
        other = ' '.join((PROMPTS / 'variable-specialist.md').read_text(encoding='utf-8').split())
        self.assertNotIn('`label`', other)
        self.assertNotIn('40 characters', other)


class RouteTableTests(CardFixture, unittest.TestCase):
    """C2: the route table in NUMBERS."""

    def display(self, **extra):
        return {'route_counts': [{'index': 1, 'assigned_value': 1, 'count': 2},
                                 {'index': 2, 'assigned_value': 2, 'count': 1}],
                'out_of_scope_rows': 3, 'unresolved_route_rows': 1,
                'no_true_route_rows': 0, **extra}

    @staticmethod
    def table(lines):
        """The header and the rows of the route table on the card."""
        pad = ' ' * review.CARD_LABEL
        start = next(index for index, line in enumerate(lines)
                     if line.startswith(pad + 'route  result'))
        rows = [lines[start]]
        for line in lines[start + 1:]:
            if not (line.startswith(pad)
                    and line[len(pad):len(pad) + 1] in tuple('0123456789-')):
                break
            rows.append(line)
        return rows

    def test_numbers_show_the_route_table(self):
        self.proposal['scope']['applies_if'] = {
            'input': {'source_id': 'q1'}, 'operator': 'ge', 'value': 15}
        self.proposal['construction']['routes'][0]['label'] = 'worked on the farm'
        self.rewrite()
        review.persist_checked_attempt(self.root, self.checked(),
                                       execution_display=self.display())
        screen, lines = self.screen()
        review.render_review(screen, self.root)
        pad = ' ' * review.CARD_LABEL
        # CHANGED (2026-10-08, the GLD column of the route table): each row
        # has the GLD cell between the result and the count, in a column of
        # 12 and a gap of 2: the code and the contract label of the route,
        # or ". missing". The rows were 'route  result' + ' ' * 35 +
        # 'people' and so on. The words and the counts did not change.
        # Owner, 2026-10-08: "tehre is the route in numbers, but we need to
        # also show how this maps to the GLD variable", and "Yes".
        self.assertEqual([pad + row for row in (
            'route  result' + ' ' * 35 + 'GLD lstatus   people',
            '1      worked on the farm' + ' ' * 23 + '1 Employed' + ' ' * 9 + '2',
            '2      unemployed' + ' ' * 31 + '2 Unemployed' + ' ' * 7 + '1',
            '-      outside the universe (q1 < 15 or blank)  . missing' + ' ' * 10 + '3',
            '-      no route fits' + ' ' * 28 + '. missing' + ' ' * 10 + '0',
            '-      could not be decided' + ' ' * 21 + '. missing' + ' ' * 10 + '1')],
            self.table(lines))
        text = '\n'.join(lines)
        self.assertNotIn('route rows', text)
        self.assertNotIn('outside the labor universe', text)
        self.assertNotIn('got no labor status', text)
        self.assertTrue(all(len(line) + 2 <= 88 for line in self.table(lines)))

    def test_an_undecided_row_shows_only_above_zero(self):
        review.persist_checked_attempt(
            self.root, self.checked(),
            execution_display=self.display(unresolved_route_rows=0))
        screen, lines = self.screen()
        review.render_review(screen, self.root)
        self.assertNotIn('could not be decided', '\n'.join(lines))
        self.assertIn('no route fits', '\n'.join(lines))

    def test_a_long_label_and_long_universe_words_wrap(self):
        # The label is longer than the schema allows. The card reads the
        # saved proposal and must still keep its width.
        # CHANGED (2026-10-08, the GLD column of the route table): the label
        # and the universe words wrap at words inside the result column. They
        # were cut with "...". The test asserted the cut; it now asserts that
        # the whole text comes back across the lines of the row, with no
        # "...", inside the same width, and the count on the first line of the
        # row. Owner, 2026-10-08: "we don't like trunctation.... dont put ...".
        # The table rows of self.table end at the first continuation line, so
        # this test reads the lines itself.
        self.proposal['construction']['routes'][0]['label'] = 'x' * 60
        self.proposal['scope']['applies_if'] = {
            'input': {'source_id': 'q1'}, 'operator': 'in', 'value': list(range(1, 40))}
        self.rewrite()
        review.persist_checked_attempt(
            self.root, self.checked(),
            execution_display=self.display(out_of_scope_rows=123_456_789))
        screen, lines = self.screen()
        review.render_review(screen, self.root)
        pad = ' ' * review.CARD_LABEL
        start = next(index for index, line in enumerate(lines)
                     if line.startswith(pad + 'route  result'))
        rows = []
        for line in lines[start:]:
            text = line[len(pad):] if line.startswith(pad) else ''
            if not text.strip() or not (text[0] in '0123456789-r'
                                        or text.startswith(' ' * 7)):
                break
            rows.append(line)
        self.assertFalse(any('...' in row for row in rows), rows)
        cell_at = rows[0].index('GLD lstatus')
        whole = {}
        for row in rows[1:]:
            if row[len(pad)] != ' ':
                key = row[len(pad):len(pad) + 7].strip() + str(len(whole))
                whole[key] = []
                # The count stays on the first line of each row.
                self.assertRegex(row, r'\S {2,}[\d,]+$')
            whole[key].append(row[len(pad) + 7:cell_at].strip())
        texts = [' '.join(parts) for parts in whole.values()]
        self.assertIn('x' * 60, [text.replace(' ', '') for text in texts])
        universe = next(text for text in texts if 'outside the universe' in text)
        self.assertEqual('outside the universe ('
                         + ' & '.join(f'q1 != {code}' for code in range(1, 40)) + ')',
                         universe)
        universe_row = next(row for row in rows if 'outside the universe' in row)
        self.assertTrue(universe_row.endswith('123,456,789'))
        for row in rows:
            self.assertLessEqual(len(row) + 2, 88, row)


class ReadableFormTests(unittest.TestCase):
    """C3: the readable Stata form."""

    def test_a_decidable_proposal_gets_the_readable_form(self):
        p = lstatus_routing()
        p['construction']['routes'][0]['label'] = 'worked on the farm'
        block = render(p, column_types=TYPES)
        # CHANGED (2026-10-27, the card agent marks): the limitation of the
        # fixture is a do-file note now, before the code of the block
        # (template_adapter._note_lines). The list started with the universe
        # line. Owner, 2026-10-26: "A departure from a GLD rule is a flag on
        # the card plus a note in the do-file."
        # CHANGED (2026-10-28, readable export): the line "* Universe: all
        # rows" is gone, because each replace line holds the universe test,
        # and the route label starts with a capital letter. The list held
        # '* Universe: all rows' and '* Route 1: worked on the farm'. Owner,
        # 2026-10-28: "Avoid ai sounding comments or prose."
        self.assertEqual([
            '* Note: Other employment and unemployment paths omitted from this example.',
            'confirm new variable lstatus',
            'gen byte lstatus = .', '* Route 1: Worked on the farm',
            'replace lstatus = 1 if lstatus == . & q1 == 1 & q2 == 1',
            'replace lstatus = . if age < minlaborage',
            'label var lstatus "Labor status"',
            'la de lbllstatus 1 "Employed" 2 "Unemployed" 3 "Non-LF"',
            'label values lstatus lbllstatus'], construction(block))
        self.assertNotIn('tempvar', block)

    def test_an_undecidable_proposal_keeps_the_form_of_today(self):
        block = render(todays_form(lstatus_routing()), column_types=TYPES)
        self.assertIn('tempvar gld_route3', block)
        self.assertNotIn('gen byte lstatus', block)
        unbound = lstatus_routing()
        unbound['bindings'][1].update(status='missing', source_ids=[], code_map=[])
        block = render(unbound, column_types=TYPES)
        self.assertIn('tempvar gld_route', block)
        self.assertNotIn('gen byte lstatus', block)
        self.assertNotIn('* Route 1:', block)

    def test_ranges_blank_tests_and_missing_codes(self):
        p = routes_proposal()
        p['sources'] += [{'id': 'age_years', 'kind': 'raw_answer', 'missing_codes': [99]},
                         source('status_text')]
        p['scope']['applies_if'] = {
            'input': {'source_id': 'age_years'}, 'operator': 'ge', 'value': 15}
        p['construction']['routes'][0]['when'] = {'all': [
            eq('Q1', 1),
            {'not': {'input': {'source_id': 'age_years'}, 'operator': 'lt', 'value': 20}}]}
        p['construction']['routes'][1]['when'] = {
            'input': {'source_id': 'status_text'}, 'operator': 'in', 'value': ['A', None]}
        block = flat(render(p, column_types={**TYPES, 'age_years': 'numeric',
                                             'status_text': 'string'}))
        # CHANGED (2026-10-28, readable export): the block has no line "*
        # Universe: ...", so the test reads the universe test in the replace
        # lines. It read the same test in the line "* Universe: ...".
        self.assertNotIn('* Universe', block)
        self.assertIn('if lstatus == . & !missing(age_years) & age_years != 99 '
                      '& age_years >= 15', block)
        self.assertIn('(missing(age_years) | age_years == 99 | age_years >= 20)', block)
        self.assertIn('(status_text == "A" | missing(status_text))', block)
        self.assertNotIn('status_text == .', block)
        # Without the guard, Stata reads a missing age as larger than 15.
        self.assertNotIn('if lstatus == . & age_years >= 15', block)

    def test_long_lists_split_within_the_stata_limits(self):
        p = routes_proposal()
        p['sources'] += [source('code'), source('text')]
        p['construction']['routes'][0]['when'] = {
            'input': {'source_id': 'code'}, 'operator': 'in', 'value': list(range(1, 231))}
        p['construction']['routes'][1]['when'] = {
            'input': {'source_id': 'text'}, 'operator': 'not_in',
            'value': [f'c{i}' for i in range(12)]}
        block = render(p, column_types={**TYPES, 'code': 'numeric', 'text': 'string'})
        joined = flat(block)
        self.assertEqual(2, joined.count('inlist(code, '))
        self.assertIn('inlist(code, 201, ', joined)
        self.assertIn('!inlist(text, "c0", "c1", "c2", "c3", "c4", "c5", "c6", "c7", "c8")'
                      ' & !inlist(text, "c9", "c10", "c11")', joined)
        for line in block.splitlines():
            self.assertLessEqual(len(line.expandtabs(8)), 88, line)
            self.assertFalse(line.rstrip().endswith(('& ///', '| ///')), line)

    def test_a_route_beyond_the_stata_limits_keeps_the_form_of_today(self):
        for count, readable in ((250, True), (251, False)):
            with self.subTest(count=count):
                p = routes_proposal()
                p['sources'].append(source('code'))
                p['construction']['routes'][0]['when'] = {
                    'input': {'source_id': 'code'}, 'operator': 'in',
                    'value': list(range(1000, 1000 + count))}
                block = render(p, column_types={**TYPES, 'code': 'numeric'})
                self.assertEqual(readable, 'gen byte lstatus = .' in block)

    def test_more_than_500_strings_keep_the_form_of_today(self):
        for count, readable in ((500, True), (501, False)):
            with self.subTest(count=count):
                p = routes_proposal()
                p['sources'].append(source('text'))
                p['construction']['routes'][0]['when'] = {
                    'input': {'source_id': 'text'}, 'operator': 'not_in',
                    'value': [f's{i}' for i in range(count)]}
                block = render(p, column_types={**TYPES, 'text': 'string'})
                self.assertEqual(readable, 'gen byte lstatus = .' in block)

    def test_the_route_comment_uses_a_safe_label_or_the_gld_words(self):
        # CHANGED (2026-10-28, readable export): the comment starts the label
        # with a capital letter. The test expected "unemployed, searched" and
        # "employed".
        for label, shown in (('unemployed, searched', 'Unemployed, searched'),
                             ('ends /* a comment', 'Employed'), (None, 'Employed')):
            with self.subTest(label=label):
                p = lstatus_routing()
                if label is not None:
                    p['construction']['routes'][0]['label'] = label
                block = render(p, column_types=TYPES)
                self.assertIn(f'* Route 1: {shown}\n', block)
                self.assertNotIn('/*', block.replace('*<_', '').replace('*</_', ''))

    def test_the_universe_comment_never_opens_a_stata_comment(self):
        p = routes_proposal()
        p['sources'].append(source('region'))
        p['scope']['applies_if'] = {
            'input': {'source_id': 'region'}, 'operator': 'ne', 'value': 'a/*b'}
        block = render(p, column_types={**TYPES, 'region': 'string'})
        # CHANGED (2026-10-28, readable export): the block has no universe
        # comment, so no comment can hold the test. The test asserted the line
        # "* Universe: the scope test in each route". No comment line holds
        # "/*", and the replace lines hold the test.
        self.assertNotIn('* Universe', block)
        self.assertFalse([line for line in block.splitlines()
                          if line.strip().startswith('*') and '/*' in line
                          and not line.strip().startswith(('*<_', '*</_'))])
        self.assertIn('region != "a/*b"', block)
        before = {'region': ['a/*b', 'x', '', 'x'], 'q1': [1, 1, 1, 2], 'q2': [2, 2, 2, 1]}
        run = executor.execute_lstatus(p, before)
        self.assertEqual([None, 1, 1, 2], run.result.after['lstatus'])
        if os.environ.get('GLD_STATA_EXE'):
            setup = ('input str5 region q1 q2\n"a/*b" 1 2\n"x" 1 2\n"" 1 2\n"x" 2 1\nend\n'
                     'generate age = 30\ngenerate minlaborage = 15\n')
            checks = ('assert missing(lstatus) in 1\nassert lstatus == 1 in 2\n'
                      'assert lstatus == 1 in 3\nassert lstatus == 2 in 4\n')
            run_stata(self, setup + block, checks)

    def test_a_long_universe_stays_whole_in_the_code(self):
        # CHANGED (2026-10-28, readable export): the block has no universe
        # comment, so no universe text is cut. The test was
        # test_a_long_universe_comment_is_cut, and it asserted the comment
        # "* Universe: inlist(code, 1, 2, 3, ..." of 80 columns that ended
        # with "...". Now each replace line holds the whole test, folded at
        # 80 columns, with no "...".
        p = routes_proposal()
        p['sources'].append(source('code'))
        p['scope']['applies_if'] = {
            'input': {'source_id': 'code'}, 'operator': 'in', 'value': list(range(1, 61))}
        block = render(p, column_types={**TYPES, 'code': 'numeric'})
        self.assertNotIn('* Universe', block)
        self.assertNotIn('...', block)
        self.assertIn('inlist(code, ' + ', '.join(str(n) for n in range(1, 61)) + ')',
                      flat(block))
        for line in block.splitlines():
            self.assertLessEqual(len(line.expandtabs(8)), 88, line)

    def test_an_existing_target_keeps_the_form_of_today(self):
        p = lstatus_routing()
        p['sources'].append(source('lstatus', 'provided_classification'))
        p['preserve_and_compare'].update(
            provided_source_ids=['lstatus'], comparison='requested',
            preserved_names=[{'source_id': 'lstatus', 'name': 'lstatus_src'}])
        block = render(p, column_types={**TYPES, 'lstatus': 'numeric'},
                       available_columns={'q1', 'q2', 'lstatus'})
        self.assertIn('rename `gld_result2', block)
        self.assertNotIn('gen byte lstatus', block)

    def test_a_long_skip_chain_keeps_the_form_of_today(self):
        # Each skip rule tests its parent for an answer and against an
        # answer, so the readable text doubles at each step.
        p = routes_proposal()
        template = p['questions'][0]
        names = [f'c{i}' for i in range(18)]
        p['sources'] = [source(name) for name in names]
        p['questions'], p['bindings'] = [], []
        for index, name in enumerate(names):
            question = copy.deepcopy(template)
            parent = f'Q{index - 1}'
            question.update(id=f'Q{index}', printed_id=f'Q{index}', applies_if=(
                {'always': True} if index == 0 else {'all': [
                    eq(parent, 1),
                    {'input': {'question_id': parent}, 'operator': 'ne', 'value': 2}]}))
            p['questions'].append(question)
            p['bindings'].append({
                'question_id': f'Q{index}', 'status': 'matched', 'source_ids': [name],
                'code_map': [{'question_code': code, 'source_id': name,
                              'stored_codes': [code]} for code in (1, 2)],
                'explanation': 'Synthetic direct response binding.'})
        last = {'input': {'question_id': 'Q17'}, 'operator': 'ne', 'value': 1}
        p['construction']['routes'] = [
            {**p['construction']['routes'][0], 'when': last, 'questionnaire_when': last},
            p['construction']['routes'][2]]
        longest = [0]
        original = adapter._join

        def join(parts, op):
            result = original(parts, op)
            longest[0] = max(longest[0], len(result[0]))
            return result

        with mock.patch.object(adapter, '_join', join):
            block = render(p, column_types={name: 'numeric' for name in names})
        self.assertNotIn('gen byte lstatus', block)
        self.assertIn('tempvar gld_route', block)
        self.assertLessEqual(longest[0], adapter._TEXT_LIMIT)

    @unittest.skipUnless(os.environ.get('GLD_STATA_EXE'), 'GLD_STATA_EXE is not configured')
    def test_the_readable_block_gives_the_executor_result_in_stata(self):
        p = routes_proposal()
        p['sources'] += [{'id': 'age_years', 'kind': 'raw_answer', 'missing_codes': [99]},
                         {'id': 'text', 'kind': 'raw_answer', 'missing_codes': ['NA']},
                         source('code')]
        p['bindings'][0]['code_map'][0]['stored_codes'] = [1, 11]
        p['scope']['applies_if'] = {
            'input': {'source_id': 'age_years'}, 'operator': 'ge', 'value': 15}
        routes = p['construction']['routes']
        routes[0] = {**routes[0], 'when': {'all': [
            eq('Q1', 1),
            {'input': {'source_id': 'code'}, 'operator': 'in', 'value': list(range(1, 231))}]}}
        routes[1] = {**routes[1], 'when': {
            'input': {'source_id': 'text'}, 'operator': 'not_in',
            'value': ['A'] + [f'c{i}' for i in range(11)]}}
        rows = [  # age_years, q1, q2, text, code
            (30, 1, 2, 'A', 5), (30, 11, 2, 'A', 229), (None, 1, 2, 'A', 5),
            (99, 1, 2, 'A', 5), (12, 1, 2, 'A', 5), (30, 7, 2, 'A', 5),
            (30, 1, 2, 'NA', 300), (30, 2, 2, '', 300), (30, 2, 2, 'c3', 300),
            (40, None, 2, 'B', None)]
        names = ('age_years', 'q1', 'q2', 'text', 'code')
        before = {name: [row[index] for row in rows] for index, name in enumerate(names)}
        run = executor.execute_lstatus(p, before)
        expected = run.result.after['lstatus']
        self.assertEqual([1, 1, None, None, None, 3, 2, 2, 3, 2], expected)
        block = render(p, column_types={**TYPES, 'age_years': 'numeric',
                                        'text': 'string', 'code': 'numeric'})
        self.assertIn('gen byte lstatus = .', block)
        lines = ['input age_years q1 q2 str3 text code']
        for index, row in enumerate(rows):
            # An extended missing value (.a) is missing too.
            blank = '.a' if index % 2 else '.'
            lines.append(' '.join(
                f'"{value}"' if name == 'text' else (blank if value is None else str(value))
                for name, value in zip(names, row)))
        setup = '\n'.join(lines) + '\nend\ngenerate age = 30\ngenerate minlaborage = 15\n'
        checks = '\n'.join((f'assert missing(lstatus) in {row}' if value is None
                            else f'assert lstatus == {value} in {row}')
                           for row, value in enumerate(expected, start=1)) + '\n'
        run_stata(self, setup + block, checks)

    @unittest.skipUnless(os.environ.get('GLD_STATA_EXE'), 'GLD_STATA_EXE is not configured')
    def test_blank_text_and_boolean_codes_follow_the_executor_in_stata(self):
        base = routes_proposal()
        base['sources'] += [{'id': 's1', 'kind': 'raw_answer', 'missing_codes': ['NA']},
                            source('qs')]
        question = copy.deepcopy(base['questions'][0])
        question.update(id='Q3', printed_id='Q3')
        base['questions'].append(question)
        base['bindings'].append({
            'question_id': 'Q3', 'status': 'matched', 'source_ids': ['qs'],
            'code_map': [{'question_code': 1, 'source_id': 'qs', 'stored_codes': ['', 'x']},
                         {'question_code': 2, 'source_id': 'qs', 'stored_codes': ['y']}],
            'explanation': 'Synthetic binding with a blank stored code.'})
        before = {'q1': [1, 2, None, 1, 2], 'q2': [1] * 5,
                  's1': ['', 'NA', 'A', 'B', ''], 'qs': ['', 'x', 'y', 'z', 'x']}

        def column(name, operator, value):
            return {'input': {'source_id': name}, 'operator': operator, 'value': value}

        def answer(qid, operator, value):
            return {'input': {'question_id': qid}, 'operator': operator, 'value': value}

        cases = [
            (column('s1', 'eq', ''), [1, 1, 3, 3, 1]),
            (column('s1', 'in', ['', 'A']), [1, 1, 1, 3, 1]),
            (column('s1', 'ne', ''), [3, 3, 1, 1, 3]),
            (column('s1', 'not_in', ['', 'B']), [3, 3, 1, 3, 3]),
            (answer('Q3', 'eq', 1), [3, 1, 3, 3, 1]),
            (answer('Q3', 'eq', None), [1, 3, 3, 1, 3]),
            (answer('Q1', 'eq', True), [3, 3, 3, 3, 3]),
            (answer('Q1', 'in', [True, 2]), [3, 1, 3, 3, 1]),
            # Q3 is asked only when Q1 is 1. A test on a skipped question is
            # neither true nor false, so route 1 needs the asked test.
            (answer('Q3', 'ne', 1), [1, 3, 3, 1, 3]),
        ]
        types = {**TYPES, 's1': 'string', 'qs': 'string'}
        text = ['input q1 q2 str2 s1 str2 qs', '1 1 "" ""', '2 1 "NA" "x"',
                '. 1 "A" "y"', '1 1 "B" "z"', '2 1 "" "x"', 'end',
                'generate age = 30', 'generate minlaborage = 15']
        for condition, expected in cases:
            with self.subTest(condition=condition):
                p = copy.deepcopy(base)
                if condition['operator'] == 'ne' and 'question_id' in condition['input']:
                    p['questions'][2]['applies_if'] = eq('Q1', 1)
                routes = p['construction']['routes']
                logic = condition if 'question_id' in condition['input'] else {'always': True}
                p['construction']['routes'] = [
                    {**routes[0], 'when': condition, 'questionnaire_when': logic},
                    routes[2]]
                run = executor.execute_lstatus(p, copy.deepcopy(before))
                self.assertEqual(expected, run.result.after['lstatus'])
                block = render(p, column_types=types)
                self.assertIn('gen byte lstatus = .', block)
                text.append(block)
                text += [f'assert lstatus == {value} in {row}'
                         for row, value in enumerate(expected, start=1)]
                text += ['drop lstatus', 'label drop lbllstatus']
        run_stata(self, '\n'.join(text) + '\n', '')


class CodeKeyTests(CardFixture, unittest.TestCase):
    """C4: the colors under [c], and the keys after the code."""

    BLOCK = ('*<_lstatus_>\n\t* Route 1: employed\n\tgen byte lstatus = .\n'
             '\treplace lstatus = 1 if lstatus == . & inlist(q1, 1, 2)\n*</_lstatus_>\n')

    def persist(self):
        result = self.checked()
        prepared = dataclasses.replace(result.prepared, rendered_block=self.BLOCK)
        review.persist_checked_attempt(self.root, dataclasses.replace(result, prepared=prepared))

    def test_the_code_is_colored_and_the_keys_ask_again(self):
        self.persist()
        screen, lines = self.screen('c', 'k')
        screen.styled = True
        decision = review.review_attempt(self.root, screen=screen)
        self.assertEqual('skip', decision.decision)
        text = '\n'.join(lines)
        self.assertIn('\x1b[2m * Route 1: employed\x1b[0m', text)
        self.assertIn('\x1b[36mreplace\x1b[0m', text)
        self.assertIn('\x1b[1minlist\x1b[0m(', text)
        self.assertIn('\x1b[32m2\x1b[0m)', text)
        # CHANGED (2026-10-26, set to missing): the row of five keys breaks
        # before [c], so the first line of a key row holds [k] and [m].
        keys = [index for index, line in enumerate(lines) if '[k]' in line and '[m]' in line]
        code = max(index for index, line in enumerate(lines) if 'inlist' in line)
        self.assertEqual(2, len(keys))
        self.assertLess(keys[0], code)
        self.assertLess(code, keys[1])
        self.assertIn('[a]', lines[keys[1]])
        self.assertEqual(2, sum('lstatus > ' in line for line in lines))

    def test_the_plain_screen_prints_no_color_codes(self):
        self.persist()
        screen, lines = self.screen('c', 'k')
        decision = review.review_attempt(self.root, screen=screen)
        self.assertEqual('skip', decision.decision)
        self.assertFalse(any('\x1b' in line for line in lines))
        # The screen shows a tab as one space, as before.
        self.assertIn(' gen byte lstatus = .', lines)
        self.assertIn(' replace lstatus = 1 if lstatus == . & inlist(q1, 1, 2)', lines)
        # CHANGED (2026-10-26, set to missing): the row of five keys breaks
        # before [c], so the first line of a key row holds [k] and [m].
        keys = [index for index, line in enumerate(lines) if '[k]' in line and '[m]' in line]
        self.assertEqual(2, len(keys))

    def test_gld_plain_and_no_vt_print_no_color_codes(self):
        self.persist()

        class Terminal(io.StringIO):
            def isatty(self):
                return True

        def shown(vt):
            stream = Terminal()
            with mock.patch.object(plan_page.theme, 'enable_vt', return_value=vt):
                screen = plan_page.Screen(stream=stream, ask=lambda prompt: None)
                review._show_code(screen, self.root)
            return screen.styled, stream.getvalue()

        with mock.patch.dict(os.environ):
            os.environ.pop('GLD_PLAIN', None)
            os.environ.pop('GLD_THEME', None)
            styled, text = shown(True)
            self.assertTrue(styled)
            self.assertIn('\x1b[36mreplace\x1b[0m', text)
            styled, text = shown(False)
            self.assertFalse(styled)
            self.assertNotIn('\x1b', text)
            os.environ['GLD_PLAIN'] = '1'
            styled, text = shown(True)
            self.assertFalse(styled)
            self.assertNotIn('\x1b', text)
            self.assertIn('replace lstatus = 1 if lstatus == . & inlist(q1, 1, 2)', text)


class UnmappedStoredCodeTests(unittest.TestCase):
    """C5: a stored code that the code map does not list."""

    before = {'q1': [1, 1, 2, None] * 5, 'q2': [2, 2, 2, 2] * 5}

    def lines(self, p, before=None):
        _run, report = checked(p, copy.deepcopy(before or self.before))
        return report, [item for item in report['findings']
                        if item['check'] == 'unmapped_stored_codes']

    def absent_code(self):
        p = routes_proposal()
        p['bindings'][0]['code_map'][0]['stored_codes'] = [999999]
        return p

    def test_a_printed_answer_pointed_at_an_absent_code_gives_one_review_line(self):
        report, found = self.lines(self.absent_code())
        self.assertEqual('review', report['status'])
        self.assertEqual([{
            'check': 'unmapped_stored_codes', 'status': 'review',
            'message': ('10 in-scope rows of q1 (Q1) hold a stored code that the '
                        'code map of Q1 does not list.'),
            'metrics': {'affected_rows': 10, 'question_id': 'Q1', 'source_id': 'q1'}}],
            found)
        self.assertNotIn('999999', json.dumps(found))

    def test_a_code_that_nobody_chose_or_a_declared_missing_code_gives_no_line(self):
        p = routes_proposal()
        p['bindings'][0]['code_map'][0]['stored_codes'] = [1, 999999]
        report, found = self.lines(p)
        self.assertEqual(('pass', []), (report['status'], found))
        p = routes_proposal()
        p['sources'][0]['missing_codes'] = [9]
        report, found = self.lines(p, {'q1': [1, 9, 2, None] * 5, 'q2': [2, 2, 2, 2] * 5})
        self.assertEqual(('pass', []), (report['status'], found))

    def test_a_question_that_no_route_uses_gives_no_line(self):
        p = self.absent_code()
        route = p['construction']['routes'][0]
        route['when'] = {'input': {'source_id': 'q2'}, 'operator': 'eq', 'value': 1}
        route['questionnaire_when'] = {'always': True}
        report, found = self.lines(p)
        self.assertEqual(('pass', []), (report['status'], found))

    def test_a_correct_multiple_choice_map_gives_no_line(self):
        p = routes_proposal()
        question = copy.deepcopy(p['questions'][0])
        question.update(id='Q3', printed_id='Q3', response_type='multiple_choice',
                        options=[{'code': 1, 'text_en': 'Farm'},
                                 {'code': 2, 'text_en': 'Shop'}])
        p['questions'].append(question)
        p['sources'] += [source('m1'), source('m2')]
        p['bindings'].append({
            'question_id': 'Q3', 'status': 'matched', 'source_ids': ['m1', 'm2'],
            'code_map': [{'question_code': 1, 'source_id': 'm1', 'stored_codes': [1]},
                         {'question_code': 2, 'source_id': 'm2', 'stored_codes': [1]}],
            'explanation': 'One 0/1 column for each option.'})
        chosen = {'input': {'question_id': 'Q3'}, 'operator': 'contains_any', 'value': [1]}
        p['construction']['routes'][0].update(when=chosen, questionnaire_when=chosen)
        before = {**self.before, 'm1': [1, 0, 0, 1] * 5, 'm2': [0, 1, 0, 0] * 5}
        run, report = checked(p, copy.deepcopy(before))
        self.assertEqual([1, 3, 3, 1] * 5, run.result.after['lstatus'])
        found = [item for item in report['findings']
                 if item['check'] == 'unmapped_stored_codes']
        self.assertEqual(('pass', []), (report['status'], found))
        # The single-choice fault of the first test still gives its line.
        _report, found = self.lines(self.absent_code())
        self.assertEqual([10], [item['metrics']['affected_rows'] for item in found])


if __name__ == '__main__':
    unittest.main()
