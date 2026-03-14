from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_MODEL_MAP = {
    "claude-opus-4-6": "gpt-5",
    "claude-opus-4-5": "gpt-5",
    "claude-sonnet-4-6": "gpt-5",
    "claude-sonnet-4-5": "gpt-5",
    "claude-haiku-4-5-20251001": "gpt-5-mini",
}


def _expand_path(raw: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(raw))).resolve()


def _merge_dict(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_dict(merged[key], value)
            continue
        merged[key] = value
    return merged


@dataclass(frozen=True)
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8787
    debug: bool = False


@dataclass(frozen=True)
class AuthConfig:
    codex_home: Path = field(
        default_factory=lambda: _expand_path(os.environ.get("CODEX_HOME", "~/.codex"))
    )
    auth_file: Path | None = None

    @property
    def resolved_auth_file(self) -> Path:
        return self.auth_file or self.codex_home / "auth.json"


@dataclass(frozen=True)
class CodexConfig:
    base_url: str = "https://chatgpt.com/backend-api/codex"
    timeout_seconds: int = 600
    connect_timeout_seconds: int = 20
    model: str = "gpt-5"
    reasoning_effort: str = "auto"
    reasoning_summary: str = "detailed"
    include_reasoning: bool = True
    originator: str = "claudex"


@dataclass(frozen=True)
class ClaudeConfig:
    dummy_api_key: str = "codex-proxy"
    model_map: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_MODEL_MAP))

    def resolve_codex_model(self, requested_model: str) -> str:
        return self.model_map.get(requested_model, requested_model)


@dataclass(frozen=True)
class ProxyConfig:
    server: ServerConfig = field(default_factory=ServerConfig)
    auth: AuthConfig = field(default_factory=AuthConfig)
    codex: CodexConfig = field(default_factory=CodexConfig)
    claude: ClaudeConfig = field(default_factory=ClaudeConfig)
    config_path: Path | None = None


def _default_config_dict() -> dict[str, Any]:
    return {
        "server": {
            "host": ServerConfig.host,
            "port": ServerConfig.port,
            "debug": ServerConfig.debug,
        },
        "auth": {
            "codex_home": os.environ.get("CODEX_HOME", "~/.codex"),
            "auth_file": None,
        },
        "codex": {
            "base_url": CodexConfig.base_url,
            "timeout_seconds": CodexConfig.timeout_seconds,
            "connect_timeout_seconds": CodexConfig.connect_timeout_seconds,
            "model": CodexConfig.model,
            "reasoning_effort": CodexConfig.reasoning_effort,
            "reasoning_summary": CodexConfig.reasoning_summary,
            "include_reasoning": CodexConfig.include_reasoning,
            "originator": CodexConfig.originator,
        },
        "claude": {
            "dummy_api_key": ClaudeConfig.dummy_api_key,
            "model_map": dict(DEFAULT_MODEL_MAP),
        },
    }


def _load_file_config(config_path: Path) -> dict[str, Any]:
    if not config_path.exists():
        return {}
    return json.loads(config_path.read_text(encoding="utf-8"))


def load_config(config_path: str | None = None) -> ProxyConfig:
    env_config_path = os.environ.get("CTC_CONFIG")
    raw_path = config_path or env_config_path
    resolved_path = _expand_path(raw_path) if raw_path else None

    merged = _default_config_dict()
    if resolved_path is not None:
        merged = _merge_dict(merged, _load_file_config(resolved_path))

    server = ServerConfig(
        host=os.environ.get("CTC_PROXY_HOST", merged["server"]["host"]),
        port=int(os.environ.get("CTC_PROXY_PORT", merged["server"]["port"])),
        debug=str(os.environ.get("CTC_PROXY_DEBUG", merged["server"]["debug"])).lower()
        == "true",
    )
    auth = AuthConfig(
        codex_home=_expand_path(str(merged["auth"]["codex_home"])),
        auth_file=(
            _expand_path(merged["auth"]["auth_file"])
            if merged["auth"].get("auth_file")
            else None
        ),
    )
    codex = CodexConfig(
        base_url=os.environ.get("CTC_CODEX_BASE_URL", merged["codex"]["base_url"]).rstrip("/"),
        timeout_seconds=int(
            os.environ.get("CTC_CODEX_TIMEOUT_SECONDS", merged["codex"]["timeout_seconds"])
        ),
        connect_timeout_seconds=int(
            os.environ.get(
                "CTC_CODEX_CONNECT_TIMEOUT_SECONDS",
                merged["codex"]["connect_timeout_seconds"],
            )
        ),
        model=os.environ.get("CTC_CODEX_MODEL", merged["codex"]["model"]),
        reasoning_effort=os.environ.get(
            "CTC_CODEX_REASONING_EFFORT",
            merged["codex"].get("reasoning_effort", CodexConfig.reasoning_effort),
        ),
        reasoning_summary=os.environ.get(
            "CTC_CODEX_REASONING_SUMMARY",
            merged["codex"].get("reasoning_summary", CodexConfig.reasoning_summary),
        ),
        include_reasoning=str(
            os.environ.get(
                "CTC_CODEX_INCLUDE_REASONING", merged["codex"]["include_reasoning"]
            )
        ).lower()
        == "true",
        originator=os.environ.get("CTC_CODEX_ORIGINATOR", merged["codex"]["originator"]),
    )
    claude_model_map = dict(merged["claude"]["model_map"])
    if raw_model_map := os.environ.get("CTC_MODEL_MAP_JSON"):
        claude_model_map = json.loads(raw_model_map)
    claude = ClaudeConfig(
        dummy_api_key=os.environ.get("CTC_DUMMY_API_KEY", merged["claude"]["dummy_api_key"]),
        model_map=claude_model_map,
    )
    return ProxyConfig(
        server=server,
        auth=auth,
        codex=codex,
        claude=claude,
        config_path=resolved_path,
    )
