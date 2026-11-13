"""Nonterminal coverage and symbol-count coverage of a grammar."""

from collections.abc import Iterable, Iterator, Sequence

from fandango.language.grammar.grammar import Grammar
from fandango.language.grammar.nodes.alternative import Alternative
from fandango.language.grammar.nodes.concatenation import Concatenation
from fandango.language.grammar.nodes.node import Node
from fandango.language.grammar.nodes.non_terminal import NonTerminalNode
from fandango.language.grammar.nodes.repetition import Repetition
from fandango.language.grammar.nodes.terminal import TerminalNode
from fandango.language.symbols.non_terminal import NonTerminal
from fandango.language.symbols.symbol import Symbol
from fandango.language.symbols.terminal import Terminal, _compile
from fandango.language.tree import DerivationTree
from fandango.language.tree_value import TreeValueType

from fandango_coverage.result import NonterminalItem, SymbolCountItem

BUCKETS = ("absent", "once", "many")


def possible_buckets(
    node: Node, symbol: Symbol, without: Sequence[Node] = ()
) -> frozenset[int]:
    """How many `symbol` children `node` can produce: a subset of {0, 1, 2}, 2 = two or more.

    `without` are alternatives to leave out, to see what the rule permits without them.
    """
    if isinstance(node, (TerminalNode, NonTerminalNode)):
        return frozenset({1 if node.symbol == symbol else 0})
    if isinstance(node, Alternative):
        return frozenset[int]().union(
            *(
                possible_buckets(a, symbol, without)
                for a in node.alternatives
                if not any(a is w for w in without)
            )
        )
    if isinstance(node, Concatenation):
        return _capped_sum(possible_buckets(n, symbol, without) for n in node.nodes)
    if isinstance(node, Repetition):  # also Star, Plus, Option
        inner = possible_buckets(node.node, symbol, without)
        low, high = (
            (0, None) if node.bounds_constraint is not None else (node.min, node.max)
        )
        # With sums capped at 2, three consecutive iteration counts already give every outcome.
        counts = [k for k in (low, low + 1, low + 2) if high is None or k <= high]
        return frozenset[int]().union(*(_capped_sum([inner] * k) for k in counts))
    raise NotImplementedError(f"unsupported grammar node: {type(node).__name__}")


def _capped_sum(bucket_sets: Iterable[frozenset[int]]) -> frozenset[int]:
    totals = {0}
    for buckets in bucket_sets:
        totals = {min(a + b, 2) for a in totals for b in buckets}
    return frozenset(totals)


def accepts(rule_terminal: Terminal, leaf_terminal: Terminal) -> bool:
    """Whether a grammar terminal (literal or regex) accepts the whole value of a tree leaf."""
    rule_value, leaf_value = rule_terminal.value(), leaf_terminal.value()
    bits = TreeValueType.TRAILING_BITS_ONLY
    if rule_value.is_type(bits) or leaf_value.is_type(bits):
        return (
            rule_value.is_type(bits)
            and leaf_value.is_type(bits)
            and rule_value.to_int() == leaf_value.to_int()
        )
    word = (
        leaf_value.to_string()
        if leaf_value.is_type(TreeValueType.STRING)
        else leaf_value.to_bytes()
    )
    pattern, word = rule_terminal._align_type(word)
    if rule_terminal.is_regex:
        return _compile(pattern).fullmatch(word) is not None
    return pattern == word


def _rule_symbols(node: Node) -> list[Symbol]:
    """The distinct symbols of a rule, in order of first appearance."""
    if isinstance(node, (TerminalNode, NonTerminalNode)):
        return [node.symbol]
    parts: Sequence[Node]
    if isinstance(node, Alternative):
        parts = node.alternatives
    elif isinstance(node, Concatenation):
        parts = node.nodes
    elif isinstance(node, Repetition):
        parts = [node.node]
    else:
        raise NotImplementedError(f"unsupported grammar node: {type(node).__name__}")
    return list(
        dict.fromkeys(symbol for part in parts for symbol in _rule_symbols(part))
    )


def _written_alternatives(node: Node) -> Iterator[list[Node]]:
    """The alternatives of every alternation in a rule, but not the orders of a permutation.

    An alternative written several times in one alternation comes as one list.
    """
    if isinstance(node, Alternative) and not node.is_permutation:
        same: dict[str, list[Node]] = {}
        for alternative in node.alternatives:
            same.setdefault(alternative.format_as_spec(), []).append(alternative)
        yield from same.values()
    for child in node.children():
        yield from _written_alternatives(child)


