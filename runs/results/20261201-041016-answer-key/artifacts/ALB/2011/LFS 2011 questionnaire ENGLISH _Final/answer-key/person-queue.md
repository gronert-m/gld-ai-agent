# The person queue of ALB_2011_LFS_2011_questionnaire_ENGLISH__Final, generation 0

The queue has 126 entries.

Write the answers into `queue/answers.json` and run `apply-review`. The file holds an object with the list `answers`. Each answer holds `queue_id` and `decision`.
The decisions are `accept`, `reading_1`, `reading_2`, `new_answer`, `not_an_item` and `reject_rule`. A `new_answer` also holds the item in `answer`.

## q001: item A7, pages 1

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `A7` on page 1, form `codes`, sure true
  - Question: A7. IS THIS THE SAME HOUSEHOLD?
  - Codes: 1 YES -> A11; 2 NO
  - Notes: For waves 2-4:
- reading_2: `A7` on page 1, form `codes`, sure true
  - Question: A7. IS THIS THE SAME HOUSEHOLD?
  - Codes: 1 YES -> A11; 2 NO
  - Notes: For waves 2-4:
- Verdict: reading_1, sure true. “For waves 2-4:” is an instruction owned by A7, while YES prints the skip “Skip to A11”.

## q002: item A11, pages 1

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `A11` on page 1, form `line`, sure false
  - Question: A11. INTERVIEWER:
  - Write-in: mark None, unit None, -> None
  - Notes: Skip target: A7=1
  - Rule gap: The administrative field combines a name line and a Code cell.
- reading_2: `A11` on page 1, form `line`, sure false
  - Question: A11. INTERVIEWER:
  - Write-in: mark None, unit None, -> None
  - Notes: Skip target: A7=1
  - Rule gap: The administrative field layout in “A11. Skip target: A7=1 INTERVIEWER:” requires person review.
- Verdict: reading_2, sure false. The page prints “Skip target: A7=1” before INTERVIEWER and combines the name line with a Code cell; L7 requires person review of this administrative layout.

## q003: item A12, pages 1

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. No reading settles this row with certainty. Check the row against the page and choose a decision.
- reading_1: `A12` on page 1, form `line`, sure false
  - Question: A12. CONTROLLED BY SUPERVISOR:
  - Write-in: mark None, unit None, -> None
  - Rule gap: The administrative field “CONTROLLED BY SUPERVISOR” has both a name line and a Code cell.
- reading_2: `A12` on page 1, form `line`, sure false
  - Question: A12. CONTROLLED BY SUPERVISOR:
  - Write-in: mark None, unit None, -> None
  - Rule gap: The administrative field combines a name line and a Code cell.

## q004: item A13, pages 1

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. No reading settles this row with certainty. Check the row against the page and choose a decision.
- reading_1: `A13` on page 1, form `line`, sure false
  - Question: A13. CODED BY CONTROLLER:
  - Write-in: mark None, unit None, -> None
  - Rule gap: The printed administrative field “CODED BY CONTROLLER” is covered by the other-layout rule.
- reading_2: `A13` on page 1, form `line`, sure false
  - Question: A13. CODED BY CONTROLLER:
  - Write-in: mark None, unit None, -> None
  - Rule gap: This is a printed administrative field rather than a respondent question.

## q005: item A14, pages 1

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. No reading settles this row with certainty. Check the row against the page and choose a decision.
- reading_1: `A14` on page 1, form `line`, sure false
  - Question: A14. ENTERED IN COMPUTER BY OPERATOR:
  - Write-in: mark None, unit None, -> None
  - Rule gap: The printed administrative field “ENTERED IN COMPUTER BY OPERATOR” is covered by the other-layout rule.
- reading_2: `A14` on page 1, form `line`, sure false
  - Question: A14. ENTERED IN COMPUTER BY OPERATOR:
  - Write-in: mark None, unit None, -> None
  - Rule gap: This is a printed administrative field rather than a respondent question.

## q006: item B1, pages 2

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `B1` on page 2, form `box`, sure false
  - Question: B1. Number of visits by the interviewer (write number of visits)
  - Write-in: mark None, unit None, -> None
  - Notes: Visits 1 2 3 | Date of visits | Time of visits | DD MM YY | (Last date entered should be the day of interview)
  - Rule gap: The item includes the repeated interviewer-visits grid “Visits 1 2 3” with date and time cells.
- reading_2: `B1` on page 2, form `line`, sure false
  - Question: B1. Number of visits by the interviewer (write number of visits)
  - Write-in: mark None, unit None, -> None
  - Notes: (Last date entered should be the day of interview)
  - Rule gap: The “Visits 1 2 3” grid repeats date and time fields that cannot all be represented by the standard item forms.
- Verdict: new_answer, sure false. The main number-of-visits response is a blank line cell, while the page also prints the separate “Visits 1 2 3” date-and-time grid.

## q007: item Q2, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q2` on page 3, form `box`, sure false
  - Question: Q2. Name and Surname
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member
  - Rule gap: The answer spaces are repeated cells in the household-member roster.
- reading_2: `Q2` on page 3, form `box`, sure false
  - Question: Q2 Name and Surname
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- Verdict: reading_2, sure false. The header prints “Q2” and “Name and Surname” without a period, with open roster cells for names.

## q008: item Q3(Q, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q3 (Q)` on page 3, form `codes`, sure false
  - Question: Q3 (Q) Change in the composition of the HH
  - Codes: 0 No change; 1 New member; 2 Left HH; 3 Died
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q3 (Q)` on page 3, form `codes`, sure false
  - Question: Q3 (Q). Change in the composition of the HH
  - Codes: 0 No change; 1 New member; 2 Left HH; 3 Died
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member
  - Rule gap: The coded answer is entered in repeated roster cells.
- Verdict: reading_1, sure false. The header prints “Q3 (Q)” without a period and the vertical list prints codes 0 through 3.

## q009: item Q4(Y, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q4 (Y)` on page 3, form `codes`, sure false
  - Question: Q4 (Y) Relationship to head of household
  - Codes: 1 Head of the household; 2 Spouse of hh (or cohabiting partner); 3 Child of head of household (or of his/her spouse or cohabiting partner); 4 Father/mother of head of household (or of his/her spouse or cohabiting partner); 5 Other relative of hh (son/daughter-in-law, grandchild, sister/brother, brother/sister-in-law, niece/nephew, grandfather/mother, etc.); 6 Other (not relative of hh)
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q4 (Y)` on page 3, form `codes`, sure false
  - Question: Q4 (Y). Relationship to head of household
  - Codes: 1 Head of the household; 2 Spouse of hh (or cohabiting partner); 3 Child of head of household (or of his/her spouse or cohabiting partner); 4 Father/mother of head of household (or of his/her spouse or cohabiting partner); 5 Other relative of hh (son/daughter-in-law, grandchild, sister/brother, brother/sister-in-law, niece/nephew, grandfather/mother, etc.); 6 Other (not relative of hh)
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member
  - Rule gap: The coded answer is entered in repeated roster cells.
- Verdict: reading_1, sure false. The header prints “Q4 (Y)” without a period and the six relationship codes appear below it.

## q010: item Q5(Y, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q5 (Y)` on page 3, form `line`, sure false
  - Question: Q5 (Y). Sequence number of spouse or cohabiting partner in the household
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write 99 – in case person has no partner or partner does not belong to this household)
  - Rule gap: The numeric answer is entered in repeated roster cells.
- reading_2: `Q5 (Y)` on page 3, form `box`, sure false
  - Question: Q5 (Y) Sequence number of spouse or cohabiting partner in the household
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write 99 – in case person has no partner or partner does not belong to this household)
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- Verdict: reading_2, sure false. The header prints “Q5 (Y)” without a period, and its response is entered in a ruled roster cell.

## q011: item Q6(Y, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q6 (Y)` on page 3, form `box`, sure false
  - Question: Q6 (Y) Sequence number of father in the household
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write 99 – in case father does not belong to this household)
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q6 (Y)` on page 3, form `line`, sure false
  - Question: Q6 (Y). Sequence number of father in the household
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write 99 – in case father does not belong to this household)
  - Rule gap: The numeric answer is entered in repeated roster cells.
- Verdict: reading_1, sure false. The header prints “Q6 (Y)” without a period, and its response is entered in a ruled roster cell.

## q012: item Q7(Y, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q7 (Y)` on page 3, form `box`, sure false
  - Question: Q7 (Y) Sequence number of mother in the household
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write 99 – in case mother does not belong to this household)
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q7 (Y)` on page 3, form `line`, sure false
  - Question: Q7 (Y). Sequence number of mother in the household
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write 99 – in case mother does not belong to this household)
  - Rule gap: The numeric answer is entered in repeated roster cells.
- Verdict: reading_1, sure false. The header prints “Q7 (Y)” without a period, and its response is entered in a ruled roster cell.

## q013: item Q8, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q8` on page 3, form `codes`, sure false
  - Question: Q8 Sex
  - Codes: 1 Male; 2 Female
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q8` on page 3, form `codes`, sure false
  - Question: Q8. Sex
  - Codes: 1 Male; 2 Female
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member
  - Rule gap: The coded answer is entered in repeated roster cells.
- Verdict: reading_1, sure false. The header prints “Q8” and “Sex” without a period, followed by codes 1 Male and 2 Female.

## q014: item Q9, pages 3

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q9` on page 3, form `date_parts`, sure false
  - Question: Q9 Date of birth
  - Write-in: mark None, unit day, month, year, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (Enter day, month, year) | dd/mm/yyyy
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q9` on page 3, form `date_parts`, sure false
  - Question: Q9. Date of birth
  - Write-in: mark None, unit day, month, year, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (Enter day, month, year) | dd/mm/yyyy
  - Rule gap: The date parts are repeated across the roster rows.
- Verdict: reading_1, sure false. The header prints “Q9” and “Date of birth” without a period, with day, month and year entry parts.

## q015: item Q10, pages 3

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q10` on page 3, form `codes`, sure false
  - Question: Q10. Date of birth in relation to the end of the reference period
  - Codes: 1 Person's birthday falls between 1 January and the end of the reference week; 2 Person's birthday falls after the end of the reference week
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (For computer programme only, do not show for interviewer)
  - Rule gap: The programmed coded answer is entered in repeated roster cells.
- reading_2: `Q10` on page 3, form `codes`, sure false
  - Question: Q10 Date of birth in relation to the end of the reference period
  - Codes: 1 Person's birthday falls between 1 January and the end of the reference week; 2 Person's birthday falls after the end of the reference week
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (For computer programme only, do not show for interviewer)
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- Verdict: reading_2, sure false. The header prints “Q10” without a period, followed by the two birthday-position codes.

## q016: item Q11, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q11` on page 4, form `codes`, sure false
  - Question: Q11. Person is:
  - Codes: 1 15 years old and over on last day of the reference week; 2 Less than 15 years old on last day of the reference week
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (For computer programme only, do not show for interviewer)
  - Rule gap: The programmed coded answer is entered in repeated roster cells.
- reading_2: `Q11` on page 4, form `codes`, sure false
  - Question: Q11 Person is:
  - Codes: 1 15 years old and over on last day of the reference week; 2 Less than 15 years old on last day of the reference week
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (For computer programme only, do not show for interviewer)
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- Verdict: reading_2, sure false. The column header prints “Q11” and “Person is:” without an intervening period.

