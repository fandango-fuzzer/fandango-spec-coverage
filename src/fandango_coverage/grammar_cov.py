"""Nonterminal, alternative and symbol-count coverage of a grammar."""

from collections.abc import Mapping, Sequence

from fandango.language.symbols.non_terminal import NonTerminal
from fandango.language.symbols.symbol import Symbol
from fandango.language.tree import DerivationTree

from fandango_coverage.lint import Rule
from fandango_coverage.result import AlternativeItem, Item, SymbolCountItem

BUCKETS = ("absent", "once", "many")


class GrammarRecorder:
    def __init__(self, rules: Mapping[Symbol, Rule]) -> None:
        self._rules = rules
        self._nonterminals: dict[Symbol, Item] = {}
        # nonterminal -> the items of its alternatives, in the order of their numbers
        self._alternatives: dict[Symbol, list[AlternativeItem]] = {}
        # nonterminal -> (symbol, bucket number) -> item
        self._counts: dict[Symbol, dict[tuple[Symbol, int], SymbolCountItem]] = {}
        for nonterminal, rule in rules.items():
            name = nonterminal.format_as_spec()
            self._nonterminals[nonterminal] = {
                "id": name,
                "hits": 0,
                "first_tree": None,
            }
            self._alternatives[nonterminal] = [
                {
                    "id": f"{name} alternative {number}: {alternative.format_as_spec()}",
                    "rule": name,
                    "alternative": alternative.format_as_spec(),
                    "hits": 0,
                    "first_tree": None,
                }
                for number, alternative in enumerate(rule.alternatives, start=1)
            ]
            self._counts[nonterminal] = {}
            for symbol in rule.symbols:
                buckets = rule.counts(symbol)
                if len(buckets) < 2:
                    continue  # no choice, nothing to cover
                text = symbol.format_as_spec()
                for bucket in sorted(buckets):
                    self._counts[nonterminal][symbol, bucket] = {
                        "id": f"{name} -> {text}: {BUCKETS[bucket]}",
                        "rule": name,
                        "symbol": text,
                        "bucket": BUCKETS[bucket],
                        "hits": 0,
                        "first_tree": None,
                    }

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
            alternatives, counts = read
            hit.append(self._nonterminals[node.symbol])
            hit.extend(self._alternatives[node.symbol][n] for n in alternatives)
            for symbol in rule.symbols:
                bucket = self._counts[node.symbol].get((symbol, min(counts[symbol], 2)))
                if bucket is not None:
                    hit.append(bucket)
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
            "alternatives": [
                a for of_rule in self._alternatives.values() for a in of_rule
            ],
            "symbol_counts": [
                c for of_rule in self._counts.values() for c in of_rule.values()
            ],
        }
