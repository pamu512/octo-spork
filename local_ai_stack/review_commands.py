"""Review, ticket-export, and resume CLI commands for the local AI stack.

Pure move from ``__main__`` (after #16 cli_helpers): function bodies are
byte-identical to their previous definitions in ``__main__``, which re-exports
them for backward compatibility.

This module does not import ``local_ai_stack.__main__`` (even lazily).
``OVERLAY_SOURCE`` and ``REVIEW_TICKET_EXPORT_SOURCE`` are defined here; they
are not imported from ``__main__``.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

from local_ai_stack.cli_helpers import _print, _repo_path_from_arg
from local_ai_stack.env_validation import _ensure_env_file, _parse_env_file
from local_ai_stack.stack_bootstrap import _merge_process_env


ROOT = Path(__file__).resolve().parents[1]
OVERLAY_SOURCE = ROOT / "overlays" / "agenticseek" / "sources" / "grounded_review.py"
REVIEW_TICKET_EXPORT_SOURCE = ROOT / "overlays" / "agenticseek" / "sources" / "review_ticket_export.py"


def _load_grounded_review():
    spec = importlib.util.spec_from_file_location("grounded_review", OVERLAY_SOURCE)
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load grounded_review module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_review_ticket_export():
    spec = importlib.util.spec_from_file_location("review_ticket_export", REVIEW_TICKET_EXPORT_SOURCE)
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load review_ticket_export module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def command_export_tickets(review_file: str | None, snapshot_json: str | None, output: str, query: str) -> None:
    rte = _load_review_ticket_export()
    if review_file:
        md = Path(review_file).expanduser().resolve().read_text(encoding="utf-8")
    else:
        md = sys.stdin.read()
        if not md.strip():
            raise RuntimeError("Provide --review-file or pipe review markdown on stdin.")
    snap = None
    if snapshot_json:
        snap = rte.load_snapshot_from_json(Path(snapshot_json).expanduser().resolve())
    out = Path(output).expanduser().resolve()
    rte.export_review_tickets_json(md, snap, out, query=query or None)
    _print(f"Wrote ticket export: {out}")


def command_diff_preview(repo: str, base: str, head: str, query: str) -> None:
    gr = _load_grounded_review()
    repo_path = _repo_path_from_arg(repo)
    snapshot = gr.fetch_local_diff_snapshot(repo_path, query, base, head)
    if snapshot is None:
        raise RuntimeError(
            "Could not build a diff snapshot. Use a git checkout where base and head resolve."
        )
    _print(gr.format_diff_preview_markdown(snapshot, base, head))


def command_review_diff(
    env_file: Path,
    repo: str,
    base: str,
    head: str,
    query: str,
    export_tickets: Path | None,
) -> None:
    _ensure_env_file(env_file)
    env_values = _parse_env_file(env_file)
    ollama_url = (env_values.get("OLLAMA_LOCAL_URL") or env_values.get("OLLAMA_BASE_URL") or "").strip()
    if not ollama_url:
        ollama_url = "http://127.0.0.1:11434"
    ollama_url = ollama_url.rstrip("/")
    model = env_values.get("OLLAMA_MODEL", "qwen2.5:14b").strip() or "qwen2.5:14b"

    gr = _load_grounded_review()
    repo_path = _repo_path_from_arg(repo)
    result = gr.grounded_local_diff_review(query, model, ollama_url, repo_path, base, head)
    if not result.get("success"):
        raise RuntimeError(str(result.get("answer", "Grounded diff review failed")))
    _print(str(result.get("answer", "")))
    if export_tickets is not None:
        rte = _load_review_ticket_export()
        out = export_tickets.expanduser().resolve()
        snap = result.get("snapshot")
        rte.export_review_tickets_json(
            str(result.get("answer", "")),
            snap if isinstance(snap, dict) else None,
            out,
            query=query,
        )
        _print(f"\nExported High-severity ticket stubs (JSON) to: {out}")


def command_resume(
    env_file: Path,
    workspace: Path,
    *,
    claude: bool,
    agent_cmd: list[str],
    print_json: bool,
) -> int:
    """Pull latest LangGraph snapshot from Redis (or delegate to Claude session resume)."""
    _ensure_env_file(env_file)
    env_values = _parse_env_file(env_file)
    merged = _merge_process_env(env_values)

    if claude:
        os.environ.clear()
        os.environ.update(merged)
        from claude_bridge.octo_cli import cmd_resume

        forward = ["--workspace", str(workspace.expanduser().resolve()), *agent_cmd]
        return cmd_resume(forward)

    src = ROOT / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
    from agent_guard.session_store import SessionStore

    redis_url = (env_values.get("REDIS_URL") or "").strip() or None
    store = SessionStore(redis_url=redis_url)
    snap = store.get_latest_snapshot()
    if not snap:
        _print(
            "No LangGraph session snapshot in Redis.\n"
            "Run your agent with SessionStore.start_periodic_save(300, get_state) "
            "(see agent_guard.session_store), ensure REDIS_URL matches the local Redis container, "
            "and that periodic saves have completed at least once."
        )
        return 1

    tid = str(snap.get("thread_id") or "")
    vals = snap.get("values")
    if print_json:
        _print(json.dumps(snap, indent=2, default=str))

    ws = workspace.expanduser().resolve()
    out_dir = ws / ".local" / "octo_session"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "langgraph_resume.json"
    out_path.write_text(json.dumps(snap, indent=2, default=str), encoding="utf-8")
    tid_disp = tid if len(tid) <= 48 else tid[:45] + "…"
    _print(f"Loaded snapshot thread_id={tid_disp}")
    _print(f"Wrote {out_path}")

    child_env = merged.copy()
    child_env["OCTO_LANGGRAPH_THREAD_ID"] = tid
    child_env["OCTO_LANGGRAPH_RESUME_JSON"] = str(out_path)
    child_env["OCTO_LANGGRAPH_VALUES_JSON"] = json.dumps(
        vals if isinstance(vals, dict) else {},
        default=str,
    )

    if agent_cmd:
        try:
            proc = subprocess.run(agent_cmd, env=child_env, cwd=str(ws))
            return int(proc.returncode or 0)
        except FileNotFoundError as exc:
            _print(f"Error: {exc}")
            return 127

    _print(
        "\nOptional env for a custom runner (large payloads — prefer reading the JSON file):\n"
        f"  export OCTO_LANGGRAPH_RESUME_JSON={shlex.quote(str(out_path))}\n"
        f"  export OCTO_LANGGRAPH_THREAD_ID={shlex.quote(tid)}"
    )
    return 0
