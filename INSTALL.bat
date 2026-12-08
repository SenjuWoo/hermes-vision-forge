@echo off
REM Hermes-Vision-Forge one-click install.
REM Double-click: detects your GPU, downloads the model, installs Ollama if
REM needed, imports the uncensored vision model, wires every Hermes profile,
REM and runs a vision smoke test. Longest step is the model download.
cd /d "%~dp0"
where python >nul 2>nul || set "PATH=%LOCALAPPDATA%\Programs\Python\Python314;%PATH%"
python hermes_vision.py install
echo.
echo Done. If the smoke test passed, restart your Hermes chats (new session)
echo and attach an image - vision now runs on your own GPU, locally.
pause
