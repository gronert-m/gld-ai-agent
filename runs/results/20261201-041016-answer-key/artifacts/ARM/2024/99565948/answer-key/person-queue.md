# The person queue of ARM_2024_99565948, generation 0

The queue has 58 entries.

Write the answers into `queue/answers.json` and run `apply-review`. The file holds an object with the list `answers`. Each answer holds `queue_id` and `decision`.
The decisions are `accept`, `reading_1`, `reading_2`, `new_answer`, `not_an_item` and `reject_rule`. A `new_answer` also holds the item in `answer`.

## q001: item B1@p2, pages 2

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B1` on page 2, form `box`, sure false
  - Question: B1 The NN of H/H
  - Write-in: mark None, unit None, -> None
  - Rule gap: The household roster grid repeats this column for ten printed household-member rows.
- reading_2: `B1` on page 2, form `box`, sure false
  - Question: B1 The NN of H/H
  - Write-in: mark None, unit None, -> None
  - Rule gap: The household roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. The page prints B1 beneath “The NN of H/H” as a roster column repeated for ten household-member rows.

## q002: item B2, pages 2

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B2` on page 2, form `box`, sure false
  - Question: B2 Name of the respondent
  - Write-in: mark None, unit None, -> None
  - Notes: (Don't specify (mention) guests up to 3 months)
  - Rule gap: The household roster is printed as a repeated grid with rows 1 through 10.
- reading_2: `B2` on page 2, form `box`, sure false
  - Question: B2 Name of the respondent
  - Write-in: mark None, unit None, -> None
  - Notes: (Don't specify (mention) guests up to 3 months)
  - Rule gap: The household roster grid repeats this column for ten printed household-member rows.
- Verdict: reading_2, sure false. B2 is the respondent-name roster column, and the parenthetical guest instruction is a note rather than question text.

## q003: item B3, pages 2

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B3` on page 2, form `codes`, sure false
  - Question: B3 Sex
  - Codes: 1 Male; 2 Female
  - Rule gap: The household roster grid repeats this coded column for ten printed household-member rows.
- reading_2: `B3` on page 2, form `codes`, sure false
  - Question: B3 Sex
  - Codes: 1 Male; 2 Female
  - Rule gap: The household roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. The B3 roster column prints Sex with codes 1 Male and 2 Female.

## q004: item B4, pages 2

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B4` on page 2, form `codes`, sure false
  - Question: B4 Relationship to H/H head
  - Codes: 1 H/H’s first registered member; 2 Wife / Husband / Spouse; 3 Daughter / Son; 4 Mother / Father; 5 Sister / Brother; 6 Daughter- in-law / Son- in-law; 7 Mother-in-law / Father-in-law; 8 Grandmother / Grandfather; 9 Grandchild; 10 Other relative (e.g., great-grandchild); 11 No relationship (e.g., granchild's /great granchild’s wife/husband); 12 Baby0sitter / housemaid (living in H/H)
  - Notes: (code see below)
  - Rule gap: The household roster is printed as a repeated grid with rows 1 through 10.
- reading_2: `B4` on page 2, form `codes`, sure false
  - Question: B4 Relationship to H/H head
  - Codes: 1 H/H’s first registered member; 2 Wife / Husband / Spouse; 3 Daughter / Son; 4 Mother / Father; 5 Sister / Brother; 6 Daughter- in-law / Son- in-law; 7 Mother-in-law / Father-in-law; 8 Grandmother / Grandfather; 9 Grandchild; 10 Other relative (e.g., great-grandchild); 11 No relationship (e.g., granchild's /great granchild’s wife/husband); 12 Baby0sitter / housemaid (living in H/H)
  - Notes: (code see below)
  - Rule gap: The household roster grid prints the relationship code list below the repeated answer cells.
- Verdict: reading_2, sure false. B4 is the relationship roster column, with “(code see below)” as a note and the twelve codes printed below the grid.

## q005: item B5, pages 2

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B5` on page 2, form `line`, sure false
  - Question: B5 Date of birth
  - Write-in: mark None, unit month, -> None
  - Rule gap: The household roster prints the date of birth across separate B5 and B6 columns.
- reading_2: `B5` on page 2, form `date_parts`, sure false
  - Question: B5 Date of birth
  - Write-in: mark None, unit month, -> None
  - Rule gap: The roster prints month and year as separately numbered columns under one Date of birth heading.
- Verdict: reading_2, sure false. The Date of birth heading is divided into separately numbered B5 and B6 date-part columns; B5 is the month part.

## q006: item B6, pages 2

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B6` on page 2, form `line`, sure false
  - Question: B6 Date of birth
  - Write-in: mark None, unit year, -> None
  - Rule gap: The household roster prints the date of birth across separate B5 and B6 columns.
- reading_2: `B6` on page 2, form `date_parts`, sure false
  - Question: B6 Date of birth
  - Write-in: mark None, unit year, -> None
  - Rule gap: The roster prints month and year as separately numbered columns under one Date of birth heading.
- Verdict: reading_2, sure false. The Date of birth heading is divided into separately numbered B5 and B6 date-part columns; B6 is the year part.

## q007: item B7, pages 2

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B7` on page 2, form `codes`, sure false
  - Question: B7 What is the highest level of your [Name's] education?
  - Codes: 1 Illiterate; 2 No primary; 3 Primary; 4 Basic; 5 Secondary / higth; 6 Vocational; 7 Secondary; 8 Bachelor’s degree; 9 Master’s degree; 10 Certified specialist; 11 Post-graduate (Ph. D, doctorate, internship, residency)
  - Notes: 6 years and above
  - Rule gap: The household roster grid repeats this coded education column for household-member rows.
- reading_2: `B7` on page 2, form `codes`, sure false
  - Question: B7 What is the highest level of your [Name's] education?
  - Codes: 1 Illiterate; 2 No primary; 3 Primary; 4 Basic; 5 Secondary / higth; 6 Vocational; 7 Secondary; 8 Bachelor’s degree; 9 Master’s degree; 10 Certified specialist; 11 Post-graduate (Ph. D, doctorate, internship, residency)
  - Notes: 6 years and above
  - Rule gap: The household roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. B7 is the coded education-level roster column under the printed “6 years and above” statement.

## q008: item B8, pages 2

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B8` on page 2, form `codes`, sure false
  - Question: B8 When did you[Name] finish the last and highest education?
  - Codes: 1 Up to 2000; 2 2001-2005; 3 2006-2011; 4 Since 2012, specify the year
  - Notes: 6 years and above | (specif the year)
  - Rule gap: The household roster grid repeats this coded column and embeds a year specification in response 4.
- reading_2: `B8` on page 2, form `codes`, sure false
  - Question: B8 When did you[Name] finish the last and highest education?
  - Codes: 1 Up to 2000; 2 2001-2005; 3 2006-2011; 4 Since 2012, specify the year
  - Notes: (specif the year) | 6 years and above
  - Rule gap: The household roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. The page places “6 years and above” before B8 and then prints “(specif the year)” in the B8 column, matching reading_1's note order.

## q009: item B9, pages 2

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B9` on page 2, form `codes`, sure false
  - Question: B9 Are you [Name] currently attending school or any educational institution?
  - Codes: 1 Yes; 2 No -> B11; 3 Do not know -> B11; 4 Difficult to answer; 5 Postponement
  - Notes: 6 years and above
  - Rule gap: The household roster is printed as a repeated grid with rows 1 through 10.
- reading_2: `B9` on page 2, form `codes`, sure false
  - Question: B9 Are you [Name] currently attending school or any educational institution?
  - Codes: 1 Yes; 2 No -> B11; 3 Do not know -> B11; 4 Difficult to answer; 5 Postponement
  - Notes: 6 years and above
  - Rule gap: The household roster grid repeats this coded column for household-member rows.
- Verdict: reading_2, sure false. B9 is a Section B roster column, and the page prints skips from No and Do not know to B11.

## q010: item B10, pages 2

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B10` on page 2, form `codes`, sure false
  - Question: B10 At what stage of study you[Name] currently are/is?
  - Codes: 0 Pre-school; 1 Primary school; 2 Basic school; 3 Secondary / higth school; 4 College; 5 Bachelor’s degree; 6 Master’s degree / internshop / residency; 7 Ph.D. / doctorate; 8 Do not know; 9 Difficult to answer
  - Notes: 6 years and above
  - Rule gap: The household roster grid repeats this coded education column for household-member rows.
- reading_2: `B10` on page 2, form `codes`, sure false
  - Question: B10 At what stage of study you[Name] currently are/is?
  - Codes: 0 Pre-school; 1 Primary school; 2 Basic school; 3 Secondary / higth school; 4 College; 5 Bachelor’s degree; 6 Master’s degree / internshop / residency; 7 Ph.D. / doctorate; 8 Do not know; 9 Difficult to answer
  - Notes: 6 years and above
  - Rule gap: The household roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. B10 is the coded current-stage-of-study roster column under Section B and the “6 years and above” statement.

## q011: item B11, pages 2

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B11` on page 2, form `codes`, sure false
  - Question: B11 Your [Name's] marrital status
  - Codes: 1 Single; 2 Married; 3 Widowed; 4 Dovorced / separated
  - Notes: (15 years and above)
  - Rule gap: The household roster grid repeats this coded column for household-member rows.
- reading_2: `B11` on page 2, form `codes`, sure false
  - Question: B11 Your [Name's] marrital status
  - Codes: 1 Single; 2 Married; 3 Widowed; 4 Dovorced / separated
  - Notes: (15 years and above)
  - Rule gap: The household roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. The page prints B11 as the marital-status roster column and “(15 years and above)” as its note.

## q012: item B12, pages 2

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B12` on page 2, form `codes`, sure false
  - Question: B12 Is there a person with disability in your H/H?
  - Codes: 1 Yes, group I; 2 Yes, group II; 3 Yes, group III; 4 Child with a disability (< 18 years); 5 No
  - Notes: (specify for all members of H/H)
  - Rule gap: The household roster is printed as a repeated grid with rows 1 through 10.
- reading_2: `B12` on page 2, form `codes`, sure false
  - Question: B12 Is there a person with disability in your H/H?
  - Codes: 1 Yes, group I; 2 Yes, group II; 3 Yes, group III; 4 Child with a disability (< 18 years); 5 No
  - Notes: (specify for all members of H/H)
  - Rule gap: The household roster grid repeats this coded column for household-member rows.
- Verdict: reading_2, sure false. B12 is the Section B disability roster column, with “(specify for all members of H/H)” printed as a note.

## q013: item B1@p3, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C2, C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B1` on page 3, form `box`, sure false
  - Question: B1 The NN of H/H
  - Write-in: mark None, unit None, -> None
  - Rule gap: The population-movement roster is printed as a repeated grid with rows 1 through 10.
- reading_2: `B1` on page 3, form `box`, sure false
  - Question: B1 The NN of H/H
  - Write-in: mark None, unit None, -> None
  - Rule gap: The population-movement roster repeats the Section B household-member identifier column.
- Verdict: reading_2, sure false. Section C explicitly repeats B1 as the household-member identifier column before C1 through C12.

## q014: item C1, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `C1` on page 3, form `codes`, sure false
  - Question: C1 [Name's] Place of birth
  - Codes: 1 Yerevan; 2 Another city of Armenia (RA); 3 RA village; 4 Artsakh; 5 Georgia; 6 Russia; 7 CIS other country; 8 Syria; 9 European country; 10 USA, Canada; 11 Other (specify)
  - Rule gap: The population-movement roster is printed as a repeated grid with rows 1 through 10.
- reading_2: `C1` on page 3, form `codes`, sure false
  - Question: C1 [Name's] Place of birth
  - Codes: 1 Yerevan; 2 Another city of Armenia (RA); 3 RA village; 4 Artsakh; 5 Georgia; 6 Russia; 7 CIS other country; 8 Syria; 9 European country; 10 USA, Canada; 11 Other (specify)
  - Rule gap: The population-movement roster repeats this coded column for ten household-member rows.
- Verdict: reading_2, sure false. The page prints an Other (specify) slot for code 11, but it does not print the caption “office code.”

## q015: item C2, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `C2` on page 3, form `codes`, sure false
  - Question: C2 [Name's] Country of Citizenship
  - Codes: 1 Armenia (RA); 2 RA and other country; 3 Artsakh; 4 Georgia; 5 Russia; 6 CIS other country; 7 Syria; 8 European country; 9 USA, Canada; 10 Other (specify); 11 Stateless; 12 Do not know
  - Rule gap: The population-movement roster repeats this coded column for ten household-member rows.
- reading_2: `C2` on page 3, form `codes`, sure false
  - Question: C2 [Name's] Country of Citizenship
  - Codes: 1 Armenia (RA); 2 RA and other country; 3 Artsakh; 4 Georgia; 5 Russia; 6 CIS other country; 7 Syria; 8 European country; 9 USA, Canada; 10 Other (specify); 11 Stateless; 12 Do not know
  - Rule gap: The population-movement roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. The page prints an Other (specify) slot for code 10, but no printed “office code” caption.

## q016: item C3, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `C3` on page 3, form `codes`, sure false
  - Question: C3 Has [Name] always (usually) lived in this place during the 2022 (province / In Yerevan)
  - Codes: 1 Yes; 2 No
  - Notes: * INTERVIEWER! • Refers to column C3 and C4 Within the framework of this survey: • MOVE within the Armenia is a move from province to Yerevan or move from Yerevan to province for 3 months or more • Military compulsory service does not consider as MOVE.
  - Rule gap: The population-movement roster repeats this coded column for ten household-member rows.
- reading_2: `C3` on page 3, form `codes`, sure false
  - Question: C3 Has [Name] always (usually) lived in this place during the 2022 (province / In Yerevan)
  - Codes: 1 Yes; 2 No
  - Notes: Within the framework of this survey: • MOVE within the Armenia is a move from province to Yerevan or move from Yerevan to province for 3 months or more • Military compulsory service does not consider as MOVE.
  - Rule gap: The population-movement roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. The interviewer block explicitly refers to C3 and C4 and includes the printed definition of MOVE.

## q017: item C4, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `C4` on page 3, form `codes`, sure false
  - Question: C4 Since January 1 of last year, has [Name] moved/departed from/arrived at the given residence for 3 months* or more?
  - Codes: 1 Yes; 2 No -> C10
  - Notes: (departure from this settlement / arrival or returning to this settlement) | * also refers to INTENTION | * INTERVIEWER! • Refers to column C3 and C4 Within the framework of this survey: • MOVE within the Armenia is a move from province to Yerevan or move from Yerevan to province for 3 months or more • Military compulsory service does not consider as MOVE.
  - Rule gap: The population-movement roster repeats this coded column for ten household-member rows.
- reading_2: `C4` on page 3, form `codes`, sure false
  - Question: C4 Since January 1 of last year, has [Name] moved/departed from/arrived at the given residence for 3 months* or more?
  - Codes: 1 Yes; 2 No -> C10
  - Notes: (departure from this settlement / arrival or returning to this settlement) | * also refers to INTENTION | Within the framework of this survey: • MOVE within the Armenia is a move from province to Yerevan or move from Yerevan to province for 3 months or more • Military compulsory service does not consider as MOVE.
  - Rule gap: The population-movement roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. C4 owns the parenthetical explanation, the INTENTION footnote, and the interviewer block referring to C3 and C4; No skips to C10.

## q018: item C5, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `C5` on page 3, form `codes`, sure false
  - Question: C5 Please, specify the character of the LAST move*
  - Codes: 1 Came from Yerevan/ another province of Armenia; 2 Arrived in Armenia from other country (also Artsakh) for a first time; 3 Returned from other country; 4 Moved to Yerevan/ another province of Armenia; 5 Departed to other country (also Artsakh)
  - Rule gap: The population-movement roster is printed as a repeated grid with rows 1 through 10.
- reading_2: `C5` on page 3, form `codes`, sure false
  - Question: C5 Please, specify the character of the LAST move*
  - Codes: 1 Came from Yerevan/ another province of Armenia; 2 Arrived in Armenia from other country (also Artsakh) for a first time; 3 Returned from other country; 4 Moved to Yerevan/ another province of Armenia; 5 Departed to other country (also Artsakh)
  - Rule gap: The population-movement roster repeats this coded column for ten household-member rows.
- Verdict: reading_2, sure false. C5 is the Section C roster column asking for the character of the LAST move and prints five response codes.

## q019: item C6, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `C6` on page 3, form `date_parts`, sure false
  - Question: C6 Date of [Name's] LAST move
  - Write-in: mark None, unit month, -> None
  - Rule gap: The roster prints month and year as separately numbered columns under one LAST move date heading.
- reading_2: `C6` on page 3, form `line`, sure false
  - Question: C6 Date of [Name's] LAST move
  - Write-in: mark None, unit month, -> None
  - Rule gap: The date of the last move is printed across separate C6 and C7 columns.
- Verdict: reading_1, sure false. The LAST move date is split into separately numbered C6 and C7 date-part columns; C6 is month.

## q020: item C7, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `C7` on page 3, form `line`, sure false
  - Question: C7 Date of [Name's] LAST move
  - Write-in: mark None, unit year, -> None
  - Rule gap: The date of the last move is printed across separate C6 and C7 columns.
- reading_2: `C7` on page 3, form `date_parts`, sure false
  - Question: C7 Date of [Name's] LAST move
  - Write-in: mark None, unit year, -> None
  - Rule gap: The roster prints month and year as separately numbered columns under one LAST move date heading.
- Verdict: reading_2, sure false. The LAST move date is split into separately numbered C6 and C7 date-part columns; C7 is year.

## q021: item C8, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `C8` on page 3, form `codes`, sure false
  - Question: C8 [Name's] LAST move’s Main purpose
  - Codes: 1 Job (including enterprenewrship); 2 Job search; 3 End of job; 4 Family circumstances (marriage, family reunify cation or formation etc.); 5 Permanent residence; 6 Education / study; 7 Military conflicts; 8 Tourism / leisure; 9 Guest, private visit; 10 Health / medical care; 11 Business trip; 12 Other (specify); 20 COVID pandemic
  - Rule gap: The population-movement roster repeats this coded column for ten household-member rows.
- reading_2: `C8` on page 3, form `codes`, sure false
  - Question: C8 [Name's] LAST move’s Main purpose
  - Codes: 1 Job (including enterprenewrship); 2 Job search; 3 End of job; 4 Family circumstances (marriage, family reunify cation or formation etc.); 5 Permanent residence; 6 Education / study; 7 Military conflicts; 8 Tourism / leisure; 9 Guest, private visit; 10 Health / medical care; 11 Business trip; 12 Other (specify); 20 COVID pandemic
  - Rule gap: The population-movement roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. C8 is the Section C main-purpose roster column with codes 1 through 12 and 20 and an Other (specify) slot.

## q022: item C9, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `C9` on page 3, form `codes`, sure false
  - Question: C9 [Name's] LAST move’s Country / province / settlement
  - Codes: 1 Yerevan; 2 Aragatsotn; 3 Ararat; 4 Armavir; 5 Gegharkunik; 6 Lori; 7 Kotayk; 8 Shirak; 9 Syunik; 10 Vayots Dzor; 11 Tavush; 12 Artsakh; 13 Russia; 14 Other CIS country; 15 Europe; 16 USA, Canada; 17 Other (specify)
  - Rule gap: The image and extracted text disagree on the repeated tens printed before province codes 1 through 9.
- reading_2: `C9` on page 3, form `codes`, sure false
  - Question: C9 [Name's] LAST move’s Country / province / settlement
  - Codes: 1 Yerevan; 2 Aragatsotn; 3 Ararat; 4 Armavir; 5 Gegharkunik; 6 Lori; 7 Kotayk; 8 Shirak; 9 Syunik; 10 Vayots Dzor; 11 Tavush; 12 Artsakh; 13 Russia; 14 Other CIS country; 15 Europe; 16 USA, Canada; 17 Other (specify)
  - Rule gap: The population-movement roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_2, sure false. The page image prints C9 as the repeated country/province/settlement roster column with codes 1 through 17.

## q023: item C10, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `C10` on page 3, form `codes`, sure false
  - Question: C10 [Name] Status of stay in the household at the moment of the survey
  - Codes: 1 Permanently present; 2 Temporary present; 3 Absent less than 3 months; 4 Absent for 3-12 months; 5 Absent 12 months and more
  - Rule gap: The population-movement roster repeats this coded column for ten household-member rows.
- reading_2: `C10` on page 3, form `codes`, sure false
  - Question: C10 [Name] Status of stay in the household at the moment of the survey
  - Codes: 1 Permanently present; 2 Temporary present; 3 Absent less than 3 months; 4 Absent for 3-12 months; 5 Absent 12 months and more
  - Rule gap: The population-movement roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. C10 is the Section C roster column for status of stay and prints five response codes.

## q024: item C11, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `C11` on page 3, form `codes`, sure false
  - Question: C11 [Name] How long Intended to stay in that settlement
  - Codes: 1 Permanently; 2 < 3 months; 3 3-6 months; 4 6-12 months; 5 1 year and more
  - Rule gap: The population-movement roster repeats this coded column for ten household-member rows.
- reading_2: `C11` on page 3, form `codes`, sure false
  - Question: C11 [Name] How long Intended to stay in that settlement
  - Codes: 1 Permanently; 2 < 3 months; 3 3-6 months; 4 6-12 months; 5 1 year and more
  - Rule gap: The population-movement roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. C11 is the Section C roster column asking how long the member intended to stay and prints five codes.

## q025: item C12, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `C12` on page 3, form `codes`, sure false
  - Question: C12 [Name] Are eligible for further questions?
  - Codes: 1 Yes -> Section D; 2 No -> END of the survey
  - Notes: * INTERVIEWER! • Refers to column C12 For SECTION D. (Employment) eligible respondents are household’s member(s) aged 15 and over: • Permanently present member (C10 = 1), including person in military compulsory service • Temporarily present members (C10 = 2) • Absent members, if the length of absence is less than 12 months (C10 = 3 or C10 = 4), except for movement within RA (C5 = 1 or C5 = 4).
  - Rule gap: The population-movement roster repeats this coded eligibility column for ten household-member rows.
- reading_2: `C12` on page 3, form `codes`, sure false
  - Question: C12 [Name] Are eligible for further questions?
  - Codes: 1 Yes -> Section D; 2 No -> END of the survey
  - Notes: For SECTION D. (Employment) eligible respondents are household’s member(s) aged 15 and over: • Permanently present member (C10 = 1), including person in military compulsory service • Temporarily present members (C10 = 2) • Absent members, if the length of absence is less than 12 months (C10 = 3 or C10 = 4), except for movement within RA (C5 = 1 or C5 = 4).
  - Rule gap: The population-movement roster is printed as a repeated grid with rows 1 through 10.
- Verdict: reading_1, sure false. C12 prints Yes with the target Section D and No with the target END of the survey, while the interviewer eligibility block is a note.

## q026: item D1, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `D1` on page 4, form `codes`, sure false
  - Question: D1 During the last week (from Monday to Sunday) did you / NAME do any of the activities listed below at least for an hour, to earn wages, incomes? a) - Run or do any kind of business, big or small, for yourself or with a partner? b) - Do any work as an employee and received / will receive a wage, in dram (AMD) and/or in the form of goods or services c) - Do any work for a private employer as a domestic worker for a wage, salary or any payment in kind for food or shelter? d) - Help unpaid in a household business of any kind (excluding agricultural activities)? e) - Do any work / help your household’s plot, farm, food garden in growing / selling farm products / or looking after household’s rural animals intended for sale or exchange? f) - Catch any fish, prawns, shells, wild animals or gather fruit and berries for sale? g) Do any work as a trainee or pupil / apprentice in the industry and have been paid or will be paid in AMD and / or in the form of goods or services
  - Codes: 1 Yes; 2 No; 1 Yes; 2 No; 1 Yes; 2 No; 1 Yes; 2 No; 1 Yes; 2 No; 1 Yes; 2 No; 1 Yes; 2 No; 1 Indicate 1, if there is any 1 (“Yes”) in D1 a) - g) -> E1; 2 Indicate 2, if all answer are 2 (“No”) in D1 a) - g) -> D2
  - Notes: Examples: selling things/ making things for sale/ hairdressing, transportation of passengers/goods for pay, repair of shoes or domestic goods / private legal / medical practice, etc. | Examples: permanent / temporary / occasional/ piece work / working practice / work for food and/or shelter | Examples: private person housecleaning / babysitter / patient care / tutor, gardener, etc. | Examples: help to sell things, make things for sale or barter, doing the accounts, documentation, cleaning up for the business, etc. | Examples: ploughing, harvesting, looking after livestock, etc. | Interviewer! ▪ Indicate 1, if there is any 1 (“Yes”) in D1 a) - g) ▪ Indicate 2, if all answer are 2 (“No”) in D1 a) - g)
  - Rule gap: D1 is printed as one question grid with lettered lines a through g and a derived interviewer result.
- reading_2: `D1` on page 4, form `codes`, sure false
  - Question: D1 During the last week (from Monday to Sunday) did you / NAME do any of the activities listed below at least for an hour, to earn wages, incomes? a) - Run or do any kind of business, big or small, for yourself or with a partner? b) - Do any work as an employee and received / will receive a wage, in dram (AMD) and/or in the form of goods or services c) - Do any work for a private employer as a domestic worker for a wage, salary or any payment in kind for food or shelter? d) - Help unpaid in a household business of any kind (excluding agricultural activities)? e) - Do any work / help your household’s plot, farm, food garden in growing / selling farm products / or looking after household’s rural animals intended for sale or exchange? f) - Catch any fish, prawns, shells, wild animals or gather fruit and berries for sale? g) Do any work as a trainee or pupil / apprentice in the industry and have been paid or will be paid in AMD and / or in the form of goods or services
  - Codes: 1 Yes -> E1; 2 No -> D2
  - Notes: Examples: selling things/ making things for sale/ hairdressing, transportation of passengers/goods for pay, repair of shoes or domestic goods / private legal / medical practice, etc. | Examples: permanent / temporary / occasional/ piece work / working practice / work for food and/or shelter | Examples: private person housecleaning / babysitter / patient care / tutor, gardener, etc. | Examples: help to sell things, make things for sale or barter, doing the accounts, documentation, cleaning up for the business, etc. | Examples: ploughing, harvesting, looking after livestock, etc. | Interviewer! ▪ Indicate 1, if there is any 1 (“Yes”) in D1 a) - g) ▪ Indicate 2, if all answer are 2 (“No”) in D1 a) - g)
  - Rule gap: D1 is a grid of lettered activities sharing Yes and No responses, followed by a derived result and skips.
