# YouTube Subtitle Downloader & Transcriber

<img width="782" height="592" alt="image" src="https://github.com/user-attachments/assets/4cc45f71-0735-436f-a9aa-533e92b370e2" />

GUI automation for the manual `yt-dlp` + `SubPlz` workflow:

1. Download the video audio as `m4a` with **yt-dlp** (using the `ejs:github` remote component, JS runtime `node`)
2. Transcribe it to `.srt` with **SubPlz** (`gen -d Temp --model <model> --overwrite-cache`)
3. Delete the temporary audio files (`Temp\*.m4a`)
4. Move the new subtitles into `Processed/`

## Requirements

| Requirement | Why |
|---|---|
| **Python 3.11** (from python.org) | SubPlz requires Python `>=3.10,<3.12`; everything is installed into a project-local `.venv`, independent of your system Python |
| **Node.js >= 22** on PATH | JS runtime for yt-dlp's ejs remote component (`--js-runtimes node`) |
| **ffmpeg** on PATH | Required by SubPlz (audio decoding) |

## Setup (one time)

1. Install Python 3.11 if you don't have it: <https://www.python.org/downloads/>
2. Install Node.js 22+ if you don't have it: <https://nodejs.org/>
3. Install ffmpeg if you don't have it, e.g. `winget install Gyan.FFmpeg`
4. Run the setup script for your platform:
   - **Windows:** double-click **`setup.bat`** (or run it in a terminal)
   - **macOS / Linux:** `./setup.sh`

   It creates `.venv` with Python 3.11 and installs `yt-dlp` + SubPlz (from GitHub) into it.

## Usage

Start the GUI:

- **Windows:** double-click **`run.bat`**
- **macOS / Linux:** `./run.sh`

- Paste the YouTube URL, pick a model (`turbo`, `large-v3`, `large-v3-turbo`, `small`, `tiny`)
- **Transcribe** runs the whole pipeline; all output is streamed into the log pane
- **View Files** opens the `Processed/` folder in Explorer
- **Cancel** kills the current step (including child processes like node)

## Layout

```
.
├── youtube_subtitles_gui.py   # the GUI
├── setup.bat / setup.sh        # one-time environment setup (.venv + yt-dlp + SubPlz)
├── run.bat  / run.sh           # starts the GUI from .venv
├── Temp\                      # working directory (m4a in, srt out) - auto-created
└── Processed\                 # finished .srt files land here
```

## Notes

- The GUI runs the exact same commands you used manually; the only addition is yt-dlp's
  `--no-progress` flag so the log stays readable (remove it in `youtube_subtitles_gui.py`
  if you want the progress bars).
- If a subtitle file with the same name already exists in `Processed/`, it is replaced.
- The first run of each SubPlz model downloads the whisper model into the Hugging Face
  cache (`%USERPROFILE%\.cache\huggingface`) - that part can take a while.
- If run.sh fails to start on Mac/Linux, run `brew install python-tk@3.11`
