"""What a result covers, entry by entry: what gain compares and what the pages draw."""

from collections.abc import Mapping, Sequence
from typing import Any, cast

from fandango_coverage.result import Entry, Result

# The field of an item that tells it from the others written at its place; else its id.
LABELS = {
    "alternatives": "alternative",
    "repetitions": "rounds",
    "helper_lines": "text",
}


def entries(result: Result) -> list[Entry]:
    """Every item of the result as an entry, the kinds in the order of the summary.

    A constraint that may be false gives two entries, for true and for false.
    One that every tree of the spec fulfils gives only the one for true: seen
    false, it tells of a tree that is not of the spec.
    """
    found: list[Entry] = []
    items = cast(Mapping[str, Sequence[Mapping[str, Any]]], result)
    for kind in result["summary"]:
        for item in items[kind]:
            if kind == "constraints":
                outcomes = ("true",) if item["must_hold"] else ("true", "false")
                for outcome in outcomes:
                    found.append(
                        {
                            "kind": kind,
                            "id": f"{item['id']}: {outcome}",
                            "hits": item[outcome],
                            "at": item["at"],
                            # One that must hold has no other outcome to tell apart.
                            "label": item["text"] if item["must_hold"] else outcome,
                            "owns": item["must_hold"],
                            "text": f"{item['true']} true, {item['false']} false, "
                            f"{item['vacuous']} vacuous: {item['id']}",
                        }
                    )
                continue
            if kind == "helper_branches":
                label = f"to line {item['to']}" if item["to"] > 0 else "leaves"
            else:
                label = item[LABELS.get(kind, "id")]
            found.append(
                {
                    "kind": kind,
                    "id": item["id"],
                    "hits": item["hits"],
                    "at": item["at"],
                    "label": label,
                    # The rounds of a repetition and the branches of a line share its place.
                    "owns": kind not in ("repetitions", "helper_branches"),
                    "text": f"{item['hits']}× {item['id']}",
                }
            )
    return found
