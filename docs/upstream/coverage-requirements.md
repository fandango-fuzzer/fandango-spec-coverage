# What fandango-coverage needs from Fandango

This document is for someone working on Fandango. It lists the information a
coverage tool needs Fandango to provide. It describes what must be knowable,
not how Fandango should make it knowable.

Observations about current behaviour refer to Fandango `main` at `1764477`
(Python 3.13).

## Background

fandango-coverage takes one `.fan` specification and a directory of derivation
trees written by `fandango fuzz --format=pickle`. It reports how much of the
spec those trees cover: its grammar, its constraints, and the Python code in
the spec.

It runs later than the fuzzing run and in a different process. It parses the
spec with Fandango's own parser, unpickles the trees, and evaluates the
constraints on each tree.

To do this well it needs two things that Fandango does not provide today:

1. **Where each element is.** Every item the tool reports should point at the
   place in the `.fan` text where the user wrote it.
2. **What each tree used.** From a tree alone it must be possible to tell
   exactly which grammar elements produced it, without guessing.

Without them the tool currently has these limitations:

- No `.fan` line numbers anywhere in its report.
- Grammar coverage is an approximation, because a tree does not say which
  alternative was chosen. The tool counts how many children of each symbol a
  node has, and works out the alternatives by matching each node's children
  against its rule. Where the children fit in more than one way it has to
  guess.
- Constraints are identified by their position in a list and by regenerated
  text.
- Line numbers of Python helper code refer to code that Fandango regenerated,
  not to the `.fan` file.
- A constraint leaf is one item. Boolean logic inside its Python expression
  cannot be broken down.

## Terms

- **Element**: anything in a spec that the tool reports on. Grammar rules,
  alternatives, repetitions, symbol occurrences, generators, constraints and
  their parts, Python statements.
- **Source**: the origin of a piece of spec text. Usually a file. It can also
  be something that is not a file, such as the standard library or a
  constraint given on the command line.
- **Location**: a source plus start line, start column, end line and end
  column in the text as the user wrote it.
- **Identifier**: a value that names one element and can be compared for
  equality across processes.
- **Derivation record**: what a tree stores about how it was derived from the
  grammar.

The words *must*, *should* and *may* mark priority. The section "Priorities"
summarises them.

## 1. Locations

- **L1.** Every element listed in sections 2, 5 and 6 must have a location.
- **L2.** A location must refer to the original text, not to text Fandango
  regenerated from it.
- **L3.** A location must cover exactly the element. It must not include
  trailing newlines, following blank lines or surrounding whitespace.
- **L4.** The source must say which file the element was written in. When a
  spec includes another file, elements from the included file must name the
  included file, not the including one.
- **L5.** Elements that do not come from a file must have a source that says
  what they come from. This covers the standard library and constraints passed
  as extra arguments.
- **L6.** The original text of an element should be obtainable, either
  directly or from its location and the source text.
- **L7.** The line and column conventions (first line, first column, whether
  the end is inclusive) must be documented and the same for all elements.
- **L8.** Some elements are created by Fandango and not written by the user.
  Examples are the expansion of a permutation and constraints generated from
  repetition bounds. Such an element must be recognisable as generated, and
  must carry the location of the user-written construct it comes from.

## 2. Grammar elements

The tool needs to address these parts of a grammar individually.

- **G1. Rule definitions.** For each nonterminal: the location of the
  definition that is in effect. When a nonterminal is defined more than once
  (for example a user spec redefining a standard-library symbol), the location
  must be that of the definition that won.
- **G2. Alternatives.** For each alternation: the alternation as a whole and
  each of its branches, in the order written.
- **G3. Repetitions.** For each `*`, `+`, `?` and `{...}`: the repetition as a
  whole, the repeated part, and each bound expression. The tool also needs to
  know whether the bounds are fixed numbers or are computed from the tree, and
  the fixed values where they exist.
- **G4. Symbol occurrences.** For each terminal and nonterminal on a
  right-hand side: that occurrence. Two occurrences of the same symbol in one
  rule must be distinguishable.
- **G5. Generators.** For each generator expression (`:=`): its location and
  the rule it belongs to.
- **G6. Structure.** The nesting of these elements inside a rule must be
  navigable, so the tool can list all elements of a rule in spec order.
- **G7. Origin of a rule.** It must be possible to tell standard-library rules
  from the user's rules. Sources as in L4 and L5 are enough for this.

## 3. Derivation record in trees

A derivation tree today stores each node's symbol and children, plus a record
of which repetition produced each child. It does not record which alternative
was chosen. The tool needs the following to be determinable for every
nonterminal node of a tree.