- Verdict: reading_2, sure false. D1 is one grid of activities a through g sharing Yes and No responses; the derived result prints skips 1 to E1 and 2 to D2.

## q027: item D3a, pages 5

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `D3a` on page 5, form `codes`, sure false
  - Question: D3a Has COVID affected your/[NAME]'s temporary absence?
  - Codes: 1 Yes; 2 No
  - Notes: D3 = 1-4 ➔ E1 | D3 =6-12 ➔ D5 | D3 =13 ➔ D4
  - Rule gap: Three conditional skips based on D3 are printed beside D3a, while the item has only one item-level skip field.
- reading_2: `D3a` on page 5, form `codes`, sure false
  - Question: D3a Has COVID affected your/[NAME]'s temporary absence?
  - Codes: 1 Yes; 2 No
  - Notes: D3 = 1-4 ➔ E1 | D3 =6-12 ➔ D5 | D3 =13 ➔ D4
  - Rule gap: Three conditional skips based on D3 are printed beside D3a, while the item has only one item-level skip field.
- Verdict: new_answer, sure false. The three printed conditional arrows depend on D3 values rather than D3a responses. L31 requires the first printed target E1, but the single item-level skip field cannot hold all three conditions.

## q028: item B1–B12, pages 2

- Reasons: check_failed
- Checks: C1
- Question: the survey gives the number B1–B12 on page 2, but no row and no exclusion holds it. Add the item with new_answer, or confirm with not_an_item that it gives no variable.

