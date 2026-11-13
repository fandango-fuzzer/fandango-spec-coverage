"""Nonterminal, alternative and symbol-count coverage of a grammar."""

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from itertools import combinations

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

from fandango_coverage.result import AlternativeItem, Item, SymbolCountItem

BUCKETS = ("absent", "once", "many")


def possible_buckets(node: Node, symbol: Symbol) -> frozenset[int]:
    """How many `symbol` children `node` can produce: a subset of {0, 1, 2}, 2 = two or more."""
    if isinstance(node, (TerminalNode, NonTerminalNode)):
        return frozenset({1 if node.symbol == symbol else 0})
    if isinstance(node, Alternative):
        return frozenset[int]().union(
            *(possible_buckets(a, symbol) for a in node.alternatives)
        )
    if isinstance(node, Concatenation):
        return _capped_sum(possible_buckets(n, symbol) for n in node.nodes)
    if isinstance(node, Repetition):  # also Star, Plus, Option
        inner = possible_buckets(node.node, symbol)
        low, high = repetition_bounds(node)
        # With sums capped at 2, three consecutive iteration counts already give every outcome.
        counts = [k for k in (low, low + 1, low + 2) if high is None or k <= high]
        return frozenset[int]().union(*(_capped_sum([inner] * k) for k in counts))
    raise NotImplementedError(f"unsupported grammar node: {type(node).__name__}")


def repetition_bounds(node: Repetition) -> tuple[int, int | None]:
    """The fewest and the most iterations, None for no limit. Computed bounds count as any number."""
    if node.bounds_constraint is not None:
        return 0, None
    return node.min, node.internal_max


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


def reachable_rules(grammar: Grammar) -> dict[Symbol, list[Symbol]]:
    """The nonterminals reachable from <start>, each with the distinct symbols of its
    rule in order of first appearance."""
    symbols: dict[Symbol, list[Symbol]] = {}
    todo: list[Symbol] = [NonTerminal("<start>")]
    while todo:
        symbol = todo.pop()
        if (
            isinstance(symbol, NonTerminal)
            and symbol in grammar.rules
            and symbol not in symbols
        ):
            nodes = NonTerminalNode(symbol, grammar.grammar_settings).descendents(
                grammar, filter_controlflow=True
            )
            symbols[symbol] = list(
                dict.fromkeys(
                    node.symbol
                    for node in nodes
                    if isinstance(node, (TerminalNode, NonTerminalNode))
                )
            )
            todo.extend(symbols[symbol])
    return symbols


def rule_alternatives(rule: Node) -> list[list[Node]]:
    """The alternatives a rule gives a choice between, in spec order, each as the list of its copies.

    An alternative written several times in one alternation (to make it more
    likely) is one alternative. A permutation counts too: Fandango turns it into
    nested alternations, one for each symbol that can come next.
    """
    found: list[list[Node]] = []
    seen: set[int] = set()  # a permutation uses its nodes in several places
    todo = [rule]
    while todo:
        node = todo.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, Alternative):
            same: dict[str, list[Node]] = {}
            for alternative in node.alternatives:
                same.setdefault(alternative.format_as_spec(), []).append(alternative)
            if len(same) > 1:
                found.extend(same.values())
        todo.extend(reversed(node.children()))
    return found


class _Fit:
    """Reads off the children of a node how its rule produced them.

    The rule becomes a regular expression over one character per child, with a
    group around every alternative. If the children fit in several ways, the
    regular expression takes the first.
    """

    def __init__(
        self,
        rule: Node,
        symbols: list[Symbol],
        alternatives: dict[int, AlternativeItem],
        counts: dict[tuple[Symbol, int], SymbolCountItem],
    ) -> None:
        self._rule = rule
        self._symbols = symbols
        self._terminals = [s for s in symbols if isinstance(s, Terminal)]
        self._alternatives = alternatives  # id of an alternative's node -> its item
        self._counts = counts  # (symbol, bucket number) -> its item
        # nonterminal, or the terminals of the rule that accept a leaf -> character
        self._chars: dict[Symbol | tuple[Terminal, ...], str] = {}
        self._regex: re.Pattern[str] | None = None
        self._groups: list[AlternativeItem] = []  # the item of every group

    def covered(self, children: Sequence[DerivationTree]) -> list[Item] | None:
        """The items that `children` cover, or None if the children do not fit the rule."""
        word = "".join(self._char(child.symbol) for child in children)
        if self._regex is None:
            self._groups = []
            self._regex = re.compile(self._pattern(self._rule))
        match = self._regex.fullmatch(word)
        if match is None:
            return None
        groups = zip(self._groups, match.groups(), strict=True)
        # A repeated alternative has a group per copy: count the item once.
        items: list[Item] = list(
            {id(i): i for i, text in groups if text is not None}.values()
        )
        counts = Counter[Symbol]()
        for key, char in self._chars.items():
            for symbol in key if isinstance(key, tuple) else (key,):
                counts[symbol] += word.count(char)
        for symbol in self._symbols:
            bucket = self._counts.get((symbol, min(counts[symbol], 2)))
            if bucket is not None:
                items.append(bucket)
        return items

    def overlapping(self) -> set[frozenset[Terminal]]:
        """Pairs of terminals of the rule that have accepted the same leaf."""
        return {
            frozenset(pair)
            for key in self._chars
            if isinstance(key, tuple)
            for pair in combinations(key, 2)
        }

    def _char(self, symbol: Symbol) -> str:
        key: Symbol | tuple[Terminal, ...] = symbol
        if isinstance(symbol, Terminal):
            key = tuple(t for t in self._terminals if accepts(t, symbol))
        if key not in self._chars:
            self._chars[key] = chr(256 + len(self._chars))
            self._regex = None  # a terminal may accept the new character
        return self._chars[key]

    def _pattern(self, node: Node) -> str:
        if isinstance(node, NonTerminalNode):
            return self._char(node.symbol)
        if isinstance(node, TerminalNode):
            chars = [
                char
                for key, char in self._chars.items()
                if isinstance(key, tuple) and node.symbol in key
            ]
            return f"[{''.join(chars)}]" if chars else "(?!)"  # (?!) never matches
        if isinstance(node, Alternative):
            parts = []
            for alternative in node.alternatives:
                item = self._alternatives.get(id(alternative))
                if item is not None:
                    self._groups.append(item)
                part = self._pattern(alternative)
                parts.append(part if item is None else f"({part})")
            return f"(?:{'|'.join(parts)})"
        if isinstance(node, Concatenation):
            return "".join(self._pattern(n) for n in node.nodes)
        if isinstance(node, Repetition):
            low, high = repetition_bounds(node)
            return f"(?:{self._pattern(node.node)}){{{low},{'' if high is None else high}}}"
        raise NotImplementedError(f"unsupported grammar node: {type(node).__name__}")


