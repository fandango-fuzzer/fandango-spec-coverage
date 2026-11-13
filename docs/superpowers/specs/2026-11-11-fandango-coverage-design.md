# fandango-coverage — design

Date: 2026-11-11
Status: awaiting review

## Purpose

Given one Fandango specification (`.fan`) and a directory of pickled derivation
trees (written by `fandango fuzz --format=pickle`), report how much of the
spec those trees cover: its grammar, its constraints, and the Python helper
code its constraints call.

It is used to evaluate fuzzing runs, to find parts of a spec that are never
exercised, and to compare runs by diffing the JSON output of separate
invocations.

The project must stay small and simple. Where a choice exists, the smaller
mechanism wins.

## Scope

In scope:

- One `.fan` file, plain (non-protocol) grammars.
- Up to a few thousand trees, processed in one process, one tree at a time.
- Text report on stdout, optional JSON file.
- A Python API, with a thin CLI on top.

Out of scope:

- Protocol / I/O specs (parties, messages).
- Soft constraints (`maximizing` / `minimizing`); they are ignored.
- Extra constraints on the command line, multiple `.fan` files, a start
  symbol other than `<start>`.
- Comparing runs inside the tool, HTML output, parallelism, thresholds.
- k-path coverage (Fandango already offers it).
- Per-alternative grammar coverage, and coverage of boolean logic inside a
  single constraint expression (see Alternatives considered and Known
  limitations).

## Interface

### CLI

```
fandango-coverage SPEC.fan TREE_DIR [--json FILE]
```

- Prints the text report to stdout: a summary and the items not covered.
  Warnings go to stderr.
- `--json FILE` additionally writes the full result as JSON, with every item
  and its counts.
- Exit code 0 on success. Exit code 1 if the spec cannot be parsed or no tree
  could be used.

### Library

```python
from fandango_coverage import measure, render_text

result = measure("spec.fan", "trees/")  # -> plain dict, JSON-serialisable
print(render_text(result))
```

`measure` is the single entry point. Its result is a plain dict with the
layout described under Output / JSON; there are no result classes. The CLI only parses arguments, calls
`measure`, and prints.

## Inputs

### Spec

Parsed with Fandango's own `parse()`, with the spec cache turned off and
constraints not lazy (so every operand of `and` / `or` is evaluated).

### Trees

- `TREE_DIR` is walked recursively. Only files named `*.pickle` are read;
  everything else is ignored. Files are processed in sorted order of their
  relative path.
- Each file is read with repeated `pickle.load` until end of file, so both
  one-tree-per-file (`-d`) and concatenated (`-o`) output work.
- A tree is identified as `relative/path#index` (index of the pickle within
  its file).
- After unpickling, the cached hashes on every tree node and symbol are
  reset. Fandango pickles those caches, and Python's string hashes differ
  between processes, so without the reset an unpickled `<start>` is not
  found in the freshly parsed grammar.
- Before constraints are evaluated, the repetition ids stored in a tree are
  aligned with those of the parsed spec. Fandango ends each id with
  `hash(spec file name)`, which also differs between processes (and with
  the spelling of the path), so without this every repetition-bounds
  constraint would be vacuous.
- Unpickling runs arbitrary code. The tool is for trees you produced
  yourself; the README says so.

### Trees that do not fit

Before anything is counted, each tree is checked in one walk. It is
**skipped**, contributing nothing, when:

- the file content is not a valid pickle, or the object is not a derivation
  tree;
- its root is not `<start>`;
- it contains a nonterminal the grammar does not define, or a node has a
  nonterminal child that its rule does not mention.

Each skipped tree produces a warning naming the tree and the reason, and is
listed in the result.

There is no rollback. If evaluating a constraint raises an exception that
Fandango does not handle, the tree is reported as **failed** with the
error, and whatever was counted for it up to that point stays counted.

## Metrics

Every coverage item, of every metric, records the index of the first tree
that covered it. Totals and the growth curve are both derived from that.

### 1. Nonterminal coverage