## q029: item B1 and C1–C12, pages 3

- Reasons: check_failed
- Checks: C1
- Question: the survey gives the number B1 and C1–C12 on page 3, but no row and no exclusion holds it. Add the item with new_answer, or confirm with not_an_item that it gives no variable.

## q030: item D1 with lettered subitems a–g, pages 4

- Reasons: check_failed
- Checks: C1
- Question: the survey gives the number D1 with lettered subitems a–g on page 4, but no row and no exclusion holds it. Add the item with new_answer, or confirm with not_an_item that it gives no variable.

## q031: item E8, pages 7

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `E8` on page 7, form `codes`, sure true
  - Question: E8. In your job, do you have access/right to the following social guarantees? - Paid annual leave a - Income tax paid by employer on behalf of you b - Paid sick leave in case of illness or injury c
  - Codes: 1 Yes; 2 No; 3 Difficult to answer
  - Notes: (All the lines are to be filled in)
- reading_2: `E8` on page 7, form `codes`, sure true
  - Question: E8. In your job, do you have access/right to the following social guarantees? - Paid annual leave - Income tax paid by employer on behalf of you - Paid sick leave in case of illness or injury
  - Codes: 1 Yes; 2 No; 3 Difficult to answer
  - Notes: (All the lines are to be filled in)
