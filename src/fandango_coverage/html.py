"""The written-out spec as a page, each part colored by how often a result covers
it, or by which of two groups of results do."""

import math
from collections.abc import Iterable
from html import escape
from typing import NamedTuple

from fandango_coverage.entries import entries
from fandango_coverage.gain import render_gain_text
from fandango_coverage.report import render_text
from fandango_coverage.result import Gain, Result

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
# By which of two groups of results something is covered: told apart also
# with the common forms of color blindness.
CASES = {
    "neither": "background:#e05a52;color:#000",
    "A only": "background:#f0b90f;color:#000",
    "B only": "background:#6da7ec;color:#000",
    "both": "background:#86e09a;color:#000",
}
WHITE = "background:#fff;color:#000"  # a part that only has markers
MARKER = "font-size:9.5px;border-radius:3px;padding:1px 4px;margin-left:3px;box-shadow:0 0 0 1px #fff"


class Drawn(NamedTuple):
    """An entry as it is drawn: where, with which label, colors and hover text."""

    at: tuple[int, int]
    label: str
    owns: bool
    style: str  # CSS for background and text color
    title: str


def spec_html(written: str, drawn: Iterable[Drawn]) -> str:
    """The written-out spec, with a span for every place that an entry is drawn at.

    If exactly one of the entries at a place owns it, the part of the text
    there gets its colors and hover text. The other entries there, or all of
    them if none or several own the place, get a marker each, after the part.
    """
    places: dict[tuple[int, int], list[Drawn]] = {}
    for entry in drawn:
        places.setdefault(entry.at, []).append(entry)
    # Where a tag goes, whether it opens a part, and minus where the part ends or
    # begins. In this order the parts nest: one that is written inside another
    # is opened after it and closed before it.
    tags: list[tuple[int, bool, int, str]] = []
    for (start, end), there in places.items():
        owners = [entry for entry in there if entry.owns]
        owner = owners[0] if len(owners) == 1 else None
        part = (
            f'<span style="{owner.style}" title="{escape(owner.title)}">'
            if owner
            else f'<span style="{WHITE}">'
        )
        markers = "".join(
            f'<span style="{MARKER};{entry.style}" title="{escape(entry.title)}">'
            f"{escape(entry.label)}</span>"
            for entry in there
            if entry is not owner
        )
        tags.append((start, True, -end, part))
        tags.append((end, False, -start, "</span>" + markers))
    page = ""
    done = 0  # how much of the text is on the page
    for where, _, _, tag in sorted(tags):
        page += escape(written[done:where]) + tag
        done = where
    return page + escape(written[done:])


def marker_legend() -> str:
    """Three lines saying what the markers are."""

    def markers(*labels: str) -> str:
        return "".join(
            f'<span style="{MARKER};background:#ddd;color:#000">{label}</span>'
            for label in labels
        )

    return (
        "A marker is one of several things written at the same place:\n"
        f"{markers('true', 'false')} a constraint seen so, "
        f"{markers('none', 'once', 'many')} rounds of a repetition,\n"
        f"{markers('to line 3')} a branch taken."
    )


def render_html(result: Result) -> str:
    """The spec as a page. Every entry shows how often it was covered, on a
    logarithmic scale; pointing at it says what it is."""
    placed = [
        (entry, (at[0], at[1]))
        for entry in entries(result)
        if (at := entry["at"]) is not None
    ]
    most = max((entry["hits"] for entry, _ in placed), default=0)

    def shade(hits: int) -> str:
        if not hits:
            return NEVER
        # from 0 for once to 1 for `most`, which alone gets the darkest shade
        scale = math.log(hits) / math.log(max(most, 2))
        return SHADES[int((len(SHADES) - 1) * scale)]

    page = spec_html(
        result["written"],
        [
            Drawn(
                at, entry["label"], entry["owns"], shade(entry["hits"]), entry["text"]
            )
            for entry, at in placed
        ],
    )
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
        f"<pre>{escape(summary)}\n\n{legend}\n\n{marker_legend()}\n\n{page}</pre>\n"
    )


def render_gain_html(gain: Gain) -> str:
    """The spec as a page. Every entry shows which of the two groups cover it;
    pointing at it says what it is, and how many results of each group cover it."""
    page = spec_html(
        gain["written"],
        [
            Drawn(
                (at[0], at[1]),
                entry["label"],
                entry["owns"],
                CASES[entry["case"]],
                f"{entry['case']} (A: {entry['of']} of {len(gain['of'])} runs, "
                f"B: {entry['over']} of {len(gain['over'])} runs): {entry['id']}",
            )
            for entry in gain["entries"]
            if (at := entry["at"]) is not None
        ],
    )
    legend = " ".join(
        f'<span style="{colors}"> {case} </span>' for case, colors in CASES.items()
    )
    return (
        f'<!doctype html><meta charset="utf-8"><title>gain: {escape(gain["spec"])}</title>'
        f"<pre>{escape(render_gain_text(gain))}\n{legend}\n\n{marker_legend()}\n\n{page}</pre>\n"
    )
