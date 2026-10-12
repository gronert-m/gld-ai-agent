import sys
from pathlib import Path

import pandas as pd


def read_csv_flexible(path: Path) -> pd.DataFrame:
    try:
        return pd.read_csv(path, encoding="utf-8")
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="latin-1")


def main() -> int:
    if len(sys.argv) not in (3, 4):
        print("Usage: python3 csv_to_xlsx.py input.csv output.xlsx [sheet_name]")
        return 1

    csv_path = Path(sys.argv[1])
    xlsx_path = Path(sys.argv[2])
    sheet_name = sys.argv[3] if len(sys.argv) == 4 else "sheet1"

    df = read_csv_flexible(csv_path)
    xlsx_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
