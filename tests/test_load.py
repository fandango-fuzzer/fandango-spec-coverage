import os
import pickle

import pytest
from fandango.language.symbols.non_terminal import NonTerminal

from fandango_coverage.load import SpecError, iter_trees, load_spec
from helpers import parsed, spec_path


def test_load_spec_returns_grammar_and_constraints():
    grammar, constraints = load_spec(spec_path("constraints"))
    assert NonTerminal("<start>") in grammar.rules
    assert [type(c).__name__ for c in constraints] == [
        "ForallConstraint",
        "DisjunctionConstraint",
        "ExistsConstraint",
        "ConjunctionConstraint",
    ]


def test_load_spec_drops_soft_constraints():
    _, constraints = load_spec(spec_path("soft"))
    assert [type(c).__name__ for c in constraints] == ["ComparisonConstraint"]


def test_load_spec_rejects_broken_spec(tmp_path):
    bad = tmp_path / "bad.fan"
    bad.write_text("<start> ::= \n")
    with pytest.raises(SpecError):
        load_spec(bad)


def test_load_spec_rejects_missing_file(tmp_path):
    with pytest.raises(SpecError):
        load_spec(tmp_path / "nope.fan")


def test_iter_trees_order_ids_and_filter(tmp_path):
    _, _, (one, two, three) = parsed("list", ["[1]", "[2]", "[]"])
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "x.pickle").write_bytes(pickle.dumps(one) + pickle.dumps(two))
    (tmp_path / "a.pickle").write_bytes(pickle.dumps(three))
    (tmp_path / "notes.txt").write_text("not a tree")
    found = list(iter_trees(tmp_path))
    assert [(tree_id, tree.to_string()) for tree_id, tree in found] == [
        ("a.pickle#0", "[]"),
        ("b/x.pickle#0", "[1]"),
        ("b/x.pickle#1", "[2]"),
    ]


def test_iter_trees_reads_numbers_in_names_in_number_order(tmp_path):
    (tree,) = parsed("list", ["[]"])[2]
    names = [
        "iter2/fandango-9999.pickle",
        "iter2/fandango-10000.pickle",
        "iter10/fandango-0000.pickle",
    ]
    for name in names:
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_bytes(pickle.dumps(tree))
    assert [tree_id for tree_id, _ in iter_trees(tmp_path)] == [
        f"{name}#0" for name in names
    ]


def test_iter_trees_reports_corrupt_file(tmp_path):
    (tmp_path / "bad.pickle").write_bytes(b"this is not a pickle")
    [(tree_id, error)] = list(iter_trees(tmp_path))
    assert tree_id == "bad.pickle#0"
    assert error.startswith("cannot unpickle: ")


def test_iter_trees_reports_non_tree(tmp_path):
    (tmp_path / "dict.pickle").write_bytes(pickle.dumps({"a": 1}))
    assert list(iter_trees(tmp_path)) == [
        ("dict.pickle#0", "not a derivation tree: dict")
    ]


def test_iter_trees_keeps_trees_before_a_corrupt_tail(tmp_path):
    _, _, (one,) = parsed("list", ["[1]"])
    (tmp_path / "mixed.pickle").write_bytes(pickle.dumps(one) + b"garbage")
    found = list(iter_trees(tmp_path))
    assert [(tree_id, isinstance(tree, str)) for tree_id, tree in found] == [
        ("mixed.pickle#0", False),
        ("mixed.pickle#1", True),
    ]


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any file")
def test_iter_trees_reports_unreadable_file(tmp_path):
    _, _, (one,) = parsed("list", ["[1]"])
    (tmp_path / "a.pickle").write_bytes(pickle.dumps(one))
    (tmp_path / "b.pickle").write_bytes(pickle.dumps(one))
    (tmp_path / "a.pickle").chmod(0)
    found = list(iter_trees(tmp_path))
    assert [(tree_id, isinstance(tree, str)) for tree_id, tree in found] == [
        ("a.pickle#0", True),
        ("b.pickle#0", False),
    ]
    assert found[0][1].startswith("cannot read: ")
