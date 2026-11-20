# GLD AI Architecture Diagram

This page shows how the GLD team turns the raw files of one household survey into harmonized GLD data with AI agents. AI agents propose each piece of work, deterministic code checks it, and a person decides. The survey name `XXX_2024_LFS` and all numbers on this page are invented examples.

The full page, with its colours and arrows, is in [gld-ai-architecture-diagram.html](gld-ai-architecture-diagram.html). Download it and open it in a browser. The same page is also an image: [gld-ai-architecture-diagram.png](gld-ai-architecture-diagram.png).

```mermaid
flowchart TD
  classDef model fill:#ede4ff,stroke:#6b46c1,color:#1a1a1a
  classDef person fill:#dcebff,stroke:#2b6cb0,color:#1a1a1a
  classDef code fill:#e3f4e8,stroke:#2f855a,color:#1a1a1a
  classDef ext fill:#eeeeee,stroke:#666666,color:#1a1a1a
  classDef stop fill:#fdeedd,stroke:#c0262d,color:#1a1a1a

  NSO["National statistics office (NSO)<br/>sends the files by email"]
  NSO2["National statistics office (NSO)<br/>sends the files to the World Bank country office"]
  WBC(["World Bank country staff<br/>passes the files on to the GLD team"])
  WEB["NSO website<br/>the GLD team member downloads the files"]
  TM(["GLD team member<br/>gets the microdata, questionnaire,<br/>codebook and official reports"])
  FOLD["GLD folder of the survey<br/>Data/Original, Data/Stata<br/>Doc/Questionnaires, Doc/Technical"]
  GW["World Bank AI gateway<br/>all AI requests go through it"]

  NSO --> TM
  NSO2 --> WBC --> TM
  WEB --> TM
  TM -->|"sorts the files"| FOLD
  FOLD -->|"runs harmonization-prep"| GW

  subgraph PREP["Harmonization prep"]
    subgraph DOC["Doc prep"]
      D1["1. Classify each document<br/>AI agent"]
      D2["2. Check each document<br/>AI agent and code"]
      D3(["3. File each document and log it<br/>person approves"])
      D4["4. Ask the doc prep agent<br/>AI agent, person asks"]
      D1 --> D2 --> D3 --> D4
    end
    subgraph DATA["Data prep"]
      A1["1. Check the data files<br/>code and AI agent"]
      A2(["2. Convert and archive<br/>person approves"])
      A3["3. Label the variables<br/>AI agent, person approves"]
      A4["4. Find the keys and plan the joins<br/>AI agent and code"]
      A5["5. Build one dataset, assembled.dta<br/>Stata, person approves"]
      A6["6. Create a data dictionary<br/>code"]
      A7["7. Ask the data prep agent<br/>AI agent, person asks"]
      A1 --> A2 --> A3 --> A4 --> A5 --> A6 --> A7
    end
  end

  GW --> D1
  GW --> A1
  MISS["Get the missing documents<br/>email the NSO, or search ILOSTAT or IHSN"]
  REV["Get revised data<br/>email the NSO or the World Bank contact"]
  D4 -->|"pending issues: not approved"| MISS
  A7 -->|"pending issues: not approved"| REV
  MISS -.->|"add the files and run harmonization-prep again"| FOLD
  REV -.->|"add the files and run harmonization-prep again"| FOLD

  subgraph HARM["Harmonization agents"]
    H1["1. Find agent, one for each section<br/>packet of questions and raw variables"]
    H2["2. Fill agent<br/>proposal for each GLD variable"]
    H3["3. Second look agent<br/>checks a variable with no source or an odd result"]
    H4["4. The Stata code for the variable<br/>code"]
    H5(["5. The variable card<br/>person approves or probes"])
    H6(["6. Review the variable list<br/>person reviews"])
    H7["7. The do-file<br/>compiled for all variables, tested in Stata"]
    H1 --> H2 --> H3 --> H4 --> H5 --> H6 --> H7
    H6 -.->|"skipped or missed variable"| H5
  end

  D4 -->|"approved"| H1
  A7 -->|"approved"| H1

  class D1,D4,A3,A7,H1,H2,H3 model
  class D2,A1,A4 model
  class A5,A6,H4,H7 code
  class TM,WBC,D3,A2,H5,H6 person
  class NSO,NSO2,WEB,FOLD,GW ext
  class MISS,REV stop
```

