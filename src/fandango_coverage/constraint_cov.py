"""Coverage of a spec's constraints: how each constraint node evaluated, per tree."""

from collections.abc import Mapping

from fandango.constraints.comparison import ComparisonConstraint
from fandango.constraints.conjunction import ConjunctionConstraint
from fandango.constraints.constraint import Constraint
from fandango.constraints.disjunct import DisjunctionConstraint
from fandango.constraints.exists import ExistsConstraint
from fandango.constraints.expression import ExpressionConstraint
from fandango.constraints.fitness import ConstraintFitness
from fandango.constraints.forall import ForallConstraint
from fandango.constraints.repetition_bounds import RepetitionBoundsConstraint
from fandango.language.symbols.non_terminal import NonTerminal
from fandango.language.tree import DerivationTree

from fandango_coverage.result import ConstraintItem

Scope = dict[NonTerminal, DerivationTree] | None
STATES = {
    (False, False): "never",
    (True, False): "only-true",
    (False, True): "only-false",
    (True, True): "both",
}  # (seen true, seen false)

LEAF_KINDS = ("comparison", "expression", "repetition")


def _kind_and_children(node: Constraint) -> tuple[str, list[tuple[str, Constraint]]]:
    """The kind of a constraint node and its (path suffix, child) pairs."""
    if isinstance(node, ConjunctionConstraint):
        return "conjunction", [
            (f" / and / operand {k}", c) for k, c in enumerate(node.constraints, 1)
        ]
    if isinstance(node, DisjunctionConstraint):
        return "disjunction", [
            (f" / or / operand {k}", c) for k, c in enumerate(node.constraints, 1)
        ]
    if isinstance(node, ForallConstraint):
        return "forall", [(" / forall / body", node.statement)]
    if isinstance(node, ExistsConstraint):
        return "exists", [(" / exists / body", node.statement)]
    if isinstance(node, ComparisonConstraint):
        return "comparison", []
    if isinstance(node, ExpressionConstraint):
        return "expression", []
    if isinstance(node, RepetitionBoundsConstraint):
        return "repetition", []
    raise NotImplementedError(f"unsupported constraint: {type(node).__name__}")


def operands(node: Constraint) -> list[Constraint]:
    """The constraints that a constraint is made of."""
    return [child for _, child in _kind_and_children(node)[1]]


class ConstraintRecorder:
    def __init__(
        self, constraints: list[Constraint], places: Mapping[int, list[int]]
    ) -> None:
        """`places` tells where a constraint is written, by its id(): see written.py."""
        self._places = places
        self._roots = list(constraints)
        self._items: list[ConstraintItem] = []
        self._checked = 0  # how often a leaf or an "exists" was checked, so far
        self._tree_index = 0
        self._leaves: list[Constraint] = []  # the nodes that nothing is counted below
        for number, root in enumerate(self._roots, 1):
            self._add(root, f"constraint {number}", True)

    def _add(self, node: Constraint, path: str, must_hold: bool) -> None:
        kind, children = _kind_and_children(node)
        text = node.format_as_spec()
        item: ConstraintItem = {
            "id": f"{path}: {text}",
            "path": path,
            "kind": kind,
            "text": text,
            "true": 0,
            "false": 0,
            "vacuous": 0,
            "state": "never",  # items() sets it
            "must_hold": must_hold,
            "first_true": None,
            "first_false": None,
            "at": self._places.get(id(node)),
        }
        self._items.append(item)
        self._wrap(node, item)
        for suffix, child in children:
            # What must hold passes this on to all it is made of, unless one of them is enough.
            self._add(
                child, path + suffix, must_hold and kind in ("conjunction", "forall")
            )

    def _wrap(self, node: Constraint, item: ConstraintItem) -> None:
        """Replace node.fitness on the instance, so Fandango's own recursion is recorded."""
        original_fitness = node.fitness
        leaf = item["kind"] in LEAF_KINDS
        if leaf:
            self._leaves.append(node)

        def fitness(
            tree: DerivationTree,
            scope: Scope = None,
            local_variables: dict[str, object] | None = None,
        ) -> ConstraintFitness:
            # Fandango keeps the result of a node for a tree and what its variables
            # stand for, and with a kept result the nodes below are not asked: they
            # would not be counted. So a node that has nodes below must really run,
            # every time. A leaf has none; it keeps its results for one tree (see
            # record), so that instances that are equal are evaluated once, as when
            # Fandango checks the tree. Without that, a helper that walks up the
            # tree ran once for each of 100,000 equal instances of a tree that
            # deep: hours for one tree. The price: for equal instances at different
            # places, the spec's code runs for the first only.
            if not leaf:
                node.cache.clear()
            checked_before = self._checked
            result = original_fitness(tree, scope, local_variables)
            if item["kind"] in ("comparison", "expression"):
                # Fandango calls a leaf fulfilled also if nothing in the tree
                # matches its nonterminals: only the combinations tell.
                vacuous = not node.combinations(tree, scope)
            elif isinstance(node, RepetitionBoundsConstraint):
                # Fandango checks the rounds of the repetitions it finds in the tree.
                vacuous = not tree.find_by_origin(node.repetition_id)
            elif item["kind"] == "exists":
                vacuous = (
                    False  # as in Fandango: with nothing to choose from, it is false
                )
            else:  # the others: did no leaf below have anything to check?
                vacuous = self._checked == checked_before
            if not vacuous and item["kind"] in (*LEAF_KINDS, "exists"):
                self._checked += 1
            self._count(item, vacuous, result.success)
            return result

        node.fitness = fitness  # type: ignore[method-assign]

    def _count(self, item: ConstraintItem, vacuous: bool, success: bool) -> None:
        if vacuous:
            item["vacuous"] += 1
        elif success:
            item["true"] += 1
            if item["first_true"] is None:
                item["first_true"] = self._tree_index
        else:
            item["false"] += 1
            if item["first_false"] is None:
                item["first_false"] = self._tree_index

    def record(self, tree: DerivationTree, tree_index: int) -> None:
        self._tree_index = tree_index
        for leaf in self._leaves:
            leaf.cache.clear()  # every tree must really run, also one seen before
        for root in self._roots:
            root.fitness(tree)

    def items(self) -> list[ConstraintItem]:
        return [
            {**item, "state": STATES[item["true"] > 0, item["false"] > 0]}
            for item in self._items
        ]
