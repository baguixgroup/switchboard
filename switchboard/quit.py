"""Quit Tiwizi on this computer: every window, Laith, the menu-bar app, the agent and a hub, all at once.

Nothing starts them again until you log in or open Tiwizi. Only this Tiwizi's own programs are stopped:
processes of the current user whose program is inside the Tiwizi app (or, from source, this Python's
`-m switchboard` / `tiwizi` commands).
"""
from __future__ import annotations

import contextlib
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from .paths import appimage, is_frozen, os_family

KINDS = ("hub", "agent", "tray")


def _markers() -> list[str]:
    """Command-line beginnings that identify this Tiwizi's programs."""
    exe = Path(sys.executable)
    if is_frozen():
        if os_family() == "macos":
            apps = [p for p in exe.parents if p.suffix == ".app"]
            return [str(apps[-1]) + "/"] if apps else [str(exe.parent) + "/"]  # Tiwizi.app, Laith.app inside it
        return [str(exe.parent) + os.sep]
    found = [f"{sys.executable} -m switchboard"]
    if os_family() == "windows":
        found.append(f"{exe.with_name('pythonw.exe')} -m switchboard")  # background services run without a console
    for name in ("tiwizi", "tazrivo", "switchboard", "tiwizi.exe", "tazrivo.exe", "switchboard.exe"):
        script = exe.parent / name
        if script.exists():
            found.append(str(script))
    return found


def _appimage_program() -> str:
    """Where the program sits inside this Tiwizi's AppImage (usr/lib/tiwizi/tiwizi), or ''."""
    if appimage() is None:
        return ""
    return Path(sys.executable).resolve().relative_to(Path(os.environ["APPDIR"]).resolve()).as_posix()


def _ours(command: str, markers: list[str], appimage_program: str = "") -> bool:
    cmd = command.strip().replace('"', "")
    if os_family() == "windows":
        cmd = cmd.lower()
        return any(cmd.startswith(m.lower()) for m in markers)
    if any(cmd.startswith(m) for m in markers):
        return True
    # Every AppImage launch runs from its own /tmp/.mount_* folder, so other copies have other folders.
    if appimage_program and re.fullmatch(r"\S*/\.mount_[^/]+/" + re.escape(appimage_program), cmd.split(" ", 1)[0]):
        return True
    # macOS framework Python can rename argv[0]; still require "-m switchboard" from a Python
    first, _, rest = cmd.partition(" ")
    return Path(first).name.lower().startswith("python") and (rest == "-m switchboard" or rest.startswith("-m switchboard "))


def _processes() -> list[tuple[int, str]]:
    """(pid, command line) of this user's processes."""
    if os_family() == "windows":
        ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine } | "
              "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             creationflags=0x08000000).stdout  # CREATE_NO_WINDOW
        rows = [line.split("\t", 1) for line in out.splitlines() if "\t" in line]
        return [(int(p), c) for p, c in rows if p.strip().isdigit()]
    out = subprocess.run(["ps", "-axo", "pid=,uid=,command="], capture_output=True, text=True).stdout
    me, found = os.getuid(), []
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit() and int(parts[1]) == me:
            found.append((int(parts[0]), parts[2]))
    return found


def _alive(pid: int) -> bool:
    with contextlib.suppress(ChildProcessError, OSError):
        if os.waitpid(pid, os.WNOHANG)[0] == pid:
            return False  # our own child, now reaped
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _stop(pids: list[int]) -> None:
    if not pids:
        return
    if os_family() == "windows":
        for pid in pids:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=0x08000000)
        return
    for pid in pids:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGTERM)
    deadline = time.time() + 4
    while time.time() < deadline and any(_alive(p) for p in pids):
        time.sleep(0.1)
    for pid in pids:
        if _alive(pid):
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)


def stop_programs_in(folder) -> int:
    """Stop this user's programs that run from `folder` (an older copy of the app)."""
    marker = str(folder).rstrip("/") + "/"
    pids = [pid for pid, cmd in _processes() if pid != os.getpid() and cmd.strip().startswith(marker)]
    _stop(pids)
    return len(pids)


def quit_everything(config=None) -> dict:
    """Stop every Tiwizi program on this computer. If launchd started this one, unloading it ends it last."""
    from . import service

    if config is not None:  # ask nicely first
        with contextlib.suppress(Exception):
            from .desktop_pet import ipc
            ipc(config, "stop")
        with contextlib.suppress(Exception):
            from .window import close_existing
            close_existing()
    fam = os_family()
    own_job = os.environ.get("XPC_SERVICE_NAME", "") if fam == "macos" else ""
    jobs = []
    if fam == "macos":  # unload first, so launchd doesn't start what we stop next
        for kind in KINDS:
            plist = service._plist_path(kind)
            if plist.exists() and service.OLD_KEEPALIVE in plist.read_text(encoding="utf-8"):
                plist.write_text(service._mac_plist(kind), encoding="utf-8")  # the next login uses the new rule
            label = f"com.switchboard.{kind}"
            if label != own_job:
                service._run(["launchctl", "bootout", f"gui/{os.getuid()}/{label}"], check=False)
                jobs.append(label)
    elif fam == "linux":
        for kind in KINDS:
            service._run(["systemctl", "--user", "stop", f"switchboard-{kind}.service"], check=False)
    markers, program = _markers(), _appimage_program()
    others = [pid for pid, cmd in _processes() if pid != os.getpid() and _ours(cmd, markers, program)]
    _stop(others)
    result = {"stopped": len(others), "unloaded": jobs}
    if own_job.startswith("com.switchboard."):
        service._run(["launchctl", "bootout", f"gui/{os.getuid()}/{own_job}"], check=False)  # ends this process
    return result
