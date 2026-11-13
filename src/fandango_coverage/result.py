"""The layout of a measure() result. These are plain dicts; the classes only describe them.

`first_*` values are indices into `growth` (position among the used trees), or None.
"""

from typing import TypedDict


class Count(TypedDict):
    covered: int
    total: int


class ConstraintCount(TypedDict):
    exercised: int  # evaluated at least once
    fully_covered: int  # seen both true and false
    total: int


class Summary(TypedDict):
    nonterminals: Count
    alternatives: Count
    symbol_counts: Count
    constraints: ConstraintCount
    helper_lines: Count
    helper_branches: Count


class TreeNote(TypedDict):
    tree: str
    reason: str


class Trees(TypedDict):
    total: int
    used: int
    skipped: list[TreeNote]  # unreadable, or not fitting the grammar
    failed: list[TreeNote]  # constraint evaluation raised


class NonterminalItem(TypedDict):
    id: str
    hits: int
    first_tree: int | None


class AlternativeItem(TypedDict):
    id: str
    rule: str
    alternative: str
    hits: int  # nodes whose children the alternative helped to produce
    first_tree: int | None


class SymbolCountItem(TypedDict):
    id: str
    rule: str
    symbol: str
    bucket: str  # absent, once or many
    hits: int
    first_tree: int | None


class ConstraintItem(TypedDict):
    id: str
    path: str
    kind: str
    text: str
    true: int
    false: int
    vacuous: int
    state: str  # never, only-true, only-false or both
    first_true: int | None
    first_false: int | None


class MissingLine(TypedDict):
    line: int
    text: str


class HelperFunction(TypedDict):
    name: str
    lines: Count
    branches: Count
    missing_lines: list[MissingLine]
    missing_branches: list[list[int]]


class Helpers(TypedDict):
    functions: list[HelperFunction]


class GrowthEntry(TypedDict):
    """Cumulative coverage after one tree."""

    tree: str
    nonterminals: int
    alternatives: int
    symbol_counts: int
    constraints_exercised: int
    constraints_fully_covered: int
    helper_lines: int
    helper_branches: int


class Result(TypedDict):
    spec: str
    trees: Trees
    summary: Summary
    nonterminals: list[NonterminalItem]
    alternatives: list[AlternativeItem]
    symbol_counts: list[SymbolCountItem]
    constraints: list[ConstraintItem]
    helpers: Helpers
    growth: list[GrowthEntry]
