"""Plain-text rendering of a measure() result."""

from fandango_coverage.result import Result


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
        f"Symbol counts    {_ratio(**summary['symbol_counts'])}",
        f"Constraints      exercised {_ratio(constraints['exercised'], constraints['total'])}, "
        f"fully covered {_ratio(constraints['fully_covered'], constraints['total'])}",
        f"Helper code      lines {_ratio(**summary['helper_lines'])}, "
        f"branches {_ratio(**summary['helper_branches'])}",
    ]

    def section(heading: str, entries: list[str]) -> None:
        if entries:
            lines.extend(["", heading, *entries])

    section(
        "Uncovered nonterminals:",
        [f"  {n['id']}" for n in result["nonterminals"] if not n["hits"]],
    )
    section(
        "Uncovered alternatives:",
        [f"  {a['id']}" for a in result["alternatives"] if not a["hits"]],
    )
    section(
        "Uncovered symbol counts:",
        [f"  {s['id']}" for s in result["symbol_counts"] if not s["hits"]],
    )
    section(
        "Constraints not fully covered:",
        [
            f"  {c['state']:<10} {c['id']}"
            for c in result["constraints"]
            if c["state"] != "both"
        ],
    )
    helper_lines = []
    for function in result["helpers"]["functions"]:
        if function["missing_lines"] or function["missing_branches"]:
            helper_lines.append(
                f"  {function['name']}: "
                f"{function['lines']['covered']} / {function['lines']['total']} lines, "
                f"{function['branches']['covered']} / {function['branches']['total']} branches"
            )
            helper_lines.extend(
                f"      {missing['text']}" for missing in function["missing_lines"]
            )
    section("Helper code not covered:", helper_lines)
    section(
        "Skipped trees:", [f"  {t['tree']}: {t['reason']}" for t in trees["skipped"]]
    )
    section("Failed trees:", [f"  {t['tree']}: {t['reason']}" for t in trees["failed"]])
    return "\n".join(lines) + "\n"