- Verdict: reading_1, sure true. The three social-guarantee lines print the identifiers “a”, “b”, and “c”. The parenthetical completion instruction is a note and is correctly excluded from the question text.

## q032: item E1–E5 with periods, pages 6

- Reasons: check_failed
- Checks: C1
- Question: the survey gives the number E1–E5 with periods on page 6, but no row and no exclusion holds it. Add the item with new_answer, or confirm with not_an_item that it gives no variable.

## q033: item E13–E18 with periods, pages 8

- Reasons: check_failed
- Checks: C1
- Question: the survey gives the number E13–E18 with periods on page 8, but no row and no exclusion holds it. Add the item with new_answer, or confirm with not_an_item that it gives no variable.

## q034: item E19–E22 with periods, pages 9

- Reasons: check_failed
- Checks: C1
- Question: the survey gives the number E19–E22 with periods on page 9, but no row and no exclusion holds it. Add the item with new_answer, or confirm with not_an_item that it gives no variable.

## q035: item E23–E27 with periods, pages 10

- Reasons: check_failed
- Checks: C1
- Question: the survey gives the number E23–E27 with periods on page 10, but no row and no exclusion holds it. Add the item with new_answer, or confirm with not_an_item that it gives no variable.

## q036: item G1, pages 13

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. No reading settles this row with certainty. Check the row against the page and choose a decision.
- reading_1: `G1` on page 13, form `line`, sure false
  - Question: G1. How many hours per week did you usually work during the last worked month?
  - Write-in: mark 1, 2, 3, unit hour, -> None
  - Notes: (indicate “0”, if did not have a second job) | - At the main job, hour | - At the second job, hour | - Total, hour (line 1 + line 2)
