import pickle
from pathlib import Path

from fandango_coverage import Measurement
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


def measure(spec, trees):
    """The result for the trees, all added at once."""
    measurement = Measurement(spec)
    measurement.add(trees)
    return measurement.result()


def write_pickles(directory, trees, names=None):
    """One file for each tree: t000.pickle and so on, unless the names are given."""
    directory.mkdir(parents=True, exist_ok=True)
    for index, tree in enumerate(trees):
        name = names[index] if names else f"t{index:03d}.pickle"
        (directory / name).write_bytes(pickle.dumps(tree))
