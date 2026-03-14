from __future__ import annotations

import unittest

from codex_to_claude.auth import CodexAuthTokens
from codex_to_claude.codex_client import CodexResponsesClient
from codex_to_claude.config import CodexConfig
from codex_to_claude.errors import ProxyError


class _FakeResponse:
    def __init__(self, *, status_code: int, headers: dict[str, str], lines: list[str], text: str = ""):
        self.status_code = status_code
        self.headers = headers
        self._lines = lines
        self.text = text
        self.closed = False

    def iter_lines(self, decode_unicode: bool = True):
        for line in self._lines:
            yield line

    def close(self) -> None:
        self.closed = True


class _FakeSession:
    def __init__(self, response: _FakeResponse):
        self._response = response

    def post(self, *args, **kwargs):  # noqa: ANN002, ANN003
        return self._response


class CodexClientTests(unittest.TestCase):
    def test_accepts_sse_without_content_type_header(self) -> None:
        response = _FakeResponse(
            status_code=200,
            headers={},
            lines=[
                "event: response.created",
                'data: {"type":"response.created","response":{"id":"resp_1"}}',
                "",
            ],
        )
        client = CodexResponsesClient(CodexConfig())
        client._session = _FakeSession(response)  # type: ignore[assignment]

        events = list(
            client.stream_response({}, CodexAuthTokens(access_token="token", account_id="acct"))
        )

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event, "response.created")
        self.assertEqual(events[0].payload["type"], "response.created")

    def test_rejects_non_sse_without_content_type_header(self) -> None:
        response = _FakeResponse(
            status_code=200,
            headers={},
            lines=['{"ok":false}'],
            text='{"ok":false}',
        )
        client = CodexResponsesClient(CodexConfig())
        client._session = _FakeSession(response)  # type: ignore[assignment]

        with self.assertRaises(ProxyError) as context:
            list(client.stream_response({}, CodexAuthTokens(access_token="token", account_id="acct")))

        self.assertEqual(context.exception.status_code, 502)
        self.assertIn("did not return SSE", context.exception.message)


if __name__ == "__main__":
    unittest.main()
