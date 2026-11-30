"""Build Clawd as a standalone app and package it.

    python packaging/build.py              # app + installer
    python packaging/build.py --app-only   # just the PyInstaller app folder

Needs `pip install -r requirements.txt -r requirements-build.txt`.

Windows: dist/Clawd/Clawd.exe, then dist/Clawd-Setup-<version>.exe (needs Inno Setup 6).
Linux:   dist/clawd/clawd, then dist/clawd-<version>-linux-x86_64.tar.gz with install.sh.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
sys.path.insert(0, str(ROOT))
from clawd_pet import __version__  # noqa: E402


def build_app() -> None:
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--distpath", str(DIST), "--workpath", str(ROOT / "build"),
                    str(ROOT / "packaging" / "clawd.spec")], check=True)


def find_iscc() -> str | None:
    found = shutil.which("iscc")
    if found:
        return found
    for var, sub in (("ProgramFiles(x86)", ""), ("ProgramFiles", ""), ("LOCALAPPDATA", "Programs")):
        base = os.environ.get(var)
        if base and (path := Path(base) / sub / "Inno Setup 6" / "ISCC.exe").is_file():
            return str(path)
    return None


def windows_installer() -> Path:
    iscc = find_iscc()
    if not iscc:
        sys.exit("Inno Setup 6 not found (ISCC.exe). Install it from https://jrsoftware.org/isinfo.php "
                 "or run with --app-only.")
    subprocess.run([iscc, f"/DAppVersion={__version__}", str(ROOT / "packaging" / "clawd.iss")], check=True)
    return DIST / f"Clawd-Setup-{__version__}.exe"


def linux_tarball() -> Path:
    out = DIST / f"clawd-{__version__}-linux-x86_64.tar.gz"
    top = f"clawd-{__version__}"

    def anonymous(info: tarfile.TarInfo) -> tarfile.TarInfo:
        info.uid = info.gid = 0
        info.uname = info.gname = "root"
        return info

    def executable(info: tarfile.TarInfo) -> tarfile.TarInfo:
        info.mode |= 0o755
        return anonymous(info)

    with tarfile.open(out, "w:gz") as tar:
        tar.add(DIST / "clawd", f"{top}/clawd", filter=anonymous)
        tar.add(ROOT / "packaging" / "linux" / "install.sh", f"{top}/install.sh", filter=executable)
        tar.add(ROOT / "assets" / "icon.png", f"{top}/icon.png", filter=anonymous)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--app-only", action="store_true", help="skip the installer / tarball")
    args = parser.parse_args()
    tag = os.environ.get("GITHUB_REF_NAME", "") if os.environ.get("GITHUB_REF_TYPE") == "tag" else ""
    if tag and tag != f"v{__version__}":
        sys.exit(f"tag {tag} does not match clawd_pet.__version__ {__version__}; bump it first")
    build_app()
    if args.app_only:
        return
    if sys.platform == "win32":
        out = windows_installer()
    elif sys.platform.startswith("linux"):
        out = linux_tarball()
    else:
        sys.exit(f"no installer for {sys.platform}; the app is in {DIST}")
    print(f"built {out}")


if __name__ == "__main__":
    main()
