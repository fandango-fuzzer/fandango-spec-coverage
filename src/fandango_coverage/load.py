"""Load a Fandango spec and the pickled derivation trees of a directory."""

import pickle
import re
from collections.abc import Iterator
from pathlib import Path

from fandango.constraints.constraint import Constraint
from fandango.language.grammar.grammar import Grammar
from fandango.language.parse.parse import parse
from fandango.language.tree import DerivationTree


class SpecError(Exception):
    """The spec cannot be read or parsed."""


def load_spec(spec_path: str | Path) -> tuple[Grammar, list[Constraint]]:
    """Parse a .fan file into (grammar, hard constraints)."""
    try:
        with open(spec_path, encoding="utf-8") as file:
            grammar, constraints = parse(file, use_cache=False)
    except Exception as exc:
        raise SpecError(f"{spec_path}: {exc}") from exc
    if grammar is None:
        raise SpecError(f"{spec_path}: the spec defines no grammar")
    return grammar, [c for c in constraints if isinstance(c, Constraint)]


def _in_number_order(path: Path) -> list[tuple[str | int, ...]]:
    """Sort by the numbers in names, not by their digits: fandango-10000 after fandango-9999."""
    return [
        tuple(int(p) if i % 2 else p for i, p in enumerate(re.split(r"(\d+)", part)))
        for part in path.parts
    ]


def tree_files(tree_dir: str | Path) -> list[tuple[str, Path]]:
    """The *.pickle files under tree_dir, each with its name, in the order they are read."""
    tree_dir = Path(tree_dir)
    return [
        (path.relative_to(tree_dir).as_posix(), path)
        for path in sorted(tree_dir.rglob("*.pickle"), key=_in_number_order)
        if path.is_file()
    ]


def read_trees(name: str, path: Path) -> Iterator[tuple[str, DerivationTree | str]]:
    """Yield (tree_id, tree), or (tree_id, why it cannot be used), for every object pickled in a file."""
    try:
        file = open(path, "rb")
    except OSError as exc:
        yield f"{name}#0", f"cannot read: {exc}"
        return
    with file:
        index = 0
        while file.peek(1):
            tree_id = f"{name}#{index}"
            index += 1
            try:
                obj = pickle.load(file)
            except Exception as exc:
                yield tree_id, f"cannot unpickle: {exc}"
                break
            if isinstance(obj, DerivationTree):
                yield tree_id, obj
            else:
                yield tree_id, f"not a derivation tree: {type(obj).__name__}"


def iter_trees(tree_dir: str | Path) -> Iterator[tuple[str, DerivationTree | str]]:
    """Yield (tree_id, tree), or (tree_id, why it cannot be used), for every pickled object."""
    for name, path in tree_files(tree_dir):
        yield from read_trees(name, path)
