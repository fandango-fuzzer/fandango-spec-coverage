import pickle
from html.parser import HTMLParser
from pathlib import Path

from fandango_coverage import SpecCoverage
from fandango_coverage.load import load_spec

SPECS = Path(__file__).parent / "specs"


def spec_path(name):
    return SPECS / f"{name}.fan"


def parsed(name, inputs):
    """The spec loaded, plus one derivation tree per input string."""
    grammar, constraints = load_spec(spec_path(name))
    trees = [grammar.parse(word) for word in inputs]
    assert all(tree is not None for tree in trees), "an input does not parse"
    return grammar, constraints, trees


def measure(spec, trees, k=3):
    """The result for the trees, all added at once."""
    coverage = SpecCoverage(spec, k)
    coverage.add(trees)
    return coverage.result()


def write_pickles(directory, trees, names=None):
    """One file for each tree: t000.pickle and so on, unless the names are given."""
    directory.mkdir(parents=True, exist_ok=True)
    for index, tree in enumerate(trees):
        name = names[index] if names else f"t{index:03d}.pickle"
        (directory / name).write_bytes(pickle.dumps(tree))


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
