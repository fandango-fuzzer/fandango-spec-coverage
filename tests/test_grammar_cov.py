from fandango.language.symbols.non_terminal import NonTerminal
from fandango.language.symbols.terminal import Terminal

from fandango_coverage.grammar_cov import GrammarRecorder, accepts
from fandango_coverage.load import load_spec
from helpers import parsed, spec_path


def recorded(name, inputs):
    grammar, _, trees = parsed(name, inputs)
    recorder = GrammarRecorder(grammar)
    for index, tree in enumerate(trees):
        assert recorder.check(tree) is None
        recorder.record(tree, index)
    return recorder


def ids(items):
    return [item["id"] for item in items]


def test_items_for_alternatives_options_and_stars():
    assert ids(recorded("list", []).symbol_count_items()) == [
        "<list> -> <value>: absent",
        "<list> -> <value>: once",
        "<list> -> <value>: many",
        "<list> -> ',': absent",
        "<list> -> ',': once",
        "<list> -> ',': many",
        "<value> -> <number>: absent",
        "<value> -> <number>: once",
        "<value> -> <word>: absent",
        "<value> -> <word>: once",
        "<value> -> <list>: absent",
        "<value> -> <list>: once",
        "<number> -> '1': absent",
        "<number> -> '1': once",
        "<number> -> '2': absent",
        "<number> -> '2': once",
        "<word> -> 'a': absent",
        "<word> -> 'a': once",
        "<word> -> 'b': absent",
        "<word> -> 'b': once",
    ]


def test_items_for_bounded_repetitions():
    # <b>{2,3} and <d>{2} are always "many": no choice, no item.
    assert ids(recorded("reps", []).symbol_count_items()) == [
        "<start> -> <a>: once",
        "<start> -> <a>: many",
        "<start> -> <c>: absent",
        "<start> -> <c>: once",
        "<d> -> r'[dD]': absent",
        "<d> -> r'[dD]': once",
        "<d> -> 'd': absent",
        "<d> -> 'd': once",
    ]


def test_items_for_computed_repetition_get_all_buckets():
    assert ids(recorded("count", []).symbol_count_items())[:3] == [
        "<start> -> <x>: absent",
        "<start> -> <x>: once",
        "<start> -> <x>: many",
    ]


def test_item_fields():
    item = recorded("list", []).symbol_count_items()[3]
    assert item == {
        "id": "<list> -> ',': absent",
        "rule": "<list>",
        "symbol": "','",
        "bucket": "absent",
        "hits": 0,
        "first_tree": None,
    }


def test_symbol_counting():
    items = {
        i["id"]: i for i in recorded("list", ["[1]", "[1,2]"]).symbol_count_items()
    }
    assert sorted(i for i, item in items.items() if item["hits"]) == sorted(
        [
            "<list> -> <value>: once",
            "<list> -> <value>: many",
            "<list> -> ',': absent",
            "<list> -> ',': once",
            "<value> -> <number>: once",
            "<value> -> <word>: absent",
            "<value> -> <list>: absent",
            "<number> -> '1': absent",
            "<number> -> '1': once",
            "<number> -> '2': absent",
            "<number> -> '2': once",
        ]
    )
    assert (
        items["<value> -> <number>: once"]["hits"],
        items["<value> -> <number>: once"]["first_tree"],
    ) == (3, 0)
    assert (
        items["<list> -> <value>: many"]["hits"],
        items["<list> -> <value>: many"]["first_tree"],
    ) == (1, 1)
    assert items["<list> -> <value>: absent"]["first_tree"] is None


def test_a_leaf_counts_for_every_terminal_that_accepts_it():
    # 'd' is accepted by both r'[dD]' and 'd'; 'D' only by the regex.
    items = recorded("reps", ["abbdd", "aabbbcdD"]).symbol_count_items()
    assert [i["id"] for i in items if not i["hits"]] == ["<d> -> r'[dD]': absent"]


def test_nonterminal_items_are_the_reachable_ones_in_spec_order():
    items = recorded("list", ["[1]", "[1,2]"]).nonterminal_items()
    assert items == [
        {"id": "<start>", "hits": 2, "first_tree": 0},
        {"id": "<list>", "hits": 2, "first_tree": 0},
        {"id": "<value>", "hits": 3, "first_tree": 0},
        {"id": "<number>", "hits": 3, "first_tree": 0},
        {"id": "<word>", "hits": 0, "first_tree": None},
    ]


def test_accepts_uses_full_match():
    grammar, _ = load_spec(spec_path("regex"))
    rule_terminal = grammar.rules[NonTerminal("<start>")].symbol
    assert accepts(
        rule_terminal, Terminal("xyy")
    )  # a prefix match would stop after "x"
    assert accepts(rule_terminal, Terminal(b"xyy"))  # bytes leaf, str regex
    assert not accepts(rule_terminal, Terminal("xyz"))
    assert accepts(Terminal("ab"), Terminal("ab"))
    assert not accepts(Terminal("ab"), Terminal("abc"))


def test_check_accepts_a_fitting_tree():
    grammar, _, (tree,) = parsed("list", ["[1,[2]]"])
    assert GrammarRecorder(grammar).check(tree) is None


def test_check_rejects_wrong_root():
    grammar, _, (tree,) = parsed("list", ["[1]"])
    assert (
        GrammarRecorder(grammar).check(tree.children[0])
        == "root is <list>, not <start>"
    )


def test_check_rejects_unknown_nonterminal():
    _, _, (tree,) = parsed("list", ["[1]"])
    grammar, _ = load_spec(spec_path("reps"))
    assert (
        GrammarRecorder(grammar).check(tree) == "<list> is not defined in the grammar"
    )


def test_check_rejects_child_the_rule_does_not_mention():
    _, _, (tree,) = parsed("reps", ["abbdd"])
    grammar, _ = load_spec(spec_path("shuffled"))
    assert (
        GrammarRecorder(grammar).check(tree)
        == "<start> has a child <d> that its rule does not mention"
    )


def untracked(rule):
    grammar, _ = load_spec(spec_path("alternatives"))
    found = GrammarRecorder(grammar).untracked_alternatives()
    return [alternative for name, alternative in found if name == rule]


def test_alternatives_with_the_same_symbols_are_untracked():
    assert untracked("<order>") == ["<a> <b>", "<b> <a>"]


def test_alternative_whose_counts_other_alternatives_also_give_is_untracked():
    # <a> <b> ticks "<a>: once" and "<b>: once", as <a> and <b> do between them.
    assert untracked("<together>") == ["<a> <b>"]
    # <a> alone is "<b>: absent" and "<c>: absent"; the other two give one each.
    assert untracked("<subset>") == ["<a>"]


def test_untracked_alternatives_are_found_inside_groups_and_repetitions():
    assert untracked("<grouped>") == ["<a> <b>", "<b> <a>"]


def test_alternative_with_a_count_of_its_own_is_tracked():
    assert untracked("<shorter>") == []  # <b>: absent / once
    assert untracked("<plain>") == []


def test_an_alternative_written_several_times_counts_as_one():
    assert untracked("<weighted>") == []  # <a> twice only makes it more likely
    assert untracked("<repeated>") == ["<a> <b>", "<b> <a>"]


def test_orders_of_a_permutation_are_not_reported():
    assert untracked("<shuffled>") == []


def test_untracked_alternatives_of_unreachable_rules_are_not_reported():
    assert untracked("<unused>") == []
