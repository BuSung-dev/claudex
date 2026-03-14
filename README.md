# claudex

Use Claude Code as the frontend and OpenAI Codex as the backend.

`claudex` is a local compatibility layer that makes Claude Code talk to the Codex Responses API through an Anthropic-compatible proxy. It reads your existing Codex CLI OAuth token from `~/.codex/auth.json`, translates Anthropic Messages requests into Codex Responses requests, and streams the result back as Anthropic-style SSE.

This project exists for one reason: if you already have Codex access and prefer Claude Code's UX, you can wire them together without rewriting your workflow.

## What It Does

- Reads `access_token` and `account_id` from the local Codex CLI auth file
- Exposes a local Anthropic-compatible proxy for Claude Code
- Translates `POST /v1/messages` to Codex `responses`
- Preserves streaming via SSE
- Bridges tool schemas, `tool_use`, and `tool_result`
- Works with Claude Code MCP usage by forwarding generic tool definitions instead of hardcoding tool names
- Reuses one proxy process across multiple Claude Code sessions
- Stops the proxy automatically when the last Claude session exits
- Adds non-git worktree hook support so subagents can run even outside a git repository

## Why This Exists

Claude Code has a very strong local developer experience.

Codex has a different model stack and authentication path.

This project glues the two together:

```text
Claude Code -> local proxy -> Codex backend
Codex backend -> local proxy -> Claude Code
```

## Key Features

### Anthropic-compatible local proxy

The proxy is implemented with Flask and exposes the endpoints Claude Code expects. Request and response translation happens in dedicated modules so the bridge stays maintainable instead of turning into one giant script.

### Codex OAuth reuse

If you have already authenticated with the Codex CLI, `claudex` can reuse the token stored in:

```text
~/.codex/auth.json
```

No separate API key copy-paste flow is required.

### Streaming preserved

Codex responds as SSE. Claude Code expects Anthropic-style SSE. The proxy translates the stream in real time, including partial content, tool calls, and usage deltas.

### MCP-friendly by design

Claude Code's MCP tools are forwarded as generic tool definitions, which means the proxy does not need to know the names of specific MCP servers ahead of time.

### Non-git subagent support

Claude subagents that require worktree isolation normally fail outside git repositories. This project injects `WorktreeCreate` and `WorktreeRemove` hooks through Claude settings so temporary isolated workspaces can still be created for non-git projects.

## Project Layout

```text
codex_to_claude/
  app.py                         Flask app and routes
  auth.py                        Codex auth reader
  codex_client.py                Codex Responses SSE client
  config.py                      Config loading and model mapping
  launcher.py                    Claude session launcher with proxy lease
  service.py                     Request orchestration
  session_registry.py            Shared proxy/session lifecycle registry
  sse.py                         SSE encoder helpers
  token_usage.py                 Token estimation helpers
  worktree_hooks.py              Non-git worktree create/remove hooks
  translators/
    anthropic_request.py         Anthropic -> Codex translation
    anthropic_response.py        Codex SSE -> Anthropic SSE translation

start.bat                        Windows launcher
start.sh                         Linux/macOS launcher
claudex.bat                      Thin wrapper for start.bat
claudex.sh                       Thin wrapper for start.sh
claudex.settings.json            Hook injection for Claude Code
config.example.json              Example config
tests/                           Unit tests
```

## Requirements

- Python 3.11+
- Claude Code installed locally
- Codex CLI already logged in on the machine
- A readable Codex auth file at `~/.codex/auth.json`

## Quick Start

### 1. Clone the repo

```bash
git clone https://github.com/BuSung-dev/claudex.git
cd claudex
```

### 2. Create your local config

```bash
cp config.example.json config.json
```

On Windows, just duplicate the file manually or use:

```bat
copy config.example.json config.json
```

### 3. Launch through the wrapper

Linux or macOS:

```bash
./start.sh
```

Windows:

```bat
start.bat
```

You can also expose the wrapper as `claudex` by adding `claudex.bat` or `claudex.sh` to your PATH or alias setup.

## Configuration

The main runtime settings live in `config.json`.

### `codex.model`

Fallback model used when no Claude-to-Codex model mapping applies.

### `claude.model_map`

Maps Claude model IDs to Codex/OpenAI model IDs.

Example:

```json
"model_map": {
  "claude-opus-4-6": "gpt-5.4",
  "claude-sonnet-4-6": "gpt-5.4",
  "claude-haiku-4-5-20251001": "gpt-5.3-codex-spark"
}
```

### Reasoning effort

Claude effort settings are translated to Codex reasoning effort.

- `low -> low`
- `medium -> medium`
- `high -> high`
- `max -> xhigh`

If Claude sends a `thinking` budget instead of an explicit effort label, the proxy falls back to coarse budget-based mapping.

### Spark special case

Some spark variants reject `reasoning.summary`. The proxy strips that field for spark requests and injects a temporary placeholder thinking string for Claude UI compatibility.

## Default Wrapper Behavior

The launchers currently start Claude Code with these defaults:

```text
--verbose --dangerously-skip-permissions --teammate-mode in-process
```

They also inject:

- `ANTHROPIC_BASE_URL=http://127.0.0.1:8787`
- `ANTHROPIC_API_KEY=codex-proxy`
- `claudex.settings.json` for non-git worktree hooks

## Environment Variables

- `CTC_CONFIG`: config file path override
- `CTC_PROXY_HOST`: proxy host override
- `CTC_PROXY_PORT`: proxy port override
- `CTC_DUMMY_API_KEY`: dummy Anthropic API key exposed to Claude Code
- `CTC_CODEX_BASE_URL`: Codex backend base URL override
- `CTC_CODEX_MODEL`: fallback Codex model override
- `CTC_CODEX_REASONING_EFFORT`: force reasoning effort instead of following Claude
- `CTC_CODEX_REASONING_SUMMARY`: force reasoning summary behavior
- `CTC_MODEL_MAP_JSON`: JSON override for model mapping
- `CTC_CLAUDE_EXE`: explicit Claude executable path
- `CTC_CLAUDE_DEFAULT_ARGS`: override wrapper default Claude arguments
- `CTC_CLAUDE_DEBUG_FILE`: enable Claude debug log output to a file

## Limitations

This is a compatibility proxy, not a perfect product clone.

Known gaps:

- Claude Code and native Codex/ChatGPT products do not share identical internal orchestration
- Reasoning budget translation is approximate
- Some provider-specific behaviors are intentionally emulated, not identical
- Spark behavior currently uses a temporary thinking placeholder workaround

## Development

Run translator tests:

```bash
python -m unittest discover -s tests -p test_translators.py
```

Run worktree hook tests:

```bash
python -m unittest discover -s tests -p test_worktree_hooks.py
```

Compile-check the package:

```bash
python -m compileall codex_to_claude
```

## Security Notes

- The proxy uses a local OAuth token from your Codex CLI profile
- Treat `config.json` as a local machine file, not a public artifact
- Review wrapper defaults before exposing this on shared or networked machines
- `--dangerously-skip-permissions` is enabled by default in the wrapper at the moment

## Disclaimer

This project is not affiliated with Anthropic or OpenAI. It is an unofficial bridge for local developer workflows.
