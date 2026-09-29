# Notebook review

Open `notebooks/review_variables.ipynb` in VS Code or Jupyter after running `sample` or `full`. It reads the current corpus when available, otherwise the sample corpus.

Set the variable and optional country, year, and survey filters in the notebook. Country, year, and survey accept a single value, a list (for example `['BRA', 'COL']` or `[2020, 2022]`), or `None` for no filter.

`HARMONIZATION_VERSION` accepts `"latest"` (the highest numeric V version for each country/year/survey/study version), `"all"`, or a specific version such as `"V02"`. The notebook calls `core/corpus_query.py` to search the JSONL corpus and displays a table plus each matching Stata block.

It is a read-only review tool: it does not run the pipeline, change the corpus, or edit source `.do` files. For command-line use, `scripts/query_corpus.py` provides the search tool.
