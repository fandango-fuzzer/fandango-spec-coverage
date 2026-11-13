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
- Fandango is installed from the `feat/traceable-alternatives` branch on
  GitHub, unpinned: `--format=pickle` is not in a PyPI release yet, and node
  ids that depend only on a spec's contents (not on how its file is named)
  are not in `main` yet.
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

To compare two runs, diff their JSON files. Every item has the position, among
the trees that were used, of the first one that covered it (`first_tree`, or
`first_true` and `first_false` for a constraint).

## What is measured

**Nonterminals.** Those reachable from `<start>`; covered when one occurs
in a tree.

**Alternatives.** Every alternative of every alternation in a reachable
rule; covered when it helped to produce the children of some node. A tree
does not record which alternative was chosen, so the tool reads it off the
children of each node, by matching their sequence against the rule. For
example,

```
<pair> ::= <a> <b> | <b> <a>
```

gives two items, told apart by the order of the children.

- An alternative written several times in one alternation is an item every
  time. The copies give the same children, so only the first is ever counted,
  and all of them are reported as ambiguous: do not repeat an alternative to
  make it more likely.
- A permutation (`[[<a> <b> <c>]]`) counts too. Fandango turns it into nested
  alternations, one for each symbol that can come next, and every
  alternative of those is an item.
- A node counts once for an alternative, however often a repetition made it
  use that alternative.
- A tree with a node whose children do not match its rule does not fit the
  grammar and is skipped.

**Repetitions.** For every repetition in a rule (`*`, `+`, `?`, `{..}`), how
many rounds it took in a node: `none` (0), `once` (1) or `many` (2 or more).
Each of these that the repetition permits is an item, unless only one is
possible. For example,

```
<list> ::= "[" (<value> ("," <value>)*)? "]"
```

gives `none` / `once` for the option and `none` / `once` / `many` for the
repetition in it.

- `<b>{2,3}` always takes several rounds, so it has no items. A repetition
  with computed bounds (`<x>{int(<n>)}`) may take any number of rounds.
- A repetition that is not reached takes no part: in `[]` the option took no
  rounds, and nothing is counted for the repetition in it.
- A repetition inside another one runs once per round of the outer one. A
  node counts once for each number of rounds that occurred.
- The text of a repetition is as Fandango prints it, which drops the
  parentheses of a group: the option above reads `<value> ',' <value>*?`.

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
| `both` | seen both true and false |

A node is fully covered once it is `both`. A node that every tree of the spec
fulfils cannot get there: a `where` constraint itself, and all that an `and`
or a `forall` among those is made of. Such a node is marked `must_hold` and
is fully covered once it was seen true. What an `or` or an `exists` is made
of may be true or false, and has to be seen both ways.

An evaluation is `vacuous` when it had nothing to check: a `forall` over
zero elements, or a leaf whose nonterminals do not occur in the tree.
Soft constraints (`minimizing`, `maximizing`) are ignored.

**Helper code.** Every line and every branch of the spec's Python code,
measured with coverage.py while the constraints are evaluated. Its `hits`
count the trees that ran it; loading the spec counts for the first tree.
Code inside `exec('''...''')` strings is included; module-level code is
reported as `<module>`.

## Ambiguous alternatives

Sometimes the children of a node do not tell which alternative produced
them. With

```
<x> ::= <a>? <b> | <b>
```

a lone `<b>` fits both alternatives. The tool then counts the first one that
fits, which may not be the one that was used. After the trees, it warns
about every alternative this can happen to:

```
fandango_coverage:WARNING: spec.fan: <x>: the children of a node do not always tell whether the alternative <a>? <b> was used; give it a nonterminal of its own
```

An alternative is reported if some sequence of children fits its rule both
with and without it. That includes alternatives that can both produce no
children at all (`<a>* | <b>*`), and a literal that a regex of the same rule
accepts (`r"[dD]" | "d"`). Rules that cannot be reached from `<start>` are
not checked.

The rounds of a repetition are read off the children in the same way, and
reported in the same way: in `<a>* <a>*`, either repetition may have produced
an `<a>`. The tool gives a repetition no more rounds than it has to, so here
all go to the second one, and warns that the children "do not always tell how
many rounds the repetition `<a>*` took". A repetition in an ambiguous
alternative is ambiguous with it.

Whether two regexes accept the same value (`r"[a-m]" | r"[k-z]"`) is not
decided from the spec. The spec is therefore checked after the trees have
been read: when a tree has a leaf that two terminals of its rule accept, the
alternatives this makes ambiguous are reported too. So the tool never
takes the first of several fits without a warning about that alternative.

To make such an alternative unambiguous, move it into a rule of its own:

```
<x> ::= <a>? <b> | <b>     # before

<x> ::= <ab> | <b>         # after
<ab> ::= <a>? <b>
```

The rewrite adds a node to the trees. Trees generated from the old spec no
longer fit the new one, and a constraint that selects direct children
(`<x>.<a>`) has to follow.

The check needs only a grammar and can be used on its own:

```python
from fandango_coverage.lint import lint, reachable_rules
from fandango_coverage.load import load_spec

grammar, _ = load_spec("spec.fan")
print("\n".join(lint(reachable_rules(grammar))))
```

## Limitations

- Where the children of a node fit its rule in more than one way,
  alternative and repetition coverage are a guess; see "Ambiguous
  alternatives".
- Two repetitions with computed bounds next to each other
  (`<x>{f(<n>)} <x>{g(<n>)}`) are ambiguous: the bounds are not evaluated.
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