- reading_2: `G1` on page 13, form `line`, sure false
  - Question: G1. How many hours per week did you usually work during the last worked month?
  - Write-in: mark 1, 2, 3, unit hour, -> None
  - Notes: (indicate “0”, if did not have a second job) | - At the main job, hour | - At the second job, hour | - Total, hour (line 1 + line 2)
  - Rule gap: The item prints three numbered answer lines, but the schema provides one write-in record.

## q037: item G2, pages 13

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. No reading settles this row with certainty. Check the row against the page and choose a decision.
- reading_1: `G2` on page 13, form `line`, sure false
  - Question: G2. How many hours per week did you actually work during the last week?
  - Write-in: mark 1, 2, 3, unit hour, -> None
  - Notes: (include overtime work, even if it was unpaid , and exclude unworked hours (e.g. lunch break), even if it was paid). | (indicate “0”, if did not work during the last week or did not have a second job/ activity) | - At the main job, hour | - At the second job, hour | - Total, hour (line 1 + line 2) | * Interviewer! Please check if: | ▪ If G2.3 = G1.3 ➔ G4
- reading_2: `G2` on page 13, form `line`, sure false
  - Question: G2. How many hours per week did you actually work during the last week?
  - Write-in: mark 1, 2, 3, unit hour, -> None
  - Notes: (include overtime work, even if it was unpaid , and exclude unworked hours (e.g. lunch break), even if it was paid). | (indicate “0”, if did not work during the last week or did not have a second job/ activity) | - At the main job, hour | - At the second job, hour | - Total, hour (line 1 + line 2) | * Interviewer! Please check if: | ▪ If G2.3 = G1.3 ➔ G4
  - Rule gap: The item prints three numbered answer lines, but the schema provides one write-in record.

## q038: item H2, pages 15

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `H2` on page 15, form `codes`, sure false
  - Question: H2. Did you take any course, practice, private courses, vocational / training, regular or occasional lasting even a few hours or days during the month (including the surveyed week)?
  - Codes: 1 Regular vocational education with relevant qualification; 2 Working practice as trainee, apprentice; 3 Short-term training without qualification (e.g. manicure, flower design); 4 Training related to the current job / job training for new entrants; 5 Seminar, convention (conference); 6 Online / distance learning, Webinar¹ training; 7 Training related to the IT industry (software), computer training; 8 Language course; 9 Grant startup programe; 10 Driving course; 11 Training related to preferences (music, dance, sports, chess, painting, etc.); 12 Other (specify), (e.g. self -education); 13 Do not know / difficult to answer
  - Notes: (All the lines are to be filled in). | Yes 2. No 3. Do not know | * For Interviewer! | Skip (➔)J1, if D2 = 2 or D5 = 2 or 3 or 4, otherwise ➔ Ka1 | Skip (➔) Ka1, if C10=1 | Skip (➔) L1, if C10=2 or 3 or 4 | ¹ A type of training through which the knowledge and skills necessary for professional development can be obtained through screening without the need to get rid of the working and everyday environment.
