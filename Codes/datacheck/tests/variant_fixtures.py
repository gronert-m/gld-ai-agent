"""Small synthetic surveys for the possible-variant tests.

The model is the EPHPM case: one July 2025 survey extract in three files.
One file holds raw category codes, one holds numeric codes with Stata value
labels, and one holds text labels in place of the codes. The data are
invented for these tests. The names, 40 rows and 12 columns are small on
purpose, and nothing here is a measurement of a real survey.

Every Stata file is written with pandas ``to_stata``. A pandas that
supports ``value_labels`` (1.4 and later) writes real Stata value labels.
An older pandas writes the codes only, and VALUE_LABELS_WRITTEN is then
false. The tests hold either way, because the profile reads a .dta with
``convert_categoricals=False`` and sees the codes in both cases. ``write_dta_with_raw_names`` is the one exception. pandas
replaces the characters of the visible byte order mark artifact in a
variable name, so that helper writes with pyreadstat, which keeps the name.

``leak_strings`` lists text that must never reach a report: every category
label and the summary numbers of the two decimal columns.
"""
from __future__ import annotations

import inspect
from pathlib import Path

import pandas as pd

SURVEY = "HND_2025_EPHPM"
MASTER = f"{SURVEY}_V01_M"
HARMONIZED = f"{MASTER}_V01_A_GLD"

RAW_SOURCE = "EPHPM JULIO 2025.csv"
VALUE_LABELLED = "EPHPM JDULIO 2025.dta"
TEXT_LABELLED = "EPHPM JDULIO 2025 ETIQUETAS.dta"

# Whether this pandas writes Stata value labels. See the module docstring.
VALUE_LABELS_WRITTEN = "value_labels" in inspect.signature(pd.DataFrame.to_stata).parameters

CATEGORY_LABELS = {
    "SEXO": {1: "Hombre", 2: "Mujer"},
    "RAMA": {1: "Agricultura", 2: "Industria manufacturera", 3: "Comercio",
             4: "Servicios sociales", 5: "Administracion publica"},
    "ESTADO": {1: "Ocupado", 2: "Desocupado", 3: "Fuera de la fuerza"},
    "DEPTO": {1: "Francisco Morazan", 2: "Cortes", 3: "Atlantida", 4: "Olancho"},
}
VARIABLE_LABELS = {
    "HOGAR": "Numero de hogar", "PERSONA": "Numero de persona",
    "EDAD": "Edad en anos cumplidos", "HORAS": "Horas trabajadas",
    "INGRESO": "Ingreso mensual", "FACTOR": "Factor de expansion",
    "MES": "Mes de la encuesta", "ANIO": "Ano de la encuesta",
    "SEXO": "Sexo", "RAMA": "Rama de actividad", "ESTADO": "Condicion de actividad",
    "DEPTO": "Departamento",
}


def frame() -> pd.DataFrame:
    """The raw codes: 10 households of 4 persons, 8 numeric columns and 4
    category columns. Every category code appears at least once."""
    rows = []
    for hogar in range(1, 11):
        for persona in range(1, 5):
            rows.append({
                "HOGAR": hogar,
                "PERSONA": persona,
                "EDAD": 15 + (hogar * 7 + persona * 11) % 60,
                "HORAS": (hogar * 3 + persona * 5) % 48,
                "INGRESO": 1234.56 + ((hogar * 37 + persona * 13) % 400) * 2.25,
                "FACTOR": 120.75 + (hogar % 5) * 3.5,
                "MES": 7,
                "ANIO": 2025,
                "SEXO": 1 + (hogar + persona) % 2,
                "RAMA": 1 + (hogar * persona) % 5,
                "ESTADO": 1 + (hogar + 2 * persona) % 3,
                "DEPTO": 1 + hogar % 4,
            })
    return pd.DataFrame(rows)


def as_text_labels(data: pd.DataFrame) -> pd.DataFrame:
    """The same records with each category code replaced by its label."""
    out = data.copy()
    for column, labels in CATEGORY_LABELS.items():
        out[column] = out[column].map(labels)
    return out


