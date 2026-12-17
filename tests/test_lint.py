import pytest
from fandango.language.symbols.non_terminal import NonTerminal

from fandango_coverage.lint import lint, lint_converters, reachable_rules
from fandango_coverage.load import load_spec
from helpers import spec_path


def ambiguous_alternatives(rules):
    """A function that gives the ambiguous alternatives of a rule."""

    def of_rule(name):
        rule = rules[NonTerminal(name)]
        return [
            rule.alternatives[mark].format_as_spec()
            for mark in rule.ambiguous()
            if isinstance(mark, int)  # the others are repetitions
        ]

    return of_rule


@pytest.fixture(scope="module")
def ambiguous():
    return ambiguous_alternatives(
        reachable_rules(load_spec(spec_path("alternatives"))[0])
    )


def test_alternatives_the_children_tell_apart_are_fine(ambiguous):
    for rule in ("<start>", "<order>", "<subset>", "<grouped>", "<counted>"):
        assert ambiguous(rule) == []


def test_alternatives_that_can_give_the_same_children_are_ambiguous(ambiguous):
    assert ambiguous("<either>") == ["<a>? <b>", "<b>"]  # a lone <b> fits both


def test_alternatives_that_can_both_give_no_children_are_ambiguous(ambiguous):
    assert ambiguous("<blank>") == ["<a>*", "<b>*"]


def test_a_literal_that_a_regex_of_the_rule_accepts_is_ambiguous(ambiguous):
    assert ambiguous("<overlap>") == ["r'[dD]'", "'d'"]


def test_ambiguity_across_rounds_of_a_repetition_and_between_groups(ambiguous):
    # <a> <a> is one round of the second or two of the first; <c>? may give
    # nothing; a <b> may come from either group.
    assert ambiguous("<twice>") == ["<a>", "<a> <a>", "<b>", "<c>?", "<b>"]


def test_an_alternative_written_several_times_is_ambiguous_with_its_copies(ambiguous):
    assert ambiguous("<weighted>") == ["<a>", "<a>"]


def test_orders_of_a_permutation_are_checked_like_other_alternatives(ambiguous):
    assert ambiguous("<shuffled>") == []  # the children tell every order apart
    # <a> <b> may be an order of the permutation or the second alternative.
    assert ambiguous("<mixed>") == ["[[<a> <b>]]", "<a> <b>", "<a> <b>"]


def test_two_regexes_are_not_checked_against_each_other(ambiguous):
    assert ambiguous("<regexes>") == []  # though both accept "k"


def test_unreachable_rules_are_not_rules(ambiguous):
    with pytest.raises(KeyError):
        ambiguous("<unused>")


def test_lint_gives_one_warning_per_finding():
    warnings = lint(reachable_rules(load_spec(spec_path("alternatives"))[0]))
    assert len(warnings) == 22
    assert warnings[2] == (
        "<either>: the children of a node do not always tell whether the alternative "
        "<a>? <b> was used; give it a nonterminal of its own"
    )


def test_repetitions_that_can_share_children_are_ambiguous():
    # <nested> is fine; either <a>* of <twins> may have produced an <a>.
    assert (
        lint(reachable_rules(load_spec(spec_path("rounds"))[0]))
        == [
            "<twins>: the children of a node do not always tell how many rounds the "
            "repetition <a>* took; give it a nonterminal of its own"
        ]
        * 2
    )


def test_a_repetition_in_an_ambiguous_alternative_is_ambiguous_too():
    # A lone <b> is <a>? <b> with no <a>, or the alternative <b> without any <a>?.
    warnings = lint(reachable_rules(load_spec(spec_path("alternatives"))[0]))
    assert (
        "<either>: the children of a node do not always tell how many rounds the "
        "repetition <a>? took; give it a nonterminal of its own"
    ) in warnings


def test_a_repetition_that_only_repeats_another_one_is_reported():
    warnings = lint(reachable_rules(load_spec(spec_path("roundabout"))[0]))
    # One warning each, and none about how many rounds these took.
    # Not reported: (<a>{2})* and (<a> <b>*)*.
    # The alternation of <r0> has parentheses of its own: none are added.
    assert [
        w.replace(" only repeats a repetition; write ", " -> ") for w in warnings
    ] == [
        "<r1>: the repetition (<a>*)? -> <a>* instead",
        "<r2>: the repetition (<a>+)? -> <a>* instead",
        "<r3>: the repetition (<a>?)* -> <a>* instead",
        "<r4>: the repetition (<a>+)* -> <a>* instead",
        "<r5>: the repetition (<a>+)+ -> <a>+ instead",
        "<r8>: the repetition ((<a> <b>)+)? -> (<a> <b>)* instead",
        "<r9>: the repetition (((<a>?)+)?)* -> <a>* instead",  # three inside each other
        "<r0>: the repetition ((<a> | <b>)+)? -> (<a> | <b>)* instead",
    ]
    assert warnings[0] == (
        "<r1>: the repetition (<a>*)? only repeats a repetition; write <a>* instead"
    )


def test_lint_of_a_clean_spec():
    assert lint(reachable_rules(load_spec(spec_path("list"))[0])) == []


def test_converters_must_go_both_ways():
    # Fine: <both> and <both_up> are made from each other, <left> and <two> too,
    # and <random> is made from no nonterminal.
    warnings = lint_converters(load_spec(spec_path("converters"))[0].generators)
    assert [w.split(", but ")[0] for w in warnings] == [
        "<none> is converted from <none_up>",  # which has no converter
        "<constant> is converted from <constant_up>",  # made from nothing
        "<other> is converted from <other_up>",  # made from <both> instead
        "<other_up> is converted from <both>",
        "<two> is converted from <right>",  # used twice, reported once
    ]
    assert warnings[0] == (
        "<none> is converted from <none_up>, but not back; "
        "give <none_up> a converter that uses <none>: <none_up> ::= ... := f(<none>)"
    )
