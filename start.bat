@echo off
setlocal

set "ROOT_DIR=%~dp0"
set "ROOT_DIR=%ROOT_DIR:~0,-1%"
set "VENV_DIR=%ROOT_DIR%\.venv"
set "PYTHON_EXE=%VENV_DIR%\Scripts\python.exe"
set "PYTHONW_EXE=%VENV_DIR%\Scripts\pythonw.exe"
set "CLAUDE_SETTINGS_PATH=%ROOT_DIR%\claudex.settings.json"

if "%CTC_CONFIG%"=="" set "CTC_CONFIG=%ROOT_DIR%\config.json"
if "%CTC_PROXY_HOST%"=="" set "CTC_PROXY_HOST=127.0.0.1"
if "%CTC_PROXY_PORT%"=="" set "CTC_PROXY_PORT=8787"
if "%CTC_DUMMY_API_KEY%"=="" set "CTC_DUMMY_API_KEY=codex-proxy"
if "%CTC_CLAUDE_DEFAULT_ARGS%"=="" set "CTC_CLAUDE_DEFAULT_ARGS=--verbose --dangerously-skip-permissions --teammate-mode in-process"
if "%CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC%"=="" set "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1"

echo [claudex] preparing Python environment...
if not exist "%PYTHON_EXE%" (
  py -3 -m venv "%VENV_DIR%"
)

call "%VENV_DIR%\Scripts\activate.bat"
python -m pip install --disable-pip-version-check -r "%ROOT_DIR%\requirements.txt" >nul

set "PYTHONPATH=%ROOT_DIR%;%PYTHONPATH%"
set "ANTHROPIC_BASE_URL=http://%CTC_PROXY_HOST%:%CTC_PROXY_PORT%"
set "ANTHROPIC_API_KEY=%CTC_DUMMY_API_KEY%"

set "PROXY_READY="
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing http://%CTC_PROXY_HOST%:%CTC_PROXY_PORT%/healthz -TimeoutSec 1; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if not errorlevel 1 (
  echo [claudex] reusing proxy on %ANTHROPIC_BASE_URL% ...
  set "PROXY_READY=1"
  goto run_claude
)

echo [claudex] starting proxy on %ANTHROPIC_BASE_URL% ...
if exist "%PYTHONW_EXE%" (
  start "" /b "%PYTHONW_EXE%" -m codex_to_claude --config "%CTC_CONFIG%"
) else (
  start "" /min "%PYTHON_EXE%" -m codex_to_claude --config "%CTC_CONFIG%"
)

for /l %%I in (1,1,50) do (
  powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing http://%CTC_PROXY_HOST%:%CTC_PROXY_PORT%/healthz -TimeoutSec 1; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
  if not errorlevel 1 (
    set "PROXY_READY=1"
    goto run_claude
  )
  powershell -NoProfile -Command "Start-Sleep -Milliseconds 200"
)

echo [claudex] proxy did not become ready.
goto shutdown

