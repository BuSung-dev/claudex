from __future__ import annotations

import unittest
from dataclasses import replace

from codex_to_claude.config import ClaudeConfig, ProxyConfig
from codex_to_claude.service import ProxyService
from codex_to_claude.translators import (
    AnthropicResponseBuilder,
    AnthropicToCodexTranslator,
)


class TranslatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = ProxyConfig()

    def test_anthropic_request_translates_tool_history(self) -> None:
        translator = AnthropicToCodexTranslator(self.config)
        payload = {
            "model": "claude-sonnet-4-6",
            "system": [{"type": "text", "text": "system prompt"}],
            "tools": [
                {
                    "name": "Read",
                    "description": "Read a file",
                    "input_schema": {
                        "type": "object",
                        "properties": {"file_path": {"type": "string"}},
                        "required": ["file_path"],
                    },
                }
            ],
            "messages": [
                {
                    "role": "user",
                    "content": [{"type": "text", "text": "say hi"}],
                },
                {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "Read",
                            "input": {"file_path": "README.md"},
                        }
                    ],
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "toolu_1",
                            "content": "file text",
                        }
                    ],
                },
            ],
            "stream": True,
        }

        translated = translator.translate(payload)
        self.assertEqual(translated["model"], "gpt-5")
        self.assertEqual(translated["instructions"], "system prompt")
        self.assertEqual(translated["tools"][0]["name"], "Read")
        self.assertEqual(translated["input"][1]["type"], "function_call")
        self.assertEqual(translated["input"][2]["type"], "function_call_output")

    def test_anthropic_request_accepts_string_message_content(self) -> None:
        translator = AnthropicToCodexTranslator(self.config)
        payload = {
            "model": "claude-sonnet-4-6",
            "messages": [
                {"role": "user", "content": "hello"},
                {"role": "assistant", "content": "hi"},
            ],
        }

        translated = translator.translate(payload)

        self.assertEqual(
            translated["input"],
            [
                {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "hello"}],
                },
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "hi"}],
                },
            ],
        )

    def test_anthropic_request_uses_claude_reasoning_effort_when_present(self) -> None:
        translator = AnthropicToCodexTranslator(self.config)
        payload = {
            "model": "claude-sonnet-4-6",
            "messages": [{"role": "user", "content": "hello"}],
            "thinking": {"type": "enabled", "effort": "medium", "budget_tokens": 32000},
        }

        translated = translator.translate(payload)

        self.assertEqual(
            translated["reasoning"],
            {"effort": "medium", "summary": "detailed"},
        )

    def test_anthropic_request_maps_claude_max_effort_to_codex_xhigh(self) -> None:
        translator = AnthropicToCodexTranslator(self.config)
        payload = {
            "model": "claude-sonnet-4-6",
            "messages": [{"role": "user", "content": "hello"}],
            "thinking": {"type": "enabled", "effort": "max"},
        }

        translated = translator.translate(payload)

        self.assertEqual(
            translated["reasoning"],
            {"effort": "xhigh", "summary": "detailed"},
        )

    def test_anthropic_request_omits_reasoning_summary_for_spark_models(self) -> None:
        spark_config = replace(
            self.config,
            claude=ClaudeConfig(
                dummy_api_key=self.config.claude.dummy_api_key,
                model_map={
                    **self.config.claude.model_map,
                    "claude-haiku-4-5-20251001": "gpt-5.3-codex-spark",
                },
            ),
        )
        translator = AnthropicToCodexTranslator(spark_config)
        payload = {
            "model": "claude-haiku-4-5-20251001",
            "messages": [{"role": "user", "content": "hello"}],
            "thinking": {"type": "enabled", "effort": "medium"},
        }

        translated = translator.translate(payload)

        self.assertEqual(translated["model"], "gpt-5.3-codex-spark")
        self.assertEqual(translated["reasoning"], {"effort": "medium"})

    def test_codex_response_translates_text_and_tool_use(self) -> None:
        builder = AnthropicResponseBuilder(
            "claude-sonnet-4-6",
            "gpt-5",
            self.config,
            input_tokens=12,
        )
        events = [
            {"type": "response.created", "response": {"id": "resp_1"}},
            {
                "type": "response.output_item.added",
                "item": {
                    "type": "reasoning",
                    "summary": [],
                },
            },
            {"type": "response.reasoning_summary_part.added"},
            {"type": "response.reasoning_summary_text.delta", "delta": "thinking"},
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "reasoning",
                    "summary": [{"type": "summary_text", "text": "thinking"}],
                },
            },
            {
                "type": "response.output_item.added",
                "item": {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": ""}],
                },
            },
            {"type": "response.output_text.delta", "delta": "hello"},
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "hello"}],
                },
            },
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "function_call",
                    "call_id": "call_1",
                    "name": "Read",
                    "arguments": "{\"file_path\":\"README.md\"}",
                },
            },
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_1",
                    "usage": {
                        "input_tokens": 1,
                        "input_tokens_details": {"cached_tokens": 3},
                        "output_tokens": 2,
                    },
                },
            },
        ]

        streamed: list[str] = []
        for event in events:
            streamed.extend(builder.apply_event(event))

        message = builder.final_message()
        self.assertEqual(message["id"], "resp_1")
        self.assertEqual(message["content"][0]["type"], "thinking")
        self.assertEqual(message["content"][0]["thinking"], "thinking")
        self.assertEqual(message["content"][1]["text"], "hello")
        self.assertEqual(message["content"][2]["type"], "tool_use")
        self.assertEqual(message["stop_reason"], "tool_use")
        self.assertEqual(message["usage"]["input_tokens"], 1)
        self.assertEqual(message["usage"]["cache_read_input_tokens"], 3)
        self.assertTrue(any('"input_tokens":12' in emission for emission in streamed))
        self.assertTrue(any('"cache_read_input_tokens":3' in emission for emission in streamed))
        self.assertTrue(any('"output_tokens":' in emission for emission in streamed))

    def test_reasoning_block_primes_live_token_counter_without_leaking_placeholder(self) -> None:
        builder = AnthropicResponseBuilder("claude-sonnet-4-6", "gpt-5", self.config, input_tokens=8)

        streamed = []
        streamed.extend(
            builder.apply_event(
                {
                    "type": "response.output_item.added",
                    "item": {"type": "reasoning", "summary": []},
                }
            )
        )
        streamed.extend(
            builder.apply_event(
                {
                    "type": "response.output_item.done",
                    "item": {"type": "reasoning", "summary": []},
                }
            )
        )

        self.assertTrue(any('"thinking_delta","thinking":"    "' in emission for emission in streamed))
        message = builder.final_message()
        self.assertEqual(message["content"][0]["type"], "thinking")
        self.assertEqual(message["content"][0]["thinking"], "")

    def test_done_events_fill_missing_deltas(self) -> None:
        builder = AnthropicResponseBuilder("claude-sonnet-4-6", "gpt-5", self.config, input_tokens=5)

        builder.apply_event(
            {
                "type": "response.output_item.added",
                "item": {"type": "reasoning", "summary": []},
            }
        )
        builder.apply_event(
            {
                "type": "response.reasoning_summary_text.done",
                "text": "reasoned",
            }
        )
        builder.apply_event(
            {
                "type": "response.output_item.done",
                "item": {"type": "reasoning", "summary": []},
            }
        )
        builder.apply_event(
            {
                "type": "response.output_item.added",
                "item": {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": ""}],
                },
            }
        )
        builder.apply_event({"type": "response.output_text.done", "text": "hello"})

        message = builder.final_message()
        self.assertEqual(message["content"][0]["thinking"], "reasoned")
        self.assertEqual(message["content"][1]["text"], "hello")

    def test_spark_reasoning_uses_placeholder_when_summary_is_empty(self) -> None:
        builder = AnthropicResponseBuilder(
            "claude-haiku-4-5-20251001",
            "gpt-5.3-codex-spark",
            self.config,
            input_tokens=3,
        )

        builder.apply_event(
            {
                "type": "response.output_item.added",
                "item": {"type": "reasoning", "summary": []},
            }
        )
        builder.apply_event(
            {
                "type": "response.output_item.done",
                "item": {"type": "reasoning", "summary": []},
            }
        )

        message = builder.final_message()
        self.assertEqual(message["content"][0]["thinking"], "Thinking super fast...")

    def test_count_tokens_returns_positive_estimate(self) -> None:
        service = ProxyService(self.config)
        payload = {
            "model": "claude-sonnet-4-6",
            "messages": [{"role": "user", "content": "hello world"}],
        }

        result = service.count_tokens(payload)

        self.assertIn("input_tokens", result)
        self.assertGreater(result["input_tokens"], 0)


if __name__ == "__main__":
    unittest.main()