def _bump(item: NonterminalItem | SymbolCountItem, tree_index: int) -> None:
    item["hits"] += 1
    if item["first_tree"] is None:
        item["first_tree"] = tree_index


class GrammarRecorder:
    def __init__(self, grammar: Grammar) -> None:
        self._rules = grammar.rules
        self._start = NonTerminal("<start>")
        self._symbols: dict[
            Symbol, list[Symbol]
        ] = {}  # reachable nonterminal -> symbols of its rule
        todo: list[Symbol] = [self._start]
        while todo:
            symbol = todo.pop()
            if (
                isinstance(symbol, NonTerminal)
                and symbol in self._rules
                and symbol not in self._symbols
            ):
                self._symbols[symbol] = _rule_symbols(self._rules[symbol])
                todo.extend(self._symbols[symbol])

        self._nonterminals: dict[Symbol, NonterminalItem] = {}
        # (nonterminal, symbol, bucket number) -> item
        self._counts: dict[tuple[Symbol, Symbol, int], SymbolCountItem] = {}
        for nonterminal, rule in self._rules.items():
            if nonterminal not in self._symbols:
                continue
            name = nonterminal.format_as_spec()
            self._nonterminals[nonterminal] = {
                "id": name,
                "hits": 0,
                "first_tree": None,
            }
            for symbol in self._symbols[nonterminal]:
                buckets = possible_buckets(rule, symbol)
                if len(buckets) < 2:
                    continue  # no choice, nothing to cover
                text = symbol.format_as_spec()
                for bucket in sorted(buckets):
                    self._counts[nonterminal, symbol, bucket] = {
                        "id": f"{name} -> {text}: {BUCKETS[bucket]}",
                        "rule": name,
                        "symbol": text,
                        "bucket": BUCKETS[bucket],
                        "hits": 0,
                        "first_tree": None,
                    }

    def untracked_alternatives(self) -> list[tuple[str, str]]:
        """(rule, alternative) for the alternatives that symbol counts cannot show to be used.

        Such an alternative permits no bucket that the rule does not also permit
        without it, so every symbol-count item can be covered without using it.
        """
        found = []
        for nonterminal, rule in self._rules.items():
            if nonterminal not in self._symbols:
                continue
            symbols = self._symbols[nonterminal]
            buckets = [possible_buckets(rule, symbol) for symbol in symbols]
            for copies in _written_alternatives(rule):
                if buckets == [
                    possible_buckets(rule, symbol, copies) for symbol in symbols
                ]:
                    found.append(
                        (nonterminal.format_as_spec(), copies[0].format_as_spec())
                    )
        return found

    def check(self, tree: DerivationTree) -> str | None:
        """Why the tree does not fit the grammar, or None if it does."""
        if tree.symbol != self._start:
            return f"root is {tree.symbol.format_as_spec()}, not <start>"
        stack = [tree]
        while stack:
            node = stack.pop()
            for child in node.children:
                if child.symbol.is_terminal:
                    continue
                if child.symbol not in self._rules:
                    return (
                        f"{child.symbol.format_as_spec()} is not defined in the grammar"
                    )
                if child.symbol not in self._symbols.get(node.symbol, ()):
                    return (
                        f"{node.symbol.format_as_spec()} has a child "
                        f"{child.symbol.format_as_spec()} that its rule does not mention"
                    )
            stack.extend(reversed(node.children))
        return None

    def record(self, tree: DerivationTree, tree_index: int) -> None:
        stack = [tree]
        while stack:
            node = stack.pop()
            if node.symbol.is_terminal:
                continue
            stack.extend(node.children)
            _bump(self._nonterminals[node.symbol], tree_index)
            symbols = self._symbols[node.symbol]
            counts = dict.fromkeys(symbols, 0)
            for child in node.children:
                if not isinstance(child.symbol, Terminal):
                    counts[child.symbol] += 1
                    continue
                for symbol in symbols:
                    if isinstance(symbol, Terminal) and accepts(symbol, child.symbol):
                        counts[symbol] += 1
            for symbol, count in counts.items():
                item = self._counts.get((node.symbol, symbol, min(count, 2)))
                if item is not None:
                    _bump(item, tree_index)

    def nonterminal_items(self) -> list[NonterminalItem]:
        return list(self._nonterminals.values())

    def symbol_count_items(self) -> list[SymbolCountItem]:
        return list(self._counts.values())
