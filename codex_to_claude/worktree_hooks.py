from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any


_MARKER_FILE = ".ctc-worktree.json"
_IGNORED_DIRECTORIES = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    ".next",
    ".nuxt",
    ".turbo",
    ".cache",
    ".pytest_cache",
    ".mypy_cache",
    ".tmp-test-worktrees",
    "__pycache__",
    "build",
    "coverage",
    "dist",
    "node_modules",
    "tmp",
}


def load_hook_payload() -> dict[str, Any]:
    raw = sys.stdin.read().strip()
    if not raw:
        return {}
    return json.loads(raw)


def resolve_source_dir(payload: dict[str, Any]) -> Path:
    raw_cwd = payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    return Path(raw_cwd).resolve()


def resolve_temp_root(temp_root: Path | None = None) -> Path:
    if temp_root is not None:
        root = temp_root
    else:
        root = Path(tempfile.gettempdir()) / "claudex-worktrees"
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def create_worktree(payload: dict[str, Any], temp_root: Path | None = None) -> Path:
    source_dir = resolve_source_dir(payload)
    workspace_root = resolve_temp_root(temp_root)
    target_dir = workspace_root / f"{source_dir.name}-{uuid.uuid4().hex[:12]}"

    shutil.copytree(
        source_dir,
        target_dir,
        ignore=_ignore_copy_entries,
        dirs_exist_ok=False,
    )
    _write_marker(target_dir, source_dir)
    return target_dir


def remove_worktree(payload: dict[str, Any], temp_root: Path | None = None) -> bool:
    workspace_root = resolve_temp_root(temp_root)
    raw_worktree_path = payload.get("worktree_path")
    if not isinstance(raw_worktree_path, str) or not raw_worktree_path:
        return False

    target_dir = Path(raw_worktree_path).resolve()
    if not _is_safe_worktree_path(target_dir, workspace_root):
        return False
    if not target_dir.exists():
        return False
    if not (target_dir / _MARKER_FILE).exists():
        return False

    shutil.rmtree(target_dir, ignore_errors=False)
    return True


def _ignore_copy_entries(directory: str, names: list[str]) -> set[str]:
    ignored: set[str] = set()
    for name in names:
        if name in _IGNORED_DIRECTORIES or name.startswith(".tmp-"):
            ignored.add(name)
    return ignored


def _write_marker(target_dir: Path, source_dir: Path) -> None:
    (target_dir / _MARKER_FILE).write_text(
        json.dumps(
            {
                "source_dir": str(source_dir),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _is_safe_worktree_path(target_dir: Path, workspace_root: Path) -> bool:
    try:
        target_dir.relative_to(workspace_root)
    except ValueError:
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("create", "remove"))
    args = parser.parse_args(argv)

    payload = load_hook_payload()
    if args.action == "create":
        worktree_path = create_worktree(payload)
        sys.stdout.write(str(worktree_path))
        return 0

    remove_worktree(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
