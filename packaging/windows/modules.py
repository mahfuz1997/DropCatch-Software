"""Runs first in DropCatch.exe and dropcatch-cli.exe: both take their Python modules from the same file (see DropCatch.spec)."""
import os
import sys

sys._pyinstaller_pyz = os.path.join(sys._MEIPASS, "modules.pyz")
