"""Repro/verification for the SubPlz cp932 UnicodeEncodeError bug and fix."""
import os
import subprocess

PY = r".venv\Scripts\python.exe"
CODE = "import sys; print('ENC=' + sys.stdout.encoding); print('\U0001f988 test')"


def run(label, set_fix):
    env = os.environ.copy()
    env.pop("PYTHONIOENCODING", None)
    if set_fix:
        env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.Popen(
        [PY, "-c", CODE],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    out, _ = p.communicate(timeout=30)
    print(f"--- {label}: exit={p.returncode}")
    for line in out.splitlines():
        print("   |", line)


print("PYTHONIOENCODING inherited from my env:", os.environ.get("PYTHONIOENCODING"))
run("WITHOUT fix (current GUI behaviour)", set_fix=False)
run("WITH fix  (PYTHONIOENCODING=utf-8)", set_fix=True)
