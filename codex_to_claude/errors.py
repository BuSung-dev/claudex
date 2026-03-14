from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProxyError(Exception):
    message: str
    status_code: int = 500
    anthropic_type: str = "api_error"

    def to_anthropic_error(self) -> dict:
        return {
            "type": "error",
            "error": {
                "type": self.anthropic_type,
                "message": self.message,
            },
        }
