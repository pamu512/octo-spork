"""Ops CLI commands for the local AI stack.

Pure move from ``__main__`` (after #17 review_commands): function bodies are
byte-identical to their previous definitions in ``__main__``, which re-exports
them for backward compatibility.

This module does not import ``local_ai_stack.__main__`` (even lazily).
``ROOT`` and ``REPO_LOCAL_DATA_DIR`` are defined here; they are not imported
from ``__main__``.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from local_ai_stack.cli_helpers import _print
from local_ai_stack.env_validation import _ensure_env_file, _parse_env_file
from local_ai_stack.stack_bootstrap import ensure_repo_local_data_dirs


ROOT = Path(__file__).resolve().parents[1]
REPO_LOCAL_DATA_DIR = ROOT / ".local" / "data"


def command_doctor(
    env_file: Path,
    repo: str,
    *,
    strict: bool,
    fix: bool = False,
    accept_prune: bool = False,
) -> int:
    """Print the developer environment checklist (CPU/GPU, Docker, disk, tools, stack, Claude Code)."""
    if fix:
        from local_ai_stack.doctor_fix import run_stability_fix

        repo_root = Path(repo).expanduser()
        if not repo_root.is_absolute():
            repo_root = Path.cwd() / repo_root
        return run_stability_fix(repo_root.resolve(), env_file, accept_prune=accept_prune)

    from local_ai_stack.doctor import format_doctor_report, run_doctor

    repo_root = Path(repo).expanduser()
    if not repo_root.is_absolute():
        repo_root = Path.cwd() / repo_root
    repo_root = repo_root.resolve()
    items = run_doctor(env_file=env_file, repo_root=repo_root)
    _print(format_doctor_report(items))
    if strict and any(it.status == "red" for it in items):
        return 1
    return 0


def command_audit_status() -> int:
    """Print :func:`observability.audit_status.audit_status_payload` as JSON."""

    src = ROOT / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
    from observability.audit_status import audit_status_payload

    _print(json.dumps(audit_status_payload(), indent=2, default=str))
    return 0


def command_benchmark(
    env_file: Path,
    *,
    git_url: str,
    work_parent: Path,
    clone_depth: int,
    output_csv: Path,
    model: str | None,
    ollama_url: str | None,
    base: str | None,
    head: str | None,
    skip_clone: bool,
    repo_dir: Path | None,
    show_review: bool,
) -> int:
    """Clone Spoon-Knife (unless skipped), run grounded diff review, append metrics to performance.csv."""
    _ensure_env_file(env_file)
    from local_ai_stack.benchmark import run_benchmark

    return run_benchmark(
        env_file=env_file,
        git_url=git_url,
        work_parent=work_parent,
        clone_depth=clone_depth,
        output_csv=output_csv,
        model_override=model,
        ollama_url_override=ollama_url,
        base_ref=base,
        head_ref=head,
        skip_clone=skip_clone,
        repo_dir=repo_dir,
        show_review=show_review,
    )


def command_swap_model(
    env_file: Path,
    model: str,
    *,
    update_env: bool,
    skip_registry: bool,
    ignore_vram: bool,
    vram_headroom: float,
) -> None:
    """Pull a model through Ollama's HTTP API; optionally set ``OLLAMA_MODEL`` in the env file."""
    from local_ai_stack.ollama_swap import run_swap

    try:
        env_values = _parse_env_file(env_file)
    except (OSError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"Could not read env file {env_file}: {exc}") from exc
    base = str(env_values.get("OLLAMA_LOCAL_URL", "http://127.0.0.1:11434")).strip().rstrip("/")
    run_swap(
        model,
        ollama_base_url=base,
        env_file=env_file if update_env else None,
        update_env=update_env,
        skip_registry=skip_registry,
        ignore_vram=ignore_vram,
        vram_headroom=vram_headroom,
    )


def command_data_wipe(*, assume_yes: bool, passes: int) -> None:
    """Overwrite bind-mounted database files under ``.local/data`` then delete them."""
    from local_ai_stack.data_wipe import wipe_directory_tree

    target = REPO_LOCAL_DATA_DIR.resolve()
    if not assume_yes:
        _print(
            "Stop the stack first so Docker releases file locks "
            "(e.g. `python -m local_ai_stack down --env-file deploy/local-ai/.env.local`)."
        )
        _print(f"This will overwrite then delete all files under:\n  {target}")
        _print("Type exactly YES to continue:")
        line = sys.stdin.readline()
        if (line or "").strip() != "YES":
            raise RuntimeError("data-wipe aborted (confirmation did not match YES).")
    if not target.exists():
        _print(f"No data directory at {target}; creating empty layout.")
        ensure_repo_local_data_dirs()
        return
    wipe_directory_tree(target, passes=max(1, passes))
    ensure_repo_local_data_dirs()
    _print(f"Wiped data and recreated empty directories under {target}")
