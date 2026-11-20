# GLD Agentic Operating Model

## 1. Purpose

The GLD workflow should not be organized around a single general-purpose agent. It should be organized around a small set of narrow functions, each with a clear mandate, a bounded output, and an explicit human decision point. The reason is practical. In this setting, agents can be useful, but they are not reliable enough to be trusted with broad interpretation, uncontrolled coding, or open-ended judgment. They need structure, constraints, and ability to work in sequence.

The purpose of this operating model is therefore to define the minimum set of system components required to run GLD harmonization through a controlled agentic process. It explains what each component is for, how it should function, what it should produce, and how it should interact with the others. It also clarifies where human action remains essential.

## 2. The Core Design Choice

The system should separate four different functions that are often collapsed into one:

1. determining whether the survey package is complete enough to work on;
2. classifying the cases applicable so each variable in the microdata can be mapped to the GLD variable;
3. implementing the harmonization logic for that case; and
4. enforcing the standing rules that govern what the harmonizer may and may not do.

These functions are related, but they are not the same. When they are mixed together, the workflow becomes difficult to control. Intake starts making judgment calls that belong to triage. Triage starts writing code. Harmonization starts inventing its own rules. Review becomes reactive rather than disciplined. For a system that relies on narrow agents, this is exactly what must be avoided.

The correct design is to define a small number of distinct artifacts, each with one job.

## 3. What the System Needs

The system needs five core artifacts.

### 3.1 Pipeline Specification

The pipeline specification defines the end-to-end operating sequence. It explains the stages of the workflow, the question each stage is meant to answer, the structured output that each stage must produce, and the point at which a human must review, intervene, or stop the process.

In the GLD setting, the pipeline should cover six stages:

1. intake of data and materials;
2. triage;
3. harmonization using skills;
4. inspection of checks;
5. updates; and
6. pull request into GitHub.

Without this pipeline specification, the other artifacts will exist in isolation. There will be no clear handoff between them.

### 3.2 Harmonizer Guide

The harmonizer guide is the standing rulebook for implementation. It states the universal rules that apply regardless of survey, variable, or case. This is where the system records the non-negotiable constraints that the harmonizer agent must obey.

For GLD, those rules include matters such as preserving the template, restricting code insertion to the allowed HTML-tag structure, keeping only non-missing variables at the end of the do-file, relying on the questionnaire as the north star for labor concepts, reusing prior harmonization when appropriate, and documenting disagreement rather than silently rewriting history.

Its role is not to tell the harmonizer how to code unemployment or wage in a specific case. Its role is to define the boundaries within which all coding must occur.

This distinction matters. A skill tells the harmonizer what to do in a particular case. The harmonizer guide tells the harmonizer what it is never allowed to do, no matter the case.

### 3.3 Triage System

The triage system is the classifier. It looks at the incoming survey package after intake has been completed and decides what kind of case the system is facing. It identifies the opening route for the survey and, where feasible, the likely case types that will matter later at the variable level.

Its role is routing. It does not implement the code. It does not decide the final mapping of a variable. It determines the path that implementation should follow.

A good triage system for GLD should answer questions such as the following:

- Is the package complete enough to proceed?
- Does the package have usable questionnaire and label support?
- Does prior-year harmonization exist, and if so, is it reusable, partially reusable, or usable only as reference?
- Is the raw data architecture a standalone file, a merge case, a selective-file case, or an append case?
- Which variable-level skills are likely to be needed once harmonization begins?

The output of triage should be structured. It should assign case IDs, route the survey to the right implementation path, and flag ambiguity or review needs early.

### 3.4 Case Library

The case library is the formal taxonomy of known cases. It is the dictionary that makes triage possible and implementation reusable.

Each case in the library should have, at minimum, a stable case ID, a short name, a trigger definition, an operational meaning, and a pointer to the relevant implementation skill or pattern. The case library should not be written as general prose. It should be written as a classification framework.

