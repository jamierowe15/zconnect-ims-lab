"""Shared plumbing: where the simulated system keeps its state, JSON helpers, SYSLOG.

Everything the lab "installs" lives under one folder (default: .zos/ in the repo,
override with the ZLAB_HOME environment variable). Delete it, or run
`python -m zlab reset`, to get a clean system back.
"""
import json
import os
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def home() -> Path:
    p = Path(os.environ.get("ZLAB_HOME", REPO / ".zos"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def sub(*parts) -> Path:
    p = home().joinpath(*parts)
    p.mkdir(parents=True, exist_ok=True)
    return p


def load(name: str, default):
    f = home() / name
    for attempt in range(40):
        if not f.exists():
            return default
        try:
            with open(f, encoding="utf-8") as fh:
                return json.load(fh)
        except (PermissionError, json.JSONDecodeError):   # caught mid-replace by another process: retry
            time.sleep(0.05)
    with open(f, encoding="utf-8") as fh:
        return json.load(fh)


def save(name: str, data) -> None:
    f = home() / name
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(f.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
    for attempt in range(40):           # Windows refuses to replace a file another process has open
        try:
            os.replace(tmp, f)
            return
        except PermissionError:
            time.sleep(0.05)
    os.replace(tmp, f)


def syslog(msgid: str, text: str, system: str = "SYSA") -> str:
    """Write one line to the simulated SYSLOG, z/OS style: time, system, message id, text."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {system:<4} {msgid:<9} {text}"
    with open(home() / "syslog.log", "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    return line


def tail_syslog(n: int = 20, grep: str = "") -> list:
    f = home() / "syslog.log"
    if not f.exists():
        return []
    lines = f.read_text(encoding="utf-8").splitlines()
    if grep:
        lines = [l for l in lines if grep.upper() in l.upper()]
    return lines[-n:]
