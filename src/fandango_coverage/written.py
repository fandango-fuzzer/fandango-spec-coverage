"""A spec as Fandango writes it out, and where in that text each of its parts is.

This is not the text of the .fan file: comments and layout are gone, and the
grammar comes first, then the constraints, then the code.
"""

from collections.abc import Collection, Iterable, Sequence

from fandango.constraints.constraint import Constraint
from fandango.constraints.repetition_bounds import RepetitionBoundsConstraint
from fandango.language.grammar.grammar import Grammar
from fandango.language.grammar.nodes.node import Node
from fandango.language.symbols.symbol import Symbol

from fandango_coverage.constraint_cov import operands

Place = list[int]  # in the text: the first character, and the one after the last


class Written:
    def __init__(
        self,
        grammar: Grammar,
        reachable: Collection[Symbol],
        constraints: Iterable[Constraint],
    ) -> None:
        """Write out the rules of the `reachable` nonterminals, and the constraints."""
        self.text = ""
        # id() of a nonterminal (the grammar's own), a grammar node or a constraint
        # -> where it is written
        self.places: dict[int, Place] = {}
        for nonterminal, rule in grammar.rules.items():
            if nonterminal in reachable:
                (line,) = self.lines([grammar.get_repr_for_rule(nonterminal)])
                self.places[id(nonterminal)] = line
                self._note(line, [rule])
        self.text += "\n"
        for constraint in constraints:
            if not isinstance(constraint, RepetitionBoundsConstraint):
                (line,) = self.lines(["where " + constraint.format_as_spec()])
                self._note(line, [constraint])
            # Computed bounds are written with their repetition, not as a "where".
            elif id(constraint.repetition_node) in self.places:
                self.places[id(constraint)] = self.places[
                    id(constraint.repetition_node)
                ]

    def lines(self, lines: Sequence[str]) -> list[Place]:
        """Write lines at the end of the text; returns where each went, less its indentation."""
        places = []
        for line in lines:
            start = len(self.text) + len(line) - len(line.lstrip())
            self.text += line + "\n"
            places.append([start, len(self.text) - 1])
        return places

    def _note(
        self,
        within: Place,
        parts: Sequence[Node] | Sequence[Constraint],
        look: bool = True,
    ) -> None:
        """Note where in `within` each of `parts` is written, and what each is made of.

        They are looked for one after the other, as Fandango writes them. One
        that is not written out as such, like an order of a permutation, counts
        as written where the whole is, and so does all it is made of: for
        these, `look` is False.
        """
        after = within[0]
        for part in parts:
            text = part.format_as_spec()
            start = self.text.find(text, after, within[1]) if look else -1
            place = within
            if start >= 0:
                after = start + len(text)
                place = [start, after]
            self.places[id(part)] = place
            self._note(
                place,
                part.children() if isinstance(part, Node) else operands(part),
                start >= 0,
            )
