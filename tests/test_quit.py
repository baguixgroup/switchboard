"""Quit Tazrivo means quit: macOS must not start the menu-bar app again, and the app window closes too."""
import os
import subprocess
import sys
import threading
import time

import pytest

from switchboard import quit, service, window

from .conftest import free_port


def test_login_item_restarts_after_a_crash_but_not_after_quit():
    plist = service._mac_plist("tray")
    assert "<key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>" in plist
    assert service.OLD_KEEPALIVE not in plist
    assert "<key>RunAtLoad</key><true/>" in plist  # still starts at login
    import plistlib
    assert plistlib.loads(plist.encode())["KeepAlive"] == {"SuccessfulExit": False}


APP = "/Applications/Tazrivo.app/Contents/MacOS/Tazrivo"


def test_quit_stops_every_instance_on_a_mac(tmp_path, monkeypatch):
    monkeypatch.setattr(service.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(quit, "os_family", lambda: "macos")
    monkeypatch.setattr(quit, "is_frozen", lambda: True)
    monkeypatch.setattr(quit.sys, "executable", APP)
    monkeypatch.setenv("XPC_SERVICE_NAME", "com.switchboard.tray")  # launchd started this menu-bar app
    me = os.getpid()
    monkeypatch.setattr(quit, "_processes", lambda: [
        (me, APP + " tray --service"),
        (101, APP + " launch"),                                   # the app window
        (102, APP + " launch --page #laith"),                     # a second window
        (103, "/Applications/Tazrivo.app/Contents/Helpers/Laith.app/Contents/MacOS/Laith --home /x"),
        (104, APP + " agent"),                                    # started by hand
        (201, "/Applications/Tazrivo.app.old/Contents/MacOS/Tazrivo tray"),
        (202, "/Applications/Claude.app/Contents/MacOS/Claude"),
        (203, "/usr/bin/python3 -m http.server"),
    ])
    events = []
    monkeypatch.setattr(service, "_run", lambda argv, check=True: events.append(("run", argv[-1])) or "")
    monkeypatch.setattr(quit, "_stop", lambda pids: events.append(("stop", sorted(pids))))
    plist = service._plist_path("tray")
    plist.parent.mkdir(parents=True)
    plist.write_text(service._mac_plist("tray").replace(
        "<key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>", service.OLD_KEEPALIVE))
    result = quit.quit_everything()
    uid = os.getuid()
    assert events == [("run", f"gui/{uid}/com.switchboard.hub"), ("run", f"gui/{uid}/com.switchboard.agent"),
                      ("stop", [101, 102, 103, 104]),
                      ("run", f"gui/{uid}/com.switchboard.tray")]  # its own login item last: that ends it
    assert result["stopped"] == 4
    assert service.OLD_KEEPALIVE not in plist.read_text()  # the next login won't keep it alive after Quit


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process check")
def test_quit_really_stops_programs_started_by_hand(monkeypatch):
    monkeypatch.setattr(service, "_run", lambda argv, check=True: "")
    marker = f"{sys.executable} -m switchboard"
    proc = subprocess.Popen(["bash", "-c", f'exec -a "{marker} agent" sleep 60'])
    other = subprocess.Popen(["sleep", "60"])
    try:
        for _ in range(50):
            if any(pid == proc.pid for pid, _ in quit._processes()):
                break
            time.sleep(0.05)
        result = quit.quit_everything()
        assert proc.wait(timeout=10) is not None and result["stopped"] >= 1
        assert other.poll() is None  # anything else keeps running
    finally:
        for p in (proc, other):
            if p.poll() is None:
                p.kill()


def test_quit_is_a_command():
    from switchboard.cli import COMMANDS, build_parser
    assert build_parser().parse_args(["quit"]).cmd == "quit" and "quit" in COMMANDS


def test_menu_bar_quit_closes_the_app_window(monkeypatch):
    monkeypatch.setattr(window, "FOCUS_PORT", free_port())
    closed = threading.Event()

    class Win:
        def destroy(self):
            closed.set()

    window._listen_for_focus(Win(), "http://127.0.0.1:8766")
    for _ in range(50):
        if window.close_existing():
            break
        time.sleep(0.02)
    assert closed.wait(2)
