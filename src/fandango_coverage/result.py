"""The layout of a `SpecCoverage` result. These are plain dicts; the classes only describe them.

`first_*` values are positions among the used trees, in the order they were read, or None.
`at` tells where something is in `written`, the spec as Fandango writes it out:
the first character and the one after the last, or None if it is not in there.
"""

from typing import TypedDict


class Count(TypedDict):
    covered: int
    total: int | None  # None: not worked out, as for paths


class ConstraintCount(TypedDict):
    exercised: int  # evaluated at least once
    fully_covered: int  # seen both true and false; seen true, if it must hold
    total: int


class Summary(TypedDict):
    nonterminals: Count
    alternatives: Count
    repetitions: Count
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
    at: list[int] | None


class AlternativeItem(Item):
    """`hits` counts the nodes whose children the alternative helped to produce."""

    rule: str
    alternative: str


class RepetitionItem(Item):
    """A repetition (`*`, `+`, `?`, `{..}`) taking so many rounds. `hits` counts
    the nodes in which it did."""

    rule: str
    repetition: str
    rounds: str  # none, once or many


class HelperLineItem(Item):
    """A line of the spec's Python code. `hits` counts the trees that ran it;
    what runs as the spec is loaded counts for every tree."""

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
    at: list[int] | None


class Result(TypedDict):
    """Besides what is spelled out here, there are the kinds `alt_paths_<n>` (paths
    of choices) and `paths_<n>` (paths of nonterminals) for every n from 2 to k:
    each a list of Item, of the paths that were covered only, with a Count in
    the summary. A TypedDict cannot name keys that depend on k."""

    spec: str
    written: str
    k: int  # the most steps of a path that was counted
    trees: Trees
    summary: Summary
    nonterminals: list[Item]
    alternatives: list[AlternativeItem]
    repetitions: list[RepetitionItem]
    constraints: list[ConstraintItem]
    helper_lines: list[HelperLineItem]
    helper_branches: list[HelperBranchItem]
