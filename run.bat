@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo The .venv environment was not found - run setup.bat first.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" youtube_subtitles_gui.py