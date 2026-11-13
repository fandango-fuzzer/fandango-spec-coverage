"""Coverage of a Fandango spec by a set of pickled derivation trees."""

import logging
from collections.abc import Iterable
from itertools import accumulate
from pathlib import Path
from typing import cast

from fandango_coverage.constraint_cov import ConstraintRecorder
from fandango_coverage.grammar_cov import GrammarRecorder
from fandango_coverage.helper_cov import HelperCoverage
from fandango_coverage.lint import lint, reachable_rules
from fandango_coverage.load import SpecError, iter_trees, load_spec
from fandango_coverage.report import render_text
from fandango_coverage.result import ConstraintItem, Result, TreeNote

__all__ = ["Result", "SpecError", "measure", "render_text"]

log = logging.getLogger("fandango_coverage")


def measure(spec_path: str | Path, tree_dir: str | Path) -> Result:
    """Measure how much of the spec the pickled trees under tree_dir cover; returns a plain dict."""
    if not Path(tree_dir).is_dir():
        raise NotADirectoryError(f"{tree_dir} is not a directory")
    used: list[str] = []
    skipped: list[TreeNote] = []
    failed: list[TreeNote] = []
    total = 0

    def skip(tree_id: str, reason: str) -> None:
        log.warning("skipping %s: %s", tree_id, reason)
        skipped.append({"tree": tree_id, "reason": reason})

    with HelperCoverage() as helpers:
        grammar, constraints = load_spec(spec_path)
        try:
            rules = reachable_rules(grammar)
            constraint_recorder = ConstraintRecorder(constraints)
        except NotImplementedError as exc:
            raise SpecError(f"{spec_path}: {exc}") from exc
        grammar_recorder = GrammarRecorder(rules)
        for tree_id, tree in iter_trees(tree_dir):
            total += 1
            index = len(used)
            if isinstance(tree, str):
                skip(tree_id, tree)
            elif (reason := grammar_recorder.record(tree, index)) is not None:
                skip(tree_id, reason)
            else:
                used.append(tree_id)
                try:
                    constraint_recorder.record(tree, index)
                except Exception as exc:
                    reason = f"{type(exc).__name__}: {exc}"
                    log.warning("constraints failed on %s: %s", tree_id, reason)
                    failed.append({"tree": tree_id, "reason": reason})
                helpers.next_tree()

        # The items of each kind, under the name of the kind in the result
        items = {**grammar_recorder.items(), **helpers.finish()}

    # After the trees: whether two regexes accept the same leaf only they show.
    for warning in lint(rules):
        log.warning("%s: %s", spec_path, warning)

    constraint_items = constraint_recorder.items()
    n = len(used)
    curves = {
        kind: _cumulative((item["first_tree"] for item in of_kind), n)
        for kind, of_kind in items.items()
    }
    curves["constraints_exercised"] = _cumulative(
        map(_first_exercised, constraint_items), n
    )
    curves["constraints_fully_covered"] = _cumulative(
        map(_first_fully_covered, constraint_items), n
    )
    result = {
        "spec": str(spec_path),
        "trees": {"total": total, "used": n, "skipped": skipped, "failed": failed},
        "summary": {
            **{
                kind: {
                    "covered": sum(1 for item in of_kind if item["hits"]),
                    "total": len(of_kind),
                }
                for kind, of_kind in items.items()
            },
            "constraints": {
                "exercised": sum(1 for c in constraint_items if c["state"] != "never"),
                "fully_covered": sum(
                    1 for c in constraint_items if _first_fully_covered(c) is not None
                ),
                "total": len(constraint_items),
            },
        },
        **items,
        "constraints": constraint_items,
        "growth": [
            {"tree": tree_id, **{name: curve[i] for name, curve in curves.items()}}
            for i, tree_id in enumerate(used)
        ],
    }
    return cast(Result, result)  # Result spells out the kinds of items


def _first_exercised(item: ConstraintItem) -> int | None:
    """The first tree on which the constraint was really evaluated."""
    firsts = [
        first
        for first in (item["first_true"], item["first_false"])
        if first is not None
    ]
    return min(firsts, default=None)


def _first_fully_covered(item: ConstraintItem) -> int | None:
    """The first tree by which the constraint had been seen both true and false.

    A constraint that every tree of the spec fulfils only has to be seen true.
    """
    first_true, first_false = item["first_true"], item["first_false"]
    if item["must_hold"]:
        return first_true
    if first_true is None or first_false is None:
        return None
    return max(first_true, first_false)


def _cumulative(first_indices: Iterable[int | None], n: int) -> list[int]:
    """For each i in range(n): how many of the indices are set and <= i."""
    new = [0] * n
    for first in first_indices:
        if first is not None:
            new[first] += 1
    return list(accumulate(new))
