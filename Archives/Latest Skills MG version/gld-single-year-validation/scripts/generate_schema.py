from __future__ import annotations

import argparse
import urllib.request
from pathlib import Path

from gld_validation.schema import schema_from_template, write_json_yaml_like


DEFAULT_TEMPLATE_URL = "https://raw.githubusercontent.com/worldbank/gld/refs/heads/main/Support/C%20-%20Templates/GLD_Harmonization_Template.do"
DEFAULT_DICTIONARY_URL = "https://github.com/worldbank/gld/raw/refs/heads/main/Support/A%20-%20Guides%20and%20Documentation/GLD_Dictionary_v01.xlsx"


def read_text_source(path_or_url: str) -> str:
    if path_or_url.startswith("http://") or path_or_url.startswith("https://"):
        with urllib.request.urlopen(path_or_url, timeout=60) as response:
            return response.read().decode("utf-8")
    return Path(path_or_url).read_text(encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a draft GLD variable inventory from the harmonization template.")
    parser.add_argument("--template", default=DEFAULT_TEMPLATE_URL, help="Local path or URL for GLD_Harmonization_Template.do.")
    parser.add_argument("--dictionary", default=DEFAULT_DICTIONARY_URL, help="Reserved for GLD_Dictionary_v01.xlsx enrichment.")
    parser.add_argument("--out", required=True, help="Output YAML/JSON path.")
    args = parser.parse_args()

    template_text = read_text_source(args.template)
    schema = schema_from_template(template_text)
    schema["source"] = args.template
    schema["dictionary_source"] = args.dictionary
    write_json_yaml_like(schema, Path(args.out))


if __name__ == "__main__":
    main()



