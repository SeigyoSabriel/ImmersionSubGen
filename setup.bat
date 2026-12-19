@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo === YouTube Subtitle GUI - environment setup ===
echo.

where py >nul 2>nul
if errorlevel 1 (
    echo [ERROR] The Python launcher "py" was not found.
    echo         Install Python 3.11 from https://www.python.org/downloads/ and re-run this script.
    exit /b 1
)

rem --- create the Python 3.11 virtual environment (SubPlz requires Python <3.12) ---
if not exist ".venv\Scripts\python.exe" (
    echo Creating .venv with Python 3.11 ...
    py -3.11 -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Could not create a Python 3.11 virtual environment.
        echo         Install Python 3.11 from https://www.python.org/downloads/ and re-run this script.
        exit /b 1
    )
)
".venv\Scripts\python.exe" --version
echo.
echo Installing packages into .venv (this can take a while) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
rem Pin setuptools: newer releases break SubPlz's build (missing package error)
".venv\Scripts\python.exe" -m pip install "setuptools<=80.10.2"
if errorlevel 1 goto :fail
rem Pin torch: stable-ts (a SubPlz dependency) loads Silero VAD via torch.jit.load,
rem which torch 2.16 removed from the top-level API. Install before SubPlz so pip keeps it.
".venv\Scripts\python.exe" -m pip install "torch==2.15.0"
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install -U yt-dlp
if errorlevel 1 goto :fail
rem SubPlz is not on PyPI - install it straight from GitHub (master branch)
".venv\Scripts\python.exe" -m pip install "https://github.com/kanjieater/SubPlz/archive/refs/heads/master.zip"
if errorlevel 1 goto :fail

echo.
echo Checking prerequisites ...
where node >nul 2>nul
if errorlevel 1 (
    echo [WARNING] Node.js was not found on PATH. The ejs component of yt-dlp needs node 22 or newer.
    echo           Install it from https://nodejs.org/ and re-open the terminal before using the GUI.
) else (
    for /f "delims=" %%v in ('node --version') do set "NODEVER=%%v"
    echo Node.js: %NODEVER%  (ejs requires node 22 or newer)
)

where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo [WARNING] ffmpeg was not found on PATH. SubPlz requires it.
    echo           Install it, e.g.:  winget install Gyan.FFmpeg
) else (
    echo ffmpeg : OK
)

echo.
echo Setup complete. Start the GUI with run.bat
exit /b 0

:fail
echo.
echo [ERROR] Setup failed - see the messages above.
exit /b 1