"""Command line: fandango-coverage SPEC TREE_DIR [--json FILE]."""

import argparse
import json
import logging
import sys

from fandango_coverage import SpecError, measure, render_text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fandango-coverage",
        description="Report how much of a Fandango spec a directory of pickled derivation trees covers.",
    )
    parser.add_argument("spec", help="the .fan specification")
    parser.add_argument(
        "tree_dir",
        help="directory with *.pickle files from `fandango fuzz --format=pickle`",
    )
    parser.add_argument(
        "--json", metavar="FILE", help="also write the full result as JSON"
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    try:
        result = measure(args.spec, args.tree_dir)
    except (SpecError, OSError) as exc:
        print(f"fandango-coverage: {exc}", file=sys.stderr)
        return 1
    print(render_text(result), end="")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as file:
            file.write(json.dumps(result, indent=2))
    return 0 if result["trees"]["used"] else 1
