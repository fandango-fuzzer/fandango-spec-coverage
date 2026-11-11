"""Coverage of a Fandango spec by a set of pickled derivation trees."""

import gc
import logging
from itertools import accumulate
from pathlib import Path

from fandango_coverage.constraint_cov import ConstraintRecorder
from fandango_coverage.grammar_cov import GrammarRecorder
from fandango_coverage.helper_cov import HelperCoverage
from fandango_coverage.load import SpecError, iter_trees, load_spec
from fandango_coverage.report import render_text

__all__ = ["SpecError", "measure", "render_text"]

log = logging.getLogger("fandango_coverage")


def measure(spec_path, tree_dir):
    """Measure how much of the spec the pickled trees under tree_dir cover; returns a plain dict."""
    if not Path(tree_dir).is_dir():
        raise NotADirectoryError(f"{tree_dir} is not a directory")
    used, skipped, failed = [], [], []
    total = 0
    with HelperCoverage() as helpers:
        grammar, constraints = load_spec(spec_path)
        # A spec may switch the collector off (to load or generate faster); trees are
        # cyclic, so without it none of them would ever be freed.
        gc.enable()
        try:
            grammar_recorder = GrammarRecorder(grammar)
            constraint_recorder = ConstraintRecorder(constraints)
        except NotImplementedError as exc:
            raise SpecError(f"{spec_path}: {exc}") from exc
        helpers.sample(-1)

        for tree_id, tree, error in iter_trees(tree_dir):
            total += 1
            reason = error or grammar_recorder.check(tree)
            if reason:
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

    nonterminals = grammar_recorder.nonterminal_items()
    symbol_counts = grammar_recorder.symbol_count_items()
    constraint_items = constraint_recorder.items()
    functions = helper_report["functions"]

    firsts = [(c["first_true"], c["first_false"]) for c in constraint_items]
    curves = {
        "nonterminals": [n["first_tree"] for n in nonterminals],
        "symbol_counts": [s["first_tree"] for s in symbol_counts],
        "constraints_exercised": [min((f for f in pair if f is not None), default=None)
                                  for pair in firsts],
        "constraints_fully_covered": [None if None in pair else max(pair) for pair in firsts],
        "helper_lines": line_first,
        "helper_branches": branch_first,
    }
    curves = {key: _cumulative(indices, len(used)) for key, indices in curves.items()}

    def covered(items):
        return {"covered": sum(1 for item in items if item["hits"]), "total": len(items)}

    def helper_total(key):
        return {"covered": sum(f[key]["covered"] for f in functions),
                "total": sum(f[key]["total"] for f in functions)}

    return {
        "spec": str(spec_path),
        "trees": {"total": total, "used": len(used), "skipped": skipped, "failed": failed},
        "summary": {
            "nonterminals": covered(nonterminals),
            "symbol_counts": covered(symbol_counts),
            "constraints": {
                "exercised": sum(1 for c in constraint_items if c["state"] != "never"),
                "fully_covered": sum(1 for c in constraint_items if c["state"] == "both"),
                "total": len(constraint_items)},
            "helper_lines": helper_total("lines"),
            "helper_branches": helper_total("branches"),
        },
        "nonterminals": nonterminals,
        "symbol_counts": symbol_counts,
        "constraints": constraint_items,
        "helpers": helper_report,
        "growth": [{"tree": tree_id, **{key: curve[i] for key, curve in curves.items()}}
                   for i, tree_id in enumerate(used)],
    }


def _cumulative(first_indices, n):
    """For each i in range(n): how many of the indices are set and <= i."""
    new = [0] * n
    for first in first_indices:
        if first is not None and n:
            new[max(first, 0)] += 1  # -1 means "before the first tree"
    return list(accumulate(new))
