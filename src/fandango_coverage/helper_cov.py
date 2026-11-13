"""Line and branch coverage of the Python code inside a spec, via coverage.py."""

import builtins
import json
import os
import tempfile
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from types import CodeType
from typing import Self, TypedDict

import coverage
from coverage.exceptions import NoDataError
from coverage.python import PythonFileReporter
from fandango.language.parse.spec import FandangoSpec

from fandango_coverage.result import HelperBranchItem, HelperLineItem, Item


class _Region(TypedDict):
    """What is read of one function in coverage.py's JSON report."""

    start_line: int
    executed_lines: list[int]
    missing_lines: list[int]
    executed_branches: list[list[int]]
    missing_branches: list[list[int]]


class _FileReport(TypedDict):
    """What is read of one file in coverage.py's JSON report."""

    functions: dict[str, _Region]


class HelperCoverage:
    """Measures the spec's Python code. The spec must be loaded inside the `with`."""

    def __enter__(self) -> Self:
        self._tmp = tempfile.TemporaryDirectory()
        self._dir = os.path.realpath(self._tmp.name)
        self._execs: dict[str, str] = {}  # exec'd source -> its file
        self._trees = 0
        self._original = FandangoSpec.run_code
        FandangoSpec.run_code = self._patched_run_code(self._original)  # type: ignore[method-assign]
        self._coverage = coverage.Coverage(
            branch=True,
            data_file=None,
            config_file=False,
            messages=False,
            include=[os.path.join(self._dir, "*")],
        )
        self._coverage.set_option("run:disable_warnings", ["no-data-collected"])
        # @Claude done: Is there any upside of using sys.monitoring over ctrace?
        # -> Speed, see below.
        # sys.monitoring, the default from Python 3.14 on, is the faster core: it stops
        # watching a line once that has run. For the same reason it cannot tell contexts
        # apart, and which trees ran a line is what is asked here: so the C tracer it is.
        self._coverage.set_option("run:core", "ctrace")
        self._coverage.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._coverage.stop()  # does nothing after finish()
        FandangoSpec.run_code = self._original  # type: ignore[method-assign]
        self._tmp.cleanup()

    def _write(self, name: str, text: str) -> str:
        path = os.path.join(self._dir, name)
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)
        return path

    def _patched_run_code(
        self, original: Callable[[FandangoSpec, str], None]
    ) -> Callable[..., None]:
        def run_code(spec: FandangoSpec, filename: str = "<input_>") -> None:
            if filename.startswith("<"):  # "<stdlib>" and other non-file sources
                return original(spec, filename)
            text = spec.code_text
            path = self._write("spec_code.py", text)
            spec.global_vars["exec"] = partial(self._traced_exec, spec.global_vars)
            # run_code exec()s whatever code_text holds, so hand it code compiled under our file name
            spec.code_text = compile(text, path, "exec")  # type: ignore[assignment]
            try:
                return original(spec, filename)
            finally:
                spec.code_text = text

        return run_code

    def _traced_exec(
        self,
        spec_globals: dict[str, object],
        source: str | bytes | CodeType,
        globals: dict[str, object] | None = None,
        locals: Mapping[str, object] | None = None,
    ) -> None:
        """Stands in for exec() in the spec, so code in exec'd strings is measured too.

        Unlike exec(), a call without namespaces always runs in the spec's globals.
        """
        if isinstance(source, str):
            if source not in self._execs:
                name = f"spec_exec_{len(self._execs) + 1}.py"
                self._execs[source] = self._write(name, source)
            source = compile(source, self._execs[source], "exec")
        builtins.exec(source, spec_globals if globals is None else globals, locals)

    def next_tree(self) -> None:
        """Count the code that runs from now on for a new tree."""
        # coverage.py files every line that runs under the current context: here
        # the index of the tree. What ran before, as the spec was loaded, has none.
        self._coverage.switch_context(str(self._trees))
        self._trees += 1

    def finish(self) -> dict[str, Sequence[Item]]:
        """Stop measuring; return an item for every line and for every branch of the code,
        under the names of these kinds in the result."""
        self._coverage.stop()
        report_path = os.path.join(self._dir, "coverage.json")
        files: dict[str, _FileReport] = {}
        try:
            self._coverage.json_report(outfile=report_path)
            with open(report_path, encoding="utf-8") as file:
                files = json.load(file)["files"]
        except NoDataError:
            pass

        data = self._coverage.get_data()
        lines: list[HelperLineItem] = []
        branches: list[HelperBranchItem] = []
        # the report's paths may be relative to the working directory
        by_name = {os.path.basename(path): report for path, report in files.items()}
        for name in sorted(by_name):
            path = os.path.join(self._dir, name)
            # A line, or the (from, to) of a branch -> how many trees ran it, and the first
            hits = Counter[int | tuple[int, int]]()
            first: dict[int | tuple[int, int], int] = {}
            # The report numbers a statement of several lines by its first, the data by each.
            reporter = PythonFileReporter(path, self._coverage)
            # @Claude done: What? (on "loading the spec counts for the first tree")
            # -> Rewritten, and it now counts for every tree, as you asked later.
            # What runs as the spec is loaded (a "def", say) counts for every tree:
            # loading the spec anew for each of them would run it every time.
            loading: set[int | tuple[int, int]] = set()
            for context in ("", *map(str, range(self._trees))):
                data.set_query_context(context)
                ran: set[int | tuple[int, int]] = loading | {
                    *reporter.translate_lines(data.lines(path) or ()),
                    *reporter.translate_arcs(data.arcs(path) or ()),
                }
                if context == "":  # before the first tree
                    loading = ran
                else:
                    hits.update(ran)
                    for key in ran:
                        first.setdefault(key, int(context))

            with open(path, encoding="utf-8") as file:
                source = file.read().splitlines()
            regions = sorted(
                by_name[name]["functions"].items(),
                key=lambda region: (region[0] != "", region[1]["start_line"]),
            )
            for function, region in regions:
                function = function or "<module>"
                for line in sorted(region["executed_lines"] + region["missing_lines"]):
                    text = source[line - 1].strip()
                    lines.append(
                        {
                            "id": f"{function}:{line}: {text}",
                            "function": function,
                            "line": line,
                            "text": text,
                            "hits": hits[line],
                            "first_tree": first.get(line),
                        }
                    )
                for line, to in sorted(
                    region["executed_branches"] + region["missing_branches"]
                ):
                    text = source[line - 1].strip()
                    branches.append(
                        {
                            "id": f"{function}:{line} -> {to if to > 0 else 'exit'}: {text}",
                            "function": function,
                            "line": line,
                            "to": to,
                            "text": text,
                            "hits": hits[line, to],
                            "first_tree": first.get((line, to)),
                        }
                    )
        return {"helper_lines": lines, "helper_branches": branches}
