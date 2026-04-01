## Skills

If the standing context provides the general rules of GLD harmonization and the job context provides the survey-specific evidence, then **skills** are the operational routines through which harmonization is actually carried out. In the GLD setting, a skill is not a document, a repository of survey materials, or a one-off solution to a specific country case. It is a reusable procedure that captures how a harmonizer repeatedly performs a defined class of work within the GLD framework.

This distinction matters because much of GLD harmonization is built from recurring tasks. A harmonizer does not start from first principles each time. Rather, the work is carried out through a series of repeated operations: constructing and validating identifiers, diagnosing duplicate records, resolving household roster inconsistencies, interpreting module universes and skip patterns, reconstructing labor status consistent with the ILO's framework, identifying the classification systems used in the survey, harmonizing weights and demographic variables, and interpreting quality-check outputs. These are, in effect, the building blocks of the harmonizer’s work.

At present, however, these building blocks are often applied through individual experience rather than through explicitly codified routines. This creates several operational constraints. First, it absorbs time in each harmonization because the same class of problem must be reinterpreted repeatedly. Second, it can generate variation across consultants in how similar issues are approached, documented, and resolved. Third, it makes quality improvement less cumulative, since lessons from one survey are not always translated into reusable procedures for the next. In a database such as the GLD, where cross-country consistency and comparability over time are central objectives, this is not only a productivity issue. It is also a standardization issue.

Well-designed skills help address this constraint. They convert recurring harmonization tasks into reusable, inspectable, and improvable workflows. This reduces the amount of time spent re-solving familiar problems, narrows avoidable variation in approach across consultants, and makes prior learning easier to carry forward from one survey to the next. Put differently, skills help shift harmonization away from a model that depends heavily on tacit individual knowledge and toward one in which repeated classes of work are handled more systematically.

In practical terms, a skill should be understood as the codified equivalent of a harmonizer saying: *when this type of issue appears, here is the sequence of checks, rules, and decisions that should be applied before moving forward*. The value is not that judgment disappears. The value is that judgment is applied more consistently, with clearer structure, better documentation, and less duplication of effort.

### What a skill should contain

Each skill should define a specific class of harmonization work, explain when it applies, identify the conventional approaches in the GLD, and specify the sequence of steps the agent or harmonizer should follow. To remain useful over time, a skill should also identify the points at which judgment is still required and the conditions under which the issue should be escalated for human review.

A strong skill specification would typically include:

- the purpose of the skill;
- when the skill should be invoked;
- the inputs it requires;
- the GLD rules or standards that govern the task;
- the ordered workflow or decision logic;
- the expected outputs;
- common failure cases; and
- triggers for escalation of human action

This keeps the skill operational rather than descriptive. The goal is not to explain a topic in general terms, but to define how the work should be done.

### Relationship to the harmonizer’s work

In the GLD context, skills should be viewed as modular components of the harmonizer’s job. They do not replace the broader harmonization workflow. Rather, they make repeated parts of that workflow more reliable and easier to execute. The harmonizer, or the AI agent acting in support of the harmonizer, still needs the standing context to know the GLD standards and the job context to know the specific survey. Skills sit between the two. They are the procedures that translate standards and survey evidence into coding decisions, diagnostics, and documented outputs.

### Preferred structure for storing skills

For Codex, the preferred structure is to separate repository-level instructions from reusable task-specific workflows. The `AGENTS.md` file at the repository level should define the persistent operating rules for GLD work as a whole. Skills should then be stored separately under `.agents/skills/`, with one folder per skill and a `SKILL.md` file describing the workflow.

A preferred structure would look as follows:

```text
gld/
├── AGENTS.md
├── .agents/
│   └── skills/
│       ├── detect-duplicate-ids/
│       │   ├── SKILL.md
│       │   ├── examples/
│       │   └── resources/
│       ├── resolve-household-head-conflicts/
│       │   ├── SKILL.md
│       │   └── resources/
│       ├── classify-employment-status/
│       │   ├── SKILL.md
│       │   └── resources/
│       ├── identify-classification-frameworks/
│       │   ├── SKILL.md
│       │   └── resources/
│       ├── validate-merge-keys/
│       │   ├── SKILL.md
│       │   └── resources/
│       ├── interpret-qc-output/
│       │   ├── SKILL.md
│       │   └── resources/
│       └── compare-survey-years/
│           ├── SKILL.md
│           └── resources/
├── Support/
│   ├── A - Guides and Documentation/
│   ├── C - Templates/
│   └── D - Q Checks/
└── GLD/
    ├── Kenya/
    │   └── KCHS/
    ├── Uganda/
    │   └── UNHS/
    └── ...
