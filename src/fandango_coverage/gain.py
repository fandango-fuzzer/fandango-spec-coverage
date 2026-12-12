"""The gain of one group of results over another: what its results cover that the other's do not."""

import statistics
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
    # For each group, what each of its results covers: the (kind, id) of the entries.
    covered: dict[str, list[set[tuple[str, str]]]] = {"of": [], "over": []}
    for group, results in (("of", of), ("over", over)):
        for result in results:
            found = entries(result)
            for entry in found:
                listed.setdefault((entry["kind"], entry["id"]), entry)
            covered[group].append(
                {(entry["kind"], entry["id"]) for entry in found if entry["hits"]}
            )
    a = set[tuple[str, str]]().union(*covered["of"])
    b = set[tuple[str, str]]().union(*covered["over"])

    rows: list[GainRow] = []
    summary = cast(Mapping[str, Mapping[str, int | None]], of[0]["summary"])
    for kind in kinds:
        of_kind = {key for key in listed if key[0] == kind}
        baseline = len(b & of_kind)
        rows.append(
            {
                "kind": kind,
                "gain": statistics.median(
                    len((one & of_kind) - b) / baseline for one in covered["of"]
                )
                if baseline
                else None,
                # Of paths only the covered ones are listed.
                "neither": None
                if summary[kind]["total"] is None
                else len(of_kind - a - b),
                "a_only": len((a & of_kind) - b),
                "b_only": len((b & of_kind) - a),
                "both": len(a & b & of_kind),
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
                if key in a and key in b
                else "A only"
                if key in a
                else "B only"
                if key in b
                else "neither",
                "of": sum(key in one for one in covered["of"]),
                "over": sum(key in one for one in covered["over"]),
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
        f"{'':<16}{'gain':>7}{'neither':>10}{'A only':>8}{'B only':>8}{'both':>6}",
    ]
    for row in gain["rows"]:
        share = "n/a" if row["gain"] is None else f"{100 * row['gain']:.1f}%"
        neither = "n/a" if row["neither"] is None else row["neither"]
        lines.append(
            f"{title(row['kind']):<16}{share:>7}{neither:>10}"
            f"{row['a_only']:>8}{row['b_only']:>8}{row['both']:>6}"
        )
    return "\n".join(lines) + "\n"
