from fandango.language.parse.spec import FandangoSpec

from fandango_coverage.helper_cov import HelperCoverage
from fandango_coverage.load import load_spec
from helpers import spec_path


def run(name, inputs):
    with HelperCoverage() as helpers:
        grammar, constraints = load_spec(spec_path(name))
        helpers.sample(-1)
        for index, word in enumerate(inputs):
            tree = grammar.parse(word)
            for constraint in constraints:
                constraint.fitness(tree)
            helpers.sample(index)
        return helpers.finish(len(inputs) - 1)


def by_name(report):
    return {function["name"]: function for function in report["functions"]}


def test_partial_coverage_of_a_helper():
    report, line_first, branch_first = run("constraints", ["1a"])
    functions = by_name(report)
    assert functions["<module>"]["lines"] == {"covered": 1, "total": 1}
    assert functions["small"] == {
        "name": "small",
        "lines": {"covered": 2, "total": 3},
        "branches": {"covered": 1, "total": 2},
        "missing_lines": [{"line": 4, "text": "return False"}],
        "missing_branches": [[2, 4]],
    }
    assert sorted(line_first) == [
        -1,
        0,
        0,
    ]  # def at load time, two body lines at tree 0
    assert branch_first == [0]


def test_full_coverage_of_a_helper():
    report, line_first, branch_first = run("constraints", ["1a", "3"])
    small = by_name(report)["small"]
    assert (small["lines"], small["branches"]) == (
        {"covered": 3, "total": 3},
        {"covered": 2, "total": 2},
    )
    assert (small["missing_lines"], small["missing_branches"]) == ([], [])
    assert sorted(line_first) == [-1, 0, 0, 1]
    assert sorted(branch_first) == [0, 1]


def test_helper_never_called():
    report, line_first, branch_first = run("constraints", [""])
    assert by_name(report)["small"]["lines"] == {"covered": 0, "total": 3}
    assert (line_first, branch_first) == ([-1], [])


def test_code_inside_exec_is_measured():
    report, _, _ = run("execspec", ["1"])
    small = by_name(report)["small"]
    assert small["lines"] == {"covered": 2, "total": 3}
    assert small["missing_lines"] == [{"line": 5, "text": "return False"}]
    assert (
        sum(f["lines"]["total"] for f in report["functions"]) == 5
    )  # exec statement, def, 3 body lines


def test_spec_without_code():
    report, line_first, branch_first = run("list", ["[1]"])
    assert (report, line_first, branch_first) == ({"functions": []}, [], [])


def test_run_code_is_restored():
    original = FandangoSpec.run_code
    run("constraints", ["1a"])
    assert FandangoSpec.run_code is original


def test_first_seen_indices_do_not_depend_on_the_working_directory(monkeypatch):
    monkeypatch.chdir(
        "/"
    )  # coverage.py reports files below the working directory by relative path
    _, line_first, branch_first = run("constraints", ["1a"])
    assert (sorted(line_first), branch_first) == ([-1, 0, 0], [0])
