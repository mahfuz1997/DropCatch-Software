# PyInstaller spec: two programs sharing one folder, and one copy of the Python modules.
#   DropCatch.exe      the app: its own window plus a tray icon (double-click this)
#   dropcatch-cli.exe  console; the `dropcatch` command for a Command Prompt
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

HERE = Path(SPECPATH)
ICON = str(HERE / "dropcatch.ico")
# Brought in by httpx's command line, by cffi's build helpers and by Python's help(); and pictures the app never opens.
# (distutils goes with setuptools: PyInstaller makes it another name for setuptools' copy, and stops if it is on this list.)
UNUSED = ["tkinter", "httpx._main", "pygments", "setuptools", "pkg_resources", "_distutils_hack",
          "pydoc", "pydoc_data", "PIL._avif", "PIL._webp", "PIL._imagingft", "PIL._imagingcms", "PIL._imagingtk"]

a = Analysis(
    [str(HERE / "launch.py")],
    datas=collect_data_files("dropcatch") + collect_data_files("webview"),
    hiddenimports=collect_submodules("dropcatch") + collect_submodules("uvicorn")
    + ["pystray._win32", "webview.platforms.winforms", "webview.platforms.edgechromium", "clr"],
    excludes=UNUSED,
)
# PyInstaller puts all modules into each program. Here they are one file beside them, which modules.py points both at.
pyz, empty = PYZ(a.pure), PYZ([])
first = [("modules", str(HERE / "modules.py"), "PYSOURCE")]  # runs before PyInstaller's own start
tray = EXE(first, empty, a.scripts, [], exclude_binaries=True, name="DropCatch", icon=ICON, console=False)
cli = EXE(first, empty, a.scripts, [], exclude_binaries=True, name="dropcatch-cli", icon=ICON, console=True)
coll = COLLECT(tray, cli, a.binaries, [*a.datas, ("modules.pyz", pyz.name, "DATA")], name="DropCatch")
