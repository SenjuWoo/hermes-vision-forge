@echo off
REM Stop the local vision server and free its VRAM (the accurate model too).
REM It starts again on the next MCP/CLI vision call, or with START-VISION.bat.
REM Arguments go to `hermes_vision.py stop` (--help, --json). --help and
REM --version print and exit without stopping anything. The window pauses at
REM the end only for a double-click (no arguments, console input, and
REM HVF_NO_PAUSE unset). HERMES_VISION_PYTHON picks the interpreter.
setlocal
call :findpy || (
  echo Python 3.10+ was not found. Install it from https://www.python.org/downloads/ and re-run. 1>&2
  call :maybe_pause %*
  exit /b 1
)
if /i "%~1"=="--version" goto version
if /i "%~1"=="-V" goto version
if "%~1"=="/?" goto help
%PY% "%~dp0hermes_vision.py" stop %*
set "RC=%ERRORLEVEL%"
call :maybe_pause %*
exit /b %RC%

:version
%PY% "%~dp0hermes_vision.py" --version
exit /b %ERRORLEVEL%

:help
%PY% "%~dp0hermes_vision.py" stop --help
exit /b %ERRORLEVEL%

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
