# Classifier prompt versions

One line per version of `classifier_prompt.txt`. The label is what
`classifier_config.yaml` sets as `prompt.prompt_version`, and what the audit
records for a run. In live mode the config loader checks that the label appears
in the table below **and** that the sha256 on that line equals the sha256 of
`classifier_prompt.txt` on disk. A mismatch is a startup error, not a warning:
the whole point of the label is that the audit can name exactly what was sent.

If you edit `classifier_prompt.txt`, you must add a new row here with a new
label and the new hash. Do not edit an old row. Recompute the hash with:

```
shasum -a 256 classifier_prompt.txt
```

## The table

| Label | Date | sha256 of `classifier_prompt.txt` | What changed |
| --- | --- | --- | --- |
| p4 | 2026-09-17 | `793d0638348aef41e75828a2971ef67ede628bdca7459df043d3c50f0f137170` | The crosswalk rule in section 5.2 now follows the GFFS naming convention. A correspondence, concordance or conversion table between classifications is `occupation_classification_other` (`Occ-Class-`) when it maps occupation codes and `industry_classification_other` (`Ind-Class-`) when it maps industry codes, even when one side is ISCO or ISIC. It was `other`, and that rule renamed India's NCO 1968 to NCO 2004 conversion table to `IND_1999_EUS_Other-01.pdf`. The table still never takes a versioned ISIC or ISCO type, because it names no single version, and `classification_version` stays null. The descriptor names both sides, for example `NCO1968-NCO2004`. A table between different kinds of classification, such as occupation codes to industry codes, stays `other`. The header line now says `p4`. It said `p1`, which was stale. Lineage: p4 follows p2 on this line. The label p3 is taken on the doc-check branch by the candidate-first rewrite, and that rewrite does not carry this rule. If that rewrite replaces this prompt, carry the crosswalk guidance over. Everything else is unchanged from p2. |
| p2 | 2026-08-21 | `3ffcc8fef9d776fa22198d98f364ffc0b162f334f80f83617163a256c01053e8` | Three-value certainty. `sure`, `review` and `not_applicable` replace binary `sure`/`unsure`. Section 11 rewritten: each value defined on its own, `review` named as a perfectly good answer that is often filed anyway, `not_applicable` reserved for a file that could not be judged at all. Unreadable now sets `not_applicable` (it was `unsure`). Unknown is never `sure`: `review` when the model read the file and could not choose, `not_applicable` when there was nothing to judge. Everything else unchanged from p1. |
| p1 | 2026-08-21 | `00ccd566b8db908561f154af078f2d2d9cc03151deb7e8642ccbc8bb53e7e925` | First version. Propose the naming parts, never a filename. Echo the survey identifier and the current file name. Binary sure/unsure with `uncertain_fields`. Honest abstention (`unknown` for a genuine tie, `other` for readable-and-relevant-but-no-type). Primary-purpose classification plus the bundling rule for compound documents. `document_year_stated` read from the document itself. Evidence must name a concrete signal. The five model-raisable blocking flags. All reference lists injected, none retyped. |

## Version 1, in more detail

**Why the parts and not the name.** The model proposes `type_code`,
`destination`, `descriptor`, `language` and `classification_version`.
Deterministic code assembles the filename from them. The prompt says this four
times in different words, because it is the single rule whose failure the
schema catches but the model would otherwise keep trying: `additionalProperties`
is false, a `proposed_file_name` field fails validation, and a validation
failure is `schema_validation_failed`, which stops the entire batch.

**What is injected and what is written in prose.** Nothing that lives in a
frozen contract is retyped in the prompt text. The taxonomy, the language
codes, the ISIC and ISCO tokens, the destinations, the readability statuses,
the five blocking codes the model may raise, and the output schema are all
substituted at call time from `Environment Prepping/`, through the
`{{PLACEHOLDER}}` markers. Retyping any of them is how a rulebook and a prompt
drift apart: the contract changes, the prose does not, and the model follows
the stale copy. The prose only explains the boundaries between types that the
taxonomy's own `include_when` / `exclude_when` text cannot settle on its own.

The eight placeholders, in the order they appear in the file:
`{{DESTINATIONS}}`, `{{READABILITY_STATUSES}}`, `{{TAXONOMY}}`,
`{{LANGUAGES}}`, `{{CLASSIFICATION_VERSIONS}}`, `{{BLOCKING_FLAGS}}`,
`{{OUTPUT_SCHEMA}}`, `{{FILE_CONTEXT}}`. Each appears exactly once.

