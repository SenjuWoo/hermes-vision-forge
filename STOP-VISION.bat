@echo off
REM Unload the vision model to free VRAM. Hermes reloads it on the next image.
cd /d "%~dp0"
python hermes_vision.py stop
pause
