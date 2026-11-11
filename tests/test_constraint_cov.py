import os
import subprocess
import sys

from fandango_coverage.constraint_cov import ConstraintRecorder
from fandango_coverage.load import iter_trees
from helpers import parsed, spec_path


def recorded(name, inputs):
    _, constraints, trees = parsed(name, inputs)
    recorder = ConstraintRecorder(constraints)
    for index, tree in enumerate(trees):
        recorder.record(tree, index)
    return recorder.items()


def rows(items):
    return [
        (i["path"], i["kind"], i["true"], i["false"], i["vacuous"], i["state"])
        for i in items
    ]


def test_counts_for_every_node():
    assert rows(recorded("constraints", ["", "1a", "3"])) == [
        ("constraint 1", "forall", 1, 1, 1, "both"),
        ("constraint 1 / forall / body", "expression", 1, 1, 0, "both"),
        ("constraint 2", "disjunction", 2, 1, 0, "both"),
        ("constraint 2 / or / operand 1", "comparison", 2, 1, 0, "both"),
        ("constraint 2 / or / operand 2", "comparison", 0, 3, 0, "only-false"),
        ("constraint 3", "exists", 1, 0, 2, "only-true"),
        ("constraint 3 / exists / body", "comparison", 1, 0, 0, "only-true"),
        ("constraint 4", "conjunction", 3, 0, 0, "only-true"),
        ("constraint 4 / and / operand 1", "comparison", 3, 0, 0, "only-true"),
        ("constraint 4 / and / operand 2", "comparison", 3, 0, 0, "only-true"),
    ]


def test_quantifier_over_nothing_is_vacuous_and_its_body_never_runs():
    by_path = {i["path"]: i for i in recorded("constraints", [""])}
    assert by_path["constraint 1"]["state"] == "never"
    assert by_path["constraint 1"]["vacuous"] == 1
    assert by_path["constraint 1 / forall / body"]["state"] == "never"
    assert (
        by_path["constraint 3"]["state"] == "never"
    )  # exists over nothing: vacuous, not false


def test_first_tree_indices():
    by_path = {i["path"]: i for i in recorded("constraints", ["", "1a", "3"])}
    assert (
        by_path["constraint 1"]["first_true"],
        by_path["constraint 1"]["first_false"],
    ) == (1, 2)
    assert (
        by_path["constraint 2 / or / operand 2"]["first_true"],
        by_path["constraint 2 / or / operand 2"]["first_false"],
    ) == (None, 0)


def test_id_is_path_and_text():
    item = recorded("constraints", [])[1]
    assert item["text"] == "small(<n>)"
    assert item["id"] == "constraint 1 / forall / body: small(<n>)"


def test_same_tree_twice_is_counted_twice():
    assert rows(recorded("constraints", ["1a", "1a"]))[1] == (
        "constraint 1 / forall / body",
        "expression",
        2,
        0,
        0,
        "only-true",
    )


def test_repetition_bounds_constraint():
    assert rows(recorded("count", ["2xx"])) == [
        ("constraint 1", "repetition", 1, 0, 0, "only-true")
    ]


def test_repetition_bounds_is_vacuous_without_that_repetition():
    _, constraints, _ = parsed("count", [])
    _, _, (other_tree,) = parsed("list", ["[1]"])
    recorder = ConstraintRecorder(constraints)
    recorder.record(other_tree, 0)
    assert rows(recorder.items()) == [("constraint 1", "repetition", 0, 0, 1, "never")]


def test_repetition_bounds_on_trees_pickled_by_another_process(tmp_path):
    # Fandango builds repetition ids from hash(spec file name), which differs between processes.
    script = (
        "import pickle, sys; from fandango_coverage.load import load_spec; "
        "g, _ = load_spec(sys.argv[1]); "
        "open(sys.argv[2], 'wb').write(pickle.dumps(g.parse('2xx')))"
    )
    for seed in ("1", "2"):  # at least one differs from this process's seed
        subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(spec_path("count")),
                str(tmp_path / f"seed{seed}.pickle"),
            ],
            check=True,
            env={**os.environ, "PYTHONHASHSEED": seed},
        )
    _, constraints, _ = parsed("count", [])
    recorder = ConstraintRecorder(constraints)
    for index, (_, tree, _) in enumerate(iter_trees(tmp_path)):
        recorder.record(tree, index)
    assert rows(recorder.items()) == [
        ("constraint 1", "repetition", 2, 0, 0, "only-true")
    ]
