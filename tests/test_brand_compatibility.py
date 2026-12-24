"""Brand changes keep the existing installation and helper entry points usable."""
import sys
from pathlib import Path
import pytest
from switchboard import paths


@pytest.mark.parametrize('main_name',['Tiwizi','Tazrivo','Switchboard'])
def test_laith_helper_opens_new_and_legacy_mac_bundles(tmp_path,monkeypatch,main_name):
    main=tmp_path/(main_name+'.app')/'Contents/MacOS'/main_name
    main.parent.mkdir(parents=True);main.touch()
    helper=main.parents[1]/'Helpers/Laith.app/Contents/MacOS/Laith'
    monkeypatch.setattr(paths,'is_frozen',lambda:True);monkeypatch.setattr(paths,'os_family',lambda:'macos');monkeypatch.setattr(sys,'executable',str(helper))
    assert paths.self_command('launch',gui=True)==[str(main),'launch']


def test_windows_prefers_new_executables_and_retains_legacy_fallback(tmp_path,monkeypatch):
    legacy=tmp_path/'switchboard-cli.exe';legacy.touch()
    gui=tmp_path/'Switchboard.exe';gui.touch()
    monkeypatch.setattr(paths,'is_frozen',lambda:True);monkeypatch.setattr(paths,'os_family',lambda:'windows');monkeypatch.setattr(sys,'executable',str(legacy))
    assert paths.self_command('tray',gui=True)[0]==str(gui)
    older=tmp_path/'Tazrivo.exe';older.touch()
    assert paths.self_command('tray',gui=True)[0]==str(older)
    current=tmp_path/'Tiwizi.exe';current.touch()
    cli=tmp_path/'tiwizi-cli.exe';cli.touch()
    assert paths.self_command('tray',gui=True)[0]==str(current)
    assert paths.self_command('mcp','serve')[0]==str(cli)


def test_rebrand_keeps_existing_windows_storage(monkeypatch,tmp_path):
    monkeypatch.setattr(paths,'os_family',lambda:'windows');monkeypatch.delenv('SWITCHBOARD_HOME',raising=False);monkeypatch.setenv('APPDATA',str(tmp_path))
    assert paths.config_dir()==tmp_path/'Switchboard'


def test_installing_tiwizi_moves_login_items_off_the_old_app(tmp_path,monkeypatch):
    from switchboard import service
    new=tmp_path/'Applications/Tiwizi.app/Contents/MacOS/Tiwizi';old='/Applications/Tazrivo.app/Contents/MacOS/Tazrivo'
    monkeypatch.setattr(service,'os_family',lambda:'macos');monkeypatch.setattr(service,'is_frozen',lambda:True)
    monkeypatch.setattr(service.Path,'home',lambda:tmp_path);monkeypatch.setattr(sys,'executable',str(new))
    assert service.mac_moved_app() is None  # nothing installed yet
    plist=service._plist_path('tray');plist.parent.mkdir(parents=True)
    plist.write_text(service._mac_plist('tray').replace(str(new),old))
    assert service.mac_moved_app()==Path('/Applications/Tazrivo.app')
    plist.write_text(service._mac_plist('tray'))
    assert service.mac_moved_app() is None  # already this app


def test_old_app_programs_are_stopped(monkeypatch):
    from switchboard import quit
    monkeypatch.setattr(quit,'_processes',lambda:[(11,'/Applications/Tazrivo.app/Contents/MacOS/Tazrivo tray'),
        (12,'/Applications/Tazrivo.app/Contents/Helpers/Laith.app/Contents/MacOS/Laith'),(13,'/Applications/Tiwizi.app/Contents/MacOS/Tiwizi tray')])
    stopped=[];monkeypatch.setattr(quit,'_stop',stopped.extend)
    assert quit.stop_programs_in(Path('/Applications/Tazrivo.app'))==2 and stopped==[11,12]


def test_earlier_command_name_still_works():
    import tomllib
    scripts=tomllib.loads(Path(__file__).parents[1].joinpath('pyproject.toml').read_text())['project']['scripts']
    assert scripts['tiwizi']==scripts['tazrivo']=='switchboard.cli:main'
