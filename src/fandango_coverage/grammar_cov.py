"""Nonterminal, alternative and repetition coverage of a grammar, and the paths of choices in its trees."""

from collections.abc import Mapping, Sequence

from fandango.language.symbols.non_terminal import NonTerminal
from fandango.language.symbols.symbol import Symbol
from fandango.language.tree import DerivationTree

from fandango_coverage.lint import Choice, Mark, Rule, marks, rounds
from fandango_coverage.result import AlternativeItem, Item, RepetitionItem

ROUNDS = ("none", "once", "many")
# A path: "alt_paths" for one of choices or "paths" for one of nonterminals, and
# the ids of its steps.
Steps = tuple[str, tuple[str, ...]]


class GrammarRecorder:
    def __init__(
        self,
        rules: Mapping[Symbol, Rule],
        places: Mapping[int, list[int]],
        k: int = 3,
    ) -> None:
        """`places` tells where a nonterminal or a node is written, by its id(): see written.py.
        `k` is the most steps of a path that is counted."""
        self._rules = rules
        self._k = k
        self._paths: dict[Steps, Item] = {}  # a path that was covered -> its item
        self._nonterminals: dict[Symbol, Item] = {}
        self._alternatives: list[AlternativeItem] = []
        self._repetitions: list[RepetitionItem] = []
        # nonterminal -> what a run of its rule can pass -> the item of that
        self._marked: dict[Symbol, dict[Mark, Item]] = {}
        for nonterminal, rule in rules.items():
            name = nonterminal.format_as_spec()
            self._nonterminals[nonterminal] = {
                "id": name,
                "hits": 0,
                "first_tree": None,
                "at": places.get(id(nonterminal)),
            }
            marked = self._marked[nonterminal] = {}
            for number, alternative in enumerate(rule.alternatives):
                text = alternative.format_as_spec()
                used: AlternativeItem = {
                    "id": f"{name} alternative {number + 1}: {text}",
                    "rule": name,
                    "alternative": text,
                    "hits": 0,
                    "first_tree": None,
                    "at": places.get(id(alternative)),
                }
                self._alternatives.append(used)
                marked[number] = used
            for number, repetition in enumerate(rule.repetitions):
                text = repetition.format_as_spec()
                possible = rounds(repetition)
                if len(possible) < 2:
                    continue  # no choice, nothing to cover
                for taken in possible:
                    took: RepetitionItem = {
                        "id": f"{name} repetition {number + 1}: {text}: {ROUNDS[taken]}",
                        "rule": name,
                        "repetition": text,
                        "rounds": ROUNDS[taken],
                        "hits": 0,
                        "first_tree": None,
                        "at": places.get(id(repetition)),
                    }
                    self._repetitions.append(took)
                    marked[number, taken] = took

    def _step(
        self, kind: str, above: tuple[str, ...], step: str, paths: dict[Steps, None]
    ) -> tuple[str, ...]:
        """Note the paths that end with `step`, below the steps `above`. Returns
        what is above the next step: as many steps as a path can go on from."""
        chain = (*above, step)
        for length in range(2, min(self._k, len(chain)) + 1):
            paths[kind, chain[-length:]] = None
        return chain[max(0, len(chain) - (self._k - 1)) :]

    def record(self, tree: DerivationTree, tree_index: int) -> str | None:
        """Count the tree. If it does not fit the grammar, count nothing and return why."""
        if tree.symbol != NonTerminal("<start>"):
            return f"root is {tree.symbol.format_as_spec()}, not <start>"
        hit: list[Item] = []
        paths: dict[Steps, None] = {}  # those of this tree, in the order found
        # A node, the ids of the last choices above it, and those of the last nodes.
        stack: list[tuple[DerivationTree, tuple[str, ...], tuple[str, ...]]] = [
            (tree, (), ())
        ]
        while stack:
            node, above, nodes = stack.pop()
            if node.symbol.is_terminal:
                continue
            rule = self._rules.get(node.symbol)
            if rule is None:
                return f"{node.symbol.format_as_spec()} is not defined in the grammar"
            read = rule.read([child.symbol for child in node.children])
            if read is None:
                return f"{node.symbol.format_as_spec()} has children that do not fit its rule"
            item = self._nonterminals[node.symbol]
            hit.append(item)
            nodes = self._step("paths", nodes, item["id"], paths)
            marked = self._marked[node.symbol]
            hit.extend(marked[mark] for mark in marks(read))
            # What was read, each part with the choices above it.
            todo: list[tuple[Choice | int, tuple[str, ...]]] = [
                (part, above) for part in read
            ]
            below = [above] * len(node.children)  # what is above each child
            while todo:
                part, chain = todo.pop()
                if isinstance(part, int):
                    below[part] = chain
                    continue
                chain = self._step("alt_paths", chain, marked[part.mark]["id"], paths)
                todo.extend((under, chain) for under in part.under)
            stack.extend(
                (child, chain, nodes)
                for child, chain in zip(
                    reversed(node.children), reversed(below), strict=True
                )
            )
        for path in paths:
            new: Item = {
                "id": " → ".join(path[1]),
                "hits": 0,
                "first_tree": None,
                "at": None,
            }
            hit.append(self._paths.setdefault(path, new))
        for item in hit:
            item["hits"] += 1
            if item["first_tree"] is None:
                item["first_tree"] = tree_index
        return None

    def items(self) -> dict[str, Sequence[Item]]:
        """The items of each kind, under the name of the kind in the result."""
        return {
            "nonterminals": list(self._nonterminals.values()),
            "alternatives": self._alternatives,
            "repetitions": self._repetitions,
        }

    def paths(self) -> dict[str, list[Item]]:
        """The paths that were covered, of choices under `alt_paths_<n>` and of
        nonterminals under `paths_<n>`, for every n from 2 to k."""
        return {
            f"{kind}_{length}": [
                item
                for (of, steps), item in self._paths.items()
                if of == kind and len(steps) == length
            ]
            for kind in ("alt_paths", "paths")
            for length in range(2, self._k + 1)
        }