## q017: item Q12(Y, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q12 (Y)` on page 4, form `codes`, sure false
  - Question: Q12 (Y). Marital status
  - Codes: 1 Single; 2 Married; 3 Widowed; 4 Divorced (or legally separated)
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member
  - Rule gap: The coded answer is entered in repeated roster cells.
- reading_2: `Q12 (Y)` on page 4, form `codes`, sure false
  - Question: Q12 (Y) Marital status
  - Codes: 1 Single; 2 Married; 3 Widowed; 4 Divorced (or legally separated)
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- Verdict: reading_2, sure false. The column header prints “Q12 (Y)” and “Marital status” without an intervening period.

## q018: item Q13, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q13` on page 4, form `codes`, sure false
  - Question: Q13 Ethnicity
  - Codes: 1 Albanian; 2 Greek; 3 Roma; 4 Macedonian; 5 Montenegrin; 6 Vllahe; 7 Other
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q13` on page 4, form `codes`, sure false
  - Question: Q13. Ethnicity
  - Codes: 1 Albanian; 2 Greek; 3 Roma; 4 Macedonian; 5 Montenegrin; 6 Vllahe; 7 Other
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member
  - Rule gap: The coded answer is entered in repeated roster cells.
- Verdict: reading_1, sure false. The column header prints “Q13” and “Ethnicity” without an intervening period.

## q019: item Q14, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q14` on page 4, form `box`, sure false
  - Question: Q14 Citizenship
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | Albanian (write code AL for persons with albanian passport) | Other (write code according to the country list)
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q14` on page 4, form `line`, sure false
  - Question: Q14. Citizenship
  - Codes: AL Albanian
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write code AL for persons with albanian passport) | Other (write code according to the country list)
  - Rule gap: Citizenship is entered as AL or another country-list code in repeated roster cells.
- Verdict: reading_1, sure false. The citizenship column provides a roster entry cell and prints AL and country-list text as instructions rather than as a complete fixed code list.

## q020: item Q15(Q, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q15 (Q)` on page 4, form `box`, sure false
  - Question: Q15 (Q) Year on which person came in Albania
  - Write-in: mark None, unit year, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | Write 0000 if born in Albania | For the others write the year when came in Abania | (For computer programme only, do not show for interviewer)
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q15 (Q)` on page 4, form `line`, sure false
  - Question: Q15 (Q). Year on which person came in Albania
  - Codes: 0000 Born in Albania -> Q17
  - Write-in: mark None, unit year, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | Write 0000 if born in Albania | For the others write the year when came in Abania | (For computer programme only, do not show for interviewer)
  - Rule gap: The roster combines a year entry with the special value 0000 and the printed routing “If born in Albania >>Q17”.
- Verdict: new_answer, sure false. The header has no period, and the page combines a year entry with the special printed value 0000 and the conditional routing “If born in Albania >>Q17”.

## q021: item Q16, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q16` on page 4, form `box`, sure false
  - Question: Q16 Country of birth
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write code according to the country list)
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q16` on page 4, form `line`, sure false
  - Question: Q16. Country of birth
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write code according to the country list)
  - Rule gap: A country-list code is entered in repeated roster cells.
- Verdict: reading_1, sure false. The column header prints “Q16” and “Country of birth” without an intervening period, with a roster code-entry cell.

## q022: item Q17, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q17` on page 4, form `codes`, sure false
  - Question: Q17. Residency status (Usual household members)
  - Codes: 1 Person usually present (always present or absent for less than one year); 2 Person usually absent (for more than one year) living elswere in Albania; 3 Person usually absent (for more than one year) living outside Albania
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (don't ask Q17-Q18a and individual questionnaire for this person) | (don't ask Q17-Q18a and individual questionnaire for this person)
  - Rule gap: The two identical parenthetical routing instructions print under separate residency codes in a repeated roster.
- reading_2: `Q17` on page 4, form `codes`, sure false
  - Question: Q17 Residency status (Usual household members)
  - Codes: 1 Person usually present (always present or absent for less than one year); 2 Person usually absent (for more than one year) living elswere in Albania; 3 Person usually absent (for more than one year) living outside Albania
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (don't ask Q17-Q18a and individual questionnaire for this person) | (don't ask Q17-Q18a and individual questionnaire for this person)
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- Verdict: reading_2, sure false. The column header prints “Q17” without a period, and the identical parenthetical instruction appears under each of codes 2 and 3.

## q023: item Q18, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q18` on page 4, form `codes`, sure false
  - Question: Q18. Residence one year ago
  - Codes: 00 Same place; AL Other place in Albania -> Q18; according to the country list Other country
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (Only for persons 1 year or more) | don't ask Q18-Q18a for this person | don't ask Q18-Q18a for this person
  - Rule gap: The roster mixes fixed codes 00 and AL with a variable country-list code and printed routing.
- reading_2: `Q18` on page 4, form `box`, sure false
  - Question: Q18 Residence one year ago
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (Only for persons 1 year or more) | Same place (code 00 and don't ask Q18-Q18a for this person) | Other place in Albania (code AL and >>Q18) | Other country (code according to the country list and don't ask Q18-Q18a for this person)
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- Verdict: new_answer, sure false. The header prints no period, while the response text explicitly prints codes 00 and AL and a country-list code instruction.

## q024: item Q19(Y, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q19 (Y)` on page 4, form `box`, sure false
  - Question: Q19 (Y) District of residence one year ago
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write district code according to the municipality/communes list) | Skip target Q18 =2
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q19 (Y)` on page 4, form `line`, sure false
  - Question: Q19 (Y). District of residence one year ago
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write district code according to the municipality/communes list) | Skip target Q18 =2
  - Rule gap: A district code is entered in repeated roster cells and the page prints a red skip-target caption.
- Verdict: reading_1, sure false. The header prints “Q19 (Y)” without a period, and the district code is entered in a ruled roster cell.

## q025: item Q19a, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q19a` on page 4, form `box`, sure false
  - Question: Q19a Municipality/Commune of residence one year ago
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (code according to the municipality/communes list and >> to the indvidual questionnaire)
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q19a` on page 4, form `line`, sure false
  - Question: Q19a. Municipality/Commune of residence one year ago
  - Write-in: mark None, unit None, -> to the indvidual questionnaire
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (code according to the municipality/communes list and >> to the indvidual questionnaire)
  - Rule gap: A municipality/commune code and routing mark print in a repeated roster cell.
- Verdict: new_answer, sure false. The header prints no period, and the parenthetical instruction includes the printed routing “>> to the indvidual questionnaire”.

## q026: item Q20(Y, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q20 (Y)` on page 4, form `box`, sure false
  - Question: Q20 (Y) Country one year ago
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (code according to the country list) | Skip target Q18 = 3
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q20 (Y)` on page 4, form `line`, sure false
  - Question: Q20 (Y). Country one year ago
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (code according to the country list) | Skip target Q18 = 3
  - Rule gap: A country-list code is entered in repeated roster cells and the page prints a red skip-target caption.
- Verdict: reading_1, sure false. The header prints “Q20 (Y)” without a period, and the country code is entered in a ruled roster cell.

## q027: item Q20a, pages 4

- Reasons: not_sure, rule_gap, check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q20a` on page 4, form `box`, sure false
  - Question: Q20a Town/village one year ago
  - Write-in: mark None, unit None, -> None
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write town/village name and >> to the individual questionnaire)
  - Rule gap: The ruled rows form one repeated household-member roster with one row per person.
- reading_2: `Q20a` on page 4, form `line`, sure false
  - Question: Q20a. Town/village one year ago
  - Write-in: mark None, unit None, -> to the individual questionnaire
  - Notes: Note: This part (up to Q18a) will be presented in tabular form for each household member | (write town/village name and >> to the individual questionnaire)
  - Rule gap: A town/village name and routing mark print in a repeated roster cell.
- Verdict: new_answer, sure false. The header prints no period, and the parenthetical instruction includes the printed routing “>> to the individual questionnaire”.

## q028: item Q28, pages 7

- Reasons: not_sure, rule_gap, check_failed
- Checks: C7
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q28` on page 7, form `codes`, sure false
  - Question: Q28
  - Codes: 1 The duration of absence is 3 months or less and person is not a seasonal worker (Q25=1 and Q23<>3) -> Q32; 2 Person receives 50% or more of the wage or salary (Q27=1) -> Q32; 3 None of the above -> Q96
  - Notes: For computer programme only, do not show for interviewer | Filter question:
  - Rule gap: Q28 is a programmed filter row headed “For computer programme only, do not show for interviewer”.
- reading_2: `Q28` on page 7, form `codes`, sure false
  - Question: Q28
  - Codes: 1 The duration of absence is 3 months or less and person is not a seasonal worker (Q25=1 and Q23<>3) -> Q32; 2 Person receives 50% or more of the wage or salary (Q27=1) -> Q32; 3 None of the above -> Q96
  - Notes: For computer programme only, do not show for interviewer | Filter question:
  - Rule gap: Q28 is a programmed filter row introduced by “For computer programme only, do not show for interviewer”.
- Verdict: reading_1, sure false. The programmed filter prints Q32 for codes 1 and 2 and Q96 for code 3. L31 requires person review of this programmed-filter layout.

## q029: item Q29, pages 7

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. No reading settles this row with certainty. Check the row against the page and choose a decision.
- reading_1: `Q29` on page 7, form `codes`, sure false
  - Question: Q29
  - Codes: 1 Intends to return to his business/farm/professional practice (Q25=1 or 2) -> Q44; 2 Does not intend to return to his business/farm/professional practice (Q25=3) -> Q96
  - Notes: Skip target: Q26=2, 3 | For computer programme only, do not show for interviewer | Filter question:
  - Rule gap: Q29 is a programmed filter row headed “For computer programme only, do not show for interviewer”.
- reading_2: `Q29` on page 7, form `codes`, sure false
  - Question: Q29
  - Codes: 1 Intends to return to his business/farm/professional practice (Q25=1 or 2) -> Q44; 2 Does not intend to return to his business/farm/professional practice (Q25=3) -> Q96
  - Notes: Skip target: Q26=2, 3 | For computer programme only, do not show for interviewer | Filter question:
  - Rule gap: Q29 is a programmed filter row introduced by “For computer programme only, do not show for interviewer”.

## q030: item Q30, pages 7

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. No reading settles this row with certainty. Check the row against the page and choose a decision.
- reading_1: `Q30` on page 7, form `codes`, sure false
  - Question: Q30
  - Codes: 1 Expects to return to work in three months or less (Q25=1) -> Q44; 2 Expects to return to work after more than three months or does not expect to return to work (Q25=2 or 3) -> Q95
  - Notes: Skip target: Q26=4 | For computer programme only, do not show for interviewer | Filter question:
  - Rule gap: Q30 is a programmed filter row headed “For computer programme only, do not show for interviewer”.
- reading_2: `Q30` on page 7, form `codes`, sure false
  - Question: Q30
  - Codes: 1 Expects to return to work in three months or less (Q25=1) -> Q44; 2 Expects to return to work after more than three months or does not expect to return to work (Q25=2 or 3) -> Q95
  - Notes: Skip target: Q26=4 | For computer programme only, do not show for interviewer | Filter question:
  - Rule gap: Q30 is a programmed filter row introduced by “For computer programme only, do not show for interviewer”.

## q031: item Q31, pages 7

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q31` on page 7, form `codes`, sure true
  - Question: Q31 In your main job, you are a …
  - Codes: 1 Employee; 2 Self-employed with employees -> Q44; 3 Self-employed without employees (own-account worker or free-lancer) -> Q44; 4 Unpaid family worker -> Q44
  - Notes: Read: The following questions refer to your main job/activity. If you had more than one job/activity during last week, the main job/activity is the one in which you normally work most hours. | Skip target: Q21 = 1-5, Q23 = 11-12, Q24 = 1-3
