import pickle

from fandango.language.symbols.non_terminal import NonTerminal
from fandango.language.symbols.terminal import Terminal

from fandango_coverage.grammar_cov import GrammarRecorder
from fandango_coverage.lint import accepts, reachable_rules
from fandango_coverage.load import load_spec
from helpers import parsed, spec_path


def recorded(name, inputs, k=3):
    grammar, _, trees = parsed(name, inputs)
    recorder = GrammarRecorder(reachable_rules(grammar), {}, k)
    for index, tree in enumerate(trees):
        assert recorder.record(tree, index) is None
    return recorder


def ids(items):
    return [item["id"] for item in items]


def repetitions(name, inputs):
    """(hits, first tree) of every repetition item of a spec, by id."""
    items = recorded(name, inputs).items()["repetitions"]
    return {item["id"]: (item["hits"], item["first_tree"]) for item in items}


def test_items_for_options_and_stars():
    assert list(repetitions("list", [])) == [
        "<list> repetition 1: (<value> (',' <value>)*)?: none",
        "<list> repetition 1: (<value> (',' <value>)*)?: once",
        "<list> repetition 2: (',' <value>)*: none",
        "<list> repetition 2: (',' <value>)*: once",
        "<list> repetition 2: (',' <value>)*: many",
    ]


def test_items_for_bounded_repetitions():
    # <b>{2,3} and <d>{2} always take several rounds: no choice, no item.
    assert list(repetitions("reps", [])) == [
        "<start> repetition 1: <a>+: once",
        "<start> repetition 1: <a>+: many",
        "<start> repetition 3: <c>?: none",
        "<start> repetition 3: <c>?: once",
    ]


def test_computed_repetition_may_take_any_number_of_rounds():
    assert [i.rsplit(": ", 1)[1] for i in repetitions("count", [])] == [
        "none",
        "once",
        "many",
    ]


def test_item_fields():
    item = recorded("list", []).items()["repetitions"][2]
    assert item == {
        "id": "<list> repetition 2: (',' <value>)*: none",
        "rule": "<list>",
        "repetition": "(',' <value>)*",
        "rounds": "none",
        "hits": 0,
        "first_tree": None,
        "at": None,
    }


def test_rounds_are_counted_for_every_node():
    # The last tree has two lists, both with several values.
    assert repetitions("list", ["[]", "[1]", "[1,2]", "[1,2,[1,2,1]]"]) == {
        "<list> repetition 1: (<value> (',' <value>)*)?: none": (1, 0),
        "<list> repetition 1: (<value> (',' <value>)*)?: once": (4, 1),
        # In "[]" the inner repetition is not reached: it takes no rounds only in "[1]".
        "<list> repetition 2: (',' <value>)*: none": (1, 1),
        "<list> repetition 2: (',' <value>)*: once": (1, 2),
        "<list> repetition 2: (',' <value>)*: many": (2, 3),
    }


def test_a_repetition_inside_another_counts_for_each_of_its_runs():
    # One node: two rounds of the outer repetition, with two <b> and then one.
    assert repetitions("rounds", ["abbab"]) == {
        "<nested> repetition 1: (<a> <b>*)+: once": (0, None),
        "<nested> repetition 1: (<a> <b>*)+: many": (1, 0),
        "<nested> repetition 2: <b>*: none": (0, None),
        "<nested> repetition 2: <b>*: once": (1, 0),
        "<nested> repetition 2: <b>*: many": (1, 0),
        "<twins> repetition 1: <a>*: none": (0, None),
        "<twins> repetition 1: <a>*: once": (0, None),
        "<twins> repetition 1: <a>*: many": (0, None),
        "<twins> repetition 2: <a>*: none": (0, None),
        "<twins> repetition 2: <a>*: once": (0, None),
        "<twins> repetition 2: <a>*: many": (0, None),
    }


def test_a_repetition_takes_no_more_rounds_than_it_has_to():
    # Either <a>* may have produced the children: the first leaves them to the second.
    hit = {i for i, (hits, _) in repetitions("rounds", ["xaa"]).items() if hits}
    assert hit == {
        "<twins> repetition 1: <a>*: none",
        "<twins> repetition 2: <a>*: many",
    }


