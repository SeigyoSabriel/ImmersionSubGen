"""End-to-end pipeline test using the real GUI code (App._step) without opening a window.

Mirrors exactly what youtube_subtitles_gui.py does when Transcribe is clicked:
  1. yt-dlp download of m4a audio
  2. subplz gen transcription
  3. delete *.m4a from Temp/
  4. move *.srt to Processed/
"""
import importlib.util
import os
import threading
import time

# This shell's PATH is stale (session predates the installs); the live system PATH has:
extra = r"C:\Users\Seigyo\Documents\Condenser\utils\ffmpeg;C:\Program Files\nodejs"
os.environ["PATH"] = extra + os.pathsep + os.environ.get("PATH", "")

# Mimic a clean Explorer launch of run.bat: drop the unsloth-studio PYTHONPATH so it
# cannot shadow packages inside the venv's children.
for k in list(os.environ):
    if k.startswith("PYTHONPATH"):
        del os.environ[k]

spec = importlib.util.spec_from_file_location("gui", "youtube_subtitles_gui.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

URL = "https://www.youtube.com/watch?v=o7fFrcnjj1Y"
MODEL = "turbo"


class Dummy:
    """Stands in for the App instance: _step only needs log/_cancel/_proc."""

    _cancel = threading.Event()
    _proc = None

    def log(self, msg: str, level: str = "info") -> None:
        print(f"[{level}] {msg}", flush=True)


d = Dummy()
yt_dlp = m.find_cli("yt-dlp")
subplz = m.find_cli("subplz")
print("yt-dlp:", yt_dlp, flush=True)
print("subplz:", subplz, flush=True)
assert yt_dlp and subplz, "CLIs not found - run setup.bat"

import sys

t0 = time.time()
try:
    m.App._step(
        d,
        "Step 1/4 - Downloading audio (yt-dlp)",
        [
yt_dlp, URL, "-f", "m4a", "--paths", str(m.TEMP_DIR),
         "--js-runtimes", "node", "--remote-components", "ejs:github", "--no-progress"],
    )
    m.App._step(
        d,
        f"Step 2/4 - Generating subtitles (subplz, model: {MODEL})",
        [subplz, "gen", "-d", str(m.TEMP_DIR), "--model", MODEL, "--overwrite-cache"],
    )
except m.PipelineError as e:
    # Same behaviour as the GUI: stop on failure, leave Temp/ intact for inspection.
    print(f"E2E FAILED (Temp/ left intact): {e}", flush=True)
    sys.exit(1)

removed, errs = m.remove_audio_files(m.TEMP_DIR)
print(f"Step 3/4 - removed {removed} m4a file(s); errors={errs}", flush=True)
moved, errs = m.move_subtitles(m.TEMP_DIR, m.PROCESSED_DIR)
print(f"Step 4/4 - moved {[p.name for p in moved]}; errors={errs}", flush=True)
leftovers = [p.name for p in m.TEMP_DIR.iterdir()]
print("Temp/ leftovers:", leftovers, flush=True)
if not leftovers and moved:
    print(f"E2E OK - total {time.time() - t0:.0f}s", flush=True)
else:
    print("E2E INCOMPLETE", flush=True)
    sys.exit(1)