- reading_2: `Q31` on page 7, form `codes`, sure true
  - Question: Q31 In your main job, you are a …
  - Codes: 1 Employee; 2 Self-employed with employees -> Q44; 3 Self-employed without employees (own-account worker or free-lancer) -> Q44; 4 Unpaid family worker -> Q44
  - Notes: Skip target: Q21 = 1-5, Q23 = 11-12, Q24 = 1-3 | Read: The following questions refer to your main job/activity. If you had more than one job/activity during last week, the main job/activity is the one in which you normally work most hours.
- Verdict: reading_1, sure true. The “Read:” instruction precedes the Q31 routing caption, matching the note order in reading_1.

## q032: item Q32(Y, pages 7

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q32 (Y)` on page 7, form `codes`, sure true
  - Question: Q32 (Y) Do you supervise or direct the activities of other employees (other than apprentices)?
  - Codes: 1 Yes; 2 No
  - Notes: Skip target: Q28=1, 2
- Verdict: reading_1, sure true. The printed number is “Q32 (Y)”; without a number-map rule, its normal form is copied unchanged.

## q033: item Q33, pages 7

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q33` on page 7, form `codes`, sure true
  - Question: Q33 Your job is …..
  - Codes: 1 Temporary (for a limited duration); 2 Permanent (for an unlimited duration) -> Q36
- reading_2: `Q33` on page 7, form `codes`, sure true
  - Question: Q33 Your job is …..
  - Codes: 1 Temporary (for a limited duration); 2 Permanent (for an unlimited duration) -> Q36
- Verdict: reading_1, sure true. Q33 follows the printed heading “CHARACTERISTICS OF MAIN JOB” and code 2 prints “Skip to Q36”.

## q034: item Q32, pages 7

- Reasons: check_failed
- Checks: C2, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q32 (Y)` on page 7, form `codes`, sure true
  - Question: Q32 (Y) Do you supervise or direct the activities of other employees (other than apprentices)?
  - Codes: 1 Yes; 2 No
  - Notes: Skip target: Q28=1, 2
- Verdict: new_answer, sure true. The printed number is “Q32 (Y)”; with no number-map rule, R3 requires the same normal form rather than Q32.

## q035: item Q34(Y, pages 8

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q34 (Y)` on page 8, form `codes`, sure true
  - Question: Q34 (Y) Why is your job temporary (for a limited duration)?
  - Codes: 1 It is a contract covering a period of training (apprentices, trainees, research assistants, etc.); 2 Could not find a permanent job; 3 Do not want a permanent job; 4 It is a contract for a probationary period; 5 No reason given
- Verdict: reading_2, sure true. The page prints “Q34 (Y)”, which remains its normal form because no number-map rule changes it.

## q036: item Q35, pages 8

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q35` on page 8, form `codes`, sure true
  - Question: Q35 What is the duration of your temporary job or temporary work contract?
  - Codes: 1 Less than 1 month; 2 1 to 3 months; 3 4 to 6 months; 4 7 to12 months; 5 13 to 18 months; 6 19 to 24 months; 7 25 to 36 months; 8 More than 3 years
- reading_2: `Q35` on page 8, form `codes`, sure true
  - Question: Q35 What is the duration of your temporary job or temporary work contract?
  - Codes: 1 Less than 1 month; 2 1 to 3 months; 3 4 to 6 months; 4 7 to12 months; 5 13 to 18 months; 6 19 to 24 months; 7 25 to 36 months; 8 More than 3 years
- Verdict: reading_1, sure true. The item remains under the “CHARACTERISTICS OF MAIN JOB” heading, as reading_1 records.

## q037: item Q36, pages 8

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q36` on page 8, form `codes`, sure true
  - Question: Q36 What kind of contract do you have?
  - Codes: 1 Individual; 2 Group; 3 Colective with sindicate; 4 Colective with employer; 5 No contract
  - Notes: Skip target: Q33=2
- reading_2: `Q36` on page 8, form `codes`, sure true
  - Question: Q36 What kind of contract do you have?
  - Codes: 1 Individual; 2 Group; 3 Colective with sindicate; 4 Colective with employer; 5 No contract
  - Notes: Skip target: Q33=2
- Verdict: reading_2, sure true. The item remains under “CHARACTERISTICS OF MAIN JOB,” and “Skip target: Q33=2” is a note rather than question text.

## q038: item Q37, pages 8

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q37` on page 8, form `codes`, sure true
  - Question: Q37 Is your employer for this job...
  - Codes: 1 The government, public sector or army; 2 Public works program; 3 A state-owned enterprise; 4 A private company or enterprise; 5 An NGO/NON PROFIT or humanitarian organization; 6 A private individual
- reading_2: `Q37` on page 8, form `codes`, sure true
  - Question: Q37 Is your employer for this job...
  - Codes: 1 The government, public sector or army; 2 Public works program; 3 A state-owned enterprise; 4 A private company or enterprise; 5 An NGO/NON PROFIT or humanitarian organization; 6 A private individual
- Verdict: reading_2, sure true. Q37 remains in the module established by the heading “CHARACTERISTICS OF MAIN JOB”.

## q039: item Q38, pages 8

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q38` on page 8, form `codes`, sure true
  - Question: Q38 Are you entitled to the benefits of social security scheme in this job?
  - Codes: 1 Yes; 2 No
- reading_2: `Q38` on page 8, form `codes`, sure true
  - Question: Q38 Are you entitled to the benefits of social security scheme in this job?
  - Codes: 1 Yes; 2 No
- Verdict: reading_2, sure true. Q38 remains in the module established by the heading “CHARACTERISTICS OF MAIN JOB”.

## q040: item Q39, pages 8

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q39` on page 8, form `codes`, sure true
  - Question: Q39 Do you benefit from paid annual leave or compensation for unused leave?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- reading_2: `Q39` on page 8, form `codes`, sure true
  - Question: Q39 Do you benefit from paid annual leave or compensation for unused leave?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- Verdict: reading_1, sure true. Q39 remains in the module established by the heading “CHARACTERISTICS OF MAIN JOB”.

## q041: item Q40, pages 8

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q40` on page 8, form `codes`, sure true
  - Question: Q40 Would you benefit from paid sick leave in case of illness?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- reading_2: `Q40` on page 8, form `codes`, sure true
  - Question: Q40 Would you benefit from paid sick leave in case of illness?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- Verdict: reading_1, sure true. Q40 remains in the module established by the heading “CHARACTERISTICS OF MAIN JOB”.

## q042: item Q34, pages 8

- Reasons: check_failed
- Checks: C2, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q34 (Y)` on page 8, form `codes`, sure true
  - Question: Q34 (Y) Why is your job temporary (for a limited duration)?
  - Codes: 1 It is a contract covering a period of training (apprentices, trainees, research assistants, etc.); 2 Could not find a permanent job; 3 Do not want a permanent job; 4 It is a contract for a probationary period; 5 No reason given
- Verdict: new_answer, sure true. The page prints “Q34 (Y)”; without a number-map rule, R3 requires that complete printed form as the normal number.

## q043: item Q41, pages 9

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q41` on page 9, form `codes`, sure true
  - Question: Q41 Does your employer pay social security contributions for you?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- reading_2: `Q41` on page 9, form `codes`, sure true
  - Question: Q41 Does your employer pay social security contributions for you?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- Verdict: reading_2, sure true. Q41 remains under the printed “CHARACTERISTICS OF MAIN JOB” heading.

## q044: item Q42, pages 9

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q42` on page 9, form `codes`, sure true
  - Question: Q42 Does your employer deduct income tax from your pay?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- reading_2: `Q42` on page 9, form `codes`, sure true
  - Question: Q42 Does your employer deduct income tax from your pay?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- Verdict: reading_1, sure true. Q42 remains under the printed “CHARACTERISTICS OF MAIN JOB” heading.

## q045: item Q43(Y, pages 9

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q43 (Y)` on page 9, form `codes`, sure true
  - Question: Q43 (Y) How did you find this job?
  - Codes: 1 Through the public employment office / intermediation at job; 2 Through the public employment office / programme of employment stimulation; 3 Through a private employment agency; 4 Through a direct aplication at an employer; 5 Through friends/relatives, trade-unions; 6 Inserted or answered advertisements in newspapers; 7 Studied advertisements in newspapers; 8 Took a test, interview; 9 Through website of National Employment Service for vacant jobs; 10 Other
- Verdict: reading_1, sure true. The printed number is “Q43 (Y)”; with no number-map rule, reading_1 correctly preserves it as the normal form.

## q046: item Q44, pages 9

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q44` on page 9, form `date_parts`, sure true
  - Question: Q44 When did you start to work in your current job (working for your present employer or in your own business)?
  - Write-in: mark None, unit year, month, -> None
  - Notes: Skip target: Q29=1, Q30=1, Q31=2-4 | [For computer programme only, do not show for interviewer: Ask month only if (YearRef – YearStartwork) < = 2] | (write 98 – if person does not remember)
- reading_2: `Q44` on page 9, form `date_parts`, sure true
  - Question: Q44 When did you start to work in your current job (working for your present employer or in your own business)?
  - Write-in: mark None, unit year, month, -> None
  - Notes: Skip target: Q29=1, Q30=1, Q31=2-4 | [For computer programme only, do not show for interviewer: Ask month only if (YearRef – YearStartwork) < = 2] | (write 98 – if person does not remember)
- Verdict: reading_2, sure true. Q44 is a year-and-month answer under “CHARACTERISTICS OF MAIN JOB”; the bracketed month condition and memory instruction are notes.

## q047: item Q45, pages 9

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q45` on page 9, form `line`, sure true
  - Question: Q45 a) What is the name and address of the firm, institution or organization where you have your main job or your own business? b) What main kind of economic activity do this firm, institution, organization and business undertake? c) What are the main products or services produced by this firm, institution, organization or business?
  - Write-in: mark None, unit None, -> None
- reading_2: `Q45` on page 9, form `line`, sure true
  - Question: Q45 a) What is the name and address of the firm, institution or organization where you have your main job or your own business? b) What main kind of economic activity do this firm, institution, organization and business undertake? c) What are the main products or services produced by this firm, institution, organization or business?
  - Write-in: mark None, unit None, -> None
- Verdict: reading_1, sure true. Q45 remains under “CHARACTERISTICS OF MAIN JOB” and prints written lines plus an office “Code” cell.

## q048: item Q43, pages 9

- Reasons: check_failed
- Checks: C2, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q43 (Y)` on page 9, form `codes`, sure true
  - Question: Q43 (Y) How did you find this job?
  - Codes: 1 Through the public employment office / intermediation at job; 2 Through the public employment office / programme of employment stimulation; 3 Through a private employment agency; 4 Through a direct aplication at an employer; 5 Through friends/relatives, trade-unions; 6 Inserted or answered advertisements in newspapers; 7 Studied advertisements in newspapers; 8 Took a test, interview; 9 Through website of National Employment Service for vacant jobs; 10 Other
- Verdict: new_answer, sure true. The page prints “Q43 (Y)”; absent a number-map rule, the normal form must retain “(Y)”.

## q049: item Q46(Y, pages 10

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q46 (Y)` on page 10, form `codes`, sure true
  - Question: Q46 (Y) What is the total number of persons working at the local unit (including employer)?
  - Codes: 1 between 1 and 10; 2 11 to 19 persons -> Q48; 3 20 to 49 persons -> Q48; 4 50 persons and more -> Q48; 5 Do not know but less than 11 persons -> Q48; 6 Do not know but more than 10 persons -> Q48
