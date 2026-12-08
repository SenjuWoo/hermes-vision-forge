@echo off
REM Start the local vision server now (hidden). The logon autostart shortcut
REM installed by INSTALL.bat does the same thing at sign-in. Hermes loads
REM images through this server; run STOP-VISION.bat to free the VRAM.
cd /d "%~dp0"
python hermes_vision.py start
pause
