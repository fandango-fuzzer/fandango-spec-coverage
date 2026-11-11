"""Nonterminal coverage and symbol-count coverage of a grammar."""

from fandango.language.grammar.nodes.alternative import Alternative
from fandango.language.grammar.nodes.concatenation import Concatenation
from fandango.language.grammar.nodes.non_terminal import NonTerminalNode
from fandango.language.grammar.nodes.repetition import Repetition
from fandango.language.grammar.nodes.terminal import TerminalNode
from fandango.language.symbols.non_terminal import NonTerminal
from fandango.language.symbols.terminal import _compile
from fandango.language.tree_value import TreeValueType

BUCKETS = ("absent", "once", "many")


def possible_buckets(node, symbol):
    """How many `symbol` children `node` can produce: a subset of {0, 1, 2}, 2 = two or more."""
    if isinstance(node, (TerminalNode, NonTerminalNode)):
        return frozenset({1 if node.symbol == symbol else 0})
    if isinstance(node, Alternative):
        return frozenset().union(*(possible_buckets(a, symbol) for a in node.alternatives))
    if isinstance(node, Concatenation):
        return _capped_sum(possible_buckets(n, symbol) for n in node.nodes)
    if isinstance(node, Repetition):  # also Star, Plus, Option
        inner = possible_buckets(node.node, symbol)
        low, high = (0, None) if node.bounds_constraint is not None else (node.min, node.max)
        # With sums capped at 2, three consecutive iteration counts already give every outcome.
        counts = [k for k in (low, low + 1, low + 2) if high is None or k <= high]
        return frozenset().union(*(_capped_sum([inner] * k) for k in counts))
    raise NotImplementedError(f"unsupported grammar node: {type(node).__name__}")


def _capped_sum(bucket_sets):
    totals = {0}
    for buckets in bucket_sets:
        totals = {min(a + b, 2) for a in totals for b in buckets}
    return frozenset(totals)


def accepts(rule_terminal, leaf_terminal):
    """Whether a grammar terminal (literal or regex) accepts the whole value of a tree leaf."""
    rule_value, leaf_value = rule_terminal.value(), leaf_terminal.value()
    bits = TreeValueType.TRAILING_BITS_ONLY
    if rule_value.is_type(bits) or leaf_value.is_type(bits):
        return (rule_value.is_type(bits) and leaf_value.is_type(bits)
                and rule_value.to_int() == leaf_value.to_int())
    word = leaf_value.to_string() if leaf_value.is_type(TreeValueType.STRING) else leaf_value.to_bytes()
    pattern, word = rule_terminal._align_type(word)
    if rule_terminal.is_regex:
        return _compile(pattern).fullmatch(word) is not None
    return pattern == word


def _rule_symbols(node):
    """The distinct symbols of a rule, in order of first appearance."""
    if isinstance(node, (TerminalNode, NonTerminalNode)):
        return [node.symbol]
    if isinstance(node, Alternative):
        parts = node.alternatives
    elif isinstance(node, Concatenation):
        parts = node.nodes
    elif isinstance(node, Repetition):
        parts = [node.node]
    else:
        raise NotImplementedError(f"unsupported grammar node: {type(node).__name__}")
    return list(dict.fromkeys(symbol for part in parts for symbol in _rule_symbols(part)))


def _bump(item, tree_index):
    item["hits"] += 1
    if item["first_tree"] is None:
        item["first_tree"] = tree_index


class GrammarRecorder:
    def __init__(self, grammar):
        self._rules = grammar.rules
        self._start = NonTerminal("<start>")
        self._symbols = {}  # reachable nonterminal -> symbols of its rule
        todo = [self._start]
        while todo:
            nonterminal = todo.pop()
            if nonterminal in self._symbols or nonterminal not in self._rules:
                continue
            self._symbols[nonterminal] = _rule_symbols(self._rules[nonterminal])
            todo.extend(s for s in self._symbols[nonterminal] if not s.is_terminal)

        self._nonterminals = {}  # nonterminal -> item
        self._counts = {}  # (nonterminal, symbol, bucket number) -> item
        self._accepts = {}  # (rule terminal, leaf terminal) -> bool
        for nonterminal, rule in self._rules.items():
            if nonterminal not in self._symbols:
                continue
            name = nonterminal.format_as_spec()
            self._nonterminals[nonterminal] = {"id": name, "hits": 0, "first_tree": None}
            for symbol in self._symbols[nonterminal]:
                buckets = possible_buckets(rule, symbol)
                if len(buckets) < 2:
                    continue  # no choice, nothing to cover
                text = symbol.format_as_spec()
                for bucket in sorted(buckets):
                    self._counts[nonterminal, symbol, bucket] = {
                        "id": f"{name} -> {text}: {BUCKETS[bucket]}", "rule": name, "symbol": text,
                        "bucket": BUCKETS[bucket], "hits": 0, "first_tree": None}

    def check(self, tree):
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
                    return f"{child.symbol.format_as_spec()} is not defined in the grammar"
                if child.symbol not in self._symbols.get(node.symbol, ()):
                    return (f"{node.symbol.format_as_spec()} has a child "
                            f"{child.symbol.format_as_spec()} that its rule does not mention")
            stack.extend(reversed(node.children))
        return None

    def record(self, tree, tree_index):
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
                if not child.symbol.is_terminal:
                    counts[child.symbol] += 1
                    continue
                for symbol in symbols:
                    if symbol.is_terminal and self._accepted(symbol, child.symbol):
                        counts[symbol] += 1
            for symbol, count in counts.items():
                item = self._counts.get((node.symbol, symbol, min(count, 2)))
                if item is not None:
                    _bump(item, tree_index)

    def _accepted(self, rule_terminal, leaf_terminal):
        key = (rule_terminal, leaf_terminal)
        if key not in self._accepts:
            self._accepts[key] = accepts(rule_terminal, leaf_terminal)
        return self._accepts[key]

    def nonterminal_items(self):
        return list(self._nonterminals.values())

    def symbol_count_items(self):
        return list(self._counts.values())
