# Classification reference universes

`isic_codes.txt` and `isco_codes.txt` are the GLD reference universes used by
the ISIC and ISCO checks. They contain `Code`, `Label`, and `Version` columns.

Source: World Bank GLD, `Support/Z - GLD Ecosystem Tools/ISIC ISCO universe
check/utilities`.

Imported on 2026-09-24 with these SHA-256 hashes:

- `isic_codes.txt`: `53b20d0b36f4a142a44c76b1e09b8d6501c85ab937440242e84edd1d64193ebb`
- `isco_codes.txt`: `d80ab84f59b7c2f06a925ec2515fb7fefb234eff6d5bb652f22cd179ec37bc8c`

The runtime reads these bundled files. It does not search a person's machine
or depend on an absolute path.