- reading_2: `H2` on page 15, form `codes`, sure false
  - Question: H2. Did you take any course, practice, private courses, vocational / training, regular or occasional lasting even a few hours or days during the month (including the surveyed week)?
  - Codes: 1 Regular vocational education with relevant qualification; 2 Working practice as trainee, apprentice; 3 Short-term training without qualification (e.g. manicure, flower design); 4 Training related to the current job / job training for new entrants; 5 Seminar, convention (conference); 6 Online / distance learning, Webinar¹ training; 7 Training related to the IT industry (software), computer training; 8 Language course; 9 Grant startup programe; 10 Driving course; 11 Training related to preferences (music, dance, sports, chess, painting, etc.); 12 Other (specify), (e.g. self -education); 13 Do not know / difficult to answer
  - Notes: (All the lines are to be filled in). | Yes  2. No  3. Do not know | * For Interviewer! | Skip (➔)J1, if D2 = 2 or D5 = 2 or 3 or 4, otherwise ➔ Ka1 | Skip (➔) Ka1, if C10=1 | Skip (➔) L1, if C10=2 or 3 or 4 | ¹ A type of training through which the knowledge and skills necessary for professional development can be obtained through screening without the need to get rid of the working and everyday environment.
  - Rule gap: H2 is printed as a matrix of training lines with shared Yes, No and Do not know responses, which the item schema does not directly represent.
- Verdict: new_answer, sure false. The conditional routing instructions print J1 and Ka1 within notes, not the combined item-level target “J1, Ka1.” The specify slot is captioned “Other (specify).”

## q039: item J11, pages 18

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `J11` on page 18, form `codes`, sure true
  - Question: J11. What was the main obstacle in finding a job / launching your own business?
  - Codes: 1 Lack / absence of place of work corresponding to my profession / qualification; 2 Not enough work experience; 3 Lack of knowledge in languages / IT (computer, internet, etc.); 4 Lack / absence of place of works; 5 Low wage / income; 6 Considered too young / too old; 7 Being male / female; 8 Inclination for discrimination (disability/ religion/ appearance/ family status); 9 The job required too many hours; 10 Did not know where and how to look for a job; 11 Market competition; 12 Imperfection of the legal framework; 13 Other (specify); 20 Mainly due to COVID; 14 No obstacle
  - Notes: (2 answers are possible)
- reading_2: `J11` on page 18, form `codes`, sure true
  - Question: J11. What was the main obstacle in finding a job / launching your own business?
  - Codes: 1 Lack / absence of place of work corresponding to my profession / qualification; 2 Not enough work experience; 3 Lack of knowledge in languages / IT (computer, internet, etc.); 4 Lack / absence of place of works; 5 Low wage / income; 6 Considered too young / too old; 7 Being male / female; 8 Inclination for discrimination (disability/ religion/ appearance/ family status); 9 The job required too many hours; 10 Did not know where and how to look for a job; 11 Market competition; 12 Imperfection of the legal framework; 13 Other (specify); 20 Mainly due to COVID; 14 No obstacle
  - Notes: (2 answers are possible)
- Verdict: reading_1, sure true. J11 continues at the top of page 19 with “Mainly due to COVID” (20) and “No obstacle” (14). Reading_1 correctly includes those continuation responses and the printed skip to J15.

## q040: item J15, pages 19

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. No reading settles this row with certainty. Check the row against the page and choose a decision.
- reading_1: `J15` on page 19, form `codes`, sure false
  - Question: J15. How long have you been looking for a job / trying to launch your own business?
  - Rule gap: The answer choices for J15 continue beyond the assigned pages and are not printed on page 19.
- reading_2: `J15` on page 19, form `codes`, sure false
  - Question: J15. How long have you been looking for a job / trying to launch your own business?

## q041: item J16, pages 20

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `J16` on page 20, form `codes`, sure true
  - Question: J16. Would you have liked to start working in the last week if an opportunity to work had existed?
  - Codes: 1 Yes -> J18; 2 No -> J17
- reading_2: `J16` on page 20, form `codes`, sure true
  - Question: J16. Would you have liked to start working in the last week if an opportunity to work had existed?
  - Codes: 1 Yes -> J18; 2 No -> J17
- Verdict: reading_1, sure true. The image prints the J16 question with Yes coded 1 going to J18 and No coded 2 going to J17; the dotted leaders explain the text-layer mismatch.

## q042: item J17, pages 20

- Reasons: check_failed
- Checks: C7
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `J17` on page 20, form `codes`, sure true
  - Question: J17. What was the main reason you would not have liked to work?
  - Codes: 1 Student (studying) / going to continue education -> J22; 2 Household chores / family circumstances (also marriage / pregnancy / child care) -> J22; 3 Child care -> J22; 4 Illness / injury / incident (հrespondent) -> J22; 5 Care of a family sick / disabled / old member -> J22; 6 Too young / too old for work -> J22; 7 My family does not approve to use the care service -> J22; 8 Have / has some responsibilities -> J22; 9 Off-season -> J22; 10 Going abroad / is abroad -> J22; 11 Do not want to work -> J22; 12 Other (specify)
- reading_2: `J17` on page 20, form `codes`, sure true
  - Question: J17. What was the main reason you would not have liked to work?
  - Codes: 1 Student (studying) / going to continue education -> J22; 2 Household chores / family circumstances (also marriage / pregnancy / child care) -> J22; 3 Child care -> J22; 4 Illness / injury / incident (հrespondent) -> J22; 5 Care of a family sick / disabled / old member -> J22; 6 Too young / too old for work -> J22; 7 My family does not approve to use the care service -> J22; 8 Have / has some responsibilities -> J22; 9 Off-season -> J22; 10 Going abroad / is abroad -> J22; 11 Do not want to work -> J22; 12 Other (specify)
- Verdict: reading_1, sure true. The skip column prints “1-11➔J22,” so codes 1 through 11 retain J22 exactly as printed even though that target has no encoded row.

## q043: item J18, pages 20

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `J18` on page 20, form `codes`, sure true
  - Question: J18. During the last week will you be able to start working in three weeks (including the surveyed week) if there was an appropriate job offer?
  - Codes: 1 Yes -> J19; 2 No -> J22
- reading_2: `J18` on page 20, form `codes`, sure true
  - Question: J18. During the last week will you be able to start working in three weeks (including the surveyed week) if there was an appropriate job offer?
  - Codes: 1 Yes -> J19; 2 No -> J22
- Verdict: reading_1, sure true. The image prints the stated J18 wording and shows code 1 going to J19 and code 2 going to J22; dotted leaders caused the text-layer mismatch.

## q044: item J19, pages 20

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `J19` on page 20, form `codes`, sure true
  - Question: J19. During the last week, if there is an appropriate job offer, what kind of job would you prefer?
  - Codes: 1 Full-time; 2 Part-time