def _bump(item: Item, tree_index: int) -> None:
    item["hits"] += 1
    if item["first_tree"] is None:
        item["first_tree"] = tree_index


class GrammarRecorder:
    def __init__(self, grammar: Grammar) -> None:
        self._start = NonTerminal("<start>")
        self._nonterminals: dict[Symbol, Item] = {}
        self._alternatives: list[AlternativeItem] = []
        self._counts: list[SymbolCountItem] = []
        self._fits: dict[Symbol, _Fit] = {}  # reachable nonterminal -> fit of its rule
        reachable = reachable_rules(grammar)
        for nonterminal, rule in grammar.rules.items():
            if nonterminal not in reachable:
                continue
            name = nonterminal.format_as_spec()
            self._nonterminals[nonterminal] = {
                "id": name,
                "hits": 0,
                "first_tree": None,
            }
            alternatives: dict[int, AlternativeItem] = {}
            for number, copies in enumerate(rule_alternatives(rule), start=1):
                text = copies[0].format_as_spec()
                item: AlternativeItem = {
                    "id": f"{name} alternative {number}: {text}",
                    "rule": name,
                    "alternative": text,
                    "hits": 0,
                    "first_tree": None,
                }
                self._alternatives.append(item)
                alternatives.update((id(copy), item) for copy in copies)
            counts: dict[tuple[Symbol, int], SymbolCountItem] = {}
            for symbol in reachable[nonterminal]:
                buckets = possible_buckets(rule, symbol)
                if len(buckets) < 2:
                    continue  # no choice, nothing to cover
                text = symbol.format_as_spec()
                for bucket in sorted(buckets):
                    counts[symbol, bucket] = {
                        "id": f"{name} -> {text}: {BUCKETS[bucket]}",
                        "rule": name,
                        "symbol": text,
                        "bucket": BUCKETS[bucket],
                        "hits": 0,
                        "first_tree": None,
                    }
            self._counts.extend(counts.values())
            self._fits[nonterminal] = _Fit(
                rule, reachable[nonterminal], alternatives, counts
            )

    def record(self, tree: DerivationTree, tree_index: int) -> str | None:
        """Count the tree. If it does not fit the grammar, count nothing and return why."""
        if tree.symbol != self._start:
            return f"root is {tree.symbol.format_as_spec()}, not <start>"
        hit: list[Item] = []
        stack = [tree]
        while stack:
            node = stack.pop()
            if node.symbol.is_terminal:
                continue
            fit = self._fits.get(node.symbol)
            if fit is None:
                return f"{node.symbol.format_as_spec()} is not defined in the grammar"
            covered = fit.covered(node.children)
            if covered is None:
                return f"{node.symbol.format_as_spec()} has children that do not fit its rule"
            hit.append(self._nonterminals[node.symbol])
            hit.extend(covered)
            stack.extend(reversed(node.children))
        for item in hit:
            _bump(item, tree_index)
        return None

    def nonterminal_items(self) -> list[Item]:
        return list(self._nonterminals.values())

    def overlapping_terminals(self) -> set[frozenset[Terminal]]:
        """Pairs of terminals of one rule that the trees showed to accept the same leaf."""
        return set[frozenset[Terminal]]().union(
            *(fit.overlapping() for fit in self._fits.values())
        )

    def alternative_items(self) -> list[AlternativeItem]:
        return self._alternatives

    def symbol_count_items(self) -> list[SymbolCountItem]:
        return self._counts
