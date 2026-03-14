#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$ROOT_DIR/.venv"
CONFIG_PATH="${CTC_CONFIG:-$ROOT_DIR/config.json}"
HOST="${CTC_PROXY_HOST:-127.0.0.1}"
PORT="${CTC_PROXY_PORT:-8787}"
CLAUDE_SETTINGS_PATH="$ROOT_DIR/claudex.settings.json"

if [[ ! -d "$VENV_DIR" ]]; then
  python3 -m venv "$VENV_DIR"
fi

source "$VENV_DIR/bin/activate"
python -m pip install --disable-pip-version-check -r "$ROOT_DIR/requirements.txt" >/dev/null

export PYTHONPATH="$ROOT_DIR${PYTHONPATH:+:$PYTHONPATH}"
export CTC_CONFIG="$CONFIG_PATH"
export ANTHROPIC_BASE_URL="http://$HOST:$PORT"
export ANTHROPIC_API_KEY="${CTC_DUMMY_API_KEY:-codex-proxy}"
export CTC_CLAUDE_DEFAULT_ARGS="${CTC_CLAUDE_DEFAULT_ARGS:---verbose --dangerously-skip-permissions --teammate-mode in-process}"
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="${CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC:-1}"

proxy_ready() {
  python - "$HOST" "$PORT" <<'PY'
import sys
import urllib.request

host = sys.argv[1]
port = sys.argv[2]
try:
    with urllib.request.urlopen(f"http://{host}:{port}/healthz", timeout=1) as response:
        sys.exit(0 if response.status == 200 else 1)
except Exception:
    sys.exit(1)
PY
}

if proxy_ready; then
  echo "[claudex] reusing proxy on $ANTHROPIC_BASE_URL ..."
else
  echo "[claudex] starting proxy on $ANTHROPIC_BASE_URL ..."
  nohup python -m codex_to_claude --config "$CONFIG_PATH" >/dev/null 2>&1 &
  for _ in {1..30}; do
    if proxy_ready; then
      break
    fi
    sleep 0.2
  done
fi

if [[ -n "$CTC_CLAUDE_DEFAULT_ARGS" ]]; then
  # Claude Code only renders live token counts immediately in verbose mode.
  exec python -m codex_to_claude.launcher --proxy-url "$ANTHROPIC_BASE_URL" -- claude $CTC_CLAUDE_DEFAULT_ARGS --settings "$CLAUDE_SETTINGS_PATH" "$@"
fi

exec python -m codex_to_claude.launcher --proxy-url "$ANTHROPIC_BASE_URL" -- claude --settings "$CLAUDE_SETTINGS_PATH" "$@"

