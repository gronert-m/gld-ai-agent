# Change log

This file is the plain-language record of what changed and why. It is
written for a person, not for a programmer. The rules:

1. Every change that alters what the tools do gets an entry here, in
   the same commit or the same push.
2. Write in simple words. No jargon. When a special word is needed,
   it must be defined in [GLOSSARY.md](GLOSSARY.md) and used the same
   way every time.
3. Each entry says three things: what changed, why it changed, and
   what you will see differently.
4. Newest entries go on top. Every entry names its commits, so the
   code that made the change is one click away. An entry that ships in
   the same commit as its change gets its hash stamped in the next
   push, since a commit cannot know its own hash.
5. A knowledge-base change of the knowledge-base tool writes its entry
   in `Environment Prepping/GLD Schema/kb-changes/<name>.md`, with the
   same three parts. Its pull request holds that file.

---

## The doc review names license agreements and uses three-letter language codes (hash: this commit)

What changed: the doc review has a new document type, `license_agreement`.
It is a license agreement, a data sharing agreement or a confidentiality
notice from the data provider. It goes to `Doc/Technical` with the prefix
`License-Agreement-`, for example `THA_2024_LFS_License-Agreement-DataUse.pdf`.
A wrong choice of this type costs only a rename in the same folder, so it
has the low auto-file risk. The taxonomy now lists 19 types.

The language suffix is now the three-letter ISO 639-2 code in capital
letters: `-ENG`, `-SPA`, `-FRE`, `-ARA`, `-HIN`, `-BEN`, `-IND`, `-AMH`,
`-GEO` and `-ARM`. It was two letters: `-EN`, `-ES` and so on. The codes come
from the Language_Codes_Simple sheet of `language_schema.xlsx`. The short
code the model returns (`en`, `es` and so on) does not change.

The GFFS guide, `gffs_folder_schema.yaml` and the `gld_folder_structure`
skill now state the same rules as the Doc folder naming convention: the
`License-Agreement-` prefix, the language suffix, and the provenance README
as the one file that takes no prefix and no language suffix.

Why: the Doc folder naming convention added the license agreement prefix
and the three-letter language suffix (commit 63369d55). The other guides,
the schema and the doc review still had the old rules.

What you will see: a license agreement in a survey's `Doc` folder gets a
`License-Agreement-` name in `Doc/Technical`. Before, no type fitted it.
When two versions of a document differ only by language, the names end in
`-ENG.pdf` and `-GEO.pdf` rather than `-EN.pdf` and `-KA.pdf`.

---

## Release 25: 0.1.0-rc25

These entries are for 0.1.0-rc25. Each entry names the merge commit of its
work.

### Card text is never cut (commits: 807b6e05, 9ee1ccdf, 22811986, c0e5f18c, 77e2ed6d, 2944eeef)

A card now shows each reason, note and error message in full. The card
wraps a long text at the card width, between words. Before, the card of an
unresolved proposal cut its reason at 300 characters, sometimes inside a
word. The saved failure record cut a reason at 500 characters, and the card
showed that short text. The card history cut a check message at 600
characters. The basis of a card that code built was cut at 200 characters.
The flag of the lstatus group named three columns and "or N more columns".
An error message of more than 500 characters became a short safe line.
The COMPARE block cut a long source name with "...". The keys card cut a
flag of the rotation panel at 240 characters. The COMPARE block cut the
error of a failed "ours" at 120 characters, and it now shows a known error
whole.

A second check found more cuts, and they are removed. The WHAT line of a
card cut a printed question id at 40 characters. A reused block named only
4 later lines, and a find error list named only 5 errors. The crosswalk card
listed 12 codes, and the pad-direction flag named 20 codes. The calculation
line of the talk cut the first code line at 80 characters. The override
question cut its rule text at 600 characters. A refusal of the proposal
check named only the first 12 or 40 places of its faults. Each of these now
shows in full.

Why: the owner rule of 2026-11-14 says that card text is never cut.

What you will see: a long reason fills as many lines as it needs, and no
word is cut. A long source name in the COMPARE block shows whole on its own
line, and its figures follow on the next line. Some limits stay. The rule of
30 people still hides small counts. A long table of codes still shows its
first rows and a line with the number of the other rows. A long list of codes
in a flag still names its first codes and gives the total count. The label
check still shortens a stored code to 12 characters, because a code can hold
a value of a person. The calculation line of the talk shows only the first
line of the code. An error of an unknown type shows only its type name, for
example (ValueError), on the COMPARE block and in the reply to the model. Such
a message can hold a value of a person.

### The card talk can go back to an earlier card (commit: e8efaa4a)

You can go back to an earlier card from the talk on a card. When you ask
for it, the card agent queues the earlier card with the tool go_to_card.
The talk ends, and the current card gets no decision. The earlier card
opens with its keys, and you decide it again. A new decision runs the later
cards that read it again, as in the review at the end of the run. When the
current card reads a card that changed, its result runs again. Then the
current card shows again. The end of input on the earlier card keeps its
old decision. Only a card of the card pass offers this. A card that opens
again does not offer it. This is **go back to a card**.

Why: a talk on one card can show that an earlier card is wrong. Before,
you could change that earlier card only after the last card of the run.

### The card talk reads the other cards of the run (commit: cbddcf57)

In the talk on a card, the card agent lists the variables of the run with
their decisions. It also reads the card of another variable. That read
gives the proposal, the counts and shares, the check findings, the
decision, the do-file notes and the do-file block. These are the read
tools of the general agent, with the same answers. A variable with no card
in this run gets a clear refusal. These **earlier cards in the talk**
change no card. The entry above says how to go back to an earlier card.

Why: the answer on one card often depends on another card, for example on
the coding of a parent variable. Before, the agent could answer only from
memory.

### [s] spawn agent shows on every card (commit: cbddcf57)

"[s] spawn agent (billable)" now shows on every card of a run. A card that
waits for a parent opens the talk with the wait. This is also true for a
card that code makes, such as a version or industrycat10. A stopped
variable, an unclear key and a failed code attempt also open the talk on
their cards. They no longer ask for a note.

The automatic cards (educat4, educat5, industrycat4, occup_skill,
industrycat4_2, occup_skill_2) open a talk on the card itself. A change
there is a **code map** from the parent codes to the codes of the card.
Code checks each code against the template labels. The export writes one
replace line for each mapped code. After a new approved result of the
parent, the card shows the template result again with a flag.

The constants card and the keys card open one talk for all members. A
change goes to the member that the message names. That member then shows
its own card. If the message names no member, the agent asks one short
question. The first box of each talk shows the **token figure**: "This talk
uses the agent: about N tokens a request."

Why: the owner asked for [s] on all cards. Before, the automatic cards,
the group cards and the waiting cards had no agent, and four other cases
asked only for a note.

### The card applies a change that you direct, with a flag (commits: bf8d6a6c, c3f30235)

When you direct a change in the card talk and a GLD contract rule stops it,
the card applies the change and asks no question. This is a **directed
change**. The card shows the flag "override:", and the do-file gets a
"* Note:" line. The override record keeps the change, and the card log
says "You overrode 1 rule." The protection stops and the form stops still
stop the change. A part that you did not direct also keeps the stop. The
reply of the card agent names the rule in plain words. It says that the
agent made the change because you asked.

When you ask, the card agent can join the text of two to eight source
columns with a separator (**join_text**). This works in educat_orig,
industry_orig, occup_orig, industry_orig_2 and occup_orig_2. A blank part
gives a blank result. The card flags the join. Only the card agent offers
the join, because the Fill cannot write it. A part that holds a number with
a fraction stops the join, and the message names the source column. A
source column with declared missing codes stops the join when the run
starts.

Why: the owner said that a change through the card agent must not block
him. It must show a flag. Before, a rule asked a question first, and a join
of two columns in educat_orig could not pass.

### A text weight becomes a number (commits: bf8d6a6c, 768cd30d)

A weight or weight_q column that stores text now becomes a number in a copy
or in a formula. Code adds the key "conversion": "text_to_number" to its
source record by itself, so the agent does not need to write it. A text that
is not a number becomes missing. A weight or weight_q value of 0 or less
becomes missing on every weight card. The card counts the rows of each
reason, and it says that the column stores text. The do-file writes the
number value in a **number step** column and drops that column at the end of
the block.

A formula on a text column of another variable still gets a refusal at
submit, with its reason. The Fill agent and the [s] agent correct it in the
same turn. A failure card and local-failure.json show the reason of a
refusal of a text column. On a resume, a saved weight approval with a value
of 0 or less opens again. The weight block of each saved weight card gets
the line `replace weight = . if weight <= 0`.

Why: a copy of a text weight stopped on a text that is not a number. A text
weight with no key failed on the card with "the restricted local runtime
cannot execute". A weight of 0 or less is no valid weight.

### A code takes the type of its column (commit: 768cd30d)

What changed: when a proposal writes a code with the other type than its
column, code gives the code the type of the column. A number for a text
column becomes text: 1 becomes "1". A text for a number column becomes a
number only when the text is a plain number. Any other code keeps the
refusal of before. This holds for the codes of a binding, a condition, a
recode, a band and a missing code. It runs at submit, at a repair, in the
card talk and when a saved proposal runs again.

Why: a text column with the codes "1", "2" and "3" matched no row, or failed
on the card with "the restricted local runtime cannot execute", when the
agent wrote the codes as numbers.

What you will see: no error for this case. The NOTES of the card say what
code did, for example "The code made 3 codes of q_1 text, because the column
is text." A text keeps its exact form: a text such as " 1" or "01" does not
equal "1", and its rows stay missing.

### The second look tests the codings of lstatus (commit: 4eb758e4)

The second look of lstatus tests the defensible codings of lstatus. The new
tool `test_coding` runs one coding in memory, a **tested coding**. For each
coding, code computes the employed, unemployed and outside counts with the
approved weight. It also computes their gaps to ILOSTAT and the rates. The
coding of the fill is coding 0. The limit is 6 codings.

Code ranks the codings by their **distance** to ILOSTAT: the gaps of all
three counts and of the rates. The new tool `use_coding` submits only the
closest defensible coding. A coding that goes against the GLD definitions
never wins. A test never changes the accepted proposal.

second-look.json keeps the tested codings in the field `candidates`. The
block ILO of the card shows a table of the codings, with the counts, the
gaps and the distance. A flag marks two **close codings**. A flag also
marks a closer coding that the second look did not use. A third flag marks
a used coding that counts own-use production as work next to an icls_v of
ICLS-19.

Why: a questionnaire can support more than one defensible coding of
lstatus. Code now compares them with numbers, and you see each one on the
card.

### The calculation tool has helpers for classification codes (commits: 9f9620bc, 3a0c5325)

The code of a calculation gets six helpers for classification codes:
valid_codes, cut_code, section_of, version_fit, crosswalk and fold_small.
They read the ISIC and ISCO lists and the concordance tables of
Codes/tools/resources before the guard is armed. So a calculation reaches
them with no typed yes. The card agent can now audit ISIC codes. An
example is the 4-digit prefix of a national code of 5 or 6 digits that is
no valid ISIC class. fold_small puts each group of fewer than 5 rows into
one other line.

The calculation tool prints exactly what the program prints, as in release
24. Flagged code still asks "Type yes to run this calculation: ".

Why: no helper gave the valid ISIC or ISCO codes, so the card agent could
not check them.

### Two fixes after the first full test run (commits: 1443662f, a28e6577)

A stop of an earlier run no longer stops the next run in the same session.
Why: the stop stayed set, so the next run stopped at its first request.

The block ILO now computes the gap of the ILO approach from the exact
rates. Why: the rounded rates gave a gap of 16.6 points where the second
look said 16.7.

### The run offers an agent before the export (commit: b2dc13a2)

At the end of a whole run, the run shows the list of all cards and asks the
question of a review as before. After Enter, the run asks a new question,
the **agent question**: "Before we export the do-file, would you like to
spawn an agent?" The question says what the agent can do and how many
requests one message can use. It also says about how many tokens one
request uses. The run computes that figure from the mean request of this
run.

Only a typed yes opens the **chat box of the general agent**. Any other
answer prints "No request was sent." and the export goes on. In the chat
box, a card name opens that card at no cost. Any other text goes to the
**general agent**. The agent reads the cards, the GLD pages, the do-file
blocks, the documents and the data, and it answers. Each message uses at
most 20 requests.

The agent can open a card for a change. The card agent of that card then
starts on your exact words and uses at most 10 requests for each message.
You decide on the card with its keys. Enter in the empty box ends the chat,
and the export goes on. The agent can explain a GLD variable with no card,
but it cannot write its block.

The command --export-do does not ask the agent question. The agent records
each request in a session transcript.

Why: a person can ask about the cards, the documents and the data, or
change a card, before the export writes the do-file.

### The do-file reads like code that a person writes (commit: 7ba65010)

The export writes each approved block of the do-file in a plain form. A
block has no tempvar and no `gld_` name. After the assembly, one rename step
gives each raw column that has a GLD name its **raw name (do-file)**,
`__<name>_raw_<k>`, for example `__age_raw_0`. So no block copies, holds or
restores a raw column. The screen shows one line with these renames.

A block that the plain writer cannot write gets the **plain helper form**.
It holds the compiled lines with plain helper names, such as `_scope1`,
after one comment that gives the reason. If Stata does not pass the plain
form, the free second try writes the block in the plain helper form, and
the flag says so. If the new render fails, the do-file keeps the saved
block with plain helper names. Lines around that block give the raw columns
their old names.

The card and its saved block do not change. The export proves the do-file
with the value check in Stata, as before. The export no longer moves raw
value labels aside. That step came with the entry "The do-file moves raw
value labels aside only when a name clashes", and that entry keeps its
words. Now a raw value label with a GLD label name stops Stata with error
r(110). A repair cannot edit a label, and the release keeps this limit.

Why: the do-file held tempvars, raw copies, holds and a label step. A
person does not write code in that form, and the owner found the label step
unnecessary.

### The educat7 card shows the ILOSTAT limits (commit: b2dc13a2)

The educat7 card now shows the limit column in the table of shares, as the
lstatus and empstat cards do. A **limit flag** line names each count row
that is more than 1% from ILOSTAT. The line shows only when the total is
the same (within 0.1%) and only for the survey year. The note about educat7
7 stays.

The same limits now start the second look on educat7, through the **ILOSTAT
trigger**. The second look prompt has an example for education: a gap that
comes only from the ISCED levels against the educat7 codes is a definition.

Why: before, a gap of educat7 started no second look, and the card showed
no limit. The owner approved the educat7 mockup with these limits.

### The second look tries the ILO approach (commit: b2dc13a2)

The second look tries the way ILOSTAT codes a variable, the **ILO
approach**. If that approach goes against the GLD definition or the
questionnaire, the proposal stays. The card then shows the block ILO with
the figures that code computes, and the do-file gets the note "ILO approach
not used". To use the approach, tell the card agent. A change that uses the
approach says "the ILO approach agrees with the GLD definition" in NOTES.

Why: a variable such as lstatus can have more than one defensible coding.
The owner asked the second look to test the coding of ILOSTAT, and to show
it when the card does not use it.

### A stray stop key asks before the run stops (commits: 95ccf513, dc11a47d)

A stray stop key no longer ends the run at once. After the first card, a
Ctrl+C at a card prompt, or a Ctrl+Break on Windows, asks: "Stop the run?
Your cards are saved. Type yes to stop, or press Enter to go on." This is
the **stop question**. The chat box of the talk asks the same question
after a Ctrl+Break. A typed yes stops the run as before. Any other answer
brings back the prompt or the chat box. A second stop key or the end of
input also stops the run. In the chat box, a plain Ctrl+C still clears the
draft. Before the first card, and while the agent works on a message, a
stop key works as before. The Windows behavior needs a check on the laptop
before the release.

Why: a person pressed the key by mistake and answered no to the question of
Windows, and the run ended.

### A failed export check asks before the billable repair (commit: 3c1dab7b)

A failed Stata check of the export now asks one question before the
billable code repair. The question shows the variables that differ, the
request and draft limits, and the tokens of request 1 and of a later
request. Only a typed yes starts the repair. Each other answer, and the end
of input, keeps the draft and the logs in Work and ends with exit 2. A
repair that passes still publishes the do-file, and one flag line says that
the do-file now differs from the code of the cards. The repair tools have
the form that the model runner reads. Before, the repair stopped before its
first request. The final compare now applies the **labor clean-up** of the
GLD template to minlaborage. So a person below the minimum working age no
longer fails the export. If code cannot read that block of the template,
the compare stays strict and shows one flag line. The final compare now
lists every variable that differs. report.md shows the value pairs. The
verification record and the repair agent get only the names, the row counts
and whether a saved file exists. The run page and export-do.md say that the
run asks before a billable repair. The script tests/paid_repair_smoke.py
runs one repair with at most 4 requests, and its --scripted mode costs nothing.

Why: the repair sends requests to a paid model, so a person must agree
first. The final compare also flagged minlaborage for each person below the
minimum working age, because Python did not apply the template block.

### Agents can fill at the same time (commit: fbfd3289)

What changed: the new setting `GLD_PARALLEL_SECTIONS` lets up to 4
**agents** do their find and fill at the same time. The default is 0. The
values 0 and 1 give the run of before, with one agent after the other. With
2 or more, the fill of an agent starts only after its **fill parents** have
ended. The draft results and the second looks still come in the order of
the agents. A resumed run and the cards keep the order of before.

Why: we estimate that a whole run waits for the model most of the time. No
run has measured it yet. Agents that read nothing of each other can wait at
the same time, so the fills can end sooner.

What you will see differently: with the default, nothing changes. With 2 or
more, the screen shows one plain line for each step, with the name of the
agent. The first line gives the number of agents at the same time and says
that Escape is off. An HTTP 429 of the gateway stops the run, and more
agents at the same time make a 429 more likely. The benchmark answer of
`weighted_shares` can differ from a run of one agent after the other. It
reads the drafts that exist at that time.

### The card agent plans first and reads the stored compare (commit: 1aa5586d)

The card agent works in a fixed order on each message, the **card
procedure**. It names what the message asks and writes a short plan before
its first tool call. The prompt asks for at most 4 tool calls for a
question. For a goal such as "get closer to ILOSTAT", the agent explains
each gap and asks a question before it changes the card. An exact
instruction still applies at once. The agent now reads the stored COMPARE
rows of the card, the **fact compare**. Each message carries a short
**reminder**, and the agent gets a second reminder after every 3 requests of
one message. The transcript report shows the tool calls of each message and
if the agent wrote text before its first tool call.

Why: in one talk on educat7, the agent said twice that it could not see the
COMPARE rows. In another talk, it removed a limitation of the second look at
once when the person asked to get closer to ILOSTAT.

### The Fill agent starts from what exists (commit: 1aa5586d)

The Fill agent now gets a short procedure for each batch at the top of its
prompt, the **Fill procedure**. It starts from what exists: the primary-job
card for a second-job variable, then last year's harmonization, then this
year's sources only. It tests if that **start point** fits this year and
plans the batch in a few lines. It runs its checks in a few groups of tool
calls. After 2 refusals of one variable for the same reason, it sends that
variable as unresolved with the reason, and goes on. Code counts no
refusals. The card talk and the second look keep their own prompts, and
those prompts do not hold this procedure.

Why: the Fill agent had no fixed order for a batch. A start from existing
work, a short plan and a stop after 2 refusals aim to save requests.

### lstatus 3 is the residual (commit: a53af02b)

Code now gives lstatus 3 (outside the labor force) to each person with a
known age of minlaborage or more and no 1 or 2. The agent writes routes
for 1 and 2 only. The do-file gets the line
`replace lstatus = 3 if missing(lstatus) & age >= minlaborage & !missing(age)`
before the line for a missing age. The rule also gives 3 to a person of
labor age outside the printed universe. It also gives 3 to a person with no
1 or 2 after a copy or a formula. The card shows these people in the row "outside
the labor force (no route 1 or 2, age >= minlaborage)". That row has no
flag, and "no route fits" counts only the rest. LOGIC shows the
**residual** before "otherwise". A saved route for 3 stays valid. On a
resume, each saved lstatus approval that the residual changes opens again,
with its dependents. On a run that release 24 saved, each card that reads
lstatus waits in the first run. It waits also after you approve lstatus.
It comes back in the next run by its number with no request, so [s] is not
needed.

Why: the owner asked that lstatus 3 be the residual of 1 and 2 at labor
age. The agent no longer codes it.

### icls_v follows the routing in the data (commit: a53af02b)

The labor-status agent does not set icls_v to ICLS-19 only because the
questionnaire has an own-use production question. Before it sets icls_v, it
tests the routing in the data. It counts the **own-use-only people** with
and without **follow-up answers** in the job questions. Nearly all with
answers gives ICLS-13. Nearly none gives ICLS-19. Mixed counts keep ICLS-13
and flag the card, and the person decides. The card and the do-file note
show the counts. The find also lists the job questions for icls_v. The
knowledge page of icls_v does not change in this release.

Why: an agent set icls_v to ICLS-19 only because an own-use question
existed. The employed count of that run was about 2 million below ILOSTAT.

### The industrycat10 card compares counts with ILOSTAT (commit: f6dc9c60)

The industrycat10 card now compares our counts with ILOSTAT, code by code,
in the **industrycat10 count table**. The benchmark fetch makes one more
free request to ILOSTAT. This request gets the employment by economic
activity (EMP_TEMP_SEX_ECO_NB_A). It uses the same fetch question and adds
no new question. The table groups the ISIC sections into the 10 codes of
industrycat10. The approved isic_version of the run picks the sections:
those of ISIC Rev. 4, or those of Rev. 3.1 for Rev. 3.1 and Rev. 3. The
card shows the shares of the **broad sectors** in two cases. The run has no
isic_version, or ILOSTAT has no sections of that version in the year. The
broad sectors are agriculture, industry and services. A cache
from an earlier release has no industry counts, so the next run asks the
fetch question again. The blank row of industrycat10 counts the employed
persons only and uses the same words as the empstat card. The "not
classified" row of ILOSTAT stays in the ILO total, and no GLD code gets it.

Why: three broad shares cannot show which code differs from ILOSTAT. The
owner asked for the detailed ILOSTAT counts by industry.

### A calculation of the card talk runs until it has an answer (commit: 8d9d06da)

What changed: a calculation of the card talk has no time limit. It gives
its answer as soon as the result is ready. Every 40 seconds that it still
runs, one line shows what runs, its **last step**, the seconds and the
state of the code. This line costs no model request. At each line, code
compares the processor time of the calculation process. The agent gets an
answer only at the result, at an error, at Escape or at a **stall**. A
stall is no processor time in two checks in a row (at least 80 seconds). A
process that gave no report at all in that time is stalled too. The stall answer
names the last step and holds the last stack dump of the process.
The agent then stops the calculation or sends new code. New code ends the
stalled calculation first.

The calculation process now reports each step with its seconds: Python
started, numpy, pandas and pyreadstat imported, data read, calculation
started and calculation done. Every 60 seconds it writes a stack dump of
its threads into a file. A thread of the process writes the dump. A timer
of Python's faulthandler often hung during the imports in a probe, so the
process does not use it. A dump holds file names, line numbers and function
names, and no data value. The run log keeps the last dump. A free probe,
`Codes/tools/calc_probe.py`, runs one small calculation on a dataset and
prints each step with its seconds. The prompt asks for a short list of
columns and one calculation at a time.

Why: on the owner laptop, calculations stopped at the time limit and
printed nothing. A trivial count of three columns ran for 360 seconds, so
a time limit gave no answer. The owner decided on 14 November: no hard
limit, a line every 40 seconds, and a check for a stall. The cause of the
hang is not known yet. The steps, the dumps and the probe show where it is.

What you will see: a line such as "calculation: running for 40 s, python
on assembled.dta. Last step: data loaded (... rows, 2.1 s). The code is
working." After 60 seconds the line also names the place in the code. A
stall shows a line such as "calculation: stalled after 120 s" with the last
step. The time is 80 seconds or more, because the check needs two checks in
a row with no processor time. Run
`python Codes/tools/calc_probe.py "<path to assembled.dta>"` to see each
step on your computer.

Limits: a library call can hold the process, and then it gives no report.
Code counts such a check as work, and the line says "The code gave no
report since the last check." A hang inside such a call does not end by
itself, and it gives no new stack dump. Press Escape to stop it.

The wba workspace, the readiness chat and the general agent before the
export keep their time limit of 360 seconds, as in release 24.

---


## A tenth agent codes the secondary activity (hash: this commit)

What changed: the command `harmonization "<survey folder>"` now runs 10
**agents**. The new agent, Secondary activity (SEC), runs after the wage
agent. It has one find and one fill, as each other agent has. It codes the
11 **second-job variables**: `empstat_2`, `ocusec_2`, `whours_2`,
`industry_orig_2`, `industrycat_isic_2`, `industrycat10_2`, `occup_orig_2`,
`occup_isco_2`, `occup_2`, `wage_no_compen_2` and `unitwage_2`. Each one has
the rules of its **primary counterpart**: the same strategies, the same
codes, the same checks and the same card. Code derives `industrycat10_2`
and `occup_2` from the detailed codes of the second job, and it computes the
two **automatic variables** `industrycat4_2` and `occup_skill_2` after their
parents. The second job has no version of its own: it uses `isic_version`
and `isco_version` of the primary job. The catalog now has 75 variables: 62
are active, 6 are automatic and 7 are deferred. It had 73: 51, 4 and 18.
`wage_no_compen_2` and `unitwage_2` are new in the catalog. `firmsize_l_2`,
`firmsize_u_2`, `wmonths_2`, `wage_total_2` and `njobs` do not change.

The fill of the new agent gets the **primary card** of each variable as
its first payload: the card of its primary counterpart in the same run,
approved or a draft, with its sources, its construction and code mapping,
its scope, its limitations and notes, and the profile of its source
columns. The agent finds the second-job column that asks the same question
and uses the primary logic again on it. Each such variable gets a **match
record** with the primary variable as its reference. A primary card with no
proposal (set to missing or unresolved) gives one line, and the variable
gets a normal fill. When a run also has a **reference** of an earlier year,
the fill gets both, and the primary card comes first.

The check of the second-job universe now gives a flag on the card. Before,
it took the approval key from the card, and no second-job card could be
approved.

The match record changed for every agent: when code finds a difference of
type or codes in an input that the agent called "same", and the agent said
"kept", the result is "kept with changes", and the card gives a flag.

Why: the owner asked for it on 2026-11-12: "I want another find and fill a
section after wage for secondary activity". He withdrew his decision of
2026-09-30 for these variables: "whatever I said about second job
variables, forget about that."

What you will see: the plan page lists 10 agents, and the most requests of a
whole run are 460 (they were 418). The cards of the new agent come last,
with titles such as "Labour (SEC) 3/11 · whours_2". The do-file export
writes their blocks. A survey with saved work of the first nine agents keeps
that work: the run asks no question about it, and only the new agent runs.
The summary line says "7 deferred by the plan". The NOTES of a second-job
card say what the agent kept, for example "Same logic as empstat. Source:
q45b in place of q45.", and "Built from the draft card of empstat." When
the primary card changes after the second-job card was built from it, for
example after [s] at the primary card, the second-job card gives a flag and
does not keep its approval in silence. The document map keeps its
nine sections, so a saved map stays valid. The new agent reads the map
sections of the main job, industry, occupation and wage. The command
harmonize-compare does not change: its reuse plan holds no second-job
variable, so the new agent always runs its own find and fill.

---

## The harmonization run uses the year before as a reference (hash: this commit)

What changed: the command `harmonization "<survey folder>"` now looks for a
**reference** at its start. The reference is the newest earlier year of the
same country and the same survey that is already harmonized to GLD, at most
3 years before the survey that you harmonize. With a reference, the run
makes the **reference payload** with no model call: for each GLD variable,
the code block of the reference do-file with its notes, its helper lines,
the columns that it reads with their profiles in the reference year, and the
decisions of the reference year when the reference has run records. The
fill agent gets the payload of its variables. It checks if each column that
the find proposed has the same meaning as a column of the reference year.
It then decides to keep the reference logic, to keep it with changes, or not
to use it, and it writes the normal proposal. For the labor status, industry
and occupation variables, the agent first checks if the version of the
standard changed, and it keeps the reference code only when the version is
the same. When the find fails or finds no source for a variable, the fill
still runs for it with the columns of the reference block that this year
still has. Each variable with a reference gets a **match record** beside its
proposal.

Why: the owner asked for it on 2026-11-12. The harmonization of the year
before is the best start point for the next year of the same survey. The
separate command harmonize-compare was more than this needs.

What you will see: one line at the start of the run, for example "The
reference is GMB_2023_LFS, 2 years before the target." The NOTES of a card
then say what the agent kept, for example "Kept from 2023. Code 99 is set to
missing.", the extent of the match, one sentence for each difference (a
difference of type always shows), and the result of the version check. A
flag says when the agent gave no match record. A run with no reference does
not change: its prompts, its payloads and its files are the same as before.
The card, the approval and the do-file export do not change.

---

## A card with no proposal lets you ask first (hash: this commit)

What changed: on a card with no proposal that runs, `s` opens the chat box
first. You can type a question or an instruction, and the agent gets it as
your first message. If you press Enter in the empty box, the agent tries to
resolve the card by itself, as `s` did before. This holds only for the
first box of such a card. In every later box, an empty Enter ends the talk.

Why: before, `s` on such a card started the agent at once, with no chat
box. You could not ask a question or give an instruction first. Owner,
2026-11-12: "it doesnt let me ask a question... it just auto-prompts for
me".

What you will see: after `s`, the box shows "Ask the agent about this
card, or press Enter and the agent tries to resolve it". After an empty
Enter, the line "The agent starts on this card now. Esc stops it." shows,
as before. A card with a proposal does not change. See **resolve turn** in
[GLOSSARY.md](GLOSSARY.md).

---

## The do-file moves raw value labels aside only when a name clashes (hash: this commit)

What changed: every exported do-file had a loop before the blocks. The loop
went over each GLD value label name, for example `lblempstat`, and moved a
raw value label with that name aside. Now the export reads the header of
`assembled.dta` first. The do-file has the loop only when the data holds a
value label with a GLD label name, and only for those names. When code
cannot read the header, the do-file has the loop for every name, as before.

Why it changed: the owner, 2026-11-12: "Thats completely unnecessary in my
opinion". A raw file of an NSO almost never has a value label with a GLD
name, so the loop did nothing and made the do-file harder to read. In the
rare survey that has such a label, Stata stops at the label definition of
the template with the error r(110), so the loop stays for that case.

What you will see differently: the do-file of a normal survey has no lines
"Move aside the raw value labels that have a GLD label name". The result of
the do-file does not change.

---

## The do-file keeps no copy of a raw column under a new name (hash: this commit)

What changed: the export of the do-file no longer makes a copy of a raw
column under a new name, for example `industry_major_source`. An approved
card can still ask for such a copy. The export ignores the request: the block
of the variable has no copy line, and the final file holds only the GLD
variables. The approvals and their saved code do not change. A variable with
the name of a raw column, for example `age`, gets the same values as before.
The export still makes its hidden copy of such a raw column and drops it
before the final file.

Why: the export of GHA_2025_QLFS stopped at the last step with "Do-file
export stopped: Preserved source aliases collide across approved blocks:
industry_major_source". Two approved cards of the industry variables asked
for a copy with the same name. Each card is checked alone, so no check saw
the two names before the export. The owner decided that the last step only
puts together the code of the cards.

What you will see: the export no longer stops for the name of a copy. The
do-file has no `clonevar <new name> = <raw column>` line of a card, and the
final file has no such column. `report.md` says in one line how many copies
the export left out, with their names. `export.json` names them for each
block. A survey whose cards ask for no copy gets the same do-file and the
same `export.json` as before. The card form still has the part that asks for
a copy. Its removal is on the later list.

---

## The agent on the industrycat10 and occup cards (hash: this commit)

What changed: `[s] spawn agent` now opens the talk on the card of
`industrycat10` and of `occup` that code derived from the approved detailed
code (`industrycat_isic` or `occup_isco`). You can ask a question, ask for a
change, and set a do-file note there, as on every other card that code
computed. A change that the agent makes and the run accepts stays. Code does
not derive the variable again over it, in the same run or in a later run,
and the do-file gets the change.

Why: on these two cards `[s]` asked for a note and then ran the same code
again, so the agent could not be reached. The owner asked for the agent on
both cards.

What you will see: `[s] spawn agent (billable)` on the two derived cards,
then the talk. After a change, the card shows your change with the line
"set by you in the conversation". If you later approve another result of
`industrycat_isic` or `occup_isco` (or of its version), the card of the
broad variable shows again with the result that code derived from the new
codes, with no decision and with a flag in NOTES: your change of the talk
is not in that result, and `[s]` opens the talk to make it again. Your
earlier change stays in its folder. A card that waits for the version still
gives its one line, and the cards of the versions and of hsize do not
change.

---

## The document search is faster and gives lines (hash: this commit)

What changed: the search of a questionnaire PDF (`search_questionnaire`)
has three changes.

1. Code saves the text of the pages of each PDF one time, in the
   **page text index** of the survey. Every later find, fill and card
   conversation loads that text. Before, each of them read every page of
   every PDF again on its first search.
2. The search ranks its hits. The pages that hold every word come first.
   When no page holds every word, the pages that hold the most words come
   back as partial matches, the best first. Before, such a search gave
   nothing. The agent can also search with a pattern, for a question number
   or a code. Code refuses a pattern that can run for a long time, and the
   reply says what to change.
3. Each hit gives the matched lines with their line numbers and three lines
   before and after each. Before, a hit gave one piece of text around the
   first word. A page whose lines a search showed counts as a page that the
   agent saw, so the find can cite it.

The prompts of the find, the fill and the card conversation tell the agent
to search first and to read a page only when the lines do not answer.

Why: the owner saw that an agent "look at every page rather than using a
search function". The search was slow at the start of each session, and it
often found nothing, so the agents read many pages.

What you will see: the line "searching <file> · page N of M" shows only
the first time that a document is searched. Later sessions start their
search at once. On an invented PDF of 200 pages, the first search of a
later session took 0.01 seconds, and 0.42 seconds before. A real
questionnaire has heavier pages, so it saves more time. The index is in
`Work/harmonization-readiness/page-text`. You can delete that folder at
any time: the next search builds it again. If an index file is damaged,
the run shows "the saved page text of <file> is not usable · the search
reads the pages" and continues.

---

## The end of the run lists every card (hash: this commit)

What changed: at the end of a run, the question "Would you like to review
other variables, approved or set to missing?" now has a list above it. The
list gives every card of the run, in run order, with a number and its
decision: approved, set to missing, skipped or no decision. A card that an
earlier run decided says so. You can type the number or the name of a card.
After you change a card, the list shows again.

Why it changed: the owner, 2026-11-12: "when it shows me in the end which
variable cards to go back to, i should be able to see all the variable
cards. It doesnt show all of them". Before, the names showed only after you
typed a name that the run did not know.

What you will see differently: one list of all cards before the do-file
step. The list of the skipped cards and the list of the cards of an earlier
run come before it, as before.

---

## Every agent session keeps a transcript, and a report counts the tokens (hash: this commit)

What changed: three things.

1. Each [s] talk on a card writes a **talk transcript**. It is one file for
   each talk, in `Work/harmonization/talk-transcripts/<variable>/`.
2. Each agent session of a harmonization run writes a **session
   transcript** of the same form, in
   `Work/harmonization/session-transcripts/<agent>/`. The sessions are the
   find and the fill of each section, the questionnaire read of the labor
   status, the session of one variable, the second look, and the repair of
   the export.
3. A new command prints a token report from these files.

A transcript holds every step in order: the system prompt in full, each
tool in full (its name, its description and its input schema), the text
that the tool sent to the model, each reply of the model with its tool
calls and their full arguments, the full answer that each tool gave, each
refusal with its reason, each line and each file that the tool added to a
request, and the token counts and the seconds of each request. When a reply
holds a reasoning item, the transcript has its type, its summary or text
when the model gives one, and the reasoning tokens when the reply reports
them. A talk transcript also has your message, a message that Escape
stopped, the stop at the request limit, the stop for no progress, and the
end of the talk. A file that went to the model goes by its name and its
size, not by its bytes.

Why: one message can take up to 10 model requests, each with tool calls,
and a find or a fill can take many more. The **card log** keeps only your
message, the reply and the proposals, so the work between them was lost.
Owner, 2026-11-12: "I want to audit everything at some point, how the agent
thinks and uses tools, and I want it to be more efficient in token use.
[...] I need to see exactly everything."

What you will see: nothing new on the card. The transcripts use no token.
They make no model request and change no request, because they write what
already passes through the tool. The files stay on the computer, and no
code sends them to a model or to the mailbox. They hold no key, no token of
the sign-in and no gateway address.

To read a talk, run `python Codes/harmonization/talk_transcript.py "<survey
folder>" --show <variable>`. To read one session, give the command the
path of its file. Add `--full` to print each text in full, with the system
prompt and the tools.

To see where the tokens go, run `python
Codes/harmonization/talk_transcript.py "<survey folder>" --report`. Add
`--csv <file>` to get one row for each request. The report is free. For
each session and for the survey it gives the number of requests, the
tokens of each request (in, cached, out and reasoning, when the model
reports them), the seconds of each request, the size of the text that
every request repeats (the system prompt, the tools and the opening) and
its share of the input, the requests for each message, and the calls that
gave nothing: the same page read two times, the same search two times, a
search with no result, a tool call that the tool refused, and a proposal
that the tool refused. It ends with the ten largest tool answers. The
report holds counts, names of tools and the first words of a refusal. It
holds no text of a tool answer, so you can send it.

The event `agent_reply` of the **card log** names the file of the talk. If
a transcript cannot be written, the talk prints one dim line and goes on,
and an agent session goes on with no line. The readiness chat, the prep
sessions, the comparison of `harmonize-compare` and the evaluation are not
recorded yet.

---

## The card agent can send a small change as a patch (hash: this commit)

What changed: in the card talk ([s]), the agent can change the proposal
of the card with a patch. The patch holds only the parts that change, for
example one code of a recode. Code applies the patch to a copy of the
proposal of the card. Then code runs every check that a whole proposal
gets, the override question included. If the checks refuse the patch, the
card keeps its proposal. A patch that names an old revision is refused,
and nothing changes. The agent can still send a whole proposal, and the
repair of a refused draft works as before.

Why: before, the agent wrote the whole proposal again for each small
change. A patch is much shorter, so a small change comes back faster.

What you will see: a small change comes back sooner. The status line says
"Changing the proposal of the card". The card log marks the submission of
such a change with `patch_of`. The new card and its records are the same
as for a whole proposal with the same change.

---

## The export does not compute unchanged results again (hash: this commit)

What changed: when you approve a variable, the tool now also saves the
values of its result in a **values file**, in
`Work/harmonization/approved-values`. The export loads these values. It
computes a variable again only when its values file is not usable. That is
one of these cases:

- The file is missing or damaged.
- `assembled.dta` changed.
- An approved input of the variable has a new result.
- The variable has a new approval.
- The code of the tool changed.

After it computes a variable again, the export writes the values file. So a
survey with approvals of before this change is fast from its second export.
`hsize` and `relationharm` get their file at the first export.

This changes one rule. Until now the rule was: "No row value goes to
disk." The owner changed it on 2026-11-12 for this purpose. The values stay
in the Work folder on your computer, next to `assembled.dta`, which holds
all the raw data already. They never go to a model, to a log upload or to
the mailbox results.

Why: the export computed every approved result again in the draft step, and
one more time for each Stata check. One measure used an invented survey of
200,000 rows with 11 approved variables. The draft step took 11.3 seconds,
and the preparation of the Stata check took 10.9 seconds. With the values
files, the draft step took 2.0 to 2.3 seconds and the preparation took 0.9
to 1.2 seconds.

What you will see: one dim line after the draft, for example "Approved
results: 11 variables used saved values, 0 variables computed again." The
do-file, `report.md`, `export.json` and the Stata check are the same as
before. If the tool cannot write a values file, one dim line says so, and
the run or the export goes on.

The chat tools do not show a values file. If you ask a chat to read, search,
copy or move a file of `approved-values`, the tool answers: "This file holds
the approved values of a variable, one value for each row of the survey. The
values stay on this computer, and no tool returns the content of the file."
`inspect_file` gives the size and the checksum of the file, and `list_files`
still shows its name. One rule does this for the readiness chat, the prep
chat, the planning agent, the document rows of the harmonization agents, the
audit pack, the calc tool, the pipeline tools and wba (see **Row values
guard** in `GLOSSARY.md`). The web chat and the Mac app in `Codes/chatbot`
ask the rule too. `SECURITY.md` lists the tools that do not ask the rule:
the shell commands of wba, of the web chat and of the Mac app.

A values file goes when its approval goes. If you skip a variable or set it
to missing, the tool removes its values file. A fresh run moves the values
files of the variables that it sets aside to its archive folder, with the
saved run. It deletes nothing, as before.

---

## The preamble of the do-file fills itself (hash: this commit)

What changed: the run has a new step after the last card and before the
draft do-file, the **preamble** step. It fills the first lines of the
do-file. Code fills the sample sizes from the approved `hhid` and `pid`, the
first and the last month of the data collection from the approved
`int_month` and `int_year`, and the ICLS, ISCED, ISCO and ISIC versions from
their approved cards. One agent then reads the documents of the survey for
the other fields: the months when the data has none, the statistics office,
the sampling method, the geographic coverage, the currency, the study ID and
the national classifications of occupations and industries. It gives the
document and the page of each answer, and it has at most 10 requests. The
application is "Stata 19" and the author is the World Bank Jobs Group. When
no document gives the sampling method, the field reads "Two-stage sampling
design". When no document names the office, the field reads "National
Statistics Office of" and the country code. The other open fields stay "Not
filled in".

Why: the preamble of each do-file was empty after the export, and a person
filled it by hand from the same data and documents.

What you will see: a numbered list of the preamble fields, each with its
value and where it comes from (the data, an approved card, a document and
its page, a default, or you). Press Enter to accept it, or type the number
of a field and its new value. The answers go to
`Work/harmonization/preamble.json`, and a later export uses them and shows
the list again only when the data gives a new value. With `--export-do` and
no saved preamble, one question comes first: "Type yes to fill the preamble
from the documents (Enter fills it from the data and the defaults):". The
run page names the step and its 10 requests. A survey that has no saved
preamble exports as before. The agent gets the documents and the field list
only. It gets no data value and no count.

---

## Population figures next to a benchmark use the weight (hash: pending)

What changed:

- **The NUMBERS block of a category card shows the weighted share.** A new
  column "weighted" stands next to the share of rows, now named "rows". The
  weighted share uses the approved weight in the same way as the COMPARE
  block. The blank row has no weighted share. One line says that the
  column "rows" counts the blank rows in its total and the column
  "weighted" leaves them out. Part of the gap between the two columns can
  come from the blank rows and not from the weight. A card with both rows
  of other values gives their weighted share together on one line. A card
  with no approved weight keeps the shares of rows and says "These shares
  count rows. No approved weight exists yet." A weight that is blank in
  some rows gives a flag with the count of the people with a value and no
  weight.
- **A draft with no weight gives no figure of ours.** Before, the draft of
  the second look gave each row a weight of 1 when the weight had no draft.
  The lens and the second look then saw counts of rows next to the ILOSTAT
  figures. Now the ILOSTAT rows of such a draft keep the published figures,
  ours is empty, and one line says that the weight has no draft or
  approval. The lines "before:" and "after:" of a second look start with
  "shares of rows, with no weight" in that case. The column "before" of the
  COMPARE block is empty, and its line is a flag.
- **No message hides a missing weight.** A second look says "now matches
  ILOSTAT" only after a weighted comparison of the draft after the change.
  Code approves no reused card from a benchmark row that has no weighted
  figure. A weight that is blank in every row gives one message on every
  screen: "The column weight is blank, or 0 or less, in every row, so code
  gives no weighted figure." The column "before" of COMPARE uses the same
  words. A weight that is blank in some rows gives a flag with the count of
  those rows on the COMPARE block and on the BENCHMARKS table. The lens and
  the second look get that count next to the ILOSTAT rows.
- **The agents get one weighted share tool.** The fill, the second look and
  the `[s]` card talk get `weighted_shares` with `lookup_benchmark`. It
  gives the weighted share of each value of a GLD variable of the run, for
  a universe, with the approved weight or the weight draft. It names the
  weight column and counts the rows with a blank weight. With no weight it
  says so and gives no figure. The prompts that name a benchmark say to
  compare only through this tool. The figure of "recreated" of a second
  look now comes from code with the same weighting and the same rule. The
  tool and "recreated" give no figure for a variable that is not a
  variable of codes, such as a free text, `hhid` or `pid`, and no figure
  for a text that is not a GLD code. `count_where` stays a tool of row
  counts.
- **The GLD validation skill uses no weight of 1.0.** The external,
  bivariate and wage checks of `gld-single-year-validation` used 1.0 for a
  missing or blank weight. With a weight in every row, the figures do not
  change. With a weight that is blank in some rows, the checks use the rows
  with a weight, and one review issue gives the count. With no weight, the
  checks give no weighted figure and do not compare with the external
  figures, and one review issue says so. The run never stops for it. The
  review issue of a weight that is blank in some rows comes last in its
  family, so the checks file still shows the first finding of each check.

Why: the owner asked on 2026-11-04 to check that "some population
estimates dont use weighted when reporting against benchmarks". The audit
found shares of rows next to the weighted COMPARE block, and drafts with a
weight of 1 for each row. On real data a share of rows was up to 22.97
points from the weighted share (the urban share of MNG 2023: 44.09 against
67.05). The owner said: "Yes please do the weights fix adn the spacing" and
"Just do the one weighted share tool for the agents."

What you will see: each category card shows the columns "count", "rows"
and "weighted" in NUMBERS, or one line that says that the shares count
rows. A second look, a lens and a BENCHMARKS table never show a count of
rows as a population figure.

## The cards have more white space (hash: pending)

What changed:

- **A blank line follows the rule of each block.** A block of a card now
  starts with a blank line, the thin rule and one more blank line. Then the
  label and the text come. Before, the label was on the line after the
  rule.
- **Text wraps at 72 columns.** The text of a card block wraps at its words
  at 72 columns. Before, it wrapped at 84 or 86 columns. A bullet of NOTES
  holds the bullet and at most 72 columns of text. A flag line holds the
  mark "flag" and at most 72 columns of text. A table and a line of code
  keep their width, so their columns stay in place. A data condition of
  LOGIC is code, so it keeps its width too. A word with a hyphen, such as
  ISCO-08, stays whole on one line.
- **A blank line separates the groups of a block.** In WHAT, a blank line
  comes before "computed by code" and before "proposal: ...". In LOGIC, a
  blank line comes before the record key, before the padding line of the
  keys card and before the basis.
- **The counts of PANEL stand in columns.** On the keys card, the count
  and the share stand in their own right-aligned columns, for example
  "24,004 of 33,542    71.6%". Before, the share followed the count in
  brackets. A blank line separates the verdict, the counts, the lines about
  the keys, the line about hhid and each flag. "hhid and pid leave out
  QuarterNo." and "pid and QuarterNo identify one row." are now two lines.
- **The override question has white space.** A blank line follows the
  line "Your change breaks this rule:" and each rule. The number of a rule
  starts 2 columns in. A blank line comes before the lines of the answer,
  between them and after them. The card log keeps the lines of the
  question with no blank lines.

Why it changed: the owner, 2026-11-04: "Need more white space in that card.
Its all packed text." The lead proposed these five rules in a mockup, and
the owner said yes on 2026-11-04.

What you will see differently: each card is longer, and its text is
narrower. The words and the numbers are the same. The check lines under
the verdict also wrap at 72 columns. The COMPARE block and the flag line of
the BENCHMARKS table at the end of the run keep their own width of 84 and
82 columns for now.

---

## Chat commands, analysis packages and file recovery (hash: e32dcf0)

What changed: both chat versions have a separate host-execution option for
general shell commands, Python network access, extra package installation and
opening applications. Host execution runs as your OS account, not inside the
file sandbox. Ask mode shows the exact action. Mac automatic mode can run
approved categories without each prompt; read-only mode blocks execution.
Extra packages go into a separate analysis environment. The installer includes
statsmodels, SciPy, scikit-learn, Matplotlib and DuckDB.

Why: ordinary analysis and file-management tasks need these capabilities,
while commands with broad access must not be confused with sandboxed Python.

What you will see: a Host execution checkbox, whole-folder move/copy tools,
reversible deletion, checkpoints and operation IDs for rollback. Rollback
refuses later conflicting edits and retains recovery copies of current files.
It does not undo network calls or arbitrary command effects. The installer
checks calculations and file recovery using temporary synthetic files.
See [execution and recovery details](docs/chatbot.md).

## Browser chat on Windows and Mac (hash: 843ae68)

What changed: `wba-chat "<folder>"` and `wba "<folder>" --web` open a local
browser chat. Both use the gateway, model and App/Desktop sign-in already
configured for WBA. There is no personal model fallback. Windows uses WBA's
existing tools and approval rules. Mac keeps the Folder Chat tools and adds
the shared GLD connection. The installer includes the browser assets and
checks the chat without calling a model. `gld repair` adds new command
launchers after updating an older Windows installation.

Why: chat and file work should be available through the Bank connection
without setting up another set of model credentials.

What you will see: saved chats, tool activity and approval questions in the
browser. History lives outside the installed code. Windows Stop prevents
later requests and denies unanswered approvals; an operation already running
may need to finish. The Windows interface does not yet have all the Mac
features. See [platform details](docs/chatbot.md).

## hhid and pid leave out the time part of a rotation panel (hash: 2d2ecc03)

What changed:

- **Code decides if a file is a rotation panel.** Before the key cards,
  code reads the confirmed key of prep and the role of each key part. It
  also counts the assembled data. It makes no model call. A file is a
  rotation panel when a person key comes back in another period. A file is
  also a rotation panel when the key holds a time part and a household
  comes back in another value of it. A time part is a month, quarter,
  wave, round, year or visit. One repeat is enough. A household that comes
  back only on rows with a blank person line counts too. Code writes the
  verdict and its counts to `Work/harmonization/rotation-panel.json`.
- **hhid and pid have no time part.** hhid is the household parts of the
  key. pid is hhid and the person line. In a rotation panel, pid and the
  time part identify one row. A file that is not a panel also gets hhid
  and pid with no time part. For GEO, hhid is now `DiaryID`, and pid is
  `DiaryID-MemberNo`. GLD's own do-file adds the quarter there.
- **hsize and the head of the household still count each period.** In a
  rotation panel, hsize counts the people with the same hhid and the same
  time part. The head rule of relationharm ranks the same people. The
  do-file builds the same key in a helper. The household checks and the
  household tool of the agents use the same key.
- **The do-file reads the raw time part.** A GLD block with the name of a
  time part can run first and replace the column. Examples are wave, year
  and int_month. The do-file then puts back the raw column around the
  blocks of pid, hsize and relationharm. So Stata gives the same values as
  Python.
- **The keys card shows the panel.** A new PANEL block gives the verdict
  and the number of periods. It also gives the share of people and
  households that come back. LOGIC shows the record key and the household
  key. A new key [t] keeps the time part in hhid and pid for this survey,
  or leaves it out again. Your choice is final, and code saves it.
- **The pid block checks the record key.** In a rotation panel, the pid
  block ends with `capture noisily isid pid QuarterNo, missok`. The line
  prints the result and never stops the do-file.
- **A visit is a time part.** A key part with the prep role visit made the
  keys unclear before. Now it is a time part. The weight rule still reads
  the role period only.
- **The wave card flags a repeat.** In a rotation panel, the wave card
  shows a flag when pid and wave repeat. Wave must come from the time part
  with the role period. A visit stays in the person key of this check,
  because a visit goes to visit_no.
- **Some checks give a flag in place of a stop.** A person-period file with
  no time key gives a review line on the pid and hsize cards. Before, the
  line was blocked, and [a] did not show.
- **A survey in progress asks the resume question one time.** The rules
  of hhid and hsize changed, so the next run on a survey with saved SUR or
  DEM work says "A code update changed the rules of hhid and hsize." A yes
  keeps the decided cards for free, with no model request. An approved
  hhid and pid then keep the form of the earlier run, with the time part,
  and hsize keeps its values. One flag line in the run says so: "hhid and
  pid keep the form of an earlier run, with quarter. The rotation panel
  rule now leaves out quarter. Code keeps this form." Every card of hhid
  and pid shows the same line: the keys card, and the card that opens when
  you reopen hhid or pid by number or by name. A keys card with no
  approval and the form of the earlier run is the one exception to the
  yes: it shows in the new form for your decision, with no model request.
  This holds for a card with no decision, a skipped card and a card set
  to missing. A skipped keys card that has the form of now keeps its
  skip. Code writes `rotation-panel.json` on each of these paths. fresh
  runs the SUR and DEM finds and fills again (billable), and the keys card
  then shows the new form.
- A key of a person id and time parts only now builds pid. Such a key has
  no household part, so hhid gets its own card. In a rotation panel, hsize
  and the head rule still count each household in each period. This holds
  also after [t], because [t] then changes pid only.
- A record that fails its own check gives the keys a card that starts
  with "There is an issue". The card names the place of the problem in
  plain words, for example "the count of periods".
- `harmonization evaluate` writes the drafts of pid, hsize and
  relationharm with the time part too. So the draft of hsize counts each
  household in each period, as the do-file does.

Why it changed: the owner, 2026-11-03: "if the unique key includes month or
wave or some time component in its concatenation process, then its a
rotation panel ... if rotation panel, we need to code hhid and pid without
the time component." He ruled out a test of the traits of the people: "lets
not complicate this". This replaces the rule of 2026-09-30, which added the
period to hhid.

What you will see differently: the keys card has a PANEL block, a record
key line and the key [t]. In a rotation panel, hhid and pid hold no
quarter, and hsize keeps the values of before. In a rotation panel, the
hsize card and the relationharm card name the time column. For GEO, the
hsize card says "hsize = the people with the same approved hhid and the
same QuarterNo", and the relationharm card counts "households (hhid and
QuarterNo)". Every other survey keeps the text of before: "hsize = the
people with the same approved hhid" and "households (distinct hhid)". A
survey with saved SUR or DEM work asks the resume question one time, and a
yes keeps the approved hhid and pid.

## The card asks before it overrides a rule (hash: 6b288c83, d7534335)

What changed:

- **The card names the rule and asks.** In the card talk (`[s]`), you can
  ask for a change that the GLD contract of the variable does not allow.
  For example, you can ask for one fixed value for subnatid1. You can also
  ask for a recode of industrycat_isic when the contract asks for the
  crosswalk. Before the agent spends more requests, the card names each
  rule that stops the change in plain words. Then it asks one question: "Do
  you want to override this rule? We do not recommend it. [y/N]". With more
  than one rule, the question says "these rules". Type `y` or `yes` to
  override. `n`, `no` or Enter keeps the rule. Other text gets one more
  ask, "Please type y or n.". A second unclear answer keeps the rule.
- **Yes applies the change as you said.** The agent spends no more
  requests. The card shows one NOTES line for each overridden rule. An
  example is "override: subnatid1 is a fixed value here, although the GLD
  contract of subnatid1 does not list a fixed value." The do-file gets the
  same text as a "* Note:" line, with no name of a person. [a] stays open.
  The checks after the run, the do-file and the export all accept the
  change. The check line that repeats the crosswalk rule becomes a review
  line, so you can approve the card.
- **No keeps the rule.** The agent proposes the closest change that keeps
  the rule. Or it keeps the card and says why in one line. In the same
  message, the card does not ask about that rule again.
  NOTES then does not show your message as "set by you", because the card
  does not hold that change.
- **Some stops take no override.** These stops come before "Applying the
  change...", and no question comes for them. The first is a text that
  Stata cannot write, with a double quote, a backtick, a dollar sign or a
  line break. The second is a number that Stata stores as missing. The
  third is a plain copy of a column of another kind, for example text into
  a number. The last is a form that the app cannot run, for example a fixed
  value for lstatus. The agent gets the reason in plain words and asks you
  for a form that runs.
- **Your marked parts still pass the GLD meaning rules with no
  question**, as since 2026-10-26. Only a contract rule that still stops a
  part that you directed gets the question.
- **The record.** The card log gets two new events, `override_asked` and
  `override_answered`. On yes, the new attempt holds `override.json` with
  your answer. `acceptance.json` lists each override. A later message on
  the same card keeps the override with no new question only for the same
  value. An override covers only the rule that you answered. A new rule on
  the same value gets a new question. A later fill or second look never
  takes an override over.

Why it changed: the owner, 2026-11-03: "if i spawn an agent And the changes
I want to make for that variable card violate some kind of rule or it's not
applicable, then I think we should be able to note first during the
proposal stage that, oh, that is not possible because of this check ...
And it should be asked somewhere in the variable card, do you want to
override this rule? This is not recommended, but would you like to override
this rule? And then if you say yes, then it will continue giving the
proposal based on what you said to the agent." Before, such a change
stopped after 3 repairs with no progress. The screen did not say which rule
stopped it.

What you will see differently: in the card talk, a change that breaks a
contract rule shows the rule and the question before "Applying the
change...". After a yes, NOTES has an "override:" line, and the do-file has
the note. A change with no such rule shows no question.

## A variable with an issue keeps its card (hash: ea9f8df1)

What changed:

- **The card of the variable shows.** An error in the check or the card of
  one variable no longer stops its agent. The variable gets an unresolved
  card at its normal place. The card says "There is an issue:" and the
  message of the error. One flag line says the same before the card, and
  the "Saved work:" line names the saved folder, as before. Then the agent
  goes on with its next variable. This holds in the whole run, where the
  cards come at the end, and in a `--section` run. When that card itself
  cannot show, one line says so, and the agent goes on.
- **[s] can fix it.** [s] on that card opens the card agent with the whole
  message, so the agent can look at the problem and give a new proposal in
  the same talk.
- **The saved work stays.** An error after your decision on a card (for
  example after [a]) keeps the decision. The flag line and the "Saved
  work:" line show, and the next run uses the decision again. An error
  before a decision gives the card with the issue. The next run then
  shows the card of the saved proposal again, with no model request, and
  [a] can approve it. If the error comes back, the card with the issue shows
  again. A card with the issue that you set to missing stays as it is.
- **Whole-number weights pass the checks.** The checks now keep every
  number as a plain number. Before, a weight column of whole numbers gave a
  sum that the run could not save in the check record, so the agent
  stopped.
- A gateway error, Ctrl-C, Escape and the stop answer of the resume
  question still stop the run, as before.

Why it changed: on the owner's laptop (IND_1987_EUS), the check of the
weight stopped the SUR agent with "Validated proposal cannot be
fingerprinted as JSON". The weight card never showed, and the run went on
to the DEM agent. The owner, 2026-10-30: "it should not move to the next or
skip the variable card. it should just say there is an issue..." He chose
the card agent ([s]) as the fixer and a general fix of the checks.

What you will see differently: a weight of whole numbers gets its normal
card. Another error of one variable shows the card of that variable with
"There is an issue" and [s], and the other cards of the agent follow. A
weight that an earlier run saved after this error gets its card on the
next run.

## wba asks which sign-in to use (hash: 3c86b611)

What changed: at each launch, `wba` asks "Choose the sign-in to the
gateway: [a] App or [d] Desktop.", the same question that
harmonization-prep asks. Enter takes `WB_AUTH_METHOD` from the settings,
and Desktop when it is not set. `--sign-in app` or `--sign-in desktop`
answers with no prompt. An App answer is checked at once, and a missing
value stops the launch before any model call.

Why it changed: the owner, 2026-10-30: "i want wba to ask e what sign in
to use just like in harmonizationprep". Before, `wba` used Desktop unless a
setting said App.

What you will see differently: one question when `wba` starts.

## The harmonization checks assembled.dta only (hash: 10d86931)

What changed:

- **The plan no longer stops the harmonization.** When `assembled.dta` is in
  `Work/harmonization-prep/assembly`, the plan page shows it and the yes
  saves it, also when `assembly-plan.json` is missing or its status is not
  assembled. Before, the yes said "There is no assembled dataset to
  confirm, so nothing was saved."
- **The payload reads the file.** It no longer refuses a plan that is not
  assembled, a plan with no final saved run, a plan with another
  fingerprint, or counts that differ from the file. The checks on
  `assembled.dta` itself stay: the file must be there, and its row key must
  be unique with no missing value. The row key still comes from the plan.
  With no plan at all, the payload says that no row key is known.
- **The exported do-file follows the file.** When the plan describes
  `assembled.dta`, the do-file holds the appends and merges as before.
  When `assembly.do` or `assembled.dta` changed after the last prep run, or
  the plan is missing or not assembled, the do-file opens the saved
  `assembled.dta`. A comment gives the reason, and `report.md` says so.

Why it changed: a harmonizer who fixed the assembly by hand could not run
the harmonization, because it checked the plan. The owner, 2026-10-30:
"The harmonization should only check assembled.dta its taht simple".

What you will see differently: `harmonize` starts on any `assembled.dta`
that prep, the prep agent or your own Stata run saved. The export passes on
an edited assembly and opens the saved file.

## The harmonization runs on a plan that leaves a dataset out (hash: cc44cf15)

What changed:

- **The board asks for a review while keys are left out.** The board
  reads the duplicate rules of the plan. When the plan leaves keys out of
  a merge after the agent's rules, for example after `add_sequence`, the
  uniqueness row and the duplicates row say review, and the duplicates
  row names the dataset, the keys and the rows: "the code left out of the
  merge 10 key(s), 20 row(s), of p_labor.dta". A run where nothing is
  left out keeps its board rows.
- **The harmonization runs on a plan that leaves datasets out with no
  join.** The payload and the exported do-file accept such a plan. The
  start of the harmonization run names the datasets in one flag line, for
  example "assembled.dta leaves out 3 datasets with no join to the
  master: p_educ.dta, p_labor.dta, p_health.dta. Their variables are not
  in the data." The assembly body of the exported do-file opens with one
  comment line that names them. The plan no longer has the field
  `incomplete`. Every other check of the export stays: the plan must be
  assembled, with a final run that saved, the same plan fingerprint and
  the same dataset.
- **The do-file comments read as a harmonizer writes them.** A rule the
  code set says what it does, for example "* p_labor.dta: drop the rows
  that are exact copies." When the plan leaves keys out after the agent's
  rules, the comment says what the agent found, for example "different
  people share the key", and what the code does with the rows. A merge
  that runs as another type than its join was measured gives the reason,
  for example "It is m:1 at this step, and it was measured 1:1, because
  step 6 repeats rows of the master."
- **One flag line for each dataset with no join on the pilot screen.**
  The joins section writes "X has no join to the master: <reason>. It is
  left out." The pilot screen shows the short flag and leaves the reason
  in `unique-id-findings.md`, as at rc17. No text says any longer that a
  dataset with no join stops Stata.

Why it changed: rc18 saved `assembled.dta` when a dataset had no join,
but the harmonization still refused that plan. The check of the rc18 fix
also found that the pilot screen showed a dataset with no join twice,
that some texts still said such a dataset stops Stata, that the board
said ok while `add_sequence` keys were left out, and that some do-file
comments did not read as if a person wrote them.

What you will see differently: `harmonize` runs on a survey with a
dataset left out with no join, and its start names that dataset. The
pilot screen shows one flag line for each such dataset. The board says
review while keys are left out. The data in `assembled.dta` does not
change.

## The assembly keeps one row per master key, and a dataset with no join no longer stops it (hash: cb1e38db)

What changed:

- **Exact copies go for free.** When the best key of a dataset still has
  duplicate rows after the duplicate step (a person said no, the step did
  not run, or its rules were refused), the code drops the rows that repeat
  another row in every column. It makes no model call. An exact copy holds
  no information, so nothing is lost, and a GLD do-file does the same with
  `duplicates drop`. The duplicates table, `assembly.do` and the board say
  "The code dropped N exact copies with no model call". See **Code rules**
  and **Exact copy** in the glossary.
- **Rows that share a key and differ are left out of the merge.** A U
  dataset that still holds two or more different rows for one value of
  its join key, and that is not at a **finer level**, keeps none of those
  rows in its merge. Each row of the master stays once, and its columns
  from that dataset stay empty for those keys. This covers a module whose
  copies differ, a module that `add_sequence` numbered, and a household
  file with conflicting rows. Stata does it in section 1.3 with
  `duplicates tag` and `drop if`, and the log counts the rows. The step
  note, `assembly-plan.md`, the screen and the board name the dataset,
  the keys and the rows left out, and how to keep them: the duplicate
  step, or `set_duplicate_rules` in the prep chat. A job file with its own
  unique key (hhid pid quarter jobno) still merges 1:m. The code reads
  that key after it drops the exact copies and after the accepted
  duplicate rules, and it does not count `dup_seq`. So one exact copy, or
  one job row that the rules resolved or numbered with `add_sequence`,
  does not cost the other jobs. When two rules leave rows out of one
  dataset, the board and the reports give the sum of both. When the plan
  leaves the repeated keys out after the key agent measured the join, the
  code counts the join again on the data after the rule. The step note in
  `assembly.do` and the joins table of `assembly-plan.md` give those
  counts, and they say that the join was measured 1:m before the rule.
  See **Repeated keys left out** and **Finer level** in the glossary.
- **A dataset with no join no longer stops Stata.** Stata runs the plan
  with the datasets that join, and saves `assembled.dta`. Each dataset
  with no join is **left out with no join**, with its measured reason, on
  the screen, in `assembly-plan.md`, in a comment at the top of
  `assembly.do` and on the board: "N dataset(s) left out with no join:
  names". When no U dataset joins, Stata saves the master alone, after
  its appends and rules. The prep agent's `run_assembly_do` runs such a
  plan too.
- **The joins section shows the merge type that runs.** When an earlier
  1:m step makes a later 1:1 join run as m:1, or when repeated keys are
  left out, the line gives both types, for example "m:1, measured 1:1,
  because step 2 repeats rows of the master".
- **A rows check after the final run.** When `assembled.dta` has more rows
  than the master after its appends, the board asks for a review, and the
  screen and `assembly-plan.md` say "assembled.dta has X rows, Y more than
  the master after the appends. Step N (file) repeats rows of the master."
  It is a flag only. See **Rows check** in the glossary.
- **The uniqueness row of the board says ok when the rules resolve every
  duplicate.** The text keeps the raw count, for example "10 duplicate
  case(s), all resolved by the duplicate rules".

Why it changed: an inspection on invented surveys found that a module with
duplicate rows repeated rows of the master with no warning (372 rows for
360 person-quarters), that `add_sequence` on a module did the same while
the board said ok, and that one dataset with no join stopped the whole
assembly. The owner asked for a fix to each case. The owner's rules: a
check flags and never blocks, and the assembled dataset keeps the
master's unit unless a dataset is truly at a finer level.

What you will see differently: on those surveys, `assembled.dta` now holds
one row per master key. The board asks for a review where rows are left
out, where a dataset has no join, and where the saved dataset has more
rows than the master. Surveys with no duplicate and with every join, and
duplicates that the duplicate step resolves with `drop_exact` or
`keep_most_complete`, give the same `assembled.dta` as before. The
harmonization export still refuses a plan with a dataset left out with no
join.

## The doc agent starts with the next steps (hash: f9c44a4d)

What changed:

- When doc-review opens the doc agent, the chat first prints the **next
  steps**: "Next steps for <survey> (<n> open):" and one numbered line for
  each open step. Code makes the list from the same proposed actions and
  findings that the questions of doc-review use, so the list costs nothing.
  The list holds each open proposed action with the words of its question,
  and then each file that the screen holds for a person with no proposed
  action, with what the person must decide. A step that the disk already
  shows as settled is not on the list.
- Then the agent starts by itself. The chat sends one first message with
  no typing: the findings of the screen, the steps, and the request to go
  through the steps one at a time from the first one. The agent says what
  the step is and why, what it will do, and asks for your yes. After each
  step it goes to the next one. You can type a step number or a question
  at any time. The first message is a normal request: it shows the live
  line, it writes its token line and it counts in the session usage.
- At the year question ("a" to open the agent), and after a failed action
  or a failed filing, the list holds only that one finding.
- When nothing is open, the chat prints "Nothing is left to do for
  <survey>. You can ask about the documents." It sends nothing, so no
  request is spent.
- One step number means one thing for the whole run. A proposed action
  keeps the number that the screen showed. The next steps,
  `proposed_actions.json`, `doc_check_screen.json` and the short questions
  of the vertical screen (`File 2? (y/n):`) all use that number. Before,
  the file numbered its actions again each time it was written, so after
  an action was done, "action 2" in the chat could be another action than
  the 2 on the screen. A finding on the list takes the next free number,
  and it keeps that number. An action that comes later takes a number
  after it, for example the rename of a file that the agent converted. So
  at the year question the one step can be number 4 when the screen showed
  actions 1 to 3. The list goes in the order of the numbers.
- At the year question, after the agent, the answer "a" asks to archive
  the file. On the vertical screen this short question now has the number
  of the step that the agent showed for the file (`Archive 4? (y/n):`).
  Before, it asked `Archive 1?`, and 1 was the number of another action.
- After the chat closes, doc-review goes on as before. It asks only the
  actions that are still open.

Why: the owner said "doc check doesn't really walk me through what to do
next". The agent opened and waited, and the person had to find the first
thing to ask.

What you will see differently: the doc agent opens with a numbered list
and a first reply about the first step on the list, for one model
request. The data agent and the prep agent did not change. The model
instructions did not change: the request to go through the steps is in
the first message only.

## The evaluation counts the tokens of each request (hash: pending)

What changed:

- Each paid step of `harmonization evaluate` (prep, the run and the judge)
  gets its own **token log** for each start:
  `results/<survey>/tokens/prep-<UTC time>.jsonl`, `run-<UTC time>.jsonl` or
  `judge-<UTC time>.jsonl`. Each model request of the step adds one line
  with its input tokens, its output tokens and its cached input tokens. A
  request that gets no usage from the gateway (an error, a Ctrl-C or an
  answer with no usage block) also gets a line, with 0 tokens and the usage
  "missing". So each request counts once.
- After each step, the batch adds up the lines of its token log. batch.json
  keeps the tokens of each step, of each survey and of the whole batch, over
  all starts. A second start writes a new file, so no line counts twice.
- Prep now counts the lines of its token log as the requests that it used.
  Before, the batch counted the whole **reservation** of prep after prep ended,
  because prep writes no count of its own. So "The survey used X requests"
  and "Used X of N requests." showed far more requests than prep sent. Now
  these two lines, batch.json and summary.md give the same count for prep.
  The run also gets the requests that prep did not use.
- The reservation still decides before the start: a survey starts only when
  all its steps fit. When the batch cannot read the token log of prep, prep
  counts its whole reservation, as before, and one line says so.
- The batch compares the lines of the token log with the requests that the
  run and the judge counted. When they differ, one flag line says so, for
  example "GEO_2023_LFS: 2 requests of the run have no token count.", and
  the batch goes on. Prep counts no requests of its own, so it gets no
  compare. A start that ends with Ctrl-C gets no compare either, because a
  request that Ctrl-C cut has a line but no count in the record of the step.
  Its tokens still count.
- The line of a judged survey also gives its tokens: "GEO_2023_LFS: judged.
  The survey used 52 requests, 52,000 input tokens and 5,200 output
  tokens."
- After "Used X of N requests." a new line gives the tokens of the start:
  "Tokens: 104,000 input (41,600 of them cached) and 10,400 output." The
  input tokens include the cached input tokens, as the gateway counts them.
  When earlier starts of the batch also used tokens, one more line gives the
  tokens of all starts.
- summary.md: the Requests column now counts the requests of all the steps
  of a survey, from its token logs. Before, it counted the requests of the
  judge only. The columns Input tokens, Cached input tokens and Output
  tokens follow it, and the Total row adds them up. A new table "Tokens by
  step" gives prep, the run (the doc map, the agents and the second look)
  and the judge of the whole batch.
- review.md of each survey gets one line with the requests and the tokens of
  each step.
- The daily meter of your home folder stays as it was, with three small
  differences. The first two apply to the steps that send one document at a
  time: the document check, the dataset classification of prep, the doc
  map, the questionnaire index and the label proposals. An answer that such
  a step refuses (a refusal of the model, the content filter or the status
  "failed") now counts with its tokens, because it can use tokens. An answer
  with no usage block no longer counts as a request with 0 tokens. The third
  applies to the chat sessions with MAIFACTORY_API=chat. An answer that has
  usage and no choice now counts with its tokens before its error stops the
  session. Before, it got no line in the token log and no count in the daily
  meter.

Why: on 2026-10-29 you said "Can we also calculate the tokens for each
request religiously so we have the total tokens".

What you see differently: the token lines at the end of a start and after
each judged survey, the token columns and the table of the steps in
summary.md, the token line in review.md, and the folder `tokens` in the
results of each survey. The request counts of prep on the screen are much
lower, because they are the real requests. A flag line shows only when a
token log and a count of requests do not agree. The numbers in the examples
above are invented.

## Test the agents on surveys that your team already harmonized (hash: pending)

What changed:

- A new command tests the agents on surveys that your team already
  harmonized: `harmonization evaluate --list surveys.txt --requests N`. The
  list file has one survey folder on each line. A blank line and a line that
  starts with # do not count. A relative path is read from the folder of the
  list file. A list that Notepad saved in the Windows code page also works,
  and one line says so.
- First, a free check reads the GLD folder of each survey. It finds the
  team's do-file in Programs and prints one line for each survey. A survey
  with no team do-file is left out, and its line says why. A folder that does
  not exist gets "The folder does not exist."
- Then you type yes once to start the paid work. Enter stops, and the
  command copies nothing and pays for nothing.
- For each survey, the command does these steps:
  1. The copy. The raw master goes into `<list name>-eval/copies/<survey>`,
     with an empty GLD folder that holds only Work. The copy holds none of
     the team's files: no do-file, no harmonized dataset and no Doc file.
  2. Prep, the assembly only. Each keep rule of a merge gets the answer
     "1 3".
  3. The run of the 9 agents, with the second look. Code answers each card:
     [a], and [k] when the card refuses [a]. So a fail or unresolved result
     stays unapproved. The questionnaire question, the resume question, the
     benchmark fetch and the question to run a failed find again get yes.
     The question about Doc files that look like data exports gets no. Then
     the export writes the do-file of the approved blocks, and it starts no
     paid repair. An agent variable with no approval keeps the block of its
     last proposal as a draft.
  4. The compare, which is free. Code compares the proposed do-file with
     the team's do-file, one GLD variable at a time. Each variable gets one
     mark: same, different, proposal only, team only or no proposal.
     Comments, extra spaces and the spaces around an operator or a comma do
     not count as a difference. A tag line such as `*<_wave_> // a note` or
     `*</_wave_> -----` still opens or closes the block of its variable.
  5. The judge, which is paid. For each agent variable that is different or
     proposal only, a judge model reads the two codings as coding A and
     coding B. It does not know which coding is the team's. It reads the GLD
     definition of the variable, and the label, the value labels and the
     questions of each raw variable that a coding reads. It gets no data
     value. Code takes the comments and the paths out of each coding. Code
     also leaves out three forms of line that pick single records. The first
     compares an ID variable with a value of 4 or more characters, such as a
     household number. The second sets every part of the household or person
     key equal to a value. The third names rows by their number with `in`.
     The judge says which coding is right, and it gives a short reason, a
     cause and one general lesson. Each variable uses at most 2 requests.
- `--requests N` limits one start of the command. A survey starts only when
  all its steps fit in the requests that are left. The judge stops before it
  goes past the limit.
- A survey that stops gets one line with its reason, and the batch goes on
  with the next survey. The same command again goes on from where it
  stopped, and a judged variable is not judged again. When prep, the run or
  the judge of a survey stopped, the next start skips that survey with one
  line, so the same stop is not paid again. Add `--retry` to start that step
  again. A stop at the request limit and Ctrl-C need no `--retry`.
- At the end you see "Used X of N requests." and the paths of summary.md and
  lessons.md. When every survey of the list is judged, a new start shows the
  same lines and pays nothing.

Where the files go, in the folder `<list name>-eval` next to the list file:

- `batch.json` keeps the state and the requests of each survey.
- `results/<survey>/` holds proposed.do, the drafts, run-index.json,
  eval.json, compare.json, judge.json, review.md and the log of each step.
- `review.md` shows each variable with its mark, the verdict, the reason, the
  lesson and the two blocks. The variables where the team is right or both
  are wrong come first. It shows the team block as it is.
- `summary.md` has one row for each survey, also for a survey that stopped
  before the judge, and the totals.
- `lessons.md` lists the lessons for the agents and the notes for the team,
  by variable, with the surveys of each one. You decide what goes into a
  contract.

What is free and what is paid: the check, the copy, the compare, the summary
and the Stata checks are free. The benchmark fetch is free, and it sends only
the country code and the year. Prep (the classification and the keys), the
doc map, the agents and the judge are paid.

What stays the same: the command never writes into a real survey folder. No
agent sees the team's do-file. A normal harmonization run keeps its review at
the end and its export repair.

Why: on 2026-10-28 you said "I don't want it to have so much blockers. I want
to test how capable it is currently", and "I also need an agent who will read
the differences... the team code, the answer key, and then kind of evaluate
who got it right and who got it wrong... what lesson can we learn and input
into the contract". You also said: "propose the do file then compare the do
file then evaluate… that should be simple".

What you see differently: a new command, `harmonization evaluate`. Nothing
changes in a normal run.

## The exported do-file writes each approved block in plain Stata (hash: pending)

What changed:

- The export renders each approved block again from its approved proposal,
  in the **plain form (Stata block)**: `gen` and `replace ... if` lines on the
  GLD name, with no tempvar. An approval that you saved before the plain form
  kept its compiled block, so its do-file had tempvars. Now the do-file has
  the plain block. The saved approval does not change. The export writes no
  file into an attempt folder.
- The do-file keeps the saved block in three cases: the new render fails,
  the new block is the saved block, or the new block keeps the tempvars (for
  example a condition with more than 250 numbers). A render that fails gives
  one flag line on the screen and in report.md, and the export goes on. An
  automatic block and the placeholder of a variable with no approval keep
  their text.
- Each "* Note:" line of the saved block stays. A note that the new block
  lacks goes after the open tag, with one flag that names the variable. An
  old note line "Coded by the reviewer ..." goes, with no flag.
- export.json gives the form of each approved block, "plain" or "saved",
  with the reason of a saved block. It also gives the sha256 of the block in
  the do-file (dofile_block_sha256). block_sha256 stays the sha256 of
  rendered-block.do. report.md has a section "Plain form" with the counts
  and the flags.
- Stata checks the do-file for free, as before. When the check fails and the
  do-file holds plain blocks, the export builds the do-file again with the
  saved blocks and checks it again, before any repair. First it tries the
  saved block of the variable that Stata names. It uses at most 2 more
  checks. A plain block never starts a paid repair. One flag names each
  variable that went back to its saved block. The drafts of these checks are
  in the run folder, in saved-blocks-1 and saved-blocks-2.
- The export puts back a raw column with **helper columns (Stata block)**:
  `_raw_<name>` holds the raw column after the assembly, and `_hold_<name>`
  holds the approved column while a later block reads the raw one. They were
  the tempvars gld_export_raw_N and gld_export_hold_N. A name that the data
  holds gets a number, for example `_raw_age2`. The raw copies are dropped
  before the final keep. A repair cannot use these names.
- The comments of a block read like the comments that a harmonizer types. A
  fixed value, a copy, a recode, a code map, a formula and the universe line
  have no comment, because the code says it. The lines "* Universe: ..." and
  "* clear the rows outside the universe" are gone. A comment stays where the
  code does not give the reason, for example "* One head per household",
  "* Divide wgt by the number of periods in quarter", "* Household size:
  people with the same hhid", "* 99 is a missing code" and "* Route 1:
  Employed". The flag of a block with tempvars reads "* Kept with tempvars:
  more than 250 numbers in one condition". A placeholder reads "* Not
  harmonized: skipped" or "* Set to missing". The "* Note:" lines keep their
  words.
- Three small fixes of the plain form. A line of 77 to 80 columns stays one
  line. Before, it broke in two. The block of the year or the month of a
  date has the type check `confirm numeric variable <column>` of the
  compiled block again, so a text column stops with the same error, r(7).
  The same block clears the local `_format` at its end.

Why: you asked on 2026-10-28: "at the end, when we have the codes ready, we
would convert them all to a readable code". About the comment "a code with
no row stays missing" you said: "Avoid ai sounding comments or prose."

What you see differently: the exported do-file shows plain blocks with short
comments, also for the approvals of before. When Stata does not pass a plain
block, the screen shows a flag such as "Stata did not pass the plain form of
male, so the do-file uses the saved block of the approval." [c] on a card
shows the block of its approval, as before. A new run writes the new
comments.

## The copy count of prep has a time limit, and old texts say what the code does now (hash: pending)

What changed:

- **The copy count at the gate of harmonization-prep.** When data-check
  fails again and leaves no record that the readiness rule can read, the
  courtesy check counts two copies of one dataset itself. The count now
  runs in a separate process and gets the time that data-check left of its
  15 minutes. When that time ends, prep stops the count. The count then
  gives no stop, and one line says so: "Courtesy check: the copy count did
  not finish in the 15 minutes that prep gives data-check, so prep cannot
  tell if a dataset has two copies. The flag of the data-check record
  stays." After a data-check timeout, no time is left, so the count does
  not start. The time of a doc check that runs after data-check does not
  count. Before, the copy count had no time limit. On large data it
  hashes the files of equal size and reads the .dta files that look alike,
  so prep could wait a long time after a timeout of 15 minutes.
- **The next line of the compare page.** The line
  `Next: harmonization "<folder>"` now folds as the line "Assessment and
  reuse plan saved in <folder>" does. A folder that does not fit goes whole
  on its own line, in its quotes, so you can copy it. Before, a long folder
  path broke inside a word.
- **A test of the vertical screen.** The tests of the stop for two copies
  ran only on the long screen. One test now runs the stop and its courtesy
  line on the default vertical screen of prep.
- **Old texts.** Some texts still described stops that are flags since
  2026-10-27, or a module that is gone. They now say what the code does:
  - The fill prompt said that the runtime refuses a list of digit levels
    without every level. It now says that the runtime counts the code
    matches only at the levels in the list.
  - The rule of a data chain that the fill agent reads said "Each route
    needs chain_source data and data_steps." It now says that a route
    without them gets a flag on the card.
  - The board of harmonization-readiness said that the waiver of a changed
    file is void. The footnote now reads "[1] As of the last doc run. A
    waiver of a changed file still counts. This count does not show its
    flag."
  - The README of Codes/readiness said that a waiver voids itself when its
    file changes, that a survey is ready only with a clean record of both
    checks, and that a missing record stops prep. It now gives the two stops
    of the rule, the flags, the copy count and its time limit, and an example
    from a run on an invented survey.
  - The comments of the doc check said that a schema failure stops the
    whole batch. Such a failure sends only its own file to a person since
    2026-10-27. Other comments said that a data waiver moves a file to
    Data/Original/Archive only (it also moves a file of Data/Stata into
    Data/Stata/Archive), that a waiver counts only at the top of Doc, and
    that four places add the reply rules. Now they are correct.
  - In GLOSSARY.md, **Fill session** names the one progress rule in place of
    the repair budget, and **Formula** names the limits that Stata sets.

Why: you said on 2026-10-28 "Yes, good Lets try to do everything" about the
later list of the night. The time limit follows your rule "checks flag,
never block": a count that does not finish gives a flag, and prep goes on.

What you see differently: prep can show the new line when the copy count
runs out of time, and prep then goes on with the flag. The compare page
keeps a long folder whole on the line after "Next: harmonization". The
board of harmonization-readiness shows the new footnote. The fill agent
reads the two new sentences. No result and no card changes.

## Fifteen small fixes to the run and the second look (hash: pending)

What changed:

- **A resume between two files of one attempt.** A run that stopped after
  rendered-block.do and before checker.json now goes on with the saved
  block and writes the missing files. Before, the resume rendered the block
  again, and the second write refused other bytes, for example after a
  change of the Stata writer. A saved block that cannot be read stays a
  refusal: "The saved Stata block of this attempt (rendered-block.do) cannot
  be read, so the attempt cannot go on." A complete attempt still refuses a
  block with other bytes.
- **The end of a --section run.** A --section run and a tier 1 run now show
  the green count line of the code approvals before the list of the cards
  of an earlier run, as the whole run does. After the list, the question of
  a review comes, so you can open a code-approved card by its name. Its
  prompt is "Type a name, or press Enter to end the run: ", because no
  do-file step follows these runs. Before, these runs showed only the list,
  so a card that code approved in an earlier whole run had no line and no
  way to open it. A run with no code approval ends as before.
- **An error in the last group of a --section run.** It now gives the FAIL
  line, one dim line and an unresolved card for each open variable, and the
  run goes on to its end lines, as an error of an agent of the whole run
  does. The command then ends with exit 0, as the whole run does. The
  dim line ends "and the run goes on.", because no agent comes next.
  Before, the run stopped with "The <agent> run stopped safely before
  review was completed." and exit 1. A gateway error and Ctrl-C still stop
  the run.
- **The question of a review.** It is two lines now, each within the line
  limit of the card screen: "Would you like to review other variables,
  approved or set to missing?" and "Type a name, or press Enter to make the
  do-file: ". It was one line of 119 columns.
- **A fresh run counts the cards set to missing.** The row of an agent says
  "N set to missing" after the approved cards, for example "DEM   1 approved
  card, 1 set to missing, 4 unresolved, 1 saved find, 1 saved fill". Before,
  such a card counted nowhere.
- **One yes covers every stale agent.** When a saved payload stops loading
  during the run, a yes to the resume question now keeps the saved work of
  every later stale agent of that run too. Each later agent shows its flag
  line and the dim line "Your yes above keeps the saved DEM work too. It is
  free.", and the run asks no new question. The start log and the card log
  record the yes for each agent. The answers fresh and stop work as before:
  the next stale agent gets its own question.
- **One place for each count.** The hsize card showed the row "two sizes
  or no size" and the flag "two or more sizes in one household". The row
  counts more (the households with two sizes, with no size and with a size
  outside the bands), so the row stays, with the flag mark, and the flag
  line goes. The keys card showed the row "blank hhid" and the flag "hhid: a
  blank identifier: 2 people". The flag carries the count, the unit and the
  mark, so the flag stays, and the row goes when the flag shows. A count of
  0 keeps its row "blank hhid 0". pid has the same rule.
- **The colors of the code.** On [c], the other Stata commands of a block
  are cyan too, for example egen, bysort, local, quietly, sort and keep. A
  command after a prefix gets the color too: `capture confirm`, `quietly
  replace` and `bysort hhid: gen`. Before, only the first word of a line
  could be cyan.
- **The requests on the compare page.** The expected count now holds the
  user lens and the second look after each fill, as the ceiling does. The
  invented plan of the tests now reads "The plan expects at most 376
  requests, with the user lens and the second look after each fill. The
  ceiling is 418, because code can refuse a card or a source at run time,
  and then a find or a fill can run for it." It read "at most 270 requests"
  against 418.
- **The recreated figure.** The submit and the keep of the second look take
  the optional field `recreated`: the figure that the data can recreate
  under the ILOSTAT definition, as a share, with the way in one line. This
  is step 2 of your procedure for an ILOSTAT gap. second-look.json keeps
  it, the card shows the line "recreated: ..." after "found", and [s] gets
  it. The prompt says where the figure goes.
- **A citation of metadata.** A changed part of the second look that cites
  a metadata item now counts as cited, as for the documents of the fill.
  Before, it got the flag that it cites no question or data fact.
- **A submit after a keep.** The second look now refuses a submit or a
  repair of a variable that it kept, with "This variable already has a
  proposal or a keep.", as it refuses a keep after a keep. Before, it
  accepted the submit, and the keep reason was lost.
- **The note of a repaired implied answer.** When a repair of an
  implied-answer proposal drops the note of the implied value, code adds
  the note again. So the do-file always gets the "* Note: Coded from the
  skip pattern" line.
- **The cause of a keep for a definition.** The line "cause" now says what
  is true of the keep. With an ILOSTAT gap: "a definition or an assumption
  of ILOSTAT that our coding does not use". With a flag of the user lens and
  no ILOSTAT gap, it names "the published figures" in place of ILOSTAT. It
  adds "The do-file notes it" only when code added the note. Before, every
  such keep said "of ILOSTAT, which the second look flagged with a do-file
  note".
- **The words of the second look.** The card lines and the screen lines are
  shorter and plainer. Some examples: "changed on a second look: now matches
  ILOSTAT" (it was "second look changed this card: aligned with ILOSTAT"),
  "kept on a second look: <reason> (a real difference from ILOSTAT)", "second
  look did not finish (it used all 10 requests). The fill's coding stays.",
  "unemployment rate is 16.7 against 33.3 in ILOSTAT 2024, a gap of -16.7
  points (limit 0.3).", "total: ours and ILOSTAT 2024 are equal within 0.1%
  for the people aged 15 and older" and "LS user lens gave no answer. The
  run goes on." The do-file notes of the second look do not change.

Why: on 2026-10-28 you said "Yes, good Lets try to do everything" about the
later list, and "Avoid ai sounding comments or prose." The recreated figure
follows your procedure: "whether the existing data can recreate the
unemployment in ILO".

What you see differently: a resumed run goes on past a saved block. A
--section run after a whole run with code approvals ends with the count line
and the question of a review, and an error of its last group gives cards in
place of a stop. The question of a
review has two lines. A fresh run counts the cards set to missing. One yes
during a run covers every stale agent. The hsize and keys cards show each
count once. [c] colors more Stata commands. The compare page expects 376
requests for the invented plan of the tests. A card of the second look can
show "recreated", and its words are plainer. The tests also hold a whole run
with our unemployment at 20% against 4% in ILOSTAT, with equal totals: the
second look keeps the coding for a definition of ILOSTAT, and the card and
the do-file record the cause.

## The operations, the household fill and the head rule are plain Stata too (hash: pending)

What changed: a new execution writes the **plain form (Stata block)** for
the three kinds that still kept the compiled form with no flag after the
entry below ("Most do-file blocks are plain Stata with no temporary
names"):

- the 13 operations: date_year, date_month, pad_two_digit, pad_full,
  concatenate_padded, isic_broad_group, isco_major_group,
  divide_by_periods, band_midpoint, crosswalk, household_count,
  data_minimum and arithmetic;
- a **household fill** outside the GEO blocks, for example a fill with a
  universe or a fill that the GEO form refuses;
- the **head rule** of relationharm, after a recode, a copy, a fixed value
  or the routes.

The test suite renders 3,318 blocks that had temporary names before the
two changes of 2026-10-28. 3,078 of them get the plain form now, and 448
of these are blocks of the three kinds above: 356 blocks of an operation, 72 blocks of the head rule
and 20 blocks of a household fill. 20 blocks keep the compiled form with the
flag, and no block keeps it with no flag. The other 220 blocks come from
tests that switch the plain writer off on purpose, so they keep the
compiled form.

- An operation keeps the Stata lines of before. Only the target, the scope
  term and the names change. Each temporary name becomes a **helper column
  (Stata block)** with a name that starts with "_", for example `_code`,
  `_part1` or `_period_tag`. A name that the assembly holds already gets a
  number, for example `_hh_row2`. The last line of the block drops the
  helpers.
- A formula of the arithmetic operation keeps its text with each `cond()`.
  The head rule keeps its sex rank `cond(male == 1, 0, cond(male == 0, 1, 2))`.
- The weight of divide_by_periods counts the periods with
  `egen double _periods = total(_period_tag)`. So the compare reader knows
  every name of the block and gives no X2 flag. The compiled form gave the
  flag, because of its macro.
- A household fill and the head rule come after the line that clears the
  rows outside the universe. So a value outside the universe does not count
  for the household, as in the compiled form.
- The routes of relationharm get the readable form of the category routes,
  and the head rule comes at the end of the block.
- A block that does not fit keeps the compiled form with one flag line, as
  before. Now each fault of the plain writer gives the flag, and the run
  goes on. Before, only five kinds of fault gave the flag.
- The comment of a copy of the assembled column with the GLD name now reads
  "* age is a copy of the assembled age". Before, it read "* age is a copy
  of age".

One value changes, the same change as in the entry below. A universe that tests a
text column against "" now matches the rows where the column is blank, as
the Python executor reads it. Now this holds for the three kinds above too.
An invented example: hsize counts the people of each hhid, the universe is
`form == ""`, and 3 invented rows of one household hold form "", "a" and
"". The compiled form gives hsize no value on any row. The plain form gives
the value 3 to rows 1 and 3, as the executor does. A row where form holds
spaces only still gets no value in Stata, as in the entry below.

Why: you asked on 2026-10-26 for "a readable code, because that's really
annoying to have all the temp var in there", and "why we cannot
automatically create readable version of the code".

What you see differently: [c] on a card and the exported do-file show plain
blocks for these kinds. For example, the code lines of hsize are
`confirm new variable hsize`, `gen long _hh_row = _n`,
`bysort hhid: gen double hsize = _N if !missing(hhid)`, `sort _hh_row` and
`drop _hh_row`. An approval that you saved before keeps its saved block, so
the do-file of an earlier approval does not change. Stata gives the same
rows in both forms, except a universe test on "" or on a text of spaces
only.

## Nine small fixes from the later list of the night (hash: pending)

What changed:

- **harmonize-compare and an unreadable questionnaire.** A questionnaire
  PDF that pypdf cannot open, or that has no page, stays out of the reuse
  assessment. One flag line names it, for example "Broken.pdf of XYZ 2031
  cannot be read as a PDF, so the reuse assessment does not get it.
  Replace the file to use it." (an invented name). The line comes before
  the billable question of the assessment. When prep runs first under one
  question for prep and the assessment, the line comes after that
  question. The command goes on. Before, it stopped with "Reuse assessment
  stopped: Questionnaire PDF cannot be read". The harmonization run does
  the same since the stops of the run became flags. harmonization-prep
  does not change: its label fill still gets the error for such a PDF.
- **Two copies of one dataset after a failed data-check.** At the gate of
  harmonization-prep, the courtesy check runs data-check again when the
  data record cannot answer the readiness rule. When that run fails again
  (a log that cannot be read, a crash or a timeout), the courtesy check now
  counts two copies of one dataset in its own process. It reads the names,
  sizes, sha256 digests and headers of the data files, and the profiles of
  the .dta files that look alike. It writes nothing. When it finds a copy,
  prep stops until you decide, as it does with a data-check record of two
  copies. One line says so: "A copy count in this process found 1
  duplicate file group(s) in the data folders, so prep stops until you
  decide." The copy count is not a whole data-check run. Before, the gap was only a flag, and prep went on with both
  copies. One .dta still goes on with the flag. A data disagreement of a
  .dta and its source still clears only on your decision in data-check.
- **The promote panel.** In the readiness chat, promote_doc said "The doc
  check is settled." above the flag that the doc check ended REVIEW. When
  the last doc check did not end PROCEED, the panel now starts with "Copy
  Doc into ..." and the question is "Type yes to copy the Doc:". After
  PROCEED, the words do not change.
- **The bullets of the card talk.** The reply box of [s] painted the
  bullets and the numbers of a list bold yellow, the style of the chat
  replies. They are the blue of the card bullets now. Yellow stays the
  color of a flag. The words do not change, and the chats keep their style.
- **The keys of the compare page.** The key line lists "[m] set to
  missing" after "[k] skip", as every card does.
- **A long path on the compare page.** The line "Assessment and reuse plan
  saved in <folder>" broke a long path inside a word. A path that does not
  fit now goes whole on its own line, also when it is longer than the line,
  so you can copy it.
- **Two tests.** A test of the export check looked for "999" in a report
  that holds a random sha256, so it could fail by chance. It now takes the
  sha256 and the temporary folder out first. The test of the quote
  normalization (curly quotes, ligatures, accents, dashes, a word broken at
  the margin and a soft hyphen) is back, with the other direction: a quote
  with other words is not found.
- **Comments.** Four comments of the readiness rule described stops that
  are flags now, or said that the courtesy check reads the field
  rerun_doc. They now say what the code does.

Why: you asked on 2026-10-28 to "try to do everything" on the later list.
The questionnaire fix and the stop for two copies follow your rule "checks
flag, never block": the command goes on, and the stop that waits for your
decision stays reachable.

What you see differently: harmonize-compare shows a flag line for a broken
questionnaire PDF and goes on. Prep can stop with the new courtesy line
when data-check fails and two copies are there. The promote panel says
"settled" only after PROCEED. The [s] reply box has blue bullets. The
compare page shows [m] and keeps a long folder path whole.

## The second look after each fill: the draft results, the user lens and one more session (hash: pending)

What changed: after each fill, and before the next agent fills, the run now
checks the answers of the fill in three steps. A corrected result then
reaches the later agents.

1. Code computes the **draft result** of each variable of the agent, with no
   request (the details are below).
2. The **user lens** reads the draft results of every variable of the agent
   as an economist who uses the data and knows the country. It is one short
   request with no document: the draft results, the GLD labels, the ILOSTAT
   rows with their year, and the observed codes that the fill sent to
   missing. It flags each result of the fill that no user would believe, with
   one line of reason. It has at most 2 requests: one answer and one repair
   of a bad answer. The lens is not a list of rules for some variables. The
   prompt names no survey, no country and no variable as a special case.
3. When the lens or code flags a variable of the fill, one **second look**
   works again as a fill agent on all the flagged variables of that fill, in
   one session. Code flags a variable with no proposal, a variable with no
   value for anyone in its universe, and an lstatus or empstat result whose
   ILOSTAT gap is above the year limit. The session gets the fill opening of
   those variables, the trigger and its reason, the proposal of the fill,
   the draft result, the ILOSTAT rows with their year, the limit and the
   total check. For each variable it submits a new proposal or keeps the
   proposal of the fill (keep_proposal, with a reason of at most 300
   characters). Code computes the new shares, the new gap and the total
   check at once, and the reply gives them. It has the fill limit of its
   agent (10, or 20 for the main job and tier 1) and the stop after 3
   requests with no progress. It uses no WDI figure, and it approves nothing.

For a large ILOSTAT gap, the second look follows your procedure, in this
order. First the total: our weighted count of the people aged 15 and older
against the ILOSTAT population aged 15 and older of the same year. When the
totals differ, it keeps the coding and the card gets a flag, because the
weights or the age universe can cause the gap. Then the recreation of the
ILOSTAT figure from the data. Then the cause of each part of the gap:

- A **valid inclusion** (a group that the data and the questions identify,
  and that the fill left out, for example a missed skip route): the second
  look changes the proposal, and each changed route or mapping row cites a
  question, a page or a data fact.
- An **assumption or a definition** of ILOSTAT: the second look keeps the
  coding. Code adds one limitation to the proposal, so the card shows a flag
  and a "limit" line, and the do-file gets a "* Note:" line.

The prompt keeps the rule "Never change a mapping only to move a share
toward a published number", with the test "Would the change hold if ILOSTAT
had no row? If not, keep the proposal." A changed part that cites no
question, page or data fact gets the card flag "the second look cites no
question or data fact for this change". The flag does not refuse.

When the questionnaire skips a group because the survey assumes their
answer, the second look may give that group the implied value. It cites the
skip and the data fact. The card gets a flag, and the do-file gets a note:
when the proposal writes no new limitation, code adds one. This rule is
general. Two examples are a reading question that skips the people who
completed a school, and a search question that skips the people who wait to
start a job that they found.

The three fill rules that refused a proposal (the route rules, the
one-question rule and the question-required rule) are flags for every fill
since the check audit. The second look uses the same flags, with no code of
its own. A fault of a schema type still gets a refusal.

The run stops the lens and the second looks after 3 sessions in a row with
no answer, and at once after a gateway error. The fills and the cards go on.
A resumed run starts a second look only after a fill of that run, and
--plan-only runs nothing.

The draft results (step 1):

- Code runs each proposal of the agent again, in card order, with the drafts
  of its parents, for example weight, age and lstatus. A parent with an
  approval gives its approved column. A proposal that names a parent with
  the pin `DRAFT` gets the revision of the draft of that parent, for this
  run only. The proposal on disk does not change.
- Each draft gets its numbers: the count and the share of each code, the
  share of the people with no value in the universe of the variable, and the
  mean of a number. The universe is the GLD universe, for example the people
  with lstatus 1 for empstat, or the people aged ed_mod_age or older for
  literacy. A code with fewer than 30 people gets no count and no share. When
  the hidden codes hold fewer than 30 people, code hides one more code, so no
  total gives the count of a small code. The shares use the draft weight.
  With no weight, each person counts once, and the record says so. A text
  value is never listed.
- For lstatus, educat7, industrycat10, occup and empstat, code also computes
  the stored ILOSTAT rows of the draft. A share of a group of fewer than 30
  people has no value there, and a count table with such a row keeps no
  count. A count table also keeps no count when one of its counts and a
  count of the summary differ by 1 to 29 people, because the gap of the two
  counts gives the weight of those people. The draft holds no WDI row,
  because the second look uses no WDI figure.
- For each ILOSTAT year, code compares our weighted count of the people aged
  15 and older with the ILOSTAT population aged 15 and older of that year
  (`POP_XWAP_SEX_AGE_NB_A`, which the fetch already keeps for each year).
  The tolerance is the 0.1% of the **same total**. The count uses age and
  weight only. This is the **total check**. It shows our count only when no
  other count of the drafts differs from it by 1 to 29 people, for example
  the total of lstatus when 5 people aged 15 and older have no lstatus.
  Else it shows only "equal" or "different".
- Code finds three faults: no proposal, no value for anyone in the universe,
  and an ILOSTAT gap above the **year limit**. Only lstatus and empstat start
  the third one. A rate gap counts above 0.3 points at the survey year, plus
  1.0 point for each year of distance, up to 5 years. A count gap counts
  above 1% only at the survey year, with the same total. A gap counts also
  when code hides the figure of ours, for example in a table with an empty
  empstat code 5, as the limit flag of the card counts it. The record then
  holds no figure of ours. It says only if ours is above or below ILOSTAT.
  These variables
  start nothing: a variable that code builds, derives or counts, a minimum
  age from the data, a card with your note or your word, a decided card, and
  a variable that you stopped.
- A fault of the draft step gives one dim line, for example "LS: code could
  not compute the draft results, so this agent has no draft. The run goes
  on." The run goes on, and that agent has no draft.

The count tables of the lstatus and empstat cards change too:

- The table of rates has the column "limit". At the survey year it says 0.3.
- With an ILOSTAT row of another year, the limit flag uses the year limit,
  for example 1.3 points for a row 1 year before the survey. A count gap of
  another year gives no flag. The year line names the limit: "2023, 1 year
  before the survey. The limit is 1.3 points: 0.3 at the survey year and 1.0
  for each year of distance." Before, the flag named every rate gap above 0.3
  points and every count gap above 1% at any year of the window.
- A card that the second look changed shows the column "before", the draft
  of the fill, with the line "before: the draft of the fill, with the draft
  weight and age".

The ceilings and the plan page change by one formula: each fill adds 2
requests for the lens and one second look with the fill limit of its agent.
The whole run goes from 300 to 300 + 9 x 2 + (8 x 10 + 20) = 418 requests at
most, tier 1 from 240 to 284, and --section EDU from 30 to 42. Row 3 of the
plan page names the draft results, the lens and the second look.

Why: on 2026-10-28 you said "Yes, good Lets try to do everything" and "Ok so
all defaults, with the caveat that some of them are more general than you
made it sound. The literacy is just an example, like an agent who uses
common sense and practical information about the country, and does a check
of the fill agents responses rather than something specific to literacy."
You gave the example of an unemployment rate of 20% where ILOSTAT gives 4%:
"There first needs to be an understanding why there is a huge difference
and whether the existing data can recreate the unemployment in ILO (given
teh conditions that the counts are the same for all over 15 with the 15+
population reported by ILO). If the gap is driven by valid inclusions, then
we need to accommodate those in our harmonization. If they are based on some
assumptions or definitions, then we need to flag them."

What you see differently:

- After each fill, the run shows one line for the lens and the second look,
  for example "LS second look on lstatus", then "LS second look: 1 changed,
  0 kept", or the dim line "GEO user lens: no result to look at again". A
  fault of the draft step gives one dim line, and the run goes on.
- A card that the second look changed starts NOTES with the flag "second
  look changed this card", with the verdict of an ILOSTAT gap (for example
  "aligned with ILOSTAT"), then the lines found, cause, change, before,
  after and the total check. The line cause names the kind of cause, for
  example "a valid inclusion that the second look added". A kept card starts
  with "second look kept this card: <reason>", with a flag for an
  assumption or a definition, a total gap or no fix. A second look that did
  not finish gives one dim line, and the proposal of the fill stays.
- Each judgment call of the second look is a "limit" line on the card and a
  "* Note:" line in the do-file. No note names the second look, an agent or
  you.
- [s] on such a card gets the record of the second look and the proposal of
  the fill, so you can ask for the version of the fill back.
- The card log has one event "second_look" for each flagged variable, with
  the triggers, the outcome and the requests of the session.
- The lstatus and empstat cards show the column "limit". A card with an
  ILOSTAT row of another year shows the limit in the year line, and it flags
  fewer gaps: a rate gap within the year limit and every count gap of
  another year give no flag.
- The plan page says "at most 418 requests in all for harmonization
  sessions".

## Most do-file blocks are plain Stata with no temporary names (hash: pending)

What changed: a new execution writes the **plain form (Stata block)** of a
block. The plain form has `gen` and `replace ... if` lines on the GLD name. It
has no `tempvar` line and no name such as `` `gld_result2' ``. Seven kinds of
block get it: the fixed value, the copy, the retained column, the recode, the
crosswalk, the band imputation and the expression form of a calculation.
The test suite renders 2,961 blocks that had temporary names. 2,630 of them
(89%) get the plain form now.

- A block with a universe starts with `* Universe: <test>`. Its last code line
  is `replace <variable> = . if !(<test>)`, as in the approved category routes.
- A copy keeps the test for a blank and for each declared missing code, for
  example `gen double whours = hours if !missing(hours) & hours != 99`. A
  copy that turns a number into a text, or a text into a number, keeps the
  two branches of before (`capture confirm`, `if` and `else`), so a column of
  either type runs as before.
- A recode row tests its codes only. A declared missing code gets no test,
  and one comment line names it.
- The readable blocks of before keep each byte: the lstatus routes, the
  category routes, the number routes and the GEO blocks.
- A block that does not fit keeps the **compiled form**. Its first code line
  is one flag, for example "* This block keeps the compiled form: too many
  numbers in one test." The flag does not stop the run. The "* Note:" lines
  stay first, before the flag.
- An approval that you saved before keeps its saved block, and the export
  reads that block. So the do-file of an earlier approval does not change.
  Only a new run of a variable writes the plain form. An approval of a
  result that ran before this change keeps its compiled block. So one
  do-file can hold both forms.

One value changes. A universe that tests a text column against "" now
matches the rows where the column is blank. The approved lstatus and
category route forms read "" this way. The compiled form never matched such
a test. An invented example: whours copies hours, the universe is
`form == ""`, and 4 invented rows hold hours 40 and form "", "a", "", "a".
The compiled form gives whours no value on any row. The plain form gives a
value to rows 1 and 3, as the Python executor does. The opposite test
changes too. With the universe `form != ""` and the same 4 rows, the
compiled form gives a value to all 4 rows. The plain form gives a value
to rows 2 and 4 only, as the executor does. A list that holds "", for
example `form in ["", "a"]`, reads the "" as a blank in the same way.
A row where form holds spaces only still gets no value in Stata, because
Stata reads spaces as a value. The executor
reads them as a blank, so that row stays a known difference. A universe that
tests a value of spaces only, for example `form == "   "`, reads as a blank
too. It now matches the rows of "", and no longer the rows that hold those
spaces.

Why: you asked on 2026-10-26 for "a readable code, because that's really
annoying to have all the temp var in there", and "why we cannot
automatically create readable version of the code".

What you see differently: [c] on a card and the exported do-file show short
plain blocks for these kinds. For example, a fixed value is two lines:
`confirm new variable survname` and `gen strL survname = "LFS"`. A block that
keeps the compiled form shows the flag line first, after its notes. Stata
gives the same rows in both forms, except a universe test on "" or on a text
of spaces only.

## The stops of the harmonization run flag and go on (hash: pending)

What changed: the harmonization run stopped, refused or gave up in places
that protect no execution, no respondent data, no consent and no security.
Each such place is a flag, a question or an unresolved card now, and the
run goes on.

- An error inside one agent no longer stops the whole run. The run shows
  the FAIL line, gives each variable of that agent with no card an
  unresolved card "fill failed" with the type of the error, and goes on
  with the next agent. The card holds the type of the error and fixed
  words, never the text of the error. An agent that stops before its
  payload exists gets one dim line, and its variables stay open. In a run
  of one agent with its prerequisites, the same happens for each
  prerequisite. A gateway error, Ctrl-C and the error of the last agent of
  a one-agent run still stop the run.
- A find that fails asks at once: "Type yes to run the <agent> find again
  now (Enter skips)", with the billable line. A yes runs the find again in
  this run. Enter, another answer and the end of input give the unresolved
  cards, as before, and the next run runs the find again with no question.
  The question comes at most once for each agent in a run, and it does not
  come for a find that the yes at the start of the run already ran again.
- A saved find or a saved questionnaire extract that does not pass the
  check of this run moves into a new folder of `Work/harmonization/archive`,
  with one flag line. Nothing is deleted. The retry question then asks
  before a new paid find. Before, the run stopped and said to delete the
  file.
- A saved payload that stops loading during the run gets the resume
  question for that agent: yes keeps the saved work for free, fresh builds
  the agent again (billable), and stop stops the run with the saved work
  kept. After a stop, the do-file step does not start, and the exit code
  is 0. Before, the run stopped with the exit code 1.
- A questionnaire PDF that pypdf cannot open, or that has no page, stays
  out of the payload. The plan page marks it "cannot be read", and the run
  shows one flag line before the first find: "<file> cannot be read as a
  PDF, so no find and no fill gets it." Before, the payload build stopped
  the run. harmonization-prep does not change: its label fill still
  stops its document list for such a PDF, so its older label proposer
  does not run with no document.
- The questionnaire question keeps your yes for the same files, in
  `Work/harmonization/questionnaires_confirmed.json` (paths and sha256
  only). It asks again only when a file is new, gone or changed. The new
  answer "leave out <file name>" moves that file and its copies into the
  Archive of its Doc/Questionnaires folder, and the question shows again
  for the files that stay. A name that is taken there gets a number.
- A bad value of `GLD_ATTACH_MAX_PAGES` gives one flag line, and the run
  uses the default of 25 pages. On Windows, a refusal to reserve Ctrl-C
  for copying gives one flag line that says Ctrl-C can stop the run, and
  the command starts.
- An approved result whose new run gives another result, for example after
  a parent changed, gets a free copy of the same proposal. The card shows
  the new result with one NOTES flag, and [a] approves it with no model
  call. Before, the card was unresolved, and only a paid [s] could help.
- The reopen of a card at the end of the run is never refused. A card that
  changed opens as it is now. A saved card that does not pass the check of
  this run opens as an unresolved card with the reason and [s].
- When only the person-line part of the confirmed key of prep is not
  clear, code builds hhid from the household parts, and only pid gets the
  card "keys unclear". Before, hhid got that card too, and hsize and
  relationharm waited for hhid.
- With no confirmed key of prep, the key check of wave, panel, hhid and pid
  uses the row key of the payload and gives one review line that names the
  columns of the row key: "prep gave no confirmed key, so the key check
  uses the row key of the payload". [a] stays open. Before, the check was blocked, and [a] was refused.
- The questionnaire read of LS drops one bad item, as the find does since
  the first wave of these fixes, and one dim line counts the dropped items.
  A read whose every question is at fault keeps the repair.
- The plan page of a run and of one agent shows each flag of the readiness
  record (`readiness_assessment.json`) as one point in the block
  "readiness flags", before the one yes.

These stay, because they keep the do-file correct: the export still keeps
the do-file a draft when Stata cannot write a construction (for example
lstatus routes) and when a declared input comes later in the pinned GLD
template. The card now says both before [a], as a flag in NOTES: "Stata
cannot write these routes, so the do-file stays a draft until they change"
and "The export holds <variable>, so the do-file stays a draft", followed
by the line of the export: "approved input <later> appears after
<variable> in the pinned template; revise the proposal or template before
verification".

Why: you asked for the audit of every check that blocks you ("Stop being
so anal") and set the rules "checks flag, never block" and "Override that!
I'm already telling you what to do." The stops that stay protect a guard:
Ctrl-C, the gateway, the typed yes before a paid step, respondent data and
the files that Stata needs.

What you see differently: a run with a broken agent, a bad saved find, a
broken questionnaire PDF or a payload that stops loading goes on to the
cards. A failed find asks you once. A mailbox run no longer stops at the
questionnaire question when the files did not change. Fewer cards say
"Unresolved: approval is unavailable", for example the wave card with no
prep key and the card of a changed result. The plan page lists the
readiness flags, and the lstatus card says before [a] when the do-file will
stay a draft. Two lines are new on the screen when they apply: the flag line
of a bad saved find that moved to the archive, and the retry question of a
failed find. The exit code of a run with a broken agent is 0 or 2 now, so
the do-file step runs after the cards.

## The do-file export flags labels, a repair log gap and the file name (hash: pending)

What changed: three stops of the do-file export are flags now. The export
goes on, and a do-file that passes Stata goes to Programs.

- A label difference in the final dataset is a flag. Before, it failed the
  Stata check and started the paid repair, but the repair cannot write a
  label line. Now the check passes, and the do-file goes to Programs. The
  report lists each label that differs, for example "age: the variable
  label differs from the GLD template." No repair starts for a label.
- A gap in the request log of the repair is a flag. Before, a do-file that
  passed Stata stayed in Work. Now it goes to Programs, and the screen
  shows the gap, for example "The repair request log is incomplete. It has
  0 of 1 requests." `repair-summary.json` keeps the gap in `log_flags`. A
  log that cannot be saved still stops the repair, so no paid request goes
  unrecorded.
- Folder names that give no standard GLD file name are a flag. The
  standard name is the name of the _A_GLD folder with `_ALL.do`. Before,
  the export stopped with no draft. Now the draft goes in Work under a
  fallback name, for example `TST_2024_LFS_ALL.do`, and Stata checks it
  for free. The draft does not go to Programs, and no paid repair starts
  for it. A survey with no `Data/Stata` folder still stops the export.
- The draft in Work has the GLD file name again. Before, a loop of the
  do-file notes gave it the name of the last template block, for example
  `laborincome`, with no `.do`. Its preamble and `export.json` had that
  name too. Only the copy in Programs had the right name.
- The line about the budget of the paid repair shows only when a repair
  can start.

These stops stay: a do-file that Stata cannot run and a value that differs
from the approved result. A repair keeps the ban on file functions and the
command allow list. A do-file with an open variable stays a draft, as
before.

Why: you asked for the audit of every check that blocks you ("Stop being
so anal") and set the rule "checks flag, never block". A label difference,
a gap in the request log and a file name do not make Stata fail and do not
change a value.

What you see differently: a do-file with a label difference or a log gap
goes to Programs. The screen shows flag lines, and the report lists the
flags. A survey with unusual folder names gives a draft in Work, and the
export ends with the flag "The do-file stays in Work". Fewer exports start
the paid repair.

## The checks of a card flag and no longer refuse [a] (hash: pending)

What changed: the content checks of a card that refused [a], and the rules
that refused a fill or a find, now give a flag with a count. [a] stays open.

- These content checks give review with their count, where they gave fail:
  the stored codes that a subnatid1 or urban recode does not map, a weight
  construction that differs from the weight rule, a potential_lf or
  underemployment code that needs a blank answer, the three labor status
  checks (the age universe, the priority of employment and an unknown
  route), the household heads, the blank household ids, the household
  size, and the hhid and pid checks. A survey constant or a version that
  differs from its documented value gives review that names the
  documented value, and a value that you directed gives no line.
- The card shows one flag line for each such review, for example "no head,
  or more than one head: 3 households" or "differs from the documented
  value 2023: 4 people". The constants card and the keys card show the lines
  in NUMBERS with the name of the variable first, and the card of a version
  pair shows its line in NOTES. The card now also shows the two reviews of
  the classification card: the columns that the candidates leave out, and
  the zero codes that the result loses or changes.
- The fill accepts routes for a variable that the find marked "one
  question", a chain from the questionnaire when no document prints a skip
  rule, and a proposal that cites no question. Each one gets a flag in
  NOTES. A route or a construction that you directed gets no flag.
- A data step no longer stops the fill. A step where more than 2% of the
  people outside its condition answered shows its counts with a flag in
  LOGIC. A step with no column shows the flag "no column of a question is
  in the data". A step of a route that you directed
  shows the count with no flag. The do-file runs the same routes, because
  the do-file never reads a data step.
- One bad item no longer refuses the whole find. The check drops an
  unknown column, an unknown or repeated question id, a question with a
  page outside its document or a page that the find did not read, and a
  bad layout entry, and it keeps the rest. One dim line counts the items
  that it dropped. A shortlist entry keeps at least one column, so an entry
  with no known column still gets the repair. The questionnaire read of LS
  keeps the repair for now.
- The agent can leave `dependencies` out of a proposal. Code writes the
  list from the proposal, as the fill prompt says. A used GLD variable with
  no approved result is still refused.

These checks still refuse [a]: a code outside the list of its revision, a
reversed interval and a wage with no unit (they wait for your decision),
and the checks that keep the do-file correct, for example a value of the
wrong type or a result that differs from its proposal.

Why: you asked for the audit of every check that blocks you ("Stop being so
anal") and set the rules "checks flag, never block" and "Override that! I'm
already telling you what to do." None of these checks keeps the do-file from
running in Stata, and a count shows the same rows.

What you see differently: fewer cards say "Approval is unavailable for this
result", and [a] approves a card with a flag, for example a weight copy that
you asked for. Fewer fills and finds end as "not finished" after one rule or
one bad item. The automatic paid revision no longer starts for these
checks, because they no longer fail. The do-file gets one "Note:" line for
each flag of the fill, as for the label flags. The next run asks the resume
question once for every agent, because the output schemas changed.

## The gates before harmonization flag and go on (hash: pending)

What changed: the checks before harmonization stopped harmonization-prep,
the doc check, data-check and the chat tools for items that protect no
execution, no respondent data, no consent and no security. Each such item
is a flag now. The run goes on, and the flag says what is open.

- The readiness verdict stops harmonization-prep for two things only: no
  .dta in `Data/Stata`, and two copies of one dataset that data-check found
  (a duplicate file group or a group of possible alternate representations).
  The second stop waits for your decision. Every other open item is a flag:
  a data-check run that is not OK for another reason, a doc check that is
  not PROCEED or never ran, an unfiled document, waivers that changed after
  the last doc check, a corrupt `waivers.json`, the doc tools that did not
  load, and a run log that the run cannot read. With no data record and
  with a data log that it cannot read, the rule looks for a .dta in
  `Data/Stata` itself.
- The verdict of the chat and of harmonization-readiness writes the
  readiness record, `readiness_assessment.json`, with each flag. A later
  step can show the flags on the plan page of the harmonization run.
  "unresolved" holds only the two stops now. harmonization-prep writes
  nothing into the folder of harmonization-readiness, as before.
- harmonization-prep goes on when a check never ran, and the verdict names
  it as a flag. Before, prep said to run harmonization-readiness first and
  stopped. The courtesy check of prep runs both checks again on a record
  that is BLOCKED or REVIEW, as before. It now also runs the free
  data-check alone when the data-check record is missing, cannot be read,
  or is an old record that does not name its causes. The verdict then
  reads the new record, so two copies of one dataset still stop prep. When
  data-check fails again, the gap is a flag, and prep goes on. For a
  survey with no `Work/harmonization-readiness` folder, data-check runs
  into a temporary folder. Prep then makes that folder only for a record
  of two copies of one dataset, so a clean survey keeps every prep output
  in `Work/harmonization-prep`. A missing doc record runs nothing, because
  a doc check can need paid calls.
- A waiver still counts when its file changes later. A flag says "the file
  changed after your waiver". Before, the waiver was void, and the finding
  came back.
- data-check keeps the state OK for a source that no reader opens, such as
  a notes.csv of one line of text: the file is a flag ("no reader opens it
  as a table, so it is not converted"). It keeps the state OK for a format
  that no reader opens beside a `.dta` that reads, such as a `.missRecode`
  file. A `.dta` that disagrees with its source is a flag of the readiness
  verdict. Your decision settles it: for each source that disagrees, an
  entry in `manual_conversions.json` whose `dta_is_right_over` names that
  source, with the sha256 of that source in `source_sha256`. The state is
  then OK again, and the row says who decided. A conversion record
  settles nothing, also when the Nesstar converter wrote it, and a
  decision ends when its source changes. The report, the screen and the
  data log list the flags.
- The doc check files a document whose own year differs from the folder
  year under the folder year, and it shows the flag "the document says
  2019". A missing ReadMe is a flag, and the doc check can file the other
  documents without it. A proposed name that another file has holds only
  the files that collide. A model answer that fails the schema holds only
  its own file. Folders outside the GLD structure, an unread Doc subfolder
  and a name clash with a top-of-Doc file are flags, and no longer REVIEW
  reasons. No file is ever overwritten, and the protected ReadMe is never
  renamed.
- The chat tools ask "Are you sure you want to proceed?" where they
  refused: a place in a misplaced archive, a new `Data/Archive` or
  `Doc/Archive`, a folder that the GLD structure does not name (the doc
  check reports an extra Doc subfolder), a destination folder that does not
  exist (the tool makes it), and the copy of the settled Doc into the
  `_A_GLD` folder before the doc check says PROCEED. With no metadata
  folder, the file verbs, `write_readme`, `promote_doc`,
  `apply_proposed_action` and `run_doc_check` act after the yes, and the
  answer says that the run log did not record the change.
- In harmonization-readiness, a sign-in that does not complete (for
  example App with a missing AZURE_ value) is a flag. The run makes no
  model call, skips the model steps, and runs data-check, the conversion
  plan and the verdict. Before, the run ended with exit code 1 before the
  free data check.

Why: you asked for the audit of every check that blocks you ("Stop being
so anal") and set the rules "checks flag, never block" and "Override that!
I'm already telling you what to do." The stops that stay protect a guard:
no .dta means that Stata has no dataset to read, the typed yes protects a
paid step, the waiver store refuses a write when it is corrupt, and no file
is overwritten.

What you see differently: harmonization-prep starts where it said "NOT
READY for harmonization-prep. Nothing ran.", for example on the TUR 2021
case of a one-line notes.csv beside the .dta. The verdict says READY and
lists the flags. data-check says OK with a "Flags" list where it said
REVIEW. The doc screen says PROCEED or REVIEW with yellow flag lines where
it said BLOCKED. The chat tools show a flag and ask where they refused.
harmonization-prep still asks for its ReadMe at the gate only on an old
BLOCKED record, until the prep agent reads the new flag
(`gld-designs/night-2026-10-27/PREP-HANDOFF-B4.md`). A sign-in that did
not complete in harmonization-prep still ends prep, for the same reason.

## Fewer checks of little value, and one progress rule in place of the repair budget (hash: pending)

What changed: the harmonization run lost checks that changed no number, and
the agents lost their budget of one submission and two repairs.

- The fill, the talk of [s] and the find have no budget of submissions and
  repairs. An agent can submit and repair as often as it needs inside the
  request limit. A failed submission or repair counts as progress only when
  it leaves fewer errors, or the same number of errors at other places.
  Three requests in a row with no progress stop the session, as before, and
  the request limits do not change. The find counts every error, also above
  40. A submission that the transport refuses no longer closes its
  variable.
- One answer of the runtime names every reference fault of a submission,
  with their count, for example "3 faults: ...". So a repair that fixes one
  fault shows progress.
- Code writes the list of dependencies from the proposal. It adds each GLD
  variable that the proposal uses and drops each name that nothing uses. A
  used result with no approval is refused as before, and a derived source
  that is no GLD variable still gets the repair "change its kind to
  raw_answer".
- The runtime no longer refuses a proposal whose descriptive fields
  disagree: the substitutes of a route, the classification candidates and
  their digit levels, the zero treatment of industry_orig and the code
  alignment of a comparison. These fields never reach the do-file. The
  unknown ids that the executor or a kept rule needs are still refused.
- A revision that clears the label flag and leaves a partial proposal with
  no limitation gets the status proposed from code, and the runtime
  accepts it.
- A formula has no cap of 8 terms, 6 levels or 24 nodes. The bound of 1e15
  on a number and the rules of a multiplication or a division by 0 stay.
  The bounds of Stata itself take the place of the caps, because Stata
  refuses a large expression with r(130) "expression too long". The
  runtime refuses a formula, with a repair, when its Stata line costs more
  than Stata runs, holds more than 300 distinct numbers, or has a minimum
  or a maximum of more than 250 terms. The limits come from tests on Stata
  19 MP. An add of 800 columns runs, and the runtime refuses an add of 801
  columns. Stata writes each term of a minimum or a maximum two times. So 6
  levels of a minimum inside a maximum run, and the runtime refuses 7
  levels.
- The checker lost the finding evidence (the counts of the quotes), the
  fixed line education_completion, and seven checks that never ran because
  no caller gave their context. classification_inventory and
  original_industry_zero give review with the names or the count, and
  [a] stays open. With no saved find, classification_inventory gives no line.
  original_industry_zero also counts a zero that becomes another code, for
  example 9999, because the proposal check no longer refuses that mapping.
  A reused industry_orig card that loses or changes the zero is now built
  by code and shows to you with this review. Before, it went to its agent.
- The export keeps a stale approval when its replay gives the approved
  result. report.md lists it under "Stale approvals" with the inputs that
  changed. A replay that gives another result still keeps the block out.
- The automatic repair of the export allows every expression and egen
  function. The list of commands, the ban on the file functions and the
  check of every value stay.
- `--section` with `--plan-only` shows the page of the section with the
  plan-only prompt. A yes confirms the dataset and stops.
- The yes of the plan page writes plan.json through a new temporary name
  each time. A file that a crash left no longer stops the yes. A link at the
  temporary name is still refused.
- The talk of [s] offers write_readme also when the survey has no
  readiness metadata folder. The change record then goes to
  Work/harmonization.
- The dead word rule of the stored comparison is gone: compare_card, its
  prompt and the word lists. Nothing called them. The token question of a
  comparison in [s] stays.

Why: the owner asked for this audit on 2026-10-26: "I really think we have
a lot of checkers that don't make sense. And it just prevents us from being
efficient... Stop being so anal." His rule is "checks flag, never block".
The checks that protect the execution, the respondent data, the consent to
a paid step and the security stay.

What you see differently: fewer cards end as "not finished" after one bad
repair. A card of industrycat_isic, occup_isco or industry_orig no longer
refuses [a] for a missing candidate or a lost zero. The export publishes a
do-file that has a stale approval. `--section GEO --plan-only` works. The
next run asks the resume question once for the agents of the number
variables, because their output schemas changed (a formula has no cap of
terms now). A formula of more than 8 terms passes, and a formula that Stata
cannot run gets a repair that names the bound of Stata.

## Five gates before harmonization stop less (hash: pending)

What changed: five rules of harmonization-readiness, data-check, the doc
check and harmonization-prep stopped correct work and protected nothing.
They are gone or changed.

- A waiver on a document counts at every place where the doc check reads
  the document. The doc check also reads a file in `Doc/Questionnaires` or
  `Doc/Technical` whose name does not follow the naming convention. A
  waiver on such a file now counts in the doc check, the readiness verdict,
  the board of harmonization-readiness and the year question of the doc
  screen. The year question now asks about such a file too, and its archive
  answer moves the file to the Archive of its own folder. A waiver on a
  file that the doc check does not read changes nothing, as before, and
  the verdict says why. One file of each name is read: the top of `Doc`
  first, then `Doc/Questionnaires`, then `Doc/Technical`.
- The doc check runs again also when no `live_config.yaml` is in the docs
  folder. Only a live doc-review run wrote that file, so prep's courtesy
  check, `run_doc_check` in the chat and the checks again after an agent
  did not run. They now write the file from the classifier defaults: live
  mode, the committed prompt, the answer cache of the docs folder and the
  gateway model of your settings. Cached answers stay free. A paid call
  still asks for your typed yes first.
- A source whose name holds crosswalk, lookup, codelist, code_list or
  helper is converted like any other source. The converter left such a
  file out, data-check still counted it as a conversion needed, and only
  `--force` passed prep. The likely_helper field of `data_check.json` is
  gone too, because it came from the same list of words.
- data-check and the converter run on a survey with no `*_A_GLD` folder
  when `--metadata-dir` names the place of the reports. Both read only the
  `_M` folder. harmonization-readiness always gives `--metadata-dir`.
  Without it, the run still stops, and the line now says to give
  `--metadata-dir`.
- `waive` on a data file in `Data/Stata` moves the file to
  `Data/Stata/Archive` with your reason, after one typed yes, the same as a
  file in `Data/Original`. The file is never deleted, a name that is taken
  gets a number, and the verdict and the data-check report name the file
  with your reason. A data file in another place, for example in the
  harmonized folder, gets one line that says where the waive tool works.

Why: you asked for the audit of every check that blocks you ("Stop being
so anal") and set the rules: "checks flag, never block" and "Override
that! I'm already telling you what to do." None of these five rules
protected the execution, the respondent data, the consent to a paid step
or the security. The rule of the helper words was also against your rule
of 2026-10-08 against word rules.

What you see differently: the chat no longer says "waiver recorded" for a
document in `Doc/Technical` while the verdict ignores it. The line "The doc
check could not run again: live_config.yaml is not in the docs folder"
never comes, and prep decides on a fresh doc record. A lookup table gets
the convert question, and the step "A helper table that the converter
skips passes only with --force for now." is gone. A survey with no
harmonized folder gets a data-check report. `waive` on a file in
`Data/Stata` asks the yes and moves the file, where it answered "Nothing
was waived". The steps of the readiness verdict and the chat say
`Data/Original or Data/Stata`, and the document step says "waive a
document that needs a person".

## The checks skip the parts that you directed, and your caveats go in the do-file (hash: pending)

What changed: when you tell the card agent how to code a part, code now
codes that part as you say, and no check stops it or flags it. Only a
value that the do-file cannot store (for example a text in a number
variable) stops it, and then the agent asks you how to write the value.

- The checks skip such a part: a target outside the codes, the range or
  the pattern, a code that the question does not print, the rule of exact
  ages, the most detailed classification, the subnatid1 rule "code - name",
  the limit of the people who answered a data step anyway, a recode that
  keeps the codes with no row, the label flag, and the counts of the
  values outside the GLD domain and of the unmapped codes. The other parts
  keep every check. In a proposal with such a part, the label flag of
  another code says "The agent mapped" and does not start with "Applied at
  your request".
- The content checks, for example the check of the household heads, do
  not count the rows that a part of yours made. Some checks count a blank
  row as a fault. Such a check keeps the result of the same values with
  no part of yours. So a part that you directed never makes a check result
  worse.
- LOGIC shows the dim words "set by you" at the end of each row, route or
  construction line that you directed. They are no flag and give no count.
- In NUMBERS, the values outside the GLD codes that a part of yours made
  have their own row, "Other values (set by you)", with no flag. The table
  still adds up to the people asked. The line "Unexpected <variable>
  values" counts only the other values outside the codes, and it does not
  show when there are none.
- The do-file names no person. A part that you directed gets no line in
  the do-file. The placeholder of a variable that you set to missing says
  "* Export placeholder: set to missing." and no longer says "by the
  reviewer". The saved decisions keep their words, so the decisions of
  before still export. The label flag of a change that you asked for
  keeps "Applied at your request." on the card, but its "Note:" line in
  the do-file does not have these words.
- The agent writes the caveats that you ask for as notes in the do-file.
  In the talk of [s], ask in any words to add, change or remove a comment,
  a caveat or a note. The agent writes it with your meaning, close to your
  words. One green line confirms it, for example "The do-file gets this
  note: <note>". The card shows each note in NOTES as "do-file note:
  <note>" before your decision. The do-file block of the variable gets one
  "* Note: <note>" line for each note: after the open tag of an approved
  block, also of a card that code computed, and after the placeholder line
  of a variable that is set to missing, skipped or has no proposal. A
  reopened card and a new attempt keep the notes of the variable.
- Your decision keeps the notes that the card shows: an approval, a skip
  and a decision to set to missing. The do-file gets the notes of the
  decision. So a note that you change later reaches the do-file only when
  you decide again on the card. If you end the input on a card that you
  opened again, the decision of before stays with its notes, and one dim
  line says so. If the notes of a variable differ from the notes of its
  decision, report.md of the export lists the variable.
- Each limitation of the agent still gets one "Note:" line before the code
  of the block. Each line folds at 80 columns, the text is safe for Stata,
  and no text is cut. A block with no limitation keeps its bytes, and the
  saved blocks of approvals never change. The export pins the notes, so a
  note that changes after an export fails the check of that export.
- [s] opens the talk on a card that code computed, for example the count
  of hsize, and on a card whose proposal reads a parent with no approval.
  [s] on a local-failure card starts the agent at once on the failure.
- The card log records an approval of a reused card by code as the event
  code_approval of code. It was an approval of the person.
- A note of a fill counts as your word: it gets no requirement of
  questionnaire evidence and no route classification rule, and its label
  flags read "Applied at your request". A mark of the note names the date
  of the note.
- Fixes of the talk and the notes: after a stop that the session cannot
  undo, the new session keeps the earlier messages and their numbers; the
  reason of an earlier message no longer shows with a later change; a
  comparison that you decline shows no status line; and a retry note has
  no length limit.

Why: you said "Don't add a check on what I'm saying. I'm responsible for
harmonization, not you." By your instruction "use your best judgment", a
part that you directed gets no count and no flag. On the do-file you said
"don't do that coded by the reviewer instructions on a card, please...
Not say or log that it was done by me... Let's say we have a missing
variable. I want to add it a caveat in the do file as a note."

What you see differently: no flag and no flag count for the parts that you
directed, "set by you" in LOGIC, the row "Other values (set by you)" in
NUMBERS, your caveats as "* Note:" lines in the do-file and as "do-file
note" lines in NOTES, no person named in the do-file, and [s] on more
cards.

## The card agent works in one session and puts your word first (hash: pending)

What changed: [s] on a card opens one session. The agent reads,
calculates, answers and changes the card in the same turn. For each step it
prints a short dim line under the label "agent", for example "Reading Labor
Form.pdf, page 1" or "Running a cross-tab of Region by Urban_Rural". When
the runtime accepts a change, the talk shows the words of the agent, then
"Applying the change...", and the card comes back with its keys. A message
has no length limit. Each message gets its 10 requests again, and the agent
can submit and repair as often as it needs inside them. Three requests in a
row with no progress stop the message, as before. On an unresolved card,
[s] starts at once with no typed message, and the agent proposes a
construction that runs. A talk on a card that waits for a parent can change
the card, and the check of the parent decides. The prompts and the 51 GLD
contracts now put your instruction first. When the only source of a
variable differs from the GLD definition, the fill and the card agent use
it and write the difference as a limitation, which the card shows as a
flag. The agent marks each part that you directed with the number of your
message. Code checks only that the number names a message of the talk,
and a fill with no note cannot mark its own parts.

Why: you asked for a card agent that works like Claude Code ("When I have
a variable card agent, should be something like you"), and your coding
comes first ("I'm responsible for harmonization, not you"). On the best
source: "Let's just have a flag saying that includes bonuses in the
proposal rather than having no proposal at all."

What you see differently: [s] has no question step before a change, and no
"Revised ... proposal received" line. The line "A message holds at most
4,000 characters." never comes. The next run asks the resume question
once, because the GLD contracts changed, and yes keeps every decided card.
This change did not make the checks, the card or the do-file read the mark
of a part. The entry above makes the checks skip such a part and writes the
do-file notes.

## From harmonize-compare to the harmonization run (hash: pending)

What changed: harmonize-compare now leads to the harmonization run of the
new survey, with one question at each step.

- After the paid comparison, the **run page** of the new survey shows. It
  is the plan page of the whole run with a new block about the reuse plan:
  how many variables code copies (with every name), how many go to Fill
  only, to Find and Fill, to Fill with a new source column, or have no
  source, and how many code builds. It gives the requests that the plan
  expects and the ceiling of 300, and the questions that can still come
  after your yes. Then it asks "Do you want to begin harmonization of
  <survey>?". A yes starts the whole run at once. Other text opens the
  planning agent. Enter stops, and one line says how to start later. No
  run page shows after --local, after Enter at the assessment question or
  after an error. A survey with a saved run shows the resume page as
  before. The command `harmonization "<survey>"` shows the same reuse
  block.
- When the new survey has no assembled dataset, harmonization-prep runs
  first, in one go: the profile with the variable labels, the
  classification, the duplicates, the ID key and the assembly. The one
  question of the paid comparison covers the prep and the assessment.
  Before that question, one point says what the label step sends: the
  name, the current label and up to 40 distinct observed values of each
  variable that needs a label. Prep says the same in its own consent
  text. Prep can still ask its own questions about the data. The
  comparison goes on only when the assembled dataset exists. With --local,
  no prep runs, and one line names the prep command.
- The sign-in question comes at most once in the whole flow. The prep, the
  assessment, the planning agent and the run use the first answer.
- A reused variable that passes every check gets a **code approval**: no
  card shows for it, and code saves its approval at its place in the card
  pass. The checks: the fidelity gate passed, the card has no flag, no new
  source names it, the checker status is pass, and its stored benchmark
  rows have no year flag and no gap over 10 points. Every other reused card
  shows as a normal card. At the end of the run, one green line counts the
  code approvals and names the reference survey. A name at the last
  question opens such a card with all its keys, and your decision replaces
  the code approval. When a parent changes, the card runs again: the same
  numbers keep the approval, and other numbers show the card to you. A
  --section run shows every card.
- A new opportunity or a better source that the assessment finds for a
  variable sends it to Fill with the new column among its sources. Such a
  variable never gets a code copy. When prep did not assemble the column,
  the run flags it and Find looks for the source.
- A find that failed in an earlier run now runs again with no question.
  The yes at the start of the run covers it, and one line says so.

Why: the owner asked on 2026-10-26 that "running harmonized compare should
give me like options to progress to create a harmonization code for the
target survey". He decided that reused variables are "approved in the end"
with "an option to just inspect", that a failed find runs again under the
one yes, that prep runs first in one go with "no need to label the
categories", and that --local shows no run page.

What you see differently: one question at the end of harmonize-compare
starts the run. The cards of the reused variables that passed every check
do not show, and one count line names them at the end. No retry question
comes at the start of a run.

## The card screen: the key [m], the end of the run and a clearer layout (hash: pending)

What changed: five things on the screen of a harmonization run.

- Every card that shows [k] now shows [m] "set to missing" after it. The
  keys come in the order [a] approve, [s] spawn agent, [k] skip, [m] set to
  missing, [c] show the harmonization code. [m] means that the variable is
  missing in this survey. It makes no model call and asks no other
  question. The decision is **set to missing**: it is final like an
  approval, and the counts, the resume and the card log treat it as
  decided. A later card that reads the variable runs with a blank column.
  The do-file writes the variable as missing, with the comment "set to
  missing by the reviewer".
- After the last card, each card with a result that you skipped in this
  run shows again, in run order, with all its keys. One line gives the
  count, and one bullet names each skipped variable with its short reason.
  A card that you skip again stays skipped, and the do-file leaves it
  empty. An unresolved card that you skipped counts as unresolved, as
  before, so it does not show again. Type its name at the question to
  open it.
- Then a BENCHMARKS table lists the stored published figures of the
  approved variables, beside ours and the gap. It uses only stored
  figures: no lookup and no network call. One line says so when the
  approved weight or age is missing.
- Then the run asks: "Would you like to review other variables, approved
  or set to missing? Type a name, or press Enter to make the do-file:". A
  name opens the card of that variable with its keys, and the new decision
  replaces the old one. A later card that reads the variable runs again:
  an approval with the same numbers stays, and another card shows again
  for your decision. Enter goes on to the do-file, as before. A run with
  no keyboard answers with Enter.
- The question also opens the card of a variable that code computes from
  its parent (educat5, educat4, industrycat4 and occup_skill), when it is
  approved or set to missing. Before, the name gave one line that sent you
  to the parent, so an approval of such a card could not change. The old
  decision record moves to the folder `replaced` beside the new one, and
  the card log still shows it.

The layout of the cards changed too. NOTES gives one bullet for each
note, with its tag word (needed, limit, basis) in blue and one blank line
between two notes. LOGIC gives each route a block: the number and the
result first, in bold, then one bullet for each "or" alternative, "then"
for a follow-up question, and one sub bullet for each answer of a list. A
long line wraps under its first letter, and a blank line comes before the
thin rule of each block. The plain screen has the same layout with no
color.

No card text ends with "..." now. A long card title wraps inside its box,
under the first variable name. A long code label, column name, value or
basis wraps inside its column of the table, and the next line starts under
the label after the code. This covers the recode tables, the MAP rows, the
NUMBERS labels, the constants card and the keys card.

Why: the owner asked for it on 2026-10-26: "a s k c and m for missing",
"all skipped will be reviewed again in the end", "if I approve the
harmonization, then I realize I made a mistake. Can't I go back to it?",
and "I want the outputs in the screen to have some white space ... use
bullet points or whatever". The rule of no "..." is his from 2026-10-08:
"we don't like trunctation.... dont put ...".

What you see differently: a fifth key on every card, the review of the
skipped cards, the table and the question after the last card, the count
"N set to missing" in the summary line when N is above 0, the new NOTES
and LOGIC layout, and whole text in place of "..." on the cards.

## The harmonize-compare page has white space, bullets and colors (hash: pending)

What changed: the page of `harmonize-compare`, with or without `--local`,
keeps its words, its order and its numbers. Only the layout changed.

- One blank line goes between two blocks, and between two items of a list
  when one of the two takes more than one line. A table of one-line rows
  stays together. The page never prints two blank lines in a row.
- Each line of the answer, each sentence of the recommendation and each
  shared setup finding is a bullet ("•" on a modern console, "∙" on the
  older Windows console, "*" in the plain form).
- A point under a point gets a dash. The reason under a table row, the
  kept inputs of a lost source, the outcome of a new source column and the
  second sentence of a check flag are such points. A new opportunity keeps
  its flag mark in place of the dash.
- In the block "shared input changed", the column name is bold, the change
  is a bullet beside it, and the sentence about the helper users is a dim
  point under it.
- A wrapped line starts under the first letter of its text, never at the
  left edge.
- The first word of a line shows its kind in color: "changed" and "check"
  are yellow, "kept" is green, and "Next" is blue. A new source column is
  bold, and the source of its label and the saved folder are dim. The page
  adds no new color.
- The plain form (a pipe, a log, `GLD_PLAIN=1`, `GLD_THEME=plain`) has the
  same lines and the same blank lines, with "*" for the bullet and no
  color code.

Why: the owner asked for it on 2026-10-26: "I want the outputs in the
screen to have some white space. And, you know, if possible, try to add
some colors so that we can distinguish. Easier for us to distinguish and
use bullet points or whatever."

What you see differently: the same facts, with more space between them.
Each fact of a row or a flag is on its own line with a bullet or a dash, so
a long page is easier to scan. The consent screen before the paid
assessment did not change.

## The whole run fills every agent first and shows all cards at the end (hash: pending)

What changed: the whole run (`harmonization "<survey>"` with no
`--section` and no `--tier`) still has its 9 agents and their 9 separate
finds and fills, in the same order. But no card shows between the agents
now. The finds and the fills of the 9 agents run one after the other, and
then all the cards come, in the order of before: agent by agent, and each
**automatic variable** after its parent.

- A later agent works from the open variables of the earlier agents where
  it worked from their approvals. Its payload lists them as **deferred
  dependencies**, so its fill may name such a variable (for example
  lstatus for the main job agent). Code binds that name to the approved
  result when the card shows. Tier 1 used the same rule for its second
  fill. An approval from an earlier run still counts as an approval.
- An earlier variable with no proposal yet (a "no source" card, a failed
  find or fill, an unclear key, a stop) is a deferred dependency too. So
  when [s] on its card gives it an approval, the later cards use that
  approval, as before. An earlier variable whose card waits for its own
  parent is no deferred dependency, and its later dependents wait with no
  model call.
- When an earlier variable gets [k] (or has no approval for another
  reason), a later card that holds no proposal (for example "no source")
  waits for it, with the same card as before the cards came at the end.
- Each card makes its numbers, its checks and its benchmark comparison at
  the moment it shows, with the approvals of the cards before it. So when
  your decision on a card changes a result (for example a change through
  [s], or the approval of another version), every later card that uses it
  shows the numbers of your decision. Its record names the approval that it
  used, so the stale count of the summary stays right. A construction that
  does not run on the approved parent gets the card of a local failure,
  and [s] starts a new fill only after the usual "(billable)" key.
- A stop in the middle (a gateway error or Ctrl-C) resumes at the agent
  where it stopped. The saved finds and fills are not paid again. A fill
  that reaches its request limit does not stop the run, as before: each
  variable that it left open gets its card. A resumed run whose fills are
  all done goes straight to the first card with no decision, and its plan
  page counts no request for those fills.
- A yes at the resume question keeps a decided card whose proposal names a
  deferred dependency. The kept card gets the pin of the kept approval of
  that parent, with no model request.
- `--section` runs and `--tier 1` runs do not change.

Why: the owner asked for it on 2026-10-26: "So like all section agents
would just run all at once rather than stopping. So I just have it all in
one go rather than just waiting for each section to give me the
proposals." and "It's not one find for all variables. It's just that you
have still the 9 agents, like the 9 separate find and fill sessions ...
And then all the proposals, all the variable cards would just happen in
the end." To the risk that a later card shows the numbers of an old
parent: "I think 2 is the relevant one. The stale benchmarks need to be
updated".

What you will see: one dim line before the first agent, "The 9 agents run
one after the other, with no stop between them. All cards come after the
last agent.", and one dim line before the first card, "The 9 agents are
done. The cards follow in agent order." Row 5 of the plan page says "show
all cards at the end", and row 3 has the dim line "the agents run one
after the other, with no stop; all cards come after the last agent". A
later fill can spend requests on a variable whose parent you then skip:
its card then waits for that parent.

## The compare page shows a shared change once and labels each new column (hash: pending)

What changed: three things on the harmonize-compare page.

- A change of a raw variable shows once. When a GLD variable reads the
  changed column only as a **helper input** (for example in an age limit),
  the variable stays in its group and gets no review for that change. A
  new block "shared input changed" at the top names the change once, with
  the variable whose **main source** it is and the variables that use it
  only as a helper. The answer line counts those variables as reusable.
  `report.md` has the same list (section 2b), and the paid assessment gets
  the change once. A test that leaves a row missing counts as a helper only
  when no later line of the block can write a value into the missing rows.
- Each new source column shows its label. A **free label** comes from the
  data, the label review of prep or a codebook, with no model call. After
  the paid assessment, each column also shows the question text that the
  agent read, the outcome in plain words, the GLD variables that it may
  code, and a flag for a new opportunity. A variable that a new opportunity
  names goes to Find and Fill, also when the agent found no usable source
  for it. With `--local`, the list says that the pairing needs the agent.
- A do-file that this system wrote reads correctly. Its temporary names
  (`gld_scope1`, `gld_result2`) no longer give the check "The block has
  names that the reader cannot place".

Why it changed: on the TUR 2020 to TUR 2021 page, the change of the age
column put 24 variables under "changed content", and the answer said that
only 1 of 38 variables could be reused. The owner: "age is just not the
important variable here". The 21 new columns of TUR 2021 showed "no label",
so nobody could see if one could code a GLD variable.

What you will see differently: for example `YAS (age)  the mean moved
from 43.69 to 35.48 (SMD 0.405)`, then `23 variables use it only as a
helper ...`. Under age: `changed: the mean moved from 43.69 to 35.48 (SMD
0.405)`, with no repeat of the column name. After the paid assessment:
`CALISMA_ISTEK  "Do you want to work?" (questionnaire, page 9)` and
`⚑ new opportunity: may code potential_lf, which TUR 2020 left missing`.
These examples come from the approved mockup.

## The DATA block shows each dataset again, and a semicolon CSV reads (hash: pending)

What changed: two things.

- The DATA block of harmonization-readiness shows the table of the datasets
  again. Each dataset has one row with its formats, its **equivalence** and
  an issue number. The numbered notes under the table say each duplicate,
  each file to convert, each disagreement, each file that could not be
  checked and each possible alternate. The lines of counts (datasets,
  duplicates, to convert and the others) and the "file / finding" table are
  gone. The long screen (`GLD_SCREEN=long`) keeps its form. A lone file
  that the check opens and cannot read now gets the row `not read` and a
  note there too.
- A CSV with semicolons between the columns now reads as a table. A CSV
  with commas reads exactly as before. A semicolon file that writes `1,5`
  for one and a half (a **decimal comma**) reads its numbers that way, and
  the conversion to Stata uses the same semicolon and decimal comma. When a
  file has numbers with a comma and numbers with a point, the check reads
  those columns as text and flags them in a note. It never refuses the
  file. The chat tools and the calculation tool read the file the same way.

Why it changed: the short DATA block said only counts, so it did not show
that a dataset was there and that its formats agree. The owner asked for
the table of before. A CSV with semicolons was not a table to the check,
so it could not be compared or converted correctly.

What you will see differently: under DATA, a table such as
`income  .dta, .csv  .dta, .csv`, then notes such as `[1] No .dta in
Data/Stata. Conversion needed for notes.csv.` A file that is still not a
table gets a note in plain words: "notes.csv is not a table. Its first line
does not split into columns at a comma, a semicolon or a tab." Its row
says `not read`. A semicolon CSV beside its `.dta` now shows `.dta, .csv`
when the two agree.

## A reply puts the facts of a file under the file (hash: pending)

What changed: the shared block of reply rules
(`Codes/readiness/reply-rules.md`) has a new rule 3. Sometimes two or more
facts belong to one file, variable, survey or other item. Then the agent
gives the item as a bullet and puts its facts as bullets under it. A blank
line goes between two items. An item with one fact keeps one line. The later
rules move down by one number. In the reply box, a nested bullet has the
mark "-" under the "•" of its item. The box puts a blank line beside an item
that has nested bullets. A bullet one level further down has "•" again. On the plain
screen, a nested bullet keeps its indent and takes the mark of the box, and
its folded line continues under its text. A flat list, a numbered list, a
table and a code block show as before.

Why: the owner, 2026-10-26, about a readiness reply on three codebooks:
"it's not very obvious here that the second and third bullet points are
related to Turk 2021 LFS codebook microdata, that PDF". He chose the first
of two mockups.

What you will see: each file of a reply as one bullet with its facts
indented under it, for example:

```
 • TUR_2021_LFS_Codebook-Microdata.pdf
    - 25 pages in English.
    - Its variable codebook is on pages 12-21.

 • TUR_2021_LFS_Codebook-Microdata-2.pdf
    - 10 pages in English.
```

## The lstatus, educat7 and empstat cards compare people, not only percents (hash: pending)

What changed: the stored comparison of three cards now starts with a
**count table** from ILOSTAT.

- The table shows the total first, then one row for each category. Each row
  has ours, the ILOSTAT value, the gap in people and the gap in percent of
  the ILOSTAT value. Ours is the weighted count of the card's result, with
  the approved weight and the approved age. ILOSTAT publishes thousands, so
  the card multiplies by 1,000 and rounds to whole people.
- `lstatus` (aged 15+) shows the employed, the unemployed and the people
  outside the labor force. The ILOSTAT side comes from four count series:
  the employed, the unemployed, the labor force and the working-age
  population. They replace the three rate series of before. The three rates
  under the table now come from these counts.
- `educat7` (aged 25+) shows five rows of ISCED-11 levels: less than primary
  (X, 0), primary or lower secondary (1-2), upper secondary (3),
  post-secondary or short tertiary (4-5) and bachelor or more (6-8). A level
  that ILOSTAT does not publish counts as 0. Level 9 (not stated) gets its own
  row when ILOSTAT gives it. One flag line says that educat7 7 also holds an
  incomplete university.
- `empstat` (the employed aged 15+) shows the five codes with their ICSE-93
  groups. The shares of the employed come from the counts.
- One line says if the total is the **same total** (within 0.1%). Then a gap
  in a row is a difference of definition or coding. With a different total,
  the line says to compare the shares, not the counts.
- For `lstatus` and `empstat`, one flag line names each share with a gap
  above 0.3 points, and, with a same total, each count row with a gap above
  1%. The check uses the gap before it is rounded, so a gap of 0.34 points
  flags and the line says "0.34 points".
- Every line fits 99 columns on the colored screen too, for a country of any
  size. For this, the column "ours" of the `educat7` and `empstat` tables is
  1 column narrower than in the approved mockups. A table of a large country
  first takes the space between its columns. When the whole numbers still do
  not fit, the table shows the counts in thousands of people, or in
  millions, and one line says so. The gap in percent always comes from the
  whole counts. A gap of 1,000% or more shows as ">+999%".
- A different total below 1% shows the decimals that put it above the 0.1%
  limit, for example "0.1001%", not "0.10%".
- A row of fewer than 30 people shows "-", and one line names it. People
  with a blank result get their own row ("no lstatus"), which is not in the
  total.
- The row "no empstat" counts only the employed people (lstatus 1 in the
  approved `lstatus`) with a blank empstat, because empstat is blank for
  every person who is not employed. With no approved `lstatus`, the card
  shows no such row. When one of the four `lstatus` count series has no
  value or failed, the card shows no count table, but it still shows each
  ILOSTAT rate whose two counts it holds.
- The WDI tables do not change. They stay percents, below the count table.
- A long flag line wraps under its first letter, also on the plain screen.
  Each wrapped line starts 2 columns in.
- The benchmark fetch sends 2 more requests (7 requests for the stored
  series in place of 5).

Why: the owner asked on 2026-10-25: "So can we pull the counts instead of
the percent", "Even for education, can we disaggregate the one from ILO,
the typology for education?" and the scope "lstatus, educat7, empstat". He
approved the mockups of the lstatus and the education tables.

What you will see: on a new fetch, the three cards show the count table
first. A `benchmarks.json` from before this change has no counts. The cards
then show the tables of before (the rates and the shares of that file), and
one line says: "no count table: benchmarks.json is from before the counts.
The next run asks the fetch question again." The next run asks the free
benchmark fetch question, and a yes fetches the counts.

## The chats have a message box with the keys of Claude Code (hash: pending)

What changed: in every chat on a terminal, you type the message in a box,
as in Claude Code. This includes the readiness, prep, plan and doc-check
chats, wba and the [s] talk of a card.

- The box is a frame across the window. It is one line high at the start
  and grows as you type or paste. A long line wraps inside it. The first
  line starts with `> `.
- The empty box shows a grey placeholder. In [s] it is "Ask the agent about
  this card, or press Enter to end the talk". Each chat has its own short
  text.
- One grey line under the box names the main keys:
  `Enter sends   Shift+Enter new line   Esc Esc clears   Up earlier messages`.
  Outside Windows Terminal, the line names Ctrl+J in place of Shift+Enter.
  The hint line of the chat banner and of the [s] talk is gone.
- Enter sends the message. The box then goes away, and the message shows
  above as `you  <text>`. While the agent works, the box is hidden, and the
  live line shows, as before.
- The keys are the keys of Claude Code. Shift+Enter (Windows Terminal),
  Ctrl+J, Esc+Enter, or a backslash then Enter starts a new line. Esc Esc
  clears the message and keeps it in the history, so Up gives it back.
  Ctrl+R searches the earlier messages. Shift with the arrows, Home or End
  selects text (Fn+Shift+Left is Shift+Home on many laptops). The editing
  keys are Ctrl+A, Ctrl+E, Home, End, Ctrl+K, Ctrl+U, Ctrl+W,
  Ctrl+Backspace, Ctrl+Y, Alt+B, Alt+F, Alt+D, Ctrl+Left, Ctrl+Right, and
  Ctrl+_ for undo. Ctrl+L draws the box again. The table of
  `docs/setup-guide.md` gives each key.
- Two keys work in a new way. Ctrl+C clears the message (and keeps it in the
  history). In an empty box it does nothing. Before, Ctrl+C at the question
  ended the chat or stopped the run. Type `exit` or press Ctrl+D in an empty
  box to leave a chat. Ctrl-Break still stops a run on Windows, and Ctrl-C
  while the agent works still stops it. On Windows, Ctrl+Z now undoes. Before,
  Ctrl+Z in an empty box ended the input.

Why: the owner asked on 2026-10-22: "i want it to be like the way you can
type in Claude Code CLi in powershell", and "like use the same shortcuts as
claduecode".

What you will see: a box for each message, a grey placeholder and one grey
key line under it. A pipe, the mailbox and the tests read one line, as
before. Without `prompt_toolkit`, or after an error inside it, each message
is one line, after one dim line "The chat box stopped (<error>). Each
message is one line from now on." Shift+Enter needs a small key hook for
Windows. If the hook cannot find the key reader of `prompt_toolkit`, Ctrl+J
and the backslash still give a new line.

## The Doc copy into the adaptation folder is an exact mirror (hash: pending)

What changed: after the doc check ends PROCEED and the person types yes,
the promotion makes `Doc/Questionnaires` and `Doc/Technical` of the
adaptation folder (`_A_GLD`) hold exactly the files of the master folder.
Before, it only copied the files that were missing. It left a file that
only the adaptation had, and it held a file with the same name and other
bytes.

- A file that only the adaptation has moves to
  `<subfolder>/Archive/<YYYYMMDD-HHMMSS>/` of the adaptation, for example
  `Doc/Technical/Archive/20261020-101500/extra.pdf` (the names and the
  date are invented).
- A file with the same name and other bytes moves to the same archive
  folder, and then the master file is copied. Each copy is verified by
  sha256, as before.
- An identical file stays and is not copied again.
- The question names each file that moves, before the yes. One yes covers
  the copies and the moves. A no changes nothing, and the offer returns on
  the next settled run.
- A file that another program holds is reported, and the other files go
  on. The screen then says "The mirror is not complete" with the names,
  and the offer returns on the next settled run.
- The readiness board and the next doc-check run also count the files that
  move and the files that differ, so the offer returns until the mirror is
  complete.
- The log gets one `doc_set_aside` entry for each moved file. The chat
  step `promote_doc` does the same, with its own yes.

Nothing is deleted, and nothing in the master changes. The archive sits
inside the folder of the files, by the archive rule of 2026-10-04 ("It
should not create the Archive in Data or Doc top folders"). The harmonization
agents do not read it: they list only the files directly in
`Doc/Questionnaires` and `Doc/Technical`. The top of `Doc` keeps the old
rules: a file there that only the adaptation has stays and is named "in the
adaptation only, left untouched". A dot file and an Office owner file
(`~$...`) of the adaptation stay too.

Why: the owner, 2026-10-19: "the files from it should be exactly the same.
So like if there are files that are in harmonization doc, then they should
be removed." On 2026-10-20 he chose the mirror: "Yes exact mirror".

What you will see: when the adaptation has old files, the copy question
lists them, for example "in the adaptation only, moves to the Archive:
Technical/extra.pdf". After the yes, "moved 1 old file(s) to the Archive".
The closing item "The adaptation folder keeps the N documents under their
old names too. Remove the old names by hand." no longer shows after a
copy, because the old names move to the archive.

## The fill instructions say that a label fault gives a flag (hash: pending)

What changed: the instructions of the fill agent
(`Codes/harmonization/prompts/section-fill.md`) said two things that stopped
being true on 2026-10-17. They said that the program refuses a recode that
maps a stored code with no value label and no document. They also said that
the program checks the quote of a cited label, as if a quote that code does
not find stops the proposal. Since 2026-10-17 both faults give a **label
flag** on the card, and the program keeps the proposal. The instructions now
say so. They still ask for the page or sheet and an exact quote of the
printed labels. They still tell the agent to declare a code that no document
explains a missing code, and never to guess its meaning.

Why: the owner, 2026-10-20, on the correction of these lines: "yes, please
update that". Instructions that promise a refusal make the agent more
careful than it needs to be. It can leave codes out of a recode, or spend
requests on a search for a quote.

What you will see differently: no new screen. The fill, and the [s] talk of
a card, which reads the fill instructions first, get the corrected text from
the next run. The instructions are not part of the saved input revision of a
variable, so saved work stays valid and needs no new paid run. The talk
instructions of the card (`card-conversation.md`) do not change here.

## A codebook with no variable column is read by tab and flagged (hash: pending)

What changed: for a survey with no questionnaire file, code makes a free map
of an Excel, CSV or text codebook from its variable column. When code finds
no such column, for example in a long layout where the variable name repeats
on each value row:

- A workbook with two or more tabs gets one **tab block** for each tab. The
  find and the fill read one tab with `read_blocks` and the tab name. The
  opening of the find lists the tabs. A tab longer than one part of the file
  tool gets one block for each part.
- The map record gets one **document map flag**, `no_variable_column`. The
  plan page shows the file as a flag row with the flag under it, for example
  (invented): "⚑ codes.xlsx  by tab   2 tabs" and "This codebook has no
  variable column that code can read. The agents read it by tab." A file
  with one tab says "The agents read the whole file."
- The file stays with the agents in both cases, as before. A codebook with a
  variable column keeps its blocks by variable.

Why: the plan page showed no sign that the free map failed, and the agents
read the whole file. Owner, 2026-10-20: "just flag it, but still send it out
to the agent, or maybe try, at least by tabs, if there are multiple tabs, we
should be able to index that in the doc or variable map".

What you will see: a yellow row and one dim flag line on the plan page for
such a codebook, and the line "✓ codes.xlsx   2 tabs mapped for free" when
the run makes the map.

## The plan page names a file that the run maps in one line (hash: pending)

What changed: when the plan page says "Doc map: book.pdf has no map yet. The
run makes it first, ...", the documents block above it now shows the plain
row of the file, for example "book.pdf  12 pages". Before, the block also
showed the old rows "⚑ book.pdf  no map: the agents read whole pages" (or
"dense, no map: every find reads the whole file") and "map it: python
Codes\docmap\docmap.py ... --map". A file whose earlier map failed gets the
same plain row when the run maps it again. With no model connection, the run
makes no paid map, so the old rows stay.

Why: the two rows said opposite things about the same file. The issue list
of 2026-10-19 holds the fault. The owner said yes on 2026-10-20.

What you will see: one line about the map of each file on the plan page.

## The label checks ask for no quote (hash: pending)

What changed: two quote rules are gone.

- A code label source that cites a page but no quote is a label source. The
  card gets no **label flag** for it. Before, the card said "... gives its
  label, but it cites no quote." A quote that code does not find on the
  cited page still gives its flag.
- An industry_orig proposal that makes code 0 a documented missing code, with
  no cited document that quotes it, is accepted. The card shows one flag in
  NOTES, for example (invented): "limit: Code 0 of ind_code is a documented
  missing code, but no cited document quotes it." Before, the fill refused
  the proposal with "Documented missing zero needs a quoted authoritative
  source". The refusal when the treatment of code 0 and the missing codes of
  the source disagree stays.

Why: the owner wants the page and no quote rule. Owner, 2026-10-17: "I don't
want that rule. I only want the page." Owner decision of 2026-10-20: "Yes,
don't refuse."

What you will see: fewer flags about quotes, and an industry_orig card in
place of a refused fill. No contract and no output schema changed.

## The payload build reads an unchanged dataset only once (hash: pending)

What changed: the payload build keeps the profile of the assembled dataset
by its sha256, in `Work\harmonization\profile-cache`. This is the **saved
dataset profile**. A later payload build of the same file uses it and does
not read and profile the dataset again. This holds for the next agent of the
same run, for a rerun, and for a fresh run, because `--fresh` does not move
the folder. A changed dataset has a new sha256, so it gets a new profile.
The payload is the same, byte for byte.

The step line of the payload build now names the file and its size, for
example (invented): "SUR · building the payload · assembled.dta, 1.2 GB ·
0:35". The clock counts up from the start of the payload build. The line
says "reading" only when a full read starts. The last line gives the time of the build and
says when the saved profile was used, for example "payload ready in 0:02,
from the saved profile of assembled.dta". Before, the line said "reading
the assembled dataset" in every case and gave no time.

Why: on 2026-10-19, after `--tier 1 --fresh` on a survey with 493,886 rows
and 370 columns, the screen showed nothing new for a long time. The owner
asked: "Whats going on here exactly why taking too long". `--fresh` had
moved the saved payload, so the build read and profiled the whole dataset
again. Each agent of a whole run also read it again. The owner approved the
fix on 2026-10-20: "Yes! no need to redo it...".

What you will see: when the dataset did not change, a fresh run and each
later agent of the same run build their payload without a read of the
dataset. The time on the laptop is not measured yet. The file size and the
time show on the payload line. The plan page is not changed.

## A fresh run goes on when a program holds one variable folder (hash: pending)

What changed: `harmonization "<survey folder>" --fresh` no longer stops when
a program holds a file in one variable folder, for example
`Work\harmonization\variables\age`. The run now does this:

1. It asks Windows which programs hold a file in the folder and names them.
   For example (the program is invented): "variables\age could not move to
   the archive. Visual Studio Code has a file in it open. Close it, then type
   yes to try again. Any other answer goes on without this folder." When
   Windows names no program, the message says so and names OneDrive and an
   antivirus as possible holders.
2. A typed yes tries the move again.
3. After any other answer, or a second failure, the folder stays in place.
   Only its **reuse files** move to the archive folder, so the variable
   starts from scratch. One flag line names the folder. Nothing is deleted.

A held payload, a held section folder, a held `benchmarks.json` or a held
reuse file still stops the move, and everything goes back. The message of
such a stop now says "move" and not "create", and the next line shows the
whole path of what is held. In the whole run, a held `variables` folder
moves child by child, so only the held variable stays.

Why: on 2026-10-19 the owner ran `--tier 1 --fresh` on a survey twice, and
both times the run stopped with "Windows would not let the run create age".
The word "create" was wrong, the message named only the last part of the
path, and the run could not go on. The owner asked: "If that error occurs
can we just ignore it and just restart". He approved the flow on 2026-10-19
("Yes") and the build on 2026-10-20 ("Yes do this").

What you will see: the question above when a program holds a variable
folder, and then one yellow line, for example (invented):
"Work\harmonization\variables\age stayed in place, because a program holds
it. Its saved card moved to the archive folder, so age starts from scratch."
The old attempts stay in that folder. The card log export lists them as
leftovers.

## harmonize-compare asks one paid agent to assess reuse (hash: pending)

What changed: `harmonize-compare "<survey 1>" "<survey 2>"` now makes a
**reuse assessment** by default. The command builds the local evidence,
shows what the agent reads and the request limit, and asks "Type yes to
assess reuse". After the yes, one paid agent gives an **assessment route**
for each GLD variable, with the reason, the **source mapping** and the
changes. The command saves the accepted findings in
`Work/harmonization/reuse` while the agent works. `--local` gives the free
comparison of before, with no model call.

The next harmonization run uses the assessment. A supported reuse becomes a
reused card. For the **assessed sources** of a variable, the run sends the
variable straight to Fill and does not repeat Find. A variable with unknown
sources goes to Find, then Fill. The card of each assessed variable adds a
**REUSE block** with the recommendation. One approval of the card still accepts the mapping and the
result together.

The fixes of the review of 2026-10-22 are part of this change:

- The saved assessment follows the inputs that the model saw: the
  reference do-file, the raw files of both years and the documents that the
  assessment read or cites. A new note in a document folder, a new prompt, a
  new schema or a new translator in a gld release no longer discards it.
  When a cited input changes, the command still loads the saved assessment.
  It prints one flag line that names the changed files. Then it asks "Type
  yes to assess reuse again (Enter keeps the saved assessment)". With
  Enter, each variable whose inputs changed shows an **assessment flag** and
  goes to Fill. The harmonization run does the same with one flag line. The
  draft of an interrupted session keeps every row. A resumed session uses
  the rows whose cited inputs did not change.
- A check of evidence writes an **assessment flag** and saves the decision.
  These checks are a cited page that the agent did not read, a cited page
  or program line past the end, and a previous input with no mapping. Only
  an id outside the evidence packet, the schema and the contract of a route
  refuse. A batch
  of decisions saves each valid row and names each refused row. Refusals
  count per request, so three refused calls in one response do not stop
  the session. The session saves the pages that the agent read at once.
- The plan records the reference folder relative to the target's folder.
  A moved folder or another computer no longer makes the paid plan out of
  date. When the run does not find the stored folder, it looks in the
  target's folder. It uses a matching do-file there, records that folder and
  shows one dim line.
- `--local` no longer replaces a plan that holds a paid assessment. An
  older target never writes `plan.json` into the Work folder of the current
  version. In these cases `--local` writes `comparison.json` and `report.md`
  in `Work/harmonization/reuse/local`.
- A short file hold on the reuse record of a card gives one dim line, and
  the run goes on. The next run writes the record again with no model call.
  Before, the hold stopped the run right after the paid Fill.
- The consent question has the question color.
- A failed Find in a run with assessed variables gives the find_failed card
  only to the other variables. They get no second card that says "the find
  found no column", and the next run asks the retry question for their
  agent. When every variable of a fill has **assessed sources**, no Find
  runs. So a declined retry starts no paid Find.
- A run with no reuse plan works as before the reuse assessment. A saved
  find refills every find_failed card, and the question about tables that
  look like data exports comes before the Find, also when no Find runs.
- The **REUSE block** says what the run did, for example "Fill got the
  assessed sources, and Find did not run." It shows a flag when the proposal
  reads other columns than the assessed sources. The run writes the block
  only when it used the assessment. So a card whose assessed source the run
  refused shows no mapping that the card does not use. A reuse decision that
  adds a source or needs adjusted sources goes to Fill with an **assessment
  flag**.
- The new-source and shared-setup findings that name a variable reach its
  REUSE block and its Fill. A better source for a reused variable gives an
  assessment flag.
- An assessed reuse finds the codes of its source as the comparison does,
  through the bridge of the compared files. So a column name in two
  reference files, or a renamed column of the converted .dta, keeps the code
  card. The run maps a compared file, for example a .sav, to the .dta file
  that prep reads before it looks up the assembled column.
- The card of an assessed `unresolved` or `unavailable` variable says "the
  reuse assessment needs more evidence" or "found no usable source", and
  that no Find ran. It said "the find found no column".
- The model gets the value labels of a column only when the column has at
  most 40 codes, as in Fill. For a larger column, the profile says why the
  labels are withheld.
- The consent screen says what goes to the model. These are the aggregate
  column profiles and the value labels of columns with at most 40 codes.
  They are also the lines of the previous do-file and the document pages
  that the agent reads. The screen names the stop after 3 refused requests
  in a row. On a resume, it says how many decisions of the earlier session
  are saved. The reuse workflow note and the README say the same.
- The compare page removes control characters from the text of the model,
  as the cards do.

Why: the owner asked for the paid assessment as the default on 2026-10-22:
"Yes it should be paid by default... we have tokens, we dont want to waste
time.. also please avoid too much strictness in the guardrails". The review
of the branch found three faults. Unrelated changes discarded the paid work.
Evidence checks refused sound decisions. `--local` could replace the paid
plan. It also found that a failed Find gave false cards, that a card could
show a mapping that its result did not use, and that the model got value
labels that Fill withholds.

What you will see: a consent box and the question before the first paid
assessment. The box says what goes to the model and names both stops. A
rerun loads the saved assessment with no question, or with one flag line
and the question "assess reuse again" when a cited input changed. Cards of
assessed variables show the REUSE block, with the line of what the run did
and a flag line for each assessment flag. With `--local` next to an
assessed plan, the page says that `plan.json` keeps the assessed plan.

## Tier 1 fills its variables in two sessions in one run (hash: pending)

What changed: the **Tier 1** run has one find and then two **fill
sessions**, one after the other in the same run. The run does not stop
between them, and it asks you nothing between them.

- Fill 1 drafts hhid, pid, weight, weight_q, age, ed_mod_age, educat7,
  minlaborage, lstatus and icls_v.
- Fill 2 drafts every other Tier 1 variable: empstat, ocusec, whours,
  wage_no_compen, unitwage and the industry and occupation variables. Each
  of them needs lstatus.
- Fill 2 is a new session. Its requests hold none of the conversation of
  fill 1, so the early variables leave its requests. It gets the accepted
  drafts of fill 1, lstatus included, so a draft of fill 2 can refer to the
  lstatus draft before you approve lstatus.
- The find stays one find for all Tier 1 variables. Each fill gets the find
  entries of its own variables.
- The cards still come at the end of the run, in the same order, with the
  lstatus card before the cards that need it. No new flag was added for a
  child whose parent changes on its card. The run already counts a child
  whose approval used an earlier result of its parent as stale.
- Each fill can make up to 20 requests. A first Tier 1 run can make at most
  200 + 20 + 20 = 240 requests. It was 220.
- The instructions of the fill say that, in the second fill, a listed
  variable with no task in the conversation has its draft from the first
  fill.

Why: the owner, 2026-10-20: "Lets make sure that after we harmonize
lstatus, we remove the cache from all previous ones before lstatus", then
"i dont want to approv elstatus, i want it in one run.. all of them, create
different agents, just separate it idk but split the processes but not
necessarily it stops then i approve then run again".

What you will see: the Tier 1 plan page says "One shared find, then two
fills in one run with no stop" and "At most 240 requests
for these three harmonization sessions". The fill row says "Two sessions,
one after the other, at most 20 requests each". The live line names "fill
1 of 2" and "fill 2 of 2", and each fill prints its own "TIER1 proposals
received" line. A rerun after a stop in fill 2 runs fill 2 again only.
A section run, for example JOB or WAGE, still has one fill. No saved work
changes.

## Tier 1 also harmonizes ocusec, whours, wage_no_compen and unitwage (hash: pending)

What changed: **Tier 1** has four more variables. `ocusec` (the sector of
the main job), `whours` (the hours of work) and `wage_no_compen` (the wage
amount) are priority variables now. `unitwage` (the period of the wage
amount) is a supporting field. Tier 1 now has 16 priority variables and 7
supporting fields, 23 variables in all. `empstat` was already in Tier 1.

- The shared find of Tier 1 looks for the sources of the four variables
  too, and the fill proposes them.
- Each of the four needs `lstatus`, and `unitwage` also needs
  `wage_no_compen`. Their cards come after the `lstatus` card, in the order
  of the agents: `ocusec` and `whours` after `empstat`, and `wage_no_compen`
  and `unitwage` after the occupation cards.
- A section run of JOB or WAGE does not change.

Why: the owner, 2026-10-20: "for tier 1 can we add whours empstat ocusec
and wage_no_compen?", then "Yes also unit wage".

What you will see: the Tier 1 plan page says "One agent for 16 priority
variables and 7 supporting fields" and lists the four names. A Tier 1 run
shows a card for each of the four. No saved work changes. A saved Tier 1
run has a payload of 19 variables, so the start check of the next Tier 1
run says "the variable list of the agent changed" and asks before it
builds the payload again, as for any agent whose variables change.

## A find can make 20 requests, and the tier 1 find 200 (hash: pending)

What changed: the **find session** has a new request limit.

- The find of a section can make up to 20 requests. The limit was 10.
- The questionnaire read of the labor-status agent is the find of an LS
  run, so it can also make up to 20 requests.
- The shared find of **Tier 1** can make up to 200 requests.
- One turn of a model session stops after 24 requests, so that a chat
  cannot run on with no end. A session with a request limit above 24 now
  can use its whole limit in one turn, because its limit stops it. Only
  the tier 1 find has such a limit. Without this rule the tier 1 find
  stopped after 24 requests and never got its **last-request notice**. The
  chat has no request limit, and every other session has a limit of 24 or
  less, so they keep the stop after 24.
- The fills keep their limits: 20 for JOB and for tier 1, and 10 for every
  other agent. A message of a **card conversation** keeps 10 requests. The
  code repair of the do-file keeps 10 requests.
- The stop after 3 requests with no progress and the **read budget** do
  not change.

Why: the owner, 2026-10-20: "Set find limit to 200, then tier 1 find should
be way more like 200", then "20* and tier 1 200". The limit is a maximum.
A find still stops when it submits its answer. But each request sends the
whole conversation again, so a long find costs more than a short one.

What you will see: the plan page names the new limits. A section page says
"One session, at most 20 requests" on the find row. The tier 1 page says
"At most 220 requests for these two harmonization sessions" (200 for the
find and 20 for the fill). The most requests of a whole first run is 300.
It was 200. The reason of a find that stopped at its limit names the limit
of that find, for example "it used its 200-request limit". The retry
question of a failed find names the new limit too. No saved work changes.

## A card talk can cite a question that it read in the talk (hash: pending)

What changed: the rules of the **change mode** of a **card conversation**
now say how to cite a question that the evidence of the first message does
not hold.

- Each question id in a binding, a data condition, `questionnaire_when`, a
  substitute or a data step needs an entry in the question list of the
  proposal (`proposal.questions`).
- The agent may add such an entry for a question that it read on a page in
  this talk with the document tools. The entry has every field of a
  question, the text and the options as the page prints them, and cites
  that page.
- Without an entry, the agent tests the column of the question in the data
  logic (`when`) and leaves the question id out of the questionnaire logic
  (`questionnaire_when`) and the bindings.
- The agent never cites a question that is not in the evidence and that it
  did not read in this talk.

The rule of the `lstatus` card says the same for `questionnaire_when`. The
check of the proposal does not change.

Why: on an `lstatus` card the agent drafted routes on two questions that
the evidence did not hold. The check refused each of them in
`questionnaire_when`, and no revised proposal was saved. The old rule "Cite
a question only when it is in the evidence of the first message" kept the
agent from adding the entries. The owner, 2026-10-20: "Yes it should add a
record for a question that it reads during the talk."

What you will see: after the agent reads a page in a card talk, the revised
proposal can cite a question of that page in its questionnaire logic. When
the agent did not read the page, the route uses the column, and the card
chain does not show that question. The prompts are not part of the payload
revision, so no saved work changes.

## The find lists up to 25 columns, and the labor questions of the find include own-use production (hash: pending)

What changed: two changes to the **find session**.

- A **shortlist** entry now holds up to 25 columns. It held up to 5. This
  holds for every variable. The limit is a maximum, not a target: the find
  prompt says to list only the columns that can give the variable, the best
  first, and not to add a column only to fill the list. An entry still needs
  one column, and the list of question ids has no limit.
- The labor-status rule of the find prompt now has the same list as the
  questionnaire read of the labor-status agent: work for pay or profit and
  in a family business or farm, a job absence and its reason, own-use
  production, job search and its methods, availability, the reasons for not
  searching or not being available, a provided labor-status question, and
  the filter questions of these questions. The find lists a needed question
  even when it finds no column for it. A new line for `icls_v` asks for the
  questions that decide the labor definition, the own-use production
  questions included.

Why: in a tier 1 run the find chose the labor questions with a list of four
kinds (work, job absence, job search and availability). It did not ask for
own-use production. The questionnaire read of an LS run asks for it. The
`lstatus` card talk then could not cite the own-use questions. The cap of 5
columns was also too small for the labor module. The owner, 2026-10-20: "the
Labor status for tier 1 should have the same logic as the lstatus find agent
in the main. I think in general, we should raise it to 25 columns for
candidates for all, not just Tier 1 or lstatus but make sure this is the
maximum not populate 25 columns by default".

What you will see: a new find can shortlist more columns for a variable, and
the fill and the card then show their profiles. The `lstatus` and `icls_v`
entries of a new find can list the own-use production questions. A saved
find with 5 columns or fewer stays valid and is reused, so a survey with a
saved find gets the new rule only after a new find, which is a paid step.
The prompts are not part of the payload revision, so no saved work changes.

## A run lists the cards that an earlier run decided, and you can reopen one (hash: pending)

What changed: a card that an earlier run approved or skipped (also with
Esc) still shows no card. Now, at the end of each run (a section run, the
Tier 1 run and the whole run), one list names these cards:

```text
3 cards were kept from earlier runs:
  1 industrycat_isic   approved, IND run, 2026-10-18
  2 occup_isco         approved, IND run, 2026-10-18
  3 icls_v             skipped while it waited for lstatus, tier 1 run, 2026-10-19; lstatus is approved now
Type a number to reopen a card, or press Enter to go on:
```

The names and dates above are invented. A number shows that card again
with its keys `a`, `s`, `k` and `c`. Your new decision replaces the old
one: the card gets a new attempt with its own `approval.json` or
`skip.json`, which the card log reads, and the old attempt keeps its
record. A skipped "waits for" card whose parent is approved now shows the
agent's proposal behind it. Then the list shows again with the other cards.
Enter goes on. The list is free.

Why: on 2026-10-19 the Tier 1 run of one survey showed no
`industrycat_isic` card and no line about it, because an earlier run had
decided it. The owner, 2026-10-20: "Yes, but i want the option to revisit
it rather than it being no card", and he chose this list (design B).

What you will see: a rerun ends with the list when an earlier run decided
some cards. A first run shows no list.

## The occup card shows the agent's proposal when code cannot derive it (hash: pending)

What changed: code derives `occup` from the first digit of the approved
`occup_isco`, and `industrycat10` from the approved `industrycat_isic`. When
code cannot do this, the card now names the reason and shows the fill
agent's own proposal of the same run, with the flag "Code could not derive
occup from occup_isco: <reason>. This card shows the agent's proposal." You
can approve it with `a`, talk with `s`, skip it with `k` and see the code
with `c`. The reason is the message of the refusal, for example "the
first-digit rule holds for ISCO-88 and ISCO-08 only" or the words of the
check that refused the code proposal. When the agent gave no proposal, the
card is unresolved, its LOGIC line gives the reason, and `s` opens the talk.
The NOTES line "needed: A later version of the app" no longer shows on this
card. The first-digit rule does not change: the digits 1 to 9 give the
groups 1 to 9, 0 gives 10 (armed forces), and a code that is not four digits
gives no group and is counted.

Why: on 2026-10-19 the `occup` card of a tier 1 run showed only the error
class `ProposalTransportError` and "needed: A later version of the app",
and `s` ran the same code again, so the only way out was `k`. The owner
approved the fix on 2026-10-20: "Yes".

What you will see: on the laptop, the `occup` card now tells why code could
not derive it, so the cause of the 2026-10-19 refusal shows on the screen.

## [s] on a waiting card talks with the agent (hash: pending)

What changed: `s` on a **waiting card** ("waits for lstatus") of a variable
that an agent fills now opens the **card conversation**, for every variable,
not only for `lstatus`. While the parent has no approved result, the agent
answers your question, explains the wait and gives the way to the parent
card: stop the run with Ctrl+Break, run the section of the parent, approve
it, and run again. A change request gets one plain line, "empstat waits for
lstatus. The card does not change until it has an approved result.", and
the card stays as it is. When the parent is approved now, the talk is the
normal talk, and a change gives the card its proposal. On a waiting card of
a variable that code makes, for example `isic_version`, `s` shows one line
and sends no request. The key `[s]` says "(billable)" only when `s` can make
a model call.

Why: on 2026-10-19 the owner pressed `s` on the `empstat` card that waited
for `lstatus`. The console asked "What should the agent change?", said
"Agent revision requested", ran no agent and showed the same card again.
The owner: "It should be able to answer my question and do whatever it is
that I want it to do." On 2026-10-20 he chose options A and B of issue 4:
"Yes do this".

What you will see: on a waiting card, `s` asks "Ask the agent a question or
ask for a change". Each message is billable. A card where `s` runs only code
shows `[s] spawn agent` with no "(billable)".

## A failed start of gld no longer leaves its session lock open (hash: pending)

What changed: when gld cannot read its own state file at the start of a
command (for example `current.json` is missing), it now closes the session
lock and removes its lock file before it prints the error. Before, the lock
file stayed open until Python cleaned it up, and on Windows the lock file
stayed in the sessions folder.

Why: the Windows installer checks of 2026-10-18 failed on this. The new test
of the launcher error file saw a Python warning about the open lock file
next to the one-line error.

What you will see: nothing new. The error message is the same one line.

## The record of the assembled dataset follows the file (hash: pending)

What changed: the harmonization run always uses the assembled dataset that
harmonization-prep made, `Work/harmonization-prep/assembly/assembled.dta`.
The path, size and sha256 that `Work/harmonization/plan.json` keeps are now a
record of that file. The run no longer stops because the record differs.

- The yes of the plan page writes the record again. When the earlier record
  is missing, or names another file or another place, the run shows one flag
  line and goes on. For example (invented numbers): "The assembled dataset
  changed since your last run (now 474,514 rows and 103 columns). The run
  uses the new one." The counts come from the plan page; the size in bytes
  shows when a count is missing. No data value is read.
- The start log (`Work/harmonization/start_log.jsonl`) gets one entry
  `dataset_record` for that update. It holds the reason and the old and new
  sha256 and bytes, never a data value.
- The checks that a file lies inside the survey folder now compare the files
  themselves, not only the text of the paths. The same folder passes in any
  form that Windows gives it: another case, the `\\?\` prefix, or a path
  through another root that leads to the same folder. A file outside the
  survey still fails.
- The saved path that the assembly run of harmonization-prep writes in
  `assembly-plan.json` no longer stops the run. A prep run on another laptop,
  or in another form of the survey folder, writes other text there.
- Two things still stop the run: a missing `assembled.dta` (the message names
  the file and says to run harmonization-prep), and a symlink or junction in
  the path of the file. A file that changes while the run reads it also stops
  the run, as before.
- When prep made `assembled.dta` but the file is gone, the plan page says
  "The assembled dataset file is missing. Run harmonization-prep on this
  survey first." It said that part 1 prepares the data, but nothing did. A yes
  then shows the stop message with the full path of the file. It said "There
  is no assembled dataset to confirm, so nothing was saved." That message
  stays for a survey that prep did not assemble.

Why: on the work laptop a tier 1 run in a OneDrive folder stopped with "A
trusted payload input is outside the survey folder: assembled.dta", while the
file was in its place. The owner, 2026-10-17: "I think we're too strict,
because obviously the assembled that data is there... The record should just
be automatically created from there." The tests make the same two messages of
that run when the saved path of the assembly run is in another form.

What you will see: a run after a new prep run shows one flag line about the
new dataset, then the resume question names the prep run. A yes there checks
the decided cards again on the new data, and the run goes on to the cards.

## The gld launcher writes the full error of a stopped command to a file (hash: pending)

What changed: when harmonization-readiness, harmonization-prep,
harmonization, harmonize-compare, survey-board or wba stops with an error,
the launcher now writes the full error (the traceback) to an **error
file**: `<GLD root>\logs\error-YYYYMMDD-HHMMSS.txt`. The screen shows the
error in one line, `GLD: <the error>`, and then `The full error is in
<path>.` The exit code is 1, as before. A second error in the same second
gets its own file, with `-2` at the end of the name. If the file cannot be
written, the full error goes to the screen. The errors of the installer
and of `gld update`, `gld rollback`, `gld doctor`, `gld configure` and
`gld uninstall` keep their one-line message. A stop with Ctrl+C keeps its
old behavior.

Why: the owner's report, 2026-10-17. harmonization-readiness stopped with
only `GLD: [Errno 22] Invalid argument`. The place of the error needed a
second run by hand.

What you will see differently: after an error, one more line with the
path of the error file. Send that file with a report of the error.

## A run log that cannot be read no longer stops harmonization-readiness (hash: pending)

What changed: before a doc review, an agent or a chat,
harmonization-readiness reads the data log and the document log
(`data_log.jsonl` and `doc_log.jsonl`). It notes their length, so that
it can tell later what the session changed. If the system refuses the
read, the run now tries again 2 more times, half a second apart. If the
third try also fails, the log is an **unreadable run log**, and the run
goes on. One dim line names the file and the error, for example:
`data_log.jsonl could not be read (Windows error 22, Invalid argument), so
the run cannot tell what an agent session changes in it. The run goes on.`
After the session, the run does not say that nothing changed. It says
`The changes in data_log.jsonl are unknown, because the run could not
read it.`, and it runs data-check again, as after a change.

When OneDrive keeps the file online only, the dim line also says:
`OneDrive keeps this file online only, and Windows could not download it.
In File Explorer, right-click the folder <the folder of the file> and
choose Always keep on this device, then run again.`

Every other read of a run log also tries 3 times. If the last try fails,
the error now names the file, and it gives the OneDrive sentences when
they apply.

The verdict also reads the two logs. If a log still cannot be read at the
verdict, the verdict is NOT READY, because the readiness rule cannot see
the last run of that check. Its reason names the file and the error, and
it gives the OneDrive sentences when they apply, for example:
`Data-check's last recorded run is unknown. The run could not read
<the folder>\data_log.jsonl after 3 tries: Invalid argument.` The next
step says to make the log readable and to run harmonization-readiness
again. The readiness chat gives the same verdict, because it uses the
same rule.

Why: the owner's report, 2026-10-17. On the work laptop,
harmonization-readiness stopped after the line `doc-review sends nothing
to the model, so it asks nothing.` The only message was
`GLD: [Errno 22] Invalid argument`. The file `data_log.jsonl` of the
survey was an **online-only file** that Windows could not download. Its
attributes were "recall on data access" and "offline".

What you will see differently: usually nothing. If OneDrive downloads the
file between two tries, the run reads it. When all three tries fail, you
see the dim line, and the run goes on. If the log is still unreadable at
the verdict, the verdict is NOT READY. The verdict shows the reason of the
log when it has no other open item. Some steps still stop on a log that
cannot be read: harmonization-prep (its courtesy check reads the last
state of each check) and the chat tools that need the whole log. Their
message names the file and says what to do in OneDrive.

## The harmonization run makes a missing document map before its first find (hash: pending)

What changed: before the first find or fill of a harmonization run, the run
checks the **document map** of each document, and it makes a map that is
missing or no longer valid. It does this once for each command, also with
`--section` and `--tier 1`.

- The free maps are made at once: the **free outline** of each PDF, and the
  variable blocks of an Excel, CSV or text codebook.
- When a paid map is needed, the plan page says so under the documents
  block, for example "Doc map: codebook.pdf has no map yet. The run makes
  it first, 3 calls at most (billable)." (an invented example). The yes of
  the plan page covers this map, so the run asks no other question. The
  start log records the consent with the words "billable model calls:
  document map". A free map gets the line "Doc map: the run makes the map
  of codebook.xlsx first. It is free."
- The paid map uses the limits, the stop after failed calls and the
  receipts of the map step of readiness. The run shows each call, for
  example "call 1 of 3: codebook.pdf", and then the variables or the
  questions that the map found.
- A map that exists and is valid is not made again, and the run then says
  nothing about the map.
- With no model connection, one line says that the run makes no paid map.
  The free maps are still made.
- A map that fails never stops the run. One flag line names the file and
  the reason, and the agents read whole pages. A document that cannot be
  read is named, with the OneDrive line when Windows says that OneDrive
  keeps the file online only.
- `--plan-only` shows the same line and makes no map. The plan page writes
  no file before the yes.
- A questionnaire PDF whose text code cannot measure, such as a scan, gets
  a free outline that says "read by pages". From then on the find lists
  that PDF and reads it page by page; it no longer attaches it whole. This
  is the same state as after the DOC MAP block of readiness.
- harmonization-readiness keeps its own DOC MAP block with no change.

Why: the owner, 2026-10-17: "ok so before the fill agent starts, it should
check if there is a doc map and if not it runs". Before, only a readiness
run made the map, and only when its doc review ran in the same run. A
survey that skipped that step went to the find and the fill with no map,
and the agents read whole pages.

What you will see differently: a "Doc map:" line on the plan page when a
map is missing, and a "document map" step after the start questions and
before the first find. The finds and the fills of the same run read the new
map.

## A survey with no questionnaire reads its codebook by variable (hash: pending)

What changed: when Doc/Questionnaires holds no file, the codebook of
Doc/Technical gets a document map of **variable blocks**: one block for each
variable entry, with the variable name, its label and its value codes. A
file with the doc-check type "codebook", and a file with no doc-check type,
counts as a codebook. The ReadMe of the survey and a PDF made from a DDI
codebook stay out.

- A PDF codebook gets the paid map in the DOC MAP block of readiness. The
  box gives the estimate, for example "The model reads 120 pages once, in 3
  calls, and marks each variable." (an invented example), and asks the usual
  typed yes. A long codebook goes in parts of at most 40 pages, and each
  part is saved at once. A part that fails keeps the other parts, and the
  next run maps only the pages that are left. Two failed parts in a row stop
  the step.
- An Excel, CSV or text codebook gets its variable blocks from code, for
  free, with no question.
- The find and the fill read the blocks of the variables that they need
  with `read_blocks`, by the variable name. The whole pages and the file
  tool stay available, and no new paid call happens.
- The plan page names each codebook and how the agents read it, for example
  "codebook.pdf   12 pages   by variable   312 mapped" (invented numbers). It
  also names a codebook with no map, a failed map, and a file that cannot be
  read. On Windows, a file that OneDrive keeps online only gets one more
  line: "OneDrive keeps this file online only. In File Explorer, right-click
  its folder and choose Always keep on this device."

Why: the owner, 2026-10-17: "Can you also add a doc map? So if there's no
questionnaire, you can use create a doc map out of the codebook." Before, a
survey such as one with 4 files in Doc/Technical and no questionnaire got no
map step, and the agents read the whole codebook pages. A Doc/Technical file
with no doc-check type was left out with no word, and a file that could not
be read was not named.

What you will see differently: a DOC MAP block in readiness for a survey
with no questionnaire file, the codebook rows on the plan page, and
`read_blocks` in the find and the fill of such a survey. A survey with a
questionnaire sees no change.

---

## The plan page names the cards that a yes keeps, and every question is cyan (hash: pending)

What changed: five small changes that waited for the files of the
document map. Each one was approved on the later list of 2026-10-15.

- The plan page of a resumed run counts the decided cards of an agent
  whose saved work changed: "DEM   6 decided cards, kept after yes; the
  files in Doc/Questionnaires changed (new: Extra.pdf)" (the file name is
  an invented example). It said "DEM   nothing: <cause>". The maximum of
  the requests counts these cards as decided, so it is lower. The prompt
  of the page names the same variable as the resume question below it.
  Before, the page said "Continue where you left off at harmonization?"
  and the question below named another variable.
- A question of the plan page screen is cyan by default, the one color of
  every question. It was bold. The question about the files that look like
  data exports is cyan too, and it takes the same yes words as every other
  question (for example "sure" or "ok"). It took only "y" and "yes".
- The [s] talk knows a run on a terminal from one public property of the
  screen. The words on the screen do not change.
- The paid doc check question no longer drops a line that starts with
  "Yes, y or yeah". No box prints that sentence since 2026-10-16.

Why: a yes at the resume question keeps the saved work since 2026-10-16,
but the plan page above it still said "nothing". The owner, 2026-10-15:
"they should be all consistent".

What you will see differently: the rows and the prompt of a resumed plan
page after a change, and cyan questions where some were bold.

---

## The label checks flag a proposal and never stop it (hash: pending)

What changed: the **recode label rule** no longer refuses a proposal. Before,
the fill refused a recode when a stored code had no value label and no
cited source, or when code did not find the quote of the cited label on its
page. The agent then had to repair the proposal. Now the fill and the [s]
revision accept such a proposal, and the code keeps the agent's mapping.
Each fault becomes a **label flag**: one NOTES line for each column, with
every code and no cut. Two examples (invented):

`limit: Code 9 of q31 has no value label and no cited source. The agent
mapped it to 1 Paid employee.`

`limit: The labels of codes 4 and 5 of q31 come from page 12 of
codebook.pdf. Code did not find the quote on that page.`

The proposal keeps the flag, so the acceptance receipt, a restart and a copy
for rebuilt inputs keep it too. A later proposal whose labels check loses
the flag. As any limitation does, the flag gives the card the check status
"review", and [a] approves the card as usual. Schema, contract and data
checks still refuse a proposal. The fill prompts did not change, so saved
work does not need a new paid run. The agent can still give a quote, and a
quote that code does not find gives the flag.

Why: the owner, 2026-10-17: "Wait, didn't we have a conversation about not
being too strict with the field agent? Because the field agent requires
that during the checks, for the checks to accept the field agent's
proposal, it has to show a valid quote. And I said, I don't want that
rule. I only want the page." and then "Please stop having so strict
checks. Remove the checks. Checking the page and the code, and letting
that block the proposal." Since 2026-10-16 only a card revision that the
person asked for got a warning in place of the refusal.

What you will see differently: a card whose labels did not check now shows
for your decision with the label flag in NOTES, where before the fill
stopped or spent requests on repairs. A card revision that you asked for
starts its flag with "Applied at your request. Source labels could not be
verified automatically." and then gives the same plain words.

## A chat message can hold several lines (hash: pending)

What changed: in the readiness, prep, plan and doc-check chats, in wba and
in the [s] talk of a card, a message can now be a **multi-line message**.
Enter sends the message. Alt+Enter or Ctrl+J starts a new line. A paste of
several lines keeps its lines and does not send them, so you can look at
the text and then press Enter. One dim line under the opening banner of
each chat, and at the start of each [s] talk, gives the keys:
`Enter sends. Alt+Enter or Ctrl+J starts a new line.`

The keys need the `prompt_toolkit` package. The installer now installs it
(`prompt_toolkit` 3.0.51 and its dependency `wcwidth` 0.2.13). In a
checkout, `python -m pip install prompt_toolkit==3.0.51` installs it. A
run never installs it, and a run does not stop without it.

Why: the owner asked, 2026-10-16: "so in powershell, if i hit enter when
chatting an agent it is sent out right? What if i want to do another line?
like i want to write a code and show it but the code has multiple lines",
and then "yes, i want that alt + enter for a new line that makes sense".
Before, each message was one line. A paste of several lines sent only its
first line, and the other lines were lost with no notice.

What you will see differently: the dim line of the keys, and messages of
several lines. A new line starts under the start of the text after the
prompt. A prompt wider than half of the screen, as the [s] question, puts a
new line at the left edge, so each line keeps the width of the screen.
Windows Terminal uses Alt+Enter for full screen by default. To free
the key, open Settings, then Actions, find Toggle fullscreen, and delete
its Alt+Enter key. Ctrl+J always works. A terminal that does not mark a
paste gives each line of the paste with its own Enter. Then the first line
is the message, and the other lines go away, as with any key typed before a
question. In that case, type the message, and use Alt+Enter or Ctrl+J
between its lines. A yes question, a card key and a
number choice still read one line, and an empty message still ends the [s]
talk. A pipe, the mailbox and a terminal with no `prompt_toolkit` read one
line per message, as before. If the multi-line input fails, one dim line
says so, and each later message is one line.

---

## The card log keeps every [s] talk and the reason for each change (hash: pending)

What changed: the **card log** (`Work/harmonization/card-log.jsonl`) now
records the [s] talk of a card at the moment it happens:

- each message that you type, in full, and each reply of the agent, in
  full, with the tools that it used and the cost of its requests (the
  requests and the input and output tokens). A talk with questions only
  had no record of its cost before. Now each reply has it;
- each revision that the agent submits, and each revision that a check
  refuses, with the name of the check and its message (never a data
  value);
- each revision that the checks accept, with three new parts. The
  **reason for change** is one sentence of the agent, which it writes in
  the same request as the revision, so it costs no extra request. When
  the agent gives no reason, your last message is the reason. The exact
  change comes from a comparison of the two proposals, for example
  "LOGIC row 4, q31 == 4, from . missing to 1 Paid employee". The counts
  that moved come from the two results, for example "57 people moved from
  missing to Paid employee" (an invented example). A card with codes,
  the lstatus card too, gives the count of each code. A card with text
  values gives the count of each GLD value of its recode table. A card
  with no categories, for example a wage, gives only its missing rows
  before and after.

A new command prints the history of one card in plain words, from the
saved records and the card log together. It is free and writes no file:

    python Codes/harmonization/card_log.py "<survey folder>" --show empstat

Why: the owner asked to log what was set in the conversation directly,
with no approval and no reason question: "Just log all the chats, and
maybe like a summary of the change from the proposal... Then that should
be also put in log". After the mockup, the owner said "Ok maybe no need to
have an output for reason for change. Only the log".

What you will see differently: nothing on the cards and nothing in the
talk. The card has no new block, and [a] and [k] ask nothing more. If the
card log cannot be written, the talk shows one dim line, "The card log
could not record this step. The run goes on.", and goes on. A run from the
mailbox has no talk, so it adds no talk events.

## Prep runs the required assembly steps in sequence (unreleased)

What changed: after the label step, prep classifies the datasets, finds
their IDs and joins, and runs the Stata assembly without separate launch
questions. The screen names the work in progress and says which model
steps are billable. The existing call limits stay in place.

Why: skipping classification also skipped assembly, so an optional-looking
question could leave the survey unable to start harmonization.

What you will see: "Now running data classification", "Now finding dataset
IDs and joins", then "Now running data assembly". Choices about which
merge records to keep, label review and duplicate handling still ask.
Explicit partial-run flags still work and say that assembly will not be
produced. A failed required model step is reported as a failure.

## The resume question names the change and keeps your saved work (hash: pending)

What changed: a change after you stopped a harmonization run gave the
question "Type yes to rebuild and run them again". The question named the
cause in general words, for example "the files in Doc/Questionnaires
changed". A yes ran the finds and fills again (billable), and the decided
cards were lost. Now the **resume question** names each change exactly:

    ⚑ Something changed since you stopped.

        Doc/Questionnaires/LFS_2024_annex.pdf was added.
        Your 34 decided cards were made without this file.

      Continue from int_year with your saved work?
      The run checks the decided cards again for free.

      Type yes to continue, or fresh to run the finds and fills again (billable):

(The file name and the counts are an invented example.) The other changes
have their own words: a new prep run gives its date and the rows before
and now, a code update names the variables whose rules changed, a removed
or changed file is named, and a label change names the variables. Several
changes make one block with one line each.

- `yes` builds the inputs again for free and keeps every decided card. Each
  approved card runs again on the new inputs for free. When its numbers are
  the same, it keeps its approval. When they change, the card shows again
  for your decision, and its NOTES say so. A card under rules that a code
  update changed keeps its approval with the note "made under the old
  rules". The skip of a "waits for" card stays too. A card that you
  decided in the Tier 1 run is kept in a run of its agent, and the other
  way round. The run goes on from where you stopped. It sends no model
  request for this.
- `fresh` runs the finds and fills of the changed agents again (billable),
  as yes did before, with the same billable notice. Other agents do not run
  again.
- Any other answer, an empty line and no answer stop the run before any
  paid step, as before. A run with no keyboard (the mailbox) stops.

Every answer goes in a new **start log**
(`Work/harmonization/start_log.jsonl` and `start_log.md`) with its list of
changes, and in one card event `resume_answer` in the **card log**.

Why: the owner, 2026-10-15: "small things would stop it from resuming... It
should not make that decision, instead, it should flag and say, something
has changed... mention what file changed exactly... Then, ask the human
user... should we still continue from where we left off?". He approved the
screen and asked for white space and one non-white color for the action
lines. The question and the Type line have the one question color (cyan)
of every question; the flag block is yellow.

What you will see: the new screen after a change. One dim line per agent
after a yes, for example "DEM: 6 decided cards kept and checked again for
free.", and a flag line when a card shows again. The plan page above the
question still says "nothing" for a changed agent; its owner changes it
next.

## No plan label in the card of a construction that cannot run (hash: pending)

What changed: the card of a proposal that needs a construction the run
cannot do yet now says "a later version of the app" in every case. Before,
a construction with no entry in the list of constructions gave "a later
build". The NOTES line of that card now reads "needed: A later version of
the app that runs this construction." It read "The build that runs this
construction."

Why: the owner, 2026-10-15: "Please make sure that nothing says (build D)
or somethign int he runs". These were the last three such texts.

What you will see: the new words on that card. The test that scans the
texts of the code (test_no_plan_labels.py) now allows no hit.

## 2026-10-16: the confirmation boxes no longer list the yes words (hash: pending)

What changed: the confirmation boxes of the readiness chat, the readiness
run and the doc check no longer end with "Yes, y or yeah all mean yes.
Anything else means no, including Enter." The question under the box still
says "Type yes to ...". The answer rule does not change: every yes word
is a yes, and an empty line or any other answer is a no.

Why: the owner, 2026-10-15: "No need to mention that in the console".
The sentence also named fewer words than the rule accepts.

What you will see: one line less in each box. The prep screen still
shows the sentence in its label box, because that file belongs to the
prep work.

## Reply style: the chats say what they are doing (hash: pending)

What changed: while the readiness, prep, plan or doc-check chat, or wba,
works on your message, one live line says what happens now. It shows
"waiting for the gateway, request 1, 0:05" while a request is out, and a
short step while a tool runs, for example "reading data_check.md",
"running the data check", "running Stata", "calculating" or "moving
LFS_2024.dta". The line has the look of the live line of the card agents.

Why: the owner, 2026-10-15: "in the chat, can we also make sure that when i
ask it to do something, it should update me whats happening".

What you will see: the line during the wait. It goes away before the
reply, before a confirmation box and before a question, so it never covers
one. On a plain screen (a pipe or GLD_PLAIN) each step prints as one line.
The model never sees the line. The live line of the card agents does not
change.

## Reply style: no cut of card notes (hash: pending)

What changed: a note in the NOTES block of a variable card (a limitation,
the evidence it needs, its basis, the Stata note) shows every line. It
showed two lines and ended with "...". On a card that [s] revised, your
message ("set by you in the conversation: ...") folds on as many lines as
it needs. It was cut to one line.

Why: the owner's rule of 2026-10-08: "we don't like trunctation".

What you will see: longer NOTES blocks with the whole text. A message of
many words takes many lines. The question wording in a route chain keeps
its 40 characters (decision B4b-D17).

## Reply style: each line of a reply stays a line (hash: pending)

What changed: every chat shows a reply in the same dim box with white
space, as the readiness and prep chats did: the readiness, prep, plan and
doc-check chats, wba and [s]. In that box each line of the reply now stays
its own line, with a blank line between two lines of text. A list, a table
and a block of code stay together. A table folds a long file name or
variable name onto a second line, in place of cutting it with "...". On a
plain screen (a pipe or GLD_PLAIN) the reply folds at words, near 93
columns, and a long path stays whole on its line. The plain screen removes
"# " and "> " at the start of a line, but a line such as ">15 years: 4,512
people" stays as it is. The old Windows console of [s] shows the same
folded text as the plain screen.

Why: the owner, 2026-10-15: "pick the nicest one... the one wiht the color,
(one of them already has this) and in a box, and uses white spaces". The
box joined short lines into one long paragraph, the plain screen printed
lines of hundreds of characters, and a table cut long names.

What you will see: replies with one fact per line, no cut names in a table,
and no very long lines on a plain screen.

## Reply style: one block of reply rules for every chat (hash: pending)

What changed: the readiness, prep, plan and doc-check chats, wba, [s] on a
card and the comparison reply now end their instructions with one shared
block of reply rules (`Codes/readiness/reply-rules.md`). The agent puts the
answer first. It puts each reason or fact on its own line, with a blank line
between the parts, and it gives every item of a list. It writes as a
colleague who knows the survey, names the file, the variable or the count,
and says what to do next. It writes short, plain sentences, with no stock
opening or closing and no long dash, and it writes "NSO". The old rules
"Answer plainly and briefly. Lead with the answer." and "Answer in plain
text" are gone.

Why: the owner, 2026-10-15: "I dont want any prose limit.. They should
share the same block I agree", and "The propose also sounds a bit like AI".
The chats had no shared rule for the form of a reply.

What you will see: replies that start with the answer and give one fact per
line. There is no word limit. The key, duplicate, fill and label agents,
which answer in JSON, do not change.

## Reply style: one color for every question (hash: pending)

What changed: every line where you type an answer is cyan now. This holds
for the chat prompts ("you> ", "wba> "), the typed yes of a tool, the plan
page question, the questions at the start of a run, the card keys and their
note, the stop question, the token and fetch questions, the questions of
the readiness and prep screens and the doc check, and the [s] question. The
chat prompts were bold magenta, the plan page and card questions were bold,
and the questions of the readiness screens were yellow. The typed yes of
the file verbs of the chats (move, rename, copy, waive and the others), of
the prep tools and of wba had no color. One setting in theme.py holds the
color.

Why: the owner, 2026-10-15: "they should be all consistent, when asking
spawn agent, there is a color right?... make sure we do that".

What you will see: a question looks the same on every screen. Billable
boxes, flags and warnings stay yellow. A plain screen (a pipe or
GLD_PLAIN) shows the same words with no color.

## Reply style: one yes rule at every question (hash: pending)

What changed: every question that waits for a typed yes now takes the same
words. They are yes, y, yeah, yup, yep, sure, ok, okay, yes please and the
other ways to type yes. The plan page, the rebuild, retry and questionnaire
questions of a run, the fresh-run question (--fresh), the stop question of
one variable, the token and fetch questions of a comparison and the classify
question of the doc check read only "yes" or "y" before.

Why: the owner, 2026-10-15: "make sure that yes, y, yeah, yup, etc. is
recognized". A person who types "y" at one question types it at the next.

What you will see: the questions still say "Type yes to ...", and no new
line lists the words. An empty line, "no", "nope", "yes no" and any other
answer still mean no. At the plan page, "y" or "ok" now starts the run. It
opened the planning agent before. The older confirmation boxes that said
"Yes, y or yeah all mean yes" lose that sentence in the next entry.

## 2026-10-15: rebuild the card history of a survey (hash: pending)

What changed: a new free command rebuilds the **card history** of one
survey: `python Codes/harmonization/card_log.py "<survey folder>"`. It
reads the records that the runs already keep in `Work/harmonization` and
writes one **card event** per line, sorted by time, to
`Work/harmonization/card-log-history.jsonl` (or to the file of `--out`).
The events are the accepted proposals and revisions with their check
results, the refusals, the messages of the person, the approvals, the
skips, the retries, the exports, and the requests and tokens of each
attempt. A revision names its parent attempt and the parts of the proposal
that changed, for example "mapping row 4", never the values. The module
also has the event writer for the live **card log**
(`Work/harmonization/card-log.jsonl`), but no run calls it yet.

Why: the owner wants a record of each card, from the proposal through the
talk to the decision, to find the lessons later, for example in
PostgreSQL. This is step 1. Step 2 adds the events that no record keeps
today: the [s] questions and replies, the refused revisions, and the
reasons of the approvals and skips.

What you will see: nothing changes in a run. The command sends no model
request. For each file that it cannot read, it prints one line that
starts with "flag:", skips that file, and goes on. A second run gives
the same event ids, so a database load can skip the events that it
already has. `--merge` adds the events of the live card log. The events
hold names, codes, counts, check results, paths and hashes. The only
free text is the text that the person typed, in `payload.text` of a
`person_message`.

## 2026-10-15: the run names no label of the build plans (hash: pending)

What changed: some texts named a label of the build plans, for example
"build D" or "decision D4". They now say in plain words what the run does.
The unresolved card of a construction that the run cannot do yet ends in
"(a later version of the app)". It ended in "(build D)" or "(a later
build)". The household check line of relationcs says "The run does not do
the household checks of this variable yet." The fresh run no longer says
"(decision D4)". A refusal of the knowledge-base tool no longer starts with
a code such as "R2:". A new test fails when a text of the code names such a
label again.

Why: the owner asked: "Please make sure that nothing says (build D) or
somethign int he runs". A person does not know these labels, and a model
that reads a label can repeat it to the person.

What you will see: the new words on the cards, in the fresh run and in the
replies of the knowledge-base tool. A card saved before this change keeps
the old words in its saved lines, such as the line of a saved check,
because the run does not change a saved record. No contract and no output
schema changed, so no survey gets a rebuild question.

## 2026-10-15: a waiver on a data file moves it to the archive (hash: pending)

What changed: a waiver on a data file in the readiness chat now applies
to a file in `Data/Original` only, directly in it or in a subfolder that
is not an archive. The person gives a reason and types yes once. The
waiver then moves the file to `Data/Original/Archive` with the move of
the entry below, and the file becomes a **waived data file**. The waiver
record keeps the file name, its sha256, the reason, the date and the old
and the new path, in `waivers.json`, `chat_changes.json` and the data log.
No check reads an archive, so data-check, the converter of
harmonization-readiness and harmonization-prep do not see the file after
data-check runs again. The readiness verdict of the chat, the prep gate
line, the long closing of harmonization-readiness and the data-check
report name the file: "LFS_2019.sav: waived by you on 2026-10-15 and moved to
Data/Original/Archive: unreadable copy of the Stata file." When another
program holds the file, the chat says: "Nothing was waived: Windows says
another program is using LFS_2019.sav (for example OneDrive or an open
program). Close it or wait for OneDrive to finish, then ask again."
Nothing moves and no waiver is recorded. A waiver on a data file in any
other folder is not done: "Nothing was waived: a waiver applies to a data
file in Data/Original only. To take <file> out of the checks, move it to
the Archive of its own folder, Data/Original/Archive or
Data/Stata/Archive, with move_file." A waiver on a document in `Doc` works
as before. A revoked data waiver leaves the file in the archive.

Why: the owner waived an unreadable data file that the survey does not
need, and readiness still stopped on it. The owner: "I don't like that its
not flexible to do that". Then the owner set the rule: "the waived data
file is only in Original... and the waived data file goes to Archive,
that should be ensured... so tahat it doesnt affect harmonization-prep".
Before, a waiver on a data file was recorded and settled nothing (the
decision of 2026-10-01).

What you will see: the waiver question shows the move (from, to, reason)
before the yes. After the yes, the file is in `Data/Original/Archive`.
Run data-check again (`rerun_check` in the chat), and the stop is gone.
The verdict and the data-check report list the waived file with its
reason. The vertical screen of harmonization-readiness (the default
screen) does not list it yet, because another build changes that screen
now.

## 2026-10-15: a move in the chat never leaves a copy behind (hash: pending)

What changed: `move_file` and `rename_file` in the readiness chat now
move a file with one rename. When Windows refuses the rename because
another program uses the file, the chat tries again for a few seconds.
If the file is still in use, nothing is copied and nothing changes. The
chat says: "Nothing was moved: Windows says another program is using
<file> (for example OneDrive or an open program). Close it or wait for
OneDrive to finish, then ask again." The data log or the doc log keeps
the failed attempt. A move is recorded only when the file is in its new
place and gone from the old place. When the archive already holds a file
with the same name and the same content, the question says before the
yes: "An identical copy of <file> is already in <archive>, probably from
a move that did not finish." The file then takes the numbered name, as
before.

Why: the owner asked the chat to move an unreadable data file to
`Data/Original/Archive`. OneDrive held the file. The old move copied the
file into the archive and could not remove the original, so the file
stayed in `Data/Original`, data-check flagged it again, and the chat
showed an error. The owner: "It only created a copy." The later message
that the file "cannot move out of Archive" came from the rule that
nothing is ever overwritten: the original was still in `Data/Original`,
so the copy could not go back on top of it. That rule stays.

What you will see: a move of a file in use says that nothing moved and
what to do. A copy left by the old fault is named in the question of the
next move.

## 0.1.0-rc8: read dense questionnaires by question (hash: pending)

What changed: before offering a paid map, code estimates the reading cost.
Light documents stay whole and need no paid map. For dense documents, the
model marks question lines once. Each find can read its own questions with
three lines of context, then read whole pages when needed. Old page maps
still work. Citations still use a page and a quote.

Why: attaching a small but dense PDF to every find repeats a lot of text.
Question pointers can reduce that reading without changing the evidence.

What you will see: the document list says how each file will be read. A
saved map lists questions by section. Yellow lines show a scan, a failed
map, or a page that a find used outside its map. These lines ask no new
question and do not appear on variable cards. A failed question map falls
back to page reading. The free `docmap.py --show` and `--recall` commands
show the maps and their flags. Run `gld update` to install this release.
Updating starts no paid model call; a new question map still asks for the
usual billable yes.

## 0.1.0-rc7: required variables first and a shorter tier 1 run (hash: pending)

What changed: a section command now reviews its missing prerequisites first.
For JOB, this starts with age, then minimum labor age and labor status.
Current approvals are reused. The new `--tier 1` command covers the 13
priority variables plus six supporting variables in one shared find and one
shared fill session, using the existing tools, schemas and colored cards.

Why: starting a job section used to leave its cards waiting for labor status.
A shortened run also needed to share its questionnaire work across sections,
instead of opening a separate agent for each section.

What you will see: the plan names the required variables or the tier 1 list.
Tier 1 allows up to 10 find requests and 20 fill requests; these are limits,
not a promised bill. You still review each card, and calculations use approved
parents. Skipping a required parent leaves its children waiting. Saved tier
approvals can be reused by section and full runs, and vice versa. These
selected runs end after their cards; the full run or `--export-do` handles
the final do-file. No paid call starts merely because the software updates.

## 0.1.0-rc6: match codebook entries by meaning (hash: 5d6c1036)

What changed: the agents can connect a codebook entry to a data column even
when their names differ. Find can record the suggested column and its reason.
Fill receives all relevant extracted entries, including entries whose matches
are still uncertain, and evaluates the wording, labels, response codes and
survey context. Printed identifiers and data column names remain separate.

Why: the handoff previously dropped an entry unless its printed name matched
a shortlisted data column. Useful value labels could disappear before the
agent had a chance to reason about them, including in the labor-status step.

What you will see: the agent can explain a supported connection between
differently named entries and columns. The card retains the source document,
page or sheet for recovered labels. Similar names or codes alone do not prove
a match. Existing saved proposals are kept; use the card conversation to
reconsider one. This update does not start a paid run automatically.

## 0.1.0-rc5: shared arithmetic for numeric variables (hash: 81d0443a)

What changed: arithmetic is available to every active numeric GLD output,
including integer variables and numeric category codes. The initial agent
and the change agent receive the same capability. There is no separate list
of variable names to enable for a calculation. The schema builder derives
the capability from the variable's output type.

Why: the earlier code limited arithmetic to a few named variables. A simple
request could fail even though the calculation engine already knew how to
perform it. Adding weights fixed one case but kept that unnecessary limit.

What you will see: request a numeric formula in the variable's conversation.
The agent submits a revised proposal, code recalculates the result, and the
card shows the formula, missing-value counts and updated statistics. GLD
definitions, category and integer checks, missing handling and source
preservation still apply. Labor-status calculations retain the labor-age
rule. The exported Stata code uses the same formula. Updating an existing
survey may ask to rebuild affected section payloads; the prompt identifies
the decisions that need fresh review and keeps their earlier files.

## 0.1.0-rc4: arithmetic for survey weights (hash: 0e741a8c)

What changed: the agent can use the existing arithmetic operation for
weight and weight_q, including a documented source weight multiplied by
1000. Monthly source weights continue to use weight_q. The contracts,
output schemas and prompt agree on the available operation. The weight
card shows the formula and missing-value counts, and asks the person to
review its scale and time basis alongside the resulting totals.

Why: the earlier arithmetic implementation enabled wages, hours and
unemployment duration, but left out weights. The older weight schema
advertised a calculation form that the live workflow could not execute,
and its checker assumed only copying or division by period count.

What you will see: after gld update, the weight agent can propose the
calculation, run it locally, and show the result for review. Approved code
uses the same formula in the exported Stata do-file. Missing weights stay
missing under the blank rule, existing source weights are preserved before
replacement, and a scale conversion does not silently change a period
weight into an annual weight. A saved Survey payload needs rebuilding for
the changed schemas; the prompt lists prior decisions that will not be
reused and keeps their files. Tests cover both weight variables in Python
and real Stata.

## 0.1.0-rc3: include and check runtime reference files (hash: 4201affc)

What changed: the installer includes runtime Markdown and all 53 GLD skills
with their companion references, templates and scripts. It checks live
document-classifier configuration and prompt rendering locally, reads the
skill catalog, classification tables, schemas and canonical Stata template,
and refuses activation if those resources cannot be loaded.

Why: the release filter omitted PROMPT_VERSIONS.md, which the document
classifier requires, and the skills folder, which wba reads. Installation
and command-help checks had not exercised either reader. The repository's
existing .gitignore was not the cause and has not changed.

What you will see: gld update installs the corrected package. Readiness can
pass the prompt-version check, and wba can read its GLD procedures. Setup and
doctor now check the bundled resources without model calls. Bank sign-in,
licensed Stata and Office remain supplied by the laptop.

## 2026-10-12: correct the Windows installation package (hash: pending)

What changed: installation candidate 0.1.0-rc2 includes the latest do-file
export and Stata test-run changes, with a new manifest covering every packaged
file. The installation guide explains how to retry a stopped installation.
Release checks now verify and install the actual published checkout on both
supported Windows Python versions, and documentation changes trigger checks.

Why: the installation guide was edited directly on gld-stable after rc1 was
packaged. Its checksum no longer matched, so setup correctly stopped. Updating
the old manifest would also break update checks for people already using rc1.

What you will see: the corrected package passes the release-file check and
continues setup. Existing users can use gld update. A stopped installation can
pull the corrected package into its source folder and rerun install.py. The
original release tag and strict file checks remain intact.

## 2026-10-12: finish the survey with a logged Stata test run (hash: pending)

What changed: after the last GLD variable is reviewed, harmonization
creates the draft do-file and tests it automatically. If the generated
code breaks, an agent can propose a mechanical fix and test a new draft.
The agent uses the existing World Bank connection, with at most 10 model
requests, 3 repair drafts and a stop after 3 requests without progress.
It cannot change approved survey decisions or skipped variables.

Why: the last variable should lead straight to a usable do-file. An error
should come with its Stata log and a repair attempt, rather than leave the
person to find where execution stopped.

What you will see: “You have reached the last GLD variable,” followed by
creating the draft, running Stata, updating code when needed, and saving
the verified file in Programs under its standard GLD name. Every draft,
patch and local Stata log stays under Work/harmonization/full-test-run.
Publication requires matching assembly, approved values and labels. Failed
or unresolved work stays there with a report; existing Programs files are
not overwritten. The start screen discloses possible billable repairs.
The published 0.1.0-rc1 installation still needs a later release to gain
this feature.

## 2026-10-12: export the approved survey to one Stata do-file (hash: 26ce5419)

What changed: `harmonization "<folder>" --export-do` combines the approved
prep assembly and variable blocks in the standard GLD template. The whole
survey run also offers this after review. Prep's progress messages are
left out; transformations that affect the data are retained. The exporter
uses saved work and makes no model calls.

Why: reviewing separate variable cards did not produce a complete program
that could be run in Stata alone. A combined program also needs a check
that its assembly, variable order and template cleanup preserve the
approved values.

What you will see: a candidate and report under Work/harmonization/export.
Local Stata checks compare actual datasets with the approved assembly and
Python results. A complete candidate that passes goes to Programs without
overwriting an existing destination. Unresolved or unverified work stays
in Work. Explicitly skipped variables stay missing. This source change
requires a later installation release; it is not in 0.1.0-rc1.

---

## 2026-10-10: the plan page tests load pandas before they forbid process starts (hash: pending)

What changed: the plan page tests check that the plan page starts no other
program. Before that check begins, the test fixture now asks Python's
`platform` module for the system version one time, and it loads `pandas`
and `pyreadstat`. The check itself did not change: a program that the plan
page starts still fails the test. The change is in the tests only
(`Codes/harmonization/tests/plan_fixtures.py`).

Why: in the ninth laptop proof (request 20261010-142052-kb-dry-run), 32 of
the 33 C7 files passed. One plan page test failed on the laptop only. The
new message of the test named the cause: the first load of `pandas` (through
`pyreadstat`) asked `platform` for the Windows version, and on the laptop
`platform` answered by running `cmd.exe /c "ver"`. The plan page did not
start that program. This is also the cause of the two starts of the seventh
proof. The Mac has an older `pandas`, which does not ask `platform`, so the
Mac never showed the fault.

What you will see: nothing changes on the screen. The next laptop proof
should pass all 33 C7 files.

---

## 2026-10-10: the plan page tests compare the survey path the same way on Windows and on the Mac (hash: pending)

What changed: the plan page tests now compare the path of the assembled
dataset the same way on Windows and on the Mac. Before a test compares a
screen with its golden file, it writes `<root>` for the test folder. It now
also writes `/` between the parts of each path under `<root>`. A backslash
anywhere else on the screen stays. The change is in the tests only
(`Codes/harmonization/tests/test_plan_page.py`). The plan page itself does
not change, and no golden file changed.

Why: in the eighth laptop proof (request 20261010-123012-kb-dry-run), 32 of
the 33 C7 files passed. In `test_plan_page.py`, eight golden checks failed
on the laptop only. Windows shows the path as
`<root>\GEO_2024_LFS\...\assembled.dta`, and the golden files hold
`<root>/GEO_2024_LFS/.../assembled.dta`. The page is correct: a Windows
person sees a Windows path. `test_run_plan_page.py` passed on the laptop,
because its page shows the dataset without the path.

The seventh laptop proof saw two process starts in the plan page tests. The
eighth proof saw none. The cause is still not known. If a start happens
again, the message of the test names the command and the code that started
it.

What you will see: nothing changes on the screen. The next laptop proof
should pass `test_plan_page.py`.

---

## 2026-10-10: chat replies look the same with every version of rich (hash: pending)

What changed: the chat replies now look the same with every version of the
rich library, the code that draws the styled screens. This applies to the
readiness chat, the prep chat and the [s] card conversation. The reply
uses one fixed set of markdown styles, the styles of rich 13.7.1, in
`Codes/readiness/ui.py`. rich is not pinned, and no golden file changed.

A plan page test that sees a process start now names the command. For each
start, the message gives the command, the line of the repository code that
made the start, and the lines of library code under it. As before, any
start fails the test.

Why: in the seventh laptop proof (request 20261010-103252-kb-dry-run), 31
of the 33 C7 files passed. Two files failed on the laptop only. The laptop
has a newer rich, and newer versions changed the markdown styles. So in
`test_card_talk_followups.py` the list bullets of a reply were bold white,
and the approved screen has bold yellow. In `test_plan_page.py`, nine tests
failed with "the command started a process: subprocess.Popen,
subprocess.Popen". On the Mac no process starts, and the message did not
say which code started what. The cause is not known yet.

What you will see: the list bullets of a reply are bold yellow on every
computer, as on the approved screen. The next laptop proof should pass
`test_card_talk_followups.py`. `test_plan_page.py` can still fail there,
because this change does not stop the start. Its message then names each
command and the code that started it.

---

## 2026-10-10: the KB draft tests behave on Windows as on the Mac (hash: pending)

What changed: every harmonization test now runs with a console that takes
the theme, as on the Mac. A new file, `Codes/harmonization/tests/conftest.py`,
does this for each test. A test that checks a console that refuses the theme
still sets that itself. A stream that is not a terminal still gets the plain
form.

pytest now prints the stack of every thread only when one C7 test runs
longer than 300 seconds (before: 60 seconds). A file limit shorter than 900
seconds still gives a third of that limit.

When C7 fails, the output part of the message now has, for each failed file
in the order of `KB_TESTS`, a line "== <file> ==" and the last 40 lines of
that file. With more than four failed files, each file shows fewer lines, so
the output part stays within 200 lines. An exit code above 255 also shows in
hex, for example "exit code 3221225477 (0xC0000005)".

Why: in the sixth laptop proof (request 20261010-083256-kb-dry-run), C7 sent
the output of each test file to a pipe. On Windows, the console of a pipe
refuses the theme, so the tests of the styled screens got the plain form.
Four files failed on the laptop only: `test_run_plan_page.py`,
`test_plan_page.py`, `test_lstatus_snapshot.py` and
`test_card_talk_followups.py`. On the Mac, the same refusal made 12 tests of
these files fail, and with the new file they pass.

In the same proof, a fifth file, `test_band_midpoint.py`, crashed after
129.3 seconds (exit code 3221225477, an access violation). On the laptop a
normal test can run longer than 60 seconds, so the stack print came during
normal tests. A stack print while other threads run is a likely cause of the
crash, but this is not proven. The output part of that message showed only
the last 40 lines of all failed files together. So it showed only
`test_run_plan_page.py`, and the crash had no line.

What you will see: the next laptop proof should pass these four files. If
`test_band_midpoint.py` crashes again, the stack print was not the cause,
and the message then shows the last lines of that file. The tests on the Mac
do not change.

---

## 2026-10-10: the KB draft runs its test files four at a time (hash: pending)

What changed: in the knowledge-base chain, C7 now runs the test files of
`KB_TESTS` at the same time, four at a time (half of the processors of the
computer, at most four). Each file still has its own pytest process and its
own time limit. The files start in the order of the list. The line of each
file still names the file, but the lines of the files can now mix. A file
that fails does not stop the other files. A file that does not end in time
stops C7 at once and ends every file that still runs. The stop message also
names the files that it stopped. The counts and the outputs keep the order
of the list, so the result is the same for every order in which the files
end. The time limits also changed: one file has 900 seconds (before: 300),
all of C7 has 2400 seconds (before: 1200), and the whole dry run has 3000
seconds (before: 1650). The mailbox command `kb-dry-run` now stops after
3300 seconds.

Why: in the fifth laptop proof (request 20261010-070434-kb-dry-run), the
laptop ran the C7 test files 14 to 25 times slower than the Mac. One file
at a time, C7 needed about 40 minutes on the laptop. On the Mac, three runs
of the four-at-a-time C7 on a clean draft passed, and the draft had no
changed or new file after each run.

What you will see: the next laptop proof shows the C7 lines of several files
mixed, and C7 should end sooner. That proof measures how much sooner.

---

## 2026-10-10: a C7 test that hangs shows where it waits (hash: pending)

What changed: in the knowledge-base chain, each C7 test file now runs with
pytest's `faulthandler_timeout`. When one test runs longer than 60 seconds
(or a third of a shorter file limit), pytest prints the stack of every
thread. The dump does not fail the test. The stop message keeps the last 200
lines of the output, so the stack is in the report. pytest 9 also adds the
counts of `subTest` ("7 subtests passed") to its count line, and the chain
now reads that line. A C7 file with no pytest count line now shows "no tests collected"
(exit code 5) or "no pytest count line", with its exit code and its last
line. Before, both cases said "no tests ran".

Why: in the fourth laptop proof (request 20261010-060801-kb-dry-run),
`test_band_midpoint.py::TheWageRunTests::test_the_band_card_and_the_unit_card`
did not finish in 300 seconds on Windows. On the Mac it takes 6 seconds.
The run named the test but not the line where it waited. Three files also
said "no tests ran" after 22 to 61 seconds.

What you will see: the next laptop proof shows the line where a hanging test
waits, and the real end of each file with no count line.

---

## 2026-10-10: the KB dry run shows each step as it runs and stops itself in time (hash: pending)

What changed:
- `Codes/harmonization/kb_change.py` prints a **progress line**
  (GLOSSARY.md) when each step of the free chain starts and when it ends,
  with the seconds, for example "C0 base check: passed (24.2 s)". The KB
  dry run prints each line at once, so the output of the mailbox command
  shows how far a stopped run got. A KB draft in a chat shows the same
  lines as dim lines.
- C7 runs each test file of `KB_TESTS` in its own pytest process. A line
  names each file when it starts and when it ends, for example "C7 tests:
  file 5 of 33 test_x.py: 12 passed (3.1 s)". Each file has 300 seconds,
  and all files of C7 have 1200 seconds (before: 1800 seconds for the one
  run of all files). A file that does not end in time stops C7. The
  message names the file, its time limit and the files that passed, and
  the last lines of its output name the test that ran. A failed file does
  not stop the next files, and its message has the same form as before.
  When every file passes, the count line adds up the files, so the checks
  and the panel look as before.
- The KB dry run has 1650 seconds from the fetch to C8. Each step, each
  test file and each git command gets the time that is left. Then the dry
  run stops itself and prints its report (the times and the sign-in
  check) before the mailbox command stops it at 1800 seconds.
- `Codes/readiness/code_change.py` ends the child after taskkill in every
  case, and it waits for the end with a time limit of 30 seconds. Before,
  a taskkill that failed with an exit code only left the child alive, and
  the wait had no limit.
- Two test helpers gave Stata the flag "-b" on every system:
  `Codes/harmonization/tests/test_skip_aware_routes.py` and
  `Codes/harmonization/tests/test_run_stata_parity.py`. Six C7 tests use
  them when `GLD_STATA_EXE` is set. On Windows they now use "/e", which
  runs the do-file and exits. On Windows, "/b" waits for a dialog.

Why: the third laptop proof (K4 run 3, request 20261010-034315-kb-dry-run)
passed the early steps and then ran until the mailbox command stopped it
at 1800 seconds (exit code 124). Its output held only the two lines of the
mailbox command, because the dry run printed its report only at the end.
C7 had the same limit as the mailbox command, 1800 seconds, so the mailbox
command always stopped first, and nothing named the step or the test file.
A search of the C7 test files and the modules they import for code that
can hang only on Windows found the Stata flag above. It found no other
certain cause.

What you will see: the next KB dry run on the laptop (K4 run 4) prints a
line for each step and each C7 test file while it runs. If a test file
hangs, C7 stops after 300 seconds for that file and names it, and the dry
run still prints its whole report before 1800 seconds. When every step
passes, the result looks as before. On this Mac the 33 C7 files take
about 2 minutes one by one.

---

## 2026-10-10: the laptop audit check no longer stops on a backslash path (hash: pending)

What changed: every **git object name** (GLOSSARY.md) of the
knowledge-base chain has "/" in its path on every system.
- `Codes/harmonization/schema_catalog.py` has two small functions,
  `git_path()` and `git_object()`. They put "/" between the folder names.
- `Environment Prepping/GLD Schema/build_contract_output_audit.py` uses
  them. It found the page of a deferred variable such as `isced_version`
  with a Windows path, and it gave that path with "\" to `git show`.
- `schema_catalog.py` and `Codes/harmonization/kb_change.py` use
  `git_object()` for each file they read from a commit. Their paths had
  "/" already, so nothing else changes for them.
- The C0 message of `kb_change.py` names each changed file whole. It cut a
  character of the first name and put the names in quotes. The C8 message
  "files changed outside the commits" has the same fix.
- `Codes/harmonization/tests/test_card_talk_followups.py` is one of the
  test files of C7. It now loads on Windows. Windows has no `pty` and no
  `termios`, so the file stopped at its imports there. Two tests of a real
  terminal need them and skip on Windows. Six tests press Ctrl-C with
  `os.kill`, which on Windows ends the whole test run, so they skip on
  Windows too. On the Mac all 48 tests of the file run as before.
- New tests give the chain Windows paths, and with the old code they show
  the laptop error. A test reads the four chain modules and finds any file
  name in a commit that does not come from `git_object()`.

Why: the second laptop proof (K4, request 20261010-021158-kb-dry-run)
passed the C0 build, and then the audit check stopped. git answered
"fatal: path 'Environment Prepping\GLD Schema\SUR\VAR-isced_version.md'
exists on disk, but not in 'b01a198...'" and exited with code 128. The
path in `<commit>:<path>` must have "/", but Windows writes "\". A search
of the chain for other faults that show only on Windows found the C7 test
file above.

What you will see: the audit check of C0 on the laptop no longer stops on
a backslash path, and C7 can load each of its test files there. The next
KB dry run (K4 run 3) shows the result. If the base check finds changed
files, the message names each file in full. On this Mac a build and an
audit give the same bytes as before, so no contract changes, and no agent
asks the rebuild question.

---

## 2026-10-09: the catalog build and the audit write LF line ends on Windows too (hash: pending)

What changed: every file that the knowledge-base chain writes now has
**LF line ends** (GLOSSARY.md) on every system.
- `Codes/harmonization/schema_catalog.py --build` writes each contract and
  each output schema with LF line ends.
- `Environment Prepping/GLD Schema/build_contract_output_audit.py` writes
  its four files (the audit JSON, CSV and Markdown, and the extract of the
  official manual and template) with LF line ends.
- `Codes/harmonization/kb_change.py` writes the lines of its ledger,
  `kb_changes.jsonl`, with LF line ends. It wrote the pages, the two policy
  files and the KB record with LF line ends already.
- A new test emulates the writes of Windows on any system. It runs the
  build, the audit and one **KB dry run** of an INVENTED change in a copy
  of the repository. The files must have the bytes of the commit, and git
  status must be clean. Without the LF setting, the same test shows the
  laptop result.

Why: the laptop proof (K4, request 20261010-004434-kb-dry-run) stopped at
C0, the base check. After the build on harmonization-2 itself, git status
listed all 51 contracts and all 51 output schemas as changed. Python on
Windows writes **CRLF line ends** in a text file, unless the code asks for
LF. The repository says `* text eol=lf`, so git status lists a file whose
only change is its line ends, although git diff shows nothing.

What you will see: a catalog rebuild on Windows no longer marks every
contract as changed. The laptop proof can pass C0. On this Mac the build
gives the same bytes as before, so no contract changes, and no agent asks
the rebuild question.

---

## 2026-10-09: the knowledge-base tool drafts, checks and proposes a KB change (hash: pending)

What changed: a new tool for a **KB change** (GLOSSARY.md). No conversation
offers it yet. The next build (K3) adds it to [s].
- `Codes/harmonization/kb_pages.py` reads one structured change of the
  **knowledge base**: six operations on the VAR pages, the same edit on the
  other pages of the family (`also_on`), and the statements. It refuses a
  change that it cannot apply safely (R1 to R8). Examples: an anchor that
  is found twice, a text with a table row, or a quote that is not in a
  message of the person. It flags what the person must read (F1 to F5).
  Code writes the history row of each page, and the person's words in front
  of a "User decision" statement.
- `Codes/harmonization/kb_change.py` holds the two tools. `read_knowledge`
  reads the pages of a variable, its statements, or a search, at
  origin/harmonization-2. `propose_kb_change` makes a **KB draft** in its
  own working copy and runs the **free chain** C0 to C8. Then a red box
  shows the pages, every statement in full, the checks, the flags and the
  cost. Only a typed yes pushes the new **KB branch** and opens a pull
  request into harmonization-2. When GitHub does not open it, the answer
  gives the compare link. The tool never merges.
- `python Codes/harmonization/kb_change.py --redraft kb/<name>` makes the
  **redraft** of a recorded KB change on a new branch.
- `python Codes/harmonization/kb_change.py --dry-run` is the **KB dry run**
  for the proof on the laptop (K4). It pushes nothing.
- The text of each KB pull request says: merge with "Create a merge commit"
  only.
- The tests of the chain (C7) are 33 files. The spec named 29 files and
  `test_kb_pins.py`. Its own rule also names `test_card_talk_followups.py`,
  `test_lstatus_snapshot.py` and `test_run_plan_page.py`, which compare
  golden files, so the list holds them too. A test keeps the list complete.
- Rule 5 of this file: the entry of a KB change goes into its own file,
  `kb-changes/<name>.md`, and not into this file.

Why: Owner, 2026-10-09: "I want to create a way for the agents, all of
them, to refine the knowledge base, the VARs, make a pull request, update
contracts, and show it to me". For the entry of each change the owner chose
"Its own file (Recommended)", for the merges "You, merge commit only
(Recommended)", and for the build "Yes, build and push (Recommended)". This
is K1 and K2 of that build.

What you will see: no change in a run yet. A person can run the dry run or
a redraft by hand. On this Mac, the dry run on a copy of the whole
repository took 106 seconds. The 668 tests of the 33 files took 91 of
them.

---

## 2026-10-09: every active VAR page has a pin (hash: pending)

What changed: the **pins** (GLOSSARY.md) of the **VAR pages**.
- `Environment Prepping/GLD Schema/schema-sources.json` now has a pin for
  each of the 51 active variables. The 36 pages that had no pin are pinned
  to the commit that their contracts read already: b01a198 on the branch
  `feat/variable-domain-tools`. The 15 old pins did not move. The map is
  sorted by name.
- `contract-output-audit.json` names the same pins. No other part of it
  changed. No contract and no output schema changed by one byte.
- Eight tests in seven files changed. Each has a CHANGED note:
  - `test_schema_contract_audit.py`: the exact set of pins is now every
    active variable, plus subnatidsurvey and empstat_2.
  - `test_labor_var_pages.py`, `test_apprentice_rule_pages.py` and
    `test_minimum_age_pages.py`: the two pages of a rule no longer must
    share one pin. Each page keeps its own pin checks. potential_lf now
    has a pin, and it is b01a198.
  - `test_ocusec_international_page.py` (two tests) and
    `test_own_use_page.py`: they compare the old page with the page of the
    rule commit (d1ffc48, f625263). Before, a correct later change to the
    page failed them.
  - `test_lstatus_column_index.py`: the byte test of the fill and find
    openings puts one mark in place of each contract and each page hash,
    then compares every other byte. A new test proves that the mark hides
    an invented contract change and not a change of the instructions.
  The tests that hold the sentences of your rules did not change.
- A new test file, `Codes/harmonization/tests/test_kb_pins.py`, checks
  every pin: each active page has one, it names a commit of the repository,
  a pin on harmonization-2 is in the history of the branch, the page at the
  pin is the page in the tree, and the contract names the pin and the hash
  of the page.

Why: Owner, 2026-10-09: "I want to create a way for the agents, all of
them, to refine the knowledge base, the VARs, make a pull request, update
contracts, and show it to me". This is the first step (K0) of that tool. To
"Pin every active page once", the owner answered "Yes, as recommended".
With a pin for each page, a change to the page of one variable changes only
the pin line of that variable. So two such changes of different variables
do not touch the same lines.

What you will see: no change in a run. No contract changed, so no agent
asks the paid rebuild question after a pull. A squash or a rebase of a pull
request that moves a pin now fails `test_kb_pins.py`, so merge such a pull
request with "Create a merge commit".

---

## 2026-10-09: the doc check can write a missing provenance ReadMe (hash: pending)

What changed: the **ReadMe writer**. When the doc check says "No ReadMe"
and a person is at the keyboard, it now offers to write the file.
- After the message, the doc check asks "Write the ReadMe now? I ask three
  short questions. (y / Enter)".
- The three questions are the classification (`[1] OFFICIAL_USE`,
  `[2] CONFIDENTIAL`), the data access (`[1] datalibweb`,
  `[2] official website`, `[3] other`) and additional information. The
  additional information is optional, and Enter skips it. An answer that
  is not a number of the list asks again.
- The code fills the template `Environment Prepping/Where is this data
  from - ReadMe.txt` line by line. `Classification_code` follows from the
  classification (OUO or CONF), and `Classification_last_updated` is today.
  The bracketed placeholder of the template is never written.
- The screen shows the whole file, then asks "Write this file? (y /
  Enter)". Only a yes writes `Doc/Technical/Where is this data from -
  ReadMe.txt`. An existing file is never overwritten.
- In harmonization-readiness, the doc check then reads the survey again,
  shows its screen again and goes on with the filing in the same run.
- At the gate of harmonization-prep, the same questions come when the last
  doc check is BLOCKED by a missing ReadMe. After a write, the doc check
  runs again (free from the answer cache), and the rule decides on the new
  record. Prep still files nothing, so documents that wait for a filing
  stay for harmonization-readiness.
- The document log holds the consent and the line "Wrote the provenance
  ReadMe ...". No model is called.

Why: the owner, 2026-10-09: "when there is a missing Readme, can you allow
an agent to write it? Like it iwll just ask me for the classification, data
access and additioanl information". The owner approved the mockup and chose
code questions with no model call.

What you will see: Enter, a no or a closed keyboard writes nothing, and the
message "Nothing is filed until it is there." stays true. A run with
`--no-ask` or `--live` and the chat's `run_doc_check` ask nothing and write
nothing. A run with no keyboard, such as a remote mailbox run, writes
nothing.

---

## 2026-10-09: the label review takes "all" (hash: pending)

What changed: the **label review** (GLOSSARY.md) of prep has an answer that
approves every label at once.
- The first question names the counts, for example "66 labels are
  proposed: 12 exact, 54 from the documents (9 marked unsure).", and asks
  "Type all to accept all 66, exact to accept the 12 exact ones, or Enter to
  review each label". With no exact label, it offers all and Enter only.
  Before, the first question offered exact only, and only when a label was
  exact.
- Each label asks "[a]ccept, [e]dit, [r]eject, all for the 41 left, or Enter
  to defer". There, all accepts that label and every later label with no
  answer yet. The answers of the labels before it stay.
- The question before the write says how many accepted labels are **marked
  unsure** (GLOSSARY.md), for example "Ready to record 66 accepted (9 of
  them marked unsure), 0 edited, 0 rejected, and 0 deferred label(s)." With
  no such label, that part is left out.
- The typed yes stays: nothing is written before it. After it, one line
  says "Wrote 66 label decisions." Back undoes an all as one answer.
- `--apply-proposed-labels` does not change: it asks nothing and accepts
  the exact labels only.

Why: the owner, about "Do you want to add labels?" in prep: "it asked me to
approve each one by one... there should be an option to approve all." The
owner approved the mockup ("Yes, as shown (Recommended)").

What you will see: one answer, all, and then the typed yes, in place of one
answer for each label. A long first question takes two lines.

---

## 2026-10-09: the label fill says what it is doing (hash: pending)

What changed: while the label fill of prep runs, its live line says what
happens, as the live line of the section agents does. Before, it said only
"waiting for the model" and the time.
- The line names the batch, the request and the step with its seconds, for
  example "batch 2 of 4 · request 3 · reading pages 12-15 of q.pdf (0:42)".
  The steps are the **start steps** (GLOSSARY.md: "signing in", "preparing
  the request"), "waiting for the gateway" while a request is in flight,
  and the tool steps ("searching the questionnaire", "reading pages 12-15
  of q.pdf", "reading dict.xlsx", "checking the labels").
- The first line says the plan, for example "74 variables need labels: 4
  batches of up to 20."
- After each batch one line stays: "ok batch 1 of 4: 18 labels proposed, 2
  not found (2:10)". A batch that stops gives "flag batch 3 of 4 stopped:
  GatewayError (1:05)".
- The fill ends with one line: "ok Labels done: 66 proposed, 8 not found, 4
  batches, 23 requests (8:40)".
- A sign-in that takes more than 20 seconds prints "The WB sign-in is slow
  or waiting. Look for a Microsoft sign-in window (Alt+Tab)."
- A screen that is not a terminal (a pipe, the mailbox console.log) gets
  one step line for each change, with the clock time in front.
- The lines hold names, page numbers, counts and error types only. No label,
  wording or search text reaches them. Nothing else of the fill changes.

Why: the owner waited a long time on "waiting for the model" and said:
"maybe it should provide update on wahts happening like whats in the
section agents...". The owner approved the mockup ("Yes, as shown
(Recommended)").

What you will see: the LABELS block of prep shows the batch, the request
and the step of the label fill while it runs, one line for each batch, and
one end line.

---

## 2026-10-09: the harmonize-compare page shows five source groups (hash: pending)

What changed: the page of `harmonize-compare` puts each agent variable in
one **source group**, by what happened to its source variables.

- 1, same source name: the source variables have the same name and the
  same content in the two years.
- 2, same source name, changed content: a source variable has new codes,
  new value labels, new label words or other changed statistics, or the
  reference logic tests a code that the new year does not have. A sort
  or group key with new codes also puts the variable here. Its class
  does not change.
- 3, changed source name: the NSO renamed a source variable. The row
  gives the name in each year.
- 4, no source in the reference year: the reference codes the variable with
  no source variable (a constant, for example), or leaves it missing. This
  group also lists each **new source variable** of the new year with its
  label. Code never pairs a new source variable with a GLD variable. The
  agents read it in the find.
- 5, lost source: a source variable is gone, or its name now holds a new
  question. A "kept:" line names the inputs that stay.
- A variable goes to the group of its most serious input: lost, then
  renamed, then changed content, then the same source. Each row says what
  comes next: "code card", "agent", "review" or "redo". A review row adds
  one reason line. One line names the 13 variables that code builds in
  every run.
- The section "check before you run" holds the flags of the run: the
  assembly lines, the questionnaire copies, the age of the harmonized file
  with the rows that the code cards matched, the gate refusals, the label
  words, the source variables that no block reads, and the limit of reuse.
- A new source variable (NN) has the severity `flag` in `comparison.json`.
  It had `none`. Section 4.3 of `report.md` gives each added variable with
  its label, and says that each one is a flag. `plan.json` and the classes
  do not change.
- On a terminal the page has the colors of the plan page and the cards:
  blue rules, bold group titles, blue GLD names, green "code card" and
  "ok", yellow "review" and "flag", red "redo". A pipe, a file and the
  mailbox console.log get the same words with no color.

Why: the owner, 2026-10-09: "1. Variables that are the same name ... 2.
Variables that changed names ... 3. New and relevant source variables ...
4. Lost variables and not changed name ... Are we missing anything?", and
"i like that minimalist and colored". The owner approved the layout ("Yes,
as shown"), the list of new source variables ("List them, agents decide")
and their flag.

What you will see: on GEO 2023 (V03) and GEO 2024 the page says "GEO 2024
can reuse 27 of the 38 agent variables of GEO 2023. Code builds 12 cards.
The agents write 26: 9 to review, 2 from zero." Group 1 holds 25 variables,
group 2 holds 4 (wave, empstat, firmsize_l, firmsize_u), group 3 holds
none, group 4 holds 7, and group 5 holds lstatus and wage_no_compen. The
lines "Redo", "Review", "Renamed", "Raw variables" and "Notes" are gone.

---

## 2026-10-09: a calculation may run for 6 minutes (hash: pending)

What changed: `run_calculation` stops a calculation after 360 seconds (6
minutes). Before, it stopped after 120 seconds (2 minutes).

Why: on the WB laptop, two calculations on BGD 2016 QLFS (493,886 people,
with the data in OneDrive) both stopped at about 122 seconds with
`timed_out`, and the card conversation then stopped after 3 requests with
no progress. The owner asked on 2026-10-09: "ok i think you should first
increase the limit to 6 minutes."

What you will see: a slow calculation gets up to 6 minutes before it
stops. A calculation that still runs too long shows `timed_out` as
before. The limit of 5 calculations in one message does not change, so
one message can now wait up to 30 minutes for calculations.

---

## 2026-10-09: harmonize-compare reuses industry_orig and keeps code 0 as a code (hash: pending)

What changed: the **draft** of a reused `industry_orig` card now names its
source column and says that code 0 stays a code. The output schema of
`industry_orig` needs these two facts. The draft did not give them, so the
**fidelity gate** refused every `industry_orig` draft with "failed local
validation (ValidationError)".
- The reused card keeps each source code. A zero code stays a zero code.
- In the run, the card names the source column of the new year.
- A reference block that makes code 0 missing, or gives code 0 another
  code, fails the check of the draft. The variable then goes to its agent,
  and the page gives a Gate flag line for it. Only a cited document can
  make code 0 missing, and a reused card cites no document.
- The other reused cards do not change. A text variable that the reference
  recodes to numbers (for example `wave`) still goes to its agent.

Why: the owner, 2026-10-09: "Build, push after checks". The rule of
2026-09-27: "Zero is preserved unless cited source documentation identifies
it as missing".

What you will see: on GEO 2023 (V03) and GEO 2024 the page says "Code
builds 13 reused cards. 25 variables go to their agents." The new one is
`industry_orig`, with 71,062 of 71,062 reference rows equal in the gate.
The flag line "Gate industry_orig" is gone. The note of 2026-10-07 that the
gate refused industry_orig no longer holds. Run harmonize-compare again (it
is free) to get the new plan. A plan from before this change still sends
`industry_orig` to its agent.

---

## 2026-10-09: the doc-check agent knows the finding that you opened it from (hash: pending)

What changed: the doc check gives the agent the **finding context**, the
findings that its screen showed before the agent question.
- At the year question, `a` opens the agent with that one file: its name,
  "document year mismatch" and the reason that the screen showed.
- The first agent question gives the files that the screen holds for a
  person (BL and HR), at most 10. When there are more, the agent gets
  their count, and the review table lists them.
- The agent question after a failed action or a failed filing gives that
  file and the failure line.
- The chat (`readiness_chat.py`) has a new option, `--context`, that
  carries the findings. It sends nothing by itself.

Why: on 2026-10-09 the owner ran harmonization-prep on a survey. The doc
check said "BBS Class Code.pdf: document year mismatch" and asked "Waive
it, open the agent, or leave it?". He typed `a`, then "what is this
document". The agent answered "Which document do you mean?", because the
chat did not know the finding. The owner: "it didnt capture the prior
context".

What you will see: under the title box of the agent, before the line
"Answering sends report text", one line for each finding, "The agent
knows the finding: <file>, <finding>.", and its reason on the next line.
Long lines wrap at words, and no line is cut. A question like "what is
this document" then refers to that file. The findings go to the gateway
with your first message and stay in the conversation. They hold only
these lines, never a page of a document or a data value. An agent that
opens with no finding looks and works as before.

---

## 2026-10-09: every labor variable takes its lstatus group, and the card flags the answers outside it (hash: pending)

What changed: the universe of each labor variable is its **lstatus
group** (GLOSSARY.md), on every card, and the do-file blanks the values
outside the group.
- One table gives the groups, from the three universe checks. The
  employed group (lstatus = 1) holds empstat, ocusec, contract,
  underemployment, firmsize_l, firmsize_u, whours, wage_no_compen,
  unitwage, industry_orig, industrycat_isic, industrycat10, occup_orig,
  occup_isco and occup. The unemployed group (lstatus = 2) holds
  unempldur_l and unempldur_u. The group outside the labor force (lstatus
  = 3) holds potential_lf and nlfreason. lstatus, minlaborage and the
  deferred variables have no group.
- The do-file gets three lines. The template blocks of industry_orig,
  occup_orig and unitwage have no line "lstatus != 1". Their rendered slot
  now ends with `replace industry_orig = "" if lstatus != 1`, `replace
  occup_orig = "" if lstatus != 1` and `replace unitwage = . if lstatus !=
  1`, once. Python applies the same rule first, and a Stata test shows that
  Python and Stata give the same rows. A block with the template line keeps
  it and gets no second line.
- "of which answered anyway" also counts the people outside the group
  whose value the proposal gives before the rule blanks it. When there are
  any, a flag follows the line, for example "2,411 people outside
  employment answered s4aq41a3 (lstatus is not 1 or is blank). The do-file
  sets them to blank, as for the other job variables." The unemployed
  group says "outside unemployment", and the group outside the labor force
  says "inside the labor force". The flag never blocks [a]. result.json
  holds the count as `answered` of `template_universe`.
- employed_universe, unemployment_duration_universe and
  labor_status_universe are review lines with their counts, never a fail.
  Without lstatus they stay blocked.
- "Observed source code was not mapped" counts only the people asked.
  The counts of an operation (the formula lines, the crosswalk and the pad
  direction) count only the people asked too, so a formula card with a
  person outside the group adds up again.
- A fail or blocked check line under the verdict wraps at words, in place
  of a cut with "...".
- The run copies saved results for free and asks to approve them again.
  On the next run, a saved result of a group variable with no record of
  the group rule gets a free copy that runs with the rule, as the copy of
  the education-age rule. No model call runs. A result with no decision
  always gets the
  copy, and so does a skipped result that failed only on one of the three
  universe checks. An approved result gets the copy when its replay with
  the rule changes, and the copy asks for a new approval. An approved
  result whose replay does not change stays approved.

Why: the owner, on the industry_orig card of a survey: "if there are
outside lf or non employed w values we should just show that in the
numbers, not add a layer here that would block. Just flag that", and
"Also why is the universe all the prople? It should just be everyone in
lstatus = 1". The answers: "Do-file blanks them", "All, also empstat" and
"Push after checks". The card said "universe everyone" and failed on
employed_universe, so it offered no [a].

What you will see: the industry_orig card says "universe employed
(lstatus = 1)", the people asked are the employed, "not asked" holds the
others, and "of which answered anyway" with its flag shows the people
outside employment who answered. The card offers [a]. The empstat card
keeps its codes; its universe line and its counts follow the group. The
do-file holds the three new lines. A saved card of a group variable shows
again once, with the group, at no cost. No contract, output schema, VAR
page or prompt changes, and the run asks no paid rebuild question.

---

## 2026-10-08: the card of industrycat4 and occup_skill takes the universe of its parent (hash: pending)

What changed: the card of an automatic variable takes the universe line of
its parent. When the result of industrycat10 or occup holds the **template
universe**, the card of industrycat4 or occup_skill says "employed
(lstatus = 1)", as the card of the parent does. The counts of the card do
not change: they are the counts of the parent, as before.

Why: the check found that these cards contradicted themselves. The card
copied the counts of the parent, so a parent with no scope gave "people
asked 2" and "not asked (outside the universe) 2", but the universe line
still said "everyone". The owner: "the universe for potential_lf and
nlfreason should be the out of labor force".

What you will see: on the card of industrycat4 and occup_skill, the
universe line names the employed when the parent card does. A parent with
no approved `lstatus` keeps the lines of the card. The line "universe
pending: lstatus not approved yet" shows on the card of the parent only.
The card of educat4 and educat5 does not change, because educat7 has no
template line "lstatus != k".

---

## 2026-10-08: a card with no routes takes its universe from lstatus too (hash: pending)

What changed: the **template universe** of the entry below now applies to
every card, not only to the route card. A recode, a copy or an operation of
a variable with the template line "lstatus != k" gets the same universe
when the run has the approved `lstatus`.
- The universe line of NUMBERS says, for example, "outside the labor force
  (lstatus = 3)" for a recode of nlfreason and "employed (lstatus = 1)" for
  a recode of empstat. A narrower scope follows with "and", in the words of
  the card, for example "outside the labor force (lstatus = 3) and zone ==
  1".
- "people asked" counts only the people of the group. The others count
  with "not asked (outside the universe)".
- When `lstatus` is not approved yet, the card keeps its lines, and one
  line under the universe line says "universe pending: lstatus not
  approved yet". A card with no routes has no UNIVERSE block, so the line
  goes into NUMBERS.
- result.json of such a result holds `template_universe`, as a route
  result does.

Why: the check found that a recode card of nlfreason, with the approved
`lstatus`, still said "universe everyone" and counted everyone as asked.
The pipeline gives a recode to a "one question" variable, so in a real
survey nlfreason, empstat, ocusec, contract, industrycat10 and occup often
have no routes. The owner: "the universe for potential_lf and nlfreason
should be the out of labor force". The request names no form of card.

What you will see: on these cards, the universe names the labor status
group, the people asked are fewer, and "not asked" is larger. The values,
the do-file, the contracts and the prompts stay the same. The unmapped
count and the household fill do not change, because the run still computes
the value of a person outside the group and the template line then clears
it, as before. A result saved before this change keeps its card. (Changed
on 2026-10-09: the unmapped count takes the people asked only; see the
entry above.)

---

## 2026-10-08: the route card of potential_lf, nlfreason and the job variables takes its universe from lstatus (hash: pending)

What changed: a route card of a variable whose template block has the line
"lstatus != k" now shows the group of that line as its universe, when the
run has the approved `lstatus`. This group is the **template universe**.
- The universe of potential_lf and nlfreason says "outside the labor
  force (lstatus = 3)". The universe of unempldur_l and unempldur_u says
  "unemployed (lstatus = 2)". The universe of empstat, ocusec, contract,
  underemployment, firmsize_l, firmsize_u, whours, wage_no_compen,
  industrycat_isic, industrycat10, occup_isco and occup says "employed
  (lstatus = 1)". (Corrected on 2026-10-09: this entry put underemployment
  with lstatus = 3, but its line is "lstatus != 1"; the lists are now
  complete.) UNIVERSE and the universe line of NUMBERS show the same
  words. A narrower scope of the proposal follows with "and", for example
  "outside the labor force (lstatus = 3) and column zone = 1".
- "people asked" counts only the people of the group. The others count
  with "not asked (outside the universe)", and in the route table in the
  row "outside the universe (lstatus != 3)". Before, they were the row
  "template line: lstatus is not 3", and the people asked were everyone.
- No route runs for a person outside the group. So the route rows, "no
  route fits" and the flags of the people whom no route fits count the
  people of the group only, and the route rows add up to the people asked.
- When `lstatus` is not approved yet, the card keeps its lines, and
  UNIVERSE adds one line: "universe pending: lstatus not approved yet".
- result.json of such a route result holds `template_universe`: the
  template line and the count of the people outside the group. The review
  refuses a record with another line or a count that does not fit.

Why: the owner: "the universe for potential_lf and nlfreason should be the
out of labor force". The VAR pages and the template already set these
variables missing when lstatus is not 3, but the card took its universe
from the scope of the proposal, so a proposal with no scope said "universe
everyone".

What you will see: on these route cards, the universe names the labor
status group, the people asked are fewer, and "not asked" is larger. The
route table has no "template line: lstatus is not ..." row. Only the
display and the counts change. The values, the do-file, the contracts and
the prompts stay the same. A result saved before this change keeps its
card. "Of which answered anyway" still counts only the people outside the
scope of the proposal. (Changed on 2026-10-09: it also counts the people
outside the group who answered; see the entry above.)

---

## 2026-10-08: production mainly for own use is not employment, also with some for sale (hash: pending)

What changed: the contract of `lstatus` now states the **own-use rule**.
- VAR-lstatus.md says: under ICLS-19, an employment route from
  agricultural, fishing, livestock or other goods production must require
  that the production is mainly for sale or exchange. Production mainly for
  own final use is own-use production work, also when some or part of it is
  sold, and it is not employment.
- When the questionnaire offers "mainly for own use", "some for sale" or
  "partly for sale" as separate answers, the agent maps each answer by its
  main intention. Only an answer whose main intention is sale or exchange
  supports employment. An answer that does not show the main intention
  does not support employment by itself. The agent names it in the own-use
  treatment of the proposal, so the card shows it.
- The page keeps its other rules. The rule applies under ICLS-19, and a
  survey under an earlier standard keeps the treatment of that standard.
- schema-sources.json pins the page to the commit of the page.

Why: the owner said on 2026-10-08: "if farm production or subsistence
farming or whatever is mostly for own use but some for sale, that should
not be included in the employed". The page said only that a route must
support employment "under the applicable ICLS standard".

What you will see: the contract of LS changes, so the next run on a survey
with saved LS work asks the paid rebuild question for LS once. A yes runs
the find (or the read) and the fill of LS again (paid). The other agents
get no question. The cards and the code do not change. No check of code
holds a route to the rule. The rule is in the contract that the agent
reads, and you check the own-use treatment on the card.

---

## 2026-10-08: the empstat card compares every status in employment (hash: pending)

What changed: the stored comparison on the `empstat` card now has one row
for each GLD code, each as the share of the employed aged 15+. Before, it
had one row, 1 Paid employee.
- ILOSTAT: the fetch reads EMP_TEMP_SEX_STE_NB_A in one request of its own,
  with the code of each status, and divides each status by the total of
  ICSE-93 (see **Stored series** in the glossary). Employees are 1 Paid
  employee, contributing family workers 2 Non-paid employee, employers 3
  Employer, own-account workers 4 Self-employed, and members of producers'
  cooperatives with workers not classifiable by status 5 Other. This is the
  pairing of the GLD validation code.
- A status that ILOSTAT does not publish for the country gives no row. It
  is never a zero.
- WDI: the wage row stays (SL.EMP.WORK.ZS). Two WDI rows come in the one
  WDI request: contributing family workers, code 2 (SL.FAM.WORK.ZS), and
  employers, code 3 (SL.EMP.MPYR.ZS). WDI SL.EMP.SELF.ZS is not used,
  because it holds employers and family workers too, so it is not code 4.

Why: the owner, 2026-10-08: "why ILOStat estimates only showing paid
employee, how about self-employed, etc???". The shortlist of 2026-10-04
kept one empstat row only.

What you will see: up to five rows under ILOSTAT and three under WDI on the
`empstat` card. The full fetch sends one more ILOSTAT request. A
benchmarks.json from before this change still works: the card shows the
wage rows as before, and one "no value" line for each new WDI series. The
new rows come at the next fetch, for example a whole `--fresh` run or
`python3 Codes/benchmarks/benchmarks.py <survey folder> --yes`. The other
variables do not change.

---

## 2026-10-08: whours, unempldur_l, unempldur_u and wage_no_compen can use a formula (hash: pending)

What changed: a new operation of the closed set, **arithmetic**, computes
these four variables from number columns with a **formula**.
- The formula has ten forms: a column, a number, add, subtract, multiply,
  divide, minimum, maximum, round and floor. Code runs it in Python and in
  Stata, and the parity tests prove that both give the same rows, also on
  byte, int, long, float and double columns.
- Each column has a **blank rule**: a blank answer counts as 0 (`zero`) or
  gives a blank result (`blank`). A declared missing code, for example 99
  for "don't know", always gives a blank result. A row with every formula
  column blank stays blank. A division by 0 gives a blank.
- The card shows the formula in words under LOGIC, for example
  `formula: unempldur_l = 12 x s5q2 (years) + s5q3 (months)`, and the
  blank rule. Every argument of minimum, maximum, round and floor has
  brackets, so two formulas with different values never show the same
  words. Under Blank, NUMBERS counts the people of each reason (a missing
  code, every column blank, a blank column, a division by 0, the template
  line), and each `zero` column gets a line such as "s5q2 blank, counted as
  0: 32".
- A result above the largest Stata number stays blank, and the card flags
  it with its count.
- The old calculation form with an expression leaves the output schemas of
  the four, because it never ran. It stays for age. age gets no formula,
  because it stays an integer.
- The JOB fill says: "Use the same formula for both bounds of one exact
  duration", and "Keep the exact value. Add round or floor only when a
  document says the variable is in whole units." The WAGE fill says that a
  formula keeps the period of the amount, because unitwage gives that
  period.
- A formula that uses as many columns as the find named questions gets no
  "the find named N questions; the proposal uses M" flag. A formula with
  fewer columns, and a direct copy, keep the flag.

Why: the owner, 2026-10-08: "We should expouse artihmetic operations for
the variables involving numbers, like wage, like unempldur_l, whours.
etc...", and "we need to be able to combine months and years ... Then we
need to be able to convert this". The owner chose "Ten parts" for the forms
and "Per column, codes blank" for the blank rule. Before, such a proposal
got the card "needs a calculation outside the closed operations (build D)".

What you will see: on an invented survey (not your data) with 60
unemployed people, the unempldur_l card shows (some lines left out):

    LOGIC      formula: unempldur_l = 12 x s5q2 (years) + s5q3 (months)
               blank rule: a blank s5q2 or s5q3 counts as 0; a missing code (s5q2 99; s5q3 98)
               gives a blank unempldur_l; with every column blank, unempldur_l is blank
    NUMBERS    people asked   60
               with a value                      55   91.7%
               Blank                              5    8.3%
                 a missing code (s5q2 99 or s5q3 98): 5
               s5q2 blank, counted as 0: 32
               s5q3 blank, counted as 0: 7

The contracts and the output schemas of the four changed, so each survey
with saved JOB or WAGE work asks the paid rebuild question once for each of
the two agents. A yes runs the find and the fill of each again (paid), and
the person decides up to 13 cards again (11 JOB cards and 2 WAGE cards),
because a rebuild does not reuse the decided cards of an old payload. The
other agents get no question. Each of the four output schemas grows by 812
tokens. The fill prompt of JOB grows by 172 tokens and that of WAGE by 146
(tiktoken o200k_base). The other agents' prompts do not change.

---

## 2026-10-08: each document is hashed once per survey (hash: pending)

What changed: the walk that lists the files of Doc/Questionnaires and
Doc/Technical for the agents' document list, the chain check, the plan page
and prep's label fill now uses the hash of each file kept in
`Work/harmonization/doc-hashes.json`, the **saved document hashes**.
- The walks of a fill batch, an [s] start and prep's label fill save the
  hashes. The walks of the plan page and of the resume scan read the saved
  hashes and save none, so the plan page and `--plan-only` still write no
  file before the yes.
- A later walk takes the saved hash of a file whose path, size and
  modification time did not change. It does not read the file.
- The count of the Doc/Technical files (on the plan page and in the
  questionnaire question after the yes) takes the hashes of the walk.
  Before, it read each listed file in full again, three times at each
  command start.
- A new or changed file (another size or modification time) is read, and
  its hash is saved. A file that left its folder leaves the saved file.
- The list of files does not change. A copy (the same name and the same
  bytes in a later root) still counts once, by the same rule.
- With no Work/harmonization folder, or with a saved file that does not
  read, or a write that fails, the walk reads each file as before. It never
  stops a run.
- The questionnaire list (the questionnaire set of the plan page, the
  payload and the resume scan) reads each file as before and writes no
  file.

Why: the walk read every file of the folder in full at each call, to count
a copy once. It runs at each fill batch and each [s] start (the document
list and the chain check), and the large PDFs of Doc/Technical sit in two
roots. The owner saw about 5 minutes between Enter in [s] and the first
request on GHA 2025 QLFS. The owner, 2026-10-08: "it should do this once
per survey". On the Mac, on an invented survey with 1,280 MB in Doc (4
files of 150 MB and 2 of 20 MB, each in the master and the harmonized
folder): the walks of one [s] start or fill batch took 3.73 to 4.37 s before,
and 0.003 s from the second start on (three runs). The first walk of
Doc/Technical took 1.86 to 2.34 s, as before. The files sat on the local disk of the Mac, which
ran many other tests at the time. A OneDrive laptop was not measured.
The check of the build found two faults, and round 1 fixed them: the count
of the Doc/Technical files still read each file in full, and the plan page
wrote the saved file before the yes. On an invented Doc/Technical folder
with 4 files of 250 MB (one file is a byte copy of another), one count
with saved hashes took 0.85 to 1.95 s and read 1,000 MB before round 1. It
now takes less than 0.01 s and reads no file. With no saved hashes, the
first count read 2,000 MB (1.85 to 3.83 s) and wrote the file before
round 1. A count now reads 1,000 MB (0.87 to 1.90 s) and writes no file.
These are two runs on the Mac, and other tests ran at the same time.

What you will see: the second and later [s] starts and fill batches of a
survey begin sooner. The first walk of a survey still reads each file once.
The payload hash check, the chain check and the sign-in are not changed.
The file keeps file names, sizes, dates and hashes, and no data value.

---

## 2026-10-08: the start of a session shows each step, and one sign-in serves 60 minutes (hash: pending)

What changed:
- From the Enter of an `[s]` message to request 1, the live line now names
  each **start step** with its running seconds. For example (the numbers
  are invented): "preparing the card (12 s)", "preparing the session
  (1 s)", "signing in (3 s)", "preparing the request (2 s)", then "waiting
  for the gateway, request 1, 0:40". The find, the questionnaire read and
  the fill show the same steps from "preparing the session". An action
  before request 1, for example "reading an earlier GLD year", also shows
  its seconds.
- When the sign-in takes more than 20 seconds, the screen prints one line:
  "The WB sign-in is slow or waiting. Look for a Microsoft sign-in window
  (Alt+Tab)."
- The **request log** line of request 1 of each session has two new
  fields. `prep_seconds` is the time from the start of the session (or from
  the Enter of the `[s]` message) to the send of request 1.
  `sign_in_seconds` is the time of the sign-in. Both are ages of steps,
  never a value.
- A process keeps one signed-in client, the **held client**, and gives it
  to each new session for 60 minutes. Before, each find, fill and `[s]`
  session signed in again. After 60 minutes, or after an HTTP 401 from the
  gateway, the next session signs in again. The checks of the team name and
  the gateway address still run for each session.

Why: the owner's report of 2026-10-08 on the GHA 2025 QLFS: "5 minutes
later, it just showed EDU educat 7 talk wwaiting for the gateway, request
1". The code started the live line of `[s]` only after it built the session
and signed in, so the screen showed nothing during that time. The find had
the same order. The cause of the 5 minutes is not known yet. The new lines
and the two log fields show which step takes the time. The owner chose
the 60 minutes of the held client on 2026-10-08: "The sign-in should be
re-used for 1 hour not jsut 30 minutes".

What you will see: a live line right after the Enter, one hint line when
the sign-in waits, and fewer sign-ins. If "signing in" runs for a long
time, look for a Microsoft sign-in window. No value, contract or prompt
changes. The token stays in the memory of the process: no file and no log
holds it.

---

## 2026-10-08: the education cards apply the education-age rule (hash: pending)

What changed: the cards of `school`, `literacy`, `educat7` and
`educat_orig`, and the code cards of `educat5` and `educat4`, now apply
the **education-age rule** in Python. The GLD template already applies it
at the end of the education module (the section "Correction min age"): a
person with an age below `ed_mod_age` gets no education value.
- When `age` and `ed_mod_age` are approved, a person with an approved age
  below `ed_mod_age` gets no value (a blank for `educat_orig`) and is
  outside the universe. The universe line says who is left: "approved age
  >= ed_mod_age or blank". The line after "people asked" names the rule,
  for example "age rule  missing when approved age < ed_mod_age: 12
  people" (an invented count). The people below the age count in "not
  asked". A person with a blank age keeps the value, as in the template.
- The route card also says the rule under UNIVERSE, and its route table
  names the people below the age in the row "outside the universe".
- When `ed_mod_age` (or `age`) is not approved, the card shows the flag
  "education-age rule pending, so approval applies to the coding only",
  and the counts take everyone, as before. The card does not wait for
  `ed_mod_age`.
- A saved education result without the rule (from an earlier run) gets a
  free copy that runs again with the rule once `age` and `ed_mod_age` are
  approved: a result with no decision always, and an approved result when
  the rule changes it. The copy asks for a new approval. No model call
  runs. Before, a changed approved result gave the card "the approved
  result changed", whose [s] is a paid conversation.
- The do-file does not change. Its correction lines stay, and the Python
  result and the Stata result of the block with those lines agree.

Why: the owner saw on GHA 2025 QLFS: "the universe of the educat7 is
saying all... but i already stipulated in edmodage that the minimum age
is... but still calcuates for all". The cards computed their numbers with
no age rule, while the do-file clears the people below `ed_mod_age`.

What you will see: on a survey with an approved `ed_mod_age`, the
education cards count fewer people, and "not asked" grows by the people
below the age. A child below the age who still answered an education
question shows in the flag "of which answered anyway". That flag can mean
that `ed_mod_age` is too high. No contract, payload or prompt changes.

---

## 2026-10-08: the category thesaurus, step 1 (hash: pending)

What changed: a new list, the **category thesaurus**, holds raw category
labels as surveys write them, each with its GLD code. It is in
`Environment Prepping/GLD Schema/thesaurus/<variable>.json`, one file for
each category variable that has entries. The owner approves every entry.
The folder holds its JSON Schema, `thesaurus.schema.json`, and no entry
file yet.
- At the start of a fill, code compares the value labels of the
  shortlisted columns with the labels of the list. Before the comparison,
  code folds case, accents, spaces and punctuation. The **thesaurus
  matches** and their rules go into the evidence of the fill as
  `thesaurus`.
- The agent uses the GLD code of a match, or it uses another code and gives
  a reason in `thesaurus_changes` of the submit call. A code with no match
  is mapped as before.
- The fill never gets an entry that only the GLD do-file of the same survey
  gives, because that do-file is the answer key.
- The accepted attempt of a variable with a thesaurus file saves
  `thesaurus-used.json`: the matches, their entries, sources and approval
  dates, and the reasons of the agent.
- A fill with no match sends the same request as before, byte for byte. It
  gets no evidence part, no rule and no submit argument.

Why: the owner asked on 2026-10-08 for "a list of all the raw source
categories, and then we have already like a predefined list and mappings.
So when the agent finds a category there from the raw source, it knows
where to map, so it doesn't have to figure it out", and then said "Yes so
we have some kind of thesaurus". He chose "Approved pairs only" for the
pairs that reach the fill, and "No card change" for the cards.

What you will see: nothing yet. The folder has no entry file, so no fill
gets a match, and every card stays exactly as it is today. The first
entries come from the GLD do-files of GEO after you answer the review sheet
(`~/Downloads/gld-designs/thesaurus-GEO-review.md`). A fill with a match
pays 194 tokens for the rules, 20 to 40 tokens for each match (by the
length of its label) and 97 tokens for the submit argument. No contract
and no saved work change, so no rebuild is asked.

---

## 2026-10-08: the JOB fill gets 20 requests (hash: pending)

What changed: the **fill session** of the JOB agent can make 20 requests.
Every other session keeps its limit of 10: the fills of the other agents,
every find and questionnaire read, and [s] on a card, also on a JOB card.
The stop after 3 requests with no progress stays.

Why: the owner, 2026-10-08: "how many variables do we have for JOB? I
think we should also incrase the request there", and the answer "20 for
JOB only". JOB has 11 model variables in one fill, and 10 requests were
few for 11 variables.

What you will see: the plan page of the whole run says "at most 200
requests in all" (it said 190). A resumed run counts 30 for JOB when JOB
has no saved find (it counted 20). The JOB page says "One session, at most
20 requests." for the fill. A JOB fill that stops at its limit says "the
fill reached its 20-request limit" on its cards and on its end line.

---

## 2026-10-08: a paid apprentice is a paid employee in empstat (hash: 0fbf4eb; pages: bd9baeb)

What changed: the rule for an apprentice, a trainee or an intern in
`empstat` and its variants.
- A paid apprentice, trainee or intern is code 1 (Paid employee). An
  unpaid one is code 2 (Non-paid employee).
- When the survey says only apprentice, trainee or intern and gives no
  **payment evidence**, the value is blank, not code 2 or code 5.
- Before, every apprentice was code 2. That is the rule of the GLD Labor
  manual, added to the pages on 2026-09-28.
- The VAR pages of empstat, empstat_2, empstat_year and empstat_2_year
  state the rule. Each page says that the rule is the owner's approved
  decision and that it overrides the rule of the manual. The change-log
  rows of 2026-09-28 with the manual rule stay on the pages.
- In `schema-policies.json`, the empstat statement `apprentice_nonpaid` is
  now `apprentice_by_payment`, a statement of an approved decision. The
  statement `correction_evidence` points to it. empstat is the only variant
  with a policy.
- `schema-sources.json` pins `LAB/VAR-empstat.md` and `LAB/VAR-empstat_2.md`
  to bd9baeb, the commit of the pages. The catalog was built again.

Why: the owner, 2026-10-08: "Can we add in the VAR notes and in the guide
documents that paid apprentices and trainees should be paid employees",
then "unpaid is code 2 obviously. If just saying apprentice, then we should
leave that missing". Approved decisions rank above the official manuals
(the README of the GLD Schema, "Where the rules come from").

What you will see: the contract of empstat changes, so the next run on a
survey with saved JOB work asks the paid rebuild question for JOB once.
The cards do not change. empstat_2, empstat_year and empstat_2_year have no
contract, so no other agent changes. The structural audit still describes
its 2026-09-30 fix of empstat with the old words, because that text is in
the code of the audit.

---

## 2026-10-08: [s] reads no trigger words in your message (hash: pending)

What changed: the [s] card conversation no longer reads the words of your
message to choose its tools, its mode or a look-up. Before, these word
rules applied. A word such as "do-file", "earlier year" or a year number
started a look-up of an earlier GLD year before the first request. "Look
up" or "questionnaire" opened the document tools. "Compare", "WDI" or
"ILOSTAT" opened the comparison tools and asked the token question first.
A word such as "set" or "use" opened the full change session at once. Now every message gets the
document tools, the comparison tools and, when another GLD year is in
reach, the tool of earlier years. The agent decides by the meaning of your
message whether to read, to compare or to look at another year. Code runs
no look-up of another year by itself. Every conversation starts as a
question. When the agent finds that your message asks for a change, it
says so, and the same message goes to the change session at once, as
before. The token question of a comparison ("about N tokens a request, 3
to 6 requests") now comes when the agent first calls a comparison tool in
a message, not before the message. The help line is now "The agent reads
the documents, other GLD years and published figures when it judges them
useful. Esc stops this message." The [s] note of a card with no
conversation no longer sends a note with the word compare to a comparison.

Why: the owner found that the word do-file started a look-up that he did
not ask for. Owner, 2026-10-08: "Agree let th emodel judge by meaning not
word rules. please no word triggers...". He also said: "No i think its
just i need to be more patient with it", so the two modes, the request
caps and the rest of the prompts stay as they are.

What you will see: no look-up of another year unless the agent calls the
tool. Only then does its source line show under the reply. No token
question comes before a message. It comes during the reply, when the agent
wants to compare, and Enter makes the agent answer without the comparison. A change
request costs one small question request before the change session. On
the invented GEO data, the first request of a question grows from 4,464 to
4,986 tokens (o200k_base: the tool definitions grow from 2,841 to 3,400
tokens, and the system text shrinks from 956 to 916 tokens). A run with
another GLD year in reach and the benchmark fetch adds 1,341 more
tokens of tool definitions (earlier_harmonization 450,
compute_shares 246, record_comparison 645).

---

## 2026-10-08: an international organization is code 2 of ocusec (hash: pending)

What changed: the pages of `ocusec` and the contract of `ocusec` now map an
**international organization** to code 2 ('Private, NGO'), the same as an
NGO.
- VAR-ocusec.md, VAR-ocusec_2.md, VAR-ocusec_year.md and
  VAR-ocusec_2_year.md state the rule. They say that it is your approved
  decision of 2026-10-08, and that an approved decision ranks above the GLD
  manuals.
- A foreign embassy, a cooperative and a household employer keep the review
  rule. The agent documents the reason for code 2, or leaves the category
  missing and flags it. A category that combines an international
  organization with one of the three also gets a documented reason for its
  code.
- schema-policies.json gets the User decision `international_organizations`.
  The statement `special_owners` names only the other three categories.
- schema-sources.json pins VAR-ocusec.md to the commit of the page.

Why: the owner, 2026-10-08: "Also for ocusec, international organization
should be private". The pages said to review an international organization
explicitly, to not group it silently into code 2, and to leave it missing
and flag it when its meaning does not support a code.

What you will see: the contract of `ocusec` changes, so the next run on a
survey with saved JOB work asks the paid rebuild question for JOB once. A
yes runs the find and the fill of JOB again (paid). The other agents get no
question. The cards and the code do not change. No check of code holds a
mapping to the rule. The rule is in the contract that the agent reads, and
you check the mapping of each category on the card.

---

## 2026-10-08: the route table shows the GLD value of each row (hash: pending)

What changed: the route table in NUMBERS has a new column, "GLD
<variable>" (for example "GLD educat7"), between the result and the count.
- A route row shows the GLD code that the route gives and the contract
  label of that code, for example "2 primary incomplete". Two routes that
  give the same code both show it.
- A row of a number route shows the number that the route gives, or
  "value of f2" for a route that takes a column.
- A route that gives a blank, and each row whose people get no value, show
  ". missing": the people outside the universe, the template lines, the
  labor-age rule, "route 1: no value in f2", "no route fits" and "could not
  be decided".
- The head rule rows of `relationharm` show the code that the rule gives,
  "1 head" and "5 other relatives".
- No text of the table is cut with "...". A long result or a long GLD
  label wraps at words inside its column, and the count stays on the first
  line of the row. The table keeps the width of the card.

Why: the owner asked, "tehre is the route in numbers, but we need to also
show how this maps to the GLD variable. can you create a mock up, so the
case for multi-question", and said "Yes" to the mockup. The owner also
said about cuts: "we don't like trunctation.... dont put ...".

What you will see: on every route card (lstatus, the other category
variables and the number routes), one more column in the route table, and
some rows on two lines where the text is long. The counts and the values
do not change. No contract, prompt or session changes.

---

## 2026-10-08: the chain check runs once per survey (hash: pending)

What changed: the chain check of a survey with no questionnaire (the
**decision order of the chain**) now saves its answer in
`Work/harmonization/chain-check.json`, the **saved chain check**.
- A later fill batch or [s] start with the same documents and the same
  columns reads the saved answer. It reads no codebook and no PDF.
- The pages of the PDF search do not depend on the columns. So an [s] card
  of another variable reads its DDI or Excel codebook again, but it does
  not search the PDF again.
- A changed, added or removed file of Doc/Questionnaires or Doc/Technical
  (another size or modification time) makes the check run and save again.
- The PDF search stops when it has 20 hit pages. The fill gets only the
  first 20 pages, so the answer is the same.
- A survey with a questionnaire file name works as before and saves
  nothing. A saved file that does not read, or a write that fails, is
  ignored, and the check runs as before.

Why: the owner saw about 5 minutes between Enter in [s] and the first
request. With no questionnaire file name, the check read the text of every
page of every PDF codebook, at each fill batch and at each [s] start. The
owner, 2026-10-08: "it should do this once per survey". On the Mac, on a
copy of a 369-page PDF of GEO: the full search took 12.45 s, the first
check with the stop took 4.63 s, and the second check took 0.005 s.

What you will see: the first [s] start or fill batch of a survey with
codebooks only is as slow as before or faster. Later starts begin at once.
The file keeps file names, sizes, dates, column names, rule lines and page
numbers, and no data value. The sign-in is not changed.

---

## 2026-10-08: "codes used" of the lstatus card shows every code up to 50 (hash: pending)

What changed: "codes used" on the lstatus card keeps its form of one code a
line, for example `  1 = Yes`, but nothing in it is cut any more.
- A column shows all its codes up to 50, the same limit as the route cards.
  Before, it showed 12. Above 50, the last line says "(N more codes in the
  profile)" (for one code: "(1 more code in the profile)").
- A long code label wraps onto the next lines, under the label. Before, it
  was cut with "...". A long code shows whole.
- A long variable label in parentheses after the column name wraps at its
  words, under the label. Before, it was cut with "...)".

Why: the owner on the cards: "we don't like trunctation.... dont put ...",
and "so up the limit is up to 50 codes".

What you will see: longer "codes used" lists on the lstatus card when a
column has more than 12 codes, and long labels on two or more lines. A
column that the privacy gate of the profile withholds still says "codes not
listed (...)" with its reason. Only the display changes.

---

## 2026-10-08: "codes used" of a route card shows every code up to 50 (hash: pending)

What changed: "codes used" on a route card keeps its form of one line for
each column, for example `e1   1 = Yes, 2 = No`, but nothing in it is cut
any more.
- A column shows all its codes up to 50. Before, it showed 12. Above 50,
  the line ends with "and N more codes" (for one code: "and 1 more code";
  before, it said "and 1 code more").
- No code, label or column name is cut with "...". A long list wraps
  between two codes, never inside "1 = Yes". A pair that is longer than a
  whole line starts a new line and wraps at its words.
- One blank line separates two columns.
- A column name longer than 20 characters has its own line, and its codes
  start on the next line.

Why: the owner likes the horizontal form, but not the cuts: "i like it that
way like horizontal because that saves space... but we don't like
trunctation.... dont put ...", and "lets show all the codes per variable
and maybe we should add whites space. so up the limit is up to 50 codes".

What you will see: longer "codes used" lists with a blank line between two
columns. A column that the privacy gate of the profile withholds still says
"codes not listed (...)" with its reason. Only the display changes.

---

## 2026-10-08: the SOURCE question of a card shows whole (hash: pending)

What changed: the SOURCE block of a card no longer cuts a long question
with "...". The question wraps at its words inside the question column, and
the next lines start under the question. The page number stays on the first
line of the row. A short question keeps its one line. The source variable
and kind columns keep their width and wrap the same way, so a kind such as
"provided classification" shows whole (it showed "provided cla...").

Why: a cut question hides the words that a person must check before
approving a card. The owner approved the mockup of the wrapped question on
2026-10-08: "Yes tahts perfect!", and said about the cards: "we don't like
trunctation.... dont put ...".

What you will see: a SOURCE row with a long question takes two or three
lines in place of one line that ends with "...". Only the display changes.
No value, contract, prompt or session changes.

---

## 2026-10-08: a model request has no time limit (hash: pending)

What changed: a request to the gateway waits until the gateway answers.
Before, it stopped after 180 seconds with "the gateway gave a timeout", a
limit from 2026-10-03.

Why: the owner, 2026-10-08: "Why is there time out also?.... please stop
that". A slow request that would have answered was stopped.

What you will see: no stop after 3 minutes. A long wait shows on the live
line. Esc stops a message in [s], and Ctrl-C stops the run. A timeout can
still come from the network or the gateway itself.

---

## 2026-10-08: [s] shows the whole reply of the agent (hash: pending)

What changed: the reply of the agent in [s] shows every line. Before, it
showed the first 40 lines and then "(N more lines not shown)".

Why: the owner, 2026-10-08: "why is there a limit on wahts shown". The
owner's rule for the screens is no cut ("we don't like trunctation").

What you will see: a long reply shows to its end, in the panel or with the
bar before each line, as before. No count line comes after it.

---

## 2026-10-08: code finds the column of the data minimum when the agent names none (hash: pending)

What changed: when the proposal of `ed_mod_age` or `minlaborage` names no
column, code now picks the **data-minimum candidates** itself and takes the
youngest approved age with an answer from the first one that has answers.
- For `ed_mod_age`, code tries the columns of the current `school` proposal
  (the school attendance question) first, then the find shortlist of
  `school`, then the find shortlist of `ed_mod_age`. A column that only the
  `educat7` or `educat_orig` proposal lists is left out, because it is the
  educational attainment question.
- For `minlaborage`, code tries the find shortlist of `minlaborage` first,
  then the first column of the current `lstatus` proposal.
- The card says "from the data" and names the column and its place, for
  example "youngest age with an answer to s1 (from the school proposal):
  6". It lists the youngest age of each other candidate (at most five
  candidates in all), and a flag shows when they differ.
- The no-source card (the find named no column for the variable) gets the
  same step.
- When no candidate has answers, or age is not approved, the card stays
  unresolved, says why, and names the candidates that code tried.

Why: the owner asked why `ed_mod_age` was still missing on a run. The card
said "no column of the school attendance question is named", because the
agent named no column, and code took the column only from the agent. The
owner: "it needs to identfiy out of all the candidates it addressed during
the fill, it will check the minimum age, it should just present that". The
owner chose the school question first, and the same rule for `minlaborage`.

What you will see: an `ed_mod_age` or `minlaborage` card from the data
where the card was unresolved before. A documented age still wins, and its
card shows the candidate as the cross-check. A proposal that names its own
column works as before. A column of a find shortlist has no declared
missing codes, so a "don't know" code in it counts as an answer. Check the
candidates on the card before you approve. No contract or payload changes.

---

## 2026-10-08: the find and the fill have no calculation tool (hash: pending)

What changed: the find session and the fill session of each harmonization
agent no longer get `run_calculation`. The tool stays in the readiness chat
(readiness, prep and plan), in wba and in the [s] card conversation. The
find and the fill have the same tools as on 2026-10-06 again, except that
the column names are listed once in the first message of the fill.

Why: after the tool came into the find and the fill on 2026-10-07, a SUR
run took about twice as long and gave a different weight. Each calculation
costs one more model request, and the tool added about 220 tokens to each
request. Owner, 2026-10-08: "ok yes please remove that tool out of find and
fill".

What you will see: no "calculation: python on ..." lines during a find or
a fill, and about 220 fewer tokens in each of their requests. [s] still
runs calculations, and a change of a survey file there still turns the
tool off for the rest of the run.

---

## 2026-10-08: [s] sends a change at once, with no typed yes (hash: pending)

What changed: when the agent in question mode finds that your message asks
to change the proposal, [s] now sends the same message to a change session
at once. One dim line says so: "The message asks for a change: the agent
now works with the full card." Before, the screen named the tokens of a
change request ("about 21,000 tokens a request") and asked you to type yes.

Why: the owner, 2026-10-08, on that question: "what the hell is taht? just
send it!!!".

What you will see: no token question before a change in [s]. A change
session still uses the full context of the card (about 19,000 to 21,000
tokens a request on invented data), and a message still allows up to 10
requests. A question that asks for no change stays in the small question
session. The token question of a comparison with the stored series is not
changed.

---

## 2026-10-07: the calculation guard closes the gaps the checks found, and a change check reports the rest (hash: pending)

What changed: the **calculation guard** closes the ways past it that the
checks of the calculation tool found. A new **calculation change check**
reports a change in the survey folder that still gets past it. The check
has limits, and the end of this entry names them.

The guard now does these things:

1. The calculation runs with a small environment. Before, code that only
   reads could print a gateway token or an AZURE_* value through
   `os.environ`.
2. The guard refuses a directory file descriptor, and a delete, a rename or
   a write that passes a `dir_fd`. A `dir_fd` made a path land outside the
   **calculation scratch folder** after a typed yes.
3. The guard refuses a mode, owner, time or size change, and a change of the
   working folder, that names its file by a file descriptor (`os.fchmod`,
   `os.ftruncate` and others).
4. The calculation does not load pyarrow, lxml, h5py, polars or duckdb.
   These libraries open files in C, where the guard sees nothing.
   `import_optional_dependency` and `import_module` are now a **calculation
   flag**.
5. The guard checks `read_html` and `read_xml` under each name that pandas
   gives them.
6. Once the guard is armed, the calculation imports only the standard
   library, the packages that are already loaded, and a short list (pandas,
   numpy, pyreadstat, scipy, statsmodels and the helpers that pandas loads).
   readline, sqlite3 and some other standard modules stay out.
   `pd.set_option('plotting.backend', <name>)` imported any module, and
   readline then wrote a survey file in C. pandas and numpy already load
   ctypes, socket, subprocess and mmap, so these stay reachable, but the
   audit events still guard what they do.
7. The guard refuses every SQLite connection. An in-memory database can
   ATTACH a file, and SQLite then creates it in C.
8. In the find, the fill and the [s] card conversation, the code reads only
   the Python installation, and after a typed yes the survey. It cannot
   read the dataset file again, under any alias or spelling. The frame is
   copied after the mask, because the other columns kept the real
   identifiers in memory.

The change check: before and after each run, the main program compares the
files of the survey folder (or of the wba workspace). For each file it
compares the size, the modification time, the mode and the inode, and on
macOS and Linux also the change time, which a process cannot set. The
folders named Work do not count, because the program writes its own request
logs, cards and reports there during a run. The dataset file of the
calculation counts, also when it is in Work. The code of the calculation
runs in another
process and cannot reach this check. When a file is new, gone or changed,
the reply and the screen show a WARNING with the files. The calculation log
records them, and the tool is off for the rest of the session. In a
harmonization run, the WARNING is a flag line, and the tool is off for the
rest of the run: the find, the fill and each [s] card conversation. The
check also reports a change when the person presses Ctrl-C during the run
(then the reply is lost, but the screen line and the log entry stay), and
when the code writes a false status line. When the program ends while a
calculation still runs, for example after a Ctrl-C in the fill or in an [s]
card conversation, the program kills the calculation and reads the files
once more. It also waits for a report that a worker thread already writes.
A change then goes into the log, and the WARNING goes to the screen of the
run or to the error stream. A signal can end the program with no clean-up
(a closed terminal window, a kill). Then the calculation ends by itself,
because its pipe from the program closes. The calculation also ends by
itself 10 seconds after its time limit, for example when the program is
stopped. One long step in C code delays both ends (limit 9).

Why: a guard inside the Python process is not a sandbox, as the Python
documentation says. The checks found code that switches the guard off
through the `gc` module and then deletes a data file. They also found a
call (`os.mkfifo`) that raises no audit event. The guard cannot stop code
that attacks the guard itself, so the change check makes such a change
loud. The threat is a model mistake or an injection from a survey document.

What you will see: the same tool, with no change to a correct read-only
calculation. A blocked action names its reason. A calculation can no longer
use parquet, feather, ORC or SQLite. A module outside the allowed set stops
with ModuleNotFoundError. A CSV or a Stata file still lands in the scratch
folder after a yes. `tempfile.NamedTemporaryFile(dir='.')` and `to_excel`
in the scratch folder are refused after a yes.

These limits of the change check stay:

1. It reports a change, but it does not undo the change.
2. It does not see a change outside the survey folder (or the wba
   workspace), and it does not see a change in a Work folder, except in
   the dataset file of the calculation.
3. Above 100,000 entries in that folder, it reads only the folder of the
   dataset. A large wba workspace can pass this limit.
4. It reads the files when the run ends. A process that the code leaves
   behind can change a file after that, and nothing reports the change.
5. On Windows, the change time is the creation time. So a rewrite with the
   same size that puts the old modification time back is not seen there.
6. Another program that writes in the survey folder outside Work during a
   calculation (a sync client, or the person who saves a file) also gives
   the WARNING, and the tool goes off.
7. When a signal ends the program with no clean-up (a closed terminal
   window, a kill), nothing reads the files once more. A change during
   that run gets no report.
8. A Ctrl-C in the moment when the main program reads the files after the
   run (about 1 to 100 milliseconds, longer in a large folder) can lose the
   report and the log entry of that run.
9. A calculation inside one long step in C code (for example one large sum)
   does not see that its pipe closed. After a signal end it runs on until
   its own limit, the time limit plus 10 seconds (about 130 seconds).

---

## 2026-10-07: the agent can run a short Python calculation on the data (hash: pending)

What changed: the readiness chat (the readiness, prep and plan stages),
wba, and the **find session**, the **fill session** and the **card
conversation** of a harmonization run have a new tool, `run_calculation`.
The agent writes a short Python **calculation** on one dataset. The tool
runs it in a separate process, read only, for at most 120 seconds, and
gives back what it prints, at most 6,000 bytes. Code that only reads runs with no question,
and a dim line on the screen shows each run. Code that writes, deletes,
reads another file or starts a program has a **calculation flag**. The red
box shows that code and asks for your typed yes. With no person at the
keyboard, that code does not run. After a yes, the code can read the other
files of the survey and write only into the **calculation scratch folder**,
`<Work>/calc_scratch` (`.wba\calc_scratch` in wba). The **calculation
guard** blocks every other write, a delete, another program, the network
and native code, also after a yes. At most 5 calculations run in one
message. Every call goes into the **calculation log**. Code with text in
the shape of a password, a token or a key does not run, and the log keeps
no code for that call, also when the call stops first for another reason.

In the harmonization run the code reads the confirmed assembled dataset
only, and the row keys and the identifiers hold the numbers 1 to N in place
of their values. The find and the fill have no person at the keyboard, so
code with a calculation flag does not run there, and at most 5
calculations run in one find or one fill. In the card conversation the red
box asks your typed yes, in question mode and in change mode. A
calculation informs the agent, but a proposal still uses only the closed set
of operations, and the request limits of each session stay as they were.

Why: the agents could read the data only through fixed tools, so a simple
question that no tool covered had no answer. You said on 2026-10-07: "We
need that for sure and maybe we should prioritize that before the others".
You chose "Reads free, writes ask" for the gate and "a scratch folder in
Work" for what a yes unlocks.

What you will see: answers with numbers that no fixed tool gave. A dim
line for each calculation. A red box only for code with a calculation
flag. A new file, calc_log.md, beside the other logs: in the readiness
metadata folder in the readiness stage, in Work/harmonization-prep in the
prep and plan stages and in the harmonization run, and in `.wba` in wba.
In the plan stage the tool is on the menu under "Look at the data". In the
card conversation a dim line under the reply names each calculation. What
the code prints goes to the World Bank gateway, at most 6,000 bytes per
call, and it can hold any value or row of the dataset. `run_calculation` sends values, so the prompts, the
prep consent box and SECURITY.md name it with the other tools that send
values.

---

## 2026-10-07: a numbered archive name after a final digit takes an underscore (hash: pending)

What changed: the **numbered archive name** changes for a file whose name
ends in a digit before the extension. The number now goes after an
underscore.
`LFS_2023.pdf` becomes `LFS_2023_1.pdf`, then `LFS_2023_2.pdf`. Before, it
became `LFS_20231.pdf`. A name that does not end in a digit keeps the
earlier rule: `oldcopy.pdf` becomes `oldcopy1.pdf`, then `oldcopy2.pdf`.
Every archive move uses the new name: `move_file`, `convert_document` and
`apply_proposed_action` in the chat, the archive question of
harmonization-readiness, and the archive steps of the doc check. `back`
still moves the file back under its own name. A taken name outside an
archive folder is still refused.

Why: `LFS_20231.pdf` reads like a year. The owner, 2026-10-07: "Yes _1.pdf
works".

What you will see: an archive move of `LFS_2023.pdf` with a taken name says
`LFS_2023_1.pdf`, in the panel, the answer, the screen and the log.

---

## 2026-10-07: the entries of this push carry their hashes, and the minimum-age pages are pinned again (hash: pending)

What changed: `schema-sources.json` pins `EDU/VAR-ed_mod_age.md` and
`LAB/VAR-minlaborage.md` to 11d1b72, the commit of the two pages on
harmonization-2. The catalog was built again. The contracts of ed_mod_age
and minlaborage change only in the commit and the url of their source. The
entries of the later-list results group carry the hashes of their commits.
The eight entries of the cost, hygiene and archive groups, which said
"pending", carry their hashes too, because this push is the next push
after them.

Why: the rebase onto harmonization-2 gave the page commit a new hash, so
the old pin named a commit outside the history.

What you will see: the tools do not change. The text of the two pages and
the guidance of the two contracts do not change. The audit gives 51 of 51
for each probe.

---

## 2026-10-07: the underemployment rule check reads two or more wish questions (hash: e7679a0)

What changed: the role `wish` of the routes of `underemployment` can name a
list of questions, for example a question about more hours and a question
about another job.
- Code computes the owner's rule from all of them: 1 when one answer is
  yes, 0 when every answer is no, and blank in every other case.
- One wish question still has the same form as before.

Why: the check of the entry below found a false flag. A survey with two wish
questions has correct routes that give 1 when either answer is yes. The
role named only one question, so the card said that a correct code
differed from the rule. A person could then pay for an agent rerun with no
reason.

What you will see: the output schema of underemployment changes in the same
push as the entry below, so the paid rebuild question for JOB comes once.
The fill prompt asks for a list when the survey asks two or more wish
questions.

## 2026-10-07: code flags an underemployment code that breaks the owner's rule (hash: a74ed18)

What changed: the card of `underemployment` gets the **rule check**, as the
cards of potential_lf and nlfreason have.
- The routes of underemployment now name the question of the wish for more
  work in `question_roles` (the role `wish`, with the codes of yes and of
  no).
- Code computes the owner's rule again for each person with lstatus 1: 1
  when the person wants more work, 0 when not, and blank when the answer is
  blank. Availability is no part of the rule.
- The card then says, for example, "rule check: 1 of 6 people with lstatus 1
  has a code that differs from the rule", with one line for each kind of
  difference. It is a flag, never a fail, and it changes no value.
- Routes that name no wish question get the flag "code cannot check the
  rule".

Why: the later list: "no code flag for the underemployment rule". Owner,
2026-10-04: "Underemployment should basically be a question among the
employed, who still want to work more work". Before, routes that also
asked for availability passed every check.

What you will see: the output schema of underemployment changes, so the
next run on a survey with saved JOB work asks the paid rebuild question for
JOB once. The fill prompt asks for the wish question.

## 2026-10-07: firmsize_u gets a route for the open top band (hash: ebeccfc)

What changed: a route of `firmsize_u` can now give a blank.
- A firm-size question often ends with an open band, for example "50 or
  more". The contract of firmsize_u says that such a band has no upper
  bound unless a document states a cap. Before, a route could give only a
  number or the value of a column, so the people of that band fell to "no
  route fits", and the card flagged them.
- Now the agent can write a route whose value is null for that band. Its
  people get a blank, the route table counts them in that route with the
  word "blank", and the Stata code writes `replace firmsize_u = . if ...`.
- firmsize_l keeps the lower bound of the band, and wage_no_compen keeps
  its numbers. A blank route of these two is refused.

Why: the later list: "Number routes: the open top band of firmsize_u has
no route."

What you will see: the output schema and the contract of firmsize_u
change, so the next run on a survey with saved JOB work asks the paid
rebuild question for JOB once. On the card, the open band has its own
route row.

## 2026-10-07: the retry question lists LS after a questionnaire read with no question (hash: 379bf87)

What changed: the retry question at the start of a run now lists the labor
agent (LS) when its questionnaire read found no question and its find then
failed.
- Before, any saved questionnaire extract of LS counted as a saved find, so
  LS was left out of the list. Its cards said "the find failed", and only
  `--section LS --fresh` could run the find again.
- Now an extract counts only when it holds a question. With an empty
  extract, the retry runs the model find of LS (the billable line says "1
  find"), not a second questionnaire read.

Why: the later list: "The retry question misses LS when the read gives an
extract with no question and the model find then fails."

What you will see: in that case, the start of the run asks "Type yes to run
these finds again", and a yes runs one find and the fill of the LS cards.
Other cases ask as before.

## 2026-10-07: the classification and the key agent see the current label proposals (hash: bb14c33)

What changed: the labels that prep proposes from the questionnaire now reach
the dataset classification and the key agent of harmonization-prep.
- Before, these two steps read only the older label reports. The current
  questionnaire proposals (`labels/questionnaire-label-proposals.json`)
  and the labels a person reviewed (`labels/reviewed-labels.json`) never
  reached them, so a variable with no label in the file stayed with no
  label there.
- Now a pending questionnaire proposal is shown, marked "proposed from the
  questionnaire, not in the file", as the older proposals were. A reviewed
  label replaces a proposal. An accepted or edited label is shown, and a
  rejected label removes the proposal. A label that the file carries is
  never shown twice.

Why: the code review found that the current label proposals never reached
the classification or the key agent.

What you will see: on a survey whose labels ran with the questionnaire
session, the classification and the key agent show the proposed and the
reviewed labels of the variables with no label in the file. A survey with
only the older reports shows no change.

## 2026-10-07: code builds hhid and pid after the duplicate step (hash: c8a1c3c)

What changed: when the duplicate step of prep fixed the key of the master
dataset, the harmonization run now reads the **resolved key**.
- Before, `unique-id-findings.json` still said "not unique" for that
  master, so hhid and pid got the unresolved card "prep found no confirmed
  unique key for the master dataset", although the assembled data had a
  unique key.
- Now code builds hhid and pid from the resolved key of the assembly plan.
  A column that the duplicate step added (for example a quarter column of
  `add_to_key`) takes the role of its rule. `dup_seq` has no role, so hhid
  and pid then keep the unresolved card, with the reason.
- The key checks of `wave` now read the period keys by the same rule as the
  payload and as hhid and pid. Before, they read the shared period column
  of the plan, so the two could name different period keys.

Why: the code review found that a master fixed by the duplicate step read
as "keys unclear", and that the period key was read two ways.

What you will see: on a survey whose master key the duplicate step fixed,
the keys card shows hhid and pid built by code. When the duplicate step
added a period column, a saved SUR payload that assigns wave becomes stale
once, so the run asks the rebuild question for SUR. On a survey with a
period key in the master key, the wave check now gets that period key.
Other surveys show no change.

## 2026-10-07: the ed_mod_age card flags a column of the attainment question (hash: 3b2f0d7)

What changed: the card of `ed_mod_age` gets a flag when the column of its
data minimum is the educational attainment question.
- Code can tell when the proposal of `educat7` or `educat_orig` lists the
  column as a source and the proposal of `school` does not. The card then
  says, for example, "e3 is a column of educat7 (the educational attainment
  question), not of school; the rule needs the school attendance question".
- It is a flag. The value does not change, and you can still approve it,
  skip it or ask the agent with [s].
- When school lists the column too, or no attainment proposal lists it,
  code cannot tell, and no flag shows.

Why: the rule "never the educational attainment question" was only in the
prompt and the contract. An agent that named the attainment column first
gave a data minimum from the wrong question, and nothing on the card said
so. The owner wants the numbers with a flag, not a refusal.

What you will see: on most surveys, nothing. No contract or payload
changes.

## 2026-10-07: the data minimum no longer depends on the exact words of the agent (hash: f5cc2f9)

What changed: code takes the minimum age from the data whenever the
proposal of `minlaborage` or `ed_mod_age` is unresolved and gives no value.
- Before, the step started only when the agent's limitation began with "the
  questionnaire states no minimum age" or "no document states a minimum
  age". Other words left the card unresolved with "the agent found no
  construction that runs today", and no value came from the data.
- With other words, the card of code says "basis: the proposal gives no
  minimum age, so code took the youngest approved age with an answer to
  ...". The words of the agent stay in the proposal.
- When code cannot take the value (for example, age is not approved), the
  LOGIC line says "the proposal gives no minimum age", and the data-minimum
  line says why.

Why: the owner chose "Use the data minimum" on 2026-10-05. A rule that
hangs on a few exact words fails when the agent writes them another way.

What you will see: a documented age still wins. A run where the agent used
the exact words gives the same cards as before. No contract or payload
changes.

## 2026-10-07: the minimum-age contracts state the data-minimum rule (hash: c9021f3; pages: 11d1b72)

What changed: the contracts of `ed_mod_age` and `minlaborage` no longer
hold sentences that forbid the data minimum.
- The VAR pages said "Do not infer the rule from the youngest observed
  person with education data" (ed_mod_age) and "Do not use that observed
  minimum to construct minlaborage". They now say what the run does: when
  no document states the minimum age, the proposal stays unresolved and
  names the column, code sets the youngest approved age with an answer,
  the card says "from the data", and you approve it. A documented age
  wins, and the data minimum is then a cross-check.
- Two minlaborage statements of the contract said "do not infer it from the
  youngest observed respondent" and "only to check the rule". They now
  say, as for ed_mod_age, that the agent never writes that value itself.
- schema-sources.json pins both pages to the commit of the pages.

Why: the owner chose "Use the data minimum" on 2026-10-05. The contracts
still held the older words, so an agent read two rules that disagree.

What you will see: the contracts of EDU and LS change, so the next run on a
survey with saved EDU or LS work asks the paid rebuild question for them
once. The cards do not change.

---

## 2026-10-07: a folder of many surveys with the name Data, Work or Archive asks too (hash: 6ef3311)

What changed: two fixes to the question back of a **folder of many
surveys**.
- A folder of many surveys can have the name of a folder inside a master,
  such as `Data`, `Work` or `Archive`. Before, that name alone made the
  tools read the root as a folder inside one survey. So `create_folder`
  made `Doc/Technical/Archive` at the root, outside every survey, and a
  conversion made a new `Archive` at the root. "All surveys" was refused.
  Now such a root is a folder of many surveys when it holds surveys by the
  **GLD layout** and no master or harmonized folder sits above it. It asks
  "which survey?" and works with "all surveys", as a root with any other
  name does. A folder inside a master keeps the old rule.
- The question back lists each survey by its path from the root, such as
  `GEO/GEO_2024_LFS`. Before, that name, copied from the list, got the
  question again. Now it selects its survey, in any capitals and with `/`
  or `\` between the folders. Two names with a comma between them select
  two surveys.

Why: the owner, 2026-10-07: "If many surveys then we need to specify
where... If not all surbeys, it should ask back". The check of round 1
found both gaps.

What you will see: a folder of surveys named `Data`, `Work` or `Archive`
asks "which survey?" like any other. A survey name copied from the
question works as the answer.

---

## 2026-10-07: a folder of many surveys never guesses the survey (hash: e8bb2c6)

What changed: the chat finds the surveys of its root folder by the **GLD
layout**, `<country>/<survey>/<master>`. A chat rooted at a **folder of
many surveys** never guesses the survey.
- `create_folder` with a path that names no survey, such as
  `Doc/Technical/Archive`, answers with a **question back**: "which
  survey?", with the list of surveys. Nothing changes. The chat asks the
  person and calls `create_folder` again with the new `surveys` value:
  `all`, or the names the person gave (a survey folder, a master folder, a
  country folder or a country code). The folder is made inside the master
  folder of each named survey, behind one typed yes, and the answer has one
  line for each survey. "All surveys" leaves out an old copy kept below a
  folder named Archive.
- In a chat rooted at a survey folder, `Doc/Technical/Archive` goes into
  the master folder. Before, it was made at the top of the survey folder,
  outside the master.
- An archive move, a conversion and the output folder of
  `convert_nesstar_to_dta` are judged inside the survey that holds the
  place, as in a chat rooted at that survey folder. Every refusal of the
  old reading stays.
- A place in no survey of the layout never gets a new archive folder. An
  example is a master kept below `Work/data/original/archive` or
  `Data/Archive` of the folder of many surveys. The tool answers "which
  survey?" and changes nothing. A move into a folder that exists there
  still works.

Why: the owner, 2026-10-07: "If many surveys then we need to specify
where... bec it just needs to know the folder structure... if i say add
doc/technical/arhicve in all surveys then it should know that. If not all
surbeys, it should ask back, what country do you want me to add it". The
check of round 7 found that a chat rooted at a folder of many surveys made
a new `Data/Archive` in a master kept deep below that folder.

What you will see: in a folder of many surveys, "add Doc/Technical/Archive"
gives a question about the survey or the country. "Add it in all surveys"
makes it in the master folder of every survey and lists each one.

---

## 2026-10-07: a name clash in an archive gets a number (hash: d511ba7)

What changed: a file that moves into an archive folder that already holds a
file of the same name takes a **numbered archive name**. `oldcopy.pdf`
becomes `oldcopy1.pdf`, then `oldcopy2.pdf`. Before, every archive move
refused the taken name.
- The chat: `move_file` into an archive folder, `convert_document` for the
  original, and `apply_proposed_action` for an archive step. The panel or
  the answer names the new name.
- The archive question of harmonization-readiness. `back` moves the file
  back under its own name.
- The doc check: the archive steps of the plan and the archive of the
  originals of converted documents. The screen says "archived X as X1",
  and `back` moves that file back, never the older file of the same name.
- The log line says "Moved X into Y as X1".
- The older file in the archive does not change, and nothing is
  overwritten. A taken name outside an archive folder is still refused. A
  document that already sits in its own archive is still refused, because
  nothing moves out of an archive.

Why: the owner, 2026-10-07: "for an old copy just rename it to oldcopy.pdf
to oldcopy1.pdf". The owner chose "Number on a name clash".

What you will see: an archive move with a taken name goes through, and the
file sits in the archive with a number before its extension.

---

## 2026-10-06: an archive folder sits inside the folder of the files it holds (hash: 8a25282)

What changed: the tools put an **archive folder** directly inside the
folder of the files it holds. The four archives are
`Data/Original/Archive`, `Data/Stata/Archive`, `Doc/Technical/Archive` and
`Doc/Questionnaires/Archive`, with Archive in any capitals.
- No tool creates a new `Data/Archive` or `Doc/Archive`. `create_folder`
  makes the four archives and refuses a new top archive with a sentence
  that names the four places. A file verb that would need a new top archive
  is refused the same way, with no question and no change.
- A survey that already has a `Data/Archive` or a `Doc/Archive` keeps it.
  It is now a **legacy archive folder**: the checks still skip it and count
  its files, and nothing moves out of it.
- The doc check archives a copy of a document filed in `Doc/Technical`
  into `Doc/Technical/Archive`, and a copy of one filed in
  `Doc/Questionnaires` into `Doc/Questionnaires/Archive`. Of two unfiled
  copies, the spare goes to the Archive of the destination of the kept
  copy. The original of a conversion at the top of `Doc` goes to
  `Doc/Technical/Archive`, because its folder is not known yet. Each
  archive step names its folder in `proposed_actions.json`
  (`archive_folder`), and a step that names any other folder is refused.
- Two copies in one Doc subfolder, such as two copies of a report in
  `Doc/Technical`, now move. The spare goes to the Archive of its own
  folder, in the doc check and through the chat, and `back` puts it back
  in that folder. Before, the step looked for the spare at the top of
  `Doc`, said "not at the top of Doc any more", and the survey stayed
  BLOCKED. The step now names the folder of the spare in `location`, and
  the keep in `duplicate_of` as `Technical/<name>`.
- `convert_document` in the chat keeps the original in the Archive of its
  Doc subfolder, and refuses a file directly in `Data`. The Doc folder is
  the folder named Doc directly in the master or harmonized folder. A
  document in a deeper folder named doc, such as
  `Doc/Technical/doc/manual.doc`, goes to `Doc/Technical/Archive`. A file
  in a folder named doc or data at another place, such as `Work/doc`,
  `Work/data` or `Data/Additional Data/Doc`, keeps its original in an
  Archive folder beside it, as before. The refusal of a new top archive
  is only for the `Data` and `Doc` folders directly in the master or
  harmonized folder.
- The tools find the `Data` and `Doc` folders of a survey by the folders
  around them, not by the name of the master folder. A master folder with
  another name, such as `GEO_2024_LFS_M` or `GEO_2024_LFS_HH_V01_M`, gets
  the same four archives, also in a chat rooted at the survey folder, as
  harmonization-readiness roots it. Before, `convert_document` made a new
  `Doc/Archive` and `Data/Archive` in such a folder, and `create_folder`
  refused the four archives there. A folder named `Data` or `Doc` below
  `Data`, `Doc`, `Programs` or `Work` is not a top folder of the survey.
  Only the folders inside the master or harmonized folder count. A chat
  rooted at a folder of many surveys can find a survey below a folder
  named `Work`, `Data`, `Programs` or `Doc`. That survey keeps its own
  four archives, and the original of a conversion stays in the survey.
  A folder named `Archive` above the master or harmonized folder, such as
  `GEO_2024_LFS/Archive/<master>`, does not count either. Before,
  `convert_document` made a new `Data/Archive` in such a master and in its
  harmonized folder. A folder named `Archive` inside a newer master or
  harmonized folder that holds an older master, such as
  `<master>/Archive/<older master>`, does not count either. The older
  master gets no new `Data/Archive` or `Doc/Archive`, also through the
  chat dispatch of `convert_nesstar_to_dta`. A place below a valid
  archive, such as a copy of an older master in `Data/Original/Archive`,
  keeps its own layout.
  The harmonized folder is the folder whose name ends in `_A_GLD`, as in
  the data check, so its `Data` gets no data archive.
- The folder check counts each Doc archive on a line of its own. The
  promotion into `_A_GLD` leaves the archives of the two Doc subfolders
  behind and no longer reports them as held.
- The label steps, the intake sweep and the questionnaire list never read
  a file in the two new Doc archives, as for the data archives.
- The advice of the readiness rule, the data check and the chat names the
  Archive of the file's own folder in place of `Data/Archive`. The GFFS
  contract (`gffs_folder_schema.yaml` and the convention document) names
  the four archives and lists the two old ones under
  `legacy_archive_folders`.

Why: the owner, 2026-10-04: "i saw in the doc check that a file in
Doc/Technical has a duplicate, but it proposed creating an archive in
Data/Archive rather tahn Doc/Technical/Archive... that should be allowed.
It said it cannot create an archive in Doc/Technical. It should be
permitted to do that for Doc/Technical, Doc/Questionnaire, Data/Original,
Data/Stata. It should not create the Archive in Data or Doc top folders".
For the originals of converted documents the owner chose
"Doc/Technical/Archive". 2026-10-06: "And also the archive rule for
readiness, lets do that".

What you will see: the doc-check plan says "moves to
Doc/Technical/Archive" or "moves to Doc/Questionnaires/Archive", never
"moves to Doc/Archive". The chat refuses "create Data/Archive" and names
the four places. An old `Data/Archive` or `Doc/Archive` still shows its
file count, and its files stay where they are.

---

## 2026-10-07: the find prompt says that code sets minlaborage from the data (hash: d16f5f4)

What changed: the LS passage of the find prompt (`section-find.md`) said
that code "shows" on the card the youngest age with an answer in the
column of the first work question. Since 2026-10-05 (024e274), code sets
minlaborage to that age when no document states the age. This is the
**value from the data**. The passage now says that code sets the value,
and that the card says "from the data", in the same words as the fill
prompt.

Why: the find prompt and the fill prompt must state the same rule. The
old word "shows" told the find agent that the age was only a note on the
card.

What you will see: nothing new on the screen. The LS find reads the new
sentence. No saved find or card needs a rebuild, because no saved record
holds the text of the prompt.

The same push also makes these changes, and none of them changes what the
tools do. The 24 entries that said "pending" carry their hashes.
`Codes/readiness/SETUP.md` names the branch harmonization-2 and Python 3.9,
and it no longer lists the removed unfile step. `docs/setup-guide.md`
takes the small points of its two test readers. The dead parameter
`revise` of `run_common._execute_then_review` is gone. The readiness tests
pass in one process, and 18 test lines lose their trailing spaces.

---

## 2026-10-07: The request maximum counts the LS find after a read with no question (hash: bd6da88)

What changed: the most requests that a run can make now count one more
find for the labor-status agent (LS). The page of the whole run says "at
most 190 requests in all" (it said 180), and a resumed run counts 30 for LS
when its find is not saved (it counted 20). The LS line of the section page
now says that a read that gives no question is followed by the find from
the column index.

Why: when the questionnaire read of LS gives an extract with no question,
the run makes a model find from the column index and then the fill. LS
then makes three sessions of at most 10 requests each, so the old maximum
could be 10 too low. The entry of option B said "the LS run makes one read
(or one find) and one fill", which is not true in this case. On the
invented survey of the tests, the first requests of the three sessions
have 4,228 (read), 3,839 (find) and 21,663 (fill) tokens (tiktoken,
o200k_base).

What you will see: a number 10 higher on the plan page. No request, card,
payload or contract changes, and each session keeps its own limit of 10.

---

## 2026-10-07: A survey with only codebooks gets no questionnaire read for LS (hash: c8bc6d1)

What changed: the labor-status agent (LS) reads its documents with a paid
questionnaire read only when the document list holds a file that is not a
codebook. A codebook is a file whose name holds a codebook word (codebook,
dictionary, variable list and the like) or an .xml file, the rule of the
decision order of the chain. When every document is a codebook, LS makes no
read: its find is the model find from the column index, and its fill gets
the free codebook check of code (the universe lines, the rule column, or
one search of the PDF codebooks). A saved extract is still used, because it
costs nothing. A questionnaire, or a file of Doc/Technical that is not a
codebook, still gets the read. The retry question and the LS page say the
same.

Why: the owner's order is "reading off the file names in Doc/Questionnaires,
not digging deep into the files", "then if no quesitonnaire, it should just
quickly inspect the codebook to see if skip patterns are shown and if not,
it should start looking into the data". Before, a survey with only a
codebook paid one read of the codebook before the free check.

What you will see: on such a survey the LS run shows the find, not
"reading the questionnaire". The cost depends on the survey. Measured with
tiktoken (o200k_base) on invented surveys, first request of each session:
- 7 columns, a codebook PDF in Doc/Technical: read 4,887 and fill 23,185
  (28,072) before; find 4,501 and fill 21,390 (25,891) now.
- 307 columns: read 4,887 and fill 29,483 (34,370) before; find 10,801 and
  fill 27,680 (38,481) now. The find holds the column index, so its first
  request is larger than that of the read. A read of a codebook that is not
  attached must read pages first, so it makes at least two requests: with
  one page of about 510 tokens (2,040 characters, the mean GEO page) it
  costs at least 39,767 before. A codebook PDF in Doc/Questionnaires that the read gets attached
  can be read in one request, and then this change costs about 4,100
  tokens more on a survey of 300 columns.

---

## 2026-10-07: The token question of a change after questions names the size of a change (hash: 8a113bd)

What changed: in `[s]`, a message that asks to change the proposal and
names a source (for example "Use the WDI definition of urban.") gets the
token question. When questions came first, that question named the size of
one request of the question session. Now it names the size of the opening
of a change session of the same card, with the earlier messages. Code
builds that session with a runner that sends nothing, as it does for the
typed yes after `request_change`. A question after questions keeps the
size of the last request of the question session.

Why: the change does not go to the question session. It starts a change
session, which holds the full context of the card, so the number was too
low. On the invented GEO card of the tests, the first request of the
question session has 4,767 tokens and the opening of the change session has
19,954 tokens (both counted with tiktoken, o200k_base). The question now
says "about 21,000 tokens a request" (the estimate counts 4 characters a
token).

What you will see: a higher and correct number in that one question. No
request, card, payload or contract changes.

---

## 2026-10-07: Every reply and refusal of the earlier-year look-up keeps the cap (hash: cd685a7)

What changed: the check of `earlier_harmonization` (round 3) found one
fault, and it is fixed.
- A refusal of an unknown survey now lists at most 20 survey names, then
  "and N more" for the rest. Before, it listed every survey name of the
  country. In an invented country folder with 40 other survey names of 220
  characters, the refusal had 8,979 characters, over the cap of 8,000. Now
  it has 4,329 characters and names 20 surveys.
- Every reply and every refusal now goes through the same cap. Before,
  only the reply with a block did. If a reply is still too long after the
  other cuts, its longest text loses its end, with "...". A reply under the
  cap does not change.

Why: the reply cap must hold for every call. In the GLD clone, a country
has at most 4 other survey names, so no real look-up reached this case.

What you will see: nothing changes for GEO. All 1,247 look-ups of GEO 2017
to 2023 give the same reply as before. No card, payload or contract
changes.

---

## 2026-10-07: The earlier-year look-up finds the column of a recode and shows the recode of a helper (hash: dcacfbd)

What changed: the check of `earlier_harmonization` (round 2) found three
faults, and they are fixed.
- A raw column in the varlist of a recode, mvdecode, mvencode, destring,
  tostring, encode or decode line now counts, also when "(" comes right
  after it. Before, a line such as `recode r6a (1=2) (2=3) (3=4),
  gen(educat7)` gave no raw input and no profile of r6a. In the GLD clone,
  64 of 351,056 blocks lost a column this way, for example educat7 (r6a)
  and male (k4) of IDN 2021 SAKERNAS, and nlfreason (q39) of PAK 1999 LFS.
  GEO 2017 to 2023 has no such block. The raw column of a helper that such
  a recode builds now counts too.
- The lines of a helper now hold its in-place recode, mvdecode and
  mvencode lines between its last definition and the block, in line order.
  The reply still shows at most 3 lines, and `more_lines` counts the rest.
  In GEO 2022 the helper industrycat10 of industrycat4 now shows line 1038,
  `recode industrycat10 (1/3=1) (5/9=2) ...`. Before, it showed only the
  gen line and the replace line. In GEO 2017 to 2023, 56 of 885 helpers
  have such a line, and the reply now shows it for all 56.
- A refusal of an unknown survey now shows at most 32 characters of the
  survey argument, and "The survey argument" for a value that is not
  text. Before, a survey argument of 20,000 characters gave a refusal of
  20,095 characters, over the cap of 8,000.

Why: an agent that read the old industrycat10 helper could say that
industrycat10 holds NACE divisions, and that is false. An agent that read
the old educat7 reply could say that the block uses no raw column. The
reply cap must hold for every call.

What you will see: the look-ups of educat4, industrycat4, industrycat4_2,
wage_no_compen, wage_no_compen_2 and unitwage of GEO 2017 to 2023 show the
recode of their helpers. The other GEO replies do not change. No card,
payload or contract changes.

---

## 2026-10-07: The earlier-year look-up reads a broken block, a merged tempfile and many helpers correctly (hash: e12b118)

What changed: the check of `earlier_harmonization` (round 1) found three
faults, and they are fixed.
- A block whose close marker has no slash now ends at the next
  `*<_variable_>` line. In GEO 2017 to 2023 the close marker of
  relationharm is `*<_relationharm_>`. Before, the reply showed only the
  gen and replace lines. It left out the recode that sets the codes, for
  example `recode relationharm (4 8=3) (5 6=4) (7 9 10=5) (11=6)` on line
  447 of GEO 2022. A close marker after the first open line still comes
  first. With no marker pair, the lines that build the variable now also
  hold an in-place recode, mvdecode or mvencode.
- A merge of a tempfile now brings its files at the line of the merge. In
  GEO 2017 to 2019 the do-file saves the Old Standards file as a tempfile
  and merges it before LFS_ID.dta, so Stata takes Year and P_Weights from
  Old Standards. Before, the reply gave Year of 2019 to LFS_ID.dta, with
  21,501 rows. Now it gives Year to the Old Standards file, with the
  61,386 rows of Year == 2019.
- The reply cap of 8,000 characters now holds for every do-file. `cut`
  lists at most 12 helper names and counts the rest. The source lists at
  most 15 raw files. If the reply is still too long after the block, code
  removes the raw file names and then the names in `cut`. Before, a block
  that named 600 helpers gave a reply of 16,683 characters. No real GLD
  do-file reached this case.

Why: an agent that read the old relationharm reply could say that GLD used
the Relationship codes directly, and that is false. The wrong file gave a
wrong profile of Year.

What you will see: the relationharm look-up of GEO 2017 to 2023 shows the
whole block, for example "lines 437 to 456" for GEO 2022. The int_year and
weight look-ups of GEO 2017 to 2019 name 2017-2019_LFS_Old_Standards.dta.
No card, payload or contract changes.

---

## 2026-10-07: the earlier-year look-up works in both modes of [s] (hash: 16ba4c1)

What changed: the earlier-year look-up and the two modes of `[s]` came
from two branches. Now they work together.
- A question about another year, for example "How did GLD harmonize
  lstatus in 2022?", opens **question mode**. It gets the tool
  `earlier_harmonization` and the first look-up, as a change does.
- A change that names another year, for example "Use the 2022 do-file
  for lstatus", opens **change mode**. It gets the same tool and look-up.
- In question mode, a message such as "Compare lstatus with 2022" gets no
  comparison tool, no token question and no change request.

Why: the look-up only reads, so a question must get it. On the branch of
the earlier years, the conversation had one mode, the full context.

What you will see: the same source line under the reply in both modes. A
question about another year sends the small first message of question
mode with the look-up.

---

## 2026-10-06: Ask the card agent how GLD coded a variable in another year (hash: 16ba4c1)

What changed: in `[s]` on every model card, the agent can read an
**earlier year** of the same survey. Owner, 2026-10-06: "we need to have an
agent that can look at previous GLD years for that country, and so if we
ask, how did it harmonize in that year, then we can determine... so we can
look at the do file, and it can run a variable profile to determine waht
the variable is...".
- A message that names a year in reach (for example "How did GLD harmonize
  lstatus in 2022?"), or that holds do-file, do file, dofile, earlier year,
  previous year, earlier GLD or previous GLD, gets the read-only tool
  `earlier_harmonization`. Another message does not, so it pays no token
  for it. The help line names the words.
- Code runs one look-up before the first request and adds it to the
  message. It finds the year in the country folder (the folder that holds
  the survey folder), or in the folder of `GLD_EARLIER_ROOT`. It takes the
  newest GLD version of that year and cuts the `*<_lstatus_>` block of its
  do-file with the line numbers, the note comments included. It names the
  raw columns of the block by file (a range such as G3_1 to G3_97 shows as
  one item with its count) and the **helpers** with their last definition
  before the block. It profiles at most 12 raw columns in the data of that
  year: counts, codes and labels, under the privacy gate of the fill, so an
  identifier, free text or a column with more than 40 values sends no code.
  A "keep if Year == 2022" right after a use counts only those rows. Then
  it says whether today's data has the same names, with today's label and
  codes. The reply holds at most 8,000 characters (about 2,000 tokens).
- The agent can call the tool for another year, another variable or named
  raw columns of that year. A repeat call is no progress.
- A message such as "Compare lstatus with 2022" names no source, so it gets
  no comparison tool and no token question. A message that also names WDI,
  ILOSTAT or a report keeps the comparison rule.
- The fill never gets the tool. The current year is never read, also when
  another folder holds a copy of it, because its GLD do-file is the answer
  key.

Why: the person can see how GLD coded a variable last year, which raw
columns it used, and whether today's data has them, in one request.

What you will see: under the agent's reply, one dim line for each look-up,
for example "Earlier year: GEO 2022, GEO_2022_LFS_V01_M_V03_A_GLD_ALL.do,
lines 829 to 878". The help line of `[s]` is longer. No card, payload or
contract changes, so no agent rebuilds.

---

## 2026-10-07: harmonize-compare flags each rename (hash: e0f18db)

What changed: a rename (SR, the same question with a new name) is now a
flag in each place where the person looks.

- In `comparison.json`, the record of a rename has the severity `flag`.
  Before, it had `none`, because only a change code made a flag.
- In `plan.json`, a `reuse_renamed` variable has the reason SR, for example
  "The NSO renamed Sex to Gender in GEO 2024." Its class does not change.
- The page has one flag line for each `reuse_renamed` variable, after the
  redo and review lines.
- NOTES of a reused card has one flag line for each rename, for example
  "rename: Sex in GEO 2023 V03 is Gender in this survey."

Why: the owner said on 2026-10-06: "If different name we have to flag
it". Design 2.1 makes SR a flag, and design 3.3 asks for a NOTES line for
each rename. The check of the build found that a rename showed only as a
count on the page and in section 3 of the report.

What you will see: with Sex renamed to Gender in both GEO 2024 files, the
page of GEO 2023 and GEO 2024 shows "Renamed male The NSO renamed Sex to
Gender in GEO 2024." The reused card of male shows the rename in NOTES. A
run with no rename shows no "Renamed" line.

## 2026-10-07: the harmonization run builds the reused cards of harmonize-compare (hash: 4eb0b2d)

What changed: code now builds the card of a variable that the reuse plan
can reuse safely. The person approves it with [a].

- harmonize-compare gives each reusable variable a **card source**. A
  variable gets the source `code` only when its block is in a **closed
  form** (a constant, a copy, or a recode or a chain of one raw input, with
  a scope that reads only GLD variables), when it needs no questionnaire
  evidence from its agent, and when the **fidelity gate** passes. The gate
  runs the **draft** on the raw rows of the reference year and compares it
  with the harmonized file of that year. Below 99.9% equal rows, the
  variable goes to its agent.
- Each other variable goes to its agent as before, and the plan says why:
  the block is not in a closed form, the variable needs questionnaire
  evidence, or the gate refused the draft.
- In the run, each agent builds its **reused cards** after the code cards
  and before the find. A reused variable leaves the find and the fill. The
  card says "reused from GEO 2023 V03, lines ...", and NOTES gives the
  basis. [a] approves, [s] opens the conversation with the agent, [k]
  skips and [c] shows the code. A parent with no approval gives "waits
  for", as on any card.
- A survey with no reuse plan runs as before. An **out-of-date plan**
  builds no reused card, and the run says so once.

Why: the owner asked on 2026-10-06 for the run to use the plan: "it only
needs the one that are not recyclable, and it creates the variable cards
built by the harmonization from there". The skeptic's review limits the
reused cards to the closed forms and puts the fidelity gate in front of
them. Code writes each Stata test with explicit blank tests, so a reused
card keeps Stata's rule for missing values.

What you will see: on GEO 2023 (V03) and GEO 2024 the page says "Code
builds 12 reused cards. 26 variables go to their agents." The 12 are
int_year, int_month, survey, male, marital, relationcs, subnatid1, urban,
ocusec, unempldur_l, unempldur_u and occup_orig. Each gave 71,062 of 71,062
reference rows equal in the gate. The gate refused industry_orig, because
its draft does not validate. The page also says that the 2023 harmonized
file is older than its do-file, and that the gate still decides. In a run
of GEO 2024, the GEO agent makes no request, and the SUR, DEM, JOB and OCC
agents leave their reused variables out of the find.

## 2026-10-07: harmonize-compare compares two years of one survey (hash: ab75edf)

What changed: a new free command, `harmonize-compare "<survey 1>" "<survey 2>"`.

- Survey 1 is the **reference year**. It has a GLD do-file. Survey 2 is the
  **new year**. Each folder can be the survey container, the raw master or
  a GLD folder.
- The command compares every raw variable of the two years. Each raw
  variable gets one **match code**: same question and same name (SS), a
  rename (SR), a name that now holds a new question (NS), added (NN) or
  dropped (DR). A kept question can carry **change codes**: the code list
  (C1), the missing share (C2), the storage or the unit (C3), a sharp move
  in the statistics (C4) and the label words (C5).
- The command reads the do-file of survey 1 as text. It gives each GLD
  variable one **reuse class**: reuse, reuse_renamed, review, redo or
  built_by_code. Only the raw inputs that the do-file uses drive the
  classes. Each class names its reasons.
- It writes `plan.json`, `comparison.json` and `report.md` in
  `Work/harmonization/reuse` of survey 2, and nothing anywhere else. The
  files hold counts, shares and summary numbers only, never a data row.
- It makes no model call and no network call. It asks nothing. A refusal
  is one line, and nothing is written.
- `bin/harmonize-compare`, `bin/harmonize-compare.bat` and
  `setup_shortcuts.py` give the short command.

Why: the owner asked for it on 2026-10-06: "lets say we already have
harmonization for 2023, and we need to compare the variable profile, how
much we can re-use the harmonization for 2023... the goal here is to make
ahrmonization more efficinet". This is part A of the design: the
comparison and the plan. The rules follow the skeptic's review. The
datasets pair only by the name stem. The test for each code finds the
B26 change that the total test missed. E excuses only the expected pattern
of the ID, time and weight inputs. Partner variables share a class. A
variable that the reference leaves missing, or that reads a converter name
such as `_v9`, is review. The thresholds were checked on GEO 2021 against
2022 and GEO 2022 against 2023.

What you will see: on GEO 2023 (V03) and GEO 2024 the page says "GEO 2024
can reuse 27 of the 38 agent variables of GEO 2023". lstatus and
wage_no_compen are redo, because their A items, B24 and B25 are not in
2024. Nine variables are review: wave (the quarter codes moved), empstat,
firmsize_l and firmsize_u (B26 has new codes 7 and 8), school and
underemployment (the 2023 logic leaves them missing), potential_lf (it
reads `_v9`), icls_v and unitwage (their partners are redo). The page
warns that the questionnaire files of 2024 are the same files as 2021,
2022 and 2023. The harmonization run does not read the plan yet. Every
agent variable still goes to its agent.

## 2026-10-07: a question in [s] sends a small first message (hash: 7bdbdbe)

What changed: the **card conversation** of `[s]` has two modes.
- A message that asks about the data, the documents or a comparison opens
  **question mode**. The first message holds the card facts, the **column
  names**, the document list and your message. The agent gets a short
  prompt and the data and look-up tools. It gets no output schema, no
  contract and no fill evidence, so it cannot change the proposal.
- A message that asks to change the proposal, for example "set code 9 to
  missing" or "use s1q4 for age", opens **change mode**. The first message
  holds the full context of the fill, as before.
- Code picks the mode from the words of the message. A comparison request
  (a word of compare or benchmark) is always a question. When in doubt, the
  mode is question mode.
- When the agent in question mode finds that your message asks for a
  change, it makes a **change request**. The screen names the tokens of
  one request of a change session and asks you to type yes. Only a yes
  sends the message again, in change mode.
- No tool definition lists the column names now. A column argument has a
  short description, and the tool still refuses a name that is not a
  column. The first message of a fill lists the column names once.

Why: one DEM question in [s] used 25,909 input tokens on its first request
(the request log of 2026-10-04), because it got the full context of the
fill, and the column names went to the model up to 9 times in each request. Owner, 2026-10-06: "yes, we
need to fix that [s] code", and on the column lists: "no thats fine... we
need descriptions".

What you will see: the first request of a question in [s] is about one
fifth of its size before: 5,926 tokens in place of 30,315. A change is
18,717 in place of 30,316, because the tool definitions are shorter. A fill
of 5 variables is 36,347 in place of 47,987. The find does not change
(11,882). These numbers come from invented data with 324 columns, counted
with tiktoken (o200k_base) on the system text, the tool definitions and the
first message. When the agent says that a question needs a change, you get
one more question with a typed yes.

---

## 2026-10-07: every absence of the document map is a hint (hash: 50c03c3)

What changed: code no longer claims that it proves an absence.

- The map slice no longer gives `no_coded_options`. Code counted only the
  answer options that start with "1." or "1)". A questionnaire can print
  "[1] Yes", "1 - Yes", "Yes ..... 1" or "1 = Yes", and the slice then
  said "no coded options" for a document that prints a code on every
  option.
- `no_routing` is now a **hint**, as the other absences are. The stored
  map gives the check "hint" in place of "checked". Code does not know
  every routing form: routing in words with no id, or a column of codes.
- Both prompts say that every absence of the map is a hint. A hint never
  lets a reader skip a page or a document.

Why: the third check found that the slice gave `no_coded_options` as an
absence that code proves, but code does not prove it. A reader that
trusted it could skip the search for a code list. The same test applies
to `no_routing`, so it is a hint too.

What you will see: no change for GEO. The GEO main questionnaire keeps its
pages, its ids and its routing pages, and every GEO questionnaire prints
"1." options. For a document where code finds no routing line,
`python3 Codes/docmap/docmap.py <survey>` now says "no routing line found
(hint)" in place of "no routing line (checked)".

## 2026-10-07: a reader searches one time before it accepts "no routing" (hash: 17f8ca1)

What changed: two fixes to `no_routing` from the second check.

- A line that holds only a question id is now an **id mention**. A skip
  column prints the target id in its own cell, and pypdf gives "B3" as a
  line of its own after "2. No". Such a document no longer gets
  `no_routing`.
- The section find and the LS read no longer skip the search for skip
  rules when the map gives `no_routing`. They search the document one
  time for a skip rule before they accept it. Code does not find routing
  in words with no id, such as "End the interview" or "pase a la seccion
  C".

Why: the check found invented forms that print routing and still got
`no_routing` true: a skip column, and routing in words with no id. The
prompt told each reader not to search such a document for skip rules.

What you will see: no change for GEO. Each GEO main questionnaire prints
routing, and the other GEO questionnaires have no id shape. No GEO
questionnaire has a line that holds only an id. The outline version is
now 3, so an outline-only map is built again, for free.

## 2026-10-07: the document map proves "no routing" less often and drops unproven page ranges (hash: d9e2da7)

What changed: three fixes to the **document map** from the first check.

- The **free outline** finds more routing lines. An answer option now
  counts as routing when it holds a glyph of a symbol font, or when its
  target id stands in brackets, is glued to the glyph, or has a suffix.
  GEO 2024 prints the glyph U+F0E8 glued to the target id, as in "B26"
  on page 5, and also "C7 (a)" on page 9. In the GEO 2024 main questionnaire, the outline now
  finds 194 routing lines. Before, it found 161.
- Code no longer proves "no routing" for a document with an **id mention**,
  a line that names a question id after its start, such as "If No, proceed
  to B5". The slice also leaves `no_routing` out when the model quoted a
  skip rule that code found on its page.
- A section whose anchor is refuted keeps no page range. The anchor is the
  only proof of the ranges, so the slice no longer sends unproven pages.

Why: the check found that code gave `no_routing` true for invented forms
that print routing, such as "1. Yes (A3)" and "If No, proceed to B5". The
prompt tells each reader not to search such a document for skip rules. It
also found that the slice sent the LS pages 9-12 of GEO 2024 after code
refuted their anchor. The true LS pages are 2-3 and 15-16.

What you will see: no change for GEO. Each GEO main questionnaire already
prints routing, and the other GEO questionnaires have no id shape. A map
with a refuted anchor shows no pages for that section, and the reader
searches as before. The outline version is now 2, so an outline-only map
is built again, for free.

## 2026-10-06: the document map tells each find where to read first (hash: a47dc7d)

What changed: readiness can now make a **document map** of each
questionnaire, and each section find and the LS read get the **map slice**
of their agent.

- After the doc check, readiness shows a new block, DOC MAP. Code builds the
  **free outline** of each questionnaire PDF and saves it at once. When a
  document has no map, one billable box gives the estimate of the input
  tokens and of the output tokens, and asks one typed yes. The model then
  reads each page one time. The small documents of one survey share one
  call, and each file gets its own map.
- Code checks every page number and every quote of the answer. A wrong page
  or a wrong quote goes back to the model with its page named, up to 2
  times. After that, each failed claim is kept as "refuted", and no reader
  uses it. The step stops after 2 call groups in a row fail, and at 60
  calls. Each accepted call group is saved at once.
- A map is kept by the hash of the file. The same file in another survey of
  the same country folder gets its map copied for free.
- A find and the LS read of a survey with a map get `document_map` in their
  first message. The rule is "read first": read the mapped pages first, and
  search the whole document as before when the map says nothing or the page
  does not answer. Each absence is a **hint**, except the two **structural
  absences** that code proves for a whole document.
- After each accepted find and LS read, a free **recall check** compares the
  cited pages with the map. `python3 Codes/docmap/docmap.py <survey>
  --recall` prints it.

Why: the owner asked for "a schema that it populates and a description of
what it is, what it contains so the agent knows if it needs to go in there
rather than waste time", and for each find agent to "prioritize the
information provided in that page map before scrolling elsewhere". The
build follows `document-map-DESIGN.md` steps 1 to 3 with the changes of
the skeptic's review (`document-map-CHALLENGE.md`): a smaller schema, "read
first" and not "read only", every absence a hint except the two that code
proves, and the free recall check. The fill, the chain check, the [s]
conversation, the attach rule and the prep label fill do not use the map
yet.

What you will see: readiness asks "map the documents" after the doc check
when a questionnaire has no map. Enter or no makes no model call, and
harmonization then runs as before. A survey with no map gets the same first
message and the same prompt as before. With a map, the first message of
the GEO 2024 SUR find is about 600 tokens longer (the slice and the prompt
passage, measured offline). The map of the three GEO 2024 questionnaires is
one call of about 13,600 input tokens (measured offline). Its output is
not measured yet.

---

## 2026-10-06: a variable stop counts from the answer (hash: 372c2ea)

What changed: a **variable stop** now counts from the moment you answer the
question. A submission or repair of that variable that starts after your
answer is refused, also when a call of the same reply still ran at your
answer. A call that ran at your answer ends as before.

Why: the check of the variable stop, round 2, found that the stop often
waited for the call that ran, and then a later call of the same reply saved
the proposal first. The stop then stopped nothing. The owner's design says
that the slot refuses any later submission or repair.

What you will see: after "Stop which variable?" and a number, the variable
stops, also when the model sent a repair of it in the same reply. Before,
the screen could say "urban is not open now. Nothing was stopped."

---

## 2026-10-06: two fixes to the variable stop (hash: c1dd1e2)

What changed: this entry fixes two faults of the **variable stop**.
- At "Stop which variable?", a character that looks like a digit but is
  not a number, such as "²" or "①", now asks again. A number of more than
  4,300 digits also asks again. Before, such an answer stopped the whole
  run, and each variable of the fill got a failed receipt.
- The model sends all the calls of one request before it reads the replies.
  A submission or repair of the stopped variable that the model sent before
  a tool reply told it of the stop is refused, but it no longer counts as a
  request with no progress. A later one counts, as before. When the gateway
  loses the session, the fill sends its opening text again, and the next
  refusal tells the model again and does not count. Before, such a refusal
  could be the third request with no progress, and then the fill stopped
  the other variables too.

Why: the check of the variable stop, round 1, found both faults. The
owner's design says that another answer asks again, and that the other
variables go on.

What you will see: "²" at the question gives "Type a number from 1 to 3,
or press Enter to go back." and the question again. After a stop, the
other variables go on also when the two requests before the stop had no
progress.

---

## 2026-10-06: Escape stops one variable of a fill (hash: db83899)

What changed: while the paid fill of an agent runs, Escape stops one
variable (a **variable stop**). With two or more open variables, one line
numbers them, and you type the number: "Stop which variable? 1 subnatid1
2 urban (Enter goes back): ". With one open variable, only a typed yes
stops it. Enter alone goes back, and nothing stops.
- The slot of the stopped variable closes. It refuses a later submission
  or repair, the next tool reply tells the model, and the other variables
  go on. A request that is in flight ends, and its request-log row stays.
  A stop never starts a request.
- The stopped variable gets an **unresolved card**: LOGIC says "stopped by
  you during the fill". [s] asks for a note and runs one small fill
  (billable), and [k] skips.
- A rerun treats that card as a skipped card: no card shows, no fill runs
  for it, and the counts give it as unresolved. Its receipt keeps the stop
  (status "failed", "stopped_by": "person"), also after a Ctrl-C.
- Ctrl-C (Ctrl-Break on Windows) still stops the whole run. On a terminal,
  the request in flight at that Ctrl-C gets one request-log row
  "interrupted", as in the [s] conversation, and its late reply changes
  nothing. Escape in the [s] conversation still stops one message. The find
  stays as it was: it has no slot for each variable, so Escape does nothing
  there.

Why: the owner asked on 2026-10-05: "so lets say the model is running for a
variabel and i want this to stop. how do i do taht". Before, only the whole
run could stop. The owner, 2026-10-06: "Yes, create a key to stop one
variable".

What you will see: the dim line "Esc stops one variable of this fill."
before each fill on a terminal, and the section page says "Esc stops one
variable while the fill runs." After a stop: "subnatid1 stopped. The other
variables go on." and "GEO proposals received: 1 of 2, 1 stopped by you".
The fill runs in a second thread while the program watches the keys, as the
[s] conversation does. With no terminal, nothing changes.

---

## 2026-10-06: a Windows setup guide from nothing to the first run (hash: 1289a1b)

What changed: `docs/setup-guide.md` is new. It takes a Windows work
laptop from nothing to the first run of `harmonization-readiness`,
`harmonization-prep` and `harmonization`. It is for a GLD team member who
already has Desktop or App gateway access, and it says where each value of
that access goes. `README.md` links the guide, and
`Codes/readiness/SETUP.md` points to it.

Why: the owner asked for "a guide on how to set this up, like starting from
scratch but that person already has their own desktop/app gateway access".
SETUP.md describes an older branch and misses steps, such as the short
command for `harmonization`.

What you will see: the tools do not change. Two independent readers, one
with App access only and one with Desktop access only, followed the guide
step by step and checked each command, path and screen text against the
code.

---

## 2026-10-06: the entries of this push carry their hashes (hash: 3538f5d)

What changed: the entries of option B, the subnatid1 rule, the check
round 1, the minimum ages and the number routes carry the hashes of their
commits. The entries of the strategy list hotfix and of the stamp before
it carry their hashes too. `BUILD-PLAN.md` says Landed with the hashes,
and `CARD-RULES.md` names the hashes in its list of built rules.

Why: a commit cannot know its own hash, so the next push stamps it.

What you will see: the tools do not change. No VAR page changed in this
push, so no contract gets a new pin, and no run asks a rebuild question
because of this stamp.

---

## 2026-10-05: the routes of firmsize_l, firmsize_u and wage_no_compen run, and they give a number (hash: ab23fc5)

What changed: the **number routes** run now. firmsize_l, firmsize_u and
wage_no_compen are route variables, as the category variables are. A route
gives a fixed number (for example a bound of a firm-size band, or the
midpoint of an earnings band) or the value of a **route column** (for
example the exact count of workers, or the wage amount of the question that
applies).
- The three share the route walk, the classification of the find (routes
  only for a variable that the find marked "several questions"), the chain
  from the data and the **strategy list** of the category variables. A JOB
  or WAGE fill with one of them lists the routes.
- A route column is a raw_answer column that holds numbers. A blank value
  or a declared missing code gives a blank, and no later route runs for
  that person: the first true route wins. A text column is refused.
- The output schemas of the three have the route shape of the category
  variables, with two forms of `assign`: `value` (a fixed number) or
  `source_id` (a route column). The form with an expression is gone,
  because no route ran it. The routes of firmsize_l and firmsize_u may read
  a question now. The catalog was built again, and the audit gives 51 of 51
  for each probe. The contracts did not change.
- The executor, the Stata block (the readable form and the compiled form)
  and the replay of the checker run the routes. Python and Stata give the
  same rows on invented data.
- The card is the route card with the numbers of a number: the values (or
  the bands of CARD-RULES.md section 4 with the statistics), then the route
  table. Each route counts its people after the template lines. The people
  of a route column with a blank value get their own row, for example
  "route 1: no value in f2". A count or a wage below 0 is a flag with its
  count, never a fail. The card of firmsize_u ends with the pair table.
- The fill prompt says how a number gives its value.

Why: the owner, 2026-10-05: "we should dadd that fo rall variables taht
allow multi_question_construction", and the choice "Two steps": the
category variables first (the strategy list, bb2b593), then the routes that
give a number, in the same push as option B. Before, the routes of the
three got the unresolved card "The proposal needs several questions, which
build D runs."

What you will see: on an invented survey (not your data) with 40 invented
people, the firmsize_l card shows (some lines left out):

    LOGIC         questionnaire                                 conclusion
               1  F1 = Yes                                      exact count (value of f2)
               3  F1 = No -> F3 = 5 to 9                        5 to 9 workers (5)
                  data                         GLD map
               1  f1 == 1                      firmsize_l == f2
               3  f1 == 2 & f3 == 2            firmsize_l == 5
    NUMBERS    people asked   40
               -2                                 2    5.0%
               5                                  3    7.5%
               Blank                             24   60.0%
               route  result                           people
               1      exact count                           9
               3      5 to 9 workers                        3
               -      template line: lstatus is not 1       9
               -      route 1: no value in f2               5
               -      no route fits                        10
               flag below 0: 2 people
    ok    Ready for your decision

The output schemas of the three changed, so the next run on a survey with
saved JOB or WAGE work asks the rebuild question for JOB and WAGE, once. A
yes runs the find and the fill of each again (paid). The other agents get
no question. On the same invented survey, the first request of the JOB
fill of firmsize_l and firmsize_u grows from 17,615 to 19,476 tokens: the
two output schemas have the route shape now, and the batch gets the tool
skip_pattern of a batch with a route variable. The first request of the
WAGE fill grows from 22,078 to 22,519 tokens. The fill prompt of every
agent grows by 41 tokens, because the rule of the number assign is in the
common part of the prompt (tiktoken o200k_base).

Later: a route that gives a blank. The open top band of firmsize_u has no
route now, so its people show under "no route fits", with a flag.

---

## 2026-10-05: the minimum ages come from the data when no document states them (hash: 024e274)

What changed: when the agent finds no minimum age in the documents after
one look, code now sets the value from the data (the **value from the
data**). minlaborage gets the youngest approved age with an answer to the
first question of the labour module. ed_mod_age gets the youngest approved
age with an answer to the school attendance question, never the
educational attainment question.
- The agent works as before. It sends an unresolved proposal with the
  reason "the questionnaire states no minimum age" (or "no document states
  a minimum age"), and it names the column of the question first. It never
  writes the value.
- Code then writes a code attempt with the new code-only operation
  `data_minimum`. The operation computes the **data minimum age** from the
  approved age, in Python and in Stata, so the do-file gives the same
  value. An answer is a value that is not blank and not a declared missing
  code.
- The card says "from the data" and shows the three youngest ages with
  their people. [a] approves it. [s] opens the conversation, so you can
  give a documented age.
- A documented age wins. The data minimum then stays a cross-check on the
  card, with its flag when the two differ.
- When code cannot take the value, the card stays unresolved and says why:
  no column is named, age is not approved, the column is not in the data,
  or nobody has an answer.
- The labor-age rule of lstatus reads the approved value. The education
  universe of the do-file (the "Correction min age" lines of the template)
  reads the approved ed_mod_age.
- A saved unresolved proposal with no decision gets its value from the
  data in the next run, after age is approved. No model request is made.
- The look_once and data_minimum statements of the minlaborage and
  ed_mod_age contracts follow the decision. The attendance_age statement of
  ed_mod_age no longer forbids the youngest respondent that code takes. The
  policies list the operation, the fill prompt says the same, and the
  catalog was built again. The audit gives 51 of 51 for each probe.

Why: the owner, 2026-10-05: "how about the PART WITH THE minimum age values?
like if its not in the quesitonnaire in one go, we just look at the minimum
value where the education or labor questona are non missing", and the
choice "Use the data minimum". Before, the data minimum was a cross-check
only, and the card stayed unresolved.

What you will see: on an invented survey (not your data) whose
questionnaire states no minimum age, the minlaborage card was:

    LOGIC      the questionnaire states no minimum age
               youngest age with an answer to q_work: 15
               three youngest ages: 15 (1 person), 48 (1 person)
    flag  Unresolved: approval is unavailable
    [s] spawn agent (billable)   [k] skip

Now it is:

    WHAT       Labor module application age (GLD: numeric integer)
               computed by code
    LOGIC      from the data: every row gets the youngest approved age with
               an answer to q_work
               youngest age with an answer to q_work: 15
               three youngest ages: 15 (1 person), 48 (1 person)
    NUMBERS    15                                 4  100.0%
    NOTES      basis: the questionnaire states no minimum age, so code took
               the youngest approved age with an answer to q_work
    ok    Ready for your decision
    [a] approve   [s] spawn agent (billable)   [k] skip   [c] show the harmonization code

The contracts of minlaborage and ed_mod_age changed, so the next run on a
survey with saved LS or EDU work asks the rebuild question for LS and EDU,
once. A yes runs the find (or the read) and the fill of each again (paid).
The other agents get no question. On the same invented survey, the first
request of the LS fill grows from 23,306 to 23,442 tokens and the first
request of the EDU fill from 13,737 to 13,874 (tiktoken o200k_base). The
fill prompt of every agent grows by 49 tokens, because the rule of the
minimum ages is in the common part of the prompt.

---

## 2026-10-05: a saved lstatus proposal with no decision gets the rebuild question (hash: 6c0a6c2)

What changed: the start check now counts every lstatus attempt of the
**LAB payload**, and not only a decided one. This applies to a survey whose
only saved LS work comes from the labor-status command of before. A
proposal that waits for a decision, or a failed attempt, now makes the LS
payload count as stale, so the rebuild question comes.

Why: the check of this build found a gap. A saved lstatus proposal with no
decision got no question. The LS fill then bought a new lstatus proposal,
and the old proposal was not shown again. The rule of the build is: "A
saved lstatus approval, attempt, extract or find from before this build
must replay, or get the rebuild question".

What you will see: on such a survey, the next LS run asks the rebuild
question for LS. The line names the cause and no decided card, because the
saved proposal has no decision. No answer stops the run and keeps every
file. A yes copies the saved extract for free and runs one LS fill, as
before. A survey with no lstatus attempt of the LAB payload gets no
question.

---

## 2026-10-05: subnatid1 is "<code> - <name>", and code writes the text (hash: 5699d55)

What changed: the subnatid1 contract has the owner's rule "code - name" as
a User decision, in place of the old preference (the **code - name
rule**). When the source column has codes with names (value labels, or the
code labels of a document), the value is "<code> - <name>", for example
"1 - Western". The agent still chooses the source column and the
construction. Code writes the text:
- In a recode of such a column, code writes the target of each row from
  the stored code and its label, after every other check of the fill. A
  target that was right is saved as sent.
- A code with more leading zeros from the agent or the label shows the
  documented width ("01"), and every code gets that width. Code never
  removes a zero, so a text code "01" stays "01".
- These do not change: a recode that groups two or more codes in one row, a
  row that maps a code to another code, a code with no name, a copy of a
  column of names, and a copy of a column of codes with no names.
- A copy of a code column with a value label for every observed code drops
  the names, so the fill refuses it with a repair that names the rule. A
  column with a code that has no value label may stay a copy, because a
  recode would leave that code missing.
- The rule is in `code_name.py`. Only subnatid1 has it: it is the only
  geography variable with a contract, because subnatid2 and the lower
  levels are not in the catalog and subnatidsurvey is deferred.

Not built: a code column with no names next to a separate column of names.
No construction joins two columns row by row yet, so the contract tells the
agent to copy the code column as text and to name the name column in a
limitation.

Why: a run gave "Western" where the earlier runs gave "1 - Western". Owner,
2026-10-05, on the rule "code - name": "ok add it in the next things to
do". When the model writes the text, it can drop the code. When code writes
the text, it cannot.

What you will see: the subnatid1 card shows each stored code and label and
the text that code wrote, for example `1 "Western" -> "1 - Western"`. The
Stata block writes the same text, and the household fill works as before.
The subnatid1 contract changed, so the next run on a survey with saved GEO
work asks the rebuild question for GEO only, once. A yes runs the GEO find
and fill again (paid). On an invented survey (not your data), the opening
of the GEO fill grows from 14,298 to 14,487 tokens (tiktoken o200k_base),
because the statement is longer. The GEO find opening does not change.

---

## 2026-10-05: labor status runs on the normal path of every agent (hash: 899e49d)

What changed: `lstatus` is now a variable of the normal fill of the
labor-status agent (LS), with `minlaborage` and `icls_v`. The separate
lstatus session, its prompt, its own plan page, its own payload (the **LAB
payload**) and its automatic revision are gone. The LS agent follows the
order of the owner:
- With a document, the questionnaire read of the LS payload gives the
  extract, and code builds the LS find from it (the **extract find**).
  lstatus gets the classification "several questions".
- With no document, the LS find is the model find from the **column
  index**, as for every other agent. The minlaborage card is unresolved
  with the reason "no document states a minimum age" and shows the
  **data minimum age**. The lstatus routes take the chain from the data
  (**chain variables**), and the agent writes each question from its
  column (a **column question**).
- Code keeps these rules of lstatus as they were: the labor-age rule and
  its wait for age and minlaborage, the routing-only approval and its free
  copy with the rule, the provided comparison and its code alignment, the
  labor universe, the row-unit gate, and the route table.
- The rules of LS in the fill and find prompts are **section passages**,
  so the other agents do not get them. Their prompts did not change.
- The helpers that `lstatus_pilot.py` shared with the run moved to
  `run_common.py`, and `lstatus_pilot.py` is gone.
- lstatus is a chain variable of the fill now, so the **strategy list**
  of the LS fill names the routes, and `runtime.route_variables` names
  lstatus. The [s] conversation of the lstatus card keeps its own list
  (the strategies of the lstatus executor, the routes included), and it
  names lstatus in `runtime.route_variables` too.

Why: the owner chose option B: "move lstatus onto the normal LS fill with
the coming routes", and for a survey with no questionnaire: "it should
imply the route based on the missing, or near missing responses ... in the
variables". The separate path cost a second session with its own payload,
and it gave no find with no document.

What you will see: the LS run makes one read (or one find) and one fill.
On an invented survey (not your data), the first requests of the LS
sessions cost 27,507 tokens in place of 34,139 (tiktoken o200k_base,
measured with the strategy list of 2026-10-05): the fill grows from
15,908 to 23,283 tokens, and the lstatus session of 14,007 tokens is
gone. A second run of the measure gave up to 14 tokens more, because
the names of the temporary folders differ. With a printed chain, the lstatus card, the Stata block and
the counts are the same as before, line for line (a test checks this on an
invented survey). With no document, the card shows the chain from the data
with the counted steps. The page of `--section LS` has the find row and
the fill row of every agent, and the page of the whole run says "at most
180 requests" in place of 200. The output schema of lstatus changed, and
the variable list of LS changed, so the next run on a survey with saved LS
work asks the rebuild question for LS only. The question counts the
lstatus card of the LAB payload as a decided card that is not reused. A
survey whose only saved LS work is an lstatus card of the LAB payload (the
labor-status command of before) gets the same question, with "1 decided
card is not reused". A yes copies the saved extract of the LAB payload for free when the
questionnaires did not change (the **copied extract**), so the rebuild
pays one LS fill and no second read. The old files stay where they are.

---

## 2026-10-05: the strategy list names the routes of a category variable (hash: bb2b593)

What changed: the **strategy list** of a fill now names the routes
(`multi_question_construction`) when the batch holds a **category
variable** other than lstatus, for example educat7. The [s] conversation of
such a card gets the same list. A batch with no such variable gets the four
strategies as before. The rule of the fill prompt changed with it: it names
the routes together with the list, then it says that only the variables in
`runtime.route_variables` may use them. The rule "classify first" does not
change: routes only for a variable that the find marked "several
questions". The lstatus conversation keeps its own list. The **number
routes** of firmsize_l, firmsize_u and wage_no_compen still get their
unresolved card. A new test fails when a new contract allows the routes and
nobody has decided about it.

Why: the owner found "The executable strategies for educat7 does not
include multi_question_construction...". The list never named the routes,
and the prompt said "use only the strategies" of the list before it named
them, so a model could refuse the routes of educat7.

What you will see: on an invented survey (not your data), the EDU fill and
the [s] conversation of educat7 list the routes. The saved payloads do not
change, because the list and the prompts are not in them. So this change
asks no rebuild question.

---

## 2026-10-05: the contracts of ed_mod_age, underemployment and nlfreason read their pages on this branch (hash: 7a906b8)

What changed: `schema-sources.json` pins `EDU/VAR-ed_mod_age.md` to
acc6d2e and `LAB/VAR-underemployment.md` and `LAB/VAR-nlfreason.md` to
4344be4, on the branch harmonization-2. These are the commits that change
the three pages on this branch. The catalog was built again. The guidance
of the ed_mod_age contract no longer says to use the educational
attainment question when the survey has no attendance question. The
underemployment and nlfreason contracts name the new commit, and their
text does not change. The other entries of this push carry their hashes.

Why: the rebase of the stack gave the commit of the two labor pages a new
hash, so the old pin named a commit outside the history. The routes change
also asked this stamp to pin the ed_mod_age page.

What you will see: the rules do not change, because the User decision
statements already said the same. The contracts of EDU and JOB change, so
the next run on a survey with saved EDU or JOB work asks the rebuild
question for EDU and JOB. A yes runs the find and the fill of each again
(billable). The audit gives 51 of 51 for each probe.

---

## 2026-10-05: the find check drops an entry of a variable that left the brief (hash: 80cf181)

What changed: the **find session** of an agent covers only its **find
variables**. When its answer also gives an entry for another variable of
the agent, for example hhid, the check now drops that entry and accepts the
rest of the find. One dim line names the variable. The entries of the
variables of the brief keep every check that they had. An entry for a name
that is not a variable of the agent is still refused, because a line must
not print a name that only the model gave.

Why: the third check of the find variables change found this cost. If a
real model adds an entry for a variable that left the brief (for example
hhid, because an hhid column exists), the check refused the whole answer.
The repair then cost one more request of the find, with the attached
questionnaires again.

What you will see: on an invented survey (not your data), a SUR find that
also gives an hhid entry is accepted in its first request, and the screen
shows "The SUR find gave an entry for hhid, which the find does not cover,
so the check drops it." The saved find holds no hhid entry. A wrong column
for wave in the same answer still asks for a repair that names only the
wave entry.

---

## 2026-10-05: hhid keeps its code columns on the later cards too (hash: 26f0de3)

What changed: when a variable that code builds goes to the model, and the
saved find does not cover it, its fill or **card conversation** can get an
entry with no column from its card. The entry now holds the source columns
of the code proposal that code makes now from the folder names or prep's
key.

Why: the second check of the **find variables** change found three more
cards whose entry had no column. The first is the card of a changed
result. The second is the card of a failed or stopped fill after `s`. The
third is the rerun of an `s` fill that a Ctrl-C stopped. The model then
got hhid with no column. Before the find variables change, the find gave
hhid its columns on these cards. The find still does not cover hhid, so
the cost of the find does not change.

What you will see: on an invented survey (not your data), these three
cards give the conversation or the fill the key column hhid. The dim line
"The SUR find does not cover hhid, so the agent gets no question of the
find for it." still shows. A key that is not clear has no code proposal,
so its card still gives no column.

---

## 2026-10-04: a code-built hhid that goes to the model keeps its columns (hash: 12ff307)

What changed: when a variable goes to the model and the saved find does
not cover it, the fill or the conversation gets the source columns of the
model proposal behind its card, as before. A card with no model proposal
behind it now gives the source columns of its own proposal. A
**code-built result** has no model proposal, so before, its entry had no
column.

Why: the check of the **find variables** change found this path. With a
clear key, hhid and pid are not in the find. If the execution of the code
result of hhid fails, its failure card allows `s`. `s` with a note then
sent hhid to a fill with no column and no question. If the gate refuses the
code result, its card lets `s` open a **card conversation**, and the
conversation had no column too. The find still does not cover hhid, so the
cost of the find does not change.

What you will see: on an invented survey (not your data), `s` with a note
on the hhid card after a failed code result gives the fill the source
columns of the code proposal (there, the key column hhid). The dim line
"The SUR find does not cover hhid, so the agent gets no question of the
find for it." still shows. A card from code with no source, for example
the card of an unclear key, still gives no column.

---

## 2026-10-04: the find looks only for the variables that go to the model (hash: 5537c27)

What changed: the **find session** of each agent now looks only for its
**find variables**, the variables that the model fills. The variables that
code builds with no model call leave the find:

1. In SUR, the six survey constants (harmonization, countrycode, year,
   survname, vermast and veralt) when their folder names fit, and hhid and
   pid when the confirmed key of harmonization-prep is clear.
2. In DEM, hsize, which code counts from the approved hhid.
3. In IND and OCC, isic_version and isco_version, which code sets from the
   approved industry or occupation codes.

No code reads the find entry of these variables, so nothing else changes
for them. A constant whose folder name does not fit, and hhid and pid with
an unclear key, stay in the find, because the model fills them. The brief,
the output schema and the check of the find name only the find variables,
and the saved find lists them in `variables`. The find prompt now says that
code builds the other variables of the section.

Why: you said "Ok make sure that the find also does not happen for the 8 of
the 14 SUR variables... that indeed doesnt make sense!" Before, the find
always covered every variable of the agent. Your SUR find used 104,343
input tokens over 4 requests and read 5 questionnaire files, and its brief
and its answer held the eight variables that code builds anyway. A free
replay of the routes build also showed that the DEM find failed on this
branch, because its answer had no entry for hsize. That replay now runs:
the DEM find, the DEM fill and the EDU find are accepted. In the EDU fill,
the replay's educat7 routes are refused, because its EDU find gives educat7
no classification. The same happens before this change.

What you will see: on an invented survey (not your data; the six
constants fit and the key is clear), the text of the first
SUR find request went from 9,111 to 5,160 tokens (the brief from 1,373 to
695, the find tool from 6,328 to 3,030). The first DEM find request went
from 4,543 to 4,184 tokens. The tokenizer is o200k_base. The attached
questionnaires and the column index do not change. The find sends this
text again with each of its requests. A saved find of before still loads
with no request, and its extra entries are not used, so no agent runs its
find again because of this change. When a variable goes to the model and
the saved find does not cover it (prep or the folder names changed after
the find was saved, with the same payload), no new find runs: the fill or
the conversation gets an entry for it with no question, and one dim line
says, for example, "The SUR find does not cover hhid, so the agent gets no
question of the find for it." This is rare. When prep's key becomes
unclear, a key with a period part changes the SUR payload, so the rebuild
runs a new find that covers hhid and pid. With no period part, hhid and pid
keep the results that code built before. An agent with no find variable
makes no find request.

---

## 2026-10-04: the recode note of the nlfreason contract keeps your rule (hash: b68654f)

What changed: the contract of nlfreason has one note for each strategy.
The note of the recode (`recode_or_standardize`) said: "Map a documented
availability reason, or search reason when availability reason is
unavailable, into the five canonical categories." It now says: "Map the
documented reason for no availability into the five canonical categories. A
recode cannot test the conditions of availability_first. Recode the reason
for no job search only when the survey asks no question that
availability_first tests. These questions are the reason for no
availability, whether the person could start work and whether the person
looked for work. Then state the limitation. Otherwise, give the reason for
no job search through the routes of multi_question_construction (User
decision)." The note is in `schema-policies.json`, and the catalog was
built again. Only `contract_nlfreason.json` changes. The VAR page and its
pin do not change.

Why: the second check of the D2a move found that the old note gave the
reason for no job search to every person with no availability reason. Your
rule of 2026-09-30 gives it only to a person who could start work and did
not look for work: "if those people who are available to work are not
looking for work, then we go and see what their reason was". The User
decision `availability_first` says the same, but the JOB find and the JOB
fill read the note too. A recode maps the codes of one question and tests no
other answer. On invented rows (they are invented, not a measurement), a
survey asked whether the person looked for work and whether the person
could start work, but asked no reason for no availability. A recode of the
reason for no job search alone, as the old note allowed, gave "1 Student" to
a person who could not start work and "4 Disabled" to a person who looked
for work. On a second set of invented rows, the same kind of recode coded 6
of 16 people against your rule.

What you will see: the JOB fill reads the new note. When the survey asks
one of the three questions, the note sends the reason for no job search to
routes, and the rule check counts the people that the routes code against
your rule. A recode of the reason for no job search stays only for a survey
that asks none of the three questions, with the limitation stated. Code
still checks no recode, so a recode that breaks the note gets no flag on
its card. No card, no check and no value changes. The contract of nlfreason
changes, so JOB rebuilds once: a yes to the rebuild question runs the find
and the fill of JOB again (billable). When this change lands with the D2a
changes below, one rebuild of JOB covers all of them.

---

## 2026-10-04: the relationharm route table counts after the head rule, and the nlfreason rule line states your rule (hash: 8d45ab0)

What changed: two parts of the cards now agree with the rest of the card.

1. **The relationharm route table.** On the relationharm route card, each
   route row now counts its people after the **head rule**. The people
   whose code the rule changed get the **head rule rows** after the row of
   the people outside the universe: "head rule: no head -> head (1)" and
   "head rule: extra head -> other relatives (5)". A new head who had no
   value before the rule leaves the row "no route fits". The route rows of
   each code now add up to the NUMBERS row of that code, as on every other
   route card.
2. **The nlfreason rule line.** The line in LOGIC now says: "rule: the
   reason for no availability first; the reason for no job search only for
   a person who gave no reason for no availability, could start work and
   did not look for work". It is on the route card and on the recode card.

Why: the check of the D2a move found two places where one card
contradicted itself. On invented rows (two heads in household A, two
spouses and no head in household B), NUMBERS showed "2 spouse 1" and "5
other relatives 1", but the route table showed "spouse 2" and no row for
code 5. The route table counted the codes before the head rule. The old
nlfreason line said "when it is blank, the reason for no job search", so it
gave that reason to every person with a blank availability reason. The rule
check, the VAR page and the contract statement `availability_first` follow
your rule of 2026-09-30: "if those people who are available to work are not
looking for work, then we go and see what their reason was". On invented
rows, routes that followed the old line word for word got the flag "rule
check: 4 people get the reason for no job search against the rule" on the
same card.

What you will see: the route table of relationharm on the same invented
rows (they are invented, not a measurement) is now:

    route  result                                        people
    1      head                                               2
    2      spouse                                             1
    3      child                                              1
    4      lodger                                             0
    -      head rule: no head -> head (1)                     1
    -      head rule: extra head -> other relatives (5)       1
    -      no route fits                                      0

NUMBERS shows "1 head 3", "2 spouse 1" and "5 other relatives 1", and the
rows agree. A card where the head rule changes nobody does not change. A
result that was saved before this change keeps its old table. The nlfreason
card shows the new rule line. No value, Stata block, payload or contract
changes, so no agent rebuilds and nothing is billable.

---

## 2026-10-04: the VAR pages of underemployment and nlfreason state your rules (hash: b5def2c; pages: 4344be4)

What changed: the contracts of underemployment and nlfreason no longer
contradict your rules. The contract text comes from the VAR page, so the
two pages changed (commit 4344be4), and `schema-sources.json` pins the
contracts to them. This is the method of the earlier rulings for
relationharm, age and ed_mod_age.

1. **underemployment.** The page `LAB/VAR-underemployment.md` now says
   what your rule says. The wish to work more (more hours, more work or
   another job) alone gives 1. Availability is not required. Before, the
   page said "code 1 only when the questionnaire evidence supports both
   parts", and an escalation trigger made availability a required
   condition. Both are gone. The User decision `wish_alone` stays in the
   contract.
2. **nlfreason.** The page `LAB/VAR-nlfreason.md` and the User decision
   `availability_first` now say the same as your rule and as the rule
   check below. The reason for no availability comes first. The reason for
   no job search goes only to a person who gave no reason for no
   availability, could start work and did not look for work. Before,
   `availability_first` gave the reason for no job search to every person
   with a blank availability reason. The escalation trigger for
   "conflicting categories" of the two reasons is gone, because the order
   decides. The statement `reason_priority` now applies only inside one
   reason question.
3. **potential_lf.** Its page does not change. No sentence on it
   contradicts your rule.

Why: the check of build D2a found: "The contract guidance still
contradicts the owner's underemployment rule." The fill model reads the
guidance and the User decision together. The rule check below found that
the nlfreason statement and the check disagree. For the contract text you
said "ok whatever you think is best". Your rules: "Underemployment should
basically be a question among the employed, who still want to work more
work" (2026-10-04), and for nlfreason "start with why not available to
work, if those people who are available to work are not looking for work,
then we go and see what their reason was" (2026-09-30).

What you will see: no card and no value changes. The contracts and the
output schemas of underemployment and nlfreason change, so JOB rebuilds
once. A yes to the rebuild question runs the find and the fill of JOB
again (billable). When this change lands with the D2a changes below, one
rebuild of JOB covers all of them.

**At landing:** the stack rebases onto harmonization-2, so the commit
of the two pages gets a new hash, 4344be4. The stamp commit must then pin
`LAB/VAR-underemployment.md` and `LAB/VAR-nlfreason.md` again to the new
hash in `schema-sources.json` and build the catalog again. The same holds
for `EDU/VAR-ed_mod_age.md`. Until then, the test
`test_labor_var_pages.py` fails, because the old pin is not in the history.
Run a survey after that stamp, not before it.

---

## 2026-10-04: code checks the rules of potential_lf and nlfreason (hash: 8ab8b95)

What changed: the route cards of potential_lf and nlfreason get the
**rule check**. Code computes your rule again from the answers and flags
the people whose code differs. The flag gives counts, and it never stops
the card.

1. **The question roles.** In the routes of the two variables, the fill
   now names the **question roles**: the job search question and the
   availability question, each with the codes of yes and of no. For
   nlfreason it also names the question of the reason for no availability
   and the question of the reason for no job search. A question that the
   survey does not ask is null. The roles change no value.
2. **potential_lf.** For each person with lstatus 3, code gives 1 when
   the person looked for work but could not start, or could start but did
   not look. It gives 0 when both answers are known and neither case is
   true, and blank when an answer is blank. The template lines then clear
   the same people as in the result. Each person whose code differs
   counts, with one count for each pair of codes.
3. **nlfreason.** The reason for no availability comes first. The reason
   for no job search goes only to people who could start work and did not
   look. Code counts the people with lstatus 3 whose code comes from the
   reason for no job search when the rule does not allow it, with one count
   for each cause: a reason for no availability, could not start work, no
   availability answer, looked for work, or no job-search answer.
4. **When code cannot check.** Routes with no question roles, or with a
   role on a question that has no matched binding, get the flag "code
   cannot check the rule". An nlfreason result that names no search
   question or no availability question gets a flag that names the part
   that code cannot check.
5. A copy or a recode has no routes, so it gets no rule check.

Why: the check of build D2a found: "No code check enforces the order of
the nlfreason routes or the exclusive-or of potential_lf. If the model
writes 'searched and available -> 1' or puts the search reason first,
every check passes." Your words of 2026-10-02: "It should just show me the
numbers rather than deny the coding proposal". Your rules: "Potential_lf
shoud just be seeking but not available or those not seeking but
available" (2026-10-04), and for nlfreason "start with why not available
to work, if those people who are available to work are not looking for
work, then we go and see what their reason was" (2026-09-30).

What you will see: on invented rows (they are invented, not a
measurement), potential_lf routes with "searched and available -> 1" give
these lines under the route table:

    flag rule check: 2 of 12 people with lstatus 3 have a code that differs from the rule
        potential_lf 1 where the rule gives 0: 2 people

nlfreason routes with the search reason first give:

    flag rule check: 5 people get the reason for no job search against the rule
        they gave a reason for no availability: 1 person
        they could not start work: 1 person
        they have no availability answer: 1 person
        they looked for work: 1 person
        they have no job-search answer: 1 person

A card that follows your rule shows no new line. A flagged card still says
"Ready for your decision". The contract statement of nlfreason still says
that the reason for no job search comes when the availability reason is
blank. The check uses your words, "those people who are available to work
are not looking for work", so routes that follow the contract statement can
get the flag for people who could not start work or who looked for work.
The change above ("the VAR pages of underemployment and nlfreason state
your rules") makes the statement say the same as the check.

The output schemas of potential_lf and nlfreason change, and the fill
prompt asks for the question roles. JOB rebuilds once: a yes to the rebuild
question runs the find and the fill of JOB again (billable). No value,
Stata block or contract changes.

---

## 2026-10-04: the route table counts after the template lines (hash: b156cdb)

What changed: each route row of the route table now counts its people
after the **fixed template lines**. This holds on every route card, the
lstatus card included. Each template line that cleared people after a
route gets a row of its own, with the reason. The route rows of each code
now add up to the NUMBERS row of that code, and the rows inside the
universe add up to the people asked.

Why: the check of build D2a found that the two tables disagreed when the
template lines cleared people after a route. On its invented rows, route 1
showed 3 people, but NUMBERS showed "1 Yes 2". The template lines had
cleared an employed person and a person below the labor age. They counted
under "No status", and no row named them. Your card wish of 2026-09-29: "I
want to see that route result and people table".

What you will see: the route table of potential_lf on the same invented
rows (they are invented, not a measurement) is now:

    route  result                            people
    1      searched, not available                1
    2      available, did not search              1
    3      searched and available                 0
    4      neither                                1
    -      template line: age < minlaborage       1
    -      template line: lstatus is not 3        3
    -      no route fits                          1

NUMBERS shows "0 No 1", "1 Yes 2" and "No status 5", and the rows agree.
The lstatus card names its line "labor-age rule: age < minlaborage or
blank". A card whose template lines clear nobody does not change. A result
that was saved before this change keeps its old table. No value, Stata
block, payload or contract changes, so no agent rebuilds and nothing is
billable.

---

## 2026-10-04: nlfreason, potential_lf, underemployment and hsize get cards (hash: 5240c3b)

What changed: the four variables of the waiting list now run. hsize is in
the Demography agent (DEM), and code counts it. nlfreason, potential_lf and
underemployment are in the Main job agent (JOB), and the fill can build each
of them with routes when the find marks it "several questions". The waiting
list is empty.

1. **Where they run.** hsize comes after age in DEM. The three labor
   variables come at the end of JOB, after unempldur_u. This is the agent
   table of BUILD-PLAN.md section 3. They are in JOB and not in LS because
   their universe is the approved lstatus: JOB runs after the lstatus card,
   so its payload holds the approval of lstatus. In LS the fill runs before
   the lstatus card.
2. **potential_lf.** It has a value only for people with lstatus 3, inside
   the labour-module age universe. It is 1 when the person looked for work
   but could not start, or could start but did not look. It is 0 when both
   answers are known and neither case is true. It is blank when one of the
   two answers is blank.
3. **underemployment.** It has a value only for people with lstatus 1. It
   is 1 when the employed person wants more work: more hours, more work or
   another job. The wish alone is enough. Availability is not needed, also
   when the survey asks it in a separate question; your rule replaces the
   rule of the VAR page. It is 0 for an employed person who was asked and
   does not want more work, and blank when the person gave no answer or the
   survey asks no such question.
4. **nlfreason.** It has a value only for people with lstatus 3. The
   reason why the person could not start work comes first. When the person
   gives no such reason (for example, the person could start), the reason
   why the person did not look for work comes next.
5. **The rules in the contracts.** Each rule is a User decision statement
   in the contract of its variable, with your words. The old underemployment
   rule that asked for availability, and the old nlfreason rule that used
   the search reason only when the questionnaire asked nothing else, are
   gone.
6. **Classify first, and the chain from the data.** The three follow the
   rules of the routes build, as every route variable does. The find
   classifies each of them first. The fill may use routes only for a
   variable that the find marks "several questions", and the card then
   says, for example, "built from 2 questions (P1, P2)". A variable that
   the find marks "one question" gets a copy, a recode or a fixed value,
   and routes for it are refused with one line. When the survey has no
   questionnaire and the codebook prints no skip rule, each step of a route
   comes from the data, and code counts who answered.
7. **A check.** A potential_lf or underemployment code that needs a blank
   answer fails the new check **blank part**, and the card shows it under
   the verdict. For example, the route "looked for work and the answer to
   the availability question is not Yes" gives 1 to a person with no
   availability answer, and your rule wants a blank there. A route whose
   other branch is true does not count.
8. **The labor cards.** LOGIC ends with one rule line of your rule, then
   the template lines that clear the people outside the universe (for
   example "template line: potential_lf is blank where lstatus is not 3").
9. **hsize.** Code counts the person records with the same approved hhid,
   with no model call (the operation `household_count`). Every person record
   counts. The VAR page says "Household size must equal the number of person
   records in each household", and relationharm code 6 holds unrelated
   household members, so relationharm leaves no one out. A record with a
   blank hhid gets no hsize. The approved hhid holds the period part of the
   key, so a file that pools periods counts each household in each period.
   The card shows the people with each size, then **households by size**:
   the households and their people in the bands 1, 2, 3, 4, 5, 6, 7-9 and
   10+. The card has no `[s]`, because no model is involved. While hhid has
   no approval, the card says "waits for hhid". The Stata block counts with
   `bysort hhid` and sorts the data back to its order, and Python and Stata
   give the same rows.
10. **The plan page and the summary.** The plan page says "DEM 5 by model
    and 1 by code" and "main job 11". The waiting line is gone from the plan
    page and from the summary line.

Why: you said on 2026-10-04, about the items of build D: "1 2 6 7.
Potential_lf shoud just be seeking but not available or those not seeking
but available. Underemployment should basically be a question among the
employed, who still want to work more work. Nlfreason i think we talked
about that. I think pretty much they are all important". Items 1 and 2 of
build D are these four variables. For nlfreason, your rule of 2026-09-30:
"start with why not available to work, if those people who are available to
work are not looking for work, then we go and see what their reason was".

What you will see: the contracts of hsize, nlfreason, potential_lf and
underemployment change in one change, and the payloads of DEM and JOB get
new tasks. So DEM and JOB rebuild once. The next run on a survey with saved
work asks the rebuild question for DEM and JOB, and a yes runs the find and
the fill of each again (billable). hsize itself costs no request. The other
agents do not change. The audit still gives 51 of 51 for each probe; the
four variables were in the active catalog before, and now they are in the
agents too (51 agent variables, it was 47). This change does not change
the VAR pages of the four; the User decision statements override the older
guidance (the policy precedence of each contract). A later change ("the VAR
pages of underemployment and nlfreason state your rules", above) changes
two of the pages. This change sits on the routes change
below (commit acc6d2e). When both changes land before the next run, one
rebuild of DEM and JOB covers both.

---

## 2026-10-04: the version on the card of its detailed code, and the crosswalk step (build D2b; hash: 64d7397)

What changed: two items of build D, the version pairs on one card (item 6)
and the crosswalk step (item 7).

1. **The version pair.** `isic_version` shows on the card of
   `industrycat_isic`, and `isco_version` on the card of `occup_isco`. After
   the free checks of the detailed result, code sets the version from its
   codes, with the same rule as before (the **documented version**, else
   the **full match**, else the declared version). Code writes the version
   attempt at once and checks it. The title names both variables, for
   example "Labour (IND) 2-3/4 · industrycat_isic, isic_version". WHAT has
   one more line, for example `version: "isic_4" (ISIC Revision 4), set by
   code from the codes`, and NOTES gives `version basis: ...` and the flag
   of the version rule. `a` approves both, `k` skips both, and `c` shows the
   code of both. The separate version card is gone. The version keeps its
   own approval.json and its own block of the do-file. Its result.json pins
   the result of the detailed attempt, so a later new approval of the
   detailed code makes the version stale, as before.
2. **A version that code cannot set.** For example, the assembled data
   holds columns named `isic_version` and `isic_version_src`. WHAT says
   "version: none, code cannot set it", one flagged NOTES line gives the
   reason, and the version keeps its own unresolved card after the pair
   card. A version result that cannot be approved also keeps its own card.
3. **The crosswalk step.** A new operation, `crosswalk`, for
   `industrycat_isic` and `occup_isco`. The agent names a bundled table,
   and code maps each source code through it. A text code loses its first
   dot (the NACE class 01.11 is 0111), and a code of 1 to 4 digits is padded
   on the left to 4. A code with one target gets that target. A code with
   two or more targets (a **split code**) stays blank, because the tables
   hold no weights; the card says "split rule: unresolved". A code that is
   not in the table stays blank too. The version of a crosswalk result is
   the target of its table (`isic_4` or `isco_2008`), and the full match
   does not run for it. The Stata block is a recode list of the table, so
   the do-file needs no table file. A Python-Stata test runs each table.
4. **The card of a crosswalk.** Under the rule line, one fact a line: "one
   target" with its codes and people, "split codes" with the split rule,
   "not in table", and "not a code" for a value that no table can hold.
   Under the split codes and the codes not in the table, at most 12 codes
   with their people. A value that is not a code is counted and never
   named.
5. **The tables.** Three files in `Codes/tools/resources`, byte-identical
   to their sources, with the URL, the date and the SHA-256 in the README:
   NACE Rev. 2 to ISIC Rev. 4 and ISIC Rev. 3.1 to ISIC Rev. 4 from the UN
   Statistics Division (downloaded on 2026-10-04), and ISCO-88 to ISCO-08,
   the ILO table as the GLD repository holds it. The ILO pages answered 403
   with a Cloudflare challenge, so that file comes from the local clone of
   worldbank/gld. Code checks the SHA-256 of a table before it reads it.
6. **A national classification.** No table maps it yet. The agent sends an
   unresolved proposal whose limitation starts "No bundled table maps", and
   the card says "no bundled table maps the codes of <column>". A
   crosswalk with no operation gives "needs a crosswalk with no bundled
   table (a later build)"; it said "needs a crosswalk (build D)".
7. **The tool of the fill.** The answer of `analyze_gld_classification`
   gives `crosswalk_fit`: for each table, how many distinct codes of the
   column are in it, and how many of those have one target. The tool now
   also accepts a text NACE code with its dot, for example 01.11. A number
   with a fraction (12.25) is still refused, so no amount reaches the
   model.
8. **The contracts.** The policies of `industrycat_isic` and `occup_isco`
   list the operation `crosswalk` and one more "User decision" rule. Their
   contracts and output schemas are built again. `industry_orig` and
   `occup_orig` get no crosswalk: their contracts keep the original codes.
   The second-job variables are deferred and have no contract.

Why: the owner, 2026-10-04, on the items of build D: "1 2 6 7 ... I think
pretty much they are all important". Item 6 is "The version pairs on one
card" and item 7 is "The crosswalk step (four-digit NACE to ISIC)". Many
surveys code industry or occupation in another classification, for example
NACE Rev. 2.

What you will see: one card less in IND and in OCC, with the version on the
card of the detailed code. A survey with NACE, ISIC Rev. 3.1 or ISCO-88
codes can get ISIC Rev. 4 or ISCO-08 codes, with the counts of the split
codes and of the codes that are not in the table. The contract change makes
the next run on a survey with saved IND or OCC work ask the rebuild question
for IND and OCC one time: "IND: a code update changed its GLD contracts or
variables". A yes runs the IND find and fill again, and the OCC find and
fill again (billable).

---

## 2026-10-04: code compares each card with the stored series, and [s] asks before it uses tokens (hash: e8d3f13)

What changed: the cards of seven variables show a comparison with
published figures that code computes, with no model request. A comparison
request in `[s]` that these figures do not cover now asks first whether
to use tokens.

1. **The stored series.** A fixed list in
   `Codes/benchmarks/shortlist.py` names the published series of each
   variable and how they pair with our codes:
   - `lstatus`, aged 15+: the unemployment rate (lstatus 2 among 1 and 2;
     WDI SL.UEM.TOTL.ZS, ILOSTAT UNE_DEAP_SEX_AGE_RT_A), the employment to
     population ratio (lstatus 1 among every code; WDI SL.EMP.TOTL.SP.ZS,
     ILOSTAT EMP_DWAP_SEX_AGE_RT_A) and the labor force participation rate
     (lstatus 1 and 2 among every code; ILOSTAT EAP_DWAP_SEX_AGE_RT_A).
   - `educat7`, aged 25+: educat7 3 or more and 5 or more (WDI
     SE.PRM.CUAT.ZS and SE.SEC.CUAT.UP.ZS). On the ILOSTAT side
     (POP_XWAP_SEX_AGE_EDU_NB_A), 3 or more pairs with the ISCED-11 levels
     1 to 8, and 5 or more with the levels 3 to 8, over the total less the
     level that is not stated.
   - `industrycat10`, the employed aged 15+: agriculture (code 1), industry
     (codes 2 to 5) and services (codes 6 to 10). WDI SL.AGR.EMPL.ZS,
     SL.IND.EMPL.ZS and SL.SRV.EMPL.ZS; ILOSTAT EMP_TEMP_SEX_ECO_NB_A.
   - `occup`, the employed aged 15+: the share of each ISCO-08 major group
     (ILOSTAT EMP_TEMP_SEX_OCU_NB_A). ISCO group 0, the armed forces, is
     occup 10 ("Armed forces occupations" in the contract).
   - `empstat`, the employed aged 15+: the wage worker share, empstat 1
     (WDI SL.EMP.WORK.ZS; ILOSTAT EMP_TEMP_SEX_STE_NB_A, the employees).
   - `urban`: urban 1 (WDI SP.URB.TOTL.IN.ZS). `male`: the female share,
     male 0 (WDI SP.POP.TOTL.FE.ZS).
   - `weight` keeps the populations on its card, as before.
2. **The fetch.** The fetch question does not change. After a yes, the
   fetch also keeps the stored series in benchmarks.json, in a new part
   `shortlist`. The WDI series go into the one WDI request. The ILOSTAT
   series that the fetch already reads take that value. Four ILOSTAT
   series get one request each (EMP_DWAP_SEX_AGE_RT_A,
   EAP_DWAP_SEX_AGE_RT_A, POP_XWAP_SEX_AGE_EDU_NB_A and
   EMP_TEMP_SEX_OCU_NB_A), so the fetch sends 4 more requests. The year
   rule is the same: the survey year, else the nearest year within 5
   years. A failed request makes the next run ask the fetch question
   again. A benchmarks.json from before this change has no `shortlist`
   part, so the next run asks the fetch question again too.
3. **The COMPARE block.** Before a card of these variables shows, code
   computes ours with the approved weight, and with the approved age for
   an age group. The block starts with "stored series, computed by code
   (no tokens)". Then each source and year gets a small table: the measure,
   ours, the published value and the gap. A source line names the series.
   A year that is not the survey year gets a flag, for example "2024, 1
   year before the survey". A series with no value gives one line. With no
   approved weight, or fewer than 30 people, the block says why it gives
   no ours.
4. **The token question.** In `[s]`, code reads each message that gets
   the comparison tools (a word of compare or benchmark, or the name of a
   source: official report, WDI or ILOSTAT) before it sends anything. In a
   note on the `lstatus` card, code reads a note with the word compare or
   benchmark. When the stored comparison covers it, you see "The stored
   comparison for occup is on the card above (ILOSTAT 2025, 10 groups). No
   tokens are needed." and nothing is sent. A message is covered only when
   each of its words is on a fixed list: a request word (compare, with, our
   estimates, rate, share and the like), a stored source, a stored series
   id or year, the variable, or a word of a stored measure that has a
   published value (its label, the base of its table, the words of its
   source line). Any other word makes the message not covered, for example
   "Compare the informality rate with ILOSTAT." or "What does the official
   report give for the urban share?". A change request that names a
   source, for example "Recode urban as WDI defines it.", gets the question
   too, because its comparison tools can make a look-up. Then
   you see "The information requested is not part of the stored series.
   Looking it up uses the agent: about 30,000 tokens a request, 3 to 6
   requests (about 90,000 to 180,000 tokens). Type yes to use tokens to
   look it up (Enter skips):". The number is the input tokens of the last
   request of this conversation in the request log. With no request yet,
   it is the size of the opening of the conversation, which code builds
   with no sign-in and no request (4 characters for one token). Only a yes
   sends the message.
5. **The search of the agent.** `search_ilostat` and `search_wdi` list
   the stored series of the variable first, marked shortlist, then the
   catalogue.
6. **What stays.** The comparison tools and the rows of 2026-10-03 stay
   for the official report and for a request outside the stored series.

Why: the owner said on 2026-10-04: "so it shoudl shortlist the relevant
indicators already in our series rather than looking up the entire
series... and its just code i dont understand why its using reasoning? its
just code you can run". Then: "yes, do that shortlist, include
occupation... but sometimes we will ask for variables outside the series,
we need to ask that first, say, the information requested ins not part of
the stored series, do you want to use tokens to read? it would be 30,000
tokens (say that)... do a mock up". He approved the mockup with "yes".

What you will see: the cards of lstatus, educat7, industrycat10, occup,
empstat, urban and male show the comparison at once, with no model
request. A comparison request that the card already answers costs no
tokens, and any other comparison request tells you the cost first.

---

## 2026-10-04: the lstatus card talks with its agent, and its read obeys the rules (hash: 9627133)

What changed: the lstatus card works like every other card now. The review
of lstatus found that its card still ran the pilot loop of 2026-09-29.

1. **[s] on the lstatus card opens the conversation.** Before, [s] asked
   "What should the agent change?", and each note bought a new paid session
   that saw neither the card nor the earlier proposal. Now the agent sees
   the card, the saved questionnaire extract and the printed universe of
   the labor module. A question gets an answer in text, and the card stays
   as it was. A change gives a revised card, and NOTES says "set by you in
   the conversation: <your message>". Escape stops one message. This holds
   for the normal card, the card of a failed session and the copy with the
   labor-age rule. On the lstatus card that waits for minlaborage, [s] says
   why no agent can run yet.
2. **No automatic revision after your change.** A revised proposal from the
   conversation never starts the second paid session. The revision of a
   first proposal that is partial or fails a check does not change.
3. **No questionnaire read after a card.** The questionnaire read of the
   labor-status agent runs only before the first card of the agent, or
   after you say yes to the question "run these finds again". [s] and the
   lstatus session never read. With no saved extract, one line says so, and
   the agent works from the card or from the questionnaire files.
4. **Doc/Technical counts.** A survey with no file in Doc/Questionnaires
   but a codebook in Doc/Technical (or a DDI codebook) now gets its
   questionnaire read. A survey with no document at all gets a true reason,
   and the start question no longer offers a read that cannot run.
5. **A failed lstatus session says why.** One line names its requests and
   the rule that stopped it, for example "after 3 requests (it stopped
   after 3 requests with no progress)".
6. **The card.** WHAT comes from the GLD contract. The UNIVERSE block is
   gone: the universe is the first line of NUMBERS ("column Age >= 15"),
   the labor-age rule is the line after "people asked", and the recall
   period opens LOGIC. NUMBERS flags a low share of eligible people with a
   labor status and a missing unemployment route. The route table counts
   each route after the labor-age rule, and the people that the rule sets
   to missing have their own row. The comparison with the NSO status counts
   only the people inside the universe, and a comparison with no code
   alignment gets a flag. The lines say "lstatus approved" and "lstatus
   skipped for now".

What you will see: the same talk question as on the other cards, a card
with no UNIVERSE block, and no "Agent revision requested" on the lstatus
card. Nothing costs a new paid rebuild: no contract and no payload format
changed, so the saved payloads and the saved approvals stay valid.

Why: the owner, 2026-10-04: "Can you fix lstatus? its still based on the old
system i think... then the spawn agent still ask what should the agent
change, you need to do a deep review of lstatus somethings wrong there".
Asked about "option A now, stop the automatic revision after your change,
remove the UNIVERSE block, and card fixes now", he answered "yes". The
partial lines of the card did not change: partial proposals stay set aside
since 2026-09-29.

---

## 2026-10-04: routes for every category variable, and the minimum ages (hash: acc6d2e)

What changed: any **category variable** can now be built from two or more
questions with routes, as lstatus is. The find first gives each variable a
**classification**, and routes need "several questions". A route can take
its chain from the data when no document prints it (the **chain source**).
The cards of minlaborage and ed_mod_age show the **data minimum age**, and
ed_mod_age uses the school attendance question only.

1. **Which variables.** A category variable has a closed list of GLD codes
   in its contract, and a fill can recode it. There are 17: urban, male,
   relationharm, marital, school, literacy, educat7, lstatus, potential_lf,
   underemployment, nlfreason, empstat, ocusec, contract, industrycat10,
   occup and unitwage. None of them has text codes. lstatus keeps its own
   path: the labor-age rule, the provided comparison, the labor universe
   and its own session. The 16 others get the routes of this change. The
   policies of urban, male, industrycat10, occup and unitwage did not allow
   routes, and now they do. potential_lf, underemployment and nlfreason
   still wait for build D.
2. **The contracts.** The output schema of each category variable has the
   route shape of lstatus: the questionnaire logic, the data logic, the
   substitutes and the route label, and a condition may read a question.
   A recode still needs no questionnaire evidence where it needed none
   before. The operations stay the closed set. The audit gives 51 of 51 for
   each probe (the constructive proposal, the forbidden strategy, the
   unsupported operation and the three dependency-revision probes).
3. **The fill.** The fill gets `route_variables`, the variables of its batch
   that may use routes. The prompt says when: a value that needs two or more
   questions, for example educat7 from "ever attended", "completed" and
   "level". A value that one question gives stays a recode. The find lists
   every question that such a value needs. The `[s]` conversation follows
   the same rules, so it can revise the routes. The routes of a variable
   that is not a category variable (for example wage_no_compen) still get
   the card "needs several questions (build D)".
4. **The card.** A route card shows UNIVERSE, then LOGIC with the
   questionnaire table ("E1 = Yes -> E2 = No -> E3 = Primary" and
   "primary incomplete (2)"), the data table ("e1 == 1 & e2 == 2 & e3 == 1"
   and "educat7 == 2") and the codes used, one line for each column. NUMBERS
   shows the GLD codes, "No level (no route fits)", "not asked", the route
   table and a flag for each large group of people whom no route fits, for
   example "3 people said Yes to E1 and No to E2 but have no answer to E3".
   A route that the questionnaire chain cannot reach gets a flag. NOTES
   starts with "routes: 8 from 3 questions (E1, E2, E3)". `[c]` shows one
   `replace` line for each route and one line that clears the people
   outside the universe. The routes of relationharm keep the long Stata
   form, because the head rule follows them. This is the mockup that you
   approved.
5. **The minimum ages.** The agent looks once for minlaborage and
   ed_mod_age: the find's shortlist and at most one search. When the
   questionnaire states no minimum age, the proposal is unresolved, and the
   card says "the questionnaire states no minimum age". The agent lists the
   column of the question first in the sources: the school attendance
   question for ed_mod_age, the first question of the labour module for
   minlaborage. Code then shows, on a resolved and on an unresolved card,
   "youngest age with an answer to <column> (<question>): N" and the people
   at the three youngest ages, from the approved age. A proposed value that
   differs gets a flag with both numbers. With no such column, or with no
   approved age, the card says so. The data minimum is a cross-check and
   never the value. Code does not count the searches of each variable,
   because a search names no variable; the prompt and the contracts hold
   the rule of one search.
6. **ed_mod_age.** The prompt, the policy statements and the VAR page
   `EDU/VAR-ed_mod_age.md` no longer fall back to the educational
   attainment question.
7. **Classify first.** The find gives each shortlisted variable the field
   `classification`: "one question" or "several questions", with a one-line
   reason that names the questions. It is part of the find submission, so it
   costs no extra request, and the saved find keeps it. With no field the
   variable is "one question", so a saved find of before stays valid. The
   find of LS, which code builds from the extract, carries "one question".
   The fill uses routes only for a "several questions" variable. Routes for
   a "one question" variable are refused with one line, and the fill repairs
   them within its repair rules. A recode of a "several questions" variable
   is allowed, and its card shows the flag "the find named 3 questions (E1,
   E2, E3); the proposal uses 1". The card of a "several questions" variable
   shows "built from 3 questions (E1, E2, E3)" under WHAT. In the `[s]`
   conversation the person can change the classification; the card then
   says "as you asked in the conversation".
8. **A chain from the data.** Each route of a category variable other than
   lstatus has a chain source: "questionnaire" (the printed chain, the
   default) or "data". A route with the source "data" lists its data steps:
   the question, the filter question before it, the codes of the filter
   after which the question is asked (or "no skip"), and a one-line reason.
   Code counts each step: the new fill tool `skip_pattern` gives, for each
   answer of the filter and for blank, the people and the people who
   answered. The agent cannot type a count; a typed count fails the schema.
   People outside the condition who answered are "answered anyway" when
   they are at most 2% of the people outside it. Above 2% code refuses the
   step, unless the agent marks it "no skip" with a reason. The card titles
   the questionnaire table "chain inferred from the data (no
   questionnaire)", lists each step with its counts and its source, and
   shows the flag "Check the chain before you approve". One chain may mix a
   printed step and a data step. lstatus does not change; its fix waits for
   the lstatus review.
9. **The decision order.** Before the fill, code reads the file names of
   Doc/Questionnaires. With a questionnaire, the fill works as before, and a
   step whose filter the agent does not cite from a page that it read is a
   data step; no extra read or search classifies a step. With no
   questionnaire, code checks the codebook once: the universe lines of a
   DDI .xml codebook, the rule column of an Excel or CSV codebook, or one
   search of the PDF codebooks for "skip", "go to", "if" and "universe".
   With no skip rule, every step comes from the data, and the fill gets
   `route_chain` in its runtime. The check makes no model request.

Why: the owner, 2026-10-04: "ok suppose educat7 requires several questions
to build like lstatus, it will not build it?", then "ok so that should be
possible with any GLD variable.., to build with several questions" and "ok
but isnt this just borrowing from the code of lstatus rather than starting
from scratch", then "yes do that, but lets visualize first". After the
mockup: "ok that looks good". On the minimum ages: "it should still show
unresolved, BUT somewhere it should show the minimum age with non-missing
values... It should not look so hard in the questionnaire... for minimum
education that should be based on school attendance, not educational
attainment". On the classification: "The routes -- it should first classify
if this is a multi-varianle of multi-qeuestion resopnse rather than making
all responses assumed to be multi-variable because the currentset up might
work". On a survey with no questionnaire: "if no questionnaire, then it
should imply the route based on the missing, or near missing responses (bec
some people might be responding by mistake that can be judged by reason) in
the variables...", and "it should just be reading off the file names in
Doc/Questionnaires, not digging deep into the files right? we dont want to
waste tokens for that".

What you will see: all the contract changes of this build are one change,
so each agent rebuilds once. The next run on a survey with saved work asks
the rebuild question for DEM, GEO, EDU, LS, JOB, IND, OCC and WAGE ("a code
update changed its GLD contracts or variables"). A yes runs the find and
the fill of each again (billable). SUR does not change. The later stamp
commit must pin `EDU/VAR-ed_mod_age.md` to the commit of this build and
build the catalog again, which changes the ed_mod_age contract once more,
so run a survey after that stamp, not before it.

---

## 2026-10-04: the agent can count rows and check the households (hash: 394788f)

What changed: the fill, the `lstatus` session and the [s] conversation get
two new tools, `count_where` (the **count tool**) and `household_check`
(the **household check**). Both tools give counts only. They never give a
row or a household id.

1. **Count the rows of a condition.** `count_where` counts the rows that
   meet a condition. The agent writes the condition as the `when` of a
   scope, so the count is the count of the rows that such a scope selects.
   An input is a column of the assembled dataset, a temporary variable, or
   an approved GLD result of the run, such as `lstatus` or `age`. One
   example is the employed with no industry: `lstatus` 1 and
   `industrycat10` missing. Other examples are the unemployed with hours
   above 0 and the people younger than `minlaborage` with a labor status.
2. **What the count gives.** The count and its percent of all rows. With
   "among" (a second condition), the answer also gives the count and its
   percent among those rows, for example among the employed. With "by"
   (one categorical column), it gives the same numbers for each group. The
   answer also gives the **unknown rows**. In an unknown row, a blank in a
   tested column leaves the condition open. An example is an unemployed
   person with no hours, for the condition "hours above 0".
3. **Check the households.** `household_check` groups the rows by the
   approved `hhid`. When `hhid` is not approved yet, it uses the household
   parts of the prep key. With no key, it says so in one line. It has three
   kinds:
   - "constant": the households where a column differs among the members,
     such as `urban`, `subnatid1`, a household weight, `int_month` or
     `wave`. It gives the households, the people, and how many households
     have 2, 3, ... values. It also counts the households with one value
     and some blank members, and the households where every member is
     blank.
   - "size": the households by size, the mean, the median and the largest.
   - "composition": the households with no head, with two or more heads,
     with a spouse younger than 12, with a child older than the head, with
     a parent younger than the head, and with a head younger than 15. It
     reads `relationharm` and the age. For `relationcs` or a column of the
     survey, the agent gives the codes of the head, the spouse, the child
     and the parent.
4. **What they refuse.** They refuse a row key, an identifier (also the
   approved `hhid` and `pid` in a condition), a GLD result that is not
   approved, and a condition that does not follow the language of a scope.
   A text column whose values the profile withholds can only be tested for
   a blank. Each refusal is one plain line.
5. **Where the answers go.** The answers go only to the agent of the
   session. Nothing is saved, and the request log keeps only the tool
   name, as for every tool. The comparison session of a card keeps its
   comparison tools only.

Why: the owner asked "what other tools do you expect the agent to need but
not there? think like a harmonizer". Four tools came back, and the owner
answered "ok do 1 and 2".

What you will see: in [s], "how many employed have no industry?" gets the
count, its percent among the employed and the unknown rows. "how big are
the households?" gets the household sizes. Before, the agent had no tool
for these questions.

---

## 2026-10-04: the agent can make age groups and other temporary variables (hash: ec528fe)

What changed: the fill, the `lstatus` session and the [s] conversation get
a new tool, `make_variable`. It makes a **temporary variable** from one
column of the assembled dataset. The cross-tab can also group a column in
the same call, and [s] now answers a question about the data with the data
tools.

1. **Bands.** The agent gives the cut points, for example 15 and 20 for
   the age groups "0 to 14", "15 to 19", "20 and over" and "missing". The
   first group starts at the youngest age when that age is 0 or more;
   otherwise it is "below 15". The agent can also name the groups.
2. **Groups of codes.** The agent puts codes into new groups, each with
   its label, for example marital 1 and 2 as "in union". A code that no
   group names goes to the group "other". A missing value stays "missing".
3. **The name and the answer.** The name gets the prefix `tmp_`, for
   example `tmp_agegroup`. The answer gives the count and percent of each
   new group, never a row. A name that exists is replaced only when the
   agent asks to replace it.
4. **Where it lives.** The variable lives only in the memory of its
   session: one fill, one `lstatus` session or one [s] conversation. It is
   never saved to the dataset, the proposal, `result.json`, the card, the
   do-file or a log. The request log keeps only the tool name, as for every
   tool. A new session starts with none. The comparison session of a card
   keeps its comparison tools only.
5. **Where it is used.** `cross_tabulate_columns` takes it as a column,
   and `summarize_by` takes it as the group column ("by").
6. **The named groups in one call.** `cross_tabulate_columns` takes
   "groupings": the bands or the groups of a column, so the table shows
   the groups that the person named. Such a column can have more than 40
   values. The tool never picks the groups. A column of numbers with more
   than 40 values and no groups gets one line, for example "age has 114
   values. Name the groups, for example 0-14, 15-19 and 20 and over." The
   [s] agent then uses the groups of the message or asks for them.
7. **What it refuses.** A row key, an identifier, free text, more than 20
   groups in a new variable, and a table of more than 200 cells. Each
   refusal is one plain line.
8. **Questions about the data in [s].** A question such as "what is the
   minimum value of age who responded to s4aq1" gets an answer from the
   data tools (`summarize_by`, `cross_tabulate_columns`, `make_variable`,
   `read_column_profiles`). The agent never answers "the card does not
   report it" when a tool can compute it, and it names a missing tool in
   one line. A question is not a change: the proposal stays as it is.
9. **Every group of `summarize_by` gets its numbers.** A group with at
   least one number gets its mean, median, minimum, maximum and
   percentiles, also a group of 1 person: its one number is its mean, its
   minimum and its maximum. The SD needs 2 numbers. The line of all rows
   keeps all its numbers. The first build of `summarize_by`, on the same
   day, gave a group of fewer than 10 people its counts only.

Why: the owner said: "also, it should be able to create a temporary
variable, say i asked the agent to crate an age variable by 0 - 14, 15 -
19 and 20 and above, but it cannot do that". On the cross-tab he said:
"well im not saying create bands automatically, wha ti want is if i
specify the age groups to tabullate, it can do that". On the minlaborage
card he asked for the youngest age among the people who answered s4aq1,
and the agent said that the card does not report it. He said: "NO i am
just asking, i want you to summarize the data". Asked whether every group
should show its full numbers, even a group of 1 person, he said: "yes
remove that binding".

What you will see: in [s], "make age 0-14, 15-19 and 20 and over and
cross-tab it by marital" gives the table of those groups. A question about
the data gets numbers. A group of 1 person shows its number as the mean,
the minimum and the maximum.

---

## 2026-10-04: the agent can summarize a column with many values for each group (hash: c445111)

What changed: the fill, the `lstatus` session and the [s] conversation get
a new tool, `summarize_by` (the **summary tool**). It summarizes one column
that holds numbers, such as an age, for each group of one categorical
column.

1. **What it gives.** For each group: the rows and the missing count (rows
   with no number). With at least one number, also the mean, the median,
   the minimum, the maximum, and the 10th, 25th, 75th and 90th
   percentiles, and with 2 numbers or more the SD, rounded to 2 decimals.
   The answer also has the line of all rows. The missing values of the
   group column form the group "missing". The numbers count rows, with no
   weight. The percentiles follow Stata's `summarize, detail`.
2. **The bands.** The agent can give 1 to 12 cut points, for example 15,
   25 and 65. Each group with statistics then gets the counts of the
   **summary bands** "below 15", "15 to below 25", "25 to below 65", "65
   and over" and "missing".
3. **What it refuses.** A row key, an identifier, free text, a group column
   that the cross-tab refuses, and more than 50 groups. Each refusal is one
   plain line. A text column whose values are all numbers counts as
   numbers.
4. **The prompts.** The fill, the `lstatus` prompt and the [s] rules say
   when to use it, for example for "the age of the people whose answer is
   blank".

Why: the owner asked in [s] for the age of the people with a blank answer
to the marital source variable. The cross-tab refused the age, because it
had 114 distinct values, and the agent had no other tool. The owner said:
"so when i asked what is the age of the people with blank response to the
marital source variable, it says it would not tabulate this continuous
field because it has 114 distinct ages, but it couldnt collect that
information at all? just summarize? its so simple".

What you will see: in [s], such a question gets an answer with the mean,
the median, the percentiles and the range of the ages of each group, and
with the band counts when the agent uses bands.

---

## 2026-10-03: the population comes from ILOSTAT when WDI gives none (hash: 1fb3956)

What changed: when the WDI request of the benchmark fetch gives no
population, the fetch takes the population from ILOSTAT (UN estimates). WDI
stays first: a WDI value is never replaced.

1. **When it happens.** The WDI request failed, or it gave no value within
   5 years of the survey year. The fetch then sends one or two more requests
   to ILOSTAT, under the same yes. A WDI request that gave the total
   population but not the population aged 15 and over gets only that one
   from ILOSTAT.
2. **The series.** The population aged 15 and over is POP_2WAP_SEX_AGE_NB_A
   (both sexes, age 15+). The total population is that value plus the
   children aged 0 to 14 of CLD_2POP_SEX_AGE_NB_A, of one common year. Both
   are UN estimates in thousands, so the fetch multiplies them by 1,000. The
   year rule is the same as for WDI: the survey year, else the nearest year
   within 5 years. For THA 2003 on 2026-10-03, the total was 64,868,168
   (WDI says 64,868,166), and the population aged 15 and over was
   49,974,435.
3. **What benchmarks.json keeps.** A new part, `population`, names the
   source ("WDI" or "ILOSTAT (UN estimates)"), the year and the value of each
   population. A failed ILOSTAT request keeps no value, as before.
4. **The weight card.** A population from ILOSTAT has no "WDI" in its
   label. The line under it names the year and the source, for example
   "population of 2003, ILOSTAT (UN estimates)". A year that is not the
   survey year adds the gap, as before.
5. **The fetch line.** One dim line under it names the fallback, for example
   "WDI did not answer; the population comes from ILOSTAT (UN estimates)."
   The line of `python3 Codes/benchmarks/benchmarks.py <survey> --yes` does
   the same. When WDI and ILOSTAT both fail, you see one line and no
   population, as before.
6. **The question and the plan page.** A population from ILOSTAT counts as
   the population, so the plan page row "benchmark fetch" is done. A failed
   WDI request still makes the next run ask the fetch question again,
   because the WDI rates are missing.

Why: on 2026-10-03 the WDI data service answered 502 to every data request
for hours (THA 2003), while ILOSTAT answered. The offer was: "When the WDI
data service fails, as it did today, the run would take the population from
ILOSTAT instead". The owner said: "Yes. take it from ILOSTAT".

A note on the series: the ILOSTAT series POP_2POP_SEX_NB_A is called
"Population by sex", but its value is the population aged 15 and over (THA
2003: 49,974,435, the same number as POP_2WAP_SEX_AGE_NB_A at age 15+). So
the fetch does not use it for the total population.

What you will see: when WDI is down, the weight card still shows the
population and its ratios, with the ILOSTAT source and year, and the fetch
line says where the population came from.

---

## 2026-10-03: the relationharm card shows the codes before and after the head rule, and a household list keeps the ids (hash: c13e968)

What changed: the NUMBERS table of the `relationharm` card has two count
columns, and a new file in the attempt folder lists the people that the
**head rule** changed or flagged. The file is the **household list**.

1. **The two columns.** The table has a header line "head rule  before
   after  share". "before" counts each code after the agent's recode, before
   the head rule. "after" counts each code after the head rule. The share is
   the share of the "after" count among the people asked. When the rule
   changes nothing, the two columns are the same. The 7 head count lines
   stay above the table.
2. **The household list.** The run writes `household-heads.csv` next to
   `result.json`, in the same step. It has the columns `hhid`, `pid`,
   `before`, `after` and `reason`, and one row for each person:
   - the new head of a household with no head ("no head");
   - each reported head of a household with two or more heads, the kept
     head (1 to 1) and each head that gets 5 ("two or more heads");
   - each member of a household with no `relationharm` value ("no
     relationharm value", with no code before and after);
   - the head that the lowest `pid` chose in a tied household gets "; tie,
     lowest pid" after its reason, for example "no head; tie, lowest pid".

   When the rule changes nothing and flags nothing, the file holds the
   header only. The counts of the file must equal the head counts of
   `result.json`. The rows must also turn the "before" counts into the
   "after" counts exactly. The save refuses a list that does not fit, and
   then it writes no file. An `hhid` or a `pid` is written as the approved
   column holds it: a whole-number column as its digits, also for an id of
   16 or 18 digits, and a text column as its text.
3. **The card line.** One line under the 7 head count lines gives the name
   of the file and its row count, for example "people listed in
   household-heads.csv  4". The card never shows an id. `result.json` keeps
   the SHA-256 of the file. When the file is missing, does not read, gives
   other counts or changed after `result.json` recorded it, the line is a
   fail line.
4. **The data rule exception.** The household list holds identifiers from
   the data (`hhid` and `pid`), at the owner's request. It stays in the
   survey's Work folder. The harmonization run never puts it in a payload,
   a prompt or a request, and no screen line prints a value of it.
   SECURITY.md states the exception. A test runs a GEO section with a
   household list in the Work folder and checks that no prompt, payload,
   request log or screen line holds an id of it.
5. **No tool reads the file.** Every tool that the model can call and that
   reads a file refuses a file named `household-heads.csv`, wherever it is,
   with one line: "household-heads.csv holds household ids. It stays on
   this machine and no tool reads it." This holds for the readiness chat,
   the prep chat, the planning agent, wba, the harmonization agents and the
   doc check. A copy of the file under another name gets the same line:
   the tools also know the file by its first line,
   `hhid,pid,before,after,reason`. So `apply_proposed_action` cannot
   rename it, and a copy named `q1.txt` or `data.csv` stays unread. The
   note tool `write_readme` refuses the file too, so a note
   never changes it. The data check leaves the file out of its inventory,
   also when you copy it into Data/Original or Data/Stata, so its reports hold
   no value of it. The Stata conversion step of the readiness run does not
   convert the file or a copy of it in Data/Original, so no `.dta` of it
   comes to Data/Stata. The label step of harmonization prep sends no copy
   of it from Doc to the model. You open the file yourself, in Excel or
   Stata. wba's `open_file` still opens it for you, and the model gets no
   byte of it.
6. **A saved result.** A `relationharm` result saved before this change has
   no "before" counts and no file. It still reads, and its card keeps one
   count column and has no file line. A rerun does not change a saved
   result. A new attempt of `relationharm` (a change in `[s]`, or
   `--fresh`) writes the file. This change does not change a GLD contract
   or the payload, so a saved DEM payload still loads and the run asks no
   rebuild question for it.

Why: the owner, 2026-10-03, on the head rule table: "I thinks its better to
present it like that before the code and after the code, the household id
should he stored somewhere but not in the output bec its too long but if i
pull it up i should be able to see the hhid. Also where are we storing tjis
info? In some json?" The counts are in `result.json`. The ids are in
`household-heads.csv`, a CSV file that opens in Excel or Stata.

What you will see: the `relationharm` card has the "before" and "after"
columns and the line of the household list. The attempt folder of
`relationharm` has `household-heads.csv`. A chat or an agent that is asked
to read the file answers with the one line above.

---

## 2026-10-03: a run asks whether to run a failed find again (hash: e0a0665)

What changed: when the find of an agent failed and no result was saved, the
next run asks at the start whether to run that find again. Before, the only
way to run it again was `--section <agent> --fresh`.

1. **When the question comes.** The start check asks it last, after the
   rebuild question and the benchmark question, and before the first paid
   step. It lists an agent when some of its cards are "find failed" cards
   with no decision, and its find has no saved result for the current
   payload. For LS, the saved result is the lstatus extract, and the find
   that runs again is the questionnaire read. When the find of the agent
   is saved, the run fills the cards with no question, as before. A card
   that you decided ([k]) does not count. An agent whose saved payload no
   longer loads is in the rebuild question, not in this one.
2. **What it shows.** One line per agent with the reason that its card
   holds, for example "DEM: the agent sent no submission in 1 request",
   then one line that says that it is billable, then "Type yes to run these
   finds again (Enter skips):".
3. **The answers.** A yes runs the find of each listed agent one time,
   before its cards (paid), and its fill gives the cards (paid). If the
   find fails again, the cards are "find failed" cards with the new reason.
   Enter, another answer and the end of input run nothing. One dim line
   says so, the cards stay, and the run goes on to the cards.
4. **`--section` and `--plan-only`.** With `--section <agent>`, only that
   agent counts. `--plan-only` shows the same list on the plan page with one
   dim line, and it asks nothing.
5. **The card text.** The needed line of a "find failed" card now says "A
   valid find result. A rerun loads a saved find or asks to run it again."
   It said "A rerun fills this card when a find is saved.", and that was
   not the full rule.

Why: after the hotfix entry below, `[s]` runs no find, and a rerun fills
the cards of a failed find only from a saved find. So a find that failed
with no saved result stayed failed. The question was: "should a run ask
'The DEM find failed. Run it again? (billable)' at the start, so a failed
find can be retried without --fresh?" The owner said: "yes".

What you will see: a rerun after a failed find shows the list, the billable
line and the prompt before the first card. A yes shows the find and the
fill of the agent, then its new cards. The plan page of `--plan-only` shows
the list.

---

## 2026-10-03: compare our estimates with the official report, WDI or ILOSTAT on request; no lookup question; [s] runs no new find (hash: 83a018c)

What changed: in the `[s]` conversation of a card, you can ask the agent to
compare the result of the card with a published figure. The card then shows
the comparison, and the agent gives the numbers. The run asks no lookup
question, `[s]` never runs a find or a questionnaire read, and the fetch
question comes again after a failed fetch and after `--fresh`.

1. **Asking for it.** A message with the word compare or benchmark is a
   **comparison request**. It gives the agent the comparison tools and no
   submit tool, so it never changes the proposal, and it saves no decision.
   A message that only names a source (official report, WDI or ILOSTAT) also
   gives the comparison tools, and it keeps the submit tool, because a change
   can name a source ("as the official report does"). Another message does
   not get the comparison tools. The agent uses the source that you name
   first, so "compare with ILOSTAT" goes to ILOSTAT, also for education. A
   message that names a report also lets the agent read the official report,
   when Doc lists one. On the lstatus card, `[s]` still asks for a note. A
   note with the word compare or benchmark runs one comparison in place of
   the retry, and the card keeps its attempt.
2. **Finding a series.** `search_ilostat` searches the ILOSTAT catalogue
   (1,204 annual series) and `search_wdi` the WDI indicator list (1,498
   indicators; 1,434 have an id that a lookup takes). Each hit gives the id
   and the title, and for ILOSTAT the years and the breakdowns. The run
   downloads each catalogue once and keeps it in
   `Work/harmonization/benchmark_catalogues.json`. A search makes no web call
   after that, and it does not count against the 3 lookups.
3. **A wider lookup.** `lookup_benchmark` also takes any annual ILOSTAT
   series id, with the filters sex, classif1 (for example the age band
   AGE_YTHADULT_YGE25) and classif2 (for example the education level
   EDU_ISCED11_3). A breakdown with no filter gives one row for each code.
   The value is of the survey year, else of the nearest year with a value
   (at most 5 years away), and the answer names the year that it used.
4. **Ours by code.** `compute_shares` gives the weighted share of chosen
   codes of the card's result among chosen codes, for an age group and a
   sex, with the approved weight. A group needs at least 30 people with a
   weight. `record_comparison` keeps one **comparison row**: the source, the
   id and the filters (or the report page, with the quote check of before),
   the year, the published value and the pairing in words, for example
   "ILOSTAT ISCED 3 to 8 vs ours educat7 >= 5". Code computes ours and the
   gap. A typed ours is refused, and code takes the published value and its
   year from the lookup.
5. **The card.** Every card with comparison rows shows them in its COMPARE
   block, the lstatus card too. One row is one line (the source, the year,
   the published value, ours and the gap), then the pairing and the filters.
   A year that is not the survey year gets a flag, for example "2023, 1 year
   before the survey". A gap of more than 10 points gets the flag of before.
   After the conversation, the card shows again with its new rows. The
   automatic educat7 comparison of the fill does not change.
6. **No lookup question.** The run no longer asks "The agents may look up
   WDI and ILOSTAT values for <country>. ... Allow? (y/n)". The lookups, the
   search tools and the two catalogue downloads need no answer. The fetch
   question of the population stays. No survey data leaves the machine: a
   lookup sends the country code, the years, the id and the filter codes.
7. **`[s]` runs no new find.** This build had the same rule as item 3 of
   the hotfix entry below. In the landed code, the hotfix version does the
   work: `[s]` uses the find of the run or the saved find (for LS, the find
   that code builds from the saved lstatus extract), for free. When none
   loads, `[s]` runs no find and no questionnaire read: one dim line says
   "No saved find for <agent>: the agent works from the card and your
   message.", and the conversation gets the card facts and the columns of
   the card's proposal. The look-up words that open the document tools are
   now look up (also "look it up"), search, questionnaire, codebook, page
   and document. "check" and "find" no longer open them, and "look" alone
   ("look at the card") does not open them either. The help line of the
   conversation also names the comparison words.
8. **The fetch question comes again.** benchmarks.json records the requests
   of the fetch that gave no answer (an answer with no value and an API
   refusal do not count). After such a fetch, the next run asks the fetch
   question again. `--fresh` of the whole run also moves benchmarks.json into
   the archive folder, and its list names the file, so the fresh run asks the
   fetch question. `--section <agent> --fresh` keeps the file.

Why: the owner asked, "ok can we have an agent that has a tool to do this?"
about the ILOSTAT education series, and then "Yes, we need that, not just
for ILOSTAT, but also for WDI and the official report. so i can ask it, can
you compare our estimates with the official report or ILOSTAT? If not
vailable taht year, it uses the nearest year by default but flags it". He
also said "ok pls remove the part where it asys "agents may look up WDI and
ILOSTAT values for GHA" we dont care no need for permission", "when i
spawned an agent, it just started readin g the questionnaire files and
started doing the find again? Thats wrong", and "when i did the --fresh, the
question of fetching the bencharm rates and population was not asked".

What you will see: no lookup question, two search tools and a wider lookup
in the sessions, a COMPARE block with the new rows after a comparison
request, and a flag on a row of another year. A message that does not ask to
compare gets the tools of before. `[s]` with no saved find prints one dim
line and makes no find request, and the fetch question comes after a failed
fetch and after `--fresh`. The terms **comparison
request**, **comparison row**, **benchmark catalogue** and **year flag** are
in GLOSSARY.md.

---

## 2026-10-03: the find is saved at once, a saved find fills its cards, [s] starts no find, and the screen says what the run waits for (hash: 600b290)

What changed: seven fixes in the harmonization run, after a test of the
owner on harmonization-2 3cc474e.

1. **The find is saved at once.** The find of an agent (and the
   questionnaire read of LS) writes its result to its file in the same step
   in which the check accepts it. No other request of the find goes after
   that. When a later step fails (the request log cannot be written, or a
   gateway error), the find stays saved, and the screen says so in one
   line: "The SUR find is saved. A later step failed: ...". A find with no
   accepted result saves nothing, as before. The request log now tries
   again for 5 seconds when OneDrive or an antivirus holds its file, as
   the saved files of the run already did.
2. **A saved find fills the cards of a failed find.** When the find of an
   agent failed, its variables got "find failed" cards. When a find of that
   agent is saved later, the next run gives those cards their fill (the
   find loads free, the fill is paid as before), and the cards change. A
   card that you decided ([k]) stays. With no saved find, the run changes
   nothing and sends no request. Before, the cards kept "the find failed"
   after a find was saved.
3. **[s] starts no find.** `[s]` (spawn agent) on a card never runs a find
   or a questionnaire read. It uses the find of the run, or the saved find
   (free). When there is none, the screen shows one dim line, "No saved find
   for SUR: the agent works from the card and your message.", and the
   conversation starts with the card and the columns of the card. A card
   that asks for a note in place of a conversation runs its small fill in
   the same way. A failed find does not run again by itself: a rerun fills
   its cards only from a saved find (item 2). The words "check" and "find"
   no longer make the conversation offer the document tools, so "check the
   codes" asks about the card. "search", "look", "questionnaire",
   "codebook", "page" and "document" still offer them.
4. **The screen says when it waits for the gateway.** While a request of a
   find, a read, a fill or a conversation waits for the answer, the live
   line says "waiting for the gateway, request 2, 0:41", and the time goes
   up each second. A request now waits at most 180 seconds (before: 600
   seconds, the default of the openai package). A request that waits
   longer stops the run with "the gateway gave a timeout. Run the command
   again to retry it.", as the B4a rules say. Each request that gets HTTP
   500, 502, 503 or 504 now goes once more at once. Before, one find had
   one such retry in total, so a second HTTP 500 at a later request ended
   the find, and its paid requests were lost. The failed request does not
   count as a request with no progress, so the retry also goes after
   requests with no progress and on the last request of item 6.
5. **A long check says how far it is.** A find that cites a codebook
   (an Excel, CSV or XML file) of thousands of rows was slow after the
   last request. For each cited item, the run read the whole text of the
   file again to check the item and to write it to the questionnaire log.
   Now it reads each text once. On an invented codebook of 3 workbooks
   with 5 sheets of 1,200 rows each, a find of 3,300 cited items took 58
   seconds for the log and 4.5 seconds for the check on the test machine.
   It now takes 0.8 and 1.0 seconds. When a check or a log step still takes
   more than a second, the live line says "checking the find result: item
   1,200 of 3,300" or "writing the questionnaire log: item 1,200 of
   3,300".
6. **A stalled find gets one last request.** A find (or the LS read) stops
   after 3 requests in a row with no progress. Now, when it has no accepted
   result yet, it first sends one last request with the notice "This is
   the last request of this find. Submit the find now.", so the agent
   submits what it has. A submission then gets the normal check and
   repairs. With no submission, the find ends as before.
7. **A failed find says why.** Under the line "The EDM find gave no valid
   result. Its variables get unresolved cards." one dim line gives the
   reason, for example "Reason: the agent sent no submission in 1
   request.", "Reason: 2 submissions in 2 requests, the last with 4
   errors (page not read)." or "Reason: stopped: 4 requests with no
   progress, no submission." The reason holds counts and error codes only,
   never a data value. The unresolved card shows the same reason under
   NOTES. Its "needed" line now says "A valid find result. A rerun fills
   this card when a find is saved."

Why: the owner tested the run and said: "when i spawned an agent, it just
started readin g the questionnaire files and started doing the find again?
Thats wrong", "i got the error: THe SUR find stopped; the gateway gave HTTP
500", "so its weird because find worked? and it still didnt save", "So i got
this issue sayinh EDM find gave no valid result. Its variables get unresoled
cards... Why does that happen", "I think it didnt even make an effort" and
"so i spawned an agent and it started to the find, and its been checking the
find result for 10 minutes now.. whsts goin gon".

What you will see: a find that the check accepted is never run again, and a
later run fills the cards of a failed find from a saved find. `[s]` opens
the conversation at once, with no find. The live line shows the gateway
wait and its time, and a hung request stops after 3 minutes, not 10. A
codebook find ends in seconds, and a long check shows its item count. A
stalled find gets one last request before it stops. A failed find gives its
reason on the screen and on its cards.

---

## 2026-10-03: a code that holds parents and parents-in-law maps to 5 (hash: 16821c3)

What changed: the `relationharm` policy and the contract that the agent
reads have one more rule. A source code that holds both the head's own
parents and the parents of the spouse maps to 5 (other relatives), because
the data cannot separate them. An example is GEO code 5, "Parents of the
head of the household or the spouse". A code that holds only the head's
own parents still maps to 4. The VAR page does not change, so its pin to
710b472 stays. The contract puts a "User decision" rule before older
guidance.

Why: the question asked if the whole GEO code 5 maps to 4 or to 5. The
owner, 2026-10-03: "Geo code 5, parents-in-law should be others". Earlier:
"parents in law should be other relatives, i believe parents is its own
category in relationharm".

What you will see: the agent maps a combined code such as GEO code 5 to 5.
The contract change makes the next run on a survey with saved DEM work ask
the rebuild question for DEM one time: "DEM: a code update changed its GLD
contracts or variables". A yes runs the DEM find and fill again (billable).

---

## 2026-10-02: the vertical screens of readiness and prep, and back (hash: 6071f77)

What changed: **harmonization-readiness** and **harmonization-prep** print
a short screen that is organized like the harmonization card, and the answer
`back` returns to the question before.

1. **The vertical screen.** A blue title box, then one **block** for each
   step with a blue label in a left column (SIGN-IN, DATA, DOCUMENTS for
   readiness; READINESS, PROFILE, LABELS, DATASETS, KEYS, ASSEMBLY for prep).
   Each block starts with its state (OK, REVIEW, BLOCKED or NOT RUN) and gives
   one fact a line, with no dots between facts. A thin rule separates two
   blocks. A question sits at the bottom of its block. The run ends on one
   verdict, READY or NOT READY for the next command, with the numbered open
   items, `next`, and one `details` line that names the report folder. Yellow
   marks a cost or a decision, red a stop, and blue the labels and the box.
   The blue is the blue of the harmonization card.
   A run by hand of prep gets this screen too. `GLD_SCREEN=long` keeps the
   long screens of before. The words that the logs store do not change.
2. **Prep.** The label check is a few counts and a preview of the variables
   with no variable label: at most 15, each with its dataset, then "and N
   more". The label question is one line that says it is billable. The
   earlier proposer, which sends up to 40 observed values, keeps one more
   line that says so. The table of each dataset, the classification notes
   and the words outside the GLD vocabulary go to the reports and the prep
   log; the master reason and the reason of a dataset that GLD does not
   need stay. The label review shows one line for each item, and its prompt
   shows `[a]ccept` as written. A step that does not run prints one NOT RUN
   block with its reason, a stop prints its reason, and the closing keeps
   the `--force` point. The prep log has one heading for each run, with the
   closing, every full question and its answer, the blocks and the files
   written.
3. **Readiness.** data-check runs quiet, and the DATA block names each file
   with a finding. For each file that needs converting, the run asks to
   convert it; on a no, to move it to Data/Original/Archive (recorded); on a
   no again, the data agent question names the file, and the file stays an
   open item. The data agent question shows only when data-check has a
   finding. The doc-review box counts every file it sends, the misnamed
   files of the Doc subfolders too, with its cap. doc-review prints its
   result, its numbered actions before the agent question, and one short
   question for each action, inside the DOCUMENTS block. A folder whose
   documents are all filed runs doc-review free, with no question. With
   `--docs-live`, the block says how many files it sends and that the step
   is billable. Each reason of a doc check that ends REVIEW, for example a
   Doc subfolder that was not read, shows in the block and in the closing.
   After a copy into the adaptation folder, one line says that the
   adaptation folder keeps the old names of renamed documents, and the
   closing keeps it as an item until a person removes them.
4. **The agent questions.** The data agent, the doc agent and the prep agent
   show the agent name and `Type yes to open it (Enter skips):` only.
   SECURITY.md keeps what each agent sends and can change.
5. **Back.** The answer `back` returns to the question before and undoes
   its answer when it can: a move to an archive goes back, an approval to
   file is dropped, a label review answer or a keep rule is removed. A paid
   step and a Stata save cannot be undone, and their question says so in one
   dim line before it runs. At a question where back cannot go further, one
   line says why.
6. **The survey board** prints a short table in the words of the screen,
   with local time. board.md keeps the full board.

Why: the owner asked, "can we please make it minialist sure, but it has to
eb organized and colored... i like how we organized the harmonization
console, maybe we can align", "can we make this less horizontal, more
veritcal.?", "I completely agree with having a preview of the variables
needing the label... thats a good idea", "Yes label fill should say this is
billable. Thats it no need to detail.", "ok no need semd cost gateway,
sends, can change... just say type yes to open it....", and "we need a back
feature so if we make a mistake, we can go back.". The doc-review consent
said that the filed documents were not sent, but the run sent the misnamed
subfolder files.

What you will see: a shorter screen with one fact a line and one verdict at
the end, one question for each file to convert, and `back` at any question.
The terms **vertical screen**, **block** and **back** are in GLOSSARY.md.

---

## 2026-10-02: the run fetches the benchmarks, the agents look up WDI and ILOSTAT values, and educat7 is compared with published figures (hash: 1d4bf07)

What changed: **harmonization** now gets its benchmarks itself, and its
agents can check a coding against published numbers.

1. **The run fetches the benchmarks.** After the plan page and the other
   start questions, and before the first paid step, the run asks the
   **benchmark fetch question** when `Work/harmonization/benchmarks.json` is
   missing or holds no population. The question names what leaves the
   machine: the country code and the year, sent to api.worldbank.org and
   rplumber.ilo.org, and no survey data. A yes fetches the values (free) and
   prints one line, for example "benchmark fetch: population of 2024, WDI 9
   of 9, ILOSTAT 11 of 11". A no, no answer and a failed fetch also print one
   line, and the run goes on; the weight card then says that the population
   is missing. An answer that is not the expected data, for example the page
   of a captive portal, counts as a failed request, and the line says that the
   requests failed. A run with no person at the keyboard can fetch first with
   `python3 Codes/benchmarks/benchmarks.py "<survey folder>" --yes`. The plan
   page row "benchmark fetch" is done only when the file holds the population.
2. **The year fallback.** One request asks for the years from 5 years before
   to 5 years after the survey year. A value takes the survey year, else the
   nearest year with a value (the earlier year on a tie). A value more than 5
   years away is not used. benchmarks.json records the year
   of each value. The weight card names the year when it is not the survey
   year, for example "population of 2024, the latest WDI year: WDI 2024, 1
   year before the survey".
3. **A lookup tool for the agents.** One more question comes once per run:
   "The agents may look up WDI and ILOSTAT values for <country>. ... Allow?
   (y/n)". After a yes, the fills, the lstatus session and the `[s]`
   conversation get `lookup_benchmark`, the **benchmark lookup**: one WDI
   indicator (such as SP.POP.TOTL) or ILOSTAT series (such as
   ILOSTAT:unemployment_rate) for the survey's country and a year. When the
   year has no value, it uses the year fallback, then another series that
   measures the same thing, and then it says "no benchmark available for
   <what>". Each variable has 3 lookups in a session; after them, the tool
   says "no benchmark found; continue without it". Every answer is kept in
   benchmarks.json, so a repeat makes no web call. A failed call is not kept,
   so a later run asks again. A no leaves the tool out of every session.
   CHANGED (2026-10-03): the question is gone, and every run allows the
   lookups (see the entry of 2026-10-03).
4. **The comparison with published figures (educat7).** The EDU fill and the
   educat7 `[s]` conversation get `compute_shares`, which gives the weighted
   shares of a candidate coding with the approved weight and age, as
   percentages only. When Doc/Technical holds the **official report**, they
   also get `compare_with_report`: the agent records one figure of its
   attainment table, and code checks that the quoted words are on the page.
   The report comes before WDI. A WDI education value is compared only for a
   threshold that matches the GLD codes (upper secondary complete is educat7
   >= 5, primary complete is educat7 >= 3); another one shows as "not
   comparable". A gap of more than 10 points is a flag with its numbers,
   never a fail. The educat7 card shows the comparison in a new COMPARE block
   with its sources and years. With no report, the card says "no official
   report in Doc: no comparison with a report"; the comparison with WDI still
   runs when the lookups are allowed. With a report, the reads of the report
   have a budget of 3 search or page-read calls; after them, code refuses
   more reads with "the table was not found in <report>; continue without the
   comparison".

Why: on GHA 2025 the weight card had no population, because nothing in the
run started the fetch. The owner asked, "we need to give the agent a WDI agent
tool, like it can use the ILOStat and WDI to look up values for population,
etc...unemployment rates for a given year, etc..", then "can it reason using
information from WDI", "or maybe can it look at the official report to see
how they report education rates?", "if it cannot find the report, then it
should not keep looking for it... and stop okay?" and "same thing for WDI if
its not there, then lets say the exact year is not there, then we can
benchmark with other available information".

What you will see: two short questions before the first paid step (the fetch
question only when the population is missing), one line about the fetch, a
year note on the weight card when the population is of another year, and a
COMPARE block on the educat7 card. No saved payload, find or approval changes,
and a session without the new tools gets the same prompt as before.

---

## 2026-10-02: one head per household, and parents-in-law and foster children are other relatives (build D, part 1; hash: 710b472; rank fix: 3cc474e)

What changed: code gives each household exactly one head after the
`relationharm` mapping, and two mappings change.

1. **The head rule.** The agent still proposes the mapping. Then code runs
   the **head rule** on each household (`hhid`). A household with one head
   does not change. In a household with no head, the spouse (code 2)
   becomes the head. With two or more spouses, or with no spouse, a rank
   decides. In a household with two or more heads, the rank-1 head stays
   and the other heads get 5 (other relatives). A household whose members
   are all missing on `relationharm` gets no head. No other member's code
   changes. The rule reads the approved `hhid`, `pid`, `male` and `age`, so
   the `relationharm` card waits for them, with no model call, when one of
   them is skipped. The Python executor, the checker and the Stata block use
   the same rule. The old rule of the VAR page, which kept two heads and
   picked a replacement head only for an absent head, is gone.
2. **The rank.** Every person with a known sex (male or female) and a
   known age ranks before every person with a missing sex or a missing
   age. Among the persons with a known sex and age, the rank is male
   first, then older, then the lowest `pid`. Among the persons with a
   missing sex or age, the rank is male first, then female, then a missing
   sex. Then it is older first, and a missing age comes last. Then the
   lowest `pid` wins. A tie is a household whose rank-1 and rank-2
   candidates have the same sex and the same age, so only the `pid`
   decides. The card counts the tied households. The rank fix
   (2026-10-03) added the first step. Before it, the rank took the sex
   first and the age second, so a man with no age ranked before a woman
   with an age.
3. **Two mappings.** A parent-in-law and a foster child map to 5 (other
   relatives). The rule "4 only when the linking spouse is observed" is
   gone. The policy, the VAR page and the contract that the agent reads
   state both rules.
4. **The check.** The household check of `relationharm` no longer waits
   for build D. It fails when a household with a `relationharm` value does
   not have exactly one head after the rule. `relationcs` keeps its review
   line "The household checks wait for build D."

Why: the owner, 2026-10-02: "So there should be one household head. Then
we have some selection mechanism and i created a skill for that... Its the
spouse thats next as household head." On the mappings: "Also i wonder why
parents in law require spouse linked and foster child? Treat them as other
relatives". The rank comes from his skill `gld_hh_head_recode`. On the
rank, to the question "Does a man with no age rank before a woman with an
age?", the owner said on 2026-10-03: "Yes, women with age is prioritized".
The skill's `gsort hhid -head_priority -male -age` takes the sex first, so
the Stata block does not follow the skill there.

What you will see: NUMBERS on the `relationharm` card starts with one count
a line: the households, the households with no head before the rule, the
households with two or more heads before, the people who became head, the
heads recoded to 5, the tied households and the households with no
`relationharm` value. The last two have a flag mark when the count is above
0. Then the usual table follows. NOTES says "head rule: no head -> spouse,
else rank 1 (known sex+age, male, older); extras -> 5". `c` shows the
head rule as Stata lines with a short comment. On the GEO replay, every
household of the 20,891 already had one head, so every count is 0 and the
result is the same. The contract change makes the next run on a survey with
saved DEM work ask the rebuild question for DEM: "DEM: a code update changed
its GLD contracts or variables". A yes runs the DEM find and fill again
(billable). The later stamp commit pins the VAR page and changes the
contract once more, so run the survey after that stamp, not before it.

---

## 2026-10-02: blue block labels and short card titles (hash: 9899792)

What changed: four changes to the look of each card of **harmonization**.

1. **Blue block labels.** The block labels of every card (WHAT, SOURCE,
   UNIVERSE, LOGIC, MAP, NUMBERS, NOTES) are blue again in the colored
   screen: the same blue as the title box and the line above the verdict.
   They were magenta from build B4b. The plain screen does not change.
2. **Short card titles.** The box "GLD HARMONIZATION · <survey>" shows once,
   before the first card of a harmonization command. Each card then has a
   short title (the **card title**): the section of the do-file template,
   the agent, the place of the variable in its agent and the variable, for
   example "Survey & ID (SUR) 9/14 · wave" or "Labour (LS) 2/3 · lstatus".
   The section names are the ones of the do-file template: Survey & ID,
   Geography, Demography, Education and Labour. A card of several variables
   shows their places and names, for example "Survey & ID (SUR) 7-8/14 ·
   hhid, pid". A long title is cut with "...". An **automatic variable** has
   no place in its agent, so its title has no place, for example
   "Education (EDU) · educat5".
3. **One fact a line.** A card line holds one fact (a **fact line**). The
   universe line of NUMBERS is two lines, "universe       everyone" and
   "people asked   121,665", in place of "universe: everyone · 121,665
   people asked". The recall period of the lstatus UNIVERSE block has its own line. The
   comparison with the provided variables gives the names, the rows that
   agree, the rows that disagree and each group on its own line. The mean,
   median, min, max and SD of a number have one line each. The title box
   keeps its " · ".
4. **Card cuts.** SOURCE no longer lists the questionnaire files, because
   the plan page and the questionnaire prompt name them. WHAT no longer says
   "proposal: proposed". A partial card keeps "proposal: partial", and an
   unresolved card keeps "proposal: unresolved". A card that code built says
   "computed by code". On a card whose universe is everyone, NUMBERS no
   longer shows "not asked (outside the universe) 0" and "of which answered
   anyway 0" with the line above them. A count that is not zero always
   shows, and so does "not counted".

Why: the owner said, "Change the color -- i dont think we used magenta for
that i the harmonization consople? i think we used blue or something?", and
then "no i like the blue". On the titles: "can we remove GLD HARMONIZATIOn
GHA 2025 QLFS in every variable? Because we just want that at the very
first... then in the succedding ones, it should jsut be Survey (SUR --
whatever SUR (say 1/10) whatever space dot space WAVE is in the do file
template". Asked where the names come from, he answered "Ys the so file
trmplate names". On items 3 and 4, after the build started: "Card universe
line two lines yes" and "Yes to the four options in screen report" (the
card cuts of the screens brainstorm).

What you will see: the survey name shows once, in the **survey box** above
the first card. A resumed run shows it again above its first card. Each
card title tells you the template section, the agent and how far you are
in that agent. The labels have the blue of the title box. Each card is
shorter: one fact a line, no questionnaire file rows, no "proposal:
proposed" and no zero "not asked" lines when everyone is asked. The cards
keep their blocks, rules, verdicts and keys.

---

## 2026-10-02: Escape stops one message of the [s] conversation (hash: c0ec859)

What changed: in the `[s]` **card conversation**, the Escape key now stops
one message, and Ctrl-C stops the run.

1. **Escape stops one message.** Press Escape while the agent works on a
   message. The message stops at once, and the screen says "Stopped. That
   message was not answered. The gateway may still bill the request that
   was cut." When a local tool of the agent runs at that moment (for
   example the validation of a submitted proposal), the message stops when
   the tool ends, so that no tool stops halfway. This is a **cut message**,
   as before: the card stays, the conversation goes back to its state
   before that message, and the question comes again. The help line now
   ends "Esc stops this message." The arrow keys, the function keys and
   the other keys do not stop anything, and the program drops them.
2. **Ctrl-C stops the run.** Ctrl-C at the question and Ctrl-C while the
   agent works both stop the run, and the completed work is kept. When a
   local tool of the agent runs at that moment, the run stops when the
   tool ends, so that each request gets its row in the request log. If
   you press Ctrl-C again during that wait, the run stops at once, and
   the request of that tool gets no row. The rule of a second Ctrl-C
   within 2 seconds is gone. On Windows, Ctrl-C copies text, and
   Ctrl-Break stops the run, as before.
3. **A late reply changes nothing.** The request that you stopped can
   still get its reply from the gateway. The program discards that reply:
   it does not change the conversation, the card or the saved proposal,
   and it adds no second row to the request log. Each request gets one
   row. If you send the next message before that request ends, the screen
   says "The stopped request still runs. This message waits until it
   ends." and the message goes when it ends. The same is true when the
   conversation stops with an error (for example a failed key read) while
   a request still runs: the late reply of that request changes nothing.
4. **A typed yes during a message still works.** When the agent writes a
   note (`write_readme`) and asks for your typed yes, the program stops
   watching the keys until you answer.

Why: the owner asked, "can we not use control C to stop one message can we
use escape?". On Windows, `harmonize.py` keeps Ctrl-C for copying text, so
Ctrl-C could not stop a message there.

What you will see: on the Windows laptop and on a Mac, Escape stops the
message that the agent works on, and the question comes again. With no
keyboard (a pipe or a scheduled run), nothing watches the keys, and
Ctrl-C still stops the run.

---

## 2026-10-02: lighter checks, a shorter wait between cards, and every source category in LOGIC (hash: 689ad76)

What changed: the checks of each card of **harmonization** are lighter, and
the recode table of LOGIC lists every category of the source column.

1. **Flags with counts in place of a fail.** A value outside the universe,
   more than 10 disagreements with a provided labor-status variable in one
   group, and each **plausibility check** (a household size below 1, a bound,
   a wage or a weight below 0, weekly hours below 0 or at 168 or more) now
   give a review with the count. The card keeps `[a]` and shows the count
   with a flag mark, for example "12 people outside the universe have a
   value". A value that the column cannot store (a **type fault**) still
   fails. The automatic paid revision of labor status no longer starts on
   the comparison with the provided variables. It starts only on a real
   fail of another check, or on a partial proposal, as before. The lstatus
   contract and prompt now state the new rule. The contract change makes
   the next run ask the rebuild question for LS. A yes runs the lstatus
   find and fill again (billable).
2. **One line for the proposal.** The runtime already validates a proposal
   when the agent submits it. The checker now reuses that result (the
   **submission receipt**) and writes one line, "The proposal is well
   formed", in place of a second validation and the lines for the sources
   and the row order. A proposal that changed after the receipt, for example
   a hand-edited file, is validated again and still fails when it is wrong.
3. **No second computation of the result.** The checker no longer computes
   the whole result again and compares it row by row, and it no longer
   compares every input column row by row on each card. The executor reads
   the input columns as read-only columns, so it cannot change them, and its
   tests and the Python-Stata parity tests prove the result. The count of
   the observed source codes with no mapping stays. A result from an
   **outside executor**, which the run does not use, still gets the second
   computation, so a wrong value from it still fails. The skip rule of each
   question is now computed once per card, not once per row.
4. **Every category in LOGIC.** A recode table lists every observed source
   code with its rows and its target, also a code that goes to missing. The
   line "otherwise -> missing" shows only when the profile of the column does
   not list its codes. checker.json lists the checks that ran (`checks_ran`).

Why: the owner asked, "Are these useful bec some of them could be excessive
and not really value adding...", said "i dont like the fact that i have to
wait for the checks to run for every variable before i approve them", and
approved the plan with "Ok". On LOGIC: "all the source variable categories
should be shown and mapped to missing rather than hiding them in
'otherwise'".

What you will see: a card that the checks stopped before (for example
weekly hours of 168) now shows the count with a flag and can be approved.
The wait before each card is shorter. On two replays of the GEO run before
and two after, the median wait before a one-variable card went from 5.17 s
and 5.71 s to 0.92 s and 0.91 s, all 42 waits from 358.6 s and 372.4 s to
118.0 s and 113.3 s, and the checks in them from 258.6 s and 266.1 s to
19.7 s and 19.1 s. The results, the checker verdicts and the decisions of
the 48 executions did not change. The recode rows show the rows of each
code, and most recode cards have no "otherwise" line.

---

## 2026-10-02: the agents read the documents that they need (document access; hash: 8e1e698)

What changed: when the questionnaire PDFs of a survey total more than 25
pages, the harmonization agents no longer get them in full. Each agent gets
a **document list** of the files in Doc/Questionnaires and Doc/Technical
with free facts: pages, bookmarks, the first line of each page, the pages
whose text is missing, and sheets with rows. The agent reads the pages and
parts that it needs. A page with good text comes back as text, and a page
without good text also comes back as an image. A set of 25 pages or fewer
stays attached, as before (the **attach rule**; `GLD_ATTACH_MAX_PAGES`
changes the number). Search now finds text that a PDF stores in another
Unicode form or with spaces between its letters, and it reads each page of
a document once per session. While a search reads a long PDF, the live line
says "searching <file> · page N of M". Each find logs what it found, and
later finds see an index of that log and of prep's log (the
**questionnaire log**). A logged entry helps an agent choose its pages, but
an agent must read each page that it cites. A Doc/Technical file that looks
like a data export is left out unless you answer yes. A DDI `.xml` codebook
is read by code into the questionnaire log, and a PDF made from it is
listed as "same as <xml file> (read by code)" and never attached. A session
offers the PDF tools only when it has a PDF, and its prompt names only the
tools that it offers. Every agent sees the words about Doc/Technical files,
also on a survey with a codebook and no questionnaire PDF. Saved work stays
valid, so the first run after this change asks no rebuild question.

Why: "it shouldnt be part of the payload, it should just have access to it,
and make a decision efficiently how it will send or pick up the information
it needs", "we have to let the agent decide where to look not impose that
it should look for the questionnaire", and "If there are two codebooks, it
should prioritize reading the xml over the pdf".

What you will see differently: a survey with a large questionnaire set gets
new words on the plan page ("the documents that each agent reads when it
asks") and in the start question ("listed for every agent"). The plan page
adds one line for Doc/Technical. The run names each Doc/Technical file that
it leaves out. The cost of a find on a large set falls; the paid THA
comparison measures it.

---

## 2026-10-02: start a harmonization run from scratch with --fresh (hash: 1d684d5)

What changed: harmonization can set its **saved run** aside and start a
**fresh run**.

1. **`harmonization "<survey folder>" --fresh`.** Before anything paid, and
   before the sign-in question, the screen lists what it sets aside, per
   **agent**: the approved cards, the saved finds, the saved fills and the
   lstatus attempts. It also gives the most requests of a first run. Then it
   asks: "Type yes to set the saved run aside and start from scratch". A yes
   moves the folders `payloads`, `sections` and `variables` of
   `Work/harmonization` into `Work/harmonization/archive/<YYYYMMDD-HHMMSS>/`.
   Nothing is deleted. The request log, `benchmarks.json` and `plan.json`
   stay. CHANGED (2026-10-03): `--fresh` of the whole run also moves
   `benchmarks.json`, so the fresh run asks the fetch question; `--section`
   keeps it (see the entry of 2026-10-03). The screen names the folder and
   says how to undo the move: move
   the folders back. Then the run is a first run: the sign-in question, the
   plan page, and every find and fill paid again, with no replay and no
   resume prompt. Any other answer, and the end of input, stop the command
   with nothing moved.
2. **One agent.** `--section <code> --fresh` sets aside the saved work of
   that agent only. The list names the approved cards of other agents that
   use its results. When the agent gets new approvals with other results,
   the next run checks these cards again with the dependency rule of build
   B1: a card whose result stays the same counts as a **stale approval**,
   and any other card becomes unresolved.
3. **A third answer at the resume prompt.** At "Continue where you left off
   at <variable>?" (and at the replay prompt), the answer `start fresh`
   shows the same list and asks the same typed yes. A dim line on the page
   names the answer. After the move, the page shows again as the page of a
   first run.
4. **A preview.** `--plan-only --fresh` shows the list and moves nothing.

Why: the owner asked: "is there an option to start harminization from
scratch? like repeat the full process maybe add somethign like
harmoniztaion {file} --override". In prep, `--force` and "override"
already mean "skip the readiness gate", so the switch is `--fresh`. His
go-ahead: "yes --fresh would be good.. put that in the pipeline".

What you will see: with `--fresh`, a box "fresh run" and the list before
the plan page, and a typed-yes question. On the page of a saved run, the
line `Type "start fresh" to set the saved run aside and start from
scratch.` The code is `Codes/harmonization/fresh_run.py` (new),
`harmonize.py` and `plan_page.py`.

---

## 2026-10-02: archives in Data/Original and Data/Stata, optional labels in prep, the stored-as-text note, file and assembly tools for the planning agent, and flags in write_readme (hash: 9596fd4)

What changed: five items of the owner's list of 2 October. Two change what
the chat and data-check accept, one removes a stop from harmonization-prep,
one changes the words of the label check, and two give an agent more
reach.

1. **Data/Original/Archive and Data/Stata/Archive are archives.** The
   data archives are `Data/Archive`, `Data/Original/Archive` and
   `Data/Stata/Archive`, each directly inside its folder, with Archive in
   any capitals. The chat creates the two new ones with `create_folder`
   (in the master folder only), and `move_file` and `copy_file` put files
   of any type into them. A copy into one of them gets no data-check
   flag. `convert_document` keeps the original of a file directly in
   `Data/Original` or `Data/Stata` in the archive there. data-check never
   reads an archive. It counts the files of each one on a line of its own
   ("Data/Stata/Archive holds 5 archived file(s). This check does not read
   them.") and does not list it as a skipped or misplaced folder.
   `data_check.json` has the new list `folder_archives`. The label steps
   and the choice of the Data/Stata folder skip the new archives too. A
   folder named archive deeper inside `Data/Original` or `Data/Stata`,
   such as `Data/Stata/2022/archive`, is still a misplaced archive, and
   its handling is the same as before. The rule sentence is now "An
   archive folder belongs directly in Data, Data/Original or Data/Stata."
   The GFFS standard in `Environment Prepping` is not changed: it names
   only `Data/Archive`, and the chat says so when it quotes the contract.
   Why: "In creating an archive, it should be possible to create for
   Data/Original/Archive and Data/Stata/Archive".
2. **The label proposals are optional.** The label gate is gone. When the
   profile did not run, prep lists the variables with no variable label
   (at most 15 names, then "and N more"), says what the proposals send,
   and asks. The screen says: "A yes builds the profile workbook, checks the labels and asks the model to propose missing variable labels from the survey's questionnaires and codebooks, which is billable. For each variable that needs a label, the model gets the name, the current label and up to 40 distinct observed values from the data. When the survey has questionnaires or codebooks, the model gets a list of them and reads only the pages and rows that it asks for. No document is attached in full." and then "Do you want to add labels? (y/n)".
   A yes runs the profile and the label proposals as before. A no,
   `--no-profile`, `--no-labels` or no person at the keyboard goes on with
   no proposals, and the dataset classification reads the variable names
   and the labels that the files have. Before, a dataset with more than
   half of its variables unlabelled stopped the classification and every
   later step. `--profile` and `--no-profile` work as before. Why: "don't
   make labels mandatory in the data label proposal stage, it should list
   down, these are the variables without a label, truncated only until
   15... do you want to add labels? It should ask that".
3. **"Text" in the label check is a note about storage.** The Text column
   counts the variables stored as text. The screen now says "Text =
   variables stored as text. It is a note, not a missing label." and "Text
   that looks like numbers: destring it. Text codes such as M/F: encode
   them." `label-summary.md` lists the variables of each kind, and
   `variable_completeness.md` names the kind on the row of each one
   (`text_kind`: `numbers_as_text` or `text_codes`). The short form names
   the column "stored as text". Why: the owner asked "why during
   harmonization-prep, it was showing that labels of some variables are
   text, when they are numeric? ... Maybe it just means there is no
   label?". It means the values are stored as text.
4. **The planning agent changes files and the assembled data on request.**
   The planning agent of the plan page now has `move_file`, `copy_file`,
   `rename_file`, `set_assembly_step`, `set_merge_keep`,
   `write_assembly_do` and `run_assembly_do` in its tool list (tier 1),
   not on the tool menu, so it calls them directly. Each one still asks
   for its typed yes. Its note says that a change to the assembled data
   goes through the assembly plan and a new Stata run, that the agents
   that used the old data run again, and to say so before the typed yes.
   Why: "Can the harmonization agent (the one in the beginning) be given
   authority to change the questionnaire or the assembled data when i ask
   it to do it?"
5. **`write_readme` flags instead of refusing.** A name that does not end
   in `.txt` gets the flag "This is not a .txt note." An existing file
   larger than 1 MB gets "This file is large and may be a dataset; the old
   version is kept in the history file." (for an add: the old text stays,
   and the entry goes at the end). Both ask "Are you sure you want to
   proceed?", and a typed yes writes. The panel of a large file shows no
   changed lines. The provenance ReadMe stays refused. Why: the owner
   prefers a flag to a refusal ("flag a risk and ask, never refuse by file
   type or folder; keep only the guards against loss").

Where: `Codes/readiness/survey_tools.py` (the archive rule, `copy_file`,
`create_folder`, `convert_document`, `write_readme`), `readiness_chat.py`
(the prompt, the pack refusal, `PLAN_TIER_ONE`, `PLAN_STAGE_NOTE`),
`survey_paths.py` and `Codes/varprofile/label_sources.py`
(`is_archived`), `Codes/datacheck/data_check.py` (`folder_archives`,
`skipped_subdirectories`), `run_harmonization_prep.py` (the label
question), `Codes/varprofile/label_gate.py` (the label list),
`prep_screen.py`, `Codes/varprofile/completeness.py` (`text_kind`),
`label_summary.py`, the READMEs, `SECURITY.md` and `GLOSSARY.md`.

---

## 2026-10-02: the checks run again after an agent change, a courtesy check in prep, the questionnaire flags, a note tool for every agent, the [s] conversation follow-ups, the domain flag and the age cap of 200 (hash: 0eee460)

What changed: four follow-ups to the agents of **harmonization-readiness**
and **harmonization-prep**, five changes to the `[s]` card conversation
and the card of harmonization, and two changes to the checks of a result
(the domain flag and the age cap).

1. **Fresh checks after an agent change.** When an agent of
   harmonization-readiness closes and it changed something in its session
   (a move, rename, copy, waiver, filing, conversion, archive or note
   write), data-check and the doc check run again, so the recorded runs
   describe the survey as it is now. This holds for the data agent and the
   final readiness chat. After the doc-check agent, only data-check runs
   again, because doc-review already reads the survey again after its
   agent and records that state. The doc check runs free
   from the answer cache. When it needs fresh paid calls, it asks first
   with the cost text of `run_doc_check`, and a no leaves the old record
   and says so. It does not ask again when you said no to doc-review in
   the same run, or gave `--no-docs`. With no change, nothing runs again.
   Before, the data agent always ran data-check again, and nothing ran the
   doc check again. Why: "if i make changes with the agent in the
   harmnization-readiness, it should automatically re-run the check so
   that the recorded run is updated". What you see: one line names the
   changes, for example "The agent made 1 change(s) (1 moved). data-check
   and the doc check run again." After the final chat, the closing prints
   the verdict of the **readiness rule** on the fresh records.
2. **A courtesy check in harmonization-prep.** At the gate, when the last
   recorded state of a check is not clean (`REVIEW`, `BLOCKED`, `NOT RUN`
   or another word), prep runs data-check again and the doc check again,
   and the readiness rule then decides on the fresh records. A cause that
   is gone no longer stops prep. A state that was never recorded runs
   nothing: prep says to run harmonization-readiness first, as before.
   When the doc check cannot run (for example, no `live_config.yaml`),
   one line says so and prep decides on the old record. `--force` still
   overrides. Why: "whne harmonization-prep runs, it should do a courtesy
   data and doc check, only if BLOCKED/Review". What you see: "Courtesy
   check: a recorded state was not clean, so prep ran the checks again:
   data-check REVIEW -> OK; the doc check still PROCEED."
3. **The questionnaire never holds a survey.** An image-scan questionnaire
   gave the doc check the reason "the questionnaire needs a look", and the
   state was `REVIEW`. It is a flag now: the screen keeps the line, and the
   state can be `PROCEED`. The agents read a scanned page as an image. No
   questionnaire and a waived questionnaire were flags already; the chat,
   the closing, prep and the screens were checked, and nothing else stops
   a survey with no questionnaire. A questionnaire file that needs a
   person still counts in "file(s) need a person", as every such file
   does. Why: "the missing questionnaire is a bit of a problem, we should
   allow that to be waived!"
4. **`write_readme`, a note tool for every agent.** The readiness chat,
   the doc-check agent, the prep agent, the harmonization planning agent
   and the `[s]` card conversation can write a **note file**: by default
   `Work/readme.txt` in the survey's `_A_GLD` folder, where no check reads
   it. `create` writes a new file and never replaces one, `add` puts a
   dated entry at the end, and `edit` replaces the text and keeps the old
   version in the **note history**, `readme.history.txt`. The panel shows
   the exact text (the changed lines for an edit), and the write waits for
   a typed yes and is recorded like `move_file`. A note in `Data` or `Doc`
   is flagged ("data-check will report this file", "the doc check will try
   to file it") with "Are you sure you want to proceed?". It never writes
   the provenance ReadMe, and says why. The agents write notes about
   decisions, files and steps, never values from the data. Why: "Can you
   also let it create or edit a readme.txt just to document things? i
   meant that for all agents".

5. **The question and the reply of `[s]` look different.** The question
   "Ask the agent a question ..." is cyan now; it was bold, like the reply.
   The reply comes under a dim label line "agent". Why: "in the spawn
   agent, can you change the color of the 'Ask the agent a question ...'
   into someting else because i mix that up with the response".
6. **Ctrl-C stops one message, not the run.** A Ctrl-C while the `[s]`
   agent works on a message cancels that message only. The screen says
   "Stopped. That message was not answered. The gateway may still bill the
   request that was cut." The card stays, the conversation goes back to
   its state before that message, and the question comes again. A second
   Ctrl-C at the question, or within 2 seconds, stops the run as before,
   and the completed work is kept. Before, one Ctrl-C stopped the whole
   run. Why: "how do i escape when a run is onoing? lets say i have a
   question then i sent it to the agent, and i dont like it to check it".
7. **A direct instruction is not searched.** The `[s]` agent looks in the
   documents only when your message asks it to: a word that starts with
   look, search, find, check, questionnaire, codebook, page or document.
   Code enforces it: another message does not offer the search and read
   tools. "Set wave to quarter" gives the revised proposal in one request,
   and the card shows "set by you in the conversation: <your message>" in
   NOTES. Your message counts as the questionnaire evidence of that
   proposal, so the fixed-value rule does not refuse it for a missing
   question. A question gets its answer from the card facts; when it needs
   a document, the agent says so in one line. One help line under the card
   names the words. Why: "No i dont like that... its token waste... it
   should just do what i told it to do".
8. **The `[s]` reply is formatted like the chats.** The styled screen shows
   the reply as the readiness and prep chats do: markdown in a dim panel.
   The plain screen puts "│ " before each reply line and removes the
   markers `**` and backticks. Before, the reply showed raw markdown. Why:
   "I thought i have already fixed this with the previous chats where the
   responses are more formatted see readiness and prep chats".
9. **A short text variable is tabulated on its card.** A text result with
   at most 12 distinct values, each of at most 30 characters (for example
   `wave`), shows one NUMBERS row for each value with its count and share.
   A text result with more values, or with a longer value, keeps the
   counts only, because it can hold free text. The payloads and the
   column profiles do not change, so no agent builds its payload again,
   and the facts that a model gets (the `[s]` conversation, the automatic
   revision) keep the counts only. A card saved before shows the counts
   until its result is checked again. Note: a short text that a person
   typed, for example two names in a very small file, now shows on the
   card too. Why: "For wave it should tabulate it not do this".
10. **A value outside the GLD domain is a flag, not a denied proposal.**
    The check `type_domain` gives a value outside the range or the codes
    of the contract (for example an age above the cap, a code that the
    contract does not list, a fraction in a whole-number variable)
    'review' with its count, so the card keeps `[a]`. Only a type fault
    still fails: text in a number, a number in a text, or a number that is
    not finite, because the output column cannot store it. The card
    NUMBERS shows one flag line for each kind with the count and no value,
    for example "outside the GLD range (0 to 200): 1 person", and the
    "Unexpected ... values" line of a coded variable gets the flag mark.
    For age, a negative age and a fraction from age 5 are review lines
    too. The same holds for a month outside 1 to 12 (`int_month`) and a
    negative `ed_mod_age` or `minlaborage`. The fill and the `[s]` prompts tell the agent to propose the plain
    construction (for age, the copy of the age column) and never to declare
    a variable unresolved only because of such values. A value of the
    automatic codes of a template block still fails, because an automatic
    card shows no review line. Why: "This is over engineered. It should
    just show me the numbers rather than deny the coding proposal."
11. **The age cap is 200.** The age contract, its output schema, the policy
    of `schema-policies.json` and the VAR page `DEM/VAR-age.md` say 0 to
    200 now; the official GLD manual rejects ages above 120. The checks and
    the age bands of the card read the cap from the contract. An age of
    150 passes with no flag; 201 gives the flag with its count. **The next
    run:** the DEM payload changes, so the DEM agent runs its find and fill
    again once (paid). The VAR page must be pinned to the landing commit in
    `schema-sources.json` and the catalog rebuilt at landing. Why: "Dont
    restrict the age!! Use 200 as the age cap".

Where: `Codes/readiness/fresh_checks.py` (new), `run_readiness.py`,
`run_harmonization_prep.py`, `survey_tools.py` (`write_readme`, and the
doc-check re-run that the chat, readiness and prep share), `runlog.py`,
`readiness_chat.py` (the chain mark and rewind of the runner), `ui.py`
(`reply_panel`), `Codes/docreview/doc_check.py`,
`Codes/harmonization/card_conversation.py`, `section_session.py`,
`section_run.py`, `plan_page.py`, `proposal_transport.py`
(`person_basis`), `proposal_executor.py` and `proposal_review.py` (the
short text table and the NOTES line), `CARD-RULES.md` and
`prompts/card-conversation.md`. Items 10 and 11: `checker_layer.py`
(`type_domain`), `specialized_checks.py` (the age checks and the range
checks of `int_month`, `ed_mod_age` and `minlaborage`),
`proposal_executor.py` (the age bands), `proposal_review.py` (the domain
flag line), `prompts/section-fill.md`, `CHECKERS.md`, and in
`Environment Prepping/GLD Schema`: `schema-policies.json`,
`contract_age.json`, `output_age.json`, `DEM/VAR-age.md`, `README.md` and
`schema-catalog.md`.

---

## 2026-10-02: prep's label fill reads every filed document on demand and proposes variable labels only (hash: 9d3434c)

What changed:

1. **Variable labels only.** Prep's label fill now proposes variable labels
   only. Category labels that a person already reviewed stay, and exact
   category labels from a .do, .sps, .sav or DDI file still reach the
   workbook.
2. **No full attachment.** The fill no longer attaches every questionnaire
   PDF to every batch. It gets a list of the files in Doc/Questionnaires and
   Doc/Technical (PDF, .xls, .xlsx, .xlsm, .csv, .txt and .docx), and it
   fetches the pages and rows that it needs, within 48 PDF pages for each
   batch. It also runs when a survey has no questionnaire, from its
   codebooks.
3. **A log of the finds.** The fill keeps a log of where it found each
   question (`labels/questionnaire-reads.jsonl`). Later batches and later
   runs start from that log.
4. **Data exports need a yes.** A table that looks like a data export with
   respondent rows is not read. Prep names it with counts only and asks one
   question: "These files look like data exports with respondent rows:
   <names>. Include them? (y/n)". A no, or no person at the keyboard,
   leaves the file out, and no path sends it, the older document proposer
   included.
5. **A stricter bulk accept.** A bulk accept needs the variable name and the
   label in one row of the file, or the question id just before the quoted
   wording on the page. The quote check keeps vowel and tone marks.
6. **Batches and exact facts.** A failed batch no longer discards the other
   batches. The model no longer gets a variable that an exact source
   already labels, and files in the GLD harmonization folder are no longer
   exact sources.

Why: the owner asked for it on 2026-10-01: "on prep's label fill, it should
do it not only for pdf but also for xls xlsx csv and xml", "make sure it only
does the label for the variable not the categories", and "it shouldnt be
part of the payload, it should just have access to it". On 2026-10-02 he
removed the name-column rule for tables, turned the data-export check into
one question, and kept the older proposer ("Yes, just keep B then").

What you will see differently: the profile question now reads "Run the
variable and categories profile and the labels? This builds the profile
workbook, checks the labels and asks the model to propose missing variable
labels from the survey's questionnaires and codebooks, which is billable.
For each variable that needs a label, the model gets the name, the current
label and up to 40 distinct observed values from the data. When the survey
has questionnaires or codebooks, the model gets a list of them and reads
only the pages and rows that it asks for. No document is attached in full.
(y/n)". The label gate asks "The variable and categories profile is
necessary. A yes builds the profile workbook, checks the labels and asks the
model to propose missing variable labels from the survey's questionnaires
and codebooks, which is billable. For each variable that needs a label, the
model gets the name, the current label and up to 40 distinct observed values
from the data. When the survey has questionnaires or codebooks, the model
gets a list of them and reads only the pages and rows that it asks for. No
document is attached in full. Confirm (y/n)". Before the label proposals,
prep can print a line for a file that the reader cut, a PDF that does not
open, or a file that looks like a data export, and it can ask the question
of item 4. The board line of the label proposals no longer counts category
labels, and it names the batches that failed. A survey with only category
gaps asks no billable question. A survey with only codebooks passes the
readiness gate, because the one readiness rule (fe0a243) makes "no
questionnaire" a flag.

---

## 2026-10-01: choose the gateway sign-in at every launch, App or Desktop (hash: b41d385)

What changed: the **bank gateway** has a second sign-in, and each run asks
which one to use.

1. **Two sign-ins.** The **Desktop sign-in** is the bank's desktop
   sign-in, as before. The new **App sign-in** uses an application
   credential: three values (`AZURE_TENANT_ID`, `AZURE_CLIENT_ID` and
   `AZURE_CLIENT_SECRET`) from your environment or from your own
   **credentials file**, and the scope `WB_AUTH_SCOPE`. It needs the `azure-identity`
   package. Both sign-ins go to the same gateway address, with the same
   address check, the same headers and no redirects. The model stays
   `gpt-5.6-sol`.
2. **The sign-in question.** harmonization-readiness, harmonization-prep
   and harmonization ask once, before any model step: "This run will use
   model tokens. Choose the sign-in to the gateway: [a] App or [d]
   Desktop." The warning comes first: "App works only on the World Bank
   network. It does not work outside the World Bank network, even on the
   VPN." Enter takes your saved default. The answer holds for every
   program the run starts (the chats, doc-review, the agents), so nothing
   asks twice.
3. **No question when it is not needed.** `--sign-in app` or `--sign-in
   desktop` answers with no prompt. A run with no person at the keyboard
   (a scheduled or mailbox run) takes `WB_AUTH_METHOD` from your settings,
   Desktop when it is not set, and says so in one line. A run that cannot
   make a model call does not ask: `--configure`, `--help`, a run with no
   team name, readiness with `--no-docs --no-chat`, prep with
   `--profiles-only` or with every billable step off, a prep run that the
   readiness gate stops, and `harmonization --plan-only` (it asks only when
   your answer opens the planning agent).
4. **A missing App value stops the run early.** When App is chosen and a
   value is missing, the run stops before any paid step and names the
   value, for example "AZURE_CLIENT_SECRET is missing". It never shows the
   value.
5. **The secret stays yours.** The secret is never shown, logged, put in a
   request log or a receipt, or saved in `config.json`. The settings code
   refuses it. An error of `azure-identity` is shown by its class name
   only.
6. **--configure asks three more questions**: the sign-in default
   (`WB_AUTH_METHOD`), the `.env` file (`WB_CREDENTIALS_FILE`) and the scope
   (`WB_AUTH_SCOPE`). It never asks for the secret. `MAI_TEAM_NAME`, the
   name in the bank's sample code, now counts as the team name when
   `WB_TEAM_NAME` is not set.
7. **The credentials file has a fixed place.** Copy the sample
   `simple_credentials.env` to `~/.gld-readiness/credentials.env` (on
   Windows `C:\Users\<you>\.gld-readiness\credentials.env`), next to
   `config.json`. App reads it there with no setting.
   `WB_CREDENTIALS_FILE` still names another file. A file that is not
   there is named by its exact path. When the file is inside a git folder
   or a OneDrive folder, App prints one warning line and the run goes on.
   The repository's `.gitignore` now ignores `*.env` and
   `credentials.env`, and a test fails when a tracked file is named
   `*.env`.

Why: the owner said: "we have to create an option to change that because I
have another API gateway that I can use and that unlocks me way more
tokens", and "it should ask everytime we launch the harmonization-readiness
or prep or harmonization... Warn that if app, it requires World Bank network
and it will not work outside the World Bank network, even when connected to
the VPN". His go-ahead: "Yes, keep 5.6 sol, then build this overnight as
well". Later he added: "the env file has to be referenced correctly, so
maybe it should go inside the GitHub folder". The file stays outside the
repository, because the laptop copy sits in OneDrive and one `git add -A`
would publish the secret. The fixed place makes the reference automatic
instead.

What you will see: two lines and a prompt at the start of each run that
can use the model, "Type a or d. Enter keeps Desktop:". Answer `a` on the
World Bank network to use App. `Codes/readiness/SETUP.md` (step 5c) shows
how to set up App.

---

## 2026-10-01: the column index in the labor-status opening (hash: db938bc)

What changed: the first message of the labor-status session sends the
**column index** in place of the full profile of every column. The index
gives one line per column: the name, the label, the storage type, the count
of distinct values, and whether the column has value labels. The agent
reads the full profile and the codes of the columns that it uses with its
profile tool, up to 50 columns in one call. The automatic revision of the
labor-status session gets the same index. The general variable session
uses the same code, so it gets the index too, but no step of the run
starts that session now. The prompts of the two sessions say this.

Why: every request of the session sends the first message again. On the
GEO survey the full column list took 103,996 characters of a first
message of 163,916 characters. The find session already used the index. The
owner said: "ahh so i mean by columns, i was referring to the fields.. yes,
i think we should do that".

What you will see differently: the first message of the labor-status
session on GEO is 71,889 characters in place of 163,916. The index takes
11,969 characters in place of 103,996. The payload files, the saved work,
the replay, the fill session and the find session do not change. The
labor-status proposal of the GEO test run passes the same checks as
before.

---

## 2026-10-01: one readiness rule, and the chat's copy_file (hash: fe0a243)

What changed: the readiness chat, harmonization-prep and the closing of
harmonization-readiness now ask one **readiness rule**, so they always give
the same verdict and the same reasons. The chat also has a new tool,
`copy_file`.

1. **One readiness rule.** A survey is ready when the last data-check run
   says OK, the last doc check says PROCEED and left no classified document
   unfiled, and the waivers that the last doc check applied are still
   active. The chat's `assess_readiness` used to count any waiver and read
   the report rows, while prep read only the two state words, so the chat
   could say ready while prep said "not run". Both now give the reasons and
   the next steps, word for word the same. The owner asked: "how does the
   agent know that i am ready to go? That should be the same mechanism for
   the harmonization-prep to know im ready for prep".
2. **A waiver counts only where a check reads it.** The doc check reads a
   waiver on a file directly in `Doc` that needs a person, so that waiver
   still counts. data-check reads no waiver, so a waiver on a data file no
   longer makes the chat say ready. When you ask the chat to waive a data
   file, it says that the waiver does not let prep start and offers to move
   the file to `Data/Archive`. The owner chose this: "ok it should be able
   to move it Data/Archive on option A".
3. **`Data/Archive` takes any file type.** The chat's prompt and the
   `move_file` description said that `Data/Archive` holds data files. They
   now say that it takes any file retired from the current delivery, of any
   type. No code rule refused a file type; the words did. The owner said: "I
   dont like restrictions like that".
4. **Unfiled documents stop prep.** The doc check now records how many
   classified documents it left unfiled, and the rule waits until they are
   filed and the doc check runs again.
5. **No questionnaire is a flag, never a stop.** The doc check no longer
   says REVIEW only because no questionnaire was found, also when `Doc`
   holds no filed document at all. The questionnaire line of the doc screen
   still says NONE and names what could stand in. The owner said: "we have
   to let the agent decide where to look not impose that it should look for
   the questionnaire".
6. **The run entries carry the reasons.** The data-check run entry records
   the counts that stopped it and whether a `.dta` exists. The doc check run
   entry records the screen's reasons, the unfiled count and the waived
   files. An older entry has none of these, and it is read as before.
7. **A converted survey can read OK.** The converter writes
   `<file>.dta.names.json` next to each `.dta` it makes, with the column
   names it saw in the source. data-check listed that file as a dataset with
   no `.dta`, so every survey that the converter touched read REVIEW, and
   harmonization-prep refused it. data-check now skips that file. A real
   `.json` data file is still listed.
7. **`copy_file`.** The chat copies one file, data files included, into an
   existing folder of the survey, after a typed yes. The source does not
   change, nothing is overwritten, the provenance ReadMe is never copied,
   a misplaced archive is refused, and the copy is recorded. A copy into
   `Doc` or `Data` is flagged, because a second copy can make a check stop,
   and the panel asks "Are you sure you want to proceed?". A name that
   exists is flagged, and the copy takes a free name such as
   `<stem>-copy.pdf`. The owner said: "No let me copy data files, stop being
   so strict".
8. **The chats can run the doc check.** The prep chat and the final
   readiness chat now get the `Doc` folder, so `run_doc_check` works there
   too.

Why: the owner's GHA_2025_QLFS session showed the chat saying ready while
prep refused the same survey. The two used different rules.

What you will see: `harmonization-prep` stops with the reasons and a list of
next steps, and with one dim line when it relies on a waiver. The chat's
`assess_readiness` gives the same reasons. The closing of
harmonization-readiness points at prep only when prep would start. A run
that did not classify the documents can now point at prep when the last
recorded doc check is clean, with a yellow "Also open" line above this
run's own items. A doc check with no questionnaire can say PROCEED.

Later (not in this build):

1. Freshness. The rule does not yet check that the files the checks read
   are unchanged since the checks ran, and it does not yet record the
   version of each check. A file added to `Data` or `Doc` after a clean
   run is not seen until the check runs again. This needs the `rule` and
   `inputs` fields and the stale reasons of the spec, and the owner's
   decision D2 about records from before the change.
2. The doc check reads waivers only for files directly in `Doc`. A file in
   a `Doc` subfolder that needs a person is settled only by a move or a
   rename.
3. The companion-file rule for unreadable companions of a `.dta`. Until it
   exists, only `--force` passes "formats not read".
4. data-check counts a helper table, such as a crosswalk CSV, as a
   conversion, and the converter plans nothing for it. Only `--force`
   passes it for now.
5. The two GFFS contracts, `gffs_folder_schema.yaml` and
   `GFFS_Structure_and_Naming_Convention.md`, still describe `Data/Archive`
   as "Data files retired from the survey's current delivery". The YAML is
   one of the contract files that the doc check fingerprints, so a change
   makes the next doc check pay for its answers again. The owner decides.

---

## 2026-10-01: four fixes from the free simulation of build B4b (hash: c8b8a13)

What changed: the free simulation of landing step L4 ran the whole GEO run
two times on build B4b and found four faults. This change fixes them.

1. **A wage proposal that lists empstat.** The operation `band_midpoint`
   reads the approved `empstat`. Before, the program refused a proposal
   that listed `empstat` in `dependencies`: "No condition, expression or
   derived_source uses these dependencies: empstat". Now the program
   accepts both forms. When no condition of the proposal names `empstat`,
   code removes it from `dependencies`, so both forms give the same saved
   proposal. A skipped `empstat` still gives the card "waits for empstat",
   with no repair. When a condition names `empstat`, it stays a
   dependency, and the calculation and the check read that column. The
   fill prompt now says: "Code reads the approved empstat itself, so leave
   empstat out of `dependencies`. List it only when a condition of the
   proposal uses it."
2. **"of which answered anyway" counts the right columns.** The count now
   means what its label says: the people outside the universe who still
   have an answer in a column that gives the variable's value. That is a
   raw answer that the construction reads. Before, every raw answer of the
   proposal counted, also a column that only a printed filter reads. A
   fixed value reads no column, so its count is 0.
3. **The maximum of a resumed run.** The plan page of a resumed run now
   ends the block "the saved run" with the line "at most N requests in
   this run", where N is the most requests that the run can still make.
   An agent whose cards are all decided adds nothing, and a saved find
   saves its find. With every card decided, the line is "no model request in this
   run". Before, only the page of a first run gave a maximum.
4. **Whole column names on the labor-status card.** "codes used" shows the
   whole column name. When the name leaves too little room, the variable
   label goes on the next line. In the route table, a cell folds between
   words. A name that is longer than its column folds after an underscore.

Why: the owner approved build B4b on 2026-10-01 ("yes approve"). The
simulation showed that B4b did not do what he approved:

- On GEO, the refusal of fault 1 used the only repair of `wage_no_compen`,
  so the card got "fill_failed" and showed no band rows.
- The GEO wage cards showed "of which answered anyway 30,195" and "37,605".
  These counts were the people outside the universe with a value in the
  filter column Employed. The owner's rule (2026-09-30): "lets also show
  asked but outside the universe and show it under not asked".
- The resumed page showed no maximum, and a resume is the common case.
- "codes used" showed "G5_Type_of_employ...", and the route table showed
  "G5_Type_of_emp" over "loyment_sought". The owner's items 20, 21 and 24
  ask for no cut: "can we just show as many lines".

What you will see: on GEO, `wage_no_compen` gets its proposal and a card
with its band rows. The wage cards show the true "answered anyway" count.
The resumed plan page gives its maximum. The labor-status card shows
`G5_Type_of_employment_sought (Type of desired workload)` in "codes used",
and the route table folds that name as "G5_Type_of_" and
"employment_sought".

---

## 2026-10-01: the cards, the [s] conversation and the rules (build B4b) (hash: e5c90ee)

What changed: build B4b changes the cards, the [s] key and three coding
rules. It came in three stages: stage 1 (the cards, their display, the
recode label rule and the request log), stage 2 (the rules for the weights,
the wage bands, ed_mod_age, the scope and icls_v, and one request limit of
10) and stage 3 (the [s] conversation).

1. **No CHECKER block.** No card shows a CHECKER block. The checks still
   run, still decide [a], and stay in checker.json. A pass or review result
   reads "Ready for your decision", and [a] approves it at once: the "Type
   reviewed" question is gone, and the [a] answer counts as the
   acknowledgement. A fail or blocked result reads "Approval is unavailable
   for this result", and under it each failed or blocked check gives one
   **check line** with its reason. A review finding gives no line. The
   owner said: "Can we also remove the checker in the output? we dont need
   that".
2. **Magenta block labels.** The block labels of every card (WHAT, SOURCE,
   UNIVERSE, LOGIC, MAP, NUMBERS, NOTES) are magenta in the colored screen,
   in place of cyan. The plain screen does not change. The owner said:
   "magenta!".
3. **A line between the blocks.** A thin **block rule** separates each block
   of a card from the next one. The rows inside a block keep their blank
   lines. The owner said: "maybe no need lines between rows, just line
   between WHAT SOURCE, etc... UNIVERSE LOGIC just to separate them? I
   think white space is enough to separate the rows".
4. **The variable label in "codes used".** On the labor-status card, each
   column in "codes used" shows its variable label in parentheses, for
   example "wklw (worked last week)". The owner said: "maybe here we could
   put the label in parentheses like wklw (label)".
5. **The whole interpretation and the whole questionnaire chain.** On the
   labor-status card, the interpretation of a route and its questionnaire
   chain show their whole text, over as many lines as they need. Before,
   the interpretation stopped after about three lines and the chain after
   four, with "...". The owner said: "i think the interpretation column is
   not complete. its truncated" and "can we just show as many lines".
6. **The label of every recode row (the recode label rule).** When the
   dataset has no value label for a stored code, the agent must take the
   label from a **code label source**: the question, codebook entry or
   sheet row that prints the code, with a quote that the program finds on
   that page or sheet. The program refuses a recode that maps such a code
   with no checked source, and asks the agent to repair it, so a code with
   no cited label stays missing. The card row shows the label and its
   source, for example `1 "no education" (DataLayout-Records1, sheet
   Records1-5)`, and MAP names each source with its number of codes. The
   owner said about the THA 2003 educat7 card: "How did it know that 1 is
   no education? Maybe we need a map output there showing how those
   missing labels map to the labels in the questionnaire or codebook". A
   column whose values are free text is not checked by this rule.
7. **The request log names the variables.** Each line of the **request
   log** of a fill or of the labor-status session names the variables that
   the request submitted or repaired (`variables`). The field `variable`
   keeps the batch code. The owner said: "why dont we specify which
   variable was proposed? rather than variable: IND".
8. **The last-request notice.** On the last request that a fill or the
   labor-status session is allowed, when a variable still has no proposal,
   the program adds one line for the model: "This is the last request of
   this fill. Submit a proposal now for every variable that has none,
   unresolved with its reason if you must." You do not see this line. The
   request log line of that request says `"last_request_notice": true`,
   and the card of a proposal from that request says "submitted on the
   last allowed request of the fill" in NOTES. The owner said: "i also want
   a note in the card saying submitted on the last allowe request of the
   fill".
9. **The weight rule.** The program compares the sums of a survey weight
   with two populations from the World Bank: the whole population and the
   population aged 15 and over. A sum within 10% of a population is close.
   When the sum of the whole file is close, the weight is yearly: weight
   is a copy of it, and weight_q stays missing. When the sum of each
   period (for example each quarter) is close, the weight is for each
   period: weight_q is a copy of it, and weight is it divided by the
   number of periods in the file (the new **operation**
   `divide_by_periods`). With any other result the agent decides, and the
   card shows the ratios. The new check `weight_rule` holds the proposal
   to the result, and the card ends on one rule line. The free benchmark
   fetch now also gets the population aged 15 and over, in the same one
   request. The rule and the variable pages of weight and weight_q say the
   same thing. A weight for each month also goes into weight_q, because
   weight_m is not in use. The owner said: "compare the sums with the
   population of the weight's universe; within 10% is close".
10. **Wages from earnings bands.** When a survey has only earnings bands
    and no exact amount, wage_no_compen is the middle of each band and the
    lower bound of the open top band, and 0 for a worker who is not paid
    (empstat 2). Code does it with the new operation `band_midpoint`. The
    card shows one row for each band. unitwage takes the period that the
    band question prints. The wage card now waits for an approved empstat.
    The rule and the variable pages of wage_no_compen and unitwage say the
    same thing. The owner said: "Ok if no exact amount then lets impute the
    wage_no_compen using the midpoint, for the top band, just use the
    minimum".
11. **ed_mod_age.** ed_mod_age is the minimum age at which the
    questionnaire asks the school attendance question. With no attendance
    question, it is the minimum age of the educational attainment
    question. The rule, the variable page and the fill instructions say
    the same thing. The owner said: "can the minimum education question be
    based on what is the minimum age asked for school".
12. **The scope rule.** The scope of a proposal holds only the universe
    that the questionnaire prints. A test of the answer itself goes into
    the construction, so the people that it leaves out show as blank
    inside the universe. When a scope tests a column that no printed
    filter tests, the card shows a flag under the scope line. The flag
    does not stop [a]. The owner approved the rule: "yes aprpove".
13. **The icls_v rule.** icls_v is "ICLS-13" by default. It is "ICLS-19"
    only when the questionnaire has questions that leave the people who
    produce only for their own use out of employment. A questionnaire that
    only identifies them, and still counts them as employed, stays
    "ICLS-13". The owner said: "lets use ICLS-13 by default".
14. **One request limit of 10.** Every model session (the find, the
    questionnaire read, a fill, the labor-status session and a fill from
    [s]) can now make up to 10 requests. Before, the limits were 3, 4 and
    8. The stop after 3 requests with no progress stays. On THA the
    industry fill used its 4 requests to look things up and sent one
    proposal in the last one, so industrycat_isic got none. The plan page
    now says "at most 200 requests in all" (79 before). The owner said: "I
    think request calls limits are problematic, we should limit it all to
    10."
15. **The [s] conversation.** [s] on a model card now opens a **card
    conversation** with the agent of the variable, in place of one small
    fill. The program asks "Ask the agent a question or ask for a change
    (an empty line ends the talk): ". The agent answers a question in
    text. When you ask for a change, it sends a revised proposal through
    the normal checks, the program says "Revised <variable> proposal
    received", and the new card comes back with its keys. An empty line
    ends the talk, and the keys of the same card come back. Each message
    can make up to 10 requests and stops after 3 requests with no
    progress. Every request is paid, and the end line counts it. On the
    lstatus card, the local-failure card, a "waits for" card, a card whose
    parent has no approval and the cards that code rules decide, [s] still
    asks "What should the agent change? ". The plan page of one agent now
    says "[s] on a card opens a conversation with the agent." The owner
    said: "lets just do A... then that convesatoin agent can also revise
    the proposal".

What you will see: cards with no CHECKER block, magenta labels and a thin
line between the blocks, one [a] to approve a card that needs review, the
whole labor-status logic, and the source of each label that the dataset
does not hold. Stage 1 changes no saved payload. Stage 2 changes the rules
of four agents, so on the next run SUR, EDU, WAGE and LS build new payloads
and run their fill again once (and SUR, EDU and WAGE their find); the run
names them before any paid step. The weight card shows the rule line, the
wage card shows the band rows, a data scope gets a flag, and a session can
make up to 10 requests. [s] on a model card opens a talk with its agent; a
question costs paid requests and changes nothing until you ask for a
change.

---

## 2026-10-01: stopping, resuming and reading (build B4a) (hash: bf9f718)

What changed: twelve changes make the saved work of a harmonization run
stable, the cards honest, a stop safe to resume, and the reads of the
agents cheaper.

1. **Office owner files.** The questionnaire list skips an **Office owner
   file** ("~$<name>.docx"). Word and Excel write one while a file is
   open. Before, the list took it as a questionnaire, so every saved
   payload stopped loading, and the run built every payload again with
   no message and started again at SUR.
2. **No crosswalk candidates until build D.** A payload no longer lists
   the crosswalk and lookup datasets of prep, and a payload build or load
   no longer reads them. Before, a locked lookup file (for example one
   that the assembly merged) stopped the run with "A payload source
   changed or disappeared". The owner said: "yes lets remove that". A
   saved payload that lists a candidate is built again once.
3. **The questionnaire check.** The plan page of a run and of one agent
   lists the questionnaires that each find attaches, with their pages. A
   copy (the same bytes, or a PDF with the same text) is attached once,
   and the page names it. The original stays the kept file when the copy
   has a default copy name, such as "X - Copy.pdf", "X copy.pdf",
   "X (1).pdf" or "Copy of X.pdf", so a new copy leaves the saved work
   free. With two or more files, a separate question comes after the yes
   of the page and before any paid step. Only "yes" goes on. Any other
   answer stops the run and says how to leave a file out. The owner said:
   "there are multiple questionnaires, please confirm they will be used?
   PLease ensure no duplicate questionnaire to avoid token waste", and
   "separate prompt".
4. **"Not looked at".** When a fill stops at its request limit or after 3
   requests with no progress, each variable that it did not finish gets
   an unresolved card that says so: "not looked at" when the agent sent no
   proposal for it, and "not finished" when it sent one that did not pass.
   Before, the card said "the fill gave no valid proposal", which blamed
   the model. The owner said: "we need to know if the variable is missing
   because its not looked at."
5. **No silent rebuild.** When the saved payload of an agent no longer
   loads, the run names the agent and the cause before any paid step: a
   code update, the files in Doc/Questionnaires (with the names of the new,
   gone and changed files), a new prep run or a moved survey folder, the
   reviewed labels, or the period keys of prep. It also says how many
   decided cards the rebuild does not reuse, and it asks for a typed yes.
   Any other answer stops the run and keeps the saved work. Before, the
   run built every such payload again with no message, and the decided
   cards came again. Decisions made before a code update are not carried
   over (the approved default).
6. **The resume prompt.** With a saved run, the plan page lists the
   **saved run**: for each agent, its decided cards and whether its find
   is saved, or "nothing" and the cause when its saved payload no longer
   loads. It then asks "Continue where you left off at <variable>?". With
   no saved run, the page does not change. On the rerun, the live line
   says "replaying, free" while the run loads a saved payload and replays
   each approved card. The owner said: "continue where you left off at
   [variable]. If no previous run, no need to mention anything".
7. **Gateway errors.** A **gateway error** (HTTP 429, 500, 502, 503 or
   504, a connection error or a timeout) is saved as an **interruption**,
   not as a model failure. A server error (500, 502, 503 or 504) is sent
   once more at once, inside the request limit of the session. When the
   error stays, the run stops with one line that names the agent, the step
   and the status, and says "Run the command again to retry it." The rerun
   repeats the interrupted step by itself and sends no request for decided
   work. A gateway error in a find stops the run in place of the
   unresolved cards of a failed find. Before, the card of the interrupted
   variable said "the fill gave no valid proposal", and the run said
   "failed safely (InternalServerError)" with no agent and no step.
8. **The layout variables.** When the find or the questionnaire read of
   the labor-status agent meets a data layout or a codebook (a sheet or a
   document that lists variables), it also records each **layout
   variable** that the agent needs: the name, the label, the codes and
   their labels, the file and the sheet or page. The trim passes a layout
   variable to the fill when its name is a shortlisted column. The owner
   said: "shouldnt find agent, once seeing that, just do an extract of
   that as well, i mean the excel file?" and "Yes!".
9. **A search inside a file.** `read_questionnaire_file` takes an
   optional search text. It returns only the rows that hold every word of
   the search, with 3 rows before and after each match, for at most 12
   matches. A row is a sheet row, a .csv row or a line.
10. **One read per part.** A file reads in **file parts** of at most
    20,000 characters of whole rows. A second read of the same part in
    the same session returns "already read in request N" and no text. The
    next part, another sheet and a search stay allowed.
11. **A read budget.** The whole-file reads of one session stop after
    about 60,000 characters (the **read budget**, an estimate to tune from
    the request logs). The read that crosses the budget still returns in
    full. Then a whole read gets "Search the file for the variable name or
    the question id." A search never counts toward the budget.
12. **Work from the extract first.** The prompts of the fill and of the
    lstatus session say to work from the evidence or the extract first,
    and to open a file only for something that it does not hold. The find
    and read prompts ask for the layout variables and say to search a file
    first. The tool description gives the numbers of items 9 to 11.

Why: the owner's rerun on the laptop rebuilt every payload because of an
Office owner file, a locked lookup file stopped the run, the THA run
attached copied questionnaires to every find, and a variable that the fill
never reached looked like a model failure. In the same rerun, a gateway 500
in the DEM fill gave relationharm a failed card, the rerun showed no sign
that it reused the saved work for free, and a changed payload was rebuilt
with no question. On THA the lstatus specialist made 35
read_questionnaire_file calls, each of which sent the first 20,000
characters of the whole file again, and one request grew from about 25,000
to 195,000 input tokens.

What you will see: the plan page has the block "the questionnaires that
each find attaches", with one row per file and the line "<n> files and <p>
pages go to every find. After yes, a separate question asks you to confirm
them." After the yes, the run asks "Type yes to use all <n> files; any
other answer stops the run." Another answer prints "The run stopped before
any paid step." and the folders of the files. A fill that stops at its
limit ends with "<agent> proposals received: <k> of <n>. The fill reached
its 4-request limit.", and the card of each variable that it did not reach
says "not looked at: the fill reached its 4-request limit". [s] on the card
runs a new fill for that variable. A rerun shows the block "the saved run"
and the prompt "Continue where you left off at <variable>?". A payload that
no longer loads gives "The saved work of <n> agents no longer loads, so
their find and fill run again (billable):", one line per agent with its
cause, and "Type yes to rebuild and run them again; any other answer stops
the run." A gateway error ends the run with, for example, "The DEM fill
stopped: the gateway gave HTTP 500. Run the command again to retry it."
A request that reads a file is smaller: the live line says "searching
<file>" or "reading part 2 of <file>", and one session reads at most about
80,000 characters of whole-file text. The saved find and the fill evidence
hold the layout variables of a data layout or a codebook. The prompts and
the tool schemas changed, so the prompt cache of each agent misses once on
the next run. These prompt changes alone build no saved work again. A
survey whose saved payload lists a crosswalk candidate, or whose folder
holds a questionnaire copy, still builds its payload again once, as items
2 and 3 say.

## 2026-10-01: a survey delivered as one Stata file is assembled (hash: 4a16a95)

What changed: a survey with one relevant dataset now gets a complete
**assembly plan**, the **one-dataset plan**. The master is that dataset,
with its key, and the plan has no step. This also holds when other
datasets exist but the classification marks them not relevant (X).
`assembly.do` opens the dataset, applies its duplicate rules, and saves it
as `assembled.dta`. Stata runs it as for any survey: a typed yes and the
check run, then a second typed yes and the final run that saves. There is
no merge, so there are no merge counts and no keep question. The prep chat
can run it too. A prep chat drop that leaves the master alone also gives a
one-dataset plan.

Why: before this change, prep made the one dataset the master and then
stopped with "nothing to assemble". Stata never ran, so no
`assembled.dta` existed. The harmonization run accepts only the
`assembled.dta` of a successful plan, so a one-file survey could never
start the harmonization agents. The owner said: "Yes! please prioritize
that one... thats super important".

What you will see: the prep screen, `assembly-plan.md` and the panel
before each yes say "One dataset: nothing to merge. The assembled dataset
is <file>." The pilot asks "Run assembly.do in Stata to check the one
dataset?" and then says "Stata counted <n> rows in <file>". The board row
starts "one dataset, nothing to merge: master <file>". After the save, the
plan page of the harmonization run shows the assembled dataset, and the
run starts as for any assembled survey. A master with no key, a survey
whose classification found no master, and a survey with no relevant
dataset still stop as before.

## 2026-10-01: the rulings of 1 October and the short fixes (build B3) (hash: 5583455)

What changed: the short fixes that the free simulation of B2 found, and the
rulings of the owner on 1 October.

1. **The last row of a recode.** A recode that keeps a code that it does
   not list (`unmapped: preserve_nonmissing_source`, for example
   `industry_orig`) now ends its LOGIC table with "otherwise -> keep the
   source code". The card said "otherwise -> missing", but the run keeps
   the code. A recode that drops an unlisted code still says "otherwise ->
   missing".
2. **The review line about the version.** The review line `metadata_value`
   now shows only on the `isic_version` and `isco_version` cards. Its new
   text is "No checked document names the version. The full match of the
   codes set it, or the declared version stands." It showed on `int_year`,
   `int_month`, `survey` and `icls_v` too, where a text about
   classification versions does not apply. Its old text ("do not infer
   classification versions from code shape alone") also disagreed with the
   **full match** rule. A value that a document gives (for example a
   **survey constant** from the folder name) is still compared, and a
   wrong row still fails.
3. **The derived cards and their parent.** No code changed for this part.
   A new approval of `industrycat_isic` makes the approved `isic_version`
   and `industrycat10` a **stale approval**. A new approval of
   `occup_isco` does the same for `isco_version` and `occup`. The
   result.json of each derived variable already records the revision of
   its detailed parent (`approved_inputs`), and the stale rule reads it.
   New tests prove this in both directions. The proposal field
   `dependency_revisions` cannot hold the parent, because the check
   refuses a dependency that is not in the payload.
4. **Two prompt rules.** The fill prompt now gives two rules. For a
   numeric industry or occupation code, set `digit_levels` to [1, 2, 3, 4],
   because the runtime refuses a list without every level. When the task
   requires questionnaire evidence and the survey has a questionnaire, a
   proposal needs at least one verified question, also for a fixed value
   such as `ed_mod_age`. The free simulations paid for a **repair call**
   for each of these rules. The rules are in the system prompt, so the
   model reads them before its first proposal.
5. **Wording.** The **summary line** says "18 deferred by the plan". A
   reader took the 18 for the variables of the next line, which wait for
   build D. A count of one says "1 row" or "1 code", and the version basis
   says "the 1 distinct code fully matches".
6. **The classification tool takes industry and occupation columns
   only.** `analyze_gld_classification` now accepts only a column that the
   find put on the **shortlist** of `industry_orig`, `industrycat_isic`,
   `industrycat10`, `occup_orig`, `occup_isco` or `occup`. The shortlist of
   the whole agent counts, so the fill of one variable can test the column
   of another variable of the agent. Any other column gets a refusal with
   the reason, before the run reads any data. The refusal counts as no
   progress.
7. **The full-detail rule.** A new **operation**, `pad_full`, pads an
   industry or occupation code on the left with zeros to the width 4 and
   keeps every digit. The agent uses it when every padded code is in the
   **code list** of the version, because then only leading zeros were
   lost. The **two-digit rule** (`pad_two_digit`) stays for codes that need
   a crosswalk, for example NACE codes against ISIC Rev. 4. Python and
   Stata give the same rows for `pad_full`. The policies, the contracts and
   the output schemas of `industrycat_isic` and `occup_isco` list both
   operations. The answer of the classification tool in the fill names the
   operation that fits each version (`operation_fit`), and the fill prompt
   explains the two operations. The rule line on the card now starts with
   the name of its operation, then the width and its evidence.
8. **The documented version wins.** When the proposal of
   `industrycat_isic` or `occup_isco` cites checked evidence for its
   version in `revision_evidence_refs` (a questionnaire quote that the run
   finds on its page, or a quote that the run finds in the label of a
   source column), that version is the **documented version**. Code then
   sets `isic_version` or `isco_version` to it. The **full match** decides
   only when no checked document names the version, and the earlier
   version breaks a tie only then. When a full match gives another version,
   the version card flags it and keeps the documented version. The review
   line `metadata_value` then compares the values with the documented
   version, and it passes.
9. **The codes of a period key.** The payload now shows the codes, the
   labels and the numbers of a **period key**: a column of the row key
   whose prep role is period, for example QuarterNo. The cross-tab tool
   accepts it. The household and person-line keys stay hidden. A payload
   that assigns `wave` becomes stale when the period keys of prep change,
   so the next run builds a new SUR payload. The payloads of the other
   agents stay current and keep their saved work; they show the period
   codes after their next build. `wave` stays the first model variable of
   SUR.

The saved payloads keep the min, max and mean of each number column (R6).
The plan records this ruling, and the tools do not change.

Why: the owner approved the short fixes on 2026-10-01: "On the short-fix:
yes do them". On the classification tool: "Yes it should accept only
industry and occupation...". On the numbers in the saved payloads: "Keep".
On the full detail: "Yes, they should keep to 4 digits, if only the 0 is
missing in the beginning, and everything matches then lets keep it to four
digits." On the version: "Yes, the documented version wins!" On the codes
of a period key: "Yes".
The free simulation of B2 found the faults. The `industry_orig` LOGIC said
"otherwise -> missing", the version review line showed on cards where it
does not apply, and the digit-level repair came again for IND and for OCC.
It also found that the two-digit rule cut all 374 occupation codes of the
test survey to 42 groups, although every code is in ISCO-08 at 4 digits,
and that `wave` stayed unresolved, because the payload hid the codes of
QuarterNo.

What you will see: the `industry_orig` card ends its recode table with
"otherwise -> keep the source code". The `int_year`, `int_month`, `survey`
and `icls_v` cards have one review line less, so the `icls_v` card can pass
with no "reviewed". The end line reads "... 0 open, 18 deferred by the
plan" and puts the requests on the next line. A numbers card says "FAIL
168+ (impossible): 1 row". When the fill asks the tool about a column that
the find did not shortlist for industry or occupation, it gets the answer
"<column> is refused: the find did not shortlist it for an industry or
occupation variable". On a copy of the test survey, `occup_isco` keeps its
4-digit codes: "pad_full: pad Occupation to 4 (storage type: number
column), keep every digit" and "version isco_2008 (declared): 374 of 374
codes". `industrycat_isic` keeps the two-digit rule: "pad_two_digit: pad
Brunch to 4 (documented: column label), first two digits + 00". A version
card with a documented version says, for example (an invented case),
"basis: the documentation names isic_4 (a checked column label of IndCode);
the 2 distinct codes do not fully match it", and NOTES flags the full
match of isic_3 and isic_3.1. The first run after B3 builds new payloads
for SUR, IND and OCC, so these agents pay for a new find and fill.

## 2026-10-01: the VAR pages on harmonization-2 match their contracts (hash: 8e37f09)

What changed: 144 VAR pages under `Environment Prepping/GLD Schema` now hold
the text that their contracts were built from. 139 come from commit
b01a198 (branch feat/variable-domain-tools, the reviewed rules of 24
September) and 5 come from commit 3e7c3da (28 September), as
`schema-sources.json` pins them. The contracts and output schemas do not
change.

Why: every contract already embedded the text of these commits, but the
page files on harmonization-2 were the older drafts of August. A reader of a
page saw other rules than the agent. For example, the literacy page did not
say "do not infer literacy from attainment", but the literacy contract did.
The owner said: "yes, merge the v0.2 VAR pages".

What you will see: the page of a variable now says the same as its contract.
All 51 coded contracts name a page whose sha256 equals the page in the tree.

## 2026-10-01: the new constructions (build B2) (hash: ad1e94c)

What changed: code now builds more of the survey, with no model call.

1. **The closed operations.** Six **operations** run in Python and in
   Stata: `date_year` and `date_month` (the year or the month of a Stata
   interview date, for `int_year` and `int_month`), `pad_two_digit` (the
   **two-digit rule**, for `industrycat_isic` and `occup_isco`),
   `concatenate_padded` (the padded join of key parts, for `hhid` and
   `pid`), and `isic_broad_group` and `isco_major_group` (the GLD group of an
   approved detailed code, for `industrycat10` and `occup`). The model only
   picks an operation and fills its fields. The last three are built by
   code only. The policies list the operations of each variable, and the
   generated contracts and output schemas hold them. The date operations
   read the display format of the column from the data, so only a Stata
   daily date (`%td`) or datetime (`%tc`) counts as a date. The ISIC maps
   come from the GLD table of `industrycat10` for each version: the
   division gives the section letter, and the letter gives the group.
   Sections P and Q give 10 in every version with letters. Python and Stata
   give the same rows for each operation on invented data.
2. **The runnable gate.** A model proposal runs when its strategy is one of
   the four that run, or when it picks an operation that is not code-only.
   A proposal with a code-only operation, or a date operation on a column
   that is no Stata date, gets the **unresolved card** with that reason. A
   calculation with an expression, for example `extract_year`, still does
   not run, and its card now says "needs a calculation outside the closed
   operations (build D)". The fill prompt says to use the operation. The
   checker replays each operation on the rows in scope and then the fixed
   lines of the template block, as the executor does.
3. **Code-built results.** Code can write a complete proposal in a normal
   attempt with the origin `code_built` and a one-line basis. Its card says
   "computed by code", gives the basis in NOTES, and has the keys `a`, `k`
   and `c`. `s` is not on the card, and typing it asks again. When the
   assembled data holds a column with the name of the variable, the
   proposal keeps the column as `<name>_src`.
4. **The automatic variables.** Code computes `educat5` and `educat4` from
   the approved `educat7`, `industrycat4` from the approved
   `industrycat10`, and `occup_skill` from the approved `occup`, with the
   blocks of the official template. Two independent forms are compared:
   the template formula, read line by line, and a hand-written map of the
   same template. The card shows the recode table, the counts by code and
   the checker, with the keys `a`, `k` and `c`. A skipped or unresolved
   parent gives the card "waits for educat7" with the key `k` only. The
   records hold codes and counts only. A new result of the parent opens the
   card again. The checks of an automatic variable compare its codes with
   the value labels of its template block, and they no longer show the
   evidence review line, because an automatic variable has no proposal.
5. **The survey constants by code.** `harmonization` ("GLD"),
   `countrycode`, `year`, `survname`, `vermast` and `veralt` come from the
   folder names, read as the assembly do-file reads them, with no model
   call. `year` is the year in which the survey started. They share one
   **group card**: a table of variable, value and basis, and one decision
   for all of them (`a` approve all, `k` skip, `c` code). The checker
   compares each value with the folder name. A folder name that does not
   fit, or a value that the contract does not allow (for example a country
   code outside the ISO list), sends that variable to the SUR fill.
6. **hhid and pid by code.** Code reads the confirmed key of
   `unique-id-findings.json` and the role of each part. `hhid` is the
   household parts and then the period part, each padded on the left with
   zeros to its widest value and joined with "-". `pid` is the same parts
   and then the person line. On the test survey this gives
   DiaryID-QuarterNo and DiaryID-QuarterNo-MemberNo. One group card shows the
   parts, their roles and widths, the household count, the uniqueness of
   `pid` and the blank keys. New checks: `pid` is unique, `hhid` is never
   blank, and the members of one household share one `hhid`. When the key
   is not clear (for example no household part), `hhid` and `pid` get an
   unresolved card that names the problem. The `hhid` contract now says:
   for a file that pools periods, add the period to `hhid`. The row check
   reads a row key that the result replaces (for example an assembled
   `hhid`) from its preserved name `hhid_src`.
7. **The weight card.** The NUMBERS block of `weight` and `weight_q` counts
   the positive, zero, below-0 and blank rows. A weight below 0 fails, and a
   zero weight is a review line. A blank weight is not an error by itself.
   The card gives the sum of the weights for the whole file and for each
   period of a pooled file (the period part of the key), each with its
   ratio to the WDI total population. The benchmark fetch now also gets
   the total population (`SP.POP.TOTL`) in its one WDI request. When
   `benchmarks.json` has no population, the card says so.
8. **The agent table and the counts.** SUR now holds its 14 variables: the
   8 that code builds, then the 6 of the model. The waiting list of build
   B2 is gone. The automatic cards follow their parent cards. The summary
   line counts the 47 agent variables and the 4 automatic variables. The
   plan page says "SUR 6 by model and 8 by code" and "4 automatic
   variables, by code after their parent".
9. **The numbers card.** A number with no value labels (for example `age`,
   `whours`, `int_year` or `wage_no_compen`) gets a new NUMBERS block. A
   number with 12 values or fewer shows one count for each value, as a
   categorical variable does. A longer number shows its counts in the
   bands of the card rules (for example 0-14, 15-24, 25-64 and 65+ for
   `age`), the flagged rows (for example 168 hours or more is impossible,
   112 to 167 is implausible), and then the mean, the median, min, max and
   the SD. `whours` of 168 or more now fails its check, and 112 to below 168
   is a review line. The card of an upper bound (`firmsize_u`,
   `unempldur_u`) also shows the survey's own lower and upper pairs with
   their counts, at most 12 pairs. The `unitwage` card shows the wage
   statistics for each pay period. A text result keeps its old counts.
10. **Industry and occupation.** The fill of the industry and occupation
    agents gets the tool `analyze_gld_classification`, which tests the codes
    of a column against the bundled ISIC and ISCO lists, and the fill prompt
    gets the **two-digit rule** and the order of the width evidence. The
    check that every output code is in the list of the declared version now
    runs; it no longer shows "blocked". Code sets `isic_version` and
    `isco_version` at their card from the approved detailed codes: the
    **full match** (the earlier version when two versions match fully), or
    the declared version. The version card comes right after its partner and
    flags a version that differs from the declared one. Code then derives
    `industrycat10` from the approved `industrycat_isic` and `occup` from the
    approved `occup_isco`, with the approved version and the scope of the
    detailed card. The model's map of a broad column (for example an NSO
    section) is the card only when no detailed code is approved (the
    **broad fallback**); else code compares it with the derived result and
    counts the people in another group. An approved detailed code with a
    skipped version gives "waits for isic_version". ISCO-68 has no
    first-digit rule, so `occup` then gets an unresolved card. The card of
    `industrycat_isic` and `occup_isco` is the **short classification
    card**: the rule in one line, the version with its match share, and only
    the codes that are not in the list. With no evidence for the width, it
    flags the codes whose division depends on the pad direction. The plan
    page says "industry 3 by model and 1 by code".
11. **Four fixes of B1 cards.** The free simulation of B1 found them. The
    type check accepts a numpy integer, so a correct copy of `int_year` or
    `int_month` no longer fails every row. LOGIC shows each fixed line of
    the template block, for example "template line: unitwage is blank where
    wage_no_compen is blank". A note that is cut at two lines ends with
    "...". The prompts name `read_questionnaire_file` only when the request
    offers it.

Why: the owner approved the spec on 2026-09-30: "Yes approve", and "Push
B2 when it verifies, yes". On the operations: "The new constructions are a
closed set of operations that code runs. The model only picks one and
fills its fields" (decision E1). On the dates: "int_year is the interview
year if the interview date is provided". On the industry groups: "yes!
industrycag10 can be derived deterministically form _isic... it should
also use the letters mapped to cat10 correctly... Make sure that p and q
letters are industrycat10 == 10". On the two-digit rule: "take the first
two digit of the industry and occupation code". On the constants: "Yes, I
think that can be done deterministically. Yes, lets have one approval for
all of them" and "year is the survey start date". On the keys: "We already
have the unique keys in harmonization-prep right? Maybe we can utilize
that" and "Yes it should go for now for hhid". On the weight card: "Yes
lets add that population" and "Yes agree with the sum for each period".
On the numbers card: "Yes, move the whole number card to B2." and "min and
max". On the versions: "Yes, a full match of the codes set isic_version"
and "if full match for two version, lets say 100% match for isic3 and isic
3.1, just use the earlier version". On the broad map: "yes! agree only when
detailed is not avialable" and "yes also! the card should show that". On
the short card: "Why do we need to see the codes for industry and
occupation?" and then "Yes".

What you will see: an `int_year` card with the LOGIC line "year of IntDate
(Stata date)", an `industrycat_isic` card with "pad Brunch to 4
(documented: column label), first two digits + 00", and a card computed by
code with no `s` key. (IntDate and Brunch are invented column names.) SUR
starts with the constants card and the keys card, and the `weight` card
ends with the sums and their ratios. The fetch question now reads "Fetch
the benchmark rates and the population for GEO 2024?". The end line no
longer names a list that waits for build B2. A `whours` card shows its
bands and "mean · median · min · max · SD". The `industrycat_isic` card
shows "version isic_4 (declared): 83 of 83 codes" in place of every code,
and the `industrycat10` card says "computed by code" with the line
"compared with Brunch_converted (the model's map): N agree, M give another
group, K not in the map". (The counts are an invented example of the form.)

## 2026-09-30: the run loop (build B1) (hash: 6b5c8e0)

What changed: one command now runs the whole survey.

1. **The scope.** The owner deferred 15 more variables: `panel`, the nine
   second-job variables (`empstat_2`, `ocusec_2`, `industry_orig_2`,
   `industrycat_isic_2`, `industrycat10_2`, `occup_orig_2`,
   `occup_isco_2`, `occup_2`, `whours_2`), the automatic `industrycat4_2`
   and `occup_skill_2`, `t_hours_total`, `t_hours_others` and `njobs`. They
   have no contract and no output schema now, and they stay missing. The
   catalog keeps 73 variables: 51 coded, 4 automatic and 18 deferred. The
   job-count check stays in the code.
2. **The agent table.** `harmonization "<survey folder>"` shows one plan
   page and asks one yes. Then it runs 9 **agents** in order: SUR, DEM, GEO,
   EDU, labor status, main job, industry, occupation and wage. Each agent
   builds its payload, runs one find and one fill, and shows one card per
   variable. The run makes one pass. `a` and `k` move to the next card, and
   a skipped card is not shown again. A rerun reuses every saved step and
   starts at the first card with no decision. A failed find gives the
   variables of that agent an **unresolved card**, and the run goes on.
   `--section <code>` runs one agent. The lstatus-only default and the
   direct command of `lstatus_pilot.py` are gone.
3. **Two waiting lists.** Twelve variables wait for build B2 (the eight SUR
   variables that code builds and the four automatic ones), and `hsize`,
   `nlfreason`, `potential_lf` and `underemployment` wait for build D. They
   get no model call and no card.
4. **The labor-status agent.** Its find comes from the saved lstatus
   questionnaire extract, with no second read of the PDFs. `minlaborage` and
   `icls_v` get one small fill, and the printed labor universe goes into its
   evidence. `lstatus` runs on its own route path between their cards.
5. **Approved results feed later cards.** After `a`, the run keeps the
   approved result column in memory. No row value goes to disk. A later
   payload lists the approvals, so a job proposal can use the scope
   "lstatus = 1"; the runtime fills the pin of the result. The executor and
   the checker of a later card get the approved columns of its **parents**,
   for example `lstatus` for every job variable. The fixed lines of the GLD
   template, for example `replace empstat = . if lstatus != 1`, now run in
   Python too, and Python and Stata give the same rows. When `age` and
   `minlaborage` are approved, the **labor-age rule** runs on `lstatus`
   (missing below the labor age or with a blank age), and the `lstatus`
   approval is complete. A skipped or unresolved parent gives each variable
   that needs it an unresolved card ("waits for lstatus"), with no model
   call. A pair (`firmsize_l` and `firmsize_u`, `unempldur_l` and
   `unempldur_u`, `wage_no_compen` and `unitwage`) is checked on its second
   card. On a rerun, each approval runs again for free; a different result
   gives an unresolved card, and an approval that used an older result of a
   parent is counted as **stale**. The key checks of `wave` get the person
   keys from `unique-id-findings.json`. When the dataset has a raw column
   with the name of an approved variable, for example `age`, a later card
   reads the approved column in its place, as the Stata do-file does after
   the earlier block. This is also true when the proposal of the later card
   declares that variable as a dependency, for example the scope "age is 15
   or more".
6. **The unresolved card.** One short card for every unresolved case, with
   the reason in one LOGIC line and the keys `s` and `k` only. A proposal
   with a construction that cannot run yet keeps its model attempt, and the
   card names the build that runs it, for example "needs a calculation
   (build B2)". An `lstatus` session that ends with no valid proposal gives
   the `lstatus` card the reason "the fill gave no valid proposal", as a
   failed fill does, and the run goes on. A rerun shows the same card and
   starts no new session. A variable whose raw column has its name, for
   example `weight`, gets the same short card, not a local failure card.
7. **Codes and labels.** When a source column has no value labels, the
   recode table shows the label of the code map with its question, for
   example `1 "widowed" (D2) -> 5 (widowed)`. A code that no document
   explains stays missing. A clear column whose codes cannot be read gets
   the flag "A plausible source, but the codes cannot be read".
8. **The plan page** of the whole run shows the 9 agents with their variable
   counts, the two waiting lists and the most requests that the run can
   make (79), computed from the session ceilings.
9. **Small fixes.** A variable that takes a fixed value (for example
   `minlaborage`) may get a find entry with questions and no column. The
   `industry_orig` recode keeps an unmapped code. The two review lines
   "geography codes" and "geography representativeness" are gone. The
   household checks of `relationcs` and `relationharm` wait for build D,
   and their card shows one review line. A test value of the household-fill
   tests is renamed `SENTINEL`, so the secret scan of the readiness suite
   passes.

Why: the owner approved the spec on 2026-09-30: "R1, R2, R3, R4, R6 and R7
"yes"; R8 "sure"; R9 "yes remove it from B1" (the runtime label); R5
"Approve R5" (after "ok perfect, yes thats exactly the solution im looking
for"); D1 to D6 "approve d1-d6"." On the scope: "lets ignore panel for
now", "Lets not code secondary employment for now" and "can we remove
t_hours_total and t_hours-others here and njobs?". On the split: "Yes split
it into B1 and B2". On the waiting variables: "Yes lets just do Option B".
On the geography lines: "Yes, remove that its useless". On the household
checks: "can we move the household checks of relationharm to build D?"

What you will see: one plan page with the rows of the whole run, then the
cards of the 39 agent variables in run order. A job card shows "scope:
approved lstatus = 1" or clears the people who are not employed, and its
checker passes the employed-universe check. The `lstatus` card says "Labor
status approved" after `age` and `minlaborage` are approved; before that it
is an unresolved card that waits for them. The first card of a pair has the
review line "Checked with its pair on the next card." The run ends with one
summary line, for example "TST_2024_LFS: 6 approved, 0 skipped, 33
unresolved, 0 open, 18 deferred, 13 requests, 42,250 tokens", with "(N
stale)" after the approved count when an approval is stale, and two dim
lines that name the waiting variables. The same line ends a pause, a Ctrl-C
and a safe failure. (TST_2024_LFS is the invented survey of the tests, and
its numbers are not a measurement.)

## 2026-09-30: household fill, subnatidsurvey deferred, the universe on every card (hash: f27a5e3)

What changed: three things.

1. `subnatid1` and `urban` are coded at the household level. A proposal of
   either variable can add a **household fill** after its copy or its
   recode. It names the columns that identify the household, for example
   `DiaryID QuarterNo`. A member with no value then takes the one value
   that the other members of the household share. A member's own value
   never changes. A household whose members hold two different values
   fills no member, and the card counts it. The Python executor, the
   checker and the Stata block use the same rule. On the GEO_2024_LFS
   scratch copy, Python and Stata agree on all 70,816 rows, and the fill
   gives a region and a settlement type to the 13,270 people who had none.
2. `subnatidsurvey` is deferred. It has no active schema now, and the GEO
   run proposes `subnatid1` and `urban` only. The catalog keeps 73
   variables: 64 active, 6 automatic and 3 deferred.
3. NUMBERS follows the **universe** on every card, the labor-status card
   too. The first line names the universe and the count of people asked.
   The percentages are shares of the people asked, and they add up to
   100%. "Blank" (for labor status, "No status") is a row inside the
   universe. Below a line, "not asked (outside the universe)" gives the
   people outside the universe, and "of which answered anyway" gives the
   people among them who still have an answer in a source column.

Why: the owner ruled on 2026-09-30, "As for subnatid and urban, you are
right that it should be coded at the household level, so if the same
member dont have it then we should impute it." On `subnatidsurvey`: "I
think we should leave subnatidsurvey missing for now because that requires
looking into the official report to determine how they disaggregated the
results." On the universe: "Yes thats good, that should apply for all",
and "lets also show asked but outside the universe and show it under not
asked." The rule is section 1 of `Codes/harmonization/CARD-RULES.md`.

What you will see: the plan page says "GEO variables: subnatid1, urban."
A card with a fill has one more LOGIC line, "then fill from the household
(DiaryID, QuarterNo): a member with no value takes the household's one
value", and NUMBERS says "filled from the household: 13,270". A household
with two values gives a flagged line with its count. `c` shows the fill as
`bysort` lines. On every card NUMBERS starts with a line such as
"universe: Age >= 15 · 58,978 people asked" and ends with the two "not
asked" lines. A count of people who answered anyway above zero is flagged.
A result saved before this change shows "not counted" there.

## 2026-09-30: the ISIC and ISCO tool pads every code first and has its own code lists (hash: d678729)

What changed: `analyze_gld_classification` (in `Codes/tools`, the tool of
the readiness chat and of wba) now pads every code on the left with zeros
to its **code width** before it tests a format. The call can give the
width as `width` (2 to 6). Without it, the tool uses the length of the
longest code and says the width is "inferred". The formats are `raw`,
`padded`, `two_digit` (the **two-digit rule**), `first4` (width 5 or 6)
and `group_plus_0` (width 3). The old formats `first2`, `first2p`,
`pad4`, `first4` with no pad and `pad3t0` are gone. A new
**pad-direction warning** counts the codes whose **division** depends on
the pad direction, when the codes have mixed lengths and the call gives
no width. The GLD **code lists** `isic_codes.txt` and `isco_codes.txt`
are now in `Codes/tools/resources`, byte-identical to the GLD files. The
tool reads them when the workspace has no list. It never downloads one.
The Stata script of the skill `gld-classification-code-report`
(`code_shape_and_match.do`) now tests the same formats. It takes the
width of each code as `industry_width` and `occupation_width`. It also
loads the survey data again before the ISIC sweep. Before, the ISIC
sweep ran on the code-shape table and wrote an empty file. The readiness
chat and the harmonization prep now say that the tool also sends the
smallest and largest code and at most 20 example codes.

Why: the owner said "Yes the flaw about first2 needs fixes." The old
`first2` took the first two digits with no pad. A code that lost its
leading zero, such as 111 for 0111 (cereals, division 01), became 1100
(beverages, division 11). 1100 is also a valid code, so the match rate
showed 100% and hid the error. On GEO_2024_LFS, 28 of 375 industry codes
and 3 of 374 occupation codes have 3 digits. The owner also said "the
github gld ai agent should have the isic and isco tool along with the isic
and isco txts there so it can be used".

What you will see: the result of `analyze_gld_classification` shows
`width`, `width_source` ("documented" or "inferred"), the formats it
tested, and `pad_direction_warning`. The warning reads "the pad direction
decides the division for N codes (M cases): use the documented width",
with at most 20 example codes. `helper_source` says "bundled" when the
tool read its own list. The version decision stays with a person, and the
1% unmatched flag stays. On GEO_2024_LFS with width 4, `two_digit` matches
all 83 industry divisions in `isic_4` and all 42 occupation groups in
`isco_2008`. The old `first2` also showed 100%, but it put the 28 short
industry codes (6392 cases) and the 3 short occupation codes (238 cases)
in a wrong division.

## 2026-09-30: the GEO section run finds, trims and fills (hash: d13729c)

What changed: `harmonization "<survey folder>" --section GEO` runs the
GEO section after the same plan page and the same yes. The run builds the
GEO payload with its own current pointer, so the labor-status payload
stays. A **find session** reads the questionnaires once and gives a
**shortlist** of columns and questions for each GEO variable. Code trims
the evidence to that shortlist. One **fill session** then proposes
`subnatid1`, `subnatidsurvey` and `urban` in one conversation. The local
executor now runs a proposal of any variable: a retained GLD column, a
direct copy, a recode (also to text such as "1 - Alpha" and to the codes
0 and 1) and a fixed value. Each copy follows the run-time rules of the
Stata block, so Python and Stata give the same rows. A new check fails a
`subnatid1` or `urban` recode that leaves a stored code unmapped. The card
works for any variable. It reads the variable from `proposal.json`.

Why: the owner chose GEO for the first section run and asked to include
the find step and the trim ("Include find + trim"). One session per
section costs less than one session per variable, and the shortlist keeps
the long column list out of the fill.

What you will see: the plan page names the find and the fill sessions and
their request limits. Then one card per GEO variable shows WHAT, SOURCE,
LOGIC (for a recode, a table of each stored code with its label and its
GLD value), NUMBERS, CHECKER and NOTES. The numbers show each code with
its label for `urban`, each region name for a `subnatid1` recode of a
labeled column, and else only the distinct and missing counts. `c` shows
the Stata block in a readable form. A variable with no source gets an
unresolved card that you can skip. `subnatidsurvey` cannot be approved
yet, because no trusted sampling-design record exists. The last line
gives the decisions, the requests and the tokens of the run. The
labor-status run and its card do not change.

## 2026-09-30: the GLD audit and the ISIC skill write isic_3.1 (hash: 4a2bbdb)

What changed: the GLD audit tool (`Codes/tools/gld_audit.py`, the tool
`run_gld_audit` of the readiness chat) now accepts `isic_3.1` and flags
`isic_3_1`. Before, it did the opposite. The skill `gld_isic_industry` and its
script `industrycat10_from_isic.do` now write `isic_3.1`, and the example in
`code_shape_and_match.do` uses `isic_3.1` in place of `isic_31`.

Why: the GLD manual (Survey & ID module) lists `isic_3.1` as the acceptable
value, the Q-check helper list uses it, and 135 of the 144 GLD do-files that
set ISIC 3.1 write it (worldbank/gld main, 2026-09-30). Only the nine MKD
2003 to 2011 do-files write `isic_3_1`. The harmonization pipeline already
used `isic_3.1`. The owner confirmed on 2026-09-30: "make sure to use
isic_3.1".

What you will see: the audit no longer warns about `isic_3.1`, and it warns
"Unexpected isic_version value: isic_3_1" for the underscore form.
## 2026-09-30: the questionnaire chain shows the route logic, and the comparison line keeps its color (hash: b730ae1)

What changed: on the labor-status card, the "questionnaire" table of LOGIC now
shows the questionnaire logic of each route (`questionnaire_when`) as the
model wrote it. It no longer adds the skip rule (`applies_if`) of each
question that the route names. An "all" joins its steps with the arrow in
questionnaire order, as before. An "any" joins its parts with "or". A group
inside another group gets parentheses. A chain gets at most 4 lines on the
card, and a longer chain ends with "...". The whole logic stays in
proposal.json. A logic that the card cannot write in questionnaire terms
still shows "not stated".

The comparison line of NUMBERS now folds the plain text first and colors the
separators after the fold. The other card lines already did this.

Why: the owner asked for "the chain of questions that lead to a conclusion"
and said to start simple. On the GEO simulation of 2026-09-30, the card
followed the skip rules through the whole A module. The 7 chains had 161
lines, and they held contradictions such as "A1 = No -> A1 = Yes or ...".
Route 1 showed "not stated", because its logic has an "any" inside an "all"
inside an "any", which the card could not write. On a styled screen, the
comparison line showed "[2m· [0m" between the group counts. The fold
cleaned the text, and the cleaner changed the escape byte of the dim
separator to a space.

What you will see:

- On the GEO card, the 7 chains have 18 lines. Route 2 reads
  `G1 "Did you try to find any paid job or..." = Yes -> G10 "If it depends
  on you, can you start..." = Yes`. Route 1 shows its logic with
  parentheses and ends with "..." after 4 lines. This was measured on a
  render of the saved GEO attempt, with no model call.
- The comparison line reads "(employed 0 · unemployed 0 · outside 0 ·
  missing 0)" with a dim "·" on a styled screen. A plain screen shows
  "(employed 0, unemployed 0, outside 0, missing 0)", as before.

## 2026-09-30: a rule error names the item and the place to repair (hash: 22a31cf)

What changed: a rule error of a proposal now names the rule, the item and the
exact place to repair. The message names the item by its id, for example the
source id `Age`. It shows an id only when the id is short and holds only
letters, digits, `_`, `.` and `-`. It counts another id, for example "1 more".
It never shows a data value, such as an answer code, or free text that the
model wrote. Before, the message named the rule only. Many rules gave a whole
list as the place, such as `/sources`, and some rules gave no place.

The dependency rule now names both sides. A source of kind `derived_source`
that `dependencies` does not list gets the place of its kind, for example
`/sources/0/kind`. The message gives the two repairs: change its kind to
`raw_answer`, or list it in `dependencies`. A dependency that nothing uses
gets its place in `dependencies`, and the message says to remove it.

The output schema now describes each source kind. `raw_answer` is an
assembled column as the survey file stores it, also when the NSO derived the
values, such as age. `provided_classification` is an NSO classification of the
target variable, such as an employed flag. `derived_source` is a GLD variable
that an earlier approved harmonization step produced.

Why: the owner approved F1 of build 2 on 2026-09-29, "the group 1 -- i think
we need to fix them". A rule error must name the rule, the item and the place
to repair, so that a paid attempt does not end on a fault that the model
cannot find. The GEO simulation of 2026-09-30 ended on the dependency rule.
The model gave the column Age the kind `derived_source`, because the NSO
derives age from the date of birth. The message said only "Proposal
dependencies must be exactly the referenced GLD outputs" at `/dependencies`.
It did not name Age or its kind. The model sent an empty `dependencies` again,
and the attempt ended.

What you will see:

- For the GEO proposal, the repair message now ends "These derived_source ids
  are not in dependencies: Age. A derived_source is a GLD variable that an
  earlier approved harmonization step produced. For each, change its kind to
  raw_answer, or list it in dependencies (ProposalReferenceError at
  proposal:/sources/0/kind)". A repair that sets the kind to `raw_answer`
  passes. This was measured on a scratch replay of the GEO reply.
- Other messages name the item, for example "Unknown evidence reference: e9"
  at `/construction/routes/0/evidence_refs` and `/evidence`.
- The live line can show an id, because it shows the start of the message.
- Every saved payload is stale after this change, because the output schemas
  changed. The next run of a survey builds a new payload and starts a new
  attempt, which is billable.

## 2026-09-29: labor status shows a route table and readable Stata code (hash: 32f83f1)

What changed: NUMBERS on the labor-status card now shows a route table.
Each route has one row with its number, a short name of its result and the
count of people. Then the table has a row for the people outside the
universe, a row for the people that no route fits and, only when there are
some, a row for the people for whom a route could not be decided. The model
now gives each route a short `label` of at most 40 characters, for example
"unemployed, searched". When a route has no label, the table shows the GLD
label of its value.

The saved Stata block is now easy to read when every route can be decided.
It has one comment for the universe, one `gen` for `lstatus`, and for each
route a comment with its label and one `replace` command. A range test has a
`!missing()` guard, because Stata reads a missing value as larger than every
number. A question tests the stored codes of its code map. A long list is
split into several `inlist()` calls. No line is longer than 88 columns. A
proposal with an undecided route keeps the earlier form.

The key `c` shows this code in color: comments dim, commands cyan, functions
bold, and numbers and strings green. A plain screen shows no color. After
the code, the keys show again.

The checker now counts, for each single-choice question that the data
logic uses, the in-scope rows whose stored code is not in the code map and
is not a declared missing code. A count above zero gives one review line.
It never fails the result.

Why: the owner asked on 2026-09-29, "I want to see that route result and
people table in the powershell console, along with the exact do file code
that you had there, maybe nice if its color code like that too". About the
code he said, "Under [c] but after that it should still ask if approve or
spawn agent not end there". The check of build 2 found that a code map can
point a printed answer at a stored code that nobody has. Those people then
fall to a later route, and no check showed it.

What you will see:

- NUMBERS shows the route table, for example "2      unemployed, searched
  4,043". The lines "route rows: ...", "... are outside the labor universe
  ...", "... their answers fit none of the routes" and "... a route could
  not be decided ..." are gone.
- `c` shows the readable code in color and then the keys again.
- A code map fault gives one review line, for example "10 in-scope rows of
  q1 (Q1) hold a stored code that the code map of Q1 does not list."
- The numbers of the executor do not change. On the GEO simulation the
  Stata block gives the executor's result on all 70,816 rows.
- The next run of a survey builds a new payload, because the output schema
  changed.

## 2026-09-29: labor status drops the checks that stopped correct work (hash: b170815)

What changed: the checks of a labor-status proposal are simpler. A check that
ended a paid attempt on correct work is now fixed in its smallest form, or it
is gone. A card line with little value is gone. The executor's numbers
change in one rare case only: a null inside an `in` or `not_in` list of a skip
rule now follows the blank reading.

The code now fills the task identity: the variable, the survey, the assembly
revision, the shared-payload hash and the row unit. The model no longer copies
them, and a repair that changes them gets the correct value back. A rule error
now names the rule and the part of the proposal to repair, for example
"Unknown evidence reference" at `/evidence`. It never names a value that the
model wrote. A dependency without an approved result now asks for a repair and
says what to remove. It no longer ends the attempt.

Three repair rules are gone. The code no longer checks `base_revision`. Two
repair steps may now touch one field, and a `remove` step may carry a value.
The questionnaire citations are no longer checked against the document list.
The stored codes of a code map are no longer checked against the codes that
people chose. The label review request is gone from the output schemas and
from both agent prompts. The labor-status domain keeps only the own-use
treatment, because no code read the other fields. A proposal that uses only
provided variables needs no binding. A null in an `in` or `not_in` list tests a
blank answer, as it does in `eq` and `ne`. This also holds in a skip rule for
a question that was not asked. The Stata block agrees.

The checker now compares every provided classification with the result, also
when the proposal does not list it in `provided_source_ids`. It counts only
questionnaire quotes. Some people have a stored answer although a skip rule
says that they were not asked. Each such question now gives one review line
with the count and the question id. It no longer fails the result, so it starts
no paid revision. When the Stata template cannot write a route, the run
continues with the numbers of the Python executor.

Why: the owner ruled on 2026-09-29, "i'd rather start simple, and add features
than start a complicated build". A check that stopped correct work cost a paid
repair or a new attempt. A card line that repeated another count, or that
printed fixed text, added reading and no information. The owner set the
partial proposals aside: the automatic revision, the "Partial result" flag and
the limitations line did not change.

What you will see:

- A repair message names the rule, for example "failed its authoritative local
  schema or reference checks: Duplicate id (ProposalReferenceError at
  proposal:/sources)".
- The model does not have to copy the task identity into the proposal.
- When the Stata template cannot write a route, NOTES has one line "Stata: The
  Stata template cannot write this proposal (...)". The numbers come from the
  Python executor.
- A stored answer outside a skip rule shows as one review line, for example
  "1 stored answer to HASJOB comes from a person whom its skip rule says was
  not asked."
- CHECKER no longer shows the all-missing flag, "routing incomplete", the
  ambiguous-row and route limits, the supplied-status groups, the route-overlap
  line, the fixed semantic line, the pending labor-age line or the extract-only
  quote line.
- NUMBERS keeps two route lines: "no route fits" and "a route could not be
  decided". The guess that equal counts are the same people is gone. NOTES has
  no compare line, and the line "No reviewed labels" is gone.
- The GEO proposal gives the same numbers (measured on a scratch copy): 27,351
  employed, 4,190 unemployed, 26,005 outside and 13,270 missing. The comparison
  gives 70,816 agree and 0 disagree. Its CHECKER block has 3 review lines, down
  from 6.
- A labor-status result can now pass and show "Ready for your decision".
  Before, the fixed semantic line made every result need review.
- Every saved labor-status payload is stale after this change, because the
  output schemas changed. The next run of a survey builds a new payload,
  starts a new attempt and reads the questionnaire again (billable, at most 3
  requests).

## 2026-09-29: labor status separates the questionnaire logic from the data logic (hash: f3fd1a9)

What changed: each labor-status route now has two logics. The
**questionnaire logic** (`questionnaire_when`) is the printed chain of
questions and answers, also for questions that the data does not hold. The
**data logic** (`when`) is the condition that runs. For each step it uses the
question's own column, then a proxy, then a provided variable, and the route
names each replaced step in `substitutes`.

A question that is missing from the data no longer stops the proposal. Only a
data condition needs a matched binding. A printed skip rule that names a
missing question is kept, and the data logic ignores it. When a data condition
uses a question without a matched binding, the message names the questions and
the routes to repair. A repair may now change any part of the proposal, because
the code checks the complete proposal again after each repair.

In the data logic a blank is now its own value (the blank reading). A test for
a listed answer or a range is false on a blank, and a test that the answer
differs is true. A stored code outside the code map reads as blank. Only an
unresolved condition or an unknown column leaves a route undecided. The
executor, the checker and the Stata block use the same rule.

The checker now compares each provided variable, for example the NSO flag
"Employed", with the result by code in every run. The proposal gives the code
alignment in `preserve_and_compare.code_alignment`. More than 10 disagreements
in any labor-status group fails the check, so the one automatic revision runs.
The revision gets the comparison counts. The contract, the task text and the
agent prompt state these rules.

Why: the owner ruled on 2026-09-29 that the questionnaire logic codes the
variable, and that proxies and provided variables go into the data logic. On
GEO 2024 the old rules stopped the first run on 21 skip rules that name
questions the data does not hold. In the second run a blank answer blocked
every later route. The card showed 27,351 employed, 0 unemployed, 0 outside
and 43,465 missing.

What you will see: with the new rules the same GEO proposal gives 27,351
employed, 4,190 unemployed, 26,005 outside and 13,270 missing (measured on a
scratch copy). The comparison with the three NSO flags gives 70,816 agree and
0 disagree.

- A later route now classifies a person with a blank answer.
- A person with no answers reaches an `always` route.
- People outside the printed age filter now count as outside the labor
  universe (GEO: 11,838 people).
- A stored answer to a bound question after a blank filter question fails
  the question-universe check.
- NUMBERS has one line "compared with ...: N agree, M disagree", with the
  disagreements by group. NOTES no longer says "the agreement is not
  calculated yet".
- The data table names each substitution ("proxy for ...", "provided: ..."),
  and the questionnaire table shows the questionnaire logic.
- MAP compares stored codes such as 1 and "1.0" as one code, and the codes
  legend shows 1, not "1.0".
- The plan page names the questionnaire read and says that the revision runs
  when the checker fails or the proposal is partial.
- Every saved labor-status payload is stale after this change. The next run
  of a survey builds a new payload, starts a new attempt and reads the
  questionnaire again (billable, at most 3 requests).

## 2026-09-29: labor status reads the questionnaire once (hash: cf32588)

What changed: the labor-status run now starts with a short read of the
questionnaire. This read sends the full questionnaire files to the model one
time, with at most 3 requests. The model returns a list of the questions that
labor status needs, with their pages, texts, answer codes, skip rules and
recall periods, and the age filter that the labor module prints. The code
checks the list and saves it once for each payload in
`Work/harmonization/variables/lstatus/questionnaire-extracts/`. The
labor-status agent and its revision then get this list as text, and not the
full files. The agent can still search the questionnaire and read single
pages. If the read gives no valid list, the screen shows one flag line, and the
agent gets the full files as before.

The agent now states the printed age filter of the labor module as the
universe of its proposal. People below that age were not asked the labor
questions. A quote that matches only the list, and not the page text, shows
as a review note on the card. The NUMBERS block now says "N people are
outside the labor universe (not asked the labor questions)".

The run also sends a fixed cache key for each survey and variable to the
gateway, and it records the cached input tokens of each request. If the
gateway refuses the key, the run stops sending it.

Why: the owner has a limited token budget. On GEO 2024, the full
questionnaire costs about 29,000 tokens in each request of the agent: 11,561
tokens of page text (measured) and about 17,600 tokens of page images
(estimated). The list is estimated at 2,000 to 4,000 tokens.

What you will see: a first step "reading the questionnaire" on the live line,
the words "N cached" after the tokens when the gateway reuses a cached prompt,
and a new folder of saved lists.

## 2026-09-29: the codes legend lists every code of a variable (hash: c9a2ad4)

What changed: the "codes used" legend under the LOGIC data table has one block
per source variable in the conditions. The variable name is on its own line.
Under it are all the codes of that variable in the saved profile, with the
dataset label, at most 12. A variable whose codes the privacy gate withheld
shows one line that says why.

Why: the owner wants to see every code of a variable, and not only the codes
that the conditions use.

What you will see: a longer legend, with one blank line between variables.

## 2026-09-29: the labor-status review uses the card keys (hash: fa4e14a)

What changed: the review card of labor status now ends with the keys of the
card that the owner approved on 2026-09-21: `[a] approve`, `[s] spawn agent
(billable)`, `[k] skip` and `[c] show the harmonization code`, then the
prompt `lstatus ▶`. `s` asks "What should the agent change?" and saves that
note for the new attempt. An empty line or any other text asks again and never
approves. `[a]` shows only when the result can be approved. The typed form
`agent: <note>` is gone. The saved decision records stay the same.

The card is also easier to read. LOGIC has two tables of the same routes in
the same order, and a route has the same number in both. The "questionnaire"
table shows the chain of questions and answers that leads to each conclusion,
for example "B1 = No → B2 = Yes" and "employed (1)". The "data" table shows the
same route as a Stata-like condition over the source variables and their stored
codes, the agent's interpretation and the GLD map ("lstatus == 1"). A "codes
used" legend under it gives the label of each stored code in the conditions.
The tables stay within 88 columns. MAP shows only the stored codes that need
attention: a dataset label that clearly differs from the questionnaire answer
("labels differ", a hint that blocks nothing), and a stored code with no
questionnaire option. When no code needs attention, MAP says so in one line.
The full map stays in proposal.json. NUMBERS says what happened to
the people ("12 people got no labor status: their answers fit none of the
routes"). When three counts are equal, one flag says they are probably the
same people and asks you to check UNIVERSE. The revision line says why the
agent revises the proposal.

While the run works, one line shows that it is alive: the step, the current
action, the elapsed time and the tokens. The line is redrawn in place, and a
pipe or `--plain` gets one timestamped line per change. At the card the line
becomes "✓ labor status · proposal checked · N requests · m:ss · N tokens".

A file replace, link, rename or cleanup that Windows refuses is tried again
for 5 seconds. A failed cleanup of a temporary file leaves the file and never
stops the run.

Why: the owner asked for the approved card with a key for the code, and did
not like `agent: <note>`. The route counts were hard to read, and the run
showed nothing while the gateway was slow. On a Windows laptop the run stopped
with "The labor-status run failed safely (PermissionError)" after the agent
revision started. OneDrive or an antivirus held `current.json` for a moment.

What you will see: the new keys and prompt at the review, the clearer LOGIC,
MAP and NUMBERS blocks, the live line during the run, and a named file in the
error when Windows keeps a file locked: "Windows would not let the run replace
current.json. OneDrive or an antivirus may be holding it. Run the same command
again."

## 2026-09-29: the payload never opens a raw input file (hash: 02fae05)

What changed: the payload build reads only the confirmed assembled dataset.
It no longer reopens the raw input files, such as a lookup file merged in the
assembly, to check them against the label workbook. The reviewed labels map
onto the assembled columns through the columns that the workbook records.

Why: a THA run stopped with "A payload source changed or disappeared:
changwad_subnatid2_prev.dta", because the check looked for every raw input in
one Data/Stata folder. The owner ruled that labels are trusted, and yes on the
plan page already fixes the assembled dataset.

What you will see: a moved, missing or changed raw file no longer stops the
run. A column that the workbook does not list gets no reviewed label, and the
other reviewed labels stay.

## 2026-09-29: labor status reads every filed questionnaire, and the review screen is short (hash: add7b12)

What changed: four changes to the labor-status run.

1. The run uses every file in Doc/Questionnaires as the survey's
   questionnaires. It no longer reads the doc-review table, and it no longer
   takes PDFs only. The model gets the PDFs as before. A sheet, a Word file or
   a text file is listed to the model, and the model reads it with one new
   tool. The prompts say that a person filed and accepted these files, so the
   model must not judge again whether a file fits the survey period.
2. The review screen follows the approved card of the earlier console: WHAT,
   SOURCE, UNIVERSE, LOGIC, MAP, NUMBERS, CHECKER and NOTES, then one key row.
   Each fact prints once. The Stata block, the checker details, the evidence
   ids, the label notes of the agent and the paths stay in the saved files.
   Type code to see the Stata block. A finished review prints one line on a
   new run. A resumed run prints one line instead of the step list of the
   plan page.
3. One model answer now lists every schema error with its place. The agent may
   send a second repair when the first repair left fewer errors. A failed
   attempt records a plain reason. When the checker fails or the proposal
   is partial, the agent revises its proposal once. A result that only needs
   review gets no revision. It gets its first
   proposal, the counts and the checker findings, and no respondent value. The
   stop after 3 answers with no progress and the limit of 8 requests stay.
4. The agent can count the rows of 2 to 4 categorical columns together. The
   tool refuses row keys, identifiers, free text and columns with more than 40
   values. A table has at most 200 cells.

Why: a run refused filed questionnaires that a person had accepted, because
they named other quarters. The real first-quarter questionnaire was a sheet,
and the run dropped it with no message. The old review screen printed about 176
lines, with internal details and repeated facts.

What you will see differently: a shorter review screen with one line for each
questionnaire file that the model received. Every payload is built again once,
because the questionnaire list changed. A saved questionnaire-label proposal
must be made again once for the same reason. When the checker flags a result,
the run makes one more billable model request before the review screen.

## 2026-09-29: labor-status routes follow printed skips, and partial constructions reach review (hash: add7b12)

What changed: the labor-status calculation now handles a **skipped question**
correctly. A route that tests only a skipped question no longer stops a later
route. An asked question without an answer still stops the routes, and the row
stays missing. The Python calculation, the checker and the Stata block follow
one rule. One shared test table proves that they agree row by row. A **partial
construction** keeps its supported routes and goes to a person with counts. Both
model prompts now say that a limitation alone does not justify an unresolved
proposal.

Why: a questionnaire often asks about job search only of people who did not
work and were not temporarily absent. For a person routed past the absence
question, the old rule also treated the search question as skipped. An
unemployed person then became outside the labor force, and the checker failed
the correct result. The Stata block also stopped with an error for a route with
"or" and for a long chain of skips.

What you will see differently: the review screen counts the rows with an asked
question and no answer, and the rows where it is not clear if a question was
asked. It also counts the rows that skipped a question, and the rows that a
later route classified after a skip. A partial proposal shows "Partial
construction" and the number of rows that stay missing. The checks list four
review limits: eligible coverage, ambiguous rows, stopped rows at each route,
and supplied-status groups left missing. The Stata block holds one
`gld_asked<n>` temporary variable for each question with a printed skip.

## 2026-09-29: readiness holds possible alternate representations of one dataset (hash: 748c14d)

What changed: readiness now finds files that may be one dataset stored in
different ways. An example is raw category codes in one file and text labels in
another. The data check reports such `.dta` files in `Data/Stata` as a group of
**possible alternate representations**. The group lists the files, the
evidence, the measured differences and the next action, and never a data value.
The conversion step holds back a source that may already be one of those files,
and it names every candidate. A group puts the data check in REVIEW, so
harmonization-prep does not start. The strict comparison of two copies is
unchanged.

Why: one survey delivered a July extract as Stata files with raw codes, with
text labels and with value labels. The strict comparison correctly rejected
each pair. Readiness then converted the raw source into one more `.dta`, and
prep made one file the master and the other two using datasets.

What you will see differently: the data-check screen and `data_check.md` show
a block named "Possible alternate representations of the same dataset". The
conversion step shows a held-back line. To resolve it, choose the
authoritative current dataset. Move the other representations to
`Data/Archive`, then rerun harmonization-readiness. No tool chooses, moves or
deletes a file. A survey without such files gets the same reports as before.

## 2026-09-29: the harmonization command reaches labor-status review (hash: fb45603)

What changed: `harmonization "folder"` now previews the current labor-status
run and continues from the plan-page yes to one current `lstatus` attempt. That
yes is consent for the run, rather than a separate yes before every artifact.
One attempt has one model session, which may make at most eight billable model
requests, may repair the proposal schema once, and stops sooner after three
consecutive no-progress responses. Restricted local Python executes the validated proposal;
the matching Stata block is saved for review and is not run. The terminal then
shows the proposal, preliminary routing distribution and deterministic
findings. `age` and `minlaborage` are not materialized yet, so the current
approval is explicitly routing-only and the labor-age rule remains pending.

The person can approve, skip, or type `agent: <instructions>`. Each `agent:`
decision saves the human text and immediately continues with another billable
attempt under the same run consent. Approve or skip ends the command;
end-of-input at review pauses it with exit 2. An accepted same-payload attempt
resumes without another model call, and a skipped attempt can later be
superseded by approval or a retry. Attempt folders and the artifacts inside
them are create-once. `--plan-only` instead previews the planned labor-status
run, confirms the dataset on yes, and stops without building an `lstatus`
payload or starting its specialist model session.

Why: the proposal, executor, checker and review pieces existed separately, but
the command stopped before a person could see and decide on a calculated
result.

What you will see differently: the ordinary command now reaches a colored
labor-status routing review after one yes. The current front door carries its
in-process dataset confirmation into payload construction, so the assembled
file is fully hashed once in the run. At the initial prompt only, end-of-input
or Ctrl-C says `Nothing ran.`. After a planning-agent conversation, the ending
instead says that labor status did not start and completed planning work was
kept. After yes, an interruption says that completed harmonization work was
kept. No other GLD variable runs and no final harmonization do-file is built.

## 2026-09-28: hold the deterministic result runtime for later integration (hash: 0f4c265)

What changed: a separate, inactive layer can render a validated proposal into
the pinned GLD template, receive results from a caller-owned executor, run
deterministic checks, and prepare an approval identity after an explicit human
decision. It uses the exact output schema embedded in the variable task and the
same four-field approved-dependency identity as the payload workflow. Correct
missing outputs from unresolved multi-question routes now reach review, while a
wrong nonmissing output fails. Numeric classification recodes use Stata's text
form, and questionnaire quote checks normalize harmless PDF extraction changes.

Why: these components were mixed into the proposal-only stack before any product
flow called them. Isolating them makes the code reviewable without claiming that
execution, checking, approval, or survey-loop screens already exist.

What you will see differently: nothing in the current prep or proposal pilot.
All 65 output schemas remain marked `not_connected`. This layer stays held until
an owning review flow supplies the controlled executor and exercises the full
boundary end to end.

## 2026-09-28: preserve accepted proposals and stop stalled model sessions (hash: 7dc4c3d)

What changed: the labor-status pilot now saves a valid proposal as soon as the
model submits it. A separate receipt records whether the rest of the session
finished cleanly. A later network, audit-log, workbook, or keyboard-interrupt
failure keeps the paid proposal on disk and reports the run as failed. A model
that makes no progress stops after three consecutive requests, while a request
that repairs or submits useful work resets that count. The proposal is bound to
the confirmed dataset and the exact shared and variable payload files. The
assembled dataset is fully hashed once per run.

Why: the former session could lose an accepted proposal after a later failure,
could spend up to 24 requests repeating one refused answer, and could reject a
proposal because an unrelated code comment changed.

What you will see differently: `proposal.json` remains available whenever the
model produced a locally valid proposal. `acceptance.json` and the console state
whether later checks completed. Repeated invalid answers stop within three
requests, and edits to unrelated runtime files do not make a saved proposal
stale.

## 2026-09-28: ground missing-label review in the questionnaire (hash: 7dc4c3d)

What changed: harmonization prep can build a separate reviewed-label artifact
from the survey questionnaire, categorical profiles, and the exact workbook
revision. A review table lets a person accept, edit, reject, or defer proposed
variable and category labels. Accepted labels flow into the profile and later
harmonization payload without changing the raw or assembled data. Every
variable proposal may cite relevant questionnaire evidence and report a label
gap for later review; only variables whose coding contract permits question
routing can execute questionnaire conditions.

Why: missing labels previously remained unexplained or risked being guessed
from category order. Other variable agents also lacked the same evidence access
as the labor-status specialist.

What you will see differently: proposed labels identify the questionnaire page,
question, printed response, and stored data code. Locally unverifiable or stale
proposals remain deferred. The approved label file is separate from the
statistical profile and is carried into the trusted payload.

## 2026-09-28: wba "folder" works in any window (hash: 7684ef2)

What changed: the shortcut setup (`Codes/remote/setup_shortcuts.py`)
now also writes `wba.bat` into `%LOCALAPPDATA%\Microsoft\WindowsApps`,
beside `harmonization.bat`. It calls `wba\wba.py` with the full Python
path. `wba\wba.bat` itself now looks for Python the way
`bin\harmonization.bat` does: the py launcher first, then python3, then
python. It returns the exit code of the run.

Why: the owner asked on 2026-09-28 that `wba "directory"` work when he
types it. The old `wba.bat` called a bare python, so it failed on a
machine with no python on PATH. The shortcut setup wrote no wba
launcher.

What you will see differently: run the shortcut setup once. Then open
a new window and type `wba "C:\path\to\folder"`.

## 2026-09-28: the planning agent loads 7 tools and puts the rest on a menu (hash: 7684ef2)

What changed: the planning agent now sends the model 7 tools in full:
read_assembly_plan, read_classification, describe_datasets,
describe_dataset, measure_key, list_problems and read_report. The other
54 tools of the stage are on the **tool menu** at the end of its
prompt. The menu has 7 groups and one short line per tool. Two new
tools serve the menu. describe_tool gives the full definition of one menu tool.
call_tool checks the arguments against that tool's parameters, then
runs it the same way as a direct call. So every check and every typed
yes stays the same. The prep agent and the readiness chat did not
change.

Why: the owner approved the two tiers on 2026-09-28. On the GEO copy,
the first request of the planning agent was 17,080 tokens (o200k_base).
It is now 9,596 tokens: 8,279 for the prompt, 937 for the tools and 380
for the first message.

What you will see differently: the screen is the same. The agent may
call describe_tool before it uses a menu tool. A gated tool still shows
its red box and waits for your typed yes.

## 2026-09-27: bind executable dependencies to approved results (hash: 717eeec)

What changed: proposal schema version 3 adds `dependency_revisions`. Its keys
must match proposal `dependencies` exactly, and each value is a lowercase
64-character SHA-256 fingerprint for the approved upstream result. Proposal
dependencies must also match the GLD outputs actually referenced in conditions or
expressions. The broad relationship lists in contracts and policies are now named
`related_variables` and explicitly marked as documentary. A new
`catalog_scopes()` API returns sorted active, automatic and deferred variable sets
and refuses overlap or a total other than 73. The generated audit now rejects
missing, extra and malformed dependency revisions for every active output schema.

Why: the old contract field mixed semantic consistency relationships with runnable
prerequisites. Some relationships form cycles or point to annual variables outside
this catalog, so treating that field as an execution graph could block valid work
or create false scheduling loops. Proposals also lacked a way to say which reviewed
version of an actual upstream output they used.

What you will see differently: runtime code can read one validated catalog scope,
while a proposal names only the upstream GLD results it really consumes. Changing
an approved upstream result changes its fingerprint, allowing the runtime's
approval-store comparison to refuse the stale dependent proposal. Relationship
guidance remains available to agents and reviewers without controlling execution
order.

## 2026-09-27: audit every variable contract against official GLD sources (hash: d4ef292)

What changed: the catalog now has 65 active contract/output pairs, six true
template-formula derivatives, and two deferred variables. It restores
`subnatidsurvey`, `t_hours_others`, `t_hours_total` and `njobs` as active
survey-specific decisions and gives each a structured review domain. It corrects
the age, country code, survey, interview month and minimum labor age contracts;
defers `isced_version` while `educat_isced` is deferred; and adds generated CSV,
JSON and Markdown audit files. The audit reads the pinned official manual and
template for all 73 variables, records exact template and value labels, and tests
one valid non-unresolved proposal plus rejected unsupported cases for every active
schema. Metadata override annotations now appear only on variables that need them.

Why: four blank template placeholders were incorrectly called automatic, several
literal domains did not enforce official rules, and the catalog had no reproducible
proof that every manual heading, template block and active output schema had been
checked. The hours sources also disagree about their reference period, and the
runtime adapter cannot execute every operation that the schemas can describe.

What you will see differently: the restored variables must state geographic design
or job/reference-period decisions before review. Ages may be fractional below five
and range through 120. Country codes use current ISO alpha-3 values plus `XKX`.
The audit marks adapter gaps for review, keeps semantic labels separate from exact
template display labels, and fails if official source bytes or generated results
drift from their pinned versions.

## 2026-09-27: preserve industry zero and choose detailed classifications first (hash: 8d3b67d)

What changed: `industry_orig` and `industry_orig_2` now require an explicit
decision for zero. Zero is preserved unless cited source documentation identifies
it as missing, and an original-industry recode carries every other nonmissing source
value through instead of letting it fall through to missing. ISIC and ISCO proposals
now list their candidate sources and must select the most detailed supported one
before using a broader fallback. Every skipped higher level needs a cited review.
`educat_isced` is deferred, so the active catalog now contains 62 variables and
eight questionnaire-bearing outputs.

Why: the previous schema allowed zero to be silently declared or recoded as
missing, and it could not reject a section letter or two-digit code when a usable
more detailed classification had also been declared. `educat_isced` does not need
to be constructed in the current workflow.

What you will see differently: original industry zero remains visible unless its
missing-code meaning is documented. Classification proposals show which detailed
and broad sources were considered and why a fallback was selected. Rebuilding the
catalog removes the deferred `educat_isced` contract and output schema while
retaining its historical construction evidence.

## 2026-09-27: every variable can cite an unexpected questionnaire fact (hash: 7af9ce3)

What changed: all 63 outputs again allow a lightweight questionnaire evidence
record with its document reference, page and quote. The full question list,
response bindings and question-based routing remain confined to the nine
variables named in the preceding change. A test records how a questionnaire
fact outside the contract makes a proposal partial with a limitation.

Why: a contract can miss a survey-specific exception. Preventing the other 54
variables from citing that exception would hide useful evidence. Reintroducing
full questionnaire routing everywhere would bring back the payload we removed.

What you will see differently: an age or demographic proposal may cite one
questionnaire passage without carrying a `questions` or `bindings` section. If
the passage exposes a rule the contract cannot express, the proposal stops as
partial or unresolved, records the limitation, and waits for a reviewed contract
change rather than bypassing the contract.

## 2026-09-27: questionnaire detail appears only where it changes coding (hash: 665ff90)

What changed: the output schemas include questions, response bindings and
question-based conditions only for labor status, the six priority education
variables, wage and wage unit. The other 54 schemas reject those fields and no
longer list questionnaire evidence as an allowed evidence type.

Why: questionnaire wording and routing are essential for these nine variables.
Repeating the same empty questionnaire structure across every other variable
adds payload and suggests work that the agent does not need to perform.

What you will see differently: `lstatus`, `ed_mod_age`, `school`, `literacy`,
`educat7`, `educat_orig`, `educat_isced`, `wage_no_compen` and `unitwage` keep
their questionnaire sections. Outputs such as age, sex, geography, identifiers,
industry and occupation now start directly from their assembled sources and
other permitted evidence.

## 2026-09-27: variable proposals use assembled column names (hash: ff917e1)

What changed: version 2 of every variable output schema now starts from the
approved assembled dataset. A source names the exact assembled column and keeps
only its role and missing codes. The old repeated dataset name, raw variable
name and execution-variable alias are gone. Every proposal records the approved
assembly manifest and assembled dataset with their sha256 values, and the
dataset record also includes its size. The validator can check direct source
names against the approved assembly's column inventory.

Why: the old `src_*` names belonged to a frozen GEO trial that imported and
assembled raw files inside its generated do-file. Once prep has approved and
saved one assembled dataset, another hand-written rename layer adds ambiguity
without adding evidence. Raw-file provenance already belongs in the assembly
manifest.

What you will see differently: proposals use names such as `Sex` or `q1`
directly in `sources`, bindings and construction rules. A stale assembly hash,
an old version-1 source record, or a source missing from the supplied assembly
inventory is refused. The frozen GEO benchmark remains unchanged as its
historical audit record.

## 2026-09-26: the plan page opens the planning agent and saves the dataset (hash: 1fb7571)

What changed: any answer other than yes on the plan page now opens the
planning agent. It is the prep agent's program with the new stage
"plan". It has the prep tools and the prep prompt, with a short note
on its role. The separate plan agent and its plan choices are gone. A
yes now saves the assembled dataset of the page in
`Work/harmonization/plan.json`, with its size and its sha256.
`plan_choices.confirmed_dataset` gives that path back only while the
file is the same.

Why: the owner ruled on 2026-09-26 that the harmonization uses only
the dataset that the page shows. He also ruled that the agent is the
prep agent, with the role of harmonization planning.

What you will see differently: after a typed answer, the two lines of
prep come, then the planning agent opens with your question. Type exit
or press Ctrl-C to go back to the page. A yes with no assembled
dataset prints one line and exits 1. The chat has a new option,
`--ask TEXT`, for its first question.

## 2026-09-26: the plan page drops two sections (hash: 3b4988c)

What changed: the plan page no longer shows "what leaves this machine"
and "what needs you". Every line of the two sections is gone, in every
state and in the plain form. The code that built only these sections
is gone too. The page adds no new line.

Why: the owner asked for a short page on 2026-09-26.

What you will see differently: "the assembled dataset" now comes
directly after the task count. For GEO the page is 13 lines shorter.
The question and the answers work as before.

## 2026-09-26: the plan page shows no questionnaire encoding (hash: 168365b)

What changed: the owner stopped the questionnaire encoding. The run will
have 8 agents, and each agent gets the full questionnaire. The plan page
is now the page of c104cea without the encode row. It keeps the
assembled dataset section and the owner's question.

1. The row "encode the questionnaires" is gone, so the rows after it
   are now rows 2 and 3. The lines that existed only for the encoding
   are gone too. These are the doc-review line under the row, the
   questionnaire calls in the task count and the token sentence. The
   line "You answer yes or no for each questionnaire" is gone as well.
   The page adds no new line. For GEO the task count goes from 199 to
   192 tasks.
2. The plan agent has five tools now. The tool that skipped a
   questionnaire is gone. The page facts that the model gets hold no
   questionnaire list and no encode work. For GEO the page facts are
   318 tokens. The first message with a short question is 340 tokens.
3. The plan choices in `plan.json` hold no questionnaire skip now. A
   file from milestone 1 that still holds one loads with no error. The
   page and the agent ignore that skip. The next saved change leaves it
   out of the file.
4. `bin/harmonization.bat` now returns the exit code of the run.
   Before, it returned 0 after an error. The reason: cmd.exe read the
   exit code when it read the whole `if` block, before the run. The
   launcher that the shortcut setup writes does not have this fault. A
   test now checks the text of both launchers.
5. When the answer comes from a pipe, the question line now ends after
   the answer. So the next text starts on a new line. The line about a
   missing WB_TEAM_NAME is shorter, so it fits in 99 columns in the
   plain form.
6. The tests now fail at once when a yes does not end the command, and
   when a yes starts a process. Before, such a fault could make a test
   hang.
7. The encoder code in `Codes/questionnaire_index` stays in the
   repository. The page does not run it.

Why: the owner ruled on 2026-09-26 that the run encodes no
questionnaire. The questionnaire will show in a later confirmation of
the general payload, and not on this page. Items 4 to 6 fix known
faults of milestone 1.

What you will see differently: "what runs, in order" has three rows.
The page shows no questionnaire encoding, no page count and no token
estimate for questionnaires. The agent cannot skip a questionnaire. On
Windows, a failed run through `harmonization.bat` now returns its
error code.

## 2026-09-26: harmonization shows its plan page again (milestone 1) (hash: 0bac65f)

What changed: the command `harmonization "folder"` exists again on the
harmonization-2 branch. It shows the plan page that the harmonization
branch showed before the coding started. It asks one question. Nothing
runs after the answer.

1. The page has the same words, layout, colors and plain form as
   before. It shows the box, "what runs, in order", "what leaves this
   machine", "what needs you" and the task count. The facts come from
   the survey folder and the GLD Schema pages. They are the data
   preparation, the questionnaires with their encode state, and the
   doc-review list. They also include the saved benchmark rates and
   the sections with their variable counts.
2. A questionnaire that an earlier run encoded shows as done, so THA
   shows no billable encode.
3. A new section, "the assembled dataset", comes just before the
   question. It names the dataset that prep assembled. It shows the
   full path, the rows, the columns and the level. It also shows the
   master, each merged or appended dataset, and the date. It reads
   only the records of prep and never a data value. Without an
   assembled dataset, it says that part 1 prepares the data first.
4. The question is in the owner's words: "Type yes to start <survey>,
   any other responses spawns an agent. " Yes ends the command, and
   nothing runs. An empty line asks again and calls no model. Other
   text goes to the **plan agent**, and then the page shows again. The
   end of input and Ctrl-C print "Nothing ran.". Only Ctrl-C leaves the
   page while you still want to type.
5. The launchers `bin/harmonization` and `bin/harmonization.bat` are
   back. The shortcut setup writes `harmonization.bat` again. The
   mailbox commands `harmonization` and `harmonization-diagnose` stay
   removed.
6. The plan agent answers questions about the page, and it changes the
   plan when you ask. It is one model session on the World Bank
   gateway, and it is billable. It lasts while the page is open, so a
   follow-up question keeps the context. It cannot start the run. The
   code checks each change and refuses an unknown questionnaire,
   section or file with a plain reason. The agent can do six things:
   - It includes or skips a questionnaire for encoding.
   - It includes or skips a GLD section.
   - It turns the WDI and ILOSTAT benchmark fetch on or off.
   - It uses another .dta file inside the survey folder as the
     assembled dataset.
   - It goes back to the assembled dataset of prep.
   - It lists the variables of a section from the GLD Schema pages.
7. The **plan choices** live in one file,
   `Work/harmonization/plan.json`. The page reads the file each time it
   shows. A skipped questionnaire, a skipped section, the benchmark
   fetch off and a dataset that you chose show in their place on the
   page. Without the file the page is the same as before. A damaged
   file stops the page with one sentence that names the file.
8. Each questionnaire has its own key in plan.json. The key is the
   slug of the file name, for example `lfs-refusal-sheet`. Two files
   with one slug each get a short suffix from the file name. A name
   with no ASCII letter or digit gets a key that starts with `q-`.
9. The agent keeps the rules of the losses of 2026-09-25:
   - It stops a turn after 3 refused tool calls in a row. A call that
     the code refuses counts. A repeated call and a call with
     malformed arguments count too.
   - The same call a second time in one turn does not run again. This
     is also true after a saved change, so a model that turns one
     choice on and off stops.
   - A reply that is cut off or empty prints one line. The model is
     called again only when you type again.
   - Without a connection (no WB_TEAM_NAME, a refused sign-in, a
     gateway error) it prints one line and asks again.
   - The gateway can lose the chain of the session. The one retry
     then sends the page facts again with your typed text.
   - The token line shows the gateway's own numbers. It shows no line
     when the gateway gives none.
   - A green line shows only a change that plan.json holds.
   - The model gets the page facts: names, counts, states and paths.
     It never gets a data row, a data value or a value label.
   - No saved file holds your typed text, the model's text or a data
     value.
   - For GEO the page facts are 440 tokens. The first message with a
     short question is 462 tokens.
10. A .dta file with a label that ends in a cut UTF-8 character now
    shows its rows and columns. The code reads the header again with
    the latin1 encoding and keeps only the two counts. Two GEO files
    had this problem. One of them is the assembled dataset of prep.

Why: the owner set this page as the first milestone of harmonization-2
on 2026-09-26. He ruled the same day that any answer other than yes
goes to an agent. The agent answers questions and changes the plan when
he asks. He also ruled that only Ctrl-C leaves the page, and that
nothing runs after yes.

What you will see differently: `harmonization "folder"` shows the plan
page and asks the question. The page leaves out the parts that came
from the removed code. These are the source lists, the cards, the
resume plan, and the checks of the model connection, Stata and
readiness before the plan.

After a typed question or request, the line "The agent is working..."
shows. Then the reply of the agent shows
under the rule "agent", with a dim line for the tokens of the reply.
One green line shows for each change that the agent saved. Then the
page shows again with the change in its place.

## 2026-09-25: harmonization-2 removes the harmonization pipeline to restart its design (hash: cf42b17)

What changed: the branch harmonization-2 removes the harmonization
pipeline, so that its design can start again from a clean base. It
keeps every prep fix made since 2026-09-20.

What stays:

1. The readiness check (`harmonization-readiness`) and the readiness
   chat, as they were.
2. The data preparation (`harmonization-prep`) and its prep agent. The
   screen modules that prep uses (`progress.py`, `child_screen.py` and
   `theme.py`) moved from `Codes/harmonization` to `Codes/readiness`.
3. The questionnaire encoder. It moved to
   `Codes/questionnaire_index/question_index.py`. It still writes into
   `Work/harmonization/question_index`, so a questionnaire that an
   earlier run encoded (for example THA) stays valid and is not paid
   for again.
4. The benchmark fetch from WDI and ILOSTAT. It moved to
   `Codes/benchmarks/benchmarks.py`, and the cache stays at
   `Work/harmonization/benchmarks.json`. Without a saved survey
   context, the fetch now takes the country and the year from the
   folder name.
5. The mailbox commands for readiness, prep, the survey board and the
   setup of this machine.

What is gone:

1. The `harmonization "folder"` command, its autopilot, its run screens,
   and the launchers `bin/harmonization` and `bin/harmonization.bat`.
2. The source search (the section agent), the variable agent, the
   variable cards and their review, the execution engine, the Stata
   fidelity check, the email draft, the simulator, the request log and
   the template builder, with their tests, prompts and schemas.
3. The card parts of the benchmark code (the benchmark block on a card
   and its sweep) and the billable extraction of rates from the survey
   report.
4. The mailbox commands `harmonization` and `harmonization-diagnose`.
   The watcher now refuses them as unknown commands, and the shortcut
   setup writes no launcher for them.

Why: the owner wants to restart the full harmonization process from a
clean base.

What you will see differently: the `harmonization` command no longer
exists. With `GLD_PILOT=1`, the run line of prep counts only the data
preparation, the questionnaire calls and the benchmark fetch. The
design notes in `Environment Prepping` stay as history and say at the
top that the code was removed.

## 2026-09-25: New run screens for harmonization (hash: 00260c5)

What changed: the `harmonization "folder"` run has new screens.

1. Before the run, a plan box lists the four parts of the run: prepare
   the data, the questionnaires, find the sources, and code the
   sections. The billable steps are marked in yellow. One typed yes
   starts the run.
2. During the run, a progress line shows the percent of all tasks,
   the variable that the run codes now, the elapsed time and the
   elapsed tokens. The token count comes from the request log only. A
   run with no request-log record shows no token count.
3. After each section, the run stops and shows the counts, the Stata
   check, the benchmarks and the cost. Press Enter to go on, or q to
   stop. The next run starts where this one stopped.
4. A stop shows the reason in plain words, the command that resumes
   the run, and the command that runs the step by hand.
5. The plain form (GLD_PLAIN, --plain, or output to a pipe) prints the
   same words with no color, no box and no live lines.

Why: the owner found the old screens hard to follow. They had too much
text, no color and no white space, and they did not show what the run
was doing or how far it was.

What you will see: color, white space, a progress percent and a stop
after each section. The rulings of the owner apply: the percent counts
all tasks, a stop uses Enter, the run shows elapsed time and tokens,
and the billable box is yellow.

## 2026-09-25: Stale cards, plain stop reasons and one label workbook (hash: 00260c5)

What changed:

1. A JSON input that is saved again with the same content no longer
   makes a card or a source list out of date. The run compares the
   content of a JSON file, for example a source list or a questionnaire
   index. A new indent or a new key order is the same content. A binary
   file, for example a .dta file, still compares by its bytes. A card
   that was coded before this change keeps its old record, so for such
   a card only the same bytes count.
2. When the content really changed, the run codes the stale cards
   again, and each run makes progress. Before, the coding of one stale
   card stopped because another stale card was in its input, and every
   run printed the same stop. Now a stale card is left out of the input
   of the other cards until the run codes it again. Its approved
   revision stays in the history.
3. A variable step that stops before its first model call writes no
   revision. An approved card stays the current card. Before, each such
   stop replaced one approved card with a failed one.
4. A source list that changed outside the run (a hand edit) stops the
   run before the plan. The block names the file and says what to do:
   move the file out of Work/harmonization, then run again. The new
   search is billable.
5. A source search that saved its source list is a finished search,
   even when the check of weight and lstatus after it fails. The run
   goes on with the next section and checks weight and lstatus after
   the last search. The run never says "saved nothing" for a list it
   saved. The run also checks weight and lstatus again when a source
   list changed after the last check.
6. The stop reasons are plain sentences with an action. The variable
   step and the source search write them to the stop file, so the
   autopilot prints them. The internal reason texts stay off the
   screen.
7. The label workbook: the run reads only the one file that
   harmonization-prep writes,
   Work/harmonization-prep/varprofile/output/<stub>_harmonizer_workbook.xlsx.
   It does not search the folders, so an old workbook in
   Work/harmonization-readiness is ignored. When the workbook cannot be
   read, the stop names the file and the action. A workbook that is
   open in Excel gets: "The label workbook <name> could not be read. It
   may be open in Excel. Close it, then run the same command again."
   The remote profile check reads the prep folder too.
8. A source search that refuses before it starts, for example because
   the label workbook is open in Excel, keeps the saved source list.
   Before, it retired the list, and each later run stopped at the check
   of weight and lstatus. A source list whose last search failed is
   searched again, and the run never says "found in an earlier run" for
   it. The failed attempt stays in the history.
9. A variable step that stops before its first model call and keeps
   its card says "The step of <variable> stopped before it called the
   model. The saved card stays." instead of "<variable> has no card".
   Each line of a stop fits 99 columns: a long sentence breaks between
   its sentences, then at a space. The review total no longer counts an
   approved card that the run codes again, so it agrees with the run
   line. The line "The run checks weight and lstatus after the last
   source search." prints one time in a run. The paths in the stop
   sentences use the separator of the machine.
10. A source list with no record of its search (a list from before
    2026-09-22, or a list in a copied Work folder) is searched again.
    The plan says so before the yes: "The run has no record of the
    search that saved this source list." Before, the run used such a
    list, and every run stopped at the check of weight and lstatus. A
    list with a record is used as before, with no new search. The
    reason "the current candidates result for DEM is absent" now reads
    "The source list of demography has no finished search." with the
    action. After the template line, a dim line says how many of the
    template cards must be coded again. The source line and the
    question of the Stata check fit 99 columns.
11. Small screen fixes: a blank line before the start line of the Stata
   check, "a second after a failure" moves to its own line in the plan,
   the reason of a stale section prints on its own line, the NUMBERS
   line of a card rounds the min and the max (the card file keeps the
   full numbers), and fidelity.py accepts the section name ("survey")
   as well as the code ("SUR").

Why: the last check of the run screens found that a re-saved file sent
the run into a loop that never recoded, that each loop retired an
approved card, that a saved source list was reported as "saved
nothing", and that internal words reached the screen. On the laptop,
a label workbook that was open in Excel, or an old workbook in the
readiness folder, stopped the source search with no useful reason.

What you will see: fewer cards marked for coding again, a stop before
the plan when a source list was edited by hand, plain stop sentences
that say what to do, and no stop from a leftover workbook.

## 2026-09-25: The diagnosis shows the token totals of an old failure (hash: 4ec32bc)

What changed: the harmonization diagnosis now prints the spend line of
each failed section attempt: the requests, the input tokens and the
output tokens that its failure record keeps. Only whole numbers leave
the record.

Why: the owner's THA failure was written before the request log
existed, so the diagnosis showed no per-request records. The totals
still tell the causes apart. Many requests with no work point to
replies cut off at the output limit, and a few requests point to text
replies.

What you will see: a line such as "spend: 48 requests, 1,250,000
input tokens, 196,608 output tokens" under a failed attempt.

## 2026-09-25: The autopilot codes variables after the critical gate (hash: 1f5f821)

What changed: the autopilot runs the section work in a new order. First
it runs the candidates of every section, in the section order. It skips
a section whose candidates file exists. Then it checks the critical
gate. When the gate file is not clear or resolved, the autopilot runs
the gate step, `section_agent.py <survey> critical --gld-schema
<schema>`. The gate step asks its own questions and gets no consent
flag. Then the sections run one at a time: the variables, the Stata
fidelity run, the benchmark sweep and the review.

After each section review, the autopilot reads the cards again. If a
card still waits for review, the run stops cleanly with "the review of
<section> is not finished; run the same command to continue." After a
finished review, the autopilot asks the section stop question:
"<Section> is done: <n> approved, <k> skipped. Continue to <next
section>? yes or no: ". A no stops the run cleanly. The last section
prints the end summary. A headless run never asks.

The autopilot also has an outage stop. When two variables in a row both
fail their rerun, the run stops with "two variables in a row failed
twice. This often means the connection to the gateway is down. Check the
internet, then run the same command to resume." The row runs across the
sections. Any step that exits 0 ends the row. If only one variable fails
twice, the run still moves on.

Why: variable coding refuses until the candidates of SUR and LAB
assessed both weight and lstatus. The old autopilot coded the SUR
variables right after the SUR candidates. So every variable of SUR, GEO,
DEM, EDU and TRN failed with "weight and lstatus must both be assessed
before variable coding". The review exits 0 also when the person stops
in the middle of a section, so the old autopilot then started the next
section's paid work.

What you will see: the plan says that the candidates of every section
run first, then the critical gate for weight and lstatus. If the gate is
not clear, the gate step runs once, before the first variable. If the
gate stays unclear, the run stops and prints the gate command. After
each section, you answer one yes or no question.

## 2026-09-25: Cut-off replies, partial submissions and the request log (hash: 37b6ce8)

What changed: this entry has five parts.

1. The runner of the section agent and the variable agent now reports
   each model request to the session. A reply that stops at the output
   limit makes a **cut-off turn**, and the session does not count it
   as silence. The cut-off call still does not run. Its answer now
   says: "your reply was cut off at the output limit before this call
   finished; submit fewer entries per call". The next turn opens with
   a note that says the same. The prep chat does not use this report,
   and it sends exactly what it sent before.
2. The sessions keep two guards, and each reason says what happened.
   Three cut-off turns end a session. When the three come one after
   another, the reason is "the model's replies were cut off at the
   output limit three times in a row". When an idle turn comes between
   them, the reason ends with "with no tool call run between them" in
   place of "in a row". Malformed call arguments count as a cut-off
   turn too, and the reason names them. Two idle turns end a session
   with "the model replied with text and no tool call twice" or "the
   gateway returned an empty reply twice". A tool call that runs
   resets both guards. The repeat guard does not change.
3. The next-turn note follows the last turn. After an idle turn, the
   note tells the model to call a tool now and to submit what is
   ready. After a cut-off turn, the note tells it to submit fewer
   entries per call. After a turn that ran a tool call, the next turn
   has no note. The one exception is a turn whose last reply was cut
   off, which gets the cut-off note.
4. The section candidates allow a **partial submission**. The model
   may submit the targets in parts, for example 5 entries per call.
   Code checks every entry of every part. It refuses a key that is not
   a target, and a target that an earlier part already accepted. The
   published candidates file is the same as the file of a one-call
   submission, and code checks it as a whole, as before. The prompt,
   the tool text and the turn text say this. The wording "Submit every
   listed target in one call" is gone. After the first turn, the turn
   text names only the targets that remain.
5. The sessions write the **request log**: one line per model request,
   in `Work/harmonization/request-log/<day>.jsonl`, and one line when a
   session ends. A line holds names, counts, statuses and token
   numbers. It never holds the model's text or a tool call's
   arguments. The failure record of a failed section attempt
   (`failure.json`) and the failed card of a variable now hold the
   last 5 request records as `last_requests`. A new free mailbox
   command, `harmonization-diagnose`, prints the chain status and
   every failed section attempt with its last requests. It also prints
   the reason of every failed variable card and the last 40 request-log
   lines. It only reads, and it needs no consent. On the laptop,
   `python3 Codes/harmonization/request_log.py <survey> --diagnose`
   prints the same.

Why: the owner's real run of THA_2003_LFS-Q1 stopped at the SUR
candidates (23 targets) with "the section agent stopped calling
tools". A test with the real runner and a fake gateway showed one cause
that gives this result. When every submit reply is cut off, the old
session sent 48 requests, ran 0 tool calls, and then called the turns
silent. The model was told "make it again", and nothing told it to
submit less. The cause on the laptop is not proven. The request log
and the diagnosis will show it on the next run.

What you will see: a model that runs into the output limit gets
advice and can submit in parts. A session that still fails names the
real cause. After a failed run, request `harmonization-diagnose` and
read the console. A section whose candidates succeeded before this
change shows as stale, because the candidates prompt changed. Run that
section's candidates again. That run is billable.

---

## 2026-09-25: No hidden budgets in the agent sessions

What changed: the section agent and the variable agent lose every
count cap. The section agent had caps of 8 tool calls per turn, 24
tool calls per audit, 6 page reads and 8 GLD page reads. The variable
agent had caps of 12 model requests, 6 turns, 300 seconds and 8 tool
calls per turn. It also had a cap for each tool: 6 block tries, 4
cross tables, 3 question or page reads, 4 searches and 2 manual reads.
All of these caps are gone, and so are the tool texts that told the
model about them.

The variable agent's consent no longer shows a "Budget: at most" line.
It now says that the session has no request, turn or time budget. The
section agent's consents already say this. A search still shows at
most 10 rows, and a coding fault still bounces back only once.

A new rule, the **repeat guard**, ends a stuck session. The same call
a second time gets the earlier answer at no new cost. The same call a
third time ends the session with the reason "the agent repeated the
same call three times: <tool name>". Two turns with no tool call still
end a silent session.

Why: on the owner's laptop, the real run of THA_2003_LFS-Q1 stopped
with "the tool calls per turn budget of 8 is spent". It stopped in the
SUR candidates session, which has 23 targets, 63 variables and 179
question entries. The model did normal work: it read more than 8 GLD
target pages in one turn. The owner ruled on 2026-09-23 that a session
has no budget. A count cap that normal work reaches is a budget, even
when the code calls it a stuck-agent guard.

What you will see: a section or a variable that needs many reads
finishes. A model that asks the same thing three times stops with a
reason that names the tool. The tests that checked the old caps now
check the repeat guard. A new test reads 30 GLD target pages in one
turn and then submits. (hash: 685bacf)

---

## 2026-09-25: Harmonization runs through the mailbox (hash: fa6e254)

What changed: "harmonization" joins the mailbox commands. You request
from the chat machine with request_run.py, the laptop runs the whole
chain headless, and the cards wait for review. The front door gains
--headless and --consent-recorded. In a headless run the plan prints,
no question is asked, and the per-section review is skipped: each
section reports how many cards wait, and the closing lines print the
exact review command for the laptop. Billable steps run only when the
request recorded --allow-billable harmonization. Without that consent
the free steps run, and the run stops before the first billable step
with a clean exit. The watcher also copies the chain-status screen
into the result folder as status.txt.

Why: the owner wants to request from anywhere, let the laptop drive
the chain, and review the cards himself. A requested run has no
keyboard, so the request file must carry the consents, and the review
keys stay a person's act.

What you will see: request from the chat machine, the laptop runs,
the cards wait for review. The result folder holds the console output
and status.txt, which shows where the chain stands.

---

## 2026-09-25: One question per questionnaire, and a plain result line

What changed: when a survey has several questionnaires, the pilot asks
for each one: Encode questionnaire 1 of 3, "<file name>"? yes or no.
A no skips that document for this run, and the next run asks again.
A headless run from the mailbox encodes every questionnaire under the
request's recorded consent. The result line now counts questions and
unsure questions, and a second line says: The questionnaire json can
be found here: <path>.

Why: the owner wants to choose per questionnaire (a refusal sheet
needs no encoding), and the old result line read as machine output.

What you will see: one question per questionnaire, then two plain
result lines. (hash: 210898b)

## 2026-09-25: A shorter encoder screen with a start line

What changed: the encoder's screen drops the lines on how the model
reads the pages and on the repair calls. The output line now names
the real file. The developer line "--encode was given, and that is
the consent" is gone, and a cyan line says the encoding starts now
and on which questionnaire.

Why: the owner read the screen and found it too long, with no sign
of what runs.

What you will see: Now running questionnaire text encoding for
"<file name>"... (hash: 852390a)

## 2026-09-25: Every child command runs on the same Python

What changed: the front door and the pilot built their child
commands with a bare python3. Windows has no python3; a store decoy
answers "Python was not found" instead, and the owner's first laptop
run stopped there. Every built command now names the interpreter
that runs the parent, full path and all.

Why: the child must run where the parent runs, on every platform.

What you will see: the printed next commands show the full Python
path, and they run on Windows. (hash: 337b981)

## 2026-09-25: The Windows launcher finds Python by itself

What changed: bin/harmonization.bat called a bare python, and a
machine without python on PATH answered "Python was not found". The
launcher now tries the py launcher, then python3, then python. The
launcher setup_shortcuts installs into WindowsApps was already
correct, because it embeds the full interpreter path.

Why: the owner's laptop keeps Python at a custom path and hit the
error on the first try.

What you will see: the command works from either launcher.
(hash: 11bc502)

## 2026-09-25: The one-word command works on Windows

What changed: bin/harmonization.bat joins the Mac and Linux
launcher. It calls the same front door and passes the arguments and
the exit code through.

Why: the owner runs the surveys on a Windows laptop and wants to
type harmonization with the folder path.

What you will see: add the repository's bin folder to PATH once
(System Properties, Environment Variables, Path, add the bin
folder), open a new terminal, then type: harmonization
"C:\path\to\survey". (hash: 03cb6c3)

## 2026-09-25: The pilot runs the free context steps and offers the fetch

What changed: the pilot now runs survey_context.py and
crosswalk_inventory.py itself when their files are missing, because
the candidates step refuses without them, and the GEO 2024 run
needed a person to run both by hand. The benchmark fetch gained a
command line (benchmarks.py with the survey folder; the country and
the year come from the saved survey context), and the pilot runs it
once, after the encoders, when no cache exists. The fetch stays
optional: a failure warns and the run continues.

Why: without these three steps the one-command run stopped where the
GEO trial needed hand work.

What you will see: typing the one command carries a fresh survey all
the way to the first section without any by-hand step. (hash: ca813e5)

## 2026-09-24: One command runs the whole chain behind one yes

What changed: `harmonize.py <survey folder>` now starts the
autopilot (see GLOSSARY.md). The autopilot shows the plan, asks for
the run consent (one typed yes), and then runs every chain step as
a child command. The survey-wide steps come first: prep-2 and the
questionnaire encoding. Then the sections run one at a time, in the
review loop's section order: the candidates, every variable the
candidates file names, the Stata fidelity run, the benchmark sweep,
and that section's review. The review loop gained a `--section`
flag for that per-section call; without the flag it behaves exactly
as before. The old read-only screen moved to `harmonize.py <survey
folder> --status`, unchanged. A new launcher, `bin/harmonization`,
starts the entry command from anywhere: put the repository's `bin`
folder on your PATH, or set the alias `alias
harmonization='python3 <repository>/Codes/harmonization/harmonize.py'`.

Why: the owner's ask. Type one command and one folder, let the run
do a whole section, review it, and move to the next section, one
variable at a time.

What you will see: after the yes, each step's own screen and its
questions appear as before, because the child commands inherit the
keyboard. The prep keep rules, the critical gate and the review
keys still wait for you; the autopilot never answers them. A failed
step stops the run, prints the command for a by-hand retry, and the
next run resumes at that step. A failed variable is rerun once. A
second failure is reported at the end of the section, for example
"1 of 2 variables carded, 1 failed (marital)".

(hash: 1da7930)

---

## 2026-09-24: The pipeline attaches the BENCHMARK block itself

What changed: the BENCHMARK block now attaches by code, in two
places. First, when a variable's coding is accepted: if the
variable's GLD page declares benchmark rows, the cache file exists,
and the needed sibling columns are on the frame, the code computes
our weighted values and puts the block on the card before it is
saved. The agent's closing answer states the breach count. When the
block cannot attach, the card carries a short code-written reason:
no declaration, no cache, or the missing column names. Second, a
benchmark sweep (see GLOSSARY.md) runs when the review loop opens a
section: it fills the holes and recomputes a block whose cache file
or dependency cards changed. The entry command's D6 line now also
counts the declared cards, for example "fetched, on 3 of 5 declared
cards (2 pending sweep)".

Why: the owner's ruling of 2026-09-24. The block attaches by code,
never by a model, so the numbers on the card are always the engine's
and a person never has to run a side script.

What you will see: a freshly coded variable with declared benchmarks
shows its block at once, the review loop prints one line when the
sweep changes anything, a sweep problem prints one warning and the
review continues, and the status screen says how many declared cards
carry a fresh block. No new network call exists: without the cache
file, nothing is fetched and the card says "no_cache".

One repair rode along. The replay step used to refuse a survey when
the engine returned an integer row key as a decimal column, even
though the values were the same. The sweep on GEO 2024 hit this
refusal. The identity check now compares the key values and not the
storage type, and it still refuses when any value differs. A key
value too large for an exact decimal form also refuses, so the
looser compare cannot hide a change.

(hash: 1fc3c1f)

---

## 2026-09-24: Converted labels stay whole, and a broken one is repaired loudly

What changed: the SPSS conversion now protects every variable label.
Stata's `import spss` cuts a label at 80 bytes, and when the cut falls
inside a multi-byte character (a curly apostrophe is 3 bytes) the
saved file holds broken text that crashes strict readers. Measured on
GEO 2024: one label in `LFS_ECSTAT_ENG_2024.dta` was cut this way,
and the old check printed one quiet "names unverified" line and moved
on. Now the conversion do-file trims every label back to its last
whole character, re-sets a long label to its first 80 characters, and
stores the full original sentence as a label note (see GLOSSARY.md)
on the variable. Nothing is lost.

The check after the conversion also changed. When it finds a file
whose label bytes are broken, it repairs the file: a small Stata run
rewrites only the broken labels, the data values are never touched,
and the report gets a numbered line, "repaired N broken variable
label(s)", with the variable names. The conversion history records
the same count and names. If the repair cannot be done, the run now
fails with a sentence that names the file and the label, instead of
walking on.

Why: the owner's ruling of 2026-09-24. A label must never be cut
inside a character, the full original label must be preserved, and a
broken label must be repaired loudly.

What you will see: converted files always open in strict readers, a
long label's full text sits in note 1 of the variable, and a repair
or a failed repair is printed and reported by name.

(hash: 766a2b7)

---

## 2026-09-24: The engine learns the Stata string functions

What changed: the execution engine now runs the Stata string tools.
A card block can write `gen hhid = string(UID)` or build a person id
like `string(UID) + "-" + string(MemberNo, "%02.0f")`, cut a piece of
a text value with `substr`, measure it with `strlen`, and turn a
numeric column into text with `tostring NAME, replace`. Before this
change the engine refused every one of these lines, and the GEO 2024
hhid and pid cards fell back to numeric forms with a template-pass
flag.

Every rule copies real Stata, measured on this machine in a guarded
run: `string(.)` gives `"."` and keeps the extended codes, the
default format holds seven significant digits so `string(12345678)`
is `"1.23e+07"`, `"%03.0f"` zero-pads, `substr` counts from 1 and a
negative start counts from the end, and the missing text value is
the empty string, so `"" + "a"` is `"a"`. The Stata agreement test
now runs these corners in both engines and asserts they are equal,
and a string card round-trips the fidelity batch.

The engine stays strict. A date format like `%tdCCYY`, the `tostring`
force option, an untaught text function like `upper()`, and a
comparison of a text against a number still refuse with a plain
sentence that names the line. One deliberate difference: when real
Stata says a `tostring` "cannot be converted reversibly" it leaves
the column numeric and walks on; the engine refuses that line
instead, because it never runs a line as a silent no-op.

Why: the owner's ruling of 2026-09-24. Household and person ids are
text in many surveys, and the cards must be able to build them the
way the GLD template writes them.

What you will see: a card block with these string lines now runs and
gets its numbers; the same block agrees with real Stata in the
fidelity run.

(hash: 04c625e)

---

## 2026-09-24: Pending cards feed the coding session, with upstream receipts

What changed: before this change, a coding session only saw the
outputs of approved cards. On a fresh survey every card waits for
review, so a variable like `empstat` could not use `lstatus` and the
agent inlined the raw rule instead. Now the session replays every
current card, pending review included, in the template order. Only a
failed, retired or skipped card stays out. A card whose block cannot
run is set aside with a short note, the session still starts, and the
note tells the agent that the column is absent. Approval still gates
the template do-file: a pending card's block stays withheld there.

Each saved card now carries an upstream receipt: the hash of every
upstream card its code used. When an upstream card changes later, the
review screen shows one yellow FLAG (upstream) line on the dependent
card, and the opening banner counts the affected cards. The flag does
not block the approval; the person decides.

Why: the owner's option-b ruling of 2026-09-24. Coding needs the
current work of the survey, not only the approved slice, and the
person needs to see when an early change makes a later card stale.

What you will see differently: coding a dependent variable works on a
fresh survey; the review screen can show a FLAG (upstream) line; the
banner can say "N cards with a changed upstream input". A load that
used to refuse with "an approved upstream coding revision changed"
now starts and surfaces the drift in review instead.

(hash: 5aff3bc)

---

## 2026-09-24: The review loop writes the GLD template do-file

What changed: the review loop stamped approvals but nothing turned
the approved cards into a do-file. A new writer
(`template_builder.py`) builds `Work/harmonization/<SURVEY>_ALL.do`
from the current cards, in the template order. Each approved card's
Stata block sits inside the GLD markers. A card that is not approved
keeps its markers with a comment that says the block is withheld. The
review loop writes the file at the end of a run with at least one
approval, and the entry command's discovery screen now looks for the
new file name.

Why: the build plan's step 7 promised the approved blocks assembled
into the GLD template do-file, and that last step was missing.

What you will see: after a review with approvals, one new line:
`template: <path> (<approved> of <total> variables)`. The file is the
deliverable you run in Stata yourself; the pipeline never runs it.
(hash: 10923a9)

## 2026-09-24: The benchmark block may be attached to a saved card

What changed: the card revision guard allowed a review update to
change only the checker, the review and the Stata stamps, so nothing
could attach the BENCHMARK block to a saved card. The benchmark
member joins the allow-list.

Why: the block is code-derived from the cache and the engine, never
agent content, so attaching it is a review-time update. The GEO 2024
run was the first caller and the guard refused it.

What you will see: the benchmark attach saves; a logic edit still
needs a new attempt. (hash: 7a617ca)

## 2026-09-24: An integer column with missing rows reaches the engine as a number

What changed: the execution loader read an integer column that holds
missing rows as an object column, and the engine then treated it as a
string. A comparison such as Employed == 1 was refused. The loader now
coerces every column whose file storage type is numeric.

Why: the fifth live-run fault of the day, measured on the GEO 2024
assembled dataset when the lstatus block ran.

What you will see: blocks that compare flag columns run. (hash: 460edb8)

## 2026-09-24: A converted SPSS file keeps its own value labels after a merge

What changed: import spss names every value-label set labels0,
labels1 and so on, the same names in every converted file. When Stata
later merges two converted files, the master's definitions override
the using file's sets of the same name, and variables show another
file's labels. The GEO 2024 assembly showed the disability status
labels on the employment columns. The conversion do now renames every
set with a per-file prefix, so the names never collide.

Why: the fourth live-run fault of the day. The fixture surveys used
one dataset, so no test could see a merge collision.

What you will see: after a reconversion, the assembled dataset shows
each variable's own labels. (hash: 8e225b5)

## 2026-09-24: A numbered ILOSTAT category now matches its row

What changed: ILOSTAT prints the ICSE-93 status categories with a
number, for example "2. Employers". The category matcher kept the
number, so the employer, self-employed and non-paid shares came back
empty. The matcher now removes a leading enumeration.

Why: the third live fetch fault of the day. The scripted fixtures used
unnumbered labels, so the tests could not see it.

What you will see: every empstat benchmark share fills. (hash: 5b54c2b)

## 2026-09-24: Two benchmark fetch faults found by the first live run

What changed: first, the live opener now names itself with a
User-Agent header. ILOSTAT's server refuses a request with the Python
default agent, so every ILOSTAT value came back empty. Second, the
benchmarks.json cache now lands in the survey's durable Work folder
through the same folder convention every other module uses. It landed
in a literal Work folder beside the survey before, where the status
screen never looks.

Why: the scripted tests cannot see a live server's refusal or a real
folder layout. The first live fetch on GEO 2024 showed both faults.

What you will see: the ILOSTAT column fills, and the status screen
sees a fetched cache. (hash: 513e5ba)

## 2026-09-23: The discovery screen counts a copied document once

What changed: the GLD folder convention keeps a copy of the Doc
folder inside the derived folder. The discovery screen listed both
copies, so a survey with three questionnaires showed six. A file
whose name and bytes match an earlier find now counts once, and the
master folder's copy wins. Two different files that share a name
both stay.

Why: the encode step must ask for each questionnaire one time, and a
double count doubles the plan and the cost estimate.

What you will see: the GEO 2024 folder shows 3 questionnaires and
2 technical reports, and each earlier showed twice that.
(hash: 46230a3)

## 2026-09-23: One entry command shows the chain status of a survey

What changed: the harmonization block has an entry command,
`python3 Codes/harmonization/harmonize.py <survey folder>` (or
`python3 -m Codes.harmonization <survey folder>`). It reads the
folder and shows the chain status: a discovery banner that says what
the folder holds, one line per chain step that says done, pending, or
blocked on which step, and the exact command for the first pending
step, ready to paste. A command that makes paid model calls is
printed with the word "billable". The entry command itself starts no
paid step and writes no file. When cards exist, the enter key opens
the free review loop. The benchmark step shows as optional and never
blocks the chain. The screen carries the styled theme on a terminal,
and --plain or GLD_PLAIN keeps the plain form. The section agent's
early checks also speak plainly now: a missing prep input answers a
sentence that names the file and the step to run, instead of a raw
Python error.

Why: before this, a person had to know eight commands and their
order, and a survey with a missing input answered a refusal or a raw
error. One front door shows where the survey stands and what to type
next, without spending money by accident.

What you will see: type the entry command with a survey folder and
read the chain status. The first pending step's command is on the
screen, ready to paste. (hash: 9d18295)

## 2026-09-23: The review screens carry a styled theme on a terminal

What changed: the card review loop now draws the styled theme the
owner approved in the mock. Cyan marks structure only: the box
header, the section rules, the block labels and the case chip. A
progress bar shows how much of the section and of the survey is
left. A flagged line carries the flag glyph, and the rare keys sit
on a dim second line. The theme is chrome at print time only. A
pipe, a log file, a saved card, the GLD_PLAIN setting, the new
--plain flag on review.py, and an old console that refuses modern
codes all keep the plain form, byte for byte. Yellow, green and red
keep their judgment meanings and never become decoration. The
simulator's review stage shows the same themed screens on a
terminal and stays plain everywhere else.

Why: the plain screens are the approved record, but a person reads
them for hours. The theme makes the structure visible at a glance
without changing one word of the content.

What you will see: in a terminal, the review screens carry the box,
the bar and the colors. With --plain, or in any file, nothing
changes. (hash: b7374b9)

## 2026-09-23: The section agent's page tool now accepts a document name

What changed: the read_page tool of the section agent said it took a
page number only. The tool now also takes "<document>:<page>", and its
description says so.

Why: with several encoded questionnaires, the page tool must name the
document. The session code already understood the form, but the tool's
declared input refused a text value, so the model could never send it.

What you will see: with two or more encoded questionnaires, the
section agent can ask for a page of a named questionnaire. (hash: 818c222)

## 2026-09-23: One question index per questionnaire document

**Commit:** (hash: ad3275d)

**What changed.** A survey often has several questionnaires, and the
block now keeps one question index per encoded document. The indexes
live under `Work/harmonization/question_index/`, one file per
**document slug**, and the **index manifest** beside them lists every
encoded document. An old single `question_index.json` moves into the
new layout on the first run, and nothing is deleted. `--replace-index`
now archives and re-encodes only the document named by `--document`,
and it refuses when several indexes exist and no document is named.
The new `--state` flag prints, per questionnaire that doc-review
filed, whether its index exists, and it exits with 1 when one is
still pending. The variable agent's question and page tools, the
review loop's `p` key, and the brief all know which document a
question lives in. The simulator's demo survey now has two
questionnaires, so the whole chain proves the behavior.

**Why.** Multi-questionnaire surveys are the common case. GEO 2024
has a Main and a Demographic PDF. Before this change, encoding the
second document destroyed the first index.

**What you will see.** Encoding writes
`question_index/<document-slug>.json` instead of one
`question_index.json`. The candidate offer marks a document that is
already encoded with "(encoded)". `python3 question_index.py <survey>
--state` prints one line per filed questionnaire, `encoded` or
`pending`, and says "not ready: N filed questionnaires have no
index" when the survey cannot be harmonized yet. In the review loop,
`p` opens the page of the right PDF when a card cites a question in
another questionnaire.

---

## 2026-09-23: The BENCHMARK block on the variable card

**Commit:** (hash: 75631b7)

**What changed.** The variable card gains a BENCHMARK block, between
its numbers and its transform notes. The block puts our weighted rate
beside three outside sources: the World Bank's WDI numbers, the ILO's
ILOSTAT numbers, and the survey's own published report. It appears
only on the variables whose GLD schema pages declare benchmark rows:
labor status, employment status, sector of employment and the two
industry variables. A source with no value shows a dash, never a
zero. When our value and a source differ by more than the band (1.5
percentage points for now, a provisional owner decision), the row
gets a warning sign and the card gets one checker flag that states
the numbers. The flag changes the approve key wording, but approval
stays possible. The fetched values live in one file,
`Work/harmonization/benchmarks.json`, which a person may hand-edit.
The web fetch is free but asks a plain yes first, and only the
country code and the year leave the machine. Reading the published
report uses the model, costs money, and asks a typed yes first, like
the questionnaire encoding. The new code lives in
`Codes/harmonization/benchmarks.py`, and the screen's shape is
recorded in section 7.2 of the design note. The terms **benchmark
row**, **band** and **breach** are defined in
[GLOSSARY.md](GLOSSARY.md).

**Why.** The owner approved the block on 2026-09-23 through a mock of
the Georgia 2024 survey. A reviewer who sees our employment rate next
to the published rates catches a wrong universe or a wrong weight at
once, before approving the variable.

**What you will see.** On a card with declared benchmarks, a new
table under the numbers, with the columns ours, WDI, ILOSTAT and
report. A disagreeing row starts with a warning sign and prints
yellow on a terminal. The card then ends with `[a]pprove (this
overrides the open flag)`.

---

## 2026-09-23: The review loop, the simulator, and the card screen rulings

**Commit:** [50d1934](https://github.com/gronert-m/gld-ai-agent/commit/50d1934)

**What changed.** Three things, all from the owner's screen rulings of
2026-09-23. First, the card screen: the code lines of a card always
print in full, with no line cut. A long code-to-label table still
shortens, but every unmapped code and every missing code always stays
on the screen, and the count line says "all mapped" only when that is
true of the hidden rows. The missing count now shows its share, for
example `missing 2,101 (2.4%)`. The universe line names the variables
a card depends on, with their card numbers. A card with an open
checker flag shows a third approve key, `[a]pprove (this overrides
the open flag)`, and that wording wins over the imputation wording.
Color arrives at print time only: red for a contradiction or a stop,
yellow for a judgment call, green for one line, the section summary.
Second, the review loop (`review.py`): the person walks the cards
with five keys (approve, spawn with a note, skip, undo, open the
questionnaire page), every decision lands in the card file at once,
a restart resumes from the files, and after a spawn the person
approves from a short summary instead of a reprinted card. Third,
the simulator (`simulate.py`): one free command that walks the whole
block on an invented survey, with scripted model answers, the real
engine, the real consents and gate, real Stata when the machine has
one, and the real review loop at the end.

**Why.** The screens hid exactly the rows a reviewer must see, the
approvals had no workflow, and there was no way to try the block
without paying for model calls. The owner reviewed a critique of the
screens, accepted most of it, reversed the summary-versus-card point,
and added the colors and the simulator.

**What you will see.** The three note screens in section 7.1 of the
design note carry the new lines, and the tests hold them equal to the
note letter for letter. `python3 Codes/harmonization/simulate.py`
walks the whole block in a scratch folder and ends in the live review
loop. On a terminal, flags and unmapped codes are yellow, a Stata
disagreement or a gate stop is red, and a finished section is green;
piped output stays plain.

---

## 2026-09-22: The section agent

**Commit:** [50d1934](https://github.com/gronert-m/gld-ai-agent/commit/50d1934)

**What changed.** Step 6 adds the section agent's two bounded phases.
The first reads the complete survey variable inventory and writes the
source candidates that variable briefs consume. Code checks every
dataset, variable, question, quote and approved assembly mapping before
publishing the file. Its first pass also drives the critical gate for
`weight` and `lstatus`: a missing source needs a person's confirmation,
then an editable email draft or a reasoned waiver. After the variable
cards exist, the agent audits every current card with counts-only tools.
Code adds measured failures, derives the checker verdict and preserves
the card's logic, numbers, review state and earlier revisions. The two
new frozen schemas and prompts record these boundaries.

**Why.** Hand-written candidate files made the one-variable agent hard
to run for a whole section, and a valid card still had no independent
semantic review. The new step lets the model reason over the whole
inventory while code keeps source identities, measurements, budgets and
current-state decisions authoritative. Critical variables cannot vanish
quietly, and a failed retry cannot make an older candidate or audit look
current.

**What you will see differently.** Candidate selection and card audit
each show a separate BILLABLE consent panel. A clean critical pass says
nothing. A missing weight or labor status prints one red exception and
waits for a recorded decision; the pipeline can draft an email but
cannot send it. Candidate files remain compatible with the existing
variable-agent CLI. Section audit results land under
`Work/harmonization/audits`, and cards say `ok` or show grounded checker
flags. The a/s/k approval screen and template builder remain step 7.

**The owner's review rulings (2026-09-23), in the same pull request.**
The three-way review found faults, and the owner ruled on them. This
push carries the fixes:

1. Persisted outputs are clean by construction. The data environment
   is sandboxed, so the model may read raw data rows in prompts and
   tool answers. Every persisted output, the saved cards, the rendered
   screens and the audit reports, passes its category counts through
   one allow-list, `Codes/harmonization/enumeration.py`. A free-text
   or continuous column persists the distinct count and the reason,
   never the values; a coded categorical still persists its codes and
   counts. No scanner cleans an output after the fact; the sentinel
   tests remain as a backstop.
2. The unmatched crosswalk keys are counted and listed. A lookup card
   now stores the unmatched codes themselves, capped at the
   enumeration cap with a count of the rest, and the screen reads
   "unmatched: 3 codes, 412 rows -> missing   [listed in the card]".
3. The section candidate and audit sessions have no budgets. The
   owner removed the request, turn and time caps, the batch of 20 and
   the opening-size caps. A session runs until the model submits or
   fails; the consent panels say so. Hidden SDK retries stay disabled
   for every gateway session, budget or none.
4. The gate email is drafted by a model. When the person chooses
   [d]raft, a spawned session drafts the provider email from the
   survey's facts, one schema-forced answer behind its own BILLABLE
   consent. The draft is saved for editing and is never sent. A
   declined consent drafts nothing, and the gate still resolves by
   waiver.
5. The resolved gate summary now really enters later briefs: when a
   gate resolution exists, the brief's survey-context block carries
   the summary string, so a missing weight stays visible.
6. Smaller fixes: a tool answer names the questionnaire document, not
   its machine path, and persisted receipts go through the
   durable-path helpers; a review update may change only checker,
   review and the Stata fidelity stamps; a rejected unlabeled workbook
   category no longer puts its raw value into the candidate
   inventory; the AGENT NOTES screen label keeps one space before its
   content; the consents spell BILLABLE the same way everywhere and
   name what each tool sends; the design note and the build spec now
   describe the built behavior.

## 2026-09-22: Consistent inputs and evidence for harmonization cards

**Commit:** [50d1934](https://github.com/gronert-m/gld-ai-agent/commit/50d1934)

**What changed.** Variable coding and Stata verification use the same
approved assembly and upstream revisions. Cards separate raw response
counts from output statistics, retain model warnings, and say when the
checker has not run. Final comparisons and transform statistics are
recomputed locally. A failed retry retires the old current result while
preserving earlier cards and approvals. Questionnaire retrieval delivers
real PDF pages; changed documents or encoding rules require explicit
index replacement. Each model session enforces its own request limit.

**Why.** A card must describe the data and code actually reviewed, with
measured numbers and visible uncertainty. Earlier results must not look
current after a failure, and raw response counts must not be verified as
if they were harmonized categories.

**What you will see differently.** Stale inputs and ambiguous old cards
request a fresh run; new cards show "Review has not run" until checked.
The separate branch targets `harmonization-prep-2`. Section orchestration,
interactive approval, template generation, downstream change handling
and the whole-survey evaluation remain planned.

Four behavior changes in this work were not declared at first; they are
declared here. First, the engine now refuses a bare Stata merge: the
block must spell `keep(master match)`, because a bare merge would add
using-only rows in real Stata. Second, weighted statistics now treat a
zero analytic weight as unusable and refuse a negative one; before, a
zero weight counted as a weighted row. Third, the fidelity run now
refuses a legacy card without version-2 output statistics, with the
sentence "the fidelity run refuses legacy card statistics", because an
old card's categories may describe raw responses. Fourth, when a
variable-agent turn spends more tool calls than its per-turn budget,
the session now ends with that reason; before, the turn got a note and
the session continued.

## 2026-09-22: The variable agent

**Commit:** [1a9a307](https://github.com/gronert-m/gld-ai-agent/commit/1a9a307) (merged into harmonization-prep-2).

**What changed.** The harmonization block gains its **variable agent**,
`Codes/harmonization/variable_agent.py`, step 5 of the build plan. It
is one fresh, bounded model session per GLD variable, fed by one
brief. The session runs in two stages. First the agent submits its
classification facts; code verifies every quote and every named
variable against the real files, derives the case letter itself, and
bounces a fault back once. A second fault ends the session and flags
the variable for a person. Then the agent iterates its Stata block
through the execution engine, measures its cross tables with a
counts-only tool, and submits the coding answer; code runs the block,
fills the numbers, and builds the card through the duty tables. An
accepted card is saved with the review state `pending_review`, and it
carries the verified facts and the whole path of attempts under
`provenance`. The tools also hold an **enumeration boundary**: an
answer lists a column's values only when the column is a coded
categorical, with at most 40 distinct values that are integer codes,
digit-like texts, or labeled values. For free text and continuous
measurements, `try_block` withholds the enumeration and keeps the
counts, `crosstab` refuses with the reason named, and `submit_coding`
refuses a mapping source whose raw values would fill the card's
category counts. A session that fails saves a failed card with the
measured reason in `Work/harmonization/failed/`; it never saves
nothing. The card schema gains the `provenance` member and the two new
review states; the coding-answer schema gains the transform entries. A
small command line runs one variable behind a typed yes, and the calls
are billable.

**Why.** The design note's rule is that the model reasons and code
computes. The session is the wall between the two: the agent never
picks its own case letter, never computes a number, and never sees a
data row, and every budget it can spend has a named cap a person can
read before the run.

**What you will see differently.** Nothing runs by itself. On a test
survey, a scripted session produces `Work/harmonization/cards/
<variable>.json` waiting for review, or `Work/harmonization/failed/
<variable>.json` with the reason. The real run needs the typed yes.

## 2026-09-22: The Stata fidelity run

**Commit:** [65a5450](https://github.com/gronert-m/gld-ai-agent/commit/65a5450)

**What changed.** The harmonization block gains its **fidelity run**,
`Codes/harmonization/fidelity.py`, step 4 of the build plan. Once per
section, the cards' own Stata blocks run in real batch Stata against
the assembled dataset, behind one typed yes and the same guard the
assembly runs use. Stata computes the same statistics the engine
computed, and code compares them number for number: the row count,
the missing count with its split over the extended codes, one count
per observed category plus the **none-of-those counts**, min and max
for a numeric, and the weighted forms when the card carries them.
Each card's `numbers.stata_agrees` becomes a measured true or false,
and a false carries `numbers.stata_diffs`, biggest difference first.
The card schema gains the optional fields these stamps need
(`missing_codes`, `weight`, `weighted` and `stata_diffs`). No model
is called anywhere.

**Why.** The engine's numbers are what a person approves, so those
numbers must be proved in the Stata that ships, not only in the
mirror. The do-file the run writes saves nothing: fidelity verifies,
and only prep-2's assembly saves datasets. The guard's lint refuses a
save if one ever appears. A log with any r() error is never
interpreted; the refusal names the variable whose block was running.
A marker missing from a clean log refuses too, because a number must
be measured, never guessed.

**What you will see.** One command:
`python3 fidelity.py <survey_dir> --section <name> [--yes]`. The
panel shows what runs, how many blocks and statistics, the do-file
sha256, that the data is read-only, that nothing is saved and that no
model is called. After the run the screen prints one section summary
line, and a disagreeing variable prints its biggest difference. The
**fidelity report** lands at
`Work/harmonization/fidelity/<section>.json`. New tests live in
`Codes/harmonization/tests` (`test_fidelity_do_writer.py`,
`test_fidelity_log_parser.py`, `test_fidelity_compare.py`,
`test_fidelity_run.py` and `test_fidelity_stata.py`, the last one
skipped where Stata is absent). New terms are defined in
[GLOSSARY.md](GLOSSARY.md) under "The fidelity run".

---

## 2026-09-22: The execution engine

**Commit:** [3daa728](https://github.com/gronert-m/gld-ai-agent/commit/3daa728)

**What changed.** The harmonization block gains its **execution
engine**, `Codes/harmonization/engine.py`, all pure code with no
model and no network. The AI never computes; this engine does. It
executes the card's own Stata block through a strict interpreter of a
small **Stata subset** over pandas, so one block is the single source
of truth: it runs in Python today and in real Stata at the step 4
fidelity run. The engine also computes the numbers the duties need:
`stats` (counts, the missing split with the extended codes, the
categories joined with the labels, min, max and mean, weighted or
not), `crosstab` (the agreement share and the who-differs cells for
the B1 and twins duties), `sensitivity` (the **three-point
sensitivity** of an imputation), `universe_counts` (rows inside and
outside a universe line), `run_coding` (the safe wrapper over a
dataset reader) and `card_numbers` (fills the card's engine numbers,
ready for the step 5 variable agent).

**Why.** The card can only be trusted if its numbers come from the
code that will ship. Running the Stata block itself, with Stata's own
semantics, removes the translation step where an error could hide.
The **missing sorts high** rule, missing-as-true logic, float storage
of the default `gen` and half-up rounding are copied exactly, and the
**Stata agreement test** proves it against real Stata on this
machine, number for number. A line outside the subset is refused with
a plain sentence naming the line; a command that would drop rows is
always refused, because variable coding must never change the row
set.

**What you will see.** Nothing on screen yet: the engine is a
library. New tests live in `Codes/harmonization/tests`
(`test_engine_semantics.py`, `test_engine_numbers.py`,
`test_engine_stata_agreement.py` with its shared fixtures in
`engine_fixtures.py`). The agreement test runs only where Stata is
installed. New terms are defined in [GLOSSARY.md](GLOSSARY.md) under
"The execution engine".

---

## 2026-09-22: The variable card, the classification and the brief builder

**Commit:** [e5ce9a5](https://github.com/gronert-m/gld-ai-agent/commit/e5ce9a5)

**What changed.** The harmonization block gains its card layer and its
brief layer, all pure code, with no model anywhere. Three frozen
schemas land under `Codes/harmonization/schemas`: the **variable
card** (`variable-card.schema.json`), the **classification facts**
(`classification.schema.json`), and the **coding answer**
(`coding-answer.schema.json`), the contract a future variable agent
must return. Four modules implement them:

- `classification.py` derives the **source case** letter from the
  facts through one decision tree, written once as a data table. It
  also runs the free checks: a named variable must exist, a named
  question must be in the question index, a quote must match the real
  text, and a false answer must carry its searched lists. The pair
  rule refuses a transform on case D, F or H.
- `card.py` builds and checks one variable card against the schema
  and the two **duty tables**: nine source rows (what each case owes
  in evidence) and three transform rows (what arithmetic, lookup and
  imputation owe). A card missing a duty is refused with the duty
  named. `render_card` draws the card exactly as the three approved
  screens of the design note show it, and the approve key changes
  when an imputation is on the card.
- `brief.py` assembles the six blocks of one variable agent's
  **brief** from files on disk and saves it under
  `Work/harmonization/briefs/`. The **response card** inside it
  carries metadata and counts only; a planted sentinel value proves
  that no raw data value can enter a brief.
- `survey_context.py` and `crosswalk_inventory.py` are two free
  passes over prep-2's outputs: the survey identity with the dataset
  legend, and the lookup and crosswalk tables with their measured
  keys.

**Why.** The card is the audit record a person approves, and the
design note fixed its screens, its duties and its typology. Building
the free parts first proves the risky shapes before any billable
agent exists.

**What you will see.** Nothing runs by itself yet. The two passes
have command lines and write `survey_context.json` and
`crosswalks.json` into `Work/harmonization/`. The renderer and the
schemas wait for the review loop. The new tests pin the three
approved screens line for line against the design note itself.

## 2026-09-21: The question index encodes the questionnaire

**Commit:** [02f9be1](https://github.com/gronert-m/gld-ai-agent/commit/02f9be1)

**What changed.** A new step, `Codes/harmonization/question_index.py`,
encodes one survey's questionnaire into the **question index**, the
first piece of the harmonization block. The model reads every page;
code never parses a questionnaire, because most questionnaires are a
mess of boxes and inconsistent layouts. There is no tiered input:
every page goes to the model as a one-page PDF, split with pypdf, and
never as code-extracted text, because extracting the text layer of a
boxed form scrambles the reading order.

**What is sent.** The pages of the questionnaire, 3 to 5 per call, to
the World Bank gateway. No survey data is sent, and the step never
opens a dataset. The model returns the question list as JSON: one
entry per printed question, with the wording in English, the printed
wording kept beside it when the language is not English, and the skips
exactly as printed, never computed.

**What it costs.** The calls are billable. The consent names the
document, the page count and the estimated tokens before anything is
sent, and it takes a typed yes. `--encode` is the consent for a run
with no person, and `--no-encode` refuses and exits. A failed call
stops the step and saves the partial index, so a rerun pays only for
the unread pages. Every call leaves an **encoding receipt**.

**What you will see differently.** After a run,
`Work/harmonization/question_index.json` holds the index and one
screen line says what was read and where the file landed. The output
is the JSON only. There is no human-readable render, because the
questionnaire itself is the human version.

---

## 2026-09-20: Three more holes around the joins phase are closed

**Commit:** [602aa93](https://github.com/gronert-m/gld-ai-agent/commit/602aa93)

**What changed.**

1. When the model fails in the phase of the keys, the joins phase is
   skipped, and every U dataset's no-join line now says so, with the
   error. Before, the line was the bare "the key agent submitted no
   join for it".
2. The assembly plan report now names the key agent's outcome. When the
   plan is incomplete or the agent failed, `assembly-plan.md` carries a
   "Key agent:" line with the stop reason and a "Key agent error:" line
   per error, so the cause is in the report and not only on a screen
   that scrolled away.
3. The gateway can forget the conversation chain of a long session
   (server-state Responses). The runner then starts a fresh chain and
   runs the turn once more, instead of dying on "previous response not
   found". An unrelated error still stops the turn.

**Why it changed.** Angelo's IND_1999_EUS report read as if the model
chose to submit no join, and the true cause was nowhere in it.

**What you will see differently.** A failed or stopped session names
its reason on every affected dataset and in the plan report.

---

## 2026-09-20: The joins phase gets its own budget, says why it stopped, and survives an expired sign-in

**Commit:** [41e920e](https://github.com/gronert-m/gld-ai-agent/commit/41e920e)

**What changed.** On IND_1999_EUS, every U dataset read "the key agent
submitted no join for it", with no attempt and no reason, and the plan
stopped as incomplete. Three fixes close that hole.

1. The joins phase now has its own clock, its own request and turn
   ceilings, and fresh per-dataset shares. Before, one budget ran over
   the keys phase, the uniqueness table, the duplicate step and the
   joins, and the wait for your typed yes counted on the same clock. A
   big survey could open the joins phase with everything spent.
2. When the joins phase stops for the whole session, every dataset the
   stop reached now says so in its no-join line, for example "(the joins
   phase stopped before its turn: the model call failed)". Before, the
   line read as if the model chose to submit nothing.
3. A model call that fails with a 401 signs in to the bank gateway
   again and runs the turn once more. The bank token is short-lived,
   and a long run could outlive it between the keys and the joins. Any
   other error, and a second 401, still stop the turn as before.

**Why it changed.** Angelo's IND_1999_EUS run found 15 keys and then
submitted not one join, and the report did not say why.

**What you will see differently.** The joins phase runs with fresh
budgets after the duplicate step, a stopped phase names its reason on
every affected dataset, and an expired sign-in no longer ends the run.

---
## 2026-09-19: The best key is kept and flagged, and a duplicate step resolves its duplicates

**Commit:** [c509491](https://github.com/gronert-m/gld-ai-agent/commit/c509491)

**What changed.** Five things change.

1. **The best key.** When no key the key agent measured is unique, the
   dataset now keeps the **best key** it measured: the fewest duplicate
   rows, then the fewest columns. Before, an agent that submitted no key
   left the dataset with no key and 0 duplicates, and the uniqueness
   table showed a green row. Now the row shows the key and its duplicate
   rows, in yellow, marked FLAGGED, and `unique-id-findings` says the
   same. The status stays "candidates measured, not unique". A dataset
   with no measured key keeps its status and says why. The best key of a
   dataset the agent never answered is measured once, before the
   duplicate step, on the file as it is. The reports therefore keep the
   duplicate count of that dataset. Before this, the same key was
   measured a second time after the rules had removed the duplicates, and
   `unique-id-findings` then said 0 duplicate cases and "unique primary
   key confirmed" while `duplicate-resolution.md` in the same folder said
   the dataset had duplicates and took a rule. The prep agent can now
   change the rules of such a dataset.
2. **The order of the steps.** The key agent now finds the keys first.
   Then the uniqueness table shows them. Then the new **duplicate step**
   runs. Then the key agent submits the join of each U dataset, measured
   on the data after the duplicate rules. Then the plan and `assembly.do`
   are built. The key agent's budget, its shares and its worst case do
   not change, and a U dataset with no join still makes the plan
   incomplete.
3. **The duplicate step.** For each dataset whose best key leaves
   duplicates, an agent reads the duplicates with counts only and decides
   what they are: exact copies, a rotation panel, the same person who
   answered twice, or different people who share a key. It submits
   **duplicate rules**: drop the exact copies, add the visit or period
   column to the key, keep the most complete row of each group, or
   number the rows of each group in a new variable, `dup_seq`. A text
   such as "NA" and a code labelled "Don't know" count as missing when
   the agent names them, and a tie goes to the later interview date. The
   code applies the rules to a copy in memory and accepts them only when
   no duplicate of the **resolved key** remains. "Keep the most complete
   row" is refused when a visit, round or period column varies inside the
   groups, because that is a panel. Which column holds text is read from
   the storage type the file itself gives, and not from the type the
   reader hands to Python. Real GLD data is compressed, so a whole number
   sits in a small column, and such a column comes back with the same
   Python type a text column gets. The step counted such a column as
   text: it wrote a text test for a number into `assembly.do` and Stata
   stopped, it refused an interview date held as a whole number, and it
   did not find a "Don't know" code there. The step asks its own question
   before it spends anything. `--duplicates-live` answers yes, and
   `--no-duplicates` answers no.
4. **Stata runs the rules.** `assembly.do` applies the rules of each
   dataset in section 1.3, right after the dataset is loaded, and writes
   the rows each rule drops to the log. The screen shows Stata's counts
   next to the tool's counts after each Stata run. The guard accepts
   only the rule lines inside a rule block and refuses any other line
   there. Outside a block, the guard refuses a rule line, but it does not
   read the quoted paths. A survey under a folder named `duplicates`,
   `_dup_old` or `GLD_DUP` therefore runs as any other survey. The guard
   also reads Stata's Unicode variable names, such as `año` or a Thai
   name, and a test proves it.
5. **The screen, the reports and the prep agent.** A duplicates table
   follows the uniqueness table, with the nature, the rules and the
   duplicates left, and a note with the agent's reason. Then a joins
   table follows. `duplicate-resolution.md` and `.json` go into
   `Work/harmonization-prep`. The panel before each Stata run lists the
   rules of each dataset and the rows they drop. In the prep agent,
   `read_duplicate_rules` shows the rules, and `set_duplicate_rules`
   changes the rules of one dataset after a typed yes, measured the same
   way. The agent's counting tools now read each dataset after its rules.

**Why it changed.** Angelo asked for it: "when there are duplicates, it
just doesnt flag it, it just doesnt find a unique key. What we need to do
is find the best unique key ... then identify the duplicates based on
that ... Then that should be a different color like yellow not green",
and "after the uniqueness table, and before the assembly we need to sort
out the nature of the duplicates (this should use llm reasoning)".

**What you will see differently.** A survey whose keys repeat now shows
a yellow FLAGGED row with a key, where it showed a green row with no key.
A new question comes before the duplicate step, and a duplicates table
and a joins table come before the assembly table. The uniqueness table
says "after the duplicate step" for the join of a U dataset. Two test
fixtures keep a shorter key than before, because a longer key with the
same duplicates is not the best key. The key agent now asks for the joins
in the order the plan places them. On compressed data, which is the
normal case, the rules now run in Stata and the interview date breaks a
tie. Before this, Stata stopped with a type error, or the step refused
the rule and left the duplicates in the assembled dataset.

## 2026-09-19: Every relevant dataset joins the master, on a join the key agent decides

**Commit:** [1d09cee](https://github.com/gronert-m/gld-ai-agent/commit/1d09cee)

**What changed.** Four things change.

1. **A budget for each dataset.** The key agent had one budget for the
   whole survey: 40 model requests, 120 key measurements and 600
   seconds. On a survey with many datasets it ran out, and every dataset
   it did not reach got no key and was left out. Now each dataset it
   works on, the master and every dataset marked U, gets its own
   **share**: at most 10 model requests, 24 key measurements, 120
   seconds and 3 turns. The survey's caps are the share times the number
   of datasets. The session works dataset by dataset. When a dataset's
   share is spent, the session tells the model to move on. The question
   before the step states the shares, the survey's caps and the worst
   case of sends: for 9 datasets it is (10 + 24) x 9 + 24 x 8 = 498.
2. **The key agent decides each merge.** For every U dataset, the model
   now submits the **join** to the master with a new tool, `submit_join`:
   which master columns meet which columns of the dataset, by position,
   so the names may differ (`hhno mem_no = hhid line`), with a one-line
   reason. The master side may be the master, a period slice appended to
   it, or another U dataset that joins first. The code measures the join
   with counts before it accepts it, and it accepts only a 1:1, m:1 or
   1:m join whose two sides share a value and whose columns hold no
   fractional values. The answer names the cardinality and the counts. A
   flagged join column needs the model's reason. The same names and the
   code's links now only suggest a join: only a measured, submitted join
   becomes a step.
3. **The plan merges every U dataset.** Each U dataset is merged on its
   join, in an order that holds against the running master. No U dataset
   is left out. A U dataset that has no join when its share is spent gets
   one more turn, with the measured reason of each failed attempt. If it
   still has none, the plan is **incomplete**: Stata does not start,
   `assembly.do` saves nothing, and the uniqueness screen, the assembly
   screen and `assembly-plan.md` name the dataset with the measured
   reason. The board row says "incomplete: N relevant dataset(s) have no
   join". In the prep agent, `set_assembly_step restore` with `key` and
   `using_key` sets the join, measures it, and completes the plan, and
   `run_assembly_do` refuses an incomplete plan. Only X datasets are
   outside the plan: `drop` in the prep agent now marks a dataset X,
   with the person's decision as the reason.
4. **The reports show each join.** The uniqueness table and
   `unique-id-findings` get a column "join to the master" and a section
   "Join to the master" with the columns, the cardinality, the counts,
   the model's reason and each refused attempt. `assembly-plan.md` gets a
   "Joins" table, and `assembly.do` says the join above each merge.

**Why it changed.** Angelo asked for it: "it doesnt do the merging for
all the datasets. it only did it for the master and one using. It has to
do it for each.... against the master", and "the goal is to merge all
the datasets that are relevant. those tagged as U during the
classification into Master dataset (M), and there should be none of
those U set that is left out".

**What you will see differently.** The question before the key search
states the shares and a larger worst case. The uniqueness table has a
fourth column. A module whose key names differ from the master's, or
that shares only part of its key by name (`hhid pid` against `hhid
line`), is now merged. Three plans of the test fixtures change: the
Thai crosswalk and the province lookup of the second fixture are now
merged without a do-file line, because the model pairs the codes by
meaning; and the survey with two rosters that do not nest is now
incomplete, where it used to save the assembly without the second
roster. A plan that is incomplete does not run in Stata until you set
the missing join in the prep agent.

**A fix from the review.** The model can join a dataset on the columns
of another U dataset, in that dataset's own names: `hhid, from
educ.dta`. The merge of `educ.dta` renames its `hhid` to the master's
`hhno`. The plan now reads such a join in the names that the master
holds at that step, so the step joins on `hhno = hhid`. `assembly.do`
and `assembly-plan.md` say which merge renamed the column. Before the
fix, the do-file said `merge m:1 hhid`, and Stata stopped with "variable
hhid not found". The same fix lets a job file join 1:m from a person
roster whose household column was renamed. Before the fix, the plan
called that join m:m, and the plan was incomplete. A join on a column
that the merge of its source dataset drops does not fit, and its reason
names the column. Also, the model's words in the `assembly.do` comments
about datasets not relevant to GLD can no longer hide the rest of the
file, the save included, from Stata.

**A second fix from the review.** The plan refused a correct join and
gave a false reason. The master keys a person on `ea hhno mem_no`, and
`jobs.dta` joins from `educ.dta` on `hhid line`, which the master holds
as `hhno mem_no`. The plan said "the running master repeats hhid line",
but the master holds each `hhno mem_no` once. Now the plan counts the
master and its appended slices on the join columns before any 1:m step.
The job file joins 1:m, and the lookup that joins from it joins too.
After a 1:m step, a rule decides, and the reason says that the plan
cannot show that the master is unique. It says "repeats" only when a
count shows it. The key agent's session and the plan now start from the
same master after the appends. Before, with the master in two quarter
slices, the session accepted a join that the plan refused, and the model
never got its extra turn. That extra turn now names the accepted join
that does not fit, with its reason. The code no longer suggests a join
that was refused or does not fit. The prep chat's count check had a
similar fault after a 1:m step from a renamed dataset: it called the
next correct 1:m step m:m and refused every change. It reads the key in
the master's names now.

---

## 2026-09-19: The profile comes back, behind one question; a label gate; and datasets not relevant to GLD (X)

**Commit:** [1d09cee](https://github.com/gronert-m/gld-ai-agent/commit/1d09cee)

**What changed.** Four things change.

1. **The variable and categories profile is back, in full.** Prep builds
   the **harmonizer workbook** again, with its profile CSVs, its build
   receipt and its logs, all under `Work/harmonization-prep/varprofile`.
   The options `--profiles-only`, `--fresh-workbook`, `--workbook` and
   `--apply-proposed-labels` work again. The labels you accept go into the
   blank cells of the workbook AND into
   `Work/harmonization-prep/labels/variable_labels.do`, after the same typed
   yes. The agent's `variable_profile` and `apply_label_proposals` tools
   stay.
2. **One question before the profile.** Prep asks once: "Run the variable
   and categories profile and the labels? This builds the profile workbook,
   checks the labels and asks the model to propose missing variable and
   category labels from the survey questionnaires, which is billable. For each
   variable that needs a label, the model gets the name, the current label and
   up to 40 distinct observed values from the data. When questionnaires are
   available, their full PDFs are attached. (y/n)". One yes covers the profile, the
   label check and the label proposals; there is no second question for
   the proposals. The label proposals send up to 40 distinct observed
   values of each variable that needs a label, and every text that asks
   for consent says so. On no, prep skips the profile and the
   labels. `--profile` answers yes and `--no-profile` answers no. A run with
   no person at the keyboard takes no. `--labels-live` is the older
   spelling of `--profile`. The mailbox admits `--no-profile`, and
   `--profile` only with the billable consent `labels`; `--fresh-workbook`
   and `--apply-proposed-labels` need their `file_changes_ok` consent again.
3. **The label gate.** When the profile did not run, prep counts the
   variable labels of each dataset before the dataset classification. A
   dataset is unlabelled when more than 50 percent of its variables have
   no real label: an empty label, a label of spaces, or a label that only
   repeats the variable name ("Q1.03" for q1_03). The same 50 percent holds
   for every file. An unlabelled dataset stops the run:

   ```
   The dataset classification cannot be done because the variables are unlabelled:
     hh.dta: 180 of 200 variables have no label
   The variable and categories profile is necessary. A yes builds the
   profile workbook, checks the labels and asks the model to propose missing
   variable and category labels from the survey questionnaires, which is
   billable. For each variable that needs a label, the model gets the name,
   the current label and up to 40 distinct observed values from the data. When
   questionnaires are available, their full PDFs are attached. Confirm (y/n)
   ```

   On yes prep runs the profile, then the labels, then the classification.
   On no the classification and the steps after it do not run, and the
   board and the screen say why. The label check uses the same rule: a
   label that only repeats the name counts as no label, so the label
   proposals are asked for that variable. A proposal that is a real label
   then fills the workbook cell, although the cell holds the name and is
   marked `raw`. A rebuild of the workbook keeps the accepted label. The
   label check does not read anything under `Work/harmonization-prep`
   back in as a source, so an accepted proposal in `variable_labels.do`
   does not become an exact recovery on the next run.
4. **The classification reviews the labels, and marks X.** When the
   profile and the labels ran, the classification's one model call and
   the key agent's view show each variable's proposed label, marked
   "proposed from the questionnaire, not in the file", and the texts of
   each categorical variable's value labels. A label that repeats the
   name, a proposed label that repeats the name, and a category `1 = 1`,
   show as no label. The classification and the key agent get no data
   value.
   The model also says, for each dataset, whether it is relevant to GLD,
   with a one-line reason. A dataset it finds not relevant gets the
   position **X** ("not relevant (X)" in the glossary). An X dataset gets
   no key search, is not merged, and shows in the plan and in
   `assembly.do` as "not relevant to GLD (X): <reason>". The master is
   chosen among the relevant datasets only. The prep chat can put an X
   dataset back with `set_assembly_step restore`, after a typed yes, and
   it becomes U. When no dataset is relevant, there is no plan, and the
   screen says so.

**Why it changed.** Angelo asked for it: "i want the variable profile
entirety back ... but instead, i want a question", "if there is no
variable profile there is nothing to label", the gate at "same just 50",
and "a new category called X, on top of U and M ... This has to be
reasoned out, not deterministic code".

**What you will see differently.** The profile question comes first. A
survey with mostly unlabelled datasets stops before the classification
until you confirm the profile. The classification table can show X, with
the reason in the note. The workbook is back in
`Work/harmonization-prep/varprofile/output`, and the accepted labels are in
the workbook and in `variable_labels.do`. The first classification after
this change asks the model again, because the question changed. A label
such as "Sex" for `sex` or "Q1.03" for `q1_03` is now a label gap in the
label check, so the first profile run after this change can ask for more
label proposals than before.

---

## 2026-09-19: Prep shows the unique-ID findings before the assembly

**Commits:** [f31bd1e](https://github.com/gronert-m/gld-ai-agent/commit/f31bd1e), [5a07424](https://github.com/gronert-m/gld-ai-agent/commit/5a07424), merged in
[5f475ca](https://github.com/gronert-m/gld-ai-agent/commit/5f475ca) and [0610840](https://github.com/gronert-m/gld-ai-agent/commit/0610840) (pull requests 37 and 38)

**What changed.** After the key agent measures the keys, prep writes
`unique-id-findings.md` and `unique-id-findings.json`, before the assembly
plan and the Stata run. For each dataset they show the chosen unique ID,
its counts (rows, distinct values, duplicates, rows with a missing key
value), the variables the agent considered, and every key combination it
tried, in order. A new "uniqueness" section on the screen shows each
dataset, its duplicate cases and its key variables. A row with no
duplicate is green. A row with duplicates is yellow and marked FLAGGED.
The final summary has a "uniqueness" row.

**Why it changed.** Angelo wanted to see the unique IDs and their
duplicates before the datasets are merged.

**What you will see differently.** A "uniqueness" table comes before the
assembly on the screen, and the two reports sit in
`Work/harmonization-prep` with the plan.

---

## 2026-09-19: Prep keeps everything in Work/harmonization-prep, and assembly.do uses the template's locals

**Commits:** [ef82d54](https://github.com/gronert-m/gld-ai-agent/commit/ef82d54), merged in [72c5fcd](https://github.com/gronert-m/gld-ai-agent/commit/72c5fcd)

**What changed.** Three things change.

1. **One folder for prep.** Every file that harmonization-prep and its
   agent write goes into the survey's **prep folder**,
   `Work/harmonization-prep`, in the same Work folder readiness uses. That
   covers the classification table and its kept answers, the assembly plan
   with the key records, `assembly.do`, the label reports and
   `label-summary.md`, the new **prep log** (`prep_log.jsonl`), the Stata
   logs and scratch (`stata_scratch`), the assembled dataset
   (`assembly/assembled.dta`) and the label do-file
   (`labels/variable_labels.do`). The readiness outputs stay in
   `Work/harmonization-readiness`, and prep only reads them there, for the
   gate. The prep agent, wba, the survey board, the remote collector and
   the remote diagnostic read the new folder.
2. **No drive letter on the screen or in a file.** On Windows, prep still
   gives the prep folder a temporary drive letter such as `X:`, because a
   OneDrive survey path can pass 260 characters. Only Python's own reads
   and writes use it. Every panel before a typed yes, every screen line,
   every agent answer and every file names the real folder. One function,
   `short_paths.durable_text`, maps the drive letter back to the real
   folder everywhere. When the drive letter is on, prep says once:
   "Windows long-path protection is on. Files stay in <the prep folder>."
3. **The template's locals in assembly.do.** `assembly.do` opens with the
   GLD template's section 1.1 (`clear`, `set more off`, `set mem 800m`,
   `set varabbrev off`) and section 1.2, with the template's local names in
   the template's order and the survey's real folders as values. Then comes
   the "1.3: Database assembly" header, the one new local `path_prep` (the
   survey's `Work/harmonization-prep`, built from the same chunks), and the
   steps. Every raw file is read as `"`path_in_stata'/<file>.dta"`. The
   locals `raw` and `out` are gone. The save goes to
   `"`path_prep'/assembly/assembled.dta"`, and the `capture mkdir` lines
   use the locals too. A harmonizer can paste section 1.3 into a template
   do-file unchanged. A survey whose folders do not fit the template (no
   country folder above it, a name that does not split into
   `CCC_YYYY_SURV`, no `_A_GLD` folder yet) keeps the local names, and a
   one-line comment says why a value changed. The guard reads the locals
   back the way Stata expands them. It refuses a do-file whose
   `path_in_stata` is not the survey's `Data/Stata` or whose `path_prep` is
   not the durable prep folder, a drive letter included, before Stata
   starts.

**Why.** The owner, from the Windows laptop: "why is data being merged on
X: directory? Wth is that? it should just be in harmonization-prep in
Work". Prep wrote into the readiness folder through the drive letter, and
the panel before the Stata run showed `X:\metadata\assembly.do`. The owner
also asked that `assembly.do` use the template's directory locals: "the
directory name is a local called path in stata right? I think that is
what we should use not raw".

**What you will see.**

- The prep outputs are in `Work/harmonization-prep`. Nothing new appears
  in `Work/harmonization-readiness`.
- The panel before each Stata run says
  `do-file: <survey>\...\Work\harmonization-prep\assembly.do`, never a
  drive letter.
- `assembly.do` reads like the start of a GLD harmonization do-file.
- A survey that has prep outputs only in the old place,
  `Work/harmonization-readiness/metadata`, gets one plain sentence from
  `--chat-only`, the prep agent, wba and the survey board: run
  harmonization-prep again to write them in the new folder. Nothing moves
  or deletes the old files.
- The first prep run after this change does not find the kept model
  answers of the old place, so the classification and the label proposals
  ask again, and each is billable once.
- The prep agent's changes, keep rules, Stata runs and label do-file writes
  are in the prep log. The survey's data log and doc log keep the
  readiness records only. The agent reads the prep log with
  `read_run_log`, which now offers `prep` beside `data` and `doc`, in the
  prep agent and in wba. A survey whose prep outputs are only in the old
  place gets the old-place sentence there too, and the agent is told that
  the older prep entries are in the data log.

---

## 2026-09-18: The integrate branch joins harmonization-prep-2

**Commits:** This entry covers the merge of `integrate/2026-09-17` at
[49ac64f](https://github.com/gronert-m/gld-ai-agent/commit/49ac64f), which
holds 15 commits after `71ff534`. The merge commit is
[ffcc98e](https://github.com/gronert-m/gld-ai-agent/commit/ffcc98e).

**What changed.** harmonization-prep-2 now holds the work of the branch
`integrate/2026-09-17`. Each part has its own entry below, dated
2026-09-17:

- The chat has `inspect_file` in the readiness stage and in the prep
  stage.
- The doc check and the chat's `read_document` read a DDI `.xml`
  codebook and 16 more formats, and every unreadable file says why.
- `Data/Archive` is the only data archive. The chat refuses to put a file
  or a folder into an archive folder inside `Data/Original` or
  `Data/Stata`.
- The chat answers every model tool call before the next request.
- A crosswalk is filed as `Occ-Class-` or `Ind-Class-`, the conversion
  step no longer calls the data ready, and Stata starts with `/e` on
  Windows.

Three parts did not come across, because harmonization-prep-2 removed the
code they changed. That code stays removed.

1. The assembly agent's retries of its journal and its report files. The
   assembly agent, the relationship agent and the dataset interpretation
   stay deleted.
2. The Anthropic half of the tool-call repair. The World Bank gateway is
   the only model route, so the repair runs on the Responses and the chat
   completions transports only.
3. The `run_stata` notice about a file added to a misplaced archive.
   `run_stata` is retired, and `run_assembly_do` saves only under `Work`.

**What the chat sends.** Two tools send more than before, and every text
that says what leaves the laptop now says so. `read_document` also sends
the text of a DDI `.xml` codebook, a `.pptx`, an `.odt`, an `.rtf`, an
`.html`, a `.yaml` and a syntax file, so on an `.asc` dataset it sends its
rows. `inspect_file` sends the first bytes of a text file or a document
outside a `Data` folder, so a `.csv` or `.txt` dataset kept outside `Data`
sends its first rows. A file under `Data`, a file with a survey data
extension such as `.dta`, and every other binary file give only their
type, their size and their checksum. The texts are the consent box of the
readiness data agent, the consent box of the prep agent, the chat
prompts, the prep note, the tool descriptions, the readiness README,
`SECURITY.md`, `GLOSSARY.md`, and the wba prompt and README. The box of
the readiness data agent named no tool before. It now names the tools that
send values.

**Why.** The owner decided to merge the integrate branch into
harmonization-prep-2. His standing rules hold: keep every agent tool, and
make every consent text say truthfully what sends values.

**What you will see.** Ask the chat what a file really is, and it gives
the type, the size and the checksum. For a file under `Data` it gives
nothing more. A tool that fails no longer leaves a model call without an
answer, so the next request does not fail with the gateway's 400. The box
before the readiness data agent opens lists the tools that send values.

---

## 2026-09-18: Prep builds no workbook; the agent profiles a dataset and writes the labels into a do-file

**Commits:** [ac23170](https://github.com/gronert-m/gld-ai-agent/commit/ac23170), merged in [f8cab11](https://github.com/gronert-m/gld-ai-agent/commit/f8cab11)

**What changed.**

1. `harmonization-prep` builds no variable profile workbook (the
   harmonizer workbook with the sheets `raw_variable_profile` and
   `categorical_values`) and writes no label into one. The two board rows
   "variable and categories profile" and "labels into the variable
   profile" are gone, and the steps are renumbered. The readiness gate,
   the label check, the variable label proposals, the dataset
   classification, the assembly and the prep agent stay as they were.
2. The options `--profiles-only`, `--fresh-workbook`, `--workbook` and
   `--apply-proposed-labels` are gone. Each one stops the command before
   any setup with one sentence: "... was removed: the workbook step is
   gone; ask the agent." The remote watcher refuses them whatever a
   request records, and `request_run.py` has no `--allow-file-change`
   option.
3. A new agent tool, `variable_profile(path, variables)`, in the
   readiness chat, the prep agent and wba. It gives the
   **variable profile** (see [GLOSSARY.md](GLOSSARY.md)) of one Stata
   .dta on demand: per variable the storage type, the variable label, the
   display format, the value-label set, `total_obs`, `nonmissing`,
   `missing`, `distinct_nonmissing`, `mean`, `min`, `max`,
   `rule_based_type`, `classification_reason` and `review_flag`, and for a
   categorical variable the codes that occur with their counts and value
   labels. The same code computes them (`python_profiles.py`), so the
   numbers are the workbook's numbers. Without `variables` the answer
   holds at most 60 variables and 40 codes per variable and says what was
   cut. It is a read tool with no question. It sends values:
   `variable_profile` sends each variable's mean, smallest and largest
   value, and the codes with their counts. The consent box, the prompts,
   the tool description, SECURITY.md, GLOSSARY.md and the READMEs list it
   among the tools that send values.
4. `apply_label_proposals` writes no workbook cell. It lists the model's
   proposals and the exact recoveries of the label check, and after the
   same typed yes it writes the chosen labels into the
   **label do-file** (see [GLOSSARY.md](GLOSSARY.md)),
   `Work/harmonization-readiness/labels/variable_labels.do` in the
   survey's durable Work folder: a comment per dataset, then one
   `label variable` line per label. A label with a double quote gets
   compound quotes. The tool opens no dataset and the file saves none. A
   second write replaces the file and says so. A model proposal is
   offered only for a variable the label check found with no label.
5. Dead code is gone: `build_profiles.py`, `workbook_labels.py`,
   `workbook_metadata.py`, the workbook build inside `python_profiles.py`,
   and their tests. `Codes/Summarized Data` stays; nothing in the pipeline
   calls it now.
6. The block on fractional values in a key column stays. Angelo decided
   on 2026-09-18 to keep it ("Yes block it"). No code changed.

**Why it changed.** Angelo said about the workbook: "No we dont need it.
Just give the agent a tool to do this". A check of the code showed that
no agent read the workbook. The label check and the classification read
the datasets, the key agent opens the .dta files, and the only use of the
workbook was the target of the accepted labels. The owner's rules hold:
Stata changes the data, Python saves no dataset, and every tool that
existed stays.

**What you will see differently.** A prep run is shorter and writes no
`varprofile/` folder. After the label proposals it says that the agent
writes the accepted labels. In the agent, ask for the profile of a
dataset and it calls `variable_profile`; ask it to write the labels and
it shows the numbered list, asks for a typed yes, and writes
`labels/variable_labels.do`. Open the dataset in Stata with `use` and run
its block of that file. The tests `Codes/readiness/tests/test_no_workbook.py`,
`Codes/readiness/tests/test_variable_profile.py` and
`Codes/readiness/tests/test_chat_label_apply.py` hold these rules. One of
them runs the do-file in real Stata when Stata is installed. That test
fails when Stata stops with an error code, and it skips only when Stata
cannot start.

## 2026-09-18: The World Bank gateway is the only model route, and two new tools show the shape of the data

**Commits:** [d408cfe](https://github.com/gronert-m/gld-ai-agent/commit/d408cfe), [d13543b](https://github.com/gronert-m/gld-ai-agent/commit/d13543b), [e29160a](https://github.com/gronert-m/gld-ai-agent/commit/e29160a)

**What changed.**

1. The Anthropic route is gone. No command offers `--provider anthropic`,
   no code reads `ANTHROPIC_API_KEY`, and the pipeline does not install the
   `anthropic` package. The readiness chat, the prep agent, wba,
   doc-review, the label proposals, the dataset classification and the key
   agent all send their questions to the World Bank gateway. Two options
   stay with one choice each, so the command lines you type today still
   work: `--provider company` in the chats and wba, and
   `--provider wb_gateway` in `dataset_classification.py` and
   `propose_from_documents.py`. The doc-review config accepts
   `model.provider: wb_gateway` only, and it refuses an `api_key_env` key.
2. Without `WB_TEAM_NAME`, every command stops before it builds a client,
   makes no model call, and says one sentence: "WB_TEAM_NAME is not set, so
   no model call was made; set it as Codes/readiness/SETUP.md explains, or
   run harmonization-readiness --configure." data-check and the conversion
   still run, because they call no model. The readiness chat and the prep
   agent do not open.
3. The gateway address is checked before the sign-in. `MAIFACTORY_BASE_URL`
   must be `https` on `worldbank.org` or on a host that ends in
   `.worldbank.org`. Plain http, another domain, a look-alike such as
   `worldbank.org.evil.com`, an IP address and an address with a user name
   stop the run. The client gets the gateway address and the bank token
   explicitly, so `OPENAI_BASE_URL` and `OPENAI_API_KEY` in the environment
   change nothing. An empty token stops the run too.
4. Two new tools send no data value. `describe_dataset` reads a dataset's
   header only, like Stata's describe: the row count, and each variable's
   name, storage type, format, variable label, value-label set and value
   labels. For a .csv, .tsv or .xlsx it reads the header row only, and a
   first row that holds a number or a date is shown as shapes, because it
   may be a data row. `value_shapes` shows what up to 10 columns hold as
   **value shapes** (see [GLOSSARY.md](GLOSSARY.md)): every letter is A,
   every digit is 9, a symbol that stands for a letter or a digit (a
   circled letter, a trade mark sign) is masked the same way, the 10 most
   common shapes come with counts and shares, and a shape seen in fewer
   than 5 rows is pooled. It also counts missing, blank, spaces at the
   ends, leading zeros, non-ASCII and broken characters, text lengths,
   whole and fractional numbers, negatives, zeros, digit widths and
   Stata's `.a` to `.z` codes. It never gives a value, a minimum, a
   maximum, a mean or a median.
5. `preview_rows` stays in the readiness chat, the prep agent and wba. It
   sends the first rows of a dataset with actual values, at most 15 rows
   and 25 columns: the **row preview** (see [GLOSSARY.md](GLOSSARY.md)),
   a sneak peek at real rows. The prompts say when each look fits:
   `describe_dataset` and `value_shapes` for the shape of a dataset without
   a value, and `preview_rows` for a sneak peek at real rows when the
   person wants one.
6. The prep agent's consent box says truthfully which tools send values.
   `preview_rows` sends the first rows of a dataset with actual values.
   `tabulate_column` sends a column's values with their counts, and
   `analyze_gld_classification` sends the ISIC or ISCO codes that match no
   code list. `profile_dataset` and `compare_datasets` send the smallest,
   largest, mean and median of a column. `read_document` sends a
   plain-text file as it is and `search_document` sends the text around
   each match, so on a .csv, .tsv or .txt dataset they send its rows. The
   reports hold values too: `dataset_profiles.json` holds the summaries of
   each column, and the `variable_completeness` reports hold the distinct
   values of the categorical columns. In wba, `read_file` sends any file
   as raw text, a dataset included. The prompts, the tool descriptions,
   the READMEs, SECURITY.md and GLOSSARY.md say the same. These tools
   still do what they did. The owner checked them and keeps them as they
   are.
7. The gateway client does not follow a redirect. The openai library
   follows redirects by default, so a redirect from the gateway could
   send a request to another host. Now the request stops at the gateway.
8. The doc-check classifier's default model is the gateway's default,
   `gpt-5.6-sol`. It was `claude-opus-5`, which the gateway does not
   serve.

**Why it changed.** The owner's company is strict about a model reading
survey data. He asked to remove the personal-key option "so that never
happens", and he asked for tools that show the shape of the data without
a value. He checked the data policy himself, and he keeps the tools that
send values, `preview_rows` included, so that the agent can do what it
did before.

**What you will see differently.** A machine without `WB_TEAM_NAME` gets
the sentence above and no model step, no agent and no chat. A command line
that says `--provider anthropic` is refused. In the chats, the model uses
`describe_dataset` and `value_shapes` for the shape of a dataset, and
`preview_rows` when you ask to see real rows. The prep agent's consent box
lists every tool that sends values, `preview_rows` first. The tests
`Codes/readiness/tests/test_gateway_only.py` and
`Codes/readiness/tests/test_value_free_tools.py` hold these rules. One of
them fails if a non-test file under `Codes` or `wba` imports the
Anthropic SDK, reads its key, or offers that provider again, and another
fails if `preview_rows` leaves a tool list or stops sending its rows.

## 2026-09-18: You read every flag before you type yes, and the report shows the key path

**Commits:** [f9a7f2c](https://github.com/gronert-m/gld-ai-agent/commit/f9a7f2c), [e7ca209](https://github.com/gronert-m/gld-ai-agent/commit/e7ca209)

**What changed.**

1. **The flags before every typed yes.** Every panel that asks you to
   type yes before a key, a merge, a keep rule or a Stata run now lists
   each flagged key column of the steps it approves. Each line names the
   dataset, the column, the [flag](GLOSSARY.md) and the model's reason
   for keeping the column. A flagged column of a link shows the model's
   reason for putting the column in its universe. A key with no flag
   adds no line. This holds for the pipeline's panels before each Stata
   run, for each keep question, and for the four gated tools of the prep
   chat: `set_assembly_step`, `set_merge_keep`, `write_assembly_do` and
   `run_assembly_do`. When the prep chat sets a key that keeps a flagged
   column, its panel lists the flag and says that no model gave a reason
   for it. No model request is added.
2. **The report shows the whole path.** `assembly-plan.md` ends with a
   section on the keys, one part per dataset, also when no plan was
   built. Each part gives the key and its status, each flagged key column
   next to the key with its flag and the model's reason, the
   identification universe as a table, the test plan, and the
   [key path](GLOSSARY.md): every attempt in order, with the model's
   reason and the outcome in counts. `assembly-plan.json` carries the
   same records.
3. **Link flags.** A merge step that joins on a link now keeps the flags
   of the link, and the step's note names them. The link field that
   holds the model's universe reason is now called `universe_reason`, so
   it no longer carries the same name as the key record's flag reason,
   `model_reason`.
4. **A merge on columns of the same name is measured before it becomes
   a step.** When the two sides share no value, the dataset is left out
   with the status `no_value_overlap`, as a link already was. Before this
   change the plan could write a merge that matched no row. A merge whose
   sides share a value still plans as before. The prep chat applies the
   same block: a change that makes a merge match no row, such as putting
   such a dataset back with `set_assembly_step`, is refused before any
   question, and the plan stays as it was.
5. **The period column of the appends comes from the model.** The key
   after the appends takes a period column only when the master's
   identification universe gives it the role `period`, no block stops
   it, and every slice holds it as one value. The block on fractional
   values now holds here too. No word list chooses a key column any
   more: the append step no longer adds `month` by its name, and a
   period column with another name, such as `ronda`, is added when the
   model gives it the role.
6. **The status words.** A dataset with no universe from the model now
   says "the model submitted no identification universe for it, and no
   rule filled in". A dataset whose universe is empty no longer says
   that every column of it was refused. When the master has no key, the
   plan's reason and the comment at the top of `assembly.do` name its
   status, such as `no_universe_from_model`.
7. **The prep chat's text and tools.** The prompt no longer says that a
   characteristic of the person is refused in code. It carries the key
   rule as the key agent reads it: the roles, the four flags and the four
   measured blocks. `describe_datasets` shows each column's role in the
   universe and its flags. `measure_key`, `explain_duplicates`,
   `compare_columns` and `measure_link` name the flagged columns.
   `explain_duplicates` ranks the columns of the universe and names the
   sampling unit by its role. `measure_link` also says when the two sides
   share no value.
8. **Small text fixes.** Flag (b) now says that a domain code in the key
   of a lookup of another kind is flagged too. The quantity flag reads
   "the values read as a continuous quantity" where it said "the values
   say its values read as a continuous quantity".

**Why.** The owner's rules: word checks are flags, and only measured
facts block; "every key attempt carries the LLM's reason, and the report
shows the whole path"; a flagged column in an accepted key is never
hidden from the person. The checker of the flags change listed these
gaps.

**What you will see differently.** Panels and keep questions for a plan
whose keys keep a flagged column have a block that starts "Flagged key
columns. A flag never stops a column." `assembly-plan.md` is longer: it
ends with a "Keys" section. A merge that would match no row is left out
with `no_value_overlap`. On 33 test surveys the plans are the plans of
e12fc20. The one text that changed is the reason of a dataset whose
universe is empty (point 6). Survey data values still never reach a
model, a panel or a report.

**A note on the tests.** 40 tests were added in
`Codes/assembly/tests/test_key_report.py`. 28 of them fail at e12fc20.
12 pass there by design: they are guards, or they test the direction that
must not block correct work (a key with no flag adds no line, a normal
merge still plans, a named period column with the role is still added).
One of the 40 runs the THA survey end to end in real Stata and is
skipped on a machine without Stata.

3 existing tests changed what they assert, and each says why in a note
that starts with "CHANGED (2026-09-18, key report)":

- `test_the_rule_can_be_read_at_any_time` in
  `Codes/assembly/tests/test_key_columns.py` held `describe_allowed` to
  the key agent's text. The prep chat's text now differs in two
  sentences, so the test holds the roles, the flags and the blocks to
  one text.
- `test_a_flag_never_stops_a_join_and_the_link_carries_it` in
  `Codes/assembly/tests/test_key_flags.py` read the link field
  `model_reason`. It reads `universe_reason` and checks that the old
  name is gone.
- `test_the_prep_prompt_names_the_tables_and_the_rules` in
  `Codes/readiness/tests/test_prep_chat.py` looked for the phrase
  "sampling and household identification" from the removed paragraph.
  It looks for the rule text that replaced it, and checks that the old
  refusal is not claimed.

One sentence left the entry of 6fa9853 below: it said that one exception
remained and that a later change would fix it. This change fixes it.

## 2026-09-18: Stata does every merge, and you type what each merge keeps

**Commit:** [4411373](https://github.com/gronert-m/gld-ai-agent/commit/4411373)

**What changed.** Python plans the assembly and Stata does it. Python no
longer appends, merges or saves a dataset.

1. The pandas run is gone. The assembly step measures the keys and the
   links with counts, builds the plan, and writes `assembly.do`. Each
   merge in the plan keeps the `_merge` counts that `measure_link`
   expects, so Stata's counts can be compared with them.
2. `assembly.do` holds every append and merge, with the type fixes, the
   leading-zero fixes and the renames. After each merge it writes the
   counts of `_merge == 1`, `_merge == 2` and `_merge == 3` to the log on
   lines that start with `GLD_STEP`, applies the keep rule, and drops
   `_merge`. After each append it writes the rows added. It ends with a
   save to the survey's real Work folder:
   `<harmonized folder>/Work/harmonization-readiness/assembly/assembled.dta`.
   The save never names the short drive alias Y, even when prep runs on
   it. Right before the save, one `capture mkdir` line per level creates
   that folder when it is missing, so you can run `assembly.do` by hand
   in Stata before the pipeline saved anything. Stata creates the folder
   in the pipeline's runs too. Python creates no folder for the save.
3. After a typed yes, Stata runs `assembly.do` as a check run that saves
   nothing. The pipeline reads the log: whether the run succeeded, the
   error code and Stata's error line when it did not, and the counts of
   each step. A 1:1 or m:1 merge whose key is not unique stops Stata with
   r(459), and the screen says "the key is not unique in <file>, so the
   merge is not appropriate" and names the step. Stata can wrap this
   message over two lines in its log, so the pipeline reads the whole
   message, and each run sets Stata's line size to 255. When the log
   does not say which file holds the repeated key, the sentence names
   both files and says that the side is not known.
4. For each merge, the screen shows the three counts and a suggestion,
   and you type what to keep: `3`, `1 3`, `2 3` or `1 2 3`. The
   suggestion is never applied without your answer. An empty or wrong
   answer is asked again once, and a second one stops without saving.
   The rules go into `assembly.do` as `keep if inlist(_merge, ...)`.
   The check run keeps every row, so a keep rule that drops rows changes
   the counts of the merges after it. Before the pipeline asks about such
   a merge, Stata counts again with the rules typed so far, after its own
   typed yes. Each question therefore shows the counts that the final
   run uses. If you decline that count, nothing is saved, and the table
   notes that the old counts of the later merges no longer hold. Each
   rule records the counts it was typed from, in
   `assembly-plan.json` and in a keep-rule table in `assembly-plan.md`.
   After one more typed yes, Stata runs the final `assembly.do` and saves
   the dataset. The screen gives the rows, the columns and the path. If
   the final run counts a merge differently from the counts its rule was
   typed from, the step gets a note and the board asks for a review.
5. The table has ten columns: step, operation, input, key, `_merge==1`,
   `_merge==2`, `_merge==3`, rows after, keep and note. The first row is
   the master. A note appears only when something needs a look, for
   example when Stata's counts differ from the plan's.
6. In the prep chat, `run_assembly` and `test_assembly_do` are gone.
   `run_assembly_do` runs `assembly.do` in Stata and reads the counts
   back. `set_merge_keep` sets the keep rule of one merge and rewrites
   `assembly.do`. Both ask for a typed yes. When a rule was typed from
   counts that an earlier rule can change, `run_assembly_do` runs a check
   run with every rule applied and saves nothing. The answer names each
   step whose counts changed, so you can type its rule again. A rule set
   before any Stata run counted its step never reaches a save: the next
   `run_assembly_do` is a check run, and its answer gives the counts of
   that step and asks for the rule again.
   `set_assembly_step` now measures a change with counts only, and a
   change clears the keep rules. The readiness chat refuses these tools,
   and wba does not borrow them.
7. Stata found a fault that the pandas run hid. When a column is in both
   files, stored as a number in one and as text in the other, Stata's
   merge stops with r(106). `assembly.do` now drops the using file's copy
   of that column before the merge, and the master keeps its own column.

**Why.** Angelo said: "the goal is to create a do file that will
merge... so i think the testing should be done using stata not python,
and nothing should be saved using python, nor should it be saved in Y".
He asked for the `_merge` counts of each merge and for a keep rule that
he types.

**What you will see differently.** The assembly step asks two Stata
questions instead of one save question, and one keep question per merge.
A keep rule that drops rows before a later merge adds one more Stata
question, for the count again. No `assembled.dta` appears beside the
reports. Stata saves it in
`Work/harmonization-readiness/assembly`. A new prep run removes the
`assembled.dta` of the earlier run there, with the plan it was made from,
as it removed the old one beside the reports. A run without Stata on the
machine writes the plan and `assembly.do` and runs nothing.

## 2026-09-18: Word checks become flags, only measured facts block, and the model reasons its way to a key

**Commit:** [41881ba](https://github.com/gronert-m/gld-ai-agent/commit/41881ba)

**What changed.**

- The code no longer stops a key column because of its words. What the
  code reads from the name, the label, the role or the category texts of
  a column, and the spread test on its values, is now a
  [flag](GLOSSARY.md). A flag never stops a column. There are four kinds:
  a characteristic of the person, an industry, occupation or education
  code, money or an amount or a rate, and values that read as a quantity.
  The code also reads the category texts now: an unlabelled column with
  the categories Male and Female gets the flag for a characteristic of
  the person.
- A flag is always visible. The view that the model reads marks it
  "flag: <reason>". `measure_key`, `explain_duplicates` and
  `compare_columns` name the flagged columns in their answers. The key
  record, its universe table and each link carry the flags.
- A key that keeps a flagged column needs a [flag reason](GLOSSARY.md).
  `submit_key` has a new input, `flag_reasons`: one sentence for each
  flagged column. Without it, `submit_key` refuses the key, names each
  flagged column with its flag, and asks for the sentence. The key record
  keeps each flag with the model's sentence, so a person reads both.
- Only [measured blocks](GLOSSARY.md) stop a key or a join: a key that
  repeats is recorded as not unique, a join that would be
  [m:m](GLOSSARY.md) is never made, a join whose two sides share no value
  is never made, and a column with fractional values is never a key
  column. A [person's decision](GLOSSARY.md) lifts only the last one.
- The model reasons its way to a key. `submit_universe` has a new input,
  the [test plan](GLOSSARY.md): the key sets that the model plans to
  test, in order, and why. `measure_key` and `explain_duplicates` have a
  new input, `reason`: why the set is worth testing, or what the last
  result taught. The session keeps the [key path](GLOSSARY.md) of each
  dataset: every attempt in order, with the tool, the columns, the
  reason, the flags and the outcome in counts. A refused attempt is on
  the path too. A missing reason is recorded as "no reason given", so an
  old caller still works. The key record carries `test_plan` and `path`.
- Two new functions, `key_agent.path_lines` and
  `key_agent.universe_lines`, give the path and the universe as plain
  text for the report. Each line of the path gives the model's reason
  before the result, in the order of its thinking. The report does not
  call them yet.
- The prompt tells the model how to work: give the test plan with the
  universe, test the smallest set first, call `explain_duplicates` when a
  key repeats and reason again, give a reason with every attempt, and
  explain each flag it keeps. It also tells the model to test the design
  variables first. When a design variable and a flagged column both make
  the key unique, the model keeps the design variable. This is advice,
  and the code refuses nothing for it. The prompt is shorter: 627 words,
  where it had 740.
- The rule text speaks to the model as "you". It says that the money flag
  reads the name as well as the label.
- The prep chat asks the same code for its rule, so it follows the same
  rule now. It refuses a column with fractional values, and it measures
  a flagged column. It does not show the flag in its answers or its
  questions yet. Every change in the prep chat still waits for a typed
  yes.

**A decision for Angelo: the fourth block.** You named three measured
facts that block: a key that is not unique, an m:m join, and a join whose
two sides share no value. This change keeps a fourth one: a column with
fractional values is never a key column. The number of values with a
fractional part is counted in the data, and a decimal key does not merge
safely in Stata. A person's decision still lifts it. If you want it to be
a flag, the change is in `key_columns.block`.

**Update, 2026-09-18: decided.** Angelo decided to keep the fourth block
("Yes block it"). A column with fractional values stays a block, and a
person's decision still lifts it. No code changed.

**Why.** Angelo wrote: "a lot of this involves semantics, and the code,
idk the safety checks could just cancel out a lot of valuable things
because it didnt understand it". He also wrote: "the LLM also reasons
whats the path for identifying the set... what it would test and if the
test fails with duplicates, LLM reasons again". He approved the proposal:
word checks become flags, only measured facts block, and every key
attempt carries the model's reason.

**What you will see.** The key agent's first message says "flag: ..."
where it said "never a key" or "never in the primary key". A column such
as "Household ID received", "Value of the stratum" or "jobno | Job number"
can now key a file, and the key record says why. The report files do not
show the path yet. On 22 test surveys the plans are the same as at
6fa9853. Survey data values still never reach a model. Only names,
labels, category texts and counts do.

**A note on the tests.** 35 tests were added: 32 in the new
`Codes/assembly/tests/test_key_flags.py`, 2 in the new
`Codes/assembly/tests/test_key_plans.py`, and
`test_a_characteristic_is_measured_now` in
`wba/tests/test_wba_borrowed_tools.py`. 29 of them fail at 6fa9853. Six
pass there by design: five guard the blocks that 6fa9853 already had,
and one checks that the 22 plans are the plans of 6fa9853.

54 existing tests changed what they assert. 50 are in
`Codes/assembly/tests` and one is in `wba/tests`. Each of these 51 says
why in a note that starts with "CHANGED (2026-09-18". Most of them
asserted a refusal read from a word, and they now assert a flag with the
same words. Three tests of the prep chat in
`test_primary_and_join_keys.py` now expect a question to the person where
they expected a refusal.

The other 3 changed tests are in `Codes/readiness/tests/test_prep_chat.py`,
which another build owns, so they carry no note there. Two of them now
check `wage` and `income`, whose decimal values the block stops, where
they checked `age`, `sex` and `educy`. The third compares the chat with
`key_tools.decide_column`, which reads the values, where it compared the
chat with `key_columns.decide`, which does not.

wba borrows the prep chat's `measure_key`. Its test
`test_a_characteristic_is_still_refused_as_a_key` expected `age` to be
refused. It is now `test_a_decimal_column_is_still_refused_as_a_key`,
and it asks for `wage`, whose decimal values the block stops. The new
wba test `test_a_characteristic_is_measured_now` checks that `age` is
measured.

---

## 2026-09-18: The model chooses the key candidates, and three vetoes stay in code

**Commit:** [6fa9853](https://github.com/gronert-m/gld-ai-agent/commit/6fa9853),
on the branch `feat/looser-key-rules`.

**What changed.** The assembly step no longer uses a word list to choose
the columns a key may use. The key agent's model chooses them.

- The model now reads every variable of every dataset before it measures
  anything: the name, the label, the Stata storage type, whether the
  values are whole numbers, the distinct count, the missing count, and
  the text of each category, such as 1 = "Municipal" and 2 =
  "Non-municipal". All of it is metadata. No data value goes to the
  model. The view shows no role for any variable, so the model decides
  from what it reads.
- The model's first job is the [identification universe](GLOSSARY.md) of
  each dataset. It submits it with a new tool, `submit_universe`: the
  variables that identify or locate a record in the sample design, each
  with a role and a one-line reason. There is a new role, "area type",
  for municipal or non-municipal and urban or rural. The model then
  measures keys inside that universe only.
- No rule fills in. When the model is unavailable, or it submits no
  universe for a dataset, that dataset gets the new status
  `no_universe_from_model` and no key.
- Three [hard vetoes](GLOSSARY.md) stay in code as a last safety check.
  A characteristic of the person (sex, age, education, employment, wages,
  industry, occupation, marital status, migration) is never part of the
  primary key of a survey file. A column whose values are not codes is
  never a key. A label that speaks of money, an amount or a rate refuses
  the column. A veto never adds a column and never picks one. The view
  marks a vetoed variable "never a key" or "never in the primary key".
  The key tools run the vetoes themselves before they measure, also when
  a caller hands in its own list of columns, so no caller can pass a
  vetoed column into a measurement.
- A characteristic of the dwelling (rooms, roof, tenure) and a sampling
  weight are no longer vetoes of their own. The model leaves them out, and
  a decimal weight is stopped by its values.
- A person can overrule a veto on one column of one dataset. The code
  takes these decisions as `overrides` on `KeySession` and on
  `run_key_agent`, and every place that uses one says
  "[person's decision](GLOSSARY.md)".
- Each dataset's key record, and so `assembly-plan.json`, carries the
  universe table: the variable, the role, the reason, the source (model
  or person), the veto if one stops it, and the person's decision if one
  overruled it.
- The links read the universe too. A column outside a universe never
  joins another dataset.

**Why.** Angelo wrote that the identification rules were too strong. The
word list refused real identifiers, such as an "Area" variable with the
categories Municipal and Non-municipal, and an agent asked to do the
same work by hand found them without the rules. He asked that the model
read the variable list and choose "the universe of variables for
candidate".

**What you will see.** The key agent's first message is longer: it lists
every variable, with its counts and categories, where it listed only the
columns the word list let through. On the test surveys, the plans are the
same as before when the model chooses what a careful reader would. On
a survey whose household number counts inside each area, the key now
holds the area, where before no key of that file was unique. A dataset
the model skips is left out of the plan with the status
`no_universe_from_model`. The universe comes from the key agent's own
turns, so the step makes no new paid call.

**A note on the tests.** 57 tests were added: 37 in the new
`Codes/assembly/tests/test_key_universe.py`, and 20 in the key test
files. 28 existing tests changed what they assert, and each one says why
in a note that starts with "CHANGED". Most of them asserted the role a
word list read from a name; the role now comes from the model. Others
asserted a refusal that is no longer a veto: an unlabelled `v37`, a
"Household size" column, a dwelling characteristic, a sampling weight
named `weight`, and the province code `cwd` in the prep chat without a
do-file line. One of the 28 is in
`Codes/readiness/tests/test_prep_chat.py`: `compare_columns` reads a join
column, and veto (a) guards the primary key, so the test checks `wage`
there in place of `age`.

---

## 2026-09-18: A failed label step now says why on the screen

**Commit:** [ae2e247](https://github.com/gronert-m/gld-ai-agent/commit/ae2e247)

**What changed.** Seven changes, one for each cause that the reviews found.

1. The FAILED line on the screen now gives the error in one sentence.
   Before, it said only "See the summary for the error". The line also
   says if the model call failed or if the model answer was invalid, as
   the table does. The screen cuts a long error after 200 characters, and
   `metadata/label-summary.md` keeps all of it. A character that the
   console cannot show, such as a Thai letter, prints as a code like
   `\u0e02` and does not stop the run.
2. One variable without a label no longer rejects the whole model answer.
   If the model marks an "unsure" item with an empty or null label, the
   step drops that item with the note "the model gave no label" and keeps
   the other labels. A "sure" item must still give a label.
3. A PDF with a broken character map no longer stops the step. Such a
   PDF can put half of a character in the text, and the step could not
   send that text. The step now replaces the broken character.
4. A document that Windows cannot find the real path of is skipped with
   a note. An example is a OneDrive file when OneDrive is not running.
   Before, it failed the whole dataset.
5. Before the model call, the step now makes sure that it can create its
   report files in the output folder. The label step's file names are
   longer than the label check's names. If the path is too long, or if
   OneDrive refuses a new file, the dataset stops before any billable
   call, and the screen names the file. Before, the call was paid for and
   the answer was lost.
6. When the step asks the model to correct an answer, it now sends the
   model's earlier answer to the bank gateway as plain text. The old form
   was not a form the gateway accepts, so the correction request could
   fail.
7. The check in point 5 no longer stops the step when OneDrive refuses to
   delete the empty file it just created. The folder took the file, and
   that is all the check asks.

**Why.** On the laptop, prep on THA_2003_LFS-Q1 printed "D02: label
proposals FAILED. See the summary for the error." The reason was only in
`metadata/label-summary.md`. The real error text from that run is still
unknown. The next run shows it on the screen.

**What you will see.** A FAILED line that names the error, for example
"D02: label proposals FAILED. The model call failed: ModelCallError: bank
gateway sign-in failed: ..." (this example is invented). A dataset where
the model found one label and not the other now shows "proposals". The
variable without a label is under "Dropped from the model's answer" in
`document_label_proposals.md`.

## 2026-09-18: The assembly step tells a primary key from a join key

**Commit:** [4de7574](https://github.com/gronert-m/gld-ai-agent/commit/4de7574)

**What changed.** The assembly step now treats two jobs of a key as two
things. A [primary key](GLOSSARY.md) identifies the rows inside one
dataset. A [join key](GLOSSARY.md) connects two datasets, may repeat on
one side, and may carry another name on each side.

- The key rule reads the purpose of the key and the role of the dataset.
  An industry, occupation or education code never identifies a person,
  but it may key a [lookup table](GLOSSARY.md) of its own kind and join a
  survey file to it. The GLD geography names `subnatid1`, `subnatid2`
  and the rest are geography, and `subnatid2_prev` is the previous coding
  of level 2.
- GLD labels name an industry or an occupation code by its job, as in
  "ISIC code of primary job 7 day recall" or "Branch of economic
  activity". The words job, work and activity in such a label now say
  which job the code describes, and they no longer refuse the code as the
  employment of the person. Words about the employment itself still
  refuse a column: "hours worked", "employment status" and "type of
  employment" are characteristics, not codes. An education code does not
  get this reading, because education describes the person and not a
  job.
- The prep chat reads a key that identifies rows with the primary-key
  rule, in the role of the dataset. That is the key of an append, and the
  key of a merge on the side that the measured join shows is unique. A
  person cannot make an education code part of a person's key this way,
  but an industry code still joins an industry lookup.
- The label now wins over an identifier-like name. A label that names an
  amount of money, a rate, a currency or a characteristic of the
  dwelling refuses the column. The currency names come from the ISO 4217
  list in `currency_names.yaml`. The values count too, in any language:
  a number column with a fractional value, or with values that read as a
  continuous quantity, is refused as a key.
- The classification has seven new words for tables that are not survey
  modules: `lookup`, `crosswalk`, `geography-lookup`, `industry-lookup`,
  `occupation-lookup`, `education-lookup` and `aggregate`. Such a table
  is never the master while a survey file exists.
- The step proposes a [link](GLOSSARY.md) between differently named
  columns only with evidence: the same name, a line of the survey's own
  harmonization do-file such as `gen subnatid2 = cwd` ([mapping
  evidence](GLOSSARY.md)), or one specific code on both sides of a
  classified lookup. The do-files are read, never changed, and nothing
  outside the survey folder is read. A new free tool, `measure_link`,
  counts a candidate join on both sides, and every m:m join is refused.
- The plan stores the master's key columns and the using file's key
  columns apart. The run and `assembly.do` rename the using file's key to
  the master's name before the merge, so Stata gives the run's result.
- Every status says what really happened: `unique_primary_key_found`,
  `candidates_measured_not_unique`, `no_allowed_candidate` or
  `candidates_not_measured` for a dataset, and `join_key_names_differ`,
  `no_value_overlap`, `unsafe_many_to_many` or `needs_mapping_evidence`
  for a link.

**Why.** On a THA survey the step said that `changwad_subnatid2_prev.dta`
had "no unique ID key ... so there is nothing to join on". That was not
true. The rule refused both of its columns before anything was measured,
and the plan could only join columns with the same name, so it could not
join the survey's `cwd` to the crosswalk's `subnatid2`. The rule also
read `baht`, a wage per hour or month, as a period, and `house`, a rent
in baht, as a household identifier.

**What you will see.** On a survey like that one the table shows a step
such as `cwd = subnatid2` with a note that gives the do-file line and the
overlap measured before the plan. A dataset left out of the plan says its
status in its note, and the note never claims a measurement nobody made.
The prep chat has `measure_link`, `compare_columns` takes a second column
name, and `set_assembly_step` takes `using_key` for the using file's key
columns. The classification asks the model again once for each survey,
because its word list changed.

**A note on the tests.** 94 tests were added in
`Codes/assembly/tests/test_primary_and_join_keys.py`. One of them holds
that a column in a dataset's primary key is still offered as a link
candidate, so the cwd link does not depend on which columns the agent
put in the key. Sixteen of them
cover the job labels and the prep chat keys, and one checks that the
plan and the do-file write "an industry table" and "an occupation
table". The GLD job labels join a
survey file and key their own lookup, but they never key a survey file.
A person file with those labels joins an industry lookup and an
occupation lookup m:1. The chat refuses an education code in the key of
an append and in the key of a 1:1 merge of two person files, and it
refuses an occupation code as the key of a household master in a 1:m
merge. It still accepts a key of identifiers, a household key in a 1:m
merge, and a lookup join on an industry code. Two assertions in `Codes/assembly/tests/test_key_agent.py`
changed. A dataset whose measured key leaves duplicates now reports
`candidates_measured_not_unique`, where it said `duplicates_left` or
`no_key_found` before, because the owner's specification names the
statuses.

## 2026-09-18: The prep agent and wba can change the pipeline's code by pull request

**Commits:** [8ad34d3](https://github.com/gronert-m/gld-ai-agent/commit/8ad34d3), [582af26](https://github.com/gronert-m/gld-ai-agent/commit/582af26)

**What changed.** The prep agent and wba have eight new tools. They change
the pipeline's own code through a
[pull request](GLOSSARY.md) on GitHub, and only when you ask for a
[code change](GLOSSARY.md).

- `start_code_change` makes a [working copy](GLOSSARY.md) outside your
  checkout and outside the survey, on a new
  [agent branch](GLOSSARY.md) `agent/<name>`. It starts from the branch
  your checkout is on, as GitHub has it.
- `read_code_file`, `write_code_file`, `replace_code_text` and
  `list_code_changes` work only in that copy. They refuse `runs/`, `.git`,
  hidden folders, data files, binary files and text shaped like a key or a
  token.
- `run_code_tests` runs pytest in the copy, with a time limit.
- `propose_code_change` commits, pushes the agent branch and opens a pull
  request after one typed yes. It refuses when the last test run failed or
  when a file changed after it.
- `run_code_tests` asks a typed yes before each run. The box shows the changed files and the first lines of the change. The tests run the code the agent wrote, with your rights, so each run is your call. Git's sign-in helper is switched off for the run, so a test cannot ask Git for your GitHub sign-in.
- `merge_code_change` merges the pull request on GitHub into the
  [merge target](GLOSSARY.md) you name. After you type the branch name, it runs the proposal's test selection on the merged code, and merges only when the tests pass. You
  must type the target branch name, not yes. It refuses `main` unless the
  setting `GLD_CODE_CHANGE_ALLOW_MAIN` allows it.

Six tools ask nothing: `start_code_change`, the four editing tools and
`run_code_tests`. The four editing tools touch only the agent's copy.
`start_code_change` makes the copy. It also writes a worktree record and the
fetched branches into your checkout's `.git` folder, as Fetch origin does.

`run_code_tests` is different. It runs the code the agent wrote, with your
rights on the laptop. That code can change any file you can change, the
running checkout too. It can also read the saved GitHub sign-in. The filter
on the test output catches a token only in its plain shape. See
[SECURITY.md](SECURITY.md), section 3d.

`run_code_tests` needs pytest in the Python that runs the chat, so `pytest`
is now in `Codes/readiness/requirements.txt`. The first run of
harmonization-prep or harmonization-readiness installs it, as it installs
the other packages. When pytest is missing, for example in wba, the tool
says how to install it and runs nothing.

The readiness stage and the doc-check agent do not have the tools. They
answer that a code change belongs to harmonization-prep or wba. Every
proposal and every merge is recorded in `code_changes.jsonl` in
`~/.gld-readiness`, and in the survey's data log when there is a survey.

**Why.** Angelo asked: "ok can we also give the agent a chance to change the
code in github?" Then he said: "yes, i want the prep agent and the wba to
access this tool, can we? then give it ability to merge into the branch we
specify".

**What you will see.** When you ask the agent to change the code, it makes
the change in its own copy, runs the tests, and shows you a box with the
branch, the changed files and the test result. After your yes, you get a
pull request. To test it, click Fetch origin in GitHub Desktop, switch to
the agent branch, and run harmonization-prep. To merge it, tell the agent
the branch, and type that branch name in the box. Then click Pull origin in
GitHub Desktop. Your checkout does not change before that. If git is not on
PATH, the tools use the git that GitHub Desktop ships. The watcher log never
becomes part of a change. A merge works when the watcher logged to the agent
branch and to the target, and the target keeps its own log.

---

## 2026-09-18: The label step no longer fails on every dataset after the long-path fix

**What changed.** The label step and the profile build load their path
helper when Python first loads them, not when the step runs.

**Why.** The prep runner puts the varprofile folder on Python's search
path only while it loads the label step, and removes it afterwards. The
long-path fix of the same day loaded its helper later, when the step ran,
so the label step failed with "No module named 'long_paths'" on every
dataset that needed a label.

**What you will see.** The label step runs again. A dataset with missing
variable labels gets its proposals instead of FAILED.

---

## 2026-09-18: The chat measures with Python and runs Stata only to test assembly.do

**Commit:** [be4b39a](https://github.com/gronert-m/gld-ai-agent/commit/be4b39a)

**What changed.** The chat has no free-form Stata any more, in the
readiness stage or in the prep stage. The tools `run_stata`,
`record_hypothesis` and `record_outcome` are gone. If the agent asks for
one of them, the chat answers that it is retired and runs nothing. The
agent now explores the data with the Python tools: `profile_dataset`,
`describe_datasets`, `measure_key`, `explain_duplicates`,
`compare_columns` and `read_pipeline_file`. They are free and local, and
they ask you nothing.

The prep chat has one new tool, `test_assembly_do`, the
[Stata test of assembly.do](GLOSSARY.md). It is the only Stata left, and
it comes at the end. It needs the assembly plan, an `assembly.do` that
matches the plan, and the assembled dataset that `run_assembly` saved.
If one of them is missing or out of date, it says what to run first and
asks nothing. If Stata is not on the machine, it says so and changes
nothing. Otherwise it asks you one question. The panel shows the path and
the checksum of `assembly.do`, the time limit of 20 minutes, that the raw
Data folders stay read-only, and that the run writes one scratch dataset,
`assembly_do_test.dta`, under `Work`. After your yes, Stata runs that
exact `assembly.do`. Its last line saves to the scratch dataset, so the
Python assembled dataset is never overwritten. Then Python compares the
two datasets: the rows, the columns, and the values of each column after
both are sorted on the plan's key. An empty text cell and a missing value
count as the same, and numbers may differ by a very small amount.

The code that ran the retired tools is deleted:
`SurveyTools.run_stata`, `record_hypothesis` and `record_outcome`, their
tool descriptions, and the code that wrote `merge_investigations.json`.
The Stata guard in `stata_exec.py` stays, because the new test uses it.
The merge playbook and the chat's instructions are rewritten so that
they send the agent to the Python tools.

**Why.** Angelo said: "I dont like that it keeps asking me to run stata
code when it can just more efficiently do this in python and not ask for
my permission." He also said that Stata should run only to test the
data assembly do-file at the end. The prep chat had asked him twice to
type yes for Stata code that only described the files.

**What you will see.** The prep chat measures keys and columns without a
question. When the plan is final, it can offer to test `assembly.do` in
Stata. After one yes, the answer is "match", or the names of the columns
that differ with the number of rows that differ in each, or Stata's error
code and the log lines that name the error. The answer never shows a
data value. The run log gets one line for each test. An old
`merge_investigations.json` stays readable in the chat.

---

## 2026-09-18: The chat agent can read the pipeline's own code, and cannot change it

**Commit:** [f23ed3e](https://github.com/gronert-m/gld-ai-agent/commit/f23ed3e)

**What changed.** The chat agent has two new tools, in the readiness stage
and in the prep stage. `read_pipeline_file` shows one file of the
[pipeline repository](GLOSSARY.md) with line numbers and the total line
count, so the agent can read a long file page by page. `search_pipeline`
finds a word or a name and gives each file and line where it appears, at
most 50 at a time. Both tools only read. They are free, and they ask
nothing. They read `Codes`, `Environment Prepping`, `wba` and the `.md`
files at the top of the repository: the READMEs, this change log, the
glossary and the rest. The agent is told to start with the READMEs, the
glossary and this change log, then to read the code, and to quote the file
and the line.

**What they refuse.** Each refusal gives a short reason. The tools refuse a
path outside the repository, also through `..`, a full path, or a link that
points out, and a path longer than 1,000 characters. They refuse `runs/`
and the run output folders inside `Codes` that git ignores, such as
`Codes/docreview/out`, because their results come from real surveys. They
refuse `.git`, every hidden folder, `__pycache__` and
compiled files, every data file (`.dta`, `.sav`, `.csv`, `.xlsx` and the
other data formats), and every binary file. They refuse every file that
holds a [secret](GLOSSARY.md): a file named like `.env`, `*.pem`, `*.key`,
`credentials*` or `secrets*`, and any file whose text looks like an API key,
a password or a sign-in token. A long value given to a name such as
`token`, `secret`, `api_key`, `subscription_key` or `password` counts, and
so does a Hugging Face token. Such a file is refused whole. The agent never
sees any part of it, and the refusal names only the kind of secret and its
line.

**Why.** Angelo asked: "can we have it access them? but not change them?"
The agent could read the survey and the reports, but not the code that
made them. So it could not say what a step does or why, and it answered
from memory, which is where a wrong answer that sounds sure comes from.

**What you will see.** Ask "what does data-check do with a .sav file?" or
"why did prep refuse this key column?" The agent can now read the README and
the code, and it is told to answer with the file and the line. The code and the documents it
reads go to the model provider, like the reports do, at most 20,000
characters per call. The two tools never change a file: they open every
file for reading only, and nothing they return goes to a tool that writes.

---

## 2026-09-18: A long Windows path no longer reads as outside its own folder

**What changed.** The profile build, the label step and the search for
Data/Stata compare a file with its folder in one spelling of the path. They
used to compare a file's resolved path with its folder's resolved path, and
on Windows the two can come back spelled differently.

**Why.** On the laptop, prep on THA_2003_LFS-Q1 stopped at the profiles with
"Python profile build could not be verified: a Python build artifact
resolves outside the output folder". Nothing was outside. Windows returns a
resolved path longer than 260 characters with the `\\?\` prefix when
long-path support is off, which is usual on a bank laptop, and returns the
shorter folder above it without the prefix. The files five levels below the
build folder crossed 260 characters, so every one of them read as outside.
The label step had the same comparison for the survey's documents, and on a
long path it would have refused every document as outside the survey.

**What you will see.** On a long survey path the profile workbook is built
and published, and the label step reads the documents. A file or a link
that really leaves the folder is still refused.

---

## 2026-09-18: The agents can look into the duplicates a key leaves

**Commit:** [8cf2536](https://github.com/gronert-m/gld-ai-agent/commit/8cf2536)

**What changed.** A new tool, `explain_duplicates`, looks into the
duplicate rows a key leaves in one dataset. The key agent and the
harmonization-prep agent both have it. It answers with counts only, in
five parts:

1. How the duplicate rows group: how many groups there are, how many
   hold 2 rows, 3 rows, and 4 or more, and the size of the largest one.
2. How many duplicate rows repeat another row whole. These are records
   to drop. No column can split them, so a longer key cannot help.
3. How many duplicate rows share the key only because a key column is
   empty in them, and which key column that is.
4. Which allowed column, added to the key, would split the rest: in how
   many groups it varies, and how many duplicates would remain. The best
   column comes first, and at most 10 come back.
5. In how many sampling units the duplicates sit, out of how many. It
   gives a count, never a unit code.

The tool follows the same rule as `measure_key`. A key column must be a
sampling or an identification variable, and a characteristic of the
person is refused in code with the same refusal. It never returns a data
value. It is free and local, and it asks nothing and writes nothing.

The key agent's prompt tells it to call the tool when a key leaves
duplicates, before it guesses the next column. Each call counts against
the cap of 120 measurements, the same as a `measure_key` call. The
readiness agent refuses the tool and points to harmonization-prep, as it
does for the other assembly tools.

The assembly plan now says why a key still leaves duplicates. The note
for that dataset gives the reason from parts 2 and 3. An example is:
"Of those, 36 row(s) repeat another row whole, and 4 row(s) have no
value in hhno." A step with nothing wrong still carries no note.

**Why.** Angelo asked for it. The agents could count the duplicates but
could not look into them. A person then had to open the data to learn
whether the duplicates were copies to drop, rows with an empty key, or a
key that needs one more column.

**What you will see differently.** In the prep agent, ask why a key
leaves duplicates and the agent can answer with the five parts. In
`assembly-plan.md` and on the screen, a note about duplicates that remain
now ends with the reason. The box that opens the prep agent now names
three measurements instead of two.

## 2026-09-18: The harmonization-prep agent

**Commit:** [a8de420](https://github.com/gronert-m/gld-ai-agent/commit/a8de420)

**What changed.** The prep run now ends in an agent of its own, built on
the readiness agent. It is the same chat loop, the same typed-yes gates
and the same run log. What is new is what it can reach.

It reads the two tables the run wrote. `read_classification` says what
each dataset is and which one the code marked the master.
`read_assembly_plan` says the ordered steps, the key of each one, what
each one expects to do to the row count, and which datasets were left
out with the reason. `describe_datasets` says what columns each dataset
holds, what each column is, and whether a key may use it.

It measures. `measure_key` and `compare_columns` are the same two
counting tools the key step uses, behind the same rule: a key column
must be a sampling or an identification variable, and a characteristic
of the person is refused in code. Both are free and local. Neither ever
returns a data value.

It changes the plan, and every change asks first. `set_assembly_step`
changes a key, moves a step, drops a dataset from the plan or puts one
back. Before it asks anything it runs the changed plan on the laptop and
measures every step. A change that makes a join m:m is refused outright,
because such a join invents rows that neither file holds. A change that
stops a step is refused the same way. The panel a person sees carries the
measured plan and the measured row count, not a prediction.
`run_assembly` runs the plan and saves the assembled dataset.
`write_assembly_do` writes or refreshes `assembly.do`. Each of the three
prints the exact change and waits for a typed yes, and each one is
written to the survey's data log. A typed no changes nothing on disk.

The plan, `assembly.do` and `assembled.dta` now carry the same
fingerprint when they agree. A change to the plan gives the plan a new
one, and `read_assembly_plan` then says the two other files are stale
until they are rewritten.

The readiness agent refuses all eight tools. Asking for one there gives
the same answer the merge verbs already give: that belongs to
harmonization-prep, the next stage.

A review of this work found five places where the agent told a person
something that was not true, and all five are fixed.

1. The box that asked to run the plan said that `assembly.do` is written
   either way. In the chat it is not. It now says that `assembly.do` is
   not rewritten by that question and that `write_assembly_do` refreshes
   it behind its own typed yes. The assembly step still writes the
   do-file either way, and its own box still says so.
2. The box that offers the agent said that it never sees a data value.
   That is true of the eight new tools and false of the agent, which
   keeps the readiness tools. It now says that the two readings and the
   two measurements give counts and column types, and it names
   `preview_rows` and `tabulate_column` as the two tools that send real
   values to the model provider when you ask for them.
3. Setting the key of an append step left the plan's own key after the
   appends behind, so the report said one key and counted the repeated
   rows on another. Every append runs on one key, so setting the key of
   one append step now sets the key of every append step and the plan's
   key after the appends. The box says so before you type yes.
4. Dropping the last step said that the run gives 0 rows. A plan with no
   step assembles to the master alone. The box and the answer now say
   that no step is left and give the master's own row and column count.
5. A change asked for with a key and no dataset gave a failed tool. It
   now answers with a sentence that names what is missing.

**Why it changed.** The assembly plan was a report. A person who
disagreed with a key, an order or a dataset had nowhere to say so and no
way to see what a different plan would do. Re-running the whole step to
try one key costs two model sessions. The agent makes the try free and
local, and it makes the try safe, because the plan is measured before
anybody is asked and the join that invents rows cannot be approved at
all.

**What you will see differently.** The prep run ends with a box that
names what the agent can do and then opens it. Run the command again
with `--chat-only` on a survey that already has the reports to open the
agent alone: it runs no step, checks nothing and rewrites nothing. Inside
the agent, ask what the plan says, ask it to measure a key, and tell it
to change one. Each change prints a red box with the measured plan in it
and waits for you to type yes.

---

## 2026-09-18: Two corrections to the assembly step

**Commit:** [6c0312e](https://github.com/gronert-m/gld-ai-agent/commit/6c0312e)

**What changed.** A review of the assembly step found two faults that give
wrong data. Both are fixed, and each fix has a test that fails without it.

1. Two 1:m merges in one plan multiplied the rows. Every merge was decided
   against the master FILE on disk. A 1:m step makes the running master
   repeat its key, so the next 1:m step was really m:m: it paired every
   row of one side with every row of the other. A survey of 10 households,
   30 persons and 60 job records assembled to 180 rows instead of 60, and
   120 of those rows carried an age that belongs to a different person
   than the line number on the same row. The screen said "assembled" and
   "180 matched, 0 + 0 unmatched", and `assembly.do` stopped in Stata with
   an error. Every step is now decided against the running master, which
   is the dataset the earlier steps leave behind. The steps run from the
   coarsest level to the finest, each one on the deepest key both sides
   carry, so the job roster joins on the household AND the person. A step
   that would still be m:m is not planned at all: the dataset is left out
   with its reason, and the run stops such a step if the data turns out
   worse than the keys the agent measured.
2. The using file's columns disappeared without a word. A column the
   master already carried was dropped from the using file before the
   join. On a row both files hold that is right, because the master's
   value wins. On a row that only the using file holds there is no master
   value to win, so the cell was left empty although the source holds a
   value. A household master of 20 households merged with 25 households of
   persons left ten rows with no region. The using file now fills those
   rows, `assembly.do` does the same thing through a renamed copy of the
   column, and the note on the screen names the column and the rows.
3. The fill for fault 2 could itself write wrong data. A column the two
   files store differently, a number in one and text in the other, would
   turn the whole column into text: every row of a master that held the
   number 7 would read "7.0", and Stata refuses the same command with
   r(109). Such a column is now left alone. The master keeps its own
   values and its own type, a row that only the using file holds stays
   empty in that column, and the note and the do-file say so.

**Why it changed.** Both faults produce a saved dataset that looks finished
and is wrong. The first one is the worse of the two: the row count is too
big, the values are mismatched inside a household, and nothing on the
screen asks a person to look. A note that says nothing is worse than no
note at all.

**What you will see differently.**

- A survey with three levels assembles to one row per record of the finest
  level. The step table shows the deeper key, for example `hhid pid`.
- The merges run from the coarsest level to the finest, so a household
  file is merged before a person file. The assembled dataset is the same.
- A dataset that cannot be joined without inventing rows is listed as
  `left out` with its reason, and the board row names it.
- A row that only the using file holds keeps its own value in a column
  both files carry, and a note says how many rows took it. When the two
  files store that column differently, the column is left alone instead,
  and the note says why the rows stay empty.

---

## 2026-09-17: Eight corrections to the assembly step

**Commit:** [6c0312e](https://github.com/gronert-m/gld-ai-agent/commit/6c0312e)

**What changed.** A review of the new assembly step found eight faults.
All eight are fixed, and each fix has a test that fails without it.

1. A join after a padded key matched nothing. A key column can be text
   with leading zeros in one file and a number in another. The step makes
   both sides text and puts the zeros back, and that changes the running
   master. The width of the padding was measured against the master FILE,
   so it was already wrong for every later join on the same column. Three
   files on one household serial gave 0 matched rows out of 40, and the
   saved dataset held the two files side by side with nothing joined. The
   width is now measured on the two sides at the moment of the join, and
   the plan carries the fix into every later step that touches the same
   column.
2. `assembly.do` could not reproduce that fix. The Stata block only
   converted a number into text. A column that was text already was left
   alone, so Stata joined `01001` against `1001` while the run matched
   everything. The block now pads a text column to the same width as
   well.
3. A note said a number the run denied. The sentence "N distinct value(s)
   then lined up" came from the plan's comparison of two files before
   anything ran. On the failure above it said 20 while the join matched
   nothing. The note now reports the rows the join really matched. When
   the plan was not run, it says so and names the file comparison as a
   file comparison.
4. The plan could name a merge Stata refuses. The cardinality read only
   which columns the two keys share. A master whose best key leaves 40
   duplicate rows was still planned as `merge 1:1`, and Stata stops with
   an error on that command. The plan now reads the measured unique flag
   as well, so such a step is planned `m:1`.
5. The mismatch a padded master meets was invisible. The check that runs
   at the join compared the column types only. Two text sides where one
   carries leading zeros passed that check and matched nothing. It now
   reads the leading zeros as well.
6. Three word forms slipped past the refused topics. A key column is
   refused when its label says education, industry or occupation. The
   patterns read whole words, so "years of schooling", "educational
   attainment" and "occupational category" were allowed whenever the
   column NAME looked like an identifier. The patterns now read the stem.
7. The duplicates that remain after the best key were invisible when no
   plan was built. A survey of one dataset that stays duplicated wrote
   the finding to `assembly-plan.json` and nowhere else. The screen, the
   Markdown and the summary board now carry it, because with no plan it
   is the only thing there is to see.
8. The do-file saved a dataset that was never assembled. It ended with
   `save assembled.dta` even when the plan held no step, so it opened the
   master and saved it under another name. It now says there is nothing
   to assemble, and it saves nothing. A key that is not a number is never
   padded either, because padding `AB12` would invent a value.

**Why it changed.** Fault 1 is the one that matters most. The step reported
0 matched rows and a saved dataset of the right size, and both numbers look
like a data problem in the survey. A person would have gone looking for a
coverage gap that does not exist. Faults 2 to 5 have the same shape: the
screen, the do-file and the run have to agree, or the thing a person reads
is not the thing the code did.

**What you will see differently.**

- A survey whose household serial is padded in one file only now assembles
  correctly, and `assembly.do` reproduces it.
- A note on a fixed key column ends with the rows the join matched.
- A step whose master keeps duplicates is planned `m:1`, not `1:1`.
- A run that builds no plan still prints what the key work found, and the
  board row names it.

---

## 2026-09-17: The assembly step: one plan that puts the datasets together

**Commit:** [6c0312e](https://github.com/gronert-m/gld-ai-agent/commit/6c0312e)

**What changed.** `harmonization-prep` has a new step. It runs after the
dataset classification and before the summary board, and it answers the
question a person asks once they know what each file is: how do I put these
files together, and what breaks when I do?

The output is one table, by exception.

| step | operation | input | key | result | note |
|---|---|---|---|---|---|
| 1 | append | `persons_feb.dta` | hhid pid month | 150 rows added, 300 rows now | |
| 2 | merge | `educ.dta` | hhid pid month | 300 matched, 0 + 0 unmatched, 300 rows now | |
| 3 | merge | `hh.dta` | hhid | 250 matched, 50 + 0 unmatched, 300 rows now | [1] |

A step where the join held, nothing was unmatched, no duplicate was created
and no type had to be fixed carries no note. A note on the screen means a
person has to look. The same table and the same notes go into
`assembly-plan.json` and `assembly-plan.md`.

The step works in four parts.

1. **The keys.** A key is the set of columns that identifies a row. Nothing
   in a file says which columns those are, so a bounded agent session
   proposes a key per dataset and the code measures it. The agent has three
   tools and none of them returns a value: it proposes columns by name and
   reads back counts. The session stops as soon as every dataset has a key,
   and it cannot spend more than 40 model requests, 120 key measurements or
   600 seconds. A dataset it cannot solve does not stop the rest.
2. **The rule about key columns**, which is enforced in code and not in the
   prompt. A key column must be a sampling or an identification variable:
   the sampling unit, the stratum, the geography, the household serial, the
   schedule or interview number, the visit or round, the period slice, or
   the roster line number inside the household. Everything else is refused,
   above all a characteristic of the person: sex, age, education,
   employment, wages, industry, occupation, marital status and migration.
   Each column is read from its name AND its label, so a survey that spells
   its household serial `hhno` is read from the name and one that spells it
   `v01` is read from the label. A column neither explains is refused.
3. **The plan**, built in code. The period slices of the master's own module
   are appended first, in period order, starting from the master. Then every
   remaining dataset is merged onto the master on the columns its key shares
   with the master's, at the level the keys imply. A dataset that cannot be
   joined is left out with its reason.
4. **The run and the do-file.** After a typed yes every step runs locally
   with pandas, and the run measures the matched rows, the unmatched rows on
   each side, the duplicates created, the rows lost to a missing key value,
   and any type or leading-zero mismatch it had to fix. The assembled
   dataset is written to `assembled.dta` beside the other prep outputs.
   `assembly.do` reproduces exactly those steps in Stata, in the same order,
   with the same keys, one comment per step.

**Why it changed.** The classification step says which file is the master.
It does not say how the other files attach to it, and that is the work a
harmonizer actually has to do. Doing it by hand means guessing a key,
running a merge, reading `_merge`, and starting again. The guessing is
where the hours go and where the silent mistakes come from: a key that
looks unique on one file and is not unique after an append, a code held as
text on one side and as a number on the other so that every row reports
unmatched while the data is fine, a household file that covers fewer
households than the person file.

The key columns are decided in code rather than by the prompt because a
prompt is advice. A model that ignores advice builds a key out of age and
sex, the key looks unique on the file in front of it, and the merge is
wrong in a way nobody sees.

**What you will see differently.**

- A new step called `assembly` on the screen and one new row on the summary
  board. It asks before it spends, like the classification step:
  `--assemble-live` is the consent without a keyboard, and `--no-assemble`
  skips the step.
- The consent box states the worst case honestly: 64 sends. The request cap
  of 40 is read before each turn, and the turn that crosses it can still run
  up to 24 tool rounds before it ends. This loop makes no repair call and no
  transport retry, so nothing multiplies that number.
- A second question, after the plan is on the screen, asks to run the plan
  and save the assembled dataset. That question spends nothing. Without the
  yes the plan, the notes and `assembly.do` are still written, and no
  dataset is saved.
- Four new files in the survey's prep folder: `assembly-plan.json`,
  `assembly-plan.md`, `assembly.do` and, after the yes, `assembled.dta`. A
  run that skips the step removes all four, so a plan from an earlier run
  can never read as today's.

---

## 2026-09-17: Four corrections to the dataset classification step

**Commit:** [c1681fa](https://github.com/gronert-m/gld-ai-agent/commit/c1681fa)

**What changed.** A review of the new dataset classification step found four
faults. All four are fixed, and each fix has a test that fails without it.

1. A month held as a word picked the wrong master. A period column can hold
   `January` instead of `1`. The code put the values in order by their
   letters, so `April` came before `January`, and the earliest month lost.
   The value is now read as a month, a quarter, a round or a number before
   anything is compared. When the files of one group do not all sit on one
   scale, for example one holds the month as a word and another holds it as
   a number, the append rule now narrows nothing and prints no reason. The
   same mixture used to stop the whole step with a message nobody can read.
2. A raw variable name could still reach the screen. Each dataset's note
   ends with the GLD concepts the dataset holds. A concept was dropped only
   when every word in it was a raw variable name, so `vocational training
   field in voc7` kept `voc7`. The note under the table then said `voc7` was
   removed while `voc7` was three lines above it. A concept is now cleaned
   word by word, exactly as a note is.
3. A date column could hide the real slice marker. Only the first
   period-named column was examined. A file with `week`, which holds many
   values, in front of a constant `month` reported no period at all, and the
   append rule silently did not fire. Every period-named column is now
   examined, the constant one wins, and a column with more than 60 distinct
   values is read as a date.
4. A skipped step left the previous run's table on disk. The two report
   files were removed only on the path that rewrote them at once. A run
   with `--no-classify`, a declined question, no backend, or a broken
   module left `dataset-classification.json` and `dataset-classification.md`
   in place, where they read as today's table and could name datasets the
   survey no longer holds. The removal now happens first, on every path.

**Why it changed.** Faults 1 and 3 give a wrong master with nothing on the
screen to show it. The master decides which file a person opens first, so a
wrong one that looks right is worse than a step that says it cannot decide.
Fault 2 breaks the one promise Angelo made about a note, that it names GLD
concepts and not raw variable names. Fault 4 is the hazard the repo already
guards for the label summary.

**What you will see.** A survey whose month column holds a word now names the
earliest month as the master. A survey whose files disagree about how they
store the period gets a master from the next rule down, and the note says
that rule instead of claiming an earliest period. No raw variable name
appears in any note. A run that skips or declines this step leaves no
classification table behind. The consent box gives the worst case: six sends
for the one question, because a reply the schema refuses costs a repair
call and a call that fails on the way is sent again.

**A note on the tests.** 18 tests were added. No existing assertion changed.

---

## 2026-09-17: Prep says what each dataset is, and which one is the master

**Commit:** [c1681fa](https://github.com/gronert-m/gld-ai-agent/commit/c1681fa)

**What changed.** Harmonization-prep has a new step, dataset classification.
It runs after the labels are written and before the summary board. It prints
one table with four columns: dataset, classification, position, note.

The classification says what the dataset is, in at most 20 characters. It is
built from a fixed list of words in
`Codes/assembly/classification_vocabulary.yaml`: module words such as `labor`
and `educ`, subset words such as `over-15` and `household-only`, period words
such as `january-only` and `q1-only`, and `all-in-one` for a survey delivered
as a single file. Two modules join as `educ & labor`. A module and a subset
join as `labor over-15`.

A model picks the words. The code checks every word against that list. A word
the list does not hold is kept, and the note says it is the model's own word.
The step counts those words, so you can see which word the list is missing and
add it.

The position marks one dataset `M` for master and every other dataset `U` for
using. The code chooses the master, not the model, so the same survey gives the
same answer on every run. The rules run in this order: the earliest period of
an append pair, then the file carrying the sampling variables, then the
household level over the person level, then the bigger sample, then over-15
over under-15, then the first file name.

The note cell holds a number. The words sit under the table, one note per
dataset, numbered in table order. Each note names about five GLD concepts. A
note that carries a raw variable name loses that word, and a separate note says
which words went.

**Why it changed.** Before a person merges or appends a survey's datasets they
must know what each file is and which one to open first. That knowledge lived
in people's heads and in file names. The table writes it down, and the master
rule writes down the order Angelo works in: append the period slices first,
then merge.

The master is computed in code on purpose. A model asked the same question
twice can answer it twice differently, and the first file of an assembly is not
a thing that may change between runs.

**What you will see.** A new step on the screen, `dataset classification`, and
a new row on the summary board. It asks before it spends, as the label step
does. `--classify-live` answers yes without a keyboard. `--no-classify` skips
the step and makes no model call.

One model call covers the whole survey. The call sends metadata only: file
names, row counts, variable names and their labels, how many categories each
categorical variable has, and whether the file carries sampling variables,
identifiers and a period variable. No data value and no category value is sent.

The answer is kept on disk. Run prep again on an unchanged survey and the step
says the answer came from the cache, makes no call, and costs nothing.

Two new files land beside the other prep reports: `dataset-classification.json`
and `dataset-classification.md`. The Markdown carries the same table and the
same numbered notes as the screen.

**A note on the tests.** Two test helpers in
`Codes/readiness/tests/test_run_harmonization_prep.py`, `run_full` and
`run_main`, now pass `--no-classify` on the command line they drive. That is
the only change to them. No assertion in any existing test changed. Without
the flag those runs would stop at the new question, because they drive the
whole command without a keyboard.

---

## 2026-09-17: Prep stops after the labels, and a value is no longer a label

**Commit:** [c1f3c6b](https://github.com/gronert-m/gld-ai-agent/commit/c1f3c6b)

**What changed.** Harmonization-prep now runs six steps and stops. It checks
that data-check and doc-review are clean, builds the variable profile and the
categories profile, counts the variables and the categories that carry a label,
proposes VARIABLE labels from the survey's own documents, writes the accepted
labels into blank workbook cells, and prints the summary board.

Everything after the labels is gone. The removed steps are the relationship
classification, the dataset interpretation, the static dataset-relationships
scan, the assembly agent and its Stata verification, the applicability sweep
that searched for GLD variables, and the finalize step that wrote its results
into a workbook. Their modules, their flags, their reports, their board rows
and their tests are removed with them. The whole `Codes/relationships` folder
is gone, and so are `variable_applicability.py`, `assembled_applicability.py`
and `workbook_applicability.py` in `Codes/varprofile`.

The model no longer proposes CATEGORY labels. The count of categories with and
without a label stays exactly as it was. An earlier run left label-proposal
reports on disk that can still hold category labels. Those labels are now
ignored everywhere, in the pipeline and in the chat, so a report already in a
survey's metadata folder offers less than it used to. A category label that
comes from a source file, and not from a model, still loads and still writes.

A category label that only repeats its own value no longer counts as a label.
The value `01` with the label `01` counts as MISSING, and so does the value
`01` with the label `1`. The comparison strips the white space at both ends,
ignores capitals, and reads both sides as numbers when both sides are numbers.

**Why.** The steps after the labels spent money and a person's reading time on
answers nobody used. A proposed category label costs a model call per dataset
for a guess a person still has to check one code at a time, so it is counted
and reported instead. The value-as-label bug was worse than a waste: the
profiler copied each string value into its own label cell, so a string-coded
variable read as fully labelled when nothing described it. Across the 21
readable .dta files in this repository, that turned 54 of the 74 "labelled"
category rows into what they are, unlabelled, out of 116 category rows in
total. On the five fixtures under Codes/varprofile/tests/fixtures/dta the
change is 5 of 25 labelled rows, out of 40.

**What you will see.** Prep ends after the workbook write, and the board has
four rows at most, one for each step that can report a finding. The closing
line of a clean harmonization-readiness run no longer sends you to prep for
dataset relationships. It names the profile, the label check and the variable
labels. These flags are gone and now fail with an error:
`--applicability-live`, `--no-applicability`, `--assemble-live`,
`--no-assemble`, `--classify-live`, `--no-classify`, `--interpret-live`,
`--no-interpret`, `--verify-assembly` and `--write-assembly`. The remote
mailbox no longer accepts the `dataset-relationships` command, and the only
billable consent it records for prep is `labels`. The chat no longer offers
the `interpret_datasets` tool, and the survey board no longer has a
relationships column. In the workbook, a category whose label was only its own
value now shows an empty `value_label` cell, and the unresolved counts rise
accordingly. Raw data are untouched, as before.

**Coming next.** A later build adds a new step 6, dataset classification, right
after the labels. The summary board becomes step 7. The new step prints one
table: dataset name, a classification of at most twenty characters, the
position (M for the one master, U for each using file), and notes on what the
dataset holds.

---

## 2026-09-17: Show the permanent Work location for prep outputs

**Commit:** [f88b816](https://github.com/gronert-m/gld-ai-agent/commit/f88b816)

**What changed.** Prep's workbook locations and saved profile logs now point to
the harmonized survey's `Work/harmonization-readiness` folder. Windows still
uses a temporary drive shortcut internally to avoid long-path errors.

**Why.** A drive letter such as `X:` made it look as though metadata was saved
outside the survey, and references using that shortcut stopped working after
prep closed it. The files were already stored under Work, using the same folder
selection as readiness.

**What you will see.** Messages show the permanent folder, workbook choices and
profile log links remain usable after the run, and saved profile logs no longer
refer to the temporary shortcut. Existing report folders and workbook reviews
stay in place.

---

## 2026-09-17: Explain each dataset, flag special releases and review shared variables

**Commit:** [108c84c](https://github.com/gronert-m/gld-ai-agent/commit/108c84c)

**What changed.** The relationship report now starts with an inventory of what
each dataset contains. It adds an overall judgment, revised/duplicate/combined-file
flags, and a recommended master with its selection criterion. Shared variables,
including weights, are compared locally only when documentation identifies how
records should align. Unchecked values remain explicitly unverified.

**Why.** Survey structure and file versions answer different questions. A revised
release or an already combined file should be visible before deciding how to
assemble the survey. Shared names or labels do not prove that values agree, and
choosing a master must not silently discard another population or sample.

**What you will see.** A dataset table first, then the relationship judgment and
review tables. Each recommendation names its evidence and limits. Agreement,
differences, missing values and records that could not be aligned are distinguished.
The agent still does not search for merge keys or execute an assembly; a human
decides what to do about flagged issues.

---

## 2026-09-17: Describe dataset relationships before deciding how to assemble them

**Commit:** [f7d5933](https://github.com/gronert-m/gld-ai-agent/commit/f7d5933)

**What changed.** After label completion, default prep now classifies named groups
as modular, rotation panel, pooled cross-section, a combination, or uncertain.
It distinguishes questionnaire modules from supporting code and name lookup
files. The agent reads workbook labels and documents, cites the evidence it
actually retrieved, and records questions for a human. It has no tools for
finding merge keys, testing joins, reshaping records or building an assembly.

**Why.** Understanding how files relate should not require solving every assembly
problem. Repeated identifiers do not establish a panel; that classification
requires documentation evidence. Unclear relationships can remain uncertain and
still provide a useful review report.

**What you will see.** A compact relationship table and a saved explanation of
each group's basis, sources and open questions. A combination names its component
relationships. The mailbox and follow-up chat show classification results without
presenting old assembly outputs as current. `--classify-live` authorizes this paid
step; assembly remains a separate explicit `--assemble-live` request. A session
that fails or stops before submitting a report is not reported as completed.

---

## 2026-09-17: The chat can ask what a file really is, and a data file answers with facts only

**Commits:** [55d98d1](https://github.com/gronert-m/gld-ai-agent/commit/55d98d1), [49ac64f](https://github.com/gronert-m/gld-ai-agent/commit/49ac64f)

**What changed.** The chat has a new tool, `inspect_file`. You can ask it
about one file inside the survey, and it answers with the facts of that
file: the size, the checksum, the kind of file the bytes show, whether the
content is text or binary, and a short look at the content itself. You can
ask for the text, for the bytes in hexadecimal, for the readable pieces
inside a binary file, or for the facts alone. The tool only reads. It never
writes, renames, converts or unpacks anything, and it asks no question,
because there is nothing to approve.

One rule sits on top of it. You see the content of a text file and of a
document: a PDF, a Word, Excel or PowerPoint file, an OpenDocument file, an
RTF file or an image. Every other binary file answers with the facts alone:
its type, its size and its checksum, with a note that says why. The rule
names what may show its content, and not what may not, because a list of
data formats is never complete. `.sas7bdat`, Parquet, Feather, RDS and
dBase files hold survey values too, and a renamed one carries no extension
and no folder to give it away.

Three more kinds of file answer with the facts alone, whatever you ask
for, and the answer says why:

1. A file under a `Data` folder, at any depth and in any spelling of the
   name, a trailing dot or space included.
2. A file with a survey data format in its name: `.dta`, `.sav`, `.por`,
   `.sas7bdat`, `.xpt`, `.rds`, `.rdata`, `.parquet`, `.feather`,
   `.nesstar`, `.nsdstat`, `.dbf`, `.tab`, `.dat`.
3. A link that points at either of the first two. The tool reads the
   place the link really goes, and not the name of the link.

A document under `Doc` still answers in every form.

**Why it changed.** A survey often holds a file that no reader in this
pipeline opens, or a file whose name does not match its content. Until now
the chat could only guess at such a file. The rule exists because survey
data values stay on this computer. A dump of the bytes of a `.dta` would
carry the answers of real people to a model, so the tool refuses to produce
one, and the refusal is in the tool and not in the model's instructions.

Points 3 and 4 of the rule are there because a name is not proof. The tool
was built to answer a question about a file whose name may be wrong, so a
rule that trusts the name would fail on exactly the files the tool is for.
The tool now checks the answer it got back, after it opened the file, and
not only the name you typed.

**What you will see.** Ask the chat what a file is, and it tells you,
with the checksum you can check by hand. Ask it about a dataset, and it
gives you the same facts plus one sentence that says no content was
returned because the file holds survey data. Ask it about a file that is
really a dataset in disguise, and you get the facts, the name of the real
format, and the same sentence. A file outside the survey, a path that
climbs out of a folder, and a link that points out of the survey are all
refused with a plain sentence. The two planning agents that read a survey
without a person at the keyboard do not have this tool at all.

---

## 2026-09-17: The doc check reads DDI codebooks and 16 more formats, and says why a file is unreadable

**Commits:** [4808cd0](https://github.com/gronert-m/gld-ai-agent/commit/4808cd0), [cd9dbdd](https://github.com/gronert-m/gld-ai-agent/commit/cd9dbdd)

**What changed.** The doc check now reads the content of these formats:
`.xml` (for example a DDI codebook), `.tsv`, `.md`, `.html`, `.htm`,
`.asc`, `.rtf`, `.odt`, `.pptx`, `.json`, `.yaml`, `.yml`, and the
syntax files `.do`, `.ado`, `.dct`, `.sps` and `.sas`. Before, it rated
each of them unsupported and never opened them. The reader is
`Codes/docreview/doc_readers.py`. It gives each piece of text its place
in the file, such as an XML path, a slide number, or a row and a column.
Images still are not read, because the doc check does not run OCR.

Every unreadable file now carries a reason. The reason says what the
check found: the parser error of a damaged file, the lock of an
encrypted file, the missing package, the size limit or the format
behind an unsupported file, or that a file holds no text. The formats
the doc check read before (`.pdf`, `.txt`, `.csv`, `.dcf`, `.xlsx`,
`.xlsm`, `.xls` and `.docx`) get reasons too. Their statuses do not
change.

`.doc` and `.ppt` stay unsupported, because no reader on this machine
opens them. They now get their own reason. The doc check still offers
to convert a `.doc` to `.docx` and a `.ppt` to a PDF.

A valid `.rtf` or `.odt` now reads, so the doc check no longer offers to
convert it. It still offers to convert a damaged one. An encrypted `.odt`
is not offered either, because no converter knows the password. At
6b92710 the doc check offered to convert every `.odt`, the encrypted ones
included. The chat's `convert_document` still converts any `.rtf` or
`.odt` when a person asks. A `.rtf` or `.odt` original that a failed
tidy-up left beside its `.docx` is no longer offered for the archive,
because the original now reads. Both copies are then classified, and
their proposed names differ by extension.

A file above 50,000,000 bytes still rates unsupported in every new
format, a DDI `.xml` codebook included. The reason now gives the size,
for example "Unsupported: the file is 55,000,164 bytes, above this
reader's limit of 50,000,000 bytes."

The chat's `read_document` reads `.xml`, `.html`, `.htm`, `.asc`,
`.rtf`, `.odt`, `.pptx`, `.yaml`, `.yml` and the syntax files through
the same reader. Each piece of text starts with its place. When a file
does not read, the answer gives the status and the reason. For a `.doc`
or a `.ppt` it names `convert_document`. `.txt`, `.csv`, `.tsv`, `.md`,
`.log` and `.json` still show their raw text, exactly as at 6b92710. The
reader leaves out the values true, false and null, and every location
uses characters of the reply, so the raw text is the better view of a
flag file such as `proposed_actions.json` or of a long table. A first
piece of text that is longer than the whole reply, such as 40 very long
syntax lines, now shows its start instead of an empty reply.

**Why.** The doc check reported a DDI `.xml` codebook as unreadable, and
it said only "unsupported". A person could not tell a damaged file from
a locked file, or from a format the check did not read. Angelo asked
for the content of these formats to be read, with OCR left out.

**What goes to the model, and what it costs.** A file in a new format
that reads now goes to the classifier as text, the same way a `.docx`
does. That is a billable model call the first time, because no earlier
run asked about that file. These formats send text to the model:
`.xml`, `.tsv`, `.md`, `.html`, `.htm`, `.asc`, `.rtf`, `.odt`, `.pptx`,
`.json`, `.yaml`, `.yml`, `.do`, `.ado`, `.dct`, `.sps` and `.sas`. The
text is cut at the same `text_max_chars` limit as every other converted
format (40,000 characters). A `.tsv` also keeps the sheet limit of the
first 30 rows and 20 columns, so it sends no more cells than a `.csv` of
the same table. (The one exception is a table whose cells hold many quote
characters, which a `.csv` writes twice.) A `partial` file, where some parts did not parse,
goes to the model too, and the notes say what did not parse. `.doc`,
`.ppt` and every unreadable file still go to nobody.

The formats read before send exactly the same text as before. A test
builds their packets and compares each packet digest with the value
that commit 6b92710 computed. The saved classifier answers stay valid,
because nothing in their key changed: the file hash, the model, the
prompt version, the page policy and the contracts are the same. A
survey whose Doc folder holds many files in the new formats sends more
files per run, and the run limit `cost.max_files_per_run` (50) still
refuses a run above it.

The rating runs on every file on every run, so its reading has a byte
limit. For a file in a new format, the rating reads at most the first
2,000,000 bytes of the file, or of the unpacked parts of an `.odt` or a
`.pptx`. A `.yaml` or `.yml` file gets 250,000 bytes, because the YAML
reader is slow. The rating also stops after 200 pieces of text or 20,000
characters, whichever comes first. A file that holds no text within its
bytes rates `partial`, which is not an unreadable status, and its note
says where the reading stopped. The packet for the model and the chat's
`read_document` read the same bytes, so a file whose text starts after
them gets no packet. Its screen note then says "no substantive text
extracted (0 non-whitespace characters, minimum 40); the reader stopped
after scanning 2,000,000 bytes (max_scan_bytes=2000000), so the file
holds more than it read", and a person reviews it. An XML element whose
text is longer than the limit still gives the start of its text.

Without this limit, a hostile or odd file cost a lot. On this Mac, with
made-up test files just under the 50 MB size limit, one rating of a file
of empty XML elements took 38 seconds, a JSON file of empty lists took
40 seconds and 3.1 GB of memory, a zipped `.odt` of 119 KB that unpacks
to many spaces took 3.2 GB, and a `.pptx` whose slide list repeats one
slide ran for more than 60 seconds. With the limit, the same 69 made-up
files, among them these, a 45 MB data `.tsv`, a 45 MB SDMX `.xml` and
syntax files in Windows code pages, rated in 15 seconds together. The
slowest single rating took 1.05 seconds (49 MB of opening `<p>` tags
in an `.htm`). The largest memory use was 155 MB (a `.pptx` with 50,000
slides, where the zip directory itself takes most of it). The rating
and the packet of one file together took at most 2.11 seconds and
170 MB. These numbers come from made-up files on one Mac, and a slower
laptop takes longer.

The place in front of each piece of text has a length limit too. A key,
a tag or a name keeps at most 80 characters of the place, and the whole
place keeps at most 512 characters. A cut shows "...". A long place keeps
its end, which is nearest the text, and a JSON or YAML place also keeps
its start, such as `$`. Before this limit, every piece of text held its
own copy of its place. On this Mac, a made-up JSON file with one key of
1.5 MB above 20,000 values took more than 2.4 GB of memory to build its
packet, and a made-up XML file of 250 nested tags of 3,500 characters
took 19.9 seconds and 2.3 GB. With the limit, each of the four made-up
files of this kind (one long JSON key, deep long JSON keys, a long YAML
key and deep long XML tags) rated, built its packet and read in the chat
in at most 0.3 seconds and 80 MB each. Because the places are shorter,
a packet now holds more pieces of text within its 40,000 characters. A
file whose place was so long that it left no room for its text now sends
its text to the model. For example, a made-up XML file whose first
element has a `name` of 1.5 MB built no packet before, and now it builds
one.

A short place stays a place a person can use. Two long keys, tags, names
or values that are the same for their first 80 characters would get the
same place. The second one, and every later one in the same object or
element, now carries a number. An XML tag or attribute name gets `[2]`,
and a JSON or YAML key gets `['the cut key' #2]`. The number of a key
goes inside the brackets, because `[2]` after a key already means item 2
of the list under that key. Before this change, 4,111 pieces of text of
one made-up JSON file carried one place, and a reviewer could not tell
two cited fields apart. Now all 4,111 places differ.

An `.odt` or a `.pptx` with more than 120,000 zip members, or with a zip
directory larger than 16,000,000 bytes, now rates unsupported. The reason
gives the count or the size and the limit, for example "the zip package
lists 565,463 members, above this reader's limit of 120,000 members".
The check reads only the end of the zip file and the headers of the zip
directory, and it also counts the members when the zip directory states a
smaller count than it holds. A real Office or OpenDocument file has a few
hundred members. Before the check, a made-up `.pptx` of 48.5 MB with
565,463 empty members and one slide took 385 MB of memory to rate and
451 MB to build its packet. Now it takes at most 0.05 seconds and 55 MB
in the rating, the packet and the chat. A made-up `.pptx` with 120,000
members still reads, in 0.73 seconds and 145 MB for the packet. The
`.docx` path did not change, because a test pins its packets to 6b92710.
A made-up `.docx` with 565,463 empty members still takes about 350 MB of
memory to rate, which is a known limit.

A zip entry also carries an extra field, and an entry whose extra field is
larger than 4,096 bytes now makes the package unsupported. Python's
`zipfile` copies the rest of an extra field once for every record in it,
so the cost grows with the square of the length of the field. A made-up
`.pptx` of 248 members with 243 extra fields of 65,532 bytes stays under
the member limit and under the directory limit. It took 2.90 seconds to
rate and 5.81 seconds to build its packet, and an `.odt` of the same
shape cost the same. Now each of them takes at most 0.07 seconds in the
rating, the packet and the chat. A real zip entry has an extra field of a
few dozen bytes, and a made-up package with entries of exactly 4,096
bytes still reads.

The check reads every end record that can state the size of the zip
directory: the end record, the zip64 record that lies before the locator,
and the zip64 record at the offset the locator gives. It takes the largest
count and the largest size, and it walks the entry headers from each start
that one of them gives. A made-up `.pptx` of 200,005 entries put the truth
only in the record at the locator's offset. The Python of this machine
(3.12.8) reads the record before the locator, so it refused the file with
an error, but a Python that reads the record at the locator's offset
would have built 200,005 member objects. The verdict no longer depends on
the Python version.

The encoding check got faster too. A text file that is valid UTF-8 no
longer runs the encoding detectors at all. The result is the same,
because UTF-8 was always tried first. For a file in an old code page,
the detectors now read a 100 KB sample of a large file instead of 1 MB.
A made-up 3.7 MB Spanish `.sps` in Windows-1252 took 4.2 seconds to rate
and now takes 0.6 seconds. The rating of the older `.txt` and `.csv`
files uses the same check, so a UTF-8 `.txt` or `.csv` no longer runs
the detectors either, and its status is the same. A test still proves that the packets of
the older formats did not change.

**What you will see.** The review table, the audit log, the screen note
and `doc_check_screen.json` give the reason, for example:
"cut.xml: file unreadable. Corrupted: the XML does not parse: no element
found: line 1, column 36." or "Industry_code.doc: file unreadable.
Unsupported: a legacy Word file (.doc), and no reader on this machine
opens it. Save it as .docx and run again." The readiness summary table
shows the reason beside `file_unreadable`. A DDI codebook shows in the
table as a readable file with a type, for example `Codebook`, and a
proposed name such as `GEO_2024_LFS_Codebook-Main.xml`. The column names
of the review table and the keys of the screen JSON did not change. A
reason names the kind of error and its place, and it does not quote the
text of the file. A damaged YAML file gives, for example, "the YAML does
not parse: mapping values are not allowed here (line 2, column 17)". A
YAML value that does not match its tag gives "the YAML does not parse: a
value does not convert to its type: ValueError (line 1, column 4)". An
XML file that declares an unknown encoding gives "the XML does not parse:
the XML declaration names an encoding that this reader does not know
(LookupError)". A damaged HTML file gives, for example, "the HTML stops
parsing: unknown status keyword in marked section (line 1, column 1)".
Before, these reasons could quote a value, a tag, an encoding name or a
keyword from the file, and the reason goes into the evidence and the
readiness summary.

---

## 2026-09-17: Check complete person records and produce a reproducible assembly do-file

**Commits:** [9915351](https://github.com/gronert-m/gld-ai-agent/commit/9915351), [e0a8a19](https://github.com/gronert-m/gld-ai-agent/commit/e0a8a19)

**What changed.** Assembly plans now state the person and time identifiers, all
population sources, weights and sampling fields. Local tools test identities,
reshape multiple activities without losing them, and compare a combined file with
each source it replaces. Labels are read from the profile workbook with their
source and uncertainty. Schemas, local tools and model instructions are separate
files. Prep also generates a Stata do-file and can run it to check the result.

**Why.** A wide file may omit people or questions. Repeated records can represent
activities or panel periods, not duplicates. Proposed workbook labels must remain
available without overwriting raw data or being mistaken for confirmed labels.

**What you will see.** Person or person-period outputs, source flags, population
counts, explicit reasons for exclusions, and weight-review warnings. The do-file
uses folder macros. Its receipt distinguishes generation from actual successful
Stata verification. GLD matching follows assembly and retains uncertain labels.
A failed rerun cannot reuse a previous success. Requested Stata verification
reports a failure if the watcher's remaining time cannot accommodate it, while
keeping the generated do-file. Rotation-design documentation analysis remains
a later step.

---

## 2026-09-17: Data/Archive is the place for retired data files

**Commits:** [8672731](https://github.com/gronert-m/gld-ai-agent/commit/8672731), [9964824](https://github.com/gronert-m/gld-ai-agent/commit/9964824)

**What changed.** The folder convention now names `Data/Archive` in the
master folder, directly inside `Data`, beside `Data/Original` and
`Data/Stata`. It matches `Doc/Archive`. It holds data files retired
from the current delivery, such as an earlier delivery or last year's
`.dta`. A person creates it when it is needed, and the chat can create
it after a typed yes. The pipeline files nothing into it. The data
check never reads its files. It counts them and writes the count on
one line. A folder spelled with other capitals, such as `Data/archive`,
still counts.

`Data/Archive` is the only data archive. A folder named archive, in
any capitals, inside `Data/Original` or `Data/Stata`, at any depth, is
a misplaced archive. `Data/Stata/archive` and `Data/Stata/2022/archive`
are both misplaced. The data check now tells the person to move its
files to `Data/Archive`. The chat refuses to move a file into such a
folder or rename a file inside one. It also refuses to create one, to
convert, split, or merge a file into one, and to convert a Nesstar
container into one. For a Nesstar conversion without an output folder,
the chat judges the default folder, `Data/Stata` beside the source.

**Why.** Retired data had no agreed place, so people made folders such
as `Data/Stata/archive` by hand. The data check did not see a folder
beside `Data/Original` and `Data/Stata` at all, so a reader could not
tell that one was there. Angelo decided that the archive folder belongs
directly inside `Data`, and not inside `Data/Original` or `Data/Stata`.
The steps do not skip a folder named archive inside `Data/Original` or
`Data/Stata`, so its files stay in the run until a person moves them. One place for retired data keeps every step
and every person in agreement about what is retired.

**What you will see.** When the folder exists, the data check screen
and `data_check.md` show one line: "Data/Archive holds 3 archived
file(s). This check does not read them." (The number 3 is an example.)
A folder with other capitals adds "Data/archive should be named
Data/Archive. Rename the folder when convenient." `data_check.json`
gains `archived_data`, with the folder name and the file count, or
null when there is no folder. A folder named archive inside
`Data/Original` or `Data/Stata` is still not looked in and still
counted, and its line now ends with "Archive folders belong directly
in Data. Move these files to Data/Archive." A subfolder with another
name, such as `Archive_2022`, keeps the plain line. A skipped folder
with a folder named archive deeper inside names it on its line, for
example "It holds the archive folder 2022/archive. Archive folders
belong directly in Data. Move the files of that folder to
Data/Archive." `data_check.json` lists those folders under
`archives_inside`. When a row carries an archive instruction, the table
introduction in `data_check.md` adds "Move the files of a folder named
archive to Data/Archive instead." None of these lines puts the survey
in REVIEW. A survey without the folder gets the same report as before.

When a person asks the chat to move a file into a misplaced archive,
the chat asks no question and changes nothing. It answers, for
example: "refusing: GEO_2024_LFS_V01_M/Data/Stata/hh.dta would land in
GEO_2024_LFS_V01_M/Data/Stata/archive. Archive folders belong directly
in Data. The convention place is GEO_2024_LFS_V01_M/Data/Archive.
Nothing changed." (The survey name is an example.) A move into
`Data/Archive` works after a typed yes, and so does a move out of a
misplaced archive into `Data/Archive`. The chat no longer converts a
document at any depth below `Data/Original` or `Data/Stata`, such as a
corrupted `.xls` at the top of `Data/Original`, because it would keep
the original in an archive folder beside the file. A person saves a
readable copy by hand and moves the original to `Data/Archive`. The
chat also refuses to create a folder path that puts a master or
harmonized folder inside a `Data` or `Doc` folder, such as
`Data/Stata/GEO_2024_LFS_V01_M/Data/Archive` in a chat opened on the
master folder. A Stata run from the chat cannot be refused by folder
before it runs. If the run adds a file inside a
misplaced archive, the answer names the file and says where it
belongs. The chat instructions now carry the rule, so the chat tells
the person to move such files and never proposes an archive folder for
data anywhere else.

The other steps skip the archives too. The label search, the
completeness check, the profiles, the relationship step, and the
interpretation step never read or list `Data/Archive` or
`Doc/Archive`. When the survey has more than one `Data/Stata` folder,
the steps use the one nearest the master folder, and never one inside
an archive. A folder named archive inside `Data/Original` or
`Data/Stata` is not skipped by these steps. Until its files move, it is
an ordinary folder for the label steps. The steps skip a `Data/Archive`
inside a survey copy below those folders, because their skip rule
matches any `Archive` folder directly inside a folder named `Data`.
Move its files to `Data/Archive` to take them out of the run. The chat refuses to create
`Data/Archive` inside the harmonized folder, because that folder holds
outputs.

## 2026-09-17: The assembly agent no longer fails with a 400 after a file lock

**Commit:** [4a157f3](https://github.com/gronert-m/gld-ai-agent/commit/4a157f3)

**What changed.** Every tool call from the model now gets an answer,
even when the tool or the step after the model reply fails. Before a
retry, the chat answers each call that the failed attempt left open.
The assembly agent's journal and its two report files,
`assembly_agent.json` and `assembly_agent.md`, get three write
attempts each. A write that still fails is reported and does not stop
the session. When a phase is already finished, a failed reply is not
sent again. The failure text now names the first error and the last
error, and the report lists every provider error, also the ones that a
retry recovered from.

**Why.** On the laptop, OneDrive locked the journal file. The write
failed after the model had asked for a tool, so that call never got an
answer. The model gateway refuses a request that holds an unanswered
call, so every retry failed with "BadRequestError: Error code: 400 ...
No tool output found for function call". The report showed only that
400, and the lock that caused it was lost. The same gap existed for
the other two providers. After a pause at the round limit, a Claude
session also sent two user messages in a row, which the API refuses.

**What you will see.** A locked file no longer ends the session. If the
journal cannot be saved, the prep screen shows one line with the count
and the error. If a report file cannot be saved, the screen shows
"assembly_agent.json could not be saved: ..." and the session result
stays the same. When a session does fail, the reason reads "First
error: ...; last error: ...".

## 2026-09-17: The Doc archive folder is now named Archive

**Commit:** [36e6bc1](https://github.com/gronert-m/gld-ai-agent/commit/36e6bc1)

**What changed.** The folder that holds the originals of converted
documents is now `Doc/Archive`, with a capital A. The pipeline creates
it under that name, and the screens, the chat, the READMEs, and the
folder convention all name it that way. A survey that already has a
lowercase `Doc/archive` folder keeps it. The pipeline moves files into
that folder and never makes a second folder beside it.

**Why.** The other two Doc subfolders, Questionnaires and Technical,
start with a capital letter. The archive folder now matches them.

**What you will see.** A new archive folder appears as `Doc/Archive`.
If a survey has a lowercase folder, the doc check counts its files as
before and adds one note: "Doc/archive is named in lowercase; the
convention is Doc/Archive. Rename the folder when convenient." The
note does not put the survey in REVIEW.

## 2026-09-17: A code correspondence table is filed as a classification

**Commit:** [5c27567](https://github.com/gronert-m/gld-ai-agent/commit/5c27567)

**What changed.** A correspondence table is a table that maps the codes
of one classification to another. The classifier prompt now tells the
model to file it as a classification. A table of occupation codes gets
an `Occ-Class-` name, and a table of industry codes gets an
`Ind-Class-` name, even when one side is ISCO or ISIC. It never gets an
`ISCO-####-` or `ISIC-R#-` name. A table that maps occupation codes to
industry codes still gets an `Other-` name. The classifier prompt is
now version p4.

**Why.** The old prompt told the model that such a table is "other".
The GFFS naming convention has no `Other-` prefix. It says that
`Occ-Class-` and `Ind-Class-` hold any occupation or industry
classification not based on ISCO or ISIC. Because of the old rule,
India's table from NCO 1968 to NCO 2004 was renamed
`IND_1999_EUS_Other-01.pdf`. A versioned ISCO or ISIC name is still
wrong for such a table, because the table maps between versions and
names no single one.

**What you will see.** A table of this kind gets a name like
`IND_1999_EUS_Occ-Class-NCO1968-NCO2004.pdf` in Doc/Technical. The
GFFS convention file and the list of document types now say the same
thing. Saved model answers from the old prompt are not used again.
The next live run pays once more for each document it sends to the
model.

## 2026-09-17: The conversion step no longer calls the data ready

**Commit:** [08863c7](https://github.com/gronert-m/gld-ai-agent/commit/08863c7)

**What changed.** When nothing is left to convert, the readiness run now
says "every source file already has its .dta." It used to say "the data
is ready." When data-check has already flagged something, the next line
names that finding in the same words the summary board uses.

**Why.** The old line came from the conversion plan alone. It did not
read the data-check findings. A survey with unreadable files was told
the data was ready, and the verdict at the end of the same run said a
person was needed. Both screens read the same report, so one of them
was wrong.

**What you will see.** No readiness claim at the conversion step. Open
data-check findings appear there in yellow, and the verdict at the end
of the run stays the only place that calls the data ready.

## 2026-09-17: A Stata run no longer waits for a click to finish

**Commit:** [ce1171a](https://github.com/gronert-m/gld-ai-agent/commit/ce1171a)

**What changed.** The data conversion in harmonization-readiness and the
Stata profile builder now start Stata with `/e` on Windows. They used
`-b`, which is Windows batch mode with a closing dialog. The Stata tool,
the assembly verification, and the folder alias check already used `/e`.

**Why.** Under `-b`, Stata finishes the do-file and then shows a dialog.
Stata does not exit until someone clicks OK, so PowerShell waited too.
The run looked frozen after every conversion.

**What you will see.** A conversion finishes and the run moves straight
on to the next step. Nothing changes on the Mac, where Stata keeps `-b`.

---

## 2026-09-17: Assemble survey samples and modules before finding GLD variables

**Commit:** [27bb3aa](https://github.com/gronert-m/gld-ai-agent/commit/27bb3aa)

**What changed.** Prep first asks an agent to describe every dataset's module,
population, period and observation unit, then propose named merge and append
steps. Local tools check and execute the complete plan. GLD variables are
suggested only in the resulting datasets, independently for each output, and
saved to a separate workbook with the contributing raw columns recorded.

**Why.** Choosing datasets from their GLD variables could favor a wider file
and overlook a complementary sample or period with similar columns. A proposed
relationship or successful script check also did not prove that all intended
records were actually assembled.

**What you will see.** A table of dataset roles and named groups, explicit
issues when a safe assembly cannot be established, actual output datasets under
Work, and GLD suggestions linked to those outputs. Men and women or separate
months can be appended even with different columns. Unsafe joins and ambiguous
records stop publication; failed reruns cannot present an older assembly as
current. The mailbox returns the reports without uploading assembled data.
Raw files stay unchanged.

---

## 2026-09-17: Explain the GLD variable search in plain language

**Commit:** [70cd7fd](https://github.com/gronert-m/gld-ai-agent/commit/70cd7fd)

**What changed.** The variable applicability prompt now asks whether to use
AI to suggest survey variables for GLD fields, with age, sex and wages as
examples. Short paragraphs explain the result, paid requests, saved answers,
retries and information sent. The result summary says matched, uncertain and
without a match. The command help uses the same plain language.

**Why.** Words such as "open concepts", "sweep", "triage" and "repair budget"
did not explain the choice. The label-check review count includes text-code
review and comes from before label filling, so describing all those datasets
as still having missing labels was misleading.

**What you will see.** The prompt explains that matches are suggestions for
review and help choose datasets to use and combine. It states that proposed
variable labels may be used even when they have not been written to the
workbook, and that individual survey responses stay on the computer. This
changes the explanation only; matching rules, paid-call consent and saved
model answers remain unchanged.

---

## 2026-09-17: Show label checks and proposals as compact tables

**Commit:** [6eeb66e](https://github.com/gronert-m/gld-ai-agent/commit/6eeb66e)

**What changed.** Prep prints one row per dataset for label gaps and a separate
table for proposal results. Short dataset IDs connect both tables to a saved
`label-summary.md` report with full filenames, variable details and errors.
The mailbox returns that report too. Text-coded variables are described as
needing a storage/mapping review, without a blanket instruction to encode them.

**Why.** Repeating long filenames and variable lists across several paragraphs
made the console difficult to scan. Missing labels, text storage and failed
checks were hard to distinguish, and proposal counts could be mistaken for
the number of label cells written to the workbook.

**What you will see.** Compact tables show checked counts separately from
failures, and distinguish no proposals from unreadable documents or failed
calls. Full details stay in the summary report. Counts describe the pre-fill
check; generating a proposal does not imply it has been applied. Raw values,
model-call consent and workbook application rules are unchanged.

---

## 2026-09-16: The doc check now sees hand-placed files inside the Doc subfolders

**What changed.** The document check now looks inside Doc/Questionnaires
and Doc/Technical. A file there whose name already follows the filing
convention counts as filed, exactly as before, and is never classified.
A file there whose name does not follow the convention is treated as
unfiled: it joins the classifier intake with its location recorded, it
gets typed like a top-of-Doc file, and it gets a filing proposal. A
questionnaire found in Doc/Questionnaires is offered a rename in place;
a file that belongs in the other folder is offered the move. Every
action still runs through the existing consent flow, and nothing is
moved or deleted without a yes. The convention is judged by the same
rule the unfile tool uses, with one fix: the ISIC-R3.1- token now
counts as a valid prefix, so a correctly named R3.1 file stays filed.

**Why.** A real questionnaire placed by hand into Doc/Questionnaires
under its original name was invisible to the batch check. It was never
classified and never counted, so the screen said "No questionnaire was
found" while the questionnaire sat in the folder. The chat agent saw
the file because its tools read folders; the batch check never looked.

**What you will see.** The folders answer says, for example: "1 file(s)
in Doc/Questionnaires do not follow the naming convention; treated as
unfiled". The file appears in the table with its folder shown, the
proposed action names the rename in place or the move, and the
questionnaire flag counts the file once it is settled. A survey whose
subfolder files all follow the convention shows no change at all.

---

## 2026-09-16: A run started at the master folder climbs to the survey folder

**What changed.** Every entry that expects a survey folder now accepts
the master or harmonized folder itself. When the given folder's own
name is the master or harmonized pattern, the tool uses its parent, the
survey folder, and prints one line to say so. This applies to
data_check.py, run_readiness.py, run_harmonization_prep.py, and the
chat's rerun_check. The shared rule lives in survey_paths.py as
survey_folder_of. A folder with a different name is used as given.

**Why.** A readiness chat rooted at a master folder passed that folder
to the data check. The data check searches for the master folder BELOW
its root, found nothing, and failed with a confusing message. The same
mistake could also create a Work folder inside the master folder.

**What you will see.** A run started one level too deep now works and
says, for example: "the given folder is the master folder; using its
parent IND_1999_EUS as the survey folder". A run started at the survey
folder behaves exactly as before. The chat itself still stays confined
to the folder it was opened on.

---

## 2026-09-16: The session rules relevance first, assembles second, pins last

**What changed.** The prep run follows one order now. The cheap
applicability sweep triages every variable. The agent session rules
each file keep, bridge, or set aside. The assembly is built from the
files that earned it, and a set-aside file takes no part in the emitted
do-files; its report entry says the agent set it aside and why. Each
GLD concept is pinned only after the membership is known, and the final
variable_applicability.json is written once, after the pins.

**Why.** The old order pinned a concept before anyone knew which files
survive into the assembly. A pin could name a column the assembled file
does not hold, while the usable duplicate sat marked "not used".

**What you will see.** The board carries the sweep row, the session row
naming its three phases, and the emission row with a set-aside count
when there is one. When a concept reopens because its dataset dropped
out, a finalize row appears and the report names the reopened concepts.
Every fallback path behaves as before, and an out-of-assembly
acceptance is never shipped as accepted.

## 2026-09-16: The assembly agent proves every merge before it ships

**What changed.** Harmonization prep gains an assembly agent, behind
`--assemble-live` or a typed yes. The agent reads the survey's documents
and the datasets' metadata through a fixed set of tools. Every tool
answers with counts, names, labels, and format descriptors, never a
data value. The agent proves each proposed key by running the merge
locally with the pipeline's own bars, and every tool call lands in a
journal as it happens. The final submission may only claim links the
journal proves; an untested link is refused by name. The proven
hypotheses then feed the existing measurement and emission, so the
reports, both assembly do-files, and the verification pass keep their
exact shape. A separate `--write-assembly` option replaces the
commented save in both do-files with a real save into
`Work/harmonization-readiness/assembly/`; without it, the do-files
keep the commented save, byte for byte.

**Why.** The static check reads value shapes, and shapes cannot see
meaning. The one-call interpretation step reads meaning but cannot test
its own ideas. An agent that reads the evidence, tests each key on the
real files, and submits only what it proved closes that gap without
touching the output contract.

**What you will see.** The consent panel names the ceilings: at most 30
model requests, 40 local merge tests, 3 full-chain assemblies, 25
minutes, aggregates only. The run prints the request count and the
token totals. New reports arrive: `assembly_agent.json` and `.md`, the
journal, and `agent_hypotheses.json`. A remote run needs
`--allow-billable assembly` in the request, and the write-assembly
change needs `--allow-file-change write-assembly`. When the time window
cannot hold the agent, the gate prints the minutes it checked, and the
run falls back to today's static path unchanged.

## 2026-09-16: The applicability pass maps the GLD concepts onto the variables

**What changed.** Harmonization prep gains a variable applicability
pass, behind `--applicability-live` or a typed yes. One model call per
dataset reads the labelled variable profile and the GLD schema (names,
labels, codes, format descriptors; never a data value) and says which
raw variable supplies each concept. The call accepts the first
satisfying variable and moves on; later plausible names are listed
without examination. A code check then refuses any acceptance that
contradicts the variable's own profile, and a soft mismatch downgrades
sure to unsure. Every unclaimed variable is marked "not used", which is
a review verdict, never a delete instruction. A concept the schema
marks as derived from other concepts is skipped and listed, so a
reviewer can spot a precoded column. Answers are cached, and a schema,
label, or model change invalidates exactly the affected entries.

**Why.** Deciding which raw variable supplies each GLD concept was hand
work over hundreds of variables. A model can read the labels and the
schema, but one wrong sure answer would close a concept for every later
dataset, so a code check stands behind every acceptance.

**What you will see.** After the label step, the pipeline offers the
pass with its cost ceiling (one call per dataset). A yes writes
`variable_applicability.json` and `.md`: the scan order, each
acceptance with the line "accepted as first match; also plausible, not
examined", the unmatched concepts, the conflicts, and the not-used
counts. Workbook rows are filled only where no human decision stands.
The run prints the call count and the token totals. A remote run needs
`--allow-billable applicability`, and the digest counts accepted
concepts against unmatched ones.

## 2026-09-16: A proven better key wins, and a row counter is refused

**What changed.** Three rules in the relationship measurement. First, a
proposed key that qualifies on a pair that already carries a link is no
longer thrown away: a key with higher measured overlap replaces the old
link, and the report names the losing key; a key with lower or equal
overlap is recorded as confirmed but superseded. Both cases mark the
board row "review", and the investigation is filed open, never as a
dead end. Second, a tripwire: on two files that look like append twins,
a single all-digit key that is exactly unique on both sides is refused,
because it can be a running row number; a person decides. Third,
removing an append entry because of a confirmed merge is flagged for
review, never silent. Every link also records who found it: the shape
check, the suffix pass, the interpretation call, or the agent.

**Why.** A review proved two failures by running them. A confirmed
better key was discarded as a dead end while the worse key shipped
fully green. And a row counter qualified as a perfect one-to-one key
and deleted a correct append proposal.

**What you will see.** The relationships report carries one honest
sentence per contested pair, naming the winning and the losing key,
and the board row says "review" instead of green. A refused row-counter
key leaves a line saying a person must decide. The do-file comments say
"the agent proposed" for an agent link.

## 2026-09-16: One shared model loop, and a survey the tests can build

**What changed.** The chat's model loop is now one reusable runner, and
the chat and the new headless passes share it. The chat itself behaves
exactly as before, and its existing tests pass unchanged. A gated tool
is never mounted in a headless run; a check at mount time and a pinned
test enforce that. New test fixtures build tiny complete surveys with
real `.dta` files, so the new stages can be proven end to end with zero
billable calls. The chat's report list gains the new applicability and
assembly files.

**Why.** The applicability pass and the assembly agent need the same
provider loop the chat uses, without a keyboard. A second copy of that
loop would drift from the first. And proving agent behavior on real
surveys would spend money on every test run.

**What you will see.** Nothing changes at the keyboard. The chat can
read the new reports once the later stages write them.

## 2026-09-16: Keep live progress moving after diagnostic requests (`cfab941`)

**What changed.** The watcher can send saved progress after the independent
diagnostic task changes the mailbox. It combines only diagnostic-file changes
with its saved output, without changing the local files or staged edits used
by the running command. Program changes and other mailbox updates still wait
until the command finishes.

**Why.** A diagnostic request could make every later progress upload fail until
the run ended, even though the analysis was healthy and its local console kept
growing. Updating the whole checkout during that run could replace code before
the command finished using it.

**What you will see.** Diagnostic requests and live progress can both arrive
while a run continues. A conflict, timeout or unsupported Git version keeps the
output local for a later retry; it never restarts the analysis or leaves an
unfinished local merge to repair.

## 2026-09-16: Rebuild workbooks explicitly and apply current label recoveries (`15933db`)

**What changed.** Prep can rebuild a fresh workbook from the existing raw data
when `--fresh-workbook` explicitly discards its old labels and review work. The
old file stays intact until the replacement validates. A separate
`--apply-proposed-labels` choice writes eligible exact recoveries and model
proposals into empty workbook cells before relationship checks. Mailbox requests
record workbook-change consent separately from paid-call consent. Requested work
that cannot run because its backend, Stata runner or verification time budget is
unavailable reports failure.

**Why.** An old workbook can contain numeric cells where distinct string codes
used to be. Guessing which old approval belongs to `01` or `1` is unsafe; an
explicit fresh rebuild is a different choice from preserving those reviews.
Labels already recovered from exact sources also need to reach the workbook,
even though those resolved gaps are excluded from paid model calls.

**What you will see.** Fresh mode is named in the console and build record.
Applied labels retain `recovered (exact)`, `proposed (sure)` or
`proposed (unsure)` marks; none becomes human-approved automatically. Raw datasets
are unchanged, and a failed or concurrent refresh keeps the prior workbook.

## 2026-09-16: Keep assembly key changes consistent and report omitted joins (`15933db`)

**What changed.** Assembly scripts resolve key names across each whole merge set
and check whether uniqueness still holds after earlier joins. Unsafe renames,
joins without sufficient uniqueness evidence, and dependent appends are held
for review. Reports list these omissions, and verification of the remaining
steps is marked partial. Windows guarded Stata uses `/e` to exit unattended.

**Why.** Separate links could rename the same key inconsistently. A key unique
in an original file may no longer be unique in the assembled data after a join.
Passing the remaining Stata commands must not hide a dataset left out, and a
completion dialog must not leave an unattended run waiting indefinitely.

**What you will see.** The reports distinguish executed joins from assembly
items still needing review. A failed Stata command remains a failure even when
other joins were successfully verified.

## 2026-09-16: Record original names during conversion (`c032310`)

**What changed.** Supported native and Nesstar conversions save every original
column name beside the name actually written to the Stata file. The record
identifies the exact input and output files and the import settings. Data checks
verify that record before using it. Profiles show verified original names beside
actual Stata names and read each dataset once while printing progress.

**Why.** Predicting names such as `_v1` can connect the wrong columns when names
are long, invalid, duplicated or collide after conversion. A name that happens
to match can also belong to a different original column. File fingerprints keep
an old conversion record from being applied to changed data.

**What you will see.** Verified conversion records explain renames, including
unchanged names and large sets of renamed columns. Uncertain correspondence is
reported as not checked; the software does not silently guess. Comparison of
summary statistics remains distinct from proof that every cell is identical.
Existing datasets are not reconverted just to fabricate a name record.

## 2026-09-16: Keep profile runs alive during mailbox file locks (`5b7ce30`)

**What changed.** Status publication retries brief Windows sharing errors, and
an optional progress-write failure no longer terminates the running command.
The watcher retains the observed child exit result if report delivery fails and
retries a saved final status before starting more work. Python profile error
logs can travel back with the mailbox result.

**Why.** The India profile-only refresh was interrupted when Windows denied
replacement of `status.json`. That reporting exception escaped the progress
callback and triggered process cleanup, so the missing completion was a watcher
failure rather than evidence of a profile error.

**What you will see.** A temporary progress-file lock is reported while the
command continues. Persistent final-status locks leave delivery pending, with
the recorded outcome available for a later tick instead of rerunning the job.

## 2026-09-16: Preserve exact profile values and review work (`677d875`)

**What changed.** Profiles retain full dataset names, exact category strings and
numeric codes with an explicit value type. Every workbook build validates its
identities before preserving reviews. Prep uses Python for profiles and reports
its actual failure instead of retrying the same workbook error through Stata.
Each build keeps separate intermediate files and verifies a completion record
before reporting success. A profile-only option supports focused reruns, and a
bounded read-only mailbox check inspects one variable's category identities.

**Why.** CSV inference could turn string codes `01` and `1` into the same number
or literal `NA` into missing data. Truncating category values and dataset names
could also create duplicate review identities. Repeating extraction in Stata
did not fix the shared workbook builder, and old files could suggest success.

**What you will see.** Existing review work remains intact after failed refreshes.
Ambiguous old codes and text exceeding Excel's cell limit produce a clear error.
CLI, chat and mailbox keep readable raw codes while using typed identities for
selection. Stata runs only when a separate operation explicitly requests it.
The India diagnostic confirmed that `B53_q3` is stored as `str2`: codes such as
`01` and `1` were distinct in both the raw data and saved CSV. Inferring the CSV
column as numeric collapsed four such pairs during workbook construction.

## 2026-09-15: Give Windows prep outputs a temporary short folder path (`aeb6543`)

**What changed.** Prep uses an unused Windows drive letter as a temporary
name for its report folder. Profile configuration keeps the original paths,
and the mailbox gets its own short path when it collects the reports.
Existing drives are reserved, and cleanup removes only the mapping created
by this run. A small remote check exercises Python, Stata and report copying
using synthetic files and then removes those files.

**Why.** Deep report folders exceeded Windows path limits even though the
raw dataset paths were readable. A Stata macro alone expands to the same
long path, so it cannot prevent those errors.

**What you will see.** Windows prep prints its temporary drive and the real
report folder. Files stay in their original folders; saved scripts retain
their original source paths. The drive is released when the command exits
normally or handles an error. Other platforms use their existing paths.
This does not fix separate workbook review errors or profiling timeouts.

## 2026-09-15: Recognize the working folder used by quiet tasks (`fa58978`)

**What changed.** Quiet task checks accept an empty Task Scheduler
"Start in" field when the fixed launcher supplies the repository as
the worker's working folder. A changed, conflicting folder still fails
verification. Read-back errors identify which fields differ.

**Why.** Windows cleared the diagnostic task's "Start in" field when
its launch action changed. Both background workers ran successfully,
but the old comparison treated the cleared field as a setup failure.

**What you will see.** The verified quiet task passes setup checks.
Read-only checks also show its launch action and relevant settings.

## 2026-09-15: Run the Windows mailbox without opening command windows (`d699ca7`)

**What changed.** A maintenance command changes the watcher and diagnostic
task actions to use a background launcher. It verifies the new actions
and checks that the other task settings were preserved.

**Why.** Directly launching Python or a command prompt from Task Scheduler
opened a visible window every minute.

**What you will see.** Later scheduled ticks run quietly, while the normal
logs and mailbox results remain available. The launcher waits for each
worker and returns its actual exit code. Existing diagnostic setup checks
recognize the background action and retain it.

## 2026-09-15: Allow bounded startup time for Windows process checks (`ebc555e`)

**What changed.** Each PowerShell process sample has a 30-second limit;
the Git status check keeps its 10-second limit. Sampling also reports
which stage it reached if it fails or times out.

**Why.** Both samples on the work laptop reached the previous 10-second
limit, although the listener successfully returned its other checks.

**What you will see.** Slower Windows queries have time to finish. A
timeout remains a failed check and includes its last reported stage.

## 2026-09-15: Verify diagnostics on a managed Windows laptop (`3693e67`)

**What changed.** Diagnostic task verification accepts omitted settings
when Windows defines the required value as their default. Explicitly
different values still fail verification. Process sampling uses commands
and types supported by restricted PowerShell sessions.

**Why.** Windows accepted the first real task registration but omitted
four default values when the definition was read back. The checker
mistook those omissions for incorrect settings. The listener then
returned logs successfully, but its process checks used a text-encoding
constructor that the laptop's PowerShell policy did not allow.

**What you will see.** A correctly registered diagnostic task can pass
the setup check. The check still rejects a different account, action,
schedule, or explicitly conflicting setting. Process checks work within
the existing PowerShell restrictions; the laptop's policy is unchanged.

## 2026-09-15: Check the laptop while prep is still running (`44e9e36`)

**What changed.** A separate Windows task, "GLD diagnostics", answers
short diagnostic requests from the Mac. It samples pipeline processes
twice, reports the watcher task and Git status, and returns short log
tails and saved-report timestamps. The existing mailbox can install the
task after this code reaches the laptop. Setup reads the definition back
before reporting success.

**Why.** The normal watcher waits for a pipeline to finish before taking
another request. That made people copy PowerShell commands between
machines when a long run appeared stuck. The diagnostic task works
independently and does not change the pipeline's checkout.

**What you will see.** The Mac can ask for a snapshot and read its answer
without a person typing on Windows. The request and answer are removed
after retrieval. Requests expire after 15 minutes, with cleanup on later
healthy listener ticks. Git history still retains deleted versions and
repository collaborators can see them. Checks are read-only; they do
not restart prep or run paid analysis. Missing replies and failed
cleanup are reported explicitly.

## 2026-09-15 — Keep remote output while it runs and retry delivery (`dcad5b0`)

**What changed.** The laptop saves console output as the command prints
it and records its last stage and output time. Progress snapshots can
reach the Mac before the command finishes. Finished results that could
not be committed or pushed are retried without running the analysis
again. Delivery failures no longer look like a successful watcher tick.

**Why.** A long preparation run could look silent for hours because its
output lived only in memory. A failed commit could also leave finished
output on the laptop indefinitely while later watcher logs still arrived.

**What you will see.** Mailbox status separates runs in progress from
finished results, names the last observed stage, and shows how old that
observation is. Interrupted runs keep partial output and require review
before another run can overlap a surviving process. Quiet output is not
called a hang. The laptop keeps retrying delivery of saved results; it
does not repeat billable work to resend them.

## 2026-09-15: The laptop's watcher log reaches the Mac (`728d5fc`)

**What changed.** The watcher on the laptop now keeps a watcher log.
Every line that the watcher prints, and every line that git prints
for it, goes into `runs/watcher.log` on the laptop with a time stamp.
That file stays on the laptop. Each run result also gets a
`watcher.log` with the start of the tick, the pull, and the watcher
lines for that request.

The laptop copies the lines of every tick that did something into its
machine log, `runs/watcher/<machine>.log`, and pushes that file. A
quiet tick (a clean pull and nothing to run) is not copied. The
watcher removes passwords and GitHub tokens from every line before it
writes the line. A broken push makes at most one extra commit, and it
never makes a commit on every tick.

On the Mac, `mailbox_status.py` shows the last 15 lines of each
machine log, and `--watcher N` shows the last N lines. The brief of a
run that failed, timed out, or was refused quotes the last 40 lines of
its `watcher.log`.

A request that the watcher cannot read, for example a field of the
wrong type, now gets a result with an error. If a tick crashes, the
watcher log with the traceback still goes to the Mac in the same tick.

Two faults are also fixed. First, `--status-only` promised to keep the
console output on the laptop, but the laptop pushed
`console.local.log`. It also pushed the reports of
`dataset-relationships` and `survey-board`. Git now ignores these
files at every folder depth, and the reports go into a `local_reports`
folder that git ignores. Second, some document check tests copied the
clean test survey directly. Git does not keep the empty
`Doc/Questionnaires` folder, so a test failed on a fresh copy of the
repository. The tests now copy the survey through one helper that
makes the folder.

Four more changes protect the watcher when it ticks every minute.
First, a new maintenance command, `set-watch-interval`, changes how
often the laptop's scheduled task runs. It is sent from the Mac, and
it proves the change by reading the task back. Second, a tick that ran
nothing but has lines to ship makes at most one commit in 15 minutes,
so a git warning that repeats on every tick cannot make a commit every
minute. Third, a request file that is not a JSON object now gets one
refusal, and it no longer crashes every tick. Fourth, when a laptop
push failed and the Mac pushed after it, the watcher rebases its own
commits once, so the laptop's pull does not fail forever.

**Why.** When a request never arrived on the Mac, the reason was only
on the laptop. Someone had to go to the laptop to read the watcher's
window or its heartbeat file. The goal is to read that output from
the Mac.

**What you will see.** After a pull on the Mac,
`python3 Codes/remote/mailbox_status.py` has a section "Watcher log
(laptop, as of its last push)". Until the laptop runs the new watcher
and pushes, it says "No watcher log has arrived yet." A failed pull or
push appears there after the laptop pushes again. The repository gets
a commit "Watcher log: <machine>" when a tick that ran nothing has
lines to report. A failed run's `brief.md` has a section "Watcher log
for this run". Under `--status-only` the laptop pushes `status.json`
and the machine log only.

One limit stays. If a push from the laptop fails and the Mac then
pushes a request, the laptop's pull fails on every later tick. Nothing
new reaches the Mac until a person fixes the laptop's branch.

## 2026-09-13 — Preserve preparation reviews and report what actually ran (`8be4fe0`)

**What changed.** Refreshing the harmonizer workbook preserves review
decisions, notes, selected targets, and proposed labels. A complete new
workbook replaces the previous file only after it has been written and
checked; changed or removed reviewed rows remain in a review archive.
If someone saves new review work during the refresh, the refresh stops
and keeps that newer workbook.
Numeric codes without source labels stay available for label proposals,
while genuine source labels remain protected. Preparation and its chat
use the same raw dataset-folder lookup, including the usual nested survey
container layout.

Relationship checks invalidate their previous generated reports and
assembly scripts before a new run. A failed check cannot pass yesterday's
assembly to interpretation or verification. Failed preparation steps now
produce an incomplete-run message and a nonzero exit code. Chat no longer
claims every action completed at its turn limit. Remote timeouts retain
partial console output and are reported as interrupted runs, separately
from requests refused before starting.

**Why.** A rerun could erase a harmonizer's review work, old assembly files
could appear current after a failure, and missing category meanings could
look filled because their numeric codes occupied the label cells. Success
messages also hid failed or unfinished work, and chat could fail to find
the same files preparation had just analyzed.

**What you will see.** Existing review work survives a refresh. Source
changes that affect reviewed rows remain visible in `review_archive` and
need review again. Missing numeric category labels can receive proposals.
A failed or skipped current stage cannot present an old assembly as new,
and the closing message, chat pause, and remote brief describe the outcome
that actually occurred.

## 2026-09-12 — The model interprets the datasets; the code verifies (`aa723c0`)

**What changed.** Harmonization prep gains a dataset interpretation
step. On every survey with two or more datasets, the pipeline offers
one billable model call: the model reads the survey's own documents
and the datasets' metadata (names, labels, formats, shapes; never a
data value), says what each dataset is (household file, person
roster, lookup), and proposes how they relate: merge on these keys,
or append. The code then checks every proposed key against the
actual files before anything is written, and the Stata verification
pass proves the merge by running it. A proposal the measurement
rejects creates no merge and leaves one honest line saying why.
Separately, the free shape check grew: it now measures the
suffix-hidden keys it could only name before (fsu_h against fsu_p),
so some surveys connect with no model call at all.

**Why.** The shape check reads value shapes, and shapes cannot see
meaning. On IND_2023_PLFS it said four unrelated files where a
three-column key with per-file names merges cleanly. Angelo's
design: interpret first with the model, then implement the merge or
append, with the checks underneath.

**What you will see.** After the relationships step, the pipeline
asks "Ask the model to read the documents and interpret each dataset
and the relationships between them?" with the cost ceiling named
(one call per survey). A yes writes dataset_interpretation.json and
.md, re-measures, and regenerates DatasetAssembly_PROPOSED.do with
the renames and merges. In the chat, "interpret datasets" does the
same behind its own yes. Remote runs need --allow-billable
interpretation recorded in the request. The design note lives at
Environment Prepping/dataset_interpretation_design.md.

## 2026-09-11 — Stata joins the loop: merges proven by running (`c2ad1c2`)

**What changed.** Three tools arrived together. First, a guarded
`run_stata` verb in the chat: you show it Stata code, type yes, and it
runs the code in batch and reads the console back. While it runs, the
raw data files are locked read-only by the operating system, the code
is screened for shell escapes and saves, and the whole survey tree is
inventoried before and after, so nothing can change the delivered
data. Second, the pipeline gains a free verification pass: after the
relationship check proposes merges, a twin do-file
(`DatasetAssembly_VERIFY.do`) actually runs them against the real data
and reports the matched counts, or the exact Stata error. Third, the
chat gains a bounded investigation loop for datasets the static check
could not connect: each merge idea is written down with its evidence
BEFORE it runs, and every outcome, working or dead end, is recorded in
`merge_investigations.json` so nobody repeats the hunt. The remote
watcher carries the new records home, the brief counts them, and the
survey board shows a merge inv. column.

**Why.** The static relationship check reads value shapes, and on
IND_2023_PLFS the shapes said "cannot merge" when the files do merge
on a three-column key with per-file names. A verdict earned by running
the merge replaces a verdict inferred from shapes.

**What you will see.** After the relationships step, the pipeline asks
"Verify the proposed assembly by running it?". A yes prints one line
per merge with its counts. In the chat, "run stata" works behind its
own typed yes, and a singleton dataset triggers the investigation
playbook. The board and the brief count the investigations.

## 2026-09-11 — The codebook wins the document budget (`48d337e`)

**What changed.** The label step's document ranking prefers
substance on score ties, and the slot cap rose so the character
budget governs. On the THA retry the model read six skeletal
DataLayout sheets (a thousand characters each) and never saw
Codebook-Main.xls, which was "budget reached"; the .xls extractor
worked, the diet was wrong.

**Why.** The retry's own artifact showed the starvation exactly.

**What you will see.** The codebook enters the packet; the next
consented retry can propose from it.

## 2026-09-11 — The conversion tool tells the truth to the end (`5cef724`)

**What changed.** An adversarial review of the office-conversion
machinery (Angelo remembered an error there; his .ppt suspicion
itself came back clean, the ppt-to-PDF design holds everywhere)
confirmed twelve defects by running them, and all twelve are fixed.

The worst: a locked file at a conversion's final move crashed the
whole run with a traceback AFTER the typed yes, losing the log
record and abandoning the remaining steps. Now the failure names
the file's holder, removes a half-written product, writes the
not_converted record, and the rest of the plan runs. Also fixed: a
converted-but-unarchived original was stranded forever with no
offer ever returning (it now gets an archive offer, re-proven at
act time against its readable product); textutil could "convert"
garbage bytes and report success (the product's first bytes are
now checked, PK for docx and xlsx, %PDF for pdf); a hand-edited
action file could pick an arbitrary target extension (the executor
re-proves the pair against the pipeline's own offer list); the
session recap could claim a classification that never happened
(the count now comes from re-asking the cache, before minus
after); the chat's action tool hid the "converted, but the
original could not be archived" partial outcome; the chat's
convert verb crashed on a closed keyboard instead of recording the
no, archived into a nested off-contract folder for filed sources,
and spent a yes on a refusal it could have made first; the chat
prompt under-described the conversions; and Doc/archive's creation
is now logged everywhere. A follow-up edge found in integration
(a stranded offer's product wrongly counting toward halt coverage)
is closed with its own test.

**Why.** Angelo asked for the review; the probes did the rest.

**What you will see.** Honest sentences where there were crashes,
silences, and false dones. Twenty-four paths were verified sound
along the way, macro safety and the remote no-conversion rule
among them.

## 2026-09-11 — The label screen asks the two basic questions (`8e8ff2c`)

**What changed.** The completeness screen is now exactly the two
questions a person has. First it presents, with names: how many
variables have no label, and how many categorical variables have
codes without labels (a text-coded variable is listed apart, with
encoding named as its fix). Then it asks them: "fill in the missing
variable labels?" and "fill in the missing category labels?", each
its own consent, and only the consented kind is proposed and
offered into the workbook. The accounting table (complete, exact,
partial) left the screen and lives in the report. The profile step
also says what it does in plain words: "Creating the variable and
category profiles" and, when done, "Compiled in <the workbook
path>". Both changes supersede yesterday's tier wording; the tier
tests were rewritten to the new spec, declared in place.

**Why.** Angelo's words: stop flagging issues; it is this simple.

**What you will see.** Two lines of names, two questions, and a
workbook path.

## 2026-09-11 — The completeness screen names the variables (`2fd1a9f`)

**What changed.** Under the counts table, the screen now answers the
person's actual question: "What needs a person, by name", grouped by
the remedy. Missing the variable label: the names. Codes without
meanings: the names. Text codes whose fix is to encode: the names.
A long group shows eight names and says how many more the report
holds.

**Why.** Angelo's words: counts of complete versus partial answer an
auditor; a person seeing the screen has a basic question, which
variables, and had to dig for it.

**What you will see.** The names, on the screen, at a glance, with
the full table still one click away in variable_completeness.md.

## 2026-09-11 — The label step reads .xls documents (`aad4bd1`)

**What changed.** The label-proposal step can now read old-format
.xls files. They were ranked as candidate documents all along (the
Thai layouts and questionnaires are exactly this format, and the
xlrd dependency was already installed for them), but the text
extractor had no .xls branch, so every one was skipped and a survey
whose documents are .xls plus scanned PDFs ended with "no readable
documents". A .doc file's skip note now also names its remedy: the
doc check's conversion to .docx.

**Why.** Angelo ran the label step on the laptop and got the flag;
the trace led to the missing extractor branch, not to the ranking.

**What you will see.** On THA and its siblings the label step now
reads the .xls layouts and questionnaires. A scanned PDF stays an
honest skip: "no text layer (a scanned PDF needs a person)".

## 2026-09-11 — The chat writes chosen labels; the integration proof ran (`38d2d9e`)

**What changed.** The chat gains apply_label_proposals: with no
numbers it lists the WRITABLE proposals (built from the workbook
plan, so a number always names a change the write can make); with
numbers like 1-3,7 or all it writes exactly those behind one typed
yes, blank cells only. The tool had fallen between two owners in
the tool wave; the integration proof against the real chat caught
it, and every proof ran against the real surfaces: the real
harmonization-prep command showed the label chooser, wrote the one
chosen label, and logged both the yes and the skip; the watcher's
own main loop produced board.md and a pre-written brief.md for a
survey-board request; and the chat answered through read_run_log,
survey_board, and the new tool.

**Why.** Angelo's rule: a tool is not done when its tests pass; it
is done when it appears where a person stands.

**What you will see.** "apply label proposals" works in the chat,
and the pipeline's own chooser keeps working exactly as before.

## 2026-09-10 — The survey board: one row per survey (`c37901d`)

**What changed.** A new read-only board shows where every survey
stands, one row each: the recorded check states, the pending document
actions, the unresolved labels, the waivers, and the newest activity.
Point `survey_board.py` at one survey or at a contributor folder that
holds many. The chat has the same board as a tool, and a run request
can ask the laptop for it (`--command survey-board`). The board only
reads the reports and logs that already exist. It writes nothing into
any survey, makes no model call, and shows every state word exactly
as the check recorded it. A report file caught mid-write reads
"unreadable right now", never "never run".

**Why.** With many surveys in flight, "where does each one stand"
took one command per survey. Now it takes one command.

**What you will see.** A Markdown table on the screen and in
`board.md`, written into `--out`, never into a survey. A survey
nobody has run reads "never run" in both check columns.

## 2026-09-10 — Run results arrive pre-summarized, and the mailbox has a status page (`c37901d`)

**What changed.** Two additions to the remote mailbox. First, the
watcher now writes a one-page `brief.md` into every run result before
it pushes: the verdict, the state words from the console, the
headline numbers, and each carried-back file labelled "this run",
"from an earlier run", or "dates rewritten". The headline numbers
come only from files the run itself wrote, because the artifact copy
can carry files an earlier run left behind. Second,
`mailbox_status.py` prints the whole mailbox at a glance: pending
requests with their age, arrived results with each brief's verdict
line, and the watcher's heartbeat. It reads local files only and
never runs git, so it says plainly that everything is "as of the
last pull".

**Why.** Reading a raw console log to learn "did it work" is slow,
and "is anything still waiting" had no answer at all.

**What you will see.** New results carry a `brief.md` you can read in
ten seconds. Results from before this change have none, and the
status page says so instead of guessing.

## 2026-09-10 — Proposed labels are accepted one by one (`c37901d`)

**What changed.** When harmonization-prep offers to write proposed
labels into the workbook, the offer is no longer one yes for the
whole batch. The proposals are shown as a numbered list, grouped per
dataset. For each group you type `all`, some numbers (like `1-3,7`),
or Enter to skip. One typed yes at the end covers exactly the chosen
set. Each write is aimed by the row's stable key, never by its row
number, so a workbook edited between the question and the answer
cannot receive a label on the wrong row. Every skip is recorded in
the data log as a decline, with the count. A run with no keyboard
writes nothing and logs nothing.

**Why.** One yes covering hundreds of labels is not a real decision.

**What you will see.** A per-dataset chooser before the confirmation
box. Skipped labels stay in the reports, and a later run offers them
again.

## 2026-09-10 — The chat reads the survey's memory and can revoke a waiver (`c37901d`)

**What changed.** Two new chat tools. `read_run_log` reads the data
log or the doc log as plain sentences, newest first, with an optional
text filter: every run, waiver, decline, rename, and conversion, with
its reason. It is read-only and free. `revoke_waiver` removes the
active waiver for one file, behind a typed yes: the chat shows the
original reason first, every recorded entry for the file is removed
together, the removal lands in the run log, and the finding returns
on the next run. A chat rooted at a contributor folder can also call
the survey board as a tool.

**Why.** "What happened on the last run" and "why is this file marked
WA" had answers only in the raw log files, and a wrong waiver could
only be edited by hand.

**What you will see.** The chat answers history questions from the
log's own words. A revoked waiver shows its removal in `doc_log.md`,
and the next doc check reports the finding again.

## 2026-09-10 — The workbook is built by Python, proven equal to Stata's (`55766c4`)

**Update, same day.** On Angelo's direction the Python engine is now
PRIMARY everywhere; Stata is the fallback and the verifier inside
the equivalence tests. The twin was proven cell for cell equal on
the committed fixtures AND on a live survey's production workbook,
zero differences, and the harness demonstrably catches a broken
twin. This also removes the whole class of laptop failures that
came from Stata shelling out on a synced folder.

**What changed.** The variable profiler has a second engine, written
in Python. Stata stays the first choice. When a machine has no Stata,
harmonization-prep now builds the same workbook with the Python
engine instead of giving up. The two engines are held equal by tests:
they must produce the same workbook, cell for cell, on a fixture
survey that covers every rule. A Stata-built copy of that workbook is
saved in the repo, so a machine without Stata can still check the
Python engine against real Stata output. If the profiler code
changes, that check fails on purpose until someone rebuilds the saved
copy on a Stata machine. The run report and the log now say which
engine built the workbook; the workbook itself carries no mark. Also
fixed: the failure messages now point at the log file Stata really
writes (config.log on Mac, run_all.log on Windows), not at a name
that was sometimes wrong.

**Why.** The workbook is the anchor for the label work, and not every
machine that runs the pipeline has Stata.

**What you will see.** On a machine without Stata, harmonization-prep
prints "building with the Python engine instead" and the workbook
appears as before. On a machine with Stata, nothing changes.

## 2026-09-10 — The profiler stager survives OneDrive's read-only bit (`7e86b43`)

**What changed.** Refreshing the staged profiler under a
OneDrive-synced Work folder died with access denied, because the
sync marks files read-only and a plain folder removal cannot clear
them. The removal now clears the bit on the failing path and
retries briefly, the same medicine the archive moves already use.

**Why.** The first THA prep run through the mailbox failed exactly
here, one step before the Python fix from earlier today could show
itself.

**What you will see.** Step 1 builds the workbook on the laptop.

## 2026-09-10 — A run request can carry the person's billable consent (`69d5d4f`)

**What changed.** A request written with --allow-billable labels
records the requester's consent for the label-proposal model calls
inside the request file itself, under the requester's name, in git.
The watcher then accepts --labels-live for that run and echoes the
consent in the result. Without the recorded consent the flag stays
refused, exactly as before. Run results also now carry every prep
report: the label proposals, both proposed do-files, and the
relationships JSON.

**Why.** Angelo authorized label proposals on remote prep runs in
his own words. The mailbox rule is that nothing spends without a
person's consent; the honest extension is consent that travels with
the request and stays auditable, not a hole in the wall.

**What you will see.** request_run prints "this request AUTHORIZES
billable model calls" when you use the flag, and the result's
status names who consented.

## 2026-09-10 — The profiler finds the real Python on Windows (`5b46b9a`)

**What changed.** The Stata profiler's last step has always been a
Python script (Python writes the Excel workbook from Stata's CSV,
past Stata's export limits). The do-files called it by the bare name
"python3", and on Windows that name is Microsoft's Store stub, not
an interpreter, so the profiler computed everything and then wrote
no workbook, ending with "file could not be opened, r(603)". The
config now carries the SAME Python that runs the pipeline, by full
path, and all four call sites use it.

**Why.** The first real laptop prep run failed exactly this way, and
the Stata log said so plainly once it could be read from the Mac.

**What you will see.** The workbook appears. The profiler is staged
fresh from the repo on every run, so the laptop heals on its next
robot tick with no hand work.

## 2026-09-10 — A run request cannot smuggle a consent (`d48df8d`)

**What changed.** The watcher now accepts only a short allowed list
of flags per command, all of them look-and-report flags. A request
carrying --live, --labels-live, --force, or any other flag that
pre-consents spending or file changes is refused in writing.

**Why.** The founding rule of the mailbox is that a remote run can
look and report, never spend or change. The pipeline's own
convenience flags for a person at the keyboard could ride a request
and break that rule silently.

**What you will see.** Nothing, unless a request carries such a
flag; then an honest refusal in its result.

## 2026-09-10 — A renumbered panel is caught by who lives together (`dd4221e`)

**What changed.** The relationships report can now warn when two
datasets that share no id values may still hold the same people. A
statistics office sometimes renumbers a panel between waves: new
household ids, new person ids, same families. No id can prove that.
Who lives together can: the ages and the yes-no codes of the
members, taken as one picture per household. The check compares
households of three or more members whose picture is unique in
their file, and lets each member be zero or one year older in the
other file. When at least 15% of them match exactly one household
there, the report adds one sentence that names the counts, the
columns, the grouping columns, and which file looks older. The
warning is report-only. Verdicts, merges, appends, and supersede
proposals do not change.

The check also refuses out loud. When one household picture covers
more than 5% of a file's households (a placeholder convention two
deliveries of one office could share), the report says so and
claims nothing. When the check cannot run at all (no shared
age-shaped column, a file too big to re-read) and there is no
shared id either, the report says "not attempted", so a missing
warning is never read as proof of different people.

**Why.** The rotation-panel scenario from the scenario lab. The
twin check catches a panel that keeps its ids, but a renumbered
panel looked exactly like the safe quarterly delivery, and
appending it would double the people. The thresholds come from a
simulation, not from a real survey: chance matches stayed at or
under 0.002, and simulated true panels landed at 0.06 to 0.25.

**What you will see.** At most one new sentence per file pair under
an append proposal, for example: "24 of the 64 households in w2.dta
with 3+ members and a member composition unique in their cell match
exactly one household in w1.dta on (age, sexlike), exactly or one
year older per member in w2.dta. ... The files may hold the same
people under new ids; appending would double them. A person
decides." Verdicts are unchanged.

## 2026-09-10 — A person duplicated inside one file is reported (`fe20122`)

**What changed.** Two findings from a scenario lab built on request
("create scenarios first"). First, a person id that is one or two
short of unique is now an issue on the relationships report: "pid is
nearly unique: 1 id value(s) appear on more than one row". Before,
a person sitting twice in one file was invisible: the key silently
failed every merge and nobody was told. The rule fires only for
digit-shaped, range-dense columns, so a wage that is nearly unique
by chance stays quiet (proven in both directions; the first two
drafts of the rule flagged a wage and were caught by the tests).
Second, the twin notes read cleanly now: "the answers differ in 1
shared column(s) (income): repeated measurement (waves or a panel),
or the key may be a row counter. A person decides."

**Why.** The scenario lab ran five cases through the real check: an
exact copy, a re-saved copy, twins differing in one variable, a
rotation panel, and a person duplicated inside one file. Four
behaved exactly as designed; the fifth was invisible, and one
sentence stacked two "but"s.

**What you will see.** A new issue line when an id is nearly
unique, and cleaner twin sentences. Verdicts are unchanged.

## 2026-09-10 — A settled Doc is promoted into the _A_GLD folder, behind a yes (`ad5df28`)

**What changed.** When a doc-check sitting closes settled (state
PROCEED, no open proposed actions), the run offers one more question:
copy the Doc folder from the master (_M) into the harmonized
(_A_GLD) folder. One typed yes. The copy is verified file by file,
never overwrites, never deletes, and the master is read-only
throughout (a test proves the tree is byte-identical before and
after). What copies: the filed Questionnaires and Technical files
and the waived files at the top of Doc; the archive stays behind,
and a nested folder or a symlink is held and reported by name, never
followed. A file already there and identical is counted as "already
there"; a different file at the same path is held and reported while
the rest still copy; a held or locked file is named in plain words.
Every copied file lands in the log, the session recap says Done or
Still pending, and a settled survey whose promotion is outstanding
still gets the question on its next run. The chat has the same verb:
promote_doc, its own typed yes. A run with no keyboard records the
offer as skipped ("no keyboard"), never as a person's decline.

**Why.** Requested directly: after the doc check confirms no more
issues, the settled documents belong in the _A_GLD folder, and a
human approves the copy.

An adversarial review shaped it first, and caught the one that
matters: the draft said "exactly the filing discipline", and
filing's discipline DELETES the source after the verified copy. The
promotion got its own copy engine that stops after the verify.

**What you will see.** After a settled close: "The doc check is
settled. Copy Doc into <survey>_A_GLD\Doc? N file(s), M already
there." Then per-file done lines, and the recap carries it.

## 2026-09-10 — The doc check becomes one sitting, and the chat can run it (`c280f3d`)

**What changed.** Four features, designed together, judged by six
adversarial reviewers before a line was written, built by five
owners, 113 new tests.

1. **The session runs in order, and one sitting finishes a file.**
   Conversions first; then one typed yes to classify the new files
   (the billable step, named and counted); then the archives; then
   the year conversations; then the renames, now including files
   your waives just freed; then the filing. A waiver unfreezes a
   file only when no other finding holds it, and the screen still
   shows WA with your reason. Every re-read inside the session
   answers from the saved classifier answers and can never spend
   money; before this change, the closing re-read could bill a call
   nobody consented to. Every paid answer is saved the moment it
   arrives, so an interrupted run keeps what it paid for.
2. **The session recap.** Every sitting ends with "Done this
   session" and "Still pending", built from the session's own
   records: each open matter with its reason, each declined action
   named as still open, and one plain sentence when nothing is
   pending.
3. **A correctly-named file is filed, never renamed.** A name that
   already follows the GFFS for its classified type keeps its own
   name, wins the base name over a copy, and a missing model
   descriptor is not held against it (the shipped name is the
   descriptor; the suppression is recorded on the row). The table
   says "no need; the name follows the GFFS". A name that only
   looks right for the wrong type is renamed as before.
4. **The chat can run the doc check.** Ask "run doc check" or "are
   we clear now?" in the chat: the agent re-runs the check and
   answers with the state, the pending issues, and the proposed
   actions. Files with saved answers re-run free, and the child
   process enforces that with a hard call ceiling; new files stop
   at a typed-yes gate that names the count and the honest worst
   case. The readiness board also stops saying "next:
   harmonization-prep" unless BOTH checks are truly settled;
   otherwise it says "Not ready" and lists the pending issues,
   documents first.

**Why.** Requested directly, all four: one sitting instead of one
issue per run; a consistent pending list so nothing is left out;
no pointless renames of already-correct names; and a chat that can
answer "are we clear?" by looking.

**What you will see.** The questions come in the new order, the
sitting ends with the recap, aligned names read "File X into ..."
instead of "Rename X to X-something", and the closing board tells
the whole truth.

## 2026-09-10 — Run results carry the classifier's evidence (`d81fe03`)

**What changed.** The watcher's result folders now also carry
review_table.md and doc_check_screen.json, so the evidence behind
every classification (what the model read on which page) can be read
from the other machine. Still metadata only: names, verdicts, and
short evidence sentences, never the survey data.

**Why.** A real question ("why was the industry code list named
ISIC?") could only be answered by walking to the laptop.

**What you will see.** Two more files under runs/results/<id>/artifacts.

## 2026-09-09 — Every yes now leaves a true record (`f093c92`)

**What changed.** A full audit of every typed yes in the pipeline
(42 review agents, every finding proven by running the code and then
defended against two skeptics) confirmed 18 defects. All 18 are
fixed. The actions themselves were sound; the bookkeeping around
their edges was not. The two worst, both in renames:

1. **A yes is now pinned to its exact sentence.** Before, a mid-run
   re-read could change a proposal after the yes, and the file was
   filed under a name or folder the person never approved, with a
   green "done". Now the approved name and folder are compared at
   filing time; a drifted proposal is dropped, said out loud, and
   logged. A declined rename also stops being written into the audit
   file as "filed".
2. **Failures stop erasing decisions.** An archive that fails its
   safety re-proof after a yes, a waiver that fails to record, and
   the billable classification's "no" now all land in the run log.
   A file-system fault during the closing re-read can no longer
   crash the run past the log writer, so the run and filed entries
   survive.

The smaller fixes: rename questions are not asked while a declined
archive keeps the batch blocked (a yes is never collected that
filing must refuse); a withdrawn approval is announced instead of
silently dropped; the mid-batch failure line prints a sentence, not
a Python dict; the agent always reads a fresh action list; the chat's
waive cannot destroy a waiver another writer recorded while its
prompt waited; one chat rename is one log entry, not two; a dataset
converted with a typed yes stops being reported "missing" forever; a
failed conversion run stops being credited with converted files; a
Nesstar failure is named as the Python conversion's failure and no
longer skips the verifying re-check; and each run writes its own
audit file instead of overwriting the last one.

**Why.** Requested directly: prove that the actions really happen
after a yes, that the log keeps them, and that the next run reflects
them. The proof found the actions honest and the records leaky.

**What you will see.** More truthful logs and audit rows, a few new
plain-language warning lines, and no behavior change on the happy
path. 41 new tests; the suite stands at 1609.

## 2026-09-08 — A locked file is named in plain words (`f86e987`)

**What changed.** When a move fails because another program holds the
file, the screen no longer shows a Windows error code. It says which
program holds it, by asking Windows directly: "Layout-Q1-46.xls is
open in Microsoft Excel. Close it there and say yes again." When
Windows cannot name the holder, the message lists the usual three
(Excel, the Explorer preview pane, the OneDrive sync). A filing that
fails at the last step also says the important half out loud: the
verified copy already landed; only the held original stayed behind,
and the next run offers to archive it.

**Why.** Requested directly: "we don't want to guess based on that
unclear error." The person's next move should be in the message.

**What you will see.** A sentence that tells you what to close,
instead of "[WinError 32] The process cannot access the file".

## 2026-09-08 — The shortcuts become batch files; the policy wins again (`377f210`)

**What changed.** The setup-shortcuts command now writes plain .bat
launchers into the user's WindowsApps folder (on the PATH by default)
instead of PowerShell profile functions, and it removes the profile
block the first version wrote.

**Why.** The work laptop's application-control policy refuses to load
the PowerShell profile at all ("defined in a different language
mode"), so a profile function can never come to life there. This is
the third face of the same wall that blocked PowerShell and the
Windows Script Host during conversions. A batch file is plain cmd and
runs as an external program, the same way the scheduler's own command
line already runs.

**What you will see.** After one setup-shortcuts run: the three
commands work in any NEW window, PowerShell or cmd, and the language-
mode complaint at window start disappears.

## 2026-09-08 — The Mac can heal the laptop's shortcuts (`56bc230`)

**What changed.** A new maintenance command, "setup-shortcuts", joins
the run-request allowlist. It writes one managed block into the
laptop's PowerShell profile: a full-path shortcut function for each
pipeline command. The block is replaced in place on every run and
everything else in the profile is kept byte for byte. Requested from
the Mac like any run; the laptop needs one new PowerShell window
afterwards.

**Why.** The repo moved out of OneDrive and the old shortcuts died
pointing at the old folder. Fixing shell profiles by hand over chat
is slow and error-prone; the mailbox already reaches the machine.

**What you will see.** "setup-shortcuts" in the request commands, and
after a run, working harmonization-readiness, harmonization-prep and
dataset-relationships commands in any new PowerShell window.

## 2026-09-08 — A slip of the key costs nothing (`8df209c`)

**What changed.** In the year conversation, typing "back" (or "b") at
the "Why is it acceptable?" prompt cancels the waive and asks the
question again. The same escape works at the closing question after
an agent detour. Nothing is recorded and no decline is logged,
because the person is still deciding.

**Why.** Requested directly: a mistyped "w" locked you into giving a
reason for a waiver you never meant to record.

**What you will see.** The reason prompt now says so: "Enter keeps
the default; back returns to the question".

## 2026-09-08 — A file move outlasts a moment's lock (`b10d5cd`)

**What changed.** The first real archive action failed with "the
process cannot access the file because it is being used by another
process". The surveys live in a folder OneDrive syncs, and the sync
(or an open Excel window, or the preview pane) can hold a file for a
moment. Every archive and ReadMe move now retries for up to two
seconds before giving up. A file that stays held still fails, with
the same honest message.

**Why.** A person's yes must not be lost to a lock that was gone one
second later.

**What you will see.** The action just works. If it still fails, the
file really is open somewhere: close it and approve again.

## 2026-09-08 — The doc check talks through its findings (`207d7aa`)

**What changed.** Three things, all on the document check.

1. **A copy of an already-filed file gets the cheap fix.** The check
   now compares every unfiled file, byte for byte, against the files
   already filed in Doc/Questionnaires and Doc/Technical. A copy gets
   a proposed action: archive it, the filed one is the keep. Before,
   that exact case either slipped through unseen or blocked the whole
   batch as "target filename exists", and the block also silenced the
   rename questions. Now, approving the archive dissolves the block
   and the renames are asked again. Same name with DIFFERENT content
   still blocks, because that needs a person.
2. **A year mismatch is a conversation now.** For each document whose
   stated year differs from the survey folder's year, the check asks:
   waive it, open the agent, or leave it? A waive records a real
   waiver with the reason, so the next run is quiet about it, and the
   "Still waiting for a person" history line stops counting it. The
   agent choice opens the doc-check agent; on exit, the closing
   question offers waive, archive, or leave, and the archive is
   confirmed with its own sentence and y/n. Every decline is logged.
   A run with no keyboard leaves everything, as always.
3. **A safety hole is closed.** The chat tool that carries out a
   numbered proposed action trusted the JSON file's field values. A
   hand-edited step could name a path outside Doc and have a file
   moved from there. Both the tool and the executor now refuse any
   step whose names are not plain file names, out loud.

An adversarial design review (two judges) shaped all three before a
line was written: it caught that the year conversation would never
fire on the exact survey it exists for, that the agent detour must
book itself like the normal agent offer, and the safety hole in 3.

**Why.** Requested directly: filed files must join the duplicate
check, and a year mismatch should ask instead of shrug.

**What you will see.** New archive proposals naming "the filed" copy,
per-file year questions after the action questions, and fewer blocked
batches that go silent.

## 2026-09-08 — The robot leaves a proof of life (`562019f`)

**What changed.** Every watcher tick now writes one small file on the
running machine, `runs/.last_tick.txt`: the time and what the tick
did ("tick in progress.", "nothing to run.", "processed <id>: exit
0", "git pull failed; did not run.", or "tick crashed: ..."). The
file stays on the laptop and is never pushed.

An adversarial review of the change then drove four more fixes:

1. A tick that crashes still writes the heartbeat before it dies. The
   file must not miss the one outcome it exists for.
2. A tick that dies holding the lock no longer wedges the watcher
   forever. A lock older than the run limit counts as abandoned and
   is removed; a live long tick refreshes its lock so it is never
   mistaken for a dead one.
3. The file is replaced in one step, never truncated in place, so a
   reader never sees it half-written. A failed write prints a warning
   instead of staying silent.
4. A refused request is reported as "processed", not "ran", because
   it never ran.

**Why.** A quiet tick used to leave no trace, so "is the robot alive?"
had no easy answer. Now one glance at one file answers it.

**What you will see.** Open `runs\.last_tick.txt` in the repo folder
on the laptop. It shows the last tick that owned the file.

## 2026-09-08 — The watcher never waits for an answer (`0f7f9bd`)

**What changed.** On Windows, git asks "Deletion of directory failed.
Should I try again?" when another program holds a lock on git's
internal files while git tidies them up. On the work laptop that
program is OneDrive: the repository sits in a OneDrive-synced folder,
and OneDrive locks the files while it uploads them. A scheduled
watcher tick has nobody to answer, so the watcher now runs git in a
mode where it cannot ask questions: it takes "no" on its own (the
leftover is harmless) and skips the tidy-up during ticks altogether.

**Why.** The first real laptop setup hit this question dozens of times
in a row. By hand you can answer; the scheduler cannot. The durable
fix is a clone outside OneDrive; the watcher now survives either way.

**What you will see.** Nothing — which is the point. Ticks never stall.

## 2026-09-08 — One laptop can ask another to run, through git

**What changed.** A new mailbox lets the MacBook ask the work laptop to
run a pipeline command, and read the full trace afterwards, without
anyone touching the laptop.

- On the asking machine: `python3 Codes/remote/request_run.py
  "<survey path on the laptop>"` writes a request file and pushes it.
- On the running machine: a small watcher
  (`Codes/remote/watch_and_run.py`), started every few minutes by the
  operating system's own scheduler, pulls, sees the request, runs the
  command, and pushes back everything it printed plus the run's own
  reports, under `runs/results/<id>/`.

Three safety rules, tested in both directions:

1. A request can only name commands on a short allowlist; it can never
   carry a program of its own.
2. The run has NO keyboard, so every consent question answers itself
   "no": a remote run can look and report, never change files or
   spend money. A person at the laptop still types every yes.
3. The results carry survey metadata (names, counts, verdicts) into
   the private repository, never the data. `--status-only` keeps even
   the metadata local.

**Why.** Every good bug this month was found by running on the real
laptop, and walking to it for every run does not scale.

**What you will see.** Ask from the Mac, pull a few minutes later, and
read the exact screen the laptop saw, plus its logs.

## 2026-09-07 — Disagreements are recorded, name clashes are refused (`af964b3`)

**What changed.** Three smaller fixes from the same review that drove
the last two entries.

1. **Two program files that disagree are now recorded.** When a survey
   ships two do-files that label the same variable differently (an
   English one and a local-language one, or an old and a new version),
   the later file still wins — that is what Stata itself would do —
   but the check now writes the disagreement into its report: which
   file won, which lost, for which variable. Before, the loser
   vanished without a trace.
2. **Same file name, different folder: both held back.** Two datasets
   both named `hh.dta` in different quarter folders used to be mixed
   up when writing labels into the harmonizer workbook, and one
   quarter's labels could land in the other quarter's cells. Now
   neither is written and the run says why, with the fix (rename one
   file, or run one at a time).
3. **A known limit is now proven by a test.** Labels on Stata's
   special missing codes (like `.a` for "not applicable") are dropped
   on purpose — the label sets carry whole numbers only — and a test
   now proves the integer labels beside them survive intact.

**Why.** Silent losers and silent mix-ups are the kind of small wrong
that surfaces months later with no trail.

**What you will see.** A new "Command files that disagree" section on
the completeness report when it applies, and a clear refusal line when
two datasets share a file name.

## 2026-09-07 — The label check reads two new sources and sees text codes (`839309f`)

**What changed.** The variable label check (the tool that finds
unlabelled variables and tries to fill them from the survey's own
files) now reads two kinds of files it used to ignore, and it now
notices a kind of variable it used to miss.

1. **DDI codebook files.** A survey converted from Nesstar comes with
   a companion file (an XML "codebook") that lists what every variable
   and every code means. The check now reads it. A codebook that
   describes several datasets is applied carefully: labels for the
   person file never land on the household file.
2. **SPSS syntax files.** A file ending in `.sps` contains commands
   like `VALUE LABELS sex 1 'Male' 2 'Female'`. These are facts, and
   the check now reads them. This helps most when the survey ships the
   `.sps` but not the SPSS data file itself.
3. **Text-coded categories.** A variable holding "M"/"F" instead of
   1/2 used to pass silently. It is now reported with its own status,
   `string_coded`, and the report says the fix plainly: the variable
   must be *encoded* (turned into numbers with labels). When any
   source states what "M" means, the report shows that mapping.
4. **Less noise.** A column where every row holds the same value (like
   `year = 2019`) is no longer flagged as a missing-label problem.
   More weight-variable names (`pweight`, `hhweight`, ...) are
   recognized, so weights stop being flagged too.

**Why.** A review found that the check reported "no label found" for
gaps the survey's own files answered exactly, and that whole classes of
real problems (text codes) were invisible.

**What you will see.** Fewer false alarms, more real answers filled in,
and a new row on the completeness report. Note: on surveys with text
codes, the completeness verdict can change from "ok" to "review". That
is the check finally seeing a real gap, not a mistake.

The order of trust is unchanged and now covers the new sources: the
dataset's own label always wins, then the survey's do-files, then the
original SPSS data file, then the `.sps` syntax, then the DDI codebook.
A later source only ever fills what earlier ones left empty.

## 2026-09-07 — Two-column keys: household + line number (`0bf1d7f`)

**What changed.** The dataset relationships check can now find keys
made of TWO columns. Many surveys identify a person by household
number plus line number, where neither column alone is unique. The
check tries pairs of columns when no single column links two files,
and the proposed Stata script then merges on both columns together.

**Why.** This is the most common person key in labor force surveys,
and the check could not see it at all.

**What you will see.** Files that used to stand alone now connect. If
even the pair search finds nothing, the report says which columns a
wider key might hide in, so a person knows where to look.

## 2026-09-07 — The relationships check understands real surveys (`33981d9`, `51c4cc7`)

**What changed.** The check that maps how a survey's datasets fit
together was rebuilt in two steps, after a formal review of the design.

1. **Keys that drift still match.** The id `1`, the id `1.0`, and the
   id `0001` are the same person. The check now compares ids in a
   cleaned form, so files link even when one stores the id as a
   decimal or with leading zeros. The proposed script includes the
   line that fixes the type before merging. When cleaning would be
   unsafe (two genuinely different ids that only differ by padding),
   nothing is cleaned and a person is told.
2. **A second interview is never thrown away.** Two files with the
   same people and the same questions used to be treated as "delivered
   twice", and one was discarded. Now the check compares the actual
   answers, question by question, for a sample of shared people. All
   answers match: it is a copy, discard one. Some questions have new
   answers: it is a second interview (a panel), keep both, and say so.
   Two files with identical bytes are still recognized as copies
   immediately.
3. **Household joins exist.** A household id repeats once per family
   member, so it is not unique — and the old check refused to use it.
   Now it links the household file to the person file, and the
   proposed script uses the correct join type (`m:1`), measured from
   the data, never assumed.
4. **Quarters stack correctly.** Four quarterly files used to produce
   six broken pairwise stack proposals. Now they produce ONE chain
   that stacks all four and adds a column saying which quarter each
   row came from.
5. **The proposed script is honest.** Every merge keeps its match
   diagnostics, so the rows that matched nothing stay visible; the
   script never silently deletes that evidence.

**Why.** A gap review built ten realistic survey shapes and showed the
old check failed on most of them.

**What you will see.** Better connection maps, correct scripts for
quarterly surveys, and a new caution: when two files hold the same
people with different answers, the check keeps both and asks a person,
instead of deciding alone.

## 2026-09-06 / 07 — The converter survives locked-down laptops (`59b75da`, and `9f137ee`, `65fce47` below)

**What changed.** Office-file conversion on the work laptops kept
being blocked by security policy: first PowerShell, then the Windows
Script Host. Now, before offering any conversion, the tool test-runs
each route and offers only routes that actually work on that machine.
The preferred route is a small Python program that drives Word, Excel
or PowerPoint directly, with no script engine in between, so no script
policy can block it. The pipeline installs the needed Python package
by itself on Windows.

**Why.** Twice, a person typed "yes" to a conversion that then failed
because of a policy the tool could not see. A yes must never be spent
on something that cannot happen.

**What you will see.** On a locked-down laptop, either the conversion
just works (via the Python route), or the offer does not appear and
the screen tells you the one-line fix.

## 2026-09-06 — Everything is generalized: any legacy Office file (`65fce47`)

**What changed.** Conversion is no longer only ".doc to .docx". The
rule is now: if the pipeline cannot read a file and an Office program
could, offer to convert it. Old Word files become `.docx`. A broken
`.xls` becomes `.xlsx` (a healthy `.xls` is left alone, because the
pipeline reads those). Slides (`.ppt`) become a PDF, because the
pipeline reads PDFs. Also, the chat agent gained a tool that carries
out a numbered proposed action ("do proposed action 2") after a typed
yes.

**Why.** Requested directly: a general solution instead of one rule
per file type, and a way for the agent to execute the plan.

## 2026-09-06 — The screen leads with problems and solutions (`9f137ee`, `e2178c5`, `085aeaa`)

**What changed.**

1. The document check screen now starts with the state, the reasons,
   and the numbered list of proposed actions — before the big table.
   The same list is saved as a file (`proposed_actions.json`) so the
   chat agent reads exactly what the person saw.
2. Moving the provenance ReadMe into its correct folder is its own
   proposed action now, and it stays available even when other actions
   are blocked.
3. A large adversarial review then confirmed and fixed 21 defects in
   the recent work (the worst: a run could crash after files had
   already moved and then falsely claim nothing was filed), and the
   screen was made quieter: each fact is said once, declines print a
   small "skipped." so a registered no is visible, and the closing
   summary keeps only the outcome and the report locations.

## 2026-09-05 / 06 — One action, one yes; and a complete memory (`bcfecab`, `49f97ae`, `f203d59`, `688f65a`, `e331912`, `31bcc6e`)

**What changed.**

1. **One question per action.** The document check no longer asks one
   big "confirm all?". It first offers the doc-check agent, then asks
   about each proposed action separately. Actions run immediately,
   print "done" in green or "action cannot be done" in red, and the
   screen reprints at the end showing the new state.
2. **Waivers.** A person can waive a finding with a reason ("this is
   fine, the questionnaire is reused"). The file then shows `WA`
   instead of "needs a person", and the waiver dies by itself if the
   file's content changes.
3. **The log became complete.** Every decision a person makes and
   every change to the survey's files now lands in the run log —
   including everything the chat agent does, every decline, every
   failure, and every conversion. A survey where somebody said "no"
   no longer looks like a survey nobody opened.
4. **Nesstar joined the pipeline.** A Nesstar container is now
   planned, asked about, converted (by Python, since Stata cannot open
   one) and logged like any other data file.
5. Word conversions force document macros off, so a document from
   outside can never run code during conversion.

---

*Entries before 2026-09-05 predate this log.*
