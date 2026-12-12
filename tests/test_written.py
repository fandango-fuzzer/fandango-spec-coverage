import re
from html.parser import HTMLParser

import pytest

from fandango_coverage import SpecCoverage
from fandango_coverage.cli import main
from fandango_coverage.html import MARKER, NEVER, SHADES, WHITE
from helpers import SPECS, measure, parsed, spec_path, write_pickles

render_html = SpecCoverage.render_html


def written_at(result, item):
    start, end = item["at"]
    return result["written"][start:end]


@pytest.mark.parametrize(
    "spec", sorted(SPECS.glob("*.fan")), ids=lambda path: path.stem
)
def test_every_item_is_at_its_text(spec, tmp_path):
    result = measure(spec, tmp_path)
    for item in result["nonterminals"]:
        assert written_at(result, item).startswith(f"{item['id']} ::= ")
    for kind, text in [
        ("alternatives", "alternative"),
        ("repetitions", "repetition"),
        ("helper_lines", "text"),
        ("helper_branches", "text"),
    ]:
        for item in result[kind]:
            # An order of a permutation is not written out: it is where the permutation is.
            at = written_at(result, item)
            assert at == item[text] or at.startswith("[[")
    for item in result["constraints"]:
        if item["kind"] != "repetition":
            assert written_at(result, item) == item["text"]


def test_what_is_written_twice_is_at_two_places(tmp_path):
    result = measure(spec_path("alternatives"), tmp_path)
    first, second = [
        item["at"]
        for item in result["alternatives"]
        if item["rule"] == "<weighted>" and item["alternative"] == "<a>"
    ]
    assert first[1] < second[0]


def test_computed_bounds_are_at_their_repetition(tmp_path):
    result = measure(spec_path("count"), tmp_path)
    (bounds,) = result["constraints"]
    assert bounds["at"] == result["repetitions"][0]["at"]
    assert written_at(result, bounds) == result["repetitions"][0]["repetition"]


class Page(HTMLParser):
    """The text of a page, and the (style, title, text) of every span in it."""

    def __init__(self, page):
        super().__init__()
        self.text = ""
        self.spans = []
        self._open = []
        self.feed(page)
        self.close()
        assert not self._open

    def handle_starttag(self, tag, attrs):
        if tag == "span":
            self._open.append((dict(attrs), len(self.text)))

    def handle_endtag(self, tag):
        if tag == "span":
            attrs, start = self._open.pop()
            self.spans.append((attrs["style"], attrs.get("title"), self.text[start:]))

    def handle_data(self, data):
        self.text += data


@pytest.fixture
def result(tmp_path):
    _, _, trees = parsed("constraints", ["", "1a", "1a", "1"])
    write_pickles(tmp_path, trees)
    return measure(spec_path("constraints"), tmp_path)


def test_page_holds_the_written_spec(result):
    page = render_html(result)
    assert "Nonterminals     4 / 4 (100.0%)" in Page(page).text
    # The spec is all there, with markers put in between.
    markers = rf'<span style="{re.escape(MARKER)}[^>]*>[^<]*</span>'
    assert result["written"] in Page(re.sub(markers, "", page)).text


@pytest.fixture
def spans(result):
    """(style, title) of every span of the page, by its text; several can have the same text."""
    found = {}
    for style, title, text in Page(render_html(result)).spans:
        found.setdefault(text, []).append((style, title))
    return found


def marker(style):
    return f"{MARKER};{style}"


def test_page_colors_a_part_by_how_often_it_was_covered(spans):
    assert spans["'2'"] == [(NEVER, "0× <num> alternative 2: '2'")]
    assert spans["'1'"] == [(SHADES[4], "3× <num> alternative 1: '1'")]
    assert spans["<item> ::= (<num> | <word>)"] == [
        (SHADES[6], "5× <item>")
    ]  # the most
    assert spans["return False"] == [(NEVER, "0× small:4: return False")]


def test_what_shares_a_place_gets_a_marker_each(spans):
    assert spans["<item>*"] == [(WHITE, None)]
    repetition = "<start> repetition 1: <item>*"
    assert spans["none"][-1] == (marker(SHADES[0]), f"1× {repetition}: none")
    assert spans["once"][-1] == (marker(SHADES[0]), f"1× {repetition}: once")
    assert spans["many"][-1] == (marker(SHADES[2]), f"2× {repetition}: many")
    # A line colors its own piece; its branches are markers.
    assert spans["if int(str(x)) < 3:"] == [
        (SHADES[4], "3× small:2: if int(str(x)) < 3:")
    ]
    assert spans["to line 4"] == [
        (marker(NEVER), "0× small:2 -> 4: if int(str(x)) < 3:")
    ]


def test_a_constraint_that_may_be_false_has_a_marker_for_each_outcome(spans):
    operand = "constraint 2 / or / operand 1: str(<start>) != '3'"
    said = f"4 true, 0 false, 0 vacuous: {operand}"
    assert spans["str(<start>) != '3'"] == [(WHITE, None)]
    assert (marker(SHADES[5]), said) in spans["true"]
    assert (marker(NEVER), said) in spans["false"]
    # What every tree fulfils has one entry, which colors its piece.
    assert spans["str(<start>) != 'b'"][0][0] == SHADES[5]
    # The text of a part goes on to the markers of what is written inside it.
    assert spans["exists <w> in <word>: str(<w>) == 'a'truefalse"][0][0] == SHADES[2]


def test_entries_that_would_each_color_one_place_all_get_markers(tmp_path):
    # The orders of a permutation are written where the permutation is.
    page = Page(render_html(measure(spec_path("alternatives"), tmp_path)))
    texts = [text for _, _, text in page.spans]
    assert (
        "<a> [[<b> <c>]]" in texts and "<c> <b>" in texts
    )  # escaped in the page, read back whole
    assert (WHITE, None, "[[<a> <b> <c>]]") in page.spans


def test_page_says_what_the_markers_are(result):
    assert (
        "A marker is one of several things written at the same place:"
        in Page(render_html(result)).text
    )


def test_page_without_trees(tmp_path):
    page = Page(render_html(measure(spec_path("constraints"), tmp_path)))
    assert {
        style.removeprefix(f"{MARKER};") for style, title, _ in page.spans if title
    } == {NEVER}


def test_cli_writes_the_page(result, tmp_path, capsys):
    out = tmp_path / "spec.html"
    assert main([str(spec_path("constraints")), str(tmp_path), "--html", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == render_html(result)


def test_cli_lint_takes_no_page(capsys):
    with pytest.raises(SystemExit):
        main(["--lint", str(spec_path("constraints")), "--html", "spec.html"])
