"""Quit Tazrivo means quit: macOS must not start the menu-bar app again, and the app window closes too."""
import threading
import time

from switchboard import service, window

from .conftest import free_port


def test_login_item_restarts_after_a_crash_but_not_after_quit():
    plist = service._mac_plist("tray")
    assert "<key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>" in plist
    assert service.OLD_KEEPALIVE not in plist
    assert "<key>RunAtLoad</key><true/>" in plist  # still starts at login
    import plistlib
    assert plistlib.loads(plist.encode())["KeepAlive"] == {"SuccessfulExit": False}


def test_quit_unloads_the_login_item_and_fixes_older_installs(tmp_path, monkeypatch):
    monkeypatch.setattr(service.Path, "home", lambda: tmp_path)
    calls = []
    monkeypatch.setattr(service, "_run", lambda argv, check=True: calls.append(argv) or "")
    plist = service._plist_path("tray")
    plist.parent.mkdir(parents=True)
    plist.write_text(service._mac_plist("tray").replace(
        "<key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>", service.OLD_KEEPALIVE))
    service.mac_quit("tray")
    assert service.OLD_KEEPALIVE not in plist.read_text() and "SuccessfulExit" in plist.read_text()
    assert calls == [["launchctl", "bootout", f"gui/{service.os.getuid()}/com.switchboard.tray"]]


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
