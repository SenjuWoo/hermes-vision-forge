@echo off
REM Hermes-Vision-Forge one-click install.
REM Detects your GPU, downloads and verifies the local vision model and
REM the llama.cpp runtime, registers the vision tools with Claude Code / Codex / Grok / Kimi
REM (a client behind a toolbox aggregator keeps that route), starts the server
REM and runs a vision smoke test. Hermes image input keeps its provider's
REM vision (opt in later with: python hermes_vision.py configure --profiles NAME).
REM The model download is the longest step. Arguments go to
REM `hermes_vision.py install` (--dry-run prints the plan and changes nothing).
REM The window pauses at the end only for a double-click.
setlocal
call :findpy || (
  echo Python 3.10+ was not found. Install it from https://www.python.org/downloads/ and re-run. 1>&2
  call :maybe_pause %*
  exit /b 1
)
%PY% "%~dp0hermes_vision.py" install %*
set "RC=%ERRORLEVEL%"
echo.
echo Local vision runs on demand: AI apps reach it through the vision_* MCP tools
echo (restart them or start a new chat) and any shell through hermes_vision.py.
echo Hermes keeps its provider's vision unless you run: python hermes_vision.py configure
echo Check the setup any time with: python hermes_vision.py doctor
call :maybe_pause %*
exit /b %RC%

:maybe_pause
if not "%~1"=="" exit /b 0
if defined HVF_NO_PAUSE exit /b 0
%PY% -c "import ctypes, msvcrt, sys; m = ctypes.c_ulong(); sys.exit(0 if ctypes.windll.kernel32.GetConsoleMode(msvcrt.get_osfhandle(0), ctypes.byref(m)) else 1)" >nul 2>nul || exit /b 0
pause
exit /b 0

:findpy
if defined HERMES_VISION_PYTHON (
  set PY="%HERMES_VISION_PYTHON%"
  exit /b 0
)
for %%P in ("py -3" python python3) do (
  %%~P -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && (set "PY=%%~P" & exit /b 0)
)
exit /b 1
