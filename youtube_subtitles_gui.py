"""YouTube Subtitle Downloader & Transcriber.

A small tkinter GUI that automates this manual command-line workflow:

    yt-dlp "{url}" -f m4a --paths "./Temp/" --js-runtimes node --remote-components ejs:github
    subplz gen -d Temp --model {model} --overwrite-cache
    del /q Temp\\*.m4a
    move ".\\Temp\\*.srt" ".\\Processed\\"

Environment (created by setup.bat):
  * .venv        - Python 3.11 virtual environment with yt-dlp and SubPlz installed.
                   SubPlz requires Python <3.12, so the whole toolchain lives in this
                   venv, independent of the system Python installation.
  * Node.js >=22 - required on PATH for yt-dlp's ejs remote component (--js-runtimes node).
  * ffmpeg       - required on PATH by SubPlz.

Usage:
    run.bat                                            (recommended)
    .venv\\Scripts\\pythonw.exe youtube_subtitles_gui.py

The GUI itself only needs tkinter, so it also starts from any other Python;
the yt-dlp / subplz executables are picked up from .venv automatically.
"""
from __future__ import annotations

import os
import platform
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox, ttk

APP_TITLE = "YouTube Subtitle Downloader & Transcriber"
BASE_DIR = Path(__file__).resolve().parent
TEMP_DIR = BASE_DIR / "Temp"
PROCESSED_DIR = BASE_DIR / "Processed"

# ANSI escape sequences (colour codes, cursor moves) emitted by rich-based CLIs such as SubPlz.
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def child_env() -> dict:
    """Environment for the pipeline's child processes (yt-dlp, subplz).

    Forces UTF-8 stdio in Python children. Without this they inherit the console code page
    (cp932 on Japanese Windows) and crash with UnicodeEncodeError when printing characters
    that code page cannot encode - e.g. SubPlz's emoji output.
    """
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def clean_output_line(line: str) -> str:
    """Strip ANSI escape sequences from one line of child-process output."""
    return ANSI_RE.sub("", line)

MODELS = ("turbo", "large-v3", "large-v3-turbo", "small", "tiny")
DEFAULT_MODEL = "turbo"
IS_WINDOWS = os.name == "nt"


class PipelineError(Exception):
    """Raised when a pipeline step fails or is cancelled."""


# --------------------------------------------------------------------------- #
# Environment helpers
# --------------------------------------------------------------------------- #
def _candidate_cli_dirs() -> list[Path]:
    """Directories that may contain the yt-dlp / subplz executables, in order."""
    dirs: list[Path] = []
    # 1) Project-local venv created by setup.bat
    dirs.append(BASE_DIR / ".venv" / ("Scripts" if IS_WINDOWS else "bin"))
    # 2) The venv this script is currently running from (if any)
    exe_dir = Path(sys.executable).resolve().parent
    if exe_dir.name in ("Scripts", "bin"):
        dirs.append(exe_dir)
    out: list[Path] = []
    seen: set[str] = set()
    for d in dirs:
        key = str(d).lower()
        if d.is_dir() and key not in seen:
            seen.add(key)
            out.append(d)
    return out


def find_cli(name: str) -> str | None:
    """Locate a CLI executable (yt-dlp / subplz) in the venv or on PATH."""
    suffixes = (".exe", ".cmd", "") if IS_WINDOWS else ("",)
    for d in _candidate_cli_dirs():
        for suffix in suffixes:
            p = d / f"{name}{suffix}"
            if p.is_file():
                return str(p)
    return shutil.which(name)


