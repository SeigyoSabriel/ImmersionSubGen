#!/usr/bin/env bash
# YouTube Subtitle GUI - environment setup (macOS / Linux)
# Mirrors setup.bat: creates .venv with Python 3.11 and installs yt-dlp + SubPlz.
set -u
cd "$(dirname "$0")" || exit 1

echo "=== YouTube Subtitle GUI - environment setup ==="
echo

fail() {
    echo
    echo "[ERROR] Setup failed - see the messages above."
    exit 1
}

# --- find a Python 3.11 (SubPlz requires Python >=3.10,<3.12; 3.11 is the target) ---
PY=""
for cand in python3.11 python3 python; do
    if command -v "$cand" >/dev/null 2>&1; then
        ver=$("$cand" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null) || continue
        major=${ver%%.*}
        minor=${ver#*.}
        if [ "$major" = "3" ] && [ "$minor" = "11" ]; then
            PY=$cand
            break
        fi
    fi
done

if [ -z "$PY" ]; then
    echo "[ERROR] Python 3.11 was not found on PATH."
    echo "        SubPlz requires Python >= 3.11 and < 3.12."
    echo "        macOS:  brew install python@3.11"
    echo "        Linux:  install python3.11 (distro package, pyenv, or uv)"
    exit 1
fi

# --- create the Python 3.11 virtual environment ---
if [ ! -x ".venv/bin/python" ]; then
    echo "Creating .venv with $PY ($($PY --version 2>&1)) ..."
    "$PY" -m venv .venv || fail
fi
VENV_PY=".venv/bin/python"
"$VENV_PY" --version
echo
echo "Installing packages into .venv (this can take a while) ..."
"$VENV_PY" -m pip install --upgrade pip >/dev/null
# Pin setuptools: newer releases break SubPlz's build (missing package error)
"$VENV_PY" -m pip install "setuptools<=80.10.2" || fail
# Pin torch: stable-ts (a SubPlz dependency) loads Silero VAD via torch.jit.load,
# which torch 2.16 removed from the top-level API. Install before SubPlz so pip keeps it.
# NOTE (Linux): the default PyPI wheel bundles NVIDIA CUDA libraries (~2 GB).
# Without an NVIDIA GPU, replace the next line with:
#   "$VENV_PY" -m pip install "torch==2.15.0" --index-url https://download.pytorch.org/whl/cpu
"$VENV_PY" -m pip install "torch==2.15.0" || fail
"$VENV_PY" -m pip install -U yt-dlp || fail
# SubPlz is not on PyPI - install it straight from GitHub (master branch)
"$VENV_PY" -m pip install "https://github.com/kanjieater/SubPlz/archive/refs/heads/master.zip" || fail

echo
echo "Checking prerequisites ..."
if command -v node >/dev/null 2>&1; then
    echo "Node.js: $(node --version)  (ejs requires node 22 or newer)"
else
    echo "[WARNING] Node.js was not found on PATH. The ejs component of yt-dlp needs node 22 or newer."
    echo "          Install it from https://nodejs.org/ and re-open the terminal before using the GUI."
fi

if command -v ffmpeg >/dev/null 2>&1; then
    echo "ffmpeg : OK"
else
    echo "[WARNING] ffmpeg was not found on PATH. SubPlz requires it."
    echo "          macOS: brew install ffmpeg   |   Debian/Ubuntu: sudo apt install ffmpeg"
fi

echo
echo "Setup complete. Start the GUI with ./run.sh"
exit 0
