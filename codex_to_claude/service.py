from __future__ import annotations
from collections.abc import Iterator

from .auth import CodexAuthReader
from .codex_client import CodexResponsesClient
from .config import ProxyConfig
from .token_usage import estimate_tokens
from .translators import AnthropicResponseBuilder, AnthropicToCodexTranslator


class ProxyService:
    def __init__(self, config: ProxyConfig) -> None:
        self._config = config
        self._auth_reader = CodexAuthReader(config.auth)
        self._codex_client = CodexResponsesClient(config.codex)
        self._request_translator = AnthropicToCodexTranslator(config)

    def stream(self, anthropic_payload: dict) -> Iterator[str]:
        translated_request = self._request_translator.translate(anthropic_payload)
        tokens = self._auth_reader.read()
        builder = AnthropicResponseBuilder(
            requested_model=anthropic_payload.get("model", ""),
            codex_model=translated_request.get("model", ""),
            config=self._config,
            input_tokens=self.count_tokens(anthropic_payload)["input_tokens"],
        )
        for upstream_event in self._codex_client.stream_response(translated_request, tokens):
            for emission in builder.apply_event(upstream_event.payload):
                yield emission

    def complete(self, anthropic_payload: dict) -> dict:
        translated_request = self._request_translator.translate(
            {**anthropic_payload, "stream": True}
        )
        tokens = self._auth_reader.read()
        builder = AnthropicResponseBuilder(
            requested_model=anthropic_payload.get("model", ""),
            codex_model=translated_request.get("model", ""),
            config=self._config,
            input_tokens=self.count_tokens(anthropic_payload)["input_tokens"],
        )
        for upstream_event in self._codex_client.stream_response(translated_request, tokens):
            builder.apply_event(upstream_event.payload)
        return builder.final_message()

    def count_tokens(self, anthropic_payload: dict) -> dict:
        payload = {key: value for key, value in anthropic_payload.items() if key != "stream"}
        return {"input_tokens": estimate_tokens(payload)}
