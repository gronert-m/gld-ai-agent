# Weights Data Flow

The weights subskill runs after the survey data have already been loaded and, if
needed, appended or merged by the upstream process.

## Why the Script Uses CSV

`scripts/weight_population_check.py` receives a CSV extract, not the original
survey files. The extract is a small deterministic handoff from the loaded data.
It avoids making the check script responsible for opening Stata, SPSS, R, CSV, or
multi-file survey structures.

Recommended location:

```text
<...>_GLD/Work/2 - Identification/weights/intermediate/
  weights_check_input.csv
```

## Steps

1. Load and assemble the survey data using the accepted upstream process.
2. Use metadata and documentation to identify candidate weight variables.
3. Export a CSV extract with candidate weights plus any period and numeric
   universe columns needed for reproducible grouping/restriction.
4. Run `weight_population_check.py` on that extract.
5. Use the JSON output to fill the short weights report.

## Weight Spec Syntax

Each `--weight-spec` tells the script how one raw survey variable should be
tested:

```text
raw_variable:target:scale_divisor[:logic]
```

- `raw_variable`: column name in `weights_check_input.csv`.
- `target`: GLD variable being tested: `weight`, `weight_q`, or `weight_m`.
- `scale_divisor`: number to divide the raw value by before summing.
- `logic`: optional report category: `direct`, `documentation`, or `deduced`.

Use `scale_divisor = 1` when the source weight maps as-is. Use another divisor
only when documentation explicitly defines that transformation. Stacking four
quarters does not by itself justify dividing by four.

Examples:

```text
wgt:weight:1:direct
wgt_q:weight_q:1:direct
```

Use `--period-column` for separate period sums, universe options for documented
numeric restrictions, and `--weight-purpose` to suppress inapplicable WDI
comparisons for panel, gross-flow, longitudinal, or unclear weights.

