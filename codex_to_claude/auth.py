from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from pathlib import Path

from .config import AuthConfig


@dataclass(frozen=True)
class CodexAuthTokens:
    access_token: str
    account_id: str


class AuthError(RuntimeError):
    pass


def _base64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(f"{data}{padding}")


def _extract_account_id_from_id_token(id_token: str) -> str | None:
    parts = id_token.split(".")
    if len(parts) != 3:
        return None
    payload = json.loads(_base64url_decode(parts[1]).decode("utf-8"))
    auth_claims = payload.get("https://api.openai.com/auth") or {}
    return auth_claims.get("chatgpt_account_id")


class CodexAuthReader:
    def __init__(self, config: AuthConfig) -> None:
        self._config = config

    @property
    def auth_file(self) -> Path:
        return self._config.resolved_auth_file

    def read(self) -> CodexAuthTokens:
        auth_file = self.auth_file
        if not auth_file.exists():
            raise AuthError(
                f"Codex auth file not found: {auth_file}. Run `codex login` on this machine first."
            )

        raw = json.loads(auth_file.read_text(encoding="utf-8"))
        tokens = raw.get("tokens")
        if not isinstance(tokens, dict):
            raise AuthError(
                f"`{auth_file}` does not contain OAuth tokens. API key auth cannot proxy Codex ChatGPT mode."
            )

        access_token = tokens.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise AuthError(f"`{auth_file}` is missing `tokens.access_token`.")

        account_id = tokens.get("account_id")
        if not isinstance(account_id, str) or not account_id:
            id_token = tokens.get("id_token")
            if isinstance(id_token, str) and id_token:
                account_id = _extract_account_id_from_id_token(id_token)

        if not isinstance(account_id, str) or not account_id:
            raise AuthError(
                f"`{auth_file}` is missing `tokens.account_id`, and no account claim was found in `tokens.id_token`."
            )

        return CodexAuthTokens(access_token=access_token, account_id=account_id)