def test_nonterminal_items_are_the_reachable_ones_in_spec_order():
    items = recorded("list", ["[1]", "[1,2]"]).items()["nonterminals"]
    assert items == [
        {"id": "<start>", "hits": 2, "first_tree": 0, "at": None},
        {"id": "<list>", "hits": 2, "first_tree": 0, "at": None},
        {"id": "<value>", "hits": 3, "first_tree": 0, "at": None},
        {"id": "<number>", "hits": 3, "first_tree": 0, "at": None},
        {"id": "<word>", "hits": 0, "first_tree": None, "at": None},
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


def test_accepts_a_literal_whatever_the_leaf_was_parsed_from():
    # A tree parsed from bytes holds bytes where the grammar has a string.
    assert accepts(Terminal("ab"), Terminal(b"ab"))
    assert accepts(Terminal(b"ab"), Terminal("ab"))
    assert not accepts(Terminal("ab"), Terminal(b"abc"))
    # Fandango turns a string into bytes as UTF-8, and bytes into a string as Latin-1.
    assert accepts(Terminal("\u00e9"), Terminal(b"\xc3\xa9"))
    assert accepts(Terminal(b"\xe9"), Terminal("\u00e9"))


def test_accepts_a_bit_only_as_that_bit():
    assert accepts(Terminal(1), Terminal(1))
    assert not accepts(Terminal(1), Terminal(0))
    assert not accepts(Terminal("\x01"), Terminal(1))
    assert not accepts(Terminal(1), Terminal("\x01"))


def rejected(grammar, tree):
    """Why the tree does not fit the grammar; nothing of it may have been counted."""
    recorder = GrammarRecorder(reachable_rules(grammar), {})
    reason = recorder.record(tree, 0)
    for items in recorder.items().values():
        assert not any(item["hits"] for item in items)
    assert not any(recorder.paths().values())
    return reason


def test_record_accepts_a_fitting_tree():
    grammar, _, (tree,) = parsed("list", ["[1,[2]]"])
    assert GrammarRecorder(reachable_rules(grammar), {}).record(tree, 0) is None


def test_record_rejects_wrong_root():
    grammar, _, (tree,) = parsed("list", ["[1]"])
    assert rejected(grammar, tree.children[0]) == "root is <list>, not <start>"


def test_record_rejects_unknown_nonterminal():
    _, _, (tree,) = parsed("list", ["[1]"])
    grammar, _ = load_spec(spec_path("reps"))
    assert rejected(grammar, tree) == "<start> has children that do not fit its rule"


def test_record_rejects_a_root_the_grammar_does_not_find():
    grammar, _, (tree,) = parsed("list", ["[1]"])
    tree = pickle.loads(pickle.dumps(tree))  # symbols of its own
    # A tree pickled by an older Fandango carries the hashes of another process.
    tree.symbol._hash_cache = hash(tree.symbol) + 1
    assert rejected(grammar, tree) == "<start> is not defined in the grammar"


def test_record_rejects_child_the_rule_does_not_mention():
    _, _, (tree,) = parsed("reps", ["abbdd"])
    grammar, _ = load_spec(spec_path("shuffled"))
    assert rejected(grammar, tree) == "<start> has children that do not fit its rule"


def test_record_rejects_children_in_a_number_the_rule_does_not_allow():
    grammar, _, (tree,) = parsed("reps", ["abbdd"])
    tree.set_children(tree.children[:-1])  # <start> has no alternatives, but two <d>
    assert rejected(grammar, tree) == "<start> has children that do not fit its rule"


def test_children_that_do_not_fit_are_rejected_without_trying_every_way():
    # Tried one way after the other, there are more ways than time to read these.
    grammar, _, (tree,) = parsed("nested", ["a" * 60 + "b"])
    tree.set_children(tree.children[:-1])  # without the <b>
    assert rejected(grammar, tree) == "<start> has children that do not fit its rule"


def alternatives(inputs):
    """The hits of every alternative item of the `alternatives` spec, by id."""
    items = recorded("alternatives", inputs).items()["alternatives"]
    return {item["id"]: item["hits"] for item in items}


def used(inputs):
    return [
        i for i, hits in alternatives(inputs).items() if hits and "<start>" not in i
    ]


def test_alternative_items():
    assert recorded("list", []).items()["alternatives"] == [
        {
            "id": f"{rule} alternative {number}: {text}",
            "rule": rule,
            "alternative": text,
            "hits": 0,
            "first_tree": None,
            "at": None,
        }
        for rule, number, text in [
            ("<value>", 1, "<number>"),
            ("<value>", 2, "<word>"),
            ("<value>", 3, "<list>"),
            ("<number>", 1, "'1'"),
            ("<number>", 2, "'2'"),
            ("<word>", 1, "'a'"),
            ("<word>", 2, "'b'"),
        ]
    ]


def test_alternatives_are_numbered_through_all_alternations_of_a_rule():
    assert [i for i in alternatives([]) if i.startswith("<twice>")] == [
        "<twice> alternative 1: <a>",
        "<twice> alternative 2: <a> <a>",
        "<twice> alternative 3: <b>",
        "<twice> alternative 4: <c>?",
        "<twice> alternative 5: <b>",
    ]


def test_alternatives_are_told_apart_by_the_order_of_the_children():
    assert used(["1ab"]) == ["<order> alternative 1: <a> <b>"]
    assert used(["1ba"]) == ["<order> alternative 2: <b> <a>"]


def test_alternatives_are_told_apart_by_what_comes_with_a_symbol():
    assert used(["2a"]) == ["<subset> alternative 1: <a>"]
    assert used(["2ac"]) == ["<subset> alternative 3: <a> <c>"]


def test_alternatives_are_told_apart_by_the_number_of_repetitions():
    assert used(["0aa"]) == ["<counted> alternative 1: <a>{2}"]
    assert used(["0aaa"]) == ["<counted> alternative 2: <a>{3}"]


def test_alternatives_inside_a_repetition_count_once_per_node():
    hits = alternatives(["3cabbaab", "3c"])
    assert hits["<grouped> alternative 1: <a> <b>"] == 1
    assert hits["<grouped> alternative 2: <b> <a>"] == 1


def test_alternative_hits_and_first_tree():
    items = recorded("alternatives", ["1ba", "1ab", "1ab"]).items()["alternatives"]
    item = next(i for i in items if i["id"] == "<order> alternative 1: <a> <b>")
    assert (item["hits"], item["first_tree"]) == (2, 1)


def test_of_an_alternative_written_several_times_only_the_first_is_counted():
    assert [i for i in alternatives([]) if i.startswith("<weighted>")] == [
        "<weighted> alternative 1: <a>",
        "<weighted> alternative 2: <a>",
        "<weighted> alternative 3: <b>",
    ]
    assert used(["4a"]) == ["<weighted> alternative 1: <a>"]


def test_orders_of_a_permutation_are_alternatives():
    # Fandango turns [[<a> <b> <c>]] into nested alternations: first symbol, then the rest.
    assert [i for i in alternatives([]) if i.startswith("<shuffled>")] == [
        "<shuffled> alternative 1: <a> [[<b> <c>]]",
        "<shuffled> alternative 2: <b> [[<a> <c>]]",
        "<shuffled> alternative 3: <c> [[<a> <b>]]",
        "<shuffled> alternative 4: <b> <c>",
        "<shuffled> alternative 5: <c> <b>",
        "<shuffled> alternative 6: <a> <c>",
        "<shuffled> alternative 7: <c> <a>",
        "<shuffled> alternative 8: <a> <b>",
        "<shuffled> alternative 9: <b> <a>",
    ]
    assert used(["5cab"]) == [
        "<shuffled> alternative 3: <c> [[<a> <b>]]",
        "<shuffled> alternative 8: <a> <b>",
    ]


def test_children_that_fit_two_alternatives_count_for_the_first():
    assert used(["6b"]) == ["<either> alternative 1: <a>? <b>"]
    assert used(["7"]) == ["<blank> alternative 1: <a>*"]


def test_a_leaf_that_two_terminals_accept_fits_either():
    assert used(["8d"]) == ["<overlap> alternative 1: r'[dD]'"]
    assert used(["8D"]) == ["<overlap> alternative 1: r'[dD]'"]
    assert used(["8e"]) == ["<overlap> alternative 3: 'e'"]


def test_a_leaf_of_a_new_kind_is_fitted_after_others_have_been_seen():
    hits = alternatives(["8e", "8D", "8d"])  # one recorder for all three
    assert [hits[i] for i in hits if i.startswith("<overlap>")] == [2, 0, 1]


def test_record_rejects_children_that_do_not_fit_the_rule():
    _, _, (tree,) = parsed("alternatives", ["1ab"])
    grammar, _ = load_spec(spec_path("swapped"))
    assert rejected(grammar, tree) == "<order> has children that do not fit its rule"


def paths(name, inputs, k=3):
    """The ids of the covered paths of a spec, by kind."""
    covered = recorded(name, inputs, k).paths()
    return {kind: {item["id"] for item in items} for kind, items in covered.items()}


def alt_paths(name, inputs, k=3):
    return {
        kind: found
        for kind, found in paths(name, inputs, k).items()
        if kind.startswith("alt_paths_")
    }


ONCE = "<list> repetition 1: (<value> (',' <value>)*)?: once"
NONE = "<list> repetition 2: (',' <value>)*: none"
NUMBER = "<value> alternative 1: <number>"
ONE = "<number> alternative 1: '1'"


def test_a_path_is_a_chain_of_choices():
    # <start> has no choice and is skipped; <list> gives two steps on one branch.
    assert alt_paths("list", ["[1]"]) == {
        "alt_paths_2": {f"{ONCE} → {NONE}", f"{ONCE} → {NUMBER}", f"{NUMBER} → {ONE}"},
        "alt_paths_3": {f"{ONCE} → {NUMBER} → {ONE}"},
    }


def test_a_choice_follows_the_one_above_it_on_its_own_branch():
    start = "<start> alternative 1: <pair>"
    star = "<pair> repetition 1: (',' <item>)*: once"
    a, b = "<item> alternative 1: 'a'", "<item> alternative 2: 'b'"
    # The first <item> is under no choice of <pair>: it follows what is above <pair>.
    assert alt_paths("branches", ["a,b"]) == {
        "alt_paths_2": {f"{start} → {a}", f"{start} → {star}", f"{star} → {b}"},
        "alt_paths_3": {f"{start} → {star} → {b}"},
    }


def test_every_run_of_a_repetition_inside_another_gives_its_own_paths():
    start = "<start> alternative 1: <nested>"
    outer = "<nested> repetition 1: (<a> <b>*)+: many"
    inner = "<nested> repetition 2: <b>*"
    assert alt_paths("rounds", ["abbab"]) == {
        "alt_paths_2": {
            f"{start} → {outer}",
            f"{outer} → {inner}: many",
            f"{outer} → {inner}: once",
        },
        "alt_paths_3": {
            f"{start} → {outer} → {inner}: many",
            f"{start} → {outer} → {inner}: once",
        },
    }


def test_path_kinds_go_from_2_to_k():
    assert paths("list", ["[1]"], k=1) == {}
    assert list(alt_paths("list", ["[1]"], k=2)) == ["alt_paths_2"]
    assert paths("list", ["[1]"], k=5)["alt_paths_5"] == set()  # no chain is that long


def test_a_path_counts_the_trees_that_contain_it():
    items = recorded("list", ["[2]", "[1,1]", "[1]"]).paths()["alt_paths_2"]
    item = next(i for i in items if i["id"] == f"{NUMBER} → {ONE}")
    assert item == {"id": f"{NUMBER} → {ONE}", "hits": 2, "first_tree": 1, "at": None}


def test_a_very_deep_tree_is_recorded():
    assert paths("list", ["[" * 600 + "]" * 600])["alt_paths_2"] == {
        f"{ONCE} → {NONE}",
        f"{ONCE} → <value> alternative 3: <list>",
        f"<value> alternative 3: <list> → {ONCE}",
        "<value> alternative 3: <list> → <list> repetition 1: (<value> (',' <value>)*)?: none",
    }


def test_plain_paths_are_chains_of_nonterminals():
    covered = paths("list", ["[1]"])
    assert covered["paths_2"] == {
        "<start> → <list>",
        "<list> → <value>",
        "<value> → <number>",
    }
    assert covered["paths_3"] == {
        "<start> → <list> → <value>",
        "<list> → <value> → <number>",
    }
    assert list(covered) == ["alt_paths_2", "alt_paths_3", "paths_2", "paths_3"]


def test_what_is_counted_for_a_length_does_not_depend_on_k():
    deep = ["[[[[1]]]]"]
    assert paths("list", deep, k=5)["alt_paths_3"] == paths("list", deep)["alt_paths_3"]
    assert paths("list", deep, k=5)["paths_3"] == paths("list", deep)["paths_3"]
    four = paths("list", deep, k=4)["alt_paths_4"]
    assert four == paths("list", deep, k=6)["alt_paths_4"]
    assert f"{ONCE} → <value> alternative 3: <list> → {ONCE} → {NUMBER}" in four