For example, the triage system may determine that a survey is a prior-year clone-and-update case, a merge case, or a weak-documentation case. At the variable level, it may later classify unemployment as a direct looking-and-available case, a search-method-derived case, or a derived-status case. None of those labels are useful unless they are anchored in a case library that defines exactly what they mean and what should happen next.

The case library therefore sits between triage and implementation. Triage uses it to assign the case. The harmonizer uses it to know which implementation pattern to call.

### 3.5 Skills

Skills are the execution modules. Each skill handles a narrow variable or module-level task. A skill should tell the harmonizer what evidence to inspect, how to distinguish among the cases relevant to that variable, what implementation pattern is most appropriate, what parts of the pattern may need adaptation, and what must be documented.

A skill should not be a general essay. It should be an implementation guide for one bounded problem.

For GLD, the first set of skills would likely correspond to high-judgment variables and modules, such as:

- employed;
- unemployed;
- not in the labor force;
- underemployment;
- potential labor force;
- `nlfreason`;
- industry;
- occupation;
- wage;
- hours worked; and
- `educat7`.

Simple variables may not need a fully separate skill at the outset. The rule should be practical: a separate skill is justified when the variable has multiple implementation cases, requires recurring judgment, or benefits materially from reusable prior patterns.

## 4. How These Artifacts Interact

These five artifacts should be understood as parts of one system, not as separate documents prepared in isolation.

The pipeline specification provides the sequence. It tells the system when intake ends and triage begins, when triage hands off to harmonization, and when human review must stop the process or return the case to an earlier stage.

The harmonizer guide provides the standing constraints. It applies across the whole implementation stage and should also inform the way skills are written. A skill may advise reusing prior-year logic, but the harmonizer guide establishes how that reuse must be handled and documented.

The triage system uses the case library to classify the survey package. It should not invent its own labels. It should only assign case IDs that already exist in the case library.

The harmonizer then receives those case IDs and uses the corresponding skills. The skill, in turn, should point the harmonizer toward a known implementation pattern, typically drawn from prior GLD work, and explain what must be checked before that pattern is reused.

In that sense, the interaction is sequential and disciplined:

- intake establishes what is available;
- triage determines what kind of case the survey is;
- the case library gives that classification a stable meaning;
- the skill translates that meaning into implementation steps; and
- the harmonizer guide ensures the implementation remains within GLD rules.

## 5. The Workflow in Practice

### 5.1 Intake of Data and Materials

The intake stage must start earlier than simple inventory. It should begin with acquisition. Someone or something has to obtain the survey package and place it in the working environment before the system can assess it.

In practical terms, intake should cover five actions.

First, it should download or otherwise acquire the source package, which includes the raw data files, the questionnaire, the codebook, and any supplementary materials available from the source website, country team, or repository. At the same time, with human support, it should classify the confidentiality of the data. 

Second, it should register the package. The system should record the survey identity, including country, year, survey name, and source, so that the case is anchored before any review begins. This will inform the folder names in the GLD.

Third, it should inventory the materials. The system should identify what files are present, what documentation is available, whether labels appear to exist, and whether prior-year GLD harmonization materials are accessible.

Fourth, it should summarize the architecture of what was downloaded. Even at this early stage, the system should record whether the package appears to contain one main person-level file, multiple files that may need merging, repeated period files that may need appending, or several files where only one appears central.

Fifth, it should determine whether the package can move forward. If the minimum materials are not present, intake should stop the workflow and issue a clear alert about what is missing. It should not force triage to operate on an incomplete or uncertain foundation.

The output of intake should therefore be a structured intake record. That record should not only say what is present and what is missing. It should also describe what was downloaded, where it came from, and what the initial architecture appears to be.

### 5.2 Triage

Triage begins once intake has established that the package is workable. Its purpose is to classify the survey into the right opening route.

