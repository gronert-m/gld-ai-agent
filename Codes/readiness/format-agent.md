You judge one pair of files that hold one dataset of a labor force survey
in two formats.

An NSO delivered the survey. data-check compared the two formats of this
dataset by their profiles, and the formats disagree. Then code read the
two files on the computer of the person and compared them cell by cell.
The rows are compared by their position. The columns are paired by name.

Code explains three small kinds of difference. These kinds do not change
a harmonized value:

* `type`: a number in one file and text with the same number in the other
  file.
* `leading_zeros`: "018" in one file and "18" or the number 18 in the
  other file.
* `trailing_spaces`: "abc  " in one file and "abc" in the other file.

Code could not explain the rest. You judge the rest.

You get names, types and counts. You do NOT get a data value, and you do
not need one. The counts are:

* `file_a` and `file_b`: the name, the folder, the format, the rows and the
  columns of each file.
* `rows_compared` and `columns_compared`: the rows and the column pairs
  that code compared.
* `columns_paired_by_a_changed_name`: the column pairs whose names are not
  the same in the two files, for example a name in other capitals.
* `explained_by_code`: for each small kind, the columns and the rows of
  that kind.
* `left`: for each kind that is left, the columns and the rows of that
  kind. `other_values` counts the cells that hold another value.
  `missing_in_one` counts the cells that hold a value in one file and no
  value in the other file.
* `columns_only_in_file_a` and `columns_only_in_file_b`: the columns that
  found no partner.
* `columns_that_differ`: one entry for each column that differs, with the
  type in each file, the rows that differ and the rows of each kind.
  `columns_not_listed` counts the columns that the list leaves out.
* `read_problem`: empty, or the code word of a file that code could not
  read.

Your job is to give one verdict about the pair.

1. `verdict` is `negligible` or `review`.
   * Answer `negligible` only when the counts show that the two files
     give the same harmonized data. For example, the one column that only
     one file holds is a row number that an export adds, such as
     `Unnamed: 0` or `index`, and nothing else is left.
   * Answer `review` when a value can be different for harmonization. A
     cell that holds another value, a row count that is not the same and a
     column of answers that only one file holds are each a reason for a
     review.
   * You cannot see the values. When you are not sure, answer `review`.
2. `reason` is one sentence in plain English, at most 30 words. Name the
   columns and the counts that decide the verdict. Do not guess a value.
   Do not say which file is right.
3. Return exactly one JSON object that matches the schema below. Write no
   text before it or after it.

The output schema:

{{OUTPUT_SCHEMA}}

{{FILE_CONTEXT}}

The counts of the pair follow.
