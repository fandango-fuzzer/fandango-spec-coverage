"""The rules of a grammar as automata that read the children of a node.

A tree stores the children of every node, not the alternatives that produced
them. The automaton of a rule tells whether a sequence of children fits the
rule, and which alternatives produced it. An alternative is ambiguous if some
sequence of children fits its rule both with and without it: `lint` warns
about those.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence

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
from fandango.language.tree_value import TreeValueType

Run = tuple[int, frozenset[int]]  # a state, and the alternatives entered on the way


def accepts(rule_terminal: Terminal, leaf_terminal: Terminal) -> bool:
    """Whether a grammar terminal (literal or regex) accepts the whole value of a tree leaf."""
    rule_value, leaf_value = rule_terminal.value(), leaf_terminal.value()
    bits = TreeValueType.TRAILING_BITS_ONLY
    if rule_value.is_type(bits) or leaf_value.is_type(bits):
        return rule_value == leaf_value
    # A leaf parsed from bytes holds bytes where the grammar has a string, and the
    # other way around: compare with the leaf's own string or bytes, not its TreeValue.
    word = (
        leaf_value.to_string()
        if leaf_value.is_type(TreeValueType.STRING)
        else leaf_value.to_bytes()
    )
    if not rule_terminal.is_regex:
        return rule_value == word
    pattern, word = rule_terminal._align_type(word)
    return _compile(pattern).fullmatch(word) is not None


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


class Rule:
    """The rule of a nonterminal, as a nondeterministic automaton that reads the children of a node.

    States are numbers; 0 is the start. A move carries the symbol of the child
    it reads, the number of the alternative it enters, or None if it does
    neither. The moves of a state are in order of preference: an earlier
    alternative before a later one, one more round of a repetition before none.

    Fandango's own graph of a grammar (GrammarGraph, for protocols) does not
    serve here: it walks trees that still have a node for every alternative and
    repetition, as its parser can keep them. A pickled tree has only the children.
    """

    def __init__(self, rule: Node, symbols: list[Symbol]) -> None:
        self.symbols = symbols  # distinct, in order of first appearance
        self.alternatives = rule_alternatives(rule)
        self._number = {
            id(copy): number
            for number, copies in enumerate(self.alternatives)
            for copy in copies
        }
        self._terminals = [s for s in symbols if isinstance(s, Terminal)]
        self._moves: list[list[tuple[Symbol | int | None, int]]] = [[]]
        self._end = self._build(rule, 0)
        # The symbols that one child was found to count as. A literal is such a child.
        self._kinds = {self._kind(t) for t in self._terminals if not t.is_regex}

    def _state(self) -> int:
        self._moves.append([])
        return len(self._moves) - 1

    def _build(self, node: Node, start: int) -> int:
        """Add the states and moves that read `node` from `start`; returns the state after it."""
        if isinstance(node, (TerminalNode, NonTerminalNode)):
            end = self._state()
            self._moves[start].append((node.symbol, end))
            return end
        if isinstance(node, Alternative):
            end = self._state()
            for alternative in node.alternatives:
                inside = self._state()
                self._moves[start].append((self._number.get(id(alternative)), inside))
                self._moves[self._build(alternative, inside)].append((None, end))
            return end
        if isinstance(node, Concatenation):
            for part in node.nodes:
                start = self._build(part, start)
            return start
        if isinstance(node, Repetition):  # also Star, Plus, Option
            # Computed bounds count as any number of rounds.
            computed = node.bounds_constraint is not None
            low, high = (0, None) if computed else (node.min, node.internal_max)
            for _ in range(low):
                start = self._build(node.node, start)
            end = self._state()
            if high is None:  # any number of further rounds
                self._moves[self._build(node.node, start)].append((None, start))
            for _ in range(0 if high is None else high - low):
                after = self._build(node.node, start)
                self._moves[start].append((None, end))
                start = after
            self._moves[start].append((None, end))
            return end
        raise NotImplementedError(f"unsupported grammar node: {type(node).__name__}")

    def counts(self, symbol: Symbol) -> set[int]:
        """How many `symbol` the rule can give one node: a subset of {0, 1, 2}, 2 = two or more."""
        seen = {(0, 0)}  # state, capped count
        todo = list(seen)
        while todo:
            state, count = todo.pop()
            for label, target in self._moves[state]:
                reached = (target, min(count + (label == symbol), 2))
                if reached not in seen:
                    seen.add(reached)
                    todo.append(reached)
        return {count for state, count in seen if state == self._end}

    def _kind(self, symbol: Symbol) -> tuple[Symbol, ...]:
        """The symbols of the rule that a child of `symbol` counts as."""
        if isinstance(symbol, Terminal):
            return tuple(t for t in self._terminals if accepts(t, symbol))
        return (symbol,)

    def _free(self, runs: Iterable[Run]) -> dict[int, frozenset[int]]:
        """The runs after any moves that read no child, in order of preference.

        Of the runs that reach a state, only the preferred one is kept.
        """
        found: dict[int, frozenset[int]] = {}
        todo = list(runs)[::-1]
        while todo:
            state, entered = todo.pop()
            if state in found:
                continue
            found[state] = entered
            for label, target in reversed(self._moves[state]):
                if label is None:
                    todo.append((target, entered))
                elif isinstance(label, int):
                    todo.append((target, entered | {label}))
        return found

    def read(
        self, children: Sequence[Symbol]
    ) -> tuple[frozenset[int], Counter[Symbol]] | None:
        """How the rule produced children of these symbols, or None if it cannot.

        Returns the numbers of the alternatives used, and how many children count
        as each symbol. If the children fit in several ways, the preferred one counts.
        """
        kinds = [self._kind(child) for child in children]
        self._kinds.update(kinds)
        runs = self._free([(0, frozenset())])
        for kind in kinds:
            runs = self._free(
                (target, entered)
                for state, entered in runs.items()
                for label, target in self._moves[state]
                if label in kind
            )
        if self._end not in runs:
            return None
        return runs[self._end], Counter(symbol for kind in kinds for symbol in kind)

    def ambiguous(self) -> list[int]:
        """The numbers of the alternatives that some children fit the rule both with and without.

        Two terminals can read the same child if they have been found to: a
        literal that a regex accepts, or a leaf of a tree that was read. Whether
        two regexes overlap is not decided from the grammar.
        """
        # symbol of a child -> the symbols it can also count as; None: no child left
        alike: dict[Symbol | None, list[Symbol | None]] = {None: [None]}
        for a in self.symbols:
            alike[a] = [
                b
                for b in self.symbols
                if a == b or any(a in kind and b in kind for kind in self._kinds)
            ]
        return [
            number
            for number in range(len(self.alternatives))
            if self._ambiguous(number, alike)
        ]

    def _steps(
        self, state: int, alternative: int
    ) -> dict[Symbol | None, set[tuple[bool, int]]]:
        """What can come next in `state`: for the symbol of each possible next child
        (None: no child left), whether `alternative` is entered before it, and the
        state after it."""
        steps = defaultdict[Symbol | None, set[tuple[bool, int]]](set)
        seen = {(state, False)}
        todo = list(seen)
        while todo:
            at, entered = todo.pop()
            if at == self._end:
                steps[None].add((entered, at))
            for label, target in self._moves[at]:
                if isinstance(label, Symbol):
                    steps[label].add((entered, target))
                elif (free := (target, entered or label == alternative)) not in seen:
                    seen.add(free)
                    todo.append(free)
        return steps

    def _ambiguous(
        self, alternative: int, alike: Mapping[Symbol | None, list[Symbol | None]]
    ) -> bool:
        """Two runs read the same children; the first must enter the alternative
        and the second must not."""
        steps = {}
        seen = {(0, 0, False)}  # state of each run, whether the first has entered
        todo = list(seen)
        while todo:
            first, second, entered = todo.pop()
            for state in (first, second):
                if state not in steps:
                    steps[state] = self._steps(state, alternative)
            for symbol, nexts in steps[first].items():
                for enters, first_next in nexts:
                    for other in alike[symbol]:
                        for avoided, second_next in steps[second].get(other, ()):
                            if avoided:
                                continue  # the second run would enter the alternative
                            if symbol is None and (entered or enters):
                                return True
                            both = (first_next, second_next, entered or enters)
                            if symbol is not None and both not in seen:
                                seen.add(both)
                                todo.append(both)
        return False


def reachable_rules(grammar: Grammar) -> dict[Symbol, Rule]:
    """The rule of every nonterminal reachable from <start>, in the order of the spec."""
    symbols: dict[Symbol, list[Symbol]] = {}  # nonterminal -> symbols of its rule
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
    return {
        nonterminal: Rule(rule, symbols[nonterminal])
        for nonterminal, rule in grammar.rules.items()
        if nonterminal in symbols
    }


def lint(rules: Mapping[Symbol, Rule]) -> list[str]:
    """One warning for every ambiguous alternative; empty if there is none."""
    return [
        f"{nonterminal.format_as_spec()}: the children of a node do not always tell "
        f"whether the alternative {rule.alternatives[number][0].format_as_spec()} "
        "was used; give it a nonterminal of its own"
        for nonterminal, rule in rules.items()
        for number in rule.ambiguous()
    ]
