"""Build DropCatch.exe (PyInstaller, one folder) and the portable zip.

    python packaging/windows/build.py

Output in dist/: DropCatch/ (the program folder) and DropCatch-<version>-windows-portable.zip.
The installer is made afterwards from DropCatch/ by Inno Setup (DropCatch.iss).
"""
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from dropcatch import __version__  # noqa: E402

DIST = ROOT / "dist"


def main() -> None:
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--console",
        "--name", "DropCatch", "--icon", str(HERE / "dropcatch.ico"),
        "--collect-data", "dropcatch", "--collect-submodules", "dropcatch",
        "--collect-submodules", "uvicorn",
        "--distpath", str(DIST), "--workpath", str(ROOT / "build"), "--specpath", str(ROOT / "build"),
        str(HERE / "launch.py"),
    ], check=True, cwd=ROOT)
    app = DIST / "DropCatch"
    shutil.copy(ROOT / "LICENSE", app / "LICENSE.txt")
    shutil.copy(HERE / "README.txt", app / "README.txt")

    zip_path = DIST / f"DropCatch-{__version__}-windows-portable.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(app.rglob("*")):
            z.write(f, Path("DropCatch") / f.relative_to(app))
        z.writestr("DropCatch/portable.txt",
                   "This file makes DropCatch keep its data in the 'data' folder next to DropCatch.exe.\r\n"
                   "Delete it to use %APPDATA%\\DropCatch instead.\r\n")
    print(f"built {app} and {zip_path}")


if __name__ == "__main__":
    main()