**Why `{{FILE_CONTEXT}}` is last.** Everything above it is identical for every
file in every run, so it is one stable prefix that prompt caching can hold. The
only part that changes per file sits at the very end. Moving any per-file text
higher up would shorten the cacheable prefix and pay for the same tokens again
on every file.

**Rules that came from the survey statistician's review of real NSO folders,
and that a shorter prompt would have missed:**

1. *Compound documents are the normal case, not the edge case.* A results
   report with the questionnaire in Annex B, a methodology note that also
   carries the sample design, a questionnaire pack with its show cards. The
   prompt therefore separates two questions that a naive prompt merges:
   *what is this document primarily* (which decides the type and the name) and
   *what else is substantively inside it* (which decides whether
   `file_bundles_multiple_documents` is raised). Annexes never change the
   primary type.
2. *The costliest single failure is an instrument that is present but
   invisible.* A questionnaire swallowed by a report gets filed to Technical,
   `Doc/Questionnaires` ends up empty, and whoever harmonizes the data
   reconstructs the question wording by guessing. The prompt names that
   consequence explicitly so the flag is raised on the case that matters.
3. *The bundling flag must not fire on a whole instrument.* Modules of one
   questionnaire, its show cards and its own interviewer instructions are one
   document. So is the same document repeated in a second language in one file.
   Without these carve-outs the flag fires on a large share of files and a
   reviewer ends up splitting instruments that should have stayed whole.
4. *A table of contents counts as something the model saw.* The strongest and
   cheapest bundling signal in a long report is a contents line naming an annex
   questionnaire. The prompt tells the model to read the contents page first
   and treat a contents line as evidence even when those pages were not sent.
5. *Falsely specific descriptors.* Four quarterly bulletins concatenated into
   one PDF must not be named after the first one. A descriptor that names only
   part of what the file covers actively misleads the reader looking for the
   rest.
6. *No stated revision means no confident revision.* The schema forces a token
   whenever the ISIC or ISCO type is chosen, which structurally pushes the
   model to assert a revision the document may never state. The prompt requires
   the revision to be quoted verbatim in evidence, and otherwise requires
   `certainty: unsure` with `classification_version` in `uncertain_fields`.
7. *A data or program file must never be filed as `other`.* `other` is
   auto-fileable, so a `.dta` classified as `other` would be renamed and moved
   out of where anyone would look for it. The prompt routes that case to
   `unknown` plus `classified_unknown`, which is never auto-filed. A
   deterministic extension pre-check upstream of the model call would be
   better and cheaper; this is the model-side backstop.
8. *A document from a different year of the same survey is not "unrelated".*
   The prompt says so under `file_unrelated_to_survey`, because that flag is
   the one a model naturally reaches for and it is the wrong lever. The right
   lever is `document_year_stated`.

**The year field.** `document_year_stated` is the only field with an explicit
"never copy" rule. The value must come from the document's own cover, title
block, version line or text, and never from the survey identifier, the folder,
the file context or the file name, because a copied year makes the
`document_year_mismatch` check pass for every file and quietly does nothing.
The prompt also tells the model not to raise a flag for a year difference, not
to change the survey identifier because of one, and not to let the year affect
`certainty`: the year is not part of the filename, and the comparison against
the folder year is deterministic code's job.

**Certainty.** Binary, `sure` or `unsure`, restated as a list of exactly the
parts that affect the filename. The prompt bans any number, score, percentage
or probability in any field. Unreadable and `unknown` are always `unsure`.
(Superseded by version 2, below.)

## Version 2, what changed and why

**Three values instead of two.** `sure`, `review`, `not_applicable`. The old
binary hid a real distinction: a file the model read and hesitated over is not
the same as a file it could never judge, and the two want different handling.
`review` says a person should check. `not_applicable` says there was nothing to
judge, and it never files itself.

**Why the prompt now defends `review`.** A binary sure/unsure prompt pushes a
model toward `sure`, because `unsure` reads like a failed answer. It is not one.
The filing gate reads certainty together with the document type's
`auto_file_risk` from the taxonomy, and a `review` answer on a low risk type is
filed anyway, because the worst case there is a cheap rename inside the same
folder. So section 11 says outright that `review` is a good answer, that it is
not thrown away, and that a wrong `sure` costs far more than a right `review`.

**The two fixed cases changed.** Unreadable is now `not_applicable`, not
`unsure`: nothing was judged. Unknown is never `sure`, and it is `review` when
the model read the file and still could not choose. Deterministic code in
`classify.py` enforces both rather than trusting the answer.

**Which types are high risk is NOT injected; the gate RULE is.** These are two
different things and the split is worth stating exactly, because it is easy to
read the first half and assume the second.

