 I would not encode module, month, population, and assembly role in one 20-character classification. I would use a     │
│ normalized schema with separate fields.                                                                               │
│                                                                                                                       │
│ 1. Survey-level schema                                                                                                │
│                                                                                                                       │
│                                                                                                                       │
│  survey:                                                                                                              │
│    id: COL_2025_GEIH                                                                                                  │
│    country: COL                                                                                                       │
│    year: 2025                                                                                                         │
│    survey_name: GEIH                                                                                                  │
│    source_format: stata                                                                                               │
│    periodicity: monthly                                                                                               │
│    person_id_candidates:                                                                                              │
│      - DIRECTORIO                                                                                                     │
│      - SECUENCIA_P                                                                                                    │
│      - HOGAR                                                                                                          │
│      - ORDEN                                                                                                          │
│    household_id_candidates:                                                                                           │
│      - DIRECTORIO                                                                                                     │
│      - SECUENCIA_P                                                                                                    │
│      - HOGAR                                                                                                          │
│    period_columns:                                                                                                    │
│      - PERIODO                                                                                                        │
│      - MES                                                                                                            │
│                                                                                                                       │
│                                                                                                                       │
│ These are candidate keys until uniqueness and missingness are measured.                                               │
│                                                                                                                       │
│ 2. Logical module table                                                                                               │
│                                                                                                                       │
│ One row represents a logical dataset series, rather than creating a separate definition for every month.              │
│                                                                                                                       │
│                                                                                                                       │
│  module_id           Short label   Grain         Population             Main concepts         Monthly                 │
│  ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────  │
│  demog_educ          demog & educ  Person        All persons            age, sex,             Yes                     │
│                                                                         relationship,                                 │
│                                                                         education, health                             │
│                                                                         insurance                                     │
│  housing             housing       Household     All households         household size,       Yes                     │
│                                                                         dwelling and housing                          │
│                                                                         conditions                                    │
│  labor_force         labor         Person        Working-age            labor-force status,   Yes                     │
│                                                  population             employment,                                   │
│                                                                         unemployment                                  │
│  migration           migration     Person        All persons            migration status,     Yes                     │
│                                                                         origin and duration                           │
│  non_employed        non-employed  Person        Non-employed persons   unemployment, job     Yes                     │
│                                                                         search and                                    │
│                                                                         inactivity                                    │
│  employed            employed      Person        Employed persons       occupation,           Yes                     │
│                                                                         industry, wages,                              │
│                                                                         hours and employment                          │
│                                                                         conditions                                    │
│  other_work          other-work    Person        Working-age            secondary and other   Yes                     │
│                                                  population             forms of work                                 │
│  other_income        income        Person        Working-age            non-labor income,     Yes                     │
│                                                  population             transfers and taxes                           │
│  department_weights  weights       Person-month  Survey respondents     departmental          No—annual auxiliary     │
│                                                                         expansion weight      table                   │
│                                                                                                                       │
│                                                                                                                       │
│ 3. Physical-file table                                                                                                │
│                                                                                                                       │
│ Then record each actual .dta separately:                                                                              │
│                                                                                                                       │
│                                                                                                                       │
│  files:                                                                                                               │
│    - file_id: demog_educ_2025_01                                                                                      │
│      module_id: demog_educ                                                                                            │
│      path: "Enero/DTA/Características generales, seguridad social en salud y educación.DTA"                           │
│      format: stata                                                                                                    │
│      extension: .DTA                                                                                                  │
│                                                                                                                       │
│      period:                                                                                                          │
│        year: 2025                                                                                                     │
│        month: 1                                                                                                       │
│        month_column: MES                                                                                              │
│        period_column: PERIODO                                                                                         │
│                                                                                                                       │
│      grain: person                                                                                                    │
│      candidate_key:                                                                                                   │
│        - DIRECTORIO                                                                                                   │
│        - SECUENCIA_P                                                                                                  │
│        - HOGAR                                                                                                        │
│        - ORDEN                                                                                                        │
│                                                                                                                       │
│      classification:                                                                                                  │
│        content: "demog & educ"                                                                                        │
│        relevance: relevant                                                                                            │
│        assembly_role: append                                                                                          │
│        append_group: demog_educ_monthly                                                                               │
│                                                                                                                       │
│                                                                                                                       │
│ February would use the same module definition but change month to 2; this continues through December.                 │
│                                                                                                                       │
│ An employed-person file could be represented as:                                                                      │
│                                                                                                                       │
│                                                                                                                       │
│    - file_id: employed_2025_01                                                                                        │
│      module_id: employed                                                                                              │
│      path: "Enero/DTA/Ocupados.DTA"                                                                                   │
│      format: stata                                                                                                    │
│                                                                                                                       │
│      period:                                                                                                          │
│        year: 2025                                                                                                     │
│        month: 1                                                                                                       │
│        month_column: MES                                                                                              │
│                                                                                                                       │
│      grain: person                                                                                                    │
│      population: employed                                                                                             │
│      candidate_key:                                                                                                   │
│        - DIRECTORIO                                                                                                   │
│        - SECUENCIA_P                                                                                                  │
│        - HOGAR                                                                                                        │
│        - ORDEN                                                                                                        │
│                                                                                                                       │
│      classification:                                                                                                  │
│        content: employed                                                                                              │
│        relevance: relevant                                                                                            │
│        assembly_role: append                                                                                          │
│        append_group: employed_monthly                                                                                 │
│                                                                                                                       │
│                                                                                                                       │
│ The weight table would be different:                                                                                  │
│                                                                                                                       │
│                                                                                                                       │
│    - file_id: department_weights_2025                                                                                 │
│      module_id: department_weights                                                                                    │
│      path: "Factor_expansion_departamental/DTA/TOTAL_25.DTA"                                                          │
│      format: stata                                                                                                    │
│                                                                                                                       │
│      period:                                                                                                          │
│        year: 2025                                                                                                     │
│        frequency: monthly                                                                                             │
│        month_column: MES                                                                                              │
│                                                                                                                       │
│      grain: person_month                                                                                              │
│      candidate_key:                                                                                                   │
│        - DIRECTORIO                                                                                                   │
│        - SECUENCIA_P                                                                                                  │
│        - ORDEN                                                                                                        │
│        - MES                                                                                                          │
│                                                                                                                       │
│      concepts:                                                                                                        │
│        - departmental expansion weight                                                                                │
│        - department                                                                                                   │
│                                                                                                                       │
│      classification:                                                                                                  │
│        content: weights                                                                                               │
│        relevance: relevant                                                                                            │
│        assembly_role: merge                                                                                           │
│                                                                                                                       │
│                                                                                                                       │
│ 4. Assembly schema                                                                                                    │
│                                                                                                                       │
│ I would explicitly define the assembly separately from classification:                                                │
│                                                                                                                       │
│                                                                                                                       │
│  assembly:                                                                                                            │
│    append_groups:                                                                                                     │
│      - demog_educ_monthly                                                                                             │
│      - housing_monthly                                                                                                │
│      - labor_force_monthly                                                                                            │
│      - migration_monthly                                                                                              │
│      - non_employed_monthly                                                                                           │
│      - employed_monthly                                                                                               │
│      - other_work_monthly                                                                                             │
│      - other_income_monthly                                                                                           │
│                                                                                                                       │
│    operations:                                                                                                        │
│      - append: demog_educ_monthly                                                                                     │
│        output: demog_educ_annual                                                                                      │
│                                                                                                                       │
│      - append: housing_monthly                                                                                        │
│        output: housing_annual                                                                                         │
│                                                                                                                       │
│      - append: labor_force_monthly                                                                                    │
│        output: labor_force_annual                                                                                     │
│                                                                                                                       │
│      # Remaining monthly module appends follow the same pattern.                                                      │
│                                                                                                                       │
│      - merge:                                                                                                         │
│          left: demog_educ_annual                                                                                      │
│          right: housing_annual                                                                                        │
│          candidate_key:                                                                                               │
│            - DIRECTORIO                                                                                               │
│            - SECUENCIA_P                                                                                              │
│            - HOGAR                                                                                                    │
│            - MES                                                                                                      │
│          expected_cardinality: many_to_one                                                                            │
│                                                                                                                       │
│      - merge:                                                                                                         │
│          left: person_annual                                                                                          │
│          right: employed_annual                                                                                       │
│          candidate_key:                                                                                               │
│            - DIRECTORIO                                                                                               │
│            - SECUENCIA_P                                                                                              │
│            - HOGAR                                                                                                    │
│            - ORDEN                                                                                                    │
│            - MES                                                                                                      │
│          expected_cardinality: one_to_one_or_unmatched                                                                │
│                                                                                                                       │
│      - merge:                                                                                                         │
│          left: person_annual                                                                                          │
│          right: department_weights_2025                                                                               │
│          candidate_key:                                                                                               │
│            - DIRECTORIO                                                                                               │
│            - SECUENCIA_P                                                                                              │
│            - ORDEN                                                                                                    │
│            - MES                                                                                                      │
│          expected_cardinality: one_to_one                                                                             │
│                                                                                                                       │
│                                                                                                                       │
│ The cardinalities above are expectations only and must be measured before implementation.                             │
│                                                                                                                       │
│ Recommended principle                                                                                                 │
│                                                                                                                       │
│ Keep these dimensions independent:                                                                                    │
│                                                                                                                       │
│  • Format: Stata .dta                                                                                                 │
│  • Content/module: labor, education, migration, housing, etc.                                                         │
│  • Period: year and month                                                                                             │
│  • Grain: household, person, person-month                                                                             │
│  • Population: all persons, employed, non-employed                                                                    │
│  • Relevance: relevant or excluded                                                                                    │
│  • Assembly role: append, merge, master, or excluded                                                                  │
│  • Key: measured identifier columns                                                                                   │
│                                                                                                                       │
│ This makes the Colombia structure much clearer than trying to put everything into strings such as labor january-only.