- Verdict: reading_1, sure true. The page separates code 1 from codes 2–6 and prints “Skip to Q48” for the latter group; it also prints the number as “Q46 (Y)”.

## q050: item Q47(Y, pages 10

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q47 (Y)` on page 10, form `line`, sure true
  - Question: Q47 (Y) Write in exact number:
  - Write-in: mark None, unit None, -> None
- Verdict: reading_1, sure true. The printed condition “If Q46=1,” is the universe of Q47, and the complete printed number is “Q47 (Y)”.

## q051: item Q48, pages 10

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q48` on page 10, form `line`, sure true
  - Question: Q48 a) What type of work do you do in this job/activity (name of occupation)? b) What are your main tasks and duties in this job/activity?
  - Write-in: mark None, unit None, -> None
- reading_2: `Q48` on page 10, form `line`, sure true
  - Question: Q48 a) What type of work do you do in this job/activity (name of occupation)? b) What are your main tasks and duties in this job/activity?
  - Write-in: mark None, unit None, -> None
- Verdict: reading_2, sure true. Q48 remains under “CHARACTERISTICS OF MAIN JOB” and prints written answer lines with an office “Code” cell.

## q052: item Q49, pages 10

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q49` on page 10, form `line`, sure true
  - Question: Q49 Where is your usual or prevalent place of work in this job/activity?
  - Codes: 1 In my place (municipality/commune) of residence; 2 In another municipality/commune of Albania – District Municipality/Commune; 3 Outside Albania – Country Region (if do not know: Town)
  - Write-in: mark None, unit None, -> None
  - Notes: (for coding see country and regions list)
- reading_2: `Q49` on page 10, form `codes`, sure true
  - Question: Q49 Where is your usual or prevalent place of work in this job/activity?
  - Codes: 1 In my place (municipality/commune) of residence; 2 In another municipality/commune of Albania – District Municipality/Commune; 3 Outside Albania – Country Region (if do not know: Town)
  - Notes: (for coding see country and regions list)
- Verdict: new_answer, sure true. Q49 has written location lines, so its form is line. The option labels end before the location captions, and each office cell is printed simply as “Code”.

## q053: item P50, pages 10

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `P50` on page 10, form `codes`, sure true
  - Question: P50 Where do you usually work?
  - Codes: 1 In your home; 2 Structure attached to your home; 3 At client’s or employer’s home; 4 Enterprise, plant, factory, office, shop, workshop, etc (separate from house); 5 On a farm or agricultural plot; 6 Construction site; 7 Fixed stall in the market or on the street; 8 Without fix location/mobile; 9 Other, specify:
- reading_2: `P50` on page 10, form `codes`, sure true
  - Question: P50 Where do you usually work?
  - Codes: 1 In your home; 2 Structure attached to your home; 3 At client’s or employer’s home; 4 Enterprise, plant, factory, office, shop, workshop, etc (separate from house); 5 On a farm or agricultural plot; 6 Construction site; 7 Fixed stall in the market or on the street; 8 Without fix location/mobile; 9 Other, specify:
- Verdict: reading_1, sure true. P50 remains under “CHARACTERISTICS OF MAIN JOB”, and code 9 prints the “Other, specify:” slot.

## q054: item Q46, pages 10

- Reasons: check_failed
- Checks: C2, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q46 (Y)` on page 10, form `codes`, sure true
  - Question: Q46 (Y) What is the total number of persons working at the local unit (including employer)?
  - Codes: 1 between 1 and 10; 2 11 to 19 persons; 3 20 to 49 persons; 4 50 persons and more; 5 Do not know but less than 11 persons; 6 Do not know but more than 10 persons -> Q48
- Verdict: new_answer, sure true. The printed number is “Q46 (Y)”, which must remain unchanged without a number-map rule. The divider and final arrow apply “Skip to Q48” to codes 2–6.

## q055: item Q47, pages 10

- Reasons: check_failed
- Checks: C2, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q47 (Y)` on page 10, form `line`, sure true
  - Question: Q47 (Y) Write in exact number:
  - Write-in: mark None, unit None, -> None
- Verdict: new_answer, sure true. The page prints “Q47 (Y)” and the ask-condition “If Q46=1,”; R3 preserves the full number and L33 places the condition in universe.

## q056: item Q69(Y, pages 13

- Reasons: check_failed
- Checks: C7
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q69 (Y)` on page 13, form `codes`, sure true
  - Question: Q69 (Y) Did you receive bonuses (such as New Year bonus...) in this work during the last 12 months? (DON’T INCLUDE MATERNITY LEAVE)
  - Codes: 1 Yes; 2 No -> Q72
- reading_2: `Q69 (Y)` on page 13, form `codes`, sure true
  - Question: Q69 (Y). Did you receive bonuses (such as New Year bonus...) in this work during the last 12 months? (DON’T INCLUDE MATERNITY LEAVE)
  - Codes: 1 Yes; 2 No -> Q72
- Verdict: new_answer, sure true. The question is printed without its separate number cell, and code 2 visibly says “Skip to Q72”.

## q057: item Q75(Y, pages 14

- Reasons: not_sure, rule_gap
- Question: A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q75 (Y)` on page 14, form `line`, sure false
  - Question: Q75 (Y). What were the costs last month? (in OLD LEKS)
  - Codes: 1 Salaries/wages.; 2 Purchase of goods for reselling.; 3 Taxes, insurance (monthly average).; 4 Rent, electricity, water, heat.; 5 Transport, fuel costs.; 6 Raw materials.; 7 Other equipment, rental, etc.
  - Write-in: mark None, unit OLD LEKS, -> None
  - Rule gap: Q75 is printed as a seven-row grid of separately marked cost write-ins.
- reading_2: `Q75 (Y)` on page 14, form `line`, sure false
  - Question: Q75 (Y) What were the costs last month? (in OLD LEKS)
  - Codes: 1 Salaries/wages.; 2 Purchase of goods for reselling.; 3 Taxes, insurance (monthly average).; 4 Rent, electricity, water, heat.; 5 Transport, fuel costs.; 6 Raw materials.; 7 Other equipment, rental, etc.
  - Write-in: mark None, unit OLD LEKS, -> None
  - Rule gap: The printed Q75 layout is a seven-row grid of separately marked cost write-ins.
- Verdict: new_answer, sure false. The page prints “What were the costs last month? (in OLD LEKS)” above a seven-row grid of separately marked cost write-ins.

## q058: item Q76(Y, pages 14

- Reasons: check_failed
- Checks: C7
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q76 (Y)` on page 14, form `codes`, sure true
  - Question: Q76 (Y). Over the past month, did you:
  - Codes: 1 Earned a profit; 2 Had a loss -> P78; 3 Broke even -> P79
- reading_2: `Q76 (Y)` on page 14, form `codes`, sure true
  - Question: Q76 (Y) Over the past month, did you:
  - Codes: 1 Earned a profit; 2 Had a loss -> P78; 3 Broke even -> P79
- Verdict: new_answer, sure true. The printed question is “Over the past month, did you:” and the page prints the targets P78 and P79 exactly.

## q059: item Q77(Y, pages 14

- Reasons: check_failed
- Checks: C7
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q77 (Y)` on page 14, form `line`, sure true
  - Question: Q77 (Y). What was the amount you earned as PROFIT from the business over the past month?
  - Write-in: mark None, unit OLD LEKS, -> P79
- reading_2: `Q77 (Y)` on page 14, form `line`, sure true
  - Question: Q77 (Y) What was the amount you earned as PROFIT from the business over the past month?
  - Write-in: mark None, unit OLD LEKS, -> None
- Verdict: new_answer, sure true. The arrow and “Skip to P79” print directly after the OLD LEKS answer line, so the printed target belongs to the write-in.

## q060: item Q81, pages 15

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q81` on page 15, form `line`, sure true
  - Question: Q81 a) What is the name and address of the firm, institution or organization where you have your second job or of your own business? b) What main kind of economic activity does this firm, institution, organization or business undertake? c) What are the main products or services produced by this firm, institution, organization or business?
  - Write-in: mark None, unit None, -> None
- reading_2: `Q81` on page 15, form `line`, sure true
  - Question: Q81 a) What is the name and address of the firm, institution or organization where you have your second job or of your own business? b) What main kind of economic activity does this firm, institution, organization or business undertake? c) What are the main products or services produced by this firm, institution, organization or business?
  - Write-in: mark None, unit None, -> None
- Verdict: reading_2, sure true. The image prints Q81 with the three lettered prompts, ruled answer lines, and an office Code cell. It remains under the SECOND JOB heading.

## q061: item Q82, pages 15

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q82` on page 15, form `codes`, sure true
  - Question: Q82 In your second job, are you an ...
  - Codes: 1 Employee; 2 Self-employed with employees; 3 Self-employed without employees (own-account worker or free-lancer); 4 Unpaid family worker
- reading_2: `Q82` on page 15, form `codes`, sure true
  - Question: Q82 In your second job, are you an ...
  - Codes: 1 Employee; 2 Self-employed with employees; 3 Self-employed without employees (own-account worker or free-lancer); 4 Unpaid family worker
- Verdict: reading_1, sure true. The image prints “In your second job, are you an ...” with codes 1 through 4 under SECOND JOB.

## q062: item Q85, pages 15

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q85` on page 15, form `codes`, sure true
  - Question: Q85 Regardless of the number of hours actually worked during the reference week, do you wish to work more than the usual working hours?
  - Codes: 1 Yes; 2 No -> Q88
- reading_2: `Q85` on page 15, form `codes`, sure true
  - Question: Q85 Regardless of the number of hours actually worked during the reference week, do you wish to work more than the usual working hours?
  - Codes: 1 Yes; 2 No -> Q88
- Verdict: reading_1, sure true. The image prints the stated Q85 question and “No” with the target “Q88” under TOTAL WORKING HOURS.

## q063: item Q88, pages 15

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q88` on page 15, form `line`, sure true
  - Question: Q88 Number of hours that the person would like to work in total
  - Write-in: mark None, unit Number of hours, -> None
  - Notes: Skip target: Q85=2
- reading_2: `Q88` on page 15, form `line`, sure true
  - Question: Q88 Number of hours that the person would like to work in total
  - Write-in: mark None, unit Number of hours, -> None
  - Notes: Skip target: Q85=2
- Verdict: reading_1, sure true. The image prints “Skip target: Q85=2” as a caption above the Q88 wording and a Number of hours answer line.

## q064: item Q89(Y, pages 15

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q89 (Y)` on page 15, form `codes`, sure true
  - Question: Q89 (Y) Do you work in shifts?
  - Codes: 1 Person does shift work; 2 Person never does shift work
- reading_2: `Q89 (Y)` on page 15, form `codes`, sure true
  - Question: Q89 (Y) Do you work in shifts?
  - Codes: 1 Person does shift work; 2 Person never does shift work
- Verdict: reading_1, sure true. The image prints Q89 (Y), “Do you work in shifts?”, and the two stated response codes under WORK PATTERNS.

