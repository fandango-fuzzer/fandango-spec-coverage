import gc
import json
import pickle

import pytest
from beartype.roar import BeartypeCallHintViolation

from fandango_coverage import SpecError, measure
from fandango_coverage.constraint_cov import ConstraintRecorder
from fandango_coverage.grammar_cov import GrammarRecorder
from fandango_coverage.load import load_spec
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
        "symbol_counts": {"covered": 14, "total": 17},
        "constraints": {"exercised": 10, "fully_covered": 4, "total": 10},
        "helper_lines": {"covered": 4, "total": 4},
        "helper_branches": {"covered": 2, "total": 2},
    }
    assert [len(result[key]) for key in ("nonterminals", "symbol_counts", "constraints")] == [4, 17, 10]


def test_growth_curve(trees_dir):
    growth = measure(spec_path("constraints"), trees_dir)["growth"]
    keys = ("tree", "nonterminals", "symbol_counts", "constraints_exercised",
            "constraints_fully_covered", "helper_lines", "helper_branches")
    assert [tuple(entry[key] for key in keys) for entry in growth] == [
        ("t000.pickle#0", 1, 1, 6, 0, 1, 0),
        ("t001.pickle#0", 4, 11, 10, 0, 3, 1),
        ("t002.pickle#0", 4, 14, 10, 4, 4, 2),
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
        "total": 4, "used": 3, "failed": [],
        "skipped": [{"tree": "zzz.pickle#0", "reason": "<list> is not defined in the grammar"}]}
    assert (result["summary"], result["growth"]) == (baseline["summary"], baseline["growth"])


def test_failing_constraint_evaluation_is_reported(trees_dir, monkeypatch):
    def boom(self, tree, tree_index):
        raise RuntimeError("boom")
    monkeypatch.setattr(ConstraintRecorder, "record", boom)
    result = measure(spec_path("constraints"), trees_dir)
    assert result["trees"]["used"] == 3
    assert result["trees"]["failed"] == [
        {"tree": f"t00{i}.pickle#0", "reason": "RuntimeError: boom"} for i in range(3)]
    assert len(result["growth"]) == 3
    assert result["summary"]["nonterminals"] == {"covered": 4, "total": 4}   # grammar counts stay


def test_empty_directory(tmp_path):
    result = measure(spec_path("constraints"), tmp_path)
    assert result["trees"] == {"total": 0, "used": 0, "skipped": [], "failed": []}
    assert result["growth"] == []
    assert result["summary"]["symbol_counts"] == {"covered": 0, "total": 17}


def test_bad_inputs(tmp_path):
    with pytest.raises(SpecError):
        measure(tmp_path / "nope.fan", tmp_path)
    with pytest.raises(NotADirectoryError):
        measure(spec_path("constraints"), tmp_path / "nope")


def test_collector_runs_even_if_the_spec_switches_it_off(tmp_path, monkeypatch):
    # Trees are cyclic: with the collector off, none of them would ever be freed.
    spec = tmp_path / "nogc.fan"
    spec.write_text('<start> ::= "a"\n\nimport gc\ngc.disable()\n')
    seen = []
    original = GrammarRecorder.record
    monkeypatch.setattr(GrammarRecorder, "record", lambda self, tree, index: (
        seen.append(gc.isenabled()), original(self, tree, index)))
    try:
        grammar, _ = load_spec(spec)
        write_pickles(tmp_path / "trees", [grammar.parse("a")])
        result = measure(spec, tmp_path / "trees")
        assert result["trees"]["used"] == 1
        assert seen == [True]
    finally:
        gc.enable()


def test_type_hints_are_checked_at_run_time_in_the_tests(tmp_path):
    with pytest.raises(BeartypeCallHintViolation):
        measure(123, tmp_path)
