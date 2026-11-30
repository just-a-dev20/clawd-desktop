# PyInstaller spec for Clawd. Build with `python packaging/build.py` (or
# `python -m PyInstaller packaging/clawd.spec`). Produces a one-folder app in dist/:
# dist/Clawd/Clawd.exe on Windows, dist/clawd/clawd on Linux.
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
NAME = "Clawd" if sys.platform == "win32" else "clawd"

a = Analysis(
    [str(ROOT / "packaging" / "clawd_entry.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "assets" / "icon.ico"), "assets")],
)


def wanted(entry) -> bool:
    """Drop Qt's software OpenGL fallback and its translations: Clawd paints with QPainter
    on a raster window and shows no Qt-translated text."""
    dest = entry[0].replace("\\", "/").lower()
    return not (dest.endswith("opengl32sw.dll") or "/translations/" in dest)


a.binaries = [b for b in a.binaries if wanted(b)]
a.datas = [d for d in a.datas if wanted(d)]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=NAME,
    icon=str(ROOT / "assets" / "icon.ico"),
    console=False,  # no console window on Windows; Clawd lives in the tray
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)
