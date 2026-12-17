import json
import subprocess
import sys
from pathlib import Path

import pytest

from fandango_coverage import SpecCoverage
from fandango_coverage.cli import main
from helpers import measure, parsed, spec_path, write_pickles


@pytest.fixture
def trees_dir(tmp_path):
    _, _, trees = parsed("constraints", ["", "1a"])
    write_pickles(tmp_path / "trees", trees)
    return tmp_path / "trees"


def test_report(trees_dir):
    text = SpecCoverage.render_text(measure(spec_path("constraints"), trees_dir))
    assert text.splitlines()[:7] == [
        f"fandango-coverage: {spec_path('constraints')}, 2 trees (0 skipped, 0 failed)",
        "",
        "Nonterminals     4 / 4 (100.0%)",
        "Alternatives     4 / 7 (57.1%)",
        "Repetitions      2 / 3 (66.7%)",
        "Constraints      exercised 10 / 10 (100.0%), fully covered 7 / 10 (70.0%)",
        "Helper code      lines 3 / 4 (75.0%), branches 1 / 2 (50.0%)",
    ]
    assert "Uncovered nonterminals:" not in text  # nothing to list
    assert "Uncovered alternatives:\n  <num> alternative 2: '2'\n" in text
    assert "Uncovered repetitions:\n  <start> repetition 1: <item>*: once\n" in text
    # Not listed: what every tree of the spec fulfils, like constraint 4 and its operands.
    assert (
        "Constraints not fully covered:\n"
        "  only-true  constraint 2 / or / operand 1: str(<start>) != '3'\n"
        "  only-false constraint 2 / or / operand 2: len(str(<start>)) > 5\n"
        "  only-true  constraint 3 / exists / body: str(<w>) == 'a'\n"
    ) in text
    assert "Uncovered helper lines:\n  small:4: return False\n" in text
    assert "Uncovered helper branches:\n  small:2 -> 4: if int(str(x)) < 3:\n" in text
    assert "Skipped trees:" not in text and "Failed trees:" not in text


def test_report_lists_skipped_trees(trees_dir):
    (trees_dir / "bad.pickle").write_bytes(b"nope")
    text = SpecCoverage.render_text(measure(spec_path("constraints"), trees_dir))
    assert "3 trees (1 skipped, 0 failed)" in text
    assert "Skipped trees:\n  bad.pickle#0: cannot unpickle: " in text


def test_percent_of_zero(tmp_path):
    _, _, trees = parsed("list", ["[1]"])
    write_pickles(tmp_path, trees)
    text = SpecCoverage.render_text(measure(spec_path("list"), tmp_path))
    assert "Constraints      exercised 0 / 0 (n/a), fully covered 0 / 0 (n/a)" in text
    assert "Helper code      lines 0 / 0 (n/a), branches 0 / 0 (n/a)" in text


def test_cli_prints_report_and_writes_json(trees_dir, tmp_path, capsys):
    out = tmp_path / "result.json"
    assert (
        main([str(spec_path("constraints")), str(trees_dir), "--json", str(out)]) == 0
    )
    assert capsys.readouterr().out.startswith("fandango-coverage: ")
    assert json.loads(out.read_text()) == measure(spec_path("constraints"), trees_dir)


def test_cli_lint_reports_what_the_children_do_not_tell(capsys):
    spec = spec_path("rounds")
    assert main(["--lint", str(spec)]) == 1
    warning = (
        f"{spec}: <twins>: the children of a node do not always tell how many "
        "rounds the repetition <a>* took; give it a nonterminal of its own\n"
    )
    assert capsys.readouterr().out == warning * 2  # one for each <a>*


def test_cli_lint_reports_converters_that_go_one_way(capsys):
    spec = spec_path("converters")
    assert main(["--lint", str(spec)]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 5
    assert lines[0].startswith(f"{spec}: <none> is converted from <none_up>, but not")


def test_cli_lint_of_a_clean_spec(capsys):
    assert main(["--lint", str(spec_path("list"))]) == 0
    assert capsys.readouterr().out == ""


def test_cli_takes_trees_or_lint(tmp_path):
    for arguments in ([str(spec_path("list"))], ["--lint", "spec.fan", str(tmp_path)]):
        with pytest.raises(SystemExit):
            main(arguments)


def test_cli_no_usable_trees(tmp_path, capsys):
    assert main([str(spec_path("constraints")), str(tmp_path)]) == 1
    assert "0 trees (0 skipped, 0 failed)" in capsys.readouterr().out


def test_cli_bad_spec(tmp_path, capsys):
    assert main([str(tmp_path / "nope.fan"), str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "nope.fan" in captured.err


def test_end_to_end_with_fandango_fuzz(tmp_path):
    fandango = Path(sys.executable).parent / "fandango"
    subprocess.run(
        [
            str(fandango),
            "fuzz",
            "-f",
            str(spec_path("constraints")),
            "-n",
            "5",
            "--format=pickle",
            "-d",
            str(tmp_path / "trees"),
        ],
        check=True,
        timeout=300,
        capture_output=True,
    )
    out = tmp_path / "result.json"
    assert (
        main(
            [str(spec_path("constraints")), str(tmp_path / "trees"), "--json", str(out)]
        )
        == 0
    )
    result = json.loads(out.read_text())
    assert (
        result["trees"]["used"],
        result["trees"]["skipped"],
        result["trees"]["failed"],
    ) == (5, [], [])
    assert result["summary"]["repetitions"]["covered"] == sum(
        1 for item in result["repetitions"] if item["hits"]
    )


def test_text_files_are_read_and_written_as_utf8(trees_dir, tmp_path):
    # With -X warn_default_encoding, open() without an encoding warns; -W makes that an error here.
    filters = [
        arg
        for module in ("load", "helper_cov", "cli")
        for arg in ("-W", f"error::EncodingWarning:fandango_coverage.{module}")
    ]
    script = "import sys; from fandango_coverage.cli import main; sys.exit(main(sys.argv[1:]))"
    subprocess.run(
        [
            sys.executable,
            "-X",
            "warn_default_encoding",
            *filters,
            "-c",
            script,
            str(spec_path("constraints")),
            str(trees_dir),
            "--json",
            str(tmp_path / "r.json"),
        ],
        check=True,
        capture_output=True,
    )


def test_report_has_a_line_for_every_length_of_path(trees_dir):
    text = SpecCoverage.render_text(measure(spec_path("constraints"), trees_dir))
    assert text.splitlines()[7:9] == [
        "Alt-paths of 2   4 covered",
        "Alt-paths of 3   2 covered",
    ]
    assert text.splitlines()[9:11] == [
        "Paths of 2       3 covered",
        "Paths of 3       2 covered",
    ]
    assert (
        text.splitlines()[11] == ""
    )  # still part of the summary, which the page shows


def test_cli_takes_k(trees_dir, capsys):
    assert main([str(spec_path("constraints")), str(trees_dir), "-k", "2"]) == 0
    out = capsys.readouterr().out
    assert "Alt-paths of 2   4 covered" in out and "Alt-paths of 3" not in out
    with pytest.raises(SystemExit):
        main([str(spec_path("constraints")), str(trees_dir), "-k", "0"])