- **T1. Chosen alternative.** For every alternation that was expanded while
  deriving the node's children: which branch was taken. This includes
  alternations nested inside other alternations and inside repetitions, once
  per time they were expanded.
- **T2. Repetition counts.** For every repetition, option, star and plus that
  was expanded: how many iterations it produced, per time it was expanded.
- **T3. Child to occurrence.** For every child: which symbol occurrence (G4)
  of the rule produced it. This may be given directly or follow from T1 and
  T2, but it must be determinable without search, backtracking or guessing.
- **T4. Empty outcomes.** Decisions that produce no children should still be
  determinable: an option that was skipped, a repetition with zero iterations,
  a branch that derived nothing. At minimum they must be determinable whenever
  the enclosing expansion produced at least one child.
- **T5. Generator use.** For every node of a nonterminal that has a generator:
  whether the node's content came from running the generator or from expanding
  the rule.
- **T6. All ways of producing a tree.** T1 to T5 must hold however the tree
  came to be:
  - generated by the fuzzer;
  - parsed from an input;
  - parsed from the output of a generator;
  - changed by mutation or crossover;
  - changed by Fandango when it repairs a constraint violation, for example
    when it adds or removes iterations to satisfy a repetition bound.
- **T7. Copies.** The record must survive pickling, deep copying and the
  replacement of a subtree by another one.
- **T8. Trees outside the grammar.** Some settings make the fuzzer produce
  trees that deliberately break the grammar. The record of such a tree must
  not claim a derivation that did not happen. It should be possible to see
  that the node was not derived by its rule.
- **T9. Cost.** Reading the record of a whole tree must take time proportional
  to the size of the tree. It must not require parsing the tree's output
  again. Re-parsing can yield a different derivation than the one the fuzzer
  used when the grammar is ambiguous.

## 4. Identifiers

The derivation record refers to grammar elements. The tool joins a pickled
tree with a freshly parsed spec, so the two must use the same names.

- **I1.** Every grammar element of section 2 that the derivation record refers
  to must have an identifier.
- **I2.** Parsing the same spec content must give the same identifiers every
  time. They must not depend on:
  - the process (hash seeds, memory addresses);
  - how the path of the spec file is spelled (`spec.fan`, `./spec.fan`, an
    absolute path);
  - the working directory;
  - whether the spec was loaded from a cache.
- **I3.** Identifiers must be unique among everything that is loaded together:
  the standard library, the spec, the files it includes.
- **I4.** From an identifier found in a tree, the tool must be able to get the
  grammar element, and from there its location.
- **I5.** It should be possible to check that a pickled tree belongs to a
  given spec, for example through a fingerprint of the spec stored with the
  trees. A tree checked against the wrong spec currently gives wrong answers
  without any error.
- **I6.** Trees written before the derivation record existed, or with an older
  form of it, should be recognisable as such. The tool can then report "not
  recorded" and not "not covered".
- **I7.** Identifiers do not need to stay the same when the spec is edited.

## 5. Constraints

Fandango turns each `where` clause into a tree of constraint nodes:
conjunctions, disjunctions, quantifiers, and comparison or expression leaves.
The tool reports on every node.

### Matching to the spec

- **C1.** Every constraint node must have a location (section 1): the whole
  clause, each operand of `and` and `or`, each quantifier and its body, each
  leaf.
- **C2.** For a quantifier, the bound variable and the expression it ranges
  over should each have a location.
- **C3.** For a comparison leaf, the left and right operands should each have
  a location.
- **C4.** Constraints that Fandango generates must be recognisable as
  generated (L8) and carry the location of what the user wrote:
  - A constraint generated from a computed repetition bound must refer to the
    repetition (G3) by its identifier.
  - When a chained comparison such as `a < b <= c` is split into several
    constraints, each part must locate its own operands.
- **C5.** The kind of each top-level constraint must be available: hard
  (`where`) or soft (`minimizing`, `maximizing`).
- **C6.** Identifying a constraint must not require its regenerated text. The
  regenerated text of a leaf contains internal placeholder names that differ
  from process to process.

### Observing evaluation

The tool evaluates each top-level constraint on each tree and records what
happened at every node. Today it does this by replacing methods on constraint
objects, which depends on Fandango internals.

- **C7.** For every evaluation of every constraint node, the outcome (true or
  false) must be observable.
