# PyInstaller build for the Tiwizi app (one folder, Python included).
#   pyinstaller --noconfirm --clean packaging/switchboard.spec
# Output: dist/Tiwizi.app (macOS), dist/Tiwizi/ (Windows), dist/switchboard/ (Linux/Pi).
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata, collect_all

ROOT = Path(SPECPATH).parent
VERSION = re.search(r'__version__ = "([^"]+)"', (ROOT / "switchboard" / "__init__.py").read_text()).group(1)
ICONS = ROOT / "build" / "icons"
WIN, MAC = sys.platform.startswith("win"), sys.platform == "darwin"


def package_data():
    # Build from this checkout, not an older installed switchboard wheel in the
    # build environment. Otherwise new manifests/UI assets can silently vanish.
    return [(str(p), str(p.parent.relative_to(ROOT)))
            for pattern in ('defaults/*.yaml', 'web/static/*')
            for p in (ROOT/'switchboard').glob(pattern) if p.is_file()]

hidden = (collect_submodules("switchboard") + collect_submodules("pypdf") + collect_submodules("uvicorn") + collect_submodules("mcp", filter=lambda n: not n.startswith("mcp.cli"))
          + collect_submodules("pystray") + (collect_submodules("webview") if (WIN or MAC) else []))
speech_datas,speech_binaries,speech_imports=collect_all('sherpa_onnx')
hidden+=speech_imports
datas = package_data()+speech_datas
datas += [(str(p),'licenses') for p in (ROOT/'packaging/licenses').glob('*.txt')]
for dist in ("switchboard-ai", "pypdf", "mcp", "fastapi", "starlette", "pydantic", "anthropic", "openai", "httpx", "uvicorn", "sherpa-onnx", "sherpa-onnx-core", "numpy"):
    try:
        datas += copy_metadata(dist)  # packages that read their own version via importlib.metadata
    except Exception:
        pass

a = Analysis([str(ROOT / "packaging" / "entry.py")], pathex=[str(ROOT)], hiddenimports=hidden, datas=datas, binaries=speech_binaries,
             excludes=["tkinter", "pytest", "IPython", "matplotlib", "PySide6", "switchboard.desktop_pet_ui"], noarchive=False)
pyz = PYZ(a.pure)

pet_a=pet_pyz=None
if WIN or MAC:
    pet_datas=package_data()
    pet_datas += [(str(p),'licenses') for p in (ROOT/'packaging/licenses').glob('*.txt')]
    for package in ('PySide6_Essentials','shiboken6'):
        pet_datas+=copy_metadata(package)
    pet_a=Analysis([str(ROOT/'packaging/pet_entry.py')],pathex=[str(ROOT)],datas=pet_datas,
                   excludes=['webview','pystray','tkinter','pytest','IPython','matplotlib','numpy'],noarchive=False)
    pet_pyz=PYZ(pet_a.pure)


def exe(name, console, analysis=a,archive=pyz):
    icon=('laith' if name=='Laith' else 'tiwizi')+('.ico' if WIN else '.icns')
    return EXE(archive, analysis.scripts, [], exclude_binaries=True, name=name, console=console, strip=False, upx=False,
               icon=str(ICONS/icon) if (WIN or MAC) else None,
               argv_emulation=False, codesign_identity=None, entitlements_file=None)


if WIN:
    # Switchboard.exe: no console window (Start menu, tray, start-at-login). switchboard-cli.exe: for terminals.
    coll = COLLECT(exe("Tiwizi", False), exe("tiwizi-cli", True), exe("Tazrivo", False), exe("tazrivo-cli", True), exe("Switchboard", False), exe("switchboard-cli", True),exe('Laith',False,pet_a,pet_pyz), a.binaries, a.datas,pet_a.binaries,pet_a.datas,
                   strip=False, upx=False, name="Tiwizi")
elif MAC:
    pet_coll=COLLECT(exe('Laith',False,pet_a,pet_pyz),pet_a.binaries,pet_a.datas,strip=False,upx=False,name='Laith')
    pet_app=BUNDLE(pet_coll,name='Laith.app',icon=str(ICONS/'laith.icns'),bundle_identifier='com.baguixgroup.switchboard.laith',version=VERSION,
                  info_plist={'CFBundleName':'Laith','CFBundleDisplayName':'Laith','CFBundleShortVersionString':VERSION,'CFBundleVersion':VERSION,
                              'LSUIElement':True,'LSMinimumSystemVersion':'14.4',
                              'NSMicrophoneUsageDescription':'Laith uses your microphone only when you start dictation or voice chat.',
                              'NSLocalNetworkUsageDescription':'Laith connects to your Tiwizi hub to handle the tasks you send.'})
    coll = COLLECT(exe("Tiwizi", False), exe("Switchboard", False), a.binaries, a.datas, strip=False, upx=False, name="Tiwizi")
    app = BUNDLE(coll, name="Tiwizi.app", icon=str(ICONS / "tiwizi.icns"),
                 bundle_identifier="com.baguixgroup.switchboard", version=VERSION,
                 info_plist={
                     "CFBundleName": "Tiwizi", "CFBundleDisplayName": "Tiwizi", "CFBundleExecutable": "Tiwizi",
                     "CFBundleShortVersionString": VERSION, "CFBundleVersion": VERSION,
                     # Dock icon while the window is open; the background menu-bar process hides itself.
                     "LSMinimumSystemVersion": "11.0",
                     "NSHumanReadableCopyright": "Tiwizi",
                     # macOS asks once before the app may talk to the hub on your network.
                     "NSLocalNetworkUsageDescription": "Tiwizi connects to your Tiwizi hub and other computers on your network.",
                     "NSAppleEventsUsageDescription": "Tiwizi opens apps such as ChatGPT when a task needs them.",
                     "NSMicrophoneUsageDescription": "Tiwizi uses your microphone only when you start dictation or voice chat with Laith.",
                 })
else:
    # Use the computer's own C++ runtime, not the build machine's: that copy needs the build machine's glibc, so a
    # .deb built on Debian 13 wouldn't start on Ubuntu 24.04 or Raspberry Pi OS Bookworm. Every Debian and Ubuntu
    # has both, and the bundled libraries only need 2015-era versions (GLIBCXX_3.4.21, GCC_4.2.0).
    a.binaries = [b for b in a.binaries if not Path(b[0]).name.startswith(("libstdc++.so", "libgcc_s.so"))]
    coll = COLLECT(exe("tiwizi", True),exe("tazrivo", True),exe("switchboard", True), a.binaries, a.datas, strip=False, upx=False, name="switchboard")
