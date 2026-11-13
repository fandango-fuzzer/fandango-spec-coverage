# Printing a parsed spec does not give back an equivalent spec

Observed on Fandango `main` at `1764477` (version string 1.3.1), Python 3.13.

## Summary

`format_as_spec()` is documented as "Format as a string that can be used in a
spec file", and `FandangoSpec.__repr__` assembles a whole spec from it. The
text it produces is not equivalent to the spec that was parsed. Depending on
the construct, the printed text either fails to parse or parses into a spec
with a different meaning. The second kind is the more harmful one, because
nothing reports it.

Eight constructs are affected:

| # | Construct | Result of parsing the printed text |
|---|---|---|
| 1 | Parenthesised sequence under `*`, `+`, `?`, `{n}` | different grammar |
| 2 | Repetition of a repetition | syntax error |
| 3 | Computed repetition bounds | different grammar, and a constraint that always fails |
| 4 | Generator that uses a nonterminal | generator without that nonterminal |
| 5 | `forall` / `exists` | syntax error |
| 6 | Parenthesised operand of a comparison | different constraint |
| 7 | `minimizing` / `maximizing` | syntax error |
| 8 | `setting` | setting is missing |

## Reproducer

`demo.fan` contains each construct once:

```
def ok(x):
    return x > 3  # a comment

setting <n> havoc_probability = 0.5

<start> ::= <n> ("a" <b>)* <c>{int(<n>)} <d>
<n> ::= "1" | "2" | "3"
<b> ::= "b" := "b" + str(<n>)[:0]
<c> ::= "c"
<d> ::= ("d"?)+

where forall <i> in <b>:
    str(<i>) == "b"
where (int(<n>) > 1) == ok(int(<n>) + 2)
minimizing int(<n>)
```

`roundtrip.py` prints the parsed spec and parses the printed text again:

```python
import sys

from fandango.language.parse.parse_spec import parse_content

printed = repr(parse_content(open(sys.argv[1]).read(), filename=sys.argv[1]))
print(printed)
print("--- parsing the printed spec again ---")
try:
    parse_content(printed, filename="printed.fan")
    print("parsed")
except Exception as e:
    print(type(e).__name__, e)
```

```
$ python roundtrip.py demo.fan
def ok(x):
    return x > 3

<start> ::= <n> 'a' <b>* <c>{1,20} <d>
<n> ::= ('1' | '2' | '3')
<b> ::= 'b' := 'b' + str(...)[:0]
<c> ::= 'c'
<d> ::= 'd'?+

where all(str(<i>) == 'b' for <i> in <b>)
where int(<n>) > 1 == ok(int(<n>) + 2)
where minimizing int(<n>)
where RepetitionBounds(<n> <= |<c>| <= <n>)
--- parsing the printed spec again ---
FandangoSyntaxError 'printed.fan', line 8, column 12: no viable alternative at input '<d> ::= 'd'?+'
```

Parsing stops at the first syntax error, so this run shows only one of the
three. The sections below give each construct on its own, with the result of
parsing its printed form.

## The constructs one by one

### 1. Parentheses around a sequence under a repetition are dropped

```
<start> ::= ("a" <b>)*
<b> ::= "b"
```

prints as

```
<start> ::= 'a' <b>*
<b> ::= 'b'
```

This parses, as one `"a"` followed by `<b>*`. The original accepts `abab` and
rejects `abbb`; the printed spec rejects `abab` and accepts `abbb`.

The same happens for the other repetition forms:
`("a" "b")+ ("c" "d")? ("e" "f"){2}` prints as `'a' 'b'+ 'c' 'd'? 'e' 'f'{2}`.

Alternatives are not affected, because they are always printed with
parentheses: `("e" | "f")*` prints as `('e' | 'f')*`.

Where: `format_as_spec` of `Repetition`, `Star`, `Plus` and `Option` in
`language/grammar/nodes/repetition.py` appends the operator to
`self.node.format_as_spec()` without parentheses.

### 2. A repetition of a repetition prints as two operators in a row

```
<start> ::= ("a"*)+ ("b"?){2} (("c" "d")*)?
```

prints as

```
<start> ::= 'a'*+ 'b'?{2} 'c' 'd'*?
```

which fails with
`FandangoSyntaxError: no viable alternative at input '<start> ::= 'a'*+'`.

Same place in the code as 1.

### 3. Computed repetition bounds are replaced by fixed ones

```
<start> ::= <n> <b>{int(<n>)}
<n> ::= "1" | "2"
<b> ::= "b"
```

prints as

```
<start> ::= <n> <b>{1,20}
<n> ::= ('1' | '2')
<b> ::= 'b'

where RepetitionBounds(<n> <= |<b>| <= <n>)
```

This parses, with two changes:

- The repetition has the fixed bounds 1 to 20. The printed spec accepts `2b`,
  which the original rejects.
- The extra line is parsed as an ordinary expression that calls a function
  named `RepetitionBounds`. No such function exists, so every evaluation
  prints `NameError: name 'RepetitionBounds' is not defined` and the
  constraint is never satisfied.

