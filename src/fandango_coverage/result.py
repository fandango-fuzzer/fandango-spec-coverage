"""The layout of a measure() result. These are plain dicts; the classes only describe them.

`first_*` values are indices into `growth` (position among the used trees), or None.
"""

from typing import TypedDict


class Count(TypedDict):
    covered: int
    total: int


class ConstraintCount(TypedDict):
    exercised: int  # evaluated at least once
    fully_covered: int  # seen both true and false; seen true, if it must hold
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


class Item(TypedDict):
    """Something to cover, here a nonterminal: `hits` counts its nodes."""

    id: str
    hits: int
    first_tree: int | None


class AlternativeItem(Item):
    """`hits` counts the nodes whose children the alternative helped to produce."""

    rule: str
    alternative: str


class SymbolCountItem(Item):
    rule: str
    symbol: str
    bucket: str  # absent, once or many


class HelperLineItem(Item):
    """A line of the spec's Python code. `hits` counts the trees that ran it;
    loading the spec counts for the first tree."""

    function: str
    line: int
    text: str


class HelperBranchItem(Item):
    """A branch from `line` to the line `to`; a negative `to` leaves the function."""

    function: str
    line: int
    to: int
    text: str


class ConstraintItem(TypedDict):
    id: str
    path: str
    kind: str
    text: str
    true: int
    false: int
    vacuous: int
    state: str  # never, only-true, only-false or both
    must_hold: (
        bool  # every tree of the spec fulfils it, so only-true is all there is to see
    )
    first_true: int | None
    first_false: int | None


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
    nonterminals: list[Item]
    alternatives: list[AlternativeItem]
    symbol_counts: list[SymbolCountItem]
    constraints: list[ConstraintItem]
    helper_lines: list[HelperLineItem]
    helper_branches: list[HelperBranchItem]
    growth: list[GrowthEntry]