## q065: item Q90(Y, pages 15

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q90 (Y)` on page 15, form `codes`, sure true
  - Question: Q90 (Y) Do you work in the evening?
  - Codes: 1 Person usually works in the evening; 2 Person sometimes works in the evening; 3 Person never works in the evening
- reading_2: `Q90 (Y)` on page 15, form `codes`, sure true
  - Question: Q90 (Y) Do you work in the evening?
  - Codes: 1 Person usually works in the evening; 2 Person sometimes works in the evening; 3 Person never works in the evening
- Verdict: reading_1, sure true. The image prints Q90 (Y), “Do you work in the evening?”, and the three stated response codes under WORK PATTERNS.

## q066: item Q95, pages 16

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q95` on page 16, form `codes`, sure true
  - Question: Q95 Have you ever travel abroad to work or seek work?
  - Codes: 1 Yes; 2 No -> Q99
- reading_2: `Q95` on page 16, form `codes`, sure true
  - Question: Q95 Have you ever travel abroad to work or seek work?
  - Codes: 1 Yes; 2 No -> Q99
- Verdict: reading_1, sure true. The image prints “Have you ever travel abroad to work or seek work?” and sends code 2, “No,” to Q99.

## q067: item Q96, pages 16

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q96` on page 16, form `codes`, sure true
  - Question: Q96 Have you ever worked abroad?
  - Codes: 1 Yes; 2 No -> Q99
- reading_2: `Q96` on page 16, form `codes`, sure true
  - Question: Q96 Have you ever worked abroad?
  - Codes: 1 Yes; 2 No -> Q99
- Verdict: reading_1, sure true. The image prints “Have you ever worked abroad?” and sends code 2, “No,” to Q99.

## q068: item Q97, pages 16

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q97` on page 16, form `codes`, sure true
  - Question: Q97 For how many months did you work abroad the last time?
  - Codes: 1 Less than 3 months; 2 3 to less than 6 months; 3 6 to less than 12 months; 4 12 months or more
- reading_2: `Q97` on page 16, form `codes`, sure true
  - Question: Q97 For how many months did you work abroad the last time?
  - Codes: 1 Less than 3 months; 2 3 to less than 6 months; 3 6 to less than 12 months; 4 12 months or more
- Verdict: reading_1, sure true. The image prints the Q97 question with four duration categories from “Less than 3 months” through “12 months or more.”

## q069: item Q98, pages 16

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q98` on page 16, form `codes`, sure true
  - Question: Q98 Which is the main reason why you returned to Albania?
  - Codes: 1 Lost the job and could not find another; 2 The job was not stable; 3 The wage was low compared to cost of living; 4 No contract, health, social insurance, etc; 5 Job, employment opportunity in Albania; 6 Other personal or family reasons; 7 Other (specify)
- reading_2: `Q98` on page 16, form `codes`, sure true
  - Question: Q98 Which is the main reason why you returned to Albania?
  - Codes: 1 Lost the job and could not find another; 2 The job was not stable; 3 The wage was low compared to cost of living; 4 No contract, health, social insurance, etc; 5 Job, employment opportunity in Albania; 6 Other personal or family reasons; 7 Other (specify)
- Verdict: reading_1, sure true. The image prints the seven reasons and a specification line for code 7, “Other (specify).”

## q070: item Q100, pages 17

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q100` on page 17, form `codes`, sure true
  - Question: Q100 Have you ever been in a regular employment before? (job as employee, self-employed, unpaid family member; are not considered ocassional jobs or those during holidays)
  - Codes: 1 Yes; 2 No -> Q106
- reading_2: `Q100` on page 17, form `codes`, sure true
  - Question: Q100 Have you ever been in a regular employment before? (job as employee, self-employed, unpaid family member; are not considered ocassional jobs or those during holidays)
  - Codes: 1 Yes; 2 No -> Q106
- Verdict: reading_1, sure true. The image prints the parenthetical wording as part of Q100 and sends code 2, “No,” to Q106.

## q071: item Q102(Y, pages 17

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q102 (Y)` on page 17, form `codes`, sure true
  - Question: Q102 (Y) What is the main reason why you stoped working in your last job/activity?
  - Codes: 1 Dismissed; 2 Abbreviated place of job; 3 Quited working in the last job; 4 A job of limited duration has ended; 5 The company where I was working bankrupted; 6 Looking after children or incapacitated adults; 7 Own illness or disability; 8 Other personal or family responsibilities; 9 Education or training; 10 Early retirement; 11 Normal retirement; 12 Other reasons
- reading_2: `Q102 (Y)` on page 17, form `codes`, sure true
  - Question: Q102 (Y) What is the main reason why you stoped working in your last job/activity?
  - Codes: 1 Dismissed; 2 Abbreviated place of job; 3 Quited working in the last job; 4 A job of limited duration has ended; 5 The company where I was working bankrupted; 6 Looking after children or incapacitated adults; 7 Own illness or disability; 8 Other personal or family responsibilities; 9 Education or training; 10 Early retirement; 11 Normal retirement; 12 Other reasons
- Verdict: reading_1, sure true. The image prints Q102 (Y), the stated question, and codes 1 through 12 in the displayed order.

## q072: item Q103, pages 17

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q103` on page 17, form `line`, sure true
  - Question: Q103 a). Name and address of the firm, institution, organisation, etc. where you last worked? b). What main kind of economic activity was undertaken at the firm, institution, organisation, etc. where you last worked? c). What were the main products or services produced at that place or what were its main functions?
  - Write-in: mark None, unit None, -> None
- Verdict: reading_1, sure true. The printed number is Q103; the separate parenthetical “Y unless stop work in last 12 months” is its ask-condition, not part of its number.

## q073: item Q104, pages 17

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q104` on page 17, form `codes`, sure true
  - Question: Q104 In your last job, you were an ...
  - Codes: 1 Employee; 2 Self-employed with employees; 3 Self-employed without employees (own-account worker or free-lancer); 4 Unpaid family worker
- Verdict: reading_1, sure true. The printed number is Q104; the separate parenthetical “Y unless stop work in last 12 months” is its ask-condition, not part of its number.

## q074: item Q105, pages 18

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q105` on page 18, form `line`, sure false
  - Question: Q105 a). What type of work did you do in your last job/activity (name of occupation)? b). What were your main tasks and duties in this job/activity?
  - Write-in: mark None, unit None, -> None
  - Notes: (Y unless stop work in last 12 months)
  - Rule gap: Q105 contains two lettered prompts with separate blank lines under one printed item number.
- reading_2: `Q105` on page 18, form `line`, sure true
  - Question: Q105 a). What type of work did you do in your last job/activity (name of occupation)? b). What were your main tasks and duties in this job/activity?
  - Write-in: mark None, unit None, -> None
  - Notes: (Y unless stop work in last 12 months)
- Verdict: new_answer, sure true. The page prints the office-use caption as “Code:”, including the colon. The two lettered prompts share the single printed item number Q105.

## q075: item Q106, pages 18

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q106` on page 18, form `codes`, sure true
  - Question: Q106 You were not working in the reference week:
  - Codes: 1 But you have already found a new job/arranged for own business to start within 3 months -> Q111; 2 But you have already found a new job/arranged for own business to start after 3 months; 3 But you have a job from which you were temporarily absent; 4 None of the above applies to you
  - Notes: Skip target: Q100=2, Q101 _A (year) < 2003
- reading_2: `Q106` on page 18, form `codes`, sure true
  - Question: Q106 You were not working in the reference week:
  - Codes: 1 But you have already found a new job/arranged for own business to start within 3 months -> Q111; 2 But you have already found a new job/arranged for own business to start after 3 months; 3 But you have a job from which you were temporarily absent; 4 None of the above applies to you
  - Notes: Skip target: Q100=2, Q101 _A (year) < 2003
- Verdict: reading_2, sure true. The page prints Q106 under the SEARCH FOR EMPLOYMENT heading and prints “Skip to Q111” with code 1.

## q076: item Q107, pages 18

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q107` on page 18, form `codes`, sure true
  - Question: Q107 In the last 4 weeks did you look for work (even for a minor job of as little as one hour per week) or try to establish your own business or income – generating activity?
  - Codes: 1 Yes -> Q111; 2 No
- reading_2: `Q107` on page 18, form `codes`, sure true
  - Question: Q107 In the last 4 weeks did you look for work (even for a minor job of as little as one hour per week) or try to establish your own business or income – generating activity?
  - Codes: 1 Yes -> Q111; 2 No
- Verdict: reading_2, sure true. The page prints “Yes” with “Skip to Q111”; reading_2 also applies the SEARCH FOR EMPLOYMENT heading rule.

## q077: item Q108(Y, pages 18

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q108 (Y)` on page 18, form `codes`, sure true
  - Question: Q108 (Y) What is the main reason why you are not looking for work?
  - Codes: 1 Looking after children or incapacitated adults -> Q109; 2 Of own illness or disability -> Q110; 3 Of other personal or family responsibilities -> Q110; 4 Of education or training -> Q110; 5 Of retirement -> Q110; 6 Of belief that no work is available -> Q110; 7 Of belies that no well paid job is available -> Q110; 8 Do not want to work -> Q110; 9 Of other reasons -> Q110; 10 No reason given -> Q110
  - Notes: (Interviewer: read the reply options)
- Verdict: reading_1, sure true. The number cell prints “Q108 (Y)”. Code 1 skips to Q109, while the remaining grouped responses skip to Q110.

## q078: item Q109(Y, pages 18

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q109 (Y)` on page 18, form `codes`, sure true
  - Question: Q109 (Y) Need for care facilities:
  - Codes: 1 Suitable care services for children are not available or affordable; 2 Suitable care services for ill, disabled, elderly are not available or affordable; 3 Suitable care services for both children and ill, disabled and elderly are not available or affordable; 4 Care facilities do not influence decision for not searching for a job
- Verdict: reading_1, sure true. The page prints the item number as “Q109 (Y)” and the prompt as “Need for care facilities:”.

## q079: item Q111(Y, pages 19

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q111 (Y)` on page 19, form `codes`, sure true
  - Question: Q111 (Y) What was your situation immediatly before you started to look for employment (or before starting to wait for begining the new job)
  - Codes: 1 You were working (including apprentices, trainees); 2 You were in full time education (excluding apprentices, trainees); 3 You came back from emigracion; 4 You had domestic/family responsibilities; 5 Other (e.g. retired, in emigration)
  - Notes: Skip target: Q106 = 1, Q107 = 1
- Verdict: reading_2, sure true. The number cell prints “Q111 (Y)”, and the red routing caption is a note rather than question text.

## q080: item Q112, pages 19

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q112` on page 19, form `codes`, sure true
  - Question: Q112 For how many months have you been looking for a/another job or trying to establish your own business or income – generating activity?
  - Codes: 1 Search not yet started; 2 Less than 1 month; 3 1 to 2 months; 4 3 to 5 months; 5 6 to 11 months; 6 12 to 17 months; 7 18 to 23 months; 8 24 to 47 months; 9 4 years or more
  - Notes: Skip target: Q99 = 2
- reading_2: `Q112` on page 19, form `codes`, sure true
  - Question: Q112 For how many months have you been looking for a/another job or trying to establish your own business or income – generating activity?
  - Codes: 1 Search not yet started; 2 Less than 1 month; 3 1 to 2 months; 4 3 to 5 months; 5 6 to 11 months; 6 12 to 17 months; 7 18 to 23 months; 8 24 to 47 months; 9 4 years or more
  - Notes: Skip target: Q99 = 2