The expression around the nonterminal is also lost: `int(<n>)` is printed as
`<n>`. `<b>{1, int(<n>)}` prints as `<b>{1,20}` with
`where RepetitionBounds(1 <= |<b>| <= <n>)`.

When the repeated element is a sequence, the extra line is a syntax error
instead: `("a" "b"){int(<n>)}` gives
`where RepetitionBounds(<n> <= |'a' 'b'| <= <n>)`.

Where: `Repetition.format_as_spec` prints `self.min` and `self.max`.
`FandangoSpec.__repr__` in `language/parse/spec.py` prints the generated
`RepetitionBoundsConstraint` objects as if the user had written them, using
`RepetitionBoundsConstraint.format_as_spec`.

### 4. Nonterminals in a generator are printed as `...`

```
<start> ::= <n> <b>
<n> ::= "1"
<b> ::= "b" := "b" + str(<n>)[:0]
```

prints as

```
<start> ::= <n> <b>
<n> ::= '1'
<b> ::= 'b' := 'b' + str(...)[:0]
```

This parses, because `...` is Python's `Ellipsis`. The generator of the
printed spec no longer depends on `<n>`: its `nonterminals` map is empty.

Where: `LiteralGenerator.__str__` in `language/grammar/literal_generator.py`
replaces the internal placeholders by `...`; `Grammar.__repr__` uses it.

### 5. `forall` and `exists` are printed in a form the parser rejects

```
<start> ::= <n>+
<n> ::= "1" | "2"
where forall <i> in <n>:
    int(<i>) > 0
```

prints as

```
<start> ::= <n>+
<n> ::= ('1' | '2')

where all(int(<i>) > 0 for <i> in <n>)
```

which fails with
`FandangoSyntaxError: mismatched input '<' expecting {'*', '**'}`.
`exists` prints as `any(... for <i> in <n>)` and fails the same way. Nested
quantifiers fail as well.

A constraint written by hand as `all(int(<i>) > 0 for <i> in *<n>)` is printed
with the `*` and parses again.

Where: `ForallConstraint.format_as_spec` and `ExistsConstraint.format_as_spec`
use the `all(...)` / `any(...)` form for searches that came from the
`forall` / `exists` form.

### 6. Parentheses around an operand of a comparison are dropped

| Written | Printed | Parsed again as |
|---|---|---|
| `(int(<n>) > 1) == (int(<n>) > 5)` | `int(<n>) > 1 == int(<n>) > 5` | `int(<n>) > 1 and 1 == int(<n>) and int(<n>) > 5` |
| `(1 < int(<n>)) == True` | `1 < int(<n>) == True` | `1 < int(<n>) and int(<n>) == True` |
| `(int(<n>) > 0 or False) == True` | `int(<n>) > 0 or False == True` | `int(<n>) > 0 or (False == True)` |
| `(not int(<n>)) == False` | `not int(<n>) == False` | `not (int(<n>) == False)` |
| `(int(<n>) if True else 0) == 1` | `int(<n>) if True else 0 == 1` | `int(<n>) if True else (0 == 1)` |

For the first row and the input `1`, the original constraint holds and the
printed one does not.

Where: `ComparisonConstraint.format_as_spec` in `constraints/comparison.py`
joins the two operand texts with the operator.

### 7. Soft constraints are printed with a `where` prefix

```
<start> ::= <n>
<n> ::= "1" | "2"
minimizing int(<n>)
```

prints as

```
<start> ::= <n>
<n> ::= ('1' | '2')

where minimizing int(<n>)
```

which fails with `FandangoSyntaxError: extraneous input 'minimizing'`.
`maximizing` fails the same way.

Where: `FandangoSpec.__repr__` puts `where ` in front of every entry of
`self.constraints`, including `SoftValue` entries.

### 8. Settings are not printed

Each of these lines is accepted on input and missing from the output:

```
setting <n> havoc_probability = 0.5
setting all_with_type(NonTerminalNode) havoc_probability = 0.5
setting * max_stack_pow = 3
```

The printed spec parses, without the setting.

Where: `FandangoSpec.__repr__` prints code, grammar and constraints only.

## Not a problem

- Python comments are dropped and all Python code is printed before the
  grammar.
- `"..."` strings are printed as `'...'`.
- `<x>{2,}` is printed as `<x>{2,20}` and `<x>{,3}` as `<x>{0,3}`.
- `0 < int(<n>) <= 3` is printed as `(0 < int(<n>) and int(<n>) <= 3)`.

These round-trip without a change in structure: alternative groups, fixed
repetition counts, string, bytes, bit and regex terminals, the `.`, `..` and
`[...]` selectors, `and` / `or` / `not`, chained comparisons, and
`all(... for x in *<n>)`.

Not tested: party and message nonterminals, `include`.

## Expected

Parsing the output of `repr(spec)` gives a spec with the same grammar,
generators, constraints and settings as `spec`.
