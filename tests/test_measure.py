import json
import pickle

import pytest
from beartype.roar import BeartypeCallHintViolation

from fandango_coverage import SpecError, measure
from fandango_coverage.constraint_cov import ConstraintRecorder
from helpers import parsed, spec_path, write_pickles


@pytest.fixture
def trees_dir(tmp_path):
    _, _, trees = parsed("constraints", ["", "1a", "3"])
    write_pickles(tmp_path / "trees", trees)
    return tmp_path / "trees"


def test_summary_and_trees(trees_dir):
    result = measure(spec_path("constraints"), trees_dir)
    assert result["spec"] == str(spec_path("constraints"))
    assert result["trees"] == {"total": 3, "used": 3, "skipped": [], "failed": []}
    assert result["summary"] == {
        "nonterminals": {"covered": 4, "total": 4},
        "alternatives": {"covered": 5, "total": 7},
        "symbol_counts": {"covered": 14, "total": 17},
        "constraints": {"exercised": 10, "fully_covered": 8, "total": 10},
        "helper_lines": {"covered": 4, "total": 4},
        "helper_branches": {"covered": 2, "total": 2},
    }
    assert [
        len(result[key])
        for key in ("nonterminals", "alternatives", "symbol_counts", "constraints")
    ] == [4, 7, 17, 10]


def test_growth_curve(trees_dir):
    growth = measure(spec_path("constraints"), trees_dir)["growth"]
    keys = (
        "tree",
        "nonterminals",
        "alternatives",
        "symbol_counts",
        "constraints_exercised",
        "constraints_fully_covered",
        "helper_lines",
        "helper_branches",
    )
    assert [tuple(entry[key] for key in keys) for entry in growth] == [
        ("t000.pickle#0", 1, 0, 1, 6, 4, 1, 0),
        ("t001.pickle#0", 4, 4, 11, 10, 7, 3, 1),
        ("t002.pickle#0", 4, 5, 14, 10, 8, 4, 2),
    ]


def test_result_is_json_and_deterministic(trees_dir):
    first = json.dumps(measure(spec_path("constraints"), trees_dir), sort_keys=True)
    second = json.dumps(measure(spec_path("constraints"), trees_dir), sort_keys=True)
    assert first == second


def test_skipped_tree_contributes_nothing(trees_dir):
    baseline = measure(spec_path("constraints"), trees_dir)
    _, _, (foreign,) = parsed("list", ["[1]"])
    (trees_dir / "zzz.pickle").write_bytes(pickle.dumps(foreign))
    result = measure(spec_path("constraints"), trees_dir)
    assert result["trees"] == {
        "total": 4,
        "used": 3,
        "failed": [],
        "skipped": [
            {
                "tree": "zzz.pickle#0",
                "reason": "<start> has children that do not fit its rule",
            }
        ],
    }
    assert (result["summary"], result["growth"]) == (
        baseline["summary"],
        baseline["growth"],
    )


def test_failing_constraint_evaluation_is_reported(trees_dir, monkeypatch):
    def boom(self, tree, tree_index):
        raise RuntimeError("boom")

    monkeypatch.setattr(ConstraintRecorder, "record", boom)
    result = measure(spec_path("constraints"), trees_dir)
    assert result["trees"]["used"] == 3
    assert result["trees"]["failed"] == [
        {"tree": f"t00{i}.pickle#0", "reason": "RuntimeError: boom"} for i in range(3)
    ]
    assert len(result["growth"]) == 3
    assert result["summary"]["nonterminals"] == {
        "covered": 4,
        "total": 4,
    }  # grammar counts stay


def test_empty_directory(tmp_path):
    result = measure(spec_path("constraints"), tmp_path)
    assert result["trees"] == {"total": 0, "used": 0, "skipped": [], "failed": []}
    assert result["growth"] == []
    assert result["summary"]["symbol_counts"] == {"covered": 0, "total": 17}
    # Loading the spec runs its "def", but without a tree nothing counts as covered.
    assert result["summary"]["helper_lines"] == {"covered": 0, "total": 4}
    assert {line["first_tree"] for line in result["helper_lines"]} == {None}


def test_bad_inputs(tmp_path):
    with pytest.raises(SpecError):
        measure(tmp_path / "nope.fan", tmp_path)
    with pytest.raises(NotADirectoryError):
        measure(spec_path("constraints"), tmp_path / "nope")


def test_type_hints_are_checked_at_run_time_in_the_tests(tmp_path):
    with pytest.raises(BeartypeCallHintViolation):
        measure(123, tmp_path)


def own_warnings(caplog):
    return [r.getMessage() for r in caplog.records if r.name == "fandango_coverage"]


def test_ambiguous_alternatives_are_logged(tmp_path, caplog):
    spec = spec_path("alternatives")
    measure(spec, tmp_path)
    assert len(own_warnings(caplog)) == 16
    assert own_warnings(caplog)[2] == (
        f"{spec}: <either>: the children of a node do not always tell whether the "
        "alternative <a>? <b> was used; give it a nonterminal of its own"
    )


def test_ambiguity_that_only_the_trees_show_is_logged(tmp_path, caplog):
    spec = spec_path("alternatives")
    _, _, trees = parsed("alternatives", ["ra", "rk"])  # both regexes accept "k"
    write_pickles(tmp_path, trees)
    measure(spec, tmp_path)
    assert len(own_warnings(caplog)) == 18
    for alternative in ("r'[a-m]'", "r'[k-z]'"):
        assert (
            f"{spec}: <regexes>: the children of a node do not always tell whether the "
            f"alternative {alternative} was used; give it a nonterminal of its own"
        ) in own_warnings(caplog)


def test_spec_without_ambiguous_alternatives_logs_nothing(tmp_path, caplog):
    measure(spec_path("list"), tmp_path)
    assert own_warnings(caplog) == []