- Verdict: reading_2, sure true. The page prints nine checkbox codes and the routing note “Skip target: Q99 = 2” under the inherited SEARCH FOR EMPLOYMENT module.

## q081: item Q113, pages 19

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q113` on page 19, form `codes`, sure true
  - Question: Q113 What type of employment would you like to have (have found)?
  - Codes: 1 As self-employed; 2 And only full-time job is looked for (or has already been found); 3 And full-time job is sought, but if not available, part-time job will be accepted; 4 And part-time job is sought, but if not available, full-time job will be accepted; 5 And only part-time job is looked for (or has already been found); 6 And person did not state whether full-time or part-time job is looked for (or has already been found)
  - Notes: As employee:
- reading_2: `Q113` on page 19, form `codes`, sure true
  - Question: Q113 What type of employment would you like to have (have found)?
  - Codes: 1 As self-employed; 2 And only full-time job is looked for (or has already been found); 3 And full-time job is sought, but if not available, part-time job will be accepted; 4 And part-time job is sought, but if not available, full-time job will be accepted; 5 And only part-time job is looked for (or has already been found); 6 And person did not state whether full-time or part-time job is looked for (or has already been found)
  - Notes: As employee:
- Verdict: reading_1, sure true. The page prints “As employee:” as a caption between code 1 and codes 2–6, and the item remains in SEARCH FOR EMPLOYMENT.

## q082: item Q115, pages 20

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q115` on page 20, form `codes`, sure true
  - Question: Q115 What have you done during the last 4 weeks to find work?
  - Codes: 1 Contacted public employment office to find work; 2 Contacted a private employment agency to find work; 3 Applied to employers directly; 4 Asked friends, relatives; 5 Contacted trade unions; 6 Inserted or answered advertisements in newspapers; 7 Studied advertisements in newspapers; 8 Took a test, interview; 9 Looked for land, premises or equipment; 10 Looked for permits, licences, financial resources; 11 Awaiting the results of an application for a job; 12 Waiting for a call from a public employment office; 13 Awaiting the results of a competition for recruitment to the public sector; 14 Other
  - Notes: (Mark all that apply)
- reading_2: `Q115` on page 20, form `codes`, sure true
  - Question: Q115 What have you done during the last 4 weeks to find work?
  - Codes: 1 Contacted public employment office to find work; 2 Contacted a private employment agency to find work; 3 Applied to employers directly; 4 Asked friends, relatives; 5 Contacted trade unions; 6 Inserted or answered advertisements in newspapers; 7 Studied advertisements in newspapers; 8 Took a test, interview; 9 Looked for land, premises or equipment; 10 Looked for permits, licences, financial resources; 11 Awaiting the results of an application for a job; 12 Waiting for a call from a public employment office; 13 Awaiting the results of a competition for recruitment to the public sector; 14 Other
  - Notes: (Mark all that apply)
- Verdict: reading_2, sure true. The page prints “(Mark all that apply)” and a common “Skip to Q117” after the response list.

## q083: item Q116, pages 20

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q116` on page 20, form `codes`, sure true
  - Question: Q116 You are not seeking employment:
  - Codes: 1 But would nevertheless like to have work; 2 And you don’t want to have work -> Q119
  - Notes: Skip target: Q110 =2, Q114 = 2
- reading_2: `Q116` on page 20, form `codes`, sure true
  - Question: Q116 You are not seeking employment:
  - Codes: 1 But would nevertheless like to have work; 2 And you don’t want to have work -> Q119
  - Notes: Skip target: Q110 =2, Q114 = 2
- Verdict: reading_2, sure true. The page prints “Skip to Q119” beside code 2 and places Q116 in the inherited SEARCH FOR EMPLOYMENT module.

## q084: item Q117, pages 20

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q117` on page 20, form `codes`, sure true
  - Question: Q117 If you would find employment now, would you be able and ready to start working within the next 2 weeks?
  - Codes: 1 Yes -> Q119; 2 No
  - Notes: Skip target: Q114 = 1, Q115 = 1-13
- reading_2: `Q117` on page 20, form `codes`, sure true
  - Question: Q117 If you would find employment now, would you be able and ready to start working within the next 2 weeks?
  - Codes: 1 Yes -> Q119; 2 No
  - Notes: Skip target: Q114 = 1, Q115 = 1-13
- Verdict: reading_1, sure true. The page prints “Yes” with “Skip to Q119” and the red skip-target caption as a routing note.

## q085: item Q118(Y, pages 20

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q118 (Y)` on page 20, form `codes`, sure true
  - Question: Q118 (Y) Why would you not be able to start working within the next 2 weeks?
  - Codes: 1 Person must complete education or training; 2 Person must complete compulsory military service; 3 Person cannot leave present employment within two weeks due to period of notice; 4 Of personal or family responsibilities (including maternity leave); 5 Of own illness or incapacity; 6 Of other reasons; 7 No reason given
- Verdict: reading_2, sure true. The number is printed across two lines as “Q118” and “(Y)”, forming the printed number Q118 (Y).

## q086: item Q119(Y, pages 20

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q119 (Y)` on page 20, form `codes`, sure true
  - Question: Q119 (Y) Are you registered at the public employment office?
  - Codes: 1 Yes -> Q121; 2 No
  - Notes: Skip target: Q99 = 3, Q116 = 2, Q117 = 1
- Verdict: reading_1, sure true. The number cell prints “Q119 (Y)”, and “Yes” carries the printed skip to Q121.

## q087: item Q120, pages 21

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q120` on page 21, form `codes`, sure true
  - Question: Q120 Why you are not registered at the public employment office?
  - Codes: 1 Has not information for the existence of such office; 2 Do not trust in the service quality provided by the public employment office; 3 There is a lack of staff professionalism in the public employment office; 4 Other (specify)
- reading_2: `Q120` on page 21, form `codes`, sure true
  - Question: Q120 Why you are not registered at the public employment office?
  - Codes: 1 Has not information for the existence of such office; 2 Do not trust in the service quality provided by the public employment office; 3 There is a lack of staff professionalism in the public employment office; 4 Other (specify)
- Verdict: reading_1, sure true. The page prints code 4 as “Other (specify)” followed by a specify line, and the item precedes the EDUCATION AND TRAINING heading.

## q088: item Q121(Y, pages 21

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q121 (Y)` on page 21, form `codes`, sure true
  - Question: Q121 (Y) Do you receive unemployment benefit?
  - Codes: 1 Yes; 2 No
- Verdict: reading_1, sure true. The number cell prints “Q121 (Y)” and the item has the two printed codes Yes and No.

## q089: item Q122(Y, pages 21

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q122 (Y)` on page 21, form `codes`, sure true
  - Question: Q122 (Y) During the last week in which of the following categories would you mainly classify yourself?
  - Codes: 1 Carrying out a job, including upaid work for a family business or farm, or an apprenticeship or paid traineeship, etc.; 2 Unemployed; 3 Pupil, student, further training, unpaid work experience; 4 In retirement or early retirement or has given up business; 5 Permanently disabled; 6 Fulfilling domestic tasks; 7 Other inactive person
- Verdict: reading_1, sure true. The number cell prints “Q122 (Y)”; the EDUCATION AND TRAINING heading appears only after this item.

## q090: item Q123, pages 21

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q123` on page 21, form `codes`, sure true
  - Question: Q123 Were you a student or apprentice in regular education during the last four weeks?
  - Codes: 1 Yes, has been a student or an apprentice; 2 Is in regular education but on holidays; 3 No, has not been a student or an apprentice -> Q125
- reading_2: `Q123` on page 21, form `codes`, sure true
  - Question: Q123 Were you a student or apprentice in regular education during the last four weeks?
  - Codes: 1 Yes, has been a student or an apprentice; 2 Is in regular education but on holidays; 3 No, has not been a student or an apprentice -> Q125
- Verdict: reading_1, sure true. Q123 follows the printed EDUCATION AND TRAINING heading, and code 3 prints “Skip to Q125”.

## q091: item Q124, pages 21

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q124` on page 21, form `codes`, sure true
  - Question: Q124 Level of this education or training
  - Codes: 1 Primary (classes 1-5); 2 9-years school (classes 6-9); 3 Upper Secondary - general; 4 Upper secondary - vocational; 5 University first stage; 6 University second stage; 7 University old system; 8 Post university (Level II); 9 Doctorate
- reading_2: `Q124` on page 21, form `codes`, sure true
  - Question: Q124 Level of this education or training
  - Codes: 1 Primary (classes 1-5); 2 9-years school (classes 6-9); 3 Upper Secondary - general; 4 Upper secondary - vocational; 5 University first stage; 6 University second stage; 7 University old system; 8 Post university (Level II); 9 Doctorate
- Verdict: reading_2, sure true. Q124 is printed after the EDUCATION AND TRAINING heading and has the nine listed education-level codes.

## q092: item Q125, pages 21

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q125` on page 21, form `codes`, sure true
  - Question: Q125 Did you attend any courses, seminars, conferences or receive private lessons or instructions outside the regular education system within the last four weeks?
  - Codes: 1 Yes; 2 No -> Q128
  - Notes: Skip target: Q123=3
- reading_2: `Q125` on page 21, form `codes`, sure true
  - Question: Q125 Did you attend any courses, seminars, conferences or receive private lessons or instructions outside the regular education system within the last four weeks?
  - Codes: 1 Yes; 2 No -> Q128
  - Notes: Skip target: Q123=3
- Verdict: reading_1, sure true. Q125 is under EDUCATION AND TRAINING; the red skip-target caption is a note and code 2 prints “Skip to Q128”.

## q093: item Q135(Y, pages 22

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q135 (Y)` on page 22, form `codes`, sure true
  - Question: Q135 (Y) Have you completed your formal studies?
  - Codes: 1 Yes; 2 No -> Q137; 3 Never attended school -> Q166
- reading_2: `Q135 (Y)` on page 22, form `codes`, sure true
  - Question: Q135 (Y) Have you completed your formal studies?
  - Codes: 1 Yes; 2 No -> Q137; 3 Never attended school -> Q166
- Verdict: reading_1, sure true. The page prints Q135 (Y), the three response codes, and the skips to Q137 and Q166 exactly as encoded.

## q094: item Q137(Y, pages 22

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q137 (Y)` on page 22, form `codes`, sure true
  - Question: Q137 (Y) Have you ever interrupted your formal studies for at least one school/academic year?
  - Codes: 1 Yes; 2 No
- reading_2: `Q137 (Y)` on page 22, form `codes`, sure true
  - Question: Q137 (Y) Have you ever interrupted your formal studies for at least one school/academic year?
  - Codes: 1 Yes; 2 No
- Verdict: reading_1, sure true. The page prints Q137 (Y) with the question about interrupting formal studies and the codes Yes and No.

