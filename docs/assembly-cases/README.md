# How the assembly joins the data files of a survey

A survey often has several data files. It can have one file for the households and one file for the persons. It can also have one file for each quarter or each area. Sometimes it has a file of activities.

The assembly joins the files into the final file, `assembled.dta`, with one row for each person. The harmonization then reads only that file.

The assembly makes two kinds of join.

- An append stacks files that hold the same questions for different people or periods. For example, it stacks the urban file on the rural file, or quarter 1 on quarter 2.
- A merge adds the columns of one file to the rows of another file. For example, it adds the household size from the household file onto each person of that household.

The order of the joins matters. First, the assembly stacks the files that belong together. Then it picks the master. The master is the largest file that has one row for each person. Then it merges the other files onto the master, from the coarsest level to the finest.

## How the assembly makes a plan

1. The code measures each file. It finds the level, the number of rows and the key of the file. It also finds the people that two files share, and whether the same households come back over time.
2. The data prep agent reads these facts and the names and labels of the files. It sees no data value. It proposes the appends and the merges. It marks each one sure or unsure and gives one reason for each.
3. The code picks the master and checks the plan. A plan can run if each key is unique and each merge keeps the rows of the master.
4. The block RELATIONS shows the plan. A person confirms the plan, changes one item, or talks to the agent. The assembly joins no file before a person types yes.

If something needs a person, the plan raises a flag. For example, the same household is in the urban file and in the rural file. The plan keeps every row. It does not drop a row by itself.

## When two files hold the same column

Stata builds `assembled.dta` from a do-file. Python only measures the files before the join. Two files can hold a column with the same name that is not a key. The do-file then handles the column in one of two ways.

- If the column is the same in both files, the final file keeps one column. A row that both files hold keeps the value of the master. A row that only the second file holds takes its value from the second file.
- If the column differs in its label or in its values on the same people, the final file keeps both copies. The copy from the master is `<name>_1`. The copy from the second file is `<name>_2`. Each copy keeps its own variable label and its own value labels. For example, `happiness_1` is happiness with education, and `happiness_2` is happiness with work (S32).

The plan shows a note in both cases.

## The codes on the case pages

The case pages use short codes for the rules of the plan.

| Code | What it means |
|---|---|
| R0 | If no file has an append partner, the work starts at the merges. |
| R1 | Files with the same content and a different coverage, such as two quarters or two areas, are append partners. |
| R2 | The plan compares the partners. It counts the people that the partners share and the rows that are equal. It flags the equal rows. It never refuses an append. |
| R4 | The master is the largest file or stack with one row for each person. |
| R5 | The plan merges the other files onto the master from the coarsest level to the finest. It merges lookup tables last. |
| R6 | Each merge keeps the rows of the master. The plan first reshapes a file finer than a person to one row per person. |
| R7 | Two files with the same content and the same coverage are duplicates. |
| R8 | The final file must have one row for each person. If a person repeats, the plan flags that person. |
| R9 | The plan puts the quarter, or another time column, into the household key when the same households come back. |

A letter in brackets, such as decision (b), names a decision of the GLD team.

- Under decision (b), the plan reshapes an activity file before the merge.
- Under decision (c), files that split by area, sex, age or region are append partners.
- Under decision (d), the plan keeps every row of an append. It also flags an overlap.
- Under decision (e), the plan runs the panel check before it reads an equal row.
- Under decision (g), a stack with a flagged overlap can be the master.

## The cases

Each case is a small invented survey that tests one point of the logic. All file names and counts are invented examples.

| Case | Description |
|---|---|
| [S01](cases/S01.md) | One household file and one individual file |
| [S02](cases/S02.md) | Individual and household files, one pair for each area |
| [S03](cases/S03.md) | One individual file and one activity file |
| [S04](cases/S04.md) | Individual, activity and household files |
| [S05](cases/S05.md) | Roster for all ages and labor module for age 15 and over |
| [S06](cases/S06.md) | Person and household files with a geography lookup table |
| [S07](cases/S07.md) | Three person modules of the same size and a household file |
| [S08](cases/S08.md) | Person and household files with a cluster file |
| [S09](cases/S09.md) | Four quarterly person files of a rotation panel |
| [S10](cases/S10.md) | Urban and rural person files that number the households from 1 |
| [S11](cases/S11.md) | Males file and females file |
| [S12](cases/S12.md) | One person file for each region, with no region word |
| [S13](cases/S13.md) | Quarterly person files and quarterly household files |
| [S14](cases/S14.md) | Monthly person files and quarterly household files |
| [S15](cases/S15.md) | Individual, activity and household files for each area |
| [S16](cases/S16.md) | The same person file two times |
| [S17](cases/S17.md) | A rural file that shares rows with the urban file |
| [S18](cases/S18.md) | Files for age 15 and over and for under 15, with different columns |
| [S19](cases/S19.md) | A labor file that repeats two persons, next to a clean roster |
| [S20](cases/S20.md) | A person file that repeats persons, with no other person file |
| [S21](cases/S21.md) | Quarterly person files with no quarter column |
| [S22](cases/S22.md) | One person file for each rotation group |
| [S23](cases/S23.md) | Quarterly person files and one annual household file |
| [S24](cases/S24.md) | One person file and one household file that hold four waves |
| [S25](cases/S25.md) | Four quarterly person files of a repeated cross-section |
| [S26](cases/S26.md) | Quarterly person files of a rotation panel with second visits |
| [S28](cases/S28.md) | Three versions of one person file, with a smaller copy and a version with new questions |
| [S29](cases/S29.md) | A person file and a file of other people aged 15 and below |
| [S30](cases/S30.md) | Five modules, each with four quarters |
| [S31](cases/S31.md) | A labor file and an education file that share weight, hhid and pid |
| [S32](cases/S32.md) | A labor file and an education file that share a column name with two meanings |
