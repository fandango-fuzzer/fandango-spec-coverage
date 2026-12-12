import json

import pytest

from fandango_coverage import SpecCoverage
from fandango_coverage.cli import main
from fandango_coverage.gain import mismatch
from helpers import measure, parsed, spec_path, write_pickles

gain = SpecCoverage.gain
render_gain_text = SpecCoverage.render_gain_text


def measured(tmp_path, name, groups, k=3):
    """One result per list of inputs; also written to <tmp_path>/<number>.json."""
    results = []
    for inputs in groups:
        number = len(list(tmp_path.glob("*.json")))
        _, _, trees = parsed(name, inputs)
        write_pickles(tmp_path / str(number), trees)
        results.append(measure(spec_path(name), tmp_path / str(number), k))
        (tmp_path / f"{number}.json").write_text(json.dumps(results[-1]))
    return results


@pytest.fixture
def groups(tmp_path):
    a = measured(tmp_path, "constraints", [["2a", "", "3"], ["2a", "22a"]])
    b = measured(tmp_path, "constraints", [["1a", "1"], ["1a", "a1"]])
    return a, b


def rows(found):
    return {
        r["kind"]: (r["gain"], r["neither"], r["a_only"], r["b_only"], r["both"])
        for r in found["rows"]
    }


def test_gain_is_the_median_of_what_a_result_adds_to_the_baseline(groups):
    found = rows(gain(*groups))
    assert found["nonterminals"] == (0.0, 0, 0, 0, 4)
    assert found["alternatives"] == (
        0.375,
        1,
        2,
        1,
        3,
    )  # the results add 1 and 2 to the baseline's 4
    assert found["repetitions"] == (0.25, 0, 1, 0, 2)
    assert found["constraints"] == (0.05, 2, 1, 0, 10)
    assert found["helper_lines"] == (pytest.approx(1 / 6), 0, 1, 0, 3)
    assert found["helper_branches"] == (0.5, 0, 1, 0, 1)
    assert found["alt_paths_2"][1] is None  # no total, so "neither" is not known


def test_gain_of_paths_and_of_kinds_the_baseline_does_not_cover(tmp_path):
    (a,) = measured(tmp_path, "list", [["[1]"]])
    (b,) = measured(tmp_path, "list", [["[2]"]])
    found = rows(gain([a], [b]))
    assert found["alternatives"] == (0.5, 4, 1, 1, 1)
    assert found["alt_paths_2"] == (pytest.approx(1 / 3), None, 1, 1, 2)
    assert found["alt_paths_3"] == (1.0, None, 1, 1, 0)
    assert found["constraints"] == (None, 0, 0, 0, 0)  # the spec has none
    assert gain([a], [a])["rows"][1]["gain"] == 0.0  # a result adds nothing to itself


def test_gain_entries_tell_the_case_and_the_number_of_results(groups):
    found = {(e["kind"], e["id"]): e for e in gain(*groups)["entries"]}
    one = found["alternatives", "<num> alternative 1: '1'"]
    assert (one["case"], one["of"], one["over"]) == ("B only", 0, 2)
    three = found["alternatives", "<num> alternative 3: '3'"]
    assert (
        three["case"],
        three["of"],
        three["over"],
        three["label"],
        three["owns"],
    ) == ("A only", 1, 0, "'3'", True)
    assert found["alternatives", "<word> alternative 2: 'b'"]["case"] == "neither"


def test_gain_text(groups):
    lines = render_gain_text(gain(*groups)).splitlines()
    assert lines[:6] == [
        f"fandango-coverage gain: {spec_path('constraints')}",
        "A: 2 results (--of), B: 2 results (--over)",
        "",
        "                   gain   neither  A only  B only  both",
        "Nonterminals       0.0%         0       0       0     4",
        "Alternatives      37.5%         1       2       1     3",
    ]
    assert any(line.startswith("Alt-paths of 2") and "n/a" in line for line in lines)


def test_results_that_cannot_be_compared(tmp_path, groups):
    (other,) = measured(tmp_path, "list", [["[1]"]])
    (shorter,) = measured(tmp_path, "constraints", [["1a"]], k=2)
    first = groups[0][0]
    assert mismatch(first, groups[1][0]) is None
    assert mismatch(first, other) == "written-out spec"
    assert mismatch(first, shorter) == "k"
    assert (
        mismatch(first, {"spec": "old.fan"}) == "written-out spec"
    )  # from before this change
    with pytest.raises(ValueError, match="written-out spec"):
        gain([first], [other])
    with pytest.raises(ValueError):
        gain([], [first])


def test_cli_gain(groups, tmp_path, capsys):
    out = tmp_path / "gain.json"
    args = ["gain", "--of", "0.json", "1.json", "--over", "2.json", "3.json"]
    args = [str(tmp_path / a) if a.endswith(".json") else a for a in args]
    assert main([*args, "--json", str(out)]) == 0
    assert capsys.readouterr().out == render_gain_text(gain(*groups))
    assert json.loads(out.read_text(encoding="utf-8")) == json.loads(
        json.dumps(gain(*groups))
    )


def test_cli_gain_refuses_what_it_cannot_compare(groups, tmp_path, capsys):
    measured(tmp_path, "list", [["[1]"]])  # 4.json
    (tmp_path / "old.json").write_text('{"spec": "old.fan"}')
    (tmp_path / "broken.json").write_text("{")
    for bad, said in [
        ("4.json", "written-out spec differs from"),
        ("old.json", "written-out spec differs from"),
        ("broken.json", "broken.json"),
        ("missing.json", "missing.json"),
    ]:
        assert (
            main(
                [
                    "gain",
                    "--of",
                    str(tmp_path / "0.json"),
                    "--over",
                    str(tmp_path / bad),
                ]
            )
            == 1
        )
        assert said in capsys.readouterr().err
