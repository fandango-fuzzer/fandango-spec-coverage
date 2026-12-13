import pytest
from fandango.errors import FandangoValueError

from fandango_coverage.constraint_cov import ConstraintRecorder
from fandango_coverage.load import load_spec
from helpers import parsed, spec_path


def recorded(name, inputs):
    _, constraints, trees = parsed(name, inputs)
    recorder = ConstraintRecorder(constraints, {})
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
        ("constraint 3", "exists", 1, 2, 0, "both"),  # false where there is no <w>
        ("constraint 3 / exists / body", "comparison", 1, 0, 0, "only-true"),
        ("constraint 4", "conjunction", 3, 0, 0, "only-true"),
        ("constraint 4 / and / operand 1", "comparison", 3, 0, 0, "only-true"),
        ("constraint 4 / and / operand 2", "comparison", 3, 0, 0, "only-true"),
    ]


def test_what_every_tree_of_the_spec_fulfils_must_hold():
    # A "where", and all that an "and" or a "forall" that must hold is made of.
    assert [i["path"] for i in recorded("constraints", []) if not i["must_hold"]] == [
        "constraint 2 / or / operand 1",
        "constraint 2 / or / operand 2",
        "constraint 3 / exists / body",
    ]


def test_forall_over_nothing_is_vacuous_and_its_body_never_runs():
    by_path = {i["path"]: i for i in recorded("constraints", [""])}
    assert by_path["constraint 1"]["state"] == "never"
    assert by_path["constraint 1"]["vacuous"] == 1
    assert by_path["constraint 1 / forall / body"]["state"] == "never"


def test_exists_over_nothing_is_false_as_in_fandango():
    by_path = {i["path"]: i for i in recorded("constraints", [""])}
    assert by_path["constraint 3"]["state"] == "only-false"
    assert by_path["constraint 3 / exists / body"]["state"] == "never"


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


def test_equal_instances_of_a_tree_are_counted_each_and_evaluated_once():
    _, constraints, trees = parsed("constraints", ["111a", "111a"])
    variables = constraints[0].statement.global_variables
    small, calls = variables["small"], []
    variables["small"] = lambda x: calls.append(str(x)) or small(x)
    recorder = ConstraintRecorder(constraints, {})
    for index, tree in enumerate(trees):
        recorder.record(tree, index)
    by_path = {i["path"]: i for i in recorder.items()}
    assert by_path["constraint 1 / forall / body"]["true"] == 6  # three in each tree
    assert calls == ["1", "1"]  # once for each tree


def test_what_a_node_is_made_of_is_counted_for_equal_instances_too():
    # Fandango keeps the result of the "and" for an instance: its operands are
    # not asked again for an equal one, unless the "and" really runs.
    assert rows(recorded("equal", ["111"])) == [
        ("constraint 1", "forall", 1, 0, 0, "only-true"),
        ("constraint 1 / forall / body", "conjunction", 3, 0, 0, "only-true"),
        (
            "constraint 1 / forall / body / and / operand 1",
            "comparison",
            3,
            0,
            0,
            "only-true",
        ),
        (
            "constraint 1 / forall / body / and / operand 2",
            "comparison",
            3,
            0,
            0,
            "only-true",
        ),
    ]


def test_repetition_bounds_constraint():
    assert rows(recorded("count", ["2xx"])) == [
        ("constraint 1", "repetition", 1, 0, 0, "only-true")
    ]


def test_repetition_bounds_are_checked_as_fandango_checks_them():
    def recorded_with(keep):
        """The counts for "<n> <x>{int(<n>)}" on the tree of "2xx", with some children only."""
        _, constraints, (tree,) = parsed("count", ["2xx"])
        tree.set_children(keep(tree.children))
        recorder = ConstraintRecorder(constraints, {})
        recorder.record(tree, 0)
        return rows(recorder.items())[0][2:]  # true, false, vacuous, state

    assert recorded_with(lambda c: c) == (1, 0, 0, "only-true")
    assert recorded_with(lambda c: c[:2]) == (0, 1, 0, "only-false")  # one <x> for "2"
    # Without a round, Fandango takes the bound to be zero and does not look further.
    assert recorded_with(lambda c: c[:1]) == (0, 0, 1, "never")
    assert recorded_with(lambda c: []) == (0, 0, 1, "never")  # no <n> either
    # With rounds, the bound has to be computed, and that needs the <n>.
    with pytest.raises(FandangoValueError):
        recorded_with(lambda c: c[1:])


def test_repetition_bounds_do_not_depend_on_where_the_spec_is(tmp_path):
    _, _, (tree,) = parsed("count", ["2xx"])
    (tmp_path / "elsewhere.fan").write_text(spec_path("count").read_text())
    _, constraints = load_spec(tmp_path / "elsewhere.fan")
    recorder = ConstraintRecorder(constraints, {})
    recorder.record(tree, 0)
    assert rows(recorder.items()) == [
        ("constraint 1", "repetition", 1, 0, 0, "only-true")
    ]


def test_repetition_bounds_is_vacuous_without_that_repetition():
    _, constraints, _ = parsed("count", [])
    _, _, (other_tree,) = parsed("list", ["[1]"])
    recorder = ConstraintRecorder(constraints, {})
    recorder.record(other_tree, 0)
    assert rows(recorder.items()) == [("constraint 1", "repetition", 0, 0, 1, "never")]