- reading_2: `J19` on page 20, form `codes`, sure true
  - Question: J19. During the last week, if there is an appropriate job offer, what kind of job would you prefer?
  - Codes: 1 Full-time; 2 Part-time
- Verdict: reading_1, sure true. The image prints the stated J19 question with Full-time coded 1 and Part-time coded 2; dotted leaders separate its number from the question in the text layer.

## q045: item J20, pages 20

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `J20` on page 20, form `codes`, sure true
  - Question: J20. What factor is the most important for you in starting to work / in lanching your own business?
  - Codes: 1 Job corresponding to my profession / qualification; 2 High-income job; 3 Any job irrespective of the income
- reading_2: `J20` on page 20, form `codes`, sure true
  - Question: J20. What factor is the most important for you in starting to work / in lanching your own business?
  - Codes: 1 Job corresponding to my profession / qualification; 2 High-income job; 3 Any job irrespective of the income
- Verdict: reading_1, sure true. The image prints the stated J20 wording, including “lanching,” followed by the three encoded responses; dotted leaders caused the text-layer mismatch.

## q046: item J21, pages 20

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `J21` on page 20, form `codes`, sure true
  - Question: J21. Why did you refuse the job offer?
  - Codes: 1 Wage / income was low; 2 Work was not interesting; 3 Work did not correspond to my profession/ qualification; 4 No possibility for advancement / progress; 5 Family did not approve the offered job; 6 Term of the contract was short / was not specified; 7 Bad working conditions; 8 Place of work was too far; 9 Work required too many hours; 10 Work required very few hours; 11 Other (specify); 12 Do not want to work
- reading_2: `J21` on page 20, form `codes`, sure true
  - Question: J21. Why did you refuse the job offer?
  - Codes: 1 Wage / income was low; 2 Work was not interesting; 3 Work did not correspond to my profession/ qualification; 4 No possibility for advancement / progress; 5 Family did not approve the offered job; 6 Term of the contract was short / was not specified; 7 Bad working conditions; 8 Place of work was too far; 9 Work required too many hours; 10 Work required very few hours; 11 Other (specify); 12 Do not want to work
- Verdict: reading_1, sure true. J21 starts on page 20 and its response list continues on page 21, where the printed labels match reading_1. The item-level arrow after the question points to Ka1.

## q047: item Ka1, pages 22

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Ka1` on page 22, form `codes`, sure true
  - Question: Ka1. During the last 4 weeks preceding the survey (including the surveyed week) did you do any unpaid activities at least for an hour, to study, to gain professional experience in the organization or at the private person.
  - Codes: 1 Yes; 2 No -> Kb1
  - Notes: * Inerviwer: Read Aloud! | Examples: you worked in bank as a trainee without payment, worked as an apprentice, in a supermarket , worked as an apprentice in pastry or any factory, worked without payment or helped the hairdresser, helped at the car's technician service center | (a small contribution in drams or in goods is not considered a payment)
- reading_2: `Ka1` on page 22, form `codes`, sure true
  - Question: Ka1. During the last 4 weeks preceding the survey (including the surveyed week) did you do any unpaid activities at least for an hour, to study, to gain professional experience in the organization or at the private person.
  - Codes: 1 Yes; 2 No -> Kb1
  - Notes: * Inerviwer: Read Aloud! | Examples: you worked in bank as a trainee without payment, worked as an apprentice, in a supermarket , worked as an apprentice in pastry or any factory, worked without payment or helped the hairdresser, helped at the car's technician service center | (a small contribution in drams or in goods is not considered a payment)
- Verdict: reading_1, sure true. The image prints the stated Ka1 question, its three notes, the boxed activity condition, and the No-code arrow to Kb1. Dotted leaders between the number and wording caused the text-layer mismatch.

## q048: item Ka2, pages 22

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Ka2` on page 22, form `line`, sure true
  - Question: Ka2. During the last 4 weeks even though you did several activities, basically on what activity did you spend most hours
  - Write-in: mark None, unit None, -> None
  - Notes: (specify the main product, service with words) | Examples: driver’s pupill, packing worker in supermarket, assistant of makeup artist at the beauty salon and etc | 4-digit code
- reading_2: `Ka2` on page 22, form `box`, sure true
  - Question: Ka2. During the last 4 weeks even though you did several activities, basically on what activity did you spend most hours (specify the main product, service with words)
  - Write-in: mark None, unit None, -> None
  - Notes: Examples: driver’s pupill, packing worker in supermarket, assistant of makeup artist at the beauty salon and etc | 4-digit code ➔
- Verdict: reading_1, sure true. The italic parenthetical and example are notes rather than question text, and the response area contains dotted writing lines. The “4-digit code” caption identifies the separate office-code cell.

## q049: item Ka3, pages 22

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Ka3` on page 22, form `line`, sure true
  - Question: Ka3. On average, how many hours did you spend per week for all the activities you mentioned
  - Write-in: mark None, unit hour, -> None
- reading_2: `Ka3` on page 22, form `line`, sure true
  - Question: Ka3. On average, how many hours did you spend per week for all the activities you mentioned, hour
  - Write-in: mark None, unit hour, -> None
- Verdict: reading_1, sure true. The printed question ends with “the activities you mentioned,” while “hour” labels the write-in unit. The item-level arrow points to Kb1.

## q050: item Kb1, pages 23

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Kb1` on page 23, form `codes`, sure false
  - Question: Kb1. During the last 4 weeks h preceding the survey (including the surveyed week) did you do any of the activities listed below at least for an hour mainly for your H/H or family own final consumption a) - Farming, crop production b) - Animal production, breeding of animals or poultry c) - Fishing, hunting, gathering of wild berries, walnuts and other fruits
  - Codes: 1 Yes; 2 No
  - Notes: * Inerviwer: Read Aloud! | Examples:ploughing,, seedling, planting and growing a tree, harvesting, etc. | Examples: breeding of cows, buffalos, goats, sheeps, porks, bees, hens, gooses, ducks or other animals/ poultry | Interviewer! ▪ Indicate 1, if there is any 1 (“Yes”) in a) - c) ➔ Kb2 ▪ Indicate 2, if all answer are 2 (“No”) in a) - c) ➔ Kb4
  - Rule gap: Kb1 is a question grid with lettered lines a through c and one response for each line.
- reading_2: `Kb1` on page 23, form `codes`, sure false
  - Question: Kb1. During the last 4 weeks preceding the survey (including the surveyed week) did you do any of the activities listed below at least for an hour mainly for your H/H or family own final consumption a) - Farming, crop production b) - Animal production, breeding of animals or poultry c) - Fishing, hunting, gathering of wild berries, walnuts and other fruits
  - Codes: 1 Yes; 2 No
  - Notes: Examples: ploughing, seedling, planting and growing a tree, harvesting, etc. | Examples: breeding of cows, buffalos, goats, sheeps, porks, bees, hens, gooses, ducks or other animals/ poultry | Interviewer! ▪ Indicate 1, if there is any 1 (“Yes”) in a) - c) ➔ Kb2 ▪ Indicate 2, if all answer are 2 (“No”) in a) - c) ➔ Kb4
  - Rule gap: Kb1 is printed as a question grid with lettered lines a through c.
