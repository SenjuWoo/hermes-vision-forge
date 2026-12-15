@echo off
REM The full Hermes-Vision-Forge CLI from any folder, same as
REM `python hermes_vision.py <command> [options]`; relative image paths stay
REM relative to the caller's folder. Start with: HERMES-VISION.cmd capabilities
REM Never pauses. HERMES_VISION_PYTHON picks the interpreter.
setlocal
call :findpy || (
  echo Python 3.10+ was not found. Install it from https://www.python.org/downloads/ and re-run. 1>&2
  exit /b 1
)
%PY% "%~dp0hermes_vision.py" %*
exit /b %ERRORLEVEL%

:findpy
if defined HERMES_VISION_PYTHON (
  set PY="%HERMES_VISION_PYTHON%"
  exit /b 0
)
for %%P in ("py -3" python python3) do (
  %%~P -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && (set "PY=%%~P" & exit /b 0)
)
exit /b 1
