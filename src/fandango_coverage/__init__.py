"""Coverage of a Fandango spec by a set of pickled derivation trees."""

import logging
from collections.abc import Iterable, Sequence
from itertools import accumulate
from pathlib import Path

from fandango_coverage.constraint_cov import ConstraintRecorder
from fandango_coverage.grammar_cov import GrammarRecorder
from fandango_coverage.helper_cov import HelperCoverage
from fandango_coverage.lint import lint_grammar
from fandango_coverage.load import SpecError, iter_trees, load_spec
from fandango_coverage.report import render_text
from fandango_coverage.result import (
    AlternativeItem,
    ConstraintItem,
    Count,
    NonterminalItem,
    Result,
    SymbolCountItem,
    TreeNote,
)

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
    with HelperCoverage() as helpers:
        grammar, constraints = load_spec(spec_path)
        try:
            grammar_recorder = GrammarRecorder(grammar)
            constraint_recorder = ConstraintRecorder(constraints)
        except NotImplementedError as exc:
            raise SpecError(f"{spec_path}: {exc}") from exc
        warnings = lint_grammar(grammar)
        for warning in warnings:
            log.warning("%s: %s", spec_path, warning)
        helpers.sample(-1)

        for tree_id, tree, error in iter_trees(tree_dir):
            total += 1
            reason = error if tree is None else grammar_recorder.check(tree)
            if tree is None or reason is not None:
                reason = (
                    reason or "unreadable"
                )  # iter_trees gives a reason whenever it gives no tree
                log.warning("skipping %s: %s", tree_id, reason)
                skipped.append({"tree": tree_id, "reason": reason})
                continue
            index = len(used)
            used.append(tree_id)
            grammar_recorder.record(tree, index)
            try:
                constraint_recorder.record(tree, index)
            except Exception as exc:
                reason = f"{type(exc).__name__}: {exc}"
                log.warning("constraints failed on %s: %s", tree_id, reason)
                failed.append({"tree": tree_id, "reason": reason})
            helpers.sample(index)

        helper_report, line_first, branch_first = helpers.finish(len(used) - 1)

    # Whether two regexes accept the same leaf only the trees show.
    overlapping = grammar_recorder.overlapping_terminals()
    for warning in lint_grammar(grammar, overlapping):
        if warning not in warnings:
            log.warning("%s: %s", spec_path, warning)

    nonterminals = grammar_recorder.nonterminal_items()
    alternatives = grammar_recorder.alternative_items()
    symbol_counts = grammar_recorder.symbol_count_items()
    constraint_items = constraint_recorder.items()
    functions = helper_report["functions"]

    n = len(used)
    nonterminal_curve = _cumulative((item["first_tree"] for item in nonterminals), n)
    alternative_curve = _cumulative((item["first_tree"] for item in alternatives), n)
    symbol_curve = _cumulative((item["first_tree"] for item in symbol_counts), n)
    exercised_curve = _cumulative(map(_first_exercised, constraint_items), n)
    covered_curve = _cumulative(map(_first_fully_covered, constraint_items), n)
    line_curve = _cumulative(line_first, n)
    branch_curve = _cumulative(branch_first, n)

    return {
        "spec": str(spec_path),
        "trees": {"total": total, "used": n, "skipped": skipped, "failed": failed},
        "summary": {
            "nonterminals": _covered(nonterminals),
            "alternatives": _covered(alternatives),
            "symbol_counts": _covered(symbol_counts),
            "constraints": {
                "exercised": sum(1 for c in constraint_items if c["state"] != "never"),
                "fully_covered": sum(
                    1 for c in constraint_items if c["state"] == "both"
                ),
                "total": len(constraint_items),
            },
            "helper_lines": _total([f["lines"] for f in functions]),
            "helper_branches": _total([f["branches"] for f in functions]),
        },
        "nonterminals": nonterminals,
        "alternatives": alternatives,
        "symbol_counts": symbol_counts,
        "constraints": constraint_items,
        "helpers": helper_report,
        "growth": [
            {
                "tree": tree_id,
                "nonterminals": nonterminal_curve[i],
                "alternatives": alternative_curve[i],
                "symbol_counts": symbol_curve[i],
                "constraints_exercised": exercised_curve[i],
                "constraints_fully_covered": covered_curve[i],
                "helper_lines": line_curve[i],
                "helper_branches": branch_curve[i],
            }
            for i, tree_id in enumerate(used)
        ],
    }


def _covered(
    items: Sequence[NonterminalItem | AlternativeItem | SymbolCountItem],
) -> Count:
    return {"covered": sum(1 for item in items if item["hits"]), "total": len(items)}


def _total(counts: Sequence[Count]) -> Count:
    return {
        "covered": sum(c["covered"] for c in counts),
        "total": sum(c["total"] for c in counts),
    }


def _first_exercised(item: ConstraintItem) -> int | None:
    """The first tree on which the constraint was really evaluated."""
    firsts = [
        first
        for first in (item["first_true"], item["first_false"])
        if first is not None
    ]
    return min(firsts, default=None)


def _first_fully_covered(item: ConstraintItem) -> int | None:
    """The first tree by which the constraint had been seen both true and false."""
    first_true, first_false = item["first_true"], item["first_false"]
    if first_true is None or first_false is None:
        return None
    return max(first_true, first_false)


def _cumulative(first_indices: Iterable[int | None], n: int) -> list[int]:
    """For each i in range(n): how many of the indices are set and <= i."""
    new = [0] * n
    for first in first_indices:
        if first is not None and n:
            new[max(first, 0)] += 1  # -1 means "before the first tree"
    return list(accumulate(new))
