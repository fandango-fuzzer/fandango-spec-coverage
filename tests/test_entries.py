from collections import Counter

import pytest

from fandango_coverage.entries import entries
from helpers import SPECS, measure, parsed, spec_path, write_pickles


@pytest.fixture
def result(tmp_path):
    _, _, trees = parsed("constraints", ["", "1a", "1a", "1"])
    write_pickles(tmp_path, trees)
    return measure(spec_path("constraints"), tmp_path)


def by_id(result, kind):
    return {e["id"]: e for e in entries(result) if e["kind"] == kind}


def test_a_constraint_that_may_be_false_gives_two_entries(result):
    found = by_id(result, "constraints")
    operand = "constraint 2 / or / operand 1: str(<start>) != '3'"
    text = f"4 true, 0 false, 0 vacuous: {operand}"
    assert found[f"{operand}: true"] == {
        "kind": "constraints",
        "id": f"{operand}: true",
        "hits": 4,
        "at": found[f"{operand}: true"]["at"],
        "label": "true",
        "owns": False,
        "text": text,
    }
    assert (
        found[f"{operand}: false"]["hits"],
        found[f"{operand}: false"]["label"],
    ) == (0, "false")


def test_a_constraint_that_must_hold_gives_one(result):
    found = by_id(result, "constraints")
    exists = "constraint 3: exists <w> in <word>: str(<w>) == 'a'"
    assert (found[f"{exists}: true"]["hits"], found[f"{exists}: true"]["owns"]) == (
        2,
        True,
    )
    assert found[f"{exists}: true"]["label"] == "exists <w> in <word>: str(<w>) == 'a'"
    assert f"{exists}: false" not in found  # though two of the trees did make it false
    assert len(found) == 13


def test_labels(result):
    assert (
        by_id(result, "repetitions")["<start> repetition 1: <item>*: many"]["label"]
        == "many"
    )
    assert (
        by_id(result, "helper_branches")["small:2 -> 3: if int(str(x)) < 3:"]["label"]
        == "to line 3"
    )
    assert by_id(result, "alternatives")["<num> alternative 1: '1'"]["label"] == "'1'"
    assert (
        by_id(result, "alternatives")["<num> alternative 1: '1'"]["text"]
        == "3× <num> alternative 1: '1'"
    )


def test_kinds_come_in_the_order_of_the_summary(result):
    assert list(dict.fromkeys(e["kind"] for e in entries(result))) == [
        kind for kind in result["summary"] if result[kind]
    ]


@pytest.mark.parametrize(
    "spec", sorted(SPECS.glob("*.fan")), ids=lambda path: path.stem
)
def test_entry_ids_are_unique_within_a_kind(spec, tmp_path):
    counts = Counter((e["kind"], e["id"]) for e in entries(measure(spec, tmp_path)))
    assert max(counts.values(), default=1) == 1