:run_claude
echo [claudex] launching Claude Code...
set "CLAUDE_EXE="
set "CLAUDE_PS1="
set "CLAUDE_DIR="
set "CLAUDE_NODE="
set "CLAUDE_CLI="
if defined CTC_CLAUDE_EXE if exist "%CTC_CLAUDE_EXE%" set "CLAUDE_EXE=%CTC_CLAUDE_EXE%"
if not defined CLAUDE_EXE (
  for /f "delims=" %%P in ('powershell -NoProfile -Command "$cmd = Get-Command claude -ErrorAction SilentlyContinue; if ($cmd) { $cmd.Path }" 2^>nul') do set "CLAUDE_PS1=%%P"
)
if defined CLAUDE_PS1 (
  for %%D in ("%CLAUDE_PS1%") do set "CLAUDE_DIR=%%~dpD"
)
if not defined CLAUDE_EXE if exist "%USERPROFILE%\.local\bin\claude.exe" set "CLAUDE_EXE=%USERPROFILE%\.local\bin\claude.exe"
if not defined CLAUDE_EXE if exist "%LOCALAPPDATA%\AnthropicClaude\claude.exe" set "CLAUDE_EXE=%LOCALAPPDATA%\AnthropicClaude\claude.exe"
if not defined CLAUDE_EXE if exist "%LOCALAPPDATA%\AnthropicClaude\app-1.1.6452\claude.exe" set "CLAUDE_EXE=%LOCALAPPDATA%\AnthropicClaude\app-1.1.6452\claude.exe"
if not defined CLAUDE_EXE (
  for /f "delims=" %%P in ('powershell -NoProfile -Command "$candidate = Get-ChildItem \"$env:LOCALAPPDATA\\AnthropicClaude\" -Directory -Filter \"app-*\" -ErrorAction SilentlyContinue | Sort-Object Name -Descending | Select-Object -First 1; if ($candidate) { $exe = Join-Path $candidate.FullName \"claude.exe\"; if (Test-Path $exe) { $exe } }" 2^>nul') do set "CLAUDE_EXE=%%P"
)
if defined CLAUDE_DIR (
  set "CLAUDE_NODE=%CLAUDE_DIR%node.exe"
  set "CLAUDE_CLI=%CLAUDE_DIR%node_modules\@anthropic-ai\claude-code\cli.js"
)
if defined CLAUDE_EXE (
  if defined CTC_CLAUDE_DEBUG_FILE (
    "%PYTHON_EXE%" -m codex_to_claude.launcher --proxy-url "%ANTHROPIC_BASE_URL%" -- "%CLAUDE_EXE%" %CTC_CLAUDE_DEFAULT_ARGS% --settings "%CLAUDE_SETTINGS_PATH%" --debug-file "%CTC_CLAUDE_DEBUG_FILE%" %*
  ) else (
    "%PYTHON_EXE%" -m codex_to_claude.launcher --proxy-url "%ANTHROPIC_BASE_URL%" -- "%CLAUDE_EXE%" %CTC_CLAUDE_DEFAULT_ARGS% --settings "%CLAUDE_SETTINGS_PATH%" %*
  )
  set "EXIT_CODE=%ERRORLEVEL%"
  goto shutdown
)
if defined CLAUDE_NODE if exist "%CLAUDE_NODE%" if exist "%CLAUDE_CLI%" (
  if defined CTC_CLAUDE_DEBUG_FILE (
    "%PYTHON_EXE%" -m codex_to_claude.launcher --proxy-url "%ANTHROPIC_BASE_URL%" -- "%CLAUDE_NODE%" "%CLAUDE_CLI%" %CTC_CLAUDE_DEFAULT_ARGS% --settings "%CLAUDE_SETTINGS_PATH%" --debug-file "%CTC_CLAUDE_DEBUG_FILE%" %*
  ) else (
    "%PYTHON_EXE%" -m codex_to_claude.launcher --proxy-url "%ANTHROPIC_BASE_URL%" -- "%CLAUDE_NODE%" "%CLAUDE_CLI%" %CTC_CLAUDE_DEFAULT_ARGS% --settings "%CLAUDE_SETTINGS_PATH%" %*
  )
  set "EXIT_CODE=%ERRORLEVEL%"
  goto shutdown
)
if defined CLAUDE_PS1 (
  if defined CTC_CLAUDE_DEBUG_FILE (
    "%PYTHON_EXE%" -m codex_to_claude.launcher --proxy-url "%ANTHROPIC_BASE_URL%" -- powershell -ExecutionPolicy Bypass -NoProfile -File "%CLAUDE_PS1%" %CTC_CLAUDE_DEFAULT_ARGS% --settings "%CLAUDE_SETTINGS_PATH%" --debug-file "%CTC_CLAUDE_DEBUG_FILE%" %*
  ) else (
    "%PYTHON_EXE%" -m codex_to_claude.launcher --proxy-url "%ANTHROPIC_BASE_URL%" -- powershell -ExecutionPolicy Bypass -NoProfile -File "%CLAUDE_PS1%" %CTC_CLAUDE_DEFAULT_ARGS% --settings "%CLAUDE_SETTINGS_PATH%" %*
  )
  set "EXIT_CODE=%ERRORLEVEL%"
  goto shutdown
)

echo [claudex] failed to resolve Claude Code executable path.
set "EXIT_CODE=1"

:shutdown
if not defined EXIT_CODE set "EXIT_CODE=1"
exit /b %EXIT_CODE%
