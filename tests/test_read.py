from fandango.language.symbols.non_terminal import NonTerminal

from fandango_coverage.lint import Choice, marks, reachable_rules
from helpers import parsed


def read(name, word, nonterminal):
    """What the rule of `nonterminal` reads off its first node in the tree for `word`."""
    grammar, _, (tree,) = parsed(name, [word])
    todo = [tree]
    while todo:
        node = todo.pop()
        if node.symbol == NonTerminal(nonterminal):
            rule = reachable_rules(grammar)[node.symbol]
            return rule.read([child.symbol for child in node.children])
        todo.extend(reversed(node.children))
    raise AssertionError(f"no {nonterminal} in the tree")


def test_children_under_no_choice_are_at_the_top():
    # <list> ::= "[" (<value> ("," <value>)*)? "]": the star is inside the option.
    assert read("list", "[1,2,1]", "<list>") == [
        0,
        Choice((0, 1), [1, Choice((1, 2), [2, 3, 4, 5])]),
        6,
    ]


def test_a_repetition_that_took_no_rounds_has_nothing_under_it():
    assert read("list", "[]", "<list>") == [0, Choice((0, 0), []), 1]
    assert read("list", "[1]", "<list>") == [
        0,
        Choice((0, 1), [1, Choice((1, 0), [])]),
        2,
    ]


def test_a_repetition_inside_another_is_read_once_for_each_of_its_runs():
    # <nested> ::= (<a> <b>*)+ on abbab: two <b>, then one.
    assert read("rounds", "abbab", "<nested>") == [
        Choice((0, 2), [0, Choice((1, 2), [1, 2]), 3, Choice((1, 1), [4])])
    ]


def test_alternatives_inside_a_repetition():
    # <grouped> ::= <c> (<a> <b> | <b> <a>)*
    assert read("alternatives", "3cabba", "<grouped>") == [
        0,
        Choice((0, 2), [Choice(0, [1, 2]), Choice(1, [3, 4])]),
    ]


def test_an_order_of_a_permutation_is_alternatives_inside_each_other():
    assert read("alternatives", "5cab", "<shuffled>") == [
        Choice(2, [0, Choice(7, [1, 2])])
    ]


def test_a_repetition_inside_an_alternative():
    # <either> ::= <a>? <b> | <b> | <c>
    assert read("alternatives", "6b", "<either>") == [
        Choice(0, [Choice((0, 0), []), 0])
    ]


def test_a_repetition_without_a_choice_is_not_a_choice():
    # <start> ::= <a>+ <b>{2,3} <c>? <d>{2}
    assert read("reps", "abbdd", "<start>") == [
        Choice((0, 1), [0]),
        1,
        2,
        Choice((2, 0), []),
        3,
        4,
    ]


def test_the_preferred_reading_counts():
    # <twins> ::= <a>* <a>*: the first leaves the children to the second.
    assert read("rounds", "xaa", "<twins>") == [
        Choice((0, 0), []),
        Choice((1, 2), [0, 1]),
    ]


def test_marks_are_all_the_marks_however_deep():
    assert marks(read("list", "[1,2,1]", "<list>")) == {(0, 1), (1, 2)}
    assert marks(read("alternatives", "5cab", "<shuffled>")) == {2, 7}
