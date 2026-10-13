# References — ISIC industry

Canonical sources for ISIC version identification and helper-file matching. Prefer linking over restating.

## ISIC/ISCO universe tool (master helper files: `isic_codes.txt`, `isco_codes.txt`)

The shared ISIC universe (`Code`, `Label`, `Version`) lives in the GLD ecosystem tools:

- https://github.com/worldbank/gld/tree/main/Support/Z%20-%20GLD%20Ecosystem%20Tools/ISIC%20ISCO%20universe%20check

Do NOT hardcode a local absolute path to `isic_codes.txt`. Discover the file in your local checkout:

```bash
find / -name 'isic_codes.txt' 2>/dev/null        # locate the helper file
# or, if you know the GLD root:
rg --files -g 'isic_codes.txt' "$GLD_ROOT/.."
```

Confirm it exists before matching:

```bash
test -f "$ISIC_HELPER" && echo "found: $ISIC_HELPER" || echo "MISSING — fetch from the universe tool above"
```

## GLD Manual

- GLD data dictionary: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/GLD%20data%20dictionary.md
