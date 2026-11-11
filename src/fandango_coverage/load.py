"""Load a Fandango spec and the pickled derivation trees of a directory."""

import pickle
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


def iter_trees(
    tree_dir: str | Path,
) -> Iterator[tuple[str, DerivationTree | None, str | None]]:
    """Yield (tree_id, tree, None) or (tree_id, None, reason) for every pickled object."""
    tree_dir = Path(tree_dir)
    for path in sorted(tree_dir.rglob("*.pickle")):
        if not path.is_file():
            continue
        name = path.relative_to(tree_dir).as_posix()
        try:
            file = open(path, "rb")
        except OSError as exc:
            yield f"{name}#0", None, f"cannot read: {exc}"
            continue
        with file:
            index = 0
            while file.peek(1):
                tree_id = f"{name}#{index}"
                index += 1
                try:
                    obj = pickle.load(file)
                except Exception as exc:
                    yield tree_id, None, f"cannot unpickle: {exc}"
                    break
                if not isinstance(obj, DerivationTree):
                    yield tree_id, None, f"not a derivation tree: {type(obj).__name__}"
                    continue
                _reset_hashes(obj)
                yield tree_id, obj, None


def _reset_hashes(tree: DerivationTree) -> None:
    # Fandango pickles its cached hashes, but string hashes differ between
    # processes, so an unpickled symbol would not be found in a parsed grammar.
    stack = [tree]
    while stack:
        node = stack.pop()
        node.hash_cache = None
        node.symbol._hash_cache = None
        stack.extend(node.children)
        stack.extend(node.sources)
