from fandango.language.parse.spec import FandangoSpec

from fandango_coverage.helper_cov import HelperCoverage
from fandango_coverage.load import load_spec
from fandango_coverage.written import Written
from helpers import spec_path


def run(name, inputs):
    with HelperCoverage() as helpers:
        grammar, constraints = load_spec(spec_path(name))
        for word in inputs:
            helpers.next_tree()
            tree = grammar.parse(word)
            for constraint in constraints:
                constraint.fitness(tree)
        return tuple(helpers.finish(Written(grammar, [], [])).values())


def rows(items):
    return {item["id"]: (item["hits"], item["first_tree"]) for item in items}


def test_partial_coverage_of_a_helper():
    lines, branches = run("constraints", ["1a"])
    assert lines[3] == {
        "id": "small:4: return False",
        "function": "small",
        "line": 4,
        "text": "return False",
        "hits": 0,
        "first_tree": None,
        "at": [64, 76],
    }
    assert rows(lines) == {
        "<module>:1: def small(x):": (1, 0),  # run when the spec is loaded
        "small:2: if int(str(x)) < 3:": (1, 0),
        "small:3: return True": (1, 0),
        "small:4: return False": (0, None),
    }
    assert branches[1] == {
        "id": "small:2 -> 4: if int(str(x)) < 3:",
        "function": "small",
        "line": 2,
        "to": 4,
        "text": "if int(str(x)) < 3:",
        "hits": 0,
        "first_tree": None,
        "at": [20, 39],
    }
    assert rows(branches) == {
        "small:2 -> 3: if int(str(x)) < 3:": (1, 0),
        "small:2 -> 4: if int(str(x)) < 3:": (0, None),
    }


def test_hits_count_trees_and_first_tree_is_the_first():
    lines, branches = run("constraints", ["", "1a", "3", "2"])
    assert rows(lines) == {
        # Run once, as the spec is loaded: loading it for each tree would run it for each.
        "<module>:1: def small(x):": (4, 0),
        "small:2: if int(str(x)) < 3:": (3, 1),
        "small:3: return True": (2, 1),
        "small:4: return False": (1, 2),
    }
    assert rows(branches) == {
        "small:2 -> 3: if int(str(x)) < 3:": (2, 1),
        "small:2 -> 4: if int(str(x)) < 3:": (1, 2),
    }


def test_helper_never_called():
    lines, branches = run("constraints", [""])
    assert [hits for hits, _ in rows(lines).values()] == [1, 0, 0, 0]
    assert [hits for hits, _ in rows(branches).values()] == [0, 0]


def test_statement_of_several_lines():
    # Only code in an exec'd string keeps its lines: Fandango rewrites the rest.
    lines, branches = run("multiline", ["1"])
    assert rows(lines[2:]) == {
        "small:3: if (": (1, 0),
        "small:7: return True": (1, 0),
        "small:8: return False": (0, None),
    }
    assert rows(branches) == {
        "small:3 -> 7: if (": (1, 0),
        "small:3 -> 8: if (": (0, None),
    }


def test_code_inside_exec_is_measured():
    lines, _ = run("execspec", ["1"])
    assert [(line["function"], line["hits"]) for line in lines] == [
        ("<module>", 1),  # the exec statement
        ("<module>", 1),  # def, in the exec'd string
        ("small", 1),
        ("small", 1),
        ("small", 0),
    ]
    assert lines[-1]["id"] == "small:5: return False"


def test_code_that_is_executed_again_is_the_same_code():
    lines, _ = run("execcall", ["1", "2", "3"])  # small() runs exec() for each
    assert rows(lines) == {
        "<module>:1: def small(x):": (3, 0),
        "small:2: exec('y = 1')": (3, 0),
        "small:3: return True": (3, 0),
        "<module>:1: y = 1": (3, 0),
    }


def test_without_a_tree_nothing_is_covered():
    lines, branches = run("constraints", [])
    assert set(rows(lines).values()) | set(rows(branches).values()) == {(0, None)}


def test_spec_without_code():
    assert run("list", ["[1]"]) == ([], [])


def test_run_code_is_restored():
    original = FandangoSpec.run_code
    run("constraints", ["1a"])
    assert FandangoSpec.run_code is original


def test_items_do_not_depend_on_the_working_directory(monkeypatch):
    expected = run("constraints", ["1a"])
    # coverage.py reports files below the working directory by relative path
    monkeypatch.chdir("/")
    assert run("constraints", ["1a"]) == expected
