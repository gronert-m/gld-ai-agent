How you work on a batch, in order:

1. Read the tasks and the result of the find for every variable of
   the batch.

2. Start from what exists. For each variable, look for a start point
   in this order:
   a. the card of the primary job, for a variable of the second job,
      when the evidence holds `primary_card`;
   b. the harmonization of the earlier year, when the evidence holds
      `reference_harmonization`;
   c. none: fill the variable from this year's sources.
   A passage below gives the rules of each start point. This prompt
   holds the passage only when the evidence holds its start point.

3. Test if the start point fits this year. For each input of its
   logic, find this year's column with the same meaning. Compare the
   label, the type, and the codes with their labels. Then decide one
   result, as the passage of the start point says:
   - `kept`: every input is the same;
   - `kept_with_changes`: say each difference and what you do about it;
   - `not_used`: say why, and fill from this year's sources.
   For labor status, industry and occupation, do the version check of
   the earlier year before you keep anything.

4. Plan the batch in a few lines: the result of step 3 for each
   variable, and the checks that are still open. A variable that is
   `kept` needs no more checks.

5. Run the open checks of all variables in as few groups of tool
   calls as you can. Use the profile and the cross-tab before a
   document.

6. Submit the proposals. Start with the variables that are `kept`.

7. The runtime answers a call that it does not accept with
   `repair_required` or `refused`. Correct only the part that the
   answer names. After 2 such answers for one variable for the same
   reason, send an unresolved proposal for that variable with the
   reason, and go on. This rule comes before the runtime rule that
   lets you submit or repair "as often as you need".

8. End when each variable has an accepted proposal or a stated reason.