`_render_taxonomy` in `model_adapter.py` renders a whitelist of taxonomy keys
and `auto_file_risk` is not on it, so the model is never told that
questionnaire, ISIC and ISCO are the expensive three. That withholding is on
purpose: naming the tiers would point the model at exactly the answers where a
wrong `sure` costs the most.

But `{{OUTPUT_SCHEMA}}` injects the frozen schema verbatim, descriptions and
all, and the schema's own text spells out the rule: a low-risk type is filed on
`sure` or `review`, a high-risk type only on `sure`. So the model DOES know the
shape of the gate. It knows a `review` can still be filed and that some types
demand `sure`; it does not know which types those are. Do not write here that
the prompt "stops at the gate weighs cost" - it does not, and a maintainer who
believes that will reason from a prompt that is not the one being sent.

Whether to close that gap is an owner call, not a code call. Closing it means
either stripping descriptions out of the injected schema, which also throws away
the schema text that steers the model's output shape, or softening the schema
description itself, which weakens the contract as documentation for people. Left
as it is, and recorded rather than quietly relied on. Section 11 of the prompt
already argues the point directly: a wrong `sure` costs more than a right
`review`.

**Still no number.** The ban on scores, percentages and probabilities is
unchanged. The leftover `confidence: 0` on the taxonomy's unreadable hatch is
gone from the contract. It never actually reached the model, because the same
`_render_taxonomy` whitelist that hides the risk tiers also hid it, but removing
it from the contract was still right: a contract that states a policy nobody
implements is a trap for the next reader.

**What is deliberately NOT in this prompt:** any sampling or decoding
parameter, any numeric confidence or threshold, any filename prefix, any
example of an assembled filename, any restatement of the taxonomy, the language
list, the token list or the schema, and any instruction about how the document
bytes are delivered beyond "read what you are given, including scanned pages".

## Version 4, what changed and why

**The convention decides where a crosswalk goes.**
`GFFS_Structure_and_Naming_Convention.md` defines `Occ-Class-` as any other
occupation classification not based on ISCO, and `Ind-Class-` as any other
industry classification not based on ISIC. It has no `Other-` prefix, and no
rule in it sends a conversion table anywhere else. The p2 prompt told the model
that such a table "is other", so the pipeline gave a real conversion table a
numbered `Other-` name. The owner confirmed that the prompt must follow the
convention.

**The part of the old rule that stays.** A table that maps between versions or
schemes has no single version. A versioned `ISIC-R#-` or `ISCO-####-` name
would state a revision that the document does not have, so the prompt still
forbids the two versioned types for such a table.

**The descriptor example has two words.** Section 7.2 keeps a descriptor
to one or two words, so the example is `NCO1968-NCO2004`. The years in it name
the classification editions. They are not the survey year that section 7.4
keeps out of the descriptor, and the prompt says so.

## The injected blocks of 2026-11-20, with the label p4

The label stays p4, because `classifier_prompt.txt` did not change. The label
and its sha256 pin the text of that file alone. The blocks below are injected
from the contracts at call time, and the answer cache key follows a
fingerprint of the contracts, so a changed contract asks each document again.
The model sees three changes.

**The language block asks for the ISO 639-2 code.** `{{LANGUAGES}}` was a list
of ten two-letter codes with their names, from `en: English` to
`hy: Armenian`. The list is now the 404 languages of the sheet
`Language_Codes_Simple` of `Environment Prepping/language_schema.xlsx`, as 401
codes in `languages.yaml`. Each name in every prompt would cost tokens on
every file, so the block does not list them. It asks for the ISO 639-2 code in
three lower-case letters, and for the bibliographic code where ISO 639-2 has
two. It names the examples `eng`, `mon`, `fre`, `ger` and `per`, each only
when the list holds it, and it says how many codes the list holds. Code checks
the answer against the list. A code that is not on the list counts as no
language, and the evidence of the file says so. Section 8 of the prompt still
reads true: a language with no code on the list is null, and the model names
it in the evidence.

**The output schema has no language enum.** `{{OUTPUT_SCHEMA}}` listed the ten
two-letter codes as an enum. A code outside the enum failed validation and
sent the file to a person. The field is now a string or null, and its
description asks for the ISO 639-2 code. The description of
`is_language_suffix_required` says that the hint alone never adds a suffix.

**The taxonomy has the type `license_agreement`.** `{{TAXONOMY}}` and the
`type_code` enum of the schema name it. The Doc folder naming convention gives
it the prefix `License-Agreement-` and the folder Technical.

The suffix rule changed in code, not in the prompt. A suffix is added only
when two or more language versions of one document exist, and then on each
version. The hint of the model alone no longer adds a suffix to a single file.
