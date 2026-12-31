"""Extract-contract tests for :mod:`local_ai_stack.scan_dev_deps`.

Pins the pure move of the scan / remediation dev-dependency preflight
cluster out of ``__main__``: re-export identity, no leftover function
bodies, no back-reference into ``__main__``, leftover CLI commands parked
in ``__main__``, unchanged CLI help for the gated entry points, and the
existing exit-2 / skip-env / skip-trivy behaviors.
"""
from __future__ import annotations

import argparse
import ast
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

_REPO = Path(__file__).resolve().parents[1]
_MAIN_PY = _REPO / "local_ai_stack" / "__main__.py"
_SCAN_DEV_PY = _REPO / "local_ai_stack" / "scan_dev_deps.py"

_MOVED_DEFS = (
    "def _truthy_env",
    "def _pytest_available",
    "def _codeql_cli_available",
    "def _trivy_cli_available",
    "def _missing_scan_dev_dependencies",
    "def _print_environment_incomplete",
    "def _ensure_scan_dev_dependencies",
)

_MOVED_NAMES = {
    "_truthy_env",
    "_pytest_available",
    "_codeql_cli_available",
    "_trivy_cli_available",
    "_missing_scan_dev_dependencies",
    "_print_environment_incomplete",
    "_ensure_scan_dev_dependencies",
}

_PARKED_IN_MAIN = (
    "def command_build_optimized",
    "def command_logs",
    "def command_install_verify_logic_hook",
    "def _env_file_from_arg",
    "def _optional_example_file_from_arg",
    "def build_parser",
    "def main() -> int:",
)


def _import_names(src: str) -> list[str]:
    tree = ast.parse(src)
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            names.append(mod)
            if mod == "local_ai_stack":
                names.extend(alias.name for alias in node.names)
    return names


def _imported_from(src: str, module: str) -> set[str]:
    tree = ast.parse(src)
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "") == module:
            found.update(alias.name for alias in node.names)
    return found


def _module_level_func_names(src: str) -> set[str]:
    tree = ast.parse(src)
    return {
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
    }


def test_module_does_not_import_main() -> None:
    src = _SCAN_DEV_PY.read_text(encoding="utf-8")
    for name in _import_names(src):
        assert name != "__main__", f"scan_dev_deps imports {name!r}"
        assert name != "local_ai_stack.__main__", f"scan_dev_deps imports {name!r}"
        assert not name.startswith("local_ai_stack.__main__"), f"scan_dev_deps imports {name!r}"
        assert not name.startswith("local_ai_stack."), f"scan_dev_deps imports {name!r}"
    assert 'import_module("local_ai_stack.__main__")' not in src
    assert "import_module('local_ai_stack.__main__')" not in src
    from_main = _imported_from(src, "local_ai_stack.__main__")
    assert not from_main


def test_main_reexports_same_objects_and_does_not_redefine() -> None:
    src = _MAIN_PY.read_text(encoding="utf-8")
    for name in _MOVED_DEFS:
        assert name not in src, f"duplicate scan preflight left in __main__.py: {name}"
    defined = _module_level_func_names(src)
    assert not (_MOVED_NAMES & defined)

    scan_src = _SCAN_DEV_PY.read_text(encoding="utf-8")
    for name in _MOVED_DEFS:
        assert name in scan_src, f"moved def missing from scan_dev_deps.py: {name}"
    scan_defined = _module_level_func_names(scan_src)
    assert _MOVED_NAMES <= scan_defined

    from local_ai_stack import scan_dev_deps
    from local_ai_stack import __main__ as stack_main

    assert stack_main._truthy_env is scan_dev_deps._truthy_env
    assert stack_main._pytest_available is scan_dev_deps._pytest_available
    assert stack_main._codeql_cli_available is scan_dev_deps._codeql_cli_available
    assert stack_main._trivy_cli_available is scan_dev_deps._trivy_cli_available
    assert stack_main._missing_scan_dev_dependencies is scan_dev_deps._missing_scan_dev_dependencies
    assert stack_main._print_environment_incomplete is scan_dev_deps._print_environment_incomplete
    assert stack_main._ensure_scan_dev_dependencies is scan_dev_deps._ensure_scan_dev_dependencies


