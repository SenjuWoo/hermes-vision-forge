@echo off
REM Start the local vision server now (hidden). It also starts on the first
REM MCP/CLI call, frees its VRAM by itself after 10 idle minutes and reloads
REM on the next image; STOP-VISION.bat unloads it now. (install --autostart
REM adds a logon shortcut if you want it resident from sign-in.)
cd /d "%~dp0"
python hermes_vision.py start || py -3 hermes_vision.py start
pause
