"""Reading and writing the small files that the page and Claude's commands share."""
import json
import os
import sys
import threading
import time
from pathlib import Path

PATIENCE = 5  # seconds


def utf8() -> None:
    """Windows prints in an older encoding, which stops at an arrow, an emoji or many languages."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")


def patient(act, *args):
    """Windows refuses to replace a file while another program reads it, and the other way round. It takes a moment."""
    limit = time.monotonic() + PATIENCE
    while True:
        try:
            return act(*args)
        except PermissionError:
            if os.name != "nt" or time.monotonic() > limit:
                raise
            time.sleep(0.01)


def load(path: Path, default: str = "") -> str:
    try:
        return patient(lambda: path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def save(path: Path, text: str) -> None:
    """The file is always whole: the old text or the new one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}")
    part.write_text(text, encoding="utf-8")
    try:
        patient(os.replace, part, path)
    except OSError:
        part.unlink(missing_ok=True)
        raise


def read(path: Path, default=None):
    text = load(path)
    return json.loads(text) if text else default


def write(path: Path, data) -> None:
    save(path, json.dumps(data, indent=1, ensure_ascii=False))
