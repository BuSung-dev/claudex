from __future__ import annotations

import ctypes
import hashlib
import json
import os
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


def registry_dir_for_proxy(proxy_url: str) -> Path:
    digest = hashlib.sha256(proxy_url.encode("utf-8")).hexdigest()[:16]
    path = Path(tempfile.gettempdir()) / "claudex" / digest
    path.mkdir(parents=True, exist_ok=True)
    return path


def _pid_exists(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True

    process = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    if not process:
        return False
    ctypes.windll.kernel32.CloseHandle(process)
    return True


def active_session_files(registry_dir: Path) -> list[Path]:
    active: list[Path] = []
    for entry in registry_dir.glob("*.json"):
        try:
            payload = json.loads(entry.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            entry.unlink(missing_ok=True)
            continue

        pid = payload.get("pid")
        if not isinstance(pid, int) or not _pid_exists(pid):
            entry.unlink(missing_ok=True)
            continue
        active.append(entry)
    return active


@contextmanager
def session_lease(proxy_url: str) -> Iterator[Path]:
    registry_dir = registry_dir_for_proxy(proxy_url)
    lease_path = registry_dir / f"{os.getpid()}-{uuid.uuid4().hex}.json"
    lease_path.write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "created_at": time.time(),
                "proxy_url": proxy_url,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    try:
        yield lease_path
    finally:
        lease_path.unlink(missing_ok=True)
