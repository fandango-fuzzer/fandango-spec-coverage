import pytest
from fandango.language.symbols.terminal import Terminal

from fandango_coverage.lint import ambiguous_alternatives, lint_grammar
from fandango_coverage.load import load_spec
from helpers import spec_path


@pytest.fixture(scope="module")
def grammar():
    return load_spec(spec_path("alternatives"))[0]


@pytest.fixture(scope="module")
def ambiguous(grammar):
    found = ambiguous_alternatives(grammar)
    return lambda rule: [alternative for name, alternative in found if name == rule]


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


def test_an_alternative_written_several_times_is_not_ambiguous_with_itself(ambiguous):
    assert ambiguous("<weighted>") == []


def test_orders_of_a_permutation_are_checked_like_other_alternatives(ambiguous):
    assert ambiguous("<shuffled>") == []  # the children tell every order apart
    # <a> <b> may be an order of the permutation or the second alternative.
    assert ambiguous("<mixed>") == ["(<a> <b> | <b> <a>)", "<a> <b>", "<a> <b>"]


def test_two_regexes_are_ambiguous_once_they_are_known_to_overlap(grammar, ambiguous):
    assert ambiguous("<regexes>") == []  # not decided from the spec alone
    overlapping = [
        frozenset([Terminal.from_symbol('r"[a-m]"'), Terminal.from_symbol('r"[k-z]"')])
    ]
    found = ambiguous_alternatives(grammar, overlapping)
    assert [a for rule, a in found if rule == "<regexes>"] == ["r'[a-m]'", "r'[k-z]'"]


def test_unreachable_rules_are_not_checked(ambiguous):
    assert ambiguous("<unused>") == []


def test_lint_grammar_gives_one_warning_per_finding(grammar):
    warnings = lint_grammar(grammar)
    assert len(warnings) == 14
    assert warnings[0] == (
        "<either>: the children of a node do not always tell whether the alternative "
        "<a>? <b> was used; give it a nonterminal of its own"
    )


def test_lint_grammar_of_a_clean_spec():
    assert lint_grammar(load_spec(spec_path("list"))[0]) == []
