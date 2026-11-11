"""Line and branch coverage of the Python code inside a spec, via coverage.py."""

import builtins
import json
import os
import tempfile
from collections.abc import Callable, Mapping
from functools import partial
from types import CodeType
from typing import Self, TypedDict

import coverage
from coverage.exceptions import NoDataError
from fandango.language.parse.spec import FandangoSpec

from fandango_coverage.result import HelperFunction, Helpers


class _RegionSummary(TypedDict):
    covered_lines: int
    num_statements: int
    covered_branches: int
    num_branches: int


class _Region(TypedDict):
    """What is read of one function in coverage.py's JSON report."""

    summary: _RegionSummary
    start_line: int
    missing_lines: list[int]
    missing_branches: list[list[int]]


class _FileReport(TypedDict):
    """What is read of one file in coverage.py's JSON report."""

    functions: dict[str, _Region]
    executed_lines: list[int]
    executed_branches: list[list[int]]


class HelperCoverage:
    """Measures the spec's Python code. The spec must be loaded inside the `with`."""

    def __enter__(self) -> Self:
        self._tmp = tempfile.TemporaryDirectory()
        self._dir = os.path.realpath(self._tmp.name)
        self._exec_count = 0
        # (file name, line) or (file name, (from, to)) -> first tree index
        self._first: dict[tuple[str, int | tuple[int, int]], int] = {}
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
        self._running = True
        self._coverage.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self._running:
            self._coverage.stop()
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
        self_cov = self

        def run_code(spec: FandangoSpec, filename: str = "<input_>") -> None:
            if filename.startswith("<"):  # "<stdlib>" and other non-file sources
                return original(spec, filename)
            text = spec.code_text
            path = self_cov._write("spec_code.py", text)
            spec.global_vars["exec"] = partial(self_cov._traced_exec, spec.global_vars)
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
            self._exec_count += 1
            source = compile(
                source, self._write(f"spec_exec_{self._exec_count}.py", source), "exec"
            )
        builtins.exec(source, spec_globals if globals is None else globals, locals)

    def sample(self, tree_index: int) -> None:
        """Remember tree_index for every line and arc executed since the last sample."""
        data = self._coverage.get_data()
        for file in data.measured_files():
            name = os.path.basename(file)
            for line in data.lines(file) or ():
                self._first.setdefault((name, line), tree_index)
            for arc in data.arcs(file) or ():
                self._first.setdefault((name, arc), tree_index)

    def finish(self, last_index: int) -> tuple[Helpers, list[int], list[int]]:
        """Stop measuring; return (helpers report, first index per line, first index per branch)."""
        self._coverage.stop()
        self._running = False
        report_path = os.path.join(self._dir, "coverage.json")
        files: dict[str, _FileReport] = {}
        try:
            self._coverage.json_report(outfile=report_path)
            with open(report_path, encoding="utf-8") as file:
                files = json.load(file)["files"]
        except NoDataError:
            pass

        functions: list[HelperFunction] = []
        line_first: list[int] = []
        branch_first: list[int] = []
        for path in sorted(files):
            name = os.path.basename(
                path
            )  # the report's paths may be relative to the cwd
            with open(os.path.join(self._dir, name), encoding="utf-8") as file:
                source = file.read().splitlines()
            entries = sorted(
                files[path]["functions"].items(),
                key=lambda entry: (entry[0] != "", entry[1]["start_line"]),
            )
            for function, entry in entries:
                summary = entry["summary"]
                if not summary["num_statements"]:
                    continue
                functions.append(
                    {
                        "name": function or "<module>",
                        "lines": {
                            "covered": summary["covered_lines"],
                            "total": summary["num_statements"],
                        },
                        "branches": {
                            "covered": summary["covered_branches"],
                            "total": summary["num_branches"],
                        },
                        "missing_lines": [
                            {"line": line, "text": source[line - 1].strip()}
                            for line in entry["missing_lines"]
                        ],
                        "missing_branches": entry["missing_branches"],
                    }
                )
            line_first += [
                self._first.get((name, line), last_index)
                for line in files[path]["executed_lines"]
            ]
            branch_first += [
                self._first.get((name, (branch[0], branch[1])), last_index)
                for branch in files[path]["executed_branches"]
            ]
        return {"functions": functions}, line_first, branch_first
