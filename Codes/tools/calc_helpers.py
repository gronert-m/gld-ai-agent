"""Read-only helpers for the code of a calculation (run_calculation).

Added (2026-11-14, any calculation in the talk). The child of the
calculation tool calls build() before it arms its guard. So the code of a
calculation reaches the lists of valid codes and the concordance tables with
no file read and no typed yes. The helpers hold codes of a classification,
never a respondent value. The lists come from Codes/tools/resources through
classifications.code_lists and classifications.crosswalk_links, the same
loaders that the isic_version and isco_version cards use.
"""
from __future__ import annotations

import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
HARMONIZATION = HERE.parent / "harmonization"
# A group with fewer rows than this prints inside the "other" line of
# fold_small. It is the small-cell limit of the output check too.
SMALL_CELL = 5
CROSSWALKS = ("isic31_isic4", "nace2_isic4", "isco88_isco08")
NAMES = ("valid_codes", "cut_code", "section_of", "version_fit", "crosswalk",
         "fold_small", "SMALL_CELL")


def build() -> dict:
    """The helper functions by name, for the namespace of a calculation.
    It reads the lists now, before the guard of the child is armed."""
    import pandas as pd
    import classifications
    lists = {kind: classifications.code_lists(kind) for kind in ("isic", "isco")}
    tables = {name: classifications.crosswalk_links(name) for name in CROSSWALKS}
    order = {kind: tuple(sorted(found)) for kind, found in lists.items()}
    sections: dict = {}
    section_rule = None
    try:
        # The section letters and the version order of the isic_version
        # card. The folder is appended, so no module of it takes the place
        # of a module of Codes/tools.
        if str(HARMONIZATION) not in sys.path:
            sys.path.append(str(HARMONIZATION))
        import constructions
        sections = constructions.ISIC_SECTIONS
        section_rule = constructions.isic_section
        order["isic"] = tuple(constructions.schema_catalog.ISIC_VERSIONS)
    except Exception:  # noqa: BLE001 - section_of then says so
        pass

    def versions_of(classification: str) -> dict:
        kind = str(classification).lower()
        if kind not in lists:
            raise KeyError(f"no classification {classification!r}. Use 'isic' "
                           f"or 'isco'")
        return lists[kind]

    def valid_codes(classification: str, version: str, digits=None) -> frozenset:
        """The valid codes of one version. digits None: every code of the
        list, as gld_isic_check.ado reads it (4-digit codes and section
        letters). digits 4, 3 or 2: the valid codes at that level, from the
        4-digit codes of the list. digits "section": the section letters."""
        found = versions_of(classification).get(version)
        if found is None:
            raise KeyError(f"no version {version!r}. The versions are: "
                           + ", ".join(order[str(classification).lower()]))
        if digits is None:
            return frozenset(found)
        if digits == "section":
            return frozenset(code for code in found if code.isalpha())
        if digits not in (2, 3, 4):
            raise ValueError("digits must be None, 4, 3, 2 or 'section'")
        fours = [code for code in found if len(code) == 4 and code.isdigit()]
        if digits == 3:
            # The list writes a division as XX00. That code gives no group
            # when the division has other codes in the list.
            heads = {}
            for code in fours:
                heads[code[:2]] = heads.get(code[:2], 0) + 1
            fours = [code for code in fours
                     if not (code.endswith("00") and heads[code[:2]] > 1)]
        return frozenset(code[:digits] for code in fours)

    def cut_code(values, digits=None, width=None):
        """The codes as text. A number loses its ".0". With width, the code
        gets zeros on the left up to width (a number that lost a leading
        zero). With digits, the code keeps its first digits. A blank stays
        missing."""
        series = values if isinstance(values, pd.Series) else pd.Series(values)

        def text(value):
            if value is None or (isinstance(value, float) and math.isnan(value)):
                return None
            if value is pd.NA:
                return None
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            found = str(value).strip()
            if not found or found.lower() == "nan":
                return None
            if width:
                found = classifications.left_pad(found, int(width))
            return found[:int(digits)] if digits else found

        return series.map(text).astype(object)

    def section_of(codes, version: str = "isic_4"):
        """The ISIC section letter of each code (2 digits or more), from
        its division. Missing when the division has no section."""
        if section_rule is None or version not in sections:
            raise KeyError(f"no section letters for {version!r}. The versions "
                           f"with letters are: {', '.join(sections)}")
        series = cut_code(codes)
        memo: dict = {}

        def letter(code):
            if code is None or len(code) < 2 or not code[:2].isdigit():
                return None
            if code not in memo:
                memo[code] = section_rule(code, version)
            return memo[code]

        return series.map(letter).astype(object)

    def version_fit(codes, classification: str = "isic", digits=None):
        """For each version: the rows with a code, the share of those rows
        whose code is valid, the distinct codes, the distinct valid codes,
        and full_match, the rule of the version card (each distinct code
        is in the list)."""
        series = cut_code(codes).dropna()
        rows = int(len(series))
        distinct = set(series)
        lines = []
        for version in order[str(classification).lower()]:
            valid = valid_codes(classification, version, digits)
            inside = series.isin(valid)
            lines.append({
                "version": version, "rows": rows,
                "share_valid": round(float(inside.mean()) if rows else 0.0, 4),
                "codes": len(distinct),
                "valid_codes": len(distinct & valid),
                "full_match": bool(distinct) and distinct <= valid})
        return pd.DataFrame(lines).set_index("version")

    def crosswalk(table: str) -> dict:
        """The concordance table: {source code: (target codes)}. A source
        code with two or more targets is a split code. The tables are
        isic31_isic4, nace2_isic4 and isco88_isco08."""
        if table not in tables:
            raise KeyError(f"no table {table!r}. The tables are: "
                           + ", ".join(CROSSWALKS))
        return dict(tables[table])

    def fold_small(counts, limit: int = SMALL_CELL):
        """The counts with each group of fewer than limit rows moved into
        one "other" line, which says how many groups it holds. A group of
        one row can point to one person."""
        if not isinstance(counts, pd.Series):
            raise TypeError("fold_small takes a Series of counts, for "
                            "example df['x'].value_counts()")
        small = counts[counts < limit]
        kept = counts[counts >= limit]
        if small.empty:
            return kept
        other = pd.Series([small.sum()],
                          index=[f"other ({len(small)} groups)"])
        return pd.concat([kept, other])

    return {"valid_codes": valid_codes, "cut_code": cut_code,
            "section_of": section_of, "version_fit": version_fit,
            "crosswalk": crosswalk, "fold_small": fold_small,
            "SMALL_CELL": SMALL_CELL}
