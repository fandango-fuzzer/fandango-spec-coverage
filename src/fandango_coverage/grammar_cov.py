"""Nonterminal, alternative and repetition coverage of a grammar."""

from collections.abc import Mapping, Sequence

from fandango.language.symbols.non_terminal import NonTerminal
from fandango.language.symbols.symbol import Symbol
from fandango.language.tree import DerivationTree

from fandango_coverage.lint import Mark, Rule, marks, rounds
from fandango_coverage.result import AlternativeItem, Item, RepetitionItem

ROUNDS = ("none", "once", "many")


class GrammarRecorder:
    def __init__(
        self, rules: Mapping[Symbol, Rule], places: Mapping[int, list[int]]
    ) -> None:
        """`places` tells where a nonterminal or a node is written, by its id(): see written.py."""
        self._rules = rules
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

    def record(self, tree: DerivationTree, tree_index: int) -> str | None:
        """Count the tree. If it does not fit the grammar, count nothing and return why."""
        if tree.symbol != NonTerminal("<start>"):
            return f"root is {tree.symbol.format_as_spec()}, not <start>"
        hit: list[Item] = []
        stack = [tree]
        while stack:
            node = stack.pop()
            if node.symbol.is_terminal:
                continue
            rule = self._rules.get(node.symbol)
            if rule is None:
                return f"{node.symbol.format_as_spec()} is not defined in the grammar"
            read = rule.read([child.symbol for child in node.children])
            if read is None:
                return f"{node.symbol.format_as_spec()} has children that do not fit its rule"
            hit.append(self._nonterminals[node.symbol])
            hit.extend(self._marked[node.symbol][mark] for mark in marks(read))
            stack.extend(reversed(node.children))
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
