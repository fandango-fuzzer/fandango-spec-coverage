import copy

import pytest

from fandango_coverage import Measurement, SpecError, measure
from helpers import parsed, spec_path, write_pickles


@pytest.fixture
def trees():
    """Four trees: the third is of another spec, so it is skipped."""
    _, _, (empty, one_a, three) = parsed("constraints", ["", "1a", "3"])
    _, _, (foreign,) = parsed("list", ["[1]"])
    return [empty, one_a, foreign, three]


def test_trees_added_in_several_calls_are_measured_like_all_at_once(trees):
    spec = spec_path("constraints")
    measurement = Measurement(spec)
    measurement.add(trees[:2])
    measurement.add(trees[2:])
    result = measurement.result()
    assert result == measure(spec, trees)
    assert result["trees"]["used"] == 3
    # The trees go by their position among all that were added.
    assert [note["tree"] for note in result["trees"]["skipped"]] == ["2"]


def test_a_result_is_of_the_trees_so_far(trees):
    spec = spec_path("constraints")
    measurement = Measurement(spec)
    measurement.add(trees[:2])
    so_far = measurement.result()
    assert so_far == measure(spec, trees[:2])
    kept = copy.deepcopy(so_far)
    measurement.add(trees[2:])
    assert measurement.result() == measure(spec, trees)
    assert so_far == kept  # adding trees does not change the results there are


def test_a_result_without_trees(trees):
    spec = spec_path("constraints")
    measurement = Measurement(spec)
    assert measurement.result() == measure(spec, [])
    measurement.add(trees)
    assert measurement.result() == measure(spec, trees)


def test_the_trees_of_a_directory_are_added(trees, tmp_path):
    spec = spec_path("constraints")
    write_pickles(tmp_path, trees)
    measurement = Measurement(spec)
    measurement.add(tmp_path)
    assert measurement.result() == measure(spec, tmp_path)
    with pytest.raises(NotADirectoryError):
        measurement.add(tmp_path / "nope")


def test_the_spec_is_linted_once(trees, caplog):
    _, _, more = parsed("alternatives", ["ra", "rk"])
    measurement = Measurement(spec_path("alternatives"))
    measurement.add(more[:1])
    measurement.add(more[1:])
    measurement.result()
    assert len([r for r in caplog.records if r.name == "fandango_coverage"]) == 22


def test_measurements_take_turns(trees):
    # Both specs have helper code, which is measured for each on its own.
    _, _, others = parsed("execcall", ["1", "3"])
    first = Measurement(spec_path("constraints"))
    second = Measurement(spec_path("execcall"))
    first.add(trees[:2])
    second.add(others[:1])
    first.add(trees[2:])
    second.add(others[1:])
    assert second.result() == measure(spec_path("execcall"), others)
    assert first.result() == measure(spec_path("constraints"), trees)


def test_a_spec_that_cannot_be_read(tmp_path):
    with pytest.raises(SpecError):
        Measurement(tmp_path / "nope.fan")
