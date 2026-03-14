from __future__ import annotations

import argparse
import subprocess

from .session_registry import session_lease


def _normalize_command(command: list[str]) -> list[str]:
    if command and command[0] == "--":
        return command[1:]
    return command

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--proxy-url", required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)

    command = _normalize_command(args.command)
    if not command:
        parser.error("missing Claude command")

    with session_lease(args.proxy_url):
        process = subprocess.Popen(command)
        return process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
