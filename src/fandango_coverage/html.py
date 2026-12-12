"""The written-out spec of a `SpecCoverage` result as a page, each part colored by how often it was covered."""

import math
from collections.abc import Iterator, Mapping, Sequence
from html import escape
from typing import cast

from fandango_coverage.report import render_text
from fandango_coverage.result import Item, Result

NEVER = "background:#d03b3b;color:#fff"
# From covered once to covered most often: one blue, from light to dark.
SHADES = [
    "background:#cde2fb;color:#000",
    "background:#9ec5f4;color:#000",
    "background:#6da7ec;color:#000",
    "background:#3987e5;color:#000",
    "background:#256abf;color:#fff",
    "background:#184f95;color:#fff",
    "background:#0d366b;color:#fff",
]


def _covered(result: Result) -> Iterator[tuple[list[int] | None, str, int]]:
    """For every item: where it is written, what to say about it, and how often it was covered."""
    items = cast(Mapping[str, Sequence[Item]], result)
    for kind in (
        "nonterminals",
        "alternatives",
        "repetitions",
        "helper_lines",
        "helper_branches",
    ):
        for item in items[kind]:
            yield item["at"], f"{item['hits']}× {item['id']}", item["hits"]
    for c in result["constraints"]:
        label = (
            f"{c['true']} true, {c['false']} false, {c['vacuous']} vacuous: {c['id']}"
        )
        # What every tree of the spec fulfils only has to be seen true, the rest both ways.
        yield (
            c["at"],
            label,
            c["true"] if c["must_hold"] else min(c["true"], c["false"]),
        )


def render_html(result: Result) -> str:
    """The spec as a page. A part shows the least covered of the items that are
    written there, on a logarithmic scale; pointing at it lists them."""
    text = result["written"]
    # place -> what to say about the items written there, and the least covered of them
    parts: dict[tuple[int, int], tuple[list[str], int]] = {}
    for at, label, hits in _covered(result):
        if at is not None:
            labels, least = parts.get((at[0], at[1]), ([], hits))
            parts[at[0], at[1]] = ([*labels, label], min(least, hits))
    most = max((least for _, least in parts.values()), default=0)

    def shade(hits: int) -> str:
        if not hits:
            return NEVER
        # from 0 for once to 1 for `most`, which alone gets the darkest shade
        scale = math.log(hits) / math.log(max(most, 2))
        return SHADES[int((len(SHADES) - 1) * scale)]

    # Where a tag goes, whether it opens a part, and minus where the part ends or
    # begins. In this order the parts nest: one that is written inside another
    # is opened after it and closed before it.
    tags: list[tuple[int, bool, int, str]] = []
    for (start, end), (labels, least) in parts.items():
        title = escape("\n".join(labels))
        tags.append(
            (start, True, -end, f'<span style="{shade(least)}" title="{title}">')
        )
        tags.append((end, False, -start, "</span>"))
    page = ""
    done = 0  # how much of the text is on the page
    for where, _, _, tag in sorted(tags):
        page += escape(text[done:where]) + tag
        done = where
    page += escape(text[done:])

    summary = "\n\n".join(render_text(result).split("\n\n")[:2])
    legend = "".join(
        f'<span style="{colors}"> {label} </span>'
        for colors, label in zip(
            [NEVER, *SHADES],
            ["never", "1×", *[""] * (len(SHADES) - 2), f"{most}×"],
            strict=True,
        )
    )
    return (
        f'<!doctype html><meta charset="utf-8"><title>{escape(result["spec"])}</title>'
        f"<pre>{escape(summary)}\n\n{legend}\n\n{page}</pre>\n"
    )
