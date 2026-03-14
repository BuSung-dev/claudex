from __future__ import annotations

import json
from typing import Any

from ..config import ProxyConfig


_REASONING_EFFORT_MAP = {
    "minimal": "minimal",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "max": "xhigh",
    "xhigh": "xhigh",
}

_SPARK_MODEL_SUFFIX = "codex-spark"


def _compact_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


class AnthropicToCodexTranslator:
    def __init__(self, config: ProxyConfig) -> None:
        self._config = config

    def translate(self, payload: dict[str, Any]) -> dict[str, Any]:
        requested_model = payload.get("model", "")
        system_text = self._join_system_text(payload.get("system"))
        tools = self._translate_tools(payload.get("tools") or [])
        codex_model = (
            self._config.claude.resolve_codex_model(requested_model) or self._config.codex.model
        )
        return {
            "model": codex_model,
            "instructions": system_text,
            "input": self._translate_messages(payload.get("messages") or []),
            "tools": tools,
            "tool_choice": self._translate_tool_choice(payload.get("tool_choice")),
            "parallel_tool_calls": bool(tools),
            "reasoning": self._translate_thinking(payload.get("thinking"), codex_model),
            "store": False,
            "stream": bool(payload.get("stream", False)),
            "include": (
                ["reasoning.encrypted_content"]
                if self._config.codex.include_reasoning
                else []
            ),
        }

    def _translate_tool_choice(self, tool_choice: Any) -> str:
        if not isinstance(tool_choice, dict):
            return "auto"
        choice_type = tool_choice.get("type")
        if choice_type == "none":
            return "none"
        if choice_type == "any":
            return "required"
        return "auto"

    def _translate_thinking(
        self, thinking: Any, codex_model: str
    ) -> dict[str, str] | None:
        if not isinstance(thinking, dict):
            if self._config.codex.reasoning_effort == "auto":
                return None
            translated = {"effort": self._config.codex.reasoning_effort}
            if not self._is_spark_model(codex_model):
                translated["summary"] = self._config.codex.reasoning_summary
            return translated
        if thinking.get("type") == "disabled":
            return None

        effort = self._resolve_reasoning_effort(thinking)
        translated: dict[str, str] = {"effort": effort}
        if not self._is_spark_model(codex_model):
            translated["summary"] = (
                self._config.codex.reasoning_summary
                if self._config.codex.include_reasoning
                else "none"
            )
        return translated

    def _resolve_reasoning_effort(self, thinking: dict[str, Any]) -> str:
        configured_effort = self._config.codex.reasoning_effort
        if configured_effort != "auto":
            return self._normalize_reasoning_effort(configured_effort)

        explicit_effort = thinking.get("effort")
        normalized_explicit_effort = self._normalize_reasoning_effort(explicit_effort)
        if normalized_explicit_effort is not None:
            return normalized_explicit_effort

        budget = int(thinking.get("budget_tokens") or 0)
        if budget >= 16_000:
            return "high"
        if budget >= 8_000:
            return "medium"
        return "low"

    def _normalize_reasoning_effort(self, effort: Any) -> str | None:
        if not isinstance(effort, str):
            return None
        return _REASONING_EFFORT_MAP.get(effort)

    def _is_spark_model(self, codex_model: str) -> bool:
        return isinstance(codex_model, str) and codex_model.endswith(_SPARK_MODEL_SUFFIX)

    def _join_system_text(self, system_blocks: Any) -> str:
        if isinstance(system_blocks, str):
            return system_blocks
        if not isinstance(system_blocks, list):
            return ""
        texts: list[str] = []
        for block in system_blocks:
            if isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if isinstance(text, str) and text:
                    texts.append(text)
        return "\n\n".join(texts)

    def _translate_tools(self, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        translated: list[dict[str, Any]] = []
        for tool in tools:
            name = tool.get("name")
            schema = tool.get("input_schema")
            if not isinstance(name, str) or not isinstance(schema, dict):
                continue
            translated.append(
                {
                    "type": "function",
                    "name": name,
                    "description": tool.get("description", ""),
                    "parameters": schema,
                }
            )
        return translated

    def _translate_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for message in messages:
            items.extend(self._translate_message(message))
        return items

    def _translate_message(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        role = message.get("role")
        if role not in {"user", "assistant"}:
            return []

        translated: list[dict[str, Any]] = []
        current_content: list[dict[str, Any]] = []
        raw_content = message.get("content")
        if isinstance(raw_content, str):
            translated_content = self._translate_text_block({"text": raw_content}, role)
            if translated_content:
                return [{"type": "message", "role": role, "content": [translated_content]}]
            return []

        if not isinstance(raw_content, list):
            return []

        for block in raw_content:
            if not isinstance(block, dict):
                continue
            block_type = block.get("type")
            if block_type == "text":
                translated_content = self._translate_text_block(block, role)
                if translated_content:
                    current_content.append(translated_content)
                continue
            if block_type == "image":
                translated_content = self._translate_image_block(block)
                if translated_content:
                    current_content.append(translated_content)
                continue

            if current_content:
                translated.append(
                    {
                        "type": "message",
                        "role": role,
                        "content": current_content,
                    }
                )
                current_content = []

            if block_type == "tool_use" and role == "assistant":
                translated.append(self._translate_tool_use_block(block))
                continue
            if block_type == "tool_result" and role == "user":
                translated.append(self._translate_tool_result_block(block))

        if current_content:
            translated.append(
                {
                    "type": "message",
                    "role": role,
                    "content": current_content,
                }
            )
        return translated

    def _translate_text_block(
        self, block: dict[str, Any], role: str
    ) -> dict[str, Any] | None:
        text = block.get("text")
        if not isinstance(text, str):
            return None
        item_type = "input_text" if role == "user" else "output_text"
        return {"type": item_type, "text": text}

    def _translate_image_block(self, block: dict[str, Any]) -> dict[str, Any] | None:
        source = block.get("source")
        if not isinstance(source, dict):
            return None
        if source.get("type") == "base64":
            media_type = source.get("media_type") or "application/octet-stream"
            data = source.get("data")
            if not isinstance(data, str):
                return None
            return {"type": "input_image", "image_url": f"data:{media_type};base64,{data}"}
        if source.get("type") == "url":
            url = source.get("url")
            if isinstance(url, str):
                return {"type": "input_image", "image_url": url}
        return None

    def _translate_tool_use_block(self, block: dict[str, Any]) -> dict[str, Any]:
        raw_input = block.get("input")
        if not isinstance(raw_input, dict):
            raw_input = {}
        return {
            "type": "function_call",
            "call_id": block.get("id"),
            "name": block.get("name"),
            "arguments": _compact_json(raw_input),
        }

    def _translate_tool_result_block(self, block: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "function_call_output",
            "call_id": block.get("tool_use_id"),
            "output": self._translate_tool_result_content(block),
        }

    def _translate_tool_result_content(self, block: dict[str, Any]) -> Any:
        content = block.get("content")
        is_error = block.get("is_error") is True
        if isinstance(content, str):
            if not is_error:
                return content
            return _compact_json({"is_error": True, "content": content})

        if not isinstance(content, list):
            return ""

        translated_items: list[dict[str, Any]] = []
        original_items: list[dict[str, Any]] = []
        for item in content:
            if not isinstance(item, dict):
                continue
            original_items.append(item)
            item_type = item.get("type")
            if item_type == "text" and isinstance(item.get("text"), str):
                translated_items.append({"type": "input_text", "text": item["text"]})
                continue
            if item_type == "image":
                translated_image = self._translate_image_block(item)
                if translated_image:
                    translated_items.append(translated_image)

        if is_error:
            return _compact_json({"is_error": True, "content": original_items})
        if translated_items:
            return translated_items
        return _compact_json(original_items)