- **C8.** Whether an evaluation had anything to check must be observable.
  Today these cases are reported as satisfied and look the same as a real
  success:
  - a leaf whose nonterminals have no match in the tree;
  - a quantifier over zero elements;
  - a repetition-bounds constraint when the tree contains no instance of the
    repetition.
- **C9.** When a leaf is evaluated on several matches at once, the number of
  matches and the number that held should be observable.
- **C10.** When evaluating an expression raises an exception, that must be
  observable and distinguishable from a false result.
- **C11.** It must be possible to observe every evaluation. Result caches and
  short-circuit evaluation of `and` and `or` operands must be avoidable.
- **C12.** Observation should be possible through a supported interface,
  without replacing methods on Fandango's objects.

### Inside leaf expressions

- **C13.** When Python executes the expression of a leaf, the executing code
  should report the `.fan` source and the original line and column of each
  sub-expression. Standard Python tracing and coverage tools can then
  attribute boolean operators, conditional expressions and comprehension
  filters inside a leaf to the spec. Tracebacks would point at the spec too.
- **C14.** C13 applies in the same way to repetition-bound expressions (G3)
  and generator expressions (G5).

## 6. Python code in the spec

A spec contains ordinary Python: imports, functions, classes, statements.
The tool measures its line and branch coverage with coverage.py while the
constraints run.

- **P1.** Code objects created from the spec's Python must report the `.fan`
  file they were written in as their file name.
- **P2.** Their line numbers, and where Python supports it their column
  positions, must be those of the original text.
- **P3.** With included files, each piece of code must report the file it was
  written in.
- **P4.** It must be possible to find out which parts of a `.fan` file are
  Python code. A coverage tool has to determine the set of executable
  statements, and it cannot parse a `.fan` file as Python. A view of the file
  that contains only the Python and keeps every line at its original number
  would be enough.
- **P5.** Loading a spec from a cache must give the same file names and
  positions as parsing it fresh.
- **P6.** Checking a tree against the spec does not run generators, so Python
  code used only by generators always appears uncovered. A supported way to
  run a node's generator again on the recorded inputs may solve this. T5 is
  the minimum.

## 7. General

- **X1.** All of the above must be reachable through documented, typed
  attributes or functions, not through private attributes.
- **X2.** It must work for a spec combined with the standard library, with
  included files, with several `.fan` files, with extra constraints given
  separately, and with a start symbol other than `<start>`.
- **X3.** The tool does not cover protocol specs (parties and messages). The
  requirements need not be met there, but nothing should fail for them.

## Priorities

Needed for correct matching:

- Locations: L1 to L5, L7, L8.
- Grammar elements: G1 to G6.
- Derivation record: T1 to T3, T6, T7, T9.
- Identifiers: I1 to I4.
- Constraints: C1, C4, C6.
- Python code: P1 to P4.

Needed to replace the tool's use of Fandango internals:

- C7, C8, C10, C11, C12, X1.

Valuable but not blocking:

- T4, T5, T8, I5, I6, C2, C3, C5, C9, C13, C14, P5, P6, L6, G7.

## Scenarios

These show what the tool must be able to find out. They use this spec. Line
numbers are shown on the left. Columns below count from 0 and the end column
is exclusive; any documented convention is fine (L7).

```
 1  import math
 2
 3  def ok(x):
 4      if x > 3:
 5          return True
 6      return math.isqrt(x) == 1
 7
 8  <start> ::= <n> <item>{int(<n>)} <tail>?
 9  <n> ::= "1" | "2" | "3"
10  <item> ::= ("a" <b> | <b> "a")* | "z"
11  <b> ::= "b" := "b"
12  <tail> ::= r"[x-z]+"
13
14  where int(<n>) > 1 or ok(int(<n>))
15  where forall <i> in <item>:
16      len(str(<i>)) < 9 and (str(<i>) != "zz" if True else False)
17  where len(str(<tail>)) < 5
```

**S1. Grammar locations.** After parsing the spec:

- The rule for `<item>` is on line 10.
- Its outer alternation has two branches, at columns 11 to 31 and 34 to 37 of
  line 10.
- The star, the inner alternation and its two branches each have a location.
- The two occurrences of `<b>` on line 10 have different locations (columns
  16 to 19 and 22 to 25).
- The bound expression `int(<n>)` on line 8 has a location, and the repetition
  is known to have computed bounds.
- The generator of `<b>` is located on line 11.

**S2. A parsed tree.** For the tree obtained by parsing `abba` as `<item>`:

- The outer alternation took its first branch.
- The star ran two iterations.
- The first iteration took the first inner branch (`"a" <b>`), the second
  iteration took the second (`<b> "a"`).
