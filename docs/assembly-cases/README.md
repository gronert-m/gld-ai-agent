# How the assembly joins the data files of a survey

A survey often has several data files. It can have one file for the households and one file for the persons. It can also have one file for each quarter or each area. Sometimes it has a file with one row for each activity of a person.

The assembly is the step before the harmonization. It joins the files into the final file, `assembled.dta`, with one row for each person. The harmonization then reads only that file.

The assembly makes two kinds of join.

- An append stacks files that hold the same questions for different persons or periods. For example, it stacks the urban file on the rural file, or quarter 1 on quarter 2. The file that an append makes is a stack.
- A merge adds the columns of one file to the rows of another file. For example, it adds the household size from the household file onto each person of that household.

First, the assembly stacks the files that belong together. Then it picks the master. The master is the largest file or stack that has one row for each person. Last, it merges the other files onto the master, from the coarsest level to the finest.

The order has two exceptions. A file waits until the master holds the column that the merge uses as its key. For example, the cluster file waits for the household file, which adds the column `psu` to the master (S08). A lookup table always merges last (S06).

## How the assembly makes a plan

1. The code, a Python program, reads each file and records the level, the number of rows and the key of the file. It also compares each pair of files that the plan could append. It checks whether the same households come back over time.
2. The data prep agent, an AI model, reads these facts and the names and labels of the files. It does not read the data values. It proposes the appends and the merges. It marks each one sure or unsure and gives one reason for each.
3. The code picks the master and checks the plan. A plan can run if each key is unique and each merge keeps the master at one row for each person.
4. The screen of the tool shows the plan in the block RELATIONS. A reviewer confirms the plan, changes one item, or talks to the agent. The assembly joins the files only after the reviewer types yes.

If a case needs a decision by the reviewer, the code raises a flag. For example, the same household is in the urban file and in the rural file. The plan appends both files and keeps every row. The flag names the persons that repeat.

The plan can leave out data in two ways. It can leave out a whole file, such as a copy of another file (S16). The plan table lists that file with the join Not used. A merge also drops the rows of the second file that match no row of the master (S06). The reviewer sees both in the plan before the assembly joins any file.

## When two files hold the same column

Stata builds `assembled.dta` from a do-file. The Python code joins no file. Two files can hold a column with the same name that is not a key. The do-file then handles the column in one of two ways.

The plan first compares the two copies row by row, for the persons that both files hold.

- If every row is the same, the final file keeps one column. A row that both files hold keeps the value of the master. A row that only the second file holds takes its value from the second file.
- If any row differs, the final file keeps both copies. The copy from the master is `<name>_1`. The copy from the second file is `<name>_2`. Each copy keeps its own variable label and its own value labels. The plan shows a flag, and the reviewer decides which copy the harmonization uses. For example, `happiness_1` is happiness with education, and `happiness_2` is happiness with work (S32).

## Words on the case pages

- The key of a file is the set of columns that identify one row, such as `hhid` and `pid` in a person file. The final key is the key of the final file.
- The level of a file says what one row is. The levels from the coarsest to the finest are cluster, household, person and activity. A file with the level lookup is a list of codes with their names, such as district names.
- The content of a file is the set of questions that it holds. A module is one part of the questionnaire, such as the labor module.
- The coverage of a file is the part of the survey that it holds, such as one area, one age group or one quarter. The coverage all means the whole survey.
- The comparison of two files counts the key values that both files hold and the rows that are equal in every column.
- The agent proposes an append for two files that hold the same content and have a different coverage. A split by area, sex, age, region or quarter gives a different coverage.
- Two files with the same content and the same coverage are duplicates. Before the plan calls two files duplicates, the code compares their rows. The plan does not append duplicates.
- Two appended files overlap if the same persons are in both, although each file should hold different persons. The code flags an overlap.
- The column `slice` tells appended files apart. The append adds it if the files give the same ids to different persons and no column tells the files apart. It also adds it if each file is one period and no column holds the period. It holds one value for each file, such as urban and rural.
- A period is the time that the rows of a file cover, such as a quarter, a month or a wave. The time column of a file holds the period of each row.
- The panel check tests a stack of periods and gives a verdict. The pages show two verdicts. In the first, the same households or persons come back in later periods, so the survey is a rotation panel. The final key then holds the time column, and equal rows in two periods raise no flag. In the second, no household or person comes back, so the final key leaves the time column out.
- The panel check trusts the ids. If a household number starts again in each period, the check treats the new household as the old one (S14).
- A cross-section interviews each person one time. A rotation panel brings the same households back in later periods. A repeated cross-section interviews other households in each period. A page that does not name the survey type describes a cross-section.

## The cases

Each case is a small invented survey that tests one situation. No number on the pages measures a real survey. Each page has three parts. They are the case, the files and the resulting merge plan.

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
| [S28](cases/S28.md) | Three versions of one person file |
| [S29](cases/S29.md) | A person file and a file of other persons aged 15 and below |
| [S30](cases/S30.md) | Five modules, each with four quarters |
| [S31](cases/S31.md) | A labor file and an education file that share weight, hhid and pid |
| [S32](cases/S32.md) | A labor file and an education file that share a column name with two meanings |

The list has no S27. S27 is a proposed case that has no page.
