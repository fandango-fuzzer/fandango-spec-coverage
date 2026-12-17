# fandango-coverage

> Disclaimer: Heavily Claude-assisted, not 100% reviewed _yet_.

Reports how much of a [Fandango](https://fandango-fuzzer.github.io) spec a
set of derivation trees covers: its grammar, its constraints, and the Python
code inside the spec. It takes a `.fan` file and a directory of trees
written by `fandango fuzz --format=pickle`, and prints a summary plus,
optionally, the full result as JSON and the spec as a page colored by coverage.

## Install

```
uv sync
```

- A Fandango dependency compiles C, so a C compiler is needed.
- Fandango is pinned to release 1.3.2, the first with `--format=pickle` and
  with node ids that depend only on a spec's contents (not on how its file is
  named).
- Whatever your spec imports must be installed in the same environment.

## Usage

Check the spec first:

```
uv run fandango-coverage --lint spec.fan
```

A tree records the children of every node, not which alternative or how many
rounds of a repetition produced them. The linter lists the places where the
children do not tell, so that coverage there would be a guess:

```
spec.fan: <x>: the children of a node do not always tell whether the alternative <a>? <b> was used; give it a nonterminal of its own
```

Here `<x> ::= <a>? <b> | <b>`, and a lone `<b>` fits both alternatives. Moving
`<a>? <b>` into a rule of its own settles it. The linter also reports a
repetition that only repeats another one, such as `(<a>+)?`, with the one
repetition to write instead (`<a>*`).

The linter also checks that converters go both ways: if `<a>` is made from
`<b>` (`<a> ::= ... := f(<b>)`), then `<b>` needs a converter that uses `<a>`
(`<b> ::= ... := g(<a>)`). Fandango needs it to parse, as an input has `<a>`
only. Without it parsing fails, or gives a `<b>` that has nothing to do with
`<a>`. Whether `g` really undoes `f` is not checked.

The exit status is 1 if anything is reported. No trees are needed.

Then generate trees and measure:

```
uv run fandango fuzz -f spec.fan -n 100 --format=pickle -d trees/
uv run fandango-coverage spec.fan trees/ --json result.json --html spec.html
```

This runs the linter too, and logs what it reports. Only files named
`*.pickle` are read, recursively, in file-name order. Trees that cannot be
read or do not fit the grammar are skipped and listed. The exit status is 0
if at least one tree was used.

The files are shared out among as many processes as there are cores, or as
`-j N` tells. The result does not depend on that number, except for helper
code that keeps values between trees: see Limitations.

`-k N` sets how long the paths are that are counted (see Alt-paths and Paths
below): those of 2 to N steps, 3 unless given. With `-k 1` none are.

`--html` writes the spec as a page, each part colored by how often it was
covered: red for never, then from light blue for once to dark blue for the
most often, on a logarithmic scale. Where several things are written at one
place, the part is white and each of them has a small marker after it, in
its own color: `none`, `once` and `many` for the rounds of a repetition,
`true` and `false` for a constraint that may be either, `to line 3` for a
branch of a line of code. A constraint that every tree fulfils colors its
part by how often it was seen true. Pointing at a part or a marker says what
it is, with its count. Paths are not on the page.

The page shows the spec as Fandango writes it out, not your file: without
comments, and in another order. First the rules that are reachable from
`<start>`, then the constraints, then the code as it is run. The result has
that text as `written`, and every item tells `at` which characters of it it
is.

Every item has the position, among the trees that were used, of the first
one that covered it (`first_tree`, or `first_true` and `first_false` for a
constraint).

### Comparing runs

Measure each run once, with `--json`, then compare the results:

```
uv run fandango-coverage gain --of a1.json a2.json --over b1.json b2.json --json gain.json --html gain.html
```

`--of` takes the results of the runs in question (A), `--over` those of the
baseline (B). For every kind of item this prints the gain of A over B, and
how many items neither group covers, only A, only B, and both:

```
fandango-coverage gain: spec.fan
A: the results in question (--of)
  a1.json: 100 trees
  a2.json: 100 trees
B: the baseline (--over)
  b1.json: 100 trees
  b2.json: 80 trees

                   gain   neither  A only  B only  both
Nonterminals       0.0%         0       0       0     4
Alternatives      37.5%         1       2       1     3
Repetitions       25.0%         0       1       0     2
Alt-paths of 2    30.0%       n/a       2       1     4
```

- Every result is listed by its file, with the number of trees it read:
  the one its own report gives, skipped trees included.
- The gain is the median, over the results of A, of what a result covers
  that no result of B does, as a share of what the results of B cover
  together. It is `n/a` if B covers nothing of the kind.
- The four counts are of what the results of a group cover together.
- A constraint that may be false counts twice: once for being seen true,
  once for being seen false. One that every tree of the spec fulfils counts
  once, for true: seen false, it only tells of a tree that is not of the spec.
- Of paths only the covered ones are known, so there is no "neither".
- The results have to be of the same spec, written out by the same
  Fandango, and measured with the same `-k`; otherwise nothing is compared.

`--html` writes the spec as a page like the one above, with all of this on
top, so that the page says by itself what A and B are, and each part or
marker colored by which group covers it: red for
neither, yellow for A only, blue for B only, green for both. Pointing at
one says in how many results of each group it was covered.

### As a library

All there is belongs to one class:

```python
from fandango_coverage import SpecCoverage

coverage = SpecCoverage("spec.fan")  # loads the spec, once; k=4 for longer paths
print(coverage.lint())  # the linter's warnings, a list of strings
coverage.add("trees/")  # the trees pickled under a directory
coverage.add(trees)  # or the trees themselves; as often as there are more
result = coverage.result()  # of all the trees so far: a plain dict, JSON-serialisable

print(SpecCoverage.render_text(result), end="")
page = SpecCoverage.render_html(result)  # what --html writes

found = SpecCoverage.gain([result], [other])  # other: the result of other trees
found = SpecCoverage.gain(
    {"mine": result}, {"theirs": other}
)  # or by name, for the reports
print(SpecCoverage.render_gain_text(found), end="")  # what gain prints
page = SpecCoverage.render_gain_html(found)  # what gain --html writes
```

What needs the spec is a method, what only needs results is a static
function. Nothing is logged about the linter's warnings: ask for them. The
layout of the results is described by the `TypedDict`s in
`src/fandango_coverage/result.py`.

Trees are measured in one thread of a process at a time. To measure in
parallel, measure parts of the trees in processes of their own, however you
start them, and merge the results:

```python
result = SpecCoverage.merge(
    [first, second, third]
)  # each the result of a part of the trees
```

That adds up the results of consecutive parts, in their order, into what
measuring all the trees at once gives. Only the names of trees that were in
memory differ: such a tree goes by its position among those added to its
`SpecCoverage`, so every part counts from 0. A `ValueError` is raised for
results that are not of the same written-out spec, or not measured with the
same `k`.

## What is measured

**Nonterminals.** Those reachable from `<start>`; covered when one occurs
in a tree.

**Alternatives.** Every alternative of every alternation in a reachable
rule, and every order of a permutation (`[[<a> <b>]]`). An alternative is
counted once for every node whose children it produced, however often a
repetition used it there. Where the children fit several alternatives, only
the first of them is counted.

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

**Alt-paths.** Chains of choices on the way down a tree. A step is an
alternative that was used or a repetition taking `none`, `once` or `many`
rounds: the items above. One step follows another if it is the next choice
below it on the same branch, in the same node or further down; nodes and
rules that give no choice are skipped. In `[1]`, with the grammar above and
`<value> ::= <number> | <list>`, these are the paths of two and of three
steps:

```
option: once → star: none
option: once → <value>: <number>
<value>: <number> → <number>: '1'
option: once → <value>: <number> → <number>: '1'
```

