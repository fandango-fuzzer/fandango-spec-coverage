"""Command line: fandango-coverage SPEC TREE_DIR [--json FILE] [--html FILE], or fandango-coverage --lint SPEC."""

import argparse
import json
import logging
import sys

from fandango_coverage import SpecError, lint_spec, measure, render_html, render_text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fandango-coverage",
        description="Report how much of a Fandango spec a directory of pickled derivation trees covers.",
    )
    parser.add_argument("spec", help="the .fan specification")
    parser.add_argument(
        "tree_dir",
        nargs="?",
        help="directory with *.pickle files from `fandango fuzz --format=pickle`",
    )
    parser.add_argument(
        "--json", metavar="FILE", help="also write the full result as JSON"
    )
    parser.add_argument(
        "--html",
        metavar="FILE",
        help="also write the spec as a page, each part colored by how often it was covered",
    )
    parser.add_argument(
        "--lint",
        action="store_true",
        help="only report the alternatives and repetitions of the spec that the "
        "children of a node do not tell; takes no trees",
    )
    args = parser.parse_args(argv)
    if args.lint and (args.tree_dir or args.json or args.html):
        parser.error("--lint takes the spec only")
    if not args.lint and args.tree_dir is None:
        parser.error("tree_dir is required, unless --lint is given")

    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    try:
        if args.lint:
            warnings = lint_spec(args.spec)
            print("".join(f"{args.spec}: {warning}\n" for warning in warnings), end="")
            return 1 if warnings else 0
        result = measure(args.spec, args.tree_dir)
    except (SpecError, OSError) as exc:
        print(f"fandango-coverage: {exc}", file=sys.stderr)
        return 1
    print(render_text(result), end="")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as file:
            file.write(json.dumps(result, indent=2))
    if args.html:
        with open(args.html, "w", encoding="utf-8") as file:
            file.write(render_html(result))
    return 0 if result["trees"]["used"] else 1
