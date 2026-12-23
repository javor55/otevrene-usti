"""A changed configuration without a command on the server.

The configuration is read once, at a process's start. When its file changes, the web (the button
„Použít změny“ in /admin) and the scheduler (by itself, within a minute) replace themselves with a
fresh process of the same command, `os.execv`: same PID, same container, so it works under
docker-compose as well as under systemd or by hand, and needs no right to restart anything.

`zkouska` first starts the new configuration aside, in its own process; one that would not start
never replaces a running one.
"""

import logging
import os
import re
import subprocess
import sys

from . import config

log = logging.getLogger(__name__)

server = None               # the running uvicorn.Server (petka.cli.serve); None = not ours to restart
_znovu = False


def zmenena() -> bool:
    """Is the file different from the configuration this process runs?"""
    return config.otisk() != config.otisk_behu()


def zkouska(modul: str, timeout: int = 60) -> str | None:
    """Would `modul` start with the file as it is now? None, or why not."""
    try:
        r = subprocess.run([sys.executable, "-c", f"import {modul}"], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return f"zkušební start neskončil do {timeout} s"
    if r.returncode == 0:
        return None
    lines = [x for x in r.stderr.splitlines() if x.strip()]
    log.warning("nová konfigurace nejde spustit (%s): %s", modul, "\n".join(lines[-15:]))
    # the exception itself, which may take more lines (YAML shows the place), without the traceback
    start = next((i for i in range(len(lines) - 1, -1, -1) if re.match(r"[\w.]+(Error|Exception|Exit)\b", lines[i])), -1)
    return config.bez_hodnot(" ".join(" ".join(lines[start:]).split()))[:500] if lines else f"kód {r.returncode}"


def nahradit(**env: str):
    """Become a new process of the same command. Does not return."""
    logging.shutdown()
    sys.stdout.flush(), sys.stderr.flush()
    os.execve(sys.executable, [sys.executable, "-m", "petka.cli", *sys.argv[1:]], {**os.environ, **env})


def pozadat() -> None:
    """The web: finish the requests being served and start again (petka.cli.serve does the rest)."""
    global _znovu
    _znovu = True
    server.should_exit = True


def vyzadano() -> bool:
    return _znovu