- A child that is under no choice of its own node goes on from the choice
  above that node: in `<pair> ::= <item> ("," <item>)*` the first `<item>`
  does, the others follow the repetition.
- A path can start at any choice, and counts once for every tree it is in.
- In the result, the `id` of a path is the ids of its steps joined by ` → `.
- Only the paths that were covered are counted and listed, under
  `alt_paths_<n>` for those of n steps. How many paths a spec allows is not
  worked out, so there is no percentage.

**Paths.** Chains of nonterminals on the way down a tree, as in k-path
coverage: every node is a step, whether it had a choice or not. Leaves that
are terminals are no steps. They are counted like alt-paths, with the same
`-k`, and listed under `paths_<n>`.

**Constraints.** Every node of every `where` constraint (conjunction,
disjunction, forall, exists, and the comparison or expression
leaves), plus the constraints Fandango generates for repetitions with
computed bounds. Each node counts its evaluations as `true`, `false` or
`vacuous`, and ends in one of four states:

| State        | Meaning                  |
|--------------|--------------------------|
| `never`      | never really evaluated   |
| `only-true`  | evaluated, always true   |
| `only-false` | evaluated, always false  |
| `both`       | seen both true and false |

A node is fully covered once it is `both`. A node that every tree of the spec
fulfils cannot get there: a `where` constraint itself, and all that an `and`
or a `forall` among those is made of. Such a node is marked `must_hold` and
is fully covered once it was seen true. What an `or` or an `exists` is made
of may be true or false, and has to be seen both ways.

`vacuous` counts the evaluations in which the tree had nothing for the node to
check: none of the leaf's nonterminals, nothing for a `forall` to go over, no
round of a computed repetition. Fandango calls these fulfilled; here they are
neither true nor false, so a node that was only ever vacuous is `never`.

Soft constraints (`minimizing`, `maximizing`) are ignored.

**Helper code.** Every line and every branch of the spec's Python code,
measured with coverage.py while the constraints are evaluated. Its `hits`
count the trees that ran it; what runs as the spec is loaded (a `def`, say)
counts for every tree.
Code inside `exec('''...''')` strings is included; module-level code is
reported as `<module>`.

## Limitations

- Where the children of a node fit its rule in more than one way,
  alternative and repetition coverage are a guess: the first alternative that
  fits, and no more rounds than a repetition has to take. The linter reports
  these places.
- Alt-paths are made of alternatives and repetitions, so they are a guess
  in the same places.
- The linter does not find two regexes of one rule that accept the same
  value (`r"[a-m]" | r"[k-z]"`): whether two regexes overlap is not decided.
- Helper functions used only by generators appear uncovered.
- Helper line numbers refer to regenerated code, not the `.fan` file.
- Helper code that keeps values between trees, like a cache in a dict of the
  spec, is counted as it runs: what fills the cache runs once for each
  process, not for each tree. So the `hits` of such lines and branches, and
  of what they call, depend on the order of the trees and on `-j`; in rare
  cases, so does whether one of them is covered at all. Everything else is
  measured the same.
- The written-out spec does not show the orders of a permutation
  (`[[<a> <b>]]`) one by one: on the page each is a marker after the
  permutation.
- An `exec()` in the spec without explicit namespaces runs in the spec's
  globals, also when it is called inside a function.
- Results cannot be merged if the spec's code calls `exec()` on strings that
  only some of the trees lead to: each part then knows other code. The command
  measures such a spec once more, in one process.
- Only unpickle trees you produced yourself: unpickling runs code.

## Development

```
uv run pytest        # the tests; beartype checks the type hints while they run
uv run mypy          # static type check (strict)
uv run ruff check    # lint, with the same rules as Fandango
uv run ruff format   # format
```

All four also run as pre-commit hooks: `uv run pre-commit install` sets them
up for every commit, `uv run pre-commit run --all-files` runs them by hand.