## q095: item Q140(Y, pages 22

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q140 (Y)` on page 22, form `codes`, sure true
  - Question: Q140 (Y) What was that highest level of education completed when you first interrupted your formal studies?
  - Codes: 1 No school -> Q166; 2 Primary -> Q142; 3 8/9-years school (classes V-IX) -> Q142; 4 Upper secondary – vocational 2-3 years; 5 Upper secondary – vocational 4-5 years; 6 Upper Secondary - general; 7 University first stage; 8 University second stage; 9 University old system; 10 Post university (Level II); 11 Master (I level); 12 Master (II level); 13 Doctorate
- reading_2: `Q140 (Y)` on page 22, form `codes`, sure true
  - Question: Q140 (Y) What was that highest level of education completed when you first interrupted your formal studies?
  - Codes: 1 No school -> Q166; 2 Primary -> Q142; 3 8/9-years school (classes V-IX) -> Q142; 4 Upper secondary – vocational 2-3 years; 5 Upper secondary – vocational 4-5 years; 6 Upper Secondary - general; 7 University first stage; 8 University second stage; 9 University old system; 10 Post university (Level II); 11 Master (I level); 12 Master (II level); 13 Doctorate
- Verdict: reading_1, sure true. The page prints Q140 (Y), all thirteen education codes, and the skips to Q166 and Q142 as encoded.

## q096: item Q141(Y, pages 23

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q141 (Y)` on page 23, form `codes`, sure true
  - Question: Q141 (Y) Field of study:
  - Codes: 000 General programmes; 100 Teacher training and education science; 200 Humanities, languages and arts; 222 Foreign languages; 300 Social sciences, business and law; 400 Science, mathematics and computing; 420 Life science (including biology and environmental science); 440 Physical science (including physics, chemistry and earth science); 460 Mathematics and statistics; 481 Computer science; 482 Computer use; 500 Engineering, manufacturing and construction; 600 Agriculture and veterinary; 700 Health and welfare; 800 Services; 900 Unknown
- reading_2: `Q141 (Y)` on page 23, form `codes`, sure true
  - Question: Q141 (Y) Field of study:
  - Codes: 000 General programmes; 100 Teacher training and education science; 200 Humanities, languages and arts; 222 Foreign languages; 300 Social sciences, business and law; 400 Science, mathematics and computing; 420 Life science (including biology and environmental science); 440 Physical science (including physics, chemistry and earth science); 460 Mathematics and statistics; 481 Computer science; 482 Computer use; 500 Engineering, manufacturing and construction; 600 Agriculture and veterinary; 700 Health and welfare; 800 Services; 900 Unknown
- Verdict: reading_1, sure true. The page prints Q141 (Y), “Field of study:”, and the sixteen three-digit field codes in the encoded order.

## q097: item Q143(Y, pages 23

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q143 (Y)` on page 23, form `codes`, sure true
  - Question: Q143 (Y) What is the main reason why you stopped studying?
  - Codes: 1 Satisfied with current educational attainment / did not want to study more / wanted to take a break; 2 No available places for enrolment /could not find an institution to continue education; 3 Because of poor study progress / failed to pass the exams; 4 Wanted to start working / gain work experience; 5 Economic reasons (could not afford school fees, etc. / needed to earn money to support family); 6 Family reasons (marriage, maternity/paternity, family moved); 7 Health problems; 8 Compulsory military service; 9 Other (specify):
- reading_2: `Q143 (Y)` on page 23, form `codes`, sure true
  - Question: Q143 (Y) What is the main reason why you stopped studying?
  - Codes: 1 Satisfied with current educational attainment / did not want to study more / wanted to take a break; 2 No available places for enrolment /could not find an institution to continue education; 3 Because of poor study progress / failed to pass the exams; 4 Wanted to start working / gain work experience; 5 Economic reasons (could not afford school fees, etc. / needed to earn money to support family); 6 Family reasons (marriage, maternity/paternity, family moved); 7 Health problems; 8 Compulsory military service; 9 Other (specify):
- Verdict: reading_1, sure true. The page prints Q143 (Y), nine reason codes, and a specify line for code 9.

## q098: item Q144(Y, pages 23

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q144 (Y)` on page 23, form `codes`, sure true
  - Question: Q144 (Y) After leaving your formal studies, that is when you [STATUS IN Q137], did you have any job/set up any business in which you worked for more than 3 months?
  - Codes: 1 Yes, it is my current main job -> Q156; 2 Yes, it is my current secondary job -> Q147; 3 Yes, but I am no longer performing that job; 4 No -> Q163
- reading_2: `Q144 (Y)` on page 23, form `codes`, sure true
  - Question: Q144 (Y) After leaving your formal studies, that is when you [STATUS IN Q137], did you have any job/set up any business in which you worked for more than 3 months?
  - Codes: 1 Yes, it is my current main job -> Q156; 2 Yes, it is my current secondary job -> Q147; 3 Yes, but I am no longer performing that job; 4 No -> Q163
- Verdict: reading_1, sure true. The page prints the four response codes with skips to Q156, Q147, and Q163 exactly as encoded.

## q099: item Q145(Y, pages 24

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q145 (Y)` on page 24, form `codes`, sure true
  - Question: Q145 (Y) In this first job, were you …?
  - Codes: 1 Employee; 2 Self employed with employees; 3 Self employed without employees (own account worker or free-lancer); 4 Unpaid family worker
- reading_2: `Q145 (Y)` on page 24, form `codes`, sure true
  - Question: Q145 (Y) In this first job, were you …?
  - Codes: 1 Employee; 2 Self employed with employees; 3 Self employed without employees (own account worker or free-lancer); 4 Unpaid family worker
- Verdict: reading_1, sure true. The page prints Q145 (Y) with the four employment-status response codes shown in reading_1.

## q100: item Q146(Y, pages 24

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q146 (Y)` on page 24, form `line`, sure true
  - Question: Q146 (Y) What was the main kind of economic activity of the firm, institution, organization or business where you worked? What were the main products or services produced by this firm, institution, organization or business?
  - Write-in: mark None, unit None, -> None
  - Notes: Code
- reading_2: `Q146 (Y)` on page 24, form `line`, sure true
  - Question: Q146 (Y) What was the main kind of economic activity of the firm, institution, organization or business where you worked? What were the main products or services produced by this firm, institution, organization or business?
  - Write-in: mark None, unit None, -> None
- Verdict: reading_1, sure true. The page provides written-answer lines and an office code cell captioned “Code”; that office-use caption is also a note.

## q101: item Q147(Y, pages 24

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q147 (Y)` on page 24, form `line`, sure true
  - Question: Q147 (Y) What type of work did you usually do in this first job/activity (name of occupation)? What were your main tasks and duties in this job/activity?
  - Write-in: mark None, unit None, -> None
- reading_2: `Q147 (Y)` on page 24, form `line`, sure true
  - Question: Q147 (Y) What type of work did you usually do in this first job/activity (name of occupation)? What were your main tasks and duties in this job/activity?
  - Write-in: mark None, unit None, -> None
  - Notes: Code:
- Verdict: reading_2, sure true. The page provides written-answer lines and an office code cell captioned “Code:”; the office-use caption belongs in note_quotes.

## q102: item Q149(Y, pages 24

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q149 (Y)` on page 24, form `codes`, sure true
  - Question: Q149 (Y) In this first job, were you employed on the basis of …?
  - Codes: 1 Permanent contract (unlimited duration) -> Q151; 2 Temporary contract (limited duration); 3 No contract
- reading_2: `Q149 (Y)` on page 24, form `codes`, sure true
  - Question: Q149 (Y) In this first job, were you employed on the basis of …?
  - Codes: 1 Permanent contract (unlimited duration) -> Q151; 2 Temporary contract (limited duration); 3 No contract
- Verdict: reading_1, sure true. The page prints three contract codes, with “Permanent contract (unlimited duration)” followed by the skip to Q151.

## q103: item Q150(Y, pages 24

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q150 (Y)` on page 24, form `codes`, sure true
  - Question: Q150 (Y) Why was your contract or agreement of limited duration (i.e. temporary)?
  - Codes: 1 Was a contract covering a period of training, internship,; 2 Was a contract for a probationary period; 3 Could not find a permanent job; 4 Did not want a permanent job; 5 No reason given
- reading_2: `Q150 (Y)` on page 24, form `codes`, sure true
  - Question: Q150 (Y) Why was your contract or agreement of limited duration (i.e. temporary)?
  - Codes: 1 Was a contract covering a period of training, internship,; 2 Was a contract for a probationary period; 3 Could not find a permanent job; 4 Did not want a permanent job; 5 No reason given
- Verdict: reading_1, sure true. The page prints Q150 (Y) with the five reasons and preserves the comma after “internship,” in the first label.

## q104: item Q151(Y, pages 24

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q151 (Y)` on page 24, form `codes`, sure true
  - Question: Q151 (Y) Did or could you have benefited from paid annual leave or payment for leave not taken?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- reading_2: `Q151 (Y)` on page 24, form `codes`, sure true
  - Question: Q151 (Y) Did or could you have benefited from paid annual leave or payment for leave not taken?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- Verdict: reading_1, sure true. The page prints Q151 (Y) with the response codes Yes, No, and Don’t know.

## q105: item Q152(Y, pages 25

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q152 (Y)` on page 25, form `codes`, sure true
  - Question: Q152 (Y) Did or could you have benefited from paid sick leave in case of illness or injury?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- reading_2: `Q152 (Y)` on page 25, form `codes`, sure true
  - Question: Q152 (Y) Did or could you have benefited from paid sick leave in case of illness or injury?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- Verdict: reading_1, sure true. The page prints Q152 (Y) with the response codes Yes, No, and Don’t know.

## q106: item Q153(Y, pages 25

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q153 (Y)` on page 25, form `codes`, sure true
  - Question: Q153 (Y) Did you benefit from social security contributions by your employer?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- reading_2: `Q153 (Y)` on page 25, form `codes`, sure true
  - Question: Q153 (Y) Did you benefit from social security contributions by your employer?
  - Codes: 1 Yes; 2 No; 3 Don’t know
- Verdict: reading_1, sure true. The page prints Q153 (Y) with the response codes Yes, No, and Don’t know.

## q107: item Q154(Y, pages 25

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q154 (Y)` on page 25, form `codes`, sure true
  - Question: Q154 (Y) When you started this job, did you work full-time or part-time?
  - Codes: 1 Full-time -> Q156; 2 Part-time; 3 Part-time while studying then full-time -> Q156
- reading_2: `Q154 (Y)` on page 25, form `codes`, sure true
  - Question: Q154 (Y) When you started this job, did you work full-time or part-time?
  - Codes: 1 Full-time -> Q156; 2 Part-time; 3 Part-time while studying then full-time -> Q156
- Verdict: reading_1, sure true. The page prints three working-time codes and prints a skip to Q156 after codes 1 and 3.

## q108: item Q155(Y, pages 25

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q155 (Y)` on page 25, form `codes`, sure true
  - Question: Q155 (Y) Why did you work part-time?
  - Codes: 1 Looking after children or incapacitated adults; 2 Own illness or disability; 3 Undergoing training; 4 Other personal or family reasons; 5 Could not find a full-time job / not enough business; 6 Did not want a full-time job; 7 Other reasons
- reading_2: `Q155 (Y)` on page 25, form `codes`, sure true
  - Question: Q155 (Y) Why did you work part-time?
  - Codes: 1 Looking after children or incapacitated adults; 2 Own illness or disability; 3 Undergoing training; 4 Other personal or family reasons; 5 Could not find a full-time job / not enough business; 6 Did not want a full-time job; 7 Other reasons
- Verdict: reading_1, sure true. The page prints Q155 (Y) with the seven reasons for working part-time in the encoded order.

