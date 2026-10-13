# AI classifier output schema

This note explains the object the AI model returns for each file it is shown in the GLD document-review step. The schema is in `ai_classifier_output.schema.json`. There is one object per file.

## Why the model returns parts, not a finished name

We ask the model to propose the parts of a name, not the name itself. The parts are the document type, the destination folder, a short descriptor, and, where they apply, a language and a classification version. Plain code then joins these parts into the final filename and checks that name against the GLD rules. We split the work this way for three reasons. First, the model is good at reading a file and saying what it is, and code is good at building an exact, repeated string. Second, if the model handed us a whole filename, a small slip in one character would be hard to catch, while a wrong part is easy to check against a fixed list. Third, keeping the two jobs apart means we can validate every part on its own and know exactly which decision to trust. This is why the schema forbids any finished filename field. If the model returns one, the object fails validation, which is the blocking condition `schema_validation_failed`, and the whole batch stops.

## What each field means

- `current_file_name` — the file name as it was dropped in the folder, so we can match the output back to the input file.
- `readability_status` — how far the reader got when it opened the file, from the fixed list. Encrypted, corrupted, unsupported, and empty all count as unreadable.
- `survey_identifier` — the survey name like `GEO_2024_LFS`, echoed back from the folder. The model repeats it and never invents or changes it.
- `survey_identifier_determined` — true when the identifier was supplied and read; false flags that it is missing, which sends the file to a person.
- `source_context` — whether the file is in a master folder or a harmonized folder, which the later sync step needs.
- `destination` — the folder the file belongs in, either `Questionnaires` or `Technical`, or null when we cannot tell. The model returns only the bare subfolder name, and deterministic code maps it to the `Doc/` path, so `Questionnaires` becomes `Doc/Questionnaires` and `Technical` becomes `Doc/Technical`. This is why the value can read differently from the review table and the audit log.
- `type_code` — the document type, from the frozen taxonomy list, including the fallbacks `other`, `unknown`, and `unreadable`. Code turns this one field into the filename prefix.
- `descriptor` — the short English label that becomes the free-text detail of the name, like `Main` or `Household`, or null when none is needed.
- `language` — the document language code, filled only when it matters, otherwise null. Code decides whether a language suffix is actually added.
- `is_language_suffix_required` — the model's early guess about whether a language suffix is needed. It is only a hint; code makes the real call after seeing the whole batch.
- `classification_version` — the ISIC or ISCO version token, filled only for the two standard classification types and null for everything else.
- `certainty` — a plain judgment with three values, `sure`, `review`, or `not_applicable`. There is no number here. `sure` means the model is confident about every part that affects the filename. `review` means it read the file and made a proposal but is not certain about at least one of those parts. `not_applicable` means it could not judge the file at all.
- `uncertain_fields` — the list of filename-affecting fields the model is not certain about, so a person knows what to check. It is empty when certainty is `sure`, and it may carry fields on `review` and on `not_applicable`.
- `evidence` — the short notes on what the model found and where, so a person can see why each choice was made. At least one note is required.
- `alternative_classification` — a second type that stayed plausible, or null. When two types are equally likely, the model should use `unknown` instead and let a person decide.
- `review_reason` — a short plain reason to send the file to a person, or null.
- `blocking_flags` — the hard stops the model can see from one file, each with a stable code, like a file that looks unrelated to the survey or a file that bundles several documents. The stops that only code can see, such as a name that already exists, are raised later, not here.

## How certainty works, in plain terms

We do not use a confidence number. The model gives us one plain word out of three.

`sure` means it is confident about every part that affects the filename. Those parts are the destination and the type, plus the descriptor when a descriptor is used, the language when a language suffix is used, and the classification version when a version is used. Being sure about the type but not about the descriptor is not `sure`, because a wrong descriptor still gives a wrong name.

`review` means it read the file and made a proposal, but it is not certain about at least one of those parts, so a person should check. It lists exactly those parts in `uncertain_fields`. `review` is a good answer, not a failed one, and it is often filed anyway.

`not_applicable` means it could not judge the file at all, because the file is unreadable or empty or because the thing it needed is simply not in the pages it saw. That is a different answer, not a weak one.

Two cases are fixed. An unreadable file is always `not_applicable`. An `unknown` classification is never `sure`: it is `review` when the model read the file and still could not choose, and `not_applicable` when there was nothing to judge.

## How filing is decided from certainty

There is no number and no threshold. Deterministic code decides, and it weighs the certainty against what a wrong choice would cost for that document type. The cost is the `auto_file_risk` in `document_taxonomy.yaml`.

A `low` risk type is filed automatically on `sure` and on `review`, because the worst case is a cheap rename inside the same folder, and a person's time is the expensive part. A `high` risk type is filed automatically only on `sure`, because a wrong choice there is costly: a misfiled questionnaire goes invisible and stalls a harmonizer, and a wrong ISIC or ISCO token quietly corrupts industry and occupation variables. Those three types are the `high` ones.

A certainty of `not_applicable` always goes to a person. So do the `unknown` and `unreadable` escape hatches, at any certainty. A blocking condition overrides all of this: a hard stop is a hard stop, and a low risk type does not clear it.