- Items: the nonterminals reachable from `<start>`. Unreachable ones (for
  example unused parts of Fandango's standard library) are not counted.
- Covered: the nonterminal occurs as a node in at least one tree.
- Recorded: number of occurrences.

### 2. Symbol-count coverage

This stands in for alternative, option and repetition coverage. It does not
ask how a rule produced a node's children, only how many children of each
symbol the node has.

For every reachable rule `R` and every distinct symbol `S` on its
right-hand side, the number of `S` children an `R` node can have falls into
three buckets: `absent` (0), `once` (1), `many` (2 or more).

- **Items.** The buckets the rule permits, computed from the rule. If only
  one bucket is possible (`S` always occurs exactly once, say), there is no
  choice and no item.
- **Covered.** Some `R` node in some tree has that many `S` children.
- **Recorded.** The number of `R` nodes observed in that bucket.

Example: `<list> ::= "[" (<value> ("," <value>)*)? "]"` gives no items for
the brackets, and `absent` / `once` / `many` for both `<value>` and `","`.
`<value> ::= <number> | <string>` gives `absent` / `once` for each.

How constructs show up:

| Grammar construct | Seen as |
|---|---|
| Alternation `a \| b` | `a`: absent / once, `b`: absent / once |
| Option `x?` | `x`: absent / once |
| Repetition `x*`, `x+`, `x{n,m}` | `x`: the buckets the bounds permit |

Details:

- Repetition bounds written as numbers are used as written. Bounds computed
  from the tree (`<item>{int(<count>)}`) are treated as zero to unbounded.
- Terminals, character classes and regexes are single symbols; there is no
  per-character or per-string coverage. A terminal child counts for every
  terminal of the rule that accepts its value.

**Mechanism.** Two small pieces, no search:

- once per grammar, a recursive function over each rule's right-hand side
  returns the set of possible buckets for a symbol (union over
  alternatives, capped sum over sequences and repetitions);
- per tree node, the children are counted by symbol and the matching bucket
  of each of the rule's symbols is ticked.

### 3. Constraint coverage

Covers every `where` constraint and every constraint Fandango generates for
repetitions with computed bounds.

Fandango parses each constraint into a tree of nodes: conjunction,
disjunction, forall, exists, and the leaves (comparison,
expression, repetition bounds). Every node is an item, including the root.

A leaf is a single item. Boolean operators, ternaries and comprehension
filters written *inside* a leaf's Python expression are not broken down
further. (Top-level `and` / `or` are not affected: Fandango turns those into
conjunction and disjunction nodes itself.)

Each item records three counts, per evaluation (not per tree). An
evaluation is one call of the node by Fandango: once per tree for a
top-level constraint, once per bound element for the body of a quantifier.

- `true`, `false`: outcomes of non-vacuous evaluations.
- `vacuous`: evaluations that checked nothing. A comparison or expression
  leaf is vacuous when the tree contains no match for the nonterminals it
  refers to (Fandango then counts it as satisfied). A repetition-bounds
  constraint is vacuous when the tree has no node produced by that
  repetition. A composite node's evaluation is vacuous when no leaf below
  it was evaluated non-vacuously, for example a `forall` over zero elements.

The outcome is the one Fandango reports. A leaf evaluated on several
matches at once is `true` only if all of them hold. What happens when an
expression raises is Fandango's decision, not the tool's.

Each item ends in one of four states:

| State | Meaning |
|---|---|
| `never` | no non-vacuous evaluation |
| `only-true` | seen true, never false |
| `only-false` | seen false, never true |
| `both` | seen true and false |

Two summary numbers: items **exercised** (state other than `never`) and
items **fully covered** (`both`), each out of the total. In a set of valid
trees, top-level constraints are expected to be `only-true`; that is
information, not a defect.

**Mechanism.** Fandango's own evaluation is instrumented, not re-implemented:

- Each node's `fitness` method is wrapped on the instance to record the
  result of every call. Node caches are cleared before each call so that
  every evaluation is observed.
- Comparison and expression leaves additionally have `combinations`
  wrapped, to learn whether any match was evaluated and so tell vacuous
  from real.

Then each top-level constraint's `fitness(tree)` is called once per tree.

### 4. Helper-code coverage

The Python code in the spec (functions, imports, module-level statements)
gets line and branch coverage from `coverage.py` in branch mode. Both are
reported.

- Reported per function: executed / total lines and branches, and the
  uncovered lines with their source text.
- Fandango regenerates the spec's Python with `ast.unparse` and runs it from
  a string, so original line numbers are lost. Line numbers therefore refer
  to the regenerated code, which the tool writes to a temporary file. The
  function name and the text of each uncovered line are what locate it in
  the `.fan` file.
- `coverage.py` starts before the spec is parsed, so `def` and import lines
  count as executed.

**Mechanism.** `FandangoSpec.run_code` is patched for the duration of
`measure` so that the spec's code is compiled under the temporary file's
name instead of as an anonymous string. Nothing else about its execution
changes. Final numbers come from `coverage.py`'s JSON report, which already
breaks results down by function. Statements outside any function are
reported under the name `<module>`.

**Code inside `exec`.** Some specs wrap all their helpers in
`exec('''...''')` (`jpg.fan` and `pdf.fan` do, holding 168 functions between
them). Run as is, `coverage.py` sees one `exec` statement and nothing
inside it. The spec code therefore runs with an `exec` that compiles string
sources under their own temporary file names, so that code is measured
too. Line numbers there are relative to the string.

**Known limitation.** Checking trees never runs generators (`:=`). Helper
functions used only by generators show as uncovered. They are reported as
they are; the README explains it.

## Growth curve

The JSON holds one entry per tree that was not skipped, in processing
order, with the cumulative number of covered items after that tree:

- nonterminals covered;
- symbol-count items covered;
- constraint items exercised, and constraint items fully covered;
- helper lines executed, helper branches executed.

Helper coverage is sampled from `coverage.py` after each tree (measured cost:
about 3.5 ms per tree on a 3,500-line helper module). The last entry of the
curve equals the final totals. The text report does not show the curve.

## Item identity

Items need names that stay the same between runs on the same spec, so JSON
reports can be diffed.

- Nonterminal: its name, `<expr>`.
- Symbol-count item: rule name, symbol and bucket, e.g.
  `<list> -> <item>: absent` or `<list> -> ',': many`. Symbols are written
  the way Fandango prints them.
- Constraint item: index of the constraint in the spec, path through its
  node tree, and the node's text, e.g.
  `constraint 3 / or / operand 1: int(<a>) > 5`.
- Helper function: its name.

No `.fan` line numbers are reported: Fandango keeps no source positions.
Rule names, function names and item texts can be searched for in the spec.

## Output

### Text

```
fandango-coverage: spec.fan, 1200 trees (3 skipped, 0 failed)

Nonterminals     41 / 45 (91.1%)
Symbol counts    118 / 140 (84.3%)
Constraints      exercised 52 / 60 (86.7%), fully covered 9 / 60 (15.0%)
Helper code      lines 310 / 402 (77.1%), branches 88 / 150 (58.7%)

Uncovered nonterminals:
  <escape>
  ...
Uncovered symbol counts:
  <value> -> <null>: once
  <list> -> <item>: absent
  ...
Constraints not fully covered:
  never       constraint 5: forall <e> in <escape>: esc_ok(<e>)
  only-true   constraint 3 / or / operand 1: int(<a>) > 5
  ...
Helper code not covered:
  esc_ok: 4 / 9 lines, 1 / 4 branches
      if c in '"\\':
          return True
  ...
Skipped trees:
  run2/0007.pickle#0: <value> has a child <blob> that its rule does not mention
```

Per-item counts for covered items are only in the JSON.

### JSON

One object with these keys:

- `spec`, `trees` (counts, and the lists of skipped and failed trees with
  reasons);
- `summary` (the numbers of the text header);
- `nonterminals`, `symbol_counts`, `constraints` — one entry per item with
  its id, text, counts, state, and first covering tree;
- `helpers` — totals and per-function detail, including missing lines and
  branches;
- `growth` — the curve.

Item lists are in spec order, so two reports for the same spec line up.

## Structure

```
src/fandango_coverage/
  __init__.py        exports measure, render_text
  load.py            parse spec, iterate pickled trees, reset stale hashes
  grammar_cov.py     possible buckets per rule and symbol, tree check,
                     child counting
  constraint_cov.py  node wrapping, counting
  helper_cov.py      run_code patch, exec interception, coverage.py setup,
                     sampling, final per-function report
  report.py          render_text
  result.py          TypedDicts describing the result layout
  cli.py             argument parsing, exit codes
tests/
  specs/             tiny .fan files, one per feature under test
```

`measure` (in `__init__.py`) wires them: start helper coverage, load the
spec, build the grammar and constraint recorders, loop over trees, stop
coverage, assemble the result. The grammar, constraint and helper modules
do not know about each other.

## Dependencies and environment

- Python ≥ 3.11 (Fandango's own minimum).
- `fandango-fuzzer` from GitHub `main`, unpinned, because `--format=pickle`
  is not in a PyPI release yet. `uv.lock` is not committed, so a fresh
  install follows `main`.
- `coverage` (≥ 7.14, for per-function data with start lines in its JSON report).
- Development: `pytest`, `mypy` (strict on `src`), `beartype` (switched on
  for the package while the tests run, so the type hints are also checked
  at run time) and `ruff` with Fandango's rule set (`E`, `F`, `B`, `I`,
  without `E501`). Managed with `uv`.
- The code is fully type-hinted without `Any`. The result is still a plain
  dict; `result.py` describes its layout with `TypedDict`s.
- Building Fandango's dependencies needs a C compiler and Python headers.
- Whatever a spec imports (for example `brotli` in `woff2.fan`) must be
  installed in the environment the tool runs in.

The tool relies on Fandango internals (constraint node attributes,
`fitness`, `combinations`, `run_code`, grammar node classes). With an
unpinned dependency these can change; the test suite is what detects that.
Trees must be unpickled with a Fandango version compatible with the one
that wrote them.

## Testing

Written test-first with pytest. No pickles are checked in.

- **Unit tests** use tiny specs and obtain trees deterministically by
  letting Fandango parse fixed input strings, so exact counts can be
  asserted:
  - possible buckets: alternatives, nested alternatives, option, star,
    plus, numeric bounds, computed bounds, a symbol occurring twice in one
    rule, a symbol that always occurs once (no item);
  - child counting: each bucket, regex and character-class terminals;
  - constraint nodes: each node type, vacuous versus real evaluations, a
    violating tree producing `false`;
  - helper coverage: line and branch numbers for a small helper, and that
    `def` lines count as executed;
  - loading: one pickle per file, several per file, subdirectories, files
    not named `*.pickle` ignored, a corrupt file, a tree from a different
    spec;
  - growth curve: monotonic, last entry equals the totals;
  - JSON: identical output for two runs on the same input.
- **End-to-end test**: run the real `fandango fuzz --format=pickle -d` on a
  small spec, then the CLI on the result, and check the report is produced
  and consistent.
- **Manual check** before calling it done: generate trees for specs in
  `specs-advanced/` and read the reports for plausibility. These specs are
  not part of the automated suite.

## Alternatives considered for grammar coverage

Trees record only each node's children, not which alternative produced
them. Three ways to recover that were rejected:

- **Re-parsing with Fandango's parser.** `grammar.parse(...,
  include_controlflow=True)` keeps the parser's alternative and repetition
  nodes, so choices could be read off directly. But it parses the output
  bytes, not the tree. Probed on trees generated from the specs in
  `specs-advanced/`: the re-parsed derivation differed from the pickled one
  for 6 of 6 sampled pdf trees and 5 of 6 ogg trees (for example
  `<speex_x_hdr_page>` re-parsed as `<speex_data_page>`), and php took
  5.3 s per tree. Coverage would be credited to rules the fuzzer never
  used.
- **A backtracking matcher** aligning each node's children with its rule.
  Gives true per-alternative items, at about 100 lines plus rejection and
  rollback handling, and it must guess when a rule fits two ways.
- **Fandango's `Disambiguator`.** Enumerates every possible child sequence
  of a rule, which explodes for large repetitions.

Update, 2026-11-13: alternative coverage was added after all, as a fourth
metric beside symbol counts. Each rule becomes a regular expression over the
symbols of a node's children, with a group around every alternative, so
Python's `re` does the matching and no matcher had to be written. Where the
children fit in two ways it takes the first, and `lint.py` warns about the
alternatives this can happen to. See the README.

The exact solution belongs in Fandango. Nodes already carry
`origin_repetitions` (which repetition and iteration produced them);
recording the chosen alternative the same way would make per-alternative
coverage a matter of reading tags. If that lands upstream, `grammar_cov.py`
is replaced, not extended.

## Known limitations

- Symbol-count coverage cannot tell apart alternatives built from the same
  symbols in a different order or grouping (`<a> <b> | <b> <a>`), and does
  not see which symbols occur together.
- Each symbol of an alternation gets its own `absent` item, which is
  covered as soon as another alternative is used. Percentages are therefore
  somewhat higher than a per-alternative metric would give.
- If two terminals of one rule accept the same value, a child counts for
  both.
- Helper functions used only by generators appear uncovered.
- State that the spec's own code keeps between trees lives for the whole
  run. If the spec calls `gc.disable()`, the collector stays off and memory
  grows with every tree; the tool does not override that.
- Implication constraints are not supported: Fandango `main` no longer
  builds them.
- Helper line numbers refer to regenerated code, not the `.fan` file.
- An `exec()` in the spec without explicit namespaces runs in the spec's
  globals, also when it is called inside a function.
- An `exists` over zero elements is reported as vacuous, not as false.
- Boolean logic written inside a leaf expression is not broken down; the
  leaf is one item.
- No `.fan` line numbers.
- Depends on unreleased Fandango and on its internals.
