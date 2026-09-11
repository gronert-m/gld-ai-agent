# Label proposals from the survey documents

A model read the survey's own documents and proposed labels for the variables no exact source explains. Every line here is an inference, not a fact: check it against the document it cites.

- Dataset: `IND_2023_PLFS_V01_M\Data\Stata\perrv.dta`
- Status: `proposals_written`
- Unresolved variables asked about: 15
- Proposals marked sure: 13 (written to `apply_labels_FROM_DOCS_PROPOSED.do`)
- Proposals marked unsure: 0 (listed below only; they need a person)

## Sure

| Variable | Label | Value labels | Evidence |
|---|---|---|---|
| `b6q6_act2_3pt1_perrv` |  | 0=0 hours, 1=1 hour, 2=2 hours, 3=3 hours, 4=4 hours, 5=5 hours, 6=6 hours, 7=7 hours, 8=8 hours, 9=9 hours, 10=10 hours | Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours actuallly worked for activity 2 on 7 th day.” |
| `b6q8_3pt1_perrv` |  | 0=0 hours, 1=1 hour, 2=2 hours, 3=3 hours, 4=4 hours, 5=5 hours | Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours available for aditional worked on 7th day.” |
| `b6q6_act2_3pt2_perrv` |  | 0=0 hours, 1=1 hour, 2=2 hours, 3=3 hours, 4=4 hours, 5=5 hours, 6=6 hours, 7=7 hours, 8=8 hours, 9=9 hours, 10=10 hours | Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours actuallly worked for activity 2 on 6 th day.” |
| `b6q8_3pt2_perrv` |  | 0=0 hours, 1=1 hour, 2=2 hours, 3=3 hours, 4=4 hours, 5=5 hours, 6=6 hours | Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours available for aditional worked on 6th day.” |
| `b6q6_act2_3pt3_perrv` |  | 0=0 hours, 1=1 hour, 2=2 hours, 3=3 hours, 4=4 hours, 5=5 hours, 6=6 hours, 7=7 hours, 8=8 hours, 9=9 hours, 10=10 hours | Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours actuallly worked for activity 2 on 5 th day.” |
| `b6q8_3pt3_perrv` |  | 0=0 hours, 1=1 hour, 2=2 hours, 3=3 hours, 4=4 hours, 5=5 hours, 6=6 hours | Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours available for aditional worked on 5th day.” |
| `b6q6_act2_3pt4_perrv` |  | 0=0 hours, 1=1 hour, 2=2 hours, 3=3 hours, 4=4 hours, 5=5 hours, 6=6 hours, 7=7 hours, 8=8 hours, 9=9 hours, 10=10 hours | Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours actuallly worked for activity 2 on 4th day.” |
| `b6q8_3pt4_perrv` |  | 0=0 hours, 1=1 hour, 2=2 hours, 3=3 hours, 4=4 hours, 5=5 hours, 7=7 hours | Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours available for aditional worked on 4th day.” |
| `b6q6_act2_3pt5_perrv` |  | 0=0 hours, 1=1 hour, 2=2 hours, 3=3 hours, 4=4 hours, 5=5 hours, 6=6 hours, 7=7 hours, 8=8 hours, 9=9 hours | Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours actuallly worked for activity 2 on 3rd day.” |
| `b6q8_3pt5_perrv` |  | 0=0 hours, 1=1 hour, 2=2 hours, 3=3 hours, 4=4 hours, 5=5 hours, 6=6 hours | Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours available for aditional worked on 3rd day.” |
| `b6q6_act2_3pt6_perrv` |  | 0=0 hours, 1=1 hour, 2=2 hours, 3=3 hours, 4=4 hours, 5=5 hours, 6=6 hours, 7=7 hours, 8=8 hours, 9=9 hours, 10=10 hours | Data_LayoutPLFS_2023-24.xlsx, Data Layout: “hours actuallly worked for activity 2 on 2nd day.” |
| `b6q8_3pt6_perrv` |  | 0=0 hours, 1=1 hour, 2=2 hours, 3=3 hours, 4=4 hours, 5=5 hours, 7=7 hours | Data_LayoutPLFS_2023-24.xlsx, Data Layout: Block 6 item 8/3.6 records hours available for additional work on the 2nd day |
| `no_qtr_perrv` |  | 1=1 contributing quarter, 2=2 contributing quarters, 3=3 contributing quarters, 4=4 contributing quarters | Data_LayoutPLFS_2023-24.xlsx, Data Layout: “Count of contributing State x Sector x Stratum x SubStratum in 4 Quarters,”  |

## Documents the model was shown

- `IND_2023_PLFS_V01_M\Doc\Questionnaires\Data_LayoutPLFS_2023-24.xlsx`: 25000 characters
- `IND_2023_PLFS_V01_M_V01_A_GLD\Doc\Questionnaires\Data_LayoutPLFS_2023-24.xlsx`: 25000 characters
- `IND_2023_PLFS_V01_M\Doc\Technical\2_1 Instruction manual PLFS Vol I.pdf`: 25000 characters (first 40 of 135 pages)
- `IND_2023_PLFS_V01_M\Doc\Technical\2_2 Instruction Manual PLFS Vol-II.pdf`: 5000 characters

## Documents skipped

- `IND_2023_PLFS_V01_M_V01_A_GLD\Doc\Technical\2_1 Instruction manual PLFS Vol I.pdf`: budget reached
- `IND_2023_PLFS_V01_M_V01_A_GLD\Doc\Technical\2_2 Instruction Manual PLFS Vol-II.pdf`: budget reached
