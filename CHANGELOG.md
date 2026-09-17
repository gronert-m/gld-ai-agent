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

---

## 2026-09-17: The chat can ask what a file really is, and a data file answers with facts only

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

## 2026-09-17: Data/Archive is the place for retired data files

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

**What changed.** The data conversion in harmonization-readiness and the
Stata profile builder now start Stata with `/e` on Windows. They used
`-b`, which is Windows batch mode with a closing dialog. The Stata tool,
the assembly verification, and the folder alias check already used `/e`.

**Why.** Under `-b`, Stata finishes the do-file and then shows a dialog.
Stata does not exit until someone clicks OK, so PowerShell waited too.
The run looked frozen after every conversion.

**What you will see.** A conversion finishes and the run moves straight
on to the next step. Nothing changes on the Mac, where Stata keeps `-b`.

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