The first decision in triage is whether the materials support a normal review path or whether the case is already constrained by missing labels, weak documentation, unclear source identity, or some other limitation inherited from intake.

The second decision is whether a prior-year harmonization exists and, if it does, how close the current survey is to it. Here the triage system should distinguish clearly among at least three situations: prior-year logic can be reused with limited changes; prior-year logic is only partially reusable and should be treated as a template; or no usable prior-year reference exists and the survey should be treated as a fresh case.

The third decision concerns the raw data architecture. The triage system should classify whether the package is a standalone-file case, a merge case, a selective-file case, or an append case. This decision matters because it determines the opening sequence for implementation.

The fourth decision is forward-looking. Triage should do three things: (1) identify the set of candidate raw variables that will be mapped to the GLD variables, (2) which skills are likely to be needed later; (3) identify relevant cases from the case harmonization library that can inform action consistent with prior decisions.

The output of triage should be a structured routing record. That record should determine the raw dataset necessary for GLD harmonization, assign case IDs, state the recommended opening approach, identify the skills likely to be needed, and flag any ambiguity that must be reviewed before implementation proceeds.

### 5.3 Harmonization Using Skills

Harmonization begins only after a clear triage route has been established. At this point the harmonizer agent should not try to rediscover the whole survey. Its job is narrower: it should implement bounded tasks using the relevant skill and within the limits defined by the harmonizer guide.

The basic unit of work at this stage is the variable or variable-family skill. If triage has already indicated that unemployment follows a search-method pattern, the harmonizer should call the unemployment skill and work within the cases defined there. If triage has identified a classification-heavy industry problem, the harmonizer should call the industry skill and apply the relevant normalization and classification route.

Each skill should point the harmonizer toward a known implementation pattern from prior GLD work. The harmonizer should then adapt that pattern only as needed for the current survey. The purpose is not to force identical code across all surveys. The purpose is to make reuse disciplined and explicit.

The output of harmonization should include the do-file changes, the skill and case IDs used, the specific points of adaptation, and any unresolved issues that still require review.

### 5.4 Inspecting the Checks

The checks stage exists because a case can appear well classified and still be implemented incorrectly. This stage should review the outputs produced by harmonization and determine whether they behave as expected.

The reviewing agent should not try to re-harmonize the survey. Its role is diagnostic. It should identify what checks failed, distinguish between material failure and expected survey-specific differences, suggest the likely cause of each failure, and recommend whether the case should proceed, return for revision, or be escalated.

This stage is where many hallucinations and overconfident coding decisions become visible. It is also where human judgment becomes critical when a failed check may reflect a genuine conceptual difference rather than a coding mistake.

### 5.5 Updates

The updates stage applies what was learned from the checks. Some updates will be survey-specific. Others will reveal a recurring issue in a skill, a gap in the case library, or a weakness in the workflow itself.

This stage should therefore do two things. It should revise the current implementation where needed, and it should record whether the issue should also change the standing system. That distinction matters. Not every survey-specific workaround should become a new case. Not every one-off data problem should alter the skill library.

### 5.6 Pull Request into GitHub

The final stage packages the work for repository review. By this point, the objective is not further technical discovery. The objective is traceability.

The pull request should explain what changed, what files were touched, what implementation choices were made, what prior patterns were reused, and what unresolved issues remain. It should make review easier rather than force the reviewer to reconstruct the whole history of the case.

## 6. What Should Be Built First

The system should not try to build everything at once.

The first artifact to stabilize is the pipeline specification, because it defines the sequence of work and the handoffs across stages. The second is the harmonizer guide, because it sets the universal implementation constraints that all later skills must obey. The third is the triage system together with the case library, because triage cannot function without a stable taxonomy. The skills should come after that, once the routing language is clear enough to support modular implementation.

This order is important. If skills are built before the triage taxonomy is stable, they will be written against moving targets. If triage is built before the harmonizer guide is clear, the system will classify cases into routes that may violate standing GLD rules.
