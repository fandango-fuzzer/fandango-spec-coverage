# fandango-coverage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A small library and CLI that reports how much of a Fandango spec (grammar, constraints, helper code) a directory of pickled derivation trees covers.

**Architecture:** Fandango's own evaluation is instrumented rather than re-implemented. Three independent recorders (grammar, constraints, helper code) are fed one tree at a time by a single `measure()` function, which returns a plain dict; a text renderer and a thin CLI sit on top. Every coverage item remembers the index of the first tree that covered it, and the growth curve is derived from those indices.

**Tech Stack:** Python (3.13 for development), `fandango-fuzzer` from GitHub `main`, `coverage.py`, `pytest`, `uv`.

**Spec:** `docs/superpowers/specs/2026-11-11-fandango-coverage-design.md`

## Global Constraints

- `requires-python = ">=3.11"`. `.python-version` contains `3.13`: the system Python has no C headers, a uv-managed one does, and a Fandango dependency compiles C.
- Dependencies: `fandango-fuzzer` (from `https://github.com/fandango-fuzzer/fandango`, branch `main`, unpinned, via `[tool.uv.sources]`), `coverage>=7.14`. Dev group: `pytest>=8`. Nothing else.
- `uv.lock` and `specs-advanced/` are gitignored and must never be committed.
- Run everything through uv: `uv sync`, `uv run pytest`.
- No result classes. Results are plain dicts with exactly the layout under "Result layout".
- Only files named `*.pickle` are read from the tree directory.
- All walks over derivation trees are iterative (explicit stack); real trees are deep.
- Bucket names: `absent`, `once`, `many`. Constraint states: `never`, `only-true`, `only-false`, `both`. Constraint kinds: `conjunction`, `disjunction`, `implication`, `forall`, `exists`, `comparison`, `expression`, `repetition`.
- Library code never prints. Warnings go through `logging.getLogger("fandango_coverage")`.
- Every commit message ends with the line `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- **Expected values in tests were derived from probed Fandango behaviour.** If a test's expectation disagrees with what Fandango does, stop and report it; do not edit the expectation to match.

### Fandango internals this plan relies on (all verified against `main` @ f4821b0)

| Name | Use |
|---|---|
| `fandango.language.parse.parse.parse(file, use_cache=False)` | returns `(grammar, constraints)`; `file` is an open text file |
| `fandango.language.parse.spec.FandangoSpec.run_code(self, filename)` | executes `self.code_text` in `self.global_vars`; `filename` is `"<stdlib>"` for the standard library, else the spec file's name |
| `grammar.rules: dict[NonTerminal, Node]` | in spec order, standard library first |
| `grammar.parse(word)` | derivation tree for a string, or `None`; checks grammar only, not `where` constraints |
| grammar nodes in `fandango.language.grammar.nodes.*` | `Alternative.alternatives`, `Concatenation.nodes`, `Repetition.node/.min/.max/.bounds_constraint` (`Star`, `Plus`, `Option` subclass `Repetition`), `NonTerminalNode.symbol`, `TerminalNode.symbol` |
| `symbol.name()`, `symbol.format_as_spec()`, `symbol.is_terminal`, `symbol.is_regex`, `symbol.value()` | `value()` is a `TreeValue` with `is_type(TreeValueType.X)`, `to_string()`, `to_bytes()`, `to_int()` |
| `Terminal._align_type(word)`, `fandango.language.symbols.terminal._compile(pattern)` | Fandango's own str/bytes alignment and regex compiler (third-party `regex` module, not `re`) |
| `Symbol._hash_cache`, `DerivationTree.hash_cache` | hash caches that are pickled and must be reset to `None` |
| `tree.symbol`, `tree.children`, `tree.sources`, `tree.find_by_origin(repetition_id)` | |
| constraint classes in `fandango.constraints.*` | `Constraint` base; `ConjunctionConstraint.constraints`, `DisjunctionConstraint.constraints`, `ImplicationConstraint.antecedent/.consequent`, `ForallConstraint.statement`, `ExistsConstraint.statement`, `ComparisonConstraint`, `ExpressionConstraint`, `RepetitionBoundsConstraint.repetition_id`; `SoftValue` in `fandango.constraints.soft` is not a `Constraint` |
| `node.fitness(tree, scope=None, local_variables=None)` → object with `.success` | `node.cache.clear()`, `node.combinations(tree, scope)` → list, `node.format_as_spec()` |

### Result layout

`first_*` values are indices into `growth` (position among used trees), or `None`.

```python
{
    "spec": str,
    "trees": {
        "total": int,
        "used": int,
        "skipped": [{"tree": str, "reason": str}],
        "failed": [{"tree": str, "reason": str}],
    },
    "summary": {
        "nonterminals": {"covered": int, "total": int},
        "symbol_counts": {"covered": int, "total": int},
        "constraints": {"exercised": int, "fully_covered": int, "total": int},
        "helper_lines": {"covered": int, "total": int},
        "helper_branches": {"covered": int, "total": int},
    },
    "nonterminals": [{"id": "<list>", "hits": int, "first_tree": int | None}],
    "symbol_counts": [
        {
            "id": "<list> -> <value>: absent",
            "rule": "<list>",
            "symbol": "<value>",
            "bucket": "absent",
            "hits": int,
            "first_tree": int | None,
        }
    ],
    "constraints": [
        {
            "id": "constraint 2 / or / operand 1: str(<start>) != '3'",
            "path": "constraint 2 / or / operand 1",
            "kind": "comparison",
            "text": "str(<start>) != '3'",
            "true": int,
            "false": int,
            "vacuous": int,
            "state": "both",
            "first_true": int | None,
            "first_false": int | None,
        }
    ],
    "helpers": {
        "functions": [
            {
                "name": str,
                "lines": {"covered": int, "total": int},
                "branches": {"covered": int, "total": int},
                "missing_lines": [{"line": int, "text": str}],
                "missing_branches": [[int, int]],
            }
        ]
    },
    "growth": [
        {
            "tree": str,
            "nonterminals": int,
            "symbol_counts": int,
            "constraints_exercised": int,
            "constraints_fully_covered": int,
            "helper_lines": int,
            "helper_branches": int,
        }
    ],
}
```

## Review Focus

1. **Pickles written by another process.** Their cached hashes are stale; without the reset every tree is skipped as "not defined in the grammar". Pinned in Task 1 (`test_iter_trees_resets_stale_hashes`) and Task 6 (end-to-end).
2. **Helpers wrapped in `exec('''...''')`.** Two of the real specs do this; without interception helper coverage silently reports one statement. Pinned in Task 4 (`test_code_inside_exec_is_measured`).
3. **Spec with no Python code, or a directory with no usable tree.** Totals of zero must not divide by zero and must render. Pinned in Task 4 (`test_spec_without_code`) and Task 6 (`test_percent_of_zero`, `test_cli_no_usable_trees`).
4. **Regex terminals.** A leaf must count for a regex terminal on a full match, not Python's prefix match, and across str/bytes. Pinned in Task 2 (`test_accepts_uses_full_match`).
5. **A tree from a different version of the spec.** It must be skipped with a reason, not crash and not be half-counted. Pinned in Task 2 (`test_check_*`) and Task 5 (`test_skipped_tree_contributes_nothing`).

## File Structure

```
pyproject.toml, .python-version, README.md
src/fandango_coverage/
  __init__.py        measure(), growth derivation; re-exports render_text, SpecError
  load.py            load_spec, iter_trees (unpickle, hash reset)
  grammar_cov.py     possible_buckets, accepts, GrammarRecorder
  constraint_cov.py  ConstraintRecorder
  helper_cov.py      HelperCoverage
  report.py          render_text
  cli.py             main
