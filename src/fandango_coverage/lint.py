"""Find alternatives whose use a derivation tree cannot always tell.

A tree stores the children of every node, not the alternatives that produced
them. An alternative is ambiguous if some sequence of children fits its rule
both with and without it. This module needs only a grammar; it measures nothing.
"""

from collections import defaultdict
from collections.abc import Collection

from fandango.language.grammar.grammar import Grammar
from fandango.language.grammar.nodes.alternative import Alternative
from fandango.language.grammar.nodes.concatenation import Concatenation
from fandango.language.grammar.nodes.node import Node
from fandango.language.grammar.nodes.non_terminal import NonTerminalNode
from fandango.language.grammar.nodes.repetition import Repetition
from fandango.language.grammar.nodes.terminal import TerminalNode
from fandango.language.symbols.symbol import Symbol
from fandango.language.symbols.terminal import Terminal

from fandango_coverage.grammar_cov import (
    accepts,
    reachable_rules,
    repetition_bounds,
    rule_alternatives,
)


def lint_grammar(
    grammar: Grammar, overlapping: Collection[frozenset[Symbol]] = ()
) -> list[str]:
    """One warning per problem found in the grammar; empty if there is none.

    `overlapping` are pairs of terminals known to accept the same leaf.
    """
    return [
        f"{rule}: the children of a node do not always tell whether the alternative "
        f"{alternative} was used; give it a nonterminal of its own"
        for rule, alternative in ambiguous_alternatives(grammar, overlapping)
    ]


def ambiguous_alternatives(
    grammar: Grammar, overlapping: Collection[frozenset[Symbol]] = ()
) -> list[tuple[str, str]]:
    """(rule, alternative) for every ambiguous alternative of a rule reachable from <start>.

    Two terminals count as accepting the same leaf if they are equal, if one is
    a regex that accepts the other, a literal, or if they are a pair in
    `overlapping`. Whether two regexes overlap is not decided from the grammar:
    pass the pairs that trees have shown to.
    """
    found: list[tuple[str, str]] = []
    reachable = reachable_rules(grammar)
    for nonterminal, rule in grammar.rules.items():
        alternatives = rule_alternatives(rule)
        if nonterminal in reachable and alternatives:
            symbols = reachable[nonterminal]
            automaton = _Automaton(rule, alternatives, symbols, overlapping)
            found.extend(
                (nonterminal.format_as_spec(), copies[0].format_as_spec())
                for number, copies in enumerate(alternatives)
                if automaton.ambiguous(number)
            )
    return found


def _alike(a: Symbol, b: Symbol, overlapping: Collection[frozenset[Symbol]]) -> bool:
    """Whether one child can count as both `a` and `b`."""
    if a == b or frozenset((a, b)) in overlapping:
        return True
    if not (isinstance(a, Terminal) and isinstance(b, Terminal)):
        return False
    return (a.is_regex and not b.is_regex and accepts(a, b)) or (
        b.is_regex and not a.is_regex and accepts(b, a)
    )


class _Automaton:
    """A rule as a nondeterministic automaton that reads the children of a node.

    States are numbers; 0 is the start. A move carries the symbol of the child
    it reads, the number of the alternative it enters, or None if it does neither.
    """

    def __init__(
        self,
        rule: Node,
        alternatives: list[list[Node]],
        symbols: list[Symbol],
        overlapping: Collection[frozenset[Symbol]],
    ) -> None:
        self._number = {
            id(copy): number
            for number, copies in enumerate(alternatives)
            for copy in copies
        }
        self._moves: list[list[tuple[Symbol | int | None, int]]] = [[]]
        self._end = self._build(rule, 0)
        # symbol of a child -> the symbols it can also count as; None: no child left
        self._alike: dict[Symbol | None, list[Symbol | None]] = {None: [None]}
        for a in symbols:
            self._alike[a] = [b for b in symbols if _alike(a, b, overlapping)]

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
        if isinstance(node, Repetition):
            low, high = repetition_bounds(node)
            for _ in range(low):
                start = self._build(node.node, start)
            end = self._state()
            self._moves[start].append((None, end))
            if high is None:  # any number of further rounds
                self._moves[self._build(node.node, start)].append((None, start))
            for _ in range(0 if high is None else high - low):
                start = self._build(node.node, start)
                self._moves[start].append((None, end))
            return end
        raise NotImplementedError(f"unsupported grammar node: {type(node).__name__}")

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

    def ambiguous(self, alternative: int) -> bool:
        """Whether some children fit the rule both with and without `alternative`.

        Two runs of the automaton read the same children; the first must enter
        the alternative and the second must not.
        """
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
                    for other in self._alike[symbol]:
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
