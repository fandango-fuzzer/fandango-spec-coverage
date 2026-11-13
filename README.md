# fandango-coverage

Reports how much of a [Fandango](https://fandango-fuzzer.github.io) spec a
set of derivation trees covers: its grammar, its constraints, and the Python
code inside the spec. It takes a `.fan` file and a directory of trees
written by `fandango fuzz --format=pickle`, and prints a summary plus,
optionally, the full result as JSON.

## Install

```
uv sync
```

- A Fandango dependency compiles C, so a C compiler is needed.
- Fandango is installed from the `main` branch on GitHub, unpinned:
  `--format=pickle` is not in a PyPI release yet.
- Whatever your spec imports must be installed in the same environment.

## Usage

```
uv run fandango fuzz -f spec.fan -n 100 --format=pickle -d trees/
uv run fandango-coverage spec.fan trees/ --json result.json
```

Only files named `*.pickle` are read, recursively, in file-name order. Trees
that cannot be read or do not fit the grammar are skipped and listed. The
exit status is 0 if at least one tree was used.

As a library:

```python
from fandango_coverage import measure, render_text

result = measure("spec.fan", "trees/")  # a plain dict, JSON-serialisable
print(render_text(result), end="")
```

The layout of the result is described by the `TypedDict`s in
`src/fandango_coverage/result.py`.

To compare two runs, diff their JSON files. The `growth` list in the result
gives cumulative coverage after each tree.

## What is measured

**Nonterminals.** Those reachable from `<start>`; covered when one occurs
in a tree.

**Symbol counts.** For every rule and every symbol on its right-hand side,
how many children of that symbol a node can have: `absent` (0), `once` (1)
or `many` (2 or more). Each bucket the rule permits is an item, unless only
one is possible. For example,

```
<list> ::= "[" (<value> ("," <value>)*)? "]"
```

gives no items for the brackets, and `absent` / `once` / `many` for both
`<value>` and `","`. This stands in for alternative, option and repetition
coverage: an alternation `a | b` shows up as `absent` / `once` for each of
`a` and `b`.

**Constraints.** Every node of every `where` constraint (conjunction,
disjunction, forall, exists, and the comparison or expression
leaves), plus the constraints Fandango generates for repetitions with
computed bounds. Each node counts its evaluations as `true`, `false` or
`vacuous`, and ends in one of four states:

| State | Meaning |
|---|---|
| `never` | never really evaluated |
| `only-true` | evaluated, always true |
| `only-false` | evaluated, always false |
| `both` | seen both true and false: fully covered |

An evaluation is `vacuous` when it had nothing to check: a `forall` over
zero elements, or a leaf whose nonterminals do not occur in the tree.
Soft constraints (`minimizing`, `maximizing`) are ignored.

**Helper code.** Line and branch coverage of the spec's Python code, per
function, measured with coverage.py while the constraints are evaluated.
Code inside `exec('''...''')` strings is included; module-level code is
reported as `<module>`.

## Untracked alternatives

Symbol counts show that an alternative was used only if it gives some symbol
a count that the rule does not permit without it. For every other
alternative, all items of the rule can be covered without the alternative
ever being used. The tool warns about each of these when it loads the spec:

```
fandango_coverage:WARNING: spec.fan: <pair>: symbol counts cannot tell whether the alternative <a> <b> is used; give it a nonterminal of its own to track it
```

To track such an alternative, move it into a rule of its own. Its use then
shows up as a count of the new nonterminal:

```
<pair> ::= <a> <b> | <b> <a>     # before: no items at all

<pair> ::= <ab> | <ba>           # after: <ab> and <ba>, absent / once each
<ab> ::= <a> <b>
<ba> ::= <b> <a>
```

The rewrite adds a node to the trees. Trees generated from the old spec no
longer fit the new one, and a constraint that selects direct children
(`<pair>.<a>`) has to follow.

- An alternative written several times in one alternation, to make it more
  likely, counts as one.
- The orders of a permutation (`[[<a> <b>]]`) are not reported.
- Rules that cannot be reached from `<start>` are not checked.
- Two terminals of one rule that accept the same value are not detected.

## Limitations

- Symbol-count coverage cannot tell apart alternatives built from the same
  symbols in a different order or grouping (`<a> <b> | <b> <a>`), and does
  not see which symbols occur together. The tool warns about the
  alternatives this affects; see "Untracked alternatives".
- Each symbol of an alternation gets its own `absent` item, which is
  covered as soon as another alternative is used. Percentages are therefore
  somewhat higher than a per-alternative metric would give.
- If two terminals of one rule accept the same value, a child counts for
  both.
- Helper functions used only by generators appear uncovered.
- State that the spec's own code keeps between trees (caches, for example)
  lives for the whole run; a cache that is never cleared grows with the
  number of trees.
- If the spec switches Python's garbage collector off (`gc.disable()`), it
  stays off: trees are cyclic, so memory then grows with every tree.
- Helper line numbers refer to regenerated code, not the `.fan` file.
- An `exec()` in the spec without explicit namespaces runs in the spec's
  globals, also when it is called inside a function.
- An `exists` over zero elements is reported as vacuous, not as false.
- Boolean logic written inside a leaf expression is not broken down; the
  leaf is one item.
- No `.fan` line numbers.
- Depends on unreleased Fandango and on its internals.
- Only unpickle trees you produced yourself: unpickling runs code.

## Development

```
uv run pytest        # the tests; beartype checks the type hints while they run
uv run mypy          # static type check (strict)
uv run ruff check    # lint, with the same rules as Fandango
uv run ruff format   # format
```

The design is described in
`docs/superpowers/specs/2026-11-11-fandango-coverage-design.md`.
