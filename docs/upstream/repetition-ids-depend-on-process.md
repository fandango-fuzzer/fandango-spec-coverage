# Repetition ids differ between processes and path spellings

Observed on Fandango `main` at `f4821b0` (version string 1.3.1), Python 3.13.

## Summary

The ids of grammar nodes end in `hash(filename)` of the spec file. String
hashes are randomised per process, so the same spec gets different ids in
every process, and also for different spellings of the same path. Derivation
trees store these ids in `origin_repetitions`. A tree written with
`--format=pickle` and loaded in another process therefore never matches
the repetition ids of the freshly parsed spec, and every constraint on a
repetition with computed bounds (`<x>{int(<n>)}`) is reported as satisfied
without being checked.

## Reproducer

`count.fan`:

```
<start> ::= <n> <x>{int(<n>)}
<n> ::= "1" | "2" | "3"
<x> ::= "x"
```

`write.py`:

```python
import pickle
from fandango.language.parse.parse import parse

with open("count.fan") as f:
    grammar, constraints = parse(f, use_cache=False)
tree = grammar.parse("2xx")
print("writer: repetition id:", constraints[0].repetition_id)
print(
    "writer: nodes of that repetition:",
    len(tree.find_by_origin(constraints[0].repetition_id)),
)
with open("tree.pickle", "wb") as f:
    pickle.dump(tree, f)
```

`read.py`:

```python
import pickle
from fandango.language.parse.parse import parse

with open("count.fan") as f:
    grammar, constraints = parse(f, use_cache=False)
with open("tree.pickle", "rb") as f:
    tree = pickle.load(f)

constraint = constraints[0]
stored = sorted({o[0] for child in tree.children for o in child.origin_repetitions})
print("reader: constraint repetition id:", constraint.repetition_id)
print("reader: ids stored in the tree:  ", stored)
print(
    "reader: nodes of that repetition:",
    len(tree.find_by_origin(constraint.repetition_id)),
)
```

```
$ PYTHONHASHSEED=1 python write.py
writer: repetition id: repetition:1_3f287f6fb601e621
writer: nodes of that repetition: 2
$ PYTHONHASHSEED=2 python read.py
reader: constraint repetition id: repetition:1_6b66ce56cb70fff3
reader: ids stored in the tree:   ['repetition:1_3f287f6fb601e621']
reader: nodes of that repetition: 0
```

The path spelling changes the id as well, within one process:

```
count.fan   -> repetition:1_3f287f6fb601e621
./count.fan -> repetition:1_430de0ac7d25d2e9
```

## Cause

`FandangoSpec.__init__` (`fandango/language/parse/spec.py`) passes

```python
id_prefix = "{0:x}".format(abs(hash(filename)))
```

to `GrammarProcessor`, which appends it to every node id
(`fandango/language/parse/convert.py`), for example
`f"{NodeType.REPETITION}:{n}_{self.id_prefix}"`. `hash()` of a `str`
depends on `PYTHONHASHSEED`, which is random per process unless set.

## Effect

`RepetitionBoundsConstraint.fitness`
(`fandango/constraints/repetition_bounds.py`) starts with

```python
id_trees = tree.find_by_origin(self.repetition_id)
if len(id_trees) == 0:
    # Assume that the field containing the nr of repetitions is zero.
    fitness = ConstraintFitness(1, 1, True, NopSuggestion())
```

With mismatched ids `find_by_origin` returns nothing, so the constraint
succeeds for every unpickled tree, whether or not the repetition count
matches its bound. Anything that validates or analyses pickled trees
against the spec gets a wrong answer here without any error. The names of
the generated nonterminals (`<__repetition:1_…>`) differ in the same way.

In fandango-coverage this showed up as 44 of 84 constraint items of a PNG
spec never being evaluated.

## Suggested fix

Derive the prefix from something stable instead of `hash()`. For example:

```python
import hashlib

id_prefix = hashlib.sha256(filename.encode()).hexdigest()[:16]
```

This is stable across processes. To also be independent of how the path
is spelled, hash the contents of the spec file rather than its name; the
prefix presumably only has to tell apart nodes from different `.fan` files
loaded together (the standard library and the user's spec).

A test that pickles a tree in a subprocess with a different
`PYTHONHASHSEED` and evaluates a repetition-bounds constraint on it in the
parent would pin this.

## Workaround used in fandango-coverage

Before evaluating constraints on an unpickled tree, rewrite each id in
`origin_repetitions` whose part before the last `_` matches a repetition
id of the parsed spec to that id.