- Verdict: new_answer, sure false. The printed text includes “last 4 weeks h preceding” and “Examples:ploughing,,”. It also prints the read-aloud note above the Kb grid.

## q051: item Kd1, pages 26

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Kd1` on page 26, form `codes`, sure false
  - Question: Kd1. During the last week preceding the survey, did you do any non-compulsory charitable, non-discriminatory or other voluntary work at least for an hour in the interests of other pеople or organization. a) - involvement in works of NGO, religious and other non-prifit organizations b) - improvement and cleaning works of settlement, parks, roads, buildings c) - environment protection, participation in environmental activities d) - organization of protest actions on monuments, parks and animals e) - providing assistance to orphanage / old people's home / military unit / prison f) - providing assistance to vulnerable families, old, disabled peoples, children (social work) g) - any medical and legal advice h) - involvement in emergency situations and elimination of their consequences i) - collection of funds for charitable or other social programs j) - support for other households k) - organization of cultural, sporting and religious events l) - Other (specify)
  - Codes: 1 Yes; 2 No; 3 Difficult to answer
  - Notes: * Inerviewer: Read Aloud! | (All the lines are to be filled in) | Examples: member of a school board, parent's committee, performing various worksin church and and voluntary work in museum, etc. | Examples: waste collecting, ասնակցել եք աղբի հավաքմանը, yard landscaping, etc. | Examples: taking part in tree planting, cleaning works of forests, fields, river, etc. | Examples: transporting clothes, foods and other goods, organizing events, etc. | Examples: undergoing free medical treatment, injecting, measuring a pressure or providing free advice on inheritance, will, etc. | Examples: purchasing for other household, harvesting, renovating home, etc. | * Interviewer! ▪ Indicate 1, if there is any 1 (“Yes”) in a) - l) ➔ Kd2 ▪ Indicate 2, if all answer are 2 (“No”) in a) - l) ➔ L1 | Voluntary work is not intended in the interests of political parties, trade unions and unions of employers and volunteer military service. Charity, without work, is not considered a voluntary work.
  - Rule gap: Kd1 is a grid of lettered activities a through l sharing the three printed response codes.
- reading_2: `Kd1` on page 26, form `codes`, sure false
  - Question: Kd1. During the last week preceding the survey, did you do any non-compulsory charitable, non-discriminatory or other voluntary work at least for an hour in the interests of other pеople or organization. a) - involvement in works of NGO, religious and other non-prifit organizations b) - improvement and cleaning works of settlement, parks, roads, buildings c) - environment protection, participation in environmental activities d) - organization of protest actions on monuments, parks and animals e) - providing assistance to orphanage / old people's home / military unit / prison f) - providing assistance to vulnerable families, old, disabled peoples, children (social work) g) - any medical and legal advice h) - involvement in emergency situations and elimination of their consequences i) - collection of funds for charitable or other social programs j) - support for other households k) - organization of cultural, sporting and religious events l) - Other (specify)
  - Codes: 1 Yes; 2 No; 3 Difficult to answer
  - Notes: (All the lines are to be filled in) | Examples: member of a school board, parent's committee, performing various works in church and and voluntary work in museum, etc. | Examples: waste collecting, մասնակցել եք աղբի հավաքմանը, yard landscaping, etc. | Examples: taking part in tree planting, cleaning works of forests, fields, river, etc. | Examples: transporting clothes, foods and other goods, organizing events, etc. | Examples: undergoing free medical treatment, injecting, measuring a pressure or providing free advice on inheritance, will, etc. | Examples: purchasing for other household, harvesting, renovating home, etc. | * Interviewer! ▪ Indicate 1, if there is any 1 (“Yes”) in a) - l) ➔ Kd2 ▪ Indicate 2, if all answer are 2 (“No”) in a) - l) ➔ L1 | Voluntary work is not intended in the interests of political parties, trade unions and unions of employers and volunteer military service. Charity, without work, is not considered a voluntary work.
  - Rule gap: Kd1 is printed as a grid of lettered activities a through l sharing the response codes 1. Yes, 2. No and 3. Difficult to answer.
- Verdict: new_answer, sure false. The page prints “non compulsory” without a hyphen and “various worksin” in the first example. It is a lettered grid sharing the three response codes.

## q052: item Kd2, pages 27

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Kd2` on page 27, form `box`, sure true
  - Question: Kd2. During the last 4 weeks, how many hours approximately did you spend on the all the works you mentioned, hours
  - Write-in: mark None, unit hours, -> None
  - Notes: The name of respondent | The NN of the respondent from SECTION B, column 1
- reading_2: `Kd2` on page 27, form `box`, sure true
  - Question: Kd2. During the last 4 weeks, how many hours approximately did you spend on the all the works you mentioned, hours
  - Write-in: mark None, unit hours, -> None
- Verdict: reading_1, sure true. The page prints “The name of respondent” and “The NN of the respondent from SECTION B, column 1” as captions above the Kd2 response grid, and reading_1 retains them as notes.

## q053: item Kd3, pages 27

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Kd3` on page 27, form `codes`, sure true
  - Question: Kd3. During the last week preceding the survey, you did your working activity through.
  - Codes: 1 a non-governmental, religious, charity, non-profit organization; 2 the commercial organization; 3 the state, public organization; 4 through individual basis or group informal, e.g. with friends; 5 Don’t know / difficult to answer
- reading_2: `Kd3` on page 27, form `codes`, sure true
  - Question: Kd3. During the last week preceding the survey, you did your working activity through.
  - Codes: 1 - a non-governmental, religious, charity, non-profit organization; 2 - the commercial organization; 3 - the state, public organization; 4 - through individual basis or group informal, e.g. with friends; 5 - Don’t know / difficult to answer
- Verdict: reading_2, sure true. Each response label visibly begins with a hyphen, including “- a non-governmental, religious, charity, non-profit organization,” as reading_2 records.

## q054: rule L13, pages 2

- Reasons: rule_other
- Question: The rule covers a layout that no kind covers. Accept the rule or reject it with reject_rule.

## q055: rule L19, pages 3

- Reasons: rule_other
- Question: The rule covers a layout that no kind covers. Accept the rule or reject it with reject_rule.

## q056: rule L27, pages 4

- Reasons: rule_other
- Question: The rule covers a layout that no kind covers. Accept the rule or reject it with reject_rule.

## q057: rule L70, pages 23

- Reasons: rule_other
- Question: The rule covers a layout that no kind covers. Accept the rule or reject it with reject_rule.

## q058: rule L78, pages 26

- Reasons: rule_other
- Question: The rule covers a layout that no kind covers. Accept the rule or reject it with reject_rule.
