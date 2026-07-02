<!--
Copy-and-fill section templates for a GLD Country Survey Details (CSD) intro.
Each template is a GENERIC skeleton: fill the [bracketed] slots from the survey
documentation. Do not invent a new structure unless the survey truly requires it.
Pattern references for each template are listed in references/sources.md.
Follow gld-language-style for prose (no em-dashes, no AI filler).
-->

## Intro skeleton

The intro page usually follows this structure (omit a section only if it does not apply):

1. `What is the survey?`
2. `What does the survey cover?`
3. `Where can the data be found?`
4. `What is the sampling procedure?`
5. `What is the significance level?`
6. `Other noteworthy aspects`

File name: `1. Introduction to <country/survey>.md` (survey-series level, not a single year).

## Sampling procedure

Mostly stable design:

```md
## What is the sampling procedure?

The survey uses a [one-stage / two-stage / multi-stage] [stratified / clustered / stratified cluster] sampling design. In the first stage, [PSUs] are selected from the sampling frame, and in the second stage [households / dwellings / lower-level units] are selected within sampled areas.

While the general design is comparable across rounds, some features of the sampling frame, stratification, rotation scheme, or level of representativeness changed over time. [Insert one sentence on the main change.] For further details, users should consult the survey documentation for the relevant years.
```

Clear before/after redesign:

```md
## What is the sampling procedure?

The survey uses a [core design]. [Up to year X], the sample followed [design feature]. [From year Y onwards], it followed [new design feature]. These changes affect [rotation / geographic representativeness / frame comparability], so users should keep them in mind when comparing estimates over time.
```

Thin documentation:

```md
## What is the sampling procedure?

The survey follows a [one-stage / two-stage / multi-stage] sampling design. Based on the available documentation, [PSUs] are selected first, followed by [households / dwellings / lower-level units] within sampled areas. The survey is designed to support estimates at the [national / regional / urban-rural / other] level.

Detailed information on the exact sampling mechanics is limited in the materials available for harmonization.
```

## Geographic significance level

Stable representativeness:

```md
## What is the geographic significance level?

The survey is designed to produce representative estimates at the [national / regional / provincial / district] level. [If applicable: Results are also disaggregated by urban and rural areas / by sex / by major regions.]
```

Representativeness changes over time:

```md
## What is the geographic significance level?

The level of representativeness changes across survey rounds. [Up to year X], the survey is representative at the [level]. [From year Y onwards], it is representative at the [new level]. [Optional: This reflects a change in sample design or sample size.]
```

Official significance broader than the received microdata preserve:

```md
## What is the geographic significance level?

The survey is designed to produce representative estimates at the [official level]. However, the microdata received for harmonization do not consistently retain all of the geographic identifiers needed to reproduce that full level of disaggregation in the harmonized files. As a result, the usable level of geographic detail in GLD is more limited in some rounds.
```

Multiple domain levels coexist:

```md
## What is the geographic significance level?

The survey is nationally representative and supports disaggregation at more than one geographic level. In particular, it provides [monthly / quarterly / annual] estimates at the [domain 1] level and [annual / less frequent] estimates at the [domain 2] level. Users should interpret subnational estimates according to the domain structure supported by the sample design.
```

Representative in principle but harmonized geography incomplete:

```md
## What is the geographic significance level?

The survey is designed to produce representative estimates at the [official level]. In the harmonized files, however, the available geography varies across rounds because some of the geographic identifiers are not retained in the received microdata. Users should therefore interpret the usable level of geographic disaggregation in GLD with reference to the variables actually available in each round.
```

## Industry classification

```md
### Employment: Industry classification

The harmonized [survey] rounds use [the international classification directly / a national or customized industry classification / different source classifications across years]. In the GLD harmonization, the survey coding is mapped to the corresponding international industry classification.

| Year(s) | Classification in survey | ISIC revision mapped to | Level of compatibility |
|---------|---------------------------|-------------------------|------------------------|
| [year]  | [national version / ISIC / unknown] | [ISIC revision] | [4 digits / 2 digits / approximate / correspondence table] |
| [year]  | [national version / ISIC / unknown] | [ISIC revision] | [4 digits / 2 digits / approximate / correspondence table] |
```

Optional follow-up sentence:

```md
[If needed: Detailed industry comparisons should be interpreted with this change in source classification in mind.]
```

## Occupation classification

```md
### Employment: Occupation classification

The harmonized [survey] rounds use [the international classification directly / a national or customized occupation classification / different source classifications across years]. In the GLD harmonization, the survey coding is mapped to the corresponding international occupation classification.

| Year(s) | Classification in survey | ISCO revision mapped to | Level of compatibility |
|---------|---------------------------|-------------------------|------------------------|
| [year]  | [national version / ISCO / unknown] | [ISCO revision] | [4 digits / 2 digits / approximate / correspondence table] |
| [year]  | [national version / ISCO / unknown] | [ISCO revision] | [4 digits / 2 digits / approximate / correspondence table] |
```

Optional follow-up sentence:

```md
[If needed: This matters mainly for detailed occupation comparisons rather than broad major-group analysis.]
```

Typical values for the last column in either table: `4 digits`, `2 digits`,
`correspondence table`, `approximate 2-digit mapping`, `closest defensible level`.
