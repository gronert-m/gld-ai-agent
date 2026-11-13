"""The agent table of the run (build B1, R2). No model call and no survey file.

Added (2026-09-30, B1 run loop). The owner approved the table of SPEC R2 on
2026-09-30: "R1, R2, R3, R4, R6 and R7 "yes"".

CHANGED (2026-10-01, B2 new constructions): SUR holds the 8 variables that
code builds, the B2 waiting list is gone, and the check reads the marks
CODE_BUILT, CODE_DERIVED and AUTOMATIC_AFTER (B2 plan, R2 and decisions
B2-D20 and B2-D30). The owner approved the B2 spec on 2026-09-30: "Yes
approve". BUILD-PLAN.md section 3: "SUR | Code: harmonization, countrycode,
year, survname, vermast, veralt, hhid, pid. Model: wave, int_year, int_month,
weight, weight_q, survey".

CHANGED (2026-10-04, build D2a): hsize joins DEM and nlfreason,
potential_lf and underemployment join JOB, as in the table of BUILD-PLAN.md
section 3. The waiting list is empty. Owner, 2026-10-04: "1 2 6 7... I think
pretty much they are all important".
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import schema_catalog as catalog

# The table of SPEC R2, in run order and card order.
# CHANGED (2026-10-01, B2 new constructions): the SUR row holds the 8 code
# variables first (B2 plan, section 3.1). It was ('wave', 'int_year',
# 'int_month', 'weight', 'weight_q', 'survey').
# CHANGED (2026-10-01, B2 new constructions, stage 3): the IND and OCC rows put
# the version right after its partner, before the broad variable. Code sets
# the version from the approved detailed codes, and code derives the broad
# variable with that version. Owner, 2026-09-30: "yes! industrycag10 can be
# derived deterministically form _isic" and "Yes, a full match of the codes
# set isic_version" (B2 plan, section 4.4). The rows were ('industry_orig',
# 'industrycat_isic', 'industrycat10', 'isic_version') and ('occup_orig',
# 'occup_isco', 'occup', 'isco_version').
# CHANGED (2026-10-04, build D2a): the DEM row has hsize after age, and the JOB
# row ends with nlfreason, potential_lf and underemployment (BUILD-PLAN.md
# section 3). The rows were ('age', 'male', 'marital', 'relationcs',
# 'relationharm') and ('empstat', 'ocusec', 'contract', 'firmsize_l',
# 'firmsize_u', 'whours', 'unempldur_l', 'unempldur_u'). Owner, 2026-10-04: "1
# 2 6 7. Potential_lf shoud just be seeking but not available or those not
# seeking but available. Underemployment should basically be a question among
# the employed, who still want to work more work. Nlfreason i think we talked
# about that. I think pretty much they are all important".
SPEC_TABLE = (
    ('SUR', 'Survey', ('harmonization', 'countrycode', 'year', 'survname', 'vermast',
                       'veralt', 'hhid', 'pid', 'wave', 'int_year', 'int_month',
                       'weight', 'weight_q', 'survey')),
    ('DEM', 'Demography', ('age', 'hsize', 'male', 'marital', 'relationcs',
                           'relationharm')),
    ('GEO', 'Geography', ('subnatid1', 'urban')),
    ('EDU', 'Education', ('ed_mod_age', 'educat7', 'educat_orig', 'literacy', 'school')),
    ('LS', 'Labor status', ('minlaborage', 'lstatus', 'icls_v')),
    ('JOB', 'Main job', ('empstat', 'ocusec', 'contract', 'firmsize_l', 'firmsize_u',
                         'whours', 'unempldur_l', 'unempldur_u', 'nlfreason',
                         'potential_lf', 'underemployment')),
    ('IND', 'Industry', ('industry_orig', 'industrycat_isic', 'isic_version',
                         'industrycat10')),
    ('OCC', 'Occupation', ('occup_orig', 'occup_isco', 'isco_version', 'occup')),
    ('WAGE', 'Wage', ('wage_no_compen', 'unitwage')),
    # CHANGED (2026-11-12, section 10): the tenth row, after WAGE. Owner,
    # 2026-11-12: "I want another find and fill a section after wage for
    # secondary activity" and "Yes, the pairs are correct."
    ('SEC', 'Secondary activity', (
        'empstat_2', 'ocusec_2', 'whours_2', 'industry_orig_2',
        'industrycat_isic_2', 'industrycat10_2', 'occup_orig_2', 'occup_isco_2',
        'occup_2', 'wage_no_compen_2', 'unitwage_2')),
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
        # CHANGED (2026-11-12, section 10): the page name of the tenth agent.
        self.assertEqual(('SUR', 'DEM', 'GEO', 'EDU', 'labor status', 'main job',
                          'industry', 'occupation', 'wage', 'secondary activity'),
                         tuple(agent.page_name for agent in catalog.AGENTS))
        # CHANGED (2026-10-05, option B): the field route of an agent is
        # gone. LS has no route session now: its find comes from the
        # questionnaire extract (extract_find), and lstatus is in the normal
        # LS fill. The assertion was {'LS': 'lstatus'} on agent.route. The
        # owner asked to "move lstatus onto the normal LS fill with the
        # coming routes".
        self.assertEqual({'LS'}, {agent.code for agent in catalog.AGENTS
                                  if agent.extract_find})
        self.assertNotIn("route", catalog.Agent._fields)

    def test_the_check_passes_on_the_real_catalog(self):
        # CHANGED (2026-10-01, B2 new constructions): the dict was
        # {'agents': 39, 'waiting_B2': 8, 'automatic': 4, 'waiting_D': 4}.
        # The 8 code variables moved into SUR, and the B2 list is gone
        # (decision B2-D20).
        # CHANGED (2026-10-04, build D2a): the four D variables are in DEM and
        # JOB, so the agents hold 51 and nothing waits. The key waiting_D is
        # now waiting (every list), and code_counted counts hsize. The dict
        # was {'agents': 47, 'code_built': 8, 'automatic': 4, 'waiting_D': 4}.
        # Owner, 2026-10-04: "1 2 6 7. Potential_lf shoud just be seeking but
        # not available or those not seeking but available. Underemployment
        # should basically be a question among the employed, who still want to
        # work more work. Nlfreason i think we talked about that. I think
        # pretty much they are all important".
        # CHANGED (2026-11-12, section 10): 62 agent variables and 6 automatic
        # variables. It was 51 and 4. The owner added the agent Secondary
        # activity with 11 variables and 2 automatic variables.
        self.assertEqual({'agents': 62, 'code_built': 8, 'code_counted': 1,
                          'automatic': 6, 'waiting': 0},
                         catalog.check_agent_table())
        self.assertEqual({}, catalog.WAITING)
        self.assertFalse(hasattr(catalog, 'WAITING') and 'B2' in catalog.WAITING)

    def test_the_parts_give_the_73_variables_of_the_catalog(self):
        # CHANGED (2026-10-01, B2 new constructions): the automatic names come
        # from AUTOMATIC_AFTER and the waiting names from WAITING['D'] only.
        # The B1 counts were (39, 12, 4, 18).
        # CHANGED (2026-10-04, build D2a): the waiting names come from every
        # list of WAITING, which is empty. The counts were (47, 4, 4, 18).
        # Owner, 2026-10-04: "1 2 6 7".
        scopes = catalog.catalog_scopes()
        agents = [v for agent in catalog.AGENTS for v in agent.variables]
        automatic = [v for names in catalog.AUTOMATIC_AFTER.values() for v in names]
        waiting = [v for names in catalog.WAITING.values() for v in names]
        # CHANGED (2026-11-12, section 10): the counts were (51, 0, 4, 18) and
        # 73. The owner added section 10: 11 more agent variables, 2 more
        # automatic variables, 11 fewer deferred variables, and 2 new names
        # in the catalog (wage_no_compen_2 and unitwage_2).
        self.assertEqual((62, 0, 6, 7),
                         (len(agents), len(waiting), len(automatic), len(scopes['deferred'])))
        everything = agents + waiting + automatic + list(scopes['deferred'])
        self.assertEqual(75, len(everything))
        self.assertEqual(75, len(set(everything)))
        self.assertEqual(set(everything),
                         set().union(*(set(values) for values in scopes.values())))
        self.assertEqual(tuple(scopes['automatic']), tuple(sorted(automatic)))

    def test_the_marks(self):
        # Added (2026-10-01, B2 new constructions): the marks of the agent
        # table (decision B2-D30). The code variables are in SUR, the derived
        # versions are the partners of the detailed codes, and each automatic
        # variable follows its parent in template order (decision B2-D23).
        self.assertEqual(('harmonization', 'countrycode', 'year', 'survname',
                          'vermast', 'veralt', 'hhid', 'pid'), catalog.CODE_BUILT)
        self.assertEqual(catalog.CODE_BUILT, catalog.agent_variables('SUR')[:8])
        self.assertEqual(('isic_version', 'isco_version'), catalog.CODE_DERIVED)
        # CHANGED (2026-11-12, section 10): the two automatic variables of the
        # second job follow their parents.
        self.assertEqual({'educat7': ('educat5', 'educat4'),
                          'industrycat10': ('industrycat4',),
                          'occup': ('occup_skill',),
                          'industrycat10_2': ('industrycat4_2',),
                          'occup_2': ('occup_skill_2',)}, catalog.AUTOMATIC_AFTER)
        import constructions  # noqa: PLC0415
        self.assertEqual(constructions.AUTOMATIC_PARENT,
                         {child: parent for parent, children in catalog.AUTOMATIC_AFTER.items()
                          for child in children})
        # Added (2026-10-04, build D2a): code counts hsize from the approved
        # hhid, a parent that comes earlier in run order.
        self.assertEqual({'hsize': 'hhid'}, catalog.CODE_COUNTED)
        self.assertEqual('DEM', catalog.agent_of('hsize'))
        self.assertIn('hhid', catalog.NEEDS['hsize'])

    def test_the_lookups(self):
        self.assertEqual(catalog.section_variables('GEO'), catalog.agent_variables('GEO'))
        self.assertEqual('LS', catalog.agent_of('icls_v'))
        self.assertEqual('IND', catalog.agent_of('isic_version'))
        # CHANGED (2026-10-04, build D2a): hsize is in DEM, and nlfreason is
        # in JOB. The assertion was assertIsNone(agent_of('hsize')). Owner,
        # 2026-10-04: "1 2 6 7".
        self.assertEqual('DEM', catalog.agent_of('hsize'))
        self.assertEqual('JOB', catalog.agent_of('nlfreason'))
        self.assertIsNone(catalog.agent_of('panel'))
        with self.assertRaisesRegex(ValueError, 'Unknown agent: LAB'):
            catalog.agent_variables('LAB')
        # CHANGED (2026-10-01, B2 new constructions): B2 runs the closed
        # operations, so a calculation with an expression and no operation
        # now waits for build D. Spec decision E1: "The new constructions
        # are a closed set of operations that code runs" (B2 plan, R3 and
        # B2-D31). The pair was ('a calculation', 'build B2').
        # CHANGED (2026-10-15, no plan labels): the second part names no build
        # of the plan. It was 'build D'. Owner, 2026-10-15: "Please make sure
        # that nothing says (build D) or somethign int he runs".
        self.assertEqual(('a calculation outside the closed operations',
                          'a later version of the app'),
                         catalog.STRATEGY_BUILDS['calculation_or_derivation'])

    def test_the_check_refuses_an_overlap(self):
        agents = replaced('GEO', ('subnatid1', 'urban', 'age'))
        with mock.patch.object(catalog, 'AGENTS', agents):
            with self.assertRaisesRegex(ValueError, 'two places.*age'):
                catalog.check_agent_table()
        # CHANGED (2026-10-04, build D2a): the D list is gone, so the test
        # makes one with urban. It was catalog.WAITING['D'] + ('urban',).
        waiting = {'D': ('urban',)}
        with mock.patch.object(catalog, 'WAITING', waiting):
            with self.assertRaisesRegex(ValueError, 'two places.*urban'):
                catalog.check_agent_table()

    def test_the_check_refuses_a_missing_variable(self):
        agents = replaced('WAGE', ('wage_no_compen',))
        with mock.patch.object(catalog, 'AGENTS', agents):
            with self.assertRaisesRegex(ValueError, r"missing=\['unitwage'\]"):
                catalog.check_agent_table()
        # CHANGED (2026-10-01, B2 new constructions): an automatic variable
        # that leaves AUTOMATIC_AFTER is refused. The B1 test removed it from
        # the B2 waiting list, which is gone (decision B2-D20).
        # CHANGED (2026-11-12, section 10): the table of the test keeps the
        # two automatic variables of the second job, so that occup_skill is
        # still the one missing name.
        after = {'educat7': ('educat5', 'educat4'), 'industrycat10': ('industrycat4',),
                 'industrycat10_2': ('industrycat4_2',), 'occup_2': ('occup_skill_2',)}
        with mock.patch.object(catalog, 'AUTOMATIC_AFTER', after):
            with self.assertRaisesRegex(ValueError, r"automatic scope: missing=\['occup_skill'\]"):
                catalog.check_agent_table()

    def test_the_check_refuses_an_extra_variable(self):
        # A deferred variable in an agent is an extra variable.
        # CHANGED (2026-11-12, section 10): the deferred variable of the test
        # is njobs. It was empstat_2, which is an agent variable now.
        agents = replaced('JOB', catalog.agent_variables('JOB') + ('njobs',))
        with mock.patch.object(catalog, 'AGENTS', agents):
            with self.assertRaisesRegex(ValueError, r"extra=\['njobs'\]"):
                catalog.check_agent_table()
        # An automatic variable in an agent is refused too.
        agents = replaced('EDU', catalog.agent_variables('EDU') + ('educat4',))
        with mock.patch.object(catalog, 'AGENTS', agents):
            with self.assertRaisesRegex(ValueError, 'two places.*educat4'):
                catalog.check_agent_table()

    def test_the_check_refuses_a_wrong_mark(self):
        # Added (2026-10-01, B2 new constructions): each mark in both
        # directions. The real marks pass (test_the_check_passes_on_the_real_catalog).
        with mock.patch.object(catalog, 'CODE_BUILT', catalog.CODE_BUILT + ('age',)):
            with self.assertRaisesRegex(ValueError, 'not in SUR: age'):
                catalog.check_agent_table()
        with mock.patch.object(catalog, 'CODE_DERIVED', ('isic_version', 'icls_v')):
            with self.assertRaisesRegex(ValueError, 'code-derived versions'):
                catalog.check_agent_table()
        # CHANGED (2026-10-04, build D2a): the parent outside every agent is
        # panel (deferred), because hsize is in DEM now. It was hsize. Owner,
        # 2026-10-04: "1 2 6 7".
        after = {**catalog.AUTOMATIC_AFTER, 'educat7': ('educat5',),
                 'panel': ('educat4',)}
        with mock.patch.object(catalog, 'AUTOMATIC_AFTER', after):
            with self.assertRaisesRegex(ValueError, 'parent panel'):
                catalog.check_agent_table()
        # Added (2026-10-04, build D2a): CODE_COUNTED in both directions. A
        # counted variable outside every agent, and a key that is not a
        # parent, are refused.
        with mock.patch.object(catalog, 'CODE_COUNTED', {'panel': 'hhid'}):
            with self.assertRaisesRegex(ValueError, 'counted variable panel'):
                catalog.check_agent_table()
        with mock.patch.object(catalog, 'CODE_COUNTED', {'hsize': 'pid'}):
            with self.assertRaisesRegex(ValueError, 'pid is not one of its parents'):
                catalog.check_agent_table()

    def test_the_check_refuses_a_version_before_its_partner(self):
        agents = replaced('IND', ('isic_version', 'industry_orig', 'industrycat_isic',
                                  'industrycat10'))
        with mock.patch.object(catalog, 'AGENTS', agents):
            with self.assertRaisesRegex(ValueError, 'isic_version comes before'):
                catalog.check_agent_table()
        # The same version after its partner passes.
        # CHANGED (2026-10-01, B2 new constructions): 47 agent variables, as
        # SUR holds the 8 code variables (B2 plan, R2). It was 39.
        # CHANGED (2026-10-04, build D2a): 51, with hsize in DEM and the three
        # labor variables in JOB. It was 47. Owner, 2026-10-04: "1 2 6 7".
        agents = replaced('IND', ('industry_orig', 'industrycat_isic', 'isic_version',
                                  'industrycat10'))
        # CHANGED (2026-11-12, section 10): 62. It was 51.
        with mock.patch.object(catalog, 'AGENTS', agents):
            self.assertEqual(62, catalog.check_agent_table()['agents'])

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
