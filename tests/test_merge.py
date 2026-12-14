import copy

import pytest

from fandango_coverage import SpecCoverage
from helpers import measure, parsed, spec_path, write_pickles


def item(result, kind, item_id):
    (found,) = [item for item in result[kind] if item["id"] == item_id]
    return found


@pytest.fixture
def trees():
    """Four trees: the second is of another spec, so it is skipped."""
    _, _, (empty, one_a, three) = parsed("constraints", ["", "1a", "3"])
    _, _, (foreign,) = parsed("list", ["[1]"])
    return [empty, foreign, one_a, three]


@pytest.fixture
def parts(tmp_path, trees):
    """The result of all four trees, and those of the first two and of the last two."""
    spec = spec_path("constraints")
    names = [f"t{index:03d}.pickle" for index in range(4)]
    for directory, chosen in (("whole", [0, 1, 2, 3]), ("a", [0, 1]), ("b", [2, 3])):
        (tmp_path / directory).mkdir()
        for index in chosen:
            write_pickles(tmp_path / directory, [trees[index]], [names[index]])
    return [measure(spec, tmp_path / name) for name in ("whole", "a", "b")]


def test_merging_the_results_of_parts_gives_the_result_of_the_whole(parts):
    whole, first, second = parts
    assert SpecCoverage.merge([first, second]) == whole


def test_hits_are_added_up(parts):
    _, first, second = parts
    merged = SpecCoverage.merge([first, second])
    # <num> is in the trees for "1a" and "3", both in the second part; <start> is in all three.
    assert item(merged, "nonterminals", "<num>")["hits"] == 2
    assert item(merged, "nonterminals", "<start>")["hits"] == 3
    assert merged["trees"]["total"] == 4
    assert merged["trees"]["used"] == 3
    assert merged["trees"]["skipped"] == [
        {
            "tree": "t001.pickle#0",
            "reason": "<start> has children that do not fit its rule",
        }
    ]


def test_first_trees_count_on_through_the_parts(parts):
    _, first, second = parts
    merged = SpecCoverage.merge([first, second])
    # The first part used one tree, so the second tree of the second part is the third.
    assert item(merged, "alternatives", "<num> alternative 3: '3'")["first_tree"] == 2
    assert item(merged, "nonterminals", "<start>")["first_tree"] == 0
    assert item(merged, "helper_lines", "small:4: return False")["first_tree"] == 2
    # Only the tree for "3" does not fulfil the first constraint.
    forall = merged["constraints"][0]
    assert (forall["first_true"], forall["first_false"]) == (1, 2)
    assert forall["state"] == "both"


def test_the_summary_is_of_the_merged_result(parts):
    whole, first, second = parts
    assert first["summary"]["alternatives"] == {"covered": 0, "total": 7}
    assert SpecCoverage.merge([first, second])["summary"]["alternatives"] == {
        "covered": 5,
        "total": 7,
    }


def test_merging_one_result_gives_it_back(parts):
    whole, _, _ = parts
    assert SpecCoverage.merge([whole]) == whole


def test_merging_does_not_change_the_results(parts):
    _, first, second = parts
    before = copy.deepcopy([first, second])
    SpecCoverage.merge([first, second])
    assert [first, second] == before


def test_results_of_different_specs_are_not_merged(parts, tmp_path):
    whole, _, _ = parts
    (tmp_path / "none").mkdir()
    other = measure(spec_path("list"), tmp_path / "none")
    with pytest.raises(ValueError, match="written-out spec"):
        SpecCoverage.merge([whole, other])


def test_results_with_paths_of_other_lengths_are_not_merged(parts, tmp_path):
    whole, _, _ = parts
    shorter = measure(spec_path("constraints"), tmp_path / "whole", k=2)
    with pytest.raises(ValueError, match="differ in their k"):
        SpecCoverage.merge([whole, shorter])


def test_paths_of_the_parts_are_joined(parts):
    whole, first, second = parts
    merged = SpecCoverage.merge([first, second])
    # The first part has the tree for "" only: no path. All come from the second.
    assert first["alt_paths_2"] == []
    assert merged["alt_paths_2"] == whole["alt_paths_2"] != []
    assert SpecCoverage.merge([second, second])["alt_paths_2"][0]["hits"] == 2


def test_no_results_are_not_merged():
    with pytest.raises(ValueError, match="no results"):
        SpecCoverage.merge([])


def test_trees_in_memory_are_measured_like_those_in_files(parts, trees):
    whole, _, _ = parts
    result = measure(spec_path("constraints"), trees)
    # A tree in memory has no file to be named by: it goes by its position.
    assert result["trees"]["skipped"] == [
        {"tree": "1", "reason": "<start> has children that do not fit its rule"}
    ]
    result["trees"]["skipped"] = whole["trees"]["skipped"]
    assert result == whole


def test_trees_are_taken_from_any_iterable(parts, trees):
    result = measure(spec_path("constraints"), (tree for tree in trees))
    assert result["trees"]["total"] == 4
    assert result["trees"]["used"] == 3