- Each of the four children maps to one symbol occurrence on line 10.

**S3. Other trees of the same rule.**

- Parsing `z` as `<item>`: the outer alternation took its second branch.
- Parsing the empty string as `<item>`: the outer alternation took its first
  branch and the star ran zero iterations (T4).

**S4. A generated tree.** A tree for `<start>` produced by the fuzzer answers
the same questions as S2. It also shows whether `<tail>?` was taken, and
whether each `<b>` came from its generator (T5).

**S5. Another process.** A tree is pickled by a process that opened the spec
as `demo.fan`. It is unpickled by a process with a different hash seed that
opened the same file as `./demo.fan` or by its absolute path.

- Everything in S2 to S4 can still be answered.
- The constraint generated for `<item>{int(<n>)}` finds the iterations in the
  tree and is really evaluated.

**S6. Changed trees.** After mutation, crossover, or a repair that changes the
number of `<item>` iterations, the answers to S2 to S4 describe the tree as it
is now.

**S7. Constraint locations.**

- The first `where` clause is a disjunction on line 14. Its operands are at
  columns 6 to 18 (`int(<n>) > 1`) and 22 to 34 (`ok(int(<n>))`).
- The second clause is a `forall` on lines 15 and 16. Its body is a
  conjunction on line 16 with two located operands.
- A generated constraint exists for the bound on line 8. It is marked as
  generated, is located at that bound, and names the repetition's identifier.

**S8. Constraint evaluation.**

- On a tree without `<tail>`, the constraint on line 17 is reported as having
  had nothing to check, not as true.
- If `ok` raises, the evaluation of the second operand on line 14 is reported
  as raised, not as false.
- On a tree with `<item>` nodes, a coverage tool can see whether the
  right-hand side of the `and` on line 16 was evaluated and which arm of the
  conditional expression ran (C13).

**S9. Python code.**

- The code object of `ok` reports `demo.fan` as its file and line 3 as its
  first line.
- Calling `ok(5)` is recorded as executing lines 4 and 5 of `demo.fan`.
- An exception raised on line 6 produces a traceback that names `demo.fan`,
  line 6.
- The tool can find out that lines 1 and 3 to 6 are the Python part of the
  file.

**S10. Old trees.** A tree pickled before the derivation record included
alternatives can be told apart from a tree in which no alternation was
expanded.

## Not needed

- Keeping grammar control-flow nodes as nodes of the derivation tree.
- Identifiers that survive edits to the spec.
- Positions inside strings that the spec's own Python passes to `exec()`.
  Fandango cannot know about those.
- Coverage features inside Fandango itself. The tool computes coverage; it
  only needs the information above.

## Appendix: what was observed

These are facts about `main` at `1764477`, found by reading the code and by
small experiments. They explain where the gaps are; they are not proposals.

- The parse contexts Fandango gets from its `.fan` parser carry exact line,
  column and original text for productions, alternatives, constraints and
  Python statements. That information is dropped when grammar nodes,
  constraints and Python code are built.
- The end of a production's or constraint's parse context includes the
  trailing newline and following blank lines (see L3).
- Included files are merged into the including file before grammar nodes are
  built. Which file an element came from is not kept, and nodes from an
  included file get the identifier suffix of the including file.
- Terminal and nonterminal occurrences have no identifier and compare equal
  when their symbols are equal.
- Trees record repetitions, including `*`, `+` and `?`: each child carries the
  repetition's identifier, a counter for the expansion, and the iteration
  index. Nothing is recorded for alternatives. A node whose rule is
  `A | B` and whose child is from `B` carries no record at all.
- Identifiers of grammar nodes end in a hash of the spec's file name as it was
  passed in. `demo.fan` and `./demo.fan` give different identifiers for the
  same file. The constraint generated from a computed repetition bound looks
  up its repetition by this identifier and counts as satisfied when it finds
  nothing.
- Constraint leaves store their expression as regenerated text and evaluate
  that text anew on every evaluation. The executing code has no file name and
  no relation to `.fan` lines. The text contains placeholder names built from
  a memory address.
- An exception raised while evaluating a leaf is printed and not reported in
  any other way. An expression leaf counts that match as not satisfied. A
  comparison leaf skips the match.
- The spec's Python code is rebuilt statement by statement, turned back into
  text and executed from that text. Its code objects have no file name, and
  their line numbers are those of the regenerated text.
- Generator expressions are stored and evaluated as text in the same way.
- Spec caching is switched off in the code at the moment, so P5 and the cache
  part of I2 cannot be observed today.
