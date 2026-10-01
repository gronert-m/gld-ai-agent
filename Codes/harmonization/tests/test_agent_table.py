"""The agent table of the run (build B1, R2). No model call and no survey file.

Added (2026-09-30, B1 run loop). The owner approved the table of SPEC R2 on
2026-09-30: "R1, R2, R3, R4, R6 and R7 "yes"".
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import schema_catalog as catalog

# The table of SPEC R2, in run order and card order.
SPEC_TABLE = (
    ('SUR', 'Survey', ('wave', 'int_year', 'int_month', 'weight', 'weight_q', 'survey')),
    ('DEM', 'Demography', ('age', 'male', 'marital', 'relationcs', 'relationharm')),
    ('GEO', 'Geography', ('subnatid1', 'urban')),
    ('EDU', 'Education', ('ed_mod_age', 'educat7', 'educat_orig', 'literacy', 'school')),
    ('LS', 'Labor status', ('minlaborage', 'lstatus', 'icls_v')),
    ('JOB', 'Main job', ('empstat', 'ocusec', 'contract', 'firmsize_l', 'firmsize_u',
                         'whours', 'unempldur_l', 'unempldur_u')),
    ('IND', 'Industry', ('industry_orig', 'industrycat_isic', 'industrycat10',
                         'isic_version')),
    ('OCC', 'Occupation', ('occup_orig', 'occup_isco', 'occup', 'isco_version')),
    ('WAGE', 'Wage', ('wage_no_compen', 'unitwage')),
)


def replaced(code, variables):
    """Return AGENTS with new variables for one agent."""
    return tuple(agent._replace(variables=tuple(variables)) if agent.code == code
                 else agent for agent in catalog.AGENTS)


class AgentTableTests(unittest.TestCase):
    def test_the_table_has_the_spec_order_and_card_order(self):
        self.assertEqual(SPEC_TABLE, tuple((agent.code, agent.name, agent.variables)
                                           for agent in catalog.AGENTS))
        self.assertEqual(tuple(code for code, _name, _variables in SPEC_TABLE),
                         catalog.AGENT_CODES)
        self.assertEqual(('SUR', 'DEM', 'GEO', 'EDU', 'labor status', 'main job',
                          'industry', 'occupation', 'wage'),
                         tuple(agent.page_name for agent in catalog.AGENTS))
        self.assertEqual({'LS': 'lstatus'},
                         {agent.code: agent.route for agent in catalog.AGENTS
                          if agent.route is not None})

    def test_the_check_passes_on_the_real_catalog(self):
        self.assertEqual({'agents': 39, 'waiting_B2': 8, 'automatic': 4, 'waiting_D': 4},
                         catalog.check_agent_table())

    def test_the_parts_give_the_73_variables_of_the_catalog(self):
        scopes = catalog.catalog_scopes()
        agents = [v for agent in catalog.AGENTS for v in agent.variables]
        automatic = [v for v in catalog.WAITING['B2'] if v in scopes['automatic']]
        waiting = [v for v in catalog.WAITING['B2'] if v not in scopes['automatic']]
        waiting += list(catalog.WAITING['D'])
        self.assertEqual((39, 12, 4, 18),
                         (len(agents), len(waiting), len(automatic), len(scopes['deferred'])))
        everything = agents + waiting + automatic + list(scopes['deferred'])
        self.assertEqual(73, len(everything))
        self.assertEqual(73, len(set(everything)))
        self.assertEqual(set(everything),
                         set().union(*(set(values) for values in scopes.values())))
        # The last four names of B2 are the automatic scope.
        self.assertEqual(tuple(scopes['automatic']), tuple(sorted(catalog.WAITING['B2'][-4:])))

    def test_the_lookups(self):
        self.assertEqual(catalog.section_variables('GEO'), catalog.agent_variables('GEO'))
        self.assertEqual('LS', catalog.agent_of('icls_v'))
        self.assertEqual('IND', catalog.agent_of('isic_version'))
        self.assertIsNone(catalog.agent_of('hsize'))
        self.assertIsNone(catalog.agent_of('panel'))
        with self.assertRaisesRegex(ValueError, 'Unknown agent: LAB'):
            catalog.agent_variables('LAB')
        self.assertEqual(('a calculation', 'build B2'),
                         catalog.STRATEGY_BUILDS['calculation_or_derivation'])

    def test_the_check_refuses_an_overlap(self):
        agents = replaced('GEO', ('subnatid1', 'urban', 'age'))
        with mock.patch.object(catalog, 'AGENTS', agents):
            with self.assertRaisesRegex(ValueError, 'two places.*age'):
                catalog.check_agent_table()
        waiting = {'B2': catalog.WAITING['B2'], 'D': catalog.WAITING['D'] + ('urban',)}
        with mock.patch.object(catalog, 'WAITING', waiting):
            with self.assertRaisesRegex(ValueError, 'two places.*urban'):
                catalog.check_agent_table()

    def test_the_check_refuses_a_missing_variable(self):
        agents = replaced('WAGE', ('wage_no_compen',))
        with mock.patch.object(catalog, 'AGENTS', agents):
            with self.assertRaisesRegex(ValueError, r"missing=\['unitwage'\]"):
                catalog.check_agent_table()
        waiting = {'B2': catalog.WAITING['B2'][:-1], 'D': catalog.WAITING['D']}
        with mock.patch.object(catalog, 'WAITING', waiting):
            with self.assertRaisesRegex(ValueError, 'automatic scope'):
                catalog.check_agent_table()

    def test_the_check_refuses_an_extra_variable(self):
        # A deferred variable in an agent is an extra variable.
        agents = replaced('JOB', catalog.agent_variables('JOB') + ('empstat_2',))
        with mock.patch.object(catalog, 'AGENTS', agents):
            with self.assertRaisesRegex(ValueError, r"extra=\['empstat_2'\]"):
                catalog.check_agent_table()
        # An automatic variable in an agent is refused too.
        waiting = {'B2': catalog.WAITING['B2'], 'D': catalog.WAITING['D']}
        agents = replaced('EDU', catalog.agent_variables('EDU') + ('educat4',))
        with mock.patch.object(catalog, 'AGENTS', agents), \
                mock.patch.object(catalog, 'WAITING', waiting):
            with self.assertRaisesRegex(ValueError, 'two places.*educat4'):
                catalog.check_agent_table()

    def test_the_check_refuses_a_version_before_its_partner(self):
        agents = replaced('IND', ('isic_version', 'industry_orig', 'industrycat_isic',
                                  'industrycat10'))
        with mock.patch.object(catalog, 'AGENTS', agents):
            with self.assertRaisesRegex(ValueError, 'isic_version comes before'):
                catalog.check_agent_table()
        # The same version after its partner passes.
        agents = replaced('IND', ('industry_orig', 'industrycat_isic', 'isic_version',
                                  'industrycat10'))
        with mock.patch.object(catalog, 'AGENTS', agents):
            self.assertEqual(39, catalog.check_agent_table()['agents'])

    def test_the_check_refuses_a_version_outside_the_agent_of_its_partner(self):
        agents = tuple(
            agent._replace(variables=tuple(v for v in agent.variables if v != 'icls_v'))
            if agent.code == 'LS' else
            agent._replace(variables=agent.variables + ('icls_v',))
            if agent.code == 'JOB' else agent
            for agent in catalog.AGENTS)
        with mock.patch.object(catalog, 'AGENTS', agents):
            with self.assertRaisesRegex(ValueError, 'icls_v is not in the agent'):
                catalog.check_agent_table()


if __name__ == '__main__':
    unittest.main()
