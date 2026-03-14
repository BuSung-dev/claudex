from __future__ import annotations

import shutil
import unittest
import uuid
from pathlib import Path

from codex_to_claude.worktree_hooks import create_worktree, remove_worktree


class WorktreeHookTests(unittest.TestCase):
    def test_create_and_remove_worktree_for_non_git_project(self) -> None:
        workspace_root = Path.cwd() / ".tmp-test-worktree-hooks"
        source_dir = workspace_root / f"source-{uuid.uuid4().hex[:8]}"
        temp_root = workspace_root / "generated"
        shutil.rmtree(source_dir, ignore_errors=True)
        workspace_root.mkdir(exist_ok=True)

        try:
            source_dir.mkdir(parents=True)
            (source_dir / "src").mkdir()
            (source_dir / "src" / "app.ts").write_text("export const ok = true;\n", encoding="utf-8")
            (source_dir / "__pycache__").mkdir()
            (source_dir / "__pycache__" / "ignored.pyc").write_text("x", encoding="utf-8")

            hook_payload = {"cwd": str(source_dir)}
            worktree_path = create_worktree(hook_payload, temp_root=temp_root)

            self.assertTrue((worktree_path / "src" / "app.ts").exists())
            self.assertFalse((worktree_path / "__pycache__").exists())

            removed = remove_worktree(
                {"worktree_path": str(worktree_path)},
                temp_root=temp_root,
            )

            self.assertTrue(removed)
            self.assertFalse(worktree_path.exists())
        finally:
            shutil.rmtree(source_dir, ignore_errors=True)
            shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
