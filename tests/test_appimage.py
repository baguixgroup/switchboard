"""The Linux AppImage runs from a folder it mounts for one launch only, so Tiwizi must name the .AppImage file."""
import pytest

from switchboard import paths, quit, service


def in_appimage(tmp_path, monkeypatch):
    mount = tmp_path / ".mount_TiwiziAbc123"
    program = mount / "usr/lib/tiwizi/tiwizi"
    program.parent.mkdir(parents=True)
    program.write_text("")
    image = tmp_path / "Applications/Tiwizi.AppImage"
    image.parent.mkdir()
    image.write_text("")
    monkeypatch.setattr(paths, "is_frozen", lambda: True)
    monkeypatch.setattr(paths, "os_family", lambda: "linux")
    monkeypatch.setattr(paths.sys, "executable", str(program))
    monkeypatch.setenv("APPDIR", str(mount))
    monkeypatch.setenv("APPIMAGE", str(image))
    return image, program


def test_services_and_other_apps_start_the_appimage_file_not_its_mount(tmp_path, monkeypatch):
    image, _ = in_appimage(tmp_path, monkeypatch)
    assert paths.appimage() == image
    assert paths.self_command("serve", "--service", gui=True) == [str(image), "serve", "--service"]
    assert paths.self_command("mcp", "serve") == [str(image), "mcp", "serve"]


@pytest.mark.parametrize("change", ["outside", "no_file", "not_linux"])
def test_other_launches_keep_their_own_program(tmp_path, monkeypatch, change):
    image, program = in_appimage(tmp_path, monkeypatch)
    if change == "outside":  # the .deb's program, started by something running inside an AppImage
        program = tmp_path / "opt/switchboard/tiwizi"
        monkeypatch.setattr(paths.sys, "executable", str(program))
    elif change == "no_file":
        image.unlink()
    else:
        monkeypatch.setattr(paths, "os_family", lambda: "macos")
    assert paths.appimage() is None
    assert paths.self_command("serve") == [str(program), "serve"]


def test_quit_stops_tiwizi_running_from_every_appimage_mount(tmp_path, monkeypatch):
    image, program = in_appimage(tmp_path, monkeypatch)
    monkeypatch.setattr(quit, "os_family", lambda: "linux")
    monkeypatch.setattr(quit, "is_frozen", lambda: True)
    monkeypatch.setattr(service, "_run", lambda argv, check=True: "")
    stopped = []
    monkeypatch.setattr(quit, "_stop", lambda pids: stopped.extend(pids))
    monkeypatch.setattr(quit, "_processes", lambda: [
        (101, f"{program} launch"),                                                # from this launch's mount
        (102, "/tmp/.mount_TiwiziXyZ789/usr/lib/tiwizi/tiwizi serve --service"),  # started at login
        (103, "/run/user/1000/.mount_Tiwizi000000/usr/lib/tiwizi/tiwizi agent"),
        (201, f"{image} serve --service"),  # the AppImage's own mount helper, which ends by itself
        (202, "/tmp/.mount_Krita0abc12/usr/bin/krita"),
        (203, "/tmp/.mount_Other1/usr/lib/tiwizi/tiwizi-helper"),
        (204, "/opt/switchboard/tiwizi serve"),  # the .deb, a separate install
    ])
    assert quit.quit_everything()["stopped"] == 3
    assert sorted(stopped) == [101, 102, 103]
