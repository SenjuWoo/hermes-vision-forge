@echo off
REM Stop the local vision server and free its VRAM. Hermes images fail until it
REM runs again (START-VISION.bat, the logon autostart, or any MCP vision call).
cd /d "%~dp0"
python hermes_vision.py stop || py -3 hermes_vision.py stop
pause
