@echo off
REM Hermes-Vision-Forge one-click install.
REM Detects your GPU, downloads and verifies the local vision model and
REM the llama.cpp runtime, starts the local vision server, registers the vision tools with Claude Code / Codex / Grok / Kimi,
REM and runs a vision smoke test. Hermes image input keeps its provider's
REM vision (opt in later with: python hermes_vision.py configure --profiles NAME).
REM The model download is the longest step.
setlocal
cd /d "%~dp0"
call :findpy || (
  echo Python 3.10+ was not found. Install it from https://www.python.org/downloads/ and re-run.
  pause
  exit /b 1
)
%PY% hermes_vision.py install %*
echo.
echo If the smoke test passed, start a NEW Hermes chat (and restart other AI apps)
echo and attach an image - vision now runs on your own GPU.
pause
exit /b

:findpy
for %%P in ("py -3" python python3) do (
  %%~P -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && (set "PY=%%~P" & exit /b 0)
)
exit /b 1
