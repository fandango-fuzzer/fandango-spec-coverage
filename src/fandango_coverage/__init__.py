"""Coverage of a Fandango spec by a set of derivation trees."""

import copy
import logging
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from fandango.language.tree import DerivationTree

from fandango_coverage.constraint_cov import STATES, ConstraintRecorder
from fandango_coverage.grammar_cov import GrammarRecorder
from fandango_coverage.helper_cov import HelperCoverage
from fandango_coverage.html import render_html
from fandango_coverage.lint import lint, reachable_rules
from fandango_coverage.load import SpecError, iter_trees, load_spec
from fandango_coverage.report import render_text
from fandango_coverage.result import ConstraintItem, Item, Result, Trees
from fandango_coverage.written import Written

__all__ = [
    "Measurement",
    "Result",
    "SpecError",
    "lint_spec",
    "measure",
    "merge",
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


def _summary(
    items: Mapping[str, Sequence[Item]], constraint_items: Sequence[ConstraintItem]
) -> dict[str, dict[str, int]]:
    """How many of the items of each kind are covered."""
    return {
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
    }


class Measurement:
    """How much of a spec the trees cover that were added so far.

    The spec is loaded once. Trees are not added at the same time in two
    threads of a process, to this or to another measurement.
    """

    def __init__(self, spec_path: str | Path) -> None:
        self._spec = str(spec_path)
        self._trees: Trees = {"total": 0, "used": 0, "skipped": [], "failed": []}
        self._helpers = HelperCoverage()
        with self._helpers:
            grammar, constraints = load_spec(spec_path)
            try:
                rules = reachable_rules(grammar)
                self._written = Written(grammar, rules, constraints)
                self._constraints = ConstraintRecorder(
                    constraints, self._written.places
                )
            except NotImplementedError as exc:
                raise SpecError(f"{spec_path}: {exc}") from exc
        self._text = self._written.text  # the spec without its code: see result()
        for warning in lint(rules):
            log.warning("%s: %s", spec_path, warning)
        self._grammar = GrammarRecorder(rules, self._written.places)

    def add(self, trees: str | Path | Iterable[DerivationTree]) -> None:
        """Measure more trees: those pickled under a directory, or the trees themselves."""
        if isinstance(trees, str | Path):
            if not Path(trees).is_dir():
                raise NotADirectoryError(f"{trees} is not a directory")
            self._add(iter_trees(trees))
        else:
            # A tree that is in no file goes by its position among all that were added.
            self._add(
                (str(position), tree)
                for position, tree in enumerate(trees, self._trees["total"])
            )

    def _add(self, trees: Iterable[tuple[str, DerivationTree | str]]) -> None:
        """Measure trees that come with their ids; in place of a tree may be why it cannot be used."""
        counted = self._trees
        with self._helpers:
            for tree_id, tree in trees:
                counted["total"] += 1
                if isinstance(tree, str):
                    self._skip(tree_id, tree)
                elif (
                    reason := self._grammar.record(tree, counted["used"])
                ) is not None:
                    self._skip(tree_id, reason)
                else:
                    self._helpers.next_tree()
                    try:
                        self._constraints.record(tree, counted["used"])
                    except Exception as exc:
                        reason = f"{type(exc).__name__}: {exc}"
                        log.warning("constraints failed on %s: %s", tree_id, reason)
                        counted["failed"].append({"tree": tree_id, "reason": reason})
                    counted["used"] += 1

    def _skip(self, tree_id: str, reason: str) -> None:
        log.warning("skipping %s: %s", tree_id, reason)
        self._trees["skipped"].append({"tree": tree_id, "reason": reason})

    def result(self) -> Result:
        """The result for the trees that were added so far; a plain dict."""
        self._written.text = self._text  # the code is written anew each time
        # The items of each kind, under the name of the kind in the result
        items = {**self._grammar.items(), **self._helpers.finish(self._written)}
        constraint_items = self._constraints.items()
        result = {
            "spec": self._spec,
            "written": self._written.text,
            "trees": self._trees,
            "summary": _summary(items, constraint_items),
            **items,
            "constraints": constraint_items,
        }
        # A copy: more trees may be added. Result spells out the kinds of items.
        return cast(Result, copy.deepcopy(result))


def measure(
    spec_path: str | Path, trees: str | Path | Iterable[DerivationTree]
) -> Result:
    """Measure how much of the spec the trees cover; returns a plain dict.

    `trees` is a directory of pickled trees, or the trees themselves. To measure
    in parallel, measure parts of the trees in processes of their own and `merge`
    the results.
    """
    measurement = Measurement(spec_path)
    measurement.add(trees)
    return measurement.result()


def merge(results: Sequence[Result]) -> Result:
    """Add up the results of consecutive parts of the trees of a spec, in their order.

    The `first_*` positions count on through the parts. The results stay as they are.
    Raises ValueError without results, or if they are not of the same written-out spec.
    """
    if not results:
        raise ValueError("no results to merge")
    whole = cast(dict[str, Any], copy.deepcopy(results[0]))
    for result in results[1:]:
        part = cast(Mapping[str, Any], result)
        if part["written"] != whole["written"]:
            raise ValueError("the results differ in their written-out spec")
        before = whole["trees"]["used"]  # the trees used by the parts so far
        for kind in whole["summary"]:
            for item, more in zip(whole[kind], part[kind], strict=True):
                for key, value in more.items():
                    if key in ("hits", "true", "false", "vacuous"):
                        item[key] += value
                    elif key.startswith("first_") and item[key] is None:
                        item[key] = None if value is None else before + value
        for key in ("total", "used", "skipped", "failed"):
            whole["trees"][key] += part["trees"][key]
    for item in whole["constraints"]:
        item["state"] = STATES[item["true"] > 0, item["false"] > 0]
    whole["summary"] = _summary(
        {kind: whole[kind] for kind in whole["summary"] if kind != "constraints"},
        whole["constraints"],
    )
    return cast(Result, whole)
