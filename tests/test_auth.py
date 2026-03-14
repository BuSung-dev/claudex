from __future__ import annotations

import json
import shutil
import unittest
import uuid
from pathlib import Path

from codex_to_claude.auth import CodexAuthReader
from codex_to_claude.config import AuthConfig


class AuthReaderTests(unittest.TestCase):
    def test_reads_access_token_and_account_id(self) -> None:
        workspace_root = Path.cwd() / ".tmp-test-auth"
        temp_dir = workspace_root / f"auth-{uuid.uuid4().hex[:8]}"
        workspace_root.mkdir(exist_ok=True)
        temp_dir.mkdir(parents=True)
        try:
            auth_path = temp_dir / "auth.json"
            auth_path.write_text(
                json.dumps(
                    {
                        "tokens": {
                            "id_token": "a.b.c",
                            "access_token": "token-123",
                            "refresh_token": "refresh-123",
                            "account_id": "account-123",
                        }
                    }
                ),
                encoding="utf-8",
            )
            reader = CodexAuthReader(
                AuthConfig(codex_home=temp_dir, auth_file=auth_path)
            )
            tokens = reader.read()
            self.assertEqual(tokens.access_token, "token-123")
            self.assertEqual(tokens.account_id, "account-123")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
