"""Coverage of a spec's constraints: how each constraint node evaluated, per tree."""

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


class ConstraintRecorder:
    def __init__(self, constraints: list[Constraint]) -> None:
        self._roots = list(constraints)
        self._items: list[ConstraintItem] = []
        # @Claude done: I don't understand this variable name. What is _real?
        # -> Renamed. A leaf with nothing to check in a tree is "vacuous". This counts
        #    the evaluations of leaves that were not, so that an "and" (say) can tell
        #    whether anything below it was checked: if not, it is vacuous itself.
        self._checked = 0  # how often a leaf or an "exists" was checked, so far
        self._tree_index = 0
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

        # @Claude done: Why do we need to wrap the combinations function?
        # -> We do not, and the wrapper is gone. It counted the combinations that
        #    fitness() found; asking for them again below takes no measurable time.
        def fitness(
            tree: DerivationTree,
            scope: Scope = None,
            local_variables: dict[str, object] | None = None,
        ) -> ConstraintFitness:
            node.cache.clear()  # every evaluation must really run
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
        for root in self._roots:
            root.fitness(tree)

    def items(self) -> list[ConstraintItem]:
        return [
            {**item, "state": STATES[item["true"] > 0, item["false"] > 0]}
            for item in self._items
        ]
