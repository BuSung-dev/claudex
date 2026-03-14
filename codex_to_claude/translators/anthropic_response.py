from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any

from ..config import ProxyConfig
from ..sse import encode_sse
from ..token_usage import estimate_content_tokens

_SYNTHETIC_THINKING_DELTA = "    "
_SPARK_THINKING_PLACEHOLDER = "Thinking super fast..."


@dataclass
class _TextBlockState:
    index: int
    saw_delta: bool = False


@dataclass
class _ThinkingBlockState:
    index: int
    saw_delta: bool = False
    primed_for_ui: bool = False


class AnthropicResponseBuilder:
    def __init__(
        self,
        requested_model: str,
        codex_model: str,
        config: ProxyConfig,
        input_tokens: int = 0,
    ) -> None:
        self._requested_model = requested_model
        self._codex_model = codex_model
        self._config = config
        self._message_id = f"msg_{uuid.uuid4().hex}"
        self._started = False
        self._text_state: _TextBlockState | None = None
        self._thinking_state: _ThinkingBlockState | None = None
        self._content: list[dict[str, Any]] = []
        self._stop_reason = "end_turn"
        self._usage = {
            "input_tokens": input_tokens,
            "output_tokens": 0,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        }
        self._last_emitted_output_tokens = 0

    def apply_event(self, event: dict[str, Any]) -> list[str]:
        event_type = event.get("type")
        emissions: list[str] = []

        if event_type == "response.created":
            response_id = event.get("response", {}).get("id")
            if isinstance(response_id, str) and response_id:
                self._message_id = response_id
            emissions.extend(self._ensure_started())
            return emissions

        emissions.extend(self._ensure_started())

        if event_type == "response.output_item.added":
            item = event.get("item") or {}
            if item.get("type") == "message" and item.get("role") == "assistant":
                emissions.extend(self._ensure_text_block())
            elif item.get("type") == "reasoning":
                emissions.extend(self._ensure_thinking_block())
                emissions.extend(self._prime_thinking_block_for_ui())
            return emissions

        if event_type == "response.output_text.delta":
            delta = event.get("delta")
            if isinstance(delta, str) and delta:
                emissions.extend(self._append_text_delta(delta))
            return emissions

        if event_type == "response.output_text.done":
            text = event.get("text")
            if isinstance(text, str) and text and (
                self._text_state is None or not self._text_state.saw_delta
            ):
                emissions.extend(self._append_text_delta(text))
            return emissions

        if event_type == "response.reasoning_summary_part.added":
            emissions.extend(self._ensure_thinking_block())
            emissions.extend(self._prime_thinking_block_for_ui())
            return emissions

        if event_type == "response.reasoning_summary_text.delta":
            delta = event.get("delta")
            if isinstance(delta, str) and delta:
                emissions.extend(self._append_thinking_delta(delta))
            return emissions

        if event_type == "response.reasoning_summary_text.done":
            text = event.get("text")
            if isinstance(text, str) and text and (
                self._thinking_state is None or not self._thinking_state.saw_delta
            ):
                emissions.extend(self._append_thinking_delta(text))
            return emissions

        if event_type == "response.output_item.done":
            item = event.get("item") or {}
            item_type = item.get("type")
            if item_type == "message" and item.get("role") == "assistant":
                emissions.extend(self._finish_message_item(self._extract_message_text(item)))
                return emissions
            if item_type == "reasoning":
                emissions.extend(self._finish_reasoning_item(item))
                return emissions
            if item_type == "function_call":
                emissions.extend(self._emit_tool_use(item))
                return emissions
            if item_type == "custom_tool_call":
                synthetic = {
                    "call_id": item.get("call_id"),
                    "name": item.get("name"),
                    "arguments": json.dumps({"input": item.get("input", "")}, ensure_ascii=False),
                }
                emissions.extend(self._emit_tool_use(synthetic))
                return emissions
            return emissions

        if event_type == "response.completed":
            usage = event.get("response", {}).get("usage") or {}
            if isinstance(usage.get("input_tokens"), int):
                self._usage["input_tokens"] = usage["input_tokens"]
            cached_tokens = (usage.get("input_tokens_details") or {}).get("cached_tokens")
            if isinstance(cached_tokens, int):
                self._usage["cache_read_input_tokens"] = cached_tokens
            if isinstance(usage.get("output_tokens"), int):
                self._usage["output_tokens"] = usage["output_tokens"]
            self._last_emitted_output_tokens = self._usage["output_tokens"]
            emissions.extend(self._finish_open_thinking_block())
            emissions.extend(self._finish_open_text_block())
            emissions.append(
                encode_sse(
                    "message_delta",
                    {
                        "type": "message_delta",
                        "delta": {
                            "stop_reason": self._stop_reason,
                            "stop_sequence": None,
                        },
                        "usage": self._streaming_usage_payload(),
                    },
                )
            )
            emissions.append(encode_sse("message_stop", {"type": "message_stop"}))
            return emissions

        if event_type == "response.failed":
            error = event.get("response", {}).get("error") or {}
            emissions.append(
                encode_sse(
                    "error",
                    {
                        "type": "error",
                        "error": {
                            "type": "api_error",
                            "message": error.get("message", "Codex upstream failed."),
                        },
                    },
                )
            )
        return emissions

    def final_message(self) -> dict[str, Any]:
        sanitized_content = self._sanitized_content()
        return {
            "id": self._message_id,
            "type": "message",
            "role": "assistant",
            "model": self._requested_model,
            "content": sanitized_content,
            "stop_reason": self._stop_reason,
            "stop_sequence": None,
            "usage": self._usage,
        }

    def _ensure_started(self) -> list[str]:
        if self._started:
            return []
        self._started = True
        return [
            encode_sse(
                "message_start",
                {
                    "type": "message_start",
                    "message": {
                        "id": self._message_id,
                        "type": "message",
                        "role": "assistant",
                        "model": self._requested_model,
                        "content": [],
                        "stop_reason": None,
                        "stop_sequence": None,
                        "usage": self._usage.copy(),
                    },
                },
            )
        ]

    def _ensure_thinking_block(self) -> list[str]:
        if self._thinking_state is not None:
            return []
        index = len(self._content)
        self._content.append({"type": "thinking", "thinking": ""})
        self._thinking_state = _ThinkingBlockState(index=index)
        return [
            encode_sse(
                "content_block_start",
                {
                    "type": "content_block_start",
                    "index": index,
                    "content_block": {"type": "thinking", "thinking": ""},
                },
            )
        ]

    def _ensure_text_block(self) -> list[str]:
        if self._text_state is not None:
            return []
        index = len(self._content)
        self._content.append({"type": "text", "text": ""})
        self._text_state = _TextBlockState(index=index)
        return [
            encode_sse(
                "content_block_start",
                {
                    "type": "content_block_start",
                    "index": index,
                    "content_block": {"type": "text", "text": ""},
                },
            )
        ]

    def _append_text_delta(self, delta: str) -> list[str]:
        emissions = self._ensure_text_block()
        assert self._text_state is not None
        self._content[self._text_state.index]["text"] += delta
        self._text_state.saw_delta = True
        self._refresh_output_usage()
        emissions.append(
            encode_sse(
                "content_block_delta",
                {
                    "type": "content_block_delta",
                    "index": self._text_state.index,
                    "delta": {"type": "text_delta", "text": delta},
                },
            )
        )
        emissions.extend(self._emit_usage_delta())
        return emissions

    def _append_thinking_delta(self, delta: str) -> list[str]:
        emissions = self._ensure_thinking_block()
        assert self._thinking_state is not None
        self._content[self._thinking_state.index]["thinking"] += delta
        self._thinking_state.saw_delta = True
        self._refresh_output_usage()
        emissions.append(
            encode_sse(
                "content_block_delta",
                {
                    "type": "content_block_delta",
                    "index": self._thinking_state.index,
                    "delta": {"type": "thinking_delta", "thinking": delta},
                },
            )
        )
        emissions.extend(self._emit_usage_delta())
        return emissions

    def _prime_thinking_block_for_ui(self) -> list[str]:
        if self._thinking_state is None or self._thinking_state.primed_for_ui:
            return []
        self._thinking_state.primed_for_ui = True
        self._content[self._thinking_state.index]["thinking"] += _SYNTHETIC_THINKING_DELTA
        self._refresh_output_usage()
        emissions = [
            encode_sse(
                "content_block_delta",
                {
                    "type": "content_block_delta",
                    "index": self._thinking_state.index,
                    "delta": {
                        "type": "thinking_delta",
                        "thinking": _SYNTHETIC_THINKING_DELTA,
                    },
                },
            )
        ]
        emissions.extend(self._emit_usage_delta())
        return emissions

    def _finish_open_thinking_block(self) -> list[str]:
        if self._thinking_state is None:
            return []
        index = self._thinking_state.index
        self._thinking_state = None
        return [
            encode_sse(
                "content_block_stop",
                {
                    "type": "content_block_stop",
                    "index": index,
                },
            )
        ]

    def _finish_open_text_block(self) -> list[str]:
        if self._text_state is None:
            return []
        index = self._text_state.index
        self._text_state = None
        return [
            encode_sse(
                "content_block_stop",
                {
                    "type": "content_block_stop",
                    "index": index,
                },
            )
        ]

    def _extract_message_text(self, item: dict[str, Any]) -> str:
        content = item.get("content") or []
        if not isinstance(content, list):
            return ""
        chunks: list[str] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "output_text" and isinstance(block.get("text"), str):
                chunks.append(block["text"])
        return "".join(chunks)

    def _extract_reasoning_text(self, item: dict[str, Any]) -> str:
        summary = item.get("summary") or []
        if not isinstance(summary, list):
            return ""
        chunks: list[str] = []
        for block in summary:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "summary_text" and isinstance(block.get("text"), str):
                chunks.append(block["text"])
        return "".join(chunks)

    def _finish_message_item(self, final_text: str) -> list[str]:
        emissions: list[str] = []
        if final_text and (self._text_state is None or not self._text_state.saw_delta):
            emissions.extend(self._append_text_delta(final_text))
        emissions.extend(self._finish_open_text_block())
        return emissions

    def _finish_reasoning_item(self, item: dict[str, Any]) -> list[str]:
        emissions: list[str] = []
        final_thinking = self._extract_reasoning_text(item)
        if not final_thinking and self._should_use_spark_thinking_placeholder():
            final_thinking = _SPARK_THINKING_PLACEHOLDER
        if final_thinking and (
            self._thinking_state is None or not self._thinking_state.saw_delta
        ):
            emissions.extend(self._append_thinking_delta(final_thinking))
        self._strip_synthetic_thinking_prefixes()
        emissions.extend(self._finish_open_thinking_block())
        return emissions

    def _emit_tool_use(self, item: dict[str, Any]) -> list[str]:
        emissions = self._finish_open_thinking_block()
        emissions.extend(self._finish_open_text_block())
        call_id = item.get("call_id") or f"toolu_{uuid.uuid4().hex}"
        name = item.get("name") or "tool"
        arguments = item.get("arguments")
        try:
            parsed_arguments = json.loads(arguments) if isinstance(arguments, str) else {}
        except json.JSONDecodeError:
            parsed_arguments = {"input": arguments}

        index = len(self._content)
        self._content.append(
            {
                "type": "tool_use",
                "id": call_id,
                "name": name,
                "input": parsed_arguments,
            }
        )
        self._stop_reason = "tool_use"
        self._refresh_output_usage()

        emissions.append(
            encode_sse(
                "content_block_start",
                {
                    "type": "content_block_start",
                    "index": index,
                    "content_block": {
                        "type": "tool_use",
                        "id": call_id,
                        "name": name,
                        "input": {},
                    },
                },
            )
        )
        emissions.append(
            encode_sse(
                "content_block_delta",
                {
                    "type": "content_block_delta",
                    "index": index,
                    "delta": {
                        "type": "input_json_delta",
                        "partial_json": json.dumps(
                            parsed_arguments,
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ),
                    },
                },
            )
        )
        emissions.append(
            encode_sse(
                "content_block_stop",
                {
                    "type": "content_block_stop",
                    "index": index,
                },
            )
        )
        emissions.extend(self._emit_usage_delta())
        return emissions

    def _refresh_output_usage(self) -> None:
        self._usage["output_tokens"] = estimate_content_tokens(self._content)

    def _emit_usage_delta(self) -> list[str]:
        output_tokens = self._usage["output_tokens"]
        if output_tokens <= self._last_emitted_output_tokens:
            return []
        self._last_emitted_output_tokens = output_tokens
        return [
            encode_sse(
                "message_delta",
                {
                    "type": "message_delta",
                    "delta": {
                        "stop_reason": None,
                        "stop_sequence": None,
                    },
                    "usage": self._streaming_usage_payload(),
                },
            )
        ]

    def _streaming_usage_payload(self) -> dict[str, int]:
        return {
            "input_tokens": self._usage["input_tokens"],
            "output_tokens": self._usage["output_tokens"],
            "cache_creation_input_tokens": self._usage["cache_creation_input_tokens"],
            "cache_read_input_tokens": self._usage["cache_read_input_tokens"],
        }

    def _sanitized_content(self) -> list[dict[str, Any]]:
        sanitized: list[dict[str, Any]] = []
        for block in self._content:
            if block.get("type") != "thinking":
                sanitized.append(block)
                continue
            sanitized.append(
                {
                    **block,
                    "thinking": self._strip_synthetic_thinking_prefix(
                        block.get("thinking", "")
                    ),
                }
            )
        return sanitized

    def _strip_synthetic_thinking_prefixes(self) -> None:
        for block in self._content:
            if block.get("type") != "thinking":
                continue
            block["thinking"] = self._strip_synthetic_thinking_prefix(
                block.get("thinking", "")
            )

    def _strip_synthetic_thinking_prefix(self, value: str) -> str:
        if not isinstance(value, str):
            return ""
        if value.startswith(_SYNTHETIC_THINKING_DELTA):
            return value[len(_SYNTHETIC_THINKING_DELTA) :]
        return value

    def _should_use_spark_thinking_placeholder(self) -> bool:
        return isinstance(self._codex_model, str) and self._codex_model.endswith("codex-spark")