def check_node() -> tuple[str | None, int | None]:
    """Return (node executable path, major version) or (None, None)."""
    exe = shutil.which("node")
    if not exe:
        return None, None
    try:
        out = subprocess.run(
            [exe, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            **({"creationflags": subprocess.CREATE_NO_WINDOW} if IS_WINDOWS else {}),
        ).stdout.strip()
        m = re.match(r"v(\d+)\.", out)
        return exe, (int(m.group(1)) if m else None)
    except Exception:
        return exe, None


def check_ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


# --------------------------------------------------------------------------- #
# File operations (mirrors: del /q Temp\\*.m4a  +  move ".\\Temp\\*.srt" ".\\Processed\\")
# --------------------------------------------------------------------------- #
def remove_audio_files(temp_dir: Path) -> tuple[int, list[str]]:
    """Delete *.m4a files from temp_dir. Returns (count removed, error strings)."""
    removed = 0
    errors: list[str] = []
    for f in sorted(temp_dir.glob("*.m4a")):
        try:
            f.unlink()
            removed += 1
        except OSError as e:
            errors.append(f"{f.name}: {e}")
    return removed, errors


def move_subtitles(temp_dir: Path, processed_dir: Path) -> tuple[list[str], list[str]]:
    """Move *.srt files from temp_dir to processed_dir (existing files are replaced).

    Returns (moved file names, error strings).
    """
    moved: list[str] = []
    errors: list[str] = []
    for f in sorted(temp_dir.glob("*.srt")):
        dest = processed_dir / f.name
        try:
            if dest.exists():
                dest.unlink()
            f.rename(dest)
            moved.append(f.name)
        except OSError as e:
            errors.append(f"{f.name}: {e}")
    return moved, errors


# --------------------------------------------------------------------------- #
# GUI
# --------------------------------------------------------------------------- #
class App:
    POLL_MS = 100

    def __init__(self, root: tk.Tk):
        self.root = root
        root.title(APP_TITLE)
        root.geometry("780x560")
        root.minsize(640, 420)

        self._queue: queue.Queue[tuple] = queue.Queue()
        self._proc: subprocess.Popen | None = None
        self._cancel = threading.Event()
        self._worker: threading.Thread | None = None
        self._yt_dlp = find_cli("yt-dlp")
        self._subplz = find_cli("subplz")

        self._build_ui()
        self._set_status("Ready")
        root.after(self.POLL_MS, self._poll_queue)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._diagnose()

    # ------------------------------ UI setup ------------------------------ #
    def _build_ui(self) -> None:
        pad = {"padx": 8, "pady": 4}

        # --- status bar (packed first so it sits at the very bottom) -------
        self.status_var = tk.StringVar(value="Ready")
        status_bar = ttk.Frame(self.root)
        status_bar.pack(side="bottom", fill="x")
        self.status_label = ttk.Label(status_bar, textvariable=self.status_var, padding=(8, 3))
        self.status_label.pack(side="left")
        ttk.Separator(self.root, orient="horizontal").pack(side="bottom", fill="x")

        # --- top controls ---------------------------------------------------
        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)

        row1 = ttk.Frame(top)
        row1.pack(fill="x", pady=(0, 6))
        ttk.Label(row1, text="YouTube URL:").pack(side="left")
        self.url_var = tk.StringVar()
        url_entry = ttk.Entry(row1, textvariable=self.url_var)
        url_entry.pack(side="left", fill="x", expand=True, padx=(8, 0))
        url_entry.bind("<Return>", lambda _e: self.on_transcribe())

        row2 = ttk.Frame(top)
        row2.pack(fill="x")
        ttk.Label(row2, text="SubPlz model:").pack(side="left")
        self.model_var = tk.StringVar(value=DEFAULT_MODEL)
        ttk.Combobox(
            row2,
            textvariable=self.model_var,
            values=list(MODELS),
            state="readonly",
            width=18,
        ).pack(side="left", padx=(8, 0))

        btns = ttk.Frame(self.root)
        btns.pack(fill="x", **pad)
        self.btn_transcribe = ttk.Button(btns, text="Transcribe", command=self.on_transcribe)
        self.btn_transcribe.pack(side="left")
        self.btn_view = ttk.Button(btns, text="View Files", command=self.on_view_files)
        self.btn_view.pack(side="left", padx=(8, 0))
        self.btn_cancel = ttk.Button(btns, text="Cancel", command=self.on_cancel, state="disabled")
        self.btn_cancel.pack(side="left", padx=(8, 0))

        # --- log area --------------------------------------------------------
        logframe = ttk.Frame(self.root)
        logframe.pack(fill="both", expand=True, **pad)
        mono = tkfont.nametofont("TkFixedFont")
        self.log_text = tk.Text(logframe, state="disabled", wrap="word", font=mono)
        sb = ttk.Scrollbar(logframe, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log_text.pack(fill="both", expand=True)
        self.log_text.tag_configure("ts", foreground="gray50")
        self.log_text.tag_configure("cmd", foreground="#0a69da")
        self.log_text.tag_configure("warn", foreground="#b26a00")
        self.log_text.tag_configure("error", foreground="#cf222e")

    # ------------------------------ logging ------------------------------- #
    def log(self, msg: str, level: str = "info") -> None:
        """Thread-safe: enqueue a line for the log view."""
        self._queue.put(("log", datetime.now().strftime("%H:%M:%S"), msg, level))

    def _poll_queue(self) -> None:
        try:
            while True:
                item = self._queue.get_nowait()
                kind = item[0]
                if kind == "log":
                    _, ts, msg, level = item
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", f"[{ts}] ", "ts")
                    self.log_text.insert("end", msg + "\n", level)
                    self.log_text.configure(state="disabled")
                    self.log_text.see("end")
                elif kind == "status":
                    self._set_status(item[1], item[2] if len(item) > 2 else None)
                elif kind == "worker-done":
                    self._set_working_ui(False)
        except queue.Empty:
            pass
        self.root.after(self.POLL_MS, self._poll_queue)

    def _set_status(self, text: str, color: str | None = None) -> None:
        self.status_var.set(text)
        if color is not None:
            self.status_label.configure(foreground=color)

    def _set_working_ui(self, working: bool) -> None:
        self.btn_transcribe.configure(state="disabled" if working else "normal")
        self.btn_cancel.configure(state="normal" if working else "disabled")

    # --------------------------- startup checks ---------------------------- #
    def _diagnose(self) -> None:
        self.log(f"Base directory: {BASE_DIR}")
        self.log(f"GUI running on Python {sys.version.split()[0]} ({sys.executable})")

        if self._yt_dlp:
            self.log(f"yt-dlp   : {self._yt_dlp}")
        else:
            self.log("yt-dlp   : NOT FOUND - run setup.bat (installs it into .venv)", "error")
        if self._subplz:
            self.log(f"SubPlz   : {self._subplz}")
        else:
            self.log("SubPlz   : NOT FOUND - run setup.bat (installs it from GitHub into .venv)", "error")

        node_exe, node_major = check_node()
        if node_exe is None:
            self.log("Node.js  : NOT FOUND on PATH - required for yt-dlp's ejs component (node >= 22)", "error")
        elif node_major is not None and node_major < 22:
            self.log(f"Node.js  : v{node_major} found, but the ejs component requires node >= 22", "warn")
        else:
            self.log(f"Node.js  : {node_exe}")

        if check_ffmpeg() is None:
            self.log("ffmpeg   : NOT FOUND on PATH - required by SubPlz", "error")
        else:
            self.log("ffmpeg   : OK")

        if not (self._yt_dlp and self._subplz):
            self.btn_transcribe.configure(state="disabled")

    # ------------------------------ actions ------------------------------- #
    def on_transcribe(self) -> None:
        url = self.url_var.get().strip()
        model = self.model_var.get().strip() or DEFAULT_MODEL
        if not re.match(r"^https?://\S+$", url, re.IGNORECASE):
            messagebox.showwarning(
                APP_TITLE,
                "Please enter a valid YouTube URL (starting with http:// or https://).",
            )
            return
        if not (self._yt_dlp and self._subplz):
            messagebox.showerror(APP_TITLE, "yt-dlp / SubPlz were not found.\nRun setup.bat first.")
            return

        self._cancel.clear()
        self._set_working_ui(True)
        self._set_status("Working ...", "#0a69da")
        t = threading.Thread(target=self._run_pipeline, args=(url, model), daemon=True)
        self._worker = t
        t.start()

    def on_cancel(self) -> None:
        self._cancel.set()
        self.log("Cancellation requested ...", "warn")
        proc = self._proc
        if proc is not None and proc.poll() is None:
            self._kill(proc)

    def on_view_files(self) -> None:
        PROCESSED_DIR.mkdir(exist_ok=True)
        try:
            if IS_WINDOWS:
                os.startfile(str(PROCESSED_DIR))  # type: ignore[attr-defined]
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", str(PROCESSED_DIR)])
            else:
                subprocess.Popen(["xdg-open", str(PROCESSED_DIR)])
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP_TITLE, f"Could not open the Processed folder:\n{e}")

    def on_close(self) -> None:
        self._cancel.set()
        proc = self._proc
        if proc is not None and proc.poll() is None:
            self._kill(proc)
        self.root.destroy()

    # ------------------------------ pipeline ------------------------------- #
    def _run_pipeline(self, url: str, model: str) -> None:
        try:
            TEMP_DIR.mkdir(exist_ok=True)
            PROCESSED_DIR.mkdir(exist_ok=True)

            # Step 1 - download the audio (m4a) with yt-dlp + ejs
            self._step(
                "Step 1/4 - Downloading audio (yt-dlp)",
                [
                    self._yt_dlp, url,
                    "-f", "m4a",
                    "--paths", str(TEMP_DIR),
                    "--js-runtimes", "node",
                    "--remote-components", "ejs:github",
                    "--no-progress",  # keeps the GUI log readable; remove if you want progress spam
                ],
            )

            # Step 2 - transcribe with SubPlz
            self._step(
                f"Step 2/4 - Generating subtitles (subplz, model: {model})",
                [self._subplz, "gen", "-d", str(TEMP_DIR), "--model", model, "--overwrite-cache"],
            )

            # Step 3 - clean up the downloaded audio
            removed, errors = remove_audio_files(TEMP_DIR)
            for e in errors:
                self.log(f"Could not delete {e}", "warn")
            self.log(f"Step 3/4 - Removed {removed} audio file(s) from Temp/")

            # Step 4 - move the new subtitle files into Processed/
            moved, errors = move_subtitles(TEMP_DIR, PROCESSED_DIR)
            for e in errors:
                self.log(f"Could not move {e}", "error")
            leftovers = [p.name for p in TEMP_DIR.iterdir()]
            if leftovers:
                self.log("Left behind in Temp/: " + ", ".join(leftovers), "warn")
            if not moved:
                raise PipelineError("No .srt files were produced in Temp/ - nothing to move.")
            self.log(f"Step 4/4 - Moved {len(moved)} subtitle file(s) to Processed/: " + ", ".join(moved))
            self._queue.put(("status", "Done", "#1a7f37"))
        except PipelineError as e:
            self.log(str(e), "error")
            self._queue.put(("status", "Failed", "#cf222e"))
        except Exception as e:  # noqa: BLE001
            self.log(f"Unexpected error: {e}", "error")
            self._queue.put(("status", "Failed", "#cf222e"))
        finally:
            self._queue.put(("worker-done",))

    def _step(self, label: str, cmd: list[str]) -> None:
        if self._cancel.is_set():
            raise PipelineError("Cancelled.")
        self.log(f">>> {label}")
        shown = " ".join(f'"{c}"' if (" " in c or '"' in c) else c for c in cmd)
        self.log("$ " + shown, "cmd")

        kwargs: dict = {}
        if IS_WINDOWS:
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW  # no console flash
        else:
            kwargs["start_new_session"] = True
        if IS_WINDOWS and cmd[0].lower().endswith((".cmd", ".bat")):
            kwargs["shell"] = True

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(BASE_DIR),
            env=child_env(),  # children print UTF-8 regardless of the console code page
            **kwargs,
        )
        self._proc = proc
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                if self._cancel.is_set():
                    self._kill(proc)
                    break
                self.log(clean_output_line(line.rstrip("\r\n")))
            proc.wait()
        finally:
            self._proc = None

        if self._cancel.is_set():
            raise PipelineError(f"Cancelled: {label}")
        if proc.returncode != 0:
            raise PipelineError(f"{label} failed with exit code {proc.returncode}.")

    @staticmethod
    def _kill(proc: subprocess.Popen) -> None:
        """Kill a child process together with its whole process tree."""
        try:
            if IS_WINDOWS:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            else:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass


def main() -> None:
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()