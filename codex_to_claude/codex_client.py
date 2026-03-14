from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from itertools import chain
from typing import Iterator

import requests

from .auth import CodexAuthTokens
from .config import CodexConfig
from .errors import ProxyError
from .sse import iter_sse_events


@dataclass(frozen=True)
class UpstreamEvent:
    event: str
    payload: dict


def _join_url(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


def _classify_error(status_code: int, body: str) -> ProxyError:
    anthropic_type = "api_error"
    if status_code == 400:
        anthropic_type = "invalid_request_error"
    elif status_code == 401:
        anthropic_type = "authentication_error"
    elif status_code == 429:
        anthropic_type = "rate_limit_error"
    elif status_code in {502, 503, 504}:
        anthropic_type = "overloaded_error"

    message = body
    try:
        parsed = json.loads(body)
        message = (
            parsed.get("error", {}).get("message")
            or parsed.get("response", {}).get("error", {}).get("message")
            or body
        )
    except json.JSONDecodeError:
        pass
    return ProxyError(message=message, status_code=status_code, anthropic_type=anthropic_type)


def _looks_like_sse_line(line: str | bytes | None) -> bool:
    if line is None:
        return False
    decoded = line.decode("utf-8") if isinstance(line, bytes) else line
    stripped = decoded.lstrip()
    return stripped.startswith("event:") or stripped.startswith("data:") or stripped.startswith(":")


class CodexResponsesClient:
    def __init__(self, config: CodexConfig) -> None:
        self._config = config
        self._session = requests.Session()

    def _headers(self, tokens: CodexAuthTokens) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {tokens.access_token}",
            "ChatGPT-Account-ID": tokens.account_id,
            "Accept": "text/event-stream",
            "Content-Type": "application/json",
            "originator": self._config.originator,
            "session_id": str(uuid.uuid4()),
        }

    def stream_response(
        self, payload: dict, tokens: CodexAuthTokens
    ) -> Iterator[UpstreamEvent]:
        url = _join_url(self._config.base_url, "responses")
        timeout = (
            self._config.connect_timeout_seconds,
            self._config.timeout_seconds,
        )
        response = self._session.post(
            url,
            headers=self._headers(tokens),
            json=payload,
            timeout=timeout,
            stream=True,
        )
        if response.status_code >= 400:
            body = response.text
            response.close()
            raise _classify_error(response.status_code, body)

        content_type = response.headers.get("content-type", "")
        lines = response.iter_lines(decode_unicode=True)
        first_line = next(lines, None)
        if "text/event-stream" not in content_type and not _looks_like_sse_line(first_line):
            remaining_preview: list[str] = []
            if first_line is not None:
                remaining_preview.append(
                    first_line.decode("utf-8") if isinstance(first_line, bytes) else first_line
                )
            for raw_line in lines:
                if raw_line is None:
                    continue
                line = raw_line.decode("utf-8") if isinstance(raw_line, bytes) else raw_line
                remaining_preview.append(line)
                if len("\n".join(remaining_preview)) >= 4000:
                    break
            response.close()
            raise ProxyError(
                message=(
                    "Codex upstream did not return SSE. "
                    f"content-type={content_type or 'missing'} body={chr(10).join(remaining_preview)[:4000]}"
                ),
                status_code=502,
            )

        try:
            for event in iter_sse_events(chain([first_line], lines)):
                yield UpstreamEvent(event=event.event, payload=event.json())
        except requests.RequestException as exc:
            raise ProxyError(str(exc), status_code=502) from exc
        finally:
            response.close()