Purple boxes call an AI agent, green boxes are deterministic code, blue boxes with round ends are a person, and grey boxes are sources, folders and the gateway. Orange boxes are the steps after a check that does not pass.

## 1. Get the files

The files come by one of three routes. The national statistics office (NSO) sends them by email to the GLD team. Or the NSO sends them to the World Bank country office, and a World Bank country staff member passes them on to the GLD team. Or the GLD team member downloads them from the NSO website. The files are the microdata, the questionnaire, the codebook or data dictionary, and the official reports.

## 2. Sort the files into the GLD folder

The GLD team member sorts the files into the GLD folder of the survey.

```
XXX_2024_LFS/
└─ XXX_2024_LFS_V01_M/
   ├─ Data/
   │  ├─ Original/        the files as received from the NSO
   │  └─ Stata/           the .dta files
   └─ Doc/
      ├─ Questionnaires/  the questionnaires
      └─ Technical/       the codebook and the reports
```

## 3. Harmonization prep

The GLD team member runs `harmonization-prep` on the folder. The program first signs in to the World Bank AI gateway. All AI requests go through this gateway. A step that costs money starts only after the person types yes.

Harmonization prep is one step with two parts, doc prep and data prep. It checks that the data from the NSO is correct, has no hidden problems and has all its documents, before the harmonization starts.

```
PS C:\Users\gld> harmonization-prep "XXX_2024_LFS"

GLD PREP - XXX_2024_LFS
SIGN-IN     Desktop
DOC PREP    stage 1 of 2
DOCUMENTS   6 documents to classify
```

### Doc prep

| Step | Who | What happens |
|---|---|---|
| 1. Classify each document | AI agent | The agent tells if a document is a questionnaire, a codebook, a report or another type. It uses the list of types in the document schema file, and the tool renames the document. |
| 2. Check each document | AI agent, deterministic code | The tool checks that the document is readable and that it matches the country and the year of the survey. It flags each problem to the person. |
| 3. File each document and log it | Person approves | The tool proposes the correct folder for each document. The person approves each move. The tool logs each tool use, each move and each rename. |
| 4. Ask the doc prep agent | AI agent, person asks | The GLD team member can open the doc prep agent and ask questions about the documents, for example why a document got its type. The agent answers. It can also rename or move a document, but only after the person types yes. |

If there are pending issues, doc prep is not approved. The GLD team member then gets the missing documents: an email to the NSO, or a search for the documents in other sources, such as ILOSTAT or IHSN. Then the person adds the new documents and runs `harmonization-prep` again.

### Data prep

| Step | Who | What happens |
|---|---|---|
| 1. Check the data files | Deterministic code, AI agent | The tool checks that each file is readable and not corrupt. It finds exact copies and compares two formats of one file, such as a .sav and a .dta. If the two formats differ, for example a column is text in one and a number in the other, an agent says if the difference matters. |
| 2. Convert and archive | Person approves | The person decides which files to convert to Stata and which copies go to the Archive folder. |
| 3. Label the variables | AI agent, person approves | Some raw variables have only a code name, such as s3q12, and no label. An agent finds the question in the questionnaire and writes the label, such as "Hours worked last week". The person accepts or rejects each label. |
| 4. Find the keys and plan the joins | AI agent, deterministic code | Agents tell what each dataset holds, find its key and propose the joins. The code measures each key and flags duplicate cases. |
| 5. Build one dataset | Deterministic code, person approves | Stata joins the files into assembled.dta. The person chooses which rows to keep after each join, and the tool gives the verdict READY or NOT READY. |
| 6. Create a data dictionary | Deterministic code | Python makes a data dictionary of assembled.dta. It lists each variable with its label, its number of unique values and its number of records. For each categorical variable, it also lists each value with its label. During the harmonization, the agents read this dictionary first and query the microdata only after it. |
| 7. Ask the data prep agent | AI agent, person asks | The GLD team member can open the data prep agent and ask questions about the data files, for example why two files join on a key. The agent can run calculations on the data. It can also rename or move a file, but only after the person types yes. |

