"""Plain-text rendering of the result of a measurement."""

from collections.abc import Mapping, Sequence
from typing import cast

from fandango_coverage.result import Item, Result


def _ratio(covered: int, total: int) -> str:
    percent = f"{100 * covered / total:.1f}%" if total else "n/a"
    return f"{covered} / {total} ({percent})"


def render_text(result: Result) -> str:
    trees, summary = result["trees"], result["summary"]
    constraints = summary["constraints"]
    lines = [
        f"fandango-coverage: {result['spec']}, {trees['total']} trees "
        f"({len(trees['skipped'])} skipped, {len(trees['failed'])} failed)",
        "",
        f"Nonterminals     {_ratio(**summary['nonterminals'])}",
        f"Alternatives     {_ratio(**summary['alternatives'])}",
        f"Repetitions      {_ratio(**summary['repetitions'])}",
        f"Constraints      exercised {_ratio(constraints['exercised'], constraints['total'])}, "
        f"fully covered {_ratio(constraints['fully_covered'], constraints['total'])}",
        f"Helper code      lines {_ratio(**summary['helper_lines'])}, "
        f"branches {_ratio(**summary['helper_branches'])}",
    ]

    def section(heading: str, entries: list[str]) -> None:
        if entries:
            lines.extend(["", heading, *entries])

    uncovered = {
        "nonterminals": "Uncovered nonterminals:",
        "alternatives": "Uncovered alternatives:",
        "repetitions": "Uncovered repetitions:",
        "helper_lines": "Uncovered helper lines:",
        "helper_branches": "Uncovered helper branches:",
    }
    items = cast(Mapping[str, Sequence[Item]], result)
    for kind, heading in uncovered.items():
        section(
            heading, [f"  {item['id']}" for item in items[kind] if not item["hits"]]
        )
    section(
        "Constraints not fully covered:",
        [
            f"  {c['state']:<10} {c['id']}"
            for c in result["constraints"]
            if not (c["true"] and (c["must_hold"] or c["false"]))
        ],
    )
    section(
        "Skipped trees:", [f"  {t['tree']}: {t['reason']}" for t in trees["skipped"]]
    )
    section("Failed trees:", [f"  {t['tree']}: {t['reason']}" for t in trees["failed"]])
    return "\n".join(lines) + "\n"
