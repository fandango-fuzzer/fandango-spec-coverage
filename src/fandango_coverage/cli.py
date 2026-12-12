"""Command line: fandango-coverage SPEC TREE_DIR [-j N] [--json FILE] [--html FILE], or fandango-coverage --lint SPEC."""

import argparse
import json
import logging
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from multiprocessing import get_context
from pathlib import Path

from fandango_coverage import Measurement, Result, SpecError
from fandango_coverage.load import iter_trees, tree_files

log = logging.getLogger("fandango_coverage")


def _measure_files(spec: str, tree_dir: str, files: list[Path]) -> Result:
    """What a worker does: read the trees of some of the files, and measure them."""
    measurement = Measurement(spec)
    measurement._add(iter_trees(tree_dir, files))
    return measurement.result()


def _linted(spec: str) -> Measurement:
    """The measurement of a spec, what the linter has to say about it logged."""
    measurement = Measurement(spec)
    for warning in measurement.lint():
        log.warning("%s: %s", spec, warning)
    return measurement


def _measure_with_workers(spec: str, tree_dir: str, workers: int) -> Result:
    """Measure the trees of a directory, its files shared out among so many processes."""
    files = tree_files(tree_dir)
    workers = min(workers, len(files))
    if workers < 2:
        measurement = _linted(spec)
    else:
        share = -(-len(files) // workers)  # rounded up
        parts = [files[first : first + share] for first in range(0, len(files), share)]
        # Processes that start afresh, so that this works the same on every system.
        # They keep quiet: the warnings, also Fandango's, come once, from this process.
        with ProcessPoolExecutor(
            len(parts), get_context("spawn"), initializer=logging.disable
        ) as pool:
            measuring = pool.map(_measure_files, repeat(spec), repeat(tree_dir), parts)
            measurement = _linted(spec)  # the workers are busy meanwhile
            results = list(measuring)
        try:
            result = Measurement.merge(results)
        except ValueError:
            # The spec has code that only some of the trees run, by exec(): the
            # workers know different code. So the trees are measured here after all.
            pass
        else:
            for note in result["trees"]["skipped"]:
                log.warning("skipping %s: %s", note["tree"], note["reason"])
            for note in result["trees"]["failed"]:
                log.warning(
                    "constraints failed on %s: %s", note["tree"], note["reason"]
                )
            return result
    measurement.add(tree_dir)
    return measurement.result()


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
        "-j",
        type=int,
        metavar="N",
        help="measure in N processes at a time (default: as many as there are cores)",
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
    if args.lint and (args.tree_dir or args.json or args.html or args.j is not None):
        parser.error("--lint takes the spec only")
    if not args.lint and args.tree_dir is None:
        parser.error("tree_dir is required, unless --lint is given")
    if args.j is not None and args.j < 1:
        parser.error("-j must be at least 1")

    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    try:
        if args.lint:
            warnings = Measurement(args.spec).lint()
            print("".join(f"{args.spec}: {warning}\n" for warning in warnings), end="")
            return 1 if warnings else 0
        result = _measure_with_workers(
            args.spec, args.tree_dir, args.j or os.cpu_count() or 1
        )
    except (SpecError, OSError) as exc:
        print(f"fandango-coverage: {exc}", file=sys.stderr)
        return 1
    print(Measurement.render_text(result), end="")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as file:
            file.write(json.dumps(result, indent=2))
    if args.html:
        with open(args.html, "w", encoding="utf-8") as file:
            file.write(Measurement.render_html(result))
    return 0 if result["trees"]["used"] else 1