tests/
  helpers.py         shared test helpers
  specs/*.fan        tiny specs
  test_load.py, test_grammar_cov.py, test_constraint_cov.py,
  test_helper_cov.py, test_measure.py, test_report_cli.py
```

The three `*_cov.py` modules do not import each other or `load.py`.

---

### Task 1: Project scaffold and loading

**Files:**
- Create: `pyproject.toml`, `.python-version`, `src/fandango_coverage/__init__.py` (empty for now), `src/fandango_coverage/load.py`
- Create: `tests/helpers.py`, `tests/test_load.py`, `tests/specs/list.fan`, `tests/specs/constraints.fan`, `tests/specs/soft.fan`

**Interfaces:**
- Produces:
  - `class SpecError(Exception)`
  - `load_spec(spec_path: str | Path) -> tuple[Grammar, list[Constraint]]` — hard constraints only, in Fandango's order.
  - `iter_trees(tree_dir: str | Path) -> Iterator[tuple[str, DerivationTree | None, str | None]]` — yields `(tree_id, tree, None)` or `(tree_id, None, reason)`.
  - `tests/helpers.py`: `spec_path(name) -> Path`, `parsed(name, inputs) -> (grammar, constraints, trees)`, `write_pickles(directory, trees) -> None` (files `t000.pickle`, `t001.pickle`, …, one tree each).

- [ ] **Step 1: Write `pyproject.toml` and `.python-version`**

```toml
[project]
name = "fandango-coverage"
version = "0.1.0"
description = "Coverage of a Fandango spec by a set of pickled derivation trees"
requires-python = ">=3.11"
dependencies = ["fandango-fuzzer", "coverage>=7.14"]

[project.scripts]
fandango-coverage = "fandango_coverage.cli:main"

[dependency-groups]
dev = ["pytest>=8"]

[tool.uv.sources]
fandango-fuzzer = { git = "https://github.com/fandango-fuzzer/fandango", branch = "main" }

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/fandango_coverage"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

`.python-version`: `3.13`

Run: `uv sync`
Expected: resolves and installs; `uv run python -c "import fandango, coverage"` exits 0.

- [ ] **Step 2: Write the test specs**

`tests/specs/list.fan`:
```
<start> ::= <list>
<list> ::= "[" (<value> ("," <value>)*)? "]"
<value> ::= <number> | <word> | <list>
<number> ::= "1" | "2"
<word> ::= "a" | "b"
```

`tests/specs/constraints.fan`:
```
<start> ::= <item>*
<item> ::= <num> | <word>
<num> ::= "1" | "2" | "3"
<word> ::= "a" | "b"

def small(x):
    if int(str(x)) < 3:
        return True
    return False

where forall <n> in <num>: small(<n>)
where str(<start>) != "3" or len(str(<start>)) > 5
where exists <w> in <word>: str(<w>) == "a"
where len(str(<start>)) < 9 and str(<start>) != "b"
```

`tests/specs/soft.fan`:
```
<start> ::= <d>+
<d> ::= "1" | "2"

maximizing int(<start>)
where len(str(<start>)) < 5
```

- [ ] **Step 3: Write `tests/helpers.py`**

```python
import pickle
from pathlib import Path

from fandango_coverage.load import load_spec

SPECS = Path(__file__).parent / "specs"


def spec_path(name):
    return SPECS / f"{name}.fan"


def parsed(name, inputs):
    """The spec loaded, plus one derivation tree per input string."""
    grammar, constraints = load_spec(spec_path(name))
    trees = [grammar.parse(word) for word in inputs]
    assert all(tree is not None for tree in trees), "an input does not parse"
    return grammar, constraints, trees


def write_pickles(directory, trees):
    directory.mkdir(parents=True, exist_ok=True)
    for index, tree in enumerate(trees):
        (directory / f"t{index:03d}.pickle").write_bytes(pickle.dumps(tree))
```

- [ ] **Step 4: Write the failing tests in `tests/test_load.py`**

```python
import os
import pickle
import subprocess
import sys

import pytest
from fandango.language.symbols.non_terminal import NonTerminal

from fandango_coverage.load import SpecError, iter_trees, load_spec
from helpers import parsed, spec_path


def test_load_spec_returns_grammar_and_constraints():
    grammar, constraints = load_spec(spec_path("constraints"))
    assert NonTerminal("<start>") in grammar.rules
    assert [type(c).__name__ for c in constraints] == [
        "ForallConstraint",
        "DisjunctionConstraint",
        "ExistsConstraint",
        "ConjunctionConstraint",
    ]


def test_load_spec_drops_soft_constraints():
    _, constraints = load_spec(spec_path("soft"))
    assert [type(c).__name__ for c in constraints] == ["ComparisonConstraint"]


def test_load_spec_rejects_broken_spec(tmp_path):
    bad = tmp_path / "bad.fan"
    bad.write_text("<start> ::= \n")
    with pytest.raises(SpecError):
        load_spec(bad)


def test_load_spec_rejects_missing_file(tmp_path):
    with pytest.raises(SpecError):
        load_spec(tmp_path / "nope.fan")


def test_iter_trees_order_ids_and_filter(tmp_path):
    _, _, (one, two, three) = parsed("list", ["[1]", "[2]", "[]"])
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "x.pickle").write_bytes(pickle.dumps(one) + pickle.dumps(two))
    (tmp_path / "a.pickle").write_bytes(pickle.dumps(three))
    (tmp_path / "notes.txt").write_text("not a tree")
    found = list(iter_trees(tmp_path))
    assert [(tree_id, error) for tree_id, _, error in found] == [
        ("a.pickle#0", None),
        ("b/x.pickle#0", None),
        ("b/x.pickle#1", None),
    ]
    assert [tree.to_string() for _, tree, _ in found] == ["[]", "[1]", "[2]"]


def test_iter_trees_reports_corrupt_file(tmp_path):
    (tmp_path / "bad.pickle").write_bytes(b"this is not a pickle")
    [(tree_id, tree, error)] = list(iter_trees(tmp_path))
    assert (tree_id, tree) == ("bad.pickle#0", None)
    assert error.startswith("cannot unpickle: ")


def test_iter_trees_reports_non_tree(tmp_path):
    (tmp_path / "dict.pickle").write_bytes(pickle.dumps({"a": 1}))
    [(tree_id, tree, error)] = list(iter_trees(tmp_path))
    assert (tree_id, tree, error) == (
        "dict.pickle#0",
        None,
        "not a derivation tree: dict",
    )


def test_iter_trees_keeps_trees_before_a_corrupt_tail(tmp_path):
    _, _, (one,) = parsed("list", ["[1]"])
    (tmp_path / "mixed.pickle").write_bytes(pickle.dumps(one) + b"garbage")
    found = list(iter_trees(tmp_path))
    assert [(tree_id, error is None) for tree_id, _, error in found] == [
        ("mixed.pickle#0", True),
        ("mixed.pickle#1", False),
    ]


def test_iter_trees_resets_stale_hashes(tmp_path):
    # A pickle written by a process with another hash seed carries stale cached hashes.
    script = (
        "import pickle, sys; from fandango_coverage.load import load_spec; "
        "g, _ = load_spec(sys.argv[1]); "
        "open(sys.argv[2], 'wb').write(pickle.dumps(g.parse('[1,2]')))"
    )
    for seed in ("1", "2"):  # at least one differs from this process's seed
        subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(spec_path("list")),
                str(tmp_path / f"seed{seed}.pickle"),
            ],
            check=True,
            env={**os.environ, "PYTHONHASHSEED": seed},
        )
    grammar, _ = load_spec(spec_path("list"))
    for _, tree, error in iter_trees(tmp_path):
        assert error is None
        stack = [tree]
        while stack:
            node = stack.pop()
            if not node.symbol.is_terminal:
                assert node.symbol in grammar.rules
            stack.extend(node.children)
```

- [ ] **Step 5: Run the tests to verify they fail**

Run: `uv run pytest tests/test_load.py -q`
Expected: FAIL with `ImportError` (no `fandango_coverage.load`).

- [ ] **Step 6: Implement `src/fandango_coverage/load.py`**

- `load_spec`: open the file, call `parse(file, use_cache=False)`, keep constraints that are `isinstance(c, Constraint)`. Any exception from opening or parsing, and a `None` grammar, become `SpecError` carrying the path and the original message.
- `iter_trees`: `sorted(Path(tree_dir).rglob("*.pickle"))`, files only; `tree_id` is the POSIX relative path plus `#index`. Read each file with repeated `pickle.load` until end of file. On any exception from `pickle.load`, yield `(id, None, f"cannot unpickle: {exc}")` and stop reading that file. An object that is not a `DerivationTree` yields `f"not a derivation tree: {type(obj).__name__}"` and reading continues.
- Before yielding a tree, walk it iteratively over `children` and `sources` and set `node.symbol._hash_cache = None` and `node.hash_cache = None` on every node.

- [ ] **Step 7: Run the tests to verify they pass**

Run: `uv run pytest tests/test_load.py -q`
Expected: 9 passed.

- [ ] **Step 8: Commit**

```bash
git add pyproject.toml .python-version src tests
git commit -m "Add project scaffold and spec/tree loading"
```

---

### Task 2: Grammar coverage

**Files:**
- Create: `src/fandango_coverage/grammar_cov.py`, `tests/test_grammar_cov.py`
- Create: `tests/specs/reps.fan`, `tests/specs/count.fan`, `tests/specs/regex.fan`, `tests/specs/shuffled.fan`

**Interfaces:**
- Consumes: `tests/helpers.py` from Task 1.
- Produces:
  - `possible_buckets(node: Node, symbol: Symbol) -> frozenset[int]` — subset of `{0, 1, 2}`; 2 means two or more.
  - `accepts(rule_terminal: Terminal, leaf_terminal: Terminal) -> bool`
  - `class GrammarRecorder`:
    - `__init__(self, grammar: Grammar)`
    - `check(self, tree: DerivationTree) -> str | None` — reason to skip, or `None`.
    - `record(self, tree: DerivationTree, tree_index: int) -> None`
    - `nonterminal_items(self) -> list[dict]`, `symbol_count_items(self) -> list[dict]` — as in "Result layout".

- [ ] **Step 1: Write the test specs**

`tests/specs/reps.fan`:
```
<start> ::= <a>+ <b>{2,3} <c>? <d>{2}
<a> ::= "a"
<b> ::= "b"
<c> ::= "c"
<d> ::= r"[dD]" | "d"
```

`tests/specs/count.fan`:
```
<start> ::= <n> <x>{int(<n>)}
<n> ::= "1" | "2" | "3"
<x> ::= "x"
```

`tests/specs/regex.fan`:
```
<start> ::= r"x|xy+"
```

`tests/specs/shuffled.fan` (same nonterminals as `reps.fan`, arranged differently):
```
<start> ::= <a> <b> <e>
<e> ::= <c> <d>
<a> ::= "a"
<b> ::= "b"
<c> ::= "c"
<d> ::= "d"
```

- [ ] **Step 2: Write the failing tests in `tests/test_grammar_cov.py`**

```python
from fandango.language.symbols.non_terminal import NonTerminal
from fandango.language.symbols.terminal import Terminal

from fandango_coverage.grammar_cov import GrammarRecorder, accepts
from fandango_coverage.load import load_spec
from helpers import parsed, spec_path


def recorded(name, inputs):
    grammar, _, trees = parsed(name, inputs)
    recorder = GrammarRecorder(grammar)
    for index, tree in enumerate(trees):
        assert recorder.check(tree) is None
        recorder.record(tree, index)
    return recorder


def ids(items):
    return [item["id"] for item in items]


def test_items_for_alternatives_options_and_stars():
    assert ids(recorded("list", []).symbol_count_items()) == [
        "<list> -> <value>: absent",
        "<list> -> <value>: once",
        "<list> -> <value>: many",
        "<list> -> ',': absent",
        "<list> -> ',': once",
        "<list> -> ',': many",
        "<value> -> <number>: absent",
        "<value> -> <number>: once",
        "<value> -> <word>: absent",
        "<value> -> <word>: once",
        "<value> -> <list>: absent",
        "<value> -> <list>: once",
        "<number> -> '1': absent",
        "<number> -> '1': once",
        "<number> -> '2': absent",
        "<number> -> '2': once",
        "<word> -> 'a': absent",
        "<word> -> 'a': once",
        "<word> -> 'b': absent",
        "<word> -> 'b': once",
    ]


def test_items_for_bounded_repetitions():
    # <b>{2,3} and <d>{2} are always "many": no choice, no item.
    assert ids(recorded("reps", []).symbol_count_items()) == [
        "<start> -> <a>: once",
        "<start> -> <a>: many",
        "<start> -> <c>: absent",
        "<start> -> <c>: once",
        "<d> -> r'[dD]': absent",
        "<d> -> r'[dD]': once",
        "<d> -> 'd': absent",
        "<d> -> 'd': once",
    ]


def test_items_for_computed_repetition_get_all_buckets():
    assert ids(recorded("count", []).symbol_count_items())[:3] == [
        "<start> -> <x>: absent",
        "<start> -> <x>: once",
        "<start> -> <x>: many",
    ]


def test_item_fields():
    item = recorded("list", []).symbol_count_items()[3]
    assert item == {
        "id": "<list> -> ',': absent",
        "rule": "<list>",
        "symbol": "','",
        "bucket": "absent",
        "hits": 0,
        "first_tree": None,
    }


def test_symbol_counting():
    items = {
        i["id"]: i for i in recorded("list", ["[1]", "[1,2]"]).symbol_count_items()
    }
    assert sorted(i for i, item in items.items() if item["hits"]) == sorted(
        [
            "<list> -> <value>: once",
            "<list> -> <value>: many",
            "<list> -> ',': absent",
            "<list> -> ',': once",
            "<value> -> <number>: once",
            "<value> -> <word>: absent",
            "<value> -> <list>: absent",
            "<number> -> '1': absent",
            "<number> -> '1': once",
            "<number> -> '2': absent",
            "<number> -> '2': once",
        ]
    )
    assert (
        items["<value> -> <number>: once"]["hits"],
        items["<value> -> <number>: once"]["first_tree"],
    ) == (3, 0)
    assert (
        items["<list> -> <value>: many"]["hits"],
        items["<list> -> <value>: many"]["first_tree"],
    ) == (1, 1)
    assert items["<list> -> <value>: absent"]["first_tree"] is None


def test_a_leaf_counts_for_every_terminal_that_accepts_it():
    # 'd' is accepted by both r'[dD]' and 'd'; 'D' only by the regex.
    items = recorded("reps", ["abbdd", "aabbbcdD"]).symbol_count_items()
    assert [i["id"] for i in items if not i["hits"]] == ["<d> -> r'[dD]': absent"]


def test_nonterminal_items_are_the_reachable_ones_in_spec_order():
    items = recorded("list", ["[1]", "[1,2]"]).nonterminal_items()
    assert items == [
        {"id": "<start>", "hits": 2, "first_tree": 0},
        {"id": "<list>", "hits": 2, "first_tree": 0},
        {"id": "<value>", "hits": 3, "first_tree": 0},
        {"id": "<number>", "hits": 3, "first_tree": 0},
        {"id": "<word>", "hits": 0, "first_tree": None},
    ]


def test_accepts_uses_full_match():
    grammar, _ = load_spec(spec_path("regex"))
    rule_terminal = grammar.rules[NonTerminal("<start>")].symbol
    assert accepts(
        rule_terminal, Terminal("xyy")
    )  # a prefix match would stop after "x"
    assert accepts(rule_terminal, Terminal(b"xyy"))  # bytes leaf, str regex
    assert not accepts(rule_terminal, Terminal("xyz"))
    assert accepts(Terminal("ab"), Terminal("ab"))
    assert not accepts(Terminal("ab"), Terminal("abc"))


def test_check_accepts_a_fitting_tree():
    grammar, _, (tree,) = parsed("list", ["[1,[2]]"])
    assert GrammarRecorder(grammar).check(tree) is None


def test_check_rejects_wrong_root():
    grammar, _, (tree,) = parsed("list", ["[1]"])
    assert (
        GrammarRecorder(grammar).check(tree.children[0])
        == "root is <list>, not <start>"
    )


def test_check_rejects_unknown_nonterminal():
    _, _, (tree,) = parsed("list", ["[1]"])
    grammar, _ = load_spec(spec_path("reps"))
    assert (
        GrammarRecorder(grammar).check(tree) == "<list> is not defined in the grammar"
    )


def test_check_rejects_child_the_rule_does_not_mention():
    _, _, (tree,) = parsed("reps", ["abbdd"])
    grammar, _ = load_spec(spec_path("shuffled"))
    assert (
        GrammarRecorder(grammar).check(tree)
        == "<start> has a child <d> that its rule does not mention"
    )
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest tests/test_grammar_cov.py -q`
Expected: FAIL with `ImportError`.

- [ ] **Step 4: Implement `possible_buckets` and `accepts`**

Both are algorithms the tests do not fully determine:

```python
def possible_buckets(node, symbol):
    """How many `symbol` children `node` can produce: a subset of {0, 1, 2}, 2 = two or more."""
    if isinstance(node, (TerminalNode, NonTerminalNode)):
        return frozenset({1 if node.symbol == symbol else 0})
    if isinstance(node, Alternative):
        return frozenset().union(
            *(possible_buckets(a, symbol) for a in node.alternatives)
        )
    if isinstance(node, Concatenation):
        return _capped_sum(possible_buckets(n, symbol) for n in node.nodes)
    if isinstance(node, Repetition):  # also Star, Plus, Option
        inner = possible_buckets(node.node, symbol)
        low, high = (
            (0, None) if node.bounds_constraint is not None else (node.min, node.max)
        )
        # With sums capped at 2, three consecutive iteration counts already give every outcome.
        counts = [k for k in (low, low + 1, low + 2) if high is None or k <= high]
        return frozenset().union(*(_capped_sum([inner] * k) for k in counts))
    raise NotImplementedError(f"unsupported grammar node: {type(node).__name__}")


def _capped_sum(bucket_sets):
    totals = {0}
    for buckets in bucket_sets:
        totals = {min(a + b, 2) for a in totals for b in buckets}
    return frozenset(totals)


def accepts(rule_terminal, leaf_terminal):
    """Whether a grammar terminal (literal or regex) accepts the whole value of a tree leaf."""
    rule_value, leaf_value = rule_terminal.value(), leaf_terminal.value()
    bits = TreeValueType.TRAILING_BITS_ONLY
    if rule_value.is_type(bits) or leaf_value.is_type(bits):
        return (
            rule_value.is_type(bits)
            and leaf_value.is_type(bits)
            and rule_value.to_int() == leaf_value.to_int()
        )
    word = (
        leaf_value.to_string()
        if leaf_value.is_type(TreeValueType.STRING)
        else leaf_value.to_bytes()
    )
    pattern, word = rule_terminal._align_type(word)
    if rule_terminal.is_regex:
        return _compile(pattern).fullmatch(word) is not None
    return pattern == word
```

- [ ] **Step 5: Implement `GrammarRecorder`**

- `__init__`: find the nonterminals reachable from `<start>` by following `NonTerminalNode`s through `grammar.rules`; keep them in `grammar.rules` order. For each, list its rule's distinct symbols in order of first appearance. Create one nonterminal item per reachable nonterminal, and symbol-count items per (rule, symbol) for each bucket in `possible_buckets(...)` in the order absent, once, many — but only when more than one bucket is possible. Item text uses `symbol.format_as_spec()`.
- `check`: first, if the root's symbol is not `<start>`, return `f"root is {name}, not <start>"`. Then one iterative walk in document order; for each nonterminal child of each node, return `f"{child} is not defined in the grammar"` if it has no rule, otherwise `f"{parent} has a child {child} that its rule does not mention"` if its symbol is not among the parent rule's symbols. "Not defined" takes precedence for the same child. Terminal children are not checked.
- `record`: one iterative walk. For each nonterminal node: bump its nonterminal item; count its children per rule symbol (a nonterminal child counts for its own symbol; a terminal child counts for every terminal of the rule that `accepts` it — memoise `accepts` per symbol pair); then for each symbol of the rule bump the item for bucket `min(count, 2)` if that item exists. Bumping sets `first_tree` when it is `None`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `uv run pytest tests/test_grammar_cov.py -q`
Expected: 12 passed.

- [ ] **Step 7: Commit**

```bash
git add src/fandango_coverage/grammar_cov.py tests
git commit -m "Add nonterminal and symbol-count coverage"
```

---

### Task 3: Constraint coverage

**Files:**
- Create: `src/fandango_coverage/constraint_cov.py`, `tests/test_constraint_cov.py`

**Interfaces:**
- Consumes: `tests/helpers.py`; specs `constraints.fan`, `count.fan`, `list.fan`.
- Produces: `class ConstraintRecorder`:
  - `__init__(self, constraints: list[Constraint])` — wraps every node.
  - `record(self, tree: DerivationTree, tree_index: int) -> None` — evaluates every top-level constraint once.
  - `items(self) -> list[dict]` — as in "Result layout", parents before children.

- [ ] **Step 1: Write the failing tests in `tests/test_constraint_cov.py`**

```python
from fandango_coverage.constraint_cov import ConstraintRecorder
from helpers import parsed


def recorded(name, inputs):
    _, constraints, trees = parsed(name, inputs)
    recorder = ConstraintRecorder(constraints)
    for index, tree in enumerate(trees):
        recorder.record(tree, index)
    return recorder.items()


def rows(items):
    return [
        (i["path"], i["kind"], i["true"], i["false"], i["vacuous"], i["state"])
        for i in items
    ]


def test_counts_for_every_node():
    assert rows(recorded("constraints", ["", "1a", "3"])) == [
        ("constraint 1", "forall", 1, 1, 1, "both"),
        ("constraint 1 / forall / body", "expression", 1, 1, 0, "both"),
        ("constraint 2", "disjunction", 2, 1, 0, "both"),
        ("constraint 2 / or / operand 1", "comparison", 2, 1, 0, "both"),
        ("constraint 2 / or / operand 2", "comparison", 0, 3, 0, "only-false"),
        ("constraint 3", "exists", 1, 0, 2, "only-true"),
        ("constraint 3 / exists / body", "comparison", 1, 0, 0, "only-true"),
        ("constraint 4", "conjunction", 3, 0, 0, "only-true"),
        ("constraint 4 / and / operand 1", "comparison", 3, 0, 0, "only-true"),
        ("constraint 4 / and / operand 2", "comparison", 3, 0, 0, "only-true"),
    ]


def test_quantifier_over_nothing_is_vacuous_and_its_body_never_runs():
    by_path = {i["path"]: i for i in recorded("constraints", [""])}
    assert by_path["constraint 1"]["state"] == "never"
    assert by_path["constraint 1"]["vacuous"] == 1
    assert by_path["constraint 1 / forall / body"]["state"] == "never"
    assert (
        by_path["constraint 3"]["state"] == "never"
    )  # exists over nothing: vacuous, not false


def test_first_tree_indices():
    by_path = {i["path"]: i for i in recorded("constraints", ["", "1a", "3"])}
    assert (
        by_path["constraint 1"]["first_true"],
        by_path["constraint 1"]["first_false"],
    ) == (1, 2)
    assert (
        by_path["constraint 2 / or / operand 2"]["first_true"],
        by_path["constraint 2 / or / operand 2"]["first_false"],
    ) == (None, 0)


def test_id_is_path_and_text():
    item = recorded("constraints", [])[1]
    assert item["text"] == "small(<n>)"
    assert item["id"] == "constraint 1 / forall / body: small(<n>)"


def test_same_tree_twice_is_counted_twice():
    assert rows(recorded("constraints", ["1a", "1a"]))[1] == (
        "constraint 1 / forall / body",
        "expression",
        2,
        0,
        0,
        "only-true",
    )


def test_repetition_bounds_constraint():
    assert rows(recorded("count", ["2xx"])) == [
        ("constraint 1", "repetition", 1, 0, 0, "only-true")
    ]


def test_repetition_bounds_is_vacuous_without_that_repetition():
    _, constraints, _ = parsed("count", [])
    _, _, (other_tree,) = parsed("list", ["[1]"])
    recorder = ConstraintRecorder(constraints)
    recorder.record(other_tree, 0)
    assert rows(recorder.items()) == [("constraint 1", "repetition", 0, 0, 1, "never")]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_constraint_cov.py -q`
Expected: FAIL with `ImportError`.

- [ ] **Step 3: Implement `ConstraintRecorder`**

Enumerate nodes depth-first, parents first. Kind and children by class:

| Class | kind | children (path suffix) |
|---|---|---|
| `ConjunctionConstraint` | `conjunction` | each of `.constraints` (` / and / operand k`, k from 1) |
| `DisjunctionConstraint` | `disjunction` | each of `.constraints` (` / or / operand k`) |
| `ImplicationConstraint` | `implication` | `.antecedent` (` / implies / antecedent`), `.consequent` (` / implies / consequent`) |
| `ForallConstraint` | `forall` | `.statement` (` / forall / body`) |
| `ExistsConstraint` | `exists` | `.statement` (` / exists / body`) |
| `ComparisonConstraint` | `comparison` | none |
| `ExpressionConstraint` | `expression` | none |
| `RepetitionBoundsConstraint` | `repetition` | none |

Root path is `constraint k` (k from 1, position in the list given). `text` is `node.format_as_spec()`; `id` is `f"{path}: {text}"`. Any other class raises `NotImplementedError`.

Wrap each node by assigning to the instance, so Fandango's own recursive calls go through the wrapper. The recording rule is the part the tests do not fully determine:

```python
def _wrap(self, node, item):
    original_fitness = node.fitness
    matches = [None]
    if item["kind"] in ("comparison", "expression"):
        original_combinations = node.combinations

        def combinations(tree, scope=None):
            found = original_combinations(tree, scope)
            matches[0] = len(found)
            return found

        node.combinations = combinations

    def fitness(tree, scope=None, local_variables=None):
        node.cache.clear()  # every evaluation must really run
        real_before = self._real
        matches[0] = None
        result = original_fitness(tree, scope, local_variables)
        if item["kind"] in ("comparison", "expression"):
            real = bool(matches[0])
        elif item["kind"] == "repetition":
            real = bool(tree.find_by_origin(node.repetition_id))
        else:  # composite: did any leaf below really evaluate?
            real = self._real > real_before
        if real and item["kind"] in ("comparison", "expression", "repetition"):
            self._real += 1
        self._count(
            item, "vacuous" if not real else "true" if result.success else "false"
        )
        return result

    node.fitness = fitness
```

`self._real` is a counter of real leaf evaluations, starting at 0. `_count` increments the counter and, for `true` / `false`, sets `first_true` / `first_false` to the current tree index when `None`. `record` stores the tree index and calls `root.fitness(tree)` on each top-level constraint. `items()` returns copies with `state` computed from the `true` and `false` counts.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_constraint_cov.py -q`
Expected: 7 passed.

- [ ] **Step 5: Commit**

```bash
git add src/fandango_coverage/constraint_cov.py tests/test_constraint_cov.py
git commit -m "Add constraint coverage"
```

---

### Task 4: Helper-code coverage

**Files:**
- Create: `src/fandango_coverage/helper_cov.py`, `tests/test_helper_cov.py`, `tests/specs/execspec.fan`

**Interfaces:**
- Consumes: `load_spec`, `tests/helpers.py`.
- Produces: `class HelperCoverage`, a context manager:
  - `__enter__` creates a temporary directory, patches `FandangoSpec.run_code`, starts `coverage.Coverage(branch=True, data_file=None, include=[<tmpdir>/*])`. The spec must be loaded inside the `with`.
  - `sample(self, tree_index: int) -> None` — remembers `tree_index` as the first-seen index of every line and arc executed since the last sample. Call with `-1` after loading the spec, then once after each tree.
  - `finish(self, last_index: int) -> tuple[dict, list[int], list[int]]` — stops coverage; returns the `helpers` dict of "Result layout", the first-seen index of each covered line, and of each covered branch. Must be called inside the `with`.
  - `__exit__` stops coverage if still running, restores `run_code`, deletes the temporary directory.

- [ ] **Step 1: Write `tests/specs/execspec.fan`**

```
<start> ::= <num>
<num> ::= "1" | "2" | "3"

exec('''
def small(x):
    if int(str(x)) < 3:
        return True
    return False
''')

where small(<start>)
```

- [ ] **Step 2: Write the failing tests in `tests/test_helper_cov.py`**

```python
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
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest tests/test_helper_cov.py -q`
Expected: FAIL with `ImportError`.

- [ ] **Step 4: Implement `HelperCoverage`**

The patch and the `exec` replacement are the parts the tests do not determine:

```python
def _patched_run_code(self_cov, original):
    def run_code(spec, filename="<input_>"):
        if filename.startswith("<"):  # "<stdlib>" and other non-file sources
            return original(spec, filename)
        text = spec.code_text
        path = self_cov._write("spec_code.py", text)
        spec.global_vars["exec"] = self_cov._traced_exec
        spec.code_text = compile(
            text, path, "exec"
        )  # run_code exec()s whatever code_text holds
        try:
            return original(spec, filename)
        finally:
            spec.code_text = text

    return run_code


def _traced_exec(self, source, globals=None, locals=None):
    frame = sys._getframe(1)
    if globals is None:
        globals, locals = frame.f_globals, frame.f_locals
    elif locals is None:
        locals = globals
    if isinstance(source, str):
        self._exec_count += 1
        source = compile(
            source, self._write(f"spec_exec_{self._exec_count}.py", source), "exec"
        )
    builtins.exec(source, globals, locals)
```

`_write(name, text)` writes into the temporary directory and returns the path.

- `sample(index)`: `data = self._coverage.get_data()`; for each measured file, each line in `data.lines(file)` and each arc in `data.arcs(file)` not seen before gets first-seen index `index`. Keys are `(file, line)` and `(file, (from, to))`.
- `finish(last_index)`: stop coverage; `self._coverage.json_report(outfile=<tmpdir>/coverage.json)`; treat `coverage.exceptions.NoDataError` as an empty report. For each file in the report (sorted by name) and each entry of its `functions` map (in file order): name is the key, or `<module>` for the empty key; `lines` from `summary.covered_lines` / `summary.num_statements`; `branches` from `summary.covered_branches` / `summary.num_branches`; `missing_lines` with the stripped source text read from the temporary file; `missing_branches` as given. Drop entries with zero statements.
- First-seen lists: for every `(file, line)` in a file's `executed_lines`, and every `(file, branch)` in its `executed_branches`, the sampled first-seen index, or `last_index` if it was never sampled. That fallback keeps the last growth entry equal to the totals.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest tests/test_helper_cov.py -q`
Expected: 6 passed.

- [ ] **Step 6: Commit**

```bash
git add src/fandango_coverage/helper_cov.py tests
git commit -m "Add helper-code coverage"
```

---

### Task 5: `measure()` and the growth curve

**Files:**
- Modify: `src/fandango_coverage/__init__.py`
- Create: `tests/test_measure.py`

**Interfaces:**
- Consumes: `load_spec`, `iter_trees`, `SpecError` (Task 1); `GrammarRecorder` (Task 2); `ConstraintRecorder` (Task 3); `HelperCoverage` (Task 4).
- Produces: `measure(spec_path: str | Path, tree_dir: str | Path) -> dict` — the full "Result layout". Raises `SpecError` for an unusable spec and `NotADirectoryError` when `tree_dir` is not a directory. `SpecError` is re-exported from the package.

- [ ] **Step 1: Write the failing tests in `tests/test_measure.py`**

```python
import json
import pickle

import pytest

from fandango_coverage import SpecError, measure
from fandango_coverage.constraint_cov import ConstraintRecorder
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
    assert [
        len(result[key]) for key in ("nonterminals", "symbol_counts", "constraints")
    ] == [4, 17, 10]


def test_growth_curve(trees_dir):
    growth = measure(spec_path("constraints"), trees_dir)["growth"]
    keys = (
        "tree",
        "nonterminals",
        "symbol_counts",
        "constraints_exercised",
        "constraints_fully_covered",
        "helper_lines",
        "helper_branches",
    )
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
        "total": 4,
        "used": 3,
        "failed": [],
        "skipped": [
            {"tree": "zzz.pickle#0", "reason": "<list> is not defined in the grammar"}
        ],
    }
    assert (result["summary"], result["growth"]) == (
        baseline["summary"],
        baseline["growth"],
    )


def test_failing_constraint_evaluation_is_reported(trees_dir, monkeypatch):
    def boom(self, tree, tree_index):
        raise RuntimeError("boom")

    monkeypatch.setattr(ConstraintRecorder, "record", boom)
    result = measure(spec_path("constraints"), trees_dir)
    assert result["trees"]["used"] == 3
    assert result["trees"]["failed"] == [
        {"tree": f"t00{i}.pickle#0", "reason": "RuntimeError: boom"} for i in range(3)
    ]
    assert len(result["growth"]) == 3
    assert result["summary"]["nonterminals"] == {
        "covered": 4,
        "total": 4,
    }  # grammar counts stay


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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_measure.py -q`
Expected: FAIL with `ImportError` (no `measure`).

- [ ] **Step 3: Implement `measure` in `src/fandango_coverage/__init__.py`**

Order of operations, all inside `with HelperCoverage() as helpers:`:

1. Check `tree_dir` is a directory, else `NotADirectoryError`.
2. `load_spec`; build `GrammarRecorder` and `ConstraintRecorder`; wrap a `NotImplementedError` from either in `SpecError`. `helpers.sample(-1)`.
3. For each `(tree_id, tree, error)` of `iter_trees`: count it; `reason = error or grammar_recorder.check(tree)`; if there is a reason, log a warning `f"skipping {tree_id}: {reason}"`, append to `skipped`, continue. Otherwise its index is the number of used trees so far; `grammar_recorder.record`; then `constraint_recorder.record` inside `try`, where any `Exception` logs a warning and appends `{"tree": tree_id, "reason": f"{type(exc).__name__}: {exc}"}` to `failed`; then `helpers.sample(index)`.
4. `helpers.finish(len(used) - 1)`.

Growth: a private `_cumulative(first_indices, n) -> list[int]` returning, for each `i` in `range(n)`, how many of the indices are not `None` and `<= i`. Feed it: nonterminal `first_tree`s; symbol-count `first_tree`s; for constraints *exercised*, the smaller of `first_true` / `first_false` that is not `None`; for *fully covered*, the larger when both are set; the two helper lists. Summary numbers are computed from the item lists and from the helper function entries (sums of `covered` and `total`).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_measure.py -q`
Expected: 7 passed.

- [ ] **Step 5: Commit**

```bash
git add src/fandango_coverage/__init__.py tests/test_measure.py
git commit -m "Add measure() and the growth curve"
```

---

### Task 6: Text report, CLI, README

**Files:**
- Create: `src/fandango_coverage/report.py`, `src/fandango_coverage/cli.py`, `tests/test_report_cli.py`, `README.md`
- Modify: `src/fandango_coverage/__init__.py` (re-export `render_text`)

**Interfaces:**
- Consumes: `measure`, `SpecError`.
- Produces:
  - `render_text(result: dict) -> str`
  - `main(argv: list[str] | None = None) -> int` — console script `fandango-coverage SPEC TREE_DIR [--json FILE]`.

- [ ] **Step 1: Write the failing tests in `tests/test_report_cli.py`**

```python
import json
import subprocess
import sys
from pathlib import Path

import pytest

from fandango_coverage import measure, render_text
from fandango_coverage.cli import main
from helpers import parsed, spec_path, write_pickles


@pytest.fixture
def trees_dir(tmp_path):
    _, _, trees = parsed("constraints", ["", "1a"])
    write_pickles(tmp_path / "trees", trees)
    return tmp_path / "trees"


def test_report(trees_dir):
    text = render_text(measure(spec_path("constraints"), trees_dir))
    assert text.splitlines()[:6] == [
        f"fandango-coverage: {spec_path('constraints')}, 2 trees (0 skipped, 0 failed)",
        "",
        "Nonterminals     4 / 4 (100.0%)",
        "Symbol counts    11 / 17 (64.7%)",
        "Constraints      exercised 10 / 10 (100.0%), fully covered 0 / 10 (0.0%)",
        "Helper code      lines 3 / 4 (75.0%), branches 1 / 2 (50.0%)",
    ]
    assert "Uncovered nonterminals:" not in text  # nothing to list
    assert "Uncovered symbol counts:\n  <start> -> <item>: once\n" in text
    assert "Constraints not fully covered:\n" in text
    assert "  only-false constraint 2 / or / operand 2: len(str(<start>)) > 5\n" in text
    assert (
        "Helper code not covered:\n  small: 2 / 3 lines, 1 / 2 branches\n      return False\n"
        in text
    )
    assert "Skipped trees:" not in text and "Failed trees:" not in text


def test_report_lists_skipped_trees(trees_dir):
    (trees_dir / "bad.pickle").write_bytes(b"nope")
    text = render_text(measure(spec_path("constraints"), trees_dir))
    assert "3 trees (1 skipped, 0 failed)" in text
    assert "Skipped trees:\n  bad.pickle#0: cannot unpickle: " in text


def test_percent_of_zero(tmp_path):
    _, _, trees = parsed("list", ["[1]"])
    write_pickles(tmp_path, trees)
    text = render_text(measure(spec_path("list"), tmp_path))
    assert "Constraints      exercised 0 / 0 (n/a), fully covered 0 / 0 (n/a)" in text
    assert "Helper code      lines 0 / 0 (n/a), branches 0 / 0 (n/a)" in text


def test_cli_prints_report_and_writes_json(trees_dir, tmp_path, capsys):
    out = tmp_path / "result.json"
    assert (
        main([str(spec_path("constraints")), str(trees_dir), "--json", str(out)]) == 0
    )
    assert capsys.readouterr().out.startswith("fandango-coverage: ")
    assert json.loads(out.read_text()) == measure(spec_path("constraints"), trees_dir)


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
    assert (
        result["growth"][-1]["symbol_counts"]
        == result["summary"]["symbol_counts"]["covered"]
    )
    assert (
        result["growth"][-1]["helper_lines"]
        == result["summary"]["helper_lines"]["covered"]
    )
    assert (
        result["growth"][-1]["helper_branches"]
        == result["summary"]["helper_branches"]["covered"]
    )
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_report_cli.py -q`
Expected: FAIL with `ImportError`.

- [ ] **Step 3: Implement `render_text` in `report.py`**

Exact copy. `pct(covered, total)` is `f"{100 * covered / total:.1f}%"`, or `n/a` when `total` is 0. `N` is `trees.total`.

```
fandango-coverage: {spec}, {N} trees ({len(skipped)} skipped, {len(failed)} failed)

Nonterminals     {c} / {t} ({pct})
Symbol counts    {c} / {t} ({pct})
Constraints      exercised {c} / {t} ({pct}), fully covered {c} / {t} ({pct})
Helper code      lines {c} / {t} ({pct}), branches {c} / {t} ({pct})
```

Then these sections, each preceded by a blank line and omitted when it has no entries:

| Heading | Entries | Line format |
|---|---|---|
| `Uncovered nonterminals:` | nonterminal items with `hits == 0` | `  {id}` |
| `Uncovered symbol counts:` | symbol-count items with `hits == 0` | `  {id}` |
| `Constraints not fully covered:` | constraint items whose state is not `both` | `  {state:<10} {id}` |
| `Helper code not covered:` | functions with a missing line or branch | `  {name}: {c} / {t} lines, {c} / {t} branches`, then each missing line's text as `      {text}` |
| `Skipped trees:` | `trees.skipped` | `  {tree}: {reason}` |
| `Failed trees:` | `trees.failed` | `  {tree}: {reason}` |

The text ends with a newline.

- [ ] **Step 4: Implement `main` in `cli.py` and re-export `render_text`**

`argparse` with positionals `spec`, `tree_dir` and option `--json FILE`. Configure `logging.basicConfig(level=logging.WARNING, format="%(message)s")` (stderr). On `SpecError` or `OSError` from `measure`: print `f"fandango-coverage: {exc}"` to stderr, return 1. Otherwise print `render_text(result)` to stdout without an extra newline, write `json.dumps(result, indent=2)` to `--json` if given, and return 0 if `result["trees"]["used"] > 0` else 1.

- [ ] **Step 5: Run the whole suite**

Run: `uv run pytest -q`
Expected: 48 passed.

- [ ] **Step 6: Write `README.md`**

Sections, in this order, short:
1. One-paragraph description.
2. Install: `uv sync`; needs a C compiler; uses unreleased Fandango `main` because `--format=pickle` is not on PyPI yet; whatever a spec imports must be installed too.
3. Usage: `fandango fuzz -f spec.fan -n 100 --format=pickle -d trees/`, then `uv run fandango-coverage spec.fan trees/ --json result.json`; the library call `measure(spec, dir)` / `render_text(result)`.
4. What is measured: nonterminals, symbol counts (with the `<list>` example from the spec), constraints (the four states and what `vacuous` means), helper code.
5. Limitations: copy the "Known limitations" list of the spec, plus: only unpickle trees you produced yourself, since unpickling runs code.

- [ ] **Step 7: Commit**

```bash
git add src/fandango_coverage tests/test_report_cli.py README.md
git commit -m "Add text report, CLI and README"
```

---

### Task 7: Check against the real specs

No new code unless a defect shows up; then fix it test-first in the owning module and commit.

**Files:** none (scratch output only; `specs-advanced/` is not committed).

- [ ] **Step 1: Generate trees for three real specs**

For each of `json`, `png`, `jpg` (plain, large with helpers, helpers inside `exec`), into a scratch directory outside the repository:

Run: `uv run fandango fuzz -f specs-advanced/<name>.fan -n 20 --format=pickle -d <scratch>/<name>`
Expected: 20 `.pickle` files each.

- [ ] **Step 2: Run the tool on each**

Run: `uv run fandango-coverage specs-advanced/<name>.fan <scratch>/<name> --json <scratch>/<name>.json`
Expected, for each: exit code 0; `20 trees (0 skipped, 0 failed)`; no traceback. For `jpg`: helper code reports more than 100 lines in total (its helpers live inside `exec`). For `json`: helper code `0 / 0 (n/a)`. The last `growth` entry of each JSON equals its `summary`.

- [ ] **Step 3: Report**

State for each spec the four summary lines and the run time, and anything surprising in the uncovered lists.
