"""Run a student's JavaScript in Node.js, away from their files."""

import os
import re
import shutil
import subprocess
import tempfile
import time
from functools import lru_cache
from pathlib import Path

from .windows import HIDDEN

LIMIT = 20_000


@lru_cache
def _node() -> tuple[str, str] | None:
    """Where Node.js is and what its permission switch is called."""
    path = shutil.which("node")
    if not path:
        return None
    try:
        help_text = subprocess.run([path, "--help"], capture_output=True, text=True, timeout=10, creationflags=HIDDEN).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for switch in ("--permission", "--experimental-permission"):
        if re.search(rf"^\s*{switch}\b", help_text, re.M):
            return path, switch
    return path, ""


def run_node(code: str, seconds: float = 8) -> dict:
    found = _node()
    if not found:
        return {"ok": False, "output": "Node.js is not installed. Get it free from https://nodejs.org and restart the assistant."}
    path, switch = found
    if not switch:
        return {"ok": False, "output": "This Node.js is too old to run code safely. Install version 20 or newer from https://nodejs.org"}
    # The permission switch keeps the code away from the student's files and other programs.
    with tempfile.TemporaryDirectory(prefix="nova-", ignore_cleanup_errors=True) as folder:
        folder = os.path.realpath(folder)
        file = Path(folder) / "program.js"
        file.write_text(code, encoding="utf-8")
        started = time.monotonic()
        with open(Path(folder) / "output.txt", "w+b") as out:
            process = subprocess.Popen(
                [path, switch, f"--allow-fs-read={folder}", "--max-old-space-size=256", str(file)],
                stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, cwd=folder, creationflags=HIDDEN,
                env={key: value for key, value in os.environ.items() if key.upper() in ("SYSTEMROOT", "PATH", "TEMP", "TMP")} | {"NO_COLOR": "1"},
            )  # fmt: skip
            timed_out = False
            while process.poll() is None:
                if time.monotonic() - started > seconds or out.seek(0, 2) > LIMIT * 50:
                    process.kill()
                    process.wait()
                    timed_out = True
                time.sleep(0.03)
            out.seek(0)
            text = out.read(LIMIT).decode("utf-8", "replace")
    text = text.replace(str(file), "program.js").replace(folder, "")
    text = re.sub(r"\(node:\d+\) .*[Ww]arning.*\n(?:\(Use `node.*\n)?", "", text)
    if timed_out:
        text += f"\nStopped. The program was still running after {seconds:g} seconds, or it printed too much."
    return {"ok": process.returncode == 0, "output": text.strip() or "(no output)", "seconds": round(time.monotonic() - started, 2)}
