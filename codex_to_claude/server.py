from __future__ import annotations

import argparse
import logging
import os
import threading
import time

from .app import create_app
from .config import load_config
from .session_registry import active_session_files, registry_dir_for_proxy

_LOGGER = logging.getLogger("codex_to_claude")


def _monitor_sessions(host: str, port: int, grace_seconds: float = 3.0) -> None:
    proxy_url = f"http://{host}:{port}"
    registry_dir = registry_dir_for_proxy(proxy_url)
    empty_since: float | None = None
    while True:
        active = active_session_files(registry_dir)
        if active:
            empty_since = None
        else:
            now = time.time()
            if empty_since is None:
                empty_since = now
            elif now - empty_since >= grace_seconds:
                _LOGGER.info("No active Claude sessions remain, stopping proxy...")
                os._exit(0)
        time.sleep(1.0)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="[claudex] %(message)s")
    parser = argparse.ArgumentParser(description="Claudex local proxy for Claude Code")
    parser.add_argument(
        "--config",
        default=None,
        help="Optional path to config.json. Defaults to ./config.json if present.",
    )
    args = parser.parse_args()
    config = load_config(args.config)
    app = create_app(config)
    threading.Thread(
        target=_monitor_sessions,
        args=(config.server.host, config.server.port),
        daemon=True,
    ).start()
    app.run(
        host=config.server.host,
        port=config.server.port,
        debug=config.server.debug,
        threaded=True,
    )