## q109: item Q157(Y, pages 25

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q157 (Y)` on page 25, form `codes`, sure true
  - Question: Q157 (Y) To confirm, did you start this job….?
  - Codes: 1 Before having completed your formal education; 2 After having completed your formal education
  - Notes: For computer programming: cross-check consistency between Q146 and Q160 OR Q43 in core questionnaire (for persons who answered Q148 = 1 “current job is first significant job”)
- reading_2: `Q157 (Y)` on page 25, form `codes`, sure true
  - Question: Q157 (Y) To confirm, did you start this job….?
  - Codes: 1 Before having completed your formal education; 2 After having completed your formal education
  - Notes: For computer programming: cross-check consistency between Q146 and Q160 OR Q43 in core questionnaire (for persons who answered Q148 = 1 “current job is first significant job”)
- Verdict: reading_1, sure true. The red cross-check sentence is a programming note owned by Q157, while the two education-timing responses are codes.

## q110: item Q158(Y, pages 25

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q158 (Y)` on page 25, form `line`, sure true
  - Question: Q158 (Y) How long did (have) you work(ed) in this job?
  - Codes: 1 Currently working in this job; 2 Else, number of months
  - Write-in: mark None, unit number of months, -> None
  - Notes: (write the number of months)
- reading_2: `Q158 (Y)` on page 25, form `line`, sure true
  - Question: Q158 (Y) How long did (have) you work(ed) in this job?
  - Codes: 1 Currently working in this job
  - Write-in: mark 2, unit number of months, -> None
  - Notes: (write the number of months)
- Verdict: reading_2, sure true. The second response prints code 2 beside a blank for the number of months, so it is a numbered write-in with mark 2 rather than a second code.

## q111: item Q159(Y, pages 25

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q159 (Y)` on page 25, form `codes`, sure true
  - Question: Q159 (Y) Did this job correspond to your field and level of training at the time?
  - Codes: 1 Yes; 2 Same field but below level of training; 3 Same field, above level of training; 4 Unrelated field, equivalent level of training; 5 Unrelated field and below level of training; 6 Unrelated field, above level of training
- reading_2: `Q159 (Y)` on page 25, form `codes`, sure true
  - Question: Q159 (Y) Did this job correspond to your field and level of training at the time?
  - Codes: 1 Yes; 2 Same field but below level of training; 3 Same field, above level of training; 4 Unrelated field, equivalent level of training; 5 Unrelated field and below level of training; 6 Unrelated field, above level of training
- Verdict: reading_1, sure true. The page prints Q159 (Y) with six field-and-level correspondence response codes in the encoded order.

## q112: item Q160(Y, pages 26

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q160 (Y)` on page 26, form `codes`, sure true
  - Question: Q160 (Y) How did you find this first job?
  - Codes: 1 Through educational institution; 2 Through the public employment office; 3 Through ads in press / internet; 4 Submission of direct (spontaneous) job application to employer; 5 Through family, friends and acquaintances; 6 After previous experience (summer/student job, traineeship, voluntary job); 7 Launched own private business; 8 Other (specify):
- reading_2: `Q160 (Y)` on page 26, form `codes`, sure true
  - Question: Q160 (Y) How did you find this first job?
  - Codes: 1 Through educational institution; 2 Through the public employment office; 3 Through ads in press / internet; 4 Submission of direct (spontaneous) job application to employer; 5 Through family, friends and acquaintances; 6 After previous experience (summer/student job, traineeship, voluntary job); 7 Launched own private business; 8 Other (specify)
- Verdict: new_answer, sure true. The page prints “Other (specify):” with a colon, as in reading_1, while the module is inherited from the preceding heading.

## q113: item Q162(Y, pages 26

- Reasons: not_sure, rule_gap, check_failed
- Checks: C7
- Question: A code check still fails on this row. A reader or the verifier found no rule for this layout. The verifier is not sure about this row. Check the row against the page and choose a decision.
- reading_1: `Q162 (Y)` on page 26, form `line`, sure false
  - Question: Q162 (Y)
  - Codes: 1 Less than 3 months elapsed -> Q165; 2 Three or more months elapsed
  - Write-in: mark None, unit Number of months, -> None
  - Notes: INTERVIEWERS: calculation of the number of months elapsed between time when person left formal education (Q136) and start of first job (Q156 or Q43 in core questionnaire):
  - Rule gap: L61 covers the mixed Q162 answer space printed as "Number of months |__|__|" with coded elapsed-time categories.
- reading_2: `Q162 (Y)` on page 26, form `box`, sure false
  - Question: Q162 (Y) Number of months
  - Codes: 1 Less than 3 months elapsed -> Q165; 2 Three or more months elapsed
  - Write-in: mark None, unit Number of months, -> None
  - Notes: INTERVIEWERS: calculation of the number of months elapsed between time when person left formal education (Q136) and start of first job (Q156 or Q43 in core questionnaire):
  - Rule gap: Q162 combines the printed box “Number of months |__|__|” with two checkbox categories.
- Verdict: new_answer, sure false. The interviewer calculation text is a note, while “Number of months |__|__|” is a boxed answer space rather than question text. The printed skip is “Q165.”

## q114: item Q163(Y, pages 26

- Reasons: check_failed
- Checks: C7, C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q163 (Y)` on page 26, form `codes`, sure true
  - Question: Q163 (Y) What was your main activity after leaving formal education?
  - Codes: 1 Employed in jobs of a short duration (3 months or less); 2 Compulsory military service; 3 Not employed, but actively looking for a job -> Q165; 4 Not employed and not actively looking for a job
- reading_2: `Q163 (Y)` on page 26, form `codes`, sure true
  - Question: Q163 (Y) What was your main activity after leaving formal education?
  - Codes: 1 Employed in jobs of a short duration (3 months or less); 2 Compulsory military service; 3 Not employed, but actively looking for a job -> Q165; 4 Not employed and not actively looking for a job
- Verdict: reading_1, sure true. The page prints “Skip to Q165” beneath code 3, and the question and four code labels otherwise match the reading.

## q115: item Q164(Y, pages 26

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q164 (Y)` on page 26, form `codes`, sure true
  - Question: Q164 (Y) Why were you not actively looking for a job?
  - Codes: 1 Family responsibilities; 2 Participation in non-formal education; 3 Participation in voluntary activities; 4 Personal health problems; 5 Other (specify)
- reading_2: `Q164 (Y)` on page 26, form `codes`, sure true
  - Question: Q164 (Y) Why were you not actively looking for a job?
  - Codes: 1 Family responsibilities; 2 Participation in non-formal education; 3 Participation in voluntary activities; 4 Personal health problems; 5 Other (specify):
- Verdict: reading_2, sure true. The final response is printed “Other (specify):” with a colon, including on its specify caption.

## q116: item Q165(Y, pages 26

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q165 (Y)` on page 26, form `codes`, sure true
  - Question: Q165 (Y) During your studies, did/have you ever work/ed for at least 1 month (per year)?
  - Codes: 1 No, did not work for at least 1 month per year during formal studies; 2 Worked (only) as part of educational programme; 3 Worked while studying but outside of educational programme; 4 Worked (only) during an interruption of studies; 5 Worked as combination of 2 and 3; 6 Worked as combination of 2 and 4; 7 Worked as combination of 3 and 4; 8 Worked as combination of 2, 3 and 4
- reading_2: `Q165 (Y)` on page 26, form `codes`, sure true
  - Question: Q165 (Y) During your studies, did/have you ever work/ed for at least 1 month (per year)?
  - Codes: 1 No, did not work for at least 1 month per year during formal studies; 2 Worked (only) as part of educational programme; 3 Worked while studying but outside of educational programme; 4 Worked (only) during an interruption of studies; 5 Worked as combination of 2 and 3; 6 Worked as combination of 2 and 4; 7 Worked as combination of 3 and 4; 8 Worked as combination of 2, 3 and 4
- Verdict: reading_1, sure true. The page prints the stated question followed by eight checkbox codes with the labels recorded in the reading.

## q117: item Q166, pages 27

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q166` on page 27, form `codes`, sure true
  - Question: Q166 What was your main activity status one year ago?
  - Codes: 1 Carrying out a job, including unpaid work for family business or farm, including an apprenticeship or paid traineeship, etc.; 2 Unemployed -> Q169; 3 Pupil, student, in further training, upaid work experience -> Q169; 4 In retirement or early retirement or has given up business -> Q169; 5 Permanently disabled -> Q169; 6 In compulsory military service -> Q169; 7 Fulfilling domestic tasks (housekeeper) -> Q169; 8 Other inactive person -> Q169
- reading_2: `Q166` on page 27, form `codes`, sure true
  - Question: Q166 What was your main activity status one year ago?
  - Codes: 1 Carrying out a job, including unpaid work for family business or farm, including an apprenticeship or paid traineeship, etc.; 2 Unemployed -> Q169; 3 Pupil, student, in further training, upaid work experience -> Q169; 4 In retirement or early retirement or has given up business -> Q169; 5 Permanently disabled -> Q169; 6 In compulsory military service -> Q169; 7 Fulfilling domestic tasks (housekeeper) -> Q169; 8 Other inactive person -> Q169
- Verdict: reading_1, sure true. The routing line after the inactive-status responses prints “Skip to Q169,” applying to codes 2 through 8 as encoded.

## q118: item Q167(Y, pages 27

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q167 (Y)` on page 27, form `codes`, sure true
  - Question: Q167 (Y) One year ago in your main job, you were an ...
  - Codes: 1 Employee; 2 Self employed with employees; 3 Self employed without employees (own account worker or free-lancer); 4 Unpaid family worker
- reading_2: `Q167 (Y)` on page 27, form `codes`, sure true
  - Question: Q167 (Y) One year ago in your main job, you were an ...
  - Codes: 1 Employee; 2 Self employed with employees; 3 Self employed without employees (own account worker or free-lancer); 4 Unpaid family worker
- Verdict: reading_1, sure true. The page prints Q167 (Y), the stated question, and four checkbox responses exactly as encoded.

## q119: item Q169, pages 27

- Reasons: check_failed
- Checks: C9
- Question: A code check still fails on this row. Check the row against the page and choose a decision.
- reading_1: `Q169` on page 27, form `codes`, sure true
  - Question: Q169 Who gave the answers to the questions for this person?
  - Codes: 1 Person himself; 2 Another member of the household
  - Notes: Skip target: Q166 = 2-8
- reading_2: `Q169` on page 27, form `codes`, sure true
  - Question: Q169 Who gave the answers to the questions for this person?
  - Codes: 1 Person himself; 2 Another member of the household
  - Notes: Skip target: Q166 = 2-8
- Verdict: reading_1, sure true. The red caption “Skip target: Q166 = 2-8” is a note above the Q169 question, and the two response codes match the reading.

## q120: rule L7, pages 1

- Reasons: rule_other
- Question: The rule covers a layout that no kind covers. Accept the rule or reject it with reject_rule.

## q121: rule L8, pages 2

- Reasons: rule_other
- Question: The rule covers a layout that no kind covers. Accept the rule or reject it with reject_rule.

## q122: rule L14, pages 3, 4

- Reasons: rule_other
- Question: The rule covers a layout that no kind covers. Accept the rule or reject it with reject_rule.

## q123: rule L31, pages 7

- Reasons: rule_other
- Question: The rule covers a layout that no kind covers. Accept the rule or reject it with reject_rule.

## q124: rule L40, pages 14

- Reasons: rule_other
- Question: The rule covers a layout that no kind covers. Accept the rule or reject it with reject_rule.

## q125: rule L61, pages 26

- Reasons: rule_other
- Question: The rule covers a layout that no kind covers. Accept the rule or reject it with reject_rule.

## q126: rule L65, pages 28

- Reasons: rule_other
- Question: The rule covers a layout that no kind covers. Accept the rule or reject it with reject_rule.
