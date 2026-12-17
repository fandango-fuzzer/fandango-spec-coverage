"""The rules of a grammar as automata that read the children of a node.

A tree stores the children of every node, not the alternatives and repetitions
that produced them. The automaton of a rule tells whether a sequence of
children fits the rule, which alternatives produced it, and in how many rounds
of its repetitions. That is ambiguous if some sequence of children fits the
rule both with and without it: `lint` warns about those.

`lint_converters` warns about nonterminals converted from others (`:=`), but
not back.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import NamedTuple

from fandango.language.grammar.grammar import Grammar
from fandango.language.grammar.literal_generator import LiteralGenerator
from fandango.language.grammar.nodes.alternative import Alternative
from fandango.language.grammar.nodes.concatenation import Concatenation
from fandango.language.grammar.nodes.node import Node
from fandango.language.grammar.nodes.non_terminal import NonTerminalNode
from fandango.language.grammar.nodes.repetition import (
    Option,
    Plus,
    Repetition,
    Star,
)
from fandango.language.grammar.nodes.terminal import TerminalNode
from fandango.language.symbols.non_terminal import NonTerminal
from fandango.language.symbols.symbol import Symbol
from fandango.language.symbols.terminal import Terminal, _compile
from fandango.language.tree_value import TreeValueType

# What a run can pass: an alternative (its number), or a repetition taking some
# rounds (its number, and 0, 1, or 2 for two or more rounds).
Mark = int | tuple[int, int]
ENTER = "enter"  # the label of a move into an alternative, or into a repetition with a choice


class Choice(NamedTuple):
    """A choice made in a node: an alternative used, or a repetition taking some rounds."""

    mark: Mark
    # the choices and the children (by position) directly under it, in order
    under: "list[Choice | int]"


Read = list[Choice | int]  # the choices and children under no choice, in order


class Passed(NamedTuple):
    """The labels of the moves a run took, the last one first."""

    label: Symbol | Mark | str
    before: "Passed | None"


Run = tuple[int, Passed | None]  # a state, and what was passed on the way


def marks(read: Read) -> set[Mark]:
    """Every mark in what was read, however deep."""
    found: set[Mark] = set()
    todo = list(read)
    while todo:
        part = todo.pop()
        if isinstance(part, Choice):
            found.add(part.mark)
            todo.extend(part.under)
    return found


def accepts(rule_terminal: Terminal, leaf_terminal: Terminal) -> bool:
    """Whether a grammar terminal (literal or regex) accepts the whole value of a tree leaf."""
    rule_value, leaf_value = rule_terminal.value(), leaf_terminal.value()
    bits = TreeValueType.TRAILING_BITS_ONLY
    if rule_value.is_type(bits) or leaf_value.is_type(bits):
        return rule_value == leaf_value
    # A leaf parsed from bytes holds bytes where the grammar has a string, and the
    # other way around. Compared with the leaf's own str or bytes, a TreeValue turns
    # itself into that type, as Fandango's parser does. Turning both into one type
    # is not the same beyond ASCII: str to bytes is UTF-8, bytes to str is Latin-1.
    word = (
        leaf_value.to_string()
        if leaf_value.is_type(TreeValueType.STRING)
        else leaf_value.to_bytes()
    )
    if not rule_terminal.is_regex:
        return rule_value == word
    pattern, word = rule_terminal._align_type(word)
    return _compile(pattern).fullmatch(word) is not None


def bounds(node: Repetition) -> tuple[int, int | None]:
    """The fewest and the most rounds of a repetition, None for no limit."""
    if node.bounds_constraint is not None:
        return 0, None  # computed bounds count as any number of rounds
    return node.min, node.internal_max


def rounds(node: Repetition) -> list[int]:
    """The numbers of rounds a repetition can take, 2 standing for two or more."""
    low, high = bounds(node)
    most = 2 if high is None else min(high, 2)
    return list(range(min(low, 2), most + 1))


def rule_choices(rule: Node) -> tuple[list[Node], list[Repetition]]:
    """The alternatives a rule gives a choice between, and its repetitions, each in spec order.

    A permutation counts too: Fandango turns it into nested alternations, one
    for each symbol that can come next.
    """
    alternatives: list[Node] = []
    repetitions: list[Repetition] = []
    seen: set[int] = set()  # a permutation uses its nodes in several places
    todo = [rule]
    while todo:
        node = todo.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, Alternative):
            alternatives.extend(node.alternatives)
        elif isinstance(node, Repetition):  # also Star, Plus, Option
            repetitions.append(node)
        todo.extend(reversed(node.children()))
    return alternatives, repetitions


class Rule:
    """The rule of a nonterminal, as a nondeterministic automaton that reads the children of a node.

    States are numbers; 0 is the start. A move carries the symbol of the child
    it reads, ENTER where a choice begins, the mark it passes where the choice
    ends (an alternative it leaves, a repetition it leaves after some rounds),
    or None. The moves of a state are in order of preference: an earlier
    alternative before a later one, leaving a repetition before one more round
    of it.
    """

    def __init__(self, rule: Node, symbols: list[Symbol]) -> None:
        self.symbols = symbols  # distinct, in order of first appearance
        self.alternatives, self.repetitions = rule_choices(rule)
        self._alternative = {id(node): n for n, node in enumerate(self.alternatives)}
        self._repetition = {id(node): n for n, node in enumerate(self.repetitions)}
        self._terminals = [s for s in symbols if isinstance(s, Terminal)]
        self._moves: list[list[tuple[Symbol | Mark | str | None, int]]] = [[]]
        self._end = self._build(rule, 0)
        # The symbols that one child can count as, as far as known: a literal is such a child.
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
                mark = self._alternative[id(alternative)]
                self._moves[start].append((ENTER, inside))
                self._moves[self._build(alternative, inside)].append((mark, end))
            return end
        if isinstance(node, Concatenation):
            for part in node.nodes:
                start = self._build(part, start)
            return start
        if isinstance(node, Repetition):  # also Star, Plus, Option
            low, high = bounds(node)
            number = self._repetition[id(node)]
            choice = len(rounds(node)) > 1  # otherwise there is nothing to mark
            # Without a limit, rounds beyond the last one built are all "two or more".
            last = max(low, 2) if high is None else high
            if choice:
                entered = self._state()
                self._moves[start].append((ENTER, entered))
                start = entered
            end = self._state()
            for done in range(last + 1):
                state = start
                if done >= low:  # leaving comes first: no round is taken for nothing
                    left = (number, min(done, 2)) if choice else None
                    self._moves[state].append((left, end))
                if done < last:
                    start = self._build(node.node, state)
                elif high is None:  # any number of further rounds
                    self._moves[self._build(node.node, state)].append((None, state))
            return end
        raise NotImplementedError(f"unsupported grammar node: {type(node).__name__}")

    def _kind(self, symbol: Symbol) -> tuple[Symbol, ...]:
        """The symbols of the rule that a child of `symbol` counts as."""
        if isinstance(symbol, Terminal):
            return tuple(t for t in self._terminals if accepts(t, symbol))
        return (symbol,)

    def _free(
        self, runs: Iterable[Run]
    ) -> tuple[list[tuple[Symbol, Run]], dict[int, Passed | None]]:
        """Follow the moves that read no child, in order of preference.

        Returns the moves that read a child, as the symbol read and the run after
        it, and for every state reached what the preferred run to it passed.
        Of the runs that reach a state, only the preferred one goes on.
        """
        reading: list[tuple[Symbol, Run]] = []
        found: dict[int, Passed | None] = {}
        # What is left to do, the next on top: read a child (the symbol), or visit a state.
        todo: list[tuple[Symbol | None, Run]] = [
            (None, run) for run in reversed(list(runs))
        ]
        while todo:
            symbol, (state, passed) = todo.pop()
            if symbol is not None:
                reading.append((symbol, (state, passed)))
            elif state not in found:
                found[state] = passed
                for label, target in reversed(self._moves[state]):
                    after = passed if label is None else Passed(label, passed)
                    read = label if isinstance(label, Symbol) else None
                    todo.append((read, (target, after)))
        return reading, found

    def read(self, children: Sequence[Symbol]) -> Read | None:
        """How the rule produced children of these symbols, or None if it cannot.

        Returns the alternatives used and the rounds its repetitions took, each
        with what is under it. If the children fit in several ways, the
        preferred one counts.
        """
        kinds = [self._kind(child) for child in children]
        reading, found = self._free([(0, None)])
        for kind in kinds:
            reading, found = self._free(
                run for symbol, run in reading if symbol in kind
            )
        if self._end not in found:
            return None
        labels = []
        passed = found[self._end]
        while passed is not None:
            labels.append(passed.label)
            passed = passed.before
        inside: list[Read] = [[]]  # what is being read into, the innermost last
        position = 0
        for label in reversed(labels):
            if isinstance(label, Symbol):  # a child
                inside[-1].append(position)
                position += 1
            elif isinstance(label, str):  # ENTER
                inside.append([])
            else:
                under = inside.pop()
                inside[-1].append(Choice(label, under))
        return inside[0]

    def ambiguous(self) -> list[Mark]:
        """The marks that some children fit the rule both with and without.

        Two terminals can read the same child if one is a literal that the
        other, a regex, accepts. Whether two regexes overlap is not decided.
        """
        # symbol of a child -> the symbols it can also count as; None: no child left
        alike: dict[Symbol | None, list[Symbol | None]] = {None: [None]}
        for a in self.symbols:
            alike[a] = [
                b
                for b in self.symbols
                if a == b or any(a in kind and b in kind for kind in self._kinds)
            ]
        marks: list[Mark] = list(range(len(self.alternatives)))
        for number, repetition in enumerate(self.repetitions):
            if len(rounds(repetition)) > 1:
                marks += [(number, taken) for taken in rounds(repetition)]
        return [mark for mark in marks if self._ambiguous(mark, alike)]

    def _steps(
        self, state: int, mark: Mark
    ) -> dict[Symbol | None, set[tuple[bool, int]]]:
        """What can come next in `state`: for the symbol of each possible next child
        (None: no child left), whether `mark` is passed before it, and the state
        after it."""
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
                elif (free := (target, entered or label == mark)) not in seen:
                    seen.add(free)
                    todo.append(free)
        return steps

    def _ambiguous(
        self, mark: Mark, alike: Mapping[Symbol | None, list[Symbol | None]]
    ) -> bool:
        """Two runs read the same children; the first must pass the mark and the
        second must not."""
        steps = {}
        seen = {
            (0, 0, False)
        }  # state of each run, whether the first has passed the mark
        todo = list(seen)
        while todo:
            first, second, entered = todo.pop()
            for state in (first, second):
                if state not in steps:
                    steps[state] = self._steps(state, mark)
            for symbol, nexts in steps[first].items():
                for enters, first_next in nexts:
                    for other in alike[symbol]:
                        for avoided, second_next in steps[second].get(other, ()):
                            if avoided:
                                continue  # the second run would pass the mark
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


# The repetitions that have an operator of their own, by their bounds.
OPERATORS = {(0, 1): Option, (0, None): Star, (1, None): Plus}


def _nested(rule: Rule) -> list[tuple[list[int], str]]:
    """The repetitions of a rule that only repeat another one, like `(<a>+)?`.

    For each, the numbers of the two repetitions (or more, if they go on like
    that), and the one repetition they come to: here `<a>*`.
    """
    found: list[tuple[list[int], str]] = []
    inner: set[int] = set()
    for number, node in enumerate(rule.repetitions):
        chain = [number]
        low, high = bounds(node)
        body = node.node
        while (
            node.bounds_constraint is None
            and (low, high) in OPERATORS
            and isinstance(body, Repetition)
            and body.bounds_constraint is None
            and bounds(body) in OPERATORS
        ):
            inner_low, inner_high = bounds(body)
            low, high = low * inner_low, 1 if high == inner_high == 1 else None
            chain.append(rule.repetitions.index(body))
            body = body.node
        if len(chain) > 1 and number not in inner:
            inner.update(chain)
            # The one repetition, built so that Fandango prints it, parentheses and all.
            single = OPERATORS[low, high](body, [])
            found.append((chain, single.format_as_spec()))
    return found


def lint(rules: Mapping[Symbol, Rule]) -> list[str]:
    """What the children of a node do not always tell, and what is written in a
    roundabout way: one warning for each; empty if there is none."""
    warnings = []
    for nonterminal, rule in rules.items():
        name = nonterminal.format_as_spec()
        marks = rule.ambiguous()
        nested = _nested(rule)
        told = {number for chain, _ in nested for number in chain}  # warned about below
        unclear = [
            f"whether the alternative {rule.alternatives[mark].format_as_spec()} was used"
            for mark in marks
            if isinstance(mark, int)
        ] + [
            f"how many rounds the repetition {rule.repetitions[number].format_as_spec()} took"
            for number in dict.fromkeys(m[0] for m in marks if isinstance(m, tuple))
            if number not in told
        ]
        warnings += [
            f"{name}: the children of a node do not always tell {what}; "
            "give it a nonterminal of its own"
            for what in unclear
        ]
        warnings += [
            f"{name}: the repetition {rule.repetitions[chain[0]].format_as_spec()} "
            f"only repeats a repetition; write {single} instead"
            for chain, single in nested
        ]
    return warnings


def lint_converters(generators: Mapping[NonTerminal, LiteralGenerator]) -> list[str]:
    """The nonterminals that are converted from others (`:=`), but not back: one
    warning for each pair; empty if there is none.

    Fandango needs the way back to parse: the input has the target only, and the
    sources are derived from it."""
    sources = {
        target: list(dict.fromkeys(n.symbol for n in generator.nonterminals.values()))
        for target, generator in generators.items()
    }
    return [
        f"{to} is converted from {source}, but not back; "
        f"give {source} a converter that uses {to}: {source} ::= ... := f({to})"
        for target, its_sources in sources.items()
        for symbol in its_sources
        if target not in sources.get(symbol, [])
        for to, source in [(target.format_as_spec(), symbol.format_as_spec())]
    ]
