"""Extract-contract tests for :mod:`local_ai_stack.ops_commands`.

Pins the pure move of doctor / audit-status / benchmark / swap-model /
data-wipe wrappers out of ``__main__``: re-export identity, no leftover
function bodies, no back-reference into ``__main__``, specified import
homes, leftover CLI commands parked in ``__main__``, unchanged CLI help
for the moved entry points, and matching ``REPO_LOCAL_DATA_DIR``.
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_MAIN_PY = _REPO / "local_ai_stack" / "__main__.py"
_OPS_PY = _REPO / "local_ai_stack" / "ops_commands.py"

_MOVED_DEFS = (
    "def command_doctor",
    "def command_audit_status",
    "def command_benchmark",
    "def command_swap_model",
    "def command_data_wipe",
)

_MOVED_NAMES = {
    "command_doctor",
    "command_audit_status",
    "command_benchmark",
    "command_swap_model",
    "command_data_wipe",
}

_PARKED_IN_MAIN = (
    "def command_build_optimized",
    "def command_logs",
    "def command_install_verify_logic_hook",
    "def _env_file_from_arg",
    "def _optional_example_file_from_arg",
    "def _ensure_scan_dev_dependencies",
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
    src = _OPS_PY.read_text(encoding="utf-8")
    for name in _import_names(src):
        assert name != "__main__", f"ops_commands imports {name!r}"
        assert name != "local_ai_stack.__main__", f"ops_commands imports {name!r}"
        assert not name.startswith("local_ai_stack.__main__"), f"ops_commands imports {name!r}"
    assert 'import_module("local_ai_stack.__main__")' not in src
    assert "import_module('local_ai_stack.__main__')" not in src
    from_main = _imported_from(src, "local_ai_stack.__main__")
    assert not from_main
    assert "ROOT" not in from_main
    assert "REPO_LOCAL_DATA_DIR" not in from_main


def test_main_reexports_same_objects_and_does_not_redefine() -> None:
    src = _MAIN_PY.read_text(encoding="utf-8")
    for name in _MOVED_DEFS:
        assert name not in src, f"duplicate ops wrapper left in __main__.py: {name}"
    defined = _module_level_func_names(src)
    assert not (_MOVED_NAMES & defined)

    from local_ai_stack import ops_commands
    from local_ai_stack import __main__ as stack_main

    assert stack_main.command_doctor is ops_commands.command_doctor
    assert stack_main.command_audit_status is ops_commands.command_audit_status
    assert stack_main.command_benchmark is ops_commands.command_benchmark
    assert stack_main.command_swap_model is ops_commands.command_swap_model
    assert stack_main.command_data_wipe is ops_commands.command_data_wipe


def test_imports_come_from_specified_homes() -> None:
    src = _OPS_PY.read_text(encoding="utf-8")
    from_cli = _imported_from(src, "local_ai_stack.cli_helpers")
    assert from_cli == {"_print"}
    from_env = _imported_from(src, "local_ai_stack.env_validation")
    assert "_parse_env_file" in from_env
    assert "_ensure_env_file" in from_env
    from_boot = _imported_from(src, "local_ai_stack.stack_bootstrap")
    assert "ensure_repo_local_data_dirs" in from_boot
    assert "ROOT" not in from_boot
    assert "REPO_LOCAL_DATA_DIR" not in from_boot
    assert "ROOT = Path(__file__).resolve().parents[1]" in src
    assert 'REPO_LOCAL_DATA_DIR = ROOT / ".local" / "data"' in src

    from local_ai_stack import cli_helpers
    from local_ai_stack import env_validation
    from local_ai_stack import ops_commands
    from local_ai_stack import stack_bootstrap

    assert ops_commands._print is cli_helpers._print
    assert ops_commands._parse_env_file is env_validation._parse_env_file
    assert ops_commands._ensure_env_file is env_validation._ensure_env_file
    assert ops_commands.ensure_repo_local_data_dirs is stack_bootstrap.ensure_repo_local_data_dirs


def test_repo_local_data_dir_matches_stack_bootstrap() -> None:
    from local_ai_stack import ops_commands
    from local_ai_stack import stack_bootstrap

    assert ops_commands.REPO_LOCAL_DATA_DIR.resolve() == stack_bootstrap.REPO_LOCAL_DATA_DIR.resolve()


def test_leftovers_stay_parked_in_main() -> None:
    main_src = _MAIN_PY.read_text(encoding="utf-8")
    ops_src = _OPS_PY.read_text(encoding="utf-8")
    for name in _PARKED_IN_MAIN:
        assert name in main_src, f"parked leftover missing from __main__.py: {name}"
        assert name not in ops_src, f"parked leftover leaked into ops_commands.py: {name}"


def test_cli_ops_entry_points_unchanged() -> None:
    parent = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert parent.returncode == 0
    assert "Cross-platform local AI stack runner" in parent.stdout
    assert "doctor" in parent.stdout
    assert "audit-status" in parent.stdout
    assert "benchmark" in parent.stdout
    assert "swap-model" in parent.stdout
    assert "data-wipe" in parent.stdout

    doctor = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "doctor", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert doctor.returncode == 0
    assert "--env-file" in doctor.stdout
    assert "--strict" in doctor.stdout
    assert "--fix" in doctor.stdout
    assert "--accept-prune" in doctor.stdout

    audit = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "audit-status", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert audit.returncode == 0
    assert "--env-file" in audit.stdout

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

    swap = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "swap-model", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert swap.returncode == 0
    assert "--model" in swap.stdout
    assert "--update-env" in swap.stdout
    assert "--vram-headroom" in swap.stdout

    wipe = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "data-wipe", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert wipe.returncode == 0
    assert "--yes" in wipe.stdout
    assert "--passes" in wipe.stdout
