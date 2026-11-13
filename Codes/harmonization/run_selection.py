"""Choose run groups and missing prerequisites without opening a survey."""
from dataclasses import dataclass
from typing import Iterable

import schema_catalog as catalog


@dataclass(frozen=True)
class Group:
    section: str
    variables: tuple[str, ...]
    prerequisite: bool = False


@dataclass(frozen=True)
class Plan:
    requested: tuple[str, ...]
    groups: tuple[Group, ...]

    @property
    def variables(self) -> tuple[str, ...]:
        return tuple(variable for group in self.groups for variable in group.variables)


def agent_for(code: str) -> catalog.Agent:
    return catalog.agent_for(code)


def _missing_inputs(requested: tuple[str, ...], approved: set[str],
                    *, education: bool) -> set[str]:
    """Find inputs to unfinished work; an approval ends that dependency path."""
    owners = {variable: agent.code for agent in catalog.AGENTS
              for variable in agent.variables}
    required: set[str] = set()
    complete: set[str] = set()
    visiting: list[str] = []

    def visit(variable: str) -> None:
        if variable in approved or variable in complete:
            return
        if variable in visiting:
            cycle = visiting[visiting.index(variable):] + [variable]
            raise ValueError('Dependency cycle: ' + ' -> '.join(cycle))
        if variable not in owners:
            raise ValueError(f'Unknown prerequisite variable: {variable}')
        visiting.append(variable)
        parents = catalog.NEEDS.get(variable, ())
        detail = catalog.CODE_INPUTS.get(variable)
        if detail is not None:
            parents = (*parents, detail)
            # CHANGED (2026-11-12, section 10): the derivation of a second-job
            # variable reads the version of the primary job, which is in
            # another agent.
            version = catalog.version_variable(detail)
            if version is not None and catalog.VERSION_PARTNERS[version] != detail:
                parents = (*parents, version)
        for parent in parents:
            visit(parent)
        visiting.pop()
        complete.add(variable)
        required.add(variable)

    for variable in requested:
        visit(variable)
    if education and any(variable not in approved for variable in requested):
        for variable in catalog.EDUCATION_AGE_INPUTS:
            visit(variable)

    # A version follows its newly scheduled partner. These are companion
    # tasks, not dependency edges: each version itself depends on the partner.
    while True:
        companions = [version for version, partner in catalog.VERSION_PARTNERS.items()
                      if partner in required and version not in required
                      and version not in approved]
        if not companions:
            break
        for version in companions:
            visit(version)
    return required.difference(requested)


def plan(section: str | None = None, tier: int | str | None = None,
         approved: Iterable[str] = ()) -> Plan:
    """Keep requested groups stable and prepend their missing input groups.

    Regular sections retain their complete card lists for approval reuse and
    resume. Prerequisite groups contain only missing inputs. Tier 1 always
    uses one group of TIER1_VARIABLES (23 variables since 2026-10-21), and an
    unselected run keeps the full catalog.
    """
    if section is not None and tier is not None:
        raise ValueError('Choose either a section or a tier, not both')
    if tier is not None:
        if isinstance(tier, bool) or tier not in (1, '1', 'TIER1'):
            raise ValueError(f'Unknown tier: {tier}')
        agent = catalog.TIER1_AGENT
        return Plan(agent.variables, (Group(agent.code, agent.variables),))
    if section == catalog.TIER1_AGENT.code:
        return plan(tier=1, approved=approved)
    if section is None:
        groups = tuple(Group(agent.code, agent.variables) for agent in catalog.AGENTS)
        return Plan(tuple(variable for group in groups for variable in group.variables),
                    groups)

    requested = agent_for(section).variables
    prerequisites = _missing_inputs(requested, set(approved), education=section == 'EDU')
    groups = []
    for agent in catalog.AGENTS:
        if agent.code == section:
            groups.append(Group(section, requested))
        else:
            variables = tuple(variable for variable in agent.variables
                              if variable in prerequisites)
            if variables:
                groups.append(Group(agent.code, variables, prerequisite=True))
    return Plan(requested, tuple(groups))


def prerequisite_names(section: str) -> tuple[str, ...]:
    """Return every possible prerequisite name before scanning approvals."""
    return tuple(variable for group in plan(section=section).groups
                 if group.prerequisite for variable in group.variables)


def prerequisite_codes(section: str) -> tuple[str, ...]:
    """Return prerequisite owners in the regular run order."""
    return tuple(group.section for group in plan(section=section).groups
                 if group.prerequisite)