def split_household(data: pd.DataFrame) -> pd.DataFrame:
    """The identifier discrepancy: two persons of household 10 carry a new
    household number, so HOGAR has one more distinct value."""
    out = data.copy()
    moved = (out["HOGAR"] == 10) & (out["PERSONA"] >= 3)
    out.loc[moved, "HOGAR"] = 11
    return out


def other_numbers(data: pd.DataFrame) -> pd.DataFrame:
    """The same names and dimensions with materially different numbers."""
    out = data.copy()
    for column in ("HOGAR", "PERSONA", "EDAD", "HORAS", "INGRESO", "FACTOR", "MES", "ANIO"):
        out[column] = out[column] * 3 + 17
    return out


def unrelated(data: pd.DataFrame) -> pd.DataFrame:
    """Another dataset with the same dimensions and other variable names."""
    out = other_numbers(data)
    out.columns = [f"V{index:02d}" for index in range(1, len(out.columns) + 1)]
    return out


def lower_names(data: pd.DataFrame) -> pd.DataFrame:
    out = data.copy()
    out.columns = [str(name).lower() for name in out.columns]
    return out


def write_csv(data: pd.DataFrame, path: Path) -> Path:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(path, index=False)
    return Path(path)


def write_dta(data: pd.DataFrame, path: Path, *, value_labels: bool = False) -> Path:
    """A .dta written by pandas, with variable labels, and with Stata value
    labels on the category columns when ``value_labels`` is true."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    by_key = {str(name).casefold(): str(name) for name in data.columns}
    variable_labels = {by_key[key.casefold()]: text for key, text in VARIABLE_LABELS.items()
                       if key.casefold() in by_key}
    options = {"write_index": False, "variable_labels": variable_labels, "version": 118}
    if value_labels and VALUE_LABELS_WRITTEN:
        options["value_labels"] = {by_key[key.casefold()]: labels
                                   for key, labels in CATEGORY_LABELS.items()
                                   if key.casefold() in by_key
                                   and pd.api.types.is_integer_dtype(data[by_key[key.casefold()]])}
    data.to_stata(path, **options)
    return Path(path)


def write_dta_with_raw_names(data: pd.DataFrame, path: Path) -> Path:
    """A .dta whose variable names are kept exactly as given.

    pandas turns the byte order mark artifact into underscores, so this one
    writer uses pyreadstat.
    """
    import pyreadstat  # noqa: PLC0415

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(data, str(path))
    return Path(path)


def build_survey(root: Path) -> dict[str, Path]:
    """An empty survey in the GLD shape. Returns its folders by role."""
    survey = Path(root) / SURVEY
    master = survey / MASTER
    folders = {
        "survey": survey,
        "master": master,
        "original": master / "Data" / "Original",
        "stata": master / "Data" / "Stata",
        "archive": master / "Data" / "Archive",
        "harmonized": survey / HARMONIZED,
        "metadata": survey / HARMONIZED / "Work" / "harmonization-readiness" / "metadata",
    }
    for role in ("original", "stata", "harmonized"):
        folders[role].mkdir(parents=True, exist_ok=True)
    return folders


def build_ephpm_case(root: Path) -> dict[str, Path]:
    """The definition-of-done case: a raw-code CSV in Data/Original, and two
    differently encoded .dta of the same dimensions in Data/Stata. The
    value-labelled file carries the HOGAR discrepancy."""
    folders = build_survey(root)
    data = frame()
    write_csv(data, folders["original"] / RAW_SOURCE)
    write_dta(split_household(data), folders["stata"] / VALUE_LABELLED, value_labels=True)
    write_dta(as_text_labels(data), folders["stata"] / TEXT_LABELLED)
    return folders


def leak_strings() -> list[str]:
    """Text that shows a data value if it appears in a report."""
    data = frame()
    out = [label for labels in CATEGORY_LABELS.values() for label in labels.values()]
    for column in ("INGRESO", "FACTOR"):
        series = data[column]
        for value in (series.mean(), series.median(), series.min(), series.max()):
            out += [repr(float(value)), f"{float(value):.2f}", f"{float(value):,.2f}"]
    return sorted(set(out))
