import json
import re

import pytest

from fandango_coverage import SpecCoverage
from fandango_coverage.cli import main
from fandango_coverage.gain import mismatch
from fandango_coverage.html import CASES, MARKER
from helpers import Page, measure, parsed, spec_path, write_pickles

gain = SpecCoverage.gain
render_gain_text = SpecCoverage.render_gain_text
render_gain_html = SpecCoverage.render_gain_html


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


@pytest.fixture
def named(groups, tmp_path):
    """The groups as the command has them: every result by the file it is in."""
    files = iter(str(tmp_path / f"{number}.json") for number in range(4))
    return [{next(files): result for result in group} for group in groups]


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


def test_gain_tells_the_trees_of_every_result(groups):
    found = gain(*groups)
    # A result that has no name goes by its position in its group.
    assert found["of"] == [
        {"name": "result 1", "trees": 3},
        {"name": "result 2", "trees": 2},
    ]
    assert found["over"] == [
        {"name": "result 1", "trees": 2},
        {"name": "result 2", "trees": 2},
    ]


def test_gain_of_results_by_name(groups):
    (first, second), baseline = groups
    found = gain({"mine": first, "yours": second}, {"old": baseline[0]})
    assert found["of"] == [
        {"name": "mine", "trees": 3},
        {"name": "yours", "trees": 2},
    ]
    assert found["over"] == [{"name": "old", "trees": 2}]
    assert found["rows"] == gain([first, second], [baseline[0]])["rows"]


def test_gain_counts_the_trees_that_were_read(tmp_path):
    _, _, trees = parsed("constraints", ["1a"])
    _, _, foreign = parsed("list", ["[1]"])
    result = measure(spec_path("constraints"), [*trees, *foreign])
    assert result["trees"]["used"] == 1
    # As in the report of the result itself: the skipped tree is one of them.
    assert gain([result], [result])["of"] == [{"name": "result 1", "trees": 2}]


def test_gain_text(groups):
    (first, second), baseline = groups
    found = gain({"a/1.json": first, "a/2.json": second}, {"b.json": baseline[0]})
    lines = render_gain_text(found).splitlines()
    assert lines[:8] == [
        f"fandango-coverage gain: {spec_path('constraints')}",
        "A: the results in question (--of)",
        "  a/1.json: 3 trees",
        "  a/2.json: 2 trees",
        "B: the baseline (--over)",
        "  b.json: 2 trees",
        "",
        "                   gain   neither  A only  B only  both",
    ]


def test_gain_text_of_one_tree(tmp_path):
    (one,) = measured(tmp_path, "list", [["[1]"]])
    assert "  result 1: 1 tree\n" in render_gain_text(gain([one], [one]))


def test_gain_table(groups):
    lines = render_gain_text(gain(*groups)).splitlines()
    assert lines[7:11] == [
        "",
        "                   gain   neither  A only  B only  both",
        "Nonterminals       0.0%         0       0       0     4",
        "Alternatives      37.5%         1       2       1     3",
    ]
    assert any(line.startswith("Alt-paths of 2") and "n/a" in line for line in lines)


def test_gain_text_keeps_its_columns_for_a_large_gain(groups):
    found = gain(*groups)
    found["rows"][0]["gain"] = 24.0  # as when the baseline covers little
    table = render_gain_text(found).splitlines()[8:]
    assert table[1] == "Nonterminals    2400.0%         0       0       0     4"
    assert len({len(line) for line in table}) == 1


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


def test_cli_gain(named, tmp_path, capsys):
    out = tmp_path / "gain.json"
    args = ["gain", "--of", "0.json", "1.json", "--over", "2.json", "3.json"]
    args = [str(tmp_path / a) if a.endswith(".json") else a for a in args]
    assert main([*args, "--json", str(out)]) == 0
    printed = capsys.readouterr().out
    assert printed == render_gain_text(gain(*named))
    assert f"  {tmp_path / '0.json'}: 3 trees\n" in printed
    assert json.loads(out.read_text(encoding="utf-8")) == json.loads(
        json.dumps(gain(*named))
    )


def test_cli_gain_refuses_what_it_cannot_compare(groups, tmp_path, capsys):
    measured(tmp_path, "list", [["[1]"]])  # 4.json
    # A result of before there were paths: no k, and none of their kinds.
    old = {k: v for k, v in groups[0][0].items() if k != "k" and "paths_" not in k}
    old["summary"] = {k: v for k, v in old["summary"].items() if "paths_" not in k}
    (tmp_path / "old.json").write_text(json.dumps(old))
    (tmp_path / "other.json").write_text(json.dumps(gain(*groups)))  # not a result
    (tmp_path / "broken.json").write_text("{")
    for bad, said in [
        ("4.json", "written-out spec differs from"),
        ("old.json", "k differs from"),
        ("other.json", "other.json: not a result"),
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


def test_gain_page_colors_by_case(groups):
    page = Page(render_gain_html(gain(*groups)))
    spans = {}
    for style, title, text in page.spans:
        spans.setdefault(text, []).append((style, title))
    assert spans["'1'"] == [
        (
            CASES["B only"],
            "B only (A: 0 of 2 runs, B: 2 of 2 runs): <num> alternative 1: '1'",
        )
    ]
    assert spans["'3'"] == [
        (
            CASES["A only"],
            "A only (A: 1 of 2 runs, B: 0 of 2 runs): <num> alternative 3: '3'",
        )
    ]
    assert spans["'b'"] == [
        (
            CASES["neither"],
            "neither (A: 0 of 2 runs, B: 0 of 2 runs): <word> alternative 2: 'b'",
        )
    ]
    assert spans["'a'"][0][0] == CASES["both"]
    none = (
        "A only (A: 1 of 2 runs, B: 0 of 2 runs): <start> repetition 1: <item>*: none"
    )
    assert (f"{MARKER};{CASES['A only']}", none) in spans["none"]
    false = "A only (A: 1 of 2 runs, B: 0 of 2 runs): constraint 2 / or / operand 1: str(<start>) != '3': false"
    assert (f"{MARKER};{CASES['A only']}", false) in spans["false"]
    assert render_gain_text(gain(*groups)) in page.text
    markers = rf'<span style="{re.escape(MARKER)}[^>]*>[^<]*</span>'
    without = Page(re.sub(markers, "", render_gain_html(gain(*groups))))
    assert gain(*groups)["written"] in without.text


def test_cli_gain_writes_the_page(named, tmp_path, capsys):
    out = tmp_path / "gain.html"
    files = [str(tmp_path / f"{n}.json") for n in range(4)]
    assert (
        main(["gain", "--of", *files[:2], "--over", *files[2:], "--html", str(out)])
        == 0
    )
    assert out.read_text(encoding="utf-8") == render_gain_html(gain(*named))


def test_cli_gain_refuses_a_first_file_that_is_not_a_result(groups, tmp_path, capsys):
    (tmp_path / "other.json").write_text(json.dumps(gain(*groups)))
    args = [
        "--of",
        str(tmp_path / "other.json"),
        "--over",
        str(tmp_path / "other.json"),
    ]
    assert main(["gain", *args]) == 1
    assert "other.json: not a result" in capsys.readouterr().err


def test_cli_gain_takes_an_option_several_times(named, tmp_path, capsys):
    files = [str(tmp_path / f"{n}.json") for n in range(4)]
    args = ["--of", files[0], "--of", files[1], "--over", files[2], "--over", files[3]]
    assert main(["gain", *args]) == 0
    assert capsys.readouterr().out == render_gain_text(gain(*named))
