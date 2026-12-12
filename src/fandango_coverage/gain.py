"""The gain of one group of results over another: what its results cover that the other's do not."""

import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any, cast

from fandango_coverage.entries import entries
from fandango_coverage.report import title
from fandango_coverage.result import Entry, Gain, GainRow, Result


def mismatch(first: Result, other: Result) -> str | None:
    """Why two results cannot be compared, or None if they can.

    They have to be of the same spec, written out by the same Fandango, with
    paths of the same lengths. A result of an older version has no written-out
    spec at all.
    """
    a, b = cast(Mapping[str, Any], first), cast(Mapping[str, Any], other)
    if a.get("written") is None or a.get("written") != b.get("written"):
        return "written-out spec"
    if a.get("k") != b.get("k"):
        return "k"
    totals = [
        {kind: count.get("total") for kind, count in result.get("summary", {}).items()}
        for result in (a, b)
    ]
    return None if totals[0] == totals[1] else "items"


def gain(of: Sequence[Result], over: Sequence[Result]) -> Gain:
    """The gain of the results `of` (A) over the baseline `over` (B), for every kind.

    That is the median, over the results of A, of what a result covers that no
    result of B does, as a share of what the results of B cover.
    Raises ValueError for an empty group, or for results that cannot be compared.
    """
    if not of or not over:
        raise ValueError("a group has no results")
    for result in (*of, *over):
        if (what := mismatch(of[0], result)) is not None:
            raise ValueError(f"the results differ in their {what}")
    kinds = list(of[0]["summary"])
    listed: dict[tuple[str, str], Entry] = {}  # (kind, id) -> the entry, as first seen
    # For each group: for each of its results, the ids it covers by kind; and
    # how many of its results cover an entry.
    covered: dict[str, list[dict[str, set[str]]]] = {"of": [], "over": []}
    counts = {"of": Counter[tuple[str, str]](), "over": Counter[tuple[str, str]]()}
    for group, results in (("of", of), ("over", over)):
        for result in results:
            ids: dict[str, set[str]] = {kind: set() for kind in kinds}
            for entry in entries(result):
                key = entry["kind"], entry["id"]
                listed.setdefault(key, entry)
                if entry["hits"]:
                    ids[entry["kind"]].add(entry["id"])
                    counts[group][key] += 1
            covered[group].append(ids)

    rows: list[GainRow] = []
    summary = cast(Mapping[str, Mapping[str, int | None]], of[0]["summary"])
    for kind in kinds:
        a = set[str]().union(*(ids[kind] for ids in covered["of"]))
        b = set[str]().union(*(ids[kind] for ids in covered["over"]))
        of_kind = sum(1 for listed_kind, _ in listed if listed_kind == kind)
        rows.append(
            {
                "kind": kind,
                "gain": statistics.median(
                    len(ids[kind] - b) / len(b) for ids in covered["of"]
                )
                if b
                else None,
                # Of paths only the covered ones are listed.
                "neither": None
                if summary[kind]["total"] is None
                else of_kind - len(a | b),
                "a_only": len(a - b),
                "b_only": len(b - a),
                "both": len(a & b),
            }
        )
    return {
        "spec": of[0]["spec"],
        "written": of[0]["written"],
        "of": len(of),
        "over": len(over),
        "rows": rows,
        "entries": [
            {
                "kind": entry["kind"],
                "id": entry["id"],
                "at": entry["at"],
                "label": entry["label"],
                "owns": entry["owns"],
                "case": "both"
                if counts["of"][key] and counts["over"][key]
                else "A only"
                if counts["of"][key]
                else "B only"
                if counts["over"][key]
                else "neither",
                "of": counts["of"][key],
                "over": counts["over"][key],
            }
            for key, entry in listed.items()
        ],
    }


def render_gain_text(gain: Gain) -> str:
    def results(number: int) -> str:
        return f"{number} result{'' if number == 1 else 's'}"

    lines = [
        f"fandango-coverage gain: {gain['spec']}",
        f"A: {results(gain['of'])} (--of), B: {results(gain['over'])} (--over)",
        "",
        f"{'':<17}{'gain':>6}{'neither':>10}{'A only':>8}{'B only':>8}{'both':>6}",
    ]
    for row in gain["rows"]:
        share = "n/a" if row["gain"] is None else f"{100 * row['gain']:.1f}%"
        neither = "n/a" if row["neither"] is None else row["neither"]
        lines.append(
            f"{title(row['kind']):<17}{share:>6}{neither:>10}"
            f"{row['a_only']:>8}{row['b_only']:>8}{row['both']:>6}"
        )
    return "\n".join(lines) + "\n"