def test_leftovers_stay_parked_in_main() -> None:
    main_src = _MAIN_PY.read_text(encoding="utf-8")
    scan_src = _SCAN_DEV_PY.read_text(encoding="utf-8")
    for name in _PARKED_IN_MAIN:
        assert name in main_src, f"parked leftover missing from __main__.py: {name}"
        assert name not in scan_src, f"parked leftover leaked into scan_dev_deps.py: {name}"
    assert "def _ensure_scan_dev_dependencies" not in main_src
    assert "def _ensure_scan_dev_dependencies" in scan_src


def test_cli_gated_entry_points_unchanged() -> None:
    parent = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert parent.returncode == 0
    assert "Cross-platform local AI stack runner" in parent.stdout
    assert "pre-push-scan" in parent.stdout
    assert "review-diff" in parent.stdout
    assert "remediation-ui" in parent.stdout
    assert "benchmark" in parent.stdout

    pre_push = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "pre-push-scan", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert pre_push.returncode == 0
    assert "--skip-trivy" in pre_push.stdout
    assert "--env-file" in pre_push.stdout

    review = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "review-diff", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert review.returncode == 0
    assert "--env-file" in review.stdout
    assert "--export-tickets" in review.stdout

    remedi = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "remediation-ui", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert remedi.returncode == 0
    assert "--demo" in remedi.stdout
    assert "--finding-file" in remedi.stdout

    bench = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "benchmark", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bench.returncode == 0
    assert "--git-url" in bench.stdout
    assert "--skip-clone" in bench.stdout
    assert "--show-review" in bench.stdout


def test_all_present_no_exit() -> None:
    import local_ai_stack.scan_dev_deps as sdd

    ns = argparse.Namespace(command="review-diff")
    with mock.patch.object(sdd, "_missing_scan_dev_dependencies", return_value=[]):
        sdd._ensure_scan_dev_dependencies(ns)


def test_missing_triggers_exit_2() -> None:
    import local_ai_stack.scan_dev_deps as sdd

    ns = argparse.Namespace(command="review-diff")
    with mock.patch.object(sdd, "_missing_scan_dev_dependencies", return_value=["trivy CLI"]):
        with mock.patch.object(sdd.sys, "exit", side_effect=RuntimeError("exit 2")) as ex:
            try:
                sdd._ensure_scan_dev_dependencies(ns)
            except RuntimeError:
                pass
            else:
                raise AssertionError("expected sys.exit(2)")
        ex.assert_called_once_with(2)


def test_skip_env_bypasses() -> None:
    import local_ai_stack.scan_dev_deps as sdd

    os.environ["OCTO_SKIP_DEV_DEP_CHECK"] = "1"
    try:
        ns = argparse.Namespace(command="review-diff")
        with mock.patch.object(sdd, "_missing_scan_dev_dependencies") as m:
            sdd._ensure_scan_dev_dependencies(ns)
        m.assert_not_called()
    finally:
        os.environ.pop("OCTO_SKIP_DEV_DEP_CHECK", None)


def test_pre_push_skip_trivy_does_not_require_trivy() -> None:
    import local_ai_stack.scan_dev_deps as sdd

    calls: list[bool] = []

    def _capture(**kw: bool) -> list[str]:
        calls.append(kw.get("require_trivy", True))
        return []

    ns = argparse.Namespace(command="pre-push-scan", skip_trivy=True)
    with mock.patch.object(sdd, "_missing_scan_dev_dependencies", side_effect=_capture):
        sdd._ensure_scan_dev_dependencies(ns)
    assert calls == [False]


def test_patching_main_does_not_intercept_lookup() -> None:
    import local_ai_stack.__main__ as las
    import local_ai_stack.scan_dev_deps as sdd

    ns = argparse.Namespace(command="review-diff")
    with mock.patch.object(las, "_missing_scan_dev_dependencies", return_value=[]):
        with mock.patch.object(sdd, "_missing_scan_dev_dependencies", return_value=["trivy CLI"]):
            with mock.patch.object(sdd.sys, "exit", side_effect=RuntimeError("exit 2")) as ex:
                try:
                    sdd._ensure_scan_dev_dependencies(ns)
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("expected sys.exit(2)")
            ex.assert_called_once_with(2)
