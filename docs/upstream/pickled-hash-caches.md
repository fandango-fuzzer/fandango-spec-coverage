# Pickled derivation trees carry stale hash caches

Observed on Fandango `main` at `f4821b0` (version string 1.3.1), Python 3.13.

## Summary

`Symbol` and `DerivationTree` cache their hash in an attribute, and that
attribute is pickled. The cached value is built from string hashes, which
Python randomises per process. A tree written with `--format=pickle` and
loaded in another process therefore reports hashes that no object created
in the new process shares: a symbol of the tree compares equal to the same
symbol of a freshly parsed grammar, but is not found in a dict or set keyed
by it.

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
print("writer: <start> in grammar.rules:", tree.symbol in grammar.rules)
with open("tree.pickle", "wb") as f:
    pickle.dump(tree, f)
```

`read.py`:

```python
import pickle
from fandango.language.parse.parse import parse
from fandango.language.symbols.non_terminal import NonTerminal

with open("count.fan") as f:
    grammar, constraints = parse(f, use_cache=False)
with open("tree.pickle", "rb") as f:
    tree = pickle.load(f)

start = NonTerminal("<start>")
print("reader: tree.symbol == <start>:            ", tree.symbol == start)
print("reader: tree.symbol in grammar.rules:      ", tree.symbol in grammar.rules)
print("reader: hash(tree.symbol) == hash(<start>):", hash(tree.symbol) == hash(start))
```

Run with two different hash seeds, which is what two ordinary processes
have by default:

```
$ PYTHONHASHSEED=1 python write.py
writer: <start> in grammar.rules: True
$ PYTHONHASHSEED=2 python read.py
reader: tree.symbol == <start>:             True
reader: tree.symbol in grammar.rules:       False
reader: hash(tree.symbol) == hash(<start>): False
```

Equal objects with different hashes break the contract between `__eq__`
and `__hash__`.

## Cause

- `Symbol.__hash__` (`fandango/language/symbols/symbol.py`) stores
  `hash((self._value, self._type))` in `self._hash_cache` and returns the
  stored value from then on.
- `DerivationTree.__hash__` (`fandango/language/tree.py`) does the same
  with `self.hash_cache`, computed from the node's symbol and its
  children's hashes.
- Neither class customises pickling, so both attributes are written by
  `pickle.dumps(tree)` in `fandango/cli/output.py` and restored as they
  were.

## Effect

Any consumer of `--format=pickle` output that relates a tree to a grammar
parsed in its own process is affected: `tree.symbol in grammar.rules`,
`grammar.rules[tree.symbol]`, sets of symbols, and anything keyed by a
tree's hash. The failure is silent, since the symbols print and compare as
expected.

## Suggested fix

Do not pickle the caches. For both classes:

```python
def __getstate__(self) -> dict[str, Any]:
    state = self.__dict__.copy()
    state["_hash_cache"] = None  # `hash_cache` in DerivationTree
    return state
```

The cache is then rebuilt on first use in the loading process. A test
that pickles a tree in a subprocess with a different `PYTHONHASHSEED` and
looks its symbols up in a freshly parsed grammar would pin this.

Fandango also pickles parsed specs for its own cache
(`fandango/language/parse/spec.py`). Whether that path is affected in the
same way was not investigated.

## Workaround used in fandango-coverage

After unpickling, walk the tree (children and sources) and set
`node.hash_cache = None` and `node.symbol._hash_cache = None` on every
node.
