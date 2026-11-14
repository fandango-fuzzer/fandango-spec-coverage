"""Coverage of a Fandango spec by a set of pickled derivation trees."""

import logging
from pathlib import Path
from typing import cast

from fandango_coverage.constraint_cov import ConstraintRecorder
from fandango_coverage.grammar_cov import GrammarRecorder
from fandango_coverage.helper_cov import HelperCoverage
from fandango_coverage.html import render_html
from fandango_coverage.lint import lint, reachable_rules
from fandango_coverage.load import SpecError, iter_trees, load_spec
from fandango_coverage.report import render_text
from fandango_coverage.result import Result, TreeNote
from fandango_coverage.written import Written

__all__ = [
    "Result",
    "SpecError",
    "lint_spec",
    "measure",
    "render_html",
    "render_text",
]

log = logging.getLogger("fandango_coverage")


def lint_spec(spec_path: str | Path) -> list[str]:
    """What the linter has to say about a spec; it needs no trees."""
    grammar, _ = load_spec(spec_path)
    try:
        return lint(reachable_rules(grammar))
    except NotImplementedError as exc:
        raise SpecError(f"{spec_path}: {exc}") from exc


def measure(spec_path: str | Path, tree_dir: str | Path) -> Result:
    """Measure how much of the spec the pickled trees under tree_dir cover; returns a plain dict."""
    if not Path(tree_dir).is_dir():
        raise NotADirectoryError(f"{tree_dir} is not a directory")
    used = 0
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
            written = Written(grammar, rules, constraints)
            constraint_recorder = ConstraintRecorder(constraints, written.places)
        except NotImplementedError as exc:
            raise SpecError(f"{spec_path}: {exc}") from exc
        for warning in lint(rules):
            log.warning("%s: %s", spec_path, warning)
        grammar_recorder = GrammarRecorder(rules, written.places)
        for tree_id, tree in iter_trees(tree_dir):
            total += 1
            if isinstance(tree, str):
                skip(tree_id, tree)
            elif (reason := grammar_recorder.record(tree, used)) is not None:
                skip(tree_id, reason)
            else:
                helpers.next_tree()
                try:
                    constraint_recorder.record(tree, used)
                except Exception as exc:
                    reason = f"{type(exc).__name__}: {exc}"
                    log.warning("constraints failed on %s: %s", tree_id, reason)
                    failed.append({"tree": tree_id, "reason": reason})
                used += 1

        # The items of each kind, under the name of the kind in the result
        items = {**grammar_recorder.items(), **helpers.finish(written)}

    constraint_items = constraint_recorder.items()
    result = {
        "spec": str(spec_path),
        "written": written.text,
        "trees": {"total": total, "used": used, "skipped": skipped, "failed": failed},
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
                # A constraint that every tree of the spec fulfils only has to be seen true.
                "fully_covered": sum(
                    1
                    for c in constraint_items
                    if c["true"] and (c["must_hold"] or c["false"])
                ),
                "total": len(constraint_items),
            },
        },
        **items,
        "constraints": constraint_items,
    }
    return cast(Result, result)  # Result spells out the kinds of items
