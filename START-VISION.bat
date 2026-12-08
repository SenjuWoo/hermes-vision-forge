@echo off
REM Start the local vision server now (hidden). The logon autostart shortcut
REM does the same at sign-in. It frees its VRAM by itself after 10 idle
REM minutes and reloads on the next image; STOP-VISION.bat unloads it now.
cd /d "%~dp0"
python hermes_vision.py start || py -3 hermes_vision.py start
pause
