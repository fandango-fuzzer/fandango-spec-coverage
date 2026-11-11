import os
import pickle
import subprocess
import sys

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
    assert [(tree_id, error) for tree_id, _, error in found] == [
        ("a.pickle#0", None),
        ("b/x.pickle#0", None),
        ("b/x.pickle#1", None),
    ]
    assert [tree.to_string() for _, tree, _ in found] == ["[]", "[1]", "[2]"]


def test_iter_trees_reports_corrupt_file(tmp_path):
    (tmp_path / "bad.pickle").write_bytes(b"this is not a pickle")
    [(tree_id, tree, error)] = list(iter_trees(tmp_path))
    assert (tree_id, tree) == ("bad.pickle#0", None)
    assert error.startswith("cannot unpickle: ")


def test_iter_trees_reports_non_tree(tmp_path):
    (tmp_path / "dict.pickle").write_bytes(pickle.dumps({"a": 1}))
    [(tree_id, tree, error)] = list(iter_trees(tmp_path))
    assert (tree_id, tree, error) == (
        "dict.pickle#0",
        None,
        "not a derivation tree: dict",
    )


def test_iter_trees_keeps_trees_before_a_corrupt_tail(tmp_path):
    _, _, (one,) = parsed("list", ["[1]"])
    (tmp_path / "mixed.pickle").write_bytes(pickle.dumps(one) + b"garbage")
    found = list(iter_trees(tmp_path))
    assert [(tree_id, error is None) for tree_id, _, error in found] == [
        ("mixed.pickle#0", True),
        ("mixed.pickle#1", False),
    ]


def test_iter_trees_resets_stale_hashes(tmp_path):
    # A pickle written by a process with another hash seed carries stale cached hashes.
    script = (
        "import pickle, sys; from fandango_coverage.load import load_spec; "
        "g, _ = load_spec(sys.argv[1]); "
        "open(sys.argv[2], 'wb').write(pickle.dumps(g.parse('[1,2]')))"
    )
    for seed in ("1", "2"):  # at least one differs from this process's seed
        subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(spec_path("list")),
                str(tmp_path / f"seed{seed}.pickle"),
            ],
            check=True,
            env={**os.environ, "PYTHONHASHSEED": seed},
        )
    grammar, _ = load_spec(spec_path("list"))
    for _, tree, error in iter_trees(tmp_path):
        assert error is None
        stack = [tree]
        while stack:
            node = stack.pop()
            if not node.symbol.is_terminal:
                assert node.symbol in grammar.rules
            stack.extend(node.children)


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any file")
def test_iter_trees_reports_unreadable_file(tmp_path):
    _, _, (one,) = parsed("list", ["[1]"])
    (tmp_path / "a.pickle").write_bytes(pickle.dumps(one))
    (tmp_path / "b.pickle").write_bytes(pickle.dumps(one))
    (tmp_path / "a.pickle").chmod(0)
    found = list(iter_trees(tmp_path))
    assert [(tree_id, tree is None) for tree_id, tree, _ in found] == [
        ("a.pickle#0", True),
        ("b.pickle#0", False),
    ]
    assert found[0][2].startswith("cannot read: ")
