#!/usr/bin/env bash
# YouTube Subtitle GUI - launcher (macOS / Linux)
# Mirrors run.bat: starts the GUI from .venv.
cd "$(dirname "$0")" || exit 1

if [ ! -x ".venv/bin/python" ]; then
    echo "The .venv environment was not found - run ./setup.sh first."
    exit 1
fi

# Prefer pythonw when available (macOS: launches without a terminal window);
# fall back to plain python (Linux usually has no pythonw).
PY=".venv/bin/python"
[ -x ".venv/bin/pythonw" ] && PY=".venv/bin/pythonw"

exec "$PY" youtube_subtitles_gui.py
