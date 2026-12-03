"""Extract-contract tests for :mod:`local_ai_stack.review_commands`.

Pins the pure move of review / ticket / resume helpers out of ``__main__``:
re-export identity, no leftover function bodies, no back-reference into
``__main__``, specified import homes, leftover CLI commands parked in
``__main__``, and unchanged CLI help for the moved entry points.
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_MAIN_PY = _REPO / "local_ai_stack" / "__main__.py"
_REVIEW_PY = _REPO / "local_ai_stack" / "review_commands.py"
_BENCH_PY = _REPO / "local_ai_stack" / "benchmark.py"

_MOVED_DEFS = (
    "def _load_grounded_review",
    "def _load_review_ticket_export",
    "def command_export_tickets",
    "def command_diff_preview",
    "def command_review_diff",
    "def command_resume",
)

_MOVED_NAMES = {
    "_load_grounded_review",
    "_load_review_ticket_export",
    "command_export_tickets",
    "command_diff_preview",
    "command_review_diff",
    "command_resume",
}

_PARKED_IN_MAIN = (
    "def command_build_optimized",
    "def command_logs",
    "def command_install_verify_logic_hook",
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
    src = _REVIEW_PY.read_text(encoding="utf-8")
    for name in _import_names(src):
        assert name != "__main__", f"review_commands imports {name!r}"
        assert name != "local_ai_stack.__main__", f"review_commands imports {name!r}"
        assert not name.startswith("local_ai_stack.__main__"), f"review_commands imports {name!r}"
    assert 'import_module("local_ai_stack.__main__")' not in src
    assert "import_module('local_ai_stack.__main__')" not in src
    from_main = _imported_from(src, "local_ai_stack.__main__")
    assert not from_main
    assert "OVERLAY_SOURCE" not in from_main
    assert "REVIEW_TICKET_EXPORT_SOURCE" not in from_main
    assert "ROOT" not in from_main


def test_main_reexports_same_objects_and_does_not_redefine() -> None:
    src = _MAIN_PY.read_text(encoding="utf-8")
    for name in _MOVED_DEFS:
        assert name not in src, f"duplicate review helper left in __main__.py: {name}"
    defined = _module_level_func_names(src)
    assert not (_MOVED_NAMES & defined)
    assert "OVERLAY_SOURCE = ROOT / \"overlays\" / \"agenticseek\" / \"sources\" / \"grounded_review.py\"" not in src
    assert (
        "REVIEW_TICKET_EXPORT_SOURCE = ROOT / \"overlays\" / \"agenticseek\" / \"sources\" / \"review_ticket_export.py\""
        not in src
    )

    from local_ai_stack import review_commands
    from local_ai_stack import __main__ as stack_main

    assert stack_main._load_grounded_review is review_commands._load_grounded_review
    assert stack_main._load_review_ticket_export is review_commands._load_review_ticket_export
    assert stack_main.command_export_tickets is review_commands.command_export_tickets
    assert stack_main.command_diff_preview is review_commands.command_diff_preview
    assert stack_main.command_review_diff is review_commands.command_review_diff
    assert stack_main.command_resume is review_commands.command_resume


def test_imports_come_from_specified_homes() -> None:
    src = _REVIEW_PY.read_text(encoding="utf-8")
    from_cli = _imported_from(src, "local_ai_stack.cli_helpers")
    assert "_print" in from_cli
    assert "_repo_path_from_arg" in from_cli
    from_env = _imported_from(src, "local_ai_stack.env_validation")
    assert "_parse_env_file" in from_env
    assert "_ensure_env_file" in from_env
    from_boot = _imported_from(src, "local_ai_stack.stack_bootstrap")
    assert from_boot == {"_merge_process_env"}
    assert "_ensure_env_file" not in from_boot
    assert "ROOT = Path(__file__).resolve().parents[1]" in src
    assert 'OVERLAY_SOURCE = ROOT / "overlays" / "agenticseek" / "sources" / "grounded_review.py"' in src
    assert (
        'REVIEW_TICKET_EXPORT_SOURCE = ROOT / "overlays" / "agenticseek" / "sources" / "review_ticket_export.py"'
        in src
    )

    from local_ai_stack import cli_helpers
    from local_ai_stack import env_validation
    from local_ai_stack import review_commands
    from local_ai_stack import stack_bootstrap

    assert review_commands._print is cli_helpers._print
    assert review_commands._repo_path_from_arg is cli_helpers._repo_path_from_arg
    assert review_commands._parse_env_file is env_validation._parse_env_file
    assert review_commands._ensure_env_file is env_validation._ensure_env_file
    assert review_commands._merge_process_env is stack_bootstrap._merge_process_env


def test_benchmark_imports_loader_from_review_commands() -> None:
    bench_src = _BENCH_PY.read_text(encoding="utf-8")
    assert "_load_grounded_review" in _imported_from(bench_src, "local_ai_stack.review_commands")
    from_main = _imported_from(bench_src, "local_ai_stack.__main__")
    assert "_load_grounded_review" not in from_main
    names = _import_names(bench_src)
    assert "local_ai_stack.__main__" not in names
    assert "__main__" not in names


def test_leftovers_stay_parked_in_main() -> None:
    main_src = _MAIN_PY.read_text(encoding="utf-8")
    review_src = _REVIEW_PY.read_text(encoding="utf-8")
    for name in _PARKED_IN_MAIN:
        assert name in main_src, f"parked leftover missing from __main__.py: {name}"
        assert name not in review_src, f"parked leftover leaked into review_commands.py: {name}"


def test_cli_review_entry_points_unchanged() -> None:
    parent = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert parent.returncode == 0
    assert "Cross-platform local AI stack runner" in parent.stdout
    assert "review-diff" in parent.stdout
    assert "diff-preview" in parent.stdout
    assert "export-tickets" in parent.stdout
    assert "resume" in parent.stdout

    preview = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "diff-preview", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert preview.returncode == 0
    assert "--repo" in preview.stdout
    assert "--base" in preview.stdout
    assert "--head" in preview.stdout

    review = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "review-diff", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert review.returncode == 0
    assert "--env-file" in review.stdout
    assert "--export-tickets" in review.stdout

    export = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "export-tickets", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert export.returncode == 0
    assert "--review-file" in export.stdout
    assert "--output" in export.stdout

    resume = subprocess.run(
        [sys.executable, "-m", "local_ai_stack", "resume", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert resume.returncode == 0
    assert "--workspace" in resume.stdout
    assert "--claude" in resume.stdout
    assert "--print-json" in resume.stdout