If there are pending issues, data prep is not approved. The GLD team member then writes an email back to the NSO or to the World Bank contact to get revised data, adds it, and runs `harmonization-prep` again.

## 4. Harmonization agents

If doc prep and data prep are approved, the GLD team member runs the harmonization program in PowerShell. The program prints the plan and builds the Stata harmonization code for each variable.

```
PS C:\Users\gld> harmonization "XXX_2024_LFS"

GLD HARMONIZATION - XXX_2024_LFS
SIGN-IN     Desktop
PLAN        [the plan of this run, then the question]
            Type yes to start the run:
```

Harmonization builds each GLD variable from assembled.dta, in three steps. The find agent collects the survey questions and the raw variables into a packet. The fill agent uses the packet to write a proposal for each variable, and the code runs the proposal on the data and checks the result. The GLD team member approves each variable on its card, and the tool then writes the do-file.

| Step | Who | What happens |
|---|---|---|
| 1. Find agent, one for each section | AI agent, deterministic code | Each section of the GLD template, such as education or labor, has its own find agent. The agent reads the data dictionary, the questionnaire and the codebook. It finds the survey questions and shortlists the raw variables that are relevant to each GLD variable, up to 25, best first. It puts them in a packet for each variable, with the page of each question. The code checks that each variable and each page exists. |
| 2. Fill agent | AI agent, deterministic code | The fill agent receives the packet of the find agent as its reference. It writes a proposal for each GLD variable. The proposal says which raw variables to use and how their codes become GLD codes. The code runs the proposal on the data and checks the result. |
| 3. Second look agent | AI agent | If a GLD variable has no source, or its result looks wrong, the second look agent checks it again. It looks at other raw variables, because the find agent can miss a variable. It keeps or changes the proposal. |
| 4. The Stata code for the variable | Deterministic code | The code turns the proposal into a block of Stata code for that variable and saves it. No AI agent writes the Stata code. The key c on the variable card shows this block. |
| 5. The variable card | Deterministic code, person approves | The variable card is generated for human review. The card has a pre-defined format: WHAT the variable is, its SOURCE, the LOGIC, the NUMBERS, and a comparison with WDI and ILOSTAT figures. Every number on the card comes from the code. The GLD team member then approves the card, or probes it and changes it with the card agent (the key s). |
| 6. Review the variable list | Person reviews | After the cards, the GLD team member sees the list of all variables with the state of each card: approved, skipped or still open. The person can open any variable from the list, also with the key r on a card. The person goes back to step 5 for each variable that was skipped or missed. |
| 7. The do-file | Deterministic code | A do-file is compiled for all variables, following the GLD template. Stata runs it as a test, and the code compares the results with the approved cards. If they match, the adapter tool saves the do-file in the Programs folder. |

An example of a variable card:

```
GLD HARMONIZATION - XXX_2024_LFS

Geography (GEO) 2/2 - urban

  WHAT       Binary - Individual in urban area (GLD: 0 Rural, 1 Urban)
  ------------------------------------------------------------------
  SOURCE     source variable kind            question          page
             Urban_Rural     raw answer      -                 -
  ------------------------------------------------------------------
  LOGIC      recode Urban_Rural to urban
             1 "Urban"   -> 1 (Urban)
             2 "Rural"   -> 0 (Rural)
  ------------------------------------------------------------------
  NUMBERS    universe       everyone
             people asked   1,240
             0 Rural          712   57.4%
             1 Urban          528   42.6%
             Blank              0    0.0%
  ------------------------------------------------------------------
  ok    Ready for your decision

  [a] approve   [s] spawn agent (billable)   [k] skip   [m] set to missing
  [c] show the harmonization code   [r] review the cards
  urban >
```

An example of the variable list:

```
  The cards of this run (10):
     1 countrycode   approved
     2 survname      approved
     3 year          approved
     4 hhid          approved
     5 pid           approved
     6 weight        approved
     7 psu           set to missing
     8 strata        skipped
     9 subnatid1     approved
    10 urban         this card, no decision
  Type a name or a number to open an earlier card, or press Enter to go back to urban: 8
```
