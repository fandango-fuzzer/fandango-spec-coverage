import json
import os
import subprocess
import sys

import pytest

from fandango_coverage import measure
from fandango_coverage.cli import main
from helpers import parsed, spec_path, write_pickles


def written_result(spec, trees_dir, tmp_path, *arguments):
    """The result that the command writes with --json."""
    out = tmp_path / "result.json"
    main([str(spec_path(spec)), str(trees_dir), "--json", str(out), *arguments])
    return json.loads(out.read_text())


def trees_of(spec, inputs, directory):
    write_pickles(directory, parsed(spec, inputs)[2])
    return directory


@pytest.fixture
def trees_dir(tmp_path):
    """Five trees: the second is of another spec, so it is skipped."""
    _, _, (empty, one_a, three, two) = parsed("constraints", ["", "1a", "3", "2"])
    _, _, (foreign,) = parsed("list", ["[1]"])
    write_pickles(tmp_path / "trees", [empty, foreign, one_a, three, two])
    return tmp_path / "trees"


@pytest.fixture
def seen(tmp_path, monkeypatch):
    """The ids of the processes that measured a tree of the spec `workers`."""
    (tmp_path / "seen").mkdir()
    monkeypatch.setenv("WORKERS_SEEN", str(tmp_path / "seen"))
    return lambda: {int(name) for name in os.listdir(tmp_path / "seen")}


@pytest.mark.parametrize("workers", ["2", "3", "5", "8"])
def test_workers_give_the_result_of_one_process(trees_dir, tmp_path, workers):
    alone = written_result("constraints", trees_dir, tmp_path, "-j", "1")
    assert alone == measure(spec_path("constraints"), trees_dir)
    assert alone["trees"]["used"] == 4
    assert written_result("constraints", trees_dir, tmp_path, "-j", workers) == alone


def test_j_is_the_number_of_worker_processes(tmp_path, seen):
    trees = trees_of("workers", ["1", "2", "3", "1"], tmp_path / "trees")
    assert main([str(spec_path("workers")), str(trees), "-j", "2"]) == 0
    assert len(seen()) == 2
    assert os.getpid() not in seen()


def test_all_cores_are_used_unless_j_is_given(tmp_path, seen):
    trees = trees_of("workers", ["1", "2", "3", "1"], tmp_path / "trees")
    assert main([str(spec_path("workers")), str(trees)]) == 0
    assert len(seen()) == min(os.cpu_count(), 4)


def test_no_more_workers_than_files_of_trees(tmp_path, seen):
    trees = trees_of("workers", ["1", "2"], tmp_path / "trees")
    assert main([str(spec_path("workers")), str(trees), "-j", "8"]) == 0
    assert len(seen()) == 2


def test_workers_without_trees(tmp_path, capsys):
    assert main([str(spec_path("constraints")), str(tmp_path), "-j", "4"]) == 1
    assert "0 trees (0 skipped, 0 failed)" in capsys.readouterr().out


def test_warnings_come_once_and_in_order(tmp_path):
    _, _, (one, two) = parsed("alternatives", ["ra", "rk"])
    _, _, (foreign,) = parsed("list", ["[1]"])
    write_pickles(tmp_path, [one, foreign, two, foreign])
    spec = spec_path("alternatives")
    # In a process of its own, to see what its workers write as well.
    script = "import sys; from fandango_coverage.cli import main; sys.exit(main(sys.argv[1:]))"

    def warnings(workers):
        """What the command writes to its error output, without what the logging puts in front."""
        command = [sys.executable, "-c", script, str(spec), str(tmp_path)]
        done = subprocess.run([*command, "-j", workers], capture_output=True, text=True)
        return [line.split(":WARNING: ")[1] for line in done.stderr.splitlines()]

    assert warnings("2") == warnings("1")
    # One of Fandango itself, those of the linter, and the skipped trees.
    assert len(warnings("2")) == 1 + 22 + 2
    assert warnings("2")[3] == (
        f"{spec}: <either>: the children of a node do not always tell whether the "
        "alternative <a>? <b> was used; give it a nonterminal of its own"
    )
    assert warnings("2")[23:] == [
        "skipping t001.pickle#0: <start> has children that do not fit its rule",
        "skipping t003.pickle#0: <start> has children that do not fit its rule",
    ]


def test_code_that_only_some_of_the_trees_exec(tmp_path):
    # Each tree runs exec() on a string of its own, so each worker knows other code.
    trees = trees_of("exectree", ["1", "2"], tmp_path / "trees")
    alone = written_result("exectree", trees, tmp_path, "-j", "1")
    assert {"y = 1", "y = 2"} <= {line["text"] for line in alone["helper_lines"]}
    assert written_result("exectree", trees, tmp_path, "-j", "2") == alone


def test_a_spec_that_cannot_be_read(trees_dir, tmp_path, capsys):
    assert main([str(tmp_path / "nope.fan"), str(trees_dir), "-j", "2"]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "nope.fan" in captured.err


def test_trees_that_are_no_directory(tmp_path, capsys):
    assert main([str(spec_path("constraints")), str(tmp_path / "nope"), "-j", "2"]) == 1
    assert "nope is not a directory" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["spec.fan", "trees", "-j", "0"], "-j must be at least 1"),
        (["--lint", "spec.fan", "-j", "2"], "--lint takes the spec only"),
    ],
)
def test_j_takes_a_number_of_workers_and_trees(arguments, message, capsys):
    with pytest.raises(SystemExit):
        main(arguments)
    assert message in capsys.readouterr().err
