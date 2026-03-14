from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Iterable, Iterator


@dataclass(frozen=True)
class ServerSentEvent:
    event: str
    data: str

    def json(self) -> dict:
        return json.loads(self.data)


def iter_sse_events(lines: Iterable[str | bytes]) -> Iterator[ServerSentEvent]:
    event_name: str | None = None
    data_lines: list[str] = []
    for raw_line in lines:
        if raw_line is None:
            continue
        line = raw_line.decode("utf-8") if isinstance(raw_line, bytes) else raw_line
        line = line.rstrip("\n")
        if line.endswith("\r"):
            line = line[:-1]
        if not line:
            if event_name is not None or data_lines:
                yield ServerSentEvent(event=event_name or "message", data="\n".join(data_lines))
            event_name = None
            data_lines = []
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if field == "event":
            event_name = value
            continue
        if field == "data":
            data_lines.append(value)

    if event_name is not None or data_lines:
        yield ServerSentEvent(event=event_name or "message", data="\n".join(data_lines))


def encode_sse(event: str, payload: dict | None = None) -> str:
    if payload is None:
        return f"event: {event}\n\n"
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {data}\n\n"
