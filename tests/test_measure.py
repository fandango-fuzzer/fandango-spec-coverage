import json
import pickle

import pytest
from beartype.roar import BeartypeCallHintViolation

from fandango_coverage import SpecCoverage, SpecError
from fandango_coverage.constraint_cov import ConstraintRecorder
from helpers import measure, parsed, spec_path, write_pickles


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
        "repetitions": {"covered": 3, "total": 3},
        "alt_paths_2": {"covered": 6, "total": None},
        "alt_paths_3": {"covered": 3, "total": None},
        "paths_2": {"covered": 3, "total": None},
        "paths_3": {"covered": 2, "total": None},
        "constraints": {"exercised": 10, "fully_covered": 8, "total": 10},
        "helper_lines": {"covered": 4, "total": 4},
        "helper_branches": {"covered": 2, "total": 2},
    }
    assert [
        len(result[key])
        for key in ("nonterminals", "alternatives", "repetitions", "constraints")
    ] == [4, 7, 3, 10]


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
    for key in ("summary", "nonterminals", "constraints", "helper_lines"):
        assert result[key] == baseline[key]


def test_failing_constraint_evaluation_is_reported(trees_dir, monkeypatch):
    def boom(self, tree, tree_index):
        raise RuntimeError("boom")

    monkeypatch.setattr(ConstraintRecorder, "record", boom)
    result = measure(spec_path("constraints"), trees_dir)
    assert result["trees"]["used"] == 3
    assert result["trees"]["failed"] == [
        {"tree": f"t00{i}.pickle#0", "reason": "RuntimeError: boom"} for i in range(3)
    ]
    assert result["summary"]["nonterminals"] == {
        "covered": 4,
        "total": 4,
    }  # grammar counts stay


def test_empty_directory(tmp_path):
    result = measure(spec_path("constraints"), tmp_path)
    assert result["trees"] == {"total": 0, "used": 0, "skipped": [], "failed": []}
    assert result["summary"]["repetitions"] == {"covered": 0, "total": 3}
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


def test_ambiguous_alternatives_are_linted():
    warnings = SpecCoverage(spec_path("alternatives")).lint()
    assert len(warnings) == 22
    assert warnings[2] == (
        "<either>: the children of a node do not always tell whether the "
        "alternative <a>? <b> was used; give it a nonterminal of its own"
    )


def test_linting_does_not_depend_on_the_trees():
    coverage = SpecCoverage(spec_path("alternatives"))
    coverage.add(parsed("alternatives", ["ra", "rk"])[2])  # both regexes accept "k"
    assert len(coverage.lint()) == 22


def test_spec_without_ambiguous_alternatives_has_no_lint():
    assert SpecCoverage(spec_path("list")).lint() == []


def test_paths_are_in_the_result(trees_dir):
    result = measure(spec_path("constraints"), trees_dir)
    assert result["k"] == 3
    assert result["summary"]["alt_paths_2"] == {
        "covered": len(result["alt_paths_2"]),
        "total": None,
    }
    assert list(result["summary"])[:5] == [
        "nonterminals",
        "alternatives",
        "repetitions",
        "alt_paths_2",
        "alt_paths_3",
    ]
    assert list(result["summary"])[-3:] == [
        "constraints",
        "helper_lines",
        "helper_branches",
    ]
    assert measure(spec_path("constraints"), trees_dir, k=1)["summary"].keys() == {
        "nonterminals",
        "alternatives",
        "repetitions",
        "constraints",
        "helper_lines",
        "helper_branches",
    }


def test_k_must_be_at_least_1(trees_dir):
    with pytest.raises(ValueError, match="k must be at least 1"):
        measure(spec_path("constraints"), trees_dir, k=0)
