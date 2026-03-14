from __future__ import annotations

import json
import math
from typing import Any


def estimate_tokens(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, str):
        if not value:
            return 0
        return max(1, math.ceil(len(value.encode("utf-8")) / 4))
    compact = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if not compact:
        return 0
    return max(1, math.ceil(len(compact.encode("utf-8")) / 4))


def estimate_content_tokens(content: list[dict[str, Any]]) -> int:
    total = 0
    for block in content:
        block_type = block.get("type")
        if block_type == "text":
            total += estimate_tokens(block.get("text", ""))
            continue
        if block_type == "thinking":
            total += estimate_tokens(block.get("thinking", ""))
            continue
        if block_type == "tool_use":
            total += estimate_tokens(
                {
                    "id": block.get("id"),
                    "name": block.get("name"),
                    "input": block.get("input", {}),
                }
            )
            continue
        total += estimate_tokens(block)
    return total
