"""Coverage of a spec's constraints: how each constraint node evaluated, per tree."""

from fandango.constraints.comparison import ComparisonConstraint
from fandango.constraints.conjunction import ConjunctionConstraint
from fandango.constraints.disjunct import DisjunctionConstraint
from fandango.constraints.exists import ExistsConstraint
from fandango.constraints.expression import ExpressionConstraint
from fandango.constraints.forall import ForallConstraint
from fandango.constraints.implication import ImplicationConstraint
from fandango.constraints.repetition_bounds import RepetitionBoundsConstraint

LEAF_KINDS = ("comparison", "expression", "repetition")


def _kind_and_children(node):
    """The kind of a constraint node and its (path suffix, child) pairs."""
    if isinstance(node, ConjunctionConstraint):
        return "conjunction", [(f" / and / operand {k}", c) for k, c in enumerate(node.constraints, 1)]
    if isinstance(node, DisjunctionConstraint):
        return "disjunction", [(f" / or / operand {k}", c) for k, c in enumerate(node.constraints, 1)]
    if isinstance(node, ImplicationConstraint):
        return "implication", [(" / implies / antecedent", node.antecedent),
                               (" / implies / consequent", node.consequent)]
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
    def __init__(self, constraints):
        self._roots = list(constraints)
        self._items = []
        self._real = 0  # leaf evaluations that had something to evaluate
        self._tree_index = None
        self._repetition_ids = {}  # id without its process-specific suffix -> id in this process
        for number, root in enumerate(self._roots, 1):
            self._add(root, f"constraint {number}")

    def _add(self, node, path):
        kind, children = _kind_and_children(node)
        text = node.format_as_spec()
        item = {"id": f"{path}: {text}", "path": path, "kind": kind, "text": text,
                "true": 0, "false": 0, "vacuous": 0, "state": "never",
                "first_true": None, "first_false": None}
        self._items.append(item)
        if kind == "repetition":
            self._repetition_ids[node.repetition_id.rsplit("_", 1)[0]] = node.repetition_id
        self._wrap(node, item)
        for suffix, child in children:
            self._add(child, path + suffix)

    def _wrap(self, node, item):
        """Replace node.fitness on the instance, so Fandango's own recursion is recorded."""
        original_fitness = node.fitness
        matches = [None]
        if item["kind"] in ("comparison", "expression"):
            original_combinations = node.combinations

            def combinations(tree, scope=None):
                found = original_combinations(tree, scope)
                matches[0] = len(found)
                return found

            node.combinations = combinations

        def fitness(tree, scope=None, local_variables=None):
            node.cache.clear()  # every evaluation must really run
            real_before = self._real
            matches[0] = None
            result = original_fitness(tree, scope, local_variables)
            if item["kind"] in ("comparison", "expression"):
                real = bool(matches[0])
            elif item["kind"] == "repetition":
                real = bool(tree.find_by_origin(node.repetition_id))
            else:  # composite: did any leaf below really evaluate?
                real = self._real > real_before
            if real and item["kind"] in LEAF_KINDS:
                self._real += 1
            self._count(item, "vacuous" if not real else "true" if result.success else "false")
            return result

        node.fitness = fitness

    def _count(self, item, outcome):
        item[outcome] += 1
        if outcome != "vacuous" and item[f"first_{outcome}"] is None:
            item[f"first_{outcome}"] = self._tree_index

    def _align_repetition_ids(self, tree):
        # Fandango ends repetition ids with hash(spec file name), which differs between
        # processes, so the ids pickled in a tree do not match those of the parsed spec.
        stack = [tree]
        while stack:
            node = stack.pop()
            node.origin_repetitions = [
                (self._repetition_ids.get(rep_id.rsplit("_", 1)[0], rep_id), iteration, rep)
                for rep_id, iteration, rep in node.origin_repetitions]
            stack.extend(node.children)
            stack.extend(node.sources)

    def record(self, tree, tree_index):
        self._tree_index = tree_index
        if self._repetition_ids:
            self._align_repetition_ids(tree)
        for root in self._roots:
            root.fitness(tree)

    def items(self):
        states = {(False, False): "never", (True, False): "only-true",
                  (False, True): "only-false", (True, True): "both"}
        return [{**item, "state": states[item["true"] > 0, item["false"] > 0]}
                for item in self._items]
